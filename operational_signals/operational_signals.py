"""Operational distress signals for payment-processor merchant monitoring.

This module is the leading-indicator layer that sits ALONGSIDE the structural
credit math in ../merton_distance_to_default/ and the processor adapter in
../processor_credit_risk/. It does NO credit math. It evaluates non-financial
operational metrics — chargebacks, refunds, fulfillment lag, customer
complaints, network compliance proximity — that historically lead financial
distress by months.

Each signal is independently evaluable: every input is Optional, and a missing
input is reported as OK (skipped) rather than failing the merchant. The
expected mode of failure is *partial* observability — most processors will
have chargeback rates and refund rates internally but BBB / social signals
only via third-party services.

Public API:
    evaluate(MerchantOperationalInputs) -> OperationalRiskOutput
    format_report(OperationalRiskOutput) -> str
    overlay_on_credit_flag(credit_flag, operational_output) -> str

The overlay function is the integration point with ../processor_credit_risk/.
Operational signals can only DOWNGRADE a financial flag (GREEN -> AMBER -> RED),
never upgrade. A clean financial flag does not justify ignoring fulfillment
collapse.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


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

SignalLevel = Literal["OK", "WARNING", "ALARM"]
OperationalFlag = Literal["GREEN", "AMBER", "RED"]

_LEVEL_ORDER: dict[str, int] = {"OK": 0, "WARNING": 1, "ALARM": 2}
_FLAG_ORDER: dict[str, int] = {"GREEN": 0, "AMBER": 1, "RED": 2}
_FLAG_BY_RANK: dict[int, str] = {0: "GREEN", 1: "AMBER", 2: "RED"}

# BBB letter grades, best -> worst. Used to rank the optional bbb_rating signal.
_BBB_GRADES: list[str] = [
    "A+", "A", "A-",
    "B+", "B", "B-",
    "C+", "C", "C-",
    "D+", "D", "D-",
    "F",
]


# ---------------------------------------------------------------------------
# Input dataclasses
# ---------------------------------------------------------------------------

@dataclass
class ChargebackSignals:
    """Chargeback rate metrics, as fractions (0.012 = 1.20%).

    Thresholds default to Visa VAMP standard (0.9%) and Mastercard CMP standard
    (1.5%). For high-risk MCCs (e.g., adult, MLM, nutraceuticals), Visa VAMP
    drops to 0.65% — caller must override visa_vamp_threshold to 0.0065.

    Sources:
      - Visa VAMP (Visa Acquirer Monitoring Program): chargeback rate must
        stay below 0.9% of monthly sales for standard merchants, 0.65% for
        high-risk MCCs. Above-threshold merchants are placed in remediation.
      - Mastercard CMP (Excessive Chargeback Program / Chargeback Monitoring
        Program): chargeback ratio must stay below 1.5% of monthly sales.
        Sustained excess triggers fines and termination.
    """
    chargeback_rate_30d: Optional[float] = None
    chargeback_rate_90d: Optional[float] = None
    visa_vamp_threshold: float = 0.009
    mastercard_cmp_threshold: float = 0.015


@dataclass
class RefundSignals:
    """Refund rate metrics, as fractions of transaction count or dollar value.

    High and rising refund rates often precede chargebacks: a customer asks
    for a refund first; if the merchant runs out of cash to honor refunds,
    the customer goes to their card network and the chargeback hits the
    processor. A refund spike is therefore a LEADING indicator of a
    chargeback spike — typically by 30-90 days in retail e-com data.

    Thresholds (15% / 25%) are operational rules of thumb. Industry norms
    vary by category — apparel runs 20%+ baseline returns and is fine; SaaS
    refunds above 5% suggest churn-flavored unhappiness. Caller can interpret.
    """
    refund_rate_30d: Optional[float] = None
    refund_rate_90d: Optional[float] = None


@dataclass
class FulfillmentSignals:
    """Fulfillment-lag and undelivered-order metrics.

    Fulfillment lag is the single most predictive operational signal: failing
    merchants typically STOP shipping weeks before they admit cash distress.
    Customers complain, refund requests pile up, then chargebacks follow.

    Thresholds depend on merchant_type — a custom-order furniture maker
    legitimately ships in 90 days; a standard e-com merchant that takes 7
    days is in trouble. See evaluate() for the merchant_type-aware bands.
    """
    avg_days_to_fulfill_30d: Optional[float] = None
    avg_days_to_fulfill_90d: Optional[float] = None
    pct_orders_late_30d: Optional[float] = None
    pct_orders_undelivered_30d: Optional[float] = None


@dataclass
class ComplaintSignals:
    """External-facing customer complaint signals.

    All inputs are optional and rely on third-party data sources:
      - bbb_complaints_30d / 90d: Better Business Bureau new-complaint counts.
        Useful for US consumer-facing merchants; noisy for B2B and non-US.
      - bbb_rating: BBB letter grade A+ through F.
      - social_complaint_volume_index: caller-provided 0-100 measure of
        social-media complaint volume vs the merchant's own baseline. Requires
        a brand-monitoring service (Brandwatch, Talkwalker, ZeroFox, etc.) —
        do NOT try to compute this from raw social data inside this skill.
      - chargeback_to_complaint_ratio: chargebacks_30d / complaints_30d. A
        high ratio means customers are going straight to the network and
        skipping merchant resolution, which is itself a distress signal
        (and a structural cost to the processor regardless).
    """
    bbb_complaints_30d: Optional[int] = None
    bbb_complaints_90d: Optional[int] = None
    bbb_rating: Optional[str] = None
    social_complaint_volume_index: Optional[float] = None  # 0-100
    chargeback_to_complaint_ratio: Optional[float] = None


@dataclass
class NetworkComplianceSignals:
    """Card-network compliance proximity.

    excess_months_12mo: how many of the last 12 months the merchant exceeded
    the network's chargeback threshold. Any excess is a warning; sustained
    excess (>3 months) is an alarm.

    merchant_monitoring_program_enrolled: bool. If the merchant is already
    enrolled in Visa VAMP or Mastercard CMP remediation, that is a hard ALARM:
    the network has explicitly identified the merchant as a problem, and exit
    requires sustained remediation. Many enrolled merchants do not exit.
    """
    visa_vamp_excess_months_12mo: int = 0
    mastercard_cmp_excess_months_12mo: int = 0
    merchant_monitoring_program_enrolled: bool = False


@dataclass
class MerchantOperationalInputs:
    merchant_id: str
    merchant_type: MerchantType
    chargeback: ChargebackSignals = field(default_factory=ChargebackSignals)
    refund: RefundSignals = field(default_factory=RefundSignals)
    fulfillment: FulfillmentSignals = field(default_factory=FulfillmentSignals)
    complaints: ComplaintSignals = field(default_factory=ComplaintSignals)
    network_compliance: NetworkComplianceSignals = field(
        default_factory=NetworkComplianceSignals
    )


# ---------------------------------------------------------------------------
# Output dataclasses
# ---------------------------------------------------------------------------

@dataclass
class SignalEvaluation:
    name: str
    level: SignalLevel
    value: Optional[float]
    threshold: Optional[float]
    explanation: str


@dataclass
class OperationalRiskOutput:
    merchant_id: str
    merchant_type: str
    overall_flag: OperationalFlag
    n_warnings: int
    n_alarms: int
    category_summaries: dict
    flat_signals: list
    notes: list


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _worst(levels: list) -> SignalLevel:
    """Return the worst SignalLevel in a list. Empty list -> OK."""
    if not levels:
        return "OK"
    return max(levels, key=lambda lv: _LEVEL_ORDER[lv])


def _bbb_rank(grade: Optional[str]) -> Optional[int]:
    """Map BBB letter grade to a 0-based rank (0 = A+ best, 12 = F worst)."""
    if grade is None:
        return None
    g = grade.strip().upper()
    if g in _BBB_GRADES:
        return _BBB_GRADES.index(g)
    return None


def _trend_ratio(recent: Optional[float], baseline: Optional[float]) -> Optional[float]:
    """Safe ratio for trend signals. Returns None if either side is missing
    or baseline is zero (ratio undefined)."""
    if recent is None or baseline is None:
        return None
    if baseline == 0:
        return None
    return recent / baseline


# ---------------------------------------------------------------------------
# Category evaluators
# ---------------------------------------------------------------------------

def _evaluate_chargeback(cb: ChargebackSignals) -> list:
    """Chargeback signals.

    Triggers:
      - rate_30d above VAMP threshold -> ALARM
      - rate_30d above CMP threshold -> ALARM
      - rate_30d within 80% of VAMP threshold AND trend > 1.0 -> WARNING
      - trend_ratio > 1.5 -> WARNING; > 2.0 -> ALARM (rapid deterioration)
    """
    signals: list = []
    rate_30d = cb.chargeback_rate_30d
    rate_90d = cb.chargeback_rate_90d
    trend = _trend_ratio(rate_30d, rate_90d)

    # Absolute level vs Visa VAMP
    if rate_30d is not None:
        if rate_30d >= cb.visa_vamp_threshold:
            signals.append(SignalEvaluation(
                name="chargeback_rate_vs_visa_vamp",
                level="ALARM",
                value=rate_30d,
                threshold=cb.visa_vamp_threshold,
                explanation=(
                    f"30d chargeback rate {rate_30d*100:.2f}% at or above Visa VAMP "
                    f"threshold {cb.visa_vamp_threshold*100:.2f}%; network remediation risk"
                ),
            ))
        elif rate_30d >= 0.80 * cb.visa_vamp_threshold and (trend is None or trend >= 1.0):
            signals.append(SignalEvaluation(
                name="chargeback_rate_vs_visa_vamp",
                level="WARNING",
                value=rate_30d,
                threshold=cb.visa_vamp_threshold,
                explanation=(
                    f"30d chargeback rate {rate_30d*100:.2f}% within 80% of Visa VAMP "
                    f"threshold {cb.visa_vamp_threshold*100:.2f}% and not improving"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="chargeback_rate_vs_visa_vamp",
                level="OK",
                value=rate_30d,
                threshold=cb.visa_vamp_threshold,
                explanation=(
                    f"30d chargeback rate {rate_30d*100:.2f}% below Visa VAMP threshold"
                ),
            ))

        # Mastercard CMP — only fire if not already alarmed on VAMP
        if rate_30d >= cb.mastercard_cmp_threshold:
            signals.append(SignalEvaluation(
                name="chargeback_rate_vs_mc_cmp",
                level="ALARM",
                value=rate_30d,
                threshold=cb.mastercard_cmp_threshold,
                explanation=(
                    f"30d chargeback rate {rate_30d*100:.2f}% at or above Mastercard CMP "
                    f"threshold {cb.mastercard_cmp_threshold*100:.2f}%"
                ),
            ))

    # Trend
    if trend is not None:
        if trend >= 2.0:
            signals.append(SignalEvaluation(
                name="chargeback_trend",
                level="ALARM",
                value=trend,
                threshold=2.0,
                explanation=(
                    f"30d / 90d chargeback ratio {trend:.2f}x — rapid deterioration"
                ),
            ))
        elif trend >= 1.5:
            signals.append(SignalEvaluation(
                name="chargeback_trend",
                level="WARNING",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d chargeback ratio {trend:.2f}x — rising"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="chargeback_trend",
                level="OK",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d chargeback ratio {trend:.2f}x — stable or improving"
                ),
            ))

    return signals


def _evaluate_refund(rf: RefundSignals) -> list:
    """Refund signals.

    Triggers:
      - rate_30d > 0.25 -> ALARM
      - rate_30d > 0.15 -> WARNING
      - trend_ratio > 1.5 -> WARNING
    """
    signals: list = []
    rate_30d = rf.refund_rate_30d
    rate_90d = rf.refund_rate_90d
    trend = _trend_ratio(rate_30d, rate_90d)

    if rate_30d is not None:
        if rate_30d > 0.25:
            signals.append(SignalEvaluation(
                name="refund_rate_level",
                level="ALARM",
                value=rate_30d,
                threshold=0.25,
                explanation=(
                    f"30d refund rate {rate_30d*100:.1f}% above 25% — leading "
                    f"indicator of chargeback wave"
                ),
            ))
        elif rate_30d > 0.15:
            signals.append(SignalEvaluation(
                name="refund_rate_level",
                level="WARNING",
                value=rate_30d,
                threshold=0.15,
                explanation=(
                    f"30d refund rate {rate_30d*100:.1f}% above 15%"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="refund_rate_level",
                level="OK",
                value=rate_30d,
                threshold=0.15,
                explanation=(
                    f"30d refund rate {rate_30d*100:.1f}% within normal band"
                ),
            ))

    if trend is not None:
        if trend > 1.5:
            signals.append(SignalEvaluation(
                name="refund_trend",
                level="WARNING",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d refund ratio {trend:.2f}x — rising"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="refund_trend",
                level="OK",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d refund ratio {trend:.2f}x — stable"
                ),
            ))

    return signals


def _fulfillment_bands(merchant_type: str) -> Optional[tuple]:
    """Return (warning_days, alarm_days) for absolute fulfillment-lag.

    Returns None for merchant types where absolute days-to-fulfill is not a
    meaningful operational signal (travel_events, preorder — long lead time
    is the business model).
    """
    bands = {
        "standard_ecom": (7.0, 14.0),
        "custom_order": (90.0, 120.0),
        "gift_card_heavy": (7.0, 14.0),  # gift cards behave like ecom on redemption
    }
    return bands.get(merchant_type)


def _evaluate_fulfillment(ff: FulfillmentSignals, merchant_type: str) -> list:
    """Fulfillment signals. Thresholds depend on merchant_type.

    standard_ecom / gift_card_heavy: avg_days > 7 -> WARNING, > 14 -> ALARM
    custom_order:                    avg_days > 90 -> WARNING, > 120 -> ALARM
    subscription_annual:             pct_undelivered > 0.02 -> WARNING, > 0.05 -> ALARM
    travel_events / preorder:        absolute days skipped (long is normal);
                                     only trend deterioration matters.
    Trend > 1.5x baseline -> WARNING regardless of merchant_type.
    """
    signals: list = []
    days_30d = ff.avg_days_to_fulfill_30d
    days_90d = ff.avg_days_to_fulfill_90d
    pct_late = ff.pct_orders_late_30d
    pct_undelivered = ff.pct_orders_undelivered_30d
    trend = _trend_ratio(days_30d, days_90d)

    bands = _fulfillment_bands(merchant_type)

    # Absolute days (only when the merchant type has a meaningful band)
    if bands is not None and days_30d is not None:
        warn_th, alarm_th = bands
        if days_30d > alarm_th:
            signals.append(SignalEvaluation(
                name="fulfillment_days_absolute",
                level="ALARM",
                value=days_30d,
                threshold=alarm_th,
                explanation=(
                    f"30d avg fulfillment {days_30d:.1f}d above {merchant_type} "
                    f"alarm threshold {alarm_th:.0f}d"
                ),
            ))
        elif days_30d > warn_th:
            signals.append(SignalEvaluation(
                name="fulfillment_days_absolute",
                level="WARNING",
                value=days_30d,
                threshold=warn_th,
                explanation=(
                    f"30d avg fulfillment {days_30d:.1f}d above {merchant_type} "
                    f"warning threshold {warn_th:.0f}d"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="fulfillment_days_absolute",
                level="OK",
                value=days_30d,
                threshold=warn_th,
                explanation=(
                    f"30d avg fulfillment {days_30d:.1f}d within {merchant_type} band"
                ),
            ))

    # Subscription-specific: undelivered window
    if merchant_type == "subscription_annual" and pct_undelivered is not None:
        if pct_undelivered > 0.05:
            signals.append(SignalEvaluation(
                name="fulfillment_pct_undelivered",
                level="ALARM",
                value=pct_undelivered,
                threshold=0.05,
                explanation=(
                    f"Pct undelivered {pct_undelivered*100:.1f}% above 5% — "
                    "subscription service interruption"
                ),
            ))
        elif pct_undelivered > 0.02:
            signals.append(SignalEvaluation(
                name="fulfillment_pct_undelivered",
                level="WARNING",
                value=pct_undelivered,
                threshold=0.02,
                explanation=(
                    f"Pct undelivered {pct_undelivered*100:.1f}% above 2%"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="fulfillment_pct_undelivered",
                level="OK",
                value=pct_undelivered,
                threshold=0.02,
                explanation=(
                    f"Pct undelivered {pct_undelivered*100:.1f}% within normal band"
                ),
            ))

    # Pct late (informational; warning above 20% if supplied)
    if pct_late is not None:
        if pct_late > 0.20:
            signals.append(SignalEvaluation(
                name="fulfillment_pct_late",
                level="WARNING",
                value=pct_late,
                threshold=0.20,
                explanation=(
                    f"Pct orders late {pct_late*100:.1f}% above 20%"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="fulfillment_pct_late",
                level="OK",
                value=pct_late,
                threshold=0.20,
                explanation=(
                    f"Pct orders late {pct_late*100:.1f}% within normal band"
                ),
            ))

    # Trend deterioration applies regardless of merchant type
    if trend is not None:
        if trend > 1.5:
            signals.append(SignalEvaluation(
                name="fulfillment_trend",
                level="WARNING",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d fulfillment days ratio {trend:.2f}x — slowing"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="fulfillment_trend",
                level="OK",
                value=trend,
                threshold=1.5,
                explanation=(
                    f"30d / 90d fulfillment days ratio {trend:.2f}x — stable"
                ),
            ))

    return signals


def _evaluate_complaints(cp: ComplaintSignals) -> list:
    """Complaint signals.

    Triggers:
      - complaint trend > 3.0 -> ALARM
      - complaint trend > 2.0 -> WARNING
      - bbb_rating worse than B -> WARNING (rank > B = B+/B/B-)
      - bbb_rating worse than D -> ALARM
      - chargeback_to_complaint_ratio > 0.5 -> WARNING
      - social_complaint_volume_index > 70 -> WARNING; > 90 -> ALARM
    """
    signals: list = []

    # Complaint trend
    if cp.bbb_complaints_30d is not None and cp.bbb_complaints_90d is not None:
        # 90d count covers ~3x the 30d period; "stable" trend ratio is ~1.0
        # (30d count ~= 1/3 of 90d count). To compare apples to apples,
        # rescale to per-month: 30d_per_month vs (90d / 3) per-month.
        per_mo_30d = float(cp.bbb_complaints_30d)
        per_mo_90d = float(cp.bbb_complaints_90d) / 3.0
        trend = _trend_ratio(per_mo_30d, per_mo_90d)
        if trend is not None:
            if trend > 3.0:
                signals.append(SignalEvaluation(
                    name="complaint_trend",
                    level="ALARM",
                    value=trend,
                    threshold=3.0,
                    explanation=(
                        f"BBB complaint rate {trend:.2f}x baseline — escalation"
                    ),
                ))
            elif trend > 2.0:
                signals.append(SignalEvaluation(
                    name="complaint_trend",
                    level="WARNING",
                    value=trend,
                    threshold=2.0,
                    explanation=(
                        f"BBB complaint rate {trend:.2f}x baseline — rising"
                    ),
                ))
            else:
                signals.append(SignalEvaluation(
                    name="complaint_trend",
                    level="OK",
                    value=trend,
                    threshold=2.0,
                    explanation=(
                        f"BBB complaint rate {trend:.2f}x baseline — stable"
                    ),
                ))

    # BBB rating
    rank = _bbb_rank(cp.bbb_rating)
    if rank is not None:
        # B = rank 4, D = rank 10 (zero-indexed in _BBB_GRADES)
        rank_b = _BBB_GRADES.index("B")
        rank_d = _BBB_GRADES.index("D")
        if rank > rank_d:
            signals.append(SignalEvaluation(
                name="bbb_rating",
                level="ALARM",
                value=float(rank),
                threshold=float(rank_d),
                explanation=(
                    f"BBB rating {cp.bbb_rating} is worse than D"
                ),
            ))
        elif rank > rank_b:
            signals.append(SignalEvaluation(
                name="bbb_rating",
                level="WARNING",
                value=float(rank),
                threshold=float(rank_b),
                explanation=(
                    f"BBB rating {cp.bbb_rating} is worse than B"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="bbb_rating",
                level="OK",
                value=float(rank),
                threshold=float(rank_b),
                explanation=(
                    f"BBB rating {cp.bbb_rating} acceptable"
                ),
            ))

    # Chargeback / complaint ratio — customers skipping merchant resolution
    if cp.chargeback_to_complaint_ratio is not None:
        if cp.chargeback_to_complaint_ratio > 0.5:
            signals.append(SignalEvaluation(
                name="chargeback_to_complaint_ratio",
                level="WARNING",
                value=cp.chargeback_to_complaint_ratio,
                threshold=0.5,
                explanation=(
                    f"Chargeback / complaint ratio {cp.chargeback_to_complaint_ratio:.2f} "
                    "— customers going direct to network"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="chargeback_to_complaint_ratio",
                level="OK",
                value=cp.chargeback_to_complaint_ratio,
                threshold=0.5,
                explanation=(
                    f"Chargeback / complaint ratio {cp.chargeback_to_complaint_ratio:.2f} "
                    "within normal band"
                ),
            ))

    # Social complaint volume index (caller-supplied 0-100)
    if cp.social_complaint_volume_index is not None:
        idx = cp.social_complaint_volume_index
        if idx > 90:
            signals.append(SignalEvaluation(
                name="social_complaint_index",
                level="ALARM",
                value=idx,
                threshold=90.0,
                explanation=(
                    f"Social complaint index {idx:.0f}/100 — surge vs baseline"
                ),
            ))
        elif idx > 70:
            signals.append(SignalEvaluation(
                name="social_complaint_index",
                level="WARNING",
                value=idx,
                threshold=70.0,
                explanation=(
                    f"Social complaint index {idx:.0f}/100 — elevated vs baseline"
                ),
            ))
        else:
            signals.append(SignalEvaluation(
                name="social_complaint_index",
                level="OK",
                value=idx,
                threshold=70.0,
                explanation=(
                    f"Social complaint index {idx:.0f}/100 — within normal band"
                ),
            ))

    return signals


def _evaluate_network_compliance(nc: NetworkComplianceSignals) -> list:
    """Network compliance signals.

    Triggers:
      - merchant_monitoring_program_enrolled -> ALARM (always)
      - excess_months > 3 (either network) -> ALARM
      - excess_months > 0 (either network) -> WARNING
    """
    signals: list = []

    if nc.merchant_monitoring_program_enrolled:
        signals.append(SignalEvaluation(
            name="monitoring_program_enrolled",
            level="ALARM",
            value=1.0,
            threshold=1.0,
            explanation=(
                "Merchant is enrolled in a network monitoring / remediation program; "
                "irreversible without sustained remediation"
            ),
        ))

    # Visa VAMP excess
    v = nc.visa_vamp_excess_months_12mo
    if v > 3:
        signals.append(SignalEvaluation(
            name="visa_vamp_excess_months",
            level="ALARM",
            value=float(v),
            threshold=3.0,
            explanation=(
                f"Visa VAMP threshold exceeded in {v} of last 12 months — sustained"
            ),
        ))
    elif v > 0:
        signals.append(SignalEvaluation(
            name="visa_vamp_excess_months",
            level="WARNING",
            value=float(v),
            threshold=0.0,
            explanation=(
                f"Visa VAMP threshold exceeded in {v} of last 12 months"
            ),
        ))
    else:
        signals.append(SignalEvaluation(
            name="visa_vamp_excess_months",
            level="OK",
            value=0.0,
            threshold=0.0,
            explanation="No Visa VAMP excess in last 12 months",
        ))

    # Mastercard CMP excess
    m = nc.mastercard_cmp_excess_months_12mo
    if m > 3:
        signals.append(SignalEvaluation(
            name="mastercard_cmp_excess_months",
            level="ALARM",
            value=float(m),
            threshold=3.0,
            explanation=(
                f"Mastercard CMP threshold exceeded in {m} of last 12 months — sustained"
            ),
        ))
    elif m > 0:
        signals.append(SignalEvaluation(
            name="mastercard_cmp_excess_months",
            level="WARNING",
            value=float(m),
            threshold=0.0,
            explanation=(
                f"Mastercard CMP threshold exceeded in {m} of last 12 months"
            ),
        ))
    else:
        signals.append(SignalEvaluation(
            name="mastercard_cmp_excess_months",
            level="OK",
            value=0.0,
            threshold=0.0,
            explanation="No Mastercard CMP excess in last 12 months",
        ))

    return signals


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def evaluate(inputs: MerchantOperationalInputs) -> OperationalRiskOutput:
    """Score one merchant. Returns an OperationalRiskOutput.

    Pipeline:
      1) evaluate each category independently (missing inputs skipped cleanly)
      2) flatten signals, count WARNINGS and ALARMS
      3) overall_flag:
         - 1+ ALARM -> RED
         - else 4+ WARNING -> RED
         - else 1-3 WARNING -> AMBER
         - else GREEN
    """
    notes: list[str] = []
    cb_signals = _evaluate_chargeback(inputs.chargeback)
    rf_signals = _evaluate_refund(inputs.refund)
    ff_signals = _evaluate_fulfillment(inputs.fulfillment, inputs.merchant_type)
    cp_signals = _evaluate_complaints(inputs.complaints)
    nc_signals = _evaluate_network_compliance(inputs.network_compliance)

    if inputs.merchant_type in ("travel_events", "preorder"):
        notes.append(
            "Merchant type "
            f"'{inputs.merchant_type}': long absolute fulfillment is normal; "
            "only fulfillment trend is evaluated"
        )

    category_summaries = {
        "chargeback": {
            "level": _worst([s.level for s in cb_signals]),
            "signals": cb_signals,
        },
        "refund": {
            "level": _worst([s.level for s in rf_signals]),
            "signals": rf_signals,
        },
        "fulfillment": {
            "level": _worst([s.level for s in ff_signals]),
            "signals": ff_signals,
        },
        "complaints": {
            "level": _worst([s.level for s in cp_signals]),
            "signals": cp_signals,
        },
        "network_compliance": {
            "level": _worst([s.level for s in nc_signals]),
            "signals": nc_signals,
        },
    }

    flat_signals = (
        cb_signals + rf_signals + ff_signals + cp_signals + nc_signals
    )

    n_alarms = sum(1 for s in flat_signals if s.level == "ALARM")
    n_warnings = sum(1 for s in flat_signals if s.level == "WARNING")

    if n_alarms >= 1:
        overall_flag: OperationalFlag = "RED"
    elif n_warnings >= 4:
        overall_flag = "RED"
    elif n_warnings >= 1:
        overall_flag = "AMBER"
    else:
        overall_flag = "GREEN"

    return OperationalRiskOutput(
        merchant_id=inputs.merchant_id,
        merchant_type=str(inputs.merchant_type),
        overall_flag=overall_flag,
        n_warnings=n_warnings,
        n_alarms=n_alarms,
        category_summaries=category_summaries,
        flat_signals=flat_signals,
        notes=notes,
    )


def overlay_on_credit_flag(
    credit_flag: str,
    operational_output: OperationalRiskOutput,
) -> str:
    """Combine a financial credit flag with an operational flag.

    Returns the WORSE of the two (GREEN < AMBER < RED). Operational signals
    can only DOWNGRADE the credit flag, never upgrade it:
      - credit GREEN + operational RED -> RED  (operational concern overrides)
      - credit RED   + operational GREEN -> RED (credit concern unchanged)
      - credit AMBER + operational AMBER -> AMBER

    This is intentionally one-directional. A merchant with terrible structural
    credit metrics does not become safe because customers haven't complained
    yet — the financial signal has its own information content. Conversely,
    a merchant with pristine financials but a fulfillment collapse SHOULD be
    downgraded, because operational distress leads financial distress.
    """
    op_flag = operational_output.overall_flag
    credit_rank = _FLAG_ORDER.get(credit_flag, 0)
    op_rank = _FLAG_ORDER.get(op_flag, 0)
    return _FLAG_BY_RANK[max(credit_rank, op_rank)]


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def _fmt_signal(s: SignalEvaluation) -> str:
    tag = {"OK": "  ok ", "WARNING": " WARN", "ALARM": "ALARM"}[s.level]
    return f"  [{tag}] {s.name}: {s.explanation}"


def format_report(output: OperationalRiskOutput) -> str:
    """Single-merchant operational signals report."""
    o = output
    lines: list[str] = []
    lines.append(f"{o.merchant_id} — Operational Signals Assessment")
    lines.append("=" * 40)
    lines.append(f"Merchant type:           {o.merchant_type}")
    lines.append(f"Warnings / Alarms:       {o.n_warnings} / {o.n_alarms}")
    lines.append("")

    for category in (
        "chargeback", "refund", "fulfillment", "complaints", "network_compliance"
    ):
        summary = o.category_summaries.get(category, {})
        cat_level = summary.get("level", "OK")
        signals = summary.get("signals", [])
        if not signals:
            lines.append(f"[{category}] no inputs supplied; skipped")
            lines.append("")
            continue
        lines.append(f"[{category}]  category level: {cat_level}")
        for s in signals:
            lines.append(_fmt_signal(s))
        lines.append("")

    reason = {
        "RED": "1+ ALARM or 4+ WARNINGS",
        "AMBER": "1-3 WARNINGS, no ALARMS",
        "GREEN": "all signals OK",
    }.get(o.overall_flag, "")
    lines.append(f"OVERALL OPERATIONAL FLAG: {o.overall_flag} — {reason}")
    if o.notes:
        lines.append("Notes:")
        for n in o.notes:
            lines.append(f"  - {n}")
    return "\n".join(lines)
