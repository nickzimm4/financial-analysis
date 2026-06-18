"""Covenant headroom signal for credit analysis.

Most private bank-debt loan agreements carry financial covenants (max
Debt/EBITDA, min interest coverage, min current ratio, min EBITDA floor,
and sometimes custom CapEx or working-capital tests). "Headroom" measures
how much cushion the borrower has before tripping a covenant; tightening
covenants are a standard credit memo signal independent of PD.

Standalone module: does NOT mutate credit_analysis.py. Designed to be
wired in by an orchestrator (see INTEGRATION SPEC in the task brief).

Public API:
  evaluate_covenants(fin, covenants) -> CovenantAnalysis
  format_covenant_section(analysis) -> markdown string

Severity bands (applied to headroom = signed cushion):
  headroom < 0%        -> "breach"  (in violation now)
  0% <= headroom < 10% -> "severe"  (small deterioration trips covenant)
  10% <= headroom < 25%-> "concern" (meaningful cushion erosion)
  headroom >= 25%      -> None      (adequate)

Expected attributes on CompanyFinancials-like objects (duck-typed via
getattr): total_debt, ebitda_ttm, ebit_ttm, interest_expense_ttm,
current_assets, current_liabilities.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class CovenantInputs:
    """Loan covenant thresholds supplied by the analyst.

    Each is optional. If None, the corresponding covenant is not analyzed.
    Custom covenants go in `custom` with shape:
      {"covenant_name": {"actual": float, "limit": float, "direction": "max"|"min"}}
    """
    max_debt_to_ebitda: Optional[float] = None      # e.g., 4.0
    min_interest_coverage: Optional[float] = None   # e.g., 2.0 (EBIT/IntExp)
    min_current_ratio: Optional[float] = None       # e.g., 1.2
    min_ebitda_absolute: Optional[float] = None     # absolute $; e.g., 10e6
    max_capex_to_ebitda: Optional[float] = None     # e.g., 0.5
    min_working_capital: Optional[float] = None     # absolute $
    custom: dict = field(default_factory=dict)


@dataclass
class CovenantStatus:
    name: str
    actual: Optional[float]
    limit: float
    direction: str                  # "max" or "min"
    headroom_pct: Optional[float]   # signed cushion before breach (decimal)
    severity: Optional[str]         # None | "concern" | "severe" | "breach"
    explanation: str


@dataclass
class CovenantAnalysis:
    statuses: list                  # list[CovenantStatus]
    n_breached: int
    n_severe: int
    n_concern: int
    flagged_drivers: list           # list[dict] for risk-driver consumption
    notes: list


# ---------------------------------------------------------------------------
# Headroom / severity helpers
# ---------------------------------------------------------------------------

def _headroom(actual: float, limit: float, direction: str) -> Optional[float]:
    """Signed cushion before breach as a fraction of the limit.

    - "max" covenants: breach when actual > limit. headroom = (limit-actual)/limit
    - "min" covenants: breach when actual < limit. headroom = (actual-limit)/|limit|

    Using |limit| for "min" handles negative floors (e.g., min working capital
    of -$5M) without flipping the sign of the cushion.
    """
    if limit == 0:
        # Avoid div-by-zero; absolute difference can't be normalized
        return None
    if direction == "max":
        return (limit - actual) / limit
    if direction == "min":
        return (actual - limit) / abs(limit)
    return None


def _severity(headroom: Optional[float]) -> Optional[str]:
    if headroom is None:
        return None
    if headroom < 0:
        return "breach"
    if headroom < 0.10:
        return "severe"
    if headroom < 0.25:
        return "concern"
    return None


def _fmt_x(v: float) -> str:
    """Format multiples (2.5x) — used for ratio covenants."""
    return f"{v:.2f}x"


def _fmt_money(v: float) -> str:
    if abs(v) >= 1e9:
        return f"${v/1e9:.2f}B"
    if abs(v) >= 1e6:
        return f"${v/1e6:.1f}M"
    if abs(v) >= 1e3:
        return f"${v/1e3:.1f}K"
    return f"${v:.0f}"


def _fmt_pct_signed(p: Optional[float]) -> str:
    if p is None:
        return "n/a"
    return f"{p*100:+.1f}%"


# ---------------------------------------------------------------------------
# Per-covenant evaluators
# ---------------------------------------------------------------------------

def _eval_one(name: str, actual: Optional[float], limit: float, direction: str,
              actual_fmt, limit_fmt=None) -> CovenantStatus:
    """Build a CovenantStatus from a single actual/limit pair.

    actual_fmt / limit_fmt: callables mapping float -> str for display.
    """
    if limit_fmt is None:
        limit_fmt = actual_fmt

    if actual is None:
        return CovenantStatus(
            name=name, actual=None, limit=limit, direction=direction,
            headroom_pct=None, severity=None,
            explanation=f"{name}: actual not available — covenant not evaluated",
        )

    hr = _headroom(actual, limit, direction)
    sev = _severity(hr)

    word = "maximum" if direction == "max" else "minimum"
    actual_s = actual_fmt(actual)
    limit_s = limit_fmt(limit)
    hr_s = _fmt_pct_signed(hr)

    if sev == "breach":
        exp = (f"{name} {actual_s} vs covenant {word} {limit_s} "
               f"— IN BREACH (headroom {hr_s})")
    elif sev == "severe":
        exp = (f"{name} {actual_s} vs covenant {word} {limit_s} "
               f"— {hr_s} cushion (severe — covenant trip likely on "
               f"small deterioration)")
    elif sev == "concern":
        exp = (f"{name} {actual_s} vs covenant {word} {limit_s} "
               f"— {hr_s} cushion (concern — material cushion erosion)")
    else:
        exp = (f"{name} {actual_s} vs covenant {word} {limit_s} "
               f"— {hr_s} cushion (no flag — adequate headroom)")

    return CovenantStatus(
        name=name, actual=float(actual), limit=float(limit),
        direction=direction, headroom_pct=hr, severity=sev,
        explanation=exp,
    )


def _compute_debt_to_ebitda(fin) -> Optional[float]:
    td = getattr(fin, "total_debt", None)
    eb = getattr(fin, "ebitda_ttm", None)
    if td is None or eb is None or eb <= 0:
        return None
    return td / eb


def _compute_interest_coverage(fin) -> Optional[float]:
    ebit = getattr(fin, "ebit_ttm", None)
    ie = getattr(fin, "interest_expense_ttm", None)
    if ebit is None or ie is None or ie <= 0:
        return None
    return ebit / ie


def _compute_current_ratio(fin) -> Optional[float]:
    ca = getattr(fin, "current_assets", None)
    cl = getattr(fin, "current_liabilities", None)
    if ca is None or cl is None or cl <= 0:
        return None
    return ca / cl


def _compute_ebitda_absolute(fin) -> Optional[float]:
    return getattr(fin, "ebitda_ttm", None)


def _compute_working_capital(fin) -> Optional[float]:
    ca = getattr(fin, "current_assets", None)
    cl = getattr(fin, "current_liabilities", None)
    if ca is None or cl is None:
        return None
    return ca - cl


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def evaluate_covenants(fin, covenants: CovenantInputs) -> CovenantAnalysis:
    """Evaluate every supplied covenant against the financials.

    `fin` is duck-typed; each covenant is wrapped in its own try block so
    one bad input doesn't kill the rest of the analysis.
    """
    statuses: list = []
    notes: list = []

    # ---- Debt / EBITDA (max) ----
    if covenants.max_debt_to_ebitda is not None:
        try:
            actual = _compute_debt_to_ebitda(fin)
            if actual is None:
                notes.append("Debt/EBITDA: skipped — total_debt or positive "
                             "EBITDA not available")
            statuses.append(_eval_one(
                "Debt / EBITDA", actual,
                float(covenants.max_debt_to_ebitda), "max", _fmt_x,
            ))
        except Exception as e:
            notes.append(f"Debt/EBITDA: evaluation error — {e}")

    # ---- Interest coverage (min) ----
    if covenants.min_interest_coverage is not None:
        try:
            actual = _compute_interest_coverage(fin)
            if actual is None:
                notes.append("Interest coverage: skipped — EBIT or positive "
                             "interest expense not available")
            statuses.append(_eval_one(
                "Interest Coverage", actual,
                float(covenants.min_interest_coverage), "min", _fmt_x,
            ))
        except Exception as e:
            notes.append(f"Interest coverage: evaluation error — {e}")

    # ---- Current ratio (min) ----
    if covenants.min_current_ratio is not None:
        try:
            actual = _compute_current_ratio(fin)
            if actual is None:
                notes.append("Current ratio: skipped — current_assets or "
                             "positive current_liabilities not available")
            statuses.append(_eval_one(
                "Current Ratio", actual,
                float(covenants.min_current_ratio), "min", _fmt_x,
            ))
        except Exception as e:
            notes.append(f"Current ratio: evaluation error — {e}")

    # ---- EBITDA absolute floor (min) ----
    if covenants.min_ebitda_absolute is not None:
        try:
            actual = _compute_ebitda_absolute(fin)
            if actual is None:
                notes.append("EBITDA floor: skipped — ebitda_ttm not available")
            statuses.append(_eval_one(
                "EBITDA Floor", actual,
                float(covenants.min_ebitda_absolute), "min", _fmt_money,
            ))
        except Exception as e:
            notes.append(f"EBITDA floor: evaluation error — {e}")

    # ---- CapEx / EBITDA (max) ----
    if covenants.max_capex_to_ebitda is not None:
        # Caller must supply CapEx separately — not on standard CompanyFinancials
        capex = getattr(fin, "capex_ttm", None)
        eb = getattr(fin, "ebitda_ttm", None)
        actual: Optional[float] = None
        if capex is None:
            notes.append("CapEx/EBITDA: skipped — caller did not supply "
                         "`capex_ttm` on the financials object")
        elif eb is None or eb <= 0:
            notes.append("CapEx/EBITDA: skipped — positive EBITDA not available")
        else:
            try:
                actual = abs(capex) / eb  # CapEx commonly signed negative in CF
            except Exception as e:
                notes.append(f"CapEx/EBITDA: evaluation error — {e}")
        try:
            statuses.append(_eval_one(
                "CapEx / EBITDA", actual,
                float(covenants.max_capex_to_ebitda), "max", _fmt_x,
            ))
        except Exception as e:
            notes.append(f"CapEx/EBITDA: build status error — {e}")

    # ---- Working capital (min, absolute $) ----
    if covenants.min_working_capital is not None:
        try:
            actual = _compute_working_capital(fin)
            if actual is None:
                notes.append("Working capital: skipped — current_assets or "
                             "current_liabilities not available")
            statuses.append(_eval_one(
                "Working Capital", actual,
                float(covenants.min_working_capital), "min", _fmt_money,
            ))
        except Exception as e:
            notes.append(f"Working capital: evaluation error — {e}")

    # ---- Custom covenants ----
    for cname, spec in (covenants.custom or {}).items():
        try:
            actual = spec.get("actual")
            limit = spec.get("limit")
            direction = spec.get("direction", "max")
            if limit is None or direction not in ("max", "min"):
                notes.append(f"Custom covenant '{cname}': skipped — needs "
                             f"`limit` and `direction` in ('max','min')")
                continue
            statuses.append(_eval_one(
                cname,
                float(actual) if actual is not None else None,
                float(limit), direction, _fmt_x,
            ))
        except Exception as e:
            notes.append(f"Custom covenant '{cname}': evaluation error — {e}")

    # Aggregate counts + risk-driver promotions
    n_breached = sum(1 for s in statuses if s.severity == "breach")
    n_severe = sum(1 for s in statuses if s.severity == "severe")
    n_concern = sum(1 for s in statuses if s.severity == "concern")

    flagged_drivers: list = []
    for s in statuses:
        if s.severity in ("breach", "severe"):
            sev_int = 2
        elif s.severity == "concern":
            sev_int = 1
        else:
            continue
        # Display value: use raw actual rendered with the same formatter
        if s.name in ("EBITDA Floor", "Working Capital"):
            actual_disp = _fmt_money(s.actual) if s.actual is not None else "n/a"
            limit_disp = _fmt_money(s.limit)
        else:
            actual_disp = _fmt_x(s.actual) if s.actual is not None else "n/a"
            limit_disp = _fmt_x(s.limit)
        flagged_drivers.append({
            "driver": f"Covenant: {s.name} ({s.severity})",
            "value": f"{actual_disp} vs {limit_disp} {s.direction}",
            "explanation": s.explanation,
            "severity": sev_int,
        })

    return CovenantAnalysis(
        statuses=statuses,
        n_breached=n_breached,
        n_severe=n_severe,
        n_concern=n_concern,
        flagged_drivers=flagged_drivers,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Markdown formatting
# ---------------------------------------------------------------------------

def _row_actual(s: CovenantStatus) -> str:
    if s.actual is None:
        return "n/a"
    if s.name in ("EBITDA Floor", "Working Capital"):
        return _fmt_money(s.actual)
    return _fmt_x(s.actual)


def _row_limit(s: CovenantStatus) -> str:
    if s.name in ("EBITDA Floor", "Working Capital"):
        return _fmt_money(s.limit)
    return _fmt_x(s.limit)


def _row_status(s: CovenantStatus) -> str:
    return s.severity if s.severity is not None else "—"


def format_covenant_section(analysis: CovenantAnalysis) -> str:
    """Markdown section ready to drop into the credit memo."""
    lines: list[str] = []
    lines.append("## COVENANT HEADROOM")
    lines.append("")

    if not analysis.statuses:
        lines.append("No covenants were supplied; covenant headroom not "
                     "analyzed.")
        if analysis.notes:
            lines.append("")
            for note in analysis.notes:
                lines.append(f"- {note}")
        return "\n".join(lines)

    lines.append("| Covenant | Actual | Limit | Direction | Headroom | Status |")
    lines.append("|---|---|---|---|---|---|")
    for s in analysis.statuses:
        lines.append(
            f"| {s.name} | {_row_actual(s)} | {_row_limit(s)} | "
            f"{s.direction} | {_fmt_pct_signed(s.headroom_pct)} | "
            f"{_row_status(s)} |"
        )

    lines.append("")
    if analysis.flagged_drivers:
        lines.append("Flagged:")
        # Sort: breach > severe > concern
        order = {"breach": 0, "severe": 1, "concern": 2}
        flagged_sorted = sorted(
            (s for s in analysis.statuses
             if s.severity in ("breach", "severe", "concern")),
            key=lambda s: order.get(s.severity, 99),
        )
        for s in flagged_sorted:
            lines.append(f"- **{s.name} ({s.severity})**: {s.explanation}")
    else:
        lines.append("No covenants crossed concern/severe/breach thresholds.")

    if analysis.notes:
        lines.append("")
        lines.append("Notes:")
        for note in analysis.notes:
            lines.append(f"- {note}")

    return "\n".join(lines)
