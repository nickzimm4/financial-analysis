"""Additional accounting-based PD models for broader private-company coverage.

Sits alongside credit_analysis.py and provides four classical bankruptcy
scoring models that are commonly cited when Altman/Ohlson alone is too narrow:

  - Beaver (1966)    : univariate CFO/TL sanity-check
  - Springate (1978) : Canadian 4-variable simplified Altman
  - Fulmer (1984)    : 9-variable model calibrated to smaller firms
  - Grover (2001)    : modified Altman for non-manufacturer/emerging markets

All four are accounting-only (no equity vol needed) which makes them
particularly useful for private-company analysis.

Public API:
  beaver_pd(fin)              -> ExtraModelResult
  springate_pd(fin)           -> ExtraModelResult
  fulmer_pd(fin)              -> ExtraModelResult
  grover_pd(fin)              -> ExtraModelResult
  run_all_extra_models(fin)   -> dict[str, ExtraModelResult]

`fin` is duck-typed and is expected to look like CompanyFinancials from
credit_analysis.py. Every input is accessed via getattr with None defaulting,
and any model that can't be computed returns zone='n/a' rather than raising.

Notes on simplifications (kept honest in each result.interpretation):
  - Springate uses EBIT in place of NI-before-tax (interest expense not removed)
  - Fulmer uses EBIT in place of NI-before-tax for V3, FCF as a CFO proxy for V4,
    and total assets in place of tangible total assets for V7
  - Beaver uses FCF as a CFO proxy when capex is not separately known
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class ExtraModelResult:
    """Result of a single extra accounting-based PD model.

    Attributes:
      name: "beaver" | "springate" | "fulmer" | "grover"
      score: model-native score (e.g. Z, H, G); ratio for Beaver
      pd_estimate: zone-based 1-year PD estimate (illustrative)
      zone: "safe" | "gray" | "distress" | "n/a"
      interpretation: 1-sentence summary suitable for memo inclusion
    """
    name: str
    score: Optional[float]
    pd_estimate: Optional[float]
    zone: str
    interpretation: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _g(fin, attr: str) -> Optional[float]:
    """Safely fetch a numeric attribute; return None if missing/zero-default."""
    val = getattr(fin, attr, None)
    return val


def _na_result(name: str, reason: str) -> ExtraModelResult:
    return ExtraModelResult(
        name=name,
        score=None,
        pd_estimate=None,
        zone="n/a",
        interpretation=f"{name.capitalize()} not computed — {reason}",
    )


# ---------------------------------------------------------------------------
# Beaver (1966) — univariate CFO/TL
# ---------------------------------------------------------------------------

def beaver_pd(fin) -> ExtraModelResult:
    """Beaver (1966) univariate CFO/TL sanity check.

    Beaver's seminal paper found cash-flow-from-operations / total-liabilities
    to be the single most predictive univariate ratio for bankruptcy up to
    5 years ahead.

    We proxy CFO with FCF (FCF understates CFO by capex; without a capex
    field on CompanyFinancials we use FCF directly and flag in the note).

    Thresholds (illustrative, from Beaver 1966):
      ratio  > 0.15  -> safe       (zone PD 0.5%)
      0.05 < ratio <= 0.15  -> gray       (zone PD 8.0%)
      ratio <= 0.05  -> distress   (zone PD 30.0%)
    """
    name = "beaver"
    fcf = _g(fin, "fcf_ttm")
    tl = _g(fin, "total_liabilities")

    if fcf is None:
        return _na_result(name, "fcf_ttm missing")
    if tl is None or tl <= 0:
        return _na_result(name, "total_liabilities missing or non-positive")

    # CFO proxy: FCF (no capex on CompanyFinancials; FCF understates CFO).
    cfo_proxy = fcf
    ratio = cfo_proxy / tl

    if ratio > 0.15:
        zone = "safe"
        pd_est = 0.005
        gloss = "operating cash flow comfortably covers debt service capacity"
    elif ratio > 0.05:
        zone = "gray"
        pd_est = 0.080
        gloss = "moderate cash-flow cover of liabilities; watchpoint zone"
    else:
        zone = "distress"
        pd_est = 0.300
        gloss = "thin or negative cash-flow cover of liabilities; distress zone"

    interp = (
        f"Beaver CFO/TL = {ratio:.3f} ({zone}) — {gloss} "
        f"[FCF used as CFO proxy; understates CFO by capex amount]"
    )
    return ExtraModelResult(name=name, score=float(ratio),
                            pd_estimate=pd_est, zone=zone, interpretation=interp)


# ---------------------------------------------------------------------------
# Springate (1978)
# ---------------------------------------------------------------------------

def springate_pd(fin) -> ExtraModelResult:
    """Springate (1978) Canadian 4-variable model.

      A = WC / TA
      B = NI_before_tax / TA          (proxied with EBIT / TA)
      C = NI_before_tax / Current_Liabilities  (proxied with EBIT / CL)
      D = Sales / TA

      Z = 1.03 * A + 3.07 * B + 0.66 * C + 0.40 * D

    Zone:
      Z >= 0.862  -> safe (non-distress)
      Z <  0.862  -> distress
    """
    name = "springate"
    ta = _g(fin, "total_assets")
    ca = _g(fin, "current_assets")
    cl = _g(fin, "current_liabilities")
    ebit = _g(fin, "ebit_ttm")
    sales = _g(fin, "sales_ttm")

    if ta is None or ta <= 0:
        return _na_result(name, "total_assets missing or non-positive")
    if ca is None or cl is None:
        return _na_result(name, "current_assets or current_liabilities missing")
    if cl <= 0:
        return _na_result(name, "current_liabilities non-positive")
    if ebit is None:
        return _na_result(name, "ebit_ttm missing")
    if sales is None:
        return _na_result(name, "sales_ttm missing")

    wc = ca - cl
    a = wc / ta
    b = ebit / ta           # EBIT proxy for NI-before-tax
    c = ebit / cl           # EBIT proxy for NI-before-tax
    d = sales / ta

    z = 1.03 * a + 3.07 * b + 0.66 * c + 0.40 * d

    if z >= 0.862:
        zone = "safe"
        pd_est = 0.010
        gloss = (
            "passes the 0.862 threshold; working capital + earnings + asset "
            "turnover signal non-distress"
        )
    else:
        zone = "distress"
        pd_est = 0.250
        gloss = (
            "fails the 0.862 threshold; combined working capital + earnings + "
            "asset turnover signal weak"
        )

    interp = (
        f"Springate Z = {z:.3f} ({zone}) — {gloss} "
        f"[EBIT used in place of NI-before-tax; small upward bias on B & C]"
    )
    return ExtraModelResult(name=name, score=float(z),
                            pd_estimate=pd_est, zone=zone, interpretation=interp)


# ---------------------------------------------------------------------------
# Fulmer (1984)
# ---------------------------------------------------------------------------

def fulmer_pd(fin) -> ExtraModelResult:
    """Fulmer (1984) 9-variable model calibrated for smaller firms (~$5M-$50M sales).

      V1 = Retained_Earnings / Total_Assets
      V2 = Sales / Total_Assets
      V3 = NI_before_tax / Equity  (proxy EBIT for NI-before-tax)
      V4 = CFO / Total_Liabilities (proxy FCF for CFO)
      V5 = Long_term_Debt / Total_Assets
      V6 = Current_Liabilities / Total_Assets
      V7 = log10(Tangible_Total_Assets)  (proxy log10(TA))
      V8 = Working_Capital / Total_Liabilities
      V9 = log10(EBIT / Interest_Expense)  (capped at 0.01 to avoid log of <=0)

      H = 5.528*V1 + 0.212*V2 + 0.073*V3 + 1.270*V4 - 0.120*V5
        + 2.335*V6 + 0.575*V7 + 1.083*V8 + 0.894*V9 - 6.075

    Zone:
      H > 0  -> safe
      H <= 0 -> distress
    """
    name = "fulmer"
    re_ = _g(fin, "retained_earnings")
    sales = _g(fin, "sales_ttm")
    ta = _g(fin, "total_assets")
    tl = _g(fin, "total_liabilities")
    ebit = _g(fin, "ebit_ttm")
    fcf = _g(fin, "fcf_ttm")
    cl = _g(fin, "current_liabilities")
    ca = _g(fin, "current_assets")
    ie = _g(fin, "interest_expense_ttm")
    ltd = _g(fin, "long_term_debt")

    if ta is None or ta <= 0:
        return _na_result(name, "total_assets missing or non-positive")
    if tl is None or tl <= 0:
        return _na_result(name, "total_liabilities missing or non-positive")
    if re_ is None:
        return _na_result(name, "retained_earnings missing")
    if sales is None:
        return _na_result(name, "sales_ttm missing")
    if ebit is None:
        return _na_result(name, "ebit_ttm missing")
    if fcf is None:
        return _na_result(name, "fcf_ttm missing")
    if cl is None or ca is None:
        return _na_result(name, "current_assets or current_liabilities missing")
    if ie is None:
        return _na_result(name, "interest_expense_ttm missing")
    if ltd is None:
        return _na_result(name, "long_term_debt missing")

    equity = ta - tl
    if equity == 0:
        return _na_result(name, "book equity is zero (TA == TL)")

    wc = ca - cl

    # V9 — log(EBIT / IntExp); cap at 0.01 to avoid log of <=0 and document
    saturated_v9 = False
    if ie <= 0:
        # No interest expense => coverage is undefined/infinite; treat as
        # saturated positive (we still bound via cap on the upside).
        cov_arg = 100.0  # capped; arbitrary upside saturation
    else:
        raw_cov = ebit / ie
        if raw_cov <= 0:
            cov_arg = 0.01
            saturated_v9 = True
        else:
            cov_arg = raw_cov

    v1 = re_ / ta
    v2 = sales / ta
    v3 = ebit / equity                  # EBIT proxy for NI-before-tax
    v4 = fcf / tl                       # FCF proxy for CFO
    v5 = ltd / ta
    v6 = cl / ta
    v7 = math.log10(ta)                 # TA proxy for tangible TA
    v8 = wc / tl
    v9 = math.log10(cov_arg)

    h = (5.528 * v1
         + 0.212 * v2
         + 0.073 * v3
         + 1.270 * v4
         - 0.120 * v5
         + 2.335 * v6
         + 0.575 * v7
         + 1.083 * v8
         + 0.894 * v9
         - 6.075)

    if h > 0:
        zone = "safe"
        pd_est = 0.015
        gloss = "positive H indicates non-distress"
    else:
        zone = "distress"
        pd_est = 0.220
        gloss = "non-positive H indicates distress per small-firm calibration"

    notes = ["EBIT used for NI-before-tax (V3)",
             "FCF used as CFO proxy (V4)",
             "TA used in place of tangible TA (V7)"]
    if saturated_v9:
        notes.append("V9 saturated negative — EBIT/IntExp non-positive, capped at 0.01")

    interp = (
        f"Fulmer H = {h:.3f} ({zone}) — small-firm-calibrated 9-variable; "
        f"{gloss} [{'; '.join(notes)}]"
    )
    return ExtraModelResult(name=name, score=float(h),
                            pd_estimate=pd_est, zone=zone, interpretation=interp)


# ---------------------------------------------------------------------------
# Grover (2001)
# ---------------------------------------------------------------------------

def grover_pd(fin) -> ExtraModelResult:
    """Grover (2001) modified Altman for emerging markets / non-manufacturers.

      G = 1.65 * (WC / TA) + 3.404 * (EBIT / TA) - 0.016 * (NI / TA) + 0.057

    Zone:
      G >= 0.01    -> safe
      -0.02 < G < 0.01  -> gray
      G <= -0.02   -> distress
    """
    name = "grover"
    ta = _g(fin, "total_assets")
    ca = _g(fin, "current_assets")
    cl = _g(fin, "current_liabilities")
    ebit = _g(fin, "ebit_ttm")
    ni = _g(fin, "net_income_continuing_ops")

    if ta is None or ta <= 0:
        return _na_result(name, "total_assets missing or non-positive")
    if ca is None or cl is None:
        return _na_result(name, "current_assets or current_liabilities missing")
    if ebit is None:
        return _na_result(name, "ebit_ttm missing")
    if ni is None:
        return _na_result(name, "net_income_continuing_ops missing")

    wc = ca - cl
    g = (1.65 * (wc / ta)
         + 3.404 * (ebit / ta)
         - 0.016 * (ni / ta)
         + 0.057)

    if g >= 0.01:
        zone = "safe"
        pd_est = 0.010
        gloss = "above 0.01 threshold; non-distress"
    elif g > -0.02:
        zone = "gray"
        pd_est = 0.100
        gloss = "between -0.02 and 0.01; gray zone"
    else:
        zone = "distress"
        pd_est = 0.280
        gloss = "below -0.02 threshold"

    interp = (
        f"Grover G = {g:.3f} ({zone}) — emerging-market modified Altman; {gloss}"
    )
    return ExtraModelResult(name=name, score=float(g),
                            pd_estimate=pd_est, zone=zone, interpretation=interp)


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all_extra_models(fin) -> dict:
    """Run all four extra accounting PD models. Returns dict keyed by lowercase name.

    Order preserved as: beaver, springate, fulmer, grover. Models that can't
    be computed return an ExtraModelResult with score=None and zone='n/a'.
    """
    return {
        "beaver": beaver_pd(fin),
        "springate": springate_pd(fin),
        "fulmer": fulmer_pd(fin),
        "grover": grover_pd(fin),
    }
