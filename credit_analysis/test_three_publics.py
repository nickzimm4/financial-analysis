"""End-to-end test on three public names of different geographies and credit profiles:
  - t'way Air (091810.KS): Korean LCC, KOSPI-listed — tests non-US yfinance coverage
  - Norwegian Cruise Line Holdings (NCLH): high-leverage US cruise operator
  - Carnival Corporation (CCL): largest cruise operator, similar leverage profile

Each goes through fetch_public_company_financials -> analyze -> memo -> PDF.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from credit_analysis import (
    fetch_public_company_financials, analyze, format_memo,
)
from credit_analysis_pdf import render_memo_to_pdf


def fmt(x):
    if x is None: return "n/a"
    if isinstance(x, float) and abs(x) >= 1e9: return f"${x/1e9:.2f}B"
    if isinstance(x, float) and abs(x) >= 1e6: return f"${x/1e6:.0f}M"
    return f"${x:,.0f}"


def run_case(ticker: str, label: str | None = None):
    label = label or ticker
    print("=" * 78)
    print(f"  {label}  (ticker: {ticker})")
    print("=" * 78)

    try:
        fin = fetch_public_company_financials(ticker)
    except Exception as e:
        print(f"  FETCH FAILED: {e}")
        print()
        return

    print(f"\n  Company         : {fin.company_name or 'unknown'}")
    print(f"  Sector / Industry: {fin.sector or '?'} / {fin.industry or '?'}")
    print(f"  Currency        : {fin.currency or 'USD'}")
    print(f"  Sales TTM       : {fmt(fin.sales_ttm)}")
    print(f"  EBITDA TTM      : {fmt(fin.ebitda_ttm)}")
    print(f"  EBIT TTM        : {fmt(fin.ebit_ttm)}")
    print(f"  Net Income      : {fmt(fin.net_income_continuing_ops)}")
    print(f"  Cash            : {fmt(fin.cash_and_equivalents)}")
    print(f"  Total Debt      : {fmt(fin.total_debt)}")
    print(f"  Total Assets    : {fmt(fin.total_assets)}")
    print(f"  Total Liab      : {fmt(fin.total_liabilities)}")
    print(f"  Equity (mkt cap): {fmt(fin.equity_value)}")
    print(f"  Equity vol (annl): {fin.equity_vol:.1%}" if fin.equity_vol else "  Equity vol      : n/a")
    print(f"  1-year return   : {fin.ret_1y:+.1%}" if fin.ret_1y is not None else "  1-year return   : n/a")
    print(f"  Retained Earn   : {fmt(fin.retained_earnings)}")

    out = analyze(fin)

    print(f"\n  HEADLINE PD     : {out.headline_pd_1y*100:.2f}%")
    print(f"  Internal Rating : {out.internal_rating}/10 ({out.internal_rating_label})")
    print(f"  S&P Equivalent  : {out.sp_equivalent}")
    print(f"  Basis           : {out.headline_pd_basis}")
    print(f"  PD range        : {out.pd_range_low*100:.2f}% - {out.pd_range_high*100:.2f}%")
    print(f"  Altman {out.altman_variant} : {out.altman_z:.2f} ({out.altman_zone})"
          if out.altman_z is not None else "  Altman          : n/a")
    print(f"  Recommendation  : {out.recommendation_verdict}")
    print(f"\n  Top risk drivers:")
    for i, d in enumerate(out.top_risk_drivers[:5], 1):
        print(f"    {i}. {d['driver']}: {d.get('value', '?')}")

    md = format_memo(out)
    md_path = Path(f"output_{ticker.replace('.', '_').replace('/', '_').lower()}.md")
    pdf_path = Path(f"output_{ticker.replace('.', '_').replace('/', '_').lower()}.pdf")
    md_path.write_text(md, encoding="utf-8")
    try:
        render_memo_to_pdf(md, pdf_path, title=fin.company_name or ticker)
        print(f"\n  Memo            : {md_path}  ({md_path.stat().st_size:,} bytes)")
        print(f"  PDF             : {pdf_path}  ({pdf_path.stat().st_size:,} bytes)")
    except Exception as e:
        print(f"  PDF render FAILED: {e}")
    print()


def run_ccl_with_ratings():
    print("=" * 78)
    print("  Carnival Corporation (with agency rating cross-check)")
    print("=" * 78)

    from credit_analysis_rating_check import AgencyRatings

    fin = fetch_public_company_financials("CCL")
    # Synthetic agency ratings — illustrative, replace with real ones in production
    fin.agency_ratings = AgencyRatings(
        sp_rating="BB+",
        moodys_rating="Ba1",
        fitch_rating="BB",
        outlook="positive",
        last_updated="2026-Q1",
        source="synthetic - illustrative for cross-check demo",
    )

    out = analyze(fin)
    print(f"\n  Currency        : {fin.currency or 'USD'}")
    print(f"  HEADLINE PD     : {out.headline_pd_1y*100:.2f}%")
    print(f"  Internal Rating : {out.internal_rating}/10 ({out.internal_rating_label})")
    print(f"  S&P Equivalent  : {out.sp_equivalent}")
    print(f"  Basis           : {out.headline_pd_basis}")
    if out.rating_comparison:
        print(f"  Agency consensus: {out.rating_comparison.agency_consensus}")
        print(f"  Notch delta     : {out.rating_comparison.notch_delta_vs_consensus:+d}")
        print(f"  Divergence flag : {out.rating_comparison.severity or 'aligned'}")
    print(f"  Recommendation  : {out.recommendation_verdict}")
    print(f"\n  Top risk drivers:")
    for i, d in enumerate(out.top_risk_drivers[:5], 1):
        print(f"    {i}. {d['driver']}: {d.get('value', '?')}")

    md = format_memo(out)
    md_path = Path("output_ccl_with_ratings.md")
    pdf_path = Path("output_ccl_with_ratings.pdf")
    md_path.write_text(md, encoding="utf-8")
    try:
        render_memo_to_pdf(md, pdf_path, title=fin.company_name or "CCL")
        print(f"\n  Memo            : {md_path}  ({md_path.stat().st_size:,} bytes)")
        print(f"  PDF             : {pdf_path}  ({pdf_path.stat().st_size:,} bytes)")
    except Exception as e:
        print(f"  PDF render FAILED: {e}")
    print()


if __name__ == "__main__":
    run_case("091810.KS", "t'way Air (Korean LCC)")
    run_case("NCLH", "Norwegian Cruise Line Holdings")
    run_case("CCL", "Carnival Corporation")
    run_ccl_with_ratings()
