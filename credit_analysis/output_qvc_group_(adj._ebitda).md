# CREDIT ANALYSIS: QVC Group, Inc. — Financial Spread
**As of**: 2026-05-20    **Horizon**: 12 months    **Analyst**: (assign)

---

## EXECUTIVE SUMMARY

| Metric | Value |
|---|---|
| **Headline 1-Year PD** | **99.99%** |
| **Internal Rating** | **10 / 10 (Distressed)** |
| **S&P Equivalent** | **C/D** |
| **PD Range Across Methods** | 39.87% – 99.99% |
| **Altman Z''** | -5.75 (distress) |
| **Basis** | max(Altman->PD, Zmijewski, Ohlson) — structural models unavailable |

QVC Group, Inc. — Financial Spread operates in Video & Online Commerce (Retail) — QVC, HSN, Cornerstone Brands. Headline 1-year PD of 99.99% maps to an internal rating of 10/10 (Distressed), S&P-equivalent C/D. The dominant driver is leverage (debt/ebitda) (7.5x).

*Unfamiliar with the terms above? See "How to Read This Memo" below for definitions of PD, internal rating, the blending logic, and how to interpret sensitivity and scenarios.*

---

## HOW TO READ THIS MEMO

**Probability of Default (PD)** is our estimated probability that this credit experiences a credit event — missed debt service, bankruptcy filing, or material restructuring — within the next 12 months. A 46% PD does NOT mean "this company will default with 46% certainty." It means: across a population of credits with these financial characteristics, historical default frequency was roughly 46 of 100 within a year. It's a frequency calibrated against bankruptcy panels, not a fate.

Two flavors exist. **Actuarial PD** is the observed historical default rate among similar credits (what the accounting models in this memo produce — Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover). **Risk-neutral PD** is the default probability priced into bond/CDS spreads; it embeds a risk premium and typically reads 2-5x the actuarial figure (what the structural models produce — Merton, CreditGrades, CHS, naive DD, CDS-implied). The blended headline mixes these by design; treat it as a band, not a point.

**Internal Rating (1-10)** is a 10-tier scale derived from the blended PD. Tier 1 = highest quality (PD < 0.1%); tier 10 = distressed (PD >= 50%). Tiers 1-5 map to investment-grade S&P equivalents (AAA-BBB); 6-7 to crossover/sub-IG (BB-B); 8-10 to deep speculative/distressed (B-C). The rating tier drives the default recommendation tier — Accept, Accept with conditions, Conditional decline, or Decline — though specific risk drivers (covenant breaches, going concern, trend deterioration) override the default verdict where warranted.

**S&P Equivalent** is a standard S&P rating (AAA through C/D) backed out from the blended PD via historical S&P default-rate-by-rating tables. It's provided for external comparability; most credit committees and counterparty-risk frameworks are denominated in S&P-style ratings. Not an opinion of S&P — a translation.

**Headline Blend** — we don't pick one model; we blend the most relevant family based on the firm's profile:
- *Public, low-leverage* (debt/equity < 10%): Hybrid PD = capital-structure-weighted average of Merton and Zmijewski. The market view dominates when debt is small relative to equity; the accounting view contributes more as leverage rises.
- *Public, moderate-to-high leverage*: simple average of Merton + CreditGrades + CHS — three structural views, less dependent on any single model's assumptions.
- *Private*: maximum of available accounting PDs (Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover). Conservative choice — we take the most pessimistic read since private credits have less signal than public.

**PD Range Across Methods** is the spread between the lowest and highest model output. Wide dispersion is informative: it tells you the rating is unstable and which lens (structural vs accounting) deserves more weight given what you observe.

**Sensitivity Analysis** re-runs the headline model with one variable perturbed (revenue +/-10%, EBIT margin +/-200 bps, total debt +/-20%), holding everything else constant. Shows fragility to single-variable shocks. A rating that holds across all perturbations is robust; one that swings is fragile to that variable.

**Scenario Analysis** is multi-variable combined stress, calibrated to historical downturn severity. "Mild stress" approximates a typical recession (rev -5%, margin -100 bps, cash -10%); "Severe stress" approximates a deeper recession or sector dislocation (rev -15%, margin -300 bps, cash -25%, refi cost +20%). Compare base PD to severe PD to size the downside.

---

## KEY CREDIT METRICS

*Standard credit ratios — the building blocks for everything below.*

| Metric | Value |
|---|---|
| Leverage | n/a |
| Debt / EBITDA | 7.51x |
| Interest Coverage (EBIT / IntExp) | -4.23x |
| Current Ratio | 0.63x |

---

## KEY RISK DRIVERS

*Ranked by severity. Severe-tier drivers (covenant breaches, going concern, deep cash burn) drive the recommendation more than the headline PD does.*

1. **Leverage (Debt/EBITDA)**: 7.5x — Very high leverage (>6.0x); limited debt capacity
2. **Interest coverage (EBIT/IntExp)**: -4.23x — EBIT does not cover interest expense — severe
3. **Liquidity (current ratio)**: 0.63x — Current liabilities exceed current assets — working-capital deficit
4. **Equity volatility (annualized)**: 235% — Vol > 100% — market is pricing extreme uncertainty
5. **1-year equity return**: -96% — Equity down >50% — market signaling deterioration

---

## METHODOLOGY

*We don't pick one model; we run many. The convergence (or divergence) across families is the read.*

We assessed credit risk through **three complementary lenses**, each capturing
something the others miss. No single model is sufficient for a credit
decision; the convergence (or divergence) across them is the read.

**Structural credit models** (market-implied) — derive default probability
from the volatility and current value of equity, treating equity as a call
option on enterprise value with strike = face value of debt. They incorporate
the market's forward-looking view of asset value and risk.
- *Merton DD (1974)*: the seminal KMV-style structural model. Strongest for
  moderate-to-high leverage public firms with liquid equity.
- *CreditGrades (2002)*: extends Merton with a stochastic default barrier;
  produces fatter tails for short-horizon default events.
- *Bharath-Shumway naive DD (2008)*: closed-form approximation to Merton;
  empirically as predictive as the iterative solve, sometimes more.
- *Campbell-Hilscher-Szilagyi 2008*: hazard-rate logit combining market and
  accounting variables (vol, returns, market cap, ROA, leverage, cash, M/B,
  price).

**Accounting-based models** (financial-statement-driven) — derive default
probability from financial-statement ratios calibrated against historical
bankruptcy outcomes. Work for private firms where market data is unavailable.
- *Altman Z (1968)*: 5-variable discriminant score; the most widely-recognized
  bankruptcy predictor. We use the Hillegeist (2004) logit calibration to map
  Z to a PD band.
- *Zmijewski X (1984)*: logit regression on ROA, leverage, liquidity;
  produces PD on [0, 1] directly. Conservative on leverage.
- *Ohlson O (1980)*: 9-variable logit, original "O-score." We use a
  simplified form (single-period inputs, FCF as FFO proxy).
- *Beaver (1966)*: univariate CFO/TL — the original bankruptcy ratio,
  surprisingly predictive 5 years out.
- *Springate (1978), Fulmer (1984), Grover (2001)*: variant accounting
  scores; Fulmer was calibrated specifically for smaller firms (~$5M-$50M
  sales), most relevant for typical private/middle-market analysis.

**Market-implied (when CDS available)** — pure market-data signals.
- *CDS-implied PD*: from the credit triangle approximation. Risk-neutral PD,
  not actuarial; typically 2-5x larger than actuarial PD due to embedded
  risk premium.

A **blended headline PD** is selected based on the firm's profile:
- Public + low leverage (< 10% debt/equity): Hybrid PD (capital-structure-weighted Merton+Zmijewski)
- Public + moderate-to-high leverage: mean of Merton + CreditGrades + CHS
- Private: max of available accounting PDs (conservative)

**Ran for this credit**: Altman -> PD, Ohlson, Zmijewski.
**Skipped (inputs unavailable)**: Bharath-Shumway Naive DD, CDS-Implied, CHS Hazard, CreditGrades, Hybrid PD, Merton DD.

| Method | Family | PD | What this tells us |
|---|---|---|---|
| Merton DD | Structural | — | skipped — requires equity vol and equity value; not available |
| CreditGrades | Structural | — | skipped — missing equity vol or zero debt; first-passage model degenerate |
| Hybrid PD | Structural+Accounting | — | skipped — structural model unavailable |
| Bharath-Shumway Naive DD | Structural | — | skipped — requires equity vol, debt, and 1y equity return |
| CHS Hazard | Structural+Accounting | — | skipped — requires equity vol, market cap, last price, and accounting inputs |
| Altman -> PD | Accounting | 99.99% | Altman Z'' = -5.75 (distress); Hillegeist-style PD calibration |
| Zmijewski | Accounting | 99.33% | Accounting logit X = 5.00 |
| Ohlson | Accounting | 39.87% | Accounting 9-var logit O = -0.41 (simplified — see SKILL.md) |
| CDS-Implied | Market | — | skipped — no CDS spread provided |
| Beaver (CFO/TL) | Accounting | — | skipped — Beaver not computed — fcf_ttm missing |
| Springate Z | Accounting | 25.00% | score=-0.897 (distress); Springate Z = -0.897 (distress) — fails the 0.862 threshold; combined working capital + earnings + asset turnover signal weak [EBIT used in place of NI-before-tax; small upward bias on B & C] |
| Fulmer H | Accounting | — | skipped — Fulmer not computed — fcf_ttm missing |
| Grover G | Accounting | 28.00% | score=-1.402 (distress); Grover G = -1.402 (distress) — emerging-market modified Altman; below -0.02 threshold |

**Read across methods.** Large dispersion (39.87%-99.99%) across methods. Headline is best read as a band, not a point — the underlying models disagree on the magnitude of distress.

---

## SENSITIVITY ANALYSIS

*Single-variable shocks. Watch whether the rating moves; a stable rating across perturbations is conviction. The model is most sensitive to margin compression for asset-heavy names and to leverage for cash-flow-poor names.*

| | Base | Rev -10% | Rev +10% | Margin -200bp | Margin +200bp | Debt +20% | Debt -20% |
|---|---|---|---|---|---|---|---|
| **Headline PD** | 99.99% | 99.98% | 99.99% | 99.99% | 99.98% | 99.99% | 99.99% |
| **Internal Rating** | 10 | 10 | 10 | 10 | 10 | 10 | 10 |
| **S&P Equivalent** | C/D | C/D | C/D | C/D | C/D | C/D | C/D |

---

## SCENARIO ANALYSIS

*Combined stress — base case, typical recession, deep recession. The severe-stress PD is the downside boundary the recommendation should price.*

| | Base | Mild Stress | Severe Stress |
|---|---|---|---|
| **Headline PD** | 99.99% | 99.99% | 99.98% |
| **Internal Rating** | 10 | 10 | 10 |
| **S&P Equivalent** | C/D | C/D | C/D |
| **Key Change** | — | rev -5%, margin -100bps, cash -10% | rev -15%, margin -300bps, cash -25%, refi cost +20% |

---

## LIMITATIONS

*Items the reader should know are approximations, simplifications, or assumptions baked into the framework.*

- Ohlson O-Score uses simplified inputs (FCF as FFO proxy; single-period NI history; GNP deflator fixed). Treat as ordinal.
- Altman -> PD via illustrative Hillegeist-style calibration. PD band is approximate; the Altman zone/score itself is the more defensible read.
- PDs scaled across horizons via constant-hazard P(default by T) = 1 - (1 - PD_1y)^T; assumes hazard rate stable across the year.
- Sensitivity analysis assumes operating-leverage proportionality (revenue scaling moves EBIT/EBITDA at the SAME margin). For names with significant fixed costs this understates margin compression.

---

## RECOMMENDATION

*The actionable section — what we are recommending and on what conditions.*

**Verdict**: Decline

**Rationale**: Decline reflects internal rating 10/10 (Distressed) and S&P-equivalent C/D. Dominant risks are leverage (debt/ebitda) and interest coverage (ebit/intexp). Partially mitigated by material cash buffer relative to debt.

**Suggested conditions / mitigants**:
- If commercially required: full collateral coverage
- Third-party credit enhancement (parent, sponsor, LOC)
- Distressed-tier pricing

**Monitoring**:
- Refresh frequency: Continuous; covenant test on every borrowing
- Key signals to track:
  - Debt/EBITDA and total-debt level monthly
  - Interest coverage (EBIT/IntExp)
  - Current ratio and unrestricted cash balance
  - EBIT/EBITDA margin trajectory
  - Equity vol, 1y return, and CDS/bond spread if traded
- Trigger events warranting immediate re-rating:
  - Debt/EBITDA increase >0.5x quarter-over-quarter
  - Interest coverage falls below 1.5x
  - Current ratio crosses below 1.0x
  - EBITDA margin contracts >200bps QoQ
  - Equity vol >80% or 1y return below -50%

**Information gaps to close before final commitment**:
- Confirm whether market data (equity vol, market cap, last price) can be sourced to unlock the structural lens
- Loan agreement / covenant schedule
- Auditor opinion status (clean vs qualified) and ICFR / material-weakness disclosures
- 3-5 years of prior-period financials for multi-period trend analysis
- CDS spread or comparable bond yield for a market-implied cross-check

---

## CONCLUSION

*Synthesis: the dominant credit thesis, conviction level, and forward look under stress.*

The credit story is dominated by leverage (debt/ebitda) and interest coverage (ebit/intexp). Cross-model dispersion is wide (39.87%-99.99%); treat the rating as a band, not a point. Under severe stress (rev -15%, margin -300bps, refi cost +20%), PD moves to 99.98% (internal 10/10, S&P-equivalent C/D) — the downside boundary the recommendation should price. Final disposition: **Decline** at the current headline of 99.99% PD — see RECOMMENDATION for conditions, monitoring, and information gaps to close.
