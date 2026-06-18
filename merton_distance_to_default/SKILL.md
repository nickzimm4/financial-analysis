---
name: merton-distance-to-default
description: Compute and interpret the Merton structural credit model — distance-to-default (DD) and implied probability of default (PD) — for a public company. Use this skill whenever the user asks for a Merton model, KMV score, distance-to-default, distance to default, implied probability of default, structural credit model, asset volatility, or default point on any company with traded equity. Also use when the user asks about default risk on a company where Altman fails or is misleading: recently-IPO'd software/SaaS, biotech, growth-stage, SBC-distorted GAAP names, financials/banks (Altman doesn't apply), or anywhere the market signal is more informative than accounting. Use when comparing the credit health of multiple public names, screening watchlists by market-implied risk, or stress-testing how PD moves with equity vol.
---

# Merton Distance-to-Default (KMV)

Compute the Merton structural model: solve the two-equation Black-Scholes system for unobservable asset value and asset volatility, then derive distance-to-default and implied probability of default.

## The single most important step: don't substitute r for μ silently

The most common error is computing DD with the risk-free rate r in place of the expected asset return μ and then calling the result "the probability of default." That's the **risk-neutral PD** (= N(−d2) from Black-Scholes). It systematically overstates the real-world default probability — typically by 3–5× for investment-grade names. Decide which you want **before** computing:

- **Risk-neutral PD** (uses r): for pricing credit derivatives, comparing to CDS spreads, or any arbitrage-relative work.
- **Physical PD** (uses estimated μ): for actual default forecasting. Requires an estimate of expected asset return, usually CAPM-based or a sector equity premium. KMV's commercial EDF goes further and maps DD to a historical default-frequency table — different from N(−DD).

If the user just says "PD," default to risk-neutral and **flag the caveat** in the output. Don't pretend the two are the same.

## When to use Merton vs Altman

Merton wins anywhere the market signal beats the accounting signal:

| Company profile | Use |
|---|---|
| Public bank, insurer, broker-dealer | **Merton** (Altman doesn't apply — deposit/reserve liabilities break the ratios) |
| Recently-IPO'd SaaS/tech (negative GAAP, heavy SBC) | **Merton** (Altman X2/X3 are meaningless on big SBC-driven losses) |
| Clinical-stage biotech (no revenue, R&D burn) | **Merton** if liquid; otherwise note both fail and lean on cash runway |
| Growth-stage public company, scaling losses | **Merton** (Altman penalizes growth losses; market sees the option value) |
| Established public manufacturer | Either — Altman is fine, Merton adds market-implied view |
| Private company | **Altman Z'** (no equity vol → Merton can't be solved) |
| Thinly-traded OTC, micro-cap with stale price | Neither — equity vol is noise |

Rule of thumb: if equity is publicly traded, liquid, and has at least ~6 months of price history, Merton is informative. If GAAP is distorted by SBC, R&D, or non-cash charges, Merton is **more** informative than Altman.

## The model

Equity is a call option on the firm's assets with strike = default point D and maturity T. Two unknowns (V_A, σ_A); two equations (Black-Scholes call value + Itô lemma linking equity vol to asset vol).

**Equation 1 — Black-Scholes call:**
```
E = V_A · N(d1) − D · e^(−rT) · N(d2)
```

**Equation 2 — Itô link (equity vol to asset vol):**
```
σ_E · E = N(d1) · σ_A · V_A
```

Where:
```
d1 = [ln(V_A / D) + (r + σ_A² / 2) · T] / (σ_A · √T)
d2 = d1 − σ_A · √T
```

Solve simultaneously for V_A and σ_A given observed E, σ_E, D, r, T. Two standard numerical approaches:

- **Newton-Raphson on the 2D system** (fast, but needs a good starting point).
- **KMV fixed-point iteration**: (i) seed V_A = E + D and σ_A = σ_E · E / (E + D); (ii) compute d1, d2, plug into Eq. 1 to update V_A; (iii) recompute σ_A from Eq. 2; (iv) repeat until both converge. Robust, ~10–50 iterations.

**Distance-to-default:**
```
DD = [ln(V_A / D) + (μ − σ_A² / 2) · T] / (σ_A · √T)
```

**Probability of default:**
```
PD = N(−DD)
```

Substitute r for μ → **risk-neutral PD = N(−d2)**. This is the most common variant in practice; just label it correctly.

## The default point D (KMV convention)

```
D = Short-term debt + 0.5 × Long-term debt
```

Why: at horizon T = 1 year, all short-term debt comes due (must be repaid or rolled), but only a fraction of long-term debt requires service or rollover within the year. KMV calibrated the 0.5 weight empirically against actual defaults — companies typically don't default until liabilities cross somewhere between total debt and short-term debt.

| Default point variant | When to use |
|---|---|
| **STD + 0.5 × LTD** (KMV) | Default. Standard for T = 1 year. |
| Total debt | Conservative; for short horizons (T < 1y) where rollover risk is high. |
| Total liabilities | Very conservative; closer to Merton's original 1974 formulation. Overstates D for most firms. |
| STD + α × LTD with α tuned | Research / sensitivity analysis. Don't tune α to match a CDS spread — that's circular. |

**Cash netting**: standard KMV does **not** net cash from D. Some practitioners use net debt (D − cash) to reflect that cash can service obligations. Document the choice; the two can give materially different DD for cash-rich names (think large-cap tech with $50B cash).

**Negative or zero D**: companies with no debt (or net cash > debt under net-debt convention) cannot default in this model. DD → ∞, PD → 0. State this explicitly in the output rather than silently dividing by zero — it's the right answer, but the user should know the model is degenerate for that name.

## Inputs and where to find them

- **E (market cap)** = current price × basic shares outstanding. From yfinance `info["marketCap"]` or compute manually. Use basic shares, not diluted.
- **σ_E (annualized equity volatility)** = stdev of daily log returns × √252. Default window = 252 trading days (1 year). 90-day window is also common and more responsive to regime shifts. For names with <1y of history (recent IPOs), use whatever exists and **note the limitation** — vol is mismeasured during early trading and tends to be elevated.
- **STD (short-term debt)** = current portion of long-term debt + short-term borrowings + commercial paper, from balance sheet. Operating lease current portion can be included if material.
- **LTD (long-term debt)** = long-term debt + non-current lease liabilities (if applying broadly). Don't include deferred tax, pension, or other non-debt liabilities under KMV convention.
- **r (risk-free rate)** = Treasury yield matching horizon T. For T = 1y, use the 1-year Treasury (FRED series `DGS1`). Continuously compounded; the formula uses e^(−rT), so ensure r is in the right basis (annualized continuous is fine; small-r differences won't materially shift DD).
- **T (horizon)** = 1 year by default. KMV's commercial EDF uses 1y; longer horizons (3y, 5y) are sometimes used for term-structure work but require longer-horizon default points.
- **μ (expected asset return, optional)** = if computing physical PD: r + β · ERP works as a rough estimate (use levered β unlevered to asset β by V_A and equity-only weight). Most practitioners just use r and label as risk-neutral.

## Reference Python implementation

Drops into any environment with `yfinance`, `numpy`, `scipy`. Solves via fixed-point iteration (robust); prints output matching the template below.

```python
import numpy as np
import yfinance as yf
from scipy.stats import norm
from scipy.optimize import fsolve

def merton_dd(ticker: str, r: float = 0.045, T: float = 1.0, vol_window: int = 252,
              short_term_debt: float = None, long_term_debt: float = None,
              market_cap: float = None, equity_vol: float = None):
    """Solve Merton structural model for DD and risk-neutral PD."""
    tk = yf.Ticker(ticker)

    # E: market cap
    if market_cap is None:
        market_cap = tk.info.get("marketCap")
    E = float(market_cap)

    # sigma_E: annualized daily log-return stdev
    if equity_vol is None:
        px = tk.history(period=f"{vol_window + 30}d")["Close"].dropna()
        logret = np.log(px / px.shift(1)).dropna().tail(vol_window)
        equity_vol = logret.std() * np.sqrt(252)
    sigma_E = float(equity_vol)

    # D: default point = STD + 0.5 * LTD
    if short_term_debt is None or long_term_debt is None:
        bs = tk.balance_sheet
        # yfinance field names vary; user should pass explicitly for production
        std_val = bs.loc["Current Debt"].iloc[0] if "Current Debt" in bs.index else 0
        ltd_val = bs.loc["Long Term Debt"].iloc[0] if "Long Term Debt" in bs.index else 0
        short_term_debt = float(std_val)
        long_term_debt = float(ltd_val)
    D = short_term_debt + 0.5 * long_term_debt

    if D <= 0:
        return {"ticker": ticker, "E": E, "sigma_E": sigma_E, "D": D,
                "V_A": E, "sigma_A": sigma_E, "DD": float("inf"), "PD": 0.0,
                "note": "No debt-like liabilities; DD undefined (infinite)."}

    # Solve 2-equation system via fsolve
    def equations(x):
        V_A, sigma_A = x
        if V_A <= 0 or sigma_A <= 0:
            return [1e6, 1e6]
        d1 = (np.log(V_A / D) + (r + 0.5 * sigma_A**2) * T) / (sigma_A * np.sqrt(T))
        d2 = d1 - sigma_A * np.sqrt(T)
        eq1 = V_A * norm.cdf(d1) - D * np.exp(-r * T) * norm.cdf(d2) - E
        eq2 = norm.cdf(d1) * sigma_A * V_A - sigma_E * E
        return [eq1, eq2]

    V_A_init = E + D
    sigma_A_init = sigma_E * E / (E + D)
    V_A, sigma_A = fsolve(equations, [V_A_init, sigma_A_init], full_output=False)

    # Risk-neutral DD and PD (uses r in place of mu)
    DD = (np.log(V_A / D) + (r - 0.5 * sigma_A**2) * T) / (sigma_A * np.sqrt(T))
    PD = norm.cdf(-DD)

    return {"ticker": ticker, "E": E, "sigma_E": sigma_E,
            "STD": short_term_debt, "LTD": long_term_debt, "D": D,
            "r": r, "T": T, "V_A": V_A, "sigma_A": sigma_A,
            "DD": DD, "PD": PD}

# Example
# result = merton_dd("AAPL", r=0.045)
# print(result)
```

## Output format

Always present using this template, with concrete numbers (illustrative example here uses a hypothetical mid-cap industrial "ACME Corp"):

```
Merton Distance-to-Default: ACME Corp (as of 2026-05-10)

Inputs:
  Market cap (E):                     $12,400 M
  Equity volatility (σ_E, 252d ann.): 38.0%
  Short-term debt (STD):              $   850 M
  Long-term debt (LTD):               $ 4,200 M
  Total debt / market cap:            40.7%   ← hybrid trigger NOT fired (≥ 20%)
  Default point D = STD + 0.5×LTD:    $ 2,950 M
  Risk-free rate (r, 1y):             4.50%
  Horizon (T):                        1.00 year

Solved (fixed-point, 18 iterations):
  Asset value (V_A):                  $15,310 M
  Asset volatility (σ_A):             30.7%

Distance-to-default and PD (risk-neutral):
  DD                                  =  4.92
  PD = N(−DD)                         =  0.000043  (0.0043%)

Zone: Investment-grade / very safe (DD > 4)

Interpretation: ACME's market-implied asset cushion is large — assets exceed the
default point by ~5.2× the annualized asset-vol distance. The DD is consistent
with single-A or better unsecured rating. Watch items: (1) PD reported is
risk-neutral; physical PD is typically 3–5× lower, so true 1y default odds are
near zero. (2) σ_E uses 252-day window — recompute on 90-day if user wants
a more responsive read.
```

For names with no debt:
```
Merton Distance-to-Default: NODEBTCO Corp

Default point D = $0 (no short-term or long-term debt).
Model degenerate: DD → ∞, PD → 0.
The Merton model assumes default occurs when V_A < D; with D = 0 default cannot
occur in this model. This is the correct mechanical answer but means the model
provides no information for this name. Use Altman or operational metrics instead.
```

## Interpretation thresholds

| DD | Risk-neutral PD | Zone | Rough rating analog |
|---|---|---|---|
| > 4 | < 0.003% | Investment-grade, very safe | A or better |
| 3–4 | 0.003% – 0.13% | Solid | BBB |
| 2–3 | 0.13% – 2.3% | Watch list | BB |
| 1–2 | 2.3% – 16% | Elevated risk | B |
| < 1 | > 16% | Distressed | CCC or below |

**Real-world vs risk-neutral**: KMV's commercial EDFs map DD to historical default frequencies, and at any given DD the empirical 1y default rate is typically 3–5× lower than N(−DD). A risk-neutral PD of 5% might map to a real-world EDF of ~1%. If presenting PD to a non-quant user, lean on the DD number directly and call PD "model-implied / risk-neutral, not actuarial."

## Low-leverage edge case: Hybrid PD with capital-structure weighting

Merton silently breaks for names where contractual debt is trivial relative to enterprise value. The default barrier D becomes too small to be the binding constraint — DD prints deep investment-grade even when the firm is burning cash and the real risk is operational (running out of cash, dilutive raise, going-concern doubt). LFMD is the canonical example: total debt $6.5M against $191M market cap → DD = 10.15 even with continuing-ops loss of −$10M and 87% gross-margin SaaS that isn't yet profitable. The model isn't wrong; it's answering a question that isn't binding.

**Trigger condition**: if `total_debt / market_cap < 10%`, do NOT report Merton DD as the headline credit number. Compute and report a hybrid PD instead.

### Hybrid PD formula

```
w_merton = min(1.0, (total_debt / market_cap) / 0.20)
PD_hybrid = w_merton · PD_merton + (1 − w_merton) · PD_accounting
```

- **`total_debt / market_cap < 2%`** → w_merton ≈ 0.10; the accounting model drives almost the entire signal.
- **`total_debt / market_cap = 10%`** → w_merton = 0.50; equal weight.
- **`total_debt / market_cap ≥ 20%`** → w_merton = 1.0; pure Merton, no blend.

The 20% denominator is calibrated so the blend turns off for names where leverage is genuinely the binding constraint (most large-cap industrials, financials, levered buyouts). Tune if you have a specific portfolio context — but document the choice.

### Picking PD_accounting

Default: Zmijewski computed on **continuing-operations net income** (not reported NI). Why:
- Zmijewski's logit gives a clean PD on [0, 1]; Altman gives a Z-score that doesn't map directly to PD without a separate calibration table.
- Continuing-ops NI strips out one-time discontinued-ops gains (LFMD's RexMD divestiture, e.g.) that can flip the score from "non-bankrupt" to "bankrupt" — the bridge matters.
- If Zmijewski is unavailable, fall back to Ohlson O-Score on continuing-ops NI (also logit-based).
- A third option is the **Campbell-Hilscher-Szilagyi (2008) hazard PD** (see Method 7 below). CHS uses both accounting and market inputs, including equity volatility and excess return, where Zmijewski uses only accounting ratios. For names where the market signal is informative (most public equities) CHS is the better choice; for distress regimes where accounting captures the signal cleanly (Zmijewski was trained on bankruptcies, not market vol), Zmijewski may calibrate tighter. The `hybrid_pd` blender accepts either PD as `pd_accounting`.
- Don't blend with Altman directly — Altman's Z is a score, not a probability, and the implicit PD calibration depends on the variant (Z, Z', Z''). If Zmijewski/Ohlson/CHS aren't available, map Altman to PD via the standard Hillegeist (2004) calibration before blending.

### Worked example: LFMD (5/2026)

| Component | Value |
|---|---|
| Total debt | $6.5M |
| Market cap | $191M |
| total_debt / market_cap | 3.4% |
| **w_merton** | min(1.0, 0.034 / 0.20) = **0.17** |
| PD_merton (risk-neutral, σ_E = 40%) | ~0.0% |
| Zmijewski X (continuing-ops NI = −$10.2M) | +0.14 |
| PD_zmijewski (logit) | 53.4% |
| **PD_hybrid** | 0.17 × 0.0% + 0.83 × 53.4% = **44.3%** |

Headline read: PD ≈ 44%. The Merton DD of 10.15 is reported as a *secondary* metric with the flag "mechanical — leverage too low for default to be the binding constraint."

### Implementation (extends `merton_dd` above)

```python
def merton_hybrid_pd(ticker, total_debt, market_cap, pd_merton,
                     pd_accounting, threshold_lev=0.20):
    """Blend Merton PD with an accounting-model PD by capital-structure weight."""
    if market_cap <= 0:
        return None
    lev = total_debt / market_cap
    w_merton = min(1.0, lev / threshold_lev)
    pd_hybrid = w_merton * pd_merton + (1 - w_merton) * pd_accounting
    return {
        "leverage_ratio": lev,
        "w_merton": w_merton,
        "w_accounting": 1 - w_merton,
        "pd_merton": pd_merton,
        "pd_accounting": pd_accounting,
        "pd_hybrid": pd_hybrid,
        "trigger_low_leverage": lev < 0.10,
    }
```

### Reporting rules

- **Always print the leverage ratio** (`total_debt / market_cap`) at the top of the output, even when the trigger doesn't fire — it's free context for the reader.
- **When trigger fires**: lead with PD_hybrid as the headline; show the components and weights; flag Merton DD as secondary.
- **When trigger doesn't fire** (lev ≥ 20%): report Merton as primary; mention hybrid was checked and not needed.
- **In the 10–20% gray zone**: report both, let the reader pick.

## Liquidity DD: runway-based parallel signal

For unprofitable, low-debt firms the binding default question isn't "can they service debt" — it's "will the cash run out before they get to profitability or raise again." Liquidity DD answers that question directly. It is a **parallel** signal to Merton/Hybrid PD, not a replacement: Merton models the debt barrier, Liquidity DD models the cash barrier, and a low-debt cash-burning firm needs both numbers to be read honestly.

### Formula

```
DD_liq = (Cash − F_short_term_obligations) / (σ_burn × √T)
```

Where:
- **Cash** = cash + cash equivalents + short-term investments (treat marketable securities as cash if the firm uses them as a liquidity pool — most SaaS/biotech does).
- **F_short_term_obligations** = near-term contractual cash needs over horizon T: short-term debt amortization, current portion of operating leases, preferred dividends due in T, known earn-out / milestone payments. **Not** AP or deferred revenue — those are operating items, not liquidity calls.
- **σ_burn** = standard deviation of the last 8 quarterly free cash flows, annualized. See calibration below.
- **T** = horizon in years, default 1.0 (match the Merton convention so the two numbers sit on the same time axis).

The numerator is **liquidity headroom in dollars**. The denominator is the 1-year dispersion of operating cash flow. The ratio is how many standard deviations of burn the firm can absorb before cash hits zero.

### Trigger condition

Compute Liquidity DD when **either**:
1. `total_debt / market_cap < 10%` (same trigger as Hybrid PD — Merton's debt barrier isn't binding, so report the cash barrier instead), **or**
2. The user explicitly asks for runway, cash burn, or going-concern analysis on any name.

Report Liquidity DD **alongside** Merton DD and Hybrid PD when the trigger fires. **Do not blend the two.** They answer different questions: Merton/Hybrid is "is the firm structurally insolvent on a market-implied basis"; Liquidity DD is "does the cash get to the next milestone." A name can score IG-equivalent on both and still be a bad investment; a name can score watch-list on Hybrid and IG on Liquidity (well-funded but operationally distressed) — that combination is informative and gets lost if you average them.

### σ_burn calibration

Use the standard deviation of the **last 8 quarterly free cash flows**, then annualize:

```
σ_burn_annual = stdev(FCF_q[-8:]) × 2     # 8 quarters covers 2 years; ×2 scales quarterly σ to annual
```

The ×2 (rather than ×√4) reflects that quarterly FCFs are serially correlated for operating businesses — the naive √n scaling understates annual dispersion. If quarters look genuinely independent (rare), use ×√4; document the choice.

- **If only 6–7 quarters available** (recent IPO, restated history): compute on what exists and flag "σ_burn estimated on <8 quarters — noisy."
- **If <6 quarters available**: don't report Liquidity DD as a number. State "insufficient FCF history for stable σ_burn" and fall back to single-quarter burn rate (Cash / |FCF_TTM|) as a runway-in-years figure with an explicit caveat.
- **Sign convention**: FCF is signed (positive for cash-generating quarters, negative for burn). σ_burn is the dispersion, so it stays positive regardless.

### Worked example: LFMD (5/2026)

| Component | Value |
|---|---|
| Cash + short-term investments | $36.8M |
| Short-term obligations (debt amort + lease current) | ~$0M (no near-term debt; lease current already in working capital) |
| Last 8 quarterly FCFs, σ (stdev) | ~$4M/quarter |
| σ_burn annualized (×2) | ~$8M |
| Numerator | $36.8M − $0 = $36.8M |
| Denominator | $8M × √1 = $8M |
| **DD_liq** | **4.6** |

Read: LFMD has roughly 4.6 standard deviations of annual burn-variability between current cash and zero. By the Liquidity DD table below that's IG-equivalent on runway — and unlike the Merton DD of 10.15, it's IG **for the right reason**: the firm raised cash from the RexMD divestiture and isn't burning fast relative to its float. The Hybrid PD of ~44% still flags the operational concern (it's losing money on continuing ops); Liquidity DD says they have time. Both numbers are true; reporting only one would be misleading.

### Implementation

```python
def liquidity_dd(ticker: str, T: float = 1.0,
                 cash: float = None, short_term_obligations: float = 0.0,
                 sigma_burn_annual: float = None):
    """Cash-runway distance-to-default. Parallel signal to merton_dd for low-debt names.

    DD_liq = (Cash - F_st) / (sigma_burn * sqrt(T))
    where sigma_burn = stdev of last 8 quarterly FCFs, annualized.
    """
    import numpy as np
    import yfinance as yf
    tk = yf.Ticker(ticker)

    if cash is None:
        bs = tk.quarterly_balance_sheet
        cash_fields = ["Cash And Cash Equivalents",
                       "Cash Cash Equivalents And Short Term Investments",
                       "Cash And Short Term Investments"]
        cash = None
        for f in cash_fields:
            if f in bs.index:
                cash = float(bs.loc[f].iloc[0])
                break
        if cash is None:
            raise ValueError(f"{ticker}: no cash field found in quarterly balance sheet")

    n_quarters_used = None
    sigma_burn_note = None
    if sigma_burn_annual is None:
        qcf = tk.quarterly_cashflow
        fcf_fields = ["Free Cash Flow"]
        fcf_series = None
        for f in fcf_fields:
            if f in qcf.index:
                fcf_series = qcf.loc[f].dropna()
                break
        if fcf_series is None:
            ocf = qcf.loc["Operating Cash Flow"].dropna() if "Operating Cash Flow" in qcf.index else None
            capex = qcf.loc["Capital Expenditure"].dropna() if "Capital Expenditure" in qcf.index else None
            if ocf is None:
                raise ValueError(f"{ticker}: no FCF or Operating CF available")
            fcf_series = ocf + (capex if capex is not None else 0)

        fcf_q = fcf_series.head(8).astype(float).values
        n_quarters_used = len(fcf_q)

        if n_quarters_used < 6:
            return {
                "ticker": ticker, "cash": cash, "short_term_obligations": short_term_obligations,
                "n_quarters_used": n_quarters_used,
                "DD_liq": None,
                "note": f"Insufficient FCF history ({n_quarters_used} quarters); "
                        f"fallback runway = Cash / |FCF_TTM| = "
                        f"{cash / abs(fcf_q.sum()):.2f} years (single-point estimate).",
            }

        sigma_burn_quarterly = float(np.std(fcf_q, ddof=1))
        sigma_burn_annual = sigma_burn_quarterly * 2.0

        if n_quarters_used < 8:
            sigma_burn_note = f"sigma_burn estimated on {n_quarters_used} quarters (<8) — noisy."

    numerator = cash - short_term_obligations
    denominator = sigma_burn_annual * np.sqrt(T)
    if denominator <= 0:
        return {
            "ticker": ticker, "cash": cash, "short_term_obligations": short_term_obligations,
            "sigma_burn_annual": sigma_burn_annual, "DD_liq": float("inf"),
            "note": "sigma_burn near zero — firm is not burning. Liquidity DD not informative; "
                    "use Merton/Hybrid for credit read.",
        }
    DD_liq = numerator / denominator

    return {
        "ticker": ticker, "cash": cash, "short_term_obligations": short_term_obligations,
        "sigma_burn_annual": sigma_burn_annual, "n_quarters_used": n_quarters_used,
        "T": T, "DD_liq": DD_liq, "note": sigma_burn_note,
    }
```

### Reporting rules

- **Always print the leverage ratio at the top** (same as Hybrid PD section). If it's below 10%, print Merton DD, Hybrid PD, **and** Liquidity DD as three separate numbered lines — don't bury one inside another.
- **Print σ_burn and n_quarters_used** below the DD_liq number. The reader needs to know whether the denominator is built on a stable history or 6 noisy quarters.
- **Don't average Liquidity DD with Merton/Hybrid.** Show them side-by-side and write a one-line interpretation that reconciles them ("structural credit looks fine; runway looks fine; operational PD on continuing ops is elevated — three distinct reads").
- **For high-debt names** (`total_debt / market_cap ≥ 20%`): Liquidity DD is optional and usually not informative — debt service is the binding event, not cash runout. Skip unless the user explicitly asks.

### Interpretation thresholds

| DD_liq | Zone | Read |
|---|---|---|
| > 4 | Comfortable runway | Cash buffer >> burn-vol; multi-year runway under normal conditions |
| 3–4 | Adequate | Comfortable through 1y; should be raising opportunistically, not under duress |
| 2–3 | Watch | Burn-vol is starting to bite the buffer; 6–12 months before raise becomes mandatory |
| 1–2 | Tight | Going-concern conversations are appropriate; expect dilutive raise or cost cuts |
| < 1 | Distressed liquidity | Cash insufficient to absorb one σ of operational variance over T; near-term raise or shutdown |

**Cross-comparison caveat**: DD_liq and Merton DD share a "standard deviations of cushion" interpretation but the *units of the σ are different* — asset-volatility for Merton, burn-volatility for Liquidity DD. A DD_liq of 4 and a Merton DD of 4 are **not** the same risk level even loosely; they're measuring distance along different axes. Use the table for the table's purpose (rough zoning of the cash signal) and don't directly map DD_liq into the rating-analog column from the Merton table.

### Pitfalls to flag

- **8 quarters is a short window.** A single one-time working-capital swing (large AR collection, inventory build, tax payment, deferred-rev unlock) can dominate σ_burn and either make the firm look more or less volatile than its operating reality. Always glance at the 8 quarterly FCFs before trusting the σ.
- **Just-raised-cash optical illusion.** A firm that closed a $100M secondary three months ago will have a huge cash balance and look IG on liquidity even if the underlying burn hasn't changed. The signal degrades fast — if the cash is fresh, derate DD_liq mentally or compute on pro-forma "cash before recent raise" to see the steady-state read.
- **σ_burn → 0 for non-burners.** Profitable firms with stable positive FCF have σ_burn near zero, which blows up the denominator and prints DD_liq → ∞. The implementation guards against this and returns a "not informative" note — don't apply Liquidity DD to firms that aren't burning, the model is degenerate for that case.
- **Lumpy capex distorts the read.** Manufacturers and infrastructure names have multi-year capex cycles; one quarter of $50M capex and seven of $5M makes σ_burn look enormous when the business is fine. Either smooth capex (use TTM/4 in place of quarterly capex) or use Operating CF rather than Free CF as the input — document the choice.
- **Discontinued ops contaminate the history.** LFMD's RexMD divestiture sits in two of the recent eight quarters and inflates FCF dispersion artificially. Where possible, compute σ_burn on **continuing-operations** FCF. yfinance doesn't split this out; you have to read 10-Qs.
- **The denominator scales with √T, not T.** A common error is to compare a 2-year DD_liq with a 1-year Merton DD without rescaling. Either keep both at T=1, or scale Merton's horizon to match — but don't mix.
- **Off-balance-sheet liquidity (revolvers, ATM facilities).** Standard formula uses cash only. Most pre-profit firms have an at-the-market equity facility that adds ~5–10% of market cap of additional dry powder. Mention it in the output as a footnote rather than adding it to the numerator — drawing on an ATM at a depressed price is dilution, not free liquidity.

## Burn-adjusted default barrier: expanding F beyond contractual debt

The KMV default point `D = STD + 0.5·LTD` measures the debt wall — but for cash-burning, lease-heavy, or preferred-funded names, the going-concern wall sits well above that. A SaaS name with $3M of bank debt, $3M of capitalized leases, and $3M/yr of preferred dividend obligations isn't running into a $3M barrier; it's running into something closer to $10M. The base Merton barrier silently understates the obligations that must actually be funded over T, and DD prints too high. This adjustment expands F to the cash obligations a creditor or rating analyst would actually look at — without leaving the Merton framework.

**Trigger condition**: apply burn-adjusted F when **any of (leases + preferred dividends + forward burn)** exceed **25% of base D**. Below that, the adjustment is rounding error and not worth the methodological complication. The 25% threshold is calibrated to materiality: anything that moves D less than a quarter doesn't move DD enough to change the zone classification.

### Augmented default point

```
F' = STD + 0.5·LTD                            (base KMV D)
   + max(0, -FCF_TTM × T)                     (forward burn, only if negative)
   + lease_obligations_due_in_T               (operating + finance lease current portion)
   + preferred_dividends_due_in_T             (coupon × par for cumulative preferred)
   + other_contractual_commitments_in_T       (take-or-pay, minimum royalties, etc.)
```

Use **continuing-operations FCF** for the burn term, same reasoning as the Hybrid PD section — one-time divestiture cash flows can mask underlying burn. Cap the burn term at zero when FCF_TTM is positive; we're not subtracting cash generation from the barrier (a firm covering its lease bill from operations doesn't have a going-concern leak).

### Worked example: LFMD (5/2026)

| Component | Value |
|---|---|
| STD | ~$2M |
| 0.5 × LTD | ~$1.5M |
| **Base F (KMV)** | **$3.5M** |
| Forward burn (TTM FCF reported = −$1.2M) | +$1.2M |
| Operating lease current portion | +$3.0M |
| Preferred dividends (Series A, 8.875%) | +$3.1M |
| **F' (reported basis)** | **~$10.8M** |
| Forward burn on continuing-ops (~$8M/yr) | +$8.0M instead of $1.2M |
| **F' (continuing-ops basis)** | **~$17.5M** |

Recomputed DD: **10.15 → ~7.5** on reported basis, **→ ~6.5** on continuing-ops basis. Both still investment-grade. That's the honest answer: even after a 3–5× expansion of the barrier, LFMD's $191M market cap dwarfs F'. The model is internally consistent; the equity cushion is just genuinely large. This is a refinement, not a fix for low-leverage names — pair with Hybrid PD, don't substitute.

### Implementation

```python
def burn_adjusted_barrier(ticker: str, T: float = 1.0,
                          short_term_debt: float = None,
                          long_term_debt: float = None,
                          fcf_ttm: float = None,
                          lease_current: float = None,
                          preferred_div_annual: float = None,
                          other_commitments: float = None,
                          use_continuing_ops_fcf: float = None):
    """Compute F' = base KMV D + cash-obligation overlay.

    yfinance reliability:
      - STD/LTD: usually present but field names vary; pass explicitly for production.
      - fcf_ttm: tk.cashflow 'Free Cash Flow' is OK for reported basis; continuing-ops
        must be derived manually (reported FCF − discontinued-ops cash flow).
      - lease_current: 'Current Capital Lease Obligation' is often missing on yfinance;
        operating-lease current portion almost never populated. Pull from 10-K/10-Q.
      - preferred_div_annual: yfinance does not expose this reliably. Read the equity
        footnote (rate × par × shares outstanding).
    """
    tk = yf.Ticker(ticker)

    if short_term_debt is None or long_term_debt is None:
        bs = tk.balance_sheet
        std_val = bs.loc["Current Debt"].iloc[0] if "Current Debt" in bs.index else 0
        ltd_val = bs.loc["Long Term Debt"].iloc[0] if "Long Term Debt" in bs.index else 0
        short_term_debt = float(short_term_debt or std_val)
        long_term_debt = float(long_term_debt or ltd_val)

    base_D = short_term_debt + 0.5 * long_term_debt

    fcf = use_continuing_ops_fcf if use_continuing_ops_fcf is not None else fcf_ttm
    if fcf is None:
        try:
            fcf = float(tk.cashflow.loc["Free Cash Flow"].iloc[0])
        except Exception:
            fcf = 0.0
    burn_addon = max(0.0, -fcf * T)

    lease_addon = float(lease_current or 0.0) * T
    pref_addon = float(preferred_div_annual or 0.0) * T
    other_addon = float(other_commitments or 0.0) * T

    F_prime = base_D + burn_addon + lease_addon + pref_addon + other_addon
    overlay = F_prime - base_D
    trigger = overlay >= 0.25 * base_D if base_D > 0 else overlay > 0

    return {
        "base_D": base_D,
        "burn_addon": burn_addon,
        "lease_addon": lease_addon,
        "preferred_addon": pref_addon,
        "other_addon": other_addon,
        "F_prime": F_prime,
        "overlay_pct_of_base": (overlay / base_D) if base_D > 0 else float("inf"),
        "trigger_fired": trigger,
    }

# Composes with merton_dd: pass F_prime as effective default point.
# bar = burn_adjusted_barrier("LFMD", lease_current=3.0e6, preferred_div_annual=3.1e6,
#                             use_continuing_ops_fcf=-8.0e6)
# result = merton_dd("LFMD", short_term_debt=bar["F_prime"], long_term_debt=0)
```

The composition trick (pass `F_prime` as STD with LTD = 0) keeps `merton_dd` untouched; the solver still produces V_A, σ_A, DD against the expanded barrier. Cleaner than threading a new parameter through the solver.

### Reporting rules

- **Always print the F-decomposition table** when the trigger fires — readers need to see where the $10.8M came from, not just the final number. Show base D, burn, leases, preferreds, other.
- **Label as "Burn-adjusted DD"** in the output — never as plain "Merton DD." The methodology departs from KMV convention; don't smuggle it through.
- **Show both the reported-basis F' and continuing-ops F'** when discontinued operations are material (LFMD-style). Let the reader pick which barrier to anchor on.
- **Relationship to Hybrid PD**: these are complements, not substitutes. Hybrid PD asks "is debt big enough to matter?" Burn-adjusted F' asks "did we count all the obligations?" For LFMD both fire; report Hybrid PD as the credit headline and Burn-adjusted DD as the structural cross-check. If only one fires, lead with that one.
- **Don't blend burn-adjusted DD into the Hybrid PD's `pd_merton` input** unless you've also recalibrated the 20% leverage denominator — the trigger logic assumes base D, and swapping F' shifts the implicit leverage ratio without the threshold knowing.

### When to use

| Situation | Use burn-adjusted F'? |
|---|---|
| Lease-heavy retailer, REIT-adjacent, restaurant chain | **Yes** — leases are real obligations, base D understates |
| Preferred-funded financial or BDC | **Yes** — preferred coupons are non-discretionary in practice |
| Cash-burning SaaS / biotech with no leases or preferreds | Marginal — burn alone usually doesn't trip the 25% trigger; rely on Hybrid PD instead |
| Established industrial with cash-generating ops | **No** — overlay < 25% of base D, not worth the noise |
| Bank or insurer | **No** — deposit/reserve liabilities are a separate problem; this overlay isn't designed for them |

**Honest assessment**: this is a refinement, not a rescue. For LFMD the adjustment moves DD from 10.15 to 6.5 — still investment-grade, still mechanically not the binding risk. The value is methodological honesty (we counted what should be counted) and cross-sectional comparability (a lease-light SaaS and a lease-heavy SaaS now have comparable barriers). Don't expect it to flip a name from safe to distressed; expect it to tighten the spread between names whose obligation structures differ.

## Sensitivity-only: capitalized operating losses as quasi-debt

This is a **stress-test tool, not a headline credit number.** The method treats persistent operating losses as an implicit going-concern obligation by capitalizing −EBIT_TTM at some multiple κ and adding the result to the default barrier. The mechanics are defensible; the choice of κ is not. There is no clean empirical calibration that fixes κ — it's a knob, and the DD output moves dramatically with it. Anyone presenting a single capitalized-loss DD as their headline credit read is either fooling themselves or selling something.

**The right way to use this section: report a sensitivity range across κ ∈ {3, 5, 10}, not a point estimate.** If you need a single number for a low-leverage cash-burner, use Hybrid PD (Option 3 above) instead. This method exists to answer the narrower question: *"if we treated operating losses as debt-equivalent obligations, how would DD respond?"* That's an interesting stress test. It is not a primary credit metric.

### F'' formula

```
F'' = STD + 0.5·LTD + max(0, −EBIT_TTM × κ)
```

Where:
- **STD, LTD** — same as the KMV default point: short-term debt + 50% of long-term debt.
- **EBIT_TTM** — trailing-twelve-month operating income. Use EBIT directly if available; otherwise compute from the income statement (Revenue − COGS − OpEx). Strip out one-time items if they materially distort the run-rate.
- **max(0, ·)** — if the firm is operating-profitable, the adjustment is zero and F'' = F. The method only bites for loss-makers.
- **κ** — capitalization multiple. Treat as a free parameter. Run κ ∈ {3, 5, 10} and report the range.

The intuition: 5× loosely corresponds to a 5-year payback of accumulated burn; 3× and 10× bracket it. None of these is calibrated against empirical default frequencies — that's the gameability problem.

### Sensitivity table approach

Always report at least three κ values. A single κ is indefensible against "why not 3× or 10×?" The table answers that question by showing both.

### LFMD worked example (5/2026)

| Component | Value |
|---|---|
| STD + 0.5·LTD (base F) | $3.5M |
| EBIT_TTM | −$7.7M |
| Market cap | $191M |
| Equity vol (σ_E, 252d) | 40% |

| κ | Quasi-debt added | F'' | DD | Rating analog |
|---|---|---|---|---|
| 3 | $23.1M | $26.6M | ~4.7 | A |
| **5** | **$38.5M** | **$42.0M** | **~3.6** | **BBB** |
| 10 | $77.0M | $80.5M | ~2.4 | BB |

Across κ ∈ {3, 5, 10}, DD ranges from 4.7 → 2.4, spanning three rating notches (A → BB). That spread *is the point*. Anyone telling you LFMD is BBB-equivalent on this method is also implicitly telling you they picked κ = 5, and they need to justify why not 3 or 10. They can't, because the calibration doesn't exist.

For comparison: Hybrid PD on LFMD gives a headline **PD ≈ 44%** (driven by the accounting model since leverage is 3.4%). That's the number to lead with. The capitalized-loss sensitivity is a supporting exhibit.

### Implementation (drops in alongside `merton_dd`)

```python
def op_loss_quasi_debt_sensitivity(ticker, kappas=(3, 5, 10), r=0.045, T=1.0,
                                   vol_window=252, ebit_ttm=None,
                                   short_term_debt=None, long_term_debt=None,
                                   market_cap=None, equity_vol=None):
    """Run Merton DD at multiple kappa values; return a sensitivity table.

    Reporting rule: NEVER present a single kappa as the answer. Always show
    the range. If you need a headline credit number for a low-leverage name,
    use merton_hybrid_pd instead.
    """
    tk = yf.Ticker(ticker)

    if ebit_ttm is None:
        fin = tk.financials
        if "EBIT" in fin.index:
            ebit_ttm = float(fin.loc["EBIT"].iloc[0])
        elif "Operating Income" in fin.index:
            ebit_ttm = float(fin.loc["Operating Income"].iloc[0])
        else:
            raise ValueError(f"{ticker}: no EBIT or Operating Income row in financials")

    if market_cap is None:
        market_cap = tk.info.get("marketCap")
    if equity_vol is None:
        px = tk.history(period=f"{vol_window + 30}d")["Close"].dropna()
        logret = np.log(px / px.shift(1)).dropna().tail(vol_window)
        equity_vol = logret.std() * np.sqrt(252)
    if short_term_debt is None or long_term_debt is None:
        bs = tk.balance_sheet
        short_term_debt = float(bs.loc["Current Debt"].iloc[0]) if "Current Debt" in bs.index else 0
        long_term_debt = float(bs.loc["Long Term Debt"].iloc[0]) if "Long Term Debt" in bs.index else 0

    base_F = short_term_debt + 0.5 * long_term_debt

    if ebit_ttm >= 0:
        base = merton_dd(ticker, r=r, T=T, vol_window=vol_window,
                         short_term_debt=short_term_debt, long_term_debt=long_term_debt,
                         market_cap=market_cap, equity_vol=equity_vol)
        return {"ticker": ticker, "ebit_ttm": ebit_ttm, "base_F": base_F,
                "note": "EBIT_TTM >= 0; quasi-debt adjustment is zero. Returning base Merton DD.",
                "table": [{"kappa": k, "F_double_prime": base_F, "DD": base["DD"],
                           "PD": base["PD"]} for k in kappas]}

    rows = []
    quasi_debt = -ebit_ttm
    for k in kappas:
        F_pp = base_F + k * quasi_debt
        res = merton_dd(ticker, r=r, T=T, vol_window=vol_window,
                        short_term_debt=F_pp, long_term_debt=0.0,
                        market_cap=market_cap, equity_vol=equity_vol)
        rows.append({"kappa": k, "quasi_debt": k * quasi_debt,
                     "F_double_prime": F_pp, "DD": res["DD"], "PD": res["PD"]})

    return {"ticker": ticker, "ebit_ttm": ebit_ttm, "base_F": base_F,
            "kappas": list(kappas), "table": rows}
```

Note: `tk.financials` returns annual income statements. For true TTM, sum the last four quarters from `tk.quarterly_financials` (or pass `ebit_ttm` explicitly). The annual fallback is fine for screening; tighten for production.

### Reporting rules

- **Never report a single κ as "the" capitalized-loss DD.** Always show the full table across κ ∈ {3, 5, 10}.
- **Frame as sensitivity, not as a credit estimate.** Headline should be: *"DD ranges from X (κ=3) to Y (κ=10); even the conservative end is [zone]."*
- **For low-leverage names, the headline credit number comes from Hybrid PD (Option 3), not from this method.** Cross-reference explicitly.
- **If EBIT_TTM ≥ 0**: skip the section entirely. The adjustment is zero; running it is busywork.
- **Pair with the base Merton DD** so the reader sees how much of the move is driven by the capitalization assumption versus the underlying model.

### Pros / cons / when to use

**Pros**:
- Forces explicit acknowledgment that an operating-loss machine has going-concern obligations the standard barrier ignores.
- Mechanically simple — no new model, just an inflated F.
- Useful pressure-test: if a name still prints investment-grade DD at κ = 10, that's a real signal of equity cushion robustness.

**Cons**:
- κ is arbitrary and political. There is no calibration against historical defaults that fixes it.
- Easy to game: pick κ = 3 to make a name look safer, κ = 10 to make it look distressed. Without the sensitivity table, the analyst is choosing the answer.
- Conflates two different things: contractual debt obligations (which trigger Merton-style default) and operating burn (which triggers dilution or down-round, not bankruptcy). The κ knob makes both look like a single number when they aren't.

**When to use**: as a "what if losses were treated as debt?" stress test alongside the primary credit read. Most useful when the audience already knows the firm is unprofitable and wants to see how robust the equity cushion is to alternative obligation definitions. Do not use as a primary metric. Do not use to argue a firm is investment-grade or distressed in isolation.

## CreditGrades: first-passage PD with stochastic default barrier

The five methods above all inherit Merton's lognormal-asset assumption, which produces thin left tails — at any given distance-to-default the implied PD systematically understates the empirical default frequency at the BBB-and-below end of the spectrum. CreditGrades (Finger, Finkelstein, Lardy, Pan, Ta, and Tierney, *CreditGrades Technical Document*, RiskMetrics Group, 2002) was published explicitly to fix that. It keeps the structural framing — equity as a claim on lognormal assets above a barrier — and adds two ingredients: a **stochastic default barrier** (lognormal recovery uncertainty introduces fat tails into PD) and **first-passage default** (the firm defaults the first time assets cross the barrier, any t ∈ [0, T], not only at maturity). The result is a closed-form survival probability that calibrates to traded CDS spreads materially better than Merton at moderate leverage.

What this section does **not** fix: the low-leverage degeneracy. CreditGrades still requires positive contractual debt and still prints near-zero PD when leverage is trivial — same lognormal-asset assumption, same mechanical answer. If `total_debt / market_cap < 10%`, defer to Hybrid PD (Option 3); CG will not help. Where CG earns its keep is for **moderate-to-high-leverage names** where Merton is the right framework but you want a fatter-tailed credit signal as a cross-check.

### Trigger condition

Compute CreditGrades alongside Merton as a **second credit signal** for any name where `total_debt / market_cap ≥ 10%` (i.e., the Hybrid PD trigger does NOT fire and Merton is the headline). In the 10–20% gray zone, report Merton DD, Hybrid PD, **and** CreditGrades — let the reader pick which lens to anchor on. For pure low-leverage (lev < 10%), note CG was checked and is mechanically degenerate same as Merton, then defer to Hybrid PD.

### The model

Let:
- **S** = total equity (market cap), or stock price if working per-share
- **σ_S** = annualized equity volatility (252d daily log-return stdev × √252)
- **D̄** = total debt (CreditGrades uses total debt — not the KMV STD + 0.5·LTD barrier)
- **ℓ̄** = global mean recovery rate as a fraction of debt face; RiskMetrics default = **0.50**
- **λ** = recovery uncertainty (global recovery volatility); RiskMetrics default = **0.30**
- **r** = risk-free rate over horizon T
- **T** = horizon (years), default 1.0

The default barrier is stochastic: `D = ℓ̄ · D̄ · exp(λZ − λ²/2)` with `Z ~ N(0, 1)`. The `exp(−λ²/2)` term keeps `E[D] = ℓ̄ · D̄`. Lognormal recovery is what gives CG its fat left tail in PD.

**Closed-form asset-vol approximation** (no iterative solve):
```
σ_V ≈ σ_S · S / (S + ℓ̄ · D̄)
```

**Survival probability to time T** (the CG closed form):
```
d = (S + ℓ̄ · D̄) / (ℓ̄ · D̄) · exp(λ²)
A_T² = σ_V² · T + λ²
A_T  = √A_T²

P(survival to T) = N( −A_T / 2 + ln(d) / A_T )
                 − d · N( −A_T / 2 − ln(d) / A_T )

PD_CG = 1 − P(survival to T)
```

`N` is the standard normal CDF. The two terms reflect first-passage: the second piece (`d · N(...)`) is the reflection of paths that would have crossed the barrier before T.

**Distance-to-default analog**: CG does not produce a Merton-style DD natively, but for cross-comparison with the DD outputs elsewhere in this skill, back one out:
```
DD_CG_equiv = −N⁻¹(PD_CG)
```
Use the analog only for rough zoning. The mechanics under the hood (first-passage barrier crossing, stochastic recovery) are not what produces the Merton DD; do not interpret a CG DD as if it were a Merton DD with the same units.

### Choice of ℓ̄ and λ defaults

RiskMetrics calibrated **ℓ̄ = 0.50** and **λ = 0.30** against global investment-grade obligor data; these are the canonical defaults and what you should ship absent a specific reason to deviate.

- **ℓ̄ adjustments** are sector-dependent and matter. Banks and unsecured-financial obligors recover materially less in default (rough sector means: 0.30); secured-industrial bonds recover more (0.60–0.65). If you have a sector view, override ℓ̄; document the choice.
- **λ adjustments** are rarer. λ = 0.30 is meant to be a global constant in the RiskMetrics calibration. Tune only if you have a specific calibration target (e.g., matching a CDS spread on a known reference name) and disclose.

### Worked example 1: LFMD (5/2026) — honest assessment

LFMD has $6.5M total debt against a $191M market cap; leverage is 3.4%, well below the 10% trigger. Compute anyway to confirm the expected degenerate result:

| Component | Value |
|---|---|
| S | $191M |
| σ_S (252d) | 40% |
| D̄ (total debt) | $6.5M |
| ℓ̄, λ | 0.50, 0.30 |
| σ_V = 0.40 · 191 / (191 + 0.5 · 6.5) | 0.393 |
| d = (191 + 3.25)/3.25 · e^(0.09) | 65.4 |
| A_T = √(0.393² · 1 + 0.30²) | 0.495 |
| Survival probability | ≈ 1.0000000000 |
| **PD_CG** | **≈ 0 (rounds to 0 at double precision)** |

This is exactly what you should expect. CG carries the same lognormal-asset assumption as Merton, and when the barrier `ℓ̄ · D̄` is trivially small relative to S, neither the first-passage feature nor the stochastic-barrier feature can produce a non-zero PD — the asset path has no chance of crossing a barrier sitting at $3.25M when S = $191M with annual vol of ~39%. Report this honestly: "CreditGrades was checked; PD is mechanically zero for the same reason Merton DD is mechanically high — leverage is below the binding-constraint threshold. Headline credit signal stays with Hybrid PD = 44%."

### Worked example 2: hypothetical MidCo

Plausible moderate-leverage industrial: market cap $5B, σ_E = 35%, total debt $2B (lev = 40%, well above the trigger), r = 4.5%, T = 1.0. Assume capital structure splits $400M STD / $1.6B LTD for the Merton comparison (KMV barrier D = $400M + 0.5 · $1.6B = $1.2B).

**CreditGrades** (ℓ̄ = 0.50, λ = 0.30):
- σ_V = 0.35 · 5,000 / (5,000 + 0.5 · 2,000) = 0.35 · 5,000 / 6,000 = **0.2917**
- d = 6,000 / 1,000 · exp(0.09) = 6.0 · 1.0942 = **6.57**
- A_T² = 0.2917² · 1 + 0.09 = 0.0851 + 0.09 = 0.1751; A_T = **0.4184**
- ln(d) = 1.882; ln(d)/A_T = 4.499
- N(−A_T/2 + ln(d)/A_T) = N(4.290) = 0.999991
- d · N(−A_T/2 − ln(d)/A_T) = 6.57 · N(−4.708) = 0.000008
- P(survival) = 0.999983; **PD_CG = 0.0017% (1.7 bps); DD_CG_equiv = 4.14**

**Merton** (KMV barrier $1.2B, iterative solve): V_A = $6.15B, σ_A = 0.285, **DD = 5.75, PD ≈ 0% (3 × 10⁻⁷%)**.

| Metric | Merton | CreditGrades |
|---|---|---|
| Barrier | $1.2B (KMV) | $1.0B (ℓ̄ · D̄) |
| Asset vol | 0.285 (solved) | 0.292 (closed-form) |
| Distance | DD = 5.75 | DD_equiv = 4.14 |
| PD (1y, risk-neutral) | ≈ 3 × 10⁻⁷% | 0.0017% (~1.7 bps) |
| Ratio (CG / Merton) | — | **~4,000×** |

The absolute PDs are both small at σ_E = 35% on an unstressed name; that's the honest read for a healthy mid-cap industrial. The signal is in the **ratio and the DD spread** — CG sees a 1.6-notch tighter distance because first-passage paths that touched and recovered before T are still defaults under CG but not under Merton. The fat barrier also flares the tail. As vol rises this gap widens fast: re-run at σ_E = 50% (stress) and Merton PD ≈ 0.0044%, CG PD ≈ 0.062% — still a ~14× ratio, but now CG is registering a non-trivial bp count where Merton is rounding to zero. This is the regime CG is built for.

### Reference Python implementation

```python
import numpy as np
import yfinance as yf
from scipy.stats import norm

def creditgrades_pd(ticker: str,
                    r: float = 0.045,
                    T: float = 1.0,
                    lbar: float = 0.50,
                    lambda_param: float = 0.30,
                    vol_window: int = 252,
                    total_debt: float = None,
                    market_cap: float = None,
                    equity_vol: float = None):
    """CreditGrades closed-form PD with stochastic default barrier and first-passage default.

    Returns survival probability, PD, and a DD-analog. Uses TOTAL debt (not the
    KMV STD + 0.5*LTD barrier) by construction of the model.

    Sources: Finger, Finkelstein, Lardy, Pan, Ta, Tierney (2002),
    CreditGrades Technical Document, RiskMetrics Group.
    """
    tk = yf.Ticker(ticker)

    if market_cap is None:
        market_cap = tk.info.get("marketCap")
    S = float(market_cap)

    if equity_vol is None:
        px = tk.history(period=f"{vol_window + 30}d")["Close"].dropna()
        logret = np.log(px / px.shift(1)).dropna().tail(vol_window)
        equity_vol = float(logret.std() * np.sqrt(252))
    sigma_S = float(equity_vol)

    if total_debt is None:
        bs = tk.balance_sheet
        std_val = bs.loc["Current Debt"].iloc[0] if "Current Debt" in bs.index else 0
        ltd_val = bs.loc["Long Term Debt"].iloc[0] if "Long Term Debt" in bs.index else 0
        total_debt = float(std_val) + float(ltd_val)
    D_bar = float(total_debt)

    if D_bar <= 0:
        return {"ticker": ticker, "S": S, "sigma_S": sigma_S, "debt": D_bar,
                "lbar": lbar, "lambda_param": lambda_param,
                "sigma_V": sigma_S, "d": float("inf"), "A_T": float("nan"),
                "survival_prob": 1.0, "PD_creditgrades": 0.0,
                "DD_creditgrades_equivalent": float("inf"),
                "note": "Zero debt: CG barrier ell*D = 0; PD mechanically zero, "
                        "same degeneracy as Merton. Use Hybrid PD instead."}

    if S <= 0 or sigma_S <= 0:
        return {"ticker": ticker, "S": S, "sigma_S": sigma_S, "debt": D_bar,
                "note": "S or sigma_S non-positive; CG not computable."}

    sigma_V = sigma_S * S / (S + lbar * D_bar)
    d = (S + lbar * D_bar) / (lbar * D_bar) * np.exp(lambda_param ** 2)
    A_T_sq = sigma_V ** 2 * T + lambda_param ** 2
    A_T = np.sqrt(A_T_sq)
    ln_d = np.log(d)

    term1 = norm.cdf(-A_T / 2 + ln_d / A_T)
    term2 = d * norm.cdf(-A_T / 2 - ln_d / A_T)
    P_survival = term1 - term2
    P_survival = max(0.0, min(1.0, P_survival))
    PD = 1.0 - P_survival

    if PD <= 0:
        DD_equiv = float("inf")
    elif PD >= 1:
        DD_equiv = float("-inf")
    else:
        DD_equiv = -norm.ppf(PD)

    return {
        "ticker": ticker, "S": S, "sigma_S": sigma_S, "debt": D_bar,
        "lbar": lbar, "lambda_param": lambda_param,
        "r": r, "T": T,
        "sigma_V": sigma_V, "d": d, "A_T": A_T,
        "survival_prob": P_survival,
        "PD_creditgrades": PD,
        "DD_creditgrades_equivalent": DD_equiv,
        "label": "risk-neutral PD (uses r, not mu); typically 3-5x physical PD",
    }
```

### Reporting rules

- **Always label CG PD as risk-neutral.** Same caveat as Merton's `N(−d2)`: this is `P(default)` under the risk-neutral measure, not the physical default frequency. Expect 3–5× the actuarial PD at the same DD. Do not call it "the probability of default."
- **When Hybrid PD trigger does NOT fire (lev ≥ 20%)**: report **Merton DD and CreditGrades PD side-by-side** as a fat-tail cross-check. Do not blend or average them — they answer slightly different questions (at-maturity vs first-passage; deterministic vs stochastic barrier). Show both numbers and let the reader weight them.
- **When Hybrid PD trigger fires (lev < 10%)**: state that CG was computed and is mechanically zero same as Merton. Defer to Hybrid PD for the headline. Do not bury this — readers should see the check was done.
- **In the 10–20% gray zone**: report Merton DD, Hybrid PD, and CG PD. Three numbers, three slightly different framings, reader picks.
- **Print the inputs** at the top of any CG block: S, σ_S, total debt, ℓ̄, λ, T. Especially ℓ̄ — sector-adjusted recoveries are a defensible override and the reader needs to know which you used.

### Interpretation: CG PD ≈ 2–4× Merton PD at the same DD

For a typical investment-grade-to-BB name, CreditGrades will print a higher PD than Merton at the same nominal DD by roughly a factor of 2–4×. This is **not** a contradiction:

- **First-passage** counts paths that crossed the barrier and recovered. Merton's at-maturity PD ignores them.
- **Stochastic barrier (lognormal recovery)** fattens the left tail of barrier outcomes — there are more "barrier-was-higher-than-expected" scenarios than a fixed-barrier model registers.

When CG > Merton at the same nominal distance, that is the model working as designed. Do not let a reader panic and interpret the higher CG number as "the new headline credit number" — it is a different question, answered differently. Report both with clear labeling.

### Pitfalls and honest tradeoffs

- **Still degenerate at zero debt.** Lognormal asset on a barrier that approaches zero produces zero PD — same wall the Merton family hits. CG does not rescue low-leverage names; Hybrid PD does.
- **λ = 0.30 is a global average.** Bank-sector obligors recover materially less; secured industrials recover more. The sector adjustment lives in ℓ̄ primarily, but for portfolios with a clear sector tilt, recalibrate against your reference set.
- **Closed-form ≠ better.** The `σ_V ≈ σ_S · S / (S + ℓ̄ · D̄)` approximation is exact only in the limit. For solvent firms with significant leverage it differs from the full iterative Merton σ_A by typically 5–10%. Acceptable for screening and credit-monitor work; if you need the asset vol to four decimals for a derivative pricing model, run the full Merton solve and back-out CG separately.
- **Risk-neutral, not physical.** Same caveat as everywhere in this skill. The CG PD is what you would compare to a CDS spread, not what you would compare to a historical default frequency table.
- **No driver for early default beyond Brownian first-passage.** CG assumes a geometric Brownian motion crossing a stochastic barrier; it does not model strategic default (Leland), liquidity-driven default (Liquidity DD covers that), or covenant breach. Names that default for non-asset-path reasons will not show up here.
- **CDS-calibration value is conditional.** RiskMetrics designed CG to track traded CDS quotes; for names with a liquid CDS, the empirical fit is very good. For LFMD-style names with no CDS, that calibration benefit is unavailable — you are using the model as a relative-ranking tool, not a CDS-implied PD estimator.
- **Total debt vs KMV barrier confusion.** CG uses **total debt** as D̄ (with `ℓ̄ · D̄` as the effective barrier), not the KMV `STD + 0.5·LTD`. Do not pass the KMV barrier as D̄ — you will double-discount the long-term tranche.

### Cross-references

- **Base Merton DD** — same lognormal-asset assumption but with a deterministic barrier and at-maturity default; CG is the fat-tail / first-passage upgrade for moderate-leverage names. Run both; they answer slightly different questions.
- **Hybrid PD (Option 3)** — what to use when leverage is below 10%; CG cannot fix that case for the same mechanical reason Merton cannot.
- **Liquidity DD** — answers "does the cash get to the next milestone"; CG answers "is the asset path likely to cross the debt barrier." Complementary, not substitutable.
- **Burn-adjusted barrier** — operates on the same Merton machinery with an expanded barrier; in principle one could expand `D̄` in CG analogously, but the published RiskMetrics calibration is against contractual debt, so an expanded-D̄ CG run loses the CDS-anchor.
- **First-passage / path-dependent default risk at any horizon**: CG is the right tool in this skill. Merton at-maturity, by definition, is not.

## Campbell-Hilscher-Szilagyi (2008) hazard PD: accounting + market logit

Campbell, Hilscher, Szilagyi (2008), "In Search of Distress Risk," *Journal of Finance* 63(6), 2899–2939. A logit hazard model for 12-month forward bankruptcy that uses **both accounting and market inputs**. Better-behaved than Zmijewski for public-equity names because it picks up the equity-vol signal that Zmijewski's pure-accounting ratios miss; it's the cleanest off-the-shelf substitute for `pd_accounting` in the Hybrid PD blender when Zmijewski looks miscalibrated.

### The formula

Published Table IV model 3 coefficients (fitted on 1981–2003 monthly data, U.S. listed equities):

```
logit_PD_12m = -9.16
             + (-20.26) * NIMTAAVG     12-month weighted-avg NI / (MV equity + book liab)
             + ( 1.42)  * TLMTA        Total liabilities / (MV equity + book liab)
             + (-7.13)  * EXRETAVG     12-month weighted-avg log excess return vs S&P 500
             + ( 1.41)  * SIGMA        3-month equity vol, annualized
             + (-0.045) * RSIZE        ln(MV equity / total market cap)
             + (-2.13)  * CASHMTA      Cash / (MV equity + book liab)
             + ( 0.075) * MB           Market-to-book
             + ( 0.058) * PRICE        ln(min(price, $15))

PD_12m = 1 / (1 + exp(-logit_PD_12m))
PD_T   = 1 - (1 - PD_12m)^T              constant-hazard scaling
```

### Approximations vs the published spec (implementation notes)

The published model uses fields that aren't cleanly available from yfinance. The skill's `chs_pd` function makes the following compromises — document them when reporting:

| CHS variable | Skill approximation | Honest cost |
|---|---|---|
| NIMTAAVG (12m weighted avg) | Single-quarter `ni_ttm / (mcap + total_liab)` | Loses geometric weighting; noisier on lumpy-earnings names |
| EXRETAVG (12m weighted avg log excess ret) | **Defaults to 0** unless caller supplies | Suppresses the equity-momentum signal; caller can pass it |
| SIGMA (3m ann eq vol) | `sigma_E_90d` from `pull_inputs` | Good match |
| RSIZE (ln mcap / total market cap) | Static `$50T` U.S. total mcap proxy | Off by 10–15% across the cycle; bias is small (coefficient is −0.045) |
| PRICE | `ln(min(last_price, 15))` per CHS cap | Exact |
| TLMTA, CASHMTA, MB | Direct from balance sheet | Exact (subject to yfinance field correctness) |

### When to use CHS vs Zmijewski for `pd_accounting`

| Situation | Pick |
|---|---|
| Public-equity name, want market signal in the accounting input | **CHS** |
| Distressed name where the accounting ratios already scream | Either; Zmijewski's pure-accounting fit may calibrate tighter on default-prone ratios |
| Private name (no equity vol) | **Zmijewski** — CHS needs SIGMA |
| Recent IPO with <90 days price history | **Zmijewski** — CHS SIGMA is noise on short windows |
| Bank / insurer | Both struggle; Zmijewski's leverage ratio is distorted by deposit liabilities, and CHS's MTA terms have the same problem (total_liab includes deposits). Lean on Merton + Liquidity DD; treat CHS/Zmij as ordinal |

### Worked example: LFMD (5/2026)

| Component | Value |
|---|---|
| ni_ttm (incl. discontinued-ops gain) | +$5.2M |
| total_liab | $55.1M |
| mcap | $208M |
| cash | $34.5M |
| total_assets | $70.1M |
| book equity = TA − TL | $15.0M |
| last_price | $4.30 |
| sigma_E (90d ann.) | 90.5% |
| NIMTAAVG = 5.2 / (208 + 55.1) | +0.0198 |
| TLMTA = 55.1 / 263.1 | 0.2094 |
| SIGMA | 0.905 |
| RSIZE = ln(208e6 / 50e12) | −12.39 |
| CASHMTA = 34.5 / 263.1 | 0.131 |
| MB = 208 / 15 | 13.8 |
| PRICE = ln(min(4.30, 15)) | 1.459 |
| logit (EXRETAVG = 0) | **−6.59** |
| **PD_12m** | **0.14%** |

Read against the Hybrid PD = 28% on the same LFMD snapshot: CHS reads much benign because (a) reported NI is positive (RexMD divestiture flow), (b) MB is high (the equity premium dominates the −20.26 NIMTAAVG coefficient pulls), and (c) RSIZE is very negative (small-cap penalty is muted by the small coefficient). The accounting model the hybrid blender was reaching for in the LFMD case is Zmijewski-on-continuing-ops, not CHS-on-reported. Either is defensible — pick based on whether you trust reported NI or believe the continuing-ops carve-out matters more for that name.

### Pitfalls

- **Coefficients were fit on 1981–2003 data**, before the SBC-distorted GAAP era and before passive flows distorted equity-vol regimes. Use as an ordinal screener, not as a calibrated PD level on 2026 names without recalibration to a contemporary default-frequency table.
- **NIMTAAVG single-quarter approximation** is noisy. Where you have 12 quarters of NI and an MV-equity time series, compute the published geometrically-weighted average and pass it in; the function accepts overrides cleanly.
- **EXRETAVG default of 0 suppresses the momentum signal.** Names that have crashed 50% over the last 12 months will read materially safer than they should because the −7.13 coefficient on log excess return is doing nothing. If the user cares about the momentum-loser signal, compute EXRETAVG explicitly (12-month log return minus 12-month log S&P 500 return, weighted by recency à la CHS) and pass it in.
- **PRICE cap at $15.** Post-reverse-split names look like they have low PD because the cap binds at $15 and the +0.058 coefficient on PRICE is small. CHS's cap is a relic of penny-stock dynamics in their training sample; for clean large-cap names it's harmless.
- **MB on negative-book-equity names is degenerate.** The function caps `book_equity` at $1 to avoid division-by-zero, but MB then prints astronomical (LFMD: MB = 13.8 with $15M book equity; would print ~∞ if book equity were negative). Note in reporting that MB is noisy and the +0.075 coefficient is small, so the effect on the logit is bounded.

### Cross-reference

- **Hybrid PD blender** accepts CHS PD as `pd_accounting`. Either Zmijewski, Ohlson, or CHS — caller picks. Document which.
- **Burn-adjusted barrier** and CHS answer different questions: the barrier fix counts contractual obligations; CHS captures the joint accounting + market signal of distress. Run both for low-leverage cash-burning names; they should agree on direction but may disagree on magnitude.

## Bharath-Shumway (2008) naive DD: closed-form Merton approximation

Bharath & Shumway (2008), "Forecasting Default with the Merton Distance to Default Model," *Review of Financial Studies* 21(3), 1339–1369. A closed-form approximation to Merton DD that **skips the iterative two-equation solve**. The paper's headline finding is the embarrassing one: naive DD is **empirically nearly as predictive as iterative DD**, sometimes better — probably because the iterative solver overfits to short-window vol noise. This skill ships naive_dd as a sanity check on the iterative output, not as a primary metric.

### The math

```
naive_V        = E + D                              market value of assets approximated as equity + face debt
naive_sigma_D  = 0.05 + 0.25 * sigma_E              5% baseline debt vol + 25% of equity vol
naive_sigma_V  = (E / (E+D)) * sigma_E + (D / (E+D)) * naive_sigma_D
naive_mu       = min(ret_1y, r)                     raw 1y equity return, capped at r per B&S
naive_DD       = (ln((E+D)/D) + (naive_mu - 0.5*naive_sigma_V**2) * T) / (naive_sigma_V * sqrt(T))
naive_PD       = N(-naive_DD)
```

No PV adjustment to D (Merton would discount by `e^(-rT)`). No iterative solve for V_A. The two simplifications cancel partially: naive_V is slightly higher than the true V_A, naive_sigma_V is slightly lower than the true σ_A, and the resulting DD is close enough that for ranking-and-screening purposes it's a wash.

### When to use

| Situation | Use naive_dd? |
|---|---|
| Cross-check Merton's iterative output | **Yes** — if naive and iterative diverge by >1 standard deviation, suspect convergence issues or vol-window noise in the iterative run |
| Screening at scale (1000+ names) | **Yes** — closed-form is ~1000× faster than fsolve |
| Distressed name where iterative solver fails to converge | **Yes** — naive always returns a number |
| Production credit-monitor for a portfolio of liquid public names | **Either**; report both, lead with whichever has the cleaner cross-section vs realized defaults in your sample |
| Single-name deep dive on a healthy mid-cap | Run both, expect them close; pick iterative as primary, naive as sanity check |
| Name with no debt | Both degenerate (DD → ∞); the no-debt note in `merton_dd` and `naive_dd` is the right output |

### Honest tradeoffs (the B&S finding)

The provocation in Bharath-Shumway is that the iterative Merton DD does **not** outperform naive DD on out-of-sample default prediction. Both are dominated by simpler reduced-form hazard models (which is why this skill ships CHS as Method 7). The structural-vs-reduced-form debate is somewhat settled in favor of reduced-form for default prediction proper; structural models retain value for **scenario / counterfactual** work (what happens to DD if vol jumps 20 points?) where the explicit asset-vol parameter is the point.

So: don't oversell naive DD. It's not magic. It's a closed-form sibling of Merton that runs faster and converges always — useful as a sanity check and as a screening tool, not as your headline credit number for a 10-name deep-dive portfolio.

### Worked example: HNI (5/2026)

| Component | Value |
|---|---|
| E (market cap) | $2.11B |
| sigma_E (252d) | 33.9% |
| Total debt D | $1.45B |
| Trailing 1y total return | −36.8% |
| naive_V = E + D | $3.56B |
| naive_sigma_D = 0.05 + 0.25 · 0.339 | 13.5% |
| weight on E = E/(E+D) | 0.593 |
| weight on D = D/(E+D) | 0.407 |
| naive_sigma_V | 0.593 · 0.339 + 0.407 · 0.135 = 25.6% |
| naive_mu = min(−0.368, 0.045) | −36.8% |
| naive_DD = (ln(3.56/1.45) + (−0.368 − 0.5·0.256²)·1) / (0.256·1) | **1.95** |
| **naive_PD** | **2.6%** |

Iterative Merton on the same inputs printed DD = 5.34, PD ≈ 5e−8. The naive PD of 2.6% sits between the implausibly small iterative PD and the Zmijewski PD of 31.8%; it's actually closer to what a BB- furniture-maker should look like in a year of −37% equity returns. This is the regime where naive_dd is doing real work: the iterative solver fits a low-vol asset path to a high-vol equity, then computes DD assuming the asset will revert to drift = r; naive_dd uses the realized equity return as a candid expected drift and reports a credit number that looks like what an analyst actually believes.

This is **not** an indictment of iterative Merton — it's a feature of the risk-neutral framing. Iterative Merton with `mu = r` is computing risk-neutral DD; naive with `mu = ret_1y` is computing something closer to physical DD using a noisy single-point drift estimate. Report both, label both correctly, and let the user pick.

### Pitfalls

- **`naive_mu = min(ret_1y, r)` cap** matters when equities have a hot year. Without the cap, a +60% trailing return makes naive_mu > r and naive_DD pumps up artificially. B&S cap at r as a conservative convention.
- **Single-point drift estimate is noisy.** ret_1y is one observation. For a steadier read, use the longer-horizon return (3y CAGR) and document the choice.
- **Negative ret_1y is informative** but also noisy. A name that dropped 50% in a one-day disclosure event will print a punishing naive_DD that mostly reflects the day, not the steady state. Cross-check against the iterative output and the Zmijewski/CHS accounting reads.
- **No PV adjustment on D.** For very long horizons (T = 3y, 5y) the missing `e^(-rT)` discount on D becomes material; either restore it or stick to T = 1y where the omission is rounding error.
- **Sigma_D = 0.05 + 0.25*sigma_E is empirically calibrated**, not theoretical. B&S calibrated it on Moody's-rated bond data 1980-2003. For very-low-vol equities (utilities, sigma_E ≈ 15%) the formula gives sigma_D = 8.75%, which is reasonable. For very-high-vol equities (biotech, sigma_E ≈ 120%) it gives sigma_D = 35%, which is unrealistic — corporate debt rarely has 35% vol. Cap sigma_D at ~25% if you want defensible numbers on very-vol-y names.

### Cross-reference

- **Base Merton DD** — naive_dd is the closed-form analog. When they disagree materially, suspect (a) vol-window noise, (b) iterative-solver convergence to a local minimum, or (c) regime-shift effects (ret_1y diverging from r).
- **CHS hazard PD** — the empirical-best PD predictor in the same family. If naive_dd and CHS disagree, trust CHS for the PD number and naive_dd for the structural DD.

## CDS-implied PD: market-implied default from the credit triangle

The simplest credit-derivative arithmetic in this skill. Given a traded CDS spread, back out the risk-neutral PD via the constant-hazard exponential approximation. No data fetch — the caller must supply the spread.

### The formula

```
hazard_rate = (spread_bps / 10000) / (1 - recovery)
PD_T        = 1 - exp(-hazard_rate * T)
```

The "credit triangle" is the standard pricing identity for a CDS: at fair value, the running premium leg (spread) equals the protection leg (loss-given-default times default probability), which under a constant hazard assumption reduces to the formula above. The approximation holds well for spreads < ~500 bps; for wider spreads the constant-hazard assumption breaks and you need a term-structure of hazard rates.

### When to use

| Situation | CDS-implied PD value |
|---|---|
| Liquid CDS on a large-cap name, IG or crossover | **High** — best market-implied PD signal available |
| Comparing a structural-model PD to market pricing | **High** — answer to "does my Merton/CG output line up with the bond market" |
| Illiquid CDS (most mid-caps) | **Low** — quotes are stale, basis to bonds is wide, the formula prints a number but it's not informative |
| Small-cap, micro-cap, private | **None** — no CDS, no signal |
| Crisis regime (2008-09, 2020) | **Caution** — CDS spreads blow out for technical (counterparty, dealer-balance-sheet) reasons; the implied PDs include a non-trivial liquidity premium |

### Important caveat: this is risk-neutral PD

CDS-implied PD is priced under the **Q-measure** with all the credit risk premia baked in. Empirically it's **2–5× larger than actuarial / physical PD** for investment-grade names, somewhat less of a gap (1.5–3×) for high-yield. The skill's top section on risk-neutral vs physical PD applies here in full: do not compare a CDS-implied 2% PD on an A-rated name to a 1y default frequency from the rating agency historical default table (~0.05%) and conclude the market is mispricing. The 40× ratio is the market's required compensation for credit risk; it has been roughly stable in cross-section for 40 years.

### Pitfalls

- **Illiquid quotes.** A CDS quoted at 80 bps that hasn't traded in a week is not a market price; it's a dealer-screen number. Check Bloomberg traded-CDS volume or skip if you can't see real trades.
- **Recovery assumption.** Default of 40% (Moody's senior unsecured average) is fine for IG industrials. For banks, drop to 30%. For senior secured industrial bonds, lift to 60%. The PD scales roughly linearly in (1 − recovery), so a 10pp recovery change shifts PD by ~17%.
- **Constant-hazard assumption.** For T = 1y on names with reasonable credit, this is fine. For longer T (5y, 10y) on distressed names, hazard is term-structured (typically downward-sloping for already-distressed names — if they don't default in year 1 they probably won't in year 5); the constant-hazard formula then overstates long-dated PD.
- **CDS-bond basis.** The implied PD from CDS will not match the implied PD from the par-equivalent bond spread; the basis can be 50+ bps in either direction for technical reasons (cheapest-to-deliver, repo specials, regulatory positioning). For credit research, lean on the bond spread; for arbitrage-relative work, the CDS spread is the cleaner input.

### Usage

`cds_implied_pd` is a pure formula — no data source, no auto-fetch, no integration with `run_ticker`. Call directly when you have a spread to convert:

```python
from run_all_methods import cds_implied_pd
cds_implied_pd(spread_bps=120, recovery=0.40, T=1.0)
# -> {"PD": 0.0199..., "hazard_rate": 0.0200..., "spread_bps": 120, "recovery": 0.40, "T": 1.0}
```

For a portfolio workflow, source spreads from your CDS data provider (Bloomberg CDSW, Markit, IHS) and call `cds_implied_pd` per name. Do not pull spreads from yfinance — they aren't there.

### Cross-reference

- **CreditGrades** — designed to track CDS quotes. The deepest cross-check is CG PD vs CDS-implied PD: a CG PD substantially below the CDS-implied PD says the market is pricing more credit risk than the structural model sees (often the right answer; CDS prices in liquidity and tail premia structural models ignore). A CG PD substantially above CDS-implied says the structural model is firing on something the bond market isn't repricing yet — worth investigating.
- **Base Merton (risk-neutral)** — direct apples-to-apples with CDS-implied if you set μ = r. The two should agree to first order on healthy IG names; spread between them at the same name is informative.

## Implementation status

Built in this skill (as of 2026-05-19):

| # | Method | Function | Auto-runs in `run_ticker`? |
|---|---|---|---|
| 1 | Base Merton DD | `merton_dd` | Yes |
| 2 | Hybrid PD (capital-structure weighted) | `hybrid_pd` (uses `zmijewski_pd` by default) | Yes |
| 3 | Liquidity DD | `liquidity_dd` | Yes |
| 4 | Burn-adjusted barrier | `burn_adjusted_barrier` | Yes |
| 5 | Capitalized op-losses sensitivity | `op_loss_sensitivity` | Yes |
| 6 | CreditGrades | `creditgrades_pd` | Yes |
| 7 | Campbell-Hilscher-Szilagyi hazard PD | `chs_pd` | Yes |
| 8 | Bharath-Shumway naive DD | `naive_dd` | Yes |
| 9 | CDS-implied PD | `cds_implied_pd` | No — caller-supplied spread only |

## Common pitfalls to flag

- **Substituting r for μ silently** — that's risk-neutral PD, not real-world PD. Label it.
- **Monthly returns for σ_E** — understates volatility (sample stdev is noisy with ~12 obs/year). Use daily log returns × √252.
- **Too-short window for IPOs** — first 90 days post-IPO are dominated by lockup/lockup-expiry mechanics; vol is not stable. Note the caveat or wait for ≥6 months of history.
- **Total liabilities instead of debt-like liabilities** for D — pulls in AP, deferred revenue, deferred tax. Overstates D, understates DD. Stick to STD + 0.5·LTD or document the substitution.
- **No-debt or near-zero-debt firms** — DD → ∞ is the correct answer for zero debt; report it as such rather than a giant numeric DD that looks like a real number. **For low-but-nonzero debt** (`total_debt / market_cap < 10%`), use the hybrid PD formula above — Merton will print a nice-looking DD that is mechanically correct but credit-irrelevant.
- **Vol regime shifts** — if σ_E is computed through an earnings event, COVID-style crisis, or M&A announcement, the trailing window mixes regimes. Compute on multiple windows (30d, 90d, 252d) and present whichever the user wants — disclose the choice.
- **Banks and insurers** — Merton applies (unlike Altman), but interpret cautiously: deposit insurance, lender-of-last-resort, and regulatory capital floors mean a high DD-implied PD on a G-SIB doesn't translate to actual default odds. Useful for relative ranking across financials, less useful as an absolute PD.
- **Stale market cap or thin trading** — equity vol is noise on illiquid names. Don't run Merton on a $50M-cap stock that trades 10K shares/day.
- **Negative book equity but positive market cap** — that's exactly where Merton beats Altman. Run it; don't be surprised if DD is still positive (the market sees option value Altman misses).
- **SBC-driven GAAP losses** — Merton ignores GAAP entirely; that's a feature for SaaS/biotech where reported losses don't reflect economic distress. Mention this when contrasting with a low Altman score.
- **Convergence failures** — fsolve can wander for distressed names where E is small relative to D. Fall back to fixed-point iteration with damping, or tighten initial guesses (V_A ≈ E + D·e^(−rT), σ_A ≈ σ_E · E / V_A).

## When the user gives a ticker but no inputs

Pull market cap and 252-day daily-return vol from yfinance. Pull STD and LTD from the most recent quarterly balance sheet (yfinance `balance_sheet` or `quarterly_balance_sheet`). Use the 1-year Treasury yield for r (FRED `DGS1` or a current quote). Confirm the inputs back to the user before running, especially the debt numbers — yfinance debt fields are notoriously inconsistent across tickers.

## Don't apply to

- Private companies — no observable equity price, can't solve the system.
- Companies in active reorganization or bankruptcy — equity is a residual claim on bankruptcy proceeds, not a going-concern call option; the model assumption breaks.
- Illiquid OTC names where σ_E reflects bid-ask noise rather than information.
- Very small caps (<~$50M) with thin trading — vol is unreliable.
- Pre-IPO or just-IPO'd (<3 months trading history) — vol can't be measured stably.
- Holding companies whose equity reflects a sum-of-parts that doesn't share a single asset-volatility process — note the limitation.
