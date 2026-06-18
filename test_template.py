"""End-to-end formula test: populate test inputs, compute, compare to hand calcs."""
from openpyxl import load_workbook
from copy import copy
import formulas
import math

SRC = "private_company_5_model_template.xlsx"
TST = "private_company_5_model_template_TEST.xlsx"

# ---- 1. Populate test inputs ----
wb = load_workbook(SRC)
inp = wb["Inputs"]

# Test case: private mid-cap manufacturer
# Inputs (in $M; Units cell is 1,000,000 already)
test_data = {
    "B6":  "TestCo",                # Company name
    "B7":  "FY2025",                # Period
    "B12": "Y",                     # Manufacturer? Y -> Z'
    "B13": "N",                     # SaaS?
    "B14": "N",                     # EM?

    "B18": 500,    # TA
    "B19": 300,    # TL
    "B20": 150,    # CA
    "B21": 100,    # CL
    "B22": 80,     # RE
    "B23": 200,    # BVE
    "B24": 60,     # Cash
    "B25": 20,     # STI
    "B26": 30,     # STD
    "B27": 80,     # LTD

    "B31": 25,     # NI t
    "C31": 20,     # NI t-1
    "B32": 600,    # Rev t
    "C32": 540,    # Rev t-1
    "B33": 40,     # EBIT
    "B34": 200,    # COGS
    "B35": 70,     # S&M LTM

    "B39": 50,     # CFO
    "B40": 15,     # CapEx (positive)

    "B44": 350,    # Equity value E
    "B45": 0.40,   # sigma_E
    "B46": 0.045,  # r
    "B47": 1.0,    # T

    "B51": 700,    # GDP deflator

    # SaaS-specific (irrelevant for non-SaaS test)
    "B55": 1.20, "B56": 0.92,
    "B57": 160, "B58": 145, "B59": 50,
    "B60": 100, "B61": 5,
}
for cell, val in test_data.items():
    inp[cell] = val

wb.save(TST)
print(f"Populated test inputs and saved: {TST}")

# ---- 2. Use formulas package to compute ----
xl_model = formulas.ExcelModel().loads(TST).finish()
xl_model.calculate()

# Helper to get value
def cv(sheet, cell):
    full = f"'[{TST}]{sheet}'!{cell}".upper()
    sol = xl_model.calculate(inputs={})
    # formulas uses dict keyed by sheet+cell
    for k, v in sol.items():
        if k.endswith(f"{cell.upper()}") and sheet.upper() in k:
            try:
                return v.value[0][0]
            except Exception:
                return v
    return None

# Hand-compute expected values
WC, TA, TL, CA, CL, RE, BVE, NI_t, NI_t1, EBIT, Sales, COGS = (
    150-100, 500, 300, 150, 100, 80, 200, 25, 20, 40, 600, 200)

# Altman Z' (private manufacturer)
X1, X2, X3, X4p, X5 = WC/TA, RE/TA, EBIT/TA, BVE/TL, Sales/TA
Z_prime = 0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4p + 0.998*X5
print(f"\n[Hand calc] Altman Z' = {Z_prime:.3f} (expect Grey since 1.23 < {Z_prime:.2f} < 2.90)")

# Z''
Z_dprime = 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4p
print(f"[Hand calc] Altman Z'' = {Z_dprime:.3f}")

# Ohlson
TA_dollars = TA * 1_000_000  # units = 1M
GNP = 700
log_term = math.log(TA_dollars / GNP)
TLTA = TL/TA
WCTA = WC/TA
CLCA = CL/CA
NITA = NI_t/TA
FFOTL = 50/TL  # CFO/TL
OENEG = 1 if TL > TA else 0
INTWO = 1 if (NI_t < 0 and NI_t1 < 0) else 0
CHIN = (NI_t - NI_t1) / (abs(NI_t) + abs(NI_t1))

O = (-1.32
     - 0.407 * log_term
     + 6.03 * TLTA
     - 1.43 * WCTA
     + 0.0757 * CLCA
     - 1.72 * OENEG
     - 2.37 * NITA
     - 1.83 * FFOTL
     + 0.285 * INTWO
     - 0.521 * CHIN)
PD_O = 1 / (1 + math.exp(-O))
print(f"[Hand calc] Ohlson O = {O:.3f}, PD = {PD_O:.2%}")

# Zmijewski
ROA = NI_t / TA
FNL = TL / TA
LIQ = CA / CL
X = -4.336 - 4.513*ROA + 5.679*FNL - 0.004*LIQ
from scipy.stats import norm
PD_Z = norm.cdf(X)
print(f"[Hand calc] Zmijewski X = {X:.3f}, PD = {PD_Z:.2%}")

# Merton naive
E_val, sigma_E, r, T = 350, 0.40, 0.045, 1.0
STD, LTD = 30, 80
D = STD + 0.5*LTD  # = 70
V_A = E_val + D    # = 420
sigma_A = sigma_E * E_val / (E_val + D)  # = 0.4*350/420 ~ 0.333
d2 = (math.log(V_A/D) + (r - 0.5*sigma_A**2)*T) / (sigma_A * math.sqrt(T))
PD_M = norm.cdf(-d2)
print(f"[Hand calc] Merton DD = {d2:.3f}, PD = {PD_M:.4%}")

# Now extract from Excel via formulas pkg
print("\n--- Excel-evaluated values ---")
sol = xl_model.calculate()

def find(sheet, cell):
    target = f"{sheet.upper()}'!{cell.upper()}"
    for k, v in sol.items():
        if target in k.upper():
            try:
                val = v.value[0][0]
            except Exception:
                val = v
            return val
    return None

print(f"Altman E18 (Z'): {find('Altman Z', 'E18')}")
print(f"Altman E19 (Z''): {find('Altman Z', 'E19')}")
print(f"Altman E24 (headline): {find('Altman Z', 'E24')}")
print(f"Altman F24 (zone):     {find('Altman Z', 'F24')}")
print(f"Ohlson E17 (O sum):    {find('Ohlson O', 'E17')}")
print(f"Ohlson E18 (PD):       {find('Ohlson O', 'E18')}")
print(f"Ohlson E19 (zone):     {find('Ohlson O', 'E19')}")
print(f"Zmij   E11 (X):        {find('Zmijewski X', 'E11')}")
print(f"Zmij   E12 (PD):       {find('Zmijewski X', 'E12')}")
print(f"Zmij   E13 (zone):     {find('Zmijewski X', 'E13')}")
print(f"Merton E27 (DD):       {find('Merton DD', 'E27')}")
print(f"Merton E28 (PD):       {find('Merton DD', 'E28')}")
print(f"Merton E30 (zone):     {find('Merton DD', 'E30')}")
