"""Build a single Excel workbook implementing all 5 financial-analysis models
(Altman Z, Merton DD, Ohlson O, Zmijewski X, SaaS Health Metrics) for use on
private-company financials that cannot be uploaded to Claude.

Output: private_company_5_model_template.xlsx
"""
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation

# ------- styling helpers -------
INPUT_FILL = PatternFill("solid", fgColor="DCE6F1")   # light blue = user input
CALC_FILL  = PatternFill("solid", fgColor="F2F2F2")   # light gray = formula
HEAD_FILL  = PatternFill("solid", fgColor="FFE699")   # yellow = header
RESULT_FILL = PatternFill("solid", fgColor="C6EFCE")  # green = result
NOTE_FILL  = PatternFill("solid", fgColor="FFF2CC")   # cream = note
SECTION_FILL = PatternFill("solid", fgColor="305496") # dark blue = section bar

BOLD = Font(bold=True)
WHITE_BOLD = Font(bold=True, color="FFFFFF")
ITALIC = Font(italic=True, color="595959")
THIN = Side(border_style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def section_bar(ws, row, text, span=4):
    ws.cell(row=row, column=1, value=text).font = WHITE_BOLD
    ws.cell(row=row, column=1).fill = SECTION_FILL
    for c in range(2, span + 1):
        ws.cell(row=row, column=c).fill = SECTION_FILL


def header_row(ws, row, headers):
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=i, value=h)
        cell.font = BOLD
        cell.fill = HEAD_FILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def input_cell(ws, row, col, value=None, fmt=None, comment=None):
    c = ws.cell(row=row, column=col, value=value)
    c.fill = INPUT_FILL
    c.border = BOX
    if fmt: c.number_format = fmt
    if comment: c.comment = Comment(comment, "Template")
    return c


def calc_cell(ws, row, col, formula, fmt=None):
    c = ws.cell(row=row, column=col, value=formula)
    c.fill = CALC_FILL
    c.border = BOX
    if fmt: c.number_format = fmt
    return c


def result_cell(ws, row, col, formula, fmt=None):
    c = ws.cell(row=row, column=col, value=formula)
    c.fill = RESULT_FILL
    c.border = BOX
    c.font = BOLD
    if fmt: c.number_format = fmt
    return c


def label_cell(ws, row, col, text, bold=False, italic=False):
    c = ws.cell(row=row, column=col, value=text)
    if bold: c.font = BOLD
    if italic: c.font = ITALIC
    return c


# ============================================================
# Build workbook
# ============================================================
wb = Workbook()


# ------------------------------------------------------------
# 1. Inputs tab
# ------------------------------------------------------------
ws = wb.active
ws.title = "Inputs"

ws.column_dimensions["A"].width = 42
ws.column_dimensions["B"].width = 18
ws.column_dimensions["C"].width = 18
ws.column_dimensions["D"].width = 60

ws["A1"] = "Private Company Financial Health — Inputs"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = "Fill the BLUE cells. All five model tabs read from this sheet."
ws["A2"].font = ITALIC

INPUT_ROW = {}

# Company meta
section_bar(ws, 4, "Company")
header_row(ws, 5, ["Field", "Value", "", "Notes"])

meta = [
    ("Company name",                "",    "Free text"),
    ("Fiscal period (label)",        "FY", "e.g. FY2025 or LTM 2026-Q1"),
    ("Fiscal period end date",      "",    "Used in output headers only"),
    ("Currency",                     "USD", "Display only"),
    ("Units (1=actual, 1000=$K, 1000000=$M)", 1000000, "All inputs scaled by this; e.g. enter 25 here = $25M if units=1,000,000"),
    ("Sector / business profile",   "",    "Manufacturer / Non-mfr / Bank-Insurer / SaaS / Other"),
    ("Is the company a manufacturer? (Y/N)", "N", "Drives Altman variant choice (Y -> Z'; N -> Z'')"),
    ("Is this a SaaS / subscription business? (Y/N)", "N", "Enables SaaS Health tab read"),
    ("Emerging-market issuer? (Y/N)", "N", "If Y, Altman uses Z''-EM (only relevant for non-mfr / sector-agnostic EM)"),
]
for i, (lbl, val, note) in enumerate(meta, start=6):
    label_cell(ws, i, 1, lbl)
    input_cell(ws, i, 2, val)
    label_cell(ws, i, 4, note, italic=True)
    INPUT_ROW[lbl] = i

# Balance sheet block
r = 16
section_bar(ws, r, "Balance sheet (most recent fiscal period)"); r += 1
header_row(ws, r, ["Line item", "Value", "", "Source / notes"]); r += 1

bs_items = [
    ("Total Assets (TA)",                         None, "Required by Altman, Ohlson, Zmijewski"),
    ("Total Liabilities (TL)",                    None, "All liabilities — current+long-term, debt+AP+leases+pension. NOT just debt."),
    ("Current Assets (CA)",                       None, "Required by Ohlson, Zmijewski"),
    ("Current Liabilities (CL)",                  None, "Required by Ohlson, Zmijewski"),
    ("Retained Earnings (RE)",                    None, "Accumulated R/E from equity section. Keep negative sign if accumulated deficit."),
    ("Book Value of Equity (BVE)",                None, "Total stockholders' equity. Used by Altman Z' and Z''."),
    ("Cash & Cash Equivalents",                   None, "For SaaS runway"),
    ("Short-term Investments",                    None, "For SaaS runway (added to cash)"),
    ("Short-term Debt (STD)",                     None, "Current portion LTD + ST borrowings + commercial paper. Merton input."),
    ("Long-term Debt (LTD)",                      None, "LTD + non-current lease liabilities (if applying broadly). Merton input."),
]
for lbl, val, note in bs_items:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="#,##0")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

# Income statement block
r += 1
section_bar(ws, r, "Income statement"); r += 1
header_row(ws, r, ["Line item", "Year t (most recent)", "Year t-1 (prior)", "Source / notes"]); r += 1

is_items_two = [
    ("Net Income (NI)",          None, None, "BOTTOM-LINE GAAP net income. Required: 2 years for Ohlson INTWO/CHIN."),
    ("Revenue / Net Sales",      None, None, "Top line. Year t for Altman; year t-1 used for SaaS growth rate."),
]
for lbl, vt, vt1, note in is_items_two:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, vt, fmt="#,##0")
    input_cell(ws, r, 3, vt1, fmt="#,##0")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

is_items_one = [
    ("EBIT (Operating Income)",   None, "GAAP operating income, NOT EBITDA. Altman input."),
    ("Cost of Revenue (COGS)",    None, "For SaaS gross margin"),
    ("Sales & Marketing expense (LTM)", None, "For SaaS Magic Number / CAC payback"),
]
for lbl, val, note in is_items_one:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="#,##0")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

# Cash flow block
r += 1
section_bar(ws, r, "Cash flow"); r += 1
header_row(ws, r, ["Line item", "Value", "", "Source / notes"]); r += 1

cf_items = [
    ("Cash from Operations (CFO)", None, "Used as FFO proxy for Ohlson; basis for SaaS FCF"),
    ("Capital Expenditures (CapEx, +ve)", None, "Enter as a POSITIVE number; FCF = CFO - CapEx"),
]
for lbl, val, note in cf_items:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="#,##0")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

# Merton manual inputs
r += 1
section_bar(ws, r, "Merton inputs (manual — private company has no observable equity vol)"); r += 1
header_row(ws, r, ["Parameter", "Value", "", "How to estimate"]); r += 1

merton_items = [
    ("Estimated equity value (E)",     None,   "If private: latest preferred-round-implied equity, recent transaction, or DCF/comp-based valuation."),
    ("Estimated equity volatility (sigma_E, annualized)", 0.40, "Decimal (0.40 = 40%). Borrow from a publicly-traded comparable's 252-day daily-return vol."),
    ("Risk-free rate (r, decimal)",    0.045,  "1y Treasury for T=1 (FRED DGS1)."),
    ("Horizon T (years)",              1.0,    "Default 1 year."),
]
for lbl, val, note in merton_items:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="0.0000")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

# Ohlson size normalization
r += 1
section_bar(ws, r, "Ohlson size normalization"); r += 1
header_row(ws, r, ["Parameter", "Value", "", "Notes"]); r += 1

oh_items = [
    ("GDP deflator, 1968=100 (current)", 700, "Update annually from FRED GDPDEF rebased to 1968=100. ~700 in 2024."),
]
for lbl, val, note in oh_items:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="0")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1

# SaaS-specific manual inputs
r += 1
section_bar(ws, r, "SaaS metrics (manual — only fill if applicable)"); r += 1
header_row(ws, r, ["Metric", "Value", "", "Notes"]); r += 1

saas_items = [
    ("Net Revenue Retention (NRR, decimal)", None, "Decimal e.g. 1.20 = 120%"),
    ("Gross Revenue Retention (GRR, decimal)", None, "Decimal e.g. 0.92 = 92%"),
    ("Quarterly revenue, current Q",       None, "For Magic Number"),
    ("Quarterly revenue, prior Q",         None, "For Magic Number"),
    ("Quarterly S&M, prior Q",             None, "For Magic Number (S&M leads revenue by 1Q)"),
    ("New customers acquired in period",   None, "For CAC payback"),
    ("ARPA (annualized rev per account)",  None, "For CAC payback"),
]
for lbl, val, note in saas_items:
    label_cell(ws, r, 1, lbl)
    input_cell(ws, r, 2, val, fmt="#,##0.00")
    label_cell(ws, r, 4, note, italic=True)
    INPUT_ROW[lbl] = r
    r += 1


# Helper: build cell reference back to Inputs tab
def IN(label, col=2):
    return f"Inputs!{get_column_letter(col)}{INPUT_ROW[label]}"


# Useful named references (resolve to cells)
TA   = IN("Total Assets (TA)")
TL   = IN("Total Liabilities (TL)")
CA   = IN("Current Assets (CA)")
CL   = IN("Current Liabilities (CL)")
RE   = IN("Retained Earnings (RE)")
BVE  = IN("Book Value of Equity (BVE)")
CASH = IN("Cash & Cash Equivalents")
STI  = IN("Short-term Investments")
STD  = IN("Short-term Debt (STD)")
LTD  = IN("Long-term Debt (LTD)")
NI_T   = IN("Net Income (NI)", col=2)
NI_T1  = IN("Net Income (NI)", col=3)
REV_T  = IN("Revenue / Net Sales", col=2)
REV_T1 = IN("Revenue / Net Sales", col=3)
EBIT   = IN("EBIT (Operating Income)")
COGS   = IN("Cost of Revenue (COGS)")
SM_LTM = IN("Sales & Marketing expense (LTM)")
CFO    = IN("Cash from Operations (CFO)")
CAPEX  = IN("Capital Expenditures (CapEx, +ve)")

E_VAL  = IN("Estimated equity value (E)")
SIG_E  = IN("Estimated equity volatility (sigma_E, annualized)")
RF     = IN("Risk-free rate (r, decimal)")
T_HOR  = IN("Horizon T (years)")
GNP    = IN("GDP deflator, 1968=100 (current)")

NRR    = IN("Net Revenue Retention (NRR, decimal)")
GRR    = IN("Gross Revenue Retention (GRR, decimal)")
Q_REV  = IN("Quarterly revenue, current Q")
Q_REV_PRIOR = IN("Quarterly revenue, prior Q")
Q_SM_PRIOR  = IN("Quarterly S&M, prior Q")
NEW_CUST = IN("New customers acquired in period")
ARPA   = IN("ARPA (annualized rev per account)")

IS_MFR = IN("Is the company a manufacturer? (Y/N)")
IS_EM  = IN("Emerging-market issuer? (Y/N)")
COMPANY = IN("Company name")
PERIOD  = IN("Fiscal period (label)")


# ------------------------------------------------------------
# 2. Altman Z tab
# ------------------------------------------------------------
ws = wb.create_sheet("Altman Z")
for col, w in zip("ABCDEF", [44, 14, 14, 14, 14, 36]):
    ws.column_dimensions[col].width = w

ws["A1"] = "Altman Z-Score (private company)"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

ws["A4"] = "Variant selection (auto):"
ws["A4"].font = BOLD
ws["B4"] = f'=IF(UPPER({IS_EM})="Y","Z\'\'-EM",IF(UPPER({IS_MFR})="Y","Z\' (private mfr)","Z\'\' (non-mfr)"))'
ws["B4"].fill = RESULT_FILL
ws["B4"].font = BOLD

ws["A5"] = "Reason:"
ws["A5"].font = ITALIC
ws["B5"] = (
    f'=IF(UPPER({IS_EM})="Y","Emerging-market: use Z\'\'-EM (sector-agnostic + 3.25 constant).",'
    f'IF(UPPER({IS_MFR})="Y","Private manufacturer: use Z\' (book equity, calibrated coefficients).",'
    f'"Non-manufacturer (services/tech/retail/etc): use Z\'\' (drops Sales/TA term)."))'
)
ws["B5"].font = ITALIC

# Common ratios
section_bar(ws, 7, "Component ratios", span=6)
header_row(ws, 8, ["Ratio", "Numerator", "Denominator", "Value", "", "Notes"])
ratios = [
    ("X1 = WC/TA",          f'({CA}-{CL})', TA, "Working capital / Total assets"),
    ("X2 = RE/TA",          RE,              TA, "Retained earnings / Total assets — keep negative sign for accumulated deficit"),
    ("X3 = EBIT/TA",        EBIT,            TA, "Operating income / Total assets — NOT EBITDA"),
    ("X4_priv = BVE/TL",    BVE,             TL, "Book equity / Total liabilities (Z' and Z'')"),
    ("X5 = Sales/TA",       REV_T,           TA, "Sales / Total assets (only used in Z')"),
]
for i, (lbl, num, den, note) in enumerate(ratios, start=9):
    label_cell(ws, i, 1, lbl)
    calc_cell(ws, i, 2, f'={num}', fmt="#,##0")
    calc_cell(ws, i, 3, f'={den}', fmt="#,##0")
    result_cell(ws, i, 4, f'=IFERROR(B{i}/C{i},"n/a")', fmt="0.000")
    label_cell(ws, i, 6, note, italic=True)

# Score table for all variants
r = 16
section_bar(ws, r, "All variants — computed", span=6); r += 1
header_row(ws, r, ["Variant", "Formula", "", "", "Score", "Zone"]); r += 1

ws.cell(row=r, column=1, value="Z' — Private manufacturer")
ws.cell(row=r, column=2, value="0.717·X1 + 0.847·X2 + 3.107·X3 + 0.420·X4 + 0.998·X5")
result_cell(ws, r, 5,
    f'=0.717*D9+0.847*D10+3.107*D11+0.420*D12+0.998*D13', fmt="0.00")
ws.cell(row=r, column=6, value=f'=IF(E{r}<1.23,"Distress",IF(E{r}<=2.90,"Grey","Safe"))').font = BOLD
r += 1

ws.cell(row=r, column=1, value="Z'' — Non-manufacturer")
ws.cell(row=r, column=2, value="6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4 (drops Sales/TA)")
result_cell(ws, r, 5,
    f'=6.56*D9+3.26*D10+6.72*D11+1.05*D12', fmt="0.00")
ws.cell(row=r, column=6, value=f'=IF(E{r}<1.10,"Distress",IF(E{r}<=2.60,"Grey","Safe"))').font = BOLD
r += 1

ws.cell(row=r, column=1, value="Z''-EM — Emerging market (any sector)")
ws.cell(row=r, column=2, value="3.25 + 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4")
result_cell(ws, r, 5,
    f'=3.25+6.56*D9+3.26*D10+6.72*D11+1.05*D12', fmt="0.00")
# Bond-rating analog for Z''-EM
ws.cell(row=r, column=6,
    value=f'=IF(E{r}>=8.15,"~AAA",IF(E{r}>=5.65,"~BBB",IF(E{r}>=4.15,"~BB",IF(E{r}>=2.50,"~B",IF(E{r}>=0,"~CCC","D-equivalent")))))').font = BOLD
r += 2

# Recommended
section_bar(ws, r, "Recommended score (per variant selection above)", span=6); r += 1
header_row(ws, r, ["", "", "", "", "Score", "Zone"]); r += 1
ws.cell(row=r, column=1, value="Headline Z-score").font = BOLD
result_cell(ws, r, 5,
    f'=IF(UPPER({IS_EM})="Y",E20,IF(UPPER({IS_MFR})="Y",E18,E19))', fmt="0.00")
ws.cell(row=r, column=6,
    value=f'=IF(UPPER({IS_EM})="Y",F20,IF(UPPER({IS_MFR})="Y",F18,F19))').font = BOLD
ws.cell(row=r, column=6).fill = RESULT_FILL
HEADLINE_ALTMAN_ROW = r
r += 2

# Pitfalls reminder
section_bar(ws, r, "Pitfalls (read every time)", span=6); r += 1
notes = [
    "EBIT must be GAAP operating income, NOT EBITDA. EBITDA inflates X3.",
    "TL is total liabilities (AP, accruals, deferred tax, leases, pension — all of it), NOT just interest-bearing debt.",
    "Negative WC is normal for retailers/restaurants/subscription businesses (suppliers extend credit) — note rather than panic.",
    "If the company is a bank/insurer/broker-dealer/REIT or asset manager: do NOT use Altman. The model breaks.",
    "If RE includes a fresh-start reset post-bankruptcy or pre-IPO reorganization, the X2 term is not comparable.",
]
for n in notes:
    label_cell(ws, r, 1, n, italic=True)
    r += 1


# ------------------------------------------------------------
# 3. Merton DD tab
# ------------------------------------------------------------
ws = wb.create_sheet("Merton DD")
for col, w in zip("ABCDEF", [44, 18, 14, 14, 14, 36]):
    ws.column_dimensions[col].width = w

ws["A1"] = "Merton Distance-to-Default (naive / Bharath-Shumway)"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

# Caveat box
ws["A4"] = "WARNING — Merton on a private company:"
ws["A4"].font = Font(bold=True, color="C00000")
caveat = (
    "Merton was designed for public companies with observable equity prices. For a "
    "private company you must (a) supply an estimated equity value (recent transaction, "
    "preferred-round implied, or DCF) and (b) borrow equity volatility from a publicly-"
    "traded comparable. The result is informative but is NOT a market-implied number — "
    "it is comp-implied and only as good as the comp choice. If you cannot find a defensible "
    "comp vol, lean on Altman Z' / Ohlson / Zmijewski instead."
)
ws.merge_cells("A5:F8")
ws["A5"] = caveat
ws["A5"].fill = NOTE_FILL
ws["A5"].alignment = Alignment(wrap_text=True, vertical="top")
ws["A5"].border = BOX

# Inputs echoed
section_bar(ws, 10, "Inputs", span=6)
header_row(ws, 11, ["Parameter", "Value", "", "", "", "Notes"])
inputs = [
    ("Equity value E",                        f'={E_VAL}',  "#,##0",   "From Inputs tab"),
    ("Equity volatility sigma_E (annualized)", f'={SIG_E}', "0.0%",    "Decimal — borrow from public comp"),
    ("Short-term debt STD",                   f'={STD}',    "#,##0",   "From Inputs tab"),
    ("Long-term debt LTD",                    f'={LTD}',    "#,##0",   "From Inputs tab"),
    ("Default point D = STD + 0.5*LTD",       f'={STD}+0.5*{LTD}',  "#,##0", "KMV convention"),
    ("Total debt = STD + LTD",                f'={STD}+{LTD}',      "#,##0", ""),
    ("Risk-free rate r",                      f'={RF}',     "0.00%",   ""),
    ("Horizon T (years)",                     f'={T_HOR}',  "0.00",    ""),
]
MERTON_ROW = {}
for i, (lbl, val, fmt, note) in enumerate(inputs, start=12):
    label_cell(ws, i, 1, lbl)
    calc_cell(ws, i, 2, val, fmt=fmt)
    label_cell(ws, i, 6, note, italic=True)
    MERTON_ROW[lbl] = i

# Naive Merton: V_A ~ E + D, sigma_A ~ sigma_E * E / (E + D)
# Then DD = [ln(V_A / D) + (r - 0.5*sigma_A^2)*T] / (sigma_A * sqrt(T))
# PD (risk-neutral) = NORMSDIST(-DD)
r_e = MERTON_ROW["Equity value E"]
r_se = MERTON_ROW["Equity volatility sigma_E (annualized)"]
r_d = MERTON_ROW["Default point D = STD + 0.5*LTD"]
r_td = MERTON_ROW["Total debt = STD + LTD"]
r_rf = MERTON_ROW["Risk-free rate r"]
r_T = MERTON_ROW["Horizon T (years)"]

r = 22
section_bar(ws, r, "Naive solve (Bharath & Shumway 2008)", span=6); r += 1
header_row(ws, r, ["Quantity", "Formula", "", "", "Value", "Notes"]); r += 1

rows_calc = [
    ("Asset value V_A (naive)",
     "V_A = E + D",
     f'=B{r_e}+B{r_d}',
     "Naive seed; full Merton solves the 2-eq system but the seed performs nearly as well empirically."),
    ("Asset volatility sigma_A (naive)",
     "sigma_A = sigma_E * E / (E + D)",
     f'=B{r_se}*B{r_e}/MAX(B{r_e}+B{r_d},1)',
     "Linked via Itô lemma; equity vol scaled by capital-structure leverage."),
    ("d2 = [ln(V_A/D) + (r - 0.5*sigma_A^2)*T] / (sigma_A*sqrt(T))",
     "",
     None,  # filled below
     ""),
    ("Distance-to-default DD",
     "DD = d2 (with mu=r; risk-neutral)",
     None,
     "Risk-neutral DD. Real-world DD requires an estimate of mu; rarely worth the effort."),
    ("PD (risk-neutral) = N(-DD)",
     "",
     None,
     "Real-world PD typically 3-5x lower than risk-neutral. Lean on DD as the cleaner number."),
]

VA_ROW = r
SA_ROW = r + 1
D2_ROW = r + 2
DD_ROW = r + 3
PD_ROW = r + 4

for i, (lbl, formtxt, formula, note) in enumerate(rows_calc):
    rr = r + i
    label_cell(ws, rr, 1, lbl)
    label_cell(ws, rr, 2, formtxt, italic=True)
    label_cell(ws, rr, 6, note, italic=True)

# V_A
result_cell(ws, VA_ROW, 5, f'=B{r_e}+B{r_d}', fmt="#,##0")
# sigma_A
result_cell(ws, SA_ROW, 5, f'=IFERROR(B{r_se}*B{r_e}/(B{r_e}+B{r_d}),"")', fmt="0.0%")
# d2 - guard against zero/negative D
result_cell(ws, D2_ROW, 5,
    f'=IF(B{r_d}<=0,"D<=0",'
    f'(LN(E{VA_ROW}/B{r_d})+(B{r_rf}-0.5*E{SA_ROW}^2)*B{r_T})/(E{SA_ROW}*SQRT(B{r_T})))',
    fmt="0.00")
# DD = d2
result_cell(ws, DD_ROW, 5, f'=E{D2_ROW}', fmt="0.00")
# PD = NORMSDIST(-DD)
result_cell(ws, PD_ROW, 5, f'=IFERROR(NORM.S.DIST(-E{DD_ROW},TRUE),"n/a")', fmt="0.000%")

r += len(rows_calc) + 1

# Zone interpretation
ws.cell(row=r, column=1, value="DD zone").font = BOLD
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(E{DD_ROW})),"n/a",IF(E{DD_ROW}>=4,"Investment-grade (>=A)",IF(E{DD_ROW}>=3,"Solid (~BBB)",IF(E{DD_ROW}>=2,"Watch (~BB)",IF(E{DD_ROW}>=1,"Elevated (~B)","Distressed (<=CCC)")))))').font = BOLD
ws.cell(row=r, column=5).fill = RESULT_FILL
HEADLINE_MERTON_ROW = r
r += 2

# Hybrid PD note
section_bar(ws, r, "Low-leverage check (hybrid PD)", span=6); r += 1
ws.cell(row=r, column=1, value="Total debt / equity value")
calc_cell(ws, r, 5, f'=IFERROR(B{r_td}/B{r_e},"n/a")', fmt="0.0%")
LEV_ROW = r
r += 1
ws.cell(row=r, column=1, value="Trigger fired? (lev < 10%)")
ws.cell(row=r, column=5, value=f'=IF(NOT(ISNUMBER(E{LEV_ROW})),"n/a",IF(E{LEV_ROW}<0.10,"YES — Merton DD not credit-binding; rely on Zmijewski/Ohlson","NO — Merton OK as primary"))').font = BOLD
ws.cell(row=r, column=5).fill = RESULT_FILL
r += 1
ws.cell(row=r, column=1, value="w_merton = MIN(1, lev / 0.20)")
calc_cell(ws, r, 5, f'=IFERROR(MIN(1,E{LEV_ROW}/0.20),"n/a")', fmt="0.00")
r += 2

# Pitfalls
section_bar(ws, r, "Pitfalls", span=6); r += 1
notes = [
    "Risk-neutral PD = N(-DD) overstates real-world default odds by 3-5x for IG names. Label the PD as risk-neutral.",
    "If total debt = 0, D = 0 and DD is undefined — model is degenerate, use accounting models instead.",
    "If equity-vol comp is mismatched (different stage/sector), DD will mislead. Borrow vol carefully.",
    "Don't use net debt (debt - cash) silently; standard KMV uses gross debt for D. Document if you switch.",
    "For private companies the equity value E is already an estimate — sensitivity-test E by +/- 25% to see how DD moves.",
]
for n in notes:
    label_cell(ws, r, 1, n, italic=True); r += 1


# ------------------------------------------------------------
# 4. Ohlson O tab
# ------------------------------------------------------------
ws = wb.create_sheet("Ohlson O")
for col, w in zip("ABCDEF", [44, 16, 16, 14, 14, 36]):
    ws.column_dimensions[col].width = w

ws["A1"] = "Ohlson O-Score (1980 Model 1, 1y horizon)"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

# Component table
section_bar(ws, 4, "Components and contributions", span=6)
header_row(ws, 5, ["Term", "Coefficient", "Variable value", "", "Contribution", "Notes"])

# Ratios
WC_FORMULA = f'({CA}-{CL})'
TA_DOLLARS = f'{TA}*{IN("Units (1=actual, 1000=$K, 1000000=$M)")}'  # Ohlson trained on dollars
# Build CHIN with absolute values
CHIN_FORMULA = f'IF(ABS({NI_T})+ABS({NI_T1})=0,0,({NI_T}-{NI_T1})/(ABS({NI_T})+ABS({NI_T1})))'
OENEG_FORMULA = f'IF({TL}>{TA},1,0)'
INTWO_FORMULA = f'IF(AND({NI_T}<0,{NI_T1}<0),1,0)'

terms = [
    # (label, coefficient, variable_formula, var_format, note)
    ("Intercept",                            -1.32,
        '"(constant)"', "@", ""),
    ("log(TA / GDP_index)",                  -0.407,
        f'=LN(({TA}*{IN("Units (1=actual, 1000=$K, 1000000=$M)")})/{GNP})',
        "0.000",
        "TA must be in DOLLARS (actuals). Inputs!units multiplier converts."),
    ("TL / TA",                              +6.03,
        f'=IFERROR({TL}/{TA},"")', "0.0000",
        "All liabilities — same trap as Altman X4"),
    ("WC / TA",                              -1.43,
        f'=IFERROR(({CA}-{CL})/{TA},"")', "0.0000",
        "Negative WC keeps its sign"),
    ("CL / CA",                              +0.0757,
        f'=IFERROR({CL}/{CA},"")', "0.0000",
        "Inverse of current ratio"),
    ("OENEG (TL > TA dummy)",                -1.72,
        f'=IF({TL}>{TA},1,0)', "0",
        "Counterintuitive sign: dummy LOWERS O — Ohlson's empirical finding"),
    ("NI / TA",                              -2.37,
        f'=IFERROR({NI_T}/{TA},"")', "0.0000",
        "Bottom-line GAAP NI"),
    ("FFO / TL  (FFO proxy = CFO)",          -1.83,
        f'=IFERROR({CFO}/{TL},"")', "0.0000",
        "Substitution: CFO for FFO. Note in output."),
    ("INTWO (2-yr loss dummy)",              +0.285,
        f'=IF(AND({NI_T}<0,{NI_T1}<0),1,0)', "0",
        "Both NI_t and NI_(t-1) negative"),
    ("CHIN = (NI_t - NI_t1) / (|NI_t| + |NI_t1|)", -0.521,
        f'=IF(ABS({NI_T})+ABS({NI_T1})=0,0,({NI_T}-{NI_T1})/(ABS({NI_T})+ABS({NI_T1})))',
        "0.0000",
        "Bounded [-1,+1]; positive = improving NI"),
]

start = 6
for i, (lbl, coef, var, fmt, note) in enumerate(terms):
    rr = start + i
    label_cell(ws, rr, 1, lbl)
    c = ws.cell(row=rr, column=2, value=coef); c.fill = CALC_FILL; c.border = BOX; c.number_format = "0.0000"
    if isinstance(var, str) and var.startswith("="):
        calc_cell(ws, rr, 3, var, fmt=fmt)
    else:
        ws.cell(row=rr, column=3, value="").border = BOX
    # Contribution column
    if i == 0:
        # constant row — contribution = coefficient itself
        result_cell(ws, rr, 5, f'=B{rr}', fmt="0.0000")
    else:
        result_cell(ws, rr, 5, f'=IFERROR(B{rr}*C{rr},"")', fmt="0.0000")
    label_cell(ws, rr, 6, note, italic=True)

# O-score sum
sum_row = start + len(terms) + 1
ws.cell(row=sum_row, column=1, value="O-score (sum of contributions)").font = BOLD
result_cell(ws, sum_row, 5, f'=SUM(E{start}:E{start+len(terms)-1})', fmt="0.0000")

# PD
pd_row = sum_row + 1
ws.cell(row=pd_row, column=1, value="PD (logit) = 1 / (1 + e^-O)").font = BOLD
result_cell(ws, pd_row, 5, f'=1/(1+EXP(-E{sum_row}))', fmt="0.00%")

# Zone
zone_row = pd_row + 1
ws.cell(row=zone_row, column=1, value="Zone").font = BOLD
ws.cell(row=zone_row, column=5,
    value=f'=IF(E{sum_row}<-3,"Healthy",IF(E{sum_row}<-1.5,"Slightly elevated",IF(E{sum_row}<0,"Elevated / grey",IF(E{sum_row}<1,"High risk","Distress"))))').font = BOLD
ws.cell(row=zone_row, column=5).fill = RESULT_FILL
HEADLINE_OHLSON_ROW = zone_row

# Pitfalls
r = zone_row + 2
section_bar(ws, r, "Pitfalls", span=6); r += 1
notes = [
    "Logit (Ohlson) vs probit (Zmijewski) — different link functions; verify you're using e^O / (1 + e^O).",
    "GDP-deflator value drives roughly 0.3-0.6 of O-score variation; document the value used (cell on Inputs).",
    "FFO substitution: CFO includes WC swings that strict FFO excludes — material for high-growth or inventory-heavy firms.",
    "If <2 years of NI history, INTWO and CHIN cannot be built — the model is incomplete; do not silently zero them.",
    "Banks/insurers/REITs: Ohlson does not apply. Same balance-sheet structure problem as Altman.",
]
for n in notes:
    label_cell(ws, r, 1, n, italic=True); r += 1


# ------------------------------------------------------------
# 5. Zmijewski X tab
# ------------------------------------------------------------
ws = wb.create_sheet("Zmijewski X")
for col, w in zip("ABCDEF", [44, 16, 16, 14, 14, 36]):
    ws.column_dimensions[col].width = w

ws["A1"] = "Zmijewski X-Score (1984, probit)"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

section_bar(ws, 4, "Components and contributions", span=6)
header_row(ws, 5, ["Term", "Coefficient", "Variable value", "", "Contribution", "Notes"])

terms_z = [
    ("Intercept",          -4.336,  '"(constant)"', "@",   ""),
    ("ROA = NI / TA",      -4.513,
        f'=IFERROR({NI_T}/{TA},"")', "0.0000",
        "Bottom-line GAAP NI; NOT EBIT/EBITDA"),
    ("FNL = TL / TA",      +5.679,
        f'=IFERROR({TL}/{TA},"")', "0.0000",
        "All liabilities — same trap as Altman X4 / Ohlson"),
    ("LIQ = CA / CL",      -0.004,
        f'=IFERROR({CA}/{CL},"")', "0.0000",
        "Coefficient is intentionally near-zero — Zmijewski's empirical finding that liquidity adds nothing after ROA + FNL"),
]
start = 6
for i, (lbl, coef, var, fmt, note) in enumerate(terms_z):
    rr = start + i
    label_cell(ws, rr, 1, lbl)
    c = ws.cell(row=rr, column=2, value=coef); c.fill = CALC_FILL; c.border = BOX; c.number_format = "0.0000"
    if isinstance(var, str) and var.startswith("="):
        calc_cell(ws, rr, 3, var, fmt=fmt)
    if i == 0:
        result_cell(ws, rr, 5, f'=B{rr}', fmt="0.0000")
    else:
        result_cell(ws, rr, 5, f'=IFERROR(B{rr}*C{rr},"")', fmt="0.0000")
    label_cell(ws, rr, 6, note, italic=True)

sum_row = start + len(terms_z) + 1
ws.cell(row=sum_row, column=1, value="X-score (sum of contributions)").font = BOLD
result_cell(ws, sum_row, 5, f'=SUM(E{start}:E{start+len(terms_z)-1})', fmt="0.0000")

pd_row = sum_row + 1
ws.cell(row=pd_row, column=1, value="PD (probit) = NORM.S.DIST(X)").font = BOLD
result_cell(ws, pd_row, 5, f'=NORM.S.DIST(E{sum_row},TRUE)', fmt="0.00%")

zone_row = pd_row + 1
ws.cell(row=zone_row, column=1, value="Zone").font = BOLD
ws.cell(row=zone_row, column=5,
    value=f'=IF(E{pd_row}<0.05,"Healthy",IF(E{pd_row}<0.20,"Elevated",IF(E{pd_row}<0.50,"High risk","Distressed")))').font = BOLD
ws.cell(row=zone_row, column=5).fill = RESULT_FILL
HEADLINE_ZMIJ_ROW = zone_row

# Pitfalls
r = zone_row + 2
section_bar(ws, r, "Pitfalls", span=6); r += 1
notes = [
    "Sign pattern: ROA is NEGATIVE (-4.513), leverage is POSITIVE (+5.679), liquidity is NEGATIVE near-zero (-0.004).",
    "Probit (Zmijewski) — convert with Φ(X) = NORM.S.DIST(X,TRUE). Do not apply logit.",
    "Liquidity coefficient near zero is intentional. Don't drop the term — visibility is the point.",
    "Banks/insurers/REITs: do not apply. FNL is structurally meaningless.",
    "Recently-IPO'd or pre-profit growth companies: ROA dominates and produces false-positive distress.",
]
for n in notes:
    label_cell(ws, r, 1, n, italic=True); r += 1


# ------------------------------------------------------------
# 6. SaaS Health tab
# ------------------------------------------------------------
ws = wb.create_sheet("SaaS Health")
for col, w in zip("ABCDEFG", [40, 16, 18, 30, 16, 36, 4]):
    ws.column_dimensions[col].width = w

ws["A1"] = "SaaS Health Metrics (8-metric stack)"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

# Applicability check
ws["A4"] = "Applicability check:"
ws["A4"].font = BOLD
ws["B4"] = f'=IF(UPPER({IN("Is this a SaaS / subscription business? (Y/N)")})="Y","Applies","Not a SaaS — these metrics are misleading on hardware/services/transactional")'
ws["B4"].fill = RESULT_FILL

# Metrics table
section_bar(ws, 6, "Metric stack", span=6)
header_row(ws, 7, ["Metric", "Value", "Threshold band", "Notes", "Zone", "Source / data quality"])

# Auto-computable metrics: Rule of 40 (rev growth + FCF margin), GAAP gross margin, FCF margin, Cash runway
# Manual: NRR, GRR, Magic Number, CAC payback (some derivable from inputs above)

r = 8

# 1. Rule of 40
GROWTH = f'IFERROR({REV_T}/{REV_T1}-1,"")'
FCF_FORM = f'({CFO}-{CAPEX})'
FCF_MARGIN = f'IFERROR({FCF_FORM}/{REV_T},"")'
RULE40 = f'IFERROR(({GROWTH})+({FCF_MARGIN}),"")'

ws.cell(row=r, column=1, value="1. Rule of 40 = Rev growth + FCF margin")
calc_cell(ws, r, 2, f'={RULE40}', fmt="0.0%")
ws.cell(row=r, column=3, value=">=40 healthy / >=60 elite")
ws.cell(row=r, column=4, value="Auto from Inputs (Revenue + CFO + CapEx)")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=0.60,"Healthy (elite)",IF(B{r}>=0.40,"Healthy",IF(B{r}>=0.20,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto"); _c.font = ITALIC
RULE40_ROW = r
r += 1

# 2. NRR (manual)
ws.cell(row=r, column=1, value="2. Net Revenue Retention (NRR)")
calc_cell(ws, r, 2, f'={NRR}', fmt="0.0%")
ws.cell(row=r, column=3, value=">=110% healthy / >=130% elite")
ws.cell(row=r, column=4, value="Cohort-based; from IR deck or S-1")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=1.30,"Healthy (elite)",IF(B{r}>=1.10,"Healthy",IF(B{r}>=1.00,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Manual (n/a if blank)"); _c.font = ITALIC
NRR_ROW = r
r += 1

# 3. GRR (manual)
ws.cell(row=r, column=1, value="3. Gross Revenue Retention (GRR)")
calc_cell(ws, r, 2, f'={GRR}', fmt="0.0%")
ws.cell(row=r, column=3, value=">=90% healthy / >=95% elite")
ws.cell(row=r, column=4, value="NRR ex-expansion; less commonly disclosed")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=0.95,"Healthy (elite)",IF(B{r}>=0.90,"Healthy",IF(B{r}>=0.85,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Manual (n/a if blank)"); _c.font = ITALIC
r += 1

# 4. GAAP Gross Margin
GM = f'IFERROR(({REV_T}-{COGS})/{REV_T},"")'
ws.cell(row=r, column=1, value="4. GAAP Gross Margin")
calc_cell(ws, r, 2, f'={GM}', fmt="0.0%")
ws.cell(row=r, column=3, value="75-85 healthy / >85 elite")
ws.cell(row=r, column=4, value="Use GAAP (non-GAAP inflates by 200-500 bps)")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=0.85,"Healthy (elite)",IF(B{r}>=0.75,"Healthy",IF(B{r}>=0.65,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto"); _c.font = ITALIC
r += 1

# 5. FCF margin
ws.cell(row=r, column=1, value="5. FCF Margin")
calc_cell(ws, r, 2, f'={FCF_MARGIN}', fmt="0.0%")
ws.cell(row=r, column=3, value="10-25 healthy / >25 elite")
ws.cell(row=r, column=4, value="Do NOT add SBC back")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=0.25,"Healthy (elite)",IF(B{r}>=0.10,"Healthy",IF(B{r}>=0,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto"); _c.font = ITALIC
r += 1

# 6. Magic Number
MAGIC = f'IFERROR(4*({Q_REV}-{Q_REV_PRIOR})/{Q_SM_PRIOR},"")'
ws.cell(row=r, column=1, value="6. Magic Number = 4*(dQ Rev) / prior-Q S&M")
calc_cell(ws, r, 2, f'={MAGIC}', fmt="0.00")
ws.cell(row=r, column=3, value=">1.0 efficient / 0.5-1 ok")
ws.cell(row=r, column=4, value="Quarterly inputs from Inputs tab")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=1.0,"Healthy",IF(B{r}>=0.5,"Grey","Concerning")))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto if Q inputs filled"); _c.font = ITALIC
r += 1

# 7. CAC Payback (months)  = (S&M / new_cust) / (ARPA * GM) * 12
CAC = f'IFERROR(({SM_LTM}/{NEW_CUST})/({ARPA}*({REV_T}-{COGS})/{REV_T})*12,"")'
ws.cell(row=r, column=1, value="7. CAC Payback (months, GM-adjusted)")
calc_cell(ws, r, 2, f'={CAC}', fmt="0")
ws.cell(row=r, column=3, value="<24 healthy / <12 elite")
ws.cell(row=r, column=4, value="(S&M/new cust)/(ARPA*GM)*12")
ws.cell(row=r, column=5,
    value=f'=IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}<=12,"Healthy (elite)",IF(B{r}<=24,"Healthy",IF(B{r}<=36,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto if S&M/new-cust/ARPA filled"); _c.font = ITALIC
r += 1

# 8. Cash runway (months)
RUNWAY = (
    f'IF({FCF_FORM}>=0,"Infinite (FCF+)",'
    f'IFERROR(({CASH}+{STI})/(-({FCF_FORM})/12),""))'
)
ws.cell(row=r, column=1, value="8. Cash Runway (months)")
calc_cell(ws, r, 2, f'={RUNWAY}', fmt="0")
ws.cell(row=r, column=3, value=">24 healthy / infinite if FCF+")
ws.cell(row=r, column=4, value="(Cash + STI) / monthly FCF burn")
ws.cell(row=r, column=5,
    value=f'=IF(B{r}="Infinite (FCF+)","Healthy",IF(NOT(ISNUMBER(B{r})),"n/a",IF(B{r}>=24,"Healthy",IF(B{r}>=12,"Grey","Concerning"))))').font = BOLD
_c = ws.cell(row=r, column=6, value="Auto"); _c.font = ITALIC
RUNWAY_ROW = r
r += 2

# Tally + verdict
section_bar(ws, r, "Tally and composite verdict", span=6); r += 1
ws.cell(row=r, column=1, value="Healthy count")
calc_cell(ws, r, 2,
    f'=COUNTIF(E{RULE40_ROW}:E{RUNWAY_ROW},"*Healthy*")', fmt="0")
HEALTHY_ROW = r
r += 1
ws.cell(row=r, column=1, value="Grey count")
calc_cell(ws, r, 2,
    f'=COUNTIF(E{RULE40_ROW}:E{RUNWAY_ROW},"Grey")', fmt="0")
GREY_ROW = r
r += 1
ws.cell(row=r, column=1, value="Concerning count")
calc_cell(ws, r, 2,
    f'=COUNTIF(E{RULE40_ROW}:E{RUNWAY_ROW},"Concerning")', fmt="0")
CONCERN_ROW = r
r += 1
ws.cell(row=r, column=1, value="n/a count")
calc_cell(ws, r, 2,
    f'=COUNTIF(E{RULE40_ROW}:E{RUNWAY_ROW},"n/a")', fmt="0")
NA_ROW = r
r += 2

ws.cell(row=r, column=1, value="Composite verdict").font = BOLD
# Veto rules: Concerning runway -> Concerning; Concerning NRR -> at least Watch
ws.cell(row=r, column=5,
    value=(
        f'=IF(E{RUNWAY_ROW}="Concerning","Concerning (runway veto)",'
        f'IF(B{CONCERN_ROW}>=3,"Concerning",'
        f'IF(AND(E{NRR_ROW}="Concerning",E{RULE40_ROW}="Concerning"),"Concerning",'
        f'IF(AND(B{HEALTHY_ROW}>=6,B{CONCERN_ROW}=0),"Healthy",'
        f'IF(AND(E{NRR_ROW}="Concerning",B{HEALTHY_ROW}>=5),"Watch (NRR veto)",'
        f'"Watch")))))'
    )).font = BOLD
ws.cell(row=r, column=5).fill = RESULT_FILL
HEADLINE_SAAS_ROW = r
r += 2

# Pitfalls
section_bar(ws, r, "Pitfalls", span=6); r += 1
notes = [
    "If business is not recurring (hardware, services, one-time license), do NOT use this stack — output will be misleading.",
    "Use GAAP gross margin and GAAP FCF (no SBC add-back) for cross-comp.",
    "NRR > 100% can mask real churn — pair with GRR if available.",
    "Magic Number is volatile quarter-to-quarter; smooth across 2-4 Qs.",
    "Negative working capital from deferred revenue is normal — not a distress signal.",
]
for n in notes:
    label_cell(ws, r, 1, n, italic=True); r += 1


# ------------------------------------------------------------
# 7. Summary tab
# ------------------------------------------------------------
ws = wb.create_sheet("Summary", 0)  # insert as first sheet
for col, w in zip("ABCDE", [28, 18, 16, 22, 50]):
    ws.column_dimensions[col].width = w

ws["A1"] = "Financial Health Summary"
ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = f'=CONCATENATE({COMPANY}," — ",{PERIOD})'
ws["A2"].font = ITALIC

section_bar(ws, 4, "Headline scores across all 5 models", span=5)
header_row(ws, 5, ["Model", "Score / value", "Probability", "Zone / verdict", "When to trust this model"])

rows = [
    ("Altman Z-Score (variant per Inputs)",
     f"='Altman Z'!E{HEADLINE_ALTMAN_ROW}",
     "n/a (zone-based)",
     f"='Altman Z'!F{HEADLINE_ALTMAN_ROW}",
     "Quick credit screen. Skip for banks/insurers/REITs."),
    ("Merton DD (naive, comp-implied)",
     f"='Merton DD'!E{DD_ROW}",
     f"='Merton DD'!E{PD_ROW}",
     f"='Merton DD'!E{HEADLINE_MERTON_ROW}",
     "Public companies primarily; for private, depends on quality of comp-vol borrow."),
    ("Ohlson O-Score",
     f"='Ohlson O'!E{sum_row-1 if False else HEADLINE_OHLSON_ROW-2}",  # filled below by direct ref
     f"='Ohlson O'!E{HEADLINE_OHLSON_ROW-1}",
     f"='Ohlson O'!E{HEADLINE_OHLSON_ROW}",
     "Calibrated PD. Best when full statements available + 2 yrs NI history."),
    ("Zmijewski X-Score",
     f"='Zmijewski X'!E{HEADLINE_ZMIJ_ROW-2}",
     f"='Zmijewski X'!E{HEADLINE_ZMIJ_ROW-1}",
     f"='Zmijewski X'!E{HEADLINE_ZMIJ_ROW}",
     "Calibrated PD. Lighter data needs than Ohlson; sharp on highly-levered names."),
    ("SaaS Health (composite)",
     "n/a",
     "n/a",
     f"='SaaS Health'!E{HEADLINE_SAAS_ROW}",
     "Only for recurring-revenue software; do NOT apply to hardware/services."),
]
for i, (model, score, prob, zone, note) in enumerate(rows, start=6):
    label_cell(ws, i, 1, model, bold=True)
    if score == "n/a":
        ws.cell(row=i, column=2, value="n/a")
    else:
        result_cell(ws, i, 2, score, fmt="0.00")
    if prob == "n/a (zone-based)" or prob == "n/a":
        ws.cell(row=i, column=3, value=prob)
    else:
        result_cell(ws, i, 3, prob, fmt="0.00%")
    c = ws.cell(row=i, column=4, value=zone); c.font = BOLD; c.fill = RESULT_FILL; c.border = BOX
    ws.cell(row=i, column=5, value=note).alignment = Alignment(wrap_text=True)
    ws.row_dimensions[i].height = 30

# How to use
r = 13
section_bar(ws, r, "How to use this template", span=5); r += 1
how = [
    "1. Open the Inputs tab and fill all BLUE cells with the company's most recent fiscal-year financials.",
    "2. Set Manufacturer (Y/N), SaaS (Y/N), and Emerging-market (Y/N) in the Company block — drives variant selection.",
    "3. The 5 model tabs (Altman / Merton / Ohlson / Zmijewski / SaaS) read from Inputs and compute automatically.",
    "4. Headline scores and zones flow back to this Summary tab.",
    "5. Disagreements between models are informative: see each tab's Pitfalls section to understand why they differ.",
    "6. For private companies, Merton DD is informative only if you can borrow a defensible comp equity-vol — otherwise lean on Altman Z' / Ohlson / Zmijewski.",
    "7. Always check 2-3 years of trend if you have prior-period statements — slope matters more than level.",
]
for line in how:
    label_cell(ws, r, 1, line)
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=5)
    r += 1


# Set Summary tab as the one shown on open
wb.active = 0

out = r"C:\Users\nickz\OneDrive\Documents\claudecode\financial_analysis\private_company_5_model_template.xlsx"
wb.save(out)
print(f"Saved: {out}")
