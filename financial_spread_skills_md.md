---
name: financial-spread
description: Build an institutional-quality financial spread for a public company in Excel. Pulls 5 years of annual + 8 quarters of historical financials from SEC filings (10-K, 10-Q, 8-K), computes Adj. EBITDA with explicit add-backs, TTM rollups, and valuation multiples — all formula-driven with source citations on every cell. Use when the user asks to "spread financials" or build a comparable-company-style snapshot for a single ticker.
---

## When to use

Trigger on: "spread financials for [TICKER]", "build a financial spread", "pull historicals for [company]", "build a financial snapshot", or any request to assemble multi-year financials in Excel from public filings. If the Capital IQ / Bloomberg / FactSet plugin is installed, prefer formulas (=SPG(...), =BDP(...)). If formulas return #NAME?, fall back to SEC filings + hardcoded values with cell-comment citations.

## Workflow

### 1. Confirm data source
- Try SPG/BDP/CIQ/TR formulas first if a plugin is mentioned or could plausibly be installed.
- If formulas return #NAME?: ask the user "Build with SPG formulas anyway (will populate when plugin loads), or pull from SEC filings?"
- For SEC fallback, fetch directly via web_fetch from sec.gov/Archives/edgar/... URLs. Never substitute aggregator data (Macrotrends, Yahoo, StockTitan, etc.).

### 2. Layout — annual section (rows 1–80)

Use this exact structure. Every cell with web-sourced data MUST have a note with Source: [filing], [URL].

Row 2: Title (e.g. "HNI Corporation - Financial Spread")
Row 3: "Company Identifier" | Ticker (NYSE:HNI) — formulas reference $C$3
Rows 4-7: Name, Industry, Market Cap, TEV (SPG formulas or hardcoded)
Row 10: Period headers (FY-4..FY0, LTM)
Row 11: Period End dates
Row 13: INCOME STATEMENT header (navy fill #305496, white text, bold)
Rows 14-27: Revenue, COGS, GP, SGA, R&D, D&A, OpInc, EBITDA, IntExp, EBT, Tax, NI, Diluted EPS, Diluted Shares
Row 28: Adj. EBITDA = EBITDA + Restructuring/impairment + SBC + Acquisition costs - Gain on sale
Row 29: BALANCE SHEET header
Rows 30-43: Cash+ST Inv, AR, Inventory, TCA, NPPE, GW&Intan, TA, AP, TCL, LTD, TotDebt, NetDebt, TotLiab, TotEquity
Row 44: CASH FLOW header
Rows 45-52: CFO, Capex, FCF, CFI, CFF, Dividends, Buybacks
Row 53: MARGINS & GROWTH header
Rows 54-60: Rev Growth%, GM%, EBITDA Margin%, OpMargin%, NetMargin%, FCF Margin%, Effective Tax Rate
Row 61: LEVERAGE & RETURNS header
Rows 62-66: Debt/EBITDA, Net Debt/EBITDA, Debt/Equity, ROE, ROA
Rows 67-68: Inventory Turnover, DIO
Row 69: VALUATION header
Rows 70-76: TEV/Rev, TEV/EBITDA, TEV/EBIT, P/E, P/Book, Forward P/E, Forward TEV/EBITDA

Color coding:
- Section headers: bg #305496, text #FFFFFF, bold
- Period header row: bg #D9E1F2 (historical), #FFF2CC (LTM/projected)
- Subtotal rows (GP, OpInc, EBITDA, NI, TA, TE): bold

Number formats:
- Dollars: #,##0.0;(#,##0.0);- (millions)
- Currency big: $#,##0;($#,##0);-
- EPS: $0.00;($0.00);-
- Percentages: 0.0%;(0.0%);-
- Multiples: 0.0"x";(0.0"x");-

### 3. Quarterly section (rows 82+)

Row 82: QUARTERLY INCOME STATEMENT ($M) header
Row 83: Period headers Q1'YY..Q4'YY (8 quarters); historical bg #D9E1F2, current FY bg #FFF2CC
Row 84: Period end dates
Rows 85-91: Net Sales, COGS, GP, SGA, OpInc, NI, Diluted EPS
Row 92: Revenue YoY %
Rows 93-94: GM%, OpMargin%
Row 95: D&A (derive per-quarter from cumulative CF)
Row 96: EBITDA (= OpInc + D&A)
Row 97: EBITDA Margin%
Row 98: TTM EBITDA (rolling 4-quarter sum)
Row 99: Adj. EBITDA per quarter
Row 100: TTM Adj. EBITDA
Row 101: BALANCE SHEET (Period End) header
Rows 102-109: Cash+ST Inv, AR, Inventory, TA, TotDebt, NetDebt, TotEquity, NetDebt/TTM EBITDA
Row 111: CASH FLOW header
Rows 112-115: CFO, Capex, FCF, TTM FCF
Row 117: TTM SUMMARY header
Rows 118-121: TTM Revenue, TTM EBITDA Margin%, TTM Net Income, TTM Diluted EPS
Row 123: VALUATION (vs current Mkt Cap) header
Rows 124-126: TEV/TTM EBITDA, TEV/TTM Revenue, P/E (TTM)

### 4. Adj. EBITDA add-back schedule

**Adj. EBITDA is judgment-loaded — never finalize the formula without an explicit user review of the add-back list.**

#### 4a. Build a candidate add-back schedule (do this BEFORE writing formulas to the workbook)

Scan the IS, CF, and 10-K MD&A / footnotes for every line that could plausibly be an add-back. Present them to the user in a markdown table grouped into four buckets:

**Bucket 1 — Standard / non-controversial** (almost always added back):
- Restructuring & severance
- Goodwill / intangible impairment
- Loss on divestiture or asset sale (subtract any GAIN)
- Acquisition / transaction costs (one-time deal fees)
- Inventory step-up amortization (purchase accounting)
- Litigation settlements (one-time, non-operational)

**Bucket 2 — Industry-standard but discretionary** (commonly added back, but flag the choice):
- Stock-based compensation — *flag explicitly: "real economic cost (dilutes shareholders) but most SaaS / tech / growth companies add it back. Include?"*
- Foreign-exchange gain/loss (non-cash)
- Mark-to-market on derivatives / contingent consideration
- Pension settlement / curtailment charges

**Bucket 3 — Aggressive / management-flavor** (call out, default to NOT including unless user says yes):
- "Public company costs" or "transition costs" with no defined end date
- Executive search / consulting / advisory fees presented as one-time
- Board-approved bonus accruals labeled as non-recurring
- Recurring restructuring (year after year — challenge whether it's really one-time)
- COVID / pandemic-era costs in years post-2022

**Bucket 4 — Discontinued operations adjustments** (always pull out separately):
- Gain/loss on discontinued operations (almost always exclude from Adj. EBITDA — it's not operational)
- Continuing-ops vs reported NI/EBIT bridge (build the reconciliation)

For each candidate, list: item name, $ amount per FY (and per quarter where available), GAAP source line, bucket, and a one-sentence rationale.

#### 4b. Present and get sign-off

Output a message to the user along these lines:

> Below are the Adj. EBITDA add-back candidates I've identified for [TICKER]. Please review and tell me:
> - Which Bucket 2/3 items to include or exclude
> - Whether any items I've grouped should move buckets
> - Anything I missed (e.g., specific footnote items I didn't surface)
>
> [insert table]
>
> Default plan: include all of Bucket 1, exclude all of Bucket 3, ask explicitly on Bucket 2. Confirm or edit and I'll write the formulas.

Do not write the Adj. EBITDA formula to the workbook until the user has confirmed the list (or said "go with defaults"). If the user says "use your judgment," still echo back the final list before writing.

#### 4c. Implementation rules

- Each add-back gets its own row above the Adj. EBITDA total — **do not** roll multiple items into one cell. The reader needs to see the bridge.
- Cell comment on each add-back row: source filing, page, exact quoted line item text.
- Cell comment on the Adj. EBITDA row: full bridge math + which buckets are included.
- Verify quarterly add-backs sum to the full-year disclosure within $0.1M.
- For SBC specifically: also report Adj. EBITDA *excluding* SBC as a memo line below the main Adj. EBITDA row, so the reader can toggle the view without rebuilding.

### 5. Source citation rules (mandatory)

Every numerical cell with web-sourced data MUST have a note:
Source: SEC 10-K FY[year], [exact URL of the filing fetched]

Approved sources only — SEC filings (sec.gov), company IR pages, official press releases. Skip aggregators.

### 6. Period derivations

LTM (TTM) = FY most-recent + (most-recent YTD) − (prior-year YTD)
- E.g. LTM through Q3 = FY24 + 9M25 − 9M24

Per-quarter from cumulative CF:
- Q1: as reported
- Q2: 6M − Q1
- Q3: 9M − 6M
- Q4: FY − 9M
- Verify Q1+Q2+Q3+Q4 = FY total

### 7. Common gotchas

- 52/53-week filers: Q4 may be 14 weeks; flag in cell note
- Mid-quarter acquisitions: BS reflects post-deal but IS only partial period
- Inventory step-up: flows through P&L when acquired inventory is sold
- Working capital drains post-acquisition: paying down acquired AP produces negative CFO
- GAAP P/E becomes meaningless when one-time charges produce GAAP losses

### 8. Verification checklist

- All section headers in place
- Quarterly sums match annual disclosures
- Net Debt / TTM EBITDA evaluates to a reasonable number
- Every web-sourced cell has a source note
- No #NAME?, #REF!, #DIV/0!, #VALUE!
- Adj. EBITDA add-back list was presented to the user and confirmed before formulas were written
- Each add-back has its own row (no rolled-up cells) with source comment showing the math
- Adj. EBITDA *excluding SBC* memo line is present below the main Adj. EBITDA row
- Continuing-ops vs reported P&L bridge is built when discontinued operations are present

## Done when

Spread is built, all formulas resolve, every numerical cell has a source comment, quarterly figures tie to annual disclosures, and Adj. EBITDA reconciles within $0.1M.
