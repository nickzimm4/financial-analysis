"""End-to-end test: run LFMD + QVC Group spreads through the credit_analysis pipeline.

For each name:
  1. Read the Excel spread via credit_analysis_excel.read_spread()
  2. Patch any fields the reader missed (real-world labels don't always match aliases)
  3. Run analyze() to produce a CreditAnalysisOutput
  4. Render markdown memo and PDF
  5. Print headline + risk drivers for quick comparison

Demonstrates the full pipeline a credit analyst would use on a real engagement.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import openpyxl
import credit_analysis_excel as ce
from credit_analysis import analyze, format_memo, CompanyFinancials
from credit_analysis_pdf import render_memo_to_pdf


LFMD_PATH = Path("../LFMD Financial Spread.xlsx")
QVC_PATH = Path("../qvc_group_2025/qvc_group_financial_spread.xlsx")


def patch_qvc_fields(fin: CompanyFinancials, sheet_path: Path,
                     use_adj_ebitda: bool = False) -> CompanyFinancials:
    """Force-overwrite fields the standard reader misread on the QVC spread.

    Reader gaps observed:
      - Row 26 "EBITDA (=OpInc + D&A)"      - parens in label trip the regex
      - Row 30 "Net Income (Loss)"           - parens trip the regex
      - Row 35 "Adj. EBITDA"                 - reader prefers GAAP EBITDA
      - Row 67 "  Memo: Total Debt"          - prefix "Memo: " not in alias table
                                               => reader fell back to row 57 (LTD only)
                                               and missed $5.1B of other debt
      - Row 66 "Total Equity (Deficit)"      - variant not in alias table
                                               => reader pulled from row 4-7 metadata
      - LTM column G empty                   - falls back to FY2025 (column F)

    Two-mode patch:
      use_adj_ebitda=False (default): GAAP EBITDA — captures QVC's actual
                                       12-mo impairment write-downs (-$1.7B)
      use_adj_ebitda=True:             Adj. EBITDA — underlying cash earnings
                                       power excluding impairments (+$781M)
    """
    wb = openpyxl.load_workbook(sheet_path, data_only=True, read_only=True)
    ws = wb["QVC Group Spread"]
    fy25 = "F"

    def read(row: int) -> float:
        v = ws[f"{fy25}{row}"].value
        return float(v) * 1e6 if v is not None else None

    # FORCE overwrite — reader's values for these are wrong for QVC layout
    fin.ebitda_ttm = read(35) if use_adj_ebitda else read(26)
    fin.net_income_continuing_ops = read(30)
    fin.total_debt = read(67)             # Memo: Total Debt (full $5.9B)
    fin.long_term_debt = read(57) or 0.0  # Long-term portion only ($790M)
    fin.short_term_debt = max(0.0, (fin.total_debt or 0.0) - fin.long_term_debt)
    fin.equity_value = read(66)           # Total Equity (Deficit) - NEGATIVE for QVC
    return fin


def run_case(label: str, spread_path: Path, is_private: bool = False,
             is_manufacturer: bool = False, qvc_patch: bool = False,
             use_adj_ebitda: bool = False):
    print("=" * 78)
    print(f"  {label}")
    print("=" * 78)

    # 1. Read spread
    result = ce.read_spread(spread_path, is_private=is_private,
                             is_manufacturer=is_manufacturer)
    fin = result.financials
    print(f"  Spread read: period={result.period_read}, "
          f"history={result.n_historical_periods}, "
          f"notes={len(result.notes)}")

    # 2. Patch QVC-specific gaps if asked
    if qvc_patch:
        fin = patch_qvc_fields(fin, spread_path, use_adj_ebitda=use_adj_ebitda)
        ebitda_mode = "Adj. EBITDA (+$781M)" if use_adj_ebitda else "GAAP EBITDA (-$1.7B w/ impairments)"
        print(f"  Patched QVC fields | EBITDA mode: {ebitda_mode}")

    # Print what we got
    def fmt(x): return f"${x/1e6:.0f}M" if x else "n/a"
    print(f"\n  Sales TTM       : {fmt(fin.sales_ttm)}")
    print(f"  EBIT TTM        : {fmt(fin.ebit_ttm)}")
    print(f"  EBITDA TTM      : {fmt(fin.ebitda_ttm)}")
    print(f"  Net Income      : {fmt(fin.net_income_continuing_ops)}")
    print(f"  Cash            : {fmt(fin.cash_and_equivalents)}")
    print(f"  Total Debt      : {fmt(fin.total_debt)}")
    print(f"  Total Liab      : {fmt(fin.total_liabilities)}")
    print(f"  Total Assets    : {fmt(fin.total_assets)}")
    print(f"  Equity Value    : {fmt(fin.equity_value)}")
    print(f"  Retained Earn   : {fmt(fin.retained_earnings)}")

    # 3. Analyze
    out = analyze(fin)

    # 4. Headline + risk drivers
    print(f"\n  HEADLINE PD     : {out.headline_pd_1y*100:.2f}%")
    print(f"  Internal Rating : {out.internal_rating}/10 ({out.internal_rating_label})")
    print(f"  S&P Equivalent  : {out.sp_equivalent}")
    print(f"  Basis           : {out.headline_pd_basis}")
    print(f"  PD range        : {out.pd_range_low*100:.2f}% - {out.pd_range_high*100:.2f}%")
    print(f"  Altman {out.altman_variant} : {out.altman_z:.2f} ({out.altman_zone})"
          if out.altman_z is not None else "  Altman          : n/a")
    print(f"\n  Top risk drivers:")
    for i, d in enumerate(out.top_risk_drivers, 1):
        print(f"    {i}. [{d.get('severity', '?')}] {d['driver']}: {d['value']}")

    # 5. Memo + PDF
    md = format_memo(out)
    md_path = Path(f"output_{label.lower().replace(' ', '_')}.md")
    md_path.write_text(md, encoding="utf-8")
    pdf_path = Path(f"output_{label.lower().replace(' ', '_')}.pdf")
    try:
        render_memo_to_pdf(md, pdf_path, title=fin.company_name)
        print(f"\n  Memo written    : {md_path} ({md_path.stat().st_size:,} bytes)")
        print(f"  PDF written     : {pdf_path} ({pdf_path.stat().st_size:,} bytes)")
    except Exception as e:
        print(f"\n  Memo written    : {md_path}")
        print(f"  PDF render      : FAILED - {e}")
    print()


def run_private_with_overrides():
    """Demonstrate the overrides path for private companies — no yfinance.

    Uses the LFMD spread BUT marks is_private=True (so yfinance supplement is
    suppressed) and supplies retained_earnings via overrides as if from a
    procured private-company source. Confirms Altman computes via overrides.
    """
    print("=" * 78)
    print("  PRIVATE OVERRIDE PATH (synthetic, using LFMD spread as private)")
    print("=" * 78)
    result = ce.read_spread(
        LFMD_PATH,
        is_private=True,
        is_manufacturer=False,
        supplement_from_yfinance=False,
        overrides={"retained_earnings": -238e6},
    )
    fin = result.financials
    print(f"  Spread read: period={result.period_read}, notes={len(result.notes)}")
    print(f"  Retained earnings (via override): ${fin.retained_earnings/1e6:.0f}M")
    out = analyze(fin)
    print(f"\n  HEADLINE PD     : {out.headline_pd_1y*100:.2f}%")
    print(f"  Internal Rating : {out.internal_rating}/10 ({out.internal_rating_label})")
    print(f"  S&P Equivalent  : {out.sp_equivalent}")
    print(f"  Basis           : {out.headline_pd_basis}")
    print(f"  Altman {out.altman_variant} : {out.altman_z:.2f} ({out.altman_zone})"
          if out.altman_z is not None else "  Altman          : n/a")
    print()


if __name__ == "__main__":
    run_case("LFMD", LFMD_PATH, is_private=False, is_manufacturer=False)
    # Two views of QVC: GAAP (includes 2025's $2B+ impairments) vs Adj. (excludes)
    run_case("QVC Group (GAAP EBITDA)", QVC_PATH, qvc_patch=True, use_adj_ebitda=False)
    run_case("QVC Group (Adj. EBITDA)", QVC_PATH, qvc_patch=True, use_adj_ebitda=True)
    run_private_with_overrides()
