---
name: ohlson-o-score
description: Compute and interpret the Ohlson O-score (1980) — a 9-variable logit-based bankruptcy prediction model — for a company. Use this skill when the user asks for the Ohlson model, an O-score, a logit-based bankruptcy probability, or a financial-distress score that's an alternative to Altman's Z. Also use when the user asks for distress models more accurate than Altman, mentions logit or probit bankruptcy prediction, asks to compare distress models (Altman vs Ohlson vs Zmijewski), or uploads financials and wants a probability of default rather than a zone classification. Fires on any of: "Ohlson", "O-score", "logit bankruptcy", "probability of default model", "distress model", "compare to Altman".
---

# Ohlson O-Score

Compute the 9-variable Ohlson O-score, convert it to a probability of default via the logit link, and interpret it against the published cutoff and modern PD bands.

## Why Ohlson vs Altman

Ohlson (1980) — "Financial Ratios and the Probabilistic Prediction of Bankruptcy," *Journal of Accounting Research* 18(1), Spring 1980 — was the **first published logit model** for bankruptcy prediction and was specifically built to address three weaknesses in Altman's MDA approach:

1. **MDA assumes multivariate normality** of the inputs. Financial ratios are skewed, fat-tailed, and bounded — they emphatically violate this.
2. **MDA assumes equal variance-covariance matrices** across the bankrupt and non-bankrupt groups. They aren't equal.
3. **Altman's matched-pair sample design** (one bankrupt firm matched to one non-bankrupt by size and industry) overstates classification accuracy out of sample.

Logit makes none of those assumptions and produces a continuous probability instead of a zone label. Ohlson uses **9 variables** — more nuanced than Altman's 5 or Zmijewski's 3 — covering size, capital structure, performance, liquidity, *and* a measure of earnings change (CHIN). Empirical horse-races (Bharath & Shumway 2008; Wu, Gaunt & Gray 2010) find Ohlson with **comparable or slightly better out-of-sample accuracy than Altman**, especially on non-manufacturers.

**Bottom line:** if you want a probability of default and you have full statements, use Ohlson. If you just want a quick screen, Altman is fine.

## The formula (Ohlson 1980, Model 1, one-year-ahead bankruptcy)

```
O = -1.32
    - 0.407   × log(TA / GNP_index)
    + 6.03    × (TL / TA)
    - 1.43    × (WC / TA)
    + 0.0757  × (CL / CA)
    - 1.72    × OENEG
    - 2.37    × (NI / TA)
    - 1.83    × (FFO / TL)
    + 0.285   × INTWO
    - 0.521   × CHIN
```

Probability of bankruptcy via the **logit** link:

```
PD = e^O / (1 + e^O)  =  1 / (1 + e^(-O))
```

These are the coefficients from Table 4 of the original 1980 paper, Model 1 (one-year horizon). Models 2 (two-year) and 3 (one-or-two-year) exist but Model 1 is the canonical reference. **Ohlson uses logit, not probit** — don't apply Φ.

## The nine inputs (and where to find them)

| Symbol | Meaning | Source | Notes |
|---|---|---|---|
| **TA** | Total Assets | Balance sheet | Most recent fiscal year-end |
| **TL** | Total Liabilities | Balance sheet | All liabilities, not just debt |
| **WC** | Working Capital = CA − CL | Balance sheet | Can be negative; keep the sign |
| **CL** | Current Liabilities | Balance sheet | |
| **CA** | Current Assets | Balance sheet | |
| **NI** (t and t−1) | Net Income | Income statement | Need **two** years to build INTWO and CHIN |
| **FFO** | Funds From Operations = NI + D&A + deferred taxes + other non-cash | Cash-flow statement (proxy: CFO) | See FFO note below |
| **GNP_index** | GNP price-level index, base 100 in 1968 | BEA / FRED (use GDP deflator as substitute) | See size-normalization section |
| **OENEG** | Dummy = 1 if TL > TA (negative book equity), else 0 | Derived from balance sheet | |
| **INTWO** | Dummy = 1 if NI < 0 in **both** the most recent year **and** the prior year, else 0 | Derived from income statements | |
| **CHIN** | (NI_t − NI_{t-1}) / (\|NI_t\| + \|NI_{t-1}\|) | Derived; bounded [−1, +1] | See CHIN sign note |

**FFO vs CFO (proxy):** Strict Ohlson FFO = NI + depreciation + amortization + deferred taxes + other non-cash items, *before* working-capital changes. The closest readily-available proxy is **cash flow from operations (CFO)**, which is FFO *plus* changes in working capital. Use CFO when FFO isn't reconstructable and **note the substitution**. The two diverge most for companies with large WC swings (rapid growth, inventory build, receivables stretch).

**CHIN sign convention:** improving NI gives a **positive** CHIN; the coefficient on CHIN is **−0.521**, so improving NI → lower O → lower PD. The denominator uses **absolute values**: `|NI_t| + |NI_{t-1}|`. This bounds CHIN in [−1, +1] and handles sign changes gracefully (e.g., NI flipping from negative to positive).

## The size-normalization issue (read this)

The `log(TA / GNP_index)` term is the part of Ohlson that has aged worst. In 1980 this adjusted for inflation between Ohlson's training sample (1970–1976) and the application date, with GNP price-level index = 100 in 1968.

Modern conventions (in order of preference):

1. **Use the BEA GDP deflator with 1968 = 100.** As of 2024 this is roughly **~700** (i.e., the price level is ~7× higher than 1968). Update annually from FRED series `GDPDEF` (rebase to 1968 = 100 by dividing by the 1968 average and multiplying by 100).
2. Some practitioners drop the normalization and use `log(TA)` directly. Ohlson's coefficient on size is small (−0.407) and `log` is a slow-moving function, so the choice typically moves O by ~0.3–0.6 — meaningful at the margin but rarely flips a classification.
3. Some use `log(TA / CPI)` with various base years.

**Recommendation:** use the GDP deflator with 1968 = 100 and **document the value used**. This is the single largest source of cross-source O-score discrepancies.

## Thresholds and interpretation

Ohlson's **published cutoff** (1980, Section 5.1):
- **O > 0** → classified as distressed (PD > 50%)
- **O < 0** → classified as healthy

That cutoff is binary and crude. Modern practice reports the continuous PD:

| O-score | PD (logit) | Band |
|---|---|---|
| O < −3 | < 5% | **Healthy** |
| −3 ≤ O < −1.5 | 5%–18% | **Slightly elevated** |
| −1.5 ≤ O < 0 | 18%–50% | **Elevated / grey zone** |
| 0 ≤ O < 1 | 50%–73% | **High risk** |
| O ≥ 1 | > 73% | **Distress** |

**Always report the continuous PD**, not just the binary class. Trend over 2–3 years matters more than any single point.

## Output format

Use this template every time. Coefficients pre-filled; you fill the ratios and products.

```
Ohlson O-Score: [Company Name] (FY[year] or LTM as of [date])

Inputs ($ millions where applicable):
  Total Assets (TA):           $X
  Total Liabilities (TL):      $X
  Working Capital (WC):        $X
  Current Liabilities (CL):    $X
  Current Assets (CA):         $X
  Net Income (NI, t):          $X
  Net Income (NI, t-1):        $X
  FFO (proxy: CFO):            $X
  GDP deflator (1968=100):     XXX

Dummies:
  OENEG (TL > TA?):            0 or 1
  INTWO (2y NI loss?):         0 or 1
  CHIN value:                  ±0.XX

Component scores:
  Intercept                                        =  -1.320
  -0.407   × log(TA/GNP)        = -0.407   × X.XX  =   X.XX
  +6.030   × TL/TA              = +6.030   × 0.XX  =   X.XX
  -1.430   × WC/TA              = -1.430   × 0.XX  =   X.XX
  +0.0757  × CL/CA              = +0.0757  × X.XX  =   X.XX
  -1.720   × OENEG              = -1.720   × X     =   X.XX
  -2.370   × NI/TA              = -2.370   × 0.XX  =   X.XX
  -1.830   × FFO/TL             = -1.830   × 0.XX  =   X.XX
  +0.285   × INTWO              = +0.285   × X     =   X.XX
  -0.521   × CHIN               = -0.521   × X.XX  =   X.XX
                                                     ────────
  O-score                                          =   X.XX
  PD = 1 / (1 + e^-O)                              =   X.X%

Classification: [Healthy / Slightly elevated / Elevated / High risk / Distress]
(Ohlson's published cutoff: O > 0 → distress.)

Interpretation: [2–4 sentences. Identify which terms dominate the score
— typically TL/TA, NI/TA, and FFO/TL drive most of the variation; OENEG
and INTWO are binary kickers when they fire. Flag any sign issues, the
GDP-deflator value used, and whether CFO is being used as an FFO proxy.]
```

## Reference Python implementation

```python
import math
import yfinance as yf

# Update annually. BEA GDP deflator, rebased to 1968 = 100.
# As of 2024: ~700. Pull current value from FRED series GDPDEF and rebase.
GNP_INDEX_1968_BASE = 700.0

def ohlson_o_score(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    bs = t.balance_sheet            # columns = fiscal year-ends, newest first
    is_ = t.income_stmt
    cf = t.cashflow

    col0, col1 = bs.columns[0], bs.columns[1]  # most recent two FYs

    TA   = float(bs.loc["Total Assets", col0])
    TL   = float(bs.loc["Total Liabilities Net Minority Interest", col0])
    CA   = float(bs.loc["Current Assets", col0])
    CL   = float(bs.loc["Current Liabilities", col0])
    WC   = CA - CL
    NI_t  = float(is_.loc["Net Income", col0])
    NI_t1 = float(is_.loc["Net Income", col1])
    # CFO as FFO proxy — note the substitution in output.
    FFO  = float(cf.loc["Operating Cash Flow", col0])

    OENEG = 1 if TL > TA else 0
    INTWO = 1 if (NI_t < 0 and NI_t1 < 0) else 0
    denom = abs(NI_t) + abs(NI_t1)
    CHIN  = (NI_t - NI_t1) / denom if denom != 0 else 0.0

    O = (-1.32
         - 0.407   * math.log(TA / GNP_INDEX_1968_BASE)
         + 6.03    * (TL / TA)
         - 1.43    * (WC / TA)
         + 0.0757  * (CL / CA)
         - 1.72    * OENEG
         - 2.37    * (NI_t / TA)
         - 1.83    * (FFO / TL)
         + 0.285   * INTWO
         - 0.521   * CHIN)

    PD = 1.0 / (1.0 + math.exp(-O))

    return {
        "ticker": ticker, "O": O, "PD": PD,
        "TA": TA, "TL": TL, "WC": WC, "CL": CL, "CA": CA,
        "NI_t": NI_t, "NI_t1": NI_t1, "FFO_proxy_CFO": FFO,
        "OENEG": OENEG, "INTWO": INTWO, "CHIN": CHIN,
        "GNP_index_used": GNP_INDEX_1968_BASE,
    }
```

## Common pitfalls

- **Sign errors on coefficients.** Ohlson has 9 terms with mixed signs (4 negative, 5 positive including intercept). This is where most implementations break. Verify each sign against the original 1980 paper.
- **Logit vs probit confusion.** Ohlson uses **logit** — `1 / (1 + e^-O)`. Zmijewski uses probit — `Φ(score)`. Don't apply the wrong link function.
- **GNP/GDP normalization is the largest source of cross-source discrepancy.** Document the value used (e.g., "GDP deflator 1968=100, value 700").
- **FFO vs CFO.** Strict Ohlson FFO ≠ CFO; CFO includes working-capital changes that FFO excludes. Use CFO as a practical proxy and **note the substitution** in the output. Material difference for high-growth or inventory-heavy firms.
- **CHIN sign convention.** Improving NI → positive CHIN → negative contribution (coefficient −0.521) → lower O. Many implementations get this backward.
- **CHIN denominator uses absolute values.** Use `|NI_t| + |NI_{t-1}|`, not raw values, so CHIN is bounded in [−1, +1] and handles sign flips. If both NI values are zero, CHIN is undefined — set to 0 and note.
- **Negative book equity firms.** OENEG dummy fires (1) when TL > TA. Coefficient is −1.72, which **lowers** O (counterintuitively). This is what Ohlson estimated — the dummy effectively absorbs extreme leverage cases that the linear TL/TA term overshoots. Don't omit it; don't flip its sign to "punish" negative equity.
- **Two consecutive loss firms.** INTWO dummy fires (1) when NI is negative in both years. Coefficient is +0.285 — small but nonzero. Don't omit.
- **Recently-formed firms.** You can't construct CHIN or INTWO without two years of NI history. Note the limitation explicitly; do not silently default the dummies to zero, because zero is itself a value with implications (CHIN = 0 means flat NI, not "missing").
- **Recently-IPO'd / pre-profit growth companies.** Same caveat as Altman: chronic losses inflate O-score (NI/TA term dominates), but the model wasn't trained on this regime. Use with extreme skepticism for biotechs, early-stage SaaS, etc.
- **Units consistency.** TA must be in the **same units** as GNP_index implies — Ohlson trained on dollars (not thousands or millions). Convert TA to dollars before taking `log(TA / GNP_index)`. Mixing units here is a quiet, large source of error.

## Don't apply to

- **Banks, insurance companies, broker-dealers, asset managers.** Balance-sheet structure breaks the model — same as Altman/Zmijewski. Most "liabilities" are deposits/reserves, TL/TA is structurally near 1, and NI/TA scales differently. Tell the user and suggest CAMELS, Texas ratio, or Merton/KMV.
- **Companies with <2 years of operating history.** CHIN and INTWO are not constructable.
- **Companies in active reorganization or post-bankruptcy emergence.** Accounting is reset (fresh-start accounting); RE-equivalent signals and NI history are discontinuous.
- **Holding companies with consolidated disparate businesses.** Pick the dominant operating segment if possible, or note the limitation.

## Compare to Altman / Zmijewski

| Feature | Altman Z (1968) | Ohlson O (1980) | Zmijewski (1984) |
|---|---|---|---|
| Method | MDA | **Logit** | Probit |
| Variables | 5 | **9** | 3 |
| Output | Zone (Safe/Grey/Distress) | **Continuous PD** | Continuous PD |
| Captures size | No | **Yes** (log TA / GNP) | No |
| Captures momentum | No | **Yes** (CHIN) | No |
| Captures negative equity | No | **Yes** (OENEG dummy) | No |
| Best when | Quick screen, manufacturers | **Full statements available, want PD** | Minimal data, balanced sample |
| Out-of-sample accuracy | Baseline | Comparable to slightly better | Comparable |

Ohlson is the most data-hungry of the three, but it's the only one that captures **size, earnings momentum, and capital-structure stress** explicitly. Use it when you have full statements and want a probability rather than a zone. Reach for Altman when you want a quick, well-known screen; reach for Zmijewski when you only have the bare-bones leverage / profitability / liquidity numbers.

## When the user gives a ticker but no statements

Pull the most recent 10-K (and prior-year NI) from SEC EDGAR or yfinance. Confirm two years of NI are available before computing — without them, INTWO and CHIN can't be built. Show the user the source year, the GDP-deflator value, and the FFO/CFO substitution before computing.

## When the user gives partial data

Ask only for what's missing. Don't ask for things you can derive (WC = CA − CL; OENEG from TL and TA; CHIN from two NIs). If the user provides only the most recent year's NI, ask for the prior year — without it, the model is incomplete and you should say so rather than silently zero the dummies.

## Multi-year trends

If the user wants a time series, compute O for each fiscal year using a consistent GNP_index value and present a small table with O, PD, and the dominant component each year. The trend matters more than any single point — an O climbing from −2.0 to −0.5 over three years is a stronger signal than a flat −1.0, even if both stay technically below the published cutoff.
