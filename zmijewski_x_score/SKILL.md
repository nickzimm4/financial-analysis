---
name: zmijewski-x-score
description: Compute and interpret the Zmijewski X-score (1984 probit-based bankruptcy prediction model) for a company. Use this skill whenever the user asks for an X-score, Zmijewski score, probit bankruptcy model, financial distress score calibrated to actual default base rates, or an alternative/complement to the Altman Z-score. Also fire when the user asks which distress model is more accurate than Altman, mentions probit-based bankruptcy prediction, asks for a properly weighted (non-matched-pairs) bankruptcy probability, or compares distress models (Altman vs Zmijewski vs Ohlson). Use when the user uploads financials and asks for a probability of default rather than a zone classification.
---

# Zmijewski X-Score

Compute the Zmijewski X-score, convert it to a probability of default via the probit link, and interpret it against actual base-rate calibration.

## Why Zmijewski instead of (or alongside) Altman

Altman's 1968 Z-score was estimated on a **matched-pairs** sample — one bankrupt firm paired with one healthy firm of similar size and industry. That design over-samples bankrupt firms relative to the true population base rate (~1% per year), which inflates the implied probability of default and biases the coefficients.

Zmijewski (1984) explicitly addressed this: he ran a **probit** regression on a sample whose weights reflect the actual base rate of bankruptcy. The result is a model whose output, after applying the standard normal CDF, is a **calibrated probability** rather than a zone label.

**Empirical bottom line:** Bharath & Shumway (2008) and Wu, Gaunt & Gray (2010) both find Zmijewski's discriminatory accuracy is competitive with Altman's, and its calibration to realized default rates is meaningfully better. Use Zmijewski when you want a probability of default; use Altman when you want the familiar three-zone label. Run both for cross-checks — they disagree in informative ways (see "Compare to Altman" below).

## The formula

Zmijewski's published 1984 specification (full-sample, probit, three predictors):

```
X = -4.336  -  4.513 × (NI/TA)  +  5.679 × (TL/TA)  -  0.004 × (CA/CL)
```

Probability of bankruptcy:

```
PD = Φ(X)
```

where Φ is the standard normal cumulative distribution function (probit link). **Get the signs right** — ROA loads negative (more profitable → lower X → lower PD), leverage loads positive (more levered → higher X → higher PD), liquidity loads negative (more liquid → lower X) but with a coefficient near zero. This is the most-miscited model in distress prediction; verify the signs every time.

## The three inputs

All three ratios come from a single 10-K (or LTM if requested).

- **ROA = Net Income / Total Assets.** Use bottom-line GAAP net income (after tax, after unusual items, after non-controlling interests). **Not EBIT, not EBITDA, not adjusted EPS × shares.** The model is calibrated on net income.
- **FNL = Total Liabilities / Total Assets.** All liabilities — current + long-term, debt + payables + accrued + deferred + lease + pension. Not just interest-bearing debt.
- **LIQ = Current Assets / Current Liabilities.** The standard current ratio.

Use most recent fiscal-year (10-K) values. If the user requests LTM, build LTM net income from the four trailing quarters; balance sheet ratios are point-in-time at the most recent quarter-end.

## Thresholds

Zmijewski's published cutoff is **X = 0** (equivalently PD = 0.5):

- **X < 0  →  PD < 50%  →  not classified as distressed**
- **X ≥ 0  →  PD ≥ 50%  →  classified as distressed**

But binary classification at 50% is a blunt instrument. **Always report the continuous PD** and use these practical bands instead:

| PD = Φ(X)        | Classification | Notes |
|------------------|----------------|-------|
| < 5%             | Healthy        | Most public, profitable, modestly-levered firms |
| 5%–20%           | Elevated       | Watch list; investigate the driver (ROA or FNL) |
| 20%–50%          | High risk      | Material distress signal even below the published cutoff |
| ≥ 50%            | Distressed (per Zmijewski) | Crosses the published threshold |

## The liquidity coefficient quirk (read this)

The current-ratio loading is **−0.004**. That is not a typo. It means a current ratio of 2.0 contributes −0.008 to X; a current ratio of 0.5 contributes −0.002. Both are rounding error against an intercept of −4.336 and a leverage loading of +5.679.

Zmijewski's empirical finding was that, after controlling for ROA and leverage, **liquidity adds essentially nothing** to bankruptcy prediction. Some practitioners drop the term entirely. **Don't.** Keeping it preserves the published specification, makes results reproducible, and lets the reader see — directly in the component table — that liquidity is economically negligible by design. That visibility is itself one of the model's findings.

## Output format

```
Zmijewski X-Score: [Company Name] (FY[year] or LTM as of [date])

Inputs ($ millions):
  Net Income (NI):           $X
  Total Assets (TA):         $X
  Total Liabilities (TL):    $X
  Current Assets (CA):       $X
  Current Liabilities (CL):  $X

Component scores:
  Intercept                                =  -4.336
  ROA = NI/TA   = 0.XX  ×  -4.513   =  -X.XX
  FNL = TL/TA   = 0.XX  ×  +5.679   =  +X.XX
  LIQ = CA/CL   = X.XX  ×  -0.004   =  -0.0X (negligible by design)
                                         ────────
  X-score                              =    X.XX
  PD = Φ(X)                            =    X.X%

Classification: [Healthy / Elevated / High risk / Distressed]

Interpretation: [1–3 sentences. Name which term is driving the score (almost always ROA or FNL — never LIQ). Flag any unusual items in NI. Compare to prior year if available.]
```

## Reference Python snippet

```python
import yfinance as yf
from scipy.stats import norm

def zmijewski(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    bs = t.balance_sheet           # most recent FY, columns = period_end
    is_ = t.income_stmt
    col = bs.columns[0]            # most recent fiscal year

    NI = float(is_.loc["Net Income", col])
    TA = float(bs.loc["Total Assets", col])
    TL = float(bs.loc["Total Liabilities Net Minority Interest", col])
    CA = float(bs.loc["Current Assets", col])
    CL = float(bs.loc["Current Liabilities", col])

    ROA, FNL, LIQ = NI / TA, TL / TA, CA / CL
    X = -4.336 - 4.513 * ROA + 5.679 * FNL - 0.004 * LIQ
    PD = norm.cdf(X)

    print(f"{ticker} ({col.date()})")
    print(f"  ROA = {ROA:+.3f}   FNL = {FNL:.3f}   LIQ = {LIQ:.2f}")
    print(f"  X = {X:+.3f}   PD = {PD:.1%}")
    return {"X": X, "PD": PD, "ROA": ROA, "FNL": FNL, "LIQ": LIQ}
```

## Common pitfalls

- **Sign errors on coefficients.** The single most common miscite. ROA is **negative** (−4.513), leverage is **positive** (+5.679), liquidity is **negative** (−0.004). Memorize the pattern: profit reduces X, leverage increases X.
- **Probit vs logit confusion.** Zmijewski uses probit — convert X to PD with **Φ(X)** (standard normal CDF). Ohlson's O-score uses logit — convert with **e^X / (1+e^X)**. They are different models with different links; do not mix them.
- **Using EBIT or operating income for "NI".** The model is calibrated on bottom-line GAAP net income. Substituting EBIT moves the score significantly and breaks the calibration.
- **Using debt instead of total liabilities** in FNL. Same trap as Altman's X4. Total liabilities means everything in the liabilities section: AP, accruals, deferred tax, lease liabilities, pension, the works.
- **One-year NI distortion.** A single large impairment, deferred-tax write-down, or one-time gain can swing ROA by hundreds of basis points and dominate X. If NI contains material unusual items (>5% of TA), compute X twice — reported and normalized — and present both.
- **Recently-IPO'd or pre-profit companies.** Chronic losses produce very negative ROA → very high X → false-positive distress. Same caveat as Altman: the model assumes a mature operating profile.
- **Goodwill-heavy balance sheets.** Inflated TA depresses ROA and FNL simultaneously, partially canceling. Don't adjust the formula; flag if goodwill > 30% of TA.
- **Reporting the binary classification only.** PD = 49% and PD = 4% are both "not distressed" under the published cutoff but mean very different things. Always report the continuous PD.

## Don't apply to

- **Banks, insurers, broker-dealers, asset managers** — most "liabilities" are deposits/reserves/policyholder obligations, not debt-like; FNL is meaningless.
- **REITs and real estate operating companies** — leverage norms differ structurally; FNL >> 0.6 is healthy here, not distressed.
- **Companies in active reorganization** — accounting reset; coefficients don't apply.
- **Recently-formed companies (<3 years)** — no stable NI base; ROA dominated by ramp dynamics.
- **Holding companies consolidating disparate businesses** — pick the dominant segment or note the limitation.

## Compare to Altman

Run both. They disagree in two patterns worth knowing:

- **Highly levered but profitable firms** (e.g., LBO survivors, leveraged buyback-heavy companies). Zmijewski tends to flag these **earlier** than Altman because the leverage loading (+5.679) is large and Altman's MVE/TL or BVE/TL term partially offsets leverage with equity value. Zmijewski says "high PD"; Altman often says "grey."
- **Unprofitable but well-capitalized firms** (e.g., early-stage biotechs with cash > liabilities). Zmijewski is **less aggressive** here than Altman because it has no retained-earnings term — Altman's X2 (RE/TA) punishes accumulated deficits hard. Zmijewski sees a clean balance sheet (low FNL) and shrugs at the negative ROA more than Altman does at the −0.5 RE/TA.

If both flag distress, take it seriously. If only one does, the disagreement tells you whether the risk is leverage-driven (Zmijewski louder) or burn-rate-driven (Altman louder).

## When the user gives a ticker but no statements

Pull the most recent 10-K from SEC EDGAR or yfinance. Confirm the fiscal year before computing. Show the five inputs and the computed X and PD.

## When the user gives partial data

Ask only for what's missing. NI requires the income statement; TA, TL, CA, CL all come from the balance sheet. If only an income statement is provided, you cannot compute X — say so.

## Multi-year trends

PD is a probability, so it's directly trendable. A PD walking from 3% → 8% → 18% over three years is more actionable than a single 18% reading. Present a small table when the user asks for a time series; the slope of PD matters more than any single year.
