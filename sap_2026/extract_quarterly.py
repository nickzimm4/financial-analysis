"""Parse SAP quarterly statement EX-99.1 files (table-based extraction).

For each quarter, find the IS, BS, and CF tables by content fingerprint, then
extract column-1 (current-period) values for each known label.

Output: JSON keyed by quarter label.
"""
import json
import re
import sys
from pathlib import Path
from bs4 import BeautifulSoup
import warnings
warnings.filterwarnings('ignore')

ROOT = Path(__file__).parent
QDIR = ROOT / "quarters"

QUARTERS = [
    ("Q2_2024", "2024-06-30", "0001104659-24-082105", "tm2419988d1_ex99-1.htm", "2024-07-24"),
    ("Q3_2024", "2024-09-30", "0001104659-24-110719", "tm2426630d1_ex99-1.htm", "2024-10-23"),
    ("Q4_2024", "2024-12-31", "0001104659-25-006886", "tm254685d1_ex99-1.htm",  "2025-01-29"),
    ("Q1_2025", "2025-03-31", "0001104659-25-038859", "tm2512979d1_ex99-1.htm", "2025-04-25"),
    ("Q2_2025", "2025-06-30", "0001104659-25-070485", "tm2521516d1_ex99-1.htm", "2025-07-25"),
    ("Q3_2025", "2025-09-30", "0001104659-25-102307", "tm2529346d1_ex99-1.htm", "2025-10-27"),
    ("Q4_2025", "2025-12-31", "0001104659-26-009465", "tm264433d1_ex99-1.htm",  "2026-02-03"),
    ("Q1_2026", "2026-03-31", "0001104659-26-049650", "tm2612672d1_ex99-1.htm", "2026-04-28"),
]


def parse_num(s):
    if s is None:
        return None
    s = s.strip().replace('\xa0', ' ').replace('​', '')
    s = s.replace('–', '-').replace('−', '-').replace(',', '')
    s = s.strip()
    if s in ('-', 'NA', '>100', '<-100', '', '—'):
        return None
    # Strip trailing % or pp
    s = re.sub(r'(pp|%)$', '', s)
    try:
        return float(s)
    except ValueError:
        return None


def normalize_ws(s):
    return re.sub(r'\s+', ' ', s).strip()


def get_row_cells(row):
    return [normalize_ws(c.get_text(' ', strip=True)) for c in row.find_all(['th', 'td'])]


def find_table_by_fingerprint(soup, must_contain_all):
    """Find first table whose normalized text contains all listed substrings."""
    for t in soup.find_all('table'):
        txt = normalize_ws(t.get_text(' ', strip=True))
        if all(s in txt for s in must_contain_all):
            return t
    return None


def extract_table_rows(table):
    """Return list of (label, cell_strs) for each row, where cells skip the label cell."""
    out = []
    for r in table.find_all('tr'):
        cells = get_row_cells(r)
        if not cells:
            continue
        # First non-empty cell is label, rest are values
        label = cells[0].strip()
        values = cells[1:]
        out.append((label, values))
    return out


# Income statement: matched labels (regex on the row label, all match-mode case-sensitive substrings)
IS_LABELS = {
    "Cloud": "CloudRevenue",
    "Cloud and": "CloudAndSoftware",  # 'Cloud and software'
    "Software licenses": "SoftwareLicenses",
    "Software support": "SoftwareSupport",
    "Software licenses and support": "SoftwareLicensesAndSupport",
    "Services": "ServicesRevenue",
    "Total revenue": "TotalRevenue",
    "Cost of cloud and software": "CostOfCloudAndSW",
    "Cost of cloud": "CostOfCloud",
    "Cost of software licenses and support": "CostOfSWLicSupport",
    "Cost of services": "CostOfServices",
    "Total cost of revenue": "TotalCostOfRevenue",
    "Gross profit": "GrossProfit",
    "Research and development": "RD",
    "Sales and marketing": "SM",
    "General and administration": "GA",
    "Restructuring": "Restructuring",
    "Other operating income/expense, net": "OtherOpInc",
    "Total operating expenses": "TotalOpEx",
    "Operating profit": "OperatingProfit",  # also matches "Operating profit (loss)"
    "Other non-operating income/expense, net": "OtherNonOp",
    "Finance income": "FinanceIncome",
    "Finance costs": "FinanceCosts",
    "Financial income, net": "FinancialIncomeNet",
    "Profit (loss) before tax": "EBT",
    "Income tax expense": "IncomeTax",
    "Profit (loss) after tax": "NetIncome",
    "Attributable to owners of parent": "NetIncomeToParent",
    "Attributable to non-controlling interests": "NetIncomeToNCI",
    "Earnings per share, basic": "EPSBasic",
    "Earnings per share, diluted": "EPSDiluted",
}

BS_LABELS = {
    "Cash and cash equivalents": "Cash",
    "Trade and other receivables": "TradeReceivables",
    "Total current assets": "CurrentAssets",
    "Goodwill": "Goodwill",
    "Intangible assets": "IntangiblesExGW",
    "Property, plant, and equipment": "PPE",
    "Total non-current assets": "NoncurrentAssets",
    "Total assets": "TotalAssets",
    "Trade and other payables": "TradePayables",
    "Financial liabilities": "FinLiabilitiesCurrent",  # picks first occurrence (current)
    "Contract liabilities": "ContractLiabCurrent",
    "Total current liabilities": "CurrentLiabilities",
    "Total non-current liabilities": "NoncurrentLiabilities",
    "Total liabilities": "TotalLiabilities",
    "Equity attributable to owners of parent": "EquityToParent",
    "Non-controlling interests": "NCI",
    "Total equity": "TotalEquity",
}

CF_LABELS = {
    "Net cash flows from operating activities": "CFO_YTD",
    "Purchase of intangible assets and property, plant, and equipment": "Capex_YTD",
    "Net cash flows from investing activities": "CFI_YTD",
    "Dividends paid": "DivPaid_YTD",
    "Purchase of treasury shares": "Buybacks_YTD",
    "Net cash flows from financing activities": "CFF_YTD",
    "Interest paid": "InterestPaid_YTD",
    "Depreciation and amortization": "DA_YTD",
    "Share-based payment expense": "SBC_YTD",
    "Income tax expense": "IncomeTaxAddback_YTD",
    "Repayments of borrowings": "Repayments_YTD",
}


def extract_from_table(table, label_map, value_col_index=0):
    """For each row, if label matches a key, extract value at value_col_index."""
    out = {}
    seen_labels = set()
    for r in table.find_all('tr'):
        cells = get_row_cells(r)
        if not cells:
            continue
        label = cells[0].strip()
        # Try longest-match first to disambiguate
        for needle, key in sorted(label_map.items(), key=lambda kv: -len(kv[0])):
            if needle in label and key not in seen_labels:
                # Find value column - skip empty cells, footnote markers, and percent-change columns
                vals = cells[1:]
                cleaned = []
                for v in vals:
                    vs = v.strip().replace('\xa0', '')
                    # skip empty cells (HTML spacers) and bare footnote markers
                    if vs == '' or re.fullmatch(r'[1-4]', vs):
                        continue
                    cleaned.append(v)
                if value_col_index < len(cleaned):
                    out[key] = parse_num(cleaned[value_col_index])
                    seen_labels.add(key)
                break
    return out


def parse_quarter(qlabel):
    p = QDIR / f"{qlabel.lower()}_ex99.htm"
    soup = BeautifulSoup(open(p, encoding='utf-8'), 'lxml')

    # IS: full income statement table - has 'Cost of cloud' AND 'Operating profit' AND 'Profit (loss) after tax'
    is_t = find_table_by_fingerprint(soup, ["Cost of cloud", "Operating profit", "Profit (loss) after tax"])
    is_data = extract_from_table(is_t, IS_LABELS, value_col_index=0) if is_t else {}

    # BS: may be split across two tables (assets / liab+equity). Find any table
    # containing BS items and merge.
    bs_data = {}
    for t in soup.find_all('table'):
        txt = normalize_ws(t.get_text(' ', strip=True))
        if any(s in txt for s in ["Total assets", "Total equity", "Total non-current liabilities"]):
            partial = extract_from_table(t, BS_LABELS, value_col_index=0)
            for k, v in partial.items():
                if k not in bs_data and v is not None:
                    bs_data[k] = v

    # CF: 'Net cash flows from operating activities' AND 'Net cash flows from investing'
    cf_t = find_table_by_fingerprint(soup, ["Net cash flows from operating activities", "Net cash flows from investing activities"])
    cf_data = extract_from_table(cf_t, CF_LABELS, value_col_index=0) if cf_t else {}

    return {"income": is_data, "balance": bs_data, "cashflow_ytd": cf_data}


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    all_data = {}
    for q in QUARTERS:
        qlabel, qend, accn, doc, filed = q
        try:
            d = parse_quarter(qlabel)
            d["meta"] = {"quarter_end": qend, "accn": accn, "doc": doc, "filed": filed}
            all_data[qlabel] = d
        except Exception as e:
            print(f"{qlabel}: ERROR {e}")
            all_data[qlabel] = {"error": str(e), "income": {}, "balance": {}, "cashflow_ytd": {}}

    # Sanity
    print(f"\n{'Item (€M)':<28} | " + " | ".join(f"{q[0]:>10}" for q in QUARTERS))
    print("-" * 140)
    for key in ["TotalRevenue", "CloudRevenue", "GrossProfit", "RD", "SM", "GA", "Restructuring", "OperatingProfit", "EBT", "NetIncome", "EPSDiluted"]:
        row = []
        for q in QUARTERS:
            v = all_data[q[0]]["income"].get(key)
            row.append(f"{v:>10,.1f}" if v is not None else f"{'-':>10}")
        print(f"{key:<28} | " + " | ".join(row))
    print()
    for key in ["Cash", "TotalAssets", "TotalLiabilities", "TotalEquity", "Goodwill"]:
        row = []
        for q in QUARTERS:
            v = all_data[q[0]]["balance"].get(key)
            row.append(f"{v:>10,.1f}" if v is not None else f"{'-':>10}")
        print(f"{key:<28} | " + " | ".join(row))
    print()
    for key in ["CFO_YTD", "Capex_YTD", "CFI_YTD", "CFF_YTD", "Buybacks_YTD", "DA_YTD", "SBC_YTD"]:
        row = []
        for q in QUARTERS:
            v = all_data[q[0]]["cashflow_ytd"].get(key)
            row.append(f"{v:>10,.1f}" if v is not None else f"{'-':>10}")
        print(f"{key:<28} | " + " | ".join(row))

    json.dump(all_data, open(ROOT / "quarterly_extract.json", "w"), indent=2, default=str)
    print(f"\nWrote {ROOT / 'quarterly_extract.json'}")


if __name__ == "__main__":
    main()
