"""Extract clean quarterly TXO financials from SEC companyfacts XBRL.

Key fixes vs naive extract:
 * Use RevenueFromContractWithCustomerExcludingAssessedTax as gross O&G revenue
   (us-gaap:Revenues is net of derivative MTM and so swings violently).
 * Reconstruct Q2/Q3 quarterly cash-flow facts from YTD differences when no
   3-month fact is reported (SEC stores cash-flow as YTD-only for some tags).
 * Separate realized vs unrealized derivative gain/loss (cash vs non-cash).
 * Use latest filed accession for each (concept, period) tuple to honor
   restatements (e.g., 10-K/A overrides original 10-K).
"""
import json
from collections import defaultdict
from pathlib import Path
from datetime import date

HERE = Path(__file__).parent
facts = json.load(open(HERE / "companyfacts.json"))
usgaap = facts["facts"]["us-gaap"]

QUARTER_ENDS_IN_SCOPE = [
    "2023-09-30","2023-12-31",
    "2024-03-31","2024-06-30","2024-09-30","2024-12-31",
    "2025-03-31","2025-06-30","2025-09-30","2025-12-31",
    "2026-03-31",
]

# Quarter start helper
def qstart(qend):
    y, m, _ = qend.split("-")
    m = int(m); y = int(y)
    if m == 3:  return f"{y}-01-01"
    if m == 6:  return f"{y}-04-01"
    if m == 9:  return f"{y}-07-01"
    if m == 12: return f"{y}-10-01"

def fy_start(qend):
    y = qend.split("-")[0]
    return f"{y}-01-01"

def latest(facts_list):
    return sorted(facts_list, key=lambda x: (x.get("filed",""), x.get("accn","")), reverse=True)[0] if facts_list else None

def pick_period(concept, start, end):
    """Get value for a concept with exact start/end match, picking latest filing."""
    if concept not in usgaap:
        return None
    for unit_key in ("USD","shares","USD/shares"):
        if unit_key in usgaap[concept]["units"]:
            cands = [it for it in usgaap[concept]["units"][unit_key]
                     if it.get("start") == start and it.get("end") == end]
            best = latest(cands)
            if best:
                return best["val"]
    return None

def pick_instant(concept, end):
    """Get value at a point-in-time end date."""
    if concept not in usgaap:
        return None
    for unit_key in ("USD","shares","USD/shares"):
        if unit_key in usgaap[concept]["units"]:
            cands = [it for it in usgaap[concept]["units"][unit_key]
                     if it.get("end") == end and "start" not in it]
            best = latest(cands)
            if best:
                return best["val"]
            # Some tags use start==end pattern; try with start==end
            cands2 = [it for it in usgaap[concept]["units"][unit_key]
                      if it.get("end") == end and it.get("start") == end]
            best = latest(cands2)
            if best:
                return best["val"]
    return None

def get_quarterly_or_ytd_diff(concept, qend):
    """Return value for the 3 months ending qend. If no 3-month fact exists,
    derive as YTD(qend) - YTD(prior qend in same fiscal year)."""
    qs = qstart(qend)
    v = pick_period(concept, qs, qend)
    if v is not None:
        return v
    # Try YTD diff: need YTD(this) - YTD(prior)
    ytd_now = pick_period(concept, fy_start(qend), qend)
    if ytd_now is None:
        return None
    # Prior quarter end in same FY
    m = int(qend.split("-")[1])
    y = int(qend.split("-")[0])
    if m == 3:
        return ytd_now  # Q1 == YTD
    prior_q_end = {6:f"{y}-03-31",9:f"{y}-06-30",12:f"{y}-09-30"}[m]
    ytd_prior = pick_period(concept, fy_start(qend), prior_q_end)
    if ytd_prior is None:
        return None
    return ytd_now - ytd_prior

# Concepts to build
FLOW_CONCEPTS = {
    "rev_contract": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "rev_reported": "Revenues",
    "op_expenses": "OperatingExpenses",
    "dd_a": "DepreciationDepletionAndAmortization",
    "g_and_a": "GeneralAndAdministrativeExpense",
    "exploration_exp": "ExplorationExpense",
    "impairment": "ImpairmentOfLongLivedAssetsHeldForUse",
    "op_income": "OperatingIncomeLoss",
    "int_expense": "InterestExpense",
    "int_expense_nonop": "InterestExpenseNonoperating",
    "net_income": "NetIncomeLoss",
    "deriv_gain_total": "DerivativeGainLossOnDerivativeNet",
    "deriv_gain_realized": "GainLossOnDerivativeInstrumentsNetPretax",
    "deriv_gain_unrealized": "UnrealizedGainLossOnDerivatives",
    "cfo": "NetCashProvidedByUsedInOperatingActivities",
    "cfi": "NetCashProvidedByUsedInInvestingActivities",
    "cff": "NetCashProvidedByUsedInFinancingActivities",
    "capex_dev": "PaymentsToExploreAndDevelopOilAndGasProperties",
    "capex_acq_proved":   "CostsIncurredAcquisitionOfOilAndGasPropertiesWithProvedReserves",
    "capex_acq_unproved": "CostsIncurredAcquisitionOfUnprovedOilAndGasProperties",
    "capex_dev_alt":      "CostsIncurredDevelopmentCosts",
    "distributions_paid": "PaymentsOfCapitalDistribution",
    "sbc": "ShareBasedCompensation",
    "interest_paid_cash": "InterestPaidNet",
}
STOCK_CONCEPTS = {
    "cash": "CashAndCashEquivalentsAtCarryingValue",
    "total_assets": "Assets",
    "current_assets": "AssetsCurrent",
    "ar": "AccountsReceivableNetCurrent",
    "ap": "AccountsPayableCurrent",
    "ppe_net": "PropertyPlantAndEquipmentNet",
    "ppe_gross": "PropertyPlantAndEquipmentGross",
    "lt_debt": "LongTermDebt",
    "aro_total": "AssetRetirementObligation",
    "aro_noncurrent": "AssetRetirementObligationsNoncurrent",
    "deriv_asset_curr": "DerivativeAssetsCurrent",
    "deriv_liab_curr": "DerivativeLiabilitiesCurrent",
    "deriv_asset_nc": "DerivativeAssetsNoncurrent",
    "deriv_liab_nc": "DerivativeLiabilitiesNoncurrent",
    "partners_capital": "PartnersCapital",
    "units_out": "PartnersCapitalAccountUnits",
    "wa_basic": "WeightedAverageNumberOfSharesOutstandingBasic",
    "wa_diluted": "WeightedAverageNumberOfDilutedSharesOutstanding",
}

q_data = {}
for qend in QUARTER_ENDS_IN_SCOPE:
    row = {"period": qend}
    for key, concept in FLOW_CONCEPTS.items():
        row[key] = get_quarterly_or_ytd_diff(concept, qend)
    for key, concept in STOCK_CONCEPTS.items():
        row[key] = pick_instant(concept, qend)
    # Also pull YTD flow for sanity check
    for key, concept in [("rev_contract_ytd","RevenueFromContractWithCustomerExcludingAssessedTax"),
                         ("cfo_ytd","NetCashProvidedByUsedInOperatingActivities"),
                         ("capex_ytd","PaymentsToExploreAndDevelopOilAndGasProperties")]:
        row[key] = pick_period(concept, fy_start(qend), qend)
    q_data[qend] = row

(HERE / "quarterly_clean.json").write_text(json.dumps(q_data, indent=2, default=str))

# Pretty print
print(f"\n{'='*150}")
ROWS = [
    ("Oil&Gas Revenue (contract)", "rev_contract"),
    ("Revenues (reported, net of MTM)", "rev_reported"),
    ("Realized deriv gain/(loss)", "deriv_gain_realized"),
    ("Unrealized deriv gain/(loss)", "deriv_gain_unrealized"),
    ("Operating Expenses (total)", "op_expenses"),
    ("  DD&A", "dd_a"),
    ("  G&A", "g_and_a"),
    ("  Impairment", "impairment"),
    ("Operating Income", "op_income"),
    ("Net Income", "net_income"),
    ("CFO", "cfo"),
    ("Capex (dev)", "capex_dev"),
    ("Distributions paid", "distributions_paid"),
    ("Cash", "cash"),
    ("Long-Term Debt", "lt_debt"),
    ("Partners' Capital", "partners_capital"),
    ("WA Diluted Units (M)", "wa_diluted"),
]
print(f"{'Concept':<35}" + "".join(f"{q[5:]:>10}" for q in QUARTER_ENDS_IN_SCOPE))
print("-"*150)
def fmt(v):
    if v is None: return "-".rjust(10)
    if abs(v) >= 1e9: return f"{v/1e9:>9.2f}B"
    if abs(v) >= 1e6: return f"{v/1e6:>9.1f}M"
    if abs(v) >= 1e3: return f"{v/1e3:>9.1f}K"
    return f"{v:>10.0f}"
for label, key in ROWS:
    print(f"{label:<35}" + "".join(fmt(q_data[q].get(key)) for q in QUARTER_ENDS_IN_SCOPE))

print(f"\nSaved quarterly_clean.json")
