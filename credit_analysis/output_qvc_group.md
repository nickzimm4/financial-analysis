# CREDIT ANALYSIS: QVC Group, Inc. — Financial Spread
**As of**: 2026-05-19    **Horizon**: 12 months    **Analyst**: (assign)

---

## EXECUTIVE SUMMARY

| Metric | Value |
|---|---|
| **Headline 1-Year PD** | **99.98%** |
| **Internal Rating** | **10 / 10 (Distressed)** |
| **S&P Equivalent** | **C/D** |
| **PD Range Across Methods** | 39.87% – 99.98% |
| **Altman Z''** | -5.46 (distress) |
| **Basis** | max(Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover) — private firm; structural methods unavailable |

QVC Group, Inc. — Financial Spread operates in Video & Online Commerce (Retail) — QVC, HSN, Cornerstone Brands. Headline 1-year PD of 99.98% maps to an internal rating of 10/10 (Distressed), S&P-equivalent C/D. The dominant driver is interest coverage (ebit/intexp) (-4.23x).

---

## KEY CREDIT METRICS

| Metric | Value |
|---|---|
| Leverage (Debt / Equity Value) | 42246.0% |
| Debt / EBITDA | 1.01x |
| Interest Coverage (EBIT / IntExp) | -4.23x |
| Current Ratio | 0.63x |

---

## KEY RISK DRIVERS

1. **Interest coverage (EBIT/IntExp)**: -4.23x — EBIT does not cover interest expense — severe
2. **Liquidity (current ratio)**: 0.63x — Current liabilities exceed current assets — working-capital deficit
3. **Profitability (EBIT)**: $-2.10B — Negative operating income
4. **Retained earnings**: $-3.53B — Accumulated deficit — historic losses on the balance sheet

---

## METHODOLOGY

Methods that produced a PD: Altman -> PD, Ohlson, Zmijewski. Skipped: Merton DD (requires equity vol and equity value; not available); CreditGrades (missing equity vol or zero debt; first-passage model degenerate); Bharath-Shumway Naive DD (requires equity vol, debt, and 1y equity return); CHS Hazard (requires equity vol, market cap, last price, and accounting inputs); Hybrid PD (structural model unavailable); CDS-Implied (no CDS spread provided). Beaver/Springate/Fulmer/Grover PDs are zone-based illustrative defaults (safe/gray/distress buckets), not logit-calibrated.

| Method | PD | Interpretation |
|---|---|---|
| Merton DD | — | skipped — requires equity vol and equity value; not available |
| CreditGrades | — | skipped — missing equity vol or zero debt; first-passage model degenerate |
| Hybrid PD | — | skipped — structural model unavailable |
| Bharath-Shumway Naive DD | — | skipped — requires equity vol, debt, and 1y equity return |
| CHS Hazard | — | skipped — requires equity vol, market cap, last price, and accounting inputs |
| Altman -> PD | 99.98% | Altman Z'' = -5.46 (distress); Hillegeist-style PD calibration |
| Zmijewski | 99.33% | Accounting logit X = 5.00 |
| Ohlson | 39.87% | Accounting 9-var logit O = -0.41 (simplified — see SKILL.md) |
| CDS-Implied | — | skipped — no CDS spread provided |
| Beaver (CFO/TL) | — | skipped — Beaver not computed — fcf_ttm missing |
| Springate Z | 25.00% | score=-0.897 (distress); Springate Z = -0.897 (distress) — fails the 0.862 threshold; combined working capital + earnings + asset turnover signal weak [EBIT used in place of NI-before-tax; small upward bias on B & C] |
| Fulmer H | — | skipped — Fulmer not computed — fcf_ttm missing |
| Grover G | 28.00% | score=-1.402 (distress); Grover G = -1.402 (distress) — emerging-market modified Altman; below -0.02 threshold |

---

## SENSITIVITY ANALYSIS

| | Base | Rev -10% | Rev +10% | Margin -200bp | Margin +200bp | Debt +20% | Debt -20% |
|---|---|---|---|---|---|---|---|
| **Headline PD** | 99.98% | 99.97% | 99.98% | 99.98% | 99.97% | 99.98% | 99.98% |
| **Internal Rating** | 10 | 10 | 10 | 10 | 10 | 10 | 10 |
| **S&P Equivalent** | C/D | C/D | C/D | C/D | C/D | C/D | C/D |

---

## SCENARIO ANALYSIS

| | Base | Mild Stress | Severe Stress |
|---|---|---|---|
| **Headline PD** | 99.98% | 99.98% | 99.97% |
| **Internal Rating** | 10 | 10 | 10 |
| **S&P Equivalent** | C/D | C/D | C/D |
| **Key Change** | — | rev -5%, margin -100bps, cash -10% | rev -15%, margin -300bps, cash -25%, refi cost +20% |

---

## LIMITATIONS

- Ohlson O-Score uses simplified inputs (FCF as FFO proxy; single-period NI history; GNP deflator fixed). Treat as ordinal.
- Altman -> PD via illustrative Hillegeist-style calibration. PD band is approximate; the Altman zone/score itself is the more defensible read.
- PDs scaled across horizons via constant-hazard P(default by T) = 1 - (1 - PD_1y)^T; assumes hazard rate stable across the year.
- Sensitivity analysis assumes operating-leverage proportionality (revenue scaling moves EBIT/EBITDA at the SAME margin). For names with significant fixed costs this understates margin compression.

---

## CONCLUSION

QVC Group, Inc. — Financial Spread's 1-year credit profile sits at 99.98% PD (internal 10/10, S&P-equivalent C/D). Primary risk: interest coverage (ebit/intexp) at -4.23x. Under severe stress (rev -15%, margin -300bps, refi cost +20%), PD moves to 99.97% (rating 10/10, C/D); use this as the downside boundary in the recommendation. Caveats: see Limitations section — accounting PDs and Hillegeist calibration are ordinal; the rating is most defensible as a band, not a point.
