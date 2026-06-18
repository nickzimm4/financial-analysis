---
name: portfolio-credit-risk
description: Size the reserve a payment processor needs to hold against its entire book of merchants — not against any one merchant. Use this skill whenever the question is "what reserve do I need to cover the 99th-percentile loss across all merchants in a downturn," "what's our portfolio VaR / CVaR," "are we under-reserved at the book level," "how much does correlation cost us," or any framing where the loss-of-interest is the joint loss across the merchant book rather than a single-merchant expected loss. This skill extends the single-merchant expected-loss output of `../processor_credit_risk/SKILL.md` (PD × exposure × LGD as a point estimate) to a portfolio-level loss distribution via Beta-distributed LGD, multi-factor Gaussian copula correlation, and Monte Carlo VaR / CVaR. Use the single-merchant adapter when the question is about one merchant; use this skill when the question is about the book.
---

# Portfolio Credit Risk

Sizes the reserve a payment processor needs across its full merchant book. The single-merchant skill in `../processor_credit_risk/SKILL.md` produces a point estimate of expected loss; this skill builds the loss *distribution* across all merchants, computes VaR and CVaR at chosen confidence levels, surfaces the largest tail contributors, and quantifies the cost of correlation.

Single-merchant inputs (PD over the relevant horizon, EAD, LGD mean/std, factor loadings) are caller-supplied. This module does *not* call back into the structural credit math — it consumes already-computed PDs and treats the portfolio aggregation as a separable problem.

## When to use this skill

| Question | Use |
|---|---|
| "What reserve do we need at the book level for a 99% loss scenario?" | **This skill** |
| "Are we under-reserved if a downturn hits multiple merchants together?" | **This skill** |
| "Which merchants drive most of our tail risk?" | **This skill** |
| "How much does correlation cost us in reserve?" | **This skill** |
| "What's the chargeback expected loss on Merchant X?" | **processor_credit_risk** |
| "Should we onboard this merchant?" | **processor_credit_risk** |
| "What's the 1y PD on PUBCO?" | **merton_distance_to_default** |

Concretely, switch to this skill any time the loss-of-interest is the joint loss across a portfolio rather than a single-name loss. The single-merchant skill is the natural feeder: it produces the per-merchant PD-over-horizon, exposure, and recovery assumption that this skill consumes.

A useful mental model: the single-merchant skill answers "what's our expected loss"; this skill answers "what's our 99th-percentile loss, and is the reserve we hold enough to cover it." Those are different questions and they need different math — point estimate vs. distribution, single name vs. joint, expected vs. unexpected loss.

## The risk decomposition

The full reserve problem decomposes into three layers, each of which adds something the prior cannot answer:

1. **Single-merchant expected loss** (handled by `processor_credit_risk`). Outputs `PD × exposure × (1 − recovery)` as a point estimate. Necessary for onboarding and merchant-level reserve sizing; insufficient for book-level reserves because (a) LGD is a distribution not a point, (b) merchants don't fail independently, and (c) reserves should cover tail losses, not central losses.

2. **LGD as a distribution** (handled here, Section "LGD as a distribution"). Replaces the point estimate with a Beta(α, β) calibrated to mean and std. Captures severity uncertainty — the actual loss on a defaulted merchant can deviate substantially from `lgd_mean`, especially when recovery sources (rolling reserve, clawback, personal guarantee) are themselves uncertain.

3. **Correlation across merchants** (handled here, Section "Correlation"). Defaults cluster — a downturn hits multiple merchants together. A Gaussian copula on the latent default driver lets independent merchant PDs produce realistic joint default frequencies. Without this layer, portfolio VaR is materially under-stated.

4. **Confidence-interval reserve sizing** (handled here, Sections "VaR vs. CVaR" and "Reserve sizing logic"). Reserve targets a quantile of the loss distribution, not its mean. Expected loss should already be priced into merchant fees; the reserve is for *unexpected* loss — the gap between expected and the chosen tail quantile.

Each layer adds something. Skipping layers in the name of simplicity is fine for a quick screen but not for an actual reserve-sizing decision: a sum of single-merchant expected losses, without LGD severity or correlation, will undershoot the 99th-percentile loss of a real book by 5–10×.

## LGD as a distribution

Loss given default is not a constant. For a payment processor's chargeback exposure, LGD is the fraction of the outstanding-orders balance that the processor actually eats after working through:

- **Rolling reserve** — the cash held back from merchant deposits over a rolling window; first-in-line recovery
- **Clawback rights** — the processor's contractual right to claw back already-paid deposits, typically for 180 days
- **Personal guarantees** — if the merchant's owner signed a PG, the processor has a claim on personal assets (in practice, slow and partial)
- **Secured collateral** — if the processor has a secured interest in equipment, AR, or inventory, that's recoverable; this is rare for SMB merchants
- **Bankruptcy recoveries** — general unsecured claims in retail bankruptcies recover single-digit cents on the dollar

The mean LGD across these reflects how much of the outstanding balance the processor expects to lose on a defaulted merchant. A typical `lgd_mean = 0.85` is industry-reasonable for unsecured SMB merchant exposure with no PG; `lgd_mean = 0.50` would reflect a heavily-reserved merchant with PG; `lgd_mean = 0.95` reflects a thinly-reserved merchant where bankruptcy is the only recovery path.

The standard deviation `lgd_std` captures how much variation around the mean we actually see. For SMB processing, an `lgd_std = 0.20` reflects that the same merchant could realize anywhere from a 50% to a 99% loss depending on bankruptcy timing, reserve balance at failure date, and customer-refund behavior pre-failure.

We model LGD as Beta-distributed on [0, 1] because the Beta naturally lives on that support, can be skewed, and is parameterized cleanly from (mean, std):

```
max_var = mean * (1 - mean)
if std^2 < max_var:
    common  = max_var / std^2 - 1
    alpha   = mean * common
    beta    = (1 - mean) * common
    LGD ~ Beta(alpha, beta)
else:
    LGD = mean  # degenerate; std is infeasible for a Beta on [0,1]
```

The "infeasible" branch matters: a Beta on [0, 1] has a hard ceiling on its variance of `mean * (1 - mean)`. If a caller asks for `lgd_mean=0.85, lgd_std=0.40`, that's infeasible (max std = sqrt(0.85*0.15) ≈ 0.36) and we fall back to the point estimate. The module silently degenerates rather than erroring — easier to consume than a thrown exception — but the loss-distribution will be narrower in those cases. If you see suspiciously low loss_std relative to expected_loss in the output, check whether your LGD std values are infeasible.

## Correlation: multi-factor Gaussian copula

Single-merchant PDs are honest about marginal default frequency: this merchant has, say, a 4% chance of failing over the next year. They are silent about *joint* behavior: do these two merchants tend to fail together. For reserves, joint behavior matters more than marginal behavior — a portfolio of independent 4% defaulters has a very thin tail; a portfolio of perfectly-correlated 4% defaulters has a heavy tail.

Defaults cluster for real reasons: macro downturns crush demand simultaneously across consumer-facing merchants; payment-network policy changes (Visa VAMP threshold tightening) hit all merchants in a single MCC at once; supply-chain shocks crater fulfillment across a category. The Gaussian copula formalizes "defaults are correlated through shared exposure to systemic factors."

Formulation. For each merchant i, define a latent default driver:

```
Z_i = sum_f (a_{i,f} * M_f)  +  sqrt(1 - sum_f a_{i,f}^2) * eps_i
```

where:

- `M_f ~ N(0, 1)` for each factor f, shared across all merchants
- `eps_i ~ N(0, 1)` independent per merchant
- `a_{i,f}` is merchant i's loading on factor f, with `0 <= a_{i,f} <= 1` and `sum_f a_{i,f}^2 < 1`

By construction `Z_i ~ N(0, 1)` (sum of squared coefficients equals 1) and `Corr(Z_i, Z_j) = sum_f a_{i,f} * a_{j,f}` (the dot product of their factor-loading vectors).

Default triggers when `Z_i < Phi^{-1}(p_i)`. The unconditional default rate matches the input marginal PD `p_i` exactly (because `P(Z_i < Phi^{-1}(p_i)) = p_i` by construction); the joint default rate is driven by the copula structure.

This generalizes the **single-factor Vasicek (1991)** model — that's the special case where there's one factor and `a_{i,1} = sqrt(rho)` for all merchants. Vasicek's model is the closed-form anchor we use as an analytical check (Section "Analytical single-factor Vasicek").

### Sensible factor defaults

The module ships a default loading of `{"market": 0.30}` per merchant. This is calibration-poor but reflects the rough "asset correlation" prior of 20–25% commonly used in Basel IRB for general retail and 15–20% for SME. 0.30 is slightly conservative (0.09 effective rho) and intentionally so: under-estimating correlation is the harder mistake to recover from in reserve sizing.

Richer factor structures are supported. A processor with sector-tagged merchants might pass:

```python
loadings = {
    "market":          0.20,   # all merchants share macro factor
    "ecommerce_sector": 0.15,  # e-com-specific channel risk
    "travel_sector":    0.00,  # this merchant isn't travel
}
```

The dot product of two e-com merchants' loadings is `0.20*0.20 + 0.15*0.15 = 0.0625`; the dot product of an e-com and a travel merchant is `0.20*0.20 + 0 = 0.04`. Sector concentration shows up in the joint loss distribution exactly through this term.

### Where do loadings come from

Three sources, in order of preference:

1. **Empirical default correlation for the sector** — if you have multi-year default time series, fit an asset correlation directly. For payment-processor portfolios this is rarely possible; the industry doesn't have enough defaults per sector per year.
2. **Equity-return correlation as a proxy** — equity returns are a noisy proxy for asset returns; their correlation is a noisy proxy for default correlation. Acceptable for public-merchant portfolios; inapplicable to SMB-heavy books.
3. **Sector/asset-class priors** — Basel IRB asset-correlation tables (between 0.12 for SME and 0.24 for corporate) are the industry default when calibration is infeasible. This is what we recommend for an SMB processor portfolio.

Document the source of the loading you use. A reserve number defended with "we used market loading 0.30" is harder to push back on than one defended with "we used Basel IRB SME prior because we have insufficient default data to calibrate."

## The Monte Carlo procedure

Given N merchants with PDs `p_i`, exposures `E_i`, LGD parameters `(mean_i, std_i)`, and factor loadings `a_{i,f}`:

```
1. Compute factor list F (union of all factor names referenced by any merchant).
2. Build loading matrix A of shape (N, |F|) and idiosyncratic-weight vector
   idio_w of shape (N,), with idio_w[i] = sqrt(1 - sum_f a_{i,f}^2).
3. For each simulation s = 1..S:
   a. Draw factor vector M_s ~ N(0, I_|F|).
   b. Draw idiosyncratic vector eps_s ~ N(0, I_N).
   c. Compute Z_s = A @ M_s + idio_w * eps_s   (vector of length N).
   d. Default mask: D_s[i] = (Z_s[i] < Phi^{-1}(p_i)).
   e. For each defaulted merchant, sample LGD_i ~ Beta(alpha_i, beta_i).
   f. L_s = sum_{i: D_s[i]} E_i * LGD_i.
4. Aggregate {L_s} into:
   - Mean (= expected loss)
   - Std dev
   - Quantiles at chosen confidence levels (= VaR)
   - Tail means beyond each quantile (= CVaR)
```

In practice the module vectorizes step 3 across all simulations at once — instead of looping over s, it generates `(S, |F|)` factor draws and `(S, N)` idio draws in two array allocations, builds the `(S, N)` Z matrix in one matmul, and produces the `(S, N)` default mask in one comparison. The only per-merchant loop is step 3e (LGD sampling), which is sparse: most merchants don't default in most sims, so we only sample LGDs at the indices where the default mask fired.

50,000 simulations is the default — enough for stable 99% VaR estimates on portfolios of 10–500 merchants. 99.9% VaR is noisy at 50k (only ~50 sims in the tail); for that quantile, bump to 200k+. The module emits a `note` when n_simulations is below 100k and 0.999 is in the requested confidence levels.

## Analytical single-factor Vasicek

The closed-form Vasicek (1991) formula assumes a single common factor and a fine-grained (asymptotically infinite) portfolio. For position i with rho = sum_f a_{i,f}^2:

```
p_c_i(q) = Phi( (Phi^{-1}(p_i) - sqrt(rho) * Phi^{-1}(1 - q)) / sqrt(1 - rho) )
VaR_q   ~= sum_i E_i * lgd_mean_i * p_c_i(q)
```

`p_c_i(q)` is the conditional PD given that the systemic factor is at its (1−q) tail — i.e., a "bad systemic state" of severity q. The closed-form portfolio VaR is then just the expected loss conditional on that bad state, summed across positions.

This is **exact** in the Vasicek asymptotic single-factor model with infinite fine-grained positions and uniform correlation, and it is the basis of the Basel IRB capital formula. It is an **approximation** for finite portfolios because it ignores idiosyncratic variation around the systemic conditional — Vasicek's "law of large numbers" assumption.

Empirically, on the example portfolio (10 merchants, rho ≈ 0.09):

- 10 merchants: MC VaR_99 ≈ 2x analytical VaR_99 (idiosyncratic dominates; 10 names is far from "infinite fine-grained")
- 200 merchants: MC VaR_99 ≈ 1.08x analytical VaR_99 (granularity assumption nearly satisfied)

Use the analytical formula as:
- A unit-test for the Monte Carlo implementation (in a fine-grained book they should agree)
- A back-of-envelope reserve estimate before running the full sim
- A sensitivity tool (how does VaR move with rho)

Do *not* use it as the production reserve number for any real-world payment-processor book — those are concentrated, finite, and have meaningful idiosyncratic risk. Monte Carlo is the headline.

## VaR vs. CVaR

Both are quantile measures of the loss distribution:

- **VaR_q(L)** = the q-th quantile of the loss distribution. "Loss does not exceed VaR_q with probability q." E.g., VaR_99 = $3M means 99 sims out of 100 have loss ≤ $3M.
- **CVaR_q(L)** = E[L | L ≥ VaR_q]. Expected loss *given* we're in the tail beyond VaR. Also called Expected Tail Loss (ETL) or Expected Shortfall (ES).

CVaR ≥ VaR always (it's a tail mean, not a tail threshold). The gap CVaR − VaR tells you how severe the tail beyond VaR is: a thin gap means losses beyond VaR are clustered near VaR; a wide gap means once you're in the tail, things get much worse fast.

Why both. **VaR** is the industry-standard reporting metric (Basel II, board-level risk dashboards) and is what most stakeholders recognize. **CVaR** is the principled choice for reserve sizing: it's a **coherent** risk measure (Artzner et al. 1999) in the sense that it satisfies subadditivity (CVaR of a portfolio ≤ sum of CVaR of parts), while VaR famously violates subadditivity in fat-tailed distributions and can paradoxically reward diversification removal. Basel III's FRTB (2016) shifted market-risk capital to a CVaR-equivalent (Expected Shortfall at 97.5%) precisely because of VaR's coherence problems.

For a payment processor's credit reserves, our recommendation:

- **Report VaR_95, VaR_99, VaR_999** for stakeholder communication and Basel-style benchmarking
- **Size reserves against CVaR_99** for the actual reserve target — captures tail severity, not just threshold crossing
- **Cross-check with VaR_99** for sanity (CVaR_99 should be 1.1–1.5x VaR_99 in a typical book; if it's 2x+, the tail is unusually severe and worth investigating)

The module reports both for every confidence level. The reserve-shortfall calculation in the output uses VaR_99 as the headline (matches industry convention), but the right-hand argument is that CVaR_99 is the more honest target.

## Reserve sizing logic

```
reserve_shortfall_99 = max(0, VaR_99 - reserve_pool)
```

Where `reserve_pool` is the dollar reserve currently held against the book (held back from merchant deposits, escrowed, or sitting in a dedicated reserve account).

A positive shortfall means the portfolio is under-reserved at the 99% confidence level: in 1 sim out of 100, the portfolio loss exceeds what the reserve can cover. Whether that's tolerable depends on the processor's risk appetite — some processors target VaR_95, some VaR_99, some VaR_999, depending on how much business they're willing to lose in tail scenarios.

A note on what reserves cover. Expected loss should already be priced into merchant fees (the spread between what the processor charges per transaction and what it costs to operate the processing infrastructure includes a credit-loss component). The reserve covers **unexpected loss** — the gap between expected and the chosen tail quantile. Reserve = expected_loss is wrong (it covers the central case but leaves you exposed to every tail event); reserve = VaR_99 is the floor (covers 99 out of 100 scenarios); reserve = CVaR_99 is the principled middle (covers expected loss in the tail beyond VaR).

The output's `reserve_shortfall_99` uses VaR_99 as the threshold. A processor with a stricter risk appetite should re-compute against CVaR_99 or VaR_999.

## Largest contributors to VaR

Risk management isn't just sizing the reserve — it's identifying which merchants drive the reserve requirement. The module ranks merchants by their approximate contribution to portfolio VaR_q:

```
contribution_i(q) = E_i * lgd_mean_i * p_c_i(q)
```

where `p_c_i(q)` is the same conditional PD used in the analytical Vasicek formula. This is the merchant's expected loss given the systemic factor is at the (1−q) tail — a clean, interpretable measure of how much each merchant drives the tail-state portfolio loss.

The output reports the top 10 by this measure. Use it for:

- **Onboarding decisions** — adding a new merchant adds its expected-tail-contribution to the reserve requirement. If the contribution is large relative to the fee revenue, the deal is unattractive even with healthy single-merchant economics.
- **Offboarding decisions** — the merchants at the top of the contributor list are the ones whose departure would most reduce reserve requirements. Useful for "which 5 merchants do we let go to free up $X of reserve."
- **Concentration triage** — a single merchant dominating the contributor list (e.g., contributing 30%+ of total VaR_99 contribution) is a concentration risk to monitor closely.

This is an *approximation* to true marginal VaR (which would require re-simulating with merchant i removed and differencing). The approximation is exact in the asymptotic single-factor model and close in practice; the spec calls it `expected_contribution_at_q` in the output to flag that it's a Vasicek-conditional-expectation, not an empirical marginal.

## Diversification benefit

The diversification benefit quantifies how much correlation costs the portfolio in reserve. The cleanest computation:

```
diversification_benefit = independent_VaR_99 - correlated_VaR_99
```

where `independent_VaR_99` is what we'd get if we ignored correlation entirely (Monte Carlo with zero loadings, just idiosyncratic noise per merchant), and `correlated_VaR_99` is the full-correlation simulation result.

Interpretation:

- **diversification_benefit > 0** would mean the correlated portfolio has *lower* VaR than the independent — not possible in this model (correlation can only add tail risk, never reduce it). In practice on a finite simulation you'll see small positive values at low rho due to Monte Carlo noise; treat anything within ±5% of zero as noise.
- **diversification_benefit < 0** means correlation costs reserve. The magnitude is the dollar cost of the correlation structure: "if we treated these merchants as independent, our 99% reserve requirement would be $X lower."

This number is useful for:

- **Risk-appetite conversations** — quantifies the dollar value of the correlation prior. "We're holding $1.8M of extra reserve because we believe these merchants are exposed to a common systemic factor at rho=0.30."
- **Sector-mix decisions** — if the e-com sector loading is the dominant driver of the correlation cost, that's a signal that the portfolio is over-concentrated in one sector.
- **Sensitivity testing** — re-running with rho halved and rho doubled bounds the sensitivity of the reserve number to the correlation assumption.

The benefit is a function of the correlation structure, the portfolio composition, and the chosen confidence level. Report it at the same confidence level used for the reserve number (99% is the default).

## How to invoke

```python
from financial_analysis.portfolio_credit_risk.portfolio_credit_risk import (
    MerchantPosition,
    PortfolioRiskInputs,
    simulate_portfolio_loss,
    analytical_var_single_factor,
    format_report,
)

# Build positions — typically populated from the processor_credit_risk
# adapter's output per merchant (PD over horizon T, EAD, LGD parameters).
positions = [
    MerchantPosition(
        merchant_id="merch_001_saas",
        pd_horizon=0.025,                    # 2.5% over the chargeback horizon
        exposure=1_800_000,                  # outstanding orders $
        lgd_mean=0.85,
        lgd_std=0.20,
        correlation_factor_loadings={"market": 0.25, "saas_sector": 0.15},
    ),
    MerchantPosition(
        merchant_id="merch_002_travel",
        pd_horizon=0.060,
        exposure=2_000_000,
        lgd_mean=0.90,
        lgd_std=0.15,
        correlation_factor_loadings={"market": 0.25, "travel_sector": 0.20},
    ),
    # ... more merchants
]

inputs = PortfolioRiskInputs(
    positions=positions,
    reserve_pool=500_000,
    confidence_levels=[0.95, 0.99, 0.999],
    n_simulations=50_000,
    random_seed=42,
    horizon_label="Book as of 2026-05-19",
)

output = simulate_portfolio_loss(inputs)
print(format_report(output))

# Analytical cross-check (fast):
analytical_99 = analytical_var_single_factor(inputs, confidence=0.99)
print(f"Analytical single-factor VaR_99: ${analytical_99:,.0f}")
```

The output is a `PortfolioRiskOutput` dataclass with: `expected_loss`, `loss_std`, `var_by_confidence`, `cvar_by_confidence`, `reserve_shortfall_99`, `diversification_benefit`, `largest_contributors_to_var`, `simulation_summary`, and `notes`. `format_report()` renders it as a fixed-format text block suitable for ops-team consumption.

### Sketch of a rendered report

```
Portfolio Credit Risk — Book as of 2026-05-19
============================================================
Merchants in portfolio:      10
Total exposure (EAD):        $15.10M
Reserve pool held:           $500.0K
Simulations:                 50,000

Loss distribution:
  Expected loss:             $491.6K
  Std dev of loss:           $869.0K
  Loss range:                [$0, $8.36M]

VaR / CVaR by confidence level:
  q= 95.0%:                 VaR=    $2.29M   CVaR=    $3.10M
  q= 99.0%:                 VaR=    $3.47M   CVaR=    $4.19M
  q= 99.9%:                 VaR=    $4.97M   CVaR=    $5.64M

Reserve adequacy (99% VaR):
  VaR_99:                    $3.47M
  Reserve / VaR_99:          0.14x
  Reserve shortfall:         $2.97M  [UNDER-RESERVED at 99% confidence]

Diversification benefit:
  Independent VaR_99:        $3.27M
  Correlated  VaR_99:        $3.47M
  Diversification benefit:   $-197.9K  (indep - corr; negative = correlation costs more reserve)

Top contributors to VaR_99 (expected loss given systemic tail):
   #  merchant                     exposure      pd    lgd    rho     p_c     $contrib
   1  merch_c_travel                 $2.00M   6.00%  90.0%   0.09  18.45%      $332.2K
   2  merch_h_events                 $1.40M   8.00%  92.0%   0.09  22.93%      $295.3K
   ...
```

Every input to the reserve decision is visible. The structure mirrors the single-merchant skill's report — same money formatting, same notes-list pattern at the bottom, same hierarchical layout (inputs → distribution → headline metrics → contributors → caveats).

## Pitfalls and what NOT to do

- **Don't trust 99.9% VaR at 50k simulations.** The 99.9% quantile is the average of the largest ~50 sims; Monte Carlo error there is high (±15–20%). For meaningful 99.9% estimates, run 200k+ simulations. The module emits a note when 0.999 is requested at low n_simulations.
- **Don't ignore the Gaussian copula's tail under-statement.** Gaussian copulas have asymptotic tail independence — the joint default rate of two merchants in extreme stress is lower than the marginal product implies, and lower than empirical credit downturns demonstrate. For real stress-testing (2008-style joint downturns), the Student-t copula with moderate degrees of freedom (df = 4–8) is the standard upgrade; an even-stress Vasicek factor with stress-scenario tilt is a simpler alternative. The base module ships Gaussian; a Student-t extension is a one-line drop-in (replace `norm.ppf(p_i)` with `t.ppf(p_i, df=k)` and replace the standard-normal factor/idio draws with t-draws with matched df).
- **Don't treat the default factor loading as calibrated.** `{"market": 0.30}` is a sensible prior but not a fit-from-data number. For a real reserve calculation, document where the loading came from (Basel IRB table, equity correlation, internal default panel) and run sensitivity at ±50% of the chosen loading. Reserve numbers that don't survive that sensitivity check are not robust enough to bet against.
- **Don't size reserves directly off expected_loss.** Expected loss should already be priced into the merchant's fees; the reserve covers *unexpected* loss. Reserve = expected_loss is structurally under-reserved.
- **Don't conflate VaR with worst-case loss.** VaR_99 is the loss exceeded in 1% of scenarios; in real life, scenarios beyond VaR_99 do happen, and the loss in those scenarios can be substantially higher than VaR_99. CVaR_99 captures the expected severity beyond VaR, which is the more honest tail picture.
- **Don't run with fewer than ~20 merchants and trust the analytical Vasicek formula.** Vasicek's ASRF model is an *asymptotic* result; for small portfolios, idiosyncratic risk dominates and the analytical formula under-states VaR by 2× or more. Monte Carlo is the headline for any concentrated/finite book; analytical is the granular-portfolio sanity check.
- **Don't blend correlation across genuinely different sectors with a single "market" factor.** If your book has both consumer e-com and B2B SaaS, those sectors don't move together as tightly as a single market factor implies. Use a multi-factor structure and assign sector-specific loadings; the math handles arbitrary factor counts.
- **Don't pass PDs from one horizon and exposures from another.** The `pd_horizon` and `exposure` must be over the same exposure window — typically the chargeback horizon T from the single-merchant skill (4 months for standard e-com, 18 months for travel/events). Mixing horizons silently double-counts or under-counts.
- **Don't forget the LGD-std feasibility ceiling.** `lgd_std > sqrt(lgd_mean * (1 - lgd_mean))` is infeasible for a Beta on [0, 1]; the module silently degenerates to a point estimate at `lgd_mean`. If your portfolio's loss-distribution looks suspiciously narrow, check whether your LGD std values are infeasible.

## Cross-references

- **Single-merchant credit assessment** — `../processor_credit_risk/SKILL.md`. The natural feeder for this skill: produces per-merchant PD over the chargeback horizon, EAD, and recovery assumption.
- **Structural credit math** — `../merton_distance_to_default/SKILL.md`. The PD machinery (Merton, CreditGrades, Hybrid PD, Liquidity DD, burn-adjusted barrier, Altman/Zmijewski) that ultimately drives the `pd_horizon` field of each `MerchantPosition`.
- **Operational signals** — `../operational_signals/`. Chargeback rate trends, fulfillment lag, complaint volume. Leading indicators that should adjust per-merchant PD before it enters this skill. Distinct from the credit math; a clean credit profile doesn't mean operational metrics are clean.
- **Discussed but not yet built**:
  - **Student-t copula extension** — replaces Gaussian copula draws with t-draws to capture realistic tail co-movement. One-line drop-in once the t-quantile and t-correlated-draw helpers are wired.
  - **Stress scenario overlay** — fix the systemic factor M at a specific stress value (e.g., -2.33 = 99% adverse) and run the rest of the simulation conditioned on that draw. Gives a "this is the loss in a known-bad systemic state" number that's easier to communicate than VaR.
  - **Importance sampling for 99.9% VaR** — bias the factor draws toward the tail and re-weight, to get stable 99.9% estimates at 50k simulations instead of 200k+. A 5-10x speedup at the high tail.
  - **Time-varying correlation** — current factor loadings are static; in practice, asset correlations rise during downturns. Modeling regime-dependent loadings is a known extension and is the right next step once a real default panel is available.
