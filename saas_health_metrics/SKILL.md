---
name: saas-health-metrics
description: Assess the operational and financial health of a public SaaS / subscription-software company using the standard public-SaaS metric stack (Rule of 40, NRR, GRR, gross margin, FCF margin, Magic Number, CAC payback, runway). Use this skill whenever the user asks about SaaS metrics, software company health, Rule of 40, net revenue retention, NRR, GRR, magic number, CAC payback, ARR, recurring revenue, subscription business, growth-stage software, or an IPO software company. Also use when an Altman Z-score or other GAAP-earnings credit model is being misapplied to a software name — SaaS GAAP earnings are systematically distorted by stock-based compensation and growth-investment expensing, and the conventional credit lens fails. Use for screening watchlists of software comps, evaluating an S-1, or sizing distress vs. fundability for a private SaaS round.
---

# SaaS Health Metrics

Assess a SaaS / subscription-software company across an eight-metric stack and assign a composite health zone. This is a framework, not a single formula.

## The single most important step: don't apply this to a non-SaaS company

The most common error is running this stack on a hardware OEM, a services/consulting firm, or a transactional-license vendor and reading the results literally. NRR and Magic Number are meaningless without recurring revenue. **Confirm the business model is recurring before computing anything.**

| Company profile | Apply this skill? |
|---|---|
| Pure-play SaaS (Salesforce, HubSpot, Zoom) | **Yes** |
| Subscription / recurring software (Adobe Creative Cloud, Microsoft 365 segment) | **Yes, with notes** |
| Vertical SaaS (Veeva, Procore, Toast subscription line) | **Yes** |
| Marketplace with recurring take rate (Shopify subscriptions tier) | **Yes, on the recurring segment only** |
| Usage-based / consumption (Snowflake, Datadog, MongoDB) | **Yes, but NRR is the dominant signal — Magic Number is noisier** |
| Hardware company (Cisco, Apple) | **No** — use traditional industrial metrics |
| Services / consulting (Accenture, IBM Global Services) | **No** — use utilization, billable headcount, gross profit per consultant |
| Transactional / one-time license (legacy enterprise) | **No** — recurring metrics don't apply |
| Services-heavy software (>30% revenue from implementation/services) | **No** — gross margin and NRR are distorted |
| Pre-revenue or sub-$10M ARR | **No** — numbers too noisy; use product/cohort analysis instead |
| Freemium / ad-supported consumer apps | **No** — DAU/MAU/ARPU framework is the right lens |

Borderline: **Adobe-style hybrid** (subscription + perpetual residue) — score the subscription segment if disclosed; otherwise note the consolidation distortion. **Snowflake-style consumption pricing** — NRR remains the headline metric (often >150%), but Magic Number and CAC Payback are noisier because revenue is back-loaded relative to S&M spend.

## When the conventional lens fails

GAAP operating income for SaaS is dominated by two non-economic drags: (1) stock-based compensation (SBC), which is a real dilution cost but not a cash cost, and (2) growth-stage S&M spend, which expenses customer-acquisition investment immediately while the LTV accrues over years. **Result: a healthy SaaS company can show GAAP losses for a decade and still compound shareholder value.** Altman Z-scores, P/E ratios, and EBIT-margin screens systematically flag healthy SaaS as distressed. Use this stack instead.

## The metric stack

Eight metrics. Compute all of them. Each has its own threshold band.

### 1. Rule of 40

```
Rule of 40 = YoY Revenue Growth % + FCF Margin %
```

**Where to find inputs:** Revenue from income statement (10-K/10-Q top line). FCF = Cash from Operations − CapEx, both from the cash flow statement. Use trailing twelve months (LTM) for both, or most-recent-completed fiscal year.

**Thresholds:**
- **≥ 60** — Top quartile (best-in-class growth and profitability)
- **40 – 60** — Healthy
- **20 – 40** — Grey (acceptable for early-stage, concerning for mature)
- **< 20** — Concerning

**What it tells you:** The single best summary metric for SaaS. Rewards either fast growth at break-even, or modest growth at strong profitability — but penalizes "neither growing nor profitable." Bessemer State of the Cloud and Meritech 5C use this as the headline.

### 2. Net Revenue Retention (NRR)

```
NRR = (Starting ARR + Expansion − Contraction − Churn) / Starting ARR
```

Measured on a cohort of customers present at the start of the period (typically 12 months earlier), looking at where that same cohort's ARR sits today.

**Where to find inputs:** Investor presentations, S-1, supplemental disclosure. Often reported as "dollar-based net retention" or "net dollar retention." Most SaaS companies disclose it; some only at IPO and select moments after. **If not disclosed, mark as "imputed" or "n/a" — do not fabricate.**

**Thresholds:**
- **≥ 130%** — Best-in-class (Snowflake, Datadog at peak)
- **110 – 130%** — Healthy
- **100 – 110%** — Grey (treading water on cohort basis)
- **< 100%** — Concerning (cohort is shrinking)

**What it tells you:** The most important SaaS metric after Rule of 40. NRR > 100% means the existing customer base alone grows revenue without a single new logo. NRR < 100% means the company is on a customer-acquisition treadmill.

### 3. Gross Revenue Retention (GRR)

```
GRR = (Starting ARR − Contraction − Churn) / Starting ARR
```

Same cohort math as NRR but **excludes expansion**. Caps at 100%.

**Where to find inputs:** Less commonly disclosed than NRR. S-1s often include it; mature public filers sometimes do not. Cohort tables in investor decks.

**Thresholds:**
- **≥ 95%** — Best-in-class (sticky enterprise)
- **90 – 95%** — Healthy
- **85 – 90%** — Grey
- **< 85%** — Concerning (real churn problem hiding under healthy NRR)

**What it tells you:** The honest churn signal. A company can post 120% NRR while losing 20% of customers if expansion within survivors is strong — GRR exposes this. Always pair NRR with GRR if both are available.

### 4. GAAP Gross Margin

```
Gross Margin % = (Revenue − Cost of Revenue) / Revenue
```

**Where to find inputs:** Top of the income statement. Use **GAAP** gross margin for cross-company comparison; non-GAAP often excludes amortization of acquired intangibles and SBC in COGS, which inflates margin.

**Thresholds:**
- **> 85%** — Best-in-class (pure software, mature scale)
- **75 – 85%** — Healthy (typical SaaS)
- **65 – 75%** — Grey (consumption-pricing or hosting-heavy is fine here; Snowflake ~70%)
- **< 65%** — Concerning for SaaS (likely services-heavy or infrastructure-heavy)

**What it tells you:** The structural ceiling on profitability. Gross margin sets the maximum fraction of every revenue dollar available for S&M, R&D, G&A, and profit. A 65% gross-margin business cannot become a 30% operating-margin business at scale.

### 5. FCF Margin

```
FCF Margin % = (Cash from Operations − CapEx) / Revenue
```

**Where to find inputs:** Cash flow statement. Use LTM. Do **not** add SBC back — see pitfalls.

**Thresholds:**
- **> 25%** — Best-in-class (mature, scaled)
- **10 – 25%** — Healthy
- **0 – 10%** — Grey (early-stage acceptable; mature concerning)
- **< 0%** — Concerning unless growth > 30% (then check Rule of 40)

**What it tells you:** The honest profitability number for SaaS. Operating income is distorted by SBC and one-time items; FCF captures actual cash generation. Pair with revenue growth — negative FCF at 50% growth is normal; negative FCF at 10% growth is a problem.

### 6. Magic Number

```
Magic Number = 4 × (Q Revenue − Prior Q Revenue) / Prior Q S&M Spend
```

The 4× annualizes the quarterly revenue increment. Some variants use gross-profit increment instead of revenue — note which.

**Where to find inputs:** Quarterly income statements (10-Q). S&M must be reported as a separate line; if bundled with G&A, you cannot compute this cleanly.

**Thresholds:**
- **> 1.0** — Efficient growth ("step on the gas")
- **0.5 – 1.0** — OK (typical scaled SaaS)
- **< 0.5** — Inefficient (S&M not converting to revenue)

**What it tells you:** S&M payback efficiency. A magic number above 1 means a dollar of S&M generates more than a dollar of new annualized revenue within a year — a green light to invest more aggressively. Below 0.5 means the growth machine is stalling. Volatile quarter-to-quarter; smooth across 2–4 quarters.

### 7. CAC Payback Period

```
CAC Payback (months) = CAC / (ARPA × Gross Margin)  × 12
```

Where CAC = (Sales & Marketing spend over period) / (new customers acquired in period), and ARPA = average revenue per account (annualized). Use **gross-margin-adjusted** form — payback in gross profit, not revenue. Variants: blended CAC (all S&M / all new customers) vs. new-customer-only CAC (some S&M attributed to expansion). State which.

**Where to find inputs:** S-1, investor presentations, sometimes implied from cohort disclosures. Public filers rarely disclose enough to compute cleanly post-IPO; often imputed.

**Thresholds:**
- **< 12 months** — Excellent (SMB / PLG often here)
- **12 – 24 months** — Healthy (typical mid-market enterprise SaaS)
- **24 – 36 months** — Grey (acceptable for large enterprise / multi-year contracts)
- **> 36 months** — Concerning

**What it tells you:** How long until a new customer pays back its acquisition cost in gross profit. Combined with NRR, it determines LTV/CAC. A 24-month payback with 120% NRR is a healthy machine; a 24-month payback with 95% NRR is broken.

### 8. Cash Runway

```
Quarterly Burn = max(0, − FCF_quarterly)
Runway (quarters) = (Cash + Short-term investments) / Quarterly Burn
```

Use FCF-based burn, **not** GAAP net income. For FCF-positive companies, runway is **infinite** — flag explicitly rather than computing a meaningless number.

**Where to find inputs:** Cash and short-term investments from balance sheet (current assets section). FCF from cash flow statement.

**Thresholds (only meaningful for cash-burning companies):**
- **Infinite (FCF-positive)** — Healthy
- **> 24 months** — Healthy
- **12 – 24 months** — Grey (capital raise should be planned)
- **< 12 months** — Concerning (capital raise is urgent and dilutive risk is high)

**What it tells you:** How long the company can fund itself without raising capital. The hard floor under everything else. A great Rule of 40 with 6 months of runway is still a financing problem.

## Composite scoring

Map each of the 8 metrics to {Healthy, Grey, Concerning} using the thresholds above. Skip (with explicit "n/a") any metric you cannot source — do not impute aggressively. Count the bands across the metrics you did compute.

**Verdict rule (deterministic):**
- **Healthy zone** — ≥ 6 metrics Healthy AND 0 Concerning
- **Watch zone** — anything between Healthy and Concerning, OR 1 Concerning with ≥ 5 Healthy
- **Concerning zone** — ≥ 3 Concerning, OR Cash Runway is Concerning, OR (NRR Concerning AND Rule of 40 Concerning)

Cash Runway and NRR are **veto metrics**: a Concerning runway alone forces Concerning verdict regardless of the others; a Concerning NRR forces at least Watch.

## Output format

Always present results using the template below. Fill in only what you have; mark unsourceable metrics "n/a (not disclosed)."

```
SaaS Health Metrics: [Company Name] (LTM as of [period] / FY[year])
Business model: [pure-play SaaS / consumption-based / hybrid / vertical SaaS]
Stage: [pre-IPO / recently public / scaled / mature]

Metrics:
                                  Value      Threshold band              Zone
  1. Rule of 40              =    XX.X%      ≥40 healthy / ≥60 elite     [Healthy/Grey/Concerning]
  2. NRR                     =     XXX%      ≥110 healthy / ≥130 elite   [...]
  3. GRR                     =     XX%       ≥90 healthy / ≥95 elite     [...]
  4. GAAP Gross Margin       =    XX.X%      75–85 healthy / >85 elite   [...]
  5. FCF Margin              =    XX.X%      10–25 healthy / >25 elite   [...]
  6. Magic Number            =    X.XX       >1 efficient / 0.5–1 ok     [...]
  7. CAC Payback             =    XX mo      12–24 healthy / <12 elite   [...]
  8. Cash Runway             =    XX mo      >24 healthy / infinite=FCF+ [...]

Tally: [N] Healthy / [N] Grey / [N] Concerning / [N] n/a

Composite verdict: [Healthy / Watch / Concerning]

Interpretation: [3–5 sentences. Lead with what's working. Then what's not. Call out any veto metric (runway, NRR). Note disclosure gaps and any imputed values. Close with what to watch next quarter or what additional disclosure would change the verdict.]

Data quality notes:
  - NRR source: [reported / imputed / n/a]
  - GRR source: [reported / imputed / n/a]
  - CAC Payback assumption: [blended / new-customer-only]
  - Gross margin basis: [GAAP / non-GAAP — and why]
  - FCF basis: [GAAP FCF including SBC cash effects, no add-back]
```

## Common pitfalls / data-quality notes

- **NRR vs GRR confusion.** NRR includes upsell/expansion; GRR does not. Most companies report only NRR and call it "retention." A company can post 120% NRR while losing 15% of logos a year — GRR exposes this. Always say which one you have.
- **ARR vs revenue.** ARR is an annualized snapshot of recurring contracts at a point in time; revenue is realized over the period. ARR ≠ revenue × 4 for any quarter; don't mix them in a single ratio. Rule of 40 uses revenue growth, not ARR growth (though ARR growth is fine if disclosed and consistent).
- **Implied vs reported NRR.** Many mature public SaaS companies disclose NRR only sporadically (annual letter, key quarters). If only cohort dollar figures are available, you can back into NRR but flag it as imputed. **Do not fabricate** — write "n/a" if you cannot defend the number.
- **GAAP vs non-GAAP gross margin.** Non-GAAP gross margin commonly excludes amortization of acquired intangibles and SBC in COGS — this inflates margin by 200–500 bps. **Use GAAP for cross-company comparison.** State the basis.
- **SBC and FCF.** Pure-GAAP FCF *does* include the cash effects of SBC (mainly tax withholdings on RSU vesting) but **not** the SBC expense itself. Many companies and sell-side analysts report "FCF excluding SBC" or use non-GAAP operating income with SBC added back — both overstate true profitability. **This skill uses GAAP FCF as reported on the cash flow statement.** If the user wants SBC-adjusted, compute it as a second pass and show both.
- **Magic Number requires clean S&M attribution.** If the company bundles S&M with G&A or doesn't break it out (some smaller filers), the formula breaks. Mark n/a rather than guessing.
- **CAC Payback formula variants.** Gross-margin-adjusted vs. raw revenue; blended vs. new-customer-only S&M; using ARR per new logo vs. revenue per new logo. Different conventions can swing the number 30–50%. Pick one and stick with it across the comp set; this skill defaults to gross-margin-adjusted, blended, ARR-based.
- **Recently-IPO'd companies.** The S-1 typically discloses everything (NRR, GRR, CAC, cohort tables); 10-Qs in the first 1–2 years often regress to minimum disclosure. Some metrics may be uncomputable for several quarters post-IPO.
- **Consumption-pricing distortion.** Snowflake-style usage-based revenue lags S&M spend more than seat-based subscriptions. Magic Number and CAC Payback look weaker than the underlying economics; NRR is the dominant compensating signal (often 150%+).
- **Hosting and infrastructure intensity.** AI-native and data-platform SaaS run lower gross margins (60–75%) because GPU/compute is COGS. Don't read 70% gross margin as broken if the business is consumption-based and growing 50%+.
- **Negative working capital is normal.** SaaS deferred revenue (annual prepay) creates structurally negative working capital. This is healthy, not a distress signal. Don't run an Altman Z and panic on the WC term.
- **One-time deferred-revenue resets at acquisition.** GAAP haircuts deferred revenue on acquired entities, mechanically suppressing post-deal revenue and inflating GRR/NRR comparability issues. Note if the company has done a large acquisition in the LTM window.

## Reference Python snippet

Pulls revenue, FCF, gross margin, and cash from yfinance for a public ticker; computes Rule of 40, GAAP gross margin, FCF margin, and runway. **NRR, GRR, Magic Number, and CAC Payback are not in yfinance** — these come from investor presentations / S-1 and must be supplied manually.

```python
import yfinance as yf

def saas_quick_stats(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    fin = t.financials                  # annual income statement
    cf  = t.cashflow                    # annual cash flow
    bs  = t.balance_sheet               # annual balance sheet

    rev_now  = float(fin.loc["Total Revenue"].iloc[0])
    rev_prev = float(fin.loc["Total Revenue"].iloc[1])
    cogs     = float(fin.loc["Cost Of Revenue"].iloc[0])
    cfo      = float(cf.loc["Operating Cash Flow"].iloc[0])
    capex    = float(cf.loc["Capital Expenditure"].iloc[0])  # negative
    fcf      = cfo + capex                                   # capex is negative
    cash     = float(bs.loc["Cash And Cash Equivalents"].iloc[0])
    sti      = float(bs.loc.get("Other Short Term Investments", [0]).iloc[0]) \
               if "Other Short Term Investments" in bs.index else 0.0

    growth_pct = (rev_now / rev_prev - 1) * 100
    gm_pct     = (rev_now - cogs) / rev_now * 100
    fcfm_pct   = fcf / rev_now * 100
    rule40     = growth_pct + fcfm_pct
    runway_q   = "infinite (FCF+)" if fcf >= 0 else (cash + sti) / (-fcf / 4)

    return dict(ticker=ticker, growth=growth_pct, gross_margin=gm_pct,
                fcf_margin=fcfm_pct, rule40=rule40, runway_quarters=runway_q)

# print(saas_quick_stats("CRM"))
```

What is auto-pullable from yfinance: revenue growth, GAAP gross margin, FCF margin, Rule of 40, cash runway. **What the user must supply manually: NRR, GRR, Magic Number (needs clean quarterly S&M), CAC Payback (needs ARPA and new-customer count).** For a comprehensive read, prompt the user for the IR-deck disclosures or note the gaps in the output.

## When the user gives a ticker but no statements

Pull the most recent 10-K and 10-Q from EDGAR or yfinance. Compute the four auto-sourceable metrics (Rule of 40, gross margin, FCF margin, runway). For NRR/GRR/Magic Number/CAC Payback, check the company's most recent investor presentation or quarterly shareholder letter — most public SaaS companies disclose NRR there. If unavailable, mark n/a and produce a partial verdict noting the disclosure gap.

## When the user gives partial data

Compute what you can. Mark missing metrics n/a. Produce the composite verdict on the available subset, but note in the interpretation that the verdict is partial. Do not impute NRR or CAC Payback aggressively — these are the most-mis-cited numbers and a wrong imputation is worse than a missing one.

## Multi-period trends

Compute the stack for 3–5 consecutive periods (annual or quarterly) and present a small table. Trends matter more than levels — a Rule of 40 declining from 55 → 45 → 35 over three years is more actionable than a flat 40, even though both could land "Healthy" on a single-period read. NRR specifically tends to lead the rest of the stack by 2–4 quarters; falling NRR is the early warning.

## Don't apply to

- Hardware companies (Cisco, Apple, Dell) — gross margin band is wrong; NRR/Magic Number meaningless
- Services / consulting firms (Accenture, IBM Global Services) — utilization, not retention, is the right lens
- Transactional or perpetual-license vendors — no recurring revenue base
- Services-heavy software (>30% revenue from implementation) — gross margin and retention metrics are distorted
- Pre-revenue or sub-$10M ARR — numbers too noisy; use product/cohort analytics
- Companies in the middle of a subscription transition (e.g., Adobe 2012–2015 era) — apples-to-oranges across periods
- Freemium / pure-ad-supported consumer apps — DAU/MAU/ARPU is the right framework
- Banks, insurers, asset managers — not software
