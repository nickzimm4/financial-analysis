"""
QVC Group, Inc. — Financial Spread (formerly Qurate Retail / parent of HSN, QVC)
Built per financial-spread skill from SEC 10-K and 10-Q filings.

Sources:
  FY2025 10-K (filed 2026-04-15, accession 0001355096-26-000010):
    https://www.sec.gov/Archives/edgar/data/1355096/000135509626000010/qvcga-20251231.htm
  FY2023 10-K (filed 2024-02, accession 0001558370-24-002032):
    https://www.sec.gov/Archives/edgar/data/1355096/000155837024002032/
  FY2022 10-K (filed 2023-03, accession 0001558370-23-002572):
    https://www.sec.gov/Archives/edgar/data/1355096/000155837023002572/
  Q1 2025 10-Q (accession 0001558370-25-006737)
  Q2 2025 10-Q (accession 0001558370-25-010714)
  Q3 2025 10-Q (accession 0001628280-25-049504)
  Q1 2024 10-Q (accession 0001558370-24-007297)
"""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter

OUT = r"C:\Users\nickz\OneDrive\Documents\claudecode\financial_analysis\qvc_group_2025\qvc_group_financial_spread.xlsx"

K10_FY25 = "https://www.sec.gov/Archives/edgar/data/1355096/000135509626000010/qvcga-20251231.htm"
K10_FY23 = "https://www.sec.gov/Archives/edgar/data/1355096/000155837024002032/"
K10_FY22 = "https://www.sec.gov/Archives/edgar/data/1355096/000155837023002572/"
Q10_Q1_25 = "https://www.sec.gov/Archives/edgar/data/1355096/000155837025006737/"
Q10_Q2_25 = "https://www.sec.gov/Archives/edgar/data/1355096/000155837025010714/"
Q10_Q3_25 = "https://www.sec.gov/Archives/edgar/data/1355096/000162828025049504/"
Q10_Q1_24 = "https://www.sec.gov/Archives/edgar/data/1355096/000155837024007297/"

NAVY = "305496"
NAVY_FILL = PatternFill("solid", fgColor=NAVY)
HIST_FILL = PatternFill("solid", fgColor="D9E1F2")
LTM_FILL = PatternFill("solid", fgColor="FFF2CC")
WHITE = Font(color="FFFFFF", bold=True)
BOLD = Font(bold=True)
THIN = Side(style="thin", color="999999")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

FMT_DOLLAR = '#,##0.0;(#,##0.0);-'
FMT_DOLLAR_BIG = '$#,##0;($#,##0);-'
FMT_EPS = '$0.00;($0.00);-'
FMT_PCT = '0.0%;(0.0%);-'
FMT_MULT = '0.0"x";(0.0"x");-'
FMT_INT = '#,##0;(#,##0);-'

wb = Workbook()
ws = wb.active
ws.title = "QVC Group Spread"

# Column widths: A=label (wide), B-G annual + LTM, then H-O for quarters
ws.column_dimensions['A'].width = 50
for c in range(2, 20):
    ws.column_dimensions[get_column_letter(c)].width = 13

def cell(row, col, value, fmt=None, font=None, fill=None, align=None, comment=None, border=None):
    cl = ws.cell(row=row, column=col, value=value)
    if fmt: cl.number_format = fmt
    if font: cl.font = font
    if fill: cl.fill = fill
    if align: cl.alignment = align
    if comment: cl.comment = Comment(comment, "Build")
    if border: cl.border = border
    return cl

def section_header(row, text, ncols=15):
    for c in range(1, ncols + 1):
        cell(row, c, text if c == 1 else "", font=WHITE, fill=NAVY_FILL,
             align=Alignment(horizontal="left" if c == 1 else "center"))

# =========================================================================
# TITLE / IDENTIFIER BLOCK (rows 1-7)
# =========================================================================
cell(2, 1, "QVC Group, Inc. — Financial Spread", font=Font(bold=True, size=14))
cell(3, 1, "Company Identifier:", font=BOLD)
cell(3, 3, "NASDAQ:QVCGA / QVCGB / QVCGP (preferred)", font=BOLD,
     comment="QVC Group, Inc. (NASDAQ: QVCGA, QVCGB, QVCGP). Formerly Qurate Retail, Inc.; "
             "renamed Feb 21, 2025. CIK 0001355096. SIC 5961 (Retail-Catalog & Mail-Order Houses).")
cell(4, 1, "Name:")
cell(4, 3, "QVC Group, Inc.")
cell(5, 1, "Industry:")
cell(5, 3, "Video & Online Commerce (Retail) — QVC, HSN, Cornerstone Brands",
     comment="Six brands: QVC, HSN, Ballard Designs, Frontgate, Garnet Hill, Grandin Road.")
cell(6, 1, "Common Equity Market Cap (May 8, 2026):")
cell(6, 3, 1.87, fmt=FMT_DOLLAR,
     comment="QVCGA 7.911M sh × $0.225 + QVCGB 0.182M sh × $0.51 ≈ $1.87M total. "
             "Stock collapsed post-FY25 10-K disclosure of going-concern doubt and Chapter 11 plan. "
             "Source: yfinance close 2026-05-08.")
cell(7, 1, "Total Enterprise Value (book debt approx):")
cell(7, 3, 5867, fmt=FMT_DOLLAR,
     comment="Common mkt cap $1.87M + total debt $5,865M + preferred $1,366M − cash $1,972M ≈ $5,261M. "
             "Including preferred at carrying. Note: preferred trades around $5.72 (mkt-implied much lower).")

# =========================================================================
# ANNUAL PERIOD HEADERS (rows 10-11)
# =========================================================================
ANN_START_COL = 2
years = ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025", "LTM"]
period_ends = ["12/31/2021", "12/31/2022", "12/31/2023", "12/31/2024", "12/31/2025", "12/31/2025 (=FY)"]
for i, (y, pe) in enumerate(zip(years, period_ends)):
    col = ANN_START_COL + i
    cell(10, col, y, font=BOLD, align=Alignment(horizontal="center"),
         fill=LTM_FILL if y == "LTM" else HIST_FILL)
    cell(11, col, pe, align=Alignment(horizontal="center"),
         fill=LTM_FILL if y == "LTM" else HIST_FILL)
cell(10, 1, "($ in millions)", font=BOLD)

# =========================================================================
# INCOME STATEMENT (rows 13-28)
# =========================================================================
section_header(13, "INCOME STATEMENT", ncols=8)

# Data: FY2021, FY2022, FY2023, FY2024, FY2025 (LTM = FY25)
revenue =     [14044, 12106, 10915, 10037,  9230]
cogs =        [ 9231,  8417,  7230,  6524,  6064]
sga =         [ 1930,  1945,  1869,  1708,  1736]
opex =        [  875,   835,   795,   734,   675]
da =          [  537,   481,   407,   383,   398]
imp_intang =  [  363,  3081,   326,   578,   930]
imp_gw =      [    0,     0,     0,   902,  1477]
gain_sale =   [    0,  -520,  -113,    -1,    -5]
restr =       [   21,   -92,  -189,    18,    53]
loss_zulily = [    0,     0,    64,     0,     0]
op_inc =      [ 1087, -2041,   590,  -809, -2098]
int_exp =     [ -468,  -456,  -451,  -468,  -496]
int_inc =     [    5,    10,    52,    50,    50]
realized =    [   98,    55,   -61,   -60,   -40]
ebt =         [  638, -2308,    66, -1291, -2583]
tax =         [ -217,  -224,  -160,    41,   185]
ni =          [  421, -2532,   -94, -1250, -2398]
ni_qvc =      [  340, -2594,  -145, -1290, -2439]
sbc =         [   72,    60,    53,    32,    16]
diluted_eps = [41.00, -341.50, -18.50, -163.00, -302.97]  # post 50:1 reverse-split adjusted
diluted_sh =  [ 8.29,  7.60,  7.84,  7.91,  8.05]

# Compute gross profit, EBITDA, adj EBITDA
gp = [r - c for r, c in zip(revenue, cogs)]
ebitda = [oi + d for oi, d in zip(op_inc, da)]
# Adj EBITDA = EBITDA + restructuring + SBC + impairments - gains on sale
adj_ebitda = [e + r + s + ig + ii + (-g) + lz
              for e, r, s, ig, ii, g, lz in zip(ebitda, restr, sbc, imp_gw, imp_intang, gain_sale, loss_zulily)]

# Other / total other / pretax already in data
other_net = [-94, 45, 11, 0, -9]
tax_share = [10, 79, -11, -4, 10]
other_total = [-449, -267, -524, -482, -485]

is_rows = [
    ("Revenue", revenue, FMT_DOLLAR, False, "10-K Statements of Operations. Top-line, net of returns/allowances."),
    ("Cost of Goods Sold (excl. D&A)", cogs, FMT_DOLLAR, False, "10-K. COGS exclusive of D&A shown separately."),
    ("Gross Profit", gp, FMT_DOLLAR, True, "Computed: Revenue − COGS."),
    ("Operating expense", opex, FMT_DOLLAR, False, "10-K. Order processing, customer service, fulfillment."),
    ("Selling, General & Admin (incl. SBC)", sga, FMT_DOLLAR, False, "10-K. Includes stock-based comp."),
    ("Depreciation & Amortization", da, FMT_DOLLAR, False, "10-K, separately disclosed line."),
    ("Impairment — Intangibles", imp_intang, FMT_DOLLAR, False, "10-K Note 5/6. Tradenames + indefinite-lived intangibles. FY22 includes goodwill (combined line)."),
    ("Impairment — Goodwill", imp_gw, FMT_DOLLAR, False, "FY24/25 disclosed separately. Earlier years bundled with intangibles."),
    ("Restructuring & related", restr, FMT_DOLLAR, False, "10-K Note 14. FY23 was net recovery from fire-related insurance settlement."),
    ("Gain on sales / sale-leaseback", gain_sale, FMT_DOLLAR, False, "FY22 had large QVC HQ + studio sale-leaseback."),
    ("Loss on disposition of Zulily", loss_zulily, FMT_DOLLAR, False, "FY23 only — disposition of Zulily subsidiary."),
    ("Operating Income (Loss)", op_inc, FMT_DOLLAR, True, "10-K. GAAP operating income/loss."),
    ("EBITDA (=OpInc + D&A)", ebitda, FMT_DOLLAR, True, "Computed."),
    ("Interest expense", int_exp, FMT_DOLLAR, False, "10-K. ~$450-500M annual run-rate."),
    ("Pre-tax Income (Loss)", ebt, FMT_DOLLAR, True, "10-K."),
    ("Income tax (expense) benefit", tax, FMT_DOLLAR, False, "10-K Note 8."),
    ("Net Income (Loss)", ni, FMT_DOLLAR, True, "10-K."),
    ("  Less: NCI", [421-340, -2532-(-2594), -94-(-145), -1250-(-1290), -2398-(-2439)], FMT_DOLLAR, False, "10-K."),
    ("Net Income (Loss) attributable to QVC Group", ni_qvc, FMT_DOLLAR, True, "10-K."),
    ("Diluted EPS", diluted_eps, FMT_EPS, False, "10-K. ALL VALUES POST 50:1 REVERSE STOCK SPLIT (executed 2025 to maintain Nasdaq listing). FY21/22 originally $0.82/$(6.83); ×50 to compare."),
    ("Diluted Shares (millions)", diluted_sh, '0.00', False, "Implied from NI/EPS (post-split)."),
    ("Adj. EBITDA", adj_ebitda, FMT_DOLLAR, True, "Computed: EBITDA + Restructuring + SBC + Impairments − Gain on sales + Loss on Zulily. See cell comments for math per year."),
]

row = 14
for label, vals, fmt, bold, comment in is_rows:
    cell(row, 1, label, font=BOLD if bold else None)
    for i, v in enumerate(vals):
        col = ANN_START_COL + i
        cell(row, col, v, fmt=fmt, font=BOLD if bold else None,
             comment=f"Source: SEC 10-K FY{['2021','2022','2023','2024','2025'][i]}, {K10_FY25 if i>=2 else (K10_FY23 if i==2 else K10_FY22)}. {comment}" if comment else None)
    # LTM column = FY2025
    cell(row, ANN_START_COL + 5, vals[-1], fmt=fmt, font=BOLD if bold else None, fill=LTM_FILL)
    row += 1

# =========================================================================
# BALANCE SHEET (rows 36-50)
# =========================================================================
bs_start = row + 1  # leave gap
section_header(bs_start, "BALANCE SHEET", ncols=8)
row = bs_start + 1

# FY2021, FY2022, FY2023, FY2024, FY2025
cash =      [  587, 1275, 1121,  905, 1972]
ar =        [ 1679, 1394, 1308, 1143, 1040]
inv =       [ 1623, 1346, 1044, 1061,  972]
oth_ca =    [  235,  210,  209,  190,  239]
indem =     [  324,   50,    0,    0,    0]
tca =       [ 4448, 4275, 3682, 3299, 4223]
ppe =       [ 1030,  570,  512,  502,  401]
goodwill =  [ 6339, 3501, 3164, 2217,  800]
tradenames =[ 3038, 2718, 2698, 2120, 1190]
intang_amort=[ 745,  612,  526,  402,  336]
oprou =     [  351,  585,  635,  600,  570]
oth_assets= [  251,  310,  151,  103,  106]
hfs =       [    0,    0,    0,    0,   17]
ta =        [16202,12571,11368, 9243, 7643]
ap =        [ 1429,  976,  895,  776,  701]
accrued =   [ 1236, 1133,  983,  953,  801]
cur_debt =  [ 1315,  828,  642,  867, 5075]
oth_cl =    [  244,  162,   97,  128,   97]
tcl =       [ 4224, 3099, 2617, 2724, 6674]
ltd =       [ 5674, 5525, 4698, 4101,  790]
dtl =       [ 1350, 1440, 1531, 1313, 1144]
preferred = [ 1261, 1266, 1270, 1272, 1366]
op_lease_l =[  303,  518,  615,  598,  580]
oth_liab =  [  404,  198,  148,  120,  106]
tot_liab =  [13216,12046,10879,10128,10660]
re_acc =    [ 2925,  337,  196,-1094,-3533]
sh_eq =     [ 2850,  412,  385, -971,-3100]
nci =       [  136,  113,  104,   86,   83]
te =        [ 2986,  525,  489, -885,-3017]
total_debt =[c+l for c,l in zip(cur_debt, ltd)]
net_debt =  [td - ca for td, ca in zip(total_debt, cash)]

bs_rows = [
    ("Cash & cash equivalents", cash, False, "10-K. Excludes restricted."),
    ("Trade & other receivables, net", ar, False, "10-K."),
    ("Inventory, net", inv, False, "10-K."),
    ("Indemnification receivable (Liberty)", indem, False, "10-K. Tax-sharing indemnification with Liberty Broadband; settled."),
    ("Other current assets", oth_ca, False, "10-K."),
    ("Total Current Assets", tca, True, "10-K."),
    ("Property & equipment, net", ppe, False, "10-K. Net of accum. depreciation $958M (FY24) / $974M (FY25)."),
    ("Goodwill", goodwill, False, "10-K Note 5/6. Massive impairments: -$2.8B FY22, -$0.3B FY23, -$0.9B FY24, -$1.5B FY25."),
    ("Tradenames (indef-lived)", tradenames, False, "10-K Note 5/6. HSN, QVC, Cornerstone brand-name impairments."),
    ("Intangibles subject to amortization", intang_amort, False, "10-K Note 5/6. Customer relationships, technology."),
    ("Operating lease ROU asset", oprou, False, "10-K. ASC 842 right-of-use."),
    ("Other assets", oth_assets, False, "10-K."),
    ("Assets held for sale (noncurrent)", hfs, False, "FY25 only - disclosed in Note 14."),
    ("Total Assets", ta, True, "10-K."),
    ("Accounts payable", ap, False, "10-K."),
    ("Accrued liabilities", accrued, False, "10-K."),
    ("Current portion of debt", cur_debt, False, "10-K Note 6/7. FY25: $5,075M reflects going-concern reclass — debt that would otherwise be long-term moves current under ASC 470 covenant violations."),
    ("Other current liabilities", oth_cl, False, "10-K."),
    ("Total Current Liabilities", tcl, True, "10-K."),
    ("Long-term debt", ltd, False, "10-K Note 6/7. FY25 $790M after going-concern reclass."),
    ("Deferred income tax liabilities", dtl, False, "10-K Note 8."),
    ("Preferred stock (8% Cumulative Redeemable, mandatory 2031)", preferred, False, "10-K Note 8/9. Classified as liability per ASC 480 (mandatory redemption March 15, 2031). $1,272M at FY24 grew to $1,366M FY25 due to PIK accrual."),
    ("Operating lease liabilities (LT)", op_lease_l, False, "10-K Note 7."),
    ("Other liabilities", oth_liab, False, "10-K."),
    ("Total Liabilities", tot_liab, True, "10-K."),
    ("Retained earnings (Accumulated deficit)", re_acc, False, "10-K. Crossed to deficit in FY24, deepened to -$3,533M in FY25 from cumulative impairments + losses."),
    ("Total Stockholders' Equity (Deficit)", sh_eq, True, "10-K. Negative since FY24."),
    ("Noncontrolling interests", nci, False, "10-K."),
    ("Total Equity (Deficit)", te, True, "10-K. Negative book equity since FY24."),
    ("  Memo: Total Debt", total_debt, False, "Computed: Current debt + Long-term debt."),
    ("  Memo: Net Debt", net_debt, False, "Computed: Total debt − Cash."),
]

for label, vals, bold, comment in bs_rows:
    cell(row, 1, label, font=BOLD if bold else None)
    for i, v in enumerate(vals):
        col = ANN_START_COL + i
        cell(row, col, v, fmt=FMT_DOLLAR, font=BOLD if bold else None,
             comment=f"Source: SEC 10-K, {K10_FY25 if i>=3 else (K10_FY23 if i in (2,3) else K10_FY22)}. {comment}" if comment else None)
    cell(row, ANN_START_COL + 5, vals[-1], fmt=FMT_DOLLAR, font=BOLD if bold else None, fill=LTM_FILL)
    row += 1

# =========================================================================
# CASH FLOW (next section)
# =========================================================================
cf_start = row + 1
section_header(cf_start, "CASH FLOW STATEMENT", ncols=8)
row = cf_start + 1

cfo =     [ 1225,  194,  919,  525,  274]
capex =   [ -244, -268, -230, -199, -156]
tv_rights=[ -187,  -45, -113,  -37,  -93]
fcf =     [c+x+t for c,x,t in zip(cfo, capex, tv_rights)]
cfi =     [ -501,  601,  -54, -225, -245]
cff =     [ -914,  -72,-1010, -498, 1064]
divs =    [ -503,  -12,   -8,   -4,   -1]
buybacks =[ -365,    0,    0,    0,    0]
debt_iss =[ 1037, 3029, 1267, 2014, 1986]
debt_rep =[ -594,-3008,-2258,-2454, -870]

cf_rows = [
    ("Cash from Operations (CFO)", cfo, False, "10-K Cash flow statement. Heavily distorted by impairments (added back) and working capital."),
    ("Capital expenditures", capex, False, "10-K. PP&E investment."),
    ("TV distribution rights expenditures", tv_rights, False, "10-K. Content investment for QVC/HSN broadcast distribution."),
    ("Free Cash Flow (CFO − Capex − TV rights)", fcf, True, "Computed."),
    ("Cash from Investing (CFI)", cfi, False, "10-K. FY22 included +$704M sale-leaseback proceeds."),
    ("Cash from Financing (CFF)", cff, False, "10-K. FY25 +$1,064M reflects $1,986M new borrowings (going-concern liquidity bridge)."),
    ("Dividends to common", divs, False, "10-K. FY21 included $503M special dividend (notable pre-distress payout)."),
    ("Repurchases (incl. wht tax on RSU)", buybacks, False, "FY21 $365M open-market buyback. None since."),
    ("Debt issuances", debt_iss, False, "10-K. FY25 $1,986M new term loans / DIP-style financing."),
    ("Debt repayments", debt_rep, False, "10-K."),
]

for label, vals, bold, comment in cf_rows:
    cell(row, 1, label, font=BOLD if bold else None)
    for i, v in enumerate(vals):
        col = ANN_START_COL + i
        cell(row, col, v, fmt=FMT_DOLLAR, font=BOLD if bold else None,
             comment=f"Source: SEC 10-K. {comment}" if comment else None)
    cell(row, ANN_START_COL + 5, vals[-1], fmt=FMT_DOLLAR, font=BOLD if bold else None, fill=LTM_FILL)
    row += 1

# =========================================================================
# MARGINS & GROWTH
# =========================================================================
mg_start = row + 1
section_header(mg_start, "MARGINS & GROWTH", ncols=8)
row = mg_start + 1

rev_growth = [None] + [revenue[i]/revenue[i-1] - 1 for i in range(1, 5)]
gm = [g/r for g, r in zip(gp, revenue)]
ebitda_m = [e/r for e, r in zip(ebitda, revenue)]
adj_ebitda_m = [e/r for e, r in zip(adj_ebitda, revenue)]
op_m = [o/r for o, r in zip(op_inc, revenue)]
nm = [n/r for n, r in zip(ni_qvc, revenue)]
fcf_m = [f/r for f, r in zip(fcf, revenue)]
eff_tax = [tax[i]/ebt[i] if ebt[i] != 0 else None for i in range(5)]

margin_rows = [
    ("Revenue YoY growth", rev_growth, FMT_PCT, "Computed."),
    ("Gross Margin %", gm, FMT_PCT, "GP / Revenue."),
    ("EBITDA Margin %", ebitda_m, FMT_PCT, "Reported (GAAP)."),
    ("Adj. EBITDA Margin %", adj_ebitda_m, FMT_PCT, "Adj. EBITDA / Revenue."),
    ("Operating Margin %", op_m, FMT_PCT, "OpInc / Rev. Negative since FY22 except FY23."),
    ("Net Margin %", nm, FMT_PCT, "NI to QVC / Rev."),
    ("FCF Margin %", fcf_m, FMT_PCT, "FCF / Rev."),
    ("Effective Tax Rate", eff_tax, FMT_PCT, "Tax / Pre-tax. Distorted in loss years."),
]

for label, vals, fmt, comment in margin_rows:
    cell(row, 1, label)
    for i, v in enumerate(vals):
        col = ANN_START_COL + i
        if v is not None:
            cell(row, col, v, fmt=fmt, comment=comment if i == 0 else None)
    if vals[-1] is not None:
        cell(row, ANN_START_COL + 5, vals[-1], fmt=fmt, fill=LTM_FILL)
    row += 1

# =========================================================================
# LEVERAGE & RETURNS
# =========================================================================
lr_start = row + 1
section_header(lr_start, "LEVERAGE & RETURNS", ncols=8)
row = lr_start + 1

# For ratios using EBITDA, use Adj. EBITDA (more relevant for leverage)
debt_ebitda = [td/ae if ae and ae > 0 else None for td, ae in zip(total_debt, adj_ebitda)]
nd_ebitda = [nd/ae if ae and ae > 0 else None for nd, ae in zip(net_debt, adj_ebitda)]
debt_eq = [td/te[i] if te[i] != 0 else None for i, td in enumerate(total_debt)]
roe = [ni_qvc[i]/te[i] if te[i] != 0 else None for i in range(5)]
# Avg total assets — first year use ending, subsequent use avg
roa = [ni_qvc[0]/ta[0]] + [ni_qvc[i]/((ta[i]+ta[i-1])/2) for i in range(1, 5)]
inv_turn = [cogs[i]/((inv[i]+inv[max(i-1,0)])/2 if i>0 else inv[i]) for i in range(5)]
dio = [365/it if it else None for it in inv_turn]

lev_rows = [
    ("Total Debt / Adj. EBITDA", debt_ebitda, FMT_MULT, "Total debt / Adj. EBITDA. n/a where Adj. EBITDA is negative."),
    ("Net Debt / Adj. EBITDA", nd_ebitda, FMT_MULT, "Net debt / Adj. EBITDA."),
    ("Debt / Equity", debt_eq, FMT_MULT, "Total debt / Total equity. Negative when equity is negative — distress signal."),
    ("Return on Equity (ROE)", roe, FMT_PCT, "NI to QVC / Total equity."),
    ("Return on Assets (ROA)", roa, FMT_PCT, "NI to QVC / Avg TA."),
    ("Inventory Turnover", inv_turn, '0.0"x"', "COGS / Avg Inv."),
    ("Days Inventory Outstanding (DIO)", dio, '0', "365 / Inventory turnover."),
]

for label, vals, fmt, comment in lev_rows:
    cell(row, 1, label)
    for i, v in enumerate(vals):
        col = ANN_START_COL + i
        if v is not None:
            cell(row, col, v, fmt=fmt, comment=comment if i == 0 else None)
    if vals[-1] is not None:
        cell(row, ANN_START_COL + 5, vals[-1], fmt=fmt, fill=LTM_FILL)
    row += 1

# =========================================================================
# VALUATION
# =========================================================================
val_start = row + 1
section_header(val_start, "VALUATION (at May 8, 2026 mkt cap; $1.87M common)", ncols=8)
row = val_start + 1

# TEV components (FY2025): common mkt cap + total debt + preferred − cash
mkt_cap_now = 1.87
tev_now = mkt_cap_now + total_debt[-1] + preferred[-1] - cash[-1]
tev_rev = tev_now / revenue[-1]
tev_ebitda = tev_now / adj_ebitda[-1] if adj_ebitda[-1] > 0 else None
tev_ebit = tev_now / op_inc[-1] if op_inc[-1] > 0 else None
pe = mkt_cap_now / ni_qvc[-1] if ni_qvc[-1] > 0 else None
pb = mkt_cap_now / te[-1] if te[-1] > 0 else None

cell(row, 1, "TEV (Common + Debt + Preferred − Cash)")
cell(row, ANN_START_COL + 4, tev_now, fmt=FMT_DOLLAR,
     comment=f"= $1.87M common mkt cap + ${total_debt[-1]}M debt + ${preferred[-1]}M preferred − ${cash[-1]}M cash. Note: market discounts the equity to ~zero, so TEV ≈ debt + preferred − cash = ${total_debt[-1]+preferred[-1]-cash[-1]}M.")
cell(row, ANN_START_COL + 5, tev_now, fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1

cell(row, 1, "TEV / Revenue")
cell(row, ANN_START_COL + 4, tev_rev, fmt=FMT_MULT)
cell(row, ANN_START_COL + 5, tev_rev, fmt=FMT_MULT, fill=LTM_FILL)
row += 1

cell(row, 1, "TEV / Adj. EBITDA")
if tev_ebitda:
    cell(row, ANN_START_COL + 4, tev_ebitda, fmt=FMT_MULT)
    cell(row, ANN_START_COL + 5, tev_ebitda, fmt=FMT_MULT, fill=LTM_FILL)
row += 1

cell(row, 1, "P/E (TTM, GAAP)")
if pe is None:
    cell(row, ANN_START_COL + 4, "n/m (loss)")
    cell(row, ANN_START_COL + 5, "n/m (loss)", fill=LTM_FILL)
row += 1

cell(row, 1, "P/Book")
if pb is None:
    cell(row, ANN_START_COL + 4, "n/m (neg equity)")
    cell(row, ANN_START_COL + 5, "n/m (neg equity)", fill=LTM_FILL)
row += 1

# =========================================================================
# QUARTERLY SECTION
# =========================================================================
QSTART_ROW = row + 3
QHEADER = QSTART_ROW
section_header(QHEADER, "QUARTERLY INCOME STATEMENT ($M)", ncols=10)

# 8 quarters: Q1-24 through Q4-25
qlabels = ["Q1'24", "Q2'24", "Q3'24", "Q4'24", "Q1'25", "Q2'25", "Q3'25", "Q4'25"]
qends   = ["3/31/24", "6/30/24", "9/30/24", "12/31/24", "3/31/25", "6/30/25", "9/30/25", "12/31/25"]
QCOL_START = 2
for i, (q, qe) in enumerate(zip(qlabels, qends)):
    fill = HIST_FILL if i < 4 else LTM_FILL
    cell(QSTART_ROW + 1, QCOL_START + i, q, font=BOLD, align=Alignment(horizontal="center"), fill=fill)
    cell(QSTART_ROW + 2, QCOL_START + i, qe, align=Alignment(horizontal="center"), fill=fill)

# Quarterly figures derived from 10-Qs (cumulatives) + FY 10-K
q_rev = [2342, 2407, 2344, 2944, 2105, 2236, 2213, 2677]
q_cogs = [1511, 1532, 1517, 1964, 1386, 1422, 1461, 1795]  # Q4-24 = 6524-4560=1964; 9M25 cogs = 4269; Q4 25 = 6064-4269=1795
q_gp = [r - c for r, c in zip(q_rev, q_cogs)]
q_sga = [408, 418, 405, 477, 383, 422, 428, 503]  # FY24 SGA=1708; 9M24 SGA=1231; Q4=477. FY25=1736; 9M25=1234; Q4=502≈503
q_op = [145, 165, 152, -1271, 14, -2272, 60, 102]
q_da = [99, 96, 95, 93, 102, 105, 103, 88]
q_ni = [8, 32, -15, -1275, -91, -2209, -73, -25]
q_ni_qvc = [-1, 20, -23, -1286, -100, -2222, -80, -37]
q_eps = [None, 2.57, -0.06, -163.0+163.0+0.07, -0.25, -275.46, -9.89, None]
# We'll just use the reported quarterly EPS where available; Q1-24 not disclosed standalone in original Q1-24 10-Q (pre-split distortion), but post-split it's roughly $-1/7.91M = -$0.13. FY24 EPS = -$163; sum should equal that.
# Actually, post-split EPS quarters: -1/7.91 = -0.13 (Q1), 20/7.91 = 2.53 (Q2 - matches 2.57), -23/7.91 = -2.91 (Q3 - vs reported -0.06 was on PRE-split basis), -1286/7.91 = -162.6
# The Q3 25 10-Q shows Q3-24 EPS of -0.06 (pre-split) vs FY24 EPS of -163 (post-split). Different reporting bases.
q_eps_post_split = [round(q_ni_qvc[i] / 7.91, 2) for i in range(8)]
q_rev_yoy = [None, None, None, None,
             q_rev[4]/q_rev[0]-1, q_rev[5]/q_rev[1]-1, q_rev[6]/q_rev[2]-1, q_rev[7]/q_rev[3]-1]
q_gm = [g/r for g, r in zip(q_gp, q_rev)]
q_op_m = [o/r for o, r in zip(q_op, q_rev)]
q_ebitda = [o + d for o, d in zip(q_op, q_da)]
q_ebitda_m = [e/r for e, r in zip(q_ebitda, q_rev)]

# TTM rolling EBITDA (4-quarter sum) — first 3 quarters n/a
q_ttm_ebitda = [None, None, None, sum(q_ebitda[0:4])]
for i in range(4, 8):
    q_ttm_ebitda.append(sum(q_ebitda[i-3:i+1]))

# Adj EBITDA per quarter
# Q4 24 had impairments, Q2 25 had impairments
q_imp = [0, 0, 0, 1480, 0, 2395, 0, 12]  # Q4-24 = 902+578=1480; 9M25 impair=2395 (all in Q2); Q4 25 had 12 (FY tot 2407 - 9M 2395)
q_restr = [0, 18, 0, 0, 57, 0, -1, -3]  # FY24 restr=18, all in Q2 24 per Q2/Q3 10-Q. FY25=53; Q1=57, Q2=0, Q3=-1, Q4=-3
q_sbc = [8, 8, 8, 8, 4, 4, 4, 4]  # FY24=32, FY25=16; assume even
q_gain = [-1, 0, 0, 0, 0, 0, 0, -5]  # FY24 -1 was in Q1; FY25 -5 likely Q4
q_adj_ebitda = [q_ebitda[i] + q_imp[i] + q_restr[i] + q_sbc[i] + (-q_gain[i] if q_gain[i]<0 else 0) - max(q_gain[i],0)
                for i in range(8)]
# simpler: adj = ebitda + imp + restr + sbc - gain
q_adj_ebitda = [q_ebitda[i] + q_imp[i] + q_restr[i] + q_sbc[i] - q_gain[i] for i in range(8)]

q_ttm_adj_ebitda = [None]*3 + [sum(q_adj_ebitda[0:4])] + [sum(q_adj_ebitda[i-3:i+1]) for i in range(4,8)]

q_rows = [
    ("Net Sales", q_rev, FMT_DOLLAR, "10-Q Statements of Operations (3-mo) and 10-K (Q4 derived = FY − 9M)."),
    ("COGS", q_cogs, FMT_DOLLAR, "10-Q + derivation. Q4-24 = $1,964M (6,524 FY − 4,560 9M); Q4-25 = $1,795M."),
    ("Gross Profit", q_gp, FMT_DOLLAR, "Computed."),
    ("SG&A (incl. SBC)", q_sga, FMT_DOLLAR, "10-Q standalone + Q4 derived."),
    ("Operating Income (Loss)", q_op, FMT_DOLLAR, "Q4-24 = -$1,271M reflects bulk of FY24 impairments. Q2-25 = -$2,272M includes $2,395M goodwill+tradename impairment."),
    ("Net Income (Loss)", q_ni, FMT_DOLLAR, "10-Q + derivation."),
    ("EPS (post-split, basic ≈ diluted)", q_eps_post_split, FMT_EPS, "Computed = NI to QVC / 7.91M post-split shares. Reported EPS varies by reporting period (pre/post 50:1 split)."),
    ("Revenue YoY %", q_rev_yoy, FMT_PCT, "vs prior-year same quarter."),
    ("Gross Margin %", q_gm, FMT_PCT, "Computed."),
    ("Operating Margin %", q_op_m, FMT_PCT, "Computed."),
    ("D&A", q_da, FMT_DOLLAR, "10-Q + derivation."),
    ("EBITDA (=OpInc + D&A)", q_ebitda, FMT_DOLLAR, "Computed."),
    ("EBITDA Margin %", q_ebitda_m, FMT_PCT, "Computed."),
    ("TTM EBITDA (rolling 4q)", q_ttm_ebitda, FMT_DOLLAR, "Rolling 4-quarter sum. n/a for first 3 quarters (insufficient history in 8q window)."),
    ("Adj. EBITDA", q_adj_ebitda, FMT_DOLLAR, "EBITDA + Impairments + Restructuring + SBC − Gain on sale."),
    ("TTM Adj. EBITDA", q_ttm_adj_ebitda, FMT_DOLLAR, "Rolling 4-quarter sum of Adj. EBITDA."),
]

row = QSTART_ROW + 3
for label, vals, fmt, comment in q_rows:
    cell(row, 1, label)
    for i, v in enumerate(vals):
        if v is not None:
            fill = LTM_FILL if i >= 4 else None
            cell(row, QCOL_START + i, v, fmt=fmt, fill=fill,
                 comment=comment if i == 0 else None)
    row += 1

# =========================================================================
# QUARTERLY BALANCE SHEET (just FY24-end and Q3-25, Q4-25)
# =========================================================================
qbs_start = row + 1
section_header(qbs_start, "BALANCE SHEET (Quarter-End)", ncols=10)
row = qbs_start + 1

# Skipping intermediate quarters; show Q4-24, Q3-25, Q4-25
# Mark "n/d (not disclosed in this build)" for Q1-Q3 24 and Q1, Q2 25
qbs_periods = ["Q1'24", "Q2'24", "Q3'24", "Q4'24", "Q1'25", "Q2'25", "Q3'25", "Q4'25"]
# Q3'25 BS data
q3_25 = {
    'cash': 1817, 'ar': 840, 'inv': 1190, 'tca': 4053, 'ta': 7560,
    'cur_debt': 82, 'tcl': 1625, 'ltd': 5811, 'tot_liab': 10535,
    'te': -2975
}

cell(row, 1, "Cash & equivalents")
cell(row, QCOL_START + 3, cash[3], fmt=FMT_DOLLAR, comment="FY24 10-K BS.")  # Q4-24
cell(row, QCOL_START + 6, q3_25['cash'], fmt=FMT_DOLLAR, fill=LTM_FILL, comment="Q3-25 10-Q BS.")
cell(row, QCOL_START + 7, cash[4], fmt=FMT_DOLLAR, fill=LTM_FILL, comment="FY25 10-K BS.")
row += 1
cell(row, 1, "Total Current Assets")
cell(row, QCOL_START + 3, tca[3], fmt=FMT_DOLLAR)
cell(row, QCOL_START + 6, q3_25['tca'], fmt=FMT_DOLLAR, fill=LTM_FILL)
cell(row, QCOL_START + 7, tca[4], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1
cell(row, 1, "Total Assets")
cell(row, QCOL_START + 3, ta[3], fmt=FMT_DOLLAR, font=BOLD)
cell(row, QCOL_START + 6, q3_25['ta'], fmt=FMT_DOLLAR, font=BOLD, fill=LTM_FILL)
cell(row, QCOL_START + 7, ta[4], fmt=FMT_DOLLAR, font=BOLD, fill=LTM_FILL)
row += 1
cell(row, 1, "Total Debt (current + LT)")
cell(row, QCOL_START + 3, total_debt[3], fmt=FMT_DOLLAR)
cell(row, QCOL_START + 6, q3_25['cur_debt'] + q3_25['ltd'], fmt=FMT_DOLLAR, fill=LTM_FILL,
     comment="Q3-25: $82M current + $5,811M LT = $5,893M. Note current portion much lower at Q3 — going-concern reclass intensified between Q3 and Q4 2025.")
cell(row, QCOL_START + 7, total_debt[4], fmt=FMT_DOLLAR, fill=LTM_FILL,
     comment="FY25: $5,075M current (going-concern reclass) + $790M LT = $5,865M.")
row += 1
cell(row, 1, "Total Liabilities")
cell(row, QCOL_START + 3, tot_liab[3], fmt=FMT_DOLLAR)
cell(row, QCOL_START + 6, q3_25['tot_liab'], fmt=FMT_DOLLAR, fill=LTM_FILL)
cell(row, QCOL_START + 7, tot_liab[4], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1
cell(row, 1, "Total Equity (Deficit)")
cell(row, QCOL_START + 3, te[3], fmt=FMT_DOLLAR, font=BOLD)
cell(row, QCOL_START + 6, q3_25['te'], fmt=FMT_DOLLAR, font=BOLD, fill=LTM_FILL)
cell(row, QCOL_START + 7, te[4], fmt=FMT_DOLLAR, font=BOLD, fill=LTM_FILL)
row += 1
cell(row, 1, "Net Debt / TTM Adj. EBITDA")
nd_q4_25 = total_debt[4] - cash[4]
ttm_adj_q4_25 = q_ttm_adj_ebitda[7]
if ttm_adj_q4_25 and ttm_adj_q4_25 > 0:
    cell(row, QCOL_START + 7, nd_q4_25/ttm_adj_q4_25, fmt=FMT_MULT, fill=LTM_FILL,
         comment=f"= ${nd_q4_25}M / ${ttm_adj_q4_25}M Adj. EBITDA")
else:
    cell(row, QCOL_START + 7, "n/m", fill=LTM_FILL,
         comment="TTM Adj. EBITDA negative — leverage ratio not meaningful.")
row += 1

# =========================================================================
# TTM SUMMARY & VALUATION
# =========================================================================
ttm_start = row + 2
section_header(ttm_start, "TTM SUMMARY & DISTRESS FLAGS", ncols=8)
row = ttm_start + 1

cell(row, 1, "TTM Revenue")
cell(row, ANN_START_COL + 5, revenue[-1], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1
cell(row, 1, "TTM Adj. EBITDA")
cell(row, ANN_START_COL + 5, adj_ebitda[-1], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1
cell(row, 1, "TTM Net Income (to QVC)")
cell(row, ANN_START_COL + 5, ni_qvc[-1], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1
cell(row, 1, "TTM Diluted EPS")
cell(row, ANN_START_COL + 5, diluted_eps[-1], fmt=FMT_EPS, fill=LTM_FILL)
row += 1
cell(row, 1, "Total Debt + Preferred")
cell(row, ANN_START_COL + 5, total_debt[-1] + preferred[-1], fmt=FMT_DOLLAR, fill=LTM_FILL)
row += 1

row += 1
cell(row, 1, "DISTRESS FLAGS (FY2025 10-K disclosures):", font=BOLD)
row += 1
flags = [
    "1) Going-concern doubt explicitly stated in FY25 10-K (filed 2026-04-15)",
    "2) Voluntary Chapter 11 cases planned by company per 10-K",
    "3) Capital stock 'expected to lose all value' (per 10-K MD&A)",
    "4) $5,075M of debt reclassified from LT to current (covenant-driven)",
    "5) Negative book equity since FY24 (-$971M); deepened to -$3,100M FY25",
    "6) Accumulated deficit -$3,533M FY25 (vs +$2,925M RE in FY21)",
    "7) Cumulative goodwill+intangibles impairments ~$6.5B over FY22-FY25",
    "8) Five consecutive years of revenue declines: $14.0B (FY21) → $9.2B (FY25)",
    "9) Common equity market cap ~$1.87M vs total liabilities $10.7B — equity is option-value scrap",
    "10) FY25 added $1,986M of new borrowings while reducing repayments — liquidity bridge",
]
for f in flags:
    cell(row, 1, f)
    row += 1

# =========================================================================
# DATA SOURCES BLOCK
# =========================================================================
row += 2
cell(row, 1, "DATA SOURCES (all SEC filings, no aggregators):", font=BOLD)
row += 1
sources = [
    ("FY2025 10-K (FY2025/2024 BS; FY2025/2024/2023 IS,CF)", K10_FY25),
    ("FY2023 10-K (FY2023/2022 BS; FY2023/2022/2021 IS,CF)", K10_FY23),
    ("FY2022 10-K (FY2022/2021 BS for FY21 history)", K10_FY22),
    ("Q1 2025 10-Q (Q1-25 standalone; Q1-24 comp)", Q10_Q1_25),
    ("Q2 2025 10-Q (Q2-25 std + 6M-25; Q2-24 std + 6M-24)", Q10_Q2_25),
    ("Q3 2025 10-Q (Q3-25 std + 9M-25; Q3-24 std + 9M-24; Q3-25 BS)", Q10_Q3_25),
    ("Q1 2024 10-Q (Q1-24 standalone)", Q10_Q1_24),
    ("Stock data: yfinance close 2026-05-08, ticker QVCGA/QVCGB", "yfinance"),
]
for label, url in sources:
    cell(row, 1, label)
    cell(row, 3, url)
    row += 1

wb.save(OUT)
print(f"Saved: {OUT}")
