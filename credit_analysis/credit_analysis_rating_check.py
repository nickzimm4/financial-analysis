"""Agency rating cross-check for credit memos.

yfinance does not reliably surface S&P / Moody's / Fitch ratings — the
field is sparse, name varies across listings, and there is no Moody's
coverage. The clean pattern is to accept caller-supplied agency ratings
(from Bloomberg, an S&P tear sheet, a broker note, etc.) and compare them
to the model's internal sp_equivalent. Material divergence is surfaced
in the memo so the credit committee sees it pre-review rather than
finding it themselves.

Standalone module — does NOT mutate credit_analysis.py. Wire in via the
INTEGRATION SPEC returned with the task brief.

Public API:
  AgencyRatings              — caller-supplied ratings dataclass
  RatingComparison           — comparison output dataclass
  normalize_rating(s)        — canonicalize formatting
  sp_to_notch_index(s)       — 0=D worst .. 21=AAA best
  moodys_to_sp(s)            — translate Moody's notch to S&P
  compute_consensus(...)     — median S&P-scale across agencies
  compare_ratings(...)       — produce a RatingComparison
  format_agency_check_section(comp) -> str  — drop-in markdown

Usage:
  >>> agencies = AgencyRatings(sp_rating='BB+', moodys_rating='Ba1',
  ...                          fitch_rating='BB', outlook='positive',
  ...                          source='S&P direct, 5/2026')
  >>> comp = compare_ratings('A+', agencies)
  >>> comp.severity
  'severe'
  >>> print(format_agency_check_section(comp))
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# Standard S&P / Fitch rating scale, ordered worst -> best
# (so higher index = stronger credit). 22 notches total: 0=D, 21=AAA.
SP_FITCH_NOTCHES = [
    "D", "C", "CC", "CCC-", "CCC", "CCC+",
    "B-", "B", "B+", "BB-", "BB", "BB+",
    "BBB-", "BBB", "BBB+", "A-", "A", "A+",
    "AA-", "AA", "AA+", "AAA",
]

MOODYS_NOTCHES = [
    "C", "Ca", "Caa3", "Caa2", "Caa1",
    "B3", "B2", "B1", "Ba3", "Ba2", "Ba1",
    "Baa3", "Baa2", "Baa1", "A3", "A2", "A1",
    "Aa3", "Aa2", "Aa1", "Aaa",
]

# Moody's -> S&P equivalent (notch-aligned).
MOODYS_TO_SP = {
    "Aaa": "AAA",
    "Aa1": "AA+", "Aa2": "AA", "Aa3": "AA-",
    "A1": "A+", "A2": "A", "A3": "A-",
    "Baa1": "BBB+", "Baa2": "BBB", "Baa3": "BBB-",
    "Ba1": "BB+", "Ba2": "BB", "Ba3": "BB-",
    "B1": "B+", "B2": "B", "B3": "B-",
    "Caa1": "CCC+", "Caa2": "CCC", "Caa3": "CCC-",
    "Ca": "CC", "C": "C",
}


@dataclass
class AgencyRatings:
    """Caller-supplied agency ratings for sanity-checking our internal rating."""
    sp_rating: Optional[str] = None        # e.g., "BB+", "AA-"
    moodys_rating: Optional[str] = None    # e.g., "Ba1"
    fitch_rating: Optional[str] = None     # e.g., "BBB-"
    outlook: Optional[str] = None          # "stable" | "positive" | "negative" | "watch"
    last_updated: Optional[str] = None     # YYYY-MM-DD or "Q1 2026" — caller's choice
    source: Optional[str] = None           # "S&P direct", "Bloomberg", "tear sheet 5/2026", etc.


@dataclass
class RatingComparison:
    our_rating: str
    sp_rating: Optional[str]
    moodys_rating: Optional[str]
    moodys_as_sp: Optional[str]
    fitch_rating: Optional[str]
    agency_consensus: Optional[str]
    notch_delta_vs_consensus: Optional[int]
    severity: Optional[str]
    explanation: str
    outlook: Optional[str]


def normalize_rating(rating: str) -> Optional[str]:
    """Strip whitespace, fix common aliases. Return canonical S&P/Fitch or Moody's string.

    Examples:
      'bb +'  -> 'BB+'
      ' AA- ' -> 'AA-'
      'ba1'   -> 'Ba1'  (Moody's preserves mixed case)
    """
    if rating is None:
        return None
    s = "".join(rating.split())  # remove all internal whitespace
    if not s:
        return None
    # Try S&P/Fitch first (uppercase form)
    upper = s.upper()
    if upper in SP_FITCH_NOTCHES:
        return upper
    # Try Moody's mixed-case form
    # Build a case-insensitive lookup
    for m in MOODYS_NOTCHES:
        if m.lower() == s.lower():
            return m
    # Unknown — return upper-cased best-effort so the caller can see it
    return upper


def sp_to_notch_index(rating: str) -> Optional[int]:
    """0=D (worst) ... 21=AAA (best). Returns None for unrecognized strings."""
    if rating is None:
        return None
    canon = normalize_rating(rating)
    if canon is None:
        return None
    if canon in SP_FITCH_NOTCHES:
        return SP_FITCH_NOTCHES.index(canon)
    return None


def moodys_to_sp(moodys_rating: str) -> Optional[str]:
    """Translate Moody's notch to S&P scale. None if unrecognized."""
    if moodys_rating is None:
        return None
    canon = normalize_rating(moodys_rating)
    if canon is None:
        return None
    return MOODYS_TO_SP.get(canon)


def compute_consensus(
    sp: Optional[str],
    moodys_as_sp: Optional[str],
    fitch: Optional[str],
) -> Optional[str]:
    """Median S&P-scale rating across the available agency inputs.

    Even-count median rounds down (toward worse credit — conservative).
    Returns None if no inputs available.
    """
    idxs = []
    for r in (sp, moodys_as_sp, fitch):
        i = sp_to_notch_index(r) if r else None
        if i is not None:
            idxs.append(i)
    if not idxs:
        return None
    idxs.sort()
    n = len(idxs)
    if n % 2 == 1:
        med = idxs[n // 2]
    else:
        # even — round down (worse credit) for conservatism
        med = idxs[n // 2 - 1]
    return SP_FITCH_NOTCHES[med]


def _delta_word(delta: int) -> str:
    if delta > 0:
        return "more optimistic"
    if delta < 0:
        return "more pessimistic"
    return "equal to"


def compare_ratings(our_sp_rating: str, agency: AgencyRatings) -> RatingComparison:
    """Compare our_sp_rating to the agency view.

    Severity bands by |notch divergence| (positive = our rating more optimistic):
      |delta| <= 1: aligned, no flag
      2 <= |delta| <= 3: 'concern'
      |delta| >= 4: 'severe'
    """
    sp = normalize_rating(agency.sp_rating) if agency.sp_rating else None
    moodys = normalize_rating(agency.moodys_rating) if agency.moodys_rating else None
    fitch = normalize_rating(agency.fitch_rating) if agency.fitch_rating else None
    moodys_sp = moodys_to_sp(moodys) if moodys else None

    consensus = compute_consensus(sp, moodys_sp, fitch)

    if consensus is None:
        return RatingComparison(
            our_rating=our_sp_rating,
            sp_rating=sp,
            moodys_rating=moodys,
            moodys_as_sp=moodys_sp,
            fitch_rating=fitch,
            agency_consensus=None,
            notch_delta_vs_consensus=None,
            severity=None,
            explanation="No agency ratings supplied — sanity-check not performed.",
            outlook=agency.outlook,
        )

    our_idx = sp_to_notch_index(our_sp_rating)
    cons_idx = sp_to_notch_index(consensus)
    if our_idx is None or cons_idx is None:
        return RatingComparison(
            our_rating=our_sp_rating,
            sp_rating=sp,
            moodys_rating=moodys,
            moodys_as_sp=moodys_sp,
            fitch_rating=fitch,
            agency_consensus=consensus,
            notch_delta_vs_consensus=None,
            severity=None,
            explanation=f"Could not parse rating ('{our_sp_rating}' or '{consensus}') — cross-check skipped.",
            outlook=agency.outlook,
        )

    delta = our_idx - cons_idx
    abs_d = abs(delta)
    direction = _delta_word(delta)

    if abs_d <= 1:
        severity = None
        explanation = (
            f"Model rating ({our_sp_rating}) is {abs_d} notch "
            f"{direction} than agency consensus ({consensus}) — ratings aligned."
        )
    elif abs_d <= 3:
        severity = "concern"
        explanation = (
            f"Model rating ({our_sp_rating}) is {abs_d} notches "
            f"{direction} than agency consensus ({consensus}). "
            "Investigate: timing of agency rating vs recent fundamentals, "
            "sector factors weighted differently, or model calibration on this cohort."
        )
    else:
        severity = "severe"
        explanation = (
            f"Model rating ({our_sp_rating}) is {abs_d} notches "
            f"{direction} than agency consensus ({consensus}). "
            "Investigate: stale agency rating, sector- or scale-driven model overconfidence, "
            "or company-specific factors not in the model."
        )

    return RatingComparison(
        our_rating=our_sp_rating,
        sp_rating=sp,
        moodys_rating=moodys,
        moodys_as_sp=moodys_sp,
        fitch_rating=fitch,
        agency_consensus=consensus,
        notch_delta_vs_consensus=delta,
        severity=severity,
        explanation=explanation,
        outlook=agency.outlook,
    )


def _outlook_cell(outlook: Optional[str]) -> str:
    return outlook if outlook else "—"


def format_agency_check_section(comp: RatingComparison) -> str:
    """Returns a markdown section ready to drop into the credit memo."""
    lines: list[str] = []
    lines.append("## AGENCY RATING CROSS-CHECK")
    lines.append("")

    any_agency = any([comp.sp_rating, comp.moodys_rating, comp.fitch_rating])
    if not any_agency:
        lines.append("No agency ratings supplied for cross-check.")
        lines.append("")
        lines.append(
            f"Model rating: **{comp.our_rating}**. "
            "Supply `AgencyRatings(...)` to enable the cross-check."
        )
        return "\n".join(lines)

    # Table header
    lines.append("| Rating | Value | Equivalent (S&P) | Outlook |")
    lines.append("|---|---|---|---|")
    lines.append(f"| Our model | {comp.our_rating} | {comp.our_rating} | — |")
    if comp.sp_rating:
        lines.append(
            f"| S&P | {comp.sp_rating} | {comp.sp_rating} | {_outlook_cell(comp.outlook)} |"
        )
    if comp.moodys_rating:
        m_sp = comp.moodys_as_sp if comp.moodys_as_sp else "n/a"
        lines.append(
            f"| Moody's | {comp.moodys_rating} | {m_sp} | {_outlook_cell(comp.outlook)} |"
        )
    if comp.fitch_rating:
        lines.append(
            f"| Fitch | {comp.fitch_rating} | {comp.fitch_rating} | {_outlook_cell(comp.outlook)} |"
        )
    if comp.agency_consensus:
        lines.append(
            f"| **Consensus (S&P-scale)** | | **{comp.agency_consensus}** | |"
        )
    lines.append("")

    delta = comp.notch_delta_vs_consensus
    if delta is None or comp.agency_consensus is None:
        lines.append(f"**Model vs consensus**: {comp.explanation}")
        return "\n".join(lines)

    abs_d = abs(delta)
    direction = _delta_word(delta)

    if comp.severity is None:
        lines.append(
            f"**Model vs consensus**: {abs_d} notch{'es' if abs_d != 1 else ''} "
            f"{direction} — aligned."
        )
    elif comp.severity == "concern":
        lines.append(
            f"**Model vs consensus**: {abs_d} notches {direction} — **concern**. Possible causes:"
        )
        if delta > 0:
            lines.append("- Agency rating may pre-date recent improvement (positive lag)")
            lines.append("- Model overweighting forward-looking signals")
            lines.append("- Sector-specific factors agencies weight that the model misses")
        else:
            lines.append("- Agency rating not yet reflecting recent deterioration (post-rating events)")
            lines.append("- Model overweighting accounting signals; check the trend analysis section")
            lines.append("- Sector-specific factors agencies weight that the model misses")
        lines.append("- Investigate before committing to the verdict.")
    else:  # severe
        lines.append(
            f"**Model vs consensus**: {abs_d} notches {direction} — **severe divergence**. Possible causes:"
        )
        lines.append("- Stale agency rating (check `last_updated` vs current data)")
        lines.append("- Sector-specific factors agencies weight that the model misses")
        lines.append("- Model calibration drift on this credit-profile cohort")
        lines.append("- Company-specific events not yet absorbed by either side")
        lines.append("- Investigate before committing to the verdict.")

    return "\n".join(lines)


if __name__ == "__main__":
    # Smoke test
    agencies = AgencyRatings(
        sp_rating="BB+", moodys_rating="Ba1", fitch_rating="BB",
        outlook="positive", source="S&P direct, 5/2026",
    )
    comp = compare_ratings("A+", agencies)
    print(f"Severity: {comp.severity}, delta: {comp.notch_delta_vs_consensus}")
    print(f"Consensus: {comp.agency_consensus}")
    print()
    print(format_agency_check_section(comp))
