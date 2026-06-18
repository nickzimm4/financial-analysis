"""Runnable demo for the operational_signals skill.

Two synthetic merchants:
  1) HEALTHY merchant — most signals OK, one minor WARNING (refund trend) -> AMBER
  2) FAILING merchant — multiple ALARMS across chargeback, fulfillment, and
     compliance -> RED. Also demonstrates overlay_on_credit_flag() downgrading
     a financial GREEN to operational RED.

Run:
    python operational_signals_example.py
"""
from __future__ import annotations

from operational_signals import (
    ChargebackSignals,
    ComplaintSignals,
    FulfillmentSignals,
    MerchantOperationalInputs,
    NetworkComplianceSignals,
    RefundSignals,
    evaluate,
    format_report,
    overlay_on_credit_flag,
)


def healthy_merchant() -> MerchantOperationalInputs:
    """Standard e-com merchant with mostly clean signals. Refund trend is
    rising slightly (1.6x), which fires one WARNING -> AMBER overall."""
    return MerchantOperationalInputs(
        merchant_id="ACME-001 (healthy)",
        merchant_type="standard_ecom",
        chargeback=ChargebackSignals(
            chargeback_rate_30d=0.0040,   # 0.40% — well under VAMP 0.9%
            chargeback_rate_90d=0.0038,   # stable trend
        ),
        refund=RefundSignals(
            refund_rate_30d=0.080,        # 8% — within band
            refund_rate_90d=0.050,        # 1.6x trend triggers WARNING
        ),
        fulfillment=FulfillmentSignals(
            avg_days_to_fulfill_30d=3.5,
            avg_days_to_fulfill_90d=3.2,
            pct_orders_late_30d=0.05,
            pct_orders_undelivered_30d=0.001,
        ),
        complaints=ComplaintSignals(
            bbb_complaints_30d=4,
            bbb_complaints_90d=11,         # ~3.7/mo baseline, 4/mo recent — flat
            bbb_rating="A-",
            social_complaint_volume_index=25.0,
            chargeback_to_complaint_ratio=0.10,
        ),
        network_compliance=NetworkComplianceSignals(
            visa_vamp_excess_months_12mo=0,
            mastercard_cmp_excess_months_12mo=0,
            merchant_monitoring_program_enrolled=False,
        ),
    )


def failing_merchant() -> MerchantOperationalInputs:
    """Custom-order furniture merchant in operational collapse: chargeback
    rate over VAMP, fulfillment > alarm threshold, complaints surging, already
    enrolled in monitoring. Multiple ALARMS -> RED."""
    return MerchantOperationalInputs(
        merchant_id="WIDGET-CO (failing)",
        merchant_type="custom_order",
        chargeback=ChargebackSignals(
            chargeback_rate_30d=0.018,    # 1.8% — well over Visa 0.9% AND MC 1.5%
            chargeback_rate_90d=0.007,    # 2.57x trend — ALARM on rapid rise
        ),
        refund=RefundSignals(
            refund_rate_30d=0.28,         # 28% — ALARM
            refund_rate_90d=0.12,         # 2.33x trend — WARNING
        ),
        fulfillment=FulfillmentSignals(
            avg_days_to_fulfill_30d=135.0,  # over 120d alarm threshold for custom_order
            avg_days_to_fulfill_90d=85.0,   # 1.59x trend — WARNING
            pct_orders_late_30d=0.45,       # 45% late — WARNING
            pct_orders_undelivered_30d=0.08,
        ),
        complaints=ComplaintSignals(
            bbb_complaints_30d=80,
            bbb_complaints_90d=80,        # 80/mo recent vs ~27/mo baseline = 3x -> ALARM
            bbb_rating="D-",              # D- worse than D -> ALARM
            social_complaint_volume_index=95.0,  # > 90 -> ALARM
            chargeback_to_complaint_ratio=0.65,  # > 0.5 -> WARNING
        ),
        network_compliance=NetworkComplianceSignals(
            visa_vamp_excess_months_12mo=5,      # > 3 -> ALARM
            mastercard_cmp_excess_months_12mo=2, # 1-3 -> WARNING
            merchant_monitoring_program_enrolled=True,  # ALARM
        ),
    )


def main() -> None:
    print("=" * 72)
    print("CASE 1: HEALTHY MERCHANT")
    print("=" * 72)
    healthy_out = evaluate(healthy_merchant())
    print(format_report(healthy_out))
    print()
    print(f"Expected: AMBER  (refund trend up ~1.6x = 1 WARNING)")
    print(f"Got:      {healthy_out.overall_flag}")
    print()

    print("=" * 72)
    print("CASE 2: FAILING MERCHANT")
    print("=" * 72)
    failing_out = evaluate(failing_merchant())
    print(format_report(failing_out))
    print()
    print(f"Expected: RED  (multiple ALARMS across categories)")
    print(f"Got:      {failing_out.overall_flag}")
    print()

    print("=" * 72)
    print("OVERLAY ON CREDIT FLAG")
    print("=" * 72)
    print("Failing merchant has clean financials (e.g., parent-company backing")
    print("or fresh equity raise hides the operational distress).")
    print()
    credit_flag = "GREEN"
    overlaid = overlay_on_credit_flag(credit_flag, failing_out)
    print(f"  Financial credit flag (from processor_credit_risk): {credit_flag}")
    print(f"  Operational flag (this skill):                      {failing_out.overall_flag}")
    print(f"  Overlay (worst-of):                                  {overlaid}")
    print()
    print("Operational signals correctly downgraded a financial GREEN to RED.")
    print("Operational distress leads financial distress; the structural model")
    print("hasn't seen it in the balance sheet yet.")


if __name__ == "__main__":
    main()
