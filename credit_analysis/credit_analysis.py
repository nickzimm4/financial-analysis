"""Multi-method credit analysis for credit-consulting memos.

Sits on top of the structural credit skill in ../merton_distance_to_default.
Audience: a credit analyst who already has spread financials (from the existing
Excel spread workflow) and needs to produce a 2-3 page credit memo for clients.

Public API:
  analyze(financials)                     -> CreditAnalysisOutput
  fetch_public_company_financials(ticker) -> CompanyFinancials
  altman_z_score(financials)              -> (z, variant, zone)
  ohlson_o_score(financials)              -> (X, PD)
  altman_to_pd_hillegeist(z, variant)     -> PD
  pd_to_sp_rating(pd_1y)                  -> "AAA" .. "C/D"
  pd_to_internal_rating(pd_1y)            -> (1..10, label)
  run_sensitivity(financials, base_out)   -> dict
  run_scenarios(financials)               -> dict
  format_memo(output)                     -> markdown string

Reuses (does not reimplement) from run_all_methods.py:
  merton_dd, zmijewski_pd, hybrid_pd, liquidity_dd, burn_adjusted_barrier,
  op_loss_sensitivity, creditgrades_pd, chs_pd, naive_dd, cds_implied_pd,
  pull_inputs.

Adds Ohlson O-Score (simplified — see ohlson_o_score docstring).

NOT for: payment-processor merchant scoring (use processor_credit_risk),
spreading raw financials (out of scope — user has Excel workflow already).
"""
from __future__ import annotations

import copy
import math
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal, Optional

# Wire the sibling structural-credit skill onto sys.path so this module works
# whether the caller runs from project root or from credit_analysis/.
_SKILL_DIR = Path(__file__).resolve().parent.parent / "merton_distance_to_default"
if str(_SKILL_DIR) not in sys.path:
    sys.path.append(str(_SKILL_DIR))

from run_all_methods import (  # noqa: E402
    merton_dd,
    zmijewski_pd,
    hybrid_pd,
    creditgrades_pd,
    chs_pd,
    naive_dd,
    cds_implied_pd,
    pull_inputs,
    safe_row,
)

from credit_analysis_peer import (
    estimate_private_equity_vol,
    fetch_peer_benchmarks,
    compare_to_peers,
    format_peer_section,
    PeerComparison,
    PeerVolEstimate,
)
from credit_analysis_trends import (
    compute_trend_signals,
    format_trend_section,
    TrendAnalysis,
)
from credit_analysis_extra_models import run_all_extra_models
from credit_analysis_covenants import (
    CovenantInputs, CovenantAnalysis,
    evaluate_covenants, format_covenant_section,
)
from credit_analysis_qualitative import (
    QualitativeFlags, QualitativeAnalysis,
    evaluate_qualitative_flags, format_qualitative_section,
)
from credit_analysis_currency import (
    resolve_currency_info, render_amount, CurrencyInfo,
)
from credit_analysis_rating_check import (
    AgencyRatings, RatingComparison,
    compare_ratings, format_agency_check_section,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class CompanyFinancials:
    """Generic company financials for credit analysis.

    Input format matches what a standard institutional credit spread produces.
    Required fields vary by which methods you want to run; the analyzer will
    skip methods whose required fields are missing and document what was
    skipped in the output.
    """
    company_name: str
    ticker: Optional[str] = None
    as_of_date: Optional[str] = None
    is_private: bool = False
    industry: Optional[str] = None
    sector: Optional[str] = None
    is_manufacturer: bool = False  # affects Altman variant selection

    # Capital structure
    short_term_debt: float = 0.0
    long_term_debt: float = 0.0
    total_debt: float = 0.0          # computed from STD+LTD if 0
    equity_value: float = 0.0         # market cap (public) or book equity (private)
    equity_vol: Optional[float] = None  # annualized; needed for Merton/CG/naive/CHS
    equity_vol_90d: Optional[float] = None  # CHS uses 90d; fallback to equity_vol

    # Income statement (TTM)
    sales_ttm: Optional[float] = None
    ebit_ttm: Optional[float] = None
    ebitda_ttm: Optional[float] = None
    interest_expense_ttm: Optional[float] = None
    net_income_continuing_ops: Optional[float] = None

    # Cash flow
    cash_and_equivalents: float = 0.0
    fcf_ttm: Optional[float] = None
    last_n_quarterly_fcfs: list = field(default_factory=list)

    # Balance sheet
    total_assets: Optional[float] = None
    total_liabilities: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None
    retained_earnings: Optional[float] = None

    # Market signals (optional)
    last_price: Optional[float] = None
    ret_1y: Optional[float] = None  # 1-year equity total return (decimal)
    cds_spread_bps: Optional[float] = None

    # Hyperparams
    risk_free_rate: float = 0.045
    horizon_years: float = 1.0  # standard 1-year credit horizon
    cds_recovery: float = 0.40  # Moody's senior unsecured default

    # Peer plumbing (for private firms — vol proxy + peer benchmarks)
    peer_tickers: list = field(default_factory=list)
    peer_size_adjustment: float = 1.2

    # Multi-period trend signals
    historical_financials: list = field(default_factory=list)
    historical_period_labels: list = field(default_factory=list)

    # Covenant headroom (loan covenant thresholds; private firms with bank debt)
    covenants: Optional[CovenantInputs] = None
    capex_ttm: Optional[float] = None

    # Qualitative flags (auditor / filings signals)
    qualitative_flags: Optional[QualitativeFlags] = None

    # Reporting currency (ISO code). Populated from yfinance.financialCurrency
    # for public tickers; None or "USD" for private / domestic US names.
    currency: Optional[str] = None

    # Caller-supplied agency ratings for sanity-checking the model's
    # sp_equivalent. yfinance does not reliably surface these.
    agency_ratings: Optional[AgencyRatings] = None

    def __post_init__(self):
        if self.total_debt == 0.0 and (self.short_term_debt > 0 or self.long_term_debt > 0):
            self.total_debt = self.short_term_debt + self.long_term_debt

    def copy(self) -> "CompanyFinancials":
        """Deep-copy so perturbations don't mutate the original."""
        return copy.deepcopy(self)


@dataclass
class CreditAnalysisOutput:
    company_name: str
    as_of_date: str
    horizon_years: float

    # Headline
    headline_pd_1y: float
    headline_pd_basis: str
    pd_range_low: float
    pd_range_high: float
    internal_rating: int
    internal_rating_label: str
    sp_equivalent: str

    # Component PDs from every method that ran
    component_pds: dict           # method_name -> PD (float)
    component_notes: dict         # method_name -> brief interpretation
    methods_skipped: dict         # method_name -> reason

    # Accounting scores
    altman_z: Optional[float]
    altman_variant: str
    altman_zone: str
    ohlson_o: Optional[float]
    ohlson_pd: Optional[float]
    zmijewski_x: Optional[float]
    zmijewski_pd: Optional[float]

    # Risk profile
    top_risk_drivers: list
    leverage_ratio: float
    interest_coverage: Optional[float]
    debt_to_ebitda: Optional[float]
    current_ratio: Optional[float]

    # Sensitivity and scenarios
    sensitivity_table: dict
    scenarios: dict

    # Narrative
    executive_summary: str
    methodology_note: str
    limitations: list

    # Metadata
    methods_run: list

    # Optional extensions (private-firm peer plumbing, trends, extra models)
    peer_comparison: Optional[PeerComparison] = None
    peer_vol_estimate: Optional[PeerVolEstimate] = None
    trend_analysis: Optional[TrendAnalysis] = None
    extra_model_results: dict = field(default_factory=dict)
    covenant_analysis: Optional[CovenantAnalysis] = None
    qualitative_analysis: Optional[QualitativeAnalysis] = None

    # Recommendation + methodology narrative (analyst-quality memo additions)
    recommendation_verdict: Optional[str] = None       # Accept | Accept with conditions | Conditional decline | Decline
    recommendation_rationale: Optional[str] = None
    recommendation_conditions: list = field(default_factory=list)
    recommendation_monitoring: dict = field(default_factory=dict)  # {"frequency", "signals", "triggers"}
    information_gaps: list = field(default_factory=list)
    methodology_narrative: Optional[str] = None
    cross_model_interpretation: Optional[str] = None

    # Currency + agency rating cross-check
    currency: Optional[str] = None
    rating_comparison: Optional[RatingComparison] = None


# ---------------------------------------------------------------------------
# Public-ticker convenience helper
# ---------------------------------------------------------------------------

def _fetch_re_and_sales(ticker: str) -> tuple[Optional[float], Optional[float],
                                              Optional[float], Optional[float],
                                              Optional[float], Optional[float]]:
    """Supplemental yfinance fetch for fields pull_inputs doesn't populate.

    Returns (retained_earnings, sales_ttm, ebitda_ttm, interest_expense_ttm,
             ebit_ttm_fallback, ni_continuing_ops).
    pull_inputs covers the structural-model inputs; for a credit memo we
    additionally need RE (Altman), Sales (Altman Z/Z'), EBITDA (debt/EBITDA),
    interest expense (coverage), and continuing-ops NI (Ohlson/Zmijewski).
    """
    try:
        import yfinance as yf
    except ImportError:
        return None, None, None, None, None, None

    try:
        tk = yf.Ticker(ticker)
    except Exception:
        return None, None, None, None, None, None

    bs_q = getattr(tk, "quarterly_balance_sheet", None)
    bs_a = getattr(tk, "balance_sheet", None)
    fin_q = getattr(tk, "quarterly_financials", None)
    fin_a = getattr(tk, "financials", None)

    re_names = ["Retained Earnings", "Retained Earnings Accumulated Deficit"]
    re_val: Optional[float] = None
    for bs in (bs_q, bs_a):
        if bs is None or getattr(bs, "empty", True):
            continue
        s = safe_row(bs, re_names)
        if s is not None and len(s) > 0:
            re_val = float(s.iloc[0])
            break

    sales_ttm: Optional[float] = None
    ebitda_ttm: Optional[float] = None
    interest_exp_ttm: Optional[float] = None
    ebit_ttm: Optional[float] = None
    ni_cont_ttm: Optional[float] = None

    if fin_q is not None and not getattr(fin_q, "empty", True) and fin_q.shape[1] >= 4:
        rev_row = safe_row(fin_q, ["Total Revenue", "Operating Revenue"])
        if rev_row is not None and len(rev_row) >= 4:
            sales_ttm = float(rev_row.iloc[:4].sum())
        ebitda_row = safe_row(fin_q, ["EBITDA", "Normalized EBITDA"])
        if ebitda_row is not None and len(ebitda_row) >= 4:
            ebitda_ttm = float(ebitda_row.iloc[:4].sum())
        ie_row = safe_row(fin_q, ["Interest Expense", "Interest Expense Non Operating"])
        if ie_row is not None and len(ie_row) >= 4:
            interest_exp_ttm = float(ie_row.iloc[:4].sum())
        ebit_row = safe_row(fin_q, ["EBIT", "Operating Income"])
        if ebit_row is not None and len(ebit_row) >= 4:
            ebit_ttm = float(ebit_row.iloc[:4].sum())
        ni_row = safe_row(fin_q,
                          ["Net Income From Continuing Operation Net Minority Interest",
                           "Net Income Continuous Operations",
                           "Net Income From Continuing Operations",
                           "Net Income",
                           "Net Income Common Stockholders"])
        if ni_row is not None and len(ni_row) >= 4:
            ni_cont_ttm = float(ni_row.iloc[:4].sum())

    if sales_ttm is None and fin_a is not None and not getattr(fin_a, "empty", True):
        rev_a = safe_row(fin_a, ["Total Revenue", "Operating Revenue"])
        if rev_a is not None and len(rev_a) > 0:
            sales_ttm = float(rev_a.iloc[0])

    return re_val, sales_ttm, ebitda_ttm, interest_exp_ttm, ebit_ttm, ni_cont_ttm


def fetch_public_company_financials(ticker: str) -> CompanyFinancials:
    """Pull a CompanyFinancials from yfinance for a public ticker.

    Returns a CompanyFinancials with as many fields populated as yfinance
    exposes. Some fields (EBITDA, interest expense, retained earnings) are
    pulled with a supplemental fetch on top of pull_inputs.
    """
    d = pull_inputs(ticker)
    re_val, sales_ttm, ebitda_ttm, ie_ttm, ebit_alt, ni_cont = _fetch_re_and_sales(ticker)

    # Pull yfinance financialCurrency so non-USD listings render correctly.
    financial_currency: Optional[str] = None
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info if ticker else {}
        financial_currency = (info.get("financialCurrency")
                              or info.get("currency")
                              or "USD")
    except Exception:
        financial_currency = "USD"

    return CompanyFinancials(
        company_name=ticker,
        ticker=ticker,
        as_of_date=date.today().isoformat(),
        is_private=False,
        sector=d["sector"],
        industry=d["industry"],
        short_term_debt=d["short_term_debt"],
        long_term_debt=d["long_term_debt"],
        total_debt=d["total_debt"],
        equity_value=d["market_cap"],
        equity_vol=d["sigma_E_252d"],
        equity_vol_90d=d["sigma_E_90d"],
        sales_ttm=sales_ttm,
        ebit_ttm=d["ebit_ttm"] if d["ebit_ttm"] else ebit_alt,
        ebitda_ttm=ebitda_ttm,
        interest_expense_ttm=ie_ttm,
        net_income_continuing_ops=ni_cont if ni_cont is not None else d["ni_ttm"],
        cash_and_equivalents=d["cash"],
        fcf_ttm=d["fcf_ttm"],
        last_n_quarterly_fcfs=list(d["fcf_q"]),
        total_assets=d["total_assets"],
        total_liabilities=d["total_liab"],
        current_assets=d["current_assets"],
        current_liabilities=d["current_liab"],
        retained_earnings=re_val,
        last_price=d["last_price"],
        ret_1y=d["ret_1y"],
        currency=financial_currency,
    )


# ---------------------------------------------------------------------------
# Accounting score helpers
# ---------------------------------------------------------------------------

def altman_z_score(fin: CompanyFinancials) -> tuple[Optional[float], str, str]:
    """Return (z, variant, zone). Variant selection logic:

      - public + is_manufacturer       -> Z (original)
      - public + not is_manufacturer   -> Z'' (non-manufacturer)
      - private + is_manufacturer      -> Z' (private manufacturer)
      - private + not is_manufacturer  -> Z'' (non-manufacturer)
    """
    if fin.is_private and fin.is_manufacturer:
        variant = "Z'"
    elif fin.is_manufacturer:
        variant = "Z"
    else:
        variant = "Z''"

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

    if variant == "Z":
        # Original Z (public manufacturer): uses MVE/TL and Sales/TA
        if tl is None or tl <= 0 or sales is None or e is None:
            return None, variant, "unknown"
        z = (1.2 * (wc / ta)
             + 1.4 * (re / ta)
             + 3.3 * (ebit / ta)
             + 0.6 * (e / tl)
             + 1.0 * (sales / ta))
        if z > 2.99:
            zone = "safe"
        elif z >= 1.81:
            zone = "gray"
        else:
            zone = "distress"
        return float(z), variant, zone

    if variant == "Z'":
        # Private manufacturer: uses BVE/TL and Sales/TA
        if tl is None or tl <= 0 or sales is None or e is None:
            return None, variant, "unknown"
        z = (0.717 * (wc / ta)
             + 0.847 * (re / ta)
             + 3.107 * (ebit / ta)
             + 0.420 * (e / tl)
             + 0.998 * (sales / ta))
        if z > 2.90:
            zone = "safe"
        elif z >= 1.23:
            zone = "gray"
        else:
            zone = "distress"
        return float(z), variant, zone

    # Z'' (non-manufacturer; 4-ratio, no Sales/TA)
    if tl is None or tl <= 0 or e is None:
        return None, variant, "unknown"
    z = (6.56 * (wc / ta)
         + 3.26 * (re / ta)
         + 6.72 * (ebit / ta)
         + 1.05 * (e / tl))
    if z > 2.60:
        zone = "safe"
    elif z >= 1.10:
        zone = "gray"
    else:
        zone = "distress"
    return float(z), variant, zone


def altman_to_pd_hillegeist(z: float, variant: str) -> float:
    """Map Altman Z to 1-year PD via a Hillegeist-style logit calibration.

    Hillegeist et al. (2004) argued accounting-only scores like Altman/Ohlson
    are inferior to Merton but provided calibration data for mapping Z to PD
    via logistic regression on bankruptcy outcomes. The intercept/slope below
    are ILLUSTRATIVE — they reproduce roughly observed 1y default rates by
    Z-band (Z=1 -> ~8%, Z=1.81 -> ~3.5%, Z=2.99 -> ~1%, Z=4 -> ~0.3%) — but
    do not match any single published estimation. Exact calibration on a
    current bankruptcy panel would replace them.

    Variants Z' and Z'' use different threshold scales; the function
    normalizes to the original-Z scale (distress thresholds: Z=1.81,
    Z'=1.23, Z''=1.10) before applying the common logit.
    """
    thresholds = {"Z": 1.81, "Z'": 1.23, "Z''": 1.10}
    if variant not in thresholds:
        return float("nan")
    z_normalized = z * (1.81 / thresholds[variant])
    logit = -1.36 - 1.08 * z_normalized
    return 1.0 / (1.0 + math.exp(-logit))


def ohlson_o_score(fin: CompanyFinancials) -> tuple[Optional[float], Optional[float]]:
    """Compute Ohlson (1980) O-Score and implied 1-year PD.

    Standard Ohlson 9-variable model:
      X = -1.32
          - 0.407 * ln(TA / GNP_deflator)
          + 6.03  * (TL/TA)
          - 1.43  * (WC/TA)
          + 0.0757 * (CL/CA)
          - 1.72  * (1 if TL > TA else 0)
          - 2.37  * (NI/TA)
          - 1.83  * (FFO/TL)
          + 0.285 * (1 if NI < 0 last 2 yrs else 0)
          - 0.521 * (NI_diff / (|NI_t| + |NI_{t-1}|))
      PD = 1 / (1 + exp(-X))

    Simplifications used here (caller can override by providing more history):
      - GNP price-level deflator: fixed at 100 (Ohlson used the 1968 = 100 base
        with annual reset; for current-period work the constant disappears into
        the intercept noise and the term-on-term comparison is what matters).
      - 2-period NI history: defaulted to "1 if NI < 0 else 0" — equivalent to
        assuming current losses are persistent. Honest for a screen; misses
        cyclical names that just had a bad year.
      - NI_diff term: defaulted to 0. Need prior-period NI to compute; not in
        the standard CompanyFinancials.
      - FFO/TL: substituted with FCF/TL. Ohlson's "funds from operations"
        is operating cash flow before working-capital changes — FCF is close
        but adds capex. For a steady-state firm the bias is small; for a
        heavy-capex name FCF will understate FFO and overstate the PD.

    Returns (X, PD). Both None if required inputs are missing.
    """
    ta = fin.total_assets
    tl = fin.total_liabilities
    ca = fin.current_assets
    cl = fin.current_liabilities
    ni = fin.net_income_continuing_ops
    fcf = fin.fcf_ttm

    if ta is None or tl is None or ca is None or cl is None or ni is None:
        return None, None
    if ta <= 0:
        return None, None

    wc = ca - cl
    cl_safe = cl if cl > 0 else 1e-9
    fcf_or_zero = fcf if fcf is not None else 0.0

    gnp_deflator = 100.0  # constant proxy; see docstring

    # 1 if TL > TA (book insolvent), else 0
    oeneg = 1.0 if tl > ta else 0.0
    # 1 if NI < 0; simplification — see docstring
    intwo = 1.0 if ni < 0 else 0.0
    # NI_diff term defaulted to 0 (no prior-period NI in CompanyFinancials)
    chin = 0.0

    x = (-1.32
         - 0.407 * math.log(ta / gnp_deflator)
         + 6.03 * (tl / ta)
         - 1.43 * (wc / ta)
         + 0.0757 * (cl / ca if ca > 0 else 0)
         - 1.72 * oeneg
         - 2.37 * (ni / ta)
         - 1.83 * (fcf_or_zero / tl if tl > 0 else 0)
         + 0.285 * intwo
         - 0.521 * chin)
    pd = 1.0 / (1.0 + math.exp(-x))
    return float(x), float(pd)


# ---------------------------------------------------------------------------
# Rating mappings
# ---------------------------------------------------------------------------

# Thresholds sourced from S&P/Moody's historical default studies; bucketing
# illustrative — actuarial defaults vary year to year and by economy.
_SP_BUCKETS = [
    (0.0002,  "AAA"),
    (0.0005,  "AA+"),
    (0.0008,  "AA"),
    (0.0012,  "AA-"),
    (0.0018,  "A+"),
    (0.0025,  "A"),
    (0.0040,  "A-"),
    (0.0060,  "BBB+"),
    (0.0100,  "BBB"),
    (0.0150,  "BBB-"),
    (0.0250,  "BB+"),
    (0.0450,  "BB"),
    (0.0650,  "BB-"),
    (0.0900,  "B+"),
    (0.1300,  "B"),
    (0.2000,  "B-"),
    (0.3000,  "CCC+"),
    (0.4500,  "CCC"),
    (0.6000,  "CCC-"),
    (0.8000,  "CC"),
]


def pd_to_sp_rating(pd_1y: float) -> str:
    """Map a 1-year PD to an S&P-equivalent rating."""
    if pd_1y is None or (isinstance(pd_1y, float) and math.isnan(pd_1y)):
        return "n/a"
    pd_1y = max(0.0, min(1.0, float(pd_1y)))
    for threshold, rating in _SP_BUCKETS:
        if pd_1y <= threshold:
            return rating
    return "C/D"


_INTERNAL_BUCKETS = [
    (0.0010, 1,  "Highest"),
    (0.0025, 2,  "Very Strong"),
    (0.0075, 3,  "Strong"),
    (0.0200, 4,  "Good"),
    (0.0450, 5,  "Adequate"),
    (0.0900, 6,  "Acceptable"),
    (0.1500, 7,  "Watch"),
    (0.2500, 8,  "Concern"),
    (0.5000, 9,  "Substandard"),
]


def pd_to_internal_rating(pd_1y: float) -> tuple[int, str]:
    """Map a 1-year PD to internal 1-10 rating + label.

      1 Highest        PD <  0.10%
      2 Very Strong    PD <  0.25%
      3 Strong         PD <  0.75%
      4 Good           PD <  2.00%
      5 Adequate       PD <  4.50%
      6 Acceptable     PD <  9.00%
      7 Watch          PD < 15.00%
      8 Concern        PD < 25.00%
      9 Substandard    PD < 50.00%
     10 Distressed     PD >= 50.00%
    """
    if pd_1y is None or (isinstance(pd_1y, float) and math.isnan(pd_1y)):
        return 10, "Distressed"
    pd_1y = max(0.0, min(1.0, float(pd_1y)))
    for threshold, rating, label in _INTERNAL_BUCKETS:
        if pd_1y < threshold:
            return rating, label
    return 10, "Distressed"


# ---------------------------------------------------------------------------
# Risk drivers
# ---------------------------------------------------------------------------

def _fmt_money(x: Optional[float],
                currency_info: Optional[CurrencyInfo] = None) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "n/a" if x is None else str(x)
    # Currency-aware path: when a non-USD CurrencyInfo is supplied, defer to
    # the currency module so the figure renders with the local symbol plus
    # an approximate USD equivalent.
    if currency_info is not None and currency_info.code != "USD":
        return render_amount(x, currency_info, decimals=1)
    if abs(x) >= 1e9:
        return f"${x/1e9:.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:.1f}K"
    return f"${x:.0f}"


def _fmt_pct(x: Optional[float]) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, float) and math.isnan(x):
        return "nan"
    return f"{x*100:.2f}%"


def _compute_top_risk_drivers(fin: CompanyFinancials,
                               currency_info: Optional[CurrencyInfo] = None) -> list:
    """Compute and rank top risk drivers. Returns up to 5, highest severity first.

    Each entry: {"driver": str, "value": str, "explanation": str, "severity": int}
    Severity: 1 = concern, 2 = severe.
    """
    drivers: list = []

    # Leverage (total_debt / EBITDA)
    if fin.ebitda_ttm is not None and fin.ebitda_ttm > 0 and fin.total_debt > 0:
        d_to_e = fin.total_debt / fin.ebitda_ttm
        if d_to_e > 8.0:
            drivers.append({"driver": "Leverage (Debt/EBITDA)",
                            "value": f"{d_to_e:.1f}x",
                            "explanation": "Severe leverage (>8.0x); refinancing risk",
                            "severity": 2})
        elif d_to_e > 6.0:
            drivers.append({"driver": "Leverage (Debt/EBITDA)",
                            "value": f"{d_to_e:.1f}x",
                            "explanation": "Very high leverage (>6.0x); limited debt capacity",
                            "severity": 2})
        elif d_to_e > 4.0:
            drivers.append({"driver": "Leverage (Debt/EBITDA)",
                            "value": f"{d_to_e:.1f}x",
                            "explanation": "Elevated leverage (>4.0x); covenant headroom watchpoint",
                            "severity": 1})

    # Interest coverage
    if fin.ebit_ttm is not None and fin.interest_expense_ttm and fin.interest_expense_ttm > 0:
        icov = fin.ebit_ttm / fin.interest_expense_ttm
        if icov < 1.0:
            drivers.append({"driver": "Interest coverage (EBIT/IntExp)",
                            "value": f"{icov:.2f}x",
                            "explanation": "EBIT does not cover interest expense — severe",
                            "severity": 2})
        elif icov < 1.5:
            drivers.append({"driver": "Interest coverage (EBIT/IntExp)",
                            "value": f"{icov:.2f}x",
                            "explanation": "Thin coverage (<1.5x); vulnerable to earnings shock",
                            "severity": 1})
        elif icov < 3.0:
            drivers.append({"driver": "Interest coverage (EBIT/IntExp)",
                            "value": f"{icov:.2f}x",
                            "explanation": "Modest coverage (<3.0x); standard credit watchpoint",
                            "severity": 1})

    # Liquidity (current ratio)
    if fin.current_assets is not None and fin.current_liabilities and fin.current_liabilities > 0:
        cur = fin.current_assets / fin.current_liabilities
        if cur < 1.0:
            drivers.append({"driver": "Liquidity (current ratio)",
                            "value": f"{cur:.2f}x",
                            "explanation": "Current liabilities exceed current assets — working-capital deficit",
                            "severity": 2})
        elif cur < 1.2:
            drivers.append({"driver": "Liquidity (current ratio)",
                            "value": f"{cur:.2f}x",
                            "explanation": "Thin working-capital cushion (<1.2x)",
                            "severity": 1})

    # Profitability
    if fin.ebitda_ttm is not None and fin.ebitda_ttm < 0:
        drivers.append({"driver": "Profitability (EBITDA)",
                        "value": _fmt_money(fin.ebitda_ttm, currency_info),
                        "explanation": "Negative EBITDA — operating loss before D&A",
                        "severity": 2})
    elif fin.ebit_ttm is not None and fin.ebit_ttm < 0:
        drivers.append({"driver": "Profitability (EBIT)",
                        "value": _fmt_money(fin.ebit_ttm, currency_info),
                        "explanation": "Negative operating income",
                        "severity": 1})

    # Cash flow / runway
    if fin.fcf_ttm is not None:
        if fin.fcf_ttm < 0:
            sev = 1
            note = "Negative free cash flow"
            if fin.cash_and_equivalents > 0 and abs(fin.fcf_ttm) > 0.25 * fin.cash_and_equivalents:
                sev = 2
                note = ("Burn rate is severe — TTM negative FCF exceeds 25% of cash; "
                        "runway < 4 years before raise")
            drivers.append({"driver": "Cash flow (FCF TTM)",
                            "value": _fmt_money(fin.fcf_ttm, currency_info),
                            "explanation": note,
                            "severity": sev})

    # Retained earnings
    if fin.retained_earnings is not None and fin.retained_earnings < 0:
        sev = 1
        note = "Accumulated deficit — historic losses on the balance sheet"
        if fin.total_assets and abs(fin.retained_earnings) > 0.50 * fin.total_assets:
            sev = 2
            note = "Accumulated deficit exceeds 50% of total assets — material capital impairment"
        drivers.append({"driver": "Retained earnings",
                        "value": _fmt_money(fin.retained_earnings, currency_info),
                        "explanation": note,
                        "severity": sev})

    # Equity vol (public)
    if not fin.is_private and fin.equity_vol is not None:
        if fin.equity_vol > 1.0:
            drivers.append({"driver": "Equity volatility (annualized)",
                            "value": f"{fin.equity_vol*100:.0f}%",
                            "explanation": "Vol > 100% — market is pricing extreme uncertainty",
                            "severity": 2})
        elif fin.equity_vol > 0.60:
            drivers.append({"driver": "Equity volatility (annualized)",
                            "value": f"{fin.equity_vol*100:.0f}%",
                            "explanation": "Vol > 60% — market is signaling elevated risk",
                            "severity": 1})

    # 1-year equity return (public)
    if not fin.is_private and fin.ret_1y is not None:
        if fin.ret_1y < -0.50:
            drivers.append({"driver": "1-year equity return",
                            "value": f"{fin.ret_1y*100:+.0f}%",
                            "explanation": "Equity down >50% — market signaling deterioration",
                            "severity": 2})
        elif fin.ret_1y < -0.30:
            drivers.append({"driver": "1-year equity return",
                            "value": f"{fin.ret_1y*100:+.0f}%",
                            "explanation": "Equity down >30% — material drawdown",
                            "severity": 1})

    # Sort by severity descending; stable for ties
    drivers.sort(key=lambda d: -d["severity"])
    return drivers[:5]


# ---------------------------------------------------------------------------
# The main analyzer
# ---------------------------------------------------------------------------

def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _run_components(fin: CompanyFinancials) -> tuple[dict, dict, dict, list]:
    """Run every component method that has its inputs available.

    Returns (component_pds, component_notes, methods_skipped, methods_run).
    PDs are 1-year (or fin.horizon_years for methods that natively parameterize T).
    """
    T = fin.horizon_years
    r = fin.risk_free_rate
    component_pds: dict = {}
    component_notes: dict = {}
    methods_skipped: dict = {}
    methods_run: list = []

    have_structural_inputs = (
        fin.equity_vol is not None and fin.equity_vol > 0
        and fin.equity_value is not None and fin.equity_value > 0
    )

    # ---- Merton DD ----
    if have_structural_inputs:
        m = merton_dd(fin.equity_value, fin.equity_vol,
                      fin.short_term_debt, fin.long_term_debt, r=r, T=T)
        methods_run.append("Merton DD")
        if math.isfinite(m["DD"]):
            component_pds["Merton DD"] = float(m["PD"])
            component_notes["Merton DD"] = f"DD = {m['DD']:.2f}; structural model on KMV barrier"
        else:
            component_pds["Merton DD"] = 0.0
            component_notes["Merton DD"] = "No contractual debt; DD undefined (set to 0)"
    else:
        methods_skipped["Merton DD"] = "requires equity vol and equity value; not available"

    # ---- CreditGrades ----
    if have_structural_inputs and fin.total_debt > 0:
        cg = creditgrades_pd(fin.equity_value, fin.equity_vol, fin.total_debt, T=T)
        methods_run.append("CreditGrades")
        if "PD" in cg and cg.get("PD") is not None:
            component_pds["CreditGrades"] = float(cg["PD"])
            component_notes["CreditGrades"] = (
                "First-passage with stochastic barrier (fat-tail cross-check on Merton)"
            )
        else:
            component_notes["CreditGrades"] = cg.get("note", "degenerate")
    else:
        methods_skipped["CreditGrades"] = (
            "missing equity vol or zero debt; first-passage model degenerate"
        )

    # ---- Bharath-Shumway naive DD ----
    if have_structural_inputs and fin.total_debt > 0 and fin.ret_1y is not None:
        nd = naive_dd(fin.equity_value, fin.equity_vol, fin.total_debt,
                      fin.ret_1y, r=r, T=T)
        methods_run.append("Bharath-Shumway Naive DD")
        if "naive_PD" in nd and not math.isnan(nd.get("naive_PD", float("nan"))):
            component_pds["Bharath-Shumway Naive DD"] = float(nd["naive_PD"])
            component_notes["Bharath-Shumway Naive DD"] = (
                f"Closed-form Merton approx; naive_DD = {nd['naive_DD']:.2f}"
            )
    else:
        methods_skipped["Bharath-Shumway Naive DD"] = (
            "requires equity vol, debt, and 1y equity return"
        )

    # ---- CHS hazard ----
    chs_ready = (
        have_structural_inputs
        and fin.total_liabilities is not None
        and fin.net_income_continuing_ops is not None
        and fin.total_assets is not None
        and fin.last_price is not None
    )
    if chs_ready:
        sigma_for_chs = fin.equity_vol_90d or fin.equity_vol
        chs = chs_pd(fin.equity_value, fin.total_liabilities,
                     fin.net_income_continuing_ops, sigma_for_chs,
                     fin.cash_and_equivalents, fin.total_assets,
                     fin.last_price, exret_avg=0.0, T=T)
        methods_run.append("CHS Hazard")
        if "PD_12m" in chs and not math.isnan(chs.get("PD_12m", float("nan"))):
            pd_chs = chs["PD_T"] if T != 1.0 else chs["PD_12m"]
            component_pds["CHS Hazard"] = float(pd_chs)
            component_notes["CHS Hazard"] = (
                "Campbell-Hilscher-Szilagyi 2008 hazard logit (market + accounting)"
            )
        else:
            component_notes["CHS Hazard"] = chs.get("note", "not computable")
    else:
        methods_skipped["CHS Hazard"] = (
            "requires equity vol, market cap, last price, and accounting inputs"
        )

    # ---- Altman -> PD ----
    z, variant, zone = altman_z_score(fin)
    if z is not None:
        altman_pd_1y = altman_to_pd_hillegeist(z, variant)
        # Scale to horizon T if different from 1y (constant-hazard)
        altman_pd_T = altman_pd_1y if T == 1.0 else 1.0 - (1.0 - altman_pd_1y) ** T
        component_pds["Altman -> PD"] = float(altman_pd_T)
        component_notes["Altman -> PD"] = (
            f"Altman {variant} = {z:.2f} ({zone}); Hillegeist-style PD calibration"
        )
        methods_run.append("Altman -> PD")
    else:
        methods_skipped["Altman -> PD"] = "missing accounting inputs"

    # ---- Zmijewski ----
    if (fin.net_income_continuing_ops is not None and fin.total_assets is not None
            and fin.total_liabilities is not None and fin.current_assets is not None
            and fin.current_liabilities is not None):
        zm = zmijewski_pd(fin.net_income_continuing_ops, fin.total_assets,
                          fin.total_liabilities, fin.current_assets,
                          fin.current_liabilities)
        if zm is not None:
            zm_pd_1y = float(zm["PD"])
            zm_pd_T = zm_pd_1y if T == 1.0 else 1.0 - (1.0 - zm_pd_1y) ** T
            component_pds["Zmijewski"] = zm_pd_T
            component_notes["Zmijewski"] = f"Accounting logit X = {zm['X']:.2f}"
            methods_run.append("Zmijewski")
        else:
            methods_skipped["Zmijewski"] = "total assets <= 0"
    else:
        methods_skipped["Zmijewski"] = "missing accounting inputs"

    # ---- Ohlson ----
    oh_x, oh_pd = ohlson_o_score(fin)
    if oh_pd is not None:
        oh_pd_T = oh_pd if T == 1.0 else 1.0 - (1.0 - oh_pd) ** T
        component_pds["Ohlson"] = float(oh_pd_T)
        component_notes["Ohlson"] = (
            f"Accounting 9-var logit O = {oh_x:.2f} (simplified — see SKILL.md)"
        )
        methods_run.append("Ohlson")
    else:
        methods_skipped["Ohlson"] = "missing accounting inputs"

    # ---- Hybrid PD (low-leverage blend) ----
    if (have_structural_inputs and "Merton DD" in component_pds
            and "Zmijewski" in component_pds and fin.equity_value > 0):
        h = hybrid_pd(fin.total_debt, fin.equity_value,
                      component_pds["Merton DD"],
                      component_pds["Zmijewski"])
        if h is not None:
            component_pds["Hybrid PD"] = float(h["pd_hybrid"])
            component_notes["Hybrid PD"] = (
                f"Leverage-weighted Merton+Zmijewski (w_merton={h['w_merton']:.2f})"
            )
            methods_run.append("Hybrid PD")
    elif not have_structural_inputs:
        methods_skipped["Hybrid PD"] = "structural model unavailable"

    # ---- CDS-implied (informational only — never blended) ----
    if fin.cds_spread_bps is not None:
        cd = cds_implied_pd(fin.cds_spread_bps, fin.cds_recovery, T=T)
        if cd.get("PD") is not None:
            component_pds["CDS-Implied"] = float(cd["PD"])
            component_notes["CDS-Implied"] = (
                f"Risk-neutral PD from spread = {fin.cds_spread_bps:.0f}bps "
                "(reported alongside; NOT blended — different measure)"
            )
            methods_run.append("CDS-Implied")
    else:
        methods_skipped["CDS-Implied"] = "no CDS spread provided"

    return component_pds, component_notes, methods_skipped, methods_run


# Dispersion-aware blend thresholds: when the structural and accounting
# families diverge sharply (wide range AND accounting >> structural), the
# pure structural mean overstates credit quality. Blend 50/50 instead.
_DISPERSION_PP_THRESHOLD = 0.10   # 10 percentage points
_ACCT_TO_STRUCT_RATIO_THRESHOLD = 5.0


def _blend_headline(component_pds: dict, fin: CompanyFinancials) -> tuple[float, str]:
    """Pick headline PD from the component PDs.

    Logic:
      - private: max(Altman->PD, Zmijewski, Ohlson) — accounting-only, conservative
      - public + lev < 10%: Hybrid PD if available, else mean of all (ex-CDS)
      - public + lev >= 10%: mean(Merton, CreditGrades) + CHS if available,
        EXCEPT when accounting family signals materially worse credit than
        structural (wide dispersion + acct >> struct) — then 50/50 blend
    CDS-Implied is NEVER blended (risk-neutral vs physical).
    """
    cds_excluded = {k: v for k, v in component_pds.items() if k != "CDS-Implied"}

    if fin.is_private or fin.equity_vol is None:
        keys = ("Altman -> PD", "Zmijewski", "Ohlson",
                "beaver", "springate", "fulmer", "grover")
        candidates = [component_pds.get(m) for m in keys]
        candidates = [c for c in candidates if c is not None]
        if candidates:
            return float(max(candidates)), (
                "max(Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover) "
                "— private firm; structural methods unavailable"
            )
        return 0.0, "no methods produced a PD"

    leverage = (fin.total_debt / fin.equity_value) if fin.equity_value > 0 else float("inf")

    if leverage < 0.10 and "Hybrid PD" in component_pds:
        return float(component_pds["Hybrid PD"]), (
            f"Hybrid PD (low leverage {leverage:.1%} < 10%); leverage-weighted "
            "blend of Merton + Zmijewski"
        )

    structural = []
    parts = []
    if "Merton DD" in component_pds:
        structural.append(component_pds["Merton DD"])
        parts.append("Merton")
    if "CreditGrades" in component_pds:
        structural.append(component_pds["CreditGrades"])
        parts.append("CreditGrades")
    if "CHS Hazard" in component_pds:
        structural.append(component_pds["CHS Hazard"])
        parts.append("CHS")

    if structural:
        structural_mean = sum(structural) / len(structural)

        # Accounting family mean for dispersion check
        acct_keys = ("Altman -> PD", "Zmijewski", "Ohlson",
                     "beaver", "springate", "fulmer", "grover")
        acct_vals = [component_pds.get(k) for k in acct_keys]
        acct_vals = [v for v in acct_vals if v is not None]

        if acct_vals:
            accounting_mean = sum(acct_vals) / len(acct_vals)
            all_vals = list(cds_excluded.values())
            dispersion_pp = max(all_vals) - min(all_vals)
            acct_to_struct_ratio = accounting_mean / max(structural_mean, 0.001)

            if (dispersion_pp >= _DISPERSION_PP_THRESHOLD
                    and acct_to_struct_ratio >= _ACCT_TO_STRUCT_RATIO_THRESHOLD):
                blended = 0.5 * structural_mean + 0.5 * accounting_mean
                return float(blended), (
                    f"dispersion-aware blend: 50% structural mean + 50% accounting mean "
                    f"— wide cross-model dispersion ({dispersion_pp*100:.1f}pp range, "
                    f"accounting {acct_to_struct_ratio:.1f}x structural) suggests "
                    f"forward-looking market value is overstating credit quality vs. "
                    f"accounting fundamentals"
                )

        return float(structural_mean), (
            f"mean({', '.join(parts)}); structural + hazard models on public name"
        )

    # Fallback: accounting only
    candidates = [component_pds.get(m) for m in
                  ("Altman -> PD", "Zmijewski", "Ohlson")]
    candidates = [c for c in candidates if c is not None]
    if candidates:
        return float(max(candidates)), (
            "max(Altman->PD, Zmijewski, Ohlson) — structural models unavailable"
        )
    return 0.0, "no methods produced a PD"


def _build_executive_summary(fin: CompanyFinancials, pd: float,
                              internal_rating: int, label: str,
                              sp: str, top_drivers: list) -> str:
    """Compose a 2-3 sentence narrative for the exec summary."""
    parts = []
    if fin.industry or fin.sector:
        descriptor = " / ".join([x for x in (fin.sector, fin.industry) if x])
        parts.append(f"{fin.company_name} operates in {descriptor}.")
    if top_drivers:
        d0 = top_drivers[0]
        parts.append(
            f"Headline 1-year PD of {pd*100:.2f}% maps to an internal rating of "
            f"{internal_rating}/10 ({label}), S&P-equivalent {sp}. "
            f"The dominant driver is {d0['driver'].lower()} ({d0['value']})."
        )
    else:
        parts.append(
            f"Headline 1-year PD of {pd*100:.2f}% maps to an internal rating of "
            f"{internal_rating}/10 ({label}), S&P-equivalent {sp}. "
            "No risk drivers fired above the concern threshold."
        )
    return " ".join(parts)


def _build_methodology_note(component_pds: dict, methods_skipped: dict,
                             fin: CompanyFinancials,
                             extra_results: Optional[dict] = None) -> str:
    ran = ", ".join(sorted(component_pds.keys()))
    parts = [f"Methods that produced a PD: {ran}."]
    if methods_skipped:
        skipped = "; ".join(f"{m} ({why})" for m, why in methods_skipped.items())
        parts.append(f"Skipped: {skipped}.")
    if fin.is_private:
        parts.append(
            "Private-company mode: traded equity vol unavailable by default — "
            "headline is the conservative max of accounting-only PDs. When a "
            "peer basket is supplied, equity vol is proxied from peer median "
            "and structural methods are unlocked."
        )
    if extra_results and any(r.pd_estimate is not None
                              for r in extra_results.values()):
        parts.append(
            "Beaver/Springate/Fulmer/Grover PDs are zone-based illustrative "
            "defaults (safe/gray/distress buckets), not logit-calibrated."
        )
    if "CDS-Implied" in component_pds:
        parts.append(
            "CDS-implied PD is risk-neutral (priced under Q with risk premia "
            "baked in) and is reported alongside but NEVER blended into the "
            "headline. Typically 2-5x the physical PD."
        )
    return " ".join(parts)


def _build_limitations(fin: CompanyFinancials, methods_run: list) -> list:
    lims = []
    if fin.is_private:
        lims.append(
            "Private firm — no market-implied signal; the headline is "
            "anchored on accounting ratios alone, which are historical and "
            "can lag operational deterioration."
        )
    if any(nm in methods_run for nm in ("beaver", "springate", "fulmer", "grover")):
        lims.append(
            "Extra accounting models (Beaver/Springate/Fulmer/Grover) use "
            "zone-based illustrative PDs; use the zone and score as the "
            "primary read, not the PD."
        )
    if "Ohlson" in methods_run:
        lims.append(
            "Ohlson O-Score uses simplified inputs (FCF as FFO proxy; "
            "single-period NI history; GNP deflator fixed). Treat as ordinal."
        )
    if "Altman -> PD" in methods_run:
        lims.append(
            "Altman -> PD via illustrative Hillegeist-style calibration. "
            "PD band is approximate; the Altman zone/score itself is the "
            "more defensible read."
        )
    lims.append(
        "PDs scaled across horizons via constant-hazard P(default by T) = "
        "1 - (1 - PD_1y)^T; assumes hazard rate stable across the year."
    )
    lims.append(
        "Sensitivity analysis assumes operating-leverage proportionality "
        "(revenue scaling moves EBIT/EBITDA at the SAME margin). For names "
        "with significant fixed costs this understates margin compression."
    )
    if fin.cds_spread_bps is not None:
        lims.append(
            "CDS-implied PD is reported but excluded from the blended "
            "headline (risk-neutral vs physical measure mismatch)."
        )
    return lims


# ---------------------------------------------------------------------------
# Methodology narrative + recommendation builders
# ---------------------------------------------------------------------------

_METHODOLOGY_FIXED = """We assessed credit risk through **three complementary lenses**, each capturing
something the others miss. No single model is sufficient for a credit
decision; the convergence (or divergence) across them is the read.

**Structural credit models** (market-implied) — derive default probability
from the volatility and current value of equity, treating equity as a call
option on enterprise value with strike = face value of debt. They incorporate
the market's forward-looking view of asset value and risk.
- *Merton DD (1974)*: the seminal KMV-style structural model. Strongest for
  moderate-to-high leverage public firms with liquid equity.
- *CreditGrades (2002)*: extends Merton with a stochastic default barrier;
  produces fatter tails for short-horizon default events.
- *Bharath-Shumway naive DD (2008)*: closed-form approximation to Merton;
  empirically as predictive as the iterative solve, sometimes more.
- *Campbell-Hilscher-Szilagyi 2008*: hazard-rate logit combining market and
  accounting variables (vol, returns, market cap, ROA, leverage, cash, M/B,
  price).

**Accounting-based models** (financial-statement-driven) — derive default
probability from financial-statement ratios calibrated against historical
bankruptcy outcomes. Work for private firms where market data is unavailable.
- *Altman Z (1968)*: 5-variable discriminant score; the most widely-recognized
  bankruptcy predictor. We use the Hillegeist (2004) logit calibration to map
  Z to a PD band.
- *Zmijewski X (1984)*: logit regression on ROA, leverage, liquidity;
  produces PD on [0, 1] directly. Conservative on leverage.
- *Ohlson O (1980)*: 9-variable logit, original "O-score." We use a
  simplified form (single-period inputs, FCF as FFO proxy).
- *Beaver (1966)*: univariate CFO/TL — the original bankruptcy ratio,
  surprisingly predictive 5 years out.
- *Springate (1978), Fulmer (1984), Grover (2001)*: variant accounting
  scores; Fulmer was calibrated specifically for smaller firms (~$5M-$50M
  sales), most relevant for typical private/middle-market analysis.

**Market-implied (when CDS available)** — pure market-data signals.
- *CDS-implied PD*: from the credit triangle approximation. Risk-neutral PD,
  not actuarial; typically 2-5x larger than actuarial PD due to embedded
  risk premium.

A **blended headline PD** is selected based on the firm's profile:
- Public + low leverage (< 10% debt/equity): Hybrid PD (capital-structure-weighted Merton+Zmijewski)
- Public + moderate-to-high leverage: mean of Merton + CreditGrades + CHS
- Private: max of available accounting PDs (conservative)"""


_HOW_TO_READ_SECTION = """**Probability of Default (PD)** is our estimated probability that this credit experiences a credit event — missed debt service, bankruptcy filing, or material restructuring — within the next 12 months. A 46% PD does NOT mean "this company will default with 46% certainty." It means: across a population of credits with these financial characteristics, historical default frequency was roughly 46 of 100 within a year. It's a frequency calibrated against bankruptcy panels, not a fate.

Two flavors exist. **Actuarial PD** is the observed historical default rate among similar credits (what the accounting models in this memo produce — Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover). **Risk-neutral PD** is the default probability priced into bond/CDS spreads; it embeds a risk premium and typically reads 2-5x the actuarial figure (what the structural models produce — Merton, CreditGrades, CHS, naive DD, CDS-implied). The blended headline mixes these by design; treat it as a band, not a point.

**Internal Rating (1-10)** is a 10-tier scale derived from the blended PD. Tier 1 = highest quality (PD < 0.1%); tier 10 = distressed (PD >= 50%). Tiers 1-5 map to investment-grade S&P equivalents (AAA-BBB); 6-7 to crossover/sub-IG (BB-B); 8-10 to deep speculative/distressed (B-C). The rating tier drives the default recommendation tier — Accept, Accept with conditions, Conditional decline, or Decline — though specific risk drivers (covenant breaches, going concern, trend deterioration) override the default verdict where warranted.

**S&P Equivalent** is a standard S&P rating (AAA through C/D) backed out from the blended PD via historical S&P default-rate-by-rating tables. It's provided for external comparability; most credit committees and counterparty-risk frameworks are denominated in S&P-style ratings. Not an opinion of S&P — a translation.

**Headline Blend** — we don't pick one model; we blend the most relevant family based on the firm's profile:
- *Public, low-leverage* (debt/equity < 10%): Hybrid PD = capital-structure-weighted average of Merton and Zmijewski. The market view dominates when debt is small relative to equity; the accounting view contributes more as leverage rises.
- *Public, moderate-to-high leverage*: simple average of Merton + CreditGrades + CHS — three structural views, less dependent on any single model's assumptions.
- *Private*: maximum of available accounting PDs (Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover). Conservative choice — we take the most pessimistic read since private credits have less signal than public.

**PD Range Across Methods** is the spread between the lowest and highest model output. Wide dispersion is informative: it tells you the rating is unstable and which lens (structural vs accounting) deserves more weight given what you observe.

**Sensitivity Analysis** re-runs the headline model with one variable perturbed (revenue +/-10%, EBIT margin +/-200 bps, total debt +/-20%), holding everything else constant. Shows fragility to single-variable shocks. A rating that holds across all perturbations is robust; one that swings is fragile to that variable.

**Scenario Analysis** is multi-variable combined stress, calibrated to historical downturn severity. "Mild stress" approximates a typical recession (rev -5%, margin -100 bps, cash -10%); "Severe stress" approximates a deeper recession or sector dislocation (rev -15%, margin -300 bps, cash -25%, refi cost +20%). Compare base PD to severe PD to size the downside."""


def _build_methodology_narrative(fin: CompanyFinancials, component_pds: dict,
                                  methods_run: list, methods_skipped: dict) -> str:
    """Return the fixed pedagogical methodology paragraph plus a one-line
    summary of what ran for this credit. The fixed body is shared across all
    memos by design (saves regeneration; per-model interpretations sit in the
    table)."""
    parts = [_METHODOLOGY_FIXED, ""]
    ran = sorted(component_pds.keys())
    if ran:
        parts.append(f"**Ran for this credit**: {', '.join(ran)}.")
    if methods_skipped:
        skipped_short = ", ".join(sorted(methods_skipped.keys()))
        parts.append(f"**Skipped (inputs unavailable)**: {skipped_short}.")
    if fin.is_private:
        parts.append(
            "Private-company mode — structural lens runs only when peers "
            "are supplied; headline anchors on the accounting lens."
        )
    if "CDS-Implied" in component_pds:
        parts.append(
            "CDS-implied PD is reported alongside but NEVER blended into the "
            "headline — it is a risk-neutral measure, not the physical PD "
            "the rest of the methods produce."
        )
    return "\n".join(parts)


_STRUCTURAL_METHOD_SET = frozenset({
    "Merton DD", "CreditGrades", "Bharath-Shumway Naive DD",
    "CHS Hazard", "Hybrid PD",
})
_ACCOUNTING_METHOD_SET = frozenset({
    "Altman -> PD", "Zmijewski", "Ohlson",
    "beaver", "springate", "fulmer", "grover",
})


def _build_cross_model_interpretation(component_pds: dict, methods_run: list,
                                       headline_basis: str = "") -> str:
    """Synthesize the cross-model picture in 2-4 sentences.

    Rule-based: tight convergence vs modest dispersion vs large dispersion;
    structural-vs-accounting divergence directionality is called out.
    If the headline used the dispersion-aware blend, append a note so the
    paragraph doesn't contradict the headline.
    """
    dispersion_blend_used = "dispersion-aware blend" in headline_basis
    suffix = (" Headline reflects this — using dispersion-aware blend rather "
              "than pure structural mean.") if dispersion_blend_used else ""

    pds = {k: v for k, v in component_pds.items() if k != "CDS-Implied"}
    if len(pds) < 2:
        return ("Only one method produced a PD for this credit; no cross-model "
                "triangulation is available. Treat the headline as a point "
                "estimate, not a band.")

    lo = min(pds.values())
    hi = max(pds.values())
    spread = hi - lo

    structural_vals = [v for k, v in pds.items() if k in _STRUCTURAL_METHOD_SET]
    accounting_vals = [v for k, v in pds.items() if k in _ACCOUNTING_METHOD_SET]
    s_avg = sum(structural_vals) / len(structural_vals) if structural_vals else None
    a_avg = sum(accounting_vals) / len(accounting_vals) if accounting_vals else None

    mid_pct = ((lo + hi) / 2) * 100

    if spread < 0.02:
        return (f"Models converge tightly at ~{mid_pct:.2f}% PD (range "
                f"{lo*100:.2f}%-{hi*100:.2f}%); high confidence in the "
                f"credit read.") + suffix

    if spread <= 0.10:
        if s_avg is not None and a_avg is not None and abs(s_avg - a_avg) > 0.01:
            if s_avg > a_avg:
                bridge = ("market signaling stronger distress than financials "
                          "suggest, possibly forward-looking deterioration not "
                          "yet in the spread")
            else:
                bridge = ("financial statements showing weakness the market "
                          "hasn't yet priced, common in early-distress private "
                          "cases")
            direction = "structural-over-accounting" if s_avg > a_avg else "accounting-over-structural"
            return (f"Modest dispersion across methods (range "
                    f"{lo*100:.2f}%-{hi*100:.2f}%). Structural and accounting "
                    f"models broadly agree; the {direction} divergence reflects "
                    f"{bridge}.") + suffix
        return (f"Modest dispersion across methods (range "
                f"{lo*100:.2f}%-{hi*100:.2f}%); structural and accounting "
                f"families are roughly aligned. Triangulated read is the "
                f"average — methods are corroborating, not contradicting.") + suffix

    # Large dispersion (>10pp)
    if s_avg is not None and a_avg is not None:
        if s_avg > a_avg:
            narrative = ("Market view materially more bearish than financial "
                         "statements — typical of a late-cycle re-rating where "
                         "equity vol has spiked ahead of reported deterioration. "
                         "Recommend giving more weight to the structural family "
                         "as the leading indicator.")
            family_pref = "structural"
            reason = "it reflects forward-looking market repricing"
        else:
            narrative = ("Accounting statements signal deeper distress than the "
                         "market spread — typical of private/illiquid names or "
                         "stale equity vol. Recommend giving more weight to the "
                         "accounting family as the better-anchored estimate.")
            family_pref = "accounting"
            reason = "the structural reading depends on a potentially stale or noisy vol input"
        return (f"Large dispersion ({lo*100:.2f}%-{hi*100:.2f}%; "
                f"structural avg {s_avg*100:.2f}% vs accounting avg "
                f"{a_avg*100:.2f}%) — meaningful disagreement. {narrative} "
                f"Lean on the {family_pref} read given {reason}.") + suffix
    return (f"Large dispersion ({lo*100:.2f}%-{hi*100:.2f}%) across methods. "
            f"Headline is best read as a band, not a point — the underlying "
            f"models disagree on the magnitude of distress.") + suffix


def _has_driver(drivers: list, keywords: tuple) -> bool:
    """True if any driver dict's `driver` field contains any of the keywords (case-insensitive)."""
    for d in drivers:
        text = str(d.get("driver", "")).lower() + " " + str(d.get("explanation", "")).lower()
        for kw in keywords:
            if kw in text:
                return True
    return False


_VERDICT_BY_RATING = {
    1: ("Accept", ["Standard terms"], {"frequency": "Annual review"}),
    2: ("Accept", ["Standard terms"], {"frequency": "Annual review"}),
    3: ("Accept", ["Standard terms"], {"frequency": "Annual review"}),
    4: ("Accept",
        ["Standard terms",
         "Consider personal guarantee for private mid-market borrowers"],
        {"frequency": "Semi-annual review"}),
    5: ("Accept",
        ["Standard terms",
         "Consider personal guarantee for private mid-market borrowers"],
        {"frequency": "Semi-annual review"}),
    6: ("Accept with conditions",
        ["Enhanced reserves (1.5x expected loss)",
         "Financial covenants: Debt/EBITDA and interest-coverage minimums",
         "Quarterly financial reporting"],
        {"frequency": "Quarterly review"}),
    7: ("Accept with conditions",
        ["Reserves at 2x expected loss",
         "Tight covenants with cushion < 25%",
         "Quarterly financial reporting",
         "Cap on dividends and distributions"],
        {"frequency": "Quarterly review; covenant-test-triggered re-rating"}),
    8: ("Conditional decline",
        ["Decline unless parent/personal guarantee provided",
         "Secured collateral required",
         "Accelerated amortization schedule",
         "Monthly financial reporting"],
        {"frequency": "Monthly review"}),
    9: ("Decline",
        ["If commercially required: full collateral coverage",
         "Third-party credit enhancement (parent, sponsor, LOC)",
         "Distressed-tier pricing"],
        {"frequency": "Continuous; covenant test on every borrowing"}),
    10: ("Decline",
         ["If commercially required: full collateral coverage",
          "Third-party credit enhancement (parent, sponsor, LOC)",
          "Distressed-tier pricing"],
         {"frequency": "Continuous; covenant test on every borrowing"}),
}


def _build_recommendation(fin: CompanyFinancials,
                           output: CreditAnalysisOutput) -> tuple[str, str, list, dict]:
    """Compose verdict, rationale, conditions, and monitoring from rating + drivers.

    Returns (verdict, rationale, conditions, monitoring).
    """
    rating = output.internal_rating
    verdict, conditions, monitoring_base = _VERDICT_BY_RATING.get(
        rating, _VERDICT_BY_RATING[10])
    conditions = list(conditions)  # copy so caller can append
    monitoring: dict = dict(monitoring_base)

    drivers = output.top_risk_drivers or []
    drv_names_lower = [d["driver"].lower() for d in drivers]

    # Identify special-case driver families. Trend-derived drivers come from
    # credit_analysis_trends and use a known closed label set — check by exact
    # driver-name match (avoiding false positives like "deterioration" in
    # unrelated explanation text).
    has_trend = (
        output.trend_analysis is not None
        and bool(output.trend_analysis.flagged_drivers)
    )
    has_covenant_breach = (
        output.covenant_analysis is not None
        and any(s.severity == "breach"
                for s in output.covenant_analysis.statuses)
    )
    has_qualitative_severe = (
        output.qualitative_analysis is not None
        and any(d["severity"] == 2
                for d in output.qualitative_analysis.severity_drivers)
    )

    # Build monitoring signals from drivers
    signals: list = []
    triggers: list = []
    if _has_driver(drivers, ("leverage", "debt/ebitda")):
        signals.append("Debt/EBITDA and total-debt level monthly")
        triggers.append("Debt/EBITDA increase >0.5x quarter-over-quarter")
    if _has_driver(drivers, ("coverage", "interest")):
        signals.append("Interest coverage (EBIT/IntExp)")
        triggers.append("Interest coverage falls below 1.5x")
    if _has_driver(drivers, ("liquidity", "current ratio")):
        signals.append("Current ratio and unrestricted cash balance")
        triggers.append("Current ratio crosses below 1.0x")
    if _has_driver(drivers, ("profitability", "ebit", "ebitda")):
        signals.append("EBIT/EBITDA margin trajectory")
        triggers.append("EBITDA margin contracts >200bps QoQ")
    if _has_driver(drivers, ("cash flow", "fcf")):
        signals.append("Trailing-quarter FCF and runway in months")
        triggers.append("FCF turns negative for 2 consecutive quarters")
    if _has_driver(drivers, ("equity vol", "1-year equity return")):
        signals.append("Equity vol, 1y return, and CDS/bond spread if traded")
        triggers.append("Equity vol >80% or 1y return below -50%")
    if _has_driver(drivers, ("peer gap",)):
        signals.append("Subject ratios vs peer-median benchmarks (refresh quarterly)")
    if has_trend:
        signals.append("Period-over-period trend slope on revenue, margin, FCF")
        triggers.append("Two-period continued deterioration in any tracked metric")
    if has_covenant_breach:
        signals.append("Covenant compliance test on every reporting date")
        triggers.append("Any new covenant breach or waiver request")
    if has_qualitative_severe:
        signals.append("Auditor commentary and ICFR disclosures")
        triggers.append("Going-concern note, restatement, or auditor change")

    # De-dup while preserving order
    seen = set()
    signals = [s for s in signals if not (s in seen or seen.add(s))]
    seen.clear()
    triggers = [t for t in triggers if not (t in seen or seen.add(t))]

    if not signals:
        signals = ["Refresh full credit memo; key ratios at next reporting date"]
    if not triggers:
        triggers = ["Material adverse change in financials, control, or audit opinion"]

    monitoring["signals"] = signals
    monitoring["triggers"] = triggers

    # Mitigants (positive signals worth naming explicitly)
    mitigants: list = []
    if fin.cash_and_equivalents and fin.total_debt and fin.total_debt > 0:
        if fin.cash_and_equivalents > 0.30 * fin.total_debt:
            mitigants.append("material cash buffer relative to debt")
    if fin.fcf_ttm is not None and fin.fcf_ttm > 0 and fin.total_debt > 0:
        if fin.fcf_ttm > 0.10 * fin.total_debt:
            mitigants.append("positive FCF self-funds amortization")
    if (fin.retained_earnings is not None and fin.retained_earnings > 0
            and fin.total_assets and fin.retained_earnings > 0.20 * fin.total_assets):
        mitigants.append("substantial retained-earnings base")

    # Rationale composition
    rationale_parts = []
    rationale_parts.append(
        f"{verdict} reflects internal rating {rating}/10 "
        f"({output.internal_rating_label}) and S&P-equivalent "
        f"{output.sp_equivalent}."
    )
    if drivers:
        top = [d["driver"] for d in drivers[:2]]
        if len(top) == 1:
            rationale_parts.append(f"Dominant risk is {top[0].lower()}.")
        else:
            rationale_parts.append(
                f"Dominant risks are {top[0].lower()} and {top[1].lower()}."
            )
    if mitigants:
        rationale_parts.append("Partially mitigated by " + " and ".join(mitigants) + ".")
    if has_trend:
        rationale_parts.append(
            "Trend trajectory is negative — recommend pulling reporting "
            "cadence forward of the default schedule."
        )
    if has_covenant_breach:
        rationale_parts.append(
            "Existing covenant breaches suggest restructuring discussions "
            "imminent; immediate triage required."
        )
        # Tighten monitoring frequency if breach is present
        monitoring["frequency"] = "Continuous; covenant-test-driven"
    if has_qualitative_severe:
        rationale_parts.append(
            "Auditor qualitative flag warrants caution beyond what the "
            "headline rating suggests."
        )

    rationale = " ".join(rationale_parts)
    return verdict, rationale, conditions, monitoring


def _build_information_gaps(fin: CompanyFinancials,
                             output: CreditAnalysisOutput) -> list:
    """List items the analyst should procure or verify before final commitment."""
    gaps: list = []

    # Altman skipped due to missing RE
    if fin.retained_earnings is None and "Altman -> PD" not in output.component_pds:
        gaps.append(
            "Retained earnings (Altman Z currently skipped — RE not on file)"
        )

    # Private with no peers and no equity vol — structural fully unavailable
    if (fin.is_private and not fin.peer_tickers
            and fin.equity_vol is None):
        gaps.append(
            "Peer-ticker basket for structural sigma_E proxy (3+ public comparables)"
        )

    # Structural family skipped entirely on a non-private name
    structural_skipped = any(m in output.methods_skipped
                              for m in ("Merton DD", "CreditGrades", "CHS Hazard"))
    if structural_skipped and not fin.is_private:
        gaps.append(
            "Confirm whether market data (equity vol, market cap, last price) "
            "can be sourced to unlock the structural lens"
        )

    if output.covenant_analysis is None:
        gaps.append("Loan agreement / covenant schedule")

    if output.qualitative_analysis is None:
        gaps.append(
            "Auditor opinion status (clean vs qualified) and ICFR / "
            "material-weakness disclosures"
        )

    if not fin.historical_financials:
        gaps.append(
            "3-5 years of prior-period financials for multi-period trend analysis"
        )

    if fin.cds_spread_bps is None and not fin.is_private:
        gaps.append("CDS spread or comparable bond yield for a market-implied cross-check")

    return gaps


def analyze(financials: CompanyFinancials, _recursing: bool = False) -> CreditAnalysisOutput:
    """Run all available methods and produce a CreditAnalysisOutput.

    _recursing: internal flag set when called from run_sensitivity / run_scenarios
    so we skip sensitivity/scenario re-runs and avoid infinite loops.
    """
    notes_extra: list = []
    peer_vol_est: Optional[PeerVolEstimate] = None

    # Resolve currency info early so risk-driver formatting picks up the
    # local symbol + USD equivalent for non-USD listings. Skip when
    # recursing (sensitivity passes) to avoid repeated FX lookups.
    currency_info: Optional[CurrencyInfo] = None
    if not _recursing:
        currency_info = resolve_currency_info(financials.ticker, financials.currency)

    # Peer-derived equity vol for private firms (unlocks Merton/CG/CHS/naive)
    if (financials.is_private and financials.peer_tickers
            and financials.equity_vol is None):
        peer_vol_est = estimate_private_equity_vol(
            financials.peer_tickers,
            size_adjustment=financials.peer_size_adjustment,
        )
        if peer_vol_est.median_vol is not None:
            financials = financials.copy()
            financials.equity_vol = peer_vol_est.median_vol
            financials.equity_vol_90d = peer_vol_est.median_vol
            notes_extra.append(
                f"Equity vol proxied from {peer_vol_est.peer_count} peers "
                f"(size-adjusted {peer_vol_est.size_adjustment:.2f}x): "
                f"{peer_vol_est.median_vol:.1%}"
            )

    component_pds, component_notes, methods_skipped, methods_run = _run_components(financials)

    # Extra accounting models (Beaver, Springate, Fulmer, Grover); blended only
    # when private. Always retained on the output for memo display.
    extra = run_all_extra_models(financials)
    if financials.is_private:
        for nm, r in extra.items():
            if r.pd_estimate is not None:
                component_pds[nm] = r.pd_estimate
                component_notes[nm] = r.interpretation
                methods_run.append(nm)

    blended, basis = _blend_headline(component_pds, financials)

    # Range across components (ex-CDS, which is in a different measure)
    range_pds = [v for k, v in component_pds.items() if k != "CDS-Implied"]
    if range_pds:
        pd_low = min(range_pds)
        pd_high = max(range_pds)
    else:
        pd_low = blended
        pd_high = blended

    internal_rating, internal_label = pd_to_internal_rating(blended)
    sp = pd_to_sp_rating(blended)

    z, variant, zone = altman_z_score(financials)
    oh_x, oh_pd = ohlson_o_score(financials)

    zm_x = None
    zm_pd = None
    if (financials.net_income_continuing_ops is not None
            and financials.total_assets is not None
            and financials.total_liabilities is not None
            and financials.current_assets is not None
            and financials.current_liabilities is not None):
        zm = zmijewski_pd(financials.net_income_continuing_ops,
                          financials.total_assets,
                          financials.total_liabilities,
                          financials.current_assets,
                          financials.current_liabilities)
        if zm is not None:
            zm_x = float(zm["X"])
            zm_pd = float(zm["PD"])

    top_drivers = _compute_top_risk_drivers(financials, currency_info=currency_info)

    # Qualitative flags first — most binary signals (going concern,
    # material weakness) should never be displaced by peer-gap noise.
    q_analysis: Optional[QualitativeAnalysis] = None
    if financials.qualitative_flags is not None:
        q_analysis = evaluate_qualitative_flags(financials.qualitative_flags)
        for d in q_analysis.severity_drivers:
            top_drivers.append(d)

    # Covenant headroom next — covenant breaches are concrete events
    # and warrant priority over peer-relative gaps.
    cov_analysis: Optional[CovenantAnalysis] = None
    if financials.covenants is not None:
        cov_analysis = evaluate_covenants(financials, financials.covenants)
        for d in cov_analysis.flagged_drivers:
            top_drivers.append(d)

    # Peer comparison: subject ratios vs peer-median benchmarks. We always
    # attempt this when peer_tickers were supplied (irrespective of vol path).
    # Peer gaps are appended LAST so stable sort keeps qualitative+covenants
    # ahead of peer gaps on severity ties.
    peer_comparison_obj: Optional[PeerComparison] = None
    if financials.peer_tickers:
        benchmarks = fetch_peer_benchmarks(financials.peer_tickers)
        ebitda_margin = (financials.ebitda_ttm / financials.sales_ttm
                         if financials.ebitda_ttm and financials.sales_ttm
                         else None)
        debt_to_ebitda_val = (financials.total_debt / financials.ebitda_ttm
                              if financials.total_debt and financials.ebitda_ttm
                              and financials.ebitda_ttm > 0
                              else None)
        current_ratio_val = (financials.current_assets / financials.current_liabilities
                             if financials.current_assets and financials.current_liabilities
                             and financials.current_liabilities > 0
                             else None)
        icov_val = (financials.ebit_ttm / financials.interest_expense_ttm
                    if financials.ebit_ttm and financials.interest_expense_ttm
                    and financials.interest_expense_ttm > 0
                    else None)
        td_ta_val = (financials.total_debt / financials.total_assets
                     if financials.total_debt and financials.total_assets
                     and financials.total_assets > 0
                     else None)
        subject_ratios = {
            "revenue_growth_1y": None,
            "gross_margin": None,
            "ebitda_margin": ebitda_margin,
            "debt_to_ebitda": debt_to_ebitda_val,
            "current_ratio": current_ratio_val,
            "interest_coverage": icov_val,
            "leverage_total_debt_to_total_assets": td_ta_val,
        }
        peer_comparison_obj = compare_to_peers(subject_ratios, benchmarks)

        # Promote peer gaps into risk drivers
        severe_flags = [f for f in peer_comparison_obj.flagged_worse_than_peer
                        if f["severity"] == "severe"]
        concern_flags = [f for f in peer_comparison_obj.flagged_worse_than_peer
                         if f["severity"] == "concern"]
        for f in severe_flags:
            top_drivers.append({
                "driver": f"Peer gap: {f['ratio'].replace('_', ' ')}",
                "value": f"{f['subject']:.3g} vs peer {f['peer_median']:.3g}",
                "explanation": f"Materially worse than peer median ({f['severity']})",
                "severity": 2,
            })
        if not top_drivers and concern_flags:
            for f in concern_flags:
                top_drivers.append({
                    "driver": f"Peer gap: {f['ratio'].replace('_', ' ')}",
                    "value": f"{f['subject']:.3g} vs peer {f['peer_median']:.3g}",
                    "explanation": "Below peer median (concern)",
                    "severity": 1,
                })

    # Single final sort+truncate after all driver sources have appended
    top_drivers.sort(key=lambda d: -d["severity"])
    top_drivers = top_drivers[:5]

    leverage = (financials.total_debt / financials.equity_value
                if financials.equity_value > 0 else float("inf"))
    icov = _safe_div(financials.ebit_ttm, financials.interest_expense_ttm)
    d_to_ebitda = (financials.total_debt / financials.ebitda_ttm
                   if financials.ebitda_ttm and financials.ebitda_ttm > 0 else None)
    current_ratio = _safe_div(financials.current_assets, financials.current_liabilities)

    exec_summary = _build_executive_summary(financials, blended, internal_rating,
                                            internal_label, sp, top_drivers)
    methodology_note = _build_methodology_note(component_pds, methods_skipped,
                                                financials, extra)
    limitations = _build_limitations(financials, methods_run)

    out = CreditAnalysisOutput(
        company_name=financials.company_name,
        as_of_date=financials.as_of_date or date.today().isoformat(),
        horizon_years=financials.horizon_years,
        headline_pd_1y=float(blended),
        headline_pd_basis=basis,
        pd_range_low=float(pd_low),
        pd_range_high=float(pd_high),
        internal_rating=internal_rating,
        internal_rating_label=internal_label,
        sp_equivalent=sp,
        component_pds=component_pds,
        component_notes=component_notes,
        methods_skipped=methods_skipped,
        altman_z=z,
        altman_variant=variant,
        altman_zone=zone,
        ohlson_o=oh_x,
        ohlson_pd=oh_pd,
        zmijewski_x=zm_x,
        zmijewski_pd=zm_pd,
        top_risk_drivers=top_drivers,
        leverage_ratio=float(leverage),
        interest_coverage=icov,
        debt_to_ebitda=d_to_ebitda,
        current_ratio=current_ratio,
        sensitivity_table={},
        scenarios={},
        executive_summary=exec_summary,
        methodology_note=methodology_note,
        limitations=limitations,
        methods_run=methods_run,
        extra_model_results=extra,
    )

    out.peer_comparison = peer_comparison_obj
    out.peer_vol_estimate = peer_vol_est
    out.covenant_analysis = cov_analysis
    out.qualitative_analysis = q_analysis
    out.currency = financials.currency

    # Multi-period trend signals (if historical snapshots supplied)
    if financials.historical_financials:
        trend_analysis = compute_trend_signals(
            financials,
            financials.historical_financials,
            financials.historical_period_labels or None,
        )
        out.trend_analysis = trend_analysis
        sev_map = {"severe": 2, "concern": 1}
        trend_drivers = [
            {"driver": d["driver"], "value": d["value"],
             "explanation": d["explanation"], "severity": sev_map[d["severity"]]}
            for d in trend_analysis.flagged_drivers
        ]
        merged = trend_drivers + out.top_risk_drivers
        merged.sort(key=lambda d: -d["severity"])
        out.top_risk_drivers = merged[:5]

    if not _recursing:
        out.sensitivity_table = run_sensitivity(financials, out)
        out.scenarios = run_scenarios(financials)

        # Analyst-quality memo additions: methodology pedagogy, cross-model
        # interpretation, actionable recommendation, information gaps. Only
        # composed for the top-level (non-recursing) call to keep sensitivity
        # one-shots cheap.
        out.methodology_narrative = _build_methodology_narrative(
            financials, component_pds, methods_run, methods_skipped)
        out.cross_model_interpretation = _build_cross_model_interpretation(
            component_pds, methods_run, basis)
        verdict, rationale, conditions, monitoring = _build_recommendation(
            financials, out)
        out.recommendation_verdict = verdict
        out.recommendation_rationale = rationale
        out.recommendation_conditions = conditions
        out.recommendation_monitoring = monitoring
        out.information_gaps = _build_information_gaps(financials, out)

    # Agency rating cross-check (when caller supplied agency ratings)
    if financials.agency_ratings is not None:
        rating_comp = compare_ratings(out.sp_equivalent, financials.agency_ratings)
        out.rating_comparison = rating_comp
        if rating_comp.severity == "severe":
            top_drivers = list(out.top_risk_drivers)
            top_drivers.append({
                "driver": "Agency rating divergence",
                "value": f"{rating_comp.notch_delta_vs_consensus:+d} notches vs consensus",
                "explanation": rating_comp.explanation,
                "severity": 2,
            })
            top_drivers.sort(key=lambda d: -d["severity"])
            out.top_risk_drivers = top_drivers[:5]

    return out


# ---------------------------------------------------------------------------
# Sensitivity and scenarios (compose by perturbing CompanyFinancials)
# ---------------------------------------------------------------------------

def _scale_revenue(fin: CompanyFinancials, factor: float) -> CompanyFinancials:
    """Scale revenue and proportionally scale EBIT/EBITDA (operating-leverage proxy).

    Simplification: assumes margins stay constant — EBIT_new = EBIT * factor.
    For names with high fixed costs this understates the EBIT swing; the
    margin-shift sensitivity exists for that case.
    """
    new = fin.copy()
    if new.sales_ttm:
        new.sales_ttm *= factor
    if new.ebit_ttm:
        new.ebit_ttm *= factor
    if new.ebitda_ttm:
        new.ebitda_ttm *= factor
    if new.net_income_continuing_ops:
        new.net_income_continuing_ops *= factor
    return new


def _shift_margin(fin: CompanyFinancials, margin_delta: float) -> CompanyFinancials:
    """Shift EBIT margin by margin_delta (e.g., -0.02 for -200bps).

    Applies as EBIT_new = EBIT + margin_delta * Sales; similarly EBITDA.
    Independent of revenue scaling.
    """
    new = fin.copy()
    if new.sales_ttm:
        delta = margin_delta * new.sales_ttm
        if new.ebit_ttm is not None:
            new.ebit_ttm = new.ebit_ttm + delta
        if new.ebitda_ttm is not None:
            new.ebitda_ttm = new.ebitda_ttm + delta
        if new.net_income_continuing_ops is not None:
            new.net_income_continuing_ops = new.net_income_continuing_ops + delta
    return new


def _scale_debt(fin: CompanyFinancials, factor: float) -> CompanyFinancials:
    new = fin.copy()
    new.short_term_debt *= factor
    new.long_term_debt *= factor
    new.total_debt = new.short_term_debt + new.long_term_debt
    return new


def _adjust_cash(fin: CompanyFinancials, factor: float) -> CompanyFinancials:
    new = fin.copy()
    new.cash_and_equivalents *= factor
    return new


def _adjust_interest(fin: CompanyFinancials, factor: float) -> CompanyFinancials:
    new = fin.copy()
    if new.interest_expense_ttm is not None:
        new.interest_expense_ttm *= factor
    return new


def _one_shot(fin: CompanyFinancials) -> dict:
    """Run analyze once (no sensitivity/scenarios) and return summary row."""
    out = analyze(fin, _recursing=True)
    return {
        "pd": out.headline_pd_1y,
        "internal_rating": out.internal_rating,
        "sp": out.sp_equivalent,
    }


def run_sensitivity(financials: CompanyFinancials,
                    base_output: CreditAnalysisOutput) -> dict:
    """Compute 6-perturbation sensitivity table.

    Perturbations:
      - revenue +/- 10% (proportional EBIT/EBITDA per operating-leverage proxy)
      - margin +/- 200bps (additive EBIT/EBITDA shift via Sales)
      - debt +/- 20% (proportional STD/LTD)
    """
    base_row = {"pd": base_output.headline_pd_1y,
                "internal_rating": base_output.internal_rating,
                "sp": base_output.sp_equivalent}
    rows: dict = {"base": base_row}
    rows["revenue_-10pct"] = _one_shot(_scale_revenue(financials, 0.90))
    rows["revenue_+10pct"] = _one_shot(_scale_revenue(financials, 1.10))
    rows["margin_-200bp"] = _one_shot(_shift_margin(financials, -0.02))
    rows["margin_+200bp"] = _one_shot(_shift_margin(financials, +0.02))
    rows["debt_+20pct"] = _one_shot(_scale_debt(financials, 1.20))
    rows["debt_-20pct"] = _one_shot(_scale_debt(financials, 0.80))
    return rows


def run_scenarios(financials: CompanyFinancials) -> dict:
    """Compute base/mild/severe stress scenarios.

      Mild:   rev -5%, EBIT margin -100bps, cash -10%
      Severe: rev -15%, EBIT margin -300bps, cash -25%, interest +20%
    """
    base = _one_shot(financials)
    base["key_change"] = "—"

    mild = _scale_revenue(financials, 0.95)
    mild = _shift_margin(mild, -0.01)
    mild = _adjust_cash(mild, 0.90)
    mild_row = _one_shot(mild)
    mild_row["key_change"] = "rev -5%, margin -100bps, cash -10%"

    severe = _scale_revenue(financials, 0.85)
    severe = _shift_margin(severe, -0.03)
    severe = _adjust_cash(severe, 0.75)
    severe = _adjust_interest(severe, 1.20)
    severe_row = _one_shot(severe)
    severe_row["key_change"] = "rev -15%, margin -300bps, cash -25%, refi cost +20%"

    return {"base": base, "mild_stress": mild_row, "severe_stress": severe_row}


# ---------------------------------------------------------------------------
# Memo formatting
# ---------------------------------------------------------------------------

def _component_row(name: str, pds: dict, notes: dict, skipped: dict) -> str:
    if name in pds:
        pd_str = f"{pds[name]*100:.2f}%"
        note = notes.get(name, "")
    elif name in skipped:
        pd_str = "—"
        note = f"skipped — {skipped[name]}"
    else:
        pd_str = "—"
        note = "not run"
    return f"| {name} | {pd_str} | {note} |"


def _component_row_with_family(name: str, family: str, pds: dict, notes: dict,
                                skipped: dict) -> str:
    if name in pds:
        pd_str = f"{pds[name]*100:.2f}%"
        note = notes.get(name, "")
    elif name in skipped:
        pd_str = "—"
        note = f"skipped — {skipped[name]}"
    else:
        pd_str = "—"
        note = "not run"
    return f"| {name} | {family} | {pd_str} | {note} |"


def format_memo(output: CreditAnalysisOutput) -> str:
    """Produce a 2-3 page markdown credit memo from a CreditAnalysisOutput."""
    o = output
    lines: list[str] = []
    lines.append(f"# CREDIT ANALYSIS: {o.company_name}")
    lines.append(f"**As of**: {o.as_of_date}    **Horizon**: "
                 f"{int(o.horizon_years*12)} months    **Analyst**: (assign)")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## EXECUTIVE SUMMARY")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| **Headline 1-Year PD** | **{o.headline_pd_1y*100:.2f}%** |")
    lines.append(f"| **Internal Rating** | **{o.internal_rating} / 10 "
                 f"({o.internal_rating_label})** |")
    lines.append(f"| **S&P Equivalent** | **{o.sp_equivalent}** |")
    lines.append(f"| **PD Range Across Methods** | "
                 f"{o.pd_range_low*100:.2f}% – {o.pd_range_high*100:.2f}% |")
    if o.altman_z is not None:
        lines.append(f"| **Altman {o.altman_variant}** | "
                     f"{o.altman_z:.2f} ({o.altman_zone}) |")
    lines.append(f"| **Basis** | {o.headline_pd_basis} |")
    lines.append("")
    lines.append(o.executive_summary)
    lines.append("")
    lines.append("*Unfamiliar with the terms above? See \"How to Read This Memo\" "
                 "below for definitions of PD, internal rating, the blending "
                 "logic, and how to interpret sensitivity and scenarios.*")
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## HOW TO READ THIS MEMO")
    lines.append("")
    lines.append(_HOW_TO_READ_SECTION)
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## KEY CREDIT METRICS")
    lines.append("")
    lines.append("*Standard credit ratios — the building blocks for everything "
                 "below.*")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| Leverage (Debt / Equity Value) | "
                 f"{o.leverage_ratio*100:.1f}% |" if math.isfinite(o.leverage_ratio)
                 else "| Leverage | n/a |")
    lines.append(f"| Debt / EBITDA | "
                 f"{o.debt_to_ebitda:.2f}x |" if o.debt_to_ebitda
                 else "| Debt / EBITDA | n/a |")
    lines.append(f"| Interest Coverage (EBIT / IntExp) | "
                 f"{o.interest_coverage:.2f}x |" if o.interest_coverage
                 else "| Interest Coverage | n/a |")
    lines.append(f"| Current Ratio | "
                 f"{o.current_ratio:.2f}x |" if o.current_ratio
                 else "| Current Ratio | n/a |")
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## KEY RISK DRIVERS")
    lines.append("")
    lines.append("*Ranked by severity. Severe-tier drivers (covenant breaches, "
                 "going concern, deep cash burn) drive the recommendation more "
                 "than the headline PD does.*")
    lines.append("")
    if o.top_risk_drivers:
        for i, d in enumerate(o.top_risk_drivers, start=1):
            lines.append(f"{i}. **{d['driver']}**: {d['value']} — {d['explanation']}")
    else:
        lines.append("No drivers fired above the concern threshold. "
                     "Standard credit-profile metrics are within tolerance.")
    lines.append("")
    lines.append("---")
    lines.append("")

    if o.qualitative_analysis is not None and o.qualitative_analysis.flags_set:
        lines.append(format_qualitative_section(o.qualitative_analysis))
        lines.append("")
        lines.append("---")
        lines.append("")

    if o.covenant_analysis is not None:
        lines.append(format_covenant_section(o.covenant_analysis))
        lines.append("")
        lines.append("---")
        lines.append("")

    if o.trend_analysis is not None:
        lines.append(format_trend_section(o.trend_analysis))
        lines.append("")
        lines.append("---")
        lines.append("")

    if o.peer_comparison is not None:
        lines.append(format_peer_section(o.peer_comparison))
        lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("## METHODOLOGY")
    lines.append("")
    lines.append("*We don't pick one model; we run many. The convergence (or "
                 "divergence) across families is the read.*")
    lines.append("")
    # Pedagogical narrative (fixed body + per-credit summary of what ran).
    # Falls back to the legacy methodology_note when narrative wasn't built
    # (e.g., recursive sensitivity calls).
    if o.methodology_narrative:
        lines.append(o.methodology_narrative)
    else:
        lines.append(o.methodology_note)
    lines.append("")
    lines.append("| Method | Family | PD | What this tells us |")
    lines.append("|---|---|---|---|")
    method_order = [
        ("Merton DD", "Structural"),
        ("CreditGrades", "Structural"),
        ("Hybrid PD", "Structural+Accounting"),
        ("Bharath-Shumway Naive DD", "Structural"),
        ("CHS Hazard", "Structural+Accounting"),
        ("Altman -> PD", "Accounting"),
        ("Zmijewski", "Accounting"),
        ("Ohlson", "Accounting"),
        ("CDS-Implied", "Market"),
    ]
    for m, family in method_order:
        if m in o.component_pds or m in o.methods_skipped:
            lines.append(_component_row_with_family(
                m, family, o.component_pds, o.component_notes, o.methods_skipped))

    # Extra accounting models (Beaver/Springate/Fulmer/Grover)
    extra_results = getattr(o, "extra_model_results", {}) or {}
    extra_order = ["beaver", "springate", "fulmer", "grover"]
    extra_labels = {"beaver": "Beaver (CFO/TL)",
                    "springate": "Springate Z",
                    "fulmer": "Fulmer H",
                    "grover": "Grover G"}
    for key in extra_order:
        r = extra_results.get(key)
        if r is None:
            continue
        label = extra_labels[key]
        if r.zone == "n/a" or r.pd_estimate is None:
            lines.append(f"| {label} | Accounting | — | skipped — {r.interpretation} |")
        else:
            lines.append(
                f"| {label} | Accounting | {r.pd_estimate*100:.2f}% | "
                f"score={r.score:.3f} ({r.zone}); {r.interpretation} |"
            )

    # Read across methods: cross-model synthesis
    if o.cross_model_interpretation:
        lines.append("")
        lines.append("**Read across methods.** " + o.cross_model_interpretation)

    lines.append("")
    lines.append("---")
    lines.append("")

    # Agency rating cross-check (only when caller supplied AgencyRatings)
    if o.rating_comparison is not None:
        lines.append("*Compares our model's S&P-equivalent rating against "
                     "agency consensus when supplied. Wide divergence "
                     "(4+ notches) warrants investigation before final "
                     "commitment.*")
        lines.append("")
        lines.append(format_agency_check_section(o.rating_comparison))
        lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("## SENSITIVITY ANALYSIS")
    lines.append("")
    lines.append("*Single-variable shocks. Watch whether the rating moves; a "
                 "stable rating across perturbations is conviction. The model "
                 "is most sensitive to margin compression for asset-heavy names "
                 "and to leverage for cash-flow-poor names.*")
    lines.append("")
    if o.sensitivity_table:
        cols = ["base", "revenue_-10pct", "revenue_+10pct",
                "margin_-200bp", "margin_+200bp",
                "debt_+20pct", "debt_-20pct"]
        col_labels = ["Base", "Rev -10%", "Rev +10%", "Margin -200bp",
                      "Margin +200bp", "Debt +20%", "Debt -20%"]
        header = "| | " + " | ".join(col_labels) + " |"
        sep = "|" + "|".join(["---"] * (len(cols) + 1)) + "|"
        pd_row = "| **Headline PD** | " + " | ".join(
            f"{o.sensitivity_table[c]['pd']*100:.2f}%" for c in cols
        ) + " |"
        ir_row = "| **Internal Rating** | " + " | ".join(
            f"{o.sensitivity_table[c]['internal_rating']}" for c in cols
        ) + " |"
        sp_row = "| **S&P Equivalent** | " + " | ".join(
            f"{o.sensitivity_table[c]['sp']}" for c in cols
        ) + " |"
        lines.append(header)
        lines.append(sep)
        lines.append(pd_row)
        lines.append(ir_row)
        lines.append(sp_row)
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## SCENARIO ANALYSIS")
    lines.append("")
    lines.append("*Combined stress — base case, typical recession, deep "
                 "recession. The severe-stress PD is the downside boundary the "
                 "recommendation should price.*")
    lines.append("")
    if o.scenarios:
        lines.append("| | Base | Mild Stress | Severe Stress |")
        lines.append("|---|---|---|---|")
        lines.append(
            f"| **Headline PD** | {o.scenarios['base']['pd']*100:.2f}% | "
            f"{o.scenarios['mild_stress']['pd']*100:.2f}% | "
            f"{o.scenarios['severe_stress']['pd']*100:.2f}% |"
        )
        lines.append(
            f"| **Internal Rating** | {o.scenarios['base']['internal_rating']} | "
            f"{o.scenarios['mild_stress']['internal_rating']} | "
            f"{o.scenarios['severe_stress']['internal_rating']} |"
        )
        lines.append(
            f"| **S&P Equivalent** | {o.scenarios['base']['sp']} | "
            f"{o.scenarios['mild_stress']['sp']} | "
            f"{o.scenarios['severe_stress']['sp']} |"
        )
        lines.append(
            f"| **Key Change** | {o.scenarios['base']['key_change']} | "
            f"{o.scenarios['mild_stress']['key_change']} | "
            f"{o.scenarios['severe_stress']['key_change']} |"
        )
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## LIMITATIONS")
    lines.append("")
    lines.append("*Items the reader should know are approximations, "
                 "simplifications, or assumptions baked into the framework.*")
    lines.append("")
    for lim in o.limitations:
        lines.append(f"- {lim}")
    lines.append("")
    lines.append("---")
    lines.append("")

    # RECOMMENDATION (analyst-actionable verdict + conditions + monitoring)
    if o.recommendation_verdict:
        lines.append("## RECOMMENDATION")
        lines.append("")
        lines.append("*The actionable section — what we are recommending and "
                     "on what conditions.*")
        lines.append("")
        lines.append(f"**Verdict**: {o.recommendation_verdict}")
        lines.append("")
        if o.recommendation_rationale:
            lines.append(f"**Rationale**: {o.recommendation_rationale}")
            lines.append("")
        if o.recommendation_conditions:
            lines.append("**Suggested conditions / mitigants**:")
            for c in o.recommendation_conditions:
                lines.append(f"- {c}")
            lines.append("")
        mon = o.recommendation_monitoring or {}
        if mon:
            lines.append("**Monitoring**:")
            if mon.get("frequency"):
                lines.append(f"- Refresh frequency: {mon['frequency']}")
            sigs = mon.get("signals") or []
            if sigs:
                lines.append("- Key signals to track:")
                for s in sigs:
                    lines.append(f"  - {s}")
            trigs = mon.get("triggers") or []
            if trigs:
                lines.append("- Trigger events warranting immediate re-rating:")
                for t in trigs:
                    lines.append(f"  - {t}")
            lines.append("")
        if o.information_gaps:
            lines.append("**Information gaps to close before final commitment**:")
            for g in o.information_gaps:
                lines.append(f"- {g}")
            lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("## CONCLUSION")
    lines.append("")
    lines.append("*Synthesis: the dominant credit thesis, conviction level, "
                 "and forward look under stress.*")
    lines.append("")
    lines.append(_build_conclusion(o))
    lines.append("")

    # FX provenance footnote (only for non-USD reporting currencies).
    out_ticker = None
    out_currency = getattr(o, "currency", None)
    if out_currency and out_currency != "USD":
        currency_info = resolve_currency_info(out_ticker, out_currency)
        if currency_info.code != "USD":
            lines.append("")
            lines.append(
                f"*FX: 1 {currency_info.code} = ${currency_info.fx_to_usd:.6f} "
                f"USD (source: {currency_info.fx_source}). USD equivalents are "
                f"approximate and may shift between memo runs.*"
            )

    return "\n".join(lines)


def _build_conclusion(o: CreditAnalysisOutput) -> str:
    """4-5 sentence synthesis: thesis, mitigants, conviction, forward-look, disposition.

    Goes beyond the executive-summary restatement — names the risk story, the
    cross-model conviction, the stress trajectory, and the final disposition.
    """
    parts: list = []

    # 1) Risk thesis — name the story the numbers tell
    drivers = o.top_risk_drivers or []
    if drivers:
        top_names = [d["driver"].lower() for d in drivers[:2]]
        if len(top_names) == 1:
            thesis = f"The credit story is dominated by {top_names[0]}."
        else:
            thesis = (f"The credit story is dominated by {top_names[0]} and "
                      f"{top_names[1]}.")
    else:
        thesis = ("No risk drivers fire above the concern threshold — the "
                  "credit reads cleanly across leverage, coverage, liquidity, "
                  "profitability, and cash flow.")
    parts.append(thesis)

    # 2) Mitigants — surface positives explicitly
    mitigants: list = []
    if o.current_ratio is not None and o.current_ratio >= 1.5:
        mitigants.append(f"healthy current ratio ({o.current_ratio:.2f}x)")
    if o.interest_coverage is not None and o.interest_coverage >= 3.0:
        mitigants.append(f"comfortable interest coverage ({o.interest_coverage:.2f}x)")
    if o.debt_to_ebitda is not None and o.debt_to_ebitda < 3.0:
        mitigants.append(f"low leverage ({o.debt_to_ebitda:.2f}x Debt/EBITDA)")
    if mitigants:
        parts.append("Partial mitigants: " + ", ".join(mitigants) + ".")

    # 3) Conviction — based on cross-model dispersion
    spread = o.pd_range_high - o.pd_range_low
    if spread < 0.02:
        conviction = ("Cross-model dispersion is tight; conviction in the "
                      "headline read is high.")
    elif spread <= 0.10:
        conviction = ("Cross-model dispersion is modest; the headline is a "
                      "defensible midpoint though models do disagree somewhat.")
    else:
        conviction = (f"Cross-model dispersion is wide "
                      f"({o.pd_range_low*100:.2f}%-{o.pd_range_high*100:.2f}%); "
                      f"treat the rating as a band, not a point.")
    parts.append(conviction)

    # 4) Forward-look — where does this go under severe stress
    if o.scenarios:
        sev = o.scenarios.get("severe_stress", {})
        if sev:
            parts.append(
                f"Under severe stress (rev -15%, margin -300bps, refi cost +20%), "
                f"PD moves to {sev['pd']*100:.2f}% (internal "
                f"{sev['internal_rating']}/10, S&P-equivalent {sev['sp']}) — "
                f"the downside boundary the recommendation should price."
            )

    # 5) Final disposition aligned with Recommendation section
    if o.recommendation_verdict:
        parts.append(
            f"Final disposition: **{o.recommendation_verdict}** at the current "
            f"headline of {o.headline_pd_1y*100:.2f}% PD — see RECOMMENDATION "
            f"for conditions, monitoring, and information gaps to close."
        )
    else:
        parts.append(
            f"Headline 1-year PD sits at {o.headline_pd_1y*100:.2f}% (internal "
            f"{o.internal_rating}/10, S&P-equivalent {o.sp_equivalent})."
        )

    return " ".join(parts)
