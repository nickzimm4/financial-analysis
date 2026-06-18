"""Two worked credit analyses: a public ticker (LFMD) and a synthetic private mid-cap.

Run:
    python credit_analysis_example.py

Each case fetches/builds a CompanyFinancials, calls analyze(), and prints the
markdown memo via format_memo().
"""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore")

from credit_analysis import (
    CompanyFinancials,
    analyze,
    fetch_public_company_financials,
    format_memo,
)
from credit_analysis_covenants import CovenantInputs
from credit_analysis_qualitative import QualitativeFlags


# ---------------------------------------------------------------------------
# Case 1: public — LFMD (LifeMD)
# ---------------------------------------------------------------------------

def case_public_lfmd() -> None:
    print("=" * 78)
    print("CASE 1 — PUBLIC COMPANY: LFMD (LifeMD)")
    print("=" * 78)
    print()

    try:
        fin = fetch_public_company_financials("LFMD")
    except Exception as e:
        print(f"yfinance fetch failed: {e}")
        print("(Network or rate-limit issue. The skill works; example needs internet.)")
        return

    fin.company_name = "LifeMD, Inc."
    out = analyze(fin)
    print(format_memo(out))
    print()


# ---------------------------------------------------------------------------
# Case 2: private — synthetic mid-cap (no traded equity)
# ---------------------------------------------------------------------------

def case_private_synthetic() -> None:
    print("=" * 78)
    print("CASE 2 — PRIVATE COMPANY: Acme Industrial Distribution, LLC (synthetic)")
    print("=" * 78)
    print()

    # Synthetic mid-cap private distributor, BB-equivalent profile.
    # Positive EBIT, moderate leverage, adequate coverage and liquidity.
    fin = CompanyFinancials(
        company_name="Acme Industrial Distribution, LLC",
        ticker=None,
        as_of_date="2026-05-19",
        is_private=True,
        is_manufacturer=False,  # distributor; Z'' applies
        sector="Industrials",
        industry="Industrial Distribution",

        # Capital structure ($ in absolute dollars)
        short_term_debt=12_000_000,
        long_term_debt=58_000_000,
        # total_debt auto-computed from STD + LTD
        equity_value=140_000_000,   # book equity (private mode)

        # IS (TTM)
        sales_ttm=420_000_000,
        ebit_ttm=33_600_000,        # 8.0% EBIT margin
        ebitda_ttm=42_000_000,      # 10.0% EBITDA margin
        interest_expense_ttm=5_600_000,
        net_income_continuing_ops=20_400_000,

        # Cash flow
        cash_and_equivalents=18_500_000,
        fcf_ttm=22_400_000,
        last_n_quarterly_fcfs=[5.2e6, 6.1e6, 5.8e6, 5.3e6,
                               4.9e6, 5.4e6, 5.7e6, 6.0e6],

        # Balance sheet
        total_assets=255_000_000,
        total_liabilities=115_000_000,
        current_assets=132_000_000,
        current_liabilities=68_000_000,
        retained_earnings=92_000_000,

        # No public market data: equity_vol left None -> structural skipped
        equity_vol=None,
        last_price=None,
        ret_1y=None,
        cds_spread_bps=None,

        risk_free_rate=0.045,
        horizon_years=1.0,
    )

    out = analyze(fin)
    print(format_memo(out))
    print()


# ---------------------------------------------------------------------------
# Case 3: private + peers + historical snapshots (exercises all extensions)
# ---------------------------------------------------------------------------

def case_private_with_peers_and_history() -> None:
    print("=" * 78)
    print("CASE 3 — PRIVATE MERCHANT WITH PEERS + HISTORICAL SNAPSHOTS")
    print("=" * 78)
    print()

    # Build 4 historical periods showing deterioration
    base = dict(
        is_private=True,
        sector="Industrials",
        industry="Industrial Distribution",
        is_manufacturer=False,
    )
    hist_fy_4 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=100e6, ebit_ttm=18e6, ebitda_ttm=22e6,
        interest_expense_ttm=3e6, fcf_ttm=15e6,
        net_income_continuing_ops=10e6,
        total_assets=120e6, total_liabilities=55e6,
        current_assets=40e6, current_liabilities=22e6,
        retained_earnings=30e6,
        short_term_debt=5e6, long_term_debt=35e6, total_debt=40e6,
        equity_value=2e6,  # book equity = TA - TL = 65
    )
    hist_fy_3 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=105e6, ebit_ttm=17e6, ebitda_ttm=21e6,
        interest_expense_ttm=3.5e6, fcf_ttm=12e6,
        net_income_continuing_ops=8e6,
        total_assets=130e6, total_liabilities=70e6,
        current_assets=42e6, current_liabilities=26e6,
        retained_earnings=35e6,
        short_term_debt=8e6, long_term_debt=45e6, total_debt=53e6,
        equity_value=2e6,
    )
    hist_fy_2 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=112e6, ebit_ttm=16e6, ebitda_ttm=20e6,
        interest_expense_ttm=4.5e6, fcf_ttm=8e6,
        net_income_continuing_ops=6e6,
        total_assets=145e6, total_liabilities=85e6,
        current_assets=44e6, current_liabilities=32e6,
        retained_earnings=37e6,
        short_term_debt=12e6, long_term_debt=60e6, total_debt=72e6,
        equity_value=2e6,
    )
    hist_fy_1 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=118e6, ebit_ttm=15e6, ebitda_ttm=18e6,
        interest_expense_ttm=5e6, fcf_ttm=4e6,
        net_income_continuing_ops=4e6,
        total_assets=155e6, total_liabilities=98e6,
        current_assets=45e6, current_liabilities=38e6,
        retained_earnings=37e6,
        short_term_debt=15e6, long_term_debt=70e6, total_debt=85e6,
        equity_value=2e6,
    )

    current = CompanyFinancials(
        company_name="Acme Industrial Distribution, LLC",
        as_of_date="2026-05-19", **base,
        sales_ttm=120e6, ebit_ttm=14e6, ebitda_ttm=17e6,
        interest_expense_ttm=5.5e6, fcf_ttm=2e6,
        net_income_continuing_ops=3e6,
        cash_and_equivalents=8e6,
        total_assets=160e6, total_liabilities=105e6,
        current_assets=46e6, current_liabilities=42e6,
        retained_earnings=36e6,
        short_term_debt=18e6, long_term_debt=75e6, total_debt=93e6,
        equity_value=2e6,
        peer_tickers=["GWW", "FAST", "MSM"],
        peer_size_adjustment=1.2,
        historical_financials=[hist_fy_4, hist_fy_3, hist_fy_2, hist_fy_1],
        historical_period_labels=["FY-4", "FY-3", "FY-2", "FY-1", "TTM"],
    )

    output = analyze(current)
    print(format_memo(output))
    print()


# ---------------------------------------------------------------------------
# Case 4: private + peers + history + covenants + qualitative flags
# ---------------------------------------------------------------------------

def case_private_with_covenants_and_flags() -> None:
    print("=" * 78)
    print("CASE 4 — PRIVATE MERCHANT WITH COVENANTS + QUALITATIVE FLAGS")
    print("=" * 78)
    print()

    # Reuse the Case 3 Acme Industrial setup (private + peers + history)
    # and extend it with bank covenants and qualitative flags.
    base = dict(
        is_private=True,
        sector="Industrials",
        industry="Industrial Distribution",
        is_manufacturer=False,
    )
    hist_fy_4 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=100e6, ebit_ttm=18e6, ebitda_ttm=22e6,
        interest_expense_ttm=3e6, fcf_ttm=15e6,
        net_income_continuing_ops=10e6,
        total_assets=120e6, total_liabilities=55e6,
        current_assets=40e6, current_liabilities=22e6,
        retained_earnings=30e6,
        short_term_debt=5e6, long_term_debt=35e6, total_debt=40e6,
        equity_value=2e6,
    )
    hist_fy_3 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=105e6, ebit_ttm=17e6, ebitda_ttm=21e6,
        interest_expense_ttm=3.5e6, fcf_ttm=12e6,
        net_income_continuing_ops=8e6,
        total_assets=130e6, total_liabilities=70e6,
        current_assets=42e6, current_liabilities=26e6,
        retained_earnings=35e6,
        short_term_debt=8e6, long_term_debt=45e6, total_debt=53e6,
        equity_value=2e6,
    )
    hist_fy_2 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=112e6, ebit_ttm=16e6, ebitda_ttm=20e6,
        interest_expense_ttm=4.5e6, fcf_ttm=8e6,
        net_income_continuing_ops=6e6,
        total_assets=145e6, total_liabilities=85e6,
        current_assets=44e6, current_liabilities=32e6,
        retained_earnings=37e6,
        short_term_debt=12e6, long_term_debt=60e6, total_debt=72e6,
        equity_value=2e6,
    )
    hist_fy_1 = CompanyFinancials(
        company_name="Acme Industrial", **base,
        sales_ttm=118e6, ebit_ttm=15e6, ebitda_ttm=18e6,
        interest_expense_ttm=5e6, fcf_ttm=4e6,
        net_income_continuing_ops=4e6,
        total_assets=155e6, total_liabilities=98e6,
        current_assets=45e6, current_liabilities=38e6,
        retained_earnings=37e6,
        short_term_debt=15e6, long_term_debt=70e6, total_debt=85e6,
        equity_value=2e6,
    )

    # Current period — actual ratios are calibrated to exercise the
    # covenant severity bands (breach / severe / concern / clean):
    #   Debt/EBITDA       = 93 / 17 = 5.47x     vs max 5.0x   -> BREACH
    #   Interest coverage = 14 / 5.5 = 2.55x   vs min 2.0x   -> 27.5% cushion (no flag)
    #   Current ratio     = 46 / 42 = 1.10x    vs min 1.20x  -> BREACH
    #   EBITDA absolute   = $17M              vs min $18M   -> BREACH (-5.6%)
    current = CompanyFinancials(
        company_name="Acme Industrial Distribution, LLC",
        as_of_date="2026-05-19", **base,
        sales_ttm=120e6, ebit_ttm=14e6, ebitda_ttm=17e6,
        interest_expense_ttm=5.5e6, fcf_ttm=2e6,
        net_income_continuing_ops=3e6,
        cash_and_equivalents=8e6,
        total_assets=160e6, total_liabilities=105e6,
        current_assets=46e6, current_liabilities=42e6,
        retained_earnings=36e6,
        short_term_debt=18e6, long_term_debt=75e6, total_debt=93e6,
        equity_value=2e6,
        peer_tickers=["GWW", "FAST", "MSM"],
        peer_size_adjustment=1.2,
        historical_financials=[hist_fy_4, hist_fy_3, hist_fy_2, hist_fy_1],
        historical_period_labels=["FY-4", "FY-3", "FY-2", "FY-1", "TTM"],
        covenants=CovenantInputs(
            max_debt_to_ebitda=5.0,        # actual 5.47x = BREACH
            min_interest_coverage=2.0,     # actual 2.55x = 27.5% cushion (no flag)
            min_current_ratio=1.20,        # actual 1.10x = BREACH
            min_ebitda_absolute=18e6,      # actual $17M = BREACH (-5.6%)
        ),
        qualitative_flags=QualitativeFlags(
            going_concern=False,
            audit_qualified_opinion=False,
            material_weakness=True,            # severe
            restatement_in_last_2y=False,
            auditor_change_in_last_1y=True,    # concern
            late_filing_in_last_1y=False,
            other_qualitative_notes=[
                "CEO replaced 8 months ago",
                "Top 3 customers = 55% of revenue",
            ],
        ),
    )

    output = analyze(current)
    print(format_memo(output))
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    case_public_lfmd()
    case_private_synthetic()
    case_private_with_peers_and_history()
    case_private_with_covenants_and_flags()
