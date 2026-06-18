"""Multi-period trend signals for credit analysis.

Most credit consulting looks at 3-5 years of statements, not a single
snapshot. A deteriorating trajectory is often more diagnostic than a
point-in-time ratio at one threshold.

Standalone module: does NOT mutate credit_analysis.py. Designed to be
wired in by an orchestrator (see INTEGRATION SPEC in the task brief).

Public API:
  compute_trend_signals(current, historical, period_labels=None) -> TrendAnalysis
  format_trend_section(analysis) -> markdown string

Expected attributes on CompanyFinancials-like objects (duck-typed via getattr):
  sales_ttm, ebit_ttm, ebitda_ttm, interest_expense_ttm,
  total_debt, fcf_ttm, retained_earnings,
  current_assets, current_liabilities, total_assets

Each metric requires >=3 non-None data points or it is skipped.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class TrendMetric:
    """One trend metric computed across historical snapshots."""
    name: str
    values_by_period: list       # [(period_label, value), ...]; oldest to newest
    direction: str               # "improving" | "stable" | "deteriorating"
    cagr_or_trend: Optional[float]  # CAGR for level metrics, slope for ratios
    severity: Optional[str]      # "concern" | "severe" | None
    explanation: str


@dataclass
class TrendAnalysis:
    """Multi-period trend signals computed from historical CompanyFinancials."""
    n_periods: int
    period_labels: list          # e.g., ["FY-4", "FY-3", "FY-2", "FY-1", "TTM"]
    metrics: dict                # name -> TrendMetric
    flagged_drivers: list        # severity-flagged for risk-driver consumption
    notes: list


# ---------------------------------------------------------------------------
# Numerical helpers
# ---------------------------------------------------------------------------

def _cagr(start_val: Optional[float], end_val: Optional[float],
          n_years: int) -> Optional[float]:
    """Compound annual growth rate from start to end across n_years.

    CAGR isn't well-defined with negative or zero start values; return None
    in those cases. Caller can fall back to log-change or slope if needed.
    """
    if start_val is None or end_val is None or n_years <= 0:
        return None
    if start_val <= 0 or end_val <= 0:
        return None
    return (end_val / start_val) ** (1.0 / n_years) - 1.0


def _trend_slope(values: list) -> Optional[float]:
    """OLS slope of values vs period index (0..n-1).

    Returns None if <3 points or zero variance in x (impossible for index)."""
    n = len(values)
    if n < 3:
        return None
    x = list(range(n))
    x_mean = sum(x) / n
    y_mean = sum(values) / n
    num = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
    den = sum((x[i] - x_mean) ** 2 for i in range(n))
    return num / den if den != 0 else None


def _classify_direction(values: list, tol: float,
                        improve_is_up: bool = True) -> str:
    """Classify direction by comparing oldest to newest with a tolerance band.

    tol: minimum |delta| to count as moving (in metric's own units).
    improve_is_up: True for revenue/margins/coverage; False for leverage/debt.
    """
    if len(values) < 2:
        return "stable"
    delta = values[-1] - values[0]
    if abs(delta) < tol:
        return "stable"
    moving_up = delta > 0
    if moving_up == improve_is_up:
        return "improving"
    return "deteriorating"


def _extract_series(snapshots: list, attr: str) -> list:
    """Pull attribute from each snapshot. Missing -> None."""
    return [getattr(s, attr, None) for s in snapshots]


def _series_with_labels(values: list, labels: list) -> list:
    """Zip values with labels for the values_by_period field."""
    return list(zip(labels, values))


def _ratio_series(numer: list, denom: list,
                  skip_nonpositive_denom: bool = False) -> list:
    """Elementwise ratio; None if either side is None or denom is 0 / nonpos."""
    out = []
    for n, d in zip(numer, denom):
        if n is None or d is None:
            out.append(None)
        elif d == 0:
            out.append(None)
        elif skip_nonpositive_denom and d <= 0:
            out.append(None)
        else:
            out.append(n / d)
    return out


def _non_none(seq: list) -> list:
    return [x for x in seq if x is not None]


def _last_non_none(seq: list) -> Optional[float]:
    for v in reversed(seq):
        if v is not None:
            return v
    return None


def _first_non_none(seq: list) -> Optional[float]:
    for v in seq:
        if v is not None:
            return v
    return None


# ---------------------------------------------------------------------------
# Default period labels
# ---------------------------------------------------------------------------

def _default_labels(n_hist: int) -> list:
    """Generate FY-N labels for n historical periods + TTM for current.

    e.g., n_hist=4 -> ["FY-4", "FY-3", "FY-2", "FY-1", "TTM"]
    """
    hist_labels = [f"FY-{n_hist - i}" for i in range(n_hist)]
    return hist_labels + ["TTM"]


# ---------------------------------------------------------------------------
# Per-metric trend builders
# ---------------------------------------------------------------------------

def _trend_revenue(values: list, labels: list) -> Optional[TrendMetric]:
    """Revenue CAGR (3y) with severity bands."""
    nn = _non_none(values)
    if len(nn) < 3:
        return None

    cagr_3y: Optional[float] = None
    if len(values) >= 4 and values[-4] is not None and values[-1] is not None:
        cagr_3y = _cagr(values[-4], values[-1], 3)

    # Latest-period growth (last vs second-last)
    latest_yoy: Optional[float] = None
    if len(values) >= 2 and values[-2] is not None and values[-1] is not None:
        if values[-2] > 0:
            latest_yoy = values[-1] / values[-2] - 1.0

    severity: Optional[str] = None
    explanation: str
    if cagr_3y is not None:
        if cagr_3y < -0.10:
            severity = "severe"
            explanation = f"Revenue collapse: 3y CAGR {cagr_3y*100:+.1f}%"
        elif cagr_3y < 0 and latest_yoy is not None and latest_yoy < -0.05:
            severity = "concern"
            explanation = (f"Sustained revenue decline: 3y CAGR {cagr_3y*100:+.1f}%, "
                           f"latest YoY {latest_yoy*100:+.1f}%")
        elif cagr_3y < 0:
            explanation = f"Mild revenue decline: 3y CAGR {cagr_3y*100:+.1f}%"
        elif cagr_3y < 0.02:
            explanation = (f"Slow revenue growth: 3y CAGR {cagr_3y*100:+.1f}% "
                           "(peer context would refine severity)")
        else:
            explanation = f"Revenue growth: 3y CAGR {cagr_3y*100:+.1f}%"
    else:
        explanation = "Revenue series spans 3+ periods (CAGR not computable on negatives)"

    # Direction by comparing first-non-None to last-non-None of the full series
    last_v = _last_non_none(values)
    first_v = _first_non_none(values)
    if last_v is not None and first_v is not None and first_v > 0:
        rel_change = (last_v - first_v) / abs(first_v)
        if abs(rel_change) < 0.02:
            direction = "stable"
        elif rel_change > 0:
            direction = "improving"
        else:
            direction = "deteriorating"
    else:
        direction = "stable"

    return TrendMetric(
        name="Revenue ($)",
        values_by_period=_series_with_labels(values, labels),
        direction=direction,
        cagr_or_trend=cagr_3y,
        severity=severity,
        explanation=explanation,
    )


def _trend_margin(numer_series: list, denom_series: list, labels: list,
                  metric_label: str) -> Optional[TrendMetric]:
    """Generic margin trend (EBITDA margin or EBIT margin).

    Thresholds: 300bps compression -> concern, 500bps -> severe.
    Margin turned negative from positive (oldest >0, latest <0) -> severe.
    """
    margins = _ratio_series(numer_series, denom_series)
    nn = _non_none(margins)
    if len(nn) < 3:
        return None

    first_m = _first_non_none(margins)
    last_m = _last_non_none(margins)
    # 3y-back margin: take the 4th-from-last entry if present
    three_y_back: Optional[float] = None
    if len(margins) >= 4:
        three_y_back = margins[-4]
    # Fallback to oldest-non-None
    if three_y_back is None:
        three_y_back = first_m

    # 2y-back margin (for "was positive 2y ago" check)
    two_y_back: Optional[float] = None
    if len(margins) >= 3:
        two_y_back = margins[-3]

    delta_3y: Optional[float] = None
    if three_y_back is not None and last_m is not None:
        delta_3y = last_m - three_y_back

    severity: Optional[str] = None
    explanation: str

    if last_m is not None and two_y_back is not None and last_m < 0 < two_y_back:
        severity = "severe"
        explanation = (f"{metric_label} margin failure: turned negative "
                       f"({two_y_back*100:.1f}% -> {last_m*100:.1f}% over 2y)")
    elif delta_3y is not None:
        if delta_3y < -0.05:
            severity = "severe"
            explanation = (f"{metric_label} margin compression: "
                           f"down {abs(delta_3y)*10000:.0f} bps over 3y "
                           f"({three_y_back*100:.1f}% -> {last_m*100:.1f}%)")
        elif delta_3y < -0.03:
            severity = "concern"
            explanation = (f"{metric_label} margin compression: "
                           f"down {abs(delta_3y)*10000:.0f} bps over 3y "
                           f"({three_y_back*100:.1f}% -> {last_m*100:.1f}%)")
        elif delta_3y > 0.03:
            explanation = (f"{metric_label} margin expansion: "
                           f"up {delta_3y*10000:.0f} bps over 3y")
        else:
            explanation = (f"{metric_label} margin stable: "
                           f"{three_y_back*100:.1f}% -> {last_m*100:.1f}%")
    else:
        explanation = f"{metric_label} margin series available; 3y delta not computable"

    direction = _classify_direction(nn, tol=0.005, improve_is_up=True)

    return TrendMetric(
        name=f"{metric_label} margin",
        values_by_period=_series_with_labels(margins, labels),
        direction=direction,
        cagr_or_trend=_trend_slope(nn),
        severity=severity,
        explanation=explanation,
    )


def _trend_debt(values: list, labels: list) -> Optional[TrendMetric]:
    """Total debt level trend; CAGR thresholds 25% concern, 50% severe."""
    nn = _non_none(values)
    if len(nn) < 3:
        return None

    cagr_3y: Optional[float] = None
    if len(values) >= 4 and values[-4] is not None and values[-1] is not None:
        cagr_3y = _cagr(values[-4], values[-1], 3)

    severity: Optional[str] = None
    explanation: str
    if cagr_3y is not None:
        if cagr_3y > 0.50:
            severity = "severe"
            explanation = f"Aggressive debt build-up: 3y CAGR {cagr_3y*100:+.1f}%"
        elif cagr_3y > 0.25:
            severity = "concern"
            explanation = f"Sustained debt growth: 3y CAGR {cagr_3y*100:+.1f}%"
        elif cagr_3y > 0:
            explanation = f"Modest debt growth: 3y CAGR {cagr_3y*100:+.1f}%"
        else:
            explanation = f"Debt declining: 3y CAGR {cagr_3y*100:+.1f}%"
    else:
        explanation = "Debt series present; CAGR not computable"

    last_v = _last_non_none(values)
    first_v = _first_non_none(values)
    if last_v is not None and first_v is not None and first_v > 0:
        rel = (last_v - first_v) / first_v
        if abs(rel) < 0.05:
            direction = "stable"
        elif rel < 0:
            direction = "improving"  # debt down = improving credit
        else:
            direction = "deteriorating"
    else:
        direction = "stable"

    return TrendMetric(
        name="Total debt ($)",
        values_by_period=_series_with_labels(values, labels),
        direction=direction,
        cagr_or_trend=cagr_3y,
        severity=severity,
        explanation=explanation,
    )


def _trend_leverage(debt_series: list, ebitda_series: list,
                    labels: list) -> Optional[TrendMetric]:
    """Debt / EBITDA; skip periods where EBITDA <= 0.

    Triggers:
      +2x over 3y -> concern; +4x -> severe;
      latest > 6x -> severe regardless.
    """
    lev = _ratio_series(debt_series, ebitda_series, skip_nonpositive_denom=True)
    nn = _non_none(lev)
    if len(nn) < 3:
        return None

    last_v = _last_non_none(lev)
    three_y_back: Optional[float] = None
    if len(lev) >= 4:
        three_y_back = lev[-4]
    if three_y_back is None:
        three_y_back = _first_non_none(lev)

    delta_3y: Optional[float] = None
    if three_y_back is not None and last_v is not None:
        delta_3y = last_v - three_y_back

    severity: Optional[str] = None
    explanation: str

    if last_v is not None and last_v > 6.0:
        severity = "severe"
        explanation = (f"Leverage at {last_v:.1f}x in latest period — "
                       "above 6x distress threshold")
    elif delta_3y is not None:
        if delta_3y > 4.0:
            severity = "severe"
            explanation = (f"Leverage build-up: Debt/EBITDA "
                           f"{three_y_back:.1f}x -> {last_v:.1f}x over 3y")
        elif delta_3y > 2.0:
            severity = "concern"
            explanation = (f"Leverage build-up: Debt/EBITDA "
                           f"{three_y_back:.1f}x -> {last_v:.1f}x over 3y")
        elif delta_3y < -1.0:
            explanation = (f"Deleveraging: Debt/EBITDA "
                           f"{three_y_back:.1f}x -> {last_v:.1f}x over 3y")
        else:
            explanation = (f"Leverage stable: Debt/EBITDA "
                           f"{three_y_back:.1f}x -> {last_v:.1f}x over 3y")
    else:
        explanation = "Leverage series present; 3y delta not computable"

    direction = _classify_direction(nn, tol=0.3, improve_is_up=False)

    return TrendMetric(
        name="Debt / EBITDA",
        values_by_period=_series_with_labels(lev, labels),
        direction=direction,
        cagr_or_trend=_trend_slope(nn),
        severity=severity,
        explanation=explanation,
    )


def _trend_fcf_volatility(fcf_series: list, sales_series: list,
                          labels: list) -> Optional[TrendMetric]:
    """Coefficient of variation of FCF/Sales across periods.

    CV > 0.5 -> concern; CV > 1.0 -> severe.
    """
    ratios = _ratio_series(fcf_series, sales_series, skip_nonpositive_denom=True)
    nn = _non_none(ratios)
    if len(nn) < 3:
        return None

    mean = statistics.fmean(nn)
    try:
        sd = statistics.stdev(nn)
    except statistics.StatisticsError:
        return None

    if mean == 0:
        cv: Optional[float] = None
    else:
        cv = sd / abs(mean)

    severity: Optional[str] = None
    explanation: str
    if cv is None:
        explanation = "FCF/Sales mean is zero; coefficient of variation undefined"
    elif cv > 1.0:
        severity = "severe"
        explanation = f"Highly volatile FCF: CV(FCF/Sales) = {cv:.2f}"
    elif cv > 0.5:
        severity = "concern"
        explanation = f"Volatile FCF: CV(FCF/Sales) = {cv:.2f}"
    else:
        explanation = f"Stable FCF: CV(FCF/Sales) = {cv:.2f}"

    return TrendMetric(
        name="FCF / Sales (volatility)",
        values_by_period=_series_with_labels(ratios, labels),
        direction="stable",  # volatility metric — direction isn't meaningful
        cagr_or_trend=cv,
        severity=severity,
        explanation=explanation,
    )


def _trend_cumulative_fcf(fcf_series: list, labels: list) -> Optional[TrendMetric]:
    """Cumulative FCF over 3y and 5y; sustained burn triggers."""
    nn = _non_none(fcf_series)
    if len(nn) < 3:
        return None

    last3 = [v for v in fcf_series[-3:] if v is not None]
    last5 = [v for v in fcf_series[-5:] if v is not None]
    cum3 = sum(last3) if len(last3) >= 3 else None
    cum5 = sum(last5) if len(last5) >= 5 else None
    latest = _last_non_none(fcf_series)

    severity: Optional[str] = None
    explanation: str
    if (cum5 is not None and cum5 < 0
            and latest is not None and cum5 < 0
            and latest < 0 and abs(latest) > 0.10 * max(abs(cum5), 1.0)):
        severity = "severe"
        explanation = (f"5y cumulative FCF negative ({_money(cum5)}) "
                       f"with latest year deeply negative ({_money(latest)})")
    elif cum3 is not None and cum3 < 0:
        severity = "concern"
        explanation = f"3y cumulative FCF negative ({_money(cum3)}) — sustained cash burn"
    else:
        explanation = f"3y cumulative FCF positive ({_money(cum3) if cum3 is not None else 'n/a'})"

    first_v = _first_non_none(fcf_series)
    last_v = _last_non_none(fcf_series)
    if first_v is not None and last_v is not None:
        if abs(last_v - first_v) < 0.05 * (abs(first_v) + 1.0):
            direction = "stable"
        elif last_v > first_v:
            direction = "improving"
        else:
            direction = "deteriorating"
    else:
        direction = "stable"

    return TrendMetric(
        name="Cumulative FCF",
        values_by_period=_series_with_labels(fcf_series, labels),
        direction=direction,
        cagr_or_trend=cum3,
        severity=severity,
        explanation=explanation,
    )


def _trend_retained_earnings(re_series: list, ta_series: list,
                             labels: list) -> Optional[TrendMetric]:
    """Retained earnings trajectory; combine slope with latest-RE checks."""
    nn = _non_none(re_series)
    if len(nn) < 3:
        return None

    slope = _trend_slope(nn)
    latest_re = _last_non_none(re_series)
    latest_ta = _last_non_none(ta_series)

    severity: Optional[str] = None
    explanation: str

    # Severity logic: slope strongly negative and |RE| > 50% TA -> severe
    re_to_ta: Optional[float] = None
    if latest_re is not None and latest_ta and latest_ta > 0:
        re_to_ta = latest_re / latest_ta

    # Heuristic "strongly negative" slope: |slope| > 5% of mean(|RE|) per period
    mean_abs = statistics.fmean(abs(v) for v in nn) if nn else 0
    strong_neg = slope is not None and mean_abs > 0 and slope < -0.05 * mean_abs

    if (slope is not None and slope < 0 and latest_re is not None and latest_re < 0
            and re_to_ta is not None and re_to_ta < -0.50):
        severity = "severe"
        explanation = (f"Accumulated deficit deepening: latest RE {_money(latest_re)} "
                       f"= {re_to_ta*100:+.0f}% of total assets")
    elif (slope is not None and slope < 0 and latest_re is not None and latest_re < 0):
        severity = "concern"
        explanation = (f"Negative RE trajectory: trending lower with "
                       f"latest RE {_money(latest_re)}")
    elif strong_neg and latest_re is not None and latest_re > 0:
        # Strong negative slope but still positive RE — early warning
        severity = "concern"
        explanation = f"RE trajectory negative ({_money(latest_re)} latest); watchpoint"
    else:
        explanation = (f"RE trajectory: latest {_money(latest_re) if latest_re is not None else 'n/a'}")

    first_v = _first_non_none(re_series)
    last_v = _last_non_none(re_series)
    if first_v is not None and last_v is not None:
        delta = last_v - first_v
        if abs(delta) < 0.05 * (abs(first_v) + 1.0):
            direction = "stable"
        elif delta > 0:
            direction = "improving"
        else:
            direction = "deteriorating"
    else:
        direction = "stable"

    return TrendMetric(
        name="Retained earnings ($)",
        values_by_period=_series_with_labels(re_series, labels),
        direction=direction,
        cagr_or_trend=slope,
        severity=severity,
        explanation=explanation,
    )


def _trend_current_ratio(ca_series: list, cl_series: list,
                         labels: list) -> Optional[TrendMetric]:
    """Current ratio trend; thresholds 1.5x->1.2x concern, <1.0x severe."""
    ratios = _ratio_series(ca_series, cl_series, skip_nonpositive_denom=True)
    nn = _non_none(ratios)
    if len(nn) < 3:
        return None

    first_v = _first_non_none(ratios)
    last_v = _last_non_none(ratios)
    min_v = min(nn)

    severity: Optional[str] = None
    explanation: str
    if min_v < 1.0:
        severity = "severe"
        explanation = (f"Liquidity stress: current ratio crossed below 1.0x "
                       f"(min {min_v:.2f}x; latest {last_v:.2f}x)")
    elif (first_v is not None and last_v is not None
          and first_v > 1.5 and last_v < 1.2):
        severity = "concern"
        explanation = (f"Liquidity erosion: current ratio "
                       f"{first_v:.2f}x -> {last_v:.2f}x")
    elif last_v is not None and last_v < 1.2:
        severity = "concern"
        explanation = f"Thin working-capital cushion: {last_v:.2f}x latest"
    else:
        explanation = (f"Current ratio trajectory: "
                       f"{first_v:.2f}x -> {last_v:.2f}x")

    direction = _classify_direction(nn, tol=0.10, improve_is_up=True)

    return TrendMetric(
        name="Current ratio",
        values_by_period=_series_with_labels(ratios, labels),
        direction=direction,
        cagr_or_trend=_trend_slope(nn),
        severity=severity,
        explanation=explanation,
    )


def _trend_interest_coverage(ebit_series: list, ie_series: list,
                             labels: list) -> Optional[TrendMetric]:
    """EBIT / Interest expense trend; 3x->2x concern, <1x severe."""
    ratios = _ratio_series(ebit_series, ie_series, skip_nonpositive_denom=True)
    nn = _non_none(ratios)
    if len(nn) < 3:
        return None

    first_v = _first_non_none(ratios)
    last_v = _last_non_none(ratios)
    min_v = min(nn)

    severity: Optional[str] = None
    explanation: str
    if min_v < 1.0:
        severity = "severe"
        explanation = (f"Interest coverage below 1x at some point "
                       f"(min {min_v:.2f}x; latest {last_v:.2f}x)")
    elif (first_v is not None and last_v is not None
          and first_v > 3.0 and last_v < 2.0):
        severity = "concern"
        explanation = (f"Coverage erosion: "
                       f"{first_v:.1f}x -> {last_v:.1f}x")
    elif last_v is not None and last_v < 2.0:
        severity = "concern"
        explanation = f"Thin interest coverage: {last_v:.2f}x latest"
    else:
        explanation = (f"Coverage trajectory: "
                       f"{first_v:.1f}x -> {last_v:.1f}x")

    direction = _classify_direction(nn, tol=0.25, improve_is_up=True)

    return TrendMetric(
        name="Interest coverage (EBIT / IntExp)",
        values_by_period=_series_with_labels(ratios, labels),
        direction=direction,
        cagr_or_trend=_trend_slope(nn),
        severity=severity,
        explanation=explanation,
    )


# ---------------------------------------------------------------------------
# Formatting helpers (kept local — don't depend on credit_analysis.py)
# ---------------------------------------------------------------------------

def _money(x: Optional[float]) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "n/a"
    if abs(x) >= 1e9:
        return f"${x/1e9:.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:.1f}K"
    return f"${x:.0f}"


def _fmt_cell(name: str, value: Optional[float]) -> str:
    """Format a cell of the trend table based on metric semantics."""
    if value is None:
        return "n/a"
    if "margin" in name.lower():
        return f"{value*100:.1f}%"
    if name.startswith("Debt / EBITDA"):
        return f"{value:.2f}x"
    if "coverage" in name.lower():
        return f"{value:.2f}x"
    if "current ratio" in name.lower():
        return f"{value:.2f}x"
    if "FCF / Sales" in name:
        return f"{value*100:.1f}%"
    # Dollar levels
    if name.startswith("Revenue") or name.startswith("Total debt") \
            or name.startswith("Retained earnings") or name.startswith("Cumulative FCF"):
        return _money(value)
    return f"{value:.2f}"


def _flag_driver(metric: TrendMetric) -> Optional[dict]:
    """Convert a flagged TrendMetric to a top_risk_drivers-shaped dict."""
    if metric.severity is None:
        return None
    # Compose a short "value" string
    val_str: str
    if metric.cagr_or_trend is not None:
        if "margin" in metric.name.lower():
            val_str = f"{metric.cagr_or_trend*10000:+.0f} bps slope/yr"
        elif metric.name.startswith("Revenue") or metric.name.startswith("Total debt"):
            val_str = f"3y CAGR {metric.cagr_or_trend*100:+.1f}%"
        elif metric.name == "Debt / EBITDA":
            last = metric.values_by_period[-1][1]
            first = metric.values_by_period[0][1]
            if last is not None and first is not None:
                val_str = f"{first:.1f}x -> {last:.1f}x"
            else:
                val_str = f"slope {metric.cagr_or_trend:+.2f}/period"
        elif "FCF / Sales" in metric.name:
            val_str = f"CV = {metric.cagr_or_trend:.2f}"
        else:
            val_str = f"trend {metric.cagr_or_trend:+.3f}/period"
    else:
        val_str = metric.direction

    # Driver label maps to a concise consulting-style name
    driver_label = {
        "Revenue ($)": "Revenue trajectory",
        "EBITDA margin": "EBITDA margin compression",
        "EBIT margin": "EBIT margin compression",
        "Total debt ($)": "Debt build-up",
        "Debt / EBITDA": "Leverage build-up",
        "FCF / Sales (volatility)": "FCF volatility",
        "Cumulative FCF": "Sustained cash burn",
        "Retained earnings ($)": "Retained earnings erosion",
        "Current ratio": "Liquidity deterioration",
        "Interest coverage (EBIT / IntExp)": "Coverage erosion",
    }.get(metric.name, metric.name)

    return {
        "driver": driver_label,
        "value": val_str,
        "explanation": metric.explanation,
        "severity": metric.severity,  # "concern" | "severe"
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def compute_trend_signals(current: object,
                          historical: list,
                          period_labels: Optional[list] = None) -> TrendAnalysis:
    """Compute multi-period trend signals.

    Parameters
    ----------
    current : CompanyFinancials-like
        Latest-period snapshot. Read via getattr so we don't import the type.
    historical : list[CompanyFinancials-like]
        Older snapshots, oldest -> newest, NOT including current.
    period_labels : list[str], optional
        One label per period (historical + current). Defaults to FY-N + TTM.

    Skips any metric that has fewer than 3 non-None data points across the
    combined series. Adds notes documenting skipped metrics.
    """
    snapshots = list(historical) + [current]
    n = len(snapshots)
    notes: list = []

    if period_labels is None:
        labels = _default_labels(len(historical))
    elif len(period_labels) != n:
        notes.append(
            f"period_labels length ({len(period_labels)}) does not match "
            f"snapshot count ({n}); defaulting to FY-N labels"
        )
        labels = _default_labels(len(historical))
    else:
        labels = list(period_labels)

    # Extract every series upfront
    sales = _extract_series(snapshots, "sales_ttm")
    ebit = _extract_series(snapshots, "ebit_ttm")
    ebitda = _extract_series(snapshots, "ebitda_ttm")
    ie = _extract_series(snapshots, "interest_expense_ttm")
    debt = _extract_series(snapshots, "total_debt")
    fcf = _extract_series(snapshots, "fcf_ttm")
    re_ = _extract_series(snapshots, "retained_earnings")
    ca = _extract_series(snapshots, "current_assets")
    cl = _extract_series(snapshots, "current_liabilities")
    ta = _extract_series(snapshots, "total_assets")

    metrics: dict = {}

    def _maybe_add(key: str, m: Optional[TrendMetric]) -> None:
        if m is None:
            notes.append(f"{key}: skipped (insufficient data, <3 non-None points)")
            return
        metrics[key] = m

    _maybe_add("revenue", _trend_revenue(sales, labels))
    _maybe_add("ebitda_margin", _trend_margin(ebitda, sales, labels, "EBITDA"))
    _maybe_add("ebit_margin", _trend_margin(ebit, sales, labels, "EBIT"))
    _maybe_add("total_debt", _trend_debt(debt, labels))
    _maybe_add("leverage", _trend_leverage(debt, ebitda, labels))
    _maybe_add("fcf_volatility", _trend_fcf_volatility(fcf, sales, labels))
    _maybe_add("cumulative_fcf", _trend_cumulative_fcf(fcf, labels))
    _maybe_add("retained_earnings", _trend_retained_earnings(re_, ta, labels))
    _maybe_add("current_ratio", _trend_current_ratio(ca, cl, labels))
    _maybe_add("interest_coverage", _trend_interest_coverage(ebit, ie, labels))

    # Collect flagged drivers (severe before concern)
    flagged: list = []
    for m in metrics.values():
        d = _flag_driver(m)
        if d is not None:
            flagged.append(d)
    sev_order = {"severe": 0, "concern": 1}
    flagged.sort(key=lambda d: sev_order.get(d["severity"], 99))

    return TrendAnalysis(
        n_periods=n,
        period_labels=labels,
        metrics=metrics,
        flagged_drivers=flagged,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Markdown section
# ---------------------------------------------------------------------------

# Display order for the markdown table
_DISPLAY_ORDER = [
    ("revenue",            "Revenue ($)"),
    ("ebitda_margin",      "EBITDA margin"),
    ("ebit_margin",        "EBIT margin"),
    ("total_debt",         "Total debt ($)"),
    ("leverage",           "Debt / EBITDA"),
    ("fcf_volatility",     "FCF / Sales"),
    ("cumulative_fcf",     "Cumulative FCF"),
    ("retained_earnings",  "Retained earnings ($)"),
    ("current_ratio",      "Current ratio"),
    ("interest_coverage",  "Interest coverage (EBIT / IntExp)"),
]


def format_trend_section(analysis: TrendAnalysis) -> str:
    """Markdown section ready to drop into the credit memo."""
    lines: list[str] = []
    lines.append(f"## TREND ANALYSIS ({analysis.n_periods}-period history)")
    lines.append("")

    if not analysis.metrics:
        lines.append("No trend metrics could be computed "
                     "(insufficient historical data — need >=3 non-None points).")
        if analysis.notes:
            lines.append("")
            for note in analysis.notes:
                lines.append(f"- {note}")
        return "\n".join(lines)

    # Header row
    label_row = "| Metric | " + " | ".join(analysis.period_labels) + " | Direction |"
    sep_row = "|" + "|".join(["---"] * (len(analysis.period_labels) + 2)) + "|"
    lines.append(label_row)
    lines.append(sep_row)

    for key, display_name in _DISPLAY_ORDER:
        m = analysis.metrics.get(key)
        if m is None:
            continue
        cells = []
        for _, v in m.values_by_period:
            cells.append(_fmt_cell(m.name, v))
        lines.append(f"| {display_name} | " + " | ".join(cells) +
                     f" | {m.direction} |")

    # Flagged trends
    lines.append("")
    if analysis.flagged_drivers:
        lines.append("Flagged trends:")
        for d in analysis.flagged_drivers:
            lines.append(f"- **{d['driver']} ({d['severity']})**: "
                         f"{d['explanation']}")
    else:
        lines.append("No trends crossed concern/severe thresholds.")

    if analysis.notes:
        lines.append("")
        lines.append("Notes:")
        for note in analysis.notes:
            lines.append(f"- {note}")

    return "\n".join(lines)
