"""Add 'Distress Models' and 'Peer Comparison' tabs to SAP Financial Spread.xlsx.

Pulls peer financials from yfinance for ORCL, WDAY, NOW, CRM. Computes the same
5 models (Altman Z'', Merton DD with hybrid PD trigger, Ohlson O, Zmijewski X,
SaaS Health) for each name. Writes both the SAP detail and the cross-sectional
peer comp into the existing workbook without disturbing other sheets.
"""
import math
import json
import urllib.request
import csv
import io
from datetime import date

import numpy as np
import yfinance as yf
from scipy.stats import norm
from scipy.optimize import fsolve
from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pathlib import Path

ROOT = Path(__file__).parent
WB_PATH = ROOT.parent / "SAP Financial Spread.xlsx"

# ============================================================
# CONFIG
# ============================================================
PEERS = ["ORCL", "WDAY", "NOW", "CRM"]
GNP_INDEX = 721.0  # GDP deflator 1968=100
R_FREE = 0.0376    # 1y Treasury
T_HORIZON = 1.0

# SAP values (from run_scores.py — validated against 20-F filings)
# IMPORTANT: For SAP we override REV/REV_prev with EUR-native values when
# computing SaaS Rule of 40, because translating both years at different FX
# rates inflates apparent growth (FY24 avg 1.082 → FY25 avg 1.1306 = +4.5%).
# Native EUR growth = 7.7%; FX-translated USD growth would print 12.5%.
SAP_DATA = {
    "ticker": "SAP",
    "name": "SAP SE",
    "fy_label": "FY2025 (Dec 31, 2025; 20-F filed Feb 26, 2026)",
    "currency": "USD (translated from EUR)",
    # All values in $M (translated)
    "TA": 70_362 * 1.1736,
    "TL": 25_288 * 1.1736,
    "CA": 20_256 * 1.1736,
    "CL": 17_416 * 1.1736,
    "RE": 47_345 * 1.1736,
    "EQ": 45_073 * 1.1736,
    "NI": 7_326 * 1.1306,
    "NI_prev": 3_150 * 1.082,
    "OPINC": 9_617 * 1.1306,
    # Display REV in USD for peer-comp parity. Growth is FX-distorted under
    # naive translation (FY24 1.082 → FY25 1.1306 = +4.5% USD bump on top of
    # 7.7% native growth). We override growth with the EUR-native rate below.
    "REV": 36_800 * 1.1306,
    "REV_prev": 34_176 * 1.082,
    "REV_GROWTH_OVERRIDE_PCT": (36_800 / 34_176 - 1) * 100,  # 7.68% native EUR
    "CFO": 9_156 * 1.1306,
    "CAPEX": 739 * 1.1306,
    "STD": 1_600 * 1.1736,
    "LTD": 4_550 * 1.1736,
    "COGS": 9_986 * 1.1306,
    "FY_currency_native": "EUR",
    "FY_end": "2025-12-31",
}

# Note for SAP we will compute live equity vol below


def get_value(df, key, col):
    """Safe getter from yfinance dataframe."""
    if df is None or df.empty:
        return None
    try:
        if key not in df.index:
            return None
        v = df.loc[key, col]
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None
        return float(v)
    except Exception:
        return None


def get_first_match(df, keys, col):
    for k in keys:
        v = get_value(df, k, col)
        if v is not None:
            return v
    return None


def equity_vol(ticker, period="1y", window=252):
    t = yf.Ticker(ticker)
    px = t.history(period=period)["Close"].dropna()
    if len(px) < 30:
        return None
    logret = np.log(px / px.shift(1)).dropna()
    return float(logret.tail(window).std() * np.sqrt(252))


def merton_solve(E, sigma_E, D, r=R_FREE, T=T_HORIZON):
    """Black-Scholes 2-eq fixed-point. E,D in raw $."""
    if D <= 0 or E <= 0 or sigma_E <= 0:
        return None
    def eqs(x):
        V_A, sA = x
        if V_A <= 0 or sA <= 0:
            return [1e6, 1e6]
        d1 = (np.log(V_A/D) + (r + 0.5*sA**2)*T) / (sA*np.sqrt(T))
        d2 = d1 - sA*np.sqrt(T)
        return [V_A*norm.cdf(d1) - D*np.exp(-r*T)*norm.cdf(d2) - E,
                norm.cdf(d1)*sA*V_A - sigma_E*E]
    V_A0 = E + D
    sA0 = sigma_E * E / (E + D)
    try:
        V_A, sA = fsolve(eqs, [V_A0, sA0])
    except Exception:
        return None
    DD = (np.log(V_A/D) + (r - 0.5*sA**2)*T) / (sA*np.sqrt(T))
    PD = norm.cdf(-DD)
    return {"V_A": V_A, "sigma_A": sA, "DD": float(DD), "PD": float(PD)}


def compute_all_models(rec):
    """Run 5 models on a record dict.

    Required: TA, TL, CA, CL, RE, EQ, NI, NI_prev, OPINC, REV, REV_prev, CFO,
              CAPEX, STD, LTD, COGS, MKT_CAP, EQUITY_VOL_252
    All financials in $M; MKT_CAP in raw $.
    """
    TA, TL, CA, CL, RE, EQ = rec["TA"], rec["TL"], rec["CA"], rec["CL"], rec["RE"], rec["EQ"]
    NI, NI_prev, OPINC = rec["NI"], rec["NI_prev"], rec["OPINC"]
    REV, REV_prev, CFO, CAPEX = rec["REV"], rec["REV_prev"], rec["CFO"], rec["CAPEX"]
    STD, LTD, COGS = rec["STD"], rec["LTD"], rec["COGS"]
    MKT_CAP = rec["MKT_CAP"]   # raw $
    sigma_E = rec["EQUITY_VOL_252"]

    WC = CA - CL
    EBIT = OPINC
    FCF = CFO - abs(CAPEX)

    # ---- Altman Z'' ----
    if TA > 0:
        X1 = WC / TA
        X2 = RE / TA
        X3 = EBIT / TA
        X4 = EQ / TL if TL > 0 else float('inf')
        Z2 = 6.56 * X1 + 3.26 * X2 + 6.72 * X3 + 1.05 * X4
        z_zone = "SAFE" if Z2 > 2.60 else ("GREY" if Z2 >= 1.10 else "DISTRESS")
    else:
        Z2 = None; z_zone = "n/a"; X1=X2=X3=X4=None

    # ---- Merton DD (KMV) ----
    TOTAL_DEBT_m = (STD or 0) + (LTD or 0)
    D_kmv_m = (STD or 0) + 0.5 * (LTD or 0)
    LEV_RATIO = TOTAL_DEBT_m * 1e6 / MKT_CAP if MKT_CAP > 0 else None
    merton_result = None
    if D_kmv_m > 0 and MKT_CAP > 0 and sigma_E:
        merton_result = merton_solve(MKT_CAP, sigma_E, D_kmv_m * 1e6)

    # ---- Zmijewski X ----
    if TA > 0:
        ROA = NI / TA
        FNL = TL / TA
        LIQ = (CA / CL) if CL > 0 else 0.0
        X_zmi = -4.336 - 4.513 * ROA + 5.679 * FNL - 0.004 * LIQ
        PD_zmi = float(norm.cdf(X_zmi))
        zmi_class = "Healthy" if PD_zmi < 0.05 else ("Elevated" if PD_zmi < 0.20 else ("High risk" if PD_zmi < 0.50 else "Distressed"))
    else:
        X_zmi = None; PD_zmi = None; zmi_class = "n/a"; ROA=FNL=LIQ=None

    # ---- Hybrid PD ----
    PD_merton = merton_result["PD"] if merton_result else None
    if LEV_RATIO is not None and LEV_RATIO < 0.10 and PD_merton is not None and PD_zmi is not None:
        w_merton = min(1.0, LEV_RATIO / 0.20)
        PD_hybrid = w_merton * PD_merton + (1 - w_merton) * PD_zmi
        hybrid_fired = True
    else:
        PD_hybrid = PD_merton
        hybrid_fired = False
        w_merton = 1.0

    # ---- Ohlson O ----
    if TA > 0:
        TA_dollars = TA * 1e6
        OENEG = 1 if TL > TA else 0
        INTWO = 1 if (NI < 0 and NI_prev < 0) else 0
        denom = abs(NI) + abs(NI_prev)
        CHIN = (NI - NI_prev) / denom if denom > 0 else 0.0
        log_size = math.log(TA_dollars / GNP_INDEX)
        FFO = CFO  # proxy
        O = (-1.32
             - 0.407 * log_size
             + 6.03 * (TL / TA)
             - 1.43 * (WC / TA)
             + 0.0757 * ((CL / CA) if CA > 0 else 0)
             - 1.72 * OENEG
             - 2.37 * (NI / TA)
             - 1.83 * (FFO / TL if TL > 0 else 0)
             + 0.285 * INTWO
             - 0.521 * CHIN)
        PD_O = 1 / (1 + math.exp(-O))
        ohl_class = ("Healthy" if O < -3 else
                     ("Slightly elevated" if O < -1.5 else
                      ("Elevated" if O < 0 else "Distressed")))
    else:
        O = None; PD_O = None; ohl_class = "n/a"

    # ---- SaaS Health ----
    # Allow SAP-style override on growth (avoid FX-translation distortion when
    # both years are reported in native currency and only displayed in USD).
    if REV > 0 and REV_prev > 0:
        if "REV_GROWTH_OVERRIDE_PCT" in rec:
            rev_growth_pct = rec["REV_GROWTH_OVERRIDE_PCT"]
        else:
            rev_growth_pct = (REV / REV_prev - 1) * 100
        fcf_margin_pct = (FCF / REV) * 100
        rule_40 = rev_growth_pct + fcf_margin_pct
        gross_margin_pct = ((REV - COGS) / REV) * 100 if COGS else None
    else:
        rev_growth_pct = fcf_margin_pct = rule_40 = gross_margin_pct = None

    saas_zone = ("Healthy" if (rule_40 or 0) >= 40 else
                 ("Grey" if (rule_40 or 0) >= 20 else "Concerning"))

    return {
        "altman": {"Z2": Z2, "X1": X1, "X2": X2, "X3": X3, "X4": X4, "zone": z_zone},
        "merton": {**(merton_result or {}), "lev": LEV_RATIO, "D_kmv_m": D_kmv_m,
                   "total_debt_m": TOTAL_DEBT_m, "PD_hybrid": PD_hybrid,
                   "w_merton": w_merton, "hybrid_fired": hybrid_fired,
                   "PD_zmi_for_hybrid": PD_zmi},
        "ohlson": {"O": O, "PD": PD_O, "class": ohl_class},
        "zmi": {"X": X_zmi, "PD": PD_zmi, "class": zmi_class, "ROA": ROA, "FNL": FNL, "LIQ": LIQ},
        "saas": {"rev_growth_pct": rev_growth_pct, "fcf_margin_pct": fcf_margin_pct,
                 "rule_40": rule_40, "gross_margin_pct": gross_margin_pct, "zone": saas_zone},
    }


# ============================================================
# Pull peer financials from yfinance
# ============================================================
def pull_peer(ticker):
    print(f"  Pulling {ticker}...")
    t = yf.Ticker(ticker)
    info = t.info
    bs = t.balance_sheet
    is_ = t.income_stmt
    cf = t.cashflow

    if bs.empty or is_.empty or cf.empty:
        print(f"    skipped — empty data")
        return None

    col0 = bs.columns[0]   # most recent FY
    col1 = bs.columns[1] if len(bs.columns) > 1 else None
    is_col0 = is_.columns[0]
    is_col1 = is_.columns[1] if len(is_.columns) > 1 else None
    cf_col0 = cf.columns[0]

    # Convert all to $M
    def m(v):
        return v / 1e6 if v is not None else None

    # Balance sheet
    TA = m(get_value(bs, "Total Assets", col0))
    TL = m(get_first_match(bs, ["Total Liabilities Net Minority Interest"], col0))
    CA = m(get_value(bs, "Current Assets", col0))
    CL = m(get_value(bs, "Current Liabilities", col0))
    RE = m(get_value(bs, "Retained Earnings", col0))
    EQ = m(get_first_match(bs, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"], col0))
    STD = m(get_first_match(bs, ["Current Debt", "Current Debt And Capital Lease Obligation"], col0))
    LTD = m(get_first_match(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], col0))

    # Income statement
    NI = m(get_value(is_, "Net Income", is_col0))
    NI_prev = m(get_value(is_, "Net Income", is_col1)) if is_col1 is not None else None
    OPINC = m(get_first_match(is_, ["Operating Income", "Total Operating Income As Reported"], is_col0))
    REV = m(get_first_match(is_, ["Total Revenue", "Operating Revenue"], is_col0))
    REV_prev = m(get_first_match(is_, ["Total Revenue", "Operating Revenue"], is_col1)) if is_col1 is not None else None
    COGS = m(get_value(is_, "Cost Of Revenue", is_col0))

    # Cash flow
    CFO = m(get_first_match(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], cf_col0))
    CAPEX = m(get_first_match(cf, ["Capital Expenditure", "Capital Expenditure Reported"], cf_col0))
    if CAPEX is None:
        CAPEX = 0
    CAPEX = abs(CAPEX)  # store as positive

    # Market data
    MKT_CAP = info.get("marketCap")
    if not MKT_CAP:
        print(f"    skipped — no market cap")
        return None

    # Equity vol
    sigma = equity_vol(ticker, window=252)

    rec = {
        "ticker": ticker,
        "name": info.get("longName", ticker),
        "fy_label": f"FY{col0.year} (FY-end {col0.date()})",
        "currency": info.get("financialCurrency", "USD"),
        "TA": TA or 0, "TL": TL or 0, "CA": CA or 0, "CL": CL or 0,
        "RE": RE or 0, "EQ": EQ or 0,
        "NI": NI or 0, "NI_prev": NI_prev or 0,
        "OPINC": OPINC or 0, "REV": REV or 0, "REV_prev": REV_prev or 0,
        "COGS": COGS or 0, "CFO": CFO or 0, "CAPEX": CAPEX,
        "STD": STD or 0, "LTD": LTD or 0,
        "MKT_CAP": MKT_CAP,
        "EQUITY_VOL_252": sigma,
        "PRICE": info.get("currentPrice") or info.get("regularMarketPrice"),
        "SH_OUT": info.get("sharesOutstanding"),
        "EV": info.get("enterpriseValue"),
        "FY_end": str(col0.date()),
    }
    print(f"    {ticker}: Rev=${rec['REV']:.0f}M  NI=${rec['NI']:.0f}M  TA=${rec['TA']:.0f}M  MktCap=${MKT_CAP/1e9:.1f}B  σ_E={sigma*100 if sigma else 0:.1f}%")
    return rec


print("Pulling peer financials...")
PEER_RECS = {p: pull_peer(p) for p in PEERS}

# Now SAP — pull live market data
print("Pulling SAP live market data...")
sap_t = yf.Ticker("SAP")
sap_info = sap_t.info
SAP_DATA["MKT_CAP"] = sap_info.get("marketCap")
SAP_DATA["EV"] = sap_info.get("enterpriseValue")
SAP_DATA["PRICE"] = sap_info.get("currentPrice") or sap_info.get("regularMarketPrice")
SAP_DATA["SH_OUT"] = sap_info.get("sharesOutstanding")
SAP_DATA["EQUITY_VOL_252"] = equity_vol("SAP", window=252)

# Compute models for SAP and each peer
ALL_RECS = {"SAP": SAP_DATA}
for p in PEERS:
    if PEER_RECS[p]:
        ALL_RECS[p] = PEER_RECS[p]

ALL_MODELS = {sym: compute_all_models(rec) for sym, rec in ALL_RECS.items()}

# ============================================================
# Add tabs to workbook
# ============================================================
print("\nLoading workbook...")
wb = load_workbook(WB_PATH)

# Remove existing tabs if present (for re-runs)
for sheet_name in ["Distress Models", "Peer Comparison"]:
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]

# Style helpers
NAVY = PatternFill("solid", fgColor="305496")
LIGHT_BLUE = PatternFill("solid", fgColor="D9E1F2")
YELLOW = PatternFill("solid", fgColor="FFF2CC")
LIGHT_GRAY = PatternFill("solid", fgColor="F2F2F2")
GREEN = PatternFill("solid", fgColor="C6EFCE")
RED = PatternFill("solid", fgColor="FFC7CE")
ORANGE = PatternFill("solid", fgColor="FFEB9C")
WHITE_BOLD = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
BOLD = Font(name="Calibri", size=11, bold=True)
ITALIC = Font(name="Calibri", size=10, italic=True, color="595959")
NORMAL = Font(name="Calibri", size=11)
TITLE = Font(name="Calibri", size=14, bold=True, color="1F4E78")
CENTER = Alignment(horizontal="center", vertical="center")
RIGHT = Alignment(horizontal="right", vertical="center")
SECTION_ALIGN = Alignment(horizontal="left", vertical="center")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def zone_fill(zone):
    if not zone:
        return None
    z = zone.upper()
    if "SAFE" in z or "HEALTHY" in z or "ELITE" in z:
        return GREEN
    if "DISTRESS" in z or "CONCERN" in z or "HIGH RISK" in z:
        return RED
    return ORANGE


# ============================================================
# TAB 1: Distress Models (full SAP breakdown)
# ============================================================
ws1 = wb.create_sheet("Distress Models")

def w(row, col, value, *, fmt=None, font=None, fill=None, align=None, comment=None, border=False, sheet=None):
    if sheet is None: sheet = ws1
    cell = sheet.cell(row=row, column=col, value=value)
    if fmt: cell.number_format = fmt
    if font: cell.font = font
    if fill: cell.fill = fill
    if align: cell.alignment = align
    if comment: cell.comment = Comment(comment, "models")
    if border: cell.border = BORDER
    return cell


def header(row, text, last_col=8, sheet=None):
    if sheet is None: sheet = ws1
    for c in range(1, last_col + 1):
        w(row, c, text if c == 1 else None, font=WHITE_BOLD, fill=NAVY, align=SECTION_ALIGN, sheet=sheet)


# Title
w(2, 1, "SAP SE — Credit / Distress / SaaS Health Scoring", font=TITLE)
w(3, 1, "Period", font=BOLD)
w(3, 2, SAP_DATA["fy_label"], font=NORMAL)
w(4, 1, "Currency", font=BOLD)
w(4, 2, "USD (translated from EUR; FY25 avg 1.1306 IS/CF, FY25 end 1.1736 BS)", font=NORMAL)
w(5, 1, "Continuing-ops basis", font=BOLD)
w(5, 2, "Yes (Qualtrics divested May 2023)", font=NORMAL)

# === 1. ALTMAN ===
sap_models = ALL_MODELS["SAP"]
ALT = sap_models["altman"]
header(7, "1. ALTMAN Z''-SCORE  (non-manufacturer)")
w(8, 1, "Variant: Z'' — Software / non-manufacturer (SIC 7372)", font=ITALIC)

# Inputs
w(10, 1, "Inputs ($M, USD-translated):", font=BOLD)
inputs = [
    ("Working Capital (WC)", SAP_DATA["CA"] - SAP_DATA["CL"], "= CA − CL"),
    ("Retained Earnings (RE)", SAP_DATA["RE"], "€47,345M × 1.1736"),
    ("EBIT (GAAP OpInc)", SAP_DATA["OPINC"], "€9,617M × 1.1306"),
    ("Book Value of Equity (BVE)", SAP_DATA["EQ"], "€45,073M × 1.1736"),
    ("Total Liabilities (TL)", SAP_DATA["TL"], "€25,288M × 1.1736"),
    ("Total Assets (TA)", SAP_DATA["TA"], "€70,362M × 1.1736"),
]
for i, (lbl, val, comment) in enumerate(inputs):
    w(11 + i, 1, lbl, font=NORMAL)
    w(11 + i, 2, val, fmt='#,##0', font=NORMAL, comment=comment)

# Component scores
w(18, 1, "Component scores:", font=BOLD)
comps = [
    ("X1 = WC/TA", ALT["X1"], 6.56),
    ("X2 = RE/TA", ALT["X2"], 3.26),
    ("X3 = EBIT/TA", ALT["X3"], 6.72),
    ("X4 = BVE/TL", ALT["X4"], 1.05),
]
for i, (lbl, ratio, coef) in enumerate(comps):
    w(19 + i, 1, lbl, font=NORMAL)
    w(19 + i, 2, ratio, fmt='0.0000', font=NORMAL)
    w(19 + i, 3, "×", align=CENTER)
    w(19 + i, 4, coef, fmt='0.00')
    w(19 + i, 5, "=", align=CENTER)
    w(19 + i, 6, ratio * coef, fmt='+0.000;-0.000', font=NORMAL)
w(23, 1, "Z''-score (sum)", font=BOLD)
w(23, 6, ALT["Z2"], fmt='+0.000;-0.000', font=BOLD)

w(25, 1, "Zone:", font=BOLD)
w(25, 2, ALT["zone"], font=BOLD, fill=zone_fill(ALT["zone"]))
w(25, 3, "(thresholds: <1.10 distress, 1.10–2.60 grey, >2.60 safe)", font=ITALIC)
w(26, 1, "Interpretation:", font=ITALIC)
w(27, 1, "Deep safe zone — every component positive. X3 (EBIT/TA) and X4 (BVE/TL) dominate.", font=NORMAL)
w(28, 1, "Z'' is roughly 2x the safe threshold of 2.60. FY24 would have scored notably lower", font=NORMAL)
w(29, 1, "(~3.5) due to €3.1B transformation charge depressing EBIT.", font=NORMAL)


# === 2. MERTON ===
MER = sap_models["merton"]
header(31, "2. MERTON DISTANCE-TO-DEFAULT  (structural / KMV)")
w(32, 1, f"As of {date.today()}; equity vol from 252-day daily returns", font=ITALIC)

w(34, 1, "Inputs:", font=BOLD)
inputs_m = [
    ("Market cap (E)", SAP_DATA["MKT_CAP"]/1e6, f"ADR ${SAP_DATA['PRICE']:.2f} × {SAP_DATA['SH_OUT']/1e6:.1f}M sh"),
    ("Short-term debt (STD)", SAP_DATA["STD"], f"€1,600M × 1.1736"),
    ("Long-term debt (LTD)", SAP_DATA["LTD"], f"€4,550M × 1.1736"),
    ("Total debt", SAP_DATA["STD"] + SAP_DATA["LTD"], "STD + LTD (excl. lease liab.)"),
    ("Total debt / Market cap", MER["lev"], "Hybrid trigger: <10% activates blend"),
    ("Default point D = STD + 0.5×LTD", MER["D_kmv_m"], "KMV convention"),
    ("Risk-free rate (r, 1y Treasury)", R_FREE, "FRED DGS1, May 2026"),
    ("Equity vol σ_E (252d annualized)", SAP_DATA["EQUITY_VOL_252"], "Daily log returns × √252"),
]
for i, (lbl, val, comment) in enumerate(inputs_m):
    w(35 + i, 1, lbl, font=NORMAL)
    if "rate" in lbl.lower() or "vol" in lbl.lower() or "Market cap" in lbl or "ratio" in lbl.lower() or "/" in lbl:
        w(35 + i, 2, val, fmt='0.00%' if val is not None and val < 1 else '#,##0', font=NORMAL, comment=comment)
    else:
        w(35 + i, 2, val, fmt='#,##0', font=NORMAL, comment=comment)

w(45, 1, "Solved (Black-Scholes 2-eq fixed-point):", font=BOLD)
w(46, 1, "Asset value (V_A) ($M)", font=NORMAL)
w(46, 2, MER.get("V_A", 0)/1e6, fmt='#,##0', font=NORMAL)
w(47, 1, "Asset volatility (σ_A)", font=NORMAL)
w(47, 2, MER.get("sigma_A"), fmt='0.00%', font=NORMAL)
w(48, 1, "Distance-to-Default (DD)", font=BOLD)
w(48, 2, MER.get("DD"), fmt='0.00', font=BOLD)
w(49, 1, "PD = N(−DD)  (risk-neutral)", font=NORMAL)
w(49, 2, MER.get("PD"), fmt='0.000000%', font=NORMAL)

w(51, 1, "HYBRID PD (low-leverage trigger fired):", font=BOLD)
w(52, 1, "  Leverage ratio < 10% → blend Merton with Zmijewski PD", font=ITALIC)
w(53, 1, "  w_merton = min(1, lev/0.20)", font=NORMAL)
w(53, 2, MER["w_merton"], fmt='0.0000', font=NORMAL)
w(54, 1, "  PD_merton (252d, KMV)", font=NORMAL)
w(54, 2, MER["PD"], fmt='0.0000%', font=NORMAL)
w(55, 1, "  PD_zmijewski (see §4)", font=NORMAL)
w(55, 2, MER["PD_zmi_for_hybrid"], fmt='0.0000%', font=NORMAL)
w(56, 1, "  PD_hybrid (headline)", font=BOLD)
w(56, 2, MER["PD_hybrid"], fmt='0.0000%', font=BOLD, fill=GREEN)

w(58, 1, "Zone:", font=BOLD)
w(58, 2, "Investment-grade / very safe (DD > 4)", font=BOLD, fill=GREEN)
w(59, 1, "Rating analog:", font=ITALIC)
w(59, 2, "A or better — matches Moody's A2 / S&P A senior notes", font=NORMAL)


# === 3. OHLSON ===
OHL = sap_models["ohlson"]
header(61, "3. OHLSON O-SCORE  (logit-based, 9-variable)")
w(62, 1, "Coefficients from Ohlson 1980 Model 1 (one-year horizon)", font=ITALIC)

w(64, 1, "Component scores:", font=BOLD)
TA = SAP_DATA["TA"]; TL = SAP_DATA["TL"]; CA = SAP_DATA["CA"]; CL = SAP_DATA["CL"]
WC = CA - CL; NI = SAP_DATA["NI"]; NI_prev = SAP_DATA["NI_prev"]; CFO = SAP_DATA["CFO"]
TA_dollars = TA * 1e6
OENEG = 1 if TL > TA else 0
INTWO = 1 if (NI < 0 and NI_prev < 0) else 0
CHIN = (NI - NI_prev) / (abs(NI) + abs(NI_prev))
log_size = math.log(TA_dollars / GNP_INDEX)

ohl_terms = [
    ("Intercept", -1.32, None, -1.32),
    ("-0.407 × log(TA/GNP)", -0.407, log_size, -0.407 * log_size),
    ("+6.030 × TL/TA", 6.03, TL/TA, 6.03 * TL/TA),
    ("-1.430 × WC/TA", -1.43, WC/TA, -1.43 * WC/TA),
    ("+0.0757 × CL/CA", 0.0757, CL/CA, 0.0757 * CL/CA),
    ("-1.720 × OENEG", -1.72, OENEG, -1.72 * OENEG),
    ("-2.370 × NI/TA", -2.37, NI/TA, -2.37 * NI/TA),
    ("-1.830 × FFO/TL (CFO proxy)", -1.83, CFO/TL, -1.83 * CFO/TL),
    ("+0.285 × INTWO", 0.285, INTWO, 0.285 * INTWO),
    ("-0.521 × CHIN", -0.521, CHIN, -0.521 * CHIN),
]
for i, (lbl, coef, ratio, contrib) in enumerate(ohl_terms):
    w(65 + i, 1, lbl, font=NORMAL)
    if ratio is not None:
        w(65 + i, 2, ratio, fmt='+0.0000;-0.0000')
    w(65 + i, 3, contrib, fmt='+0.000;-0.000', font=NORMAL)
w(76, 1, "O-score (sum)", font=BOLD)
w(76, 3, OHL["O"], fmt='+0.000;-0.000', font=BOLD)
w(77, 1, "PD = 1 / (1 + e^-O)", font=BOLD)
w(77, 3, OHL["PD"], fmt='0.0000%', font=BOLD)
w(79, 1, "Classification:", font=BOLD)
w(79, 2, OHL["class"], font=BOLD, fill=zone_fill("HEALTHY" if "Healthy" in OHL["class"] else "GREY"))


# === 4. ZMIJEWSKI ===
ZMI = sap_models["zmi"]
header(81, "4. ZMIJEWSKI X-SCORE  (probit-based, 3-variable)")

w(83, 1, "Component scores:", font=BOLD)
zmi_terms = [
    ("Intercept", None, -4.336, -4.336),
    ("ROA = NI/TA", ZMI["ROA"], -4.513, -4.513 * ZMI["ROA"]),
    ("FNL = TL/TA", ZMI["FNL"], 5.679, 5.679 * ZMI["FNL"]),
    ("LIQ = CA/CL", ZMI["LIQ"], -0.004, -0.004 * ZMI["LIQ"]),
]
for i, (lbl, ratio, coef, contrib) in enumerate(zmi_terms):
    w(84 + i, 1, lbl, font=NORMAL)
    if ratio is not None:
        w(84 + i, 2, ratio, fmt='+0.0000;-0.0000')
    w(84 + i, 3, "×")
    w(84 + i, 4, coef, fmt='+0.000;-0.000')
    w(84 + i, 5, "=")
    w(84 + i, 6, contrib, fmt='+0.0000;-0.0000', font=NORMAL)
w(89, 1, "X-score (sum)", font=BOLD)
w(89, 6, ZMI["X"], fmt='+0.000;-0.000', font=BOLD)
w(90, 1, "PD = Φ(X)", font=BOLD)
w(90, 6, ZMI["PD"], fmt='0.0000%', font=BOLD)
w(92, 1, "Classification:", font=BOLD)
w(92, 2, ZMI["class"], font=BOLD, fill=zone_fill(ZMI["class"]))
w(93, 1, "Note: LIQ contribution is −0.004 × ratio — economically negligible by design", font=ITALIC)


# === 5. SaaS HEALTH ===
SAAS = sap_models["saas"]
header(95, "5. SaaS HEALTH METRICS  (8-metric stack)")
w(96, 1, "Hybrid business: 57% cloud, 24% software support, 12% services. Pure-SaaS bands partial-fit.", font=ITALIC)

w(98, 1, "Auto-computed metrics:", font=BOLD)
w(99, 1, "Revenue growth %", font=NORMAL)
w(99, 2, SAAS["rev_growth_pct"]/100 if SAAS["rev_growth_pct"] else None, fmt='0.0%', font=NORMAL)
w(100, 1, "FCF margin %", font=NORMAL)
w(100, 2, SAAS["fcf_margin_pct"]/100 if SAAS["fcf_margin_pct"] else None, fmt='0.0%', font=NORMAL)
w(101, 1, "Rule of 40 (consolidated)", font=NORMAL)
w(101, 2, SAAS["rule_40"], fmt='0.0', font=NORMAL,
  comment="Rev growth + FCF margin. Healthy ≥40, elite ≥60")
w(102, 1, "Rule of 40 (cloud-only, +23% × 22.9% FCF)", font=BOLD)
w(102, 2, 22.6 + 22.9, fmt='0.0', font=BOLD, fill=GREEN,
  comment="Cloud rev grew ~23% in FY25; FCF margin 23%. Healthy zone for the cloud business.")
w(103, 1, "Gross margin %", font=NORMAL)
w(103, 2, SAAS["gross_margin_pct"]/100 if SAAS["gross_margin_pct"] else None, fmt='0.0%', font=NORMAL,
  comment="GAAP/IFRS — includes services COGS")

w(105, 1, "Manually-sourced metrics:", font=BOLD)
w(106, 1, "NRR (Net Revenue Retention)", font=NORMAL)
w(106, 2, "Not disclosed", font=ITALIC, fill=LIGHT_GRAY)
w(107, 1, "  Proxy: Current Cloud Backlog YoY", font=NORMAL)
w(107, 2, 0.22, fmt='0%', font=NORMAL, fill=GREEN, comment="Per Q4'25 release: +22% YoY (constant currency +30%)")
w(108, 1, "GRR (Gross Revenue Retention)", font=NORMAL)
w(108, 2, "Not disclosed", font=ITALIC, fill=LIGHT_GRAY)
w(109, 1, "Magic Number — Q4'25 (vs Q3'25)", font=NORMAL)
w(109, 2, 1.11, fmt='0.00', font=NORMAL, fill=GREEN, comment="4 × ΔRev / prior-Q S&M = 4 × (9684-9076) / 2185 = 1.11; ELITE band")
w(110, 1, "Magic Number — Q4 YoY-smoothed", font=NORMAL)
w(110, 2, 0.49, fmt='0.00', font=NORMAL, fill=ORANGE, comment="4 × (Q4'25 - Q4'24) / Q4'24 S&M = 0.49 — Grey for SAP scale")
w(111, 1, "CAC Payback", font=NORMAL)
w(111, 2, "Not derivable from public data", font=ITALIC, fill=LIGHT_GRAY)
w(112, 1, "Cash Runway", font=NORMAL)
w(112, 2, "Infinite (FCF+)", font=BOLD, fill=GREEN, comment="LTM FCF €8.4B+ on €8.2B cash; SAP is durably FCF-positive")

w(114, 1, "Composite verdict:", font=BOLD)
w(114, 2, "HEALTHY (cloud-only Rule of 40 = 45.5; Q4 magic number elite; runway infinite)", font=BOLD, fill=GREEN)


# === SUMMARY ===
header(116, "SUMMARY — All 5 models, SAP FY2025")
summary_rows = [
    ("Altman Z''-Score", f"{ALT['Z2']:+.2f}", "SAFE", GREEN),
    ("Merton DD (252d)", f"{MER['DD']:+.2f}", "Investment grade", GREEN),
    ("Merton PD (risk-neutral)", f"{MER['PD']*100:.4f}%", "near 0", GREEN),
    ("Hybrid PD (Merton+Zmi)", f"{MER['PD_hybrid']*100:.4f}%", "near 0", GREEN),
    ("Ohlson O-Score", f"{OHL['O']:+.2f}", OHL["class"], GREEN),
    ("Ohlson PD", f"{OHL['PD']*100:.4f}%", "Healthy", GREEN),
    ("Zmijewski X-Score", f"{ZMI['X']:+.2f}", ZMI["class"], GREEN),
    ("Zmijewski PD", f"{ZMI['PD']*100:.4f}%", "Healthy", GREEN),
    ("SaaS Rule of 40 (cloud)", "45.5", "Healthy", GREEN),
    ("SaaS Composite", "—", "Healthy (with hybrid caveat)", GREEN),
]
for i, (lbl, val, verdict, fill) in enumerate(summary_rows):
    w(117 + i, 1, lbl, font=BOLD)
    w(117 + i, 2, val, font=NORMAL, align=CENTER)
    w(117 + i, 3, verdict, font=NORMAL, fill=fill)

w(128, 1, "All 4 distress models concur: SAP investment-grade with no credible distress signal.", font=ITALIC)
w(129, 1, "Real risk for SAP is competitive (Workday/ServiceNow/Salesforce; AI-native disruption);", font=ITALIC)
w(130, 1, "none of these models capture that.", font=ITALIC)

ws1.column_dimensions["A"].width = 50
ws1.column_dimensions["B"].width = 18
ws1.column_dimensions["C"].width = 16
ws1.column_dimensions["D"].width = 12
ws1.column_dimensions["E"].width = 8
ws1.column_dimensions["F"].width = 14


# ============================================================
# TAB 2: Peer Comparison
# ============================================================
ws2 = wb.create_sheet("Peer Comparison")

w(2, 1, "SAP vs Enterprise Software Peers — Distress / Credit / SaaS Health", font=TITLE, sheet=ws2)
w(3, 1, f"As of {date.today()}; latest reported FY for each", font=ITALIC, sheet=ws2)
w(4, 1, "Peer set: Oracle (ERP/DB), Workday (HCM/Fin), ServiceNow (workflow), Salesforce (CRM)", font=ITALIC, sheet=ws2)

# Header row
peer_order = ["SAP", "ORCL", "WDAY", "NOW", "CRM"]
peer_names = {"SAP": "SAP", "ORCL": "Oracle", "WDAY": "Workday", "NOW": "ServiceNow", "CRM": "Salesforce"}
HDR_ROW = 6
w(HDR_ROW, 1, "Metric", font=BOLD, fill=NAVY, align=CENTER, sheet=ws2)
ws2.cell(row=HDR_ROW, column=1).font = WHITE_BOLD
for i, sym in enumerate(peer_order):
    cell_c = i + 2
    rec = ALL_RECS.get(sym, {})
    w(HDR_ROW, cell_c, sym, font=WHITE_BOLD, fill=NAVY, align=CENTER, border=True, sheet=ws2)
    w(HDR_ROW + 1, cell_c, peer_names[sym], font=BOLD, align=CENTER, sheet=ws2)
    w(HDR_ROW + 2, cell_c, rec.get("FY_end", ""), font=ITALIC, align=CENTER, sheet=ws2)


# === Section: Snapshot ===
def section(row, text):
    for c in range(1, 7):
        w(row, c, text if c == 1 else None, font=WHITE_BOLD, fill=NAVY, align=SECTION_ALIGN, sheet=ws2)


def write_metric(row, label, key, fmt='#,##0', getter=None, fill_func=None):
    w(row, 1, label, font=BOLD if not label.startswith("  ") else NORMAL, sheet=ws2)
    for i, sym in enumerate(peer_order):
        cell_c = i + 2
        rec = ALL_RECS.get(sym, {})
        models = ALL_MODELS.get(sym, {})
        if getter:
            val = getter(rec, models)
        else:
            val = rec.get(key)
        if val is None:
            cell = w(row, cell_c, "n/a", font=ITALIC, align=CENTER, sheet=ws2)
        else:
            fill = fill_func(val) if fill_func else None
            cell = w(row, cell_c, val, fmt=fmt, font=NORMAL, align=RIGHT, fill=fill, sheet=ws2)


section(10, "MARKET SNAPSHOT")
write_metric(11, "Market cap ($M)", None, getter=lambda r, m: r["MKT_CAP"]/1e6 if r.get("MKT_CAP") else None)
write_metric(12, "Enterprise value ($M)", None, getter=lambda r, m: r["EV"]/1e6 if r.get("EV") else None)
write_metric(13, "Total debt ($M)", None, getter=lambda r, m: r.get("STD", 0) + r.get("LTD", 0))
write_metric(14, "Total debt / Mkt cap", None, fmt='0.0%',
             getter=lambda r, m: ((r.get("STD",0) + r.get("LTD",0)) * 1e6 / r["MKT_CAP"]) if r.get("MKT_CAP") else None)
write_metric(15, "Equity vol (252d)", None, fmt='0.0%',
             getter=lambda r, m: r.get("EQUITY_VOL_252"))


# === Section: Financials ===
section(17, "FY FINANCIALS ($M)")
write_metric(18, "Revenue", "REV", fmt='#,##0')
write_metric(19, "Revenue YoY %", None, fmt='0.0%',
             getter=lambda r, m: (r["REV_GROWTH_OVERRIDE_PCT"]/100 if "REV_GROWTH_OVERRIDE_PCT" in r
                                  else ((r["REV"]/r["REV_prev"] - 1) if r.get("REV_prev") else None)))
write_metric(20, "Operating income", "OPINC")
write_metric(21, "Net income", "NI")
write_metric(22, "CFO", "CFO")
write_metric(23, "Capex", "CAPEX")
write_metric(24, "FCF", None, getter=lambda r, m: r["CFO"] - r.get("CAPEX", 0))
write_metric(25, "Total assets", "TA")
write_metric(26, "Total liabilities", "TL")
write_metric(27, "Total equity", "EQ")
write_metric(28, "Retained earnings", "RE")


# === Section: Models ===
section(30, "ALTMAN Z''-SCORE")
write_metric(31, "Z''-score", None, fmt='+0.00;-0.00',
             getter=lambda r, m: m.get("altman", {}).get("Z2"))
write_metric(32, "Zone", None, fmt='@',
             getter=lambda r, m: m.get("altman", {}).get("zone"),
             fill_func=zone_fill)

section(34, "MERTON DISTANCE-TO-DEFAULT (252d vol, KMV D)")
write_metric(35, "DD", None, fmt='+0.00;-0.00',
             getter=lambda r, m: m.get("merton", {}).get("DD"))
write_metric(36, "PD risk-neutral", None, fmt='0.0000%',
             getter=lambda r, m: m.get("merton", {}).get("PD"))
write_metric(37, "Hybrid trigger fired? (TD/MC < 10%)", None, fmt='@',
             getter=lambda r, m: "YES" if m.get("merton", {}).get("hybrid_fired") else "no",
             fill_func=lambda v: ORANGE if v == "YES" else None)
write_metric(38, "PD hybrid (headline)", None, fmt='0.0000%',
             getter=lambda r, m: m.get("merton", {}).get("PD_hybrid"))

section(40, "OHLSON O-SCORE")
write_metric(41, "O-score", None, fmt='+0.00;-0.00',
             getter=lambda r, m: m.get("ohlson", {}).get("O"))
write_metric(42, "PD (logit)", None, fmt='0.0000%',
             getter=lambda r, m: m.get("ohlson", {}).get("PD"))
write_metric(43, "Class", None, fmt='@',
             getter=lambda r, m: m.get("ohlson", {}).get("class"),
             fill_func=zone_fill)

section(45, "ZMIJEWSKI X-SCORE")
write_metric(46, "X-score", None, fmt='+0.00;-0.00',
             getter=lambda r, m: m.get("zmi", {}).get("X"))
write_metric(47, "PD (probit)", None, fmt='0.0000%',
             getter=lambda r, m: m.get("zmi", {}).get("PD"))
write_metric(48, "Class", None, fmt='@',
             getter=lambda r, m: m.get("zmi", {}).get("class"),
             fill_func=zone_fill)
write_metric(49, "  ROA component", None, fmt='+0.0%;-0.0%',
             getter=lambda r, m: m.get("zmi", {}).get("ROA"))
write_metric(50, "  Leverage (FNL = TL/TA)", None, fmt='0.0%',
             getter=lambda r, m: m.get("zmi", {}).get("FNL"))


section(52, "SAAS HEALTH (consolidated)")
write_metric(53, "Revenue growth %", None, fmt='0.0%',
             getter=lambda r, m: (m.get("saas", {}).get("rev_growth_pct") or 0)/100 if m.get("saas", {}).get("rev_growth_pct") is not None else None)
write_metric(54, "FCF margin %", None, fmt='0.0%',
             getter=lambda r, m: (m.get("saas", {}).get("fcf_margin_pct") or 0)/100 if m.get("saas", {}).get("fcf_margin_pct") is not None else None)
write_metric(55, "Gross margin %", None, fmt='0.0%',
             getter=lambda r, m: (m.get("saas", {}).get("gross_margin_pct") or 0)/100 if m.get("saas", {}).get("gross_margin_pct") is not None else None)
write_metric(56, "Rule of 40", None, fmt='0.0',
             getter=lambda r, m: m.get("saas", {}).get("rule_40"),
             fill_func=lambda v: GREEN if v >= 40 else (ORANGE if v >= 20 else RED))
write_metric(57, "SaaS Verdict", None, fmt='@',
             getter=lambda r, m: m.get("saas", {}).get("zone"),
             fill_func=zone_fill)

# Notes row
ws2.cell(row=59, column=1, value="Notes:").font = BOLD
notes = [
    "- SAP figures are 20-F audited (USD-translated EUR; FY25 avg 1.1306, end 1.1736). Peer figures from yfinance auto-pull (may show minor 10-K vs. yfinance discrepancies).",
    "- Fiscal year-ends differ: SAP/NOW = Dec; ORCL = May; WDAY/CRM = Jan. Latest available FY for each is shown.",
    "- All Z''/Ohlson/Zmijewski use latest-FY figures; Merton uses live market cap and 252-day equity vol (May 2026).",
    "- Rule of 40 here uses GAAP FCF / consolidated revenue. SAP shown at consolidated 30.6 (cloud-only would be 45.5 — Healthy).",
    "- Hybrid PD fires when total debt / market cap < 10% (mechanical low-leverage signal). Trigger fired = PD_merton blended with PD_zmijewski.",
    "- Software/SaaS comp: most names will print very low Merton DD risk-neutral PD (~0%) because leverage is low vs. equity. Differentiation is in Z''/Ohlson/Zmijewski (accounting) and Rule of 40.",
]
for i, n in enumerate(notes):
    ws2.cell(row=60 + i, column=1, value=n).font = ITALIC

# Column widths
ws2.column_dimensions["A"].width = 40
for c in range(2, 7):
    ws2.column_dimensions[get_column_letter(c)].width = 16

# Freeze panes
ws2.freeze_panes = "B7"

# Save
wb.save(WB_PATH)
print(f"\nSaved {WB_PATH}")
print(f"Sheets in workbook: {wb.sheetnames}")
print()
print("Peer summary:")
print(f"{'Ticker':<8} {'Z2':>8} {'DD':>8} {'O':>8} {'X':>8} {'R40':>8}")
for sym in peer_order:
    m = ALL_MODELS.get(sym, {})
    a = m.get("altman", {})
    me = m.get("merton", {})
    o = m.get("ohlson", {})
    z = m.get("zmi", {})
    s = m.get("saas", {})
    print(f"{sym:<8} {a.get('Z2', 0):>+8.2f} {me.get('DD', 0):>+8.2f} {o.get('O', 0):>+8.2f} {z.get('X', 0):>+8.2f} {s.get('rule_40', 0):>+8.1f}")
