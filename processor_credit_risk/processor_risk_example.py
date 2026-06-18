"""
Example / demo for the payment-processor credit-risk adapter.

Demonstrates two end-to-end cases against processor_risk.assess:

  1. Public merchant path: pull financials via yfinance (LFMD), then
     overlay operational fields (deferred revenue, prepayments, gift cards)
     that yfinance cannot provide, and assess as a subscription_annual
     merchant.

  2. Private merchant path: hand-populate a MerchantFinancials for a
     synthetic small DTC custom-order business with no public equity vol,
     and assess as a custom_order merchant.

  3. (Bonus) Sensitivity: re-run the same private merchant under a
     longer-T merchant_type ("travel_events") to show how the horizon
     changes the answer.

Run from the processor_credit_risk/ directory:
    python processor_risk_example.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from processor_risk import (
    MerchantFinancials,
    MerchantType,
    ProcessorRiskInputs,
    ProcessorRiskOutput,
    assess,
    format_report,
    fetch_public_merchant_financials,
)


def run_public_example() -> None:
    print("=" * 78)
    print("CASE 1: Public merchant (subscription_annual)")
    print("=" * 78)
    print(
        "Note: Now showing real Altman Z'' (was n/a before retained_earnings "
        "+ sales TTM were fetched in fetch_public_merchant_financials)."
    )
    print(
        "Note: Chargeback rates passed below — 30d=1.10%, 90d=0.70% — a rising "
        "trend (ratio ~1.57x > 1.5x) AND above Visa VAMP threshold (0.9%); "
        "this should trigger a flag downgrade from the structural baseline."
    )
    fin = fetch_public_merchant_financials("LFMD")
    # The yfinance fetch doesn't populate deferred_revenue / customer_prepayments /
    # gift_card_liability — these MUST be set manually based on procured operational data.
    # Assume the following from merchant operational records:
    fin.deferred_revenue = 12_000_000
    fin.customer_prepayments = 1_500_000
    fin.gift_card_liability = 0
    # For LFMD, equity vol comes from yfinance fetch automatically.
    inputs = ProcessorRiskInputs(
        financials=fin,
        merchant_type="subscription_annual",
        outstanding_exposure=2_400_000,
        reserve_held=180_000,
        # Operational hook: rising chargeback rate, above VAMP threshold
        chargeback_rate_30d=0.011,   # 1.1% — above Visa VAMP 0.9%
        chargeback_rate_90d=0.007,   # 0.7% — 30d/90d ratio ~1.57x > 1.5x
    )
    output = assess(inputs)
    print(format_report(output))
    print()


def _build_private_merchant() -> MerchantFinancials:
    return MerchantFinancials(
        ticker=None,
        is_private=True,
        total_debt=500_000,
        equity_value=2_000_000,           # book equity from procured cap table
        equity_vol=None,                  # private — structural PD unavailable
        cash_and_equivalents=1_200_000,
        last_n_quarterly_fcfs=[
            -220_000, -200_000, -180_000, -150_000, -190_000, -160_000
        ],
        deferred_revenue=800_000,
        customer_prepayments=300_000,
        gift_card_liability=0,
        operating_lease_liability_current=120_000,
        preferred_dividends_annual=0,
        net_income_continuing_ops=-500_000,
        total_assets=3_500_000,
        total_liabilities=1_500_000,
        current_assets=1_800_000,
        current_liabilities=900_000,
        retained_earnings=-800_000,
        ebit_ttm=-400_000,
        sales_ttm=4_200_000,
        fcf_ttm=-750_000,
    )


def run_private_example() -> None:
    print("=" * 78)
    print("CASE 2: Private merchant (custom_order, fully manual financials)")
    print("=" * 78)
    fin = _build_private_merchant()
    inputs = ProcessorRiskInputs(
        financials=fin,
        merchant_type="custom_order",
        outstanding_exposure=500_000,
        reserve_held=50_000,
    )
    output = assess(inputs)
    print(format_report(output))
    print()


def run_merchant_type_sensitivity() -> None:
    print("=" * 78)
    print("CASE 3: Same private merchant, custom_order vs travel_events (T sensitivity)")
    print("=" * 78)
    for mtype in ("custom_order", "travel_events"):
        print(f"--- merchant_type = {mtype} ---")
        inputs = ProcessorRiskInputs(
            financials=_build_private_merchant(),
            merchant_type=mtype,
            outstanding_exposure=500_000,
            reserve_held=50_000,
        )
        print(format_report(assess(inputs)))
        print()


if __name__ == "__main__":
    run_public_example()
    run_private_example()
    run_merchant_type_sensitivity()
