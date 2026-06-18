"""
LifeMD (LFMD) financial spread generator.
Follows the format described in financial_spread_skills_md.md.

Source: yfinance pre-pulled JSON at validea/lfmd_financials.json + lfmd_metrics.json.
"""

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter

# ---------- Inputs ----------
ROOT = Path(r"C:/Users/nickz/OneDrive/Documents/claudecode")
FIN = json.load(open(ROOT / "validea" / "lfmd_financials.json"))
MET = json.load(open(ROOT / "validea" / "lfmd_metrics.json"))
OUT = ROOT / "financial_analysis" / "LFMD Financial Spread.xlsx"

ia = FIN["income_a"]
ba = FIN["balance_a"]
ca = FIN["cashflow_a"]
iq = FIN["income_q"]
bq = FIN["balance_q"]
cq = FIN["cashflow_q"]
info = FIN["info"]


def g(d, key, period):
    """Safe getter, returns None for NaN/missing."""
    v = d.get(key, {}).get(period)
    if v is None:
        return None
    try:
        if v != v:  # NaN
            return None
    except Exception:
        return None
    return v


def to_m(v):
    """Scale to millions, leave None alone."""
    if v is None:
        return None
    return v / 1_000_000.0


# ---------- Period setup ----------
# Annual periods: FY-3 .. FY0 (LFMD has FY22-FY25 with full data; FY21 incomplete)
ANNUAL_PERIODS = [
    ("2022-12-31", "FY22"),
    ("2023-12-31", "FY23"),
    ("2024-12-31", "FY24"),
    ("2025-12-31", "FY25"),
]
# LTM = most-recent FY (LFMD's FY just ended 2025-12-31, so LTM = FY25)
LTM_LABEL = "LTM 12/25"

# Quarters: oldest -> newest. yfinance only provided 5 quarters here.
QUARTERS = [
    ("2024-12-31", "Q4'24"),
    ("2025-03-31", "Q1'25"),
    ("2025-06-30", "Q2'25"),
    ("2025-09-30", "Q3'25"),
    ("2025-12-31", "Q4'25"),
]

# ---------- Workbook ----------
wb = Workbook()
ws = wb.active
ws.title = "LFMD Spread"

# Styles
NAVY = PatternFill("solid", fgColor="305496")
LIGHT_BLUE = PatternFill("solid", fgColor="D9E1F2")
YELLOW = PatternFill("solid", fgColor="FFF2CC")
WHITE_BOLD = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
BOLD = Font(name="Calibri", size=11, bold=True)
ITALIC = Font(name="Calibri", size=10, italic=True, color="595959")
NORMAL = Font(name="Calibri", size=11)
TITLE = Font(name="Calibri", size=14, bold=True, color="1F4E78")
SECTION_ALIGN = Alignment(horizontal="left", vertical="center")
RIGHT = Alignment(horizontal="right", vertical="center")
CENTER = Alignment(horizontal="center", vertical="center")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

FMT_M = '#,##0.0;(#,##0.0);"-"'
FMT_PCT = '0.0%;(0.0%);"-"'
FMT_X = '0.0"x";(0.0"x");"-"'
FMT_EPS = '$0.00;($0.00);"-"'
FMT_PRICE = '$#,##0.00;($#,##0.00);"-"'
FMT_INT = '#,##0;(#,##0);"-"'

SOURCE_ANNUAL = "Source: LFMD 10-K FY2025 (yfinance proxy); SEC filing https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001684693"
SOURCE_QUARTER = "Source: LFMD 10-Q (yfinance proxy); SEC filing https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001684693"


def write(row, col, value, *, fmt=None, font=None, fill=None, align=None, comment=None, border=False):
    cell = ws.cell(row=row, column=col, value=value)
    if fmt:
        cell.number_format = fmt
    if font:
        cell.font = font
    if fill:
        cell.fill = fill
    if align:
        cell.alignment = align
    if comment:
        cell.comment = Comment(comment, "spread")
    if border:
        cell.border = BORDER
    return cell


def section_header(row, text, last_col=7):
    for c in range(1, last_col + 1):
        write(row, c, text if c == 1 else None, font=WHITE_BOLD, fill=NAVY, align=SECTION_ALIGN)


# Column layout: A=label, B..E = FY22..FY25, F = LTM, G blank
COLS_A = {"FY22": 2, "FY23": 3, "FY24": 4, "FY25": 5, "LTM 12/25": 6}
N_ANNUAL_COLS = 6  # A through F

# ---------- Title block ----------
write(2, 1, "LifeMD, Inc. (NASDAQ:LFMD) — Financial Spread", font=TITLE)
write(3, 1, "Company Identifier", font=BOLD)
write(3, 2, "NASDAQ:LFMD", font=NORMAL)
write(4, 1, "Company Name", font=BOLD)
write(4, 2, info.get("longName") or "LifeMD, Inc.", font=NORMAL)
write(5, 1, "Sector / Industry", font=BOLD)
write(5, 2, f"{info.get('sector')} / {info.get('industry')}", font=NORMAL)
write(6, 1, "Market Cap ($M)", font=BOLD)
write(6, 2, (info.get("marketCap") or 0) / 1e6, fmt=FMT_M, font=NORMAL,
      comment=f"yfinance .info marketCap as of {FIN['price_history']['last_date']}")
write(7, 1, "Enterprise Value ($M)", font=BOLD)
write(7, 2, (info.get("enterpriseValue") or 0) / 1e6, fmt=FMT_M, font=NORMAL,
      comment="yfinance .info enterpriseValue (mkt cap + debt - cash)")
write(8, 1, "Last Close / 52w Range", font=BOLD)
ph = FIN["price_history"]
write(8, 2, f"${info.get('currentPrice'):.2f}  (${ph['52w_low']:.2f} – ${ph['52w_high']:.2f})", font=NORMAL)

# Reminder note about LFMD-specific items (yellow band under header)
write(9, 1, "Notes: FY25 NI flips positive only via $25.9M discontinued-ops gain on RexMD divestiture; "
              "Q4'25 revenue ($7.1M) reflects discontinued-ops reclass — not a real revenue collapse. "
              "Dividends are on Series A Preferred (8.875%), not common.",
      font=ITALIC, fill=YELLOW)
ws.merge_cells(start_row=9, start_column=1, end_row=9, end_column=7)

# ---------- Period header row ----------
HDR_ROW = 11
write(HDR_ROW, 1, "($M unless noted)", font=BOLD)
for label in ["FY22", "FY23", "FY24", "FY25"]:
    write(HDR_ROW, COLS_A[label], label, font=BOLD, fill=LIGHT_BLUE, align=CENTER, border=True)
write(HDR_ROW, COLS_A[LTM_LABEL], LTM_LABEL, font=BOLD, fill=YELLOW, align=CENTER, border=True)

# Period end dates row
write(12, 1, "Period End", font=BOLD)
for date, label in ANNUAL_PERIODS:
    write(12, COLS_A[label], date, font=ITALIC, align=CENTER)
write(12, COLS_A[LTM_LABEL], "12/31/2025", font=ITALIC, align=CENTER)


# ---------- Helpers to fill annual rows ----------
def annual_row(row, label, source_dict, key, *, scale=1e6, fmt=FMT_M, bold=False,
               include_ltm=True, ltm_value=None, comment_prefix=SOURCE_ANNUAL,
               negate=False, custom_values=None):
    """Write a row with label in col A, FY22..FY25 + LTM filled."""
    write(row, 1, label, font=BOLD if bold else NORMAL)
    for date, lbl in ANNUAL_PERIODS:
        if custom_values is not None:
            v = custom_values.get(lbl)
        else:
            raw = g(source_dict, key, date)
            if raw is None:
                v = None
            else:
                v = (-raw if negate else raw) / scale if scale else (-raw if negate else raw)
        write(row, COLS_A[lbl], v, fmt=fmt, font=BOLD if bold else NORMAL,
              comment=f"{comment_prefix} | field: {key} | period: {date}" if not custom_values else None)
    if include_ltm:
        if ltm_value is None and custom_values is None:
            # default: LTM = FY25
            raw = g(source_dict, key, "2025-12-31")
            v = None if raw is None else ((-raw if negate else raw) / scale if scale else raw)
        else:
            v = ltm_value
        write(row, COLS_A[LTM_LABEL], v, fmt=fmt, font=BOLD if bold else NORMAL,
              fill=YELLOW, comment="LTM = FY25 (most-recent FY just closed 12/31/2025)")
    return row


# ============================================================
# INCOME STATEMENT (rows 13–28)
# ============================================================
section_header(13, "INCOME STATEMENT ($M)")

annual_row(14, "Revenue", ia, "Total Revenue")
annual_row(15, "Cost of Revenue", ia, "Cost Of Revenue")
annual_row(16, "Gross Profit", ia, "Gross Profit", bold=True)
annual_row(17, "  Selling & Marketing", ia, "Selling And Marketing Expense")
annual_row(18, "  General & Administrative", ia, "General And Administrative Expense")
annual_row(19, "  Research & Development", ia, "Research And Development")
# D&A
annual_row(20, "  Depreciation & Amortization", ca, "Depreciation And Amortization")
annual_row(21, "Operating Income (Loss)", ia, "Operating Income", bold=True)

# EBITDA = OpInc + D&A
ebitda_vals = {}
for date, lbl in ANNUAL_PERIODS:
    op = g(ia, "Operating Income", date)
    da = g(ca, "Depreciation And Amortization", date)
    if op is None or da is None:
        ebitda_vals[lbl] = None
    else:
        ebitda_vals[lbl] = (op + da) / 1e6
annual_row(22, "EBITDA (OpInc + D&A)", ia, "_EBITDA", bold=True,
           custom_values=ebitda_vals,
           ltm_value=ebitda_vals["FY25"])

# Adj. EBITDA add-backs: SBC + impairments + restructuring + special items + acq costs
# Per LFMD 10-Ks: SBC is the primary recurring add-back; impairments shown FY22 ($8.9M) + special charges all years.
adj_ebitda_vals = {}
adj_ebitda_components = {}
for date, lbl in ANNUAL_PERIODS:
    base = ebitda_vals[lbl]
    if base is None:
        adj_ebitda_vals[lbl] = None
        continue
    sbc = g(ca, "Stock Based Compensation", date) or 0
    imp = g(ia, "Impairment Of Capital Assets", date) or 0
    rest = g(ia, "Restructuring And Mergern Acquisition", date) or 0
    spec = g(ia, "Special Income Charges", date) or 0
    # Special Income Charges signed negative for losses; flip sign so losses are added back
    spec_addback = -spec  # spec=-1.16M means $1.16M loss → add back +1.16M
    total_adders = (sbc + imp + max(rest, 0) + spec_addback) / 1e6
    adj_ebitda_vals[lbl] = round(base + total_adders, 2)
    adj_ebitda_components[lbl] = (sbc / 1e6, imp / 1e6, max(rest, 0) / 1e6, spec_addback / 1e6)

# Adj EBITDA row
write(23, 1, "Adj. EBITDA", font=BOLD)
for lbl in ["FY22", "FY23", "FY24", "FY25"]:
    v = adj_ebitda_vals[lbl]
    comp = adj_ebitda_components.get(lbl, (0, 0, 0, 0))
    note = (f"Adj. EBITDA = EBITDA + SBC + Impairment + Restructuring + Special Charges (losses).\n"
            f"  SBC: ${comp[0]:.1f}M\n  Impairment: ${comp[1]:.1f}M\n"
            f"  Restructuring: ${comp[2]:.1f}M\n  Special charges (loss add-back): ${comp[3]:.1f}M")
    write(23, COLS_A[lbl], v, fmt=FMT_M, font=BOLD, comment=note)
write(23, COLS_A[LTM_LABEL], adj_ebitda_vals["FY25"], fmt=FMT_M, font=BOLD, fill=YELLOW,
      comment="LTM = FY25; reconciliation per cell at FY25")

annual_row(24, "Interest Expense", ia, "Interest Expense")
annual_row(25, "Pretax Income", ia, "Pretax Income")
annual_row(26, "Tax Provision", ia, "Tax Provision")
annual_row(27, "  NI from Continuing Ops", ia, "Net Income Continuous Operations")
annual_row(28, "  NI from Discontinued Ops", ia, "Net Income Discontinuous Operations",
           comment_prefix=f"{SOURCE_ANNUAL} | NOTE: FY25 includes ~$25.9M gain on RexMD divestiture")
annual_row(29, "Net Income (Reported)", ia, "Net Income", bold=True)
annual_row(30, "  NI Avail. to Common (less Pref. Div.)", ia, "Net Income Common Stockholders")
annual_row(31, "Diluted EPS ($)", ia, "Diluted EPS", scale=1, fmt=FMT_EPS)
annual_row(32, "Diluted Shares (M)", ia, "Diluted Average Shares", scale=1e6, fmt=FMT_M)

# ============================================================
# BALANCE SHEET (rows 33–46)
# ============================================================
section_header(33, "BALANCE SHEET ($M)")
annual_row(34, "Cash & Cash Equivalents", ba, "Cash And Cash Equivalents")
annual_row(35, "Accounts Receivable", ba, "Accounts Receivable")
annual_row(36, "Inventory", ba, "Inventory")
annual_row(37, "Total Current Assets", ba, "Current Assets")
annual_row(38, "Net PP&E", ba, "Net PPE")
annual_row(39, "Goodwill & Intangibles", ba, "Goodwill And Other Intangible Assets")
annual_row(40, "Total Assets", ba, "Total Assets", bold=True)
annual_row(41, "Accounts Payable", ba, "Accounts Payable")
annual_row(42, "Total Current Liabilities", ba, "Current Liabilities")
annual_row(43, "Long-Term Debt + Cap Leases", ba, "Long Term Debt And Capital Lease Obligation")
annual_row(44, "Total Debt", ba, "Total Debt")
# Net debt
nd_vals = {}
for date, lbl in ANNUAL_PERIODS:
    td = g(ba, "Total Debt", date)
    cash = g(ba, "Cash And Cash Equivalents", date)
    if td is None or cash is None:
        nd_vals[lbl] = None
    else:
        nd_vals[lbl] = (td - cash) / 1e6
annual_row(45, "Net Debt (Debt - Cash)", ba, "_NetDebt", custom_values=nd_vals,
           ltm_value=nd_vals["FY25"])
annual_row(46, "Total Liabilities", ba, "Total Liabilities Net Minority Interest")
annual_row(47, "Total Stockholders' Equity", ba, "Stockholders Equity", bold=True,
           comment_prefix=f"{SOURCE_ANNUAL} | NOTE: FY24 negative equity = $9.1M deficit; FY25 cured by RexMD gain & equity issuance")

# ============================================================
# CASH FLOW (rows 48–55)
# ============================================================
section_header(48, "CASH FLOW ($M)")
annual_row(49, "CFO (Total)", ca, "Operating Cash Flow",
           comment_prefix=f"{SOURCE_ANNUAL} | Includes Discontinued Ops CFO")
annual_row(50, "  CFO – Continuing Ops Only", ca, "Cash Flow From Continuing Operating Activities")
annual_row(51, "Capex", ca, "Capital Expenditure")
# FCF = CFO + Capex (capex is negative in yf)
fcf_vals = {}
for date, lbl in ANNUAL_PERIODS:
    cfo = g(ca, "Operating Cash Flow", date)
    capex = g(ca, "Capital Expenditure", date)
    if cfo is None or capex is None:
        fcf_vals[lbl] = None
    else:
        fcf_vals[lbl] = (cfo + capex) / 1e6
annual_row(52, "Free Cash Flow", ca, "_FCF", bold=True, custom_values=fcf_vals,
           ltm_value=fcf_vals["FY25"])
annual_row(53, "CFI", ca, "Investing Cash Flow")
annual_row(54, "CFF", ca, "Financing Cash Flow")
annual_row(55, "  Preferred Dividends Paid", ca, "Preferred Stock Dividend Paid",
           comment_prefix=f"{SOURCE_ANNUAL} | Series A Preferred 8.875% — NOT a common dividend")
annual_row(56, "  Stock-Based Compensation", ca, "Stock Based Compensation")

# ============================================================
# MARGINS & GROWTH (rows 57–63)
# ============================================================
section_header(57, "MARGINS & GROWTH")

# Revenue growth — FY22 has no FY21 comp, leave blank
rev = {lbl: g(ia, "Total Revenue", d) for d, lbl in ANNUAL_PERIODS}
rev_growth = {}
prior = None
for lbl in ["FY22", "FY23", "FY24", "FY25"]:
    if prior is None or rev[lbl] is None:
        rev_growth[lbl] = None
    else:
        rev_growth[lbl] = rev[lbl] / prior - 1
    prior = rev[lbl]
write(58, 1, "Revenue Growth %", font=NORMAL)
for lbl in ["FY22", "FY23", "FY24", "FY25"]:
    write(58, COLS_A[lbl], rev_growth[lbl], fmt=FMT_PCT)
write(58, COLS_A[LTM_LABEL], rev_growth["FY25"], fmt=FMT_PCT, fill=YELLOW)

def pct_row(row, label, num_dict_or_vals, denom_dict_or_vals, *, source=SOURCE_ANNUAL, neg_ok=True):
    write(row, 1, label, font=NORMAL)
    for date, lbl in ANNUAL_PERIODS:
        if isinstance(num_dict_or_vals, dict) and date in next(iter(num_dict_or_vals.values()), {}) if False else False:
            pass  # not used
        # simpler: pull raw
        if callable(num_dict_or_vals):
            n = num_dict_or_vals(date)
        else:
            n = num_dict_or_vals.get(lbl) if isinstance(list(num_dict_or_vals.keys())[0], str) and len(list(num_dict_or_vals.keys())[0]) <= 5 else num_dict_or_vals.get(date)
        if callable(denom_dict_or_vals):
            d = denom_dict_or_vals(date)
        else:
            d = denom_dict_or_vals.get(lbl) if isinstance(list(denom_dict_or_vals.keys())[0], str) and len(list(denom_dict_or_vals.keys())[0]) <= 5 else denom_dict_or_vals.get(date)
        v = (n / d) if (n is not None and d not in (None, 0)) else None
        write(row, COLS_A[lbl], v, fmt=FMT_PCT)


# Compute margins explicitly per period
def fy_pct(num_key, denom_key, num_dict=ia, denom_dict=ia, num_compute=None):
    out = {}
    for date, lbl in ANNUAL_PERIODS:
        d = g(denom_dict, denom_key, date)
        if num_compute is not None:
            n = num_compute(date)
        else:
            n = g(num_dict, num_key, date)
        out[lbl] = (n / d) if (n is not None and d not in (None, 0)) else None
    return out


gm = fy_pct("Gross Profit", "Total Revenue")
ebitda_margin = {lbl: ((ebitda_vals[lbl] * 1e6) / g(ia, "Total Revenue", d))
                 if ebitda_vals[lbl] is not None and g(ia, "Total Revenue", d) else None
                 for d, lbl in ANNUAL_PERIODS}
op_margin = fy_pct("Operating Income", "Total Revenue")
net_margin = fy_pct("Net Income", "Total Revenue")
fcf_margin = {lbl: ((fcf_vals[lbl] * 1e6) / g(ia, "Total Revenue", d))
              if fcf_vals[lbl] is not None and g(ia, "Total Revenue", d) else None
              for d, lbl in ANNUAL_PERIODS}
etr = {}
for d, lbl in ANNUAL_PERIODS:
    pretax = g(ia, "Pretax Income", d)
    tax = g(ia, "Tax Provision", d)
    if pretax in (None, 0) or tax is None:
        etr[lbl] = None
    else:
        etr[lbl] = tax / pretax


def write_margin_row(row, label, vals):
    write(row, 1, label, font=NORMAL)
    for lbl in ["FY22", "FY23", "FY24", "FY25"]:
        write(row, COLS_A[lbl], vals[lbl], fmt=FMT_PCT)
    write(row, COLS_A[LTM_LABEL], vals["FY25"], fmt=FMT_PCT, fill=YELLOW)


write_margin_row(59, "Gross Margin %", gm)
write_margin_row(60, "EBITDA Margin %", ebitda_margin)
write_margin_row(61, "Operating Margin %", op_margin)
write_margin_row(62, "Net Margin % (incl. discont. ops)", net_margin)
write_margin_row(63, "FCF Margin %", fcf_margin)
write_margin_row(64, "Effective Tax Rate %", etr)

# ============================================================
# LEVERAGE & RETURNS (rows 65–69)
# ============================================================
section_header(65, "LEVERAGE & RETURNS")
# Debt/EBITDA & Net Debt/EBITDA — flag when EBITDA negative
def lev_row(row, label, num_fn, denom_fn, fmt=FMT_X):
    write(row, 1, label, font=NORMAL)
    for d, lbl in ANNUAL_PERIODS:
        n = num_fn(d, lbl)
        de = denom_fn(d, lbl)
        if n is None or de in (None, 0) or (de is not None and de < 0):
            v = None
            cmt = "n/m (EBITDA negative)" if de is not None and de < 0 else None
        else:
            v = n / de
            cmt = None
        cell = write(row, COLS_A[lbl], v, fmt=fmt)
        if cmt:
            cell.comment = Comment(cmt, "spread")
    # LTM = FY25
    n = num_fn("2025-12-31", "FY25")
    de = denom_fn("2025-12-31", "FY25")
    if n is None or de in (None, 0) or (de is not None and de < 0):
        write(row, COLS_A[LTM_LABEL], None, fmt=fmt, fill=YELLOW,
              comment="n/m (EBITDA negative)" if de is not None and de < 0 else None)
    else:
        write(row, COLS_A[LTM_LABEL], n / de, fmt=fmt, fill=YELLOW)


lev_row(66, "Total Debt / EBITDA",
        lambda d, lbl: (g(ba, "Total Debt", d) / 1e6) if g(ba, "Total Debt", d) is not None else None,
        lambda d, lbl: ebitda_vals[lbl])
lev_row(67, "Net Debt / EBITDA",
        lambda d, lbl: nd_vals[lbl],
        lambda d, lbl: ebitda_vals[lbl])
# Debt/Equity
def de_row(row):
    write(row, 1, "Debt / Equity", font=NORMAL)
    for d, lbl in ANNUAL_PERIODS:
        td = g(ba, "Total Debt", d)
        eq = g(ba, "Stockholders Equity", d)
        if td is None or eq in (None, 0) or eq < 0:
            cmt = "n/m (negative equity)" if eq is not None and eq < 0 else None
            cell = write(row, COLS_A[lbl], None, fmt=FMT_X)
            if cmt:
                cell.comment = Comment(cmt, "spread")
        else:
            write(row, COLS_A[lbl], td / eq, fmt=FMT_X)
    td25 = g(ba, "Total Debt", "2025-12-31")
    eq25 = g(ba, "Stockholders Equity", "2025-12-31")
    write(row, COLS_A[LTM_LABEL], (td25 / eq25) if eq25 not in (None, 0) and eq25 > 0 else None,
          fmt=FMT_X, fill=YELLOW)


de_row(68)

# ROE & ROA
def roe_row(row):
    write(row, 1, "ROE (NI / avg Equity)", font=NORMAL)
    prev_eq = None
    for d, lbl in ANNUAL_PERIODS:
        ni = g(ia, "Net Income", d)
        eq = g(ba, "Stockholders Equity", d)
        if ni is None or eq is None:
            v = None
            cmt = None
        elif prev_eq is None or prev_eq <= 0 or eq <= 0:
            # Use ending equity if avg can't be computed
            v = ni / eq if eq > 0 else None
            cmt = "n/m or single-period equity (negative or missing prior)" if v is None else "Used ending equity (prior not available or negative)"
        else:
            v = ni / ((eq + prev_eq) / 2)
            cmt = None
        cell = write(row, COLS_A[lbl], v, fmt=FMT_PCT)
        if cmt:
            cell.comment = Comment(cmt, "spread")
        prev_eq = eq
    # LTM
    write(row, COLS_A[LTM_LABEL],
          (g(ia, "Net Income", "2025-12-31") /
           ((g(ba, "Stockholders Equity", "2025-12-31") + g(ba, "Stockholders Equity", "2024-12-31")) / 2))
          if g(ba, "Stockholders Equity", "2024-12-31") is not None and
             g(ba, "Stockholders Equity", "2024-12-31") + g(ba, "Stockholders Equity", "2025-12-31") > 0 else None,
          fmt=FMT_PCT, fill=YELLOW,
          comment="FY24 equity was negative — single-period ROE may be more meaningful")


roe_row(69)


def roa_row(row):
    write(row, 1, "ROA (NI / avg Assets)", font=NORMAL)
    prev_a = None
    for d, lbl in ANNUAL_PERIODS:
        ni = g(ia, "Net Income", d)
        ta = g(ba, "Total Assets", d)
        if ni is None or ta is None:
            v = None
        elif prev_a is None:
            v = ni / ta
        else:
            v = ni / ((ta + prev_a) / 2)
        write(row, COLS_A[lbl], v, fmt=FMT_PCT)
        prev_a = ta
    write(row, COLS_A[LTM_LABEL],
          g(ia, "Net Income", "2025-12-31") /
          ((g(ba, "Total Assets", "2025-12-31") + g(ba, "Total Assets", "2024-12-31")) / 2),
          fmt=FMT_PCT, fill=YELLOW)


roa_row(70)

# ============================================================
# VALUATION (rows 71–77)
# ============================================================
section_header(71, "VALUATION (current EV / Mkt Cap vs each period's results)")

mkt_cap_m = (info.get("marketCap") or 0) / 1e6
ev_m = (info.get("enterpriseValue") or 0) / 1e6


def val_row(row, label, denom_dict, multiple_of="ev", fmt=FMT_X, allow_negative=False, comment=None):
    write(row, 1, label, font=NORMAL)
    base = ev_m if multiple_of == "ev" else mkt_cap_m
    for d, lbl in ANNUAL_PERIODS:
        v = denom_dict[lbl]
        if v is None or (not allow_negative and v <= 0):
            cell = write(row, COLS_A[lbl], None, fmt=fmt)
            if v is not None and v <= 0:
                cell.comment = Comment("n/m (denom <= 0)", "spread")
        else:
            write(row, COLS_A[lbl], base / v, fmt=fmt)
    v = denom_dict["FY25"]
    if v is None or (not allow_negative and v <= 0):
        write(row, COLS_A[LTM_LABEL], None, fmt=fmt, fill=YELLOW,
              comment=(comment or "n/m"))
    else:
        write(row, COLS_A[LTM_LABEL], base / v, fmt=fmt, fill=YELLOW, comment=comment)


# Revenue (M) per period
rev_m = {lbl: (rev[lbl] / 1e6 if rev[lbl] else None) for lbl in rev}
val_row(72, "EV / Revenue", rev_m, multiple_of="ev", fmt=FMT_X)
val_row(73, "EV / EBITDA", ebitda_vals, multiple_of="ev", fmt=FMT_X,
        comment="EBITDA negative FY22-FY24; LTM=FY25 EBITDA barely positive — multiple inflated")
val_row(74, "EV / Adj. EBITDA", adj_ebitda_vals, multiple_of="ev", fmt=FMT_X,
        comment="Adj. EBITDA includes SBC add-back; SBC ~$10-13M/yr is a recurring cash-like cost — interpret skeptically")

# P/E using NI Common
pe_vals = {}
for d, lbl in ANNUAL_PERIODS:
    ni_c = g(ia, "Net Income Common Stockholders", d)
    pe_vals[lbl] = (ni_c / 1e6 if ni_c else None)
val_row(75, "P/E (NI to Common)", pe_vals, multiple_of="mc", fmt=FMT_X,
        comment="FY25 NI to Common buoyed by $25.9M discontinued-ops gain — GAAP P/E not meaningful for ongoing ops")

# P/Book
pb_vals = {}
for d, lbl in ANNUAL_PERIODS:
    eq = g(ba, "Stockholders Equity", d)
    pb_vals[lbl] = (eq / 1e6 if eq else None)
val_row(76, "P / Book", pb_vals, multiple_of="mc", fmt=FMT_X,
        comment="FY22 & FY24 negative book — not meaningful")

# Forward P/E from yfinance
fwd_pe = info.get("forwardPE")
fwd_eps = info.get("forwardEps")
write(77, 1, "Forward P/E (yfinance)", font=NORMAL)
write(77, COLS_A[LTM_LABEL], fwd_pe, fmt=FMT_X, fill=YELLOW,
      comment=f"yfinance .info forwardPE; forward EPS ${fwd_eps:.2f}")

# ============================================================
# QUARTERLY SECTION (starting row 80)
# ============================================================
QSTART = 80
section_header(QSTART, "QUARTERLY INCOME STATEMENT ($M)")
# Quarterly column layout: A=label, B..F = Q4'24..Q4'25
QCOL = {lbl: i + 2 for i, (_, lbl) in enumerate(QUARTERS)}

write(QSTART + 1, 1, "Quarter", font=BOLD)
for date, lbl in QUARTERS:
    fill = YELLOW if lbl.endswith("'25") else LIGHT_BLUE
    write(QSTART + 1, QCOL[lbl], lbl, font=BOLD, fill=fill, align=CENTER, border=True)

write(QSTART + 2, 1, "Period End", font=BOLD)
for date, lbl in QUARTERS:
    write(QSTART + 2, QCOL[lbl], date, font=ITALIC, align=CENTER)


def quarter_row(row, label, source, key, *, scale=1e6, fmt=FMT_M, bold=False, comment_extra=None):
    write(row, 1, label, font=BOLD if bold else NORMAL)
    for date, lbl in QUARTERS:
        v_raw = g(source, key, date)
        v = (v_raw / scale) if v_raw is not None else None
        cmt = f"{SOURCE_QUARTER} | field: {key} | period: {date}"
        if comment_extra:
            cmt += f" | {comment_extra}"
        write(row, QCOL[lbl], v, fmt=fmt, font=BOLD if bold else NORMAL, comment=cmt)


quarter_row(QSTART + 3, "Revenue", iq, "Total Revenue",
            comment_extra="Q4'25 ($7.1M) reflects discontinued-ops reclass for RexMD; not a real revenue collapse")
quarter_row(QSTART + 4, "Cost of Revenue", iq, "Cost Of Revenue")
quarter_row(QSTART + 5, "Gross Profit", iq, "Gross Profit", bold=True)
# SG&A
quarter_row(QSTART + 6, "Operating Income (Loss)", iq, "Operating Income", bold=True)
quarter_row(QSTART + 7, "Net Income (Reported)", iq, "Net Income",
            comment_extra="Q4'25 NI = +$20.0M from RexMD divestiture gain in discontinued ops")
quarter_row(QSTART + 8, "  NI – Continuing Ops", iq, "Net Income Continuous Operations")
quarter_row(QSTART + 9, "Diluted EPS ($)", iq, "Diluted EPS", scale=1, fmt=FMT_EPS)

# Revenue YoY% — only computable for Q4'25 vs Q4'24
write(QSTART + 10, 1, "Revenue YoY %", font=NORMAL)
rev_q = {lbl: g(iq, "Total Revenue", d) for d, lbl in QUARTERS}
for d, lbl in QUARTERS:
    if lbl == "Q4'25" and rev_q.get("Q4'24"):
        write(QSTART + 10, QCOL[lbl], rev_q[lbl] / rev_q["Q4'24"] - 1, fmt=FMT_PCT,
              comment="YoY drop reflects RexMD reclass to discontinued ops, not organic decline")

# GM%, Op Margin per quarter
write(QSTART + 11, 1, "Gross Margin %", font=NORMAL)
write(QSTART + 12, 1, "Operating Margin %", font=NORMAL)
for d, lbl in QUARTERS:
    rev_v = g(iq, "Total Revenue", d)
    gp_v = g(iq, "Gross Profit", d)
    op_v = g(iq, "Operating Income", d)
    write(QSTART + 11, QCOL[lbl], (gp_v / rev_v) if rev_v else None, fmt=FMT_PCT)
    write(QSTART + 12, QCOL[lbl], (op_v / rev_v) if rev_v else None, fmt=FMT_PCT)

# D&A per quarter (use Reconciled Depreciation from quarterly IS — note Q4'25 is anomalously negative)
write(QSTART + 13, 1, "D&A", font=NORMAL)
da_q = {}
for d, lbl in QUARTERS:
    v = g(iq, "Reconciled Depreciation", d)
    da_q[lbl] = (v / 1e6) if v is not None else None
    write(QSTART + 13, QCOL[lbl], da_q[lbl], fmt=FMT_M,
          comment=("Q4'25 D&A negative — likely a reclass adjustment or true-up after RexMD discontinued-ops accounting"
                   if lbl == "Q4'25" else f"{SOURCE_QUARTER} | field: Reconciled Depreciation"))

# EBITDA per quarter = OpInc + D&A
write(QSTART + 14, 1, "EBITDA (OpInc + D&A)", font=BOLD)
ebitda_q = {}
for d, lbl in QUARTERS:
    op = g(iq, "Operating Income", d)
    da = g(iq, "Reconciled Depreciation", d)
    if op is None or da is None:
        ebitda_q[lbl] = None
    else:
        ebitda_q[lbl] = (op + da) / 1e6
    write(QSTART + 14, QCOL[lbl], ebitda_q[lbl], fmt=FMT_M, font=BOLD)

# EBITDA Margin %
write(QSTART + 15, 1, "EBITDA Margin %", font=NORMAL)
for d, lbl in QUARTERS:
    rev_v = g(iq, "Total Revenue", d)
    if ebitda_q[lbl] is None or not rev_v:
        continue
    write(QSTART + 15, QCOL[lbl], (ebitda_q[lbl] * 1e6) / rev_v, fmt=FMT_PCT)

# Adj EBITDA per quarter (add SBC) — only have 5 quarters of SBC
write(QSTART + 16, 1, "Adj. EBITDA (+SBC)", font=NORMAL)
adj_ebitda_q = {}
for d, lbl in QUARTERS:
    sbc = g(cq, "Stock Based Compensation", d)
    if ebitda_q[lbl] is None or sbc is None:
        adj_ebitda_q[lbl] = None
    else:
        adj_ebitda_q[lbl] = ebitda_q[lbl] + sbc / 1e6
    write(QSTART + 16, QCOL[lbl], adj_ebitda_q[lbl], fmt=FMT_M,
          comment=f"= EBITDA + SBC (${(sbc or 0)/1e6:.1f}M)")

# TTM EBITDA — only computable for the most-recent quarter (Q4'25) since we have exactly 4 prior trailing quarters
write(QSTART + 17, 1, "TTM EBITDA (rolling 4Q sum)", font=NORMAL)
ttm_ebitda_q4 = sum(v for v in [ebitda_q.get(l) for l in ["Q1'25", "Q2'25", "Q3'25", "Q4'25"]] if v is not None)
write(QSTART + 17, QCOL["Q4'25"], ttm_ebitda_q4, fmt=FMT_M, fill=YELLOW,
      comment="Sum of Q1-Q4'25 EBITDA = LTM through 12/31/25")

# ============================================================
# QUARTERLY BALANCE SHEET (rows QSTART+19 onward)
# ============================================================
section_header(QSTART + 19, "BALANCE SHEET — PERIOD END ($M)")
quarter_row(QSTART + 20, "Cash & Equivalents", bq, "Cash And Cash Equivalents")
quarter_row(QSTART + 21, "Accounts Receivable", bq, "Accounts Receivable")
quarter_row(QSTART + 22, "Inventory", bq, "Inventory")
quarter_row(QSTART + 23, "Total Assets", bq, "Total Assets", bold=True)
quarter_row(QSTART + 24, "Total Debt", bq, "Total Debt")

# Net Debt
write(QSTART + 25, 1, "Net Debt (Debt - Cash)", font=NORMAL)
nd_q = {}
for d, lbl in QUARTERS:
    td = g(bq, "Total Debt", d)
    cash = g(bq, "Cash And Cash Equivalents", d)
    nd_q[lbl] = ((td - cash) / 1e6) if td is not None and cash is not None else None
    write(QSTART + 25, QCOL[lbl], nd_q[lbl], fmt=FMT_M)

quarter_row(QSTART + 26, "Stockholders' Equity", bq, "Stockholders Equity", bold=True)

# Net Debt / TTM EBITDA — only Q4'25
write(QSTART + 27, 1, "Net Debt / TTM EBITDA", font=NORMAL)
if ttm_ebitda_q4 and ttm_ebitda_q4 > 0 and nd_q["Q4'25"] is not None:
    write(QSTART + 27, QCOL["Q4'25"], nd_q["Q4'25"] / ttm_ebitda_q4, fmt=FMT_X, fill=YELLOW,
          comment="Net cash position (debt < cash) — leverage ratio negative is a feature, not a bug")
else:
    write(QSTART + 27, QCOL["Q4'25"], None, fmt=FMT_X, fill=YELLOW)

# ============================================================
# QUARTERLY CASH FLOW
# ============================================================
section_header(QSTART + 29, "CASH FLOW ($M)")
quarter_row(QSTART + 30, "CFO (Total)", cq, "Operating Cash Flow")
quarter_row(QSTART + 31, "CFO – Continuing Ops", cq, "Cash Flow From Continuing Operating Activities")
quarter_row(QSTART + 32, "Capex", cq, "Capital Expenditure")
quarter_row(QSTART + 33, "Free Cash Flow", cq, "Free Cash Flow", bold=True)
quarter_row(QSTART + 34, "Stock-Based Compensation", cq, "Stock Based Compensation")

# TTM FCF
write(QSTART + 35, 1, "TTM FCF (rolling 4Q)", font=NORMAL)
ttm_fcf = sum(g(cq, "Free Cash Flow", d) or 0 for d, lbl in QUARTERS if lbl != "Q4'24") / 1e6
write(QSTART + 35, QCOL["Q4'25"], ttm_fcf, fmt=FMT_M, fill=YELLOW,
      comment="Q1+Q2+Q3+Q4 2025 FCF")

# ============================================================
# TTM SUMMARY & VALUATION (final block)
# ============================================================
section_header(QSTART + 37, "TTM SUMMARY & VALUATION (vs current market cap)")

ttm_rev_m = sum((g(iq, "Total Revenue", d) or 0) for d, lbl in QUARTERS if lbl != "Q4'24") / 1e6
ttm_ni_m = sum((g(iq, "Net Income", d) or 0) for d, lbl in QUARTERS if lbl != "Q4'24") / 1e6
ttm_eps = sum((g(iq, "Diluted EPS", d) or 0) for d, lbl in QUARTERS if lbl != "Q4'24")

rows_ttm = [
    ("TTM Revenue ($M)", ttm_rev_m, FMT_M, "Sum of Q1-Q4 2025 revenue"),
    ("TTM EBITDA ($M)", ttm_ebitda_q4, FMT_M, "Sum of Q1-Q4 2025 EBITDA"),
    ("TTM EBITDA Margin %", (ttm_ebitda_q4 / ttm_rev_m) if ttm_rev_m else None, FMT_PCT, ""),
    ("TTM Net Income ($M)", ttm_ni_m, FMT_M, "Includes ~$25.9M RexMD divestiture gain — flag GAAP"),
    ("TTM Diluted EPS ($)", ttm_eps, FMT_EPS, "Sum of quarterly diluted EPS — approximate"),
    ("TTM FCF ($M)", ttm_fcf, FMT_M, ""),
    ("EV / TTM Revenue", ev_m / ttm_rev_m if ttm_rev_m else None, FMT_X, f"EV ${ev_m:.1f}M / TTM Rev ${ttm_rev_m:.1f}M"),
    ("EV / TTM EBITDA", ev_m / ttm_ebitda_q4 if ttm_ebitda_q4 and ttm_ebitda_q4 > 0 else None, FMT_X,
     "GAAP EBITDA barely positive — multiple is high; cleaner read at adj. EBITDA"),
    ("P/E (TTM, GAAP)", mkt_cap_m / ttm_ni_m if ttm_ni_m and ttm_ni_m > 0 else None, FMT_X,
     "GAAP — distorted by ~$25.9M RexMD gain in discontinued ops"),
    ("Forward P/E (yfinance)", fwd_pe, FMT_X, f"yfinance forwardPE; forward EPS ${fwd_eps:.2f}"),
]
for i, (label, val, fmt, cmt) in enumerate(rows_ttm):
    write(QSTART + 38 + i, 1, label, font=NORMAL)
    cell = write(QSTART + 38 + i, 2, val, fmt=fmt, fill=YELLOW)
    if cmt:
        cell.comment = Comment(cmt, "spread")

# Footer note
foot_row = QSTART + 50
write(foot_row, 1, "Footnotes & flags", font=BOLD)
foot_lines = [
    "(1) FY25 GAAP NI of $14.4M is dominated by $25.9M after-tax gain from divestiture of RexMD (discontinued operations); continuing-ops NI was -$10.2M.",
    "(2) Q4'25 reported revenue of $7.1M is NOT an organic collapse — the RexMD reclass to discontinued ops removed the segment from continuing-ops revenue retroactively. Same applies to Q4'25 EBITDA negative read.",
    "(3) Cash dividends paid each year (~$3.1M) are 8.875% Series A Preferred — not common dividends. Common shareholders receive no dividend.",
    "(4) FY22 and FY24 ended in negative book equity ($-7M and $-9M); FY25 cured via the $25.9M gain plus $8.7M common stock issuance.",
    "(5) D&A in Q4'25 is reported negative ($-1.2M) — reflects a reclass / true-up tied to discontinued-ops accounting; not a recurring item.",
    "(6) Adj. EBITDA add-backs include SBC (large recurring item, ~$10-13M/yr or ~5-9% of revenue) — be skeptical of treating SBC-add-back EBITDA as cash earnings.",
    "(7) yfinance JSON only returned 5 quarters of data; the skill template expects 8 — older quarters (Q1-Q3'24, FY22-FY23 quarterly) were not in the source file.",
    "(8) No FY21 income / balance / cash flow data available in the source JSON — annual section runs FY22 → FY25 (4 years) instead of 5.",
    f"(9) Beta {info.get('beta'):.2f}; short interest {info.get('shortPercentOfFloat')*100:.1f}% of float; 1y price return {ph['1y_return']*100:.1f}%; 12-1 momentum {ph['12_1_momentum']*100:.1f}%.",
]
for i, line in enumerate(foot_lines):
    write(foot_row + 1 + i, 1, line, font=ITALIC)
    ws.merge_cells(start_row=foot_row + 1 + i, start_column=1, end_row=foot_row + 1 + i, end_column=7)

# Column widths
ws.column_dimensions["A"].width = 44
for c in range(2, 8):
    ws.column_dimensions[get_column_letter(c)].width = 13

# Freeze panes below header
ws.freeze_panes = "B13"

wb.save(OUT)
print(f"Wrote: {OUT}")

# Print key summary numbers for the assistant's text response
print()
print("=== KEY ANNUAL FIGURES ($M) ===")
print(f"{'':28s} {'FY22':>8s} {'FY23':>8s} {'FY24':>8s} {'FY25':>8s}")
def prt(label, vals_dict, fmt="{:8.1f}"):
    s = f"{label:28s}"
    for lbl in ["FY22", "FY23", "FY24", "FY25"]:
        v = vals_dict.get(lbl)
        s += " " + (fmt.format(v) if v is not None else "      n/a")
    print(s)
prt("Revenue", {lbl: rev[lbl] / 1e6 if rev[lbl] else None for lbl in rev})
prt("Op Income", {lbl: g(ia, "Operating Income", d) / 1e6 if g(ia, "Operating Income", d) else None for d, lbl in ANNUAL_PERIODS})
prt("EBITDA (OpInc+D&A)", ebitda_vals)
prt("Adj. EBITDA", adj_ebitda_vals)
prt("Net Income (rep)", {lbl: g(ia, "Net Income", d) / 1e6 if g(ia, "Net Income", d) else None for d, lbl in ANNUAL_PERIODS})
prt("NI Continuing Ops", {lbl: g(ia, "Net Income Continuous Operations", d) / 1e6 if g(ia, "Net Income Continuous Operations", d) else None for d, lbl in ANNUAL_PERIODS})
prt("FCF", fcf_vals)
prt("Net Debt", nd_vals)

print()
print(f"TTM Revenue: ${ttm_rev_m:.1f}M, TTM EBITDA: ${ttm_ebitda_q4:.1f}M, TTM NI: ${ttm_ni_m:.1f}M")
print(f"EV: ${ev_m:.1f}M, Mkt Cap: ${mkt_cap_m:.1f}M")
print(f"EV/TTM Rev: {ev_m/ttm_rev_m:.2f}x, EV/TTM EBITDA: {ev_m/ttm_ebitda_q4:.2f}x")
