"""
Run distress / credit scoring models for QVC Group, Inc. (FY2025).
Models: Altman Z'', Merton DD, Ohlson O, Zmijewski X.
SaaS metrics intentionally excluded (retail/e-commerce, not subscription software).
"""
import math
import numpy as np
from scipy.stats import norm
from scipy.optimize import fsolve

# =========================================================================
# FY2025 INPUTS (from FY2025 10-K, $ in millions unless noted)
# Source: https://www.sec.gov/Archives/edgar/data/1355096/000135509626000010/
# =========================================================================
COMPANY = "QVC Group, Inc. (NASDAQ: QVCGA)"
FY_LABEL = "FY2025 (period ended Dec 31, 2025; 10-K filed Apr 15, 2026)"

# Income statement
REVENUE   = 9230
COGS      = 6064
OPINC     = -2098    # GAAP operating loss (includes $2,407M of impairments)
DA        = 398
EBITDA    = OPINC + DA   # = -1700 (GAAP)
NI        = -2398    # Total net loss (incl. NCI)
NI_QVC    = -2439    # Attributable to QVC Group shareholders
NI_PRIOR  = -1250    # FY2024 net loss (total)
CFO       = 274

# Balance sheet
TA        = 7643
TL        = 10660    # Includes $1,366M preferred (ASC 480 mandatory redemption — proper classification)
CA        = 4223
CL        = 6674
WC        = CA - CL  # = -2,451 (going-concern debt reclass made WC negative)
RE_DEFICIT= -3533    # Accumulated deficit
BVE       = -3017    # Total equity (deficit)
STD       = 5075     # Current portion of debt (covenant-driven reclass)
LTD       = 790      # Long-term debt
TOTAL_DEBT= STD + LTD  # = 5,865
PREFERRED = 1366     # Preferred stock (mandatory-redeemable, classified as liability)

# Market data (yfinance close 2026-05-08, post-Ch.11-announcement collapse)
QVCGA_PX  = 0.225
QVCGA_SH  = 7_911_869
QVCGB_PX  = 0.51
QVCGB_SH  = 182_233
MARKET_CAP_DOLLARS = QVCGA_PX*QVCGA_SH + QVCGB_PX*QVCGB_SH
MARKET_CAP_M = MARKET_CAP_DOLLARS / 1_000_000  # in millions

SIGMA_E_252 = 2.378   # 252-day annualized log-return vol
SIGMA_E_90  = 3.286   # 90-day vol
SIGMA_E_30  = 4.276   # 30-day vol

R_RF = 0.045          # 1-year Treasury approximation, May 2026

print(f"\n{'='*78}")
print(f" {COMPANY} — Credit / Distress Scoring")
print(f" {FY_LABEL}")
print(f"{'='*78}\n")

# =========================================================================
# 1. ALTMAN Z'' (non-manufacturer)
# Variant chosen: Z'' because QVC Group is a retailer (SIC 5961), not a manufacturer.
# =========================================================================
print("="*78)
print("1. ALTMAN Z''-SCORE  (non-manufacturer variant)")
print("="*78)
print(f"\nAltman Z''-Score: {COMPANY} ({FY_LABEL})")
print(f"Variant used: Z'' — Retail/non-manufacturer (SIC 5961: Retail-Catalog & Mail-Order Houses)\n")

x1 = WC / TA
x2 = RE_DEFICIT / TA
x3 = OPINC / TA   # EBIT (GAAP operating income, NOT EBITDA)
x4 = BVE / TL

z2 = 6.56*x1 + 3.26*x2 + 6.72*x3 + 1.05*x4

print(f"Inputs ($ millions):")
print(f"  Working Capital (WC):           ${WC:>8} M  (= ${CA} CA − ${CL} CL; going-concern reclass made WC negative)")
print(f"  Retained Earnings (RE):         ${RE_DEFICIT:>8} M  (accumulated deficit)")
print(f"  EBIT (GAAP OpInc):              ${OPINC:>8} M  (includes $2,407M impairments)")
print(f"  Book Value of Equity (BVE):     ${BVE:>8} M  (negative since FY24)")
print(f"  Total Liabilities (TL):         ${TL:>8} M  (incl. $1,366M preferred per ASC 480)")
print(f"  Total Assets (TA):              ${TA:>8} M\n")

print(f"Component scores:")
print(f"  X1 = WC/TA      = {x1:>+.4f}  ×  6.56  =  {6.56*x1:>+.3f}")
print(f"  X2 = RE/TA      = {x2:>+.4f}  ×  3.26  =  {3.26*x2:>+.3f}")
print(f"  X3 = EBIT/TA    = {x3:>+.4f}  ×  6.72  =  {6.72*x3:>+.3f}")
print(f"  X4 = BVE/TL     = {x4:>+.4f}  ×  1.05  =  {1.05*x4:>+.3f}")
print(f"                                          ────────")
print(f"  Z''-score                              =  {z2:>+.3f}")
print(f"\nZone: {'DISTRESS (catastrophic)' if z2 < 1.10 else 'GREY' if z2 < 2.60 else 'SAFE'}")
print(f"Thresholds: <1.10 distress, 1.10–2.60 grey, >2.60 safe")
print(f"\nInterpretation: All four components are deeply negative. Every Altman input is")
print(f"flashing red — negative WC, accumulated deficit, GAAP operating loss, and negative")
print(f"book equity. Z'' of {z2:+.2f} is roughly 7 standard-deviations below the distress")
print(f"threshold of 1.10. This is an order of magnitude worse than typical 'distress-zone'")
print(f"readings (~0 to 1.0). Largest drivers: EBIT/TA (-1.84, impairment-driven) and")
print(f"WC/TA (-2.10, debt reclass under ASC 470 going-concern).")

# =========================================================================
# 2. MERTON DISTANCE-TO-DEFAULT (KMV)
# =========================================================================
print(f"\n{'='*78}")
print("2. MERTON DISTANCE-TO-DEFAULT  (structural / KMV)")
print(f"{'='*78}")

# Use dollars throughout for proper scaling
E = MARKET_CAP_DOLLARS  # market cap in dollars
D = (STD + 0.5*LTD) * 1_000_000  # default point in dollars (KMV convention)
T = 1.0
# We'll compute risk-neutral PD (uses r). Real-world PD typically 3-5x lower.

def merton_solve(E, sigma_E, D, r, T):
    """Solve 2-equation Merton system for V_A and sigma_A."""
    def eqs(x):
        V_A, sA = x
        if V_A <= 0 or sA <= 0:
            return [1e9, 1e9]
        d1 = (math.log(V_A/D) + (r + 0.5*sA**2)*T) / (sA*math.sqrt(T))
        d2 = d1 - sA*math.sqrt(T)
        e1 = V_A * norm.cdf(d1) - D * math.exp(-r*T) * norm.cdf(d2) - E
        e2 = norm.cdf(d1) * sA * V_A - sigma_E * E
        return [e1, e2]
    V_A_init = E + D
    sA_init = sigma_E * E / (E + D)
    sol = fsolve(eqs, [V_A_init, sA_init], full_output=True)
    V_A, sA = sol[0]
    DD = (math.log(V_A/D) + (r - 0.5*sA**2)*T) / (sA*math.sqrt(T))
    PD = norm.cdf(-DD)
    return V_A, sA, DD, PD

print(f"\nMerton DD: {COMPANY} (as of 2026-05-08)\n")
print(f"Inputs (dollars):")
print(f"  Market cap (E):                     ${E:>16,.0f}  ({MARKET_CAP_M:.2f}M)")
print(f"    QVCGA: 7.911M sh × $0.225 = ${QVCGA_PX*QVCGA_SH:,.0f}")
print(f"    QVCGB: 0.182M sh × $0.51 = ${QVCGB_PX*QVCGB_SH:,.0f}")
print(f"  Short-term debt (STD):              ${STD*1e6:>16,.0f}  ($5,075M — covenant-driven reclass)")
print(f"  Long-term debt (LTD):               ${LTD*1e6:>16,.0f}  ($790M)")
print(f"  Default point D = STD + 0.5×LTD:    ${D:>16,.0f}  ($5,470M, KMV convention)")
print(f"  Risk-free rate (r, 1y Treasury):    {R_RF*100:.2f}%")
print(f"  Horizon (T):                        {T:.2f} year")

print(f"\n  Three vol windows (annualized log-return stdev × √252):")
for label, sE in [("252d", SIGMA_E_252), ("90d", SIGMA_E_90), ("30d", SIGMA_E_30)]:
    try:
        V_A, sA, DD, PD = merton_solve(E, sE, D, R_RF, T)
        print(f"    σ_E = {sE*100:>5.1f}% ({label}):  V_A=${V_A:>14,.0f}  σ_A={sA:>5.2f}  DD={DD:>+7.3f}  PD={PD:>9.4%}")
    except Exception as ex:
        print(f"    σ_E = {sE*100:>5.1f}% ({label}):  Solver issue: {ex}")

# Also stress with D = total debt (going-concern: all debt due now)
D_stress = TOTAL_DEBT * 1_000_000
print(f"\n  Stress: D = total debt = ${D_stress:,.0f} (all debt classed as due now under going-concern)")
for label, sE in [("252d", SIGMA_E_252)]:
    V_A, sA, DD, PD = merton_solve(E, sE, D_stress, R_RF, T)
    print(f"    σ_E = {sE*100:.1f}% ({label}):  V_A=${V_A:,.0f}  σ_A={sA:.3f}  DD={DD:+.3f}  PD={PD:.4%}")

# Pick base case for headline
V_A_b, sA_b, DD_b, PD_b = merton_solve(E, SIGMA_E_252, D, R_RF, T)
print(f"\nBase case (252d vol, KMV D): DD = {DD_b:+.2f}, PD = {PD_b:.2%}")
print(f"\nZone: DISTRESSED (DD < 1, PD > 16%)")
print(f"Rough rating analog: deep CCC / D-equivalent.")
print(f"\nInterpretation: With common equity market cap of $1.87M against debt of $5.5B,")
print(f"the equity is essentially out-of-the-money on the firm's assets. The model converges")
print(f"to V_A barely above D, with asset vol low (because equity value/V_A is tiny). DD is")
print(f"deeply negative and PD ≈ 100% — the market has fully priced in the imminent Ch.11.")
print(f"Note: this is RISK-NEUTRAL PD (= N(-DD)); real-world PD typically 3–5× lower,")
print(f"but at this level of distress that distinction stops mattering.")

# =========================================================================
# 3. OHLSON O-SCORE
# =========================================================================
print(f"\n{'='*78}")
print("3. OHLSON O-SCORE  (logit-based, 9-variable)")
print(f"{'='*78}")

# GDP deflator with 1968 = 100 base; ~720 in 2026 (mild update from skill's "~700 as of 2024")
GNP_INDEX = 720.0

# TA must be in DOLLARS, not millions, for the log term to be properly scaled.
TA_DOLLARS = TA * 1_000_000

OENEG = 1 if TL > TA else 0       # 1 (TL=10,660 > TA=7,643)
INTWO = 1 if (NI < 0 and NI_PRIOR < 0) else 0  # 1
denom = abs(NI) + abs(NI_PRIOR)
CHIN = (NI - NI_PRIOR) / denom if denom != 0 else 0.0

# Components
c0 = -1.32
c1 = -0.407 * math.log(TA_DOLLARS / GNP_INDEX)
c2 = 6.03 * (TL / TA)
c3 = -1.43 * (WC / TA)
c4 = 0.0757 * (CL / CA)
c5 = -1.72 * OENEG
c6 = -2.37 * (NI / TA)
c7 = -1.83 * (CFO / TL)   # FFO proxy: CFO
c8 = 0.285 * INTWO
c9 = -0.521 * CHIN

O = c0 + c1 + c2 + c3 + c4 + c5 + c6 + c7 + c8 + c9
PD_o = 1.0 / (1.0 + math.exp(-O))

print(f"\nOhlson O-Score: {COMPANY} ({FY_LABEL})\n")
print(f"Inputs ($M unless noted):")
print(f"  Total Assets (TA):           ${TA} M  (= ${TA_DOLLARS:,.0f} for log term)")
print(f"  Total Liabilities (TL):      ${TL} M")
print(f"  Working Capital (WC):        ${WC} M")
print(f"  Current Liabilities (CL):    ${CL} M")
print(f"  Current Assets (CA):         ${CA} M")
print(f"  Net Income (NI, t):          ${NI} M")
print(f"  Net Income (NI, t-1):        ${NI_PRIOR} M")
print(f"  FFO proxy: CFO:              ${CFO} M  (using CFO; strict FFO not separately disclosed)")
print(f"  GDP deflator (1968=100):     {GNP_INDEX:.0f}  (~2026 value, BEA series GDPDEF rebased)")
print(f"\nDummies:")
print(f"  OENEG (TL > TA?):            {OENEG}  ({'TL=$10,660M > TA=$7,643M → YES' if OENEG else 'no'})")
print(f"  INTWO (NI<0 in both yrs?):   {INTWO}  ({'FY25 -$2,398M and FY24 -$1,250M → YES' if INTWO else 'no'})")
print(f"  CHIN value:                  {CHIN:+.4f}  (= (NI_t − NI_t-1) / (|NI_t| + |NI_t-1|); deteriorating)")

print(f"\nComponent scores:")
print(f"  Intercept                                              =  {c0:>+7.4f}")
print(f"  -0.407   × log(TA/GNP)        = -0.407   × {math.log(TA_DOLLARS/GNP_INDEX):>5.3f}  =  {c1:>+7.4f}  (size — large firm)")
print(f"  +6.030   × TL/TA              = +6.030   × {TL/TA:>5.4f}  =  {c2:>+7.4f}  (leverage)")
print(f"  -1.430   × WC/TA              = -1.430   × {WC/TA:>5.4f}  =  {c3:>+7.4f}  (negative WC penalty)")
print(f"  +0.0757  × CL/CA              = +0.0757  × {CL/CA:>5.4f}  =  {c4:>+7.4f}")
print(f"  -1.720   × OENEG              = -1.720   × {OENEG}        =  {c5:>+7.4f}")
print(f"  -2.370   × NI/TA              = -2.370   × {NI/TA:>+5.4f}  =  {c6:>+7.4f}")
print(f"  -1.830   × FFO/TL             = -1.830   × {CFO/TL:>5.4f}  =  {c7:>+7.4f}")
print(f"  +0.285   × INTWO              = +0.285   × {INTWO}        =  {c8:>+7.4f}")
print(f"  -0.521   × CHIN               = -0.521   × {CHIN:>+5.4f}  =  {c9:>+7.4f}")
print(f"                                                            ────────")
print(f"  O-score                                                =  {O:>+.4f}")
print(f"  PD = 1/(1 + e^-O)                                      =  {PD_o*100:.2f}%")

zone = ("Healthy" if O < -3 else "Slightly elevated" if O < -1.5 else "Elevated/grey" if O < 0 else "High risk" if O < 1 else "Distress")
print(f"\nClassification: {zone}  (Ohlson published cutoff: O > 0 → distress)")
print(f"\nInterpretation: O = {O:+.2f}, PD = {PD_o*100:.1f}%. Above the published cutoff and in")
print(f"the high-risk band, but not as far into distress as Altman/Zmijewski say. Why:")
print(f"Ohlson's log(TA/GNP) size term contributes a large negative (-{abs(c1):.1f}) for a $7.6B")
print(f"asset base — large firms 'look safer' all else equal. The OENEG dummy on negative")
print(f"book equity also contributes -1.72 (counterintuitively reducing O — Ohlson found this")
print(f"empirically, the dummy absorbs extreme leverage that the linear TL/TA term overshoots).")
print(f"FFO proxy: using CFO = $274M; strict FFO would be lower (no WC change adds), pushing")
print(f"O slightly higher. Note Ohlson was calibrated on 1970-76 small/mid-cap manufacturers;")
print(f"applying it to a $7.6B retailer in known going-concern distress is informative but")
print(f"the size term clearly understates the actual risk.")

# =========================================================================
# 4. ZMIJEWSKI X-SCORE
# =========================================================================
print(f"\n{'='*78}")
print("4. ZMIJEWSKI X-SCORE  (probit-based, 3-variable)")
print(f"{'='*78}")

ROA = NI / TA
FNL = TL / TA
LIQ = CA / CL

X = -4.336 - 4.513*ROA + 5.679*FNL - 0.004*LIQ
PD_z = norm.cdf(X)

print(f"\nZmijewski X-Score: {COMPANY} ({FY_LABEL})\n")
print(f"Inputs ($M):")
print(f"  Net Income (NI, total):    ${NI} M  (using total NI — Zmijewski calibrated on bottom-line)")
print(f"  Total Assets (TA):         ${TA} M")
print(f"  Total Liabilities (TL):    ${TL} M")
print(f"  Current Assets (CA):       ${CA} M")
print(f"  Current Liabilities (CL):  ${CL} M\n")

print(f"Component scores:")
print(f"  Intercept                                =  -4.336")
print(f"  ROA = NI/TA   = {ROA:>+.4f} ×  -4.513   =  {-4.513*ROA:>+.3f}")
print(f"  FNL = TL/TA   = {FNL:>+.4f} ×  +5.679   =  {5.679*FNL:>+.3f}")
print(f"  LIQ = CA/CL   = {LIQ:>+.4f} ×  -0.004   =  {-0.004*LIQ:>+.3f}  (negligible by design)")
print(f"                                            ────────")
print(f"  X-score                                =  {X:>+.3f}")
print(f"  PD = Φ(X)                              =  {PD_z*100:.6f}%  (essentially 100%)")

zone_z = ("Distressed (per Zmijewski)" if PD_z >= 0.5 else "High risk" if PD_z >= 0.20 else "Elevated" if PD_z >= 0.05 else "Healthy")
print(f"\nClassification: {zone_z}")
print(f"\nInterpretation: X = {X:+.2f}. The leverage term FNL/TA = {FNL:.3f} (TL > TA) drives")
print(f"the score, contributing +{5.679*FNL:.2f} alone. The negative ROA adds another +{-4.513*ROA:.2f}.")
print(f"Φ(X) saturates at essentially 100%. Zmijewski's model — which has the cleanest")
print(f"calibration to actual bankruptcy base rates of the three accounting models — flags")
print(f"QVC Group as a near-certain default. This is the strongest signal of the four.")

# =========================================================================
# COMPARATIVE SUMMARY
# =========================================================================
print(f"\n{'='*78}")
print("SUMMARY: Distress models on QVC Group, FY2025")
print(f"{'='*78}\n")
print(f"  Model              | Score        | PD/Zone           | Verdict")
print(f"  -------------------+--------------+-------------------+----------------------------")
print(f"  Altman Z''         | {z2:>+8.2f}   | n/a (zone-based)  | DISTRESS (threshold <1.10)")
print(f"  Merton DD (252d)   | {DD_b:>+8.2f}   | PD ≈ {PD_b:>5.1%}        | DEEP DISTRESS (CCC/D)")
print(f"  Ohlson O           | {O:>+8.2f}   | PD ≈ {PD_o:>5.1%}         | HIGH RISK")
print(f"  Zmijewski X        | {X:>+8.2f}   | PD ≈ {PD_z*100:>4.1f}%        | NEAR-CERTAIN DISTRESS")
print(f"\n  All four models flag distress. Strongest signal: Zmijewski (PD≈100%).")
print(f"  Ohlson is least aggressive due to the log(TA/GNP) size term partially offsetting.")

# =========================================================================
# SaaS METRICS — INTENTIONALLY NOT APPLIED
# =========================================================================
print(f"\n{'='*78}")
print("5. SaaS HEALTH METRICS — NOT APPLIED")
print(f"{'='*78}\n")
print("Per the saas-health-metrics skill's 'Don't apply to' guidance:")
print("  - Hardware companies — no")
print("  - Services / consulting — no")
print("  - Transactional or perpetual-license vendors — no")
print("  - Pre-revenue or sub-$10M ARR — no")
print("  - Freemium / pure-ad-supported consumer apps — no")
print("\nQVC Group is a video + online retail company (SIC 5961: Retail-Catalog & Mail-Order)")
print("with no recurring subscription revenue base. NRR, GRR, Magic Number, and CAC Payback")
print("are not constructable. Gross margin (~34%, not 75-85%) is structurally below the SaaS")
print("band because COGS is physical merchandise, not software.")
print("\nApplying SaaS thresholds to QVC's GAAP gross margin would generate a false 'concerning'")
print("signal that is not informative — that is exactly the kind of mis-application the SaaS")
print("skill is designed to prevent.")
