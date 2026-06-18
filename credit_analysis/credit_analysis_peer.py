"""Peer-derived plumbing for the credit-analysis skill.

Purpose: unlock structural credit models (Merton, CreditGrades, CHS,
Bharath-Shumway naive) for PRIVATE companies by proxying their equity vol
from a basket of public peers, and provide peer-relative ratio context
alongside the standard credit memo.

Public API:
  estimate_private_equity_vol(peer_tickers, size_adjustment, vol_window_days)
      -> PeerVolEstimate    # median annualized log-return vol, size-adjusted
  fetch_peer_benchmarks(peer_tickers)
      -> PeerBenchmarks     # industry-median TTM ratios across the peer set
  compare_to_peers(subject_ratios, benchmarks)
      -> PeerComparison     # subject vs peer median, severity flags
  format_peer_section(comparison)
      -> markdown string    # ready to drop into format_memo() output

Peer-selection responsibility is on the caller. Size adjustment of 1.2x is
illustrative — Falkenstein-Boral-Carty (1999) and Moody's KMV RiskCalc
papers find private firms run roughly 15-30% higher asset vol than
size-and-sector-matched listed peers; we default to the midpoint. Override
via the size_adjustment kwarg.

Usage (standalone):
    import credit_analysis_peer as cp
    est = cp.estimate_private_equity_vol(['GWW', 'FAST', 'MSM'])
    bm = cp.fetch_peer_benchmarks(['GWW', 'FAST', 'MSM'])
    comp = cp.compare_to_peers({'gross_margin': 0.28, ...}, bm)
    print(cp.format_peer_section(comp))

Usage (wired into analyze()): see INTEGRATION SPEC in this module's commit
message — the orchestrator stitches CompanyFinancials.peer_tickers into
analyze() so the peer-vol fallback fires automatically for private firms.
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from typing import Optional

warnings.filterwarnings("ignore")

import numpy as np
import yfinance as yf


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class PeerVolEstimate:
    median_vol: Optional[float]      # annualized log return vol, ALREADY size-adjusted
    raw_median_vol: Optional[float]  # before size adjustment
    size_adjustment: float           # multiplier applied (default 1.2)
    peer_count: int                  # how many peers' vol could be computed
    peer_vol_detail: dict            # ticker -> vol; for transparency
    notes: list                      # caveats / skipped peers


@dataclass
class PeerBenchmarks:
    """Industry-median ratios computed from a basket of public peers.

    All ratios are TTM (most recent available); medians across the peer set.
    """
    peer_tickers: list
    peer_count: int
    median_revenue_growth_1y: Optional[float]
    median_gross_margin: Optional[float]
    median_ebitda_margin: Optional[float]
    median_debt_to_ebitda: Optional[float]
    median_current_ratio: Optional[float]
    median_interest_coverage: Optional[float]
    median_leverage_total_debt_to_total_assets: Optional[float]
    peer_detail: dict   # ticker -> dict of its ratios
    notes: list


@dataclass
class PeerComparison:
    """Subject company's ratios compared against peer medians."""
    benchmarks: PeerBenchmarks
    subject_ratios: dict          # name -> value
    deltas: dict                  # name -> (subject - peer_median) raw difference
    flagged_worse_than_peer: list # list[dict] {"ratio", "subject", "peer_median", "delta", "severity"}
    notes: list


# ---------------------------------------------------------------------------
# yfinance helpers
# ---------------------------------------------------------------------------

def _safe_row(df, names: list) -> Optional[float]:
    """Pull the latest value for the first matching row in a yfinance frame.

    Returns None if no name matches or value isn't finite.
    """
    if df is None or getattr(df, "empty", True):
        return None
    for n in names:
        if n in df.index:
            try:
                v = float(df.loc[n].iloc[0])
                if math.isfinite(v):
                    return v
            except Exception:
                continue
    return None


def _sum_ttm(df, names: list, n: int = 4) -> Optional[float]:
    """Sum the first n quarterly columns for the first matching row."""
    if df is None or getattr(df, "empty", True) or df.shape[1] < n:
        return None
    for nm in names:
        if nm in df.index:
            try:
                v = float(df.loc[nm].iloc[:n].sum())
                if math.isfinite(v):
                    return v
            except Exception:
                continue
    return None


def _year_ago_ttm(df, names: list) -> Optional[float]:
    """Sum columns 4..8 (year-ago TTM) for the first matching row."""
    if df is None or getattr(df, "empty", True) or df.shape[1] < 8:
        return None
    for nm in names:
        if nm in df.index:
            try:
                v = float(df.loc[nm].iloc[4:8].sum())
                if math.isfinite(v):
                    return v
            except Exception:
                continue
    return None


# ---------------------------------------------------------------------------
# Volatility estimator
# ---------------------------------------------------------------------------

def _annualized_log_vol(ticker: str, vol_window_days: int) -> Optional[float]:
    """Annualized log-return vol from yfinance daily closes.

    Uses vol_window_days + 30 of history, drops NaN, takes the last
    vol_window_days log returns, multiplies stdev by sqrt(252).
    Returns None on any failure or insufficient data.
    """
    try:
        tk = yf.Ticker(ticker)
        # Request slightly more than the window to account for non-trading days
        hist = tk.history(period=f"{vol_window_days + 60}d", auto_adjust=True)
        if hist is None or hist.empty or "Close" not in hist.columns:
            return None
        closes = hist["Close"].dropna()
        if len(closes) < 30:
            return None
        log_ret = np.log(closes / closes.shift(1)).dropna().tail(vol_window_days)
        if len(log_ret) < 30:
            return None
        sigma = float(log_ret.std() * math.sqrt(252))
        if not math.isfinite(sigma) or sigma <= 0:
            return None
        return sigma
    except Exception:
        return None


def estimate_private_equity_vol(
    peer_tickers: list,
    size_adjustment: float = 1.2,
    vol_window_days: int = 252,
) -> PeerVolEstimate:
    """Estimate a private firm's equity vol from public peers.

    Returns a PeerVolEstimate with median (size-adjusted) annualized log-return
    vol across peers. Median is robust to outliers (Moody's KMV uses the same).
    Size adjustment defaults to 1.2x per Falkenstein-Boral-Carty (1999) and
    KMV RiskCalc; tune via the size_adjustment kwarg.
    """
    peer_vol_detail: dict = {}
    notes: list = []

    for t in peer_tickers:
        sigma = _annualized_log_vol(t, vol_window_days)
        if sigma is None:
            notes.append(f"{t}: skipped (insufficient history or fetch error)")
            continue
        peer_vol_detail[t] = sigma

    peer_count = len(peer_vol_detail)
    if peer_count < 2:
        notes.append(
            f"insufficient peer coverage ({peer_count} usable); "
            "vol estimate suppressed"
        )
        return PeerVolEstimate(
            median_vol=None,
            raw_median_vol=None,
            size_adjustment=size_adjustment,
            peer_count=peer_count,
            peer_vol_detail=peer_vol_detail,
            notes=notes,
        )

    raw_med = float(np.median(list(peer_vol_detail.values())))
    adjusted = raw_med * size_adjustment
    notes.append(
        f"size adjustment {size_adjustment:.2f}x applied to raw peer median "
        f"({raw_med:.1%}) -> {adjusted:.1%} (Falkenstein-Boral-Carty 1999 / "
        "KMV RiskCalc private-firm vol premium)"
    )
    return PeerVolEstimate(
        median_vol=adjusted,
        raw_median_vol=raw_med,
        size_adjustment=size_adjustment,
        peer_count=peer_count,
        peer_vol_detail=peer_vol_detail,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Peer benchmarks
# ---------------------------------------------------------------------------

# Row-name candidates yfinance uses for the underlying line items. Order
# matters — first match wins inside _safe_row / _sum_ttm.
_NAMES_REVENUE = ["Total Revenue", "Operating Revenue"]
_NAMES_GROSS_PROFIT = ["Gross Profit"]
_NAMES_EBITDA = ["EBITDA", "Normalized EBITDA"]
_NAMES_EBIT = ["EBIT", "Operating Income"]
_NAMES_INTEREST = ["Interest Expense", "Interest Expense Non Operating"]
_NAMES_DA = ["Reconciled Depreciation",
             "Depreciation And Amortization",
             "Depreciation Amortization Depletion"]
_NAMES_TOTAL_DEBT = ["Total Debt"]
_NAMES_STD = ["Current Debt", "Short Long Term Debt", "Short Term Debt"]
_NAMES_LTD = ["Long Term Debt"]
_NAMES_TOTAL_ASSETS = ["Total Assets"]
_NAMES_CURRENT_ASSETS = ["Current Assets", "Total Current Assets"]
_NAMES_CURRENT_LIAB = ["Current Liabilities", "Total Current Liabilities"]


def _peer_ratios(ticker: str) -> tuple[Optional[dict], list]:
    """Compute one peer's TTM ratios. Returns (ratios_dict or None, notes)."""
    notes: list = []
    try:
        tk = yf.Ticker(ticker)
        fin_q = getattr(tk, "quarterly_financials", None)
        fin_a = getattr(tk, "financials", None)
        bs_q = getattr(tk, "quarterly_balance_sheet", None)
        bs_a = getattr(tk, "balance_sheet", None)
        cf_q = getattr(tk, "quarterly_cashflow", None)
    except Exception as e:
        return None, [f"{ticker}: yfinance fetch error ({e})"]

    revenue = _sum_ttm(fin_q, _NAMES_REVENUE)
    if revenue is None:
        revenue = _safe_row(fin_a, _NAMES_REVENUE)

    revenue_prior = _year_ago_ttm(fin_q, _NAMES_REVENUE)

    gross_profit = _sum_ttm(fin_q, _NAMES_GROSS_PROFIT)
    if gross_profit is None:
        gross_profit = _safe_row(fin_a, _NAMES_GROSS_PROFIT)

    ebitda = _sum_ttm(fin_q, _NAMES_EBITDA)
    if ebitda is None:
        ebitda = _safe_row(fin_a, _NAMES_EBITDA)

    ebit = _sum_ttm(fin_q, _NAMES_EBIT)
    if ebit is None:
        ebit = _safe_row(fin_a, _NAMES_EBIT)

    # Reconstruct EBITDA if missing: EBIT + D&A (D&A typically positive in CF)
    if ebitda is None and ebit is not None:
        da = _sum_ttm(cf_q, _NAMES_DA)
        if da is not None:
            ebitda = ebit + abs(da)

    interest_exp = _sum_ttm(fin_q, _NAMES_INTEREST)
    if interest_exp is None:
        interest_exp = _safe_row(fin_a, _NAMES_INTEREST)

    # Balance sheet (point-in-time, latest)
    total_debt = _safe_row(bs_q, _NAMES_TOTAL_DEBT)
    if total_debt is None:
        total_debt = _safe_row(bs_a, _NAMES_TOTAL_DEBT)
    if total_debt is None:
        std = _safe_row(bs_q, _NAMES_STD) or _safe_row(bs_a, _NAMES_STD) or 0.0
        ltd = _safe_row(bs_q, _NAMES_LTD) or _safe_row(bs_a, _NAMES_LTD) or 0.0
        if std + ltd > 0:
            total_debt = std + ltd

    total_assets = _safe_row(bs_q, _NAMES_TOTAL_ASSETS) or _safe_row(bs_a, _NAMES_TOTAL_ASSETS)
    current_assets = _safe_row(bs_q, _NAMES_CURRENT_ASSETS) or _safe_row(bs_a, _NAMES_CURRENT_ASSETS)
    current_liab = _safe_row(bs_q, _NAMES_CURRENT_LIAB) or _safe_row(bs_a, _NAMES_CURRENT_LIAB)

    # Compute ratios (None where inputs are missing or denominators degenerate)
    def _div(a, b):
        if a is None or b is None or b == 0 or not math.isfinite(b):
            return None
        v = a / b
        return v if math.isfinite(v) else None

    rev_growth = None
    if revenue is not None and revenue_prior is not None and revenue_prior > 0:
        rev_growth = (revenue / revenue_prior) - 1.0

    gross_margin = _div(gross_profit, revenue)
    ebitda_margin = _div(ebitda, revenue)
    debt_to_ebitda = None
    if total_debt is not None and ebitda is not None and ebitda > 0:
        debt_to_ebitda = total_debt / ebitda
    current_ratio = _div(current_assets, current_liab)
    interest_coverage = None
    if ebit is not None and interest_exp is not None and interest_exp > 0:
        interest_coverage = ebit / interest_exp
    lev_td_ta = _div(total_debt, total_assets)

    ratios = {
        "revenue_growth_1y": rev_growth,
        "gross_margin": gross_margin,
        "ebitda_margin": ebitda_margin,
        "debt_to_ebitda": debt_to_ebitda,
        "current_ratio": current_ratio,
        "interest_coverage": interest_coverage,
        "leverage_total_debt_to_total_assets": lev_td_ta,
    }
    # If nothing was computable, treat as a skipped peer
    if all(v is None for v in ratios.values()):
        return None, [f"{ticker}: no ratios computable"]
    return ratios, notes


def fetch_peer_benchmarks(peer_tickers: list) -> PeerBenchmarks:
    """Fetch per-peer TTM ratios and return the cross-sectional medians.

    Each peer is wrapped in try/except so one bad ticker doesn't kill the run.
    """
    peer_detail: dict = {}
    notes: list = []

    for t in peer_tickers:
        try:
            ratios, sub_notes = _peer_ratios(t)
        except Exception as e:
            notes.append(f"{t}: unexpected error ({e})")
            continue
        notes.extend(sub_notes)
        if ratios is None:
            notes.append(f"{t}: skipped (no ratios)")
            continue
        peer_detail[t] = ratios

    peer_count = len(peer_detail)

    def _median(key: str) -> Optional[float]:
        vals = [d[key] for d in peer_detail.values() if d.get(key) is not None]
        vals = [v for v in vals if math.isfinite(v)]
        if not vals:
            return None
        return float(np.nanmedian(vals))

    return PeerBenchmarks(
        peer_tickers=list(peer_tickers),
        peer_count=peer_count,
        median_revenue_growth_1y=_median("revenue_growth_1y"),
        median_gross_margin=_median("gross_margin"),
        median_ebitda_margin=_median("ebitda_margin"),
        median_debt_to_ebitda=_median("debt_to_ebitda"),
        median_current_ratio=_median("current_ratio"),
        median_interest_coverage=_median("interest_coverage"),
        median_leverage_total_debt_to_total_assets=_median("leverage_total_debt_to_total_assets"),
        peer_detail=peer_detail,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Subject vs peer comparison
# ---------------------------------------------------------------------------

# Severity rules: (concern_threshold, severe_threshold, direction)
# direction = "lower_worse" (subject lower than peer is bad) or "higher_worse"
# concern fires if delta_signed >= concern_threshold; severe if >= severe_threshold
# (where delta_signed is recast so larger = worse)
_SEVERITY_RULES = {
    # ratio: (concern_gap, severe_gap, "lower_worse" or "higher_worse")
    "revenue_growth_1y":                       (0.05, 0.15, "lower_worse"),   # 5pp / 15pp
    "gross_margin":                            (0.05, 0.15, "lower_worse"),
    "ebitda_margin":                           (0.05, 0.15, "lower_worse"),
    "current_ratio":                           (0.50, 1.00, "lower_worse"),
    "interest_coverage":                       (2.0,  4.0,  "lower_worse"),
    "debt_to_ebitda":                          (1.5,  3.0,  "higher_worse"),
    "leverage_total_debt_to_total_assets":     (0.10, 0.20, "higher_worse"),
}


_BENCHMARK_FIELD = {
    "revenue_growth_1y": "median_revenue_growth_1y",
    "gross_margin": "median_gross_margin",
    "ebitda_margin": "median_ebitda_margin",
    "debt_to_ebitda": "median_debt_to_ebitda",
    "current_ratio": "median_current_ratio",
    "interest_coverage": "median_interest_coverage",
    "leverage_total_debt_to_total_assets": "median_leverage_total_debt_to_total_assets",
}


def compare_to_peers(subject_ratios: dict, benchmarks: PeerBenchmarks) -> PeerComparison:
    """Compare subject's ratios against peer-median benchmarks.

    subject_ratios: keys matching _SEVERITY_RULES; missing keys are skipped.
    Each comparison produces delta = subject - peer_median (raw difference).
    Flagged entries carry severity = "concern" or "severe" per _SEVERITY_RULES.
    """
    deltas: dict = {}
    flagged: list = []
    notes: list = []

    for ratio_name, rule in _SEVERITY_RULES.items():
        concern_gap, severe_gap, direction = rule
        subj = subject_ratios.get(ratio_name)
        peer_med = getattr(benchmarks, _BENCHMARK_FIELD[ratio_name])
        if subj is None or peer_med is None:
            continue
        if not (isinstance(subj, (int, float)) and math.isfinite(subj)):
            continue
        delta = float(subj) - float(peer_med)
        deltas[ratio_name] = delta

        # gap_worse: larger value = worse
        if direction == "lower_worse":
            gap_worse = -delta  # subject below peer is positive "worse" gap
        else:
            gap_worse = delta   # subject above peer is positive "worse" gap

        severity = None
        if gap_worse >= severe_gap:
            severity = "severe"
        elif gap_worse >= concern_gap:
            severity = "concern"

        if severity:
            flagged.append({
                "ratio": ratio_name,
                "subject": float(subj),
                "peer_median": float(peer_med),
                "delta": delta,
                "severity": severity,
            })

    if benchmarks.peer_count < 3:
        notes.append(
            f"only {benchmarks.peer_count} peer(s) with usable data; "
            "medians are noisy"
        )

    return PeerComparison(
        benchmarks=benchmarks,
        subject_ratios=dict(subject_ratios),
        deltas=deltas,
        flagged_worse_than_peer=flagged,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Markdown formatter
# ---------------------------------------------------------------------------

# Display config per ratio: (label, format_fn, delta_format_fn)
def _fmt_pct(x: Optional[float]) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    return f"{x * 100:.1f}%"


def _fmt_pp(x: Optional[float]) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    return f"{x * 100:+.1f}pp"


def _fmt_x(x: Optional[float]) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    return f"{x:.2f}x"


def _fmt_delta_x(x: Optional[float]) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    return f"{x:+.2f}x"


_DISPLAY = [
    # (key, label, value_fmt, delta_fmt)
    ("revenue_growth_1y", "Revenue Growth (1y)", _fmt_pct, _fmt_pp),
    ("gross_margin", "Gross Margin", _fmt_pct, _fmt_pp),
    ("ebitda_margin", "EBITDA Margin", _fmt_pct, _fmt_pp),
    ("debt_to_ebitda", "Debt / EBITDA", _fmt_x, _fmt_delta_x),
    ("current_ratio", "Current Ratio", _fmt_x, _fmt_delta_x),
    ("interest_coverage", "Interest Coverage", _fmt_x, _fmt_delta_x),
    ("leverage_total_debt_to_total_assets", "Total Debt / Total Assets", _fmt_pct, _fmt_pp),
]


def format_peer_section(comparison: PeerComparison) -> str:
    """Return a markdown section ready to drop into the credit memo."""
    bm = comparison.benchmarks
    lines: list[str] = []
    lines.append("## PEER COMPARISON")
    lines.append("")
    peer_set_str = ", ".join(bm.peer_tickers) if bm.peer_tickers else "(none)"
    lines.append(
        f"Peer set: {{{peer_set_str}}} "
        f"({len(bm.peer_tickers)} peers, {bm.peer_count} with usable data)"
    )
    lines.append("")
    lines.append("| Ratio | Subject | Peer Median | Delta | Flag |")
    lines.append("|---|---|---|---|---|")

    flagged_by_ratio = {f["ratio"]: f["severity"] for f in comparison.flagged_worse_than_peer}

    for key, label, vfmt, dfmt in _DISPLAY:
        subj = comparison.subject_ratios.get(key)
        peer_med = getattr(bm, _BENCHMARK_FIELD[key])
        delta = comparison.deltas.get(key)
        flag = flagged_by_ratio.get(key, "")
        if flag == "":
            flag_disp = "—"
        else:
            flag_disp = flag
        lines.append(
            f"| {label} | {vfmt(subj)} | {vfmt(peer_med)} | "
            f"{dfmt(delta)} | {flag_disp} |"
        )

    lines.append("")
    if comparison.flagged_worse_than_peer:
        lines.append("Notable gaps:")
        # severe first, then concern
        order = {"severe": 0, "concern": 1}
        sorted_flags = sorted(
            comparison.flagged_worse_than_peer,
            key=lambda f: (order.get(f["severity"], 99), f["ratio"]),
        )
        for f in sorted_flags:
            key = f["ratio"]
            label = next((lbl for k, lbl, _, _ in _DISPLAY if k == key), key)
            _, _, _, dfmt = next(((k, lbl, v, d) for k, lbl, v, d in _DISPLAY if k == key),
                                 (key, key, _fmt_x, _fmt_delta_x))
            lines.append(
                f"- {label}: subject {f['subject']:.3g} vs peer median "
                f"{f['peer_median']:.3g} (delta {dfmt(f['delta'])}, {f['severity']})"
            )
    else:
        lines.append("No ratios flagged worse than peer median above the concern threshold.")

    if comparison.notes:
        lines.append("")
        lines.append("Notes:")
        for n in comparison.notes:
            lines.append(f"- {n}")

    if bm.notes:
        # Surface only data-quality notes that mention skipped peers
        skipped = [n for n in bm.notes if "skipped" in n or "error" in n]
        if skipped:
            lines.append("")
            lines.append("Peer data quality:")
            for n in skipped:
                lines.append(f"- {n}")

    return "\n".join(lines)
