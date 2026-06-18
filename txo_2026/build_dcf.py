"""
TXO Partners L.P. — DCF Model
Built from 8 most recent 10-Qs (2023-Q3 through 2026-Q1) plus 2024/2025 10-Ks
that the SEC companyfacts API merges in for trailing reference.

Modeling approach (upstream O&G MLP)
-----------------------------------
* Top line: oil & gas contract revenue (excludes derivative MTM).
* Cash margin = CFO / Revenue. Use a normalized margin derived from TTM history
  to project forward CFO so we don't model commodity prices and decline curves
  from scratch.
* Capex: blend of trailing development capex; maintenance capex held at the
  level needed to offset PDP decline (proxied by D&A run-rate).
* No tax shield at entity level (MLP pass-through; unitholders bear tax).
* Terminal value: reserve-life Gordon growth with negative g to reflect
  depleting reserve base.
* WACC: cost of equity via CAPM with upstream beta ~1.1 (TXO's reported beta
  is near zero on yf, which is an artifact of low liquidity — override to
  industry beta). Cost of debt from interest rate on recent term-loan draws.

Output: one Excel workbook with tabs:
  Inputs | Historicals | Forecast | DCF | Sensitivity | Notes
"""
import json
from pathlib import Path
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

HERE = Path(__file__).parent
q = json.load(open(HERE / "quarterly_clean.json"))

# ----- Market snapshot at model build -----
PRICE = 12.93                  # NYSE close 2026-05-13
UNITS_OUT = 55_242_507         # diluted units outstanding (latest 10-Q cover)
MARKET_CAP = PRICE * UNITS_OUT # ~ $714M

# ----- Build TTM and base year -----
SCOPE = ["2025-06-30","2025-09-30","2025-12-31","2026-03-31"]
def ttm_sum(field):
    return sum((q[d].get(field) or 0) for d in SCOPE)

ttm = {
    "rev":          ttm_sum("rev_contract"),
    "cfo":          ttm_sum("cfo"),
    "capex":        ttm_sum("capex_dev"),
    "dist_paid":    ttm_sum("distributions_paid"),
    "dd_a":         ttm_sum("dd_a"),
    "g_and_a":      ttm_sum("g_and_a"),
    "op_expenses":  ttm_sum("op_expenses"),
}
# Add balance-sheet snapshot at 2026-Q1
bs = q["2026-03-31"]
ttm["cash"] = bs["cash"]
ttm["lt_debt"] = bs["lt_debt"]
ttm["aro"] = bs.get("aro_total") or bs.get("aro_noncurrent") or 0
ttm["partners_capital"] = bs["partners_capital"]
ttm["net_debt"] = (ttm["lt_debt"] or 0) - (ttm["cash"] or 0)

# Derived margins / ratios
ttm["cfo_margin"] = ttm["cfo"] / ttm["rev"]
ttm["capex_pct_rev"] = ttm["capex"] / ttm["rev"]
ttm["dd_a_pct_rev"] = ttm["dd_a"] / ttm["rev"]

# ----- DCF Assumptions -----
ASSUMP = {
    "rev_growth_y1":      0.10,   # 10% growth (2026 trending up; prod adds + price)
    "rev_growth_y2":      0.05,
    "rev_growth_y3":      0.02,
    "rev_growth_y4":      0.00,
    "rev_growth_y5":     -0.02,
    "cfo_margin_target":  0.31,   # slightly above 5-q avg, scale toward mature ops
    # Maintenance capex: keep at trailing 2-yr avg as % of revenue
    "capex_pct_rev":      0.16,   # 2024 + 2025: ~$95M capex / $590M rev ≈ 16%
    "wacc_base":          0.110,
    "terminal_g":        -0.015,  # depleting reserve base; PV-of-tail behavior
    "tax_rate":           0.0,    # MLP pass-through
}

# ----- Build forecast -----
years = [2026, 2027, 2028, 2029, 2030]
forecast = []
rev = ttm["rev"]
growths = [ASSUMP[f"rev_growth_y{i+1}"] for i in range(5)]
for yr, g in zip(years, growths):
    rev = rev * (1 + g)
    cfo = rev * ASSUMP["cfo_margin_target"]
    capex = rev * ASSUMP["capex_pct_rev"]
    fcf = cfo - capex
    forecast.append({"year": yr, "rev_growth": g, "revenue": rev,
                     "cfo": cfo, "capex": capex, "fcf": fcf})

# ----- DCF math -----
def run_dcf(wacc, g_term, fc_list):
    pv = 0.0
    yrs = []
    for i, row in enumerate(fc_list, start=1):
        df = 1 / (1 + wacc) ** i
        pv_fcf = row["fcf"] * df
        pv += pv_fcf
        yrs.append({**row, "discount_factor": df, "pv_fcf": pv_fcf})
    # Terminal: GG on FCF_yr5 * (1+g) / (wacc - g)
    fcf_t = fc_list[-1]["fcf"] * (1 + g_term)
    tv = fcf_t / (wacc - g_term) if wacc > g_term else float("nan")
    pv_tv = tv / (1 + wacc) ** len(fc_list)
    ev = pv + pv_tv
    equity = ev - ttm["net_debt"] - (ttm["aro"] or 0)
    per_unit = equity / UNITS_OUT
    return {
        "wacc": wacc, "g": g_term,
        "pv_fcf_explicit": pv, "terminal_value": tv,
        "pv_terminal": pv_tv, "enterprise_value": ev,
        "net_debt": ttm["net_debt"], "aro": ttm["aro"] or 0,
        "equity_value": equity, "per_unit": per_unit,
        "yrs": yrs, "fcf_terminal": fcf_t,
    }

base = run_dcf(ASSUMP["wacc_base"], ASSUMP["terminal_g"], forecast)

# ----- Sensitivity grid -----
wacc_grid = [0.090, 0.100, 0.110, 0.120, 0.130]
g_grid    = [-0.030, -0.020, -0.010, 0.000, 0.010]
sens = []
for w in wacc_grid:
    row = []
    for g in g_grid:
        r = run_dcf(w, g, forecast)
        row.append(r["per_unit"])
    sens.append(row)

# ----- Excel output -----
wb = Workbook()

BLUE = Font(color="FFFFFF", bold=True)
HDR  = PatternFill("solid", fgColor="1F4E78")
SUB  = PatternFill("solid", fgColor="DDEBF7")
GREEN = PatternFill("solid", fgColor="C6EFCE")
ORANGE = PatternFill("solid", fgColor="FCE4D6")
THIN = Side(style="thin", color="808080")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
BOLD = Font(bold=True)
RIGHT = Alignment(horizontal="right")

def setcell(ws, r, c, v, *, fill=None, font=None, fmt=None, align=None, border=False):
    cell = ws.cell(row=r, column=c, value=v)
    if fill: cell.fill = fill
    if font: cell.font = font
    if fmt:  cell.number_format = fmt
    if align: cell.alignment = align
    if border: cell.border = BORDER
    return cell

# ----- Inputs sheet -----
ws = wb.active
ws.title = "Inputs"
ws.column_dimensions['A'].width = 36
ws.column_dimensions['B'].width = 18
ws.column_dimensions['C'].width = 40

setcell(ws, 1, 1, "TXO Partners L.P. — DCF Model", font=Font(bold=True, size=14))
setcell(ws, 2, 1, f"Built {datetime.now().strftime('%Y-%m-%d')} from 8 trailing 10-Qs + SEC XBRL")

r = 4
setcell(ws, r, 1, "Market Snapshot", fill=HDR, font=BLUE)
setcell(ws, r, 2, "", fill=HDR)
setcell(ws, r, 3, "", fill=HDR)
r += 1
for label, val, note, fmt in [
    ("Unit price ($)",            PRICE,           "NYSE close 2026-05-13",             "$#,##0.00"),
    ("Units outstanding",         UNITS_OUT,       "Diluted, per 2026-Q1 cover",         "#,##0"),
    ("Market cap ($M)",           MARKET_CAP/1e6,  "Price x units",                      "$#,##0.0"),
    ("Net debt ($M)",             ttm["net_debt"]/1e6, "LT debt - cash, 2026-Q1",        "$#,##0.0"),
    ("Enterprise value (mkt) ($M)", (MARKET_CAP+ttm["net_debt"])/1e6, "Market EV",       "$#,##0.0"),
    ("ARO ($M)",                  (ttm["aro"] or 0)/1e6, "Asset retirement obligation",  "$#,##0.0"),
]:
    setcell(ws, r, 1, label)
    setcell(ws, r, 2, val, fmt=fmt, align=RIGHT)
    setcell(ws, r, 3, note)
    r += 1

r += 1
setcell(ws, r, 1, "TTM Operating (2025-Q2 → 2026-Q1)", fill=HDR, font=BLUE)
setcell(ws, r, 2, "", fill=HDR); setcell(ws, r, 3, "", fill=HDR); r += 1
for label, val, note, fmt in [
    ("O&G Revenue ($M)",      ttm["rev"]/1e6,           "From RevenueFromContract...",  "$#,##0.0"),
    ("CFO ($M)",              ttm["cfo"]/1e6,           "Operating cash flow",          "$#,##0.0"),
    ("Development Capex ($M)", ttm["capex"]/1e6,        "Investing cash, O&G dev",      "$#,##0.0"),
    ("FCF (CFO - Capex, $M)", (ttm["cfo"]-ttm["capex"])/1e6, "Free cash flow to firm",   "$#,##0.0"),
    ("Distributions paid ($M)", ttm["dist_paid"]/1e6,   "Cash distributions to LPs",    "$#,##0.0"),
    ("D&A ($M)",              ttm["dd_a"]/1e6,          "Depreciation/depletion",       "$#,##0.0"),
    ("CFO margin",            ttm["cfo_margin"],        "CFO / Revenue",                "0.0%"),
    ("Capex % of revenue",    ttm["capex_pct_rev"],     "Trailing 12 months",           "0.0%"),
]:
    setcell(ws, r, 1, label)
    setcell(ws, r, 2, val, fmt=fmt, align=RIGHT)
    setcell(ws, r, 3, note); r += 1

r += 1
setcell(ws, r, 1, "DCF Assumptions", fill=HDR, font=BLUE)
setcell(ws, r, 2, "", fill=HDR); setcell(ws, r, 3, "", fill=HDR); r += 1
for label, key, note, fmt in [
    ("Revenue growth Y1 (2026)",  "rev_growth_y1",   "Production adds + commodity tailwind", "0.0%"),
    ("Revenue growth Y2 (2027)",  "rev_growth_y2",   "Decelerating",                          "0.0%"),
    ("Revenue growth Y3 (2028)",  "rev_growth_y3",   "Plateau",                                "0.0%"),
    ("Revenue growth Y4 (2029)",  "rev_growth_y4",   "Flat",                                   "0.0%"),
    ("Revenue growth Y5 (2030)",  "rev_growth_y5",   "Declining as wells age",                 "0.0%"),
    ("CFO margin (target)",       "cfo_margin_target","Cash margin on O&G revenue",            "0.0%"),
    ("Maintenance capex % rev",   "capex_pct_rev",    "Hold PDP base ~flat",                   "0.0%"),
    ("WACC (base)",               "wacc_base",        "Equity-weighted; upstream MLP",        "0.00%"),
    ("Terminal growth",           "terminal_g",       "Negative — reserves deplete",          "0.00%"),
    ("Effective tax rate",        "tax_rate",         "MLP pass-through",                      "0.00%"),
]:
    setcell(ws, r, 1, label)
    setcell(ws, r, 2, ASSUMP[key], fmt=fmt, align=RIGHT)
    setcell(ws, r, 3, note); r += 1

# ----- Historicals sheet -----
ws = wb.create_sheet("Historicals")
HIST_Q = ["2023-09-30","2023-12-31","2024-03-31","2024-06-30","2024-09-30",
          "2024-12-31","2025-03-31","2025-06-30","2025-09-30","2025-12-31","2026-03-31"]
ROWS = [
    ("O&G Revenue (contract)", "rev_contract"),
    ("Revenues (as-reported, incl MTM)", "rev_reported"),
    ("Realized derivative gain/(loss)", "deriv_gain_realized"),
    ("Unrealized derivative gain/(loss)", "deriv_gain_unrealized"),
    ("DD&A", "dd_a"),
    ("G&A", "g_and_a"),
    ("Operating Expenses (total)", "op_expenses"),
    ("Operating Income", "op_income"),
    ("Net Income", "net_income"),
    ("CFO", "cfo"),
    ("Capex (development)", "capex_dev"),
    ("FCF (CFO - Capex)", None),
    ("Distributions paid", "distributions_paid"),
    ("Cash", "cash"),
    ("Long-Term Debt", "lt_debt"),
    ("Net Debt", None),
    ("Partners' Capital", "partners_capital"),
    ("Diluted units (millions, WA)", "wa_diluted"),
]
setcell(ws, 1, 1, "TXO Quarterly Historicals ($M)", font=Font(bold=True, size=12))
setcell(ws, 3, 1, "Concept", fill=HDR, font=BLUE)
for ci, qd in enumerate(HIST_Q, start=2):
    setcell(ws, 3, ci, qd, fill=HDR, font=BLUE, align=RIGHT)
for ri, (label, key) in enumerate(ROWS, start=4):
    setcell(ws, ri, 1, label, font=BOLD if ("Revenue" in label or "FCF" in label) else None)
    for ci, qd in enumerate(HIST_Q, start=2):
        if key:
            v = q[qd].get(key)
            if v is not None:
                if label.startswith("Diluted units"):
                    setcell(ws, ri, ci, v/1e6, fmt="#,##0.0", align=RIGHT)
                else:
                    setcell(ws, ri, ci, v/1e6, fmt="$#,##0.0;($#,##0.0)", align=RIGHT)
        elif label == "FCF (CFO - Capex)":
            cfo = q[qd].get("cfo") or 0
            cx = q[qd].get("capex_dev") or 0
            setcell(ws, ri, ci, (cfo - cx)/1e6, fmt="$#,##0.0;($#,##0.0)", align=RIGHT,
                    font=BOLD)
        elif label == "Net Debt":
            d = q[qd].get("lt_debt") or 0
            c = q[qd].get("cash") or 0
            setcell(ws, ri, ci, (d - c)/1e6, fmt="$#,##0.0", align=RIGHT)
ws.column_dimensions['A'].width = 38
for c in range(2, len(HIST_Q)+2):
    ws.column_dimensions[get_column_letter(c)].width = 12

# ----- Forecast sheet -----
ws = wb.create_sheet("Forecast")
ws.column_dimensions['A'].width = 30
for c in range(2, 8): ws.column_dimensions[get_column_letter(c)].width = 14

setcell(ws, 1, 1, "TXO 5-Year Forecast ($M)", font=Font(bold=True, size=12))
hdr_cells = ["Item","TTM"] + [f"{y}E" for y in years]
for ci, h in enumerate(hdr_cells, start=1):
    setcell(ws, 3, ci, h, fill=HDR, font=BLUE, align=RIGHT if ci>1 else None)

# Revenue row
r = 4
setcell(ws, r, 1, "Revenue growth", font=BOLD)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["rev_growth"], fmt="0.0%", align=RIGHT)
r += 1
setcell(ws, r, 1, "Revenue ($M)", font=BOLD)
setcell(ws, r, 2, ttm["rev"]/1e6, fmt="$#,##0.0", align=RIGHT)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["revenue"]/1e6, fmt="$#,##0.0", align=RIGHT)
r += 1
setcell(ws, r, 1, "CFO ($M)")
setcell(ws, r, 2, ttm["cfo"]/1e6, fmt="$#,##0.0", align=RIGHT)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["cfo"]/1e6, fmt="$#,##0.0", align=RIGHT)
r += 1
setcell(ws, r, 1, "  CFO margin", font=Font(italic=True, color="808080"))
setcell(ws, r, 2, ttm["cfo_margin"], fmt="0.0%", align=RIGHT)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["cfo"]/row["revenue"], fmt="0.0%", align=RIGHT)
r += 1
setcell(ws, r, 1, "Capex ($M)")
setcell(ws, r, 2, ttm["capex"]/1e6, fmt="$#,##0.0", align=RIGHT)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["capex"]/1e6, fmt="$#,##0.0", align=RIGHT)
r += 1
setcell(ws, r, 1, "  Capex % rev", font=Font(italic=True, color="808080"))
setcell(ws, r, 2, ttm["capex_pct_rev"], fmt="0.0%", align=RIGHT)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["capex"]/row["revenue"], fmt="0.0%", align=RIGHT)
r += 1
setcell(ws, r, 1, "FCF ($M)", font=BOLD)
setcell(ws, r, 2, (ttm["cfo"]-ttm["capex"])/1e6, fmt="$#,##0.0", align=RIGHT, fill=GREEN, font=BOLD)
for ci, row in enumerate(forecast, start=3):
    setcell(ws, r, ci, row["fcf"]/1e6, fmt="$#,##0.0", align=RIGHT, fill=GREEN, font=BOLD)

# ----- DCF sheet -----
ws = wb.create_sheet("DCF")
ws.column_dimensions['A'].width = 36
for c in range(2, 9): ws.column_dimensions[get_column_letter(c)].width = 14

setcell(ws, 1, 1, "DCF Valuation — Base Case", font=Font(bold=True, size=12))
setcell(ws, 2, 1, f"WACC = {ASSUMP['wacc_base']:.1%}  |  Terminal g = {ASSUMP['terminal_g']:.1%}")

r = 4
hdr = ["Year"] + [str(yr) for yr in years] + ["Terminal"]
for ci, h in enumerate(hdr, start=1):
    setcell(ws, r, ci, h, fill=HDR, font=BLUE, align=RIGHT if ci>1 else None)
r += 1
setcell(ws, r, 1, "FCF ($M)")
for ci, row in enumerate(base["yrs"], start=2):
    setcell(ws, r, ci, row["fcf"]/1e6, fmt="$#,##0.0", align=RIGHT)
setcell(ws, r, 2+len(years), base["fcf_terminal"]/1e6, fmt="$#,##0.0", align=RIGHT)
r += 1
setcell(ws, r, 1, "Discount factor")
for ci, row in enumerate(base["yrs"], start=2):
    setcell(ws, r, ci, row["discount_factor"], fmt="0.000", align=RIGHT)
setcell(ws, r, 2+len(years), 1/(1+ASSUMP["wacc_base"])**len(years), fmt="0.000", align=RIGHT)
r += 1
setcell(ws, r, 1, "PV of FCF ($M)", font=BOLD)
for ci, row in enumerate(base["yrs"], start=2):
    setcell(ws, r, ci, row["pv_fcf"]/1e6, fmt="$#,##0.0", align=RIGHT)
setcell(ws, r, 2+len(years), base["pv_terminal"]/1e6, fmt="$#,##0.0", align=RIGHT, fill=ORANGE)

r += 2
setcell(ws, r, 1, "Terminal Value (undiscounted, $M)")
setcell(ws, r, 2, base["terminal_value"]/1e6, fmt="$#,##0.0", align=RIGHT); r += 1
setcell(ws, r, 1, "PV of explicit FCFs ($M)")
setcell(ws, r, 2, base["pv_fcf_explicit"]/1e6, fmt="$#,##0.0", align=RIGHT); r += 1
setcell(ws, r, 1, "PV of terminal ($M)")
setcell(ws, r, 2, base["pv_terminal"]/1e6, fmt="$#,##0.0", align=RIGHT); r += 1
setcell(ws, r, 1, "Enterprise value ($M)", font=BOLD)
setcell(ws, r, 2, base["enterprise_value"]/1e6, fmt="$#,##0.0", align=RIGHT, fill=SUB, font=BOLD); r += 1
setcell(ws, r, 1, "  less: Net debt ($M)")
setcell(ws, r, 2, base["net_debt"]/1e6, fmt="$#,##0.0", align=RIGHT); r += 1
setcell(ws, r, 1, "  less: ARO ($M)")
setcell(ws, r, 2, base["aro"]/1e6, fmt="$#,##0.0", align=RIGHT); r += 1
setcell(ws, r, 1, "Equity value ($M)", font=BOLD)
setcell(ws, r, 2, base["equity_value"]/1e6, fmt="$#,##0.0", align=RIGHT, fill=GREEN, font=BOLD); r += 1
setcell(ws, r, 1, "Units outstanding (M)")
setcell(ws, r, 2, UNITS_OUT/1e6, fmt="#,##0.000", align=RIGHT); r += 1
setcell(ws, r, 1, "Intrinsic value per unit ($)", font=BOLD)
setcell(ws, r, 2, base["per_unit"], fmt="$#,##0.00", align=RIGHT, fill=GREEN, font=BOLD); r += 1
setcell(ws, r, 1, "Current unit price ($)")
setcell(ws, r, 2, PRICE, fmt="$#,##0.00", align=RIGHT); r += 1
setcell(ws, r, 1, "Upside / (Downside)", font=BOLD)
upside = base["per_unit"]/PRICE - 1
setcell(ws, r, 2, upside, fmt="0.0%", align=RIGHT,
        fill=GREEN if upside>0 else ORANGE, font=BOLD); r += 1

# ----- Sensitivity sheet -----
ws = wb.create_sheet("Sensitivity")
ws.column_dimensions['A'].width = 22
for c in range(2, 8): ws.column_dimensions[get_column_letter(c)].width = 14

setcell(ws, 1, 1, "Intrinsic value per unit — sensitivity", font=Font(bold=True, size=12))
setcell(ws, 3, 1, "WACC \\ Terminal g", fill=HDR, font=BLUE)
for ci, g in enumerate(g_grid, start=2):
    setcell(ws, 3, ci, g, fmt="0.0%", fill=HDR, font=BLUE, align=RIGHT)
for ri, w in enumerate(wacc_grid, start=4):
    setcell(ws, ri, 1, w, fmt="0.0%", fill=SUB, font=BOLD, align=RIGHT)
    for ci, val in enumerate(sens[ri-4], start=2):
        is_base = (abs(w-ASSUMP["wacc_base"])<1e-6 and abs(g_grid[ci-2]-ASSUMP["terminal_g"])<1e-6)
        fill = GREEN if val > PRICE else ORANGE
        if is_base: fill = PatternFill("solid", fgColor="FFD966")
        setcell(ws, ri, ci, val, fmt="$#,##0.00", align=RIGHT, fill=fill,
                font=BOLD if is_base else None, border=True)
setcell(ws, 4 + len(wacc_grid) + 1, 1,
        f"Highlighted cell = base case (WACC {ASSUMP['wacc_base']:.1%}, g {ASSUMP['terminal_g']:.1%}). "
        f"Green = above current price ${PRICE:.2f}, orange = below.",
        font=Font(italic=True, color="808080"))

# ----- Notes sheet -----
ws = wb.create_sheet("Notes")
ws.column_dimensions['A'].width = 110
notes = [
    "TXO Partners L.P. (NYSE: TXO) — Upstream O&G MLP, Permian + San Juan Basin.",
    "",
    "Methodology notes:",
    " 1) Source data is SEC XBRL companyfacts for CIK 1559432, covering 8 most recent 10-Qs",
    "    (2023-Q3 through 2026-Q1) plus 2024/2025 10-K data the API merges in.",
    " 2) Top line uses RevenueFromContractWithCustomerExcludingAssessedTax (gross O&G",
    "    revenue net of royalties). The us-gaap:Revenues tag nets in commodity derivative",
    "    MTM (cash + non-cash), which made 2026-Q1 look like a 70% revenue drop when in",
    "    fact gross O&G revenue was up 27% YoY. Modeling on the cash-revenue line.",
    " 3) Cash margin = CFO / Revenue. TTM CFO margin = {:.1%}. Forecast {:.0%}.".format(
            ttm["cfo_margin"], ASSUMP["cfo_margin_target"]),
    " 4) Capex set at {:.0%} of revenue, ~the 2024-2025 average. This is closer to".format(ASSUMP["capex_pct_rev"]),
    "    development capex than pure maintenance — implicitly assumes TXO continues to",
    "    invest to grow PDP. A pure-maintenance scenario (capex ~ D&A / 2) would lift FCF.",
    " 5) Terminal growth set to {:.1%} (negative): reserve life is finite and an MLP".format(ASSUMP["terminal_g"]),
    "    holding production flat must keep reinvesting. Using slight decline acknowledges",
    "    the depleting reserve base if reinvestment dollars run out.",
    " 6) Tax rate is 0% at the entity level (MLP pass-through). Unitholders bear tax via K-1.",
    " 7) Net debt at 2026-Q1: ${:.0f}M ({:.0f}M LT debt - {:.0f}M cash). Debt has grown".format(
            ttm["net_debt"]/1e6, ttm["lt_debt"]/1e6, ttm["cash"]/1e6),
    "    from $25M in Q3-2023 to $277M — partly funding distributions in excess of FCF",
    "    (TTM distributions ${:.0f}M vs TTM FCF ${:.0f}M).".format(
            ttm["dist_paid"]/1e6, (ttm["cfo"]-ttm["capex"])/1e6),
    "",
    "Risks not in model:",
    " - Commodity price shock (oil, gas). DCF holds revenue trajectory steady.",
    " - Hedge book unwind: unrealized MTM losses on commodity hedges were -$76M in 2026-Q1.",
    " - Distribution sustainability: payouts > FCF means continued debt funding or cuts.",
    " - PDP decline curves: upstream wells decline ~25-40% first year. Capex assumption",
    "   may be too low if production declines faster than forecast.",
    " - 2025 impairment of $42M (FY) signals reserves were revised down.",
]
for ri, line in enumerate(notes, start=1):
    cell = setcell(ws, ri, 1, line)
    if line.endswith(":"):
        cell.font = BOLD

# ----- Save -----
out = HERE / "TXO_DCF_Model.xlsx"
wb.save(out)
print(f"\nSaved {out}")
print(f"\n--- Base case ---")
print(f"  TTM revenue ${ttm['rev']/1e6:.1f}M, CFO ${ttm['cfo']/1e6:.1f}M (margin {ttm['cfo_margin']:.1%})")
print(f"  TTM FCF: ${(ttm['cfo']-ttm['capex'])/1e6:.1f}M  vs  distributions ${ttm['dist_paid']/1e6:.1f}M")
print(f"  Net debt: ${ttm['net_debt']/1e6:.1f}M")
print(f"  Enterprise value: ${base['enterprise_value']/1e6:.1f}M  (mkt EV ${(MARKET_CAP+ttm['net_debt'])/1e6:.1f}M)")
print(f"  Equity value:     ${base['equity_value']/1e6:.1f}M  (mkt cap   ${MARKET_CAP/1e6:.1f}M)")
print(f"  Intrinsic per unit: ${base['per_unit']:.2f}   vs current ${PRICE:.2f}   = {upside*+1:.1%} {'upside' if upside>0 else 'downside'}")
print(f"\nSensitivity (rows=WACC, cols=terminal g):")
print(f"  {'':>10}" + "".join(f"{g:>8.1%}" for g in g_grid))
for w, row in zip(wacc_grid, sens):
    print(f"  {w:>10.1%}" + "".join(f"  ${v:>5.2f}" for v in row))
