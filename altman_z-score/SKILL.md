---
name: altman-z-score
description: Compute and interpret the Altman Z-score (bankruptcy/credit-distress score) for a company. Use this skill whenever the user asks for a Z-score, Altman score, bankruptcy probability, financial distress score, or credit-risk screen on any company — public or private, manufacturer or not. Also use when the user uploads financial statements (10-K, balance sheet, income statement) and asks about default risk, solvency, or distress probability, even if they don't say "Z-score" by name. Use when comparing the credit health of multiple companies, screening watchlists, or stress-testing a portfolio name.
---

# Altman Z-Score

Compute the Altman Z-score, pick the right variant for the company, and interpret the result against the published thresholds.

## The single most important step: pick the right variant

There are three Z-score formulas. Using the wrong one is the most common error and produces a number that looks plausible but is meaningless. Decide variant **before** computing anything.

| Company profile | Variant | Formula |
|---|---|---|
| Public + manufacturer | **Original Z-score** (Altman 1968) | Uses market value of equity |
| Private + manufacturer | **Z'-score** (Altman 1983) | Uses book value of equity |
| Non-manufacturer (any size) — services, retail, tech, financials, real estate | **Z''-score** (Altman 1995) | Drops the sales/assets ratio |
| Emerging-market company (any sector) | **Z''-EM** | Z'' plus a +3.25 constant |

Decision flow:

1. **Is the company a manufacturer?** Manufacturing means physical-goods production: industrials, autos, chemicals, hardware, food/bev, paper, building products, hearth products, office furniture, etc. If unclear, check the SIC/NAICS code or 10-K business description. Banks, insurers, REITs, software, retailers, restaurants, transportation, and most services are **not** manufacturers — use Z''.
   - **Pharma/biotech exception:** technically manufacturers, but conventionally scored with Z'' because the R&D-heavy, low-asset-turnover business model makes the Sales/TA term in original Z misleading (a successful biotech with strong pipeline can score in distress on X5). Use Z'' for pharma/biotech and note the convention.
2. **If manufacturer: is it public?** Public = stock has a market price you can observe. Use original Z. Private/no observable market cap → Z'.
3. **Emerging market?** If the company's primary listing or operations are in an emerging market, prefer Z''-EM regardless of sector. (Use Z''-EM sparingly and document the choice — the constant matters.)

Banks and insurance companies: **do not** use any Z-score. Their balance sheets aren't comparable (most "liabilities" are deposits/reserves, not debt-like). Tell the user this and suggest alternatives (CAMELS, Texas ratio, Merton/KMV).

## The five inputs (and where to find them)

All variants draw from these same line items. Get them straight before plugging into a formula.

- **WC = Working Capital** = Current Assets − Current Liabilities. Balance sheet. Can be negative; that's a real signal, don't floor at zero.
- **RE = Retained Earnings** = Accumulated retained earnings from balance sheet (equity section). Negative for companies that have lost money cumulatively (accumulated deficit) — keep the negative sign.
- **EBIT = Operating Income** = Earnings Before Interest and Taxes. Pull from income statement. **Not EBITDA.** If the company reports operating income with unusual items, use the GAAP operating income line, not adjusted/non-GAAP. Note any large one-time items (acquisition charges, impairments) and consider running a second pass on a normalized basis — flag both numbers.
- **MVE = Market Value of Equity** = current share price × basic shares outstanding (i.e., reported market cap). Original Z only. For thinly-traded small caps with stale prices or closely held shares, the market price is unreliable — fall back to Z' (book equity) and note the substitution.
- **BVE = Book Value of Equity** = total stockholders' equity from balance sheet. Z' and Z'' only.
- **TL = Total Liabilities** = total liabilities from balance sheet (current + long-term, all of it — not just interest-bearing debt).
- **TA = Total Assets** = total assets from balance sheet.
- **Sales = Net Sales / Revenue** = top line of the income statement. Original Z and Z' only (Z'' drops it).

Use the most recent fiscal-year (10-K) figures unless the user specifies LTM/quarterly. If using LTM, build LTM EBIT and Sales by adding the four trailing quarters; balance sheet items are point-in-time at the most recent quarter-end.

## The formulas

### Original Z-score (public manufacturer)
```
Z = 1.2 × (WC/TA) + 1.4 × (RE/TA) + 3.3 × (EBIT/TA) + 0.6 × (MVE/TL) + 1.0 × (Sales/TA)
```
Thresholds:
- **Z > 2.99** → Safe zone
- **1.81 ≤ Z ≤ 2.99** → Grey zone (caution)
- **Z < 1.81** → Distress zone (high bankruptcy probability within 2 years)

### Z'-score (private manufacturer)
```
Z' = 0.717 × (WC/TA) + 0.847 × (RE/TA) + 3.107 × (EBIT/TA) + 0.420 × (BVE/TL) + 0.998 × (Sales/TA)
```
Thresholds:
- **Z' > 2.90** → Safe
- **1.23 ≤ Z' ≤ 2.90** → Grey
- **Z' < 1.23** → Distress

### Z''-score (non-manufacturer)
```
Z'' = 6.56 × (WC/TA) + 3.26 × (RE/TA) + 6.72 × (EBIT/TA) + 1.05 × (BVE/TL)
```
Thresholds:
- **Z'' > 2.60** → Safe
- **1.10 ≤ Z'' ≤ 2.60** → Grey
- **Z'' < 1.10** → Distress

### Z''-EM (emerging market, any sector)
```
Z''-EM = 3.25 + 6.56 × (WC/TA) + 3.26 × (RE/TA) + 6.72 × (EBIT/TA) + 1.05 × (BVE/TL)
```
The +3.25 constant standardizes the score so a result of 0 ≈ U.S. D-rated (default) equivalent. Bond-rating equivalents (rough, from Altman): Z''-EM of 8.15 ≈ AAA, 5.65 ≈ BBB, 4.15 ≈ BB, 2.50 ≈ B, 0 ≈ D. Useful for sovereign-skewed credit work.

## Output format

Always present the result using the variant-specific template below. Coefficients are pre-filled so you only fill in the ratios and products.

### Original Z (public manufacturer)
```
Altman Z-Score: [Company Name] (FY[year] or LTM as of [date])
Variant used: Original Z — [one-line reason]

Inputs ($ millions unless noted):
  Working Capital (WC):           $X
  Retained Earnings (RE):         $X
  EBIT:                           $X
  Market Value of Equity (MVE):   $X
  Total Liabilities (TL):         $X
  Total Assets (TA):              $X
  Sales:                          $X

Component scores:
  X1 = WC/TA      = 0.XX  ×  1.2   =  0.XX
  X2 = RE/TA      = 0.XX  ×  1.4   =  0.XX
  X3 = EBIT/TA    = 0.XX  ×  3.3   =  0.XX
  X4 = MVE/TL     = 0.XX  ×  0.6   =  0.XX
  X5 = Sales/TA   = 0.XX  ×  1.0   =  0.XX
                                      ────────
  Z-score                         =    X.XX

Zone: [Safe / Grey / Distress] (thresholds: <1.81 distress, 1.81–2.99 grey, >2.99 safe)

Interpretation: [1–3 sentences. Note which components are pulling the score up or down. Flag any unusual items in EBIT or accounting noise. If grey or distress, suggest what the user should look at next.]
```

### Z' (private manufacturer)
```
Altman Z'-Score: [Company Name] (FY[year] or LTM as of [date])
Variant used: Z' — [one-line reason]

Inputs ($ millions unless noted):
  Working Capital (WC):           $X
  Retained Earnings (RE):         $X
  EBIT:                           $X
  Book Value of Equity (BVE):     $X
  Total Liabilities (TL):         $X
  Total Assets (TA):              $X
  Sales:                          $X

Component scores:
  X1 = WC/TA      = 0.XX  ×  0.717 =  0.XX
  X2 = RE/TA      = 0.XX  ×  0.847 =  0.XX
  X3 = EBIT/TA    = 0.XX  ×  3.107 =  0.XX
  X4 = BVE/TL     = 0.XX  ×  0.420 =  0.XX
  X5 = Sales/TA   = 0.XX  ×  0.998 =  0.XX
                                      ────────
  Z'-score                        =    X.XX

Zone: [Safe / Grey / Distress] (thresholds: <1.23 distress, 1.23–2.90 grey, >2.90 safe)

Interpretation: [1–3 sentences.]
```

### Z'' (non-manufacturer)
```
Altman Z''-Score: [Company Name] (FY[year] or LTM as of [date])
Variant used: Z'' — [one-line reason]

Inputs ($ millions unless noted):
  Working Capital (WC):           $X
  Retained Earnings (RE):         $X
  EBIT:                           $X
  Book Value of Equity (BVE):     $X
  Total Liabilities (TL):         $X
  Total Assets (TA):              $X

Component scores:
  X1 = WC/TA      = 0.XX  ×  6.56  =  0.XX
  X2 = RE/TA      = 0.XX  ×  3.26  =  0.XX
  X3 = EBIT/TA    = 0.XX  ×  6.72  =  0.XX
  X4 = BVE/TL     = 0.XX  ×  1.05  =  0.XX
                                      ────────
  Z''-score                       =    X.XX

Zone: [Safe / Grey / Distress] (thresholds: <1.10 distress, 1.10–2.60 grey, >2.60 safe)

Interpretation: [1–3 sentences.]
```

### Z''-EM (emerging market, any sector)
```
Altman Z''-EM Score: [Company Name] (FY[year] or LTM as of [date])
Variant used: Z''-EM — [one-line reason]

Inputs ($ millions unless noted):
  Working Capital (WC):           $X
  Retained Earnings (RE):         $X
  EBIT:                           $X
  Book Value of Equity (BVE):     $X
  Total Liabilities (TL):         $X
  Total Assets (TA):              $X

Component scores:
  Constant                              =  3.25
  X1 = WC/TA      = 0.XX  ×  6.56  =  0.XX
  X2 = RE/TA      = 0.XX  ×  3.26  =  0.XX
  X3 = EBIT/TA    = 0.XX  ×  6.72  =  0.XX
  X4 = BVE/TL     = 0.XX  ×  1.05  =  0.XX
                                      ────────
  Z''-EM score                    =    X.XX

Bond-rating equivalent (rough): 8.15≈AAA, 5.65≈BBB, 4.15≈BB, 2.50≈B, 0≈D.

Interpretation: [1–3 sentences.]
```

## Common pitfalls to flag

- **EBITDA instead of EBIT** — adds back D&A and inflates X3. Always use EBIT.
- **Total debt instead of total liabilities** in X4 — denominator should include accounts payable, accrued expenses, deferred tax, pension obligations, lease liabilities, everything. Using only debt overstates X4.
- **Book equity instead of market equity** in original Z — drops X4 substantially for asset-light or beaten-down stocks. Use market cap.
- **One-year EBIT distortion** — recent acquisitions, impairments, or restructuring can swing EBIT massively. If GAAP EBIT contains >5% of sales in unusual charges, compute Z twice (reported and normalized) and present both. Note which is which.
- **Negative retained earnings** — keep the negative sign; an accumulated deficit is informative.
- **Structurally negative working capital** — retailers, restaurants, and some subscription businesses run on negative WC by design (suppliers extend credit while customers pay cash/upfront). For these business models, a negative X1 is normal and not a distress signal in isolation. Note this in interpretation rather than over-weighting it.
- **Off-balance-sheet items** — operating leases (now on balance sheet under ASC 842 / IFRS 16) are captured. Pension underfunding, contingent liabilities, and guarantees are not — note if material.
- **Goodwill-heavy balance sheets** — TA may be inflated by goodwill from past acquisitions, which mechanically lowers most ratios. Don't adjust the formula, but mention it in interpretation if goodwill is >30% of TA.
- **Pre-IPO or recently IPO'd companies** — RE may not reflect the operating history (e.g., reset at reorganization). Note the limitation.

## When the user gives a ticker but no statements

Pull the most recent 10-K from the company's IR page or SEC EDGAR. Use the consolidated balance sheet and income statement. Show the user the source year and confirm the variant choice before computing.

## When the user gives partial data

Ask only for what's missing. Don't ask for things you can derive (e.g., if given current assets and current liabilities, compute WC yourself). If the user provides only an income statement, you can't compute Z — say so and ask for the balance sheet.

## Multi-year trends

If the user wants a time series, compute Z for each fiscal year and present a small table. The trend matters more than any single point — a Z-score declining 0.5 per year toward the distress threshold is more actionable than a flat 2.0.

## Don't apply to

- Banks, insurance companies, broker-dealers, asset managers — balance sheet structure breaks the model
- Recently-formed companies (<3 years operating history) — RE component isn't meaningful
- Companies in active reorganization or post-bankruptcy emergence — accounting is reset
- Holding companies that consolidate disparate businesses — pick the dominant operating segment if possible, or note the limitation
