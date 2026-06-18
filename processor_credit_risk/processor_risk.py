"""Payment-processor merchant credit-risk adapter.

Sits on top of the structural credit skill in ../merton_distance_to_default and
translates its output into the question a payment processor actually cares about:
given that we hold rolling reserves for a merchant whose customers have prepaid
for orders not yet shipped, what is our expected chargeback loss if the merchant
fails over the chargeback exposure window?

Reuses (does not reimplement): merton_dd, zmijewski_pd, hybrid_pd, liquidity_dd,
burn_adjusted_barrier, creditgrades_pd, pull_inputs. Adds Altman Z / Z' / Z''.

Primary input path: a manually-populated MerchantFinancials dataclass. The
public-ticker convenience helper exists but most merchants will be private and
their financials procured manually; deferred-rev / prepayment / gift-card
liabilities are NOT in standard yfinance fields and must be set by hand.
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

# Wire the sibling structural-credit skill onto sys.path so this module works
# whether the caller runs from project root or from processor_credit_risk/.
_SKILL_DIR = Path(__file__).resolve().parent.parent / "merton_distance_to_default"
if str(_SKILL_DIR) not in sys.path:
    sys.path.append(str(_SKILL_DIR))

from run_all_methods import (  # noqa: E402
    merton_dd,
    zmijewski_pd,
    hybrid_pd,
    liquidity_dd,
    burn_adjusted_barrier,
    creditgrades_pd,
    pull_inputs,
    safe_row,
    get_first,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

MerchantType = Literal[
    "standard_ecom",
    "custom_order",
    "subscription_annual",
    "preorder",
    "travel_events",
    "gift_card_heavy",
]

MERCHANT_T_MAP: dict[str, float] = {
    "standard_ecom": 0.33,
    "custom_order": 0.75,
    "subscription_annual": 1.25,
    "preorder": 1.25,
    "travel_events": 1.5,
    "gift_card_heavy": 1.5,
}


@dataclass
class MerchantFinancials:
    """All credit-relevant financials for a single merchant.

    For PUBLIC merchants, populate via fetch_public_merchant_financials(ticker)
    and then manually override deferred_revenue / customer_prepayments /
    gift_card_liability / operating_lease_liability_current — yfinance does
    not expose these reliably.

    For PRIVATE merchants, set is_private=True and leave equity_vol=None.
    Merton and CreditGrades will be skipped; the blended PD falls back to
    Altman and Zmijewski.
    """
    ticker: Optional[str] = None
    is_private: bool = False
    total_debt: float = 0.0
    equity_value: float = 0.0
    equity_vol: Optional[float] = None
    cash_and_equivalents: float = 0.0
    last_n_quarterly_fcfs: list = field(default_factory=list)
    # F augmentations
    deferred_revenue: float = 0.0
    customer_prepayments: float = 0.0
    gift_card_liability: float = 0.0
    operating_lease_liability_current: float = 0.0
    preferred_dividends_annual: float = 0.0
    # Accounting / Altman inputs
    net_income_continuing_ops: Optional[float] = None
    total_assets: Optional[float] = None
    total_liabilities: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None
    retained_earnings: Optional[float] = None
    ebit_ttm: Optional[float] = None
    sales_ttm: Optional[float] = None
    fcf_ttm: Optional[float] = None
    # Hyperparams
    risk_free_rate: float = 0.045


@dataclass
class ProcessorRiskInputs:
    financials: MerchantFinancials
    merchant_type: MerchantType
    outstanding_exposure: float
    reserve_held: float
    recovery_rate: float = 0.0
    custom_T: Optional[float] = None
    # Optional operational hook: chargeback rate trend & VAMP-threshold check.
    # This is a *partial* operational signal — the full operational layer is
    # a separate skill (see ../operational_signals/). Exposed here because
    # chargeback rate is directly load-bearing for processor exposure.
    chargeback_rate_30d: Optional[float] = None  # fraction, e.g. 0.012 for 1.2%
    chargeback_rate_90d: Optional[float] = None  # fraction
    chargeback_threshold_visa_vamp: float = 0.009  # Visa VAMP 0.9% standard
    # (0.65% for high-risk MCC; caller can override)


@dataclass
class ProcessorRiskOutput:
    merchant_ticker: Optional[str]
    merchant_type: str
    horizon_years: float
    horizon_months: float
    base_F: float
    augmented_F: float
    component_pds: dict
    blended_pd: float
    blended_pd_basis: str
    liquidity_runway_months: Optional[float]
    altman_z: Optional[float]
    altman_variant: str
    altman_zone: str
    outstanding_exposure: float
    reserve_held: float
    expected_chargeback_loss: float
    reserve_adequacy_ratio: float
    flag: str
    private_mode: bool
    notes: list
    # Chargeback operational hook (None if caller did not provide rates)
    chargeback_rate_30d: Optional[float] = None
    chargeback_rate_90d: Optional[float] = None
    chargeback_trend_ratio: Optional[float] = None
    chargeback_threshold_visa_vamp: Optional[float] = None
    chargeback_signals_fired: list = field(default_factory=list)
    structural_flag: Optional[str] = None  # flag before chargeback downgrade


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def _fetch_retained_earnings_and_sales(ticker: str) -> tuple[Optional[float], Optional[float]]:
    """Supplemental yfinance fetch for fields pull_inputs doesn't populate.

    pull_inputs in run_all_methods.py only grabs what Merton / Zmijewski need;
    retained_earnings and sales_ttm are required by Altman Z'' / Z' but are
    not exposed in that helper's return dict. We pull them directly here
    rather than modify the shared base skill.
    """
    try:
        import yfinance as yf  # local import — avoid surfacing the dep at module load
    except ImportError:
        return None, None

    try:
        tk = yf.Ticker(ticker)
    except Exception:
        return None, None

    # Retained earnings: prefer quarterly (most recent), fall back to annual.
    re_names = ["Retained Earnings", "Retained Earnings Accumulated Deficit"]
    bs_q = getattr(tk, "quarterly_balance_sheet", None)
    bs_a = getattr(tk, "balance_sheet", None)
    re_val: Optional[float] = None
    for bs in (bs_q, bs_a):
        if bs is None or getattr(bs, "empty", True):
            continue
        s = safe_row(bs, re_names)
        if s is not None and len(s) > 0:
            re_val = float(s.iloc[0])
            break

    # Sales TTM: prefer trailing 4 quarters of Total Revenue; fall back to
    # latest annual Total Revenue; fall back to Operating Revenue.
    sales_ttm: Optional[float] = None
    fin_q = getattr(tk, "quarterly_financials", None)
    fin_a = getattr(tk, "financials", None)

    if fin_q is not None and not getattr(fin_q, "empty", True) and fin_q.shape[1] >= 4:
        rev_row = safe_row(fin_q, ["Total Revenue", "Operating Revenue"])
        if rev_row is not None and len(rev_row) >= 4:
            sales_ttm = float(rev_row.iloc[:4].sum())
    if sales_ttm is None and fin_a is not None and not getattr(fin_a, "empty", True):
        rev_a = safe_row(fin_a, ["Total Revenue", "Operating Revenue"])
        if rev_a is not None and len(rev_a) > 0:
            sales_ttm = float(rev_a.iloc[0])

    return re_val, sales_ttm


def fetch_public_merchant_financials(ticker: str) -> MerchantFinancials:
    """Convenience: pull what yfinance gives us into a MerchantFinancials.

    Deferred revenue, customer prepayments, and gift-card liability are NOT
    populated — yfinance doesn't expose them reliably. Set them manually
    after this call.

    Retained earnings and sales TTM are fetched via a supplemental yfinance
    call (pull_inputs from the base skill doesn't include them because Merton
    and Zmijewski don't need them — Altman Z' / Z'' do).
    """
    d = pull_inputs(ticker)
    re_val, sales_ttm = _fetch_retained_earnings_and_sales(ticker)
    return MerchantFinancials(
        ticker=ticker,
        is_private=False,
        total_debt=d["total_debt"],
        equity_value=d["market_cap"],
        equity_vol=d["sigma_E_252d"],
        cash_and_equivalents=d["cash"],
        last_n_quarterly_fcfs=list(d["fcf_q"]),
        net_income_continuing_ops=d["ni_ttm"],
        total_assets=d["total_assets"],
        total_liabilities=d["total_liab"],
        current_assets=d["current_assets"],
        current_liabilities=d["current_liab"],
        retained_earnings=re_val,
        ebit_ttm=d["ebit_ttm"],
        sales_ttm=sales_ttm,
        fcf_ttm=d["fcf_ttm"],
    )


def map_merchant_to_T(merchant_type: str, custom_T: Optional[float] = None) -> float:
    """Translate a merchant type into a chargeback exposure horizon (years)."""
    if custom_T is not None:
        return float(custom_T)
    if merchant_type not in MERCHANT_T_MAP:
        raise ValueError(f"unknown merchant_type: {merchant_type}")
    return MERCHANT_T_MAP[merchant_type]


def augment_F(fin: MerchantFinancials, T: float = 1.0) -> tuple[float, float]:
    """Return (base_F, augmented_F).

    base_F is total_debt only (so the user can see the augmentation impact).
    augmented_F adds the must-ship pre-funded customer liabilities + current
    lease obligations + preferred-dividend cash drain over T.

    Burn-from-FCF is NOT added here — burn_adjusted_barrier handles that on
    the structural-model side. assess() adds burn on top of augmented_F when
    it calls Merton/CG.
    """
    base_F = fin.total_debt
    augmented_F = (
        base_F
        + fin.deferred_revenue
        + fin.customer_prepayments
        + fin.gift_card_liability
        + fin.operating_lease_liability_current
        + fin.preferred_dividends_annual * T
    )
    return base_F, augmented_F


# ---------------------------------------------------------------------------
# Altman Z
# ---------------------------------------------------------------------------

def altman_z_score(fin: MerchantFinancials) -> tuple[Optional[float], str, str]:
    """Return (z, variant, zone).

    Variant rule for payment-processor merchants (mostly non-manufacturers):
      - is_private=True  -> Z' (private firm, includes Sales/TA, BV_E/TL)
      - else             -> Z'' (non-manufacturer, no Sales term)

    Z (public manufacturer) is supported in the math but not selected by
    default. Zones follow Altman's published cutoffs per variant.
    Returns (None, variant, "unknown") if required inputs are missing.
    """
    variant = "Z'" if fin.is_private else "Z''"

    ta = fin.total_assets
    tl = fin.total_liabilities
    ca = fin.current_assets
    cl = fin.current_liabilities
    re = fin.retained_earnings
    ebit = fin.ebit_ttm
    sales = fin.sales_ttm
    e = fin.equity_value

    required_common = [ta, ca, cl, re, ebit]
    if any(v is None for v in required_common) or not ta or ta <= 0:
        return None, variant, "unknown"

    wc = ca - cl

    if variant == "Z''":
        if tl is None or tl <= 0 or e is None:
            return None, variant, "unknown"
        z = (6.56 * (wc / ta)
             + 3.26 * (re / ta)
             + 6.72 * (ebit / ta)
             + 1.05 * (e / tl))
        if z > 2.6:
            zone = "safe"
        elif z >= 1.1:
            zone = "gray"
        else:
            zone = "distress"
        return float(z), variant, zone

    if variant == "Z'":
        if tl is None or tl <= 0 or sales is None or e is None:
            return None, variant, "unknown"
        # Z' uses book-value equity. equity_value carries book equity in private mode.
        z = (0.717 * (wc / ta)
             + 0.847 * (re / ta)
             + 3.107 * (ebit / ta)
             + 0.420 * (e / tl)
             + 0.998 * (sales / ta))
        if z > 2.9:
            zone = "safe"
        elif z >= 1.23:
            zone = "gray"
        else:
            zone = "distress"
        return float(z), variant, zone

    return None, variant, "unknown"


def altman_to_pd(z: float, variant: str) -> float:
    """Map Altman Z to 1-year PD via Hillegeist-style logit.

    Hillegeist et al. (2004) argued Altman/Ohlson are inferior to Merton
    but provided calibration data for Altman -> PD via logistic regression
    on bankruptcy outcomes. The illustrative parameters below produce 1-year
    PDs roughly consistent with observed bankruptcy rates by Z-band:
      Z = 1.0  -> ~8%
      Z = 1.81 -> ~3.5% (distress/gray boundary for original Z)
      Z = 2.99 -> ~1.0% (gray/safe boundary)
      Z = 4.0  -> ~0.3%

    Variant adjustment: Z' and Z'' use different threshold scales, so we
    pre-normalize the score to the original-Z scale before applying the
    common logit. (Distress threshold: Z=1.81, Z'=1.23, Z''=1.1.) This is
    a pragmatic choice — the published Hillegeist paper calibrated against
    original Z only. Exact calibration on a current US bankruptcy panel
    would replace the (-1.36, -1.08) intercept/slope below.
    """
    thresholds = {"Z": 1.81, "Z'": 1.23, "Z''": 1.1}
    if variant not in thresholds:
        return float("nan")
    z_normalized = z * (1.81 / thresholds[variant])
    logit = -1.36 - 1.08 * z_normalized
    return 1.0 / (1.0 + math.exp(-logit))


def _scale_pd_to_horizon(pd_1y: Optional[float], T: float) -> Optional[float]:
    """Constant-hazard scale of a 1-year PD to horizon T."""
    if pd_1y is None:
        return None
    pd_1y = max(0.0, min(1.0, pd_1y))
    return 1.0 - (1.0 - pd_1y) ** T


# ---------------------------------------------------------------------------
# Main assessment
# ---------------------------------------------------------------------------

def assess(inputs: ProcessorRiskInputs) -> ProcessorRiskOutput:
    """Score one merchant. Returns a ProcessorRiskOutput.

    Pipeline:
      1) merchant_type -> horizon T (years, months)
      2) augment_F -> base_F, augmented_F
      3) burn add-on -> F_total used in structural models
      4) component PDs: Merton, CG (skip if private), Zmijewski, Altman, Hybrid
      5) blend by leverage and privacy mode; scale 1y models to T
      6) liquidity runway from cash / avg burn
      7) expected loss, reserve adequacy, GREEN/AMBER/RED flag
    """
    fin = inputs.financials
    notes: list[str] = []
    component_pds: dict = {
        "merton": None,
        "creditgrades": None,
        "hybrid": None,
        "zmijewski": None,
        "altman_pd": None,
    }

    # -- horizon
    T = map_merchant_to_T(inputs.merchant_type, inputs.custom_T)
    horizon_months = T * 12.0

    # -- F augmentation
    base_F, augmented_F = augment_F(fin, T=T)

    # -- burn add-on (compute here so we can also report it cleanly)
    fcf_ttm = fin.fcf_ttm
    if fcf_ttm is None and len(fin.last_n_quarterly_fcfs) >= 4:
        fcf_ttm = float(sum(fin.last_n_quarterly_fcfs[:4]))
    if fcf_ttm is None:
        fcf_ttm = 0.0
    burn_add = max(0.0, -fcf_ttm * T)
    F_total = augmented_F + burn_add
    if burn_add > 0:
        notes.append(
            f"Burn add-on of ${burn_add:,.0f} added on top of augmented F "
            f"(FCF TTM = ${fcf_ttm:,.0f}, over T = {T:.2f}y)"
        )

    private_mode = fin.is_private or fin.equity_vol is None

    # -- structural models (only when we have equity_vol and equity_value)
    can_run_structural = (
        not private_mode
        and fin.equity_value is not None
        and fin.equity_value > 0
        and fin.equity_vol is not None
        and fin.equity_vol > 0
    )

    if can_run_structural:
        # Merton: pass F_total as STD with LTD=0 so the default point D == F_total
        # (merton_dd uses D = STD + 0.5*LTD).
        m = merton_dd(
            fin.equity_value, fin.equity_vol,
            STD=F_total, LTD=0.0,
            r=fin.risk_free_rate, T=T,
        )
        if math.isfinite(m["DD"]):
            component_pds["merton"] = float(m["PD"])
        else:
            notes.append("Merton DD undefined (no debt at augmented F); PD set to 0")
            component_pds["merton"] = 0.0

        # CreditGrades: total_debt argument plays the role of debt-per-share basis;
        # pass F_total as the debt magnitude so CG sees the same augmented barrier.
        cg = creditgrades_pd(
            fin.equity_value, fin.equity_vol,
            total_debt=F_total, T=T,
        )
        if "PD" in cg:
            component_pds["creditgrades"] = float(cg["PD"])
        else:
            notes.append("CreditGrades degenerate (zero augmented F); PD set to 0")
            component_pds["creditgrades"] = 0.0
    else:
        notes.append(
            "Structural models (Merton, CreditGrades) skipped: "
            "private merchant or no equity vol"
        )

    # -- Zmijewski (1y accounting PD)
    z_inputs_ok = (
        fin.net_income_continuing_ops is not None
        and fin.total_assets is not None
        and fin.total_liabilities is not None
        and fin.current_assets is not None
        and fin.current_liabilities is not None
    )
    zmij_1y: Optional[float] = None
    if z_inputs_ok:
        z = zmijewski_pd(
            fin.net_income_continuing_ops,
            fin.total_assets,
            fin.total_liabilities,
            fin.current_assets,
            fin.current_liabilities,
        )
        if z is not None:
            zmij_1y = float(z["PD"])
            component_pds["zmijewski"] = _scale_pd_to_horizon(zmij_1y, T)
        else:
            notes.append("Zmijewski not computable (bad total assets)")
    else:
        notes.append("Zmijewski skipped: missing accounting inputs")

    # -- Altman Z -> PD via Hillegeist-style logit calibration
    altman_z, altman_variant, altman_zone = altman_z_score(fin)
    altman_pd_1y: Optional[float] = None
    if altman_z is not None and altman_zone in {"safe", "gray", "distress"}:
        altman_pd_1y = altman_to_pd(altman_z, altman_variant)
        component_pds["altman_pd"] = _scale_pd_to_horizon(altman_pd_1y, T)
        notes.append(
            "Altman->PD via Hillegeist-style logit calibration "
            "(illustrative parameters; exact calibration depends on bankruptcy panel)"
        )
    else:
        notes.append(f"Altman {altman_variant} not computable (missing inputs)")

    # -- Hybrid (only meaningful when we have a Merton + accounting PD)
    if (
        can_run_structural
        and component_pds["merton"] is not None
        and zmij_1y is not None
        and fin.equity_value > 0
    ):
        h = hybrid_pd(
            fin.total_debt,
            fin.equity_value,
            component_pds["merton"],
            zmij_1y,
        )
        if h is not None:
            component_pds["hybrid"] = float(h["pd_hybrid"])

    # -- blended PD selection
    leverage = (fin.total_debt / fin.equity_value) if fin.equity_value > 0 else float("inf")

    if private_mode:
        candidates = [
            component_pds["altman_pd"],
            component_pds["zmijewski"],
        ]
        candidates = [c for c in candidates if c is not None]
        if candidates:
            blended_pd = max(candidates)
            blended_basis = (
                "max(Altman-PD, Zmijewski) — private merchant, structural models unavailable"
            )
        else:
            blended_pd = 0.0
            blended_basis = "no PD computable; defaulted to 0"
            notes.append("No PD components available; blended_pd=0 is not meaningful")
    elif leverage < 0.10 and component_pds["hybrid"] is not None:
        blended_pd = component_pds["hybrid"]
        blended_basis = (
            f"Hybrid PD (low leverage {leverage:.1%} < 10%); "
            "leverage-weighted blend of Merton and Zmijewski"
        )
    else:
        struct_pds = [component_pds["merton"], component_pds["creditgrades"]]
        struct_pds = [p for p in struct_pds if p is not None]
        if struct_pds:
            blended_pd = float(sum(struct_pds) / len(struct_pds))
            blended_basis = (
                f"mean(Merton, CreditGrades) (leverage {leverage:.1%}); "
                "structural models run on augmented F + burn"
            )
        else:
            # last-resort fallback
            fallback = [component_pds["altman_pd"], component_pds["zmijewski"]]
            fallback = [c for c in fallback if c is not None]
            if fallback:
                blended_pd = max(fallback)
                blended_basis = "structural models unavailable; fell back to max(Altman, Zmijewski)"
            else:
                blended_pd = 0.0
                blended_basis = "no PD components available"

    notes.append(
        "1-year PDs (Zmijewski, Altman) scaled to horizon T via constant-hazard: "
        "PD_T = 1 - (1 - PD_1y)^T"
    )

    # -- liquidity runway
    runway_months: Optional[float] = None
    fcf_q = fin.last_n_quarterly_fcfs
    if fin.cash_and_equivalents > 0 and len(fcf_q) >= 4:
        avg_q_fcf = sum(fcf_q[:4]) / 4.0
        avg_annual_fcf = avg_q_fcf * 4.0
        if avg_annual_fcf < 0:
            avg_burn = -avg_annual_fcf
            runway_months = (fin.cash_and_equivalents / avg_burn) * 12.0
        else:
            notes.append("Merchant is cash-generative over last 4 quarters; runway not applicable")
    elif fin.cash_and_equivalents <= 0:
        notes.append("Cash is zero or unknown; runway not computable")
    else:
        notes.append("Fewer than 4 quarterly FCFs; runway not computable")

    # -- exposure & expected loss
    outstanding_exposure = float(inputs.outstanding_exposure)
    reserve_held = float(inputs.reserve_held)
    recovery_rate = float(inputs.recovery_rate)
    expected_chargeback_loss = blended_pd * outstanding_exposure * (1.0 - recovery_rate)

    if expected_chargeback_loss > 0:
        reserve_adequacy_ratio = reserve_held / expected_chargeback_loss
    else:
        reserve_adequacy_ratio = float("inf")

    # -- flag (structural, before chargeback hook)
    runway_short = (runway_months is not None and runway_months < horizon_months)
    runway_very_short = (runway_months is not None and runway_months < 0.5 * horizon_months)

    if reserve_adequacy_ratio < 1.0 or runway_very_short:
        structural_flag = "RED"
    elif reserve_adequacy_ratio < 1.5 or runway_short:
        structural_flag = "AMBER"
    else:
        structural_flag = "GREEN"

    # -- chargeback operational hook (partial leading indicator)
    cb30 = inputs.chargeback_rate_30d
    cb90 = inputs.chargeback_rate_90d
    vamp_thr = inputs.chargeback_threshold_visa_vamp
    cb_trend_ratio: Optional[float] = None
    cb_signals: list[str] = []

    if cb30 is not None and cb90 is not None and cb90 > 0:
        cb_trend_ratio = cb30 / cb90
        if cb_trend_ratio > 1.5:
            cb_signals.append(
                f"Rising chargeback trend: 30d={cb30*100:.2f}% / 90d={cb90*100:.2f}% "
                f"(ratio {cb_trend_ratio:.2f}x > 1.5x)"
            )
    trend_high = cb_trend_ratio is not None and cb_trend_ratio > 1.5
    rate_above_threshold = cb30 is not None and cb30 > vamp_thr
    if rate_above_threshold:
        cb_signals.append(
            f"Chargeback rate above Visa VAMP threshold: "
            f"30d={cb30*100:.2f}% > {vamp_thr*100:.2f}% — network-compliance risk"
        )

    # Augment the flag (never override RED upward)
    flag = structural_flag
    if structural_flag == "GREEN" and (trend_high or rate_above_threshold):
        flag = "AMBER"
        notes.append(
            "Flag downgraded GREEN -> AMBER on chargeback operational signal"
        )
    elif structural_flag == "AMBER" and trend_high and rate_above_threshold:
        flag = "RED"
        notes.append(
            "Flag downgraded AMBER -> RED on both chargeback trend AND VAMP-threshold signals"
        )
    for sig in cb_signals:
        notes.append(sig)

    # -- F augmentation note (helpful context)
    if augmented_F > base_F:
        addl = augmented_F - base_F
        notes.insert(
            0,
            f"Augmented F adds ${addl:,.0f} on top of base debt ${base_F:,.0f} "
            "(deferred rev + customer prepayments + gift cards + current leases + "
            "preferred dividends over T)"
        )

    return ProcessorRiskOutput(
        merchant_ticker=fin.ticker,
        merchant_type=str(inputs.merchant_type),
        horizon_years=T,
        horizon_months=horizon_months,
        base_F=base_F,
        augmented_F=augmented_F,
        component_pds=component_pds,
        blended_pd=float(blended_pd),
        blended_pd_basis=blended_basis,
        liquidity_runway_months=runway_months,
        altman_z=altman_z,
        altman_variant=altman_variant,
        altman_zone=altman_zone,
        outstanding_exposure=outstanding_exposure,
        reserve_held=reserve_held,
        expected_chargeback_loss=float(expected_chargeback_loss),
        reserve_adequacy_ratio=float(reserve_adequacy_ratio),
        flag=flag,
        private_mode=private_mode,
        notes=notes,
        chargeback_rate_30d=cb30,
        chargeback_rate_90d=cb90,
        chargeback_trend_ratio=cb_trend_ratio,
        chargeback_threshold_visa_vamp=vamp_thr if (cb30 is not None or cb90 is not None) else None,
        chargeback_signals_fired=cb_signals,
        structural_flag=structural_flag,
    )


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def _fmt_money(x: float) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return str(x)
    if abs(x) >= 1e9:
        return f"${x/1e9:.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:.1f}K"
    return f"${x:.0f}"


def _fmt_pct(x: Optional[float]) -> str:
    if x is None:
        return "—"
    if isinstance(x, float) and math.isnan(x):
        return "nan"
    return f"{x*100:.2f}%"


def format_report(output: ProcessorRiskOutput) -> str:
    """Ops-team readable single-merchant summary."""
    o = output
    label = o.merchant_ticker if o.merchant_ticker else "(merchant)"
    mode = "PRIVATE" if o.private_mode else "PUBLIC"

    lines: list[str] = []
    lines.append(f"{label} — Processor Credit Risk Assessment")
    lines.append("=" * 40)
    lines.append(f"Merchant type:           {o.merchant_type}")
    lines.append(
        f"Exposure horizon:        {o.horizon_years:.2f} years "
        f"({o.horizon_months:.1f} months)"
    )
    lines.append(f"Mode:                    {mode}")
    lines.append("")
    lines.append("Default barrier:")
    lines.append(f"  Base F (debt):         {_fmt_money(o.base_F)}")
    lines.append(f"  Augmented F:           {_fmt_money(o.augmented_F)}")
    lines.append(
        "  (+ deferred revenue, prepayments, gift cards, leases, preferred divs)"
    )
    lines.append("")
    lines.append("Component PDs (over horizon):")
    lines.append(f"  Merton:                {_fmt_pct(o.component_pds.get('merton'))}")
    lines.append(f"  CreditGrades:          {_fmt_pct(o.component_pds.get('creditgrades'))}")
    lines.append(f"  Hybrid PD:             {_fmt_pct(o.component_pds.get('hybrid'))}")
    lines.append(f"  Zmijewski (scaled):    {_fmt_pct(o.component_pds.get('zmijewski'))}")
    lines.append(f"  Altman->PD (scaled):   {_fmt_pct(o.component_pds.get('altman_pd'))}")
    lines.append("")
    lines.append(f"  Blended PD:            {_fmt_pct(o.blended_pd)}   [{o.blended_pd_basis}]")
    lines.append("")
    if o.liquidity_runway_months is not None:
        signal = ""
        if o.liquidity_runway_months < 0.5 * o.horizon_months:
            signal = "  [WELL BELOW horizon — RED signal]"
        elif o.liquidity_runway_months < o.horizon_months:
            signal = "  [BELOW horizon — AMBER signal]"
        lines.append(
            f"Liquidity runway:        {o.liquidity_runway_months:.1f} months{signal}"
        )
    else:
        lines.append("Liquidity runway:        n/a")
    if o.altman_z is not None:
        lines.append(
            f"Altman {o.altman_variant}:              {o.altman_z:.2f} ({o.altman_zone} zone)"
        )
    else:
        lines.append(f"Altman {o.altman_variant}:              n/a")
    lines.append("")
    lines.append("Exposure & loss:")
    lines.append(f"  Outstanding orders:    {_fmt_money(o.outstanding_exposure)}")
    lines.append(f"  Expected loss:         {_fmt_money(o.expected_chargeback_loss)}")
    lines.append(f"  Reserve held:          {_fmt_money(o.reserve_held)}")
    if math.isfinite(o.reserve_adequacy_ratio):
        lines.append(f"  Reserve adequacy:      {o.reserve_adequacy_ratio:.2f}x")
    else:
        lines.append("  Reserve adequacy:      inf (no expected loss)")
    lines.append("")

    # Chargeback operational hook (only if caller provided rates)
    if o.chargeback_rate_30d is not None or o.chargeback_rate_90d is not None:
        lines.append("Chargeback signals (operational hook):")
        if o.chargeback_rate_30d is not None:
            lines.append(f"  30d rate:              {_fmt_pct(o.chargeback_rate_30d)}")
        if o.chargeback_rate_90d is not None:
            lines.append(f"  90d rate:              {_fmt_pct(o.chargeback_rate_90d)}")
        if o.chargeback_trend_ratio is not None:
            lines.append(f"  Trend ratio (30/90):   {o.chargeback_trend_ratio:.2f}x")
        if o.chargeback_threshold_visa_vamp is not None:
            lines.append(
                f"  Visa VAMP threshold:   {_fmt_pct(o.chargeback_threshold_visa_vamp)}"
            )
        if o.chargeback_signals_fired:
            for s in o.chargeback_signals_fired:
                lines.append(f"  ! {s}")
        else:
            lines.append("  No chargeback signals fired")
        lines.append("")

    reason = {
        "RED": "reserve under expected loss or runway < half horizon",
        "AMBER": "reserve thin (<1.5x) or runway < horizon",
        "GREEN": "reserve >=1.5x expected loss and runway clears horizon",
    }.get(o.flag, "")
    if o.structural_flag is not None and o.structural_flag != o.flag:
        lines.append(
            f"Structural flag:         {o.structural_flag} (pre-chargeback downgrade)"
        )
    lines.append(f"OVERALL FLAG:            {o.flag} — {reason}")
    if o.notes:
        lines.append("Notes:")
        for n in o.notes:
            lines.append(f"  - {n}")
    return "\n".join(lines)
