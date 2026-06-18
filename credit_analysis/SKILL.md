---
name: credit-analysis
description: Multi-method private/public-company credit analysis that produces a 2-3 page markdown credit memo for a client. Use this skill when a credit-consulting analyst has already spread financials (income statement, balance sheet, cash flow) and needs a multi-method probability of default, an internal 1-10 rating, an S&P-equivalent rating, top risk drivers, a sensitivity table, and stress scenarios — all in one document. Use this whenever the user asks for a credit memo, credit assessment, PD assessment, internal rating, S&P rating equivalent, credit summary, or default risk on a public or private company where the inputs come from a spread (not raw yfinance). Pulls together Merton DD, CreditGrades, Bharath-Shumway naive DD, Campbell-Hilscher-Szilagyi hazard, Altman Z (variant-selected), Zmijewski X, Ohlson O, Hybrid PD, and CDS-implied PD — runs every method that has its inputs and skips the rest, then blends a headline based on public-vs-private and leverage. Not for spreading raw financials (that's the user's Excel workflow). Not for payment-processor merchant scoring (use processor_credit_risk). Not for screening yfinance tickers one-by-one with the structural model only (use merton_distance_to_default).
---

# Credit Analysis (multi-method, memo-format)

A credit-consulting analyst already has spread financials. They want one document — the credit memo — that runs every defensible PD method, blends a sensible headline, surfaces the real risk drivers, stress-tests the headline against revenue / margin / debt / scenario shocks, and ships in 2-3 pages of markdown. That is what this skill produces.

This is **not** a spreading tool. The user's Excel workflow already converts a 10-K / Form 990 / management-prepared financials into a spread; the data lands here as a `CompanyFinancials` dataclass. It is also **not** a payment-processor scoring tool — `processor_credit_risk` handles that. And it is **not** a one-method ticker screener — `merton_distance_to_default` (the sibling skill) is where you go if you want just the structural number on a public name.

## When to use this skill

| Situation | Use |
|---|---|
| Producing a multi-page credit memo for a client | **This skill** |
| Spreading raw 10-K into ratios and components | Excel workflow (out of scope here) |
| Public-merchant payment-processor reserve sizing | `processor_credit_risk` |
| One-shot Merton DD on a public ticker | `merton_distance_to_default` |
| Internal rating + S&P equivalent on a private firm | **This skill** (accounting-only mode) |
| Comparing multiple credits in a portfolio | Loop over this skill, collect headlines |

## Inputs: the `CompanyFinancials` dataclass

This is the single input format. Build it from the user's spread, not from yfinance, for production use. For public tickers there is a `fetch_public_company_financials(ticker)` convenience that pulls from yfinance and populates as many fields as it can.

### Identity
- `company_name` (str, required)
- `ticker` (str, optional)
- `as_of_date` (str, "YYYY-MM-DD", optional)
- `is_private` (bool, default False)
- `is_manufacturer` (bool, default False) — affects Altman variant selection
- `industry`, `sector` (str, optional, used in the memo narrative)

### Capital structure
- `short_term_debt`, `long_term_debt` (float)
- `total_debt` (float; auto-computed from STD+LTD if zero)
- `equity_value` (float) — market cap for public; book equity for private
- `equity_vol` (float, annualized log-return stdev; required for Merton/CG/naive/CHS — only populate for public)
- `equity_vol_90d` (float, optional; CHS uses 90d; falls back to `equity_vol`)

### Income statement (TTM)
- `sales_ttm`, `ebit_ttm`, `ebitda_ttm`, `interest_expense_ttm`, `net_income_continuing_ops`

### Cash flow
- `cash_and_equivalents`, `fcf_ttm`
- `last_n_quarterly_fcfs` (list, optional)

### Balance sheet
- `total_assets`, `total_liabilities`, `current_assets`, `current_liabilities`, `retained_earnings`

### Market signals (public only, optional)
- `last_price`, `ret_1y` (decimal), `cds_spread_bps`

### Hyperparams
- `risk_free_rate` (default 0.045)
- `horizon_years` (default 1.0 — standard 1-year credit horizon)
- `cds_recovery` (default 0.40 — Moody's senior unsecured)

### Peer plumbing (optional, private firms)
- `peer_tickers` (list[str], default `[]`) — public peer tickers; unlocks vol proxy + peer benchmarks
- `peer_size_adjustment` (float, default 1.2) — vol multiplier for private-firm premium

### Multi-period history (optional)
- `historical_financials` (list[CompanyFinancials], default `[]`) — older snapshots oldest → newest, NOT including current
- `historical_period_labels` (list[str], default `[]`) — one label per period (historical + current); defaults to FY-N + TTM

### Mapping from a standard spread

| Spread row | `CompanyFinancials` field |
|---|---|
| Revenue / Net Sales TTM | `sales_ttm` |
| EBIT TTM | `ebit_ttm` |
| EBITDA TTM | `ebitda_ttm` |
| Interest expense TTM | `interest_expense_ttm` |
| Net income from continuing operations | `net_income_continuing_ops` |
| Free cash flow TTM | `fcf_ttm` |
| Cash and equivalents | `cash_and_equivalents` |
| Total assets | `total_assets` |
| Total liabilities | `total_liabilities` |
| Current assets / current liabilities | `current_assets` / `current_liabilities` |
| Retained earnings | `retained_earnings` |
| Short-term debt | `short_term_debt` |
| Long-term debt | `long_term_debt` |
| Total debt (if provided directly) | `total_debt` |

## Which methods run, when, and why

`analyze()` runs every method whose inputs are available and skips the rest. Skipped methods are documented in the output under `methods_skipped`.

| Method | Required inputs | When it runs |
|---|---|---|
| **Merton DD** | `equity_value > 0`, `equity_vol > 0`, debt | Public name with traded vol |
| **CreditGrades** | Same as Merton + total_debt > 0 | Public name with debt |
| **Bharath-Shumway Naive DD** | Same as Merton + `ret_1y` | Public name with 1y history |
| **CHS Hazard** | Equity vol, market cap, total liab, NI, total assets, last price | Public name |
| **Hybrid PD** | Merton PD + Zmijewski PD | Public name with both accounting and structural |
| **Altman -> PD** | TA, TL, CA, CL, RE, EBIT (+ sales for Z/Z') | Almost always |
| **Zmijewski** | NI, TA, TL, CA, CL | Almost always |
| **Ohlson** | NI, TA, TL, CA, CL (FCF if available) | Almost always |
| **CDS-Implied** | `cds_spread_bps` | Optional, caller-supplied |

### Decision tree

```
is_private == True?
  -> structural methods skipped (no equity vol)
  -> headline = max(Altman->PD, Zmijewski, Ohlson)

is_private == False, equity_vol populated?
  total_debt / equity_value < 10%?  (low-leverage trigger)
    -> headline = Hybrid PD if available
       (Merton is mechanically insensitive at low leverage; accounting drives)
  >= 10%?
    -> headline = mean(Merton, CreditGrades) — and include CHS if it ran
```

**CDS-implied PD is NEVER blended into the headline.** CDS prices risk-neutral default (under Q), with credit-risk premium baked in. Headline PDs in this skill are physical-measure estimates. Report CDS-implied PD alongside as a market cross-check; do not average them.

## Peer-derived plumbing (private firms)

The skill can run structural credit models (Merton DD, CreditGrades, CHS, Bharath-Shumway naive DD) for **private firms** when the analyst supplies a basket of public peer tickers. Two things happen:

1. **Equity vol proxy** — median annualized log-return vol across the peer set, multiplied by a `peer_size_adjustment` factor (default 1.2x, per Falkenstein-Boral-Carty 1999 / KMV RiskCalc private-firm vol premium). This unlocks the structural models that otherwise skip because `equity_vol is None`.
2. **Peer benchmark ratios** — TTM medians across the peer set for revenue growth, gross margin, EBITDA margin, debt/EBITDA, current ratio, interest coverage, and total debt / total assets. The subject's ratios are compared against the peer medians and material gaps are promoted into the top risk drivers.

### Inputs (on `CompanyFinancials`)

| Field | Type | Notes |
|---|---|---|
| `peer_tickers` | `list[str]` | 3+ public peer tickers; caller selects |
| `peer_size_adjustment` | `float` | Vol multiplier (default 1.2 — midpoint of FBC/KMV) |

### Behavior

- If `is_private=True`, `peer_tickers` is non-empty, and `equity_vol is None`, the skill fetches peer prices, computes annualized log-return vol per peer, takes the median, multiplies by `peer_size_adjustment`, and writes the result onto a copy of the financials. The structural models then run on that proxied vol.
- The `PEER COMPARISON` section is rendered in the memo (after Methodology) with the subject vs peer-median table, severity flags, and a "notable gaps" bullet list.
- Severity rules (configurable in `credit_analysis_peer._SEVERITY_RULES`): margin gaps of 5pp/15pp, leverage gaps of +1.5x/+3.0x, coverage gaps of 2x/4x, etc.
- Subject ratios flagged as **severe** are appended into the top-5 risk drivers; **concern** flags are only promoted if no point-in-time drivers already fired.

### Caveats

- Peer-selection is the caller's responsibility — bad peers produce bad benchmarks.
- The 1.2x size adjustment is illustrative. The Falkenstein-Boral-Carty literature spans 15-30%; override `peer_size_adjustment` directly if you have a calibrated number.
- 2-peer baskets are accepted but flagged ("medians are noisy") in the comparison notes. Aim for 5+ where possible.

## Multi-Period Trend Analysis

Most credit consulting looks at 3-5 years of statements, not a single snapshot. A deteriorating trajectory is often more diagnostic than a point-in-time ratio at one threshold.

### Inputs (on `CompanyFinancials`)

| Field | Type | Notes |
|---|---|---|
| `historical_financials` | `list[CompanyFinancials]` | Older snapshots, oldest → newest, NOT including current |
| `historical_period_labels` | `list[str]` | One label per period (historical + current); defaults to FY-N + TTM |

### Metrics computed (each requires >=3 non-None points)

| Metric | Concern trigger | Severe trigger |
|---|---|---|
| Revenue ($) | 3y CAGR < 0 and latest YoY < -5% | 3y CAGR < -10% |
| EBITDA / EBIT margin | -300 to -500 bps over 3y | -500+ bps or turned negative from positive |
| Total debt ($) | 3y CAGR > 25% | 3y CAGR > 50% |
| Debt / EBITDA | +2x over 3y | +4x, or latest > 6x |
| FCF / Sales (volatility) | CV > 0.5 | CV > 1.0 |
| Cumulative FCF | 3y cumulative < 0 | 5y cumulative < 0 with deep latest year |
| Retained earnings | Negative trajectory with latest RE < 0 | Latest |RE| > 50% TA |
| Current ratio | Erosion 1.5x → 1.2x, or latest < 1.2x | Crossed below 1.0x |
| Interest coverage | Erosion 3.0x → 2.0x, or latest < 2.0x | Crossed below 1.0x |

### Behavior

- Renders a `TREND ANALYSIS (N-period history)` section between Key Risk Drivers and Methodology with one row per metric showing the values across periods and a "Direction" classification (improving / stable / deteriorating).
- Flagged trends (severe or concern) are emitted as risk drivers and **merged** into `top_risk_drivers` — severe trend signals can outrank point-in-time concerns.

### Caveats

- CAGR is undefined when start or end value is non-positive; the formula gracefully degrades to N/A in those cells.
- Metric requires 3+ non-None data points across the combined series (historical + current). Sparse history → metric skipped (logged in the analysis notes).

## Extra accounting PD models (private-company coverage)

Four classical bankruptcy-scoring models that run on accounting inputs only — particularly useful when expanding private-firm coverage beyond Altman/Ohlson/Zmijewski.

| Model | Equation summary | Zones |
|---|---|---|
| **Beaver (1966)** | Univariate CFO / Total Liabilities (FCF as CFO proxy) | safe > 0.15 / gray 0.05-0.15 / distress ≤ 0.05 |
| **Springate (1978)** | Canadian 4-var: 1.03·WC/TA + 3.07·EBIT/TA + 0.66·EBIT/CL + 0.40·Sales/TA | safe ≥ 0.862 / distress < 0.862 |
| **Fulmer (1984)** | 9-var calibrated to ~$5M-$50M sales firms | safe H > 0 / distress H ≤ 0 |
| **Grover (2001)** | 1.65·WC/TA + 3.404·EBIT/TA − 0.016·NI/TA + 0.057 | safe ≥ 0.01 / gray −0.02 to 0.01 / distress ≤ −0.02 |

### Behavior

- The four models always run when their accounting inputs are available; results are stored on `CreditAnalysisOutput.extra_model_results` keyed by lowercase name (`beaver`, `springate`, `fulmer`, `grover`).
- All four rows are rendered in the Methodology PD table with their score, zone, and 1-sentence interpretation.
- For **private firms**, they are blended into the headline alongside Altman/Zmijewski/Ohlson: `headline = max(Altman, Zmijewski, Ohlson, Beaver, Springate, Fulmer, Grover)`. For public firms they are displayed but not blended.

### PD calibration

The PD estimates from these four models are **zone-based illustrative defaults** (safe ≈ 0.5-1.5%, gray ≈ 8-10%, distress ≈ 22-30%), not logit-calibrated against a default panel. **The zone and score are the primary read; the PD is for ordinal comparability with the other methods**, not for absolute use. This caveat is surfaced in the memo's `LIMITATIONS` section automatically.

### Simplifications

- Beaver uses FCF as CFO proxy (CFO understated by capex)
- Springate uses EBIT in place of NI-before-tax
- Fulmer uses EBIT for NI-before-tax (V3), FCF for CFO (V4), and TA in place of tangible TA (V7); V9 (log of EBIT/IntExp) is floored at log(0.01) when coverage is non-positive
- Grover uses NI from continuing operations

## Covenant headroom analysis

Most private bank-debt loan agreements carry financial covenants. "Headroom" measures how much cushion the borrower has before tripping a covenant; tightening covenants are a standard credit memo signal independent of PD.

Populate `financials.covenants` with a `CovenantInputs` object to enable the analysis. Any field left at `None` is skipped. CapEx/EBITDA additionally needs `financials.capex_ttm` populated.

### `CovenantInputs` fields

| Field | Direction | Notes |
|---|---|---|
| `max_debt_to_ebitda` | max | e.g., 4.0 — breach when actual > limit |
| `min_interest_coverage` | min | e.g., 2.0 — EBIT/IntExp, breach when actual < limit |
| `min_current_ratio` | min | e.g., 1.2 — CA/CL |
| `min_ebitda_absolute` | min | absolute $ EBITDA floor (e.g., 10e6) |
| `max_capex_to_ebitda` | max | requires `capex_ttm` on the financials object; uses `abs(capex)/EBITDA` |
| `min_working_capital` | min | absolute $ (CA − CL) |
| `custom` | varies | `{"name": {"actual": float, "limit": float, "direction": "max"|"min"}}` |

### Severity bands (headroom = signed cushion as fraction of limit)

| Headroom | Severity |
|---|---|
| < 0% | **breach** (in violation now) — promoted as severe (sev=2) risk driver |
| 0% – 10% | **severe** — small deterioration trips the covenant — sev=2 |
| 10% – 25% | **concern** — material cushion erosion — sev=1 |
| ≥ 25% | no flag |

### Behavior

- A `COVENANT HEADROOM` section renders in the memo (after Qualitative Flags, before Trend Analysis) with one row per covenant: Actual / Limit / Direction / Headroom / Status.
- Flagged covenants (breach / severe / concern) are promoted into `top_risk_drivers` and re-sorted by severity.
- The CapEx/EBITDA covenant skips gracefully (with a note) if `capex_ttm` is not supplied.

### When to use

Any private name with bank-debt covenants. The covenant package usually lives in the credit agreement / loan summary; the analyst supplies the threshold values directly. Public investment-grade names rarely have meaningful covenants; high-yield public names often do — populate where available.

## Qualitative flags

Analyst-supplied boolean signals from filings, auditor reports, and news that auto-promote to severity-graded risk drivers. These are not derived from financials — the analyst (or an upstream filings agent) populates them on `financials.qualitative_flags` via `QualitativeFlags`.

### `QualitativeFlags` booleans

| Flag | Severity | What it means |
|---|---|---|
| `going_concern` | severe (sev=2) | Auditor expressed substantial doubt about ability to continue as a going concern (12 months) |
| `audit_qualified_opinion` | severe (sev=2) | Auditor opinion is not unqualified — accounting or scope concern |
| `material_weakness` | severe (sev=2) | Material weakness in internal controls disclosed (ICFR) — financial-reporting reliability impaired |
| `restatement_in_last_2y` | concern (sev=1) | Filed a restatement of prior-period financials in last 2 years |
| `auditor_change_in_last_1y` | concern (sev=1) | Changed auditors in last 12 months — potential disagreement signal |
| `late_filing_in_last_1y` | concern (sev=1) | Late SEC filing (NT-10K / NT-10Q) in last 12 months |

Plus `other_qualitative_notes: list[str]` — free-text bullets (key-person risk, customer concentration, regulatory inquiry, etc.) rendered under the table but not severity-flagged.

### Behavior

- A `QUALITATIVE FLAGS` section renders in the memo (right after Key Risk Drivers, BEFORE covenants — these are the most binary/severe signals) showing each flag with FLAGGED / clean / severity.
- The section is OMITTED when no flags are set (clean read; reduces noise).
- Each flagged item is promoted into `top_risk_drivers` with the mapped severity, re-sorted.

### When to use

Always populate from the most recent 10-K / 10-Q / auditor's report when working a public name; from the audited statements + management letter when working a private name. A clean qualitative read is a positive credit signal (and rendering the section is suppressed when none fire, so a clean profile reads quiet).

## Currency handling

Non-US listings (KOSPI, LSE, TSE, etc.) report financials in local currency. Labelling those raw figures with `$` misleads the reader. `credit_analysis_currency.py` detects the reporting currency from `yfinance.financialCurrency` (with ticker-suffix fallback), fetches a live FX rate (with a static fallback table when yfinance is unreachable), and renders amounts with the correct local symbol plus an approximate USD equivalent.

- `CompanyFinancials.currency` (ISO code) is populated automatically in `fetch_public_company_financials`. Manual callers should set it from the issuer's reported currency.
- `analyze()` resolves a `CurrencyInfo` once per call and threads it through `_compute_top_risk_drivers` so risk-driver value strings (EBITDA, EBIT, FCF, retained earnings) render correctly.
- Non-USD memos get a footnote at the bottom of the memo: `*FX: 1 KRW = $0.000760 USD (source: yfinance KRWUSD=X (latest close)). USD equivalents are approximate and may shift between memo runs.*`
- For USD names the rendering is unchanged: `$2.4M`, `$27.0B`, etc. — `_fmt_money` falls back to its original behavior when `currency_info` is `None` or `code == "USD"`.

`render_amount` example outputs: `₩1.8T (~$1.4B USD)`, `(₩91.0B) (~$69.2M USD loss)`, `$2.4M`.

## Agency rating cross-check

yfinance does not reliably surface S&P / Moody's / Fitch ratings, so the cross-check is opt-in: the caller supplies `CompanyFinancials.agency_ratings = AgencyRatings(sp_rating=..., moodys_rating=..., fitch_rating=..., outlook=..., last_updated=..., source=...)` and `analyze()` computes a `RatingComparison` comparing our `sp_equivalent` to the median agency consensus (translated to S&P scale).

Severity bands by `|notch_delta_vs_consensus|`:

| |delta| | Severity | Behavior |
|---|---|---|---|
| 0-1 | aligned (no flag) | Section rendered; no driver promotion |
| 2-3 | `concern` | Section rendered with explanatory bullets (timing / sector factors / model calibration) |
| 4+ | `severe` | Section rendered with explanatory bullets AND auto-promoted into `top_risk_drivers` |

The section renders in the memo immediately after the Methodology table and before Sensitivity, so the committee sees the cross-check at the point they're evaluating the rating itself. The companion module `credit_analysis_rating_check.py` exposes `compare_ratings`, `format_agency_check_section`, `normalize_rating`, `sp_to_notch_index`, `moodys_to_sp`, `compute_consensus`.

## Companion tools (standalone)

Two companion tools live alongside the main skill but are not wired into `analyze()` — they're for the I/O ends of the workflow.

### `credit_analysis_excel.py` — Excel spread reader

Reads a standard institutional credit spread workbook (`.xlsx`) and constructs a `CompanyFinancials` from the labeled rows. Useful when the user has already spread financials in Excel and wants to skip rebuilding the dataclass by hand.

### `credit_analysis_pdf.py` — Markdown -> PDF render

Renders the `format_memo()` markdown output to a PDF file. Useful for shipping the memo to a client without round-tripping through a separate Markdown viewer / Pandoc.

Both are entry points the analyst calls directly — they do not need to be touched by `analyze()` or `format_memo()`.

## Altman variant selection

| Public/Private | Manufacturer? | Variant | Distress threshold |
|---|---|---|---|
| Public | Yes | **Z** (original, 5-ratio with Sales/TA, MVE/TL) | Z < 1.81 |
| Public | No | **Z''** (4-ratio, no Sales/TA, BVE/TL) | Z'' < 1.10 |
| Private | Yes | **Z'** (5-ratio, BVE/TL) | Z' < 1.23 |
| Private | No | **Z''** (4-ratio, BVE/TL) | Z'' < 1.10 |

Zones per variant:

| Variant | Distress | Gray | Safe |
|---|---|---|---|
| Z | < 1.81 | 1.81 – 2.99 | > 2.99 |
| Z' | < 1.23 | 1.23 – 2.90 | > 2.90 |
| Z'' | < 1.10 | 1.10 – 2.60 | > 2.60 |

The Altman zone is presented in the memo as a standalone read; an Altman -> PD value (via Hillegeist-style logit) is also produced for use in the blend.

## PD -> S&P rating mapping

Based on S&P / Moody's historical default studies, illustrative buckets:

| 1-year PD bucket | S&P equivalent |
|---|---|
| ≤ 0.02% | AAA |
| ≤ 0.05% | AA+ |
| ≤ 0.08% | AA |
| ≤ 0.12% | AA- |
| ≤ 0.18% | A+ |
| ≤ 0.25% | A |
| ≤ 0.40% | A- |
| ≤ 0.60% | BBB+ |
| ≤ 1.00% | BBB |
| ≤ 1.50% | BBB- |
| ≤ 2.50% | BB+ |
| ≤ 4.50% | BB |
| ≤ 6.50% | BB- |
| ≤ 9.00% | B+ |
| ≤ 13.00% | B |
| ≤ 20.00% | B- |
| ≤ 30.00% | CCC+ |
| ≤ 45.00% | CCC |
| ≤ 60.00% | CCC- |
| ≤ 80.00% | CC |
| > 80.00% | C / D |

Real-world default rates vary year to year and by economic regime; the mapping is for screening comparability, not for trading.

## PD -> internal 1-10 rating

| Rating | Label | PD threshold |
|---|---|---|
| 1 | Highest | < 0.10% |
| 2 | Very Strong | < 0.25% |
| 3 | Strong | < 0.75% |
| 4 | Good | < 2.00% |
| 5 | Adequate | < 4.50% |
| 6 | Acceptable | < 9.00% |
| 7 | Watch | < 15.00% |
| 8 | Concern | < 25.00% |
| 9 | Substandard | < 50.00% |
| 10 | Distressed | ≥ 50.00% |

## Headline PD blending logic

The blend depends on data availability and leverage:

```python
if is_private or equity_vol is None:
    headline = max(Altman_PD, Zmijewski, Ohlson,
                   Beaver, Springate, Fulmer, Grover)  # conservative accounting

elif total_debt / equity_value < 0.10:
    headline = Hybrid PD  # leverage-weighted Merton+Zmijewski

else:
    structural = [Merton]
    structural += [CreditGrades] if it ran
    structural += [CHS] if it ran
    headline = mean(structural)
```

Note: when `is_private=True` AND `peer_tickers` is supplied AND `equity_vol is None`, the skill first proxies equity vol from the peer median (size-adjusted). This unlocks the structural branch — the private firm then takes the public-style blend path on its proxied vol.

`pd_range_low` and `pd_range_high` are the min / max across all components (ex-CDS). The memo reports the range so the reader sees the dispersion across methods.

## Risk-driver computation

`_compute_top_risk_drivers` checks each of these and returns up to 5, severity-sorted:

| Driver | Concern threshold | Severe threshold |
|---|---|---|
| Leverage (Debt/EBITDA) | > 4.0x | > 6.0x; severe > 8.0x |
| Interest coverage (EBIT/IntExp) | < 3.0x; < 1.5x | < 1.0x |
| Liquidity (current ratio) | < 1.2x | < 1.0x |
| Profitability (EBIT) | EBIT < 0 | EBITDA < 0 |
| Cash flow (FCF) | FCF < 0 | \|FCF\| > 25% of cash |
| Retained earnings | RE < 0 | \|RE\| > 50% of total assets |
| Equity vol (public) | > 60% | > 100% |
| 1-year equity return (public) | < -30% | < -50% |

Severity is binary (1 / 2) and sorted descending. Top 5 enter the memo. If fewer than 5 fire, the memo says "no drivers fired above the concern threshold" — that's a clean read.

## Sensitivity analysis

Run after the base `analyze()`. Six perturbations, each re-runs `analyze()` with a perturbed `CompanyFinancials`:

| Perturbation | What changes |
|---|---|
| Revenue -10% | `sales`, `ebit`, `ebitda`, `ni_cont` × 0.90 |
| Revenue +10% | `sales`, `ebit`, `ebitda`, `ni_cont` × 1.10 |
| Margin -200bp | `ebit -= 0.02 * sales`; same for `ebitda` and `ni_cont` |
| Margin +200bp | opposite of -200bp |
| Debt +20% | `short_term_debt`, `long_term_debt`, `total_debt` × 1.20 |
| Debt -20% | × 0.80 |

**Operating-leverage simplification (REVENUE perturbations only)**: scaling revenue moves EBIT/EBITDA at the **same margin** rather than holding fixed costs constant. For names with heavy fixed costs this UNDERSTATES the EBIT swing from a revenue shock. The margin-shift sensitivity exists for exactly that case — when fixed-cost behavior matters, lean on the margin row, not the revenue row.

Each sensitivity row returns `{"pd": new_pd, "internal_rating": N, "sp": "BB"}`.

## Scenario analysis

Three macro scenarios (base + two stresses):

| Scenario | Perturbations |
|---|---|
| **Base** | as supplied |
| **Mild Stress** | revenue -5%, EBIT margin -100bps, cash -10% |
| **Severe Stress** | revenue -15%, EBIT margin -300bps, cash -25%, interest expense +20% (refi cost) |

Each scenario re-runs `analyze()` and returns `{"pd", "internal_rating", "sp", "key_change"}`. Severe is the recommended downside boundary in the conclusion paragraph.

## Memo format

Markdown output. Target 2-3 pages when rendered. Structure:

1. Title, as-of date, horizon
2. **Executive Summary** — headline PD, internal rating, S&P equivalent, PD range across methods, Altman zone, basis, narrative; closes with an italic pointer to the **How to Read This Memo** section below
3. **How to Read This Memo** — fixed pedagogical section defining PD (actuarial vs risk-neutral), internal rating (1-10), S&P equivalent, headline blending logic, PD range, sensitivity, and scenarios. Same text across every memo; lives as `_HOW_TO_READ_SECTION` next to `_METHODOLOGY_FIXED`. Exists so a reader new to the framework doesn't have to back-channel the analyst to ask what "46% PD" or "9/10 internal rating" actually means
4. **Key Credit Metrics** — leverage, debt/EBITDA, interest coverage, current ratio
5. **Key Risk Drivers** — up to 5, ranked by severity (includes trend-derived + peer-gap + covenant + qualitative drivers when applicable)
6. **Qualitative Flags** *(when any flag is set)* — going concern / audit qualified / material weakness / restatement / auditor change / late filing
7. **Covenant Headroom** *(when `covenants` supplied)* — table of actual vs limit + headroom + status per covenant
8. **Trend Analysis** *(when historical_financials supplied)* — multi-period table with direction classification and flagged trends
9. **Peer Comparison** *(when peer_tickers supplied)* — subject vs peer-median ratios with severity flags
10. **Methodology** — pedagogical 3-lens explanation (structural / accounting / market-implied), per-method PD table with Family column, ending with a **"Read across methods"** cross-model interpretation paragraph
11. **Sensitivity Analysis** — 6 perturbations × 3 rows (PD, internal rating, S&P)
12. **Scenario Analysis** — base / mild / severe table
13. **Limitations** — Ohlson simplifications, Hillegeist calibration, sensitivity scaling, extra-models PD caveat, etc.
14. **Recommendation** — verdict (Accept / Accept with conditions / Conditional decline / Decline), rationale composed from rating + dominant drivers, suggested conditions, monitoring frequency + signals + triggers, information gaps to close before final commitment
15. **Conclusion** — 4-5 sentence synthesis (risk thesis, mitigants, conviction from cross-model dispersion, severe-stress forward look, final disposition aligned with Recommendation)

Every major section (Key Credit Metrics, Key Risk Drivers, Methodology, Sensitivity, Scenario, Limitations, Recommendation, Conclusion) opens with a one-sentence *italic preamble* that orients the reader to what the section is doing. These are fixed text — same across every memo — and exist alongside the dynamic content; they are NOT analyst-written per-credit.

Markdown renders cleanly to PDF (Pandoc, Typora, VS Code preview) without modification.

### Methodology section (pedagogical)

The methodology section now teaches the methodology rather than dumping numbers. It opens with a fixed 3-lens explainer (structural / accounting / market-implied) and lists every method by family with a one-line use-case description. The per-credit summary lists which methods ran and which were skipped, plus private-mode and CDS-blending caveats when they apply. After the per-method PD table a **"Read across methods"** paragraph synthesizes the cross-model picture based on dispersion:

- Spread < 2pp → tight convergence; high confidence
- Spread 2-10pp → modest dispersion; identifies structural-vs-accounting directional divergence and what it means
- Spread > 10pp → large dispersion; calls out which family to lean on and why

### Recommendation section (rule-based)

A new section between Limitations and Conclusion. Outputs are composed deterministically from the internal rating, top risk drivers, covenant analysis, and qualitative flags — not free-form generated.

| Rating | Default verdict | Default monitoring |
|---|---|---|
| 1-3 | Accept | Annual review |
| 4-5 | Accept (consider personal guarantee on private mid-market) | Semi-annual review |
| 6 | Accept with conditions (enhanced reserves, covenants) | Quarterly review |
| 7 | Accept with conditions (2x reserves, tight covenants, distribution cap) | Quarterly + covenant-test |
| 8 | Conditional decline (guarantee, collateral, accelerated amort) | Monthly review |
| 9-10 | Decline (collateral, third-party enhancement, distressed pricing) | Continuous; covenant-test |

Rationale text adds named mitigants (cash buffer, positive FCF, retained-earnings base), trend-deterioration call-outs (when `trend_analysis` flagged drivers exist), covenant-breach triage language (when any covenant is in breach), and auditor qualitative-flag warnings (when severe qualitative flags fire — going concern, audit qualified, material weakness). Monitoring frequency is upgraded to "Continuous; covenant-test-driven" automatically when covenant breaches are present.

Monitoring signals and trigger events are constructed from the top risk drivers (each driver family contributes its own metrics-to-track and threshold triggers, then de-duplicated). Information gaps fire on missing inputs (no covenant package, no qualitative flags, no peer basket for private-firm structural lens, no historical financials for trends, no CDS for public-name market cross-check, no retained earnings for Altman).

### CreditAnalysisOutput recommendation fields

Populated on the top-level (non-recursing) `analyze()` call only:

- `recommendation_verdict: Optional[str]` — Accept / Accept with conditions / Conditional decline / Decline
- `recommendation_rationale: Optional[str]` — 2-5 sentence composed narrative
- `recommendation_conditions: list[str]` — rating-tier defaults plus special-case appends
- `recommendation_monitoring: dict` — `{"frequency", "signals", "triggers"}`
- `information_gaps: list[str]` — items the analyst should procure/verify
- `methodology_narrative: Optional[str]` — the pedagogical methodology body (fixed across credits) + per-credit ran/skipped summary
- `cross_model_interpretation: Optional[str]` — "Read across methods" sentence

## How to invoke

```python
from credit_analysis import (
    CompanyFinancials, analyze, format_memo,
    fetch_public_company_financials,
)

# --- Public ticker (one call) ---
fin = fetch_public_company_financials("LFMD")
fin.company_name = "LifeMD, Inc."
out = analyze(fin)
print(format_memo(out))

# --- Private company (build from spread) ---
fin = CompanyFinancials(
    company_name="Acme Industrial Distribution, LLC",
    is_private=True,
    is_manufacturer=False,
    sales_ttm=420_000_000,
    ebit_ttm=33_600_000,
    ebitda_ttm=42_000_000,
    interest_expense_ttm=5_600_000,
    net_income_continuing_ops=20_400_000,
    cash_and_equivalents=18_500_000,
    fcf_ttm=22_400_000,
    short_term_debt=12_000_000,
    long_term_debt=58_000_000,
    equity_value=140_000_000,   # book equity in private mode
    total_assets=255_000_000,
    total_liabilities=115_000_000,
    current_assets=132_000_000,
    current_liabilities=68_000_000,
    retained_earnings=92_000_000,
)
out = analyze(fin)
print(format_memo(out))
```

## Pitfalls and approximations to document in the memo

### Ohlson O-Score simplifications

The published Ohlson (1980) 9-variable model needs prior-period NI to compute the `NI_diff` term, two-period loss history for the `1{NI<0 last 2 yrs}` dummy, and a GNP price-level deflator. This skill:

- **GNP deflator**: fixed at 100. Ohlson used 1968 = 100 as a base with annual reset; the absolute level is absorbed by the intercept. Cross-sectional comparability over a single period is preserved.
- **Two-period loss dummy**: defaulted to `1 if NI < 0 else 0`. Assumes a current loss is persistent. Misses cyclical names that just had a single bad year — those will read worse than they should.
- **NI_diff term**: defaulted to 0 (no prior-period NI in `CompanyFinancials`). Caller can override by computing manually before calling `analyze`.
- **FFO**: substituted with FCF. Ohlson's "funds from operations" is OCF before working-capital changes; FCF subtracts capex. For a steady-state firm the bias is small; for a heavy-capex firm FCF understates FFO and the PD reads hotter than it should.

Treat Ohlson PD as **ordinal**, not absolute.

### Hillegeist Altman -> PD calibration

The skill maps Altman Z to a 1-year PD via a Hillegeist-style logit:
```
PD = sigmoid(-1.36 - 1.08 × Z_normalized)
```
where `Z_normalized` rescales Z' and Z'' onto the original-Z scale so the distress thresholds align.

The intercept / slope are **illustrative** — they reproduce roughly the right 1y default rates by Z-band (Z=1 → ~8%, Z=1.81 → ~3.5%, Z=2.99 → ~1%, Z=4 → ~0.3%) — but they are not the published Hillegeist (2004) estimation, which was on a different panel and a different sample period. The Altman zone (safe / gray / distress) is more defensible than the implied PD; lean on the zone for client conversations and use the PD only inside the blend.

### Sensitivity scaling

Revenue sensitivities scale EBIT and EBITDA **proportionally** (same margin). For a high-fixed-cost business that's wrong — fixed costs don't move with revenue, so a 10% revenue drop should produce a larger-than-10% EBIT drop. The margin-shift sensitivity (±200bp) is the substitute for that case; if the analyst knows the cost structure is highly fixed, anchor on the margin row not the revenue row.

### Horizon scaling for accounting models

Zmijewski, Ohlson, and Altman -> PD all produce native 1-year PDs. If `horizon_years != 1`, the skill scales via constant-hazard:
```
PD_T = 1 - (1 - PD_1y)^T
```
This assumes the hazard rate is stable across the horizon. For credit work shorter than 1 year (e.g., 6 months for a working-capital line) the formula still works mechanically but is approximate.

### Equity vol on recent IPOs / illiquid names

`equity_vol` from short price history is noisy. The structural models (Merton, CG, naive, CHS) are highly sensitive to it. If the public name has < 6 months of trading history, consider entering equity vol manually with an industry-comparable proxy rather than trusting the realized number.

### Private-mode equity_value

For private firms, populate `equity_value` with **book equity** (TA − TL). Altman Z' and Z'' both use a book-equity / total-liabilities ratio. Market value of equity isn't available, and substituting a private-company valuation estimate (DCF, multiples) is a bigger source of noise than just using book.

## Cross-references

- `merton_distance_to_default/SKILL.md` — single-method ticker-level Merton DD with the full discussion of risk-neutral vs physical PD, asset-vol calibration, default-point choice, hybrid PD, liquidity DD, burn-adjusted barrier, CreditGrades, CHS, naive DD, CDS-implied. Read this first if you want to understand any individual method.
- `processor_credit_risk/SKILL.md` — payment-processor merchant credit-risk adapter (deferred revenue, customer prepayments, gift-card liability, chargeback exposure). Different audience and different problem.
- `altman_z-score/SKILL.md` — Altman Z variants in depth.
- `ohlson_o_score/SKILL.md` — Ohlson O-Score in depth.
- `zmijewski_x_score/SKILL.md` — Zmijewski X-Score in depth.
