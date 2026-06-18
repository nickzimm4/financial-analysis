"""Qualitative flags submodule for credit_analysis.

Analyst-supplied boolean signals from filings, auditor reports, news that
auto-promote to risk drivers when set. These are not derived from financials;
the analyst (or an upstream filings agent) is expected to populate them.

Public API:
  QualitativeFlags                     -> dataclass of booleans + notes
  QualitativeAnalysis                  -> evaluation output
  evaluate_qualitative_flags(flags)    -> QualitativeAnalysis
  format_qualitative_section(analysis) -> markdown string
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class QualitativeFlags:
    """Analyst-supplied boolean signals from filings, auditor reports, news."""
    going_concern: bool = False
    audit_qualified_opinion: bool = False
    material_weakness: bool = False
    restatement_in_last_2y: bool = False
    auditor_change_in_last_1y: bool = False
    late_filing_in_last_1y: bool = False
    # Free-text notes (caller supplies; not severity-flagged)
    other_qualitative_notes: list = field(default_factory=list)


@dataclass
class QualitativeAnalysis:
    flags_set: list           # list[str] of which flags are True
    severity_drivers: list    # list[dict] for top_risk_drivers promotion
    notes: list


# ---------------------------------------------------------------------------
# Flag spec: (attribute, label, severity, driver_name, value_text, explanation)
# Severity: 1 = concern, 2 = severe.
# ---------------------------------------------------------------------------

_FLAG_SPEC = [
    ("going_concern",
     "Going Concern",
     2,
     "Going concern",
     "Auditor flagged",
     "Going concern: auditor doubt about ability to continue operating (12 months)"),
    ("audit_qualified_opinion",
     "Audit Qualified Opinion",
     2,
     "Audit qualified opinion",
     "Not unqualified",
     "Audit qualified opinion: financial statements not opined as clean — accounting or scope concern"),
    ("material_weakness",
     "Material Weakness",
     2,
     "Material weakness",
     "Disclosed",
     "Material weakness in internal controls: financial-reporting reliability impaired"),
    ("restatement_in_last_2y",
     "Restatement (last 2y)",
     1,
     "Restatement (last 2y)",
     "Filed",
     "Restatement of prior-period financials: management/control reliability concern"),
    ("auditor_change_in_last_1y",
     "Auditor Change (last 1y)",
     1,
     "Auditor change (last 1y)",
     "Changed",
     "Auditor change in last 12 months: potential disagreement signal"),
    ("late_filing_in_last_1y",
     "Late Filing (last 1y)",
     1,
     "Late SEC filing (last 1y)",
     "NT-10K/10Q",
     "Late SEC filing in last 12 months: internal-controls or disclosure-process stress"),
]

_SEV_LABEL = {1: "concern", 2: "severe"}


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def evaluate_qualitative_flags(flags: QualitativeFlags) -> QualitativeAnalysis:
    """Convert a QualitativeFlags into a QualitativeAnalysis with severity drivers."""
    flags_set: list = []
    severity_drivers: list = []
    for attr, label, severity, driver_name, value_text, explanation in _FLAG_SPEC:
        if getattr(flags, attr):
            flags_set.append(label)
            severity_drivers.append({
                "driver": driver_name,
                "value": value_text,
                "explanation": explanation,
                "severity": severity,
            })
    return QualitativeAnalysis(
        flags_set=flags_set,
        severity_drivers=severity_drivers,
        notes=list(flags.other_qualitative_notes),
    )


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def format_qualitative_section(analysis: QualitativeAnalysis) -> str:
    """Render markdown section. Caller is responsible for omitting when no
    flags are set (see analyze() wiring in integration spec)."""
    set_lookup = set(analysis.flags_set)
    lines = ["## QUALITATIVE FLAGS", ""]
    lines.append("| Flag | Status | Severity |")
    lines.append("|---|---|---|")
    for _attr, label, severity, _drv, _val, _exp in _FLAG_SPEC:
        if label in set_lookup:
            lines.append(f"| {label} | FLAGGED | {_SEV_LABEL[severity]} |")
        else:
            lines.append(f"| {label} | clean | — |")
    if analysis.notes:
        lines.append("")
        lines.append("Notes:")
        for n in analysis.notes:
            lines.append(f"- {n}")
    return "\n".join(lines)
