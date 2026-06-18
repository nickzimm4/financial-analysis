# TXO Partners L.P. — DCF Model

Built 2026-05-14 from the 8 most recent 10-Qs (2023-Q3 → 2026-Q1), pulled
directly from SEC EDGAR companyfacts XBRL (CIK 1559432).

## Files
- `fetch_filings.py` — pull 10-Q list, download HTMLs, save companyfacts JSON
- `extract_quarterly.py` — build clean quarterly history into `quarterly_clean.json`
- `build_dcf.py` — 5-yr forecast + terminal, sensitivity grid, Excel output
- `filings/` — raw 10-Q HTML files
- `companyfacts.json` — full SEC XBRL dump for TXO
- `quarterly_clean.json` — extracted quarterly financials
- `TXO_DCF_Model.xlsx` — final model (6 tabs: Inputs, Historicals, Forecast, DCF, Sensitivity, Notes)

## Headline result (base case)

| Metric | Value |
|---|---|
| TTM revenue (O&G contract) | $388.9M |
| TTM CFO | $121.0M (31.1% margin) |
| TTM capex (dev) | $72.9M |
| TTM FCF | $48.1M |
| TTM distributions paid | $92.7M |
| Net debt (2026-Q1) | $269M |
| ARO | $225M |
| Enterprise value (DCF) | $562.9M |
| Intrinsic value / unit | **$1.24** |
| Market price (close 2026-05-13) | $12.93 |
| Implied upside | (90%) |

## Base-case assumptions

- WACC: 11.0%, terminal growth: -1.5% (depleting reserves)
- Revenue growth: +10% / +5% / +2% / 0% / -2%
- CFO margin: 31% (matches TTM)
- Capex: 16% of revenue (~2024-2025 average)
- Tax: 0% (MLP pass-through)

## Why DCF says $1.24 but market says $12.93

TXO trades on **yield, not DCF**. At $12.93 with a $1.50 annualized
distribution, the implied yield is ~11.6% — that's the entire valuation
thesis for the MLP buyer. Three structural reasons the DCF runs low:

1. **Distributions exceed FCF by 2x.** TTM payout $92.7M against $48M FCF.
   The gap has been funded by debt: long-term debt grew from $25M (Q3-2023)
   to $277M (Q1-2026). The DCF penalizes this; the yield investor doesn't.

2. **$225M ARO is real.** Upstream wells must be plugged at end of life.
   Standard E&P valuation nets this out of EV. Investors pricing on
   distribution yield ignore it.

3. **Terminal growth is negative.** Wells deplete. A perpetual growth
   assumption (which a yield-based DDM implicitly makes) overstates value.

## Sensitivity (intrinsic value per unit)

| WACC \ g | -3.0% | -2.0% | -1.5% (base) | -1.0% | 0.0% | 1.0% |
|---:|---:|---:|---:|---:|---:|---:|
| 9.0%  | $2.19 | $2.84 | – | $3.62 | $4.58 | $5.78 |
| 10.0% | $1.31 | $1.84 | – | $2.47 | $3.23 | $4.15 |
| **11.0%** | $0.56 | $1.00 | **$1.24** | $1.51 | $2.12 | $2.85 |
| 12.0% | $(0.10) | $0.27 | – | $0.70 | $1.20 | $1.78 |
| 13.0% | $(0.66) | $(0.35) | – | $0.00 | $0.41 | $0.89 |

No reasonable DCF combination clears the current $12.93 price.

## Risks not modeled

- Commodity price shock (oil & gas).
- Hedge book MTM: -$76M unrealized loss in 2026-Q1 already on B/S.
- Distribution cut: if FCF coverage is enforced, distribution falls ~50%.
- Faster PDP decline: capex assumption may be too low.
- $42M 2025 reserve impairment signals geological revisions.

## How to flex assumptions

Edit `build_dcf.py` `ASSUMP` dict (lines 87-96), rerun:
```
python build_dcf.py
```
