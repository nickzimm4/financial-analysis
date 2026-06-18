"""Extract SAP annual financials FY21-FY25 from XBRL companyfacts.

Strategy: for each FY and each concept, take the most recently filed 12-month
period (start = Jan 1 / end = Dec 31) value. This captures restated
continuing-ops figures (Qualtrics divestiture restated FY21/FY22).
"""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
FACTS = json.load(open(ROOT / "sap_facts.json"))

YEARS = [2021, 2022, 2023, 2024, 2025]

# Concept map: label -> (xbrl concept, type) where type is 'duration' or 'instant'
CONCEPTS = {
    # Income statement (duration, full year)
    "Revenue": ("Revenue", "duration"),
    "CostOfSales": ("CostOfSales", "duration"),
    "GrossProfit": ("GrossProfit", "duration"),
    "SalesAndMarketing": ("SalesAndMarketingExpense", "duration"),
    "Administrative": ("AdministrativeExpense", "duration"),
    "RD": ("ResearchAndDevelopmentExpense", "duration"),
    "OperatingIncome": ("ProfitLossFromOperatingActivities", "duration"),
    "FinanceIncome": ("FinanceIncome", "duration"),
    "FinanceCosts": ("FinanceCosts", "duration"),
    "EBT": ("ProfitLossBeforeTax", "duration"),
    "IncomeTax": ("IncomeTaxExpenseContinuingOperations", "duration"),
    "NetIncomeContinuing": ("ProfitLossFromContinuingOperations", "duration"),
    "NetIncomeDiscontinued": ("ProfitLossFromDiscontinuedOperations", "duration"),
    "NetIncome": ("ProfitLoss", "duration"),
    "NetIncomeToParent": ("ProfitLossAttributableToOwnersOfParent", "duration"),
    "NetIncomeToNCI": ("ProfitLossAttributableToNoncontrollingInterests", "duration"),
    "EPSBasic": ("BasicEarningsLossPerShare", "duration"),
    "EPSDiluted": ("DilutedEarningsLossPerShare", "duration"),
    "EPSBasicContinuing": ("BasicEarningsLossPerShareFromContinuingOperations", "duration"),
    "EPSDilutedContinuing": ("DilutedEarningsLossPerShareFromContinuingOperations", "duration"),
    "DilutedShares": ("AdjustedWeightedAverageShares", "duration"),
    "BasicShares": ("WeightedAverageShares", "duration"),

    # Balance sheet (instant, period-end)
    "Cash": ("CashAndCashEquivalents", "instant"),
    "TradeReceivables": ("TradeAndOtherCurrentReceivables", "instant"),
    "ContractAssets": ("CurrentContractAssets", "instant"),
    "CurrentAssets": ("CurrentAssets", "instant"),
    "PPE": ("PropertyPlantAndEquipment", "instant"),
    "Goodwill": ("Goodwill", "instant"),
    "IntangiblesExGW": ("IntangibleAssetsOtherThanGoodwill", "instant"),
    "TotalAssets": ("Assets", "instant"),
    "TradePayables": ("TradeAndOtherCurrentPayables", "instant"),
    "CurrentLiabilities": ("CurrentLiabilities", "instant"),
    "NoncurrentLiabilities": ("NoncurrentLiabilities", "instant"),
    "Borrowings": ("Borrowings", "instant"),
    "LongtermBorrowings": ("LongtermBorrowings", "instant"),
    "ShorttermBorrowings": ("ShorttermBorrowings", "instant"),
    "CurrentBorrowings": ("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "instant"),
    "LeaseLiabilities": ("LeaseLiabilities", "instant"),
    "TotalEquity": ("Equity", "instant"),
    "EquityToParent": ("EquityAttributableToOwnersOfParent", "instant"),
    "NCI": ("NoncontrollingInterests", "instant"),
    "ContractLiabilitiesCurrent": ("CurrentContractLiabilities", "instant"),

    # Cash flow (duration, full year)
    "CFO": ("CashFlowsFromUsedInOperatingActivities", "duration"),
    "CFOContinuing": ("CashFlowsFromUsedInOperatingActivitiesContinuingOperations", "duration"),
    "Capex": ("PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets", "duration"),
    "CFI": ("CashFlowsFromUsedInInvestingActivities", "duration"),
    "CFF": ("CashFlowsFromUsedInFinancingActivities", "duration"),
    "Dividends": ("DividendsPaid", "duration"),
    "DividendsToParent": ("DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities", "duration"),
    "TreasuryRepurchases": ("PurchaseOfTreasuryShares", "duration"),

    # Adj EBITDA add-back schedule
    "DepreciationAmortization": ("AdjustmentsForDepreciationAndAmortisationExpense", "duration"),
    "ShareBasedCompensation": ("AdjustmentsForSharebasedPayments", "duration"),
    "RestructuringExpense": ("ExpenseOfRestructuringActivities", "duration"),
    "GainLossOnDisposalDiscOps": ("GainLossRecognisedOnMeasurementToFairValueLessCostsToSellOrOnDisposalOfAssetsOrDisposalGroupsConstitutingDiscontinuedOperation", "duration"),
}


def latest_value(concept_data, year, kind):
    """Get the latest-filed value for the given year for a concept."""
    if "EUR" not in concept_data.get("units", {}):
        # try first available unit (some may be unitless e.g. shares)
        if not concept_data.get("units"):
            return None, None, None
        unit = list(concept_data["units"].keys())[0]
    else:
        unit = "EUR"
    records = concept_data["units"][unit]

    # Filter records for this year
    matches = []
    for r in records:
        if kind == "duration":
            if "start" not in r:
                continue
            s = datetime.fromisoformat(r["start"])
            e = datetime.fromisoformat(r["end"])
            days = (e - s).days
            if 360 < days < 370 and s.year == year and e.year == year:
                matches.append(r)
        else:  # instant
            if "start" in r:
                continue
            e = datetime.fromisoformat(r["end"])
            if e.year == year and e.month == 12:
                matches.append(r)

    if not matches:
        return None, None, unit

    # Pick the most-recently-filed
    matches.sort(key=lambda r: r["filed"], reverse=True)
    best = matches[0]
    return best["val"], (best["accn"], best["filed"]), unit


def main():
    out = {y: {} for y in YEARS}
    for label, (concept, kind) in CONCEPTS.items():
        if concept not in FACTS["facts"]["ifrs-full"]:
            print(f"MISSING concept: {concept}")
            continue
        cd = FACTS["facts"]["ifrs-full"][concept]
        for y in YEARS:
            val, prov, unit = latest_value(cd, y, kind)
            out[y][label] = {"val": val, "concept": concept, "provenance": prov, "unit": unit}

    # Print summary table for IS
    print(f"\n{'Concept':<28} | " + " | ".join(f"{y:>10}" for y in YEARS) + "  Unit")
    print("-" * 100)
    for label in CONCEPTS:
        row_vals = []
        unit = ""
        for y in YEARS:
            v = out[y][label]["val"]
            unit = out[y][label]["unit"] or unit
            if v is None:
                row_vals.append("MISSING")
            elif unit == "EUR":
                row_vals.append(f"{v / 1e6:>10,.1f}")
            else:
                row_vals.append(f"{v:>10,.2f}")
        print(f"{label:<28} | " + " | ".join(f"{v:>10}" for v in row_vals) + f"  {unit}")

    # Save the structured extract
    json.dump(out, open(ROOT / "annual_extract.json", "w"), indent=2, default=str)
    print(f"\nWrote {ROOT / 'annual_extract.json'}")


if __name__ == "__main__":
    main()
