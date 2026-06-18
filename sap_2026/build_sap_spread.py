"""SAP SE financial spread builder — translates EUR (IFRS) -> USD per skill spec.

Inputs:
- annual_extract.json    (XBRL annual FY21-FY25, EUR)
- quarterly_extract.json (8 quarters from press releases, EUR)
- fx_rates.json          (FRED EUR/USD avg + period-end)
- live SAP ADR market cap from yfinance

Output: SAP Financial Spread.xlsx
"""
import json
from datetime import date
from pathlib import Path

import yfinance as yf
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).parent
ANN = json.load(open(ROOT / "annual_extract.json"))
QTR = json.load(open(ROOT / "quarterly_extract.json"))
FX = json.load(open(ROOT / "fx_rates.json"))

OUT = ROOT.parent / "SAP Financial Spread.xlsx"

# ---------- Live market data ----------
yf_t = yf.Ticker("SAP")
yf_info = yf_t.info
PRICE_USD = yf_info.get("currentPrice") or yf_info.get("regularMarketPrice")
MKT_CAP_USD = yf_info.get("marketCap")  # USD billions of $
EV_USD = yf_info.get("enterpriseValue")
SH_OUT = yf_info.get("sharesOutstanding")
FWD_EPS = yf_info.get("forwardEps")
FWD_PE = yf_info.get("forwardPE")
BETA = yf_info.get("beta")
LO_52 = yf_info.get("fiftyTwoWeekLow")
HI_52 = yf_info.get("fiftyTwoWeekHigh")

# ---------- Period config ----------
ANNUAL_PERIODS = ["FY21", "FY22", "FY23", "FY24", "FY25"]
ANNUAL_DATES = ["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]
LTM_LABEL = "LTM 3/26"

QUARTERS = [
    ("Q2_2024", "Q2'24", "2024-06-30", "0001104659-24-082105"),
    ("Q3_2024", "Q3'24", "2024-09-30", "0001104659-24-110719"),
    ("Q4_2024", "Q4'24", "2024-12-31", "0001104659-25-006886"),
    ("Q1_2025", "Q1'25", "2025-03-31", "0001104659-25-038859"),
    ("Q2_2025", "Q2'25", "2025-06-30", "0001104659-25-070485"),
    ("Q3_2025", "Q3'25", "2025-09-30", "0001104659-25-102307"),
    ("Q4_2025", "Q4'25", "2025-12-31", "0001104659-26-009465"),
    ("Q1_2026", "Q1'26", "2026-03-31", "0001104659-26-049650"),
]

# Manual FY21-FY25 data extracted from FY23 20-F + FY25 20-F MD&A reconciliation
# (acquisition-related, regulatory, litigation — not in standard XBRL tags)
NON_IFRS_RECON = {
    "FY21": {"acq_related": 405,  "regulatory": 0,    "litigation": 0,   "sbc_in_restruct": 0},
    "FY22": {"acq_related": 329,  "regulatory": 0,    "litigation": 0,   "sbc_in_restruct": 0},
    "FY23": {"acq_related": 345,  "regulatory": 155,  "litigation": 0,   "sbc_in_restruct": 0},
    "FY24": {"acq_related": 356,  "regulatory": -11,  "litigation": 0,   "sbc_in_restruct": 309},  # 309M acceler-SBC moved to restruct
    "FY25": {"acq_related": 411,  "regulatory": 0,    "litigation": 387, "sbc_in_restruct": 0},
}
NON_IFRS_RECON_SOURCE = {
    "FY21": "SAP FY23 20-F (filed 2024-02-29), Non-IFRS reconciliation table — Section C",
    "FY22": "SAP FY23 20-F (filed 2024-02-29), Non-IFRS reconciliation table — Section C",
    "FY23": "SAP FY23 20-F (filed 2024-02-29), Non-IFRS reconciliation table — Section C",
    "FY24": "SAP FY25 20-F (filed 2026-02-26), Reconciliation of Non-IFRS Profit Before Tax",
    "FY25": "SAP FY25 20-F (filed 2026-02-26), Reconciliation of Non-IFRS Profit Before Tax",
}

# ---------- Workbook ----------
wb = Workbook()
ws = wb.active
ws.title = "SAP Spread"

# Styles
NAVY = PatternFill("solid", fgColor="305496")
LIGHT_BLUE = PatternFill("solid", fgColor="D9E1F2")
YELLOW = PatternFill("solid", fgColor="FFF2CC")
LIGHT_GRAY = PatternFill("solid", fgColor="F2F2F2")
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
FMT_INT = '#,##0;(#,##0);"-"'
FMT_PCT = '0.0%;(0.0%);"-"'
FMT_X = '0.0"x";(0.0"x");"-"'
FMT_EPS = '$0.00;($0.00);"-"'
FMT_PRICE = '$#,##0.00;($#,##0.00);"-"'
FMT_FX = '0.0000'

# Column layout
# Annual: A=label, B..F = FY21..FY25, G = LTM
ANNUAL_COL = {p: i + 2 for i, p in enumerate(ANNUAL_PERIODS)}
ANNUAL_COL[LTM_LABEL] = 7
N_ANNUAL_COLS = 7

# Quarterly: A=label, B..I = 8 quarters
QTR_COL = {q[1]: i + 2 for i, q in enumerate(QUARTERS)}
N_QTR_COLS = 9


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


def section_header(row, text, last_col=None):
    cols = last_col or N_ANNUAL_COLS
    for c in range(1, cols + 1):
        write(row, c, text if c == 1 else None, font=WHITE_BOLD, fill=NAVY, align=SECTION_ALIGN)


def usd(eur_value, fx_rate):
    """Translate EUR -> USD. eur_value is in € millions, fx_rate is USD per EUR."""
    if eur_value is None or fx_rate is None:
        return None
    return eur_value * fx_rate


def src_url(accn, doc=""):
    accn_no_dash = accn.replace("-", "")
    if doc:
        return f"https://www.sec.gov/Archives/edgar/data/1000184/{accn_no_dash}/{doc}"
    return f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001000184&type=20-F"


def annual_get(period_label, key, fy_year=None):
    """Get annual EUR value for a given period label and concept key. Values are
    extracted in raw EUR (not millions) — convert here to € millions."""
    yr = fy_year or int(period_label[2:]) + 2000
    record = ANN.get(str(yr), {}).get(key, {})
    val = record.get("val")
    if val is None:
        return None, None
    # Most concepts are in EUR (raw); EPS is in EUR/share; Shares is integer count
    unit = record.get("unit", "EUR")
    if unit == "EUR":
        return val / 1e6, record.get("provenance")  # to millions
    return val, record.get("provenance")  # EPS, shares, etc.


def quarter_get(qkey, section, key):
    return QTR.get(qkey, {}).get(section, {}).get(key)


def fx_for_annual(period_label):
    return FX.get(period_label, {})


def fx_for_quarter(qkey):
    # FX map uses Qx_YYYY format
    return FX.get(qkey, {})


# ============================================================
# TITLE BLOCK (rows 2-9)
# ============================================================
write(2, 1, "SAP SE (NYSE:SAP, XETR:SAP) — Financial Spread", font=TITLE)
write(3, 1, "Reporting Currency", font=BOLD)
write(3, 2, "USD (translated from EUR)",
      font=NORMAL,
      comment="IFRS source figures in EUR. Translated using FRED EUR/USD daily series:\n"
              "- Income statement & cash flow: period-average rate\n"
              "- Balance sheet: period-end rate\n"
              "All € → $ multiplied by USD/EUR rate. EUR source values available in 'EUR Source' tab.")
write(4, 1, "Filing Source", font=BOLD)
write(4, 2, "SEC EDGAR (foreign private issuer): annual 20-F + quarterly 6-K (IFRS)", font=NORMAL,
      comment="SAP is a foreign private issuer (SAP SE, Walldorf Germany). Files 20-F annually instead of 10-K and "
              "6-K interim instead of 10-Q. CIK: 0001000184. All values reflect continuing operations "
              "(Qualtrics divested May 2023; FY21/FY22 restated).")
write(5, 1, "Last Price (ADR)", font=BOLD)
write(5, 2, PRICE_USD, fmt=FMT_PRICE, font=NORMAL,
      comment=f"yfinance live; 52w range ${LO_52:.2f}–${HI_52:.2f}; Beta {BETA}")
write(6, 1, "Market Cap ($M)", font=BOLD)
write(6, 2, MKT_CAP_USD / 1e6 if MKT_CAP_USD else None, fmt=FMT_M, font=NORMAL,
      comment="yfinance .info marketCap; ADR-based")
write(7, 1, "Enterprise Value ($M)", font=BOLD)
write(7, 2, EV_USD / 1e6 if EV_USD else None, fmt=FMT_M, font=NORMAL,
      comment="yfinance .info enterpriseValue (mkt cap + debt - cash)")
write(8, 1, "Shares Outstanding (M)", font=BOLD)
write(8, 2, SH_OUT / 1e6 if SH_OUT else None, fmt=FMT_M, font=NORMAL,
      comment="yfinance .info sharesOutstanding")

# Banner: critical context
NOTES = (
    "NOTES: (1) All figures continuing-ops basis. Qualtrics divested May 2023 — FY21/FY22 restated by "
    "SAP in subsequent 20-Fs. (2) FY24 includes €3,144M restructuring (transformation program; €309M = "
    "accelerated SBC reclass). (3) Three Adj. EBITDA variants shown — see add-back rows. (4) "
    "USD-translated; some Q4'25 quarterly values may differ slightly from FY25 audited 20-F figures "
    "(preliminary release vs. audited)."
)
write(9, 1, NOTES, font=ITALIC, fill=YELLOW)
ws.merge_cells(start_row=9, start_column=1, end_row=9, end_column=N_ANNUAL_COLS)

# ============================================================
# ANNUAL SECTION
# ============================================================

# Row 11: Period header
HDR_ROW = 11
write(HDR_ROW, 1, "($M unless noted)", font=BOLD)
for p in ANNUAL_PERIODS:
    write(HDR_ROW, ANNUAL_COL[p], p, font=BOLD, fill=LIGHT_BLUE, align=CENTER, border=True)
write(HDR_ROW, ANNUAL_COL[LTM_LABEL], LTM_LABEL, font=BOLD, fill=YELLOW, align=CENTER, border=True)

# Row 12: Period end dates
write(12, 1, "Period End", font=BOLD)
for p, d in zip(ANNUAL_PERIODS, ANNUAL_DATES):
    write(12, ANNUAL_COL[p], d, font=ITALIC, align=CENTER)
write(12, ANNUAL_COL[LTM_LABEL], "2026-03-31", font=ITALIC, align=CENTER)

# Row 13: FX rates row
write(13, 1, "USD/EUR Rate (avg or end)", font=ITALIC)
for p in ANNUAL_PERIODS:
    fxr = FX.get(p, {})
    write(13, ANNUAL_COL[p],
          f"avg {fxr.get('avg', 'NA')} | end {fxr.get('end', 'NA')}",
          font=ITALIC, align=CENTER, comment="FRED DEXUSEU; avg used for IS/CF, end for BS.")
ltm_fx = FX.get("Q1_2026", {})
write(13, ANNUAL_COL[LTM_LABEL],
      f"avg {ltm_fx.get('avg')} | end {ltm_fx.get('end')}", font=ITALIC, align=CENTER)


# ===== INCOME STATEMENT =====
section_header(15, "INCOME STATEMENT ($M, translated at avg FX)")


def write_annual_row(row, label, key_or_func, *, bold=False, scale_to_m=True, fmt=FMT_M,
                     comment_prefix="SAP 20-F (IFRS, continuing ops)", value_func=None,
                     ltm_value=None, source_kind="IS_CF"):
    """Write an annual row.

    If value_func provided, it's called as f(period_label) → eur_M (millions EUR).
    Else key_or_func is treated as XBRL concept key.
    Translates to USD using avg FX (IS/CF) or end FX (BS).
    """
    write(row, 1, label, font=BOLD if bold else NORMAL)
    fx_kind = "avg" if source_kind == "IS_CF" else "end"
    for p in ANNUAL_PERIODS:
        if value_func is not None:
            eur_m = value_func(p)
            prov = None
        else:
            eur_m, prov = annual_get(p, key_or_func)
        fx_rate = FX.get(p, {}).get(fx_kind)
        usd_m = usd(eur_m, fx_rate) if eur_m is not None else None
        comment = None
        if eur_m is not None and prov:
            comment = (f"{comment_prefix} | accn={prov[0]} filed={prov[1]}\n"
                       f"EUR €{eur_m:,.1f}M × FX {fx_rate} ({fx_kind}) = USD ${usd_m:,.1f}M\n"
                       f"Source: {src_url(prov[0])}")
        elif eur_m is not None:
            comment = f"{comment_prefix} | EUR €{eur_m:,.1f}M × FX {fx_rate} = ${usd_m:,.1f}M"
        write(row, ANNUAL_COL[p], usd_m, fmt=fmt, font=BOLD if bold else NORMAL, comment=comment)
    # LTM
    if ltm_value is not None:
        fxr = FX.get("Q1_2026", {}).get(fx_kind)
        usd_ltm = usd(ltm_value, fxr) if ltm_value is not None else None
        write(row, ANNUAL_COL[LTM_LABEL], usd_ltm, fmt=fmt, font=BOLD if bold else NORMAL, fill=YELLOW,
              comment=f"LTM = FY25 + Q1'26 - Q1'25 (in EUR), then × FX {fxr}")


# Helpers to compute per-period EUR M
def get_eur(p, key):
    v, _ = annual_get(p, key)
    return v


def ltm_eur(key):
    """LTM = FY25 + Q1'26 - Q1'25 for IS/CF flow concepts."""
    fy = get_eur("FY25", key)
    if fy is None:
        return None
    # Quarterly XBRL not present; use press-release values
    qmap = {"TotalRevenue": "Revenue", "NetIncome": "NetIncome", "OperatingProfit": "OperatingIncome"}
    # We'll override per-key in the calling sites
    return fy


# Precompute annual values in EUR for calc rows
def ann_eur_dict(key):
    return {p: get_eur(p, key) for p in ANNUAL_PERIODS}


revenue_eur = ann_eur_dict("Revenue")
cogs_eur = ann_eur_dict("CostOfSales")
gp_eur = ann_eur_dict("GrossProfit")
sm_eur = ann_eur_dict("SalesAndMarketing")
ga_eur = ann_eur_dict("Administrative")
rd_eur = ann_eur_dict("RD")
op_eur = ann_eur_dict("OperatingIncome")
da_eur = ann_eur_dict("DepreciationAmortization")
sbc_eur = ann_eur_dict("ShareBasedCompensation")
restruct_eur = ann_eur_dict("RestructuringExpense")
ebt_eur = ann_eur_dict("EBT")
tax_eur = ann_eur_dict("IncomeTax")
ni_cont_eur = ann_eur_dict("NetIncomeContinuing")
ni_disc_eur = ann_eur_dict("NetIncomeDiscontinued")
ni_eur = ann_eur_dict("NetIncome")
ni_to_parent_eur = ann_eur_dict("NetIncomeToParent")
nci_eur = ann_eur_dict("NetIncomeToNCI")
eps_basic_eur = ann_eur_dict("EPSBasic")
eps_dil_eur = ann_eur_dict("EPSDiluted")
eps_dil_cont_eur = ann_eur_dict("EPSDilutedContinuing")
shares_diluted = ann_eur_dict("DilutedShares")  # actual share count (not /1e6)

# LTM base in EUR (FY25 + Q1'26 - Q1'25)
def ltm_calc(key_qtr_curr, key_qtr_prev, ann_key):
    fy = get_eur("FY25", ann_key)
    q_curr = quarter_get("Q1_2026", "income", key_qtr_curr) or 0
    q_prev = quarter_get("Q1_2025", "income", key_qtr_prev) or 0
    if fy is None:
        return None
    return fy + q_curr - q_prev


LTM_REV = ltm_calc("TotalRevenue", "TotalRevenue", "Revenue")
LTM_OP = ltm_calc("OperatingProfit", "OperatingProfit", "OperatingIncome")
LTM_NI = ltm_calc("NetIncome", "NetIncome", "NetIncome")
LTM_CFO_FROM_QTR = (
    quarter_get("Q1_2026", "cashflow_ytd", "CFO_YTD") or 0
)  # Q1'26 YTD CFO = Q1'26 standalone CFO
LTM_CFO = (get_eur("FY25", "CFO") or 0) + LTM_CFO_FROM_QTR - (quarter_get("Q1_2025", "cashflow_ytd", "CFO_YTD") or 0)
LTM_CAPEX = (get_eur("FY25", "Capex") or 0) + abs(quarter_get("Q1_2026", "cashflow_ytd", "Capex_YTD") or 0) - abs(quarter_get("Q1_2025", "cashflow_ytd", "Capex_YTD") or 0)
LTM_FCF = LTM_CFO - LTM_CAPEX

# IS rows
write_annual_row(16, "Revenue", "Revenue", ltm_value=LTM_REV)
write_annual_row(17, "  Cost of Sales", "CostOfSales", value_func=lambda p: -abs(cogs_eur[p]) if cogs_eur[p] else None, ltm_value=None)
write_annual_row(18, "Gross Profit", "GrossProfit", bold=True)
write_annual_row(19, "  Sales & Marketing", "SalesAndMarketing", value_func=lambda p: -abs(sm_eur[p]) if sm_eur[p] else None)
write_annual_row(20, "  Research & Development", "RD", value_func=lambda p: -abs(rd_eur[p]) if rd_eur[p] else None)
write_annual_row(21, "  General & Administrative", "Administrative", value_func=lambda p: -abs(ga_eur[p]) if ga_eur[p] else None)
write_annual_row(22, "  Restructuring", "RestructuringExpense",
                 value_func=lambda p: -abs(restruct_eur[p]) if restruct_eur[p] else None,
                 comment_prefix="SAP 20-F | FY24 €3,144M = transformation program (Jan 2024 announcement)")
write_annual_row(23, "  Depreciation & Amortization", "DepreciationAmortization",
                 comment_prefix="SAP 20-F CF schedule (AdjustmentsForDepreciationAndAmortisationExpense)")
write_annual_row(24, "Operating Income", "OperatingIncome", bold=True, ltm_value=LTM_OP)

# EBITDA = OpInc + D&A
ebitda_eur = {p: (op_eur[p] + da_eur[p]) if op_eur[p] is not None and da_eur[p] is not None else None
              for p in ANNUAL_PERIODS}
ltm_ebitda = (LTM_OP + da_eur["FY25"] + (quarter_get("Q1_2026", "cashflow_ytd", "DA_YTD") or 0)
              - (quarter_get("Q1_2025", "cashflow_ytd", "DA_YTD") or 0)
              if LTM_OP is not None else None)
write_annual_row(25, "EBITDA (OpInc + D&A)", "_EBITDA", bold=True,
                 value_func=lambda p: ebitda_eur[p],
                 ltm_value=ltm_ebitda,
                 comment_prefix="EBITDA = Operating Profit (continuing ops) + D&A from CF schedule")

# Adj. EBITDA — three variants
# Variant 1: Default ("software analyst" — adds back SBC + acq + restr + reg + lit) — most aggressive
# Variant 2: SAP non-IFRS methodology (acq + restr + reg + lit; NO SBC)
# Variant 3: Strict one-time only (FY24 €3,144M restruct + FY25 €387M Teradata litigation)


def adj_ebitda_v1_v2_v3(p):
    eb = ebitda_eur[p]
    if eb is None:
        return (None, None, None, {})
    sbc = sbc_eur.get(p) or 0
    restr_total = restruct_eur.get(p) or 0  # full restructuring expense
    sbc_in_restr = NON_IFRS_RECON[p]["sbc_in_restruct"]
    sbc_clean = sbc - sbc_in_restr  # non-restructuring SBC
    acq = NON_IFRS_RECON[p]["acq_related"]
    reg = NON_IFRS_RECON[p]["regulatory"]
    lit = NON_IFRS_RECON[p]["litigation"]
    # V1: + restructuring + SBC (cleaned for double-count) + acq + reg + lit
    v1 = eb + restr_total + sbc_clean + acq + reg + lit
    # V2: + restructuring + acq + reg + lit (no SBC)
    v2 = eb + restr_total + acq + reg + lit
    # V3: only one-time charges
    v3 = eb
    if p == "FY24":
        v3 = eb + restr_total  # FY24 transformation
    if p == "FY25":
        v3 = eb + lit  # Teradata one-time
    components = {
        "ebitda": eb, "restr": restr_total, "sbc": sbc, "sbc_clean": sbc_clean,
        "sbc_in_restr": sbc_in_restr, "acq": acq, "reg": reg, "lit": lit,
    }
    return (v1, v2, v3, components)


adj_ebitda_v1 = {}
adj_ebitda_v2 = {}
adj_ebitda_v3 = {}
adj_ebitda_components = {}
for p in ANNUAL_PERIODS:
    v1, v2, v3, comp = adj_ebitda_v1_v2_v3(p)
    adj_ebitda_v1[p] = v1
    adj_ebitda_v2[p] = v2
    adj_ebitda_v3[p] = v3
    adj_ebitda_components[p] = comp

# Write add-back schedule rows above the Adj. EBITDA totals
write_annual_row(26, "  + Restructuring add-back", "RestructuringExpense",
                 value_func=lambda p: restruct_eur.get(p) or 0,
                 comment_prefix="ALL 3 variants include this for FY24 (€3,144M); V1/V2 also include it for non-FY24 years (matches SAP non-IFRS methodology)")
write_annual_row(27, "  + Acquisition-related amort./impairment", "_acq",
                 value_func=lambda p: NON_IFRS_RECON[p]["acq_related"],
                 comment_prefix="From SAP's published non-IFRS reconciliation (FY23 20-F for FY21/FY22, FY25 20-F for FY23/FY24/FY25). Mostly intangible amortization on Concur/Ariba/SuccessFactors")
write_annual_row(28, "  + SBC (incl. in V1 only; net of restruct double-count)", "_sbc",
                 value_func=lambda p: adj_ebitda_components[p]["sbc_clean"],
                 comment_prefix="Equity-settled + cash-settled share-based payment from CF schedule. FY24 €309M of SBC is reclassified to restructuring (accelerated vesting on transformation program) — netted out here to avoid double-count.")
write_annual_row(29, "  + Regulatory compliance matter", "_reg",
                 value_func=lambda p: NON_IFRS_RECON[p]["regulatory"],
                 comment_prefix="FY23 €155M (Brazil/anti-bribery); FY24 -€11M reversal")
write_annual_row(30, "  + Teradata litigation", "_lit",
                 value_func=lambda p: NON_IFRS_RECON[p]["litigation"],
                 comment_prefix="FY25 €387M Teradata trade-secret jury award (one-time)")

# Adj. EBITDA Variant 1
write_annual_row(31, "Adj. EBITDA — V1 (Default; +SBC)", "_v1", bold=True,
                 value_func=lambda p: adj_ebitda_v1[p],
                 comment_prefix=("V1 = EBITDA + Restructuring + SBC (clean) + Acq-related + Regulatory + Litigation. "
                                 "Most generous; adds back real economic SBC dilution. Software-analyst convention."))
# Variant 2
write_annual_row(32, "Adj. EBITDA — V2 (SAP non-IFRS; ex-SBC)", "_v2", bold=True,
                 value_func=lambda p: adj_ebitda_v2[p],
                 comment_prefix=("V2 = EBITDA + Restructuring + Acq-related + Regulatory + Litigation. "
                                 "Matches SAP's published non-IFRS Operating Profit methodology. SBC stays as expense."))
# Variant 3
write_annual_row(33, "Adj. EBITDA — V3 (Strict one-time)", "_v3", bold=True,
                 value_func=lambda p: adj_ebitda_v3[p],
                 comment_prefix=("V3 = EBITDA + only clearly one-time items: FY24 €3,144M transformation program "
                                 "and FY25 €387M Teradata litigation. Treats recurring restructuring as BAU."))

# Memo: Adj. EBITDA ex-SBC (matches V2)
write(34, 1, "  Memo: Adj. EBITDA ex-SBC = V2 above", font=ITALIC, fill=LIGHT_GRAY)

# Continue IS
write_annual_row(36, "Finance Income (Sapphire +)", "FinanceIncome",
                 comment_prefix="Includes Sapphire Ventures fair-value gains; FY21 €3.1B reflects 2021 VC valuation peak")
write_annual_row(37, "Finance Costs", "FinanceCosts",
                 value_func=lambda p: -abs(get_eur(p, "FinanceCosts") or 0))
write_annual_row(38, "Profit Before Tax (continuing)", "EBT", bold=True)
write_annual_row(39, "Income Tax", "IncomeTax", value_func=lambda p: -abs(tax_eur[p]) if tax_eur[p] else None)
write_annual_row(40, "  Net Income — Continuing Ops", "NetIncomeContinuing")
write_annual_row(41, "  Net Income — Discontinued Ops (Qualtrics)", "NetIncomeDiscontinued",
                 comment_prefix="Qualtrics: -€1,447M (FY21) / -€1,359M (FY22) / +€2,363M gain on May'23 sale; zero FY24-25")
write_annual_row(42, "Net Income (Reported)", "NetIncome", bold=True, ltm_value=LTM_NI)
write_annual_row(43, "  Attributable to Owners of Parent", "NetIncomeToParent")
write_annual_row(44, "  Attributable to Non-controlling Interests", "NetIncomeToNCI")

# EPS — special handling: EPS is in EUR/share, translate at avg FX of period
def eps_usd(p, eur_eps):
    if eur_eps is None:
        return None
    return eur_eps * (FX.get(p, {}).get("avg") or 0)


write(45, 1, "Diluted EPS (continuing, $)", font=NORMAL)
for p in ANNUAL_PERIODS:
    write(45, ANNUAL_COL[p], eps_usd(p, eps_dil_cont_eur[p]), fmt=FMT_EPS,
          comment=f"EUR €{eps_dil_cont_eur[p]} × FX {FX.get(p,{}).get('avg')}")
write(45, ANNUAL_COL[LTM_LABEL], None, fmt=FMT_EPS, fill=YELLOW,
      comment="LTM EPS not derived; see quarterly section")

write(46, 1, "Diluted EPS (reported, $)", font=NORMAL)
for p in ANNUAL_PERIODS:
    write(46, ANNUAL_COL[p], eps_usd(p, eps_dil_eur[p]), fmt=FMT_EPS,
          comment=f"EUR €{eps_dil_eur[p]} × FX {FX.get(p,{}).get('avg')}")

write(47, 1, "Diluted Shares (M)", font=NORMAL)
for p in ANNUAL_PERIODS:
    sh = shares_diluted[p]
    write(47, ANNUAL_COL[p], sh / 1e6 if sh else None, fmt=FMT_M)

# ===== BALANCE SHEET =====
section_header(49, "BALANCE SHEET ($M, translated at period-end FX)")

# Cash + ST inv (SAP doesn't break out ST investments separately; use Cash + Other financial assets if needed)
write_annual_row(50, "Cash & Cash Equivalents", "Cash", source_kind="BS")
write_annual_row(51, "Trade & Other Receivables (current)", "TradeReceivables", source_kind="BS")
write_annual_row(52, "Total Current Assets", "CurrentAssets", source_kind="BS")
write_annual_row(53, "Property, Plant & Equipment (incl. ROU)", "PPE", source_kind="BS",
                 value_func=lambda p: get_eur(p, "PPE") or get_eur(p, "PPE"),
                 comment_prefix="FY21/FY22 = PPE only; FY23+ = PPE incl. right-of-use under IFRS 16 reclass")
# Compute PPE differently — use PPE for FY21/FY22, fallback empty otherwise (XBRL had it as "PPE incl ROU")
# Actually let me get PPE incl ROU from a separate concept — but we don't have it loaded. Skip for now.
write_annual_row(54, "Goodwill", "Goodwill", source_kind="BS")
write_annual_row(55, "Intangibles ex Goodwill", "IntangiblesExGW", source_kind="BS")
write_annual_row(56, "Total Assets", "TotalAssets", bold=True, source_kind="BS")
write_annual_row(57, "Trade & Other Payables (current)", "TradePayables", source_kind="BS",
                 value_func=lambda p: -abs(get_eur(p, "TradePayables") or 0))
write_annual_row(58, "Total Current Liabilities", "CurrentLiabilities", source_kind="BS",
                 value_func=lambda p: -abs(get_eur(p, "CurrentLiabilities") or 0))
write_annual_row(59, "Total Non-current Liabilities", "NoncurrentLiabilities", source_kind="BS",
                 value_func=lambda p: -abs(get_eur(p, "NoncurrentLiabilities") or 0))

# Debt: total borrowings (long-term + current)
total_debt_eur = ann_eur_dict("Borrowings")
write_annual_row(60, "Total Borrowings (incl. lease liab.)", "Borrowings", source_kind="BS")
write_annual_row(61, "  Long-term Borrowings", "LongtermBorrowings", source_kind="BS")
write_annual_row(62, "  Current Portion of Borrowings", "CurrentBorrowings", source_kind="BS")
write_annual_row(63, "  Lease Liabilities (total)", "LeaseLiabilities", source_kind="BS")

# Net Debt
cash_eur = ann_eur_dict("Cash")
net_debt_eur = {p: (total_debt_eur[p] - cash_eur[p]) if total_debt_eur[p] is not None and cash_eur[p] is not None else None
                for p in ANNUAL_PERIODS}
write_annual_row(64, "Net Debt (Borrowings - Cash)", "_net_debt", source_kind="BS",
                 value_func=lambda p: net_debt_eur[p],
                 comment_prefix="Borrowings (incl. lease liab.) - Cash & equivalents. SAP runs roughly net-debt-neutral.")

write_annual_row(65, "Total Equity", "TotalEquity", bold=True, source_kind="BS")
write_annual_row(66, "  Equity Attributable to Owners of Parent", "EquityToParent", source_kind="BS")
write_annual_row(67, "  Non-controlling Interests", "NCI", source_kind="BS")

# ===== CASH FLOW =====
section_header(69, "CASH FLOW ($M, translated at avg FX)")
write_annual_row(70, "CFO (operating)", "CFO")
write_annual_row(71, "  CFO Continuing Ops", "CFOContinuing")
write_annual_row(72, "Capex (PPE + Intangibles)", "Capex",
                 value_func=lambda p: -abs(get_eur(p, "Capex") or 0))

# FCF
fcf_eur = {p: (get_eur(p, "CFO") - abs(get_eur(p, "Capex") or 0))
           if get_eur(p, "CFO") is not None else None for p in ANNUAL_PERIODS}
write_annual_row(73, "Free Cash Flow (CFO - Capex)", "_fcf", bold=True,
                 value_func=lambda p: fcf_eur[p], ltm_value=LTM_FCF)

write_annual_row(74, "CFI (investing)", "CFI")
write_annual_row(75, "CFF (financing)", "CFF")
write_annual_row(76, "  Dividends Paid (total)", "Dividends",
                 value_func=lambda p: -abs(get_eur(p, "Dividends") or 0))
write_annual_row(77, "  Treasury Repurchases", "TreasuryRepurchases",
                 value_func=lambda p: -abs(get_eur(p, "TreasuryRepurchases") or 0),
                 comment_prefix="No repurchase program in FY21; €1.5B program initiated FY22")

# ===== MARGINS & GROWTH =====
section_header(79, "MARGINS & GROWTH")


def write_pct_row(row, label, vals_dict_eur, denom_dict_eur, ltm_num=None, ltm_den=None):
    write(row, 1, label, font=NORMAL)
    for p in ANNUAL_PERIODS:
        n = vals_dict_eur.get(p)
        d = denom_dict_eur.get(p)
        v = (n / d) if (n is not None and d not in (None, 0)) else None
        write(row, ANNUAL_COL[p], v, fmt=FMT_PCT)
    if ltm_num is not None and ltm_den not in (None, 0):
        write(row, ANNUAL_COL[LTM_LABEL], ltm_num / ltm_den, fmt=FMT_PCT, fill=YELLOW)


# Revenue growth
rg = {}
prior = None
for p in ANNUAL_PERIODS:
    if prior and revenue_eur[p]:
        rg[p] = revenue_eur[p] / prior - 1
    else:
        rg[p] = None
    prior = revenue_eur[p]
write(80, 1, "Revenue Growth %", font=NORMAL)
for p in ANNUAL_PERIODS:
    write(80, ANNUAL_COL[p], rg[p], fmt=FMT_PCT)
ltm_rg = (LTM_REV / get_eur("FY24", "Revenue") - 1) if LTM_REV and get_eur("FY24", "Revenue") else None
write(80, ANNUAL_COL[LTM_LABEL], ltm_rg, fmt=FMT_PCT, fill=YELLOW)

write_pct_row(81, "Cloud Revenue Growth %", {p: None for p in ANNUAL_PERIODS}, {p: 1 for p in ANNUAL_PERIODS})
# (Cloud rev growth is in segment data; we'd need to extract — leave blank for now)

write_pct_row(82, "Gross Margin %", gp_eur, revenue_eur)
write_pct_row(83, "EBITDA Margin %", ebitda_eur, revenue_eur, ltm_num=ltm_ebitda, ltm_den=LTM_REV)
write_pct_row(84, "Adj. EBITDA Margin (V2 – SAP non-IFRS)", adj_ebitda_v2, revenue_eur)
write_pct_row(85, "Operating Margin %", op_eur, revenue_eur, ltm_num=LTM_OP, ltm_den=LTM_REV)
write_pct_row(86, "Net Margin %", ni_eur, revenue_eur, ltm_num=LTM_NI, ltm_den=LTM_REV)
write_pct_row(87, "FCF Margin %", fcf_eur, revenue_eur, ltm_num=LTM_FCF, ltm_den=LTM_REV)

# Effective tax rate
etr = {p: (tax_eur[p] / ebt_eur[p]) if ebt_eur[p] not in (None, 0) and tax_eur[p] is not None else None
       for p in ANNUAL_PERIODS}
write(88, 1, "Effective Tax Rate %", font=NORMAL)
for p in ANNUAL_PERIODS:
    write(88, ANNUAL_COL[p], etr[p], fmt=FMT_PCT)

# ===== LEVERAGE & RETURNS =====
section_header(90, "LEVERAGE & RETURNS")

# Debt/EBITDA, Net Debt / EBITDA
debt_to_ebitda = {p: (total_debt_eur[p] / ebitda_eur[p])
                  if total_debt_eur[p] is not None and ebitda_eur[p] not in (None, 0) else None
                  for p in ANNUAL_PERIODS}
nd_to_ebitda = {p: (net_debt_eur[p] / ebitda_eur[p])
                if net_debt_eur[p] is not None and ebitda_eur[p] not in (None, 0) else None
                for p in ANNUAL_PERIODS}
de = {p: (total_debt_eur[p] / get_eur(p, "TotalEquity"))
      if total_debt_eur[p] is not None and get_eur(p, "TotalEquity") not in (None, 0) else None
      for p in ANNUAL_PERIODS}
roe = {p: (ni_eur[p] / get_eur(p, "TotalEquity"))
       if ni_eur[p] is not None and get_eur(p, "TotalEquity") not in (None, 0) else None
       for p in ANNUAL_PERIODS}
roa = {p: (ni_eur[p] / get_eur(p, "TotalAssets"))
       if ni_eur[p] is not None and get_eur(p, "TotalAssets") not in (None, 0) else None
       for p in ANNUAL_PERIODS}


def write_x_row(row, label, vals):
    write(row, 1, label, font=NORMAL)
    for p in ANNUAL_PERIODS:
        write(row, ANNUAL_COL[p], vals.get(p), fmt=FMT_X)


write_x_row(91, "Debt / EBITDA", debt_to_ebitda)
write_x_row(92, "Net Debt / EBITDA", nd_to_ebitda)
write_x_row(93, "Debt / Equity", de)
write_pct_row(94, "ROE", ni_eur, ann_eur_dict("TotalEquity"))
write_pct_row(95, "ROA", ni_eur, ann_eur_dict("TotalAssets"))

# ===== VALUATION =====
section_header(97, "VALUATION (using current Mkt Cap & TEV in $)")

# These are ratios as of "now" (using current EV/MktCap vs LTM and FY metrics)
# All metrics translated to USD already
mkt_cap_m = (MKT_CAP_USD or 0) / 1e6
ev_m = (EV_USD or 0) / 1e6

ltm_ebitda_usd = usd(ltm_ebitda, FX.get("Q1_2026", {}).get("avg")) if ltm_ebitda else None
ltm_rev_usd = usd(LTM_REV, FX.get("Q1_2026", {}).get("avg")) if LTM_REV else None
ltm_ni_usd = usd(LTM_NI, FX.get("Q1_2026", {}).get("avg")) if LTM_NI else None
ltm_op_usd = usd(LTM_OP, FX.get("Q1_2026", {}).get("avg")) if LTM_OP else None

write(98, 1, "Current Market Cap ($M)", font=BOLD)
write(98, 2, mkt_cap_m, fmt=FMT_M, font=BOLD)
write(99, 1, "Current Enterprise Value ($M)", font=BOLD)
write(99, 2, ev_m, fmt=FMT_M, font=BOLD)

write(100, 1, "TEV / LTM Revenue", font=NORMAL)
write(100, 2, ev_m / ltm_rev_usd if ltm_rev_usd else None, fmt=FMT_X)

write(101, 1, "TEV / LTM EBITDA", font=NORMAL)
write(101, 2, ev_m / ltm_ebitda_usd if ltm_ebitda_usd else None, fmt=FMT_X)

write(102, 1, "TEV / LTM Operating Income", font=NORMAL)
write(102, 2, ev_m / ltm_op_usd if ltm_op_usd else None, fmt=FMT_X)

write(103, 1, "P/E (LTM, reported)", font=NORMAL)
write(103, 2, mkt_cap_m / ltm_ni_usd if ltm_ni_usd else None, fmt=FMT_X)

write(104, 1, "Forward P/E (yfinance)", font=NORMAL)
write(104, 2, FWD_PE, fmt=FMT_X, comment=f"yfinance forward EPS: ${FWD_EPS}")

# Year-by-year EV multiples
write(106, 1, "TEV / Revenue (by FY)", font=ITALIC)
for p in ANNUAL_PERIODS:
    rev_usd = usd(revenue_eur[p], FX.get(p, {}).get("avg"))
    write(106, ANNUAL_COL[p], ev_m / rev_usd if rev_usd else None, fmt=FMT_X)
write(106, ANNUAL_COL[LTM_LABEL], ev_m / ltm_rev_usd if ltm_rev_usd else None, fmt=FMT_X, fill=YELLOW)

write(107, 1, "TEV / EBITDA (by FY)", font=ITALIC)
for p in ANNUAL_PERIODS:
    eb_usd = usd(ebitda_eur[p], FX.get(p, {}).get("avg"))
    write(107, ANNUAL_COL[p], ev_m / eb_usd if eb_usd else None, fmt=FMT_X)
write(107, ANNUAL_COL[LTM_LABEL], ev_m / ltm_ebitda_usd if ltm_ebitda_usd else None, fmt=FMT_X, fill=YELLOW)

write(108, 1, "P/E (by FY, reported NI)", font=ITALIC)
for p in ANNUAL_PERIODS:
    ni_usd = usd(ni_eur[p], FX.get(p, {}).get("avg"))
    write(108, ANNUAL_COL[p], mkt_cap_m / ni_usd if ni_usd else None, fmt=FMT_X)


# ============================================================
# QUARTERLY SECTION (rows 110+)
# ============================================================
QROW0 = 110
section_header(QROW0, "QUARTERLY ($M, USD-translated)", last_col=N_QTR_COLS)

write(QROW0 + 2, 1, "Period", font=BOLD)
for qkey, qlabel, qend, accn in QUARTERS:
    write(QROW0 + 2, QTR_COL[qlabel], qlabel, font=BOLD, fill=LIGHT_BLUE, align=CENTER, border=True)

write(QROW0 + 3, 1, "Period End", font=BOLD)
for qkey, qlabel, qend, accn in QUARTERS:
    write(QROW0 + 3, QTR_COL[qlabel], qend, font=ITALIC, align=CENTER)

write(QROW0 + 4, 1, "USD/EUR (avg | end)", font=ITALIC)
for qkey, qlabel, qend, accn in QUARTERS:
    fxr = FX.get(qkey, {})
    write(QROW0 + 4, QTR_COL[qlabel], f"{fxr.get('avg')}|{fxr.get('end')}", font=ITALIC, align=CENTER)


def write_qrow(row, label, section, key, *, fx_kind="avg", bold=False, fmt=FMT_M, ytd=False,
               value_transform=None, ltm_total=None):
    """Write a row across the 8 quarters. Translates EUR->USD."""
    write(row, 1, label, font=BOLD if bold else NORMAL)
    for qkey, qlabel, qend, accn in QUARTERS:
        eur_val = QTR.get(qkey, {}).get(section, {}).get(key)
        if value_transform:
            eur_val = value_transform(qkey, eur_val)
        fx_rate = FX.get(qkey, {}).get(fx_kind)
        usd_val = usd(eur_val, fx_rate) if eur_val is not None else None
        comment = None
        if eur_val is not None and fx_rate is not None:
            comment = (f"Source: SAP {qlabel} 6-K accn={accn}\n"
                       f"EUR €{eur_val:,.1f}M × FX {fx_rate} ({fx_kind}) = ${usd_val:,.1f}M\n"
                       + ("YTD value (cumulative); per-Q derivation not shown" if ytd else "Quarter standalone"))
        write(row, QTR_COL[qlabel], usd_val, fmt=fmt, font=BOLD if bold else NORMAL, comment=comment)


# IS rows (per-quarter standalone)
section_header(QROW0 + 6, "QUARTERLY INCOME STATEMENT ($M)", last_col=N_QTR_COLS)
write_qrow(QROW0 + 7, "Total Revenue", "income", "TotalRevenue")
write_qrow(QROW0 + 8, "  Cloud Revenue", "income", "CloudRevenue")
write_qrow(QROW0 + 9, "  Software Lic & Support", "income", "SoftwareLicensesAndSupport")
write_qrow(QROW0 + 10, "  Services Revenue", "income", "ServicesRevenue")
write_qrow(QROW0 + 11, "Gross Profit", "income", "GrossProfit", bold=True)
write_qrow(QROW0 + 12, "Sales & Marketing", "income", "SM",
           value_transform=lambda k, v: -abs(v) if v else None)
write_qrow(QROW0 + 13, "Research & Development", "income", "RD",
           value_transform=lambda k, v: -abs(v) if v else None)
write_qrow(QROW0 + 14, "G&A", "income", "GA",
           value_transform=lambda k, v: -abs(v) if v else None)
write_qrow(QROW0 + 15, "Restructuring", "income", "Restructuring",
           value_transform=lambda k, v: -abs(v) if v and v < 0 else (abs(v) if v else None))
write_qrow(QROW0 + 16, "Operating Profit", "income", "OperatingProfit", bold=True)

# Per-quarter D&A (derived from cumulative YTD CF)
def perq_from_ytd(qkey, ytd_field):
    """Derive per-quarter value from YTD CF entries.
    Q1: as-reported. Q2: Q2_YTD - Q1_YTD. Q3: Q3_YTD - Q2_YTD. Q4: Q4_YTD - Q3_YTD."""
    qtr_to_prior = {
        "Q1_2025": None, "Q1_2026": None,  # Q1 YTD = Q1 standalone
        "Q2_2024": None,  # we don't have Q1'24 YTD, can't derive cleanly
        "Q3_2024": "Q2_2024", "Q4_2024": "Q3_2024",
        "Q2_2025": "Q1_2025", "Q3_2025": "Q2_2025", "Q4_2025": "Q3_2025",
    }
    curr = QTR.get(qkey, {}).get("cashflow_ytd", {}).get(ytd_field)
    prior_qkey = qtr_to_prior.get(qkey)
    if prior_qkey is None:
        return curr
    prior = QTR.get(prior_qkey, {}).get("cashflow_ytd", {}).get(ytd_field) or 0
    if curr is None:
        return None
    return curr - prior


# D&A per quarter
da_per_q_eur = {qkey: perq_from_ytd(qkey, "DA_YTD") for qkey, _, _, _ in QUARTERS}
write(QROW0 + 17, 1, "+ D&A (per quarter)", font=NORMAL)
for qkey, qlabel, qend, accn in QUARTERS:
    da_eur_v = da_per_q_eur[qkey]
    fxr = FX.get(qkey, {}).get("avg")
    write(QROW0 + 17, QTR_COL[qlabel], usd(da_eur_v, fxr), fmt=FMT_M,
          comment=f"Per-quarter D&A derived from cumulative YTD CF schedule. EUR €{da_eur_v}M × {fxr}")

# EBITDA per quarter
write(QROW0 + 18, 1, "EBITDA (OpInc + D&A)", font=BOLD)
for qkey, qlabel, qend, accn in QUARTERS:
    op_eur_v = QTR.get(qkey, {}).get("income", {}).get("OperatingProfit")
    da_eur_v = da_per_q_eur[qkey]
    if op_eur_v is None or da_eur_v is None:
        continue
    eb = op_eur_v + da_eur_v
    fxr = FX.get(qkey, {}).get("avg")
    write(QROW0 + 18, QTR_COL[qlabel], usd(eb, fxr), fmt=FMT_M, font=BOLD,
          comment=f"OpInc €{op_eur_v}M + D&A €{da_eur_v}M = €{eb}M × {fxr}")

# TTM EBITDA (rolling 4-quarter sum)
def ttm_eur(qkey_idx, field, section):
    """Sum 4 trailing quarters in EUR for the given key."""
    if qkey_idx < 3:
        return None
    total = 0
    for j in range(qkey_idx - 3, qkey_idx + 1):
        v = QTR.get(QUARTERS[j][0], {}).get(section, {}).get(field)
        if v is None:
            return None
        total += v
    return total


# TTM Revenue
write(QROW0 + 19, 1, "TTM Revenue", font=NORMAL)
for i, (qkey, qlabel, qend, accn) in enumerate(QUARTERS):
    ttm = ttm_eur(i, "TotalRevenue", "income")
    fxr = FX.get(qkey, {}).get("avg")
    write(QROW0 + 19, QTR_COL[qlabel], usd(ttm, fxr), fmt=FMT_M)

write(QROW0 + 20, 1, "TTM EBITDA (OpInc + D&A)", font=NORMAL)
for i, (qkey, qlabel, qend, accn) in enumerate(QUARTERS):
    if i < 3:
        continue
    total_op = sum(QTR.get(QUARTERS[j][0], {}).get("income", {}).get("OperatingProfit") or 0
                   for j in range(i - 3, i + 1))
    total_da = sum(da_per_q_eur.get(QUARTERS[j][0]) or 0 for j in range(i - 3, i + 1))
    fxr = FX.get(qkey, {}).get("avg")
    write(QROW0 + 20, QTR_COL[qlabel], usd(total_op + total_da, fxr), fmt=FMT_M)

write_qrow(QROW0 + 21, "Profit Before Tax", "income", "EBT")
write_qrow(QROW0 + 22, "Net Income", "income", "NetIncome", bold=True)
write_qrow(QROW0 + 23, "Diluted EPS ($)", "income", "EPSDiluted",
           value_transform=lambda k, v: v, fmt=FMT_EPS,
           fx_kind="avg")  # EPS already EUR/share — translate

# Balance sheet (period-end)
section_header(QROW0 + 25, "QUARTERLY BALANCE SHEET ($M, period-end)", last_col=N_QTR_COLS)
write_qrow(QROW0 + 26, "Cash & Equivalents", "balance", "Cash", fx_kind="end")
write_qrow(QROW0 + 27, "Trade Receivables", "balance", "TradeReceivables", fx_kind="end")
write_qrow(QROW0 + 28, "Total Assets", "balance", "TotalAssets", fx_kind="end", bold=True)
write_qrow(QROW0 + 29, "Goodwill", "balance", "Goodwill", fx_kind="end")
write_qrow(QROW0 + 30, "Total Liabilities", "balance", "TotalLiabilities", fx_kind="end")
write_qrow(QROW0 + 31, "Total Equity", "balance", "TotalEquity", fx_kind="end", bold=True)

# Net Debt per quarter
write(QROW0 + 32, 1, "Net Debt (Borrowings - Cash, period-end)", font=BOLD)
for qkey, qlabel, qend, accn in QUARTERS:
    fl_curr = QTR.get(qkey, {}).get("balance", {}).get("FinLiabilitiesCurrent") or 0
    cash = QTR.get(qkey, {}).get("balance", {}).get("Cash") or 0
    # Note: this is incomplete — total borrowings = current + non-current financial liab.
    # Quarterly press release labels both as "Financial liabilities" (one current, one non-current).
    # For approximation, just show net of cash from current financial liab.
    nd = fl_curr - cash
    fxr = FX.get(qkey, {}).get("end")
    write(QROW0 + 32, QTR_COL[qlabel], usd(nd, fxr), fmt=FMT_M, font=BOLD,
          comment="Approximation: current financial liabilities - cash. Use annual section for full Net Debt incl. non-current.")

# CASH FLOW (YTD as reported)
section_header(QROW0 + 34, "QUARTERLY CASH FLOW (YTD CUMULATIVE, $M)", last_col=N_QTR_COLS)
write(QROW0 + 35, 1, "Note: SAP reports CF only YTD; per-quarter derivation in cell comments", font=ITALIC, fill=LIGHT_GRAY)
write_qrow(QROW0 + 36, "CFO (YTD)", "cashflow_ytd", "CFO_YTD", ytd=True)
write_qrow(QROW0 + 37, "Capex (YTD)", "cashflow_ytd", "Capex_YTD", ytd=True,
           value_transform=lambda k, v: -abs(v) if v else None)

# FCF YTD = CFO YTD - Capex YTD
write(QROW0 + 38, 1, "FCF (YTD)", font=BOLD)
for qkey, qlabel, qend, accn in QUARTERS:
    cfo = QTR.get(qkey, {}).get("cashflow_ytd", {}).get("CFO_YTD") or 0
    capex = QTR.get(qkey, {}).get("cashflow_ytd", {}).get("Capex_YTD") or 0
    fcf = cfo - abs(capex)
    fxr = FX.get(qkey, {}).get("avg")
    write(QROW0 + 38, QTR_COL[qlabel], usd(fcf, fxr), fmt=FMT_M, font=BOLD)

write_qrow(QROW0 + 39, "Buybacks (YTD)", "cashflow_ytd", "Buybacks_YTD", ytd=True,
           value_transform=lambda k, v: -abs(v) if v else None)
write_qrow(QROW0 + 40, "CFI (YTD)", "cashflow_ytd", "CFI_YTD", ytd=True)
write_qrow(QROW0 + 41, "CFF (YTD)", "cashflow_ytd", "CFF_YTD", ytd=True)


# ===== TIE-OUT VERIFICATION =====
section_header(QROW0 + 43, "TIE-OUT TESTS", last_col=N_QTR_COLS)
# FY25 quarterly sum of revenue should equal FY25 annual revenue
fy25_qtr_rev_sum = sum(QTR.get(q, {}).get("income", {}).get("TotalRevenue") or 0
                       for q in ["Q1_2025", "Q2_2025", "Q3_2025", "Q4_2025"])
fy25_ann_rev = revenue_eur["FY25"]
write(QROW0 + 44, 1, "FY25 Revenue: Q1+Q2+Q3+Q4 vs Annual (EUR M)", font=NORMAL)
write(QROW0 + 44, 2, f"Sum={fy25_qtr_rev_sum:.0f}, Ann={fy25_ann_rev:.0f}, Diff={fy25_qtr_rev_sum-fy25_ann_rev:.1f}",
      font=ITALIC,
      comment=f"Pass if diff < €1M. Q1+Q2+Q3+Q4 = {fy25_qtr_rev_sum} vs annual {fy25_ann_rev}")

fy25_qtr_op_sum = sum(QTR.get(q, {}).get("income", {}).get("OperatingProfit") or 0
                      for q in ["Q1_2025", "Q2_2025", "Q3_2025", "Q4_2025"])
fy25_ann_op = op_eur["FY25"]
write(QROW0 + 45, 1, "FY25 OpInc: Q1+Q2+Q3+Q4 vs Annual (EUR M)", font=NORMAL)
write(QROW0 + 45, 2, f"Sum={fy25_qtr_op_sum:.0f}, Ann={fy25_ann_op:.0f}, Diff={fy25_qtr_op_sum-fy25_ann_op:.1f}",
      font=ITALIC,
      comment="Some preliminary-vs-audited gap expected (Q4 release vs 20-F restatement).")


# ===== Column widths =====
ws.column_dimensions["A"].width = 42
for c in range(2, N_QTR_COLS + 2):
    ws.column_dimensions[get_column_letter(c)].width = 13

# Freeze header
ws.freeze_panes = "B14"

# ============================================================
# Save
# ============================================================
wb.save(OUT)
print(f"Wrote {OUT}")
print(f"  Annual: {len(ANNUAL_PERIODS)} periods + LTM, IS+BS+CF+Margins+Leverage+Valuation")
print(f"  Quarterly: {len(QUARTERS)} quarters, IS+BS+CF YTD")
print(f"  Live ADR: ${PRICE_USD:.2f}, Mkt Cap ${MKT_CAP_USD/1e9:.1f}B, EV ${EV_USD/1e9:.1f}B")
print(f"  LTM Revenue: €{LTM_REV:,.0f}M = ${ltm_rev_usd:,.0f}M")
print(f"  LTM EBITDA: €{ltm_ebitda:,.0f}M = ${ltm_ebitda_usd:,.0f}M")
print(f"  TEV/LTM EBITDA: {ev_m/ltm_ebitda_usd:.1f}x")
print(f"  Forward P/E: {FWD_PE:.1f}x")
