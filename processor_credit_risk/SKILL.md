---
name: processor-credit-risk
description: Assess merchant credit risk from a payment processor's perspective — chargeback-driven expected loss, reserve adequacy, and onboarding/monitoring flags. Use this skill whenever the question is "should we onboard this merchant," "what reserve should we hold against this merchant," "what is our chargeback-driven exposure if this merchant fails," or any framing where the loss event is the processor eating refunds on charged-but-unfulfilled orders. This skill is an adapter on top of the Merton distance-to-default skill: it augments the default barrier with pre-funded liabilities (deferred revenue, customer prepayments, gift cards), picks the credit horizon T from the merchant's business model (3 months for same-day e-com, up to 18 months for travel/events), and outputs expected dollar loss and reserve adequacy rather than an abstract PD. Use the base merton-distance-to-default skill when the question is about a name's credit risk in the abstract; use this skill when the loss-of-interest is a processor's chargeback exposure.
---

# Processor Credit Risk Adapter

Wraps the structural credit models in `../merton_distance_to_default/SKILL.md` to answer the question a payment processor actually has: *what is my expected dollar loss on this merchant over the chargeback exposure window, and is my reserve adequate.* This skill picks the horizon from the merchant's business model, expands the default barrier to include pre-funded liabilities (which are quasi-debt for shipping-driven default), runs the right subset of credit models for the merchant's public/private and leverage profile, and renders the answer as expected loss and reserve adequacy — not as an abstract PD.

The underlying credit math (Merton, CreditGrades, Hybrid PD, Liquidity DD, burn-adjusted barrier) is documented in the base skill. This document does not re-derive it; it documents the adapter on top.

## When to use this skill (vs. base Merton DD)

Use this skill when the question is framed around merchant onboarding, reserve sizing, or chargeback-driven loss. Use the base Merton skill when the question is about a name's credit risk in the abstract.

| Question | Use |
|---|---|
| "Should we onboard this merchant?" | **This skill** |
| "How much reserve should we hold against XYZ Merchant?" | **This skill** |
| "If this merchant fails, what do we lose on outstanding orders?" | **This skill** |
| "What's the 1-year PD on PUBLIC?" | **Base Merton** |
| "What's the DD on a public name with traded equity?" | **Base Merton** |
| "Compare credit health across a watchlist of mid-caps" | **Base Merton** |
| "Run KMV on a bank, biotech, or SBC-distorted SaaS" | **Base Merton** |

Concretely, switch to this skill any time:

- The horizon is dictated by chargeback exposure, not by the 1-year credit-monitor convention.
- The default barrier F must include obligations the merchant satisfies by shipping (deferred revenue, prepayments, gift cards), not just contractual debt.
- The output must include expected dollar loss and reserve adequacy, not just DD and PD.
- The subject is potentially private (no traded equity), so Merton/CreditGrades fall back to accounting + runway.

If the user asks for credit risk on a public name and the loss-of-interest is not chargebacks (e.g., they hold the bond, they're underwriting a loan, they're sizing a position), defer to the base skill.

A useful mental model: this skill is what the base skill becomes when you decide the loss event is "merchant fails to ship to its customers," not "issuer fails to service its bondholders." Those two failure events have different triggers, different barriers, different horizons, and different recovery patterns. The base skill's machinery is general enough to handle either; this adapter wires it for the first one.

## The risk model in plain language

A processor's loss on a failed merchant is the chargebacks it eats on orders that were charged but never fulfilled. In dollar terms:

```
expected_loss = PD(over exposure window T) × outstanding_orders × (1 − recovery_from_reserve_and_assets)
```

`PD` is a probability over the chargeback exposure window, not over a 1-year credit-monitor horizon. `outstanding_orders` is the running balance of charged-but-unfulfilled obligations the merchant has at any given time. `recovery` is what the processor can pull from held reserves and any salvageable merchant assets in receivership. Reserve adequacy is the ratio `reserve_held / expected_loss`; ≥ 1.5× is healthy headroom for severity uncertainty, ≥ 1.0× covers the central estimate, and below 1.0× means the processor is structurally short.

The horizon and trigger differ from bond default in two important ways. First, the chargeback clock from Visa and Mastercard runs from **expected delivery date**, not from the transaction date. For an e-com merchant shipping in two days the two are nearly identical; for a pre-order merchant promising delivery in 9 months, or a travel merchant whose service date is 12 months out, the clock starts much later and the effective exposure window stretches accordingly. Visa's 540-day rule for delayed-delivery merchants (travel, events, weddings) is the canonical upper bound. Second, the **trigger** that causes the loss is the merchant failing to ship — not the merchant defaulting on a bond. Operational failure (cash runs out, fulfillment stops) precedes balance-sheet default in most merchant failures, which is why Liquidity DD is a first-class signal here even when Merton looks fine.

## Merchant-type → exposure horizon (T) table

| Merchant type | T (years) | Rationale |
|---|---|---|
| `standard_ecom` | 0.33 (~4 mo) | Card-network 120-day window from delivery; ships in days, so delivery ≈ transaction date |
| `custom_order` | 0.75 (~9 mo) | 4–12 week production lead + 120-day post-delivery window |
| `subscription_annual` | 1.25 (~15 mo) | Each monthly service has its own 120-day clock; annual subs accumulate exposure across the year |
| `preorder` | 1.25 (~15 mo) | Crowdfund-style; long promised lead time before delivery, then 120 days |
| `travel_events` | 1.5 (18 mo) | Visa 540-day rule for delayed delivery — travel, events, weddings |
| `gift_card_heavy` | 1.5 (18 mo) + contingent liability flagged | Gift card outstanding liability has no fixed T; treat the balance separately |

Note on gift cards: outstanding gift card liability is fundamentally a **contingent liability** — it lives on the balance sheet until either redeemed (becomes a charged-but-unfulfilled order) or breakage-recognized (extinguished). It does not have a fixed expiry on a 120- or 540-day clock. For now this skill uses `T = 1.5` for gift-card-heavy merchants and rolls `gift_card_liability` into augmented F (see next section), but flags in the output that the contingent-liability dimension is approximate. A future revision could split gift cards into their own runoff-pattern projection; today they ride the 18-month horizon.

If the merchant straddles types (e.g., e-com + small custom-order tail, or e-com + gift cards), pick the **longer T** — exposure is dominated by the longest-tail product. If two product lines are roughly equal in revenue share, an interim approximation is to weight `T` by exposure share; document the blend. The right long-term answer for mixed-model merchants is to assess each line separately and sum the resulting expected losses, but that's out of scope for this adapter.

Visa and Mastercard publish the rule windows; rationale here references Visa's specifically because it sets the longer (and therefore binding) bound for delayed-delivery merchants. Mastercard's chargeback windows are shorter in most categories but longer in a few; if a portfolio is materially Mastercard-only, the table above is mildly conservative and can be tuned. Document any tuning.

## F augmentation — pre-funded liabilities as quasi-debt

For processor credit risk, the default barrier F must include obligations the merchant satisfies by shipping product or rendering service, not just contractual debt. A subscription-annual merchant with $0 of bank debt and $50M of deferred revenue is *not* low-leverage from a processor's perspective: that $50M is a real obligation that becomes the processor's problem if the merchant fails to deliver. The same is true for customer prepayments, outstanding gift cards, and the current portion of operating leases (the merchant needs to keep the lights on to ship).

```
augmented_F = total_debt
            + deferred_revenue
            + customer_prepayments
            + gift_card_liability
            + operating_lease_liability_current
            + preferred_dividends_annual × T
```

This `augmented_F` is what the adapter passes to the underlying Merton, CreditGrades, and burn-adjusted-barrier solvers. The base skill's `D = STD + 0.5·LTD` convention is **not** appropriate here — we're not asking "can they service debt over 1 year," we're asking "are obligations big enough that asset volatility could plausibly push the firm below the going-concern wall over T." Quasi-debt items belong in that wall.

A few notes:

- **deferred_revenue** — subscription services already paid for but not delivered. The classic GAAP line. Almost always material for SaaS-style or subscription merchants.
- **customer_prepayments** — pre-orders, deposits, milestone payments. Sometimes presented as "customer deposits" or rolled into deferred revenue; ask the merchant to split.
- **gift_card_liability** — outstanding gift card balances, net of breakage. Public filers disclose; private merchants need to be asked.
- **operating_lease_liability_current** — the current portion of operating-lease obligations. For brick-and-mortar or warehouse-heavy operations this is non-trivial and a hard cash call.
- **preferred_dividends_annual × T** — for preferred-funded merchants, dividends are non-discretionary in practice; scale by the chosen T so longer-horizon merchants accumulate more of this charge.

Pre-funded liabilities that the merchant uses as working capital are economically debt to the processor, even when they're operating-classification on GAAP. Augmenting F is how we make that explicit.

A practical consequence: a subscription SaaS that looks low-leverage in the base Merton skill (total_debt/market_cap < 10%, Hybrid PD trigger fires) can be *moderate*-leverage here once deferred revenue is added in. The skill recomputes the leverage ratio against `augmented_F`, not against base debt, when routing through the decision tree. The same SaaS can therefore route differently as a merchant than it would as a generic credit name — that's the adapter doing its job.

### Augmented-F decomposition — example

A subscription-annual merchant with $5M total debt, $50M deferred revenue, $3M customer prepayments (annual deposits), $0 gift cards, $2M lease current, $0 preferred, at `T = 1.25`:

```
augmented_F = 5 + 50 + 3 + 0 + 2 + 0 × 1.25
            = $60M
```

vs. base KMV D ≈ STD + 0.5·LTD which would land near $3M depending on the term structure. The 20× expansion of F is what flips this merchant out of the "low-leverage degeneracy" regime and into a proper structural credit assessment.

## Model selection by profile

The adapter routes to a subset of the underlying credit models based on whether the merchant is public, and on its leverage profile. The decision tree:

### Private merchant (`equity_vol` unknown)

Cannot solve the Merton 2-equation system without observable equity vol. Fall back to accounting-only models plus runway.

**Run**:
- **Altman Z' / Z''** (see Section 6) as the reporting anchor — operators recognize Altman zones
- **Zmijewski** computed on continuing-operations net income — gives a clean PD on [0, 1]
- **Liquidity DD** (`../merton_distance_to_default/SKILL.md` — "Liquidity DD" section) — runway-based parallel signal

**Blend**: `max(altman_pd, zmijewski_pd)` is the headline 1-year PD. The max is deliberately conservative — without a structural model to anchor on, the two accounting signals are the only constraint on PD, and picking the worse of them avoids letting a quirk in one model (e.g., negative retained earnings dragging Altman, large discontinued-ops gain flipping Zmijewski) talk us into a comfortable answer. Scale from 1y to T via constant-hazard:

```
PD_T = 1 − (1 − PD_1y)^T
```

(Equivalently `1 − exp(−λ·T)` with `λ = −ln(1 − PD_1y)`.) Document the scaling; it assumes a constant hazard rate over T, which is a simplification.

**Cannot run**: Merton, CreditGrades, Hybrid PD — all require observable equity vol.

### Public merchant, low leverage (`total_debt / equity_value < 10%`)

This is the canonical low-leverage SaaS case from the base skill. Merton's debt barrier is not binding; the firm's risk is operational (cash burn) and/or pre-funded-liability driven (deferred revenue, prepayments).

**Run**:
- **Hybrid PD** (`../merton_distance_to_default/SKILL.md` — "Hybrid PD" section) — capital-structure-weighted blend of Merton + Zmijewski-on-continuing-ops, using **augmented F** in place of base D
- **Liquidity DD** — same parallel signal as in the base skill
- **Altman Z''** as reporting anchor

**Blend**: Hybrid PD as the headline credit number, scaled to T. Liquidity DD reported alongside, not blended.

### Public merchant, moderate/high leverage (`total_debt / equity_value ≥ 10%`)

Standard Merton territory, except F is augmented as above.

**Run**:
- **Merton DD** with augmented F (substitute `augmented_F` for the KMV `D = STD + 0.5·LTD`)
- **CreditGrades** with augmented F (substitute `augmented_F` for `D̄`)
- **Liquidity DD** — runway parallel
- **Altman Z''** as reporting anchor

**Blend**: headline PD = `mean(PD_merton, PD_creditgrades)` at horizon T. Document both inputs; the spread between them is informative (CG > Merton by 2–4× at the same DD is normal — see base skill).

### Decision table

| Profile | Headline PD | Cross-checks |
|---|---|---|
| Private | `max(altman_pd, zmijewski_pd)` scaled to T | Liquidity DD, Altman zone |
| Public, lev < 10% | Hybrid PD (augmented F) scaled to T | Liquidity DD, Altman zone |
| Public, lev 10–20% (gray) | `mean(Merton, CG)` and Hybrid PD; pick more conservative | Liquidity DD, Altman zone |
| Public, lev ≥ 20% | `mean(PD_merton, PD_creditgrades)` at T | Liquidity DD, Altman zone |

The leverage ratio used in this routing is `total_debt / equity_value`, computed against **base contractual debt** (not augmented F). This matches the base skill's trigger logic and keeps the model-selection layer separate from the F-augmentation layer. The augmented F flows into the chosen models *after* the routing decision is made.

### Why mean(Merton, CG) rather than blend with a weight

The base skill explicitly tells you not to blend Merton with CreditGrades — they answer slightly different questions (at-maturity vs. first-passage; deterministic vs. stochastic barrier). For an abstract credit read, that is the right rule: keep them side-by-side and let the analyst judge. For an operational adapter that has to produce *one* number for a reserve calculation, side-by-side isn't enough — the adapter has to commit to something. The simple arithmetic mean is the least opinionated way to commit: it weights both signals equally, doesn't pretend to a calibration that doesn't exist, and is transparent enough that a reviewer can recover the components from the output. If the analyst wants to override (e.g., weight CG more heavily because the portfolio is moderate-leverage and CG's fat tail is the more relevant feature), that's a documented override, not a tuning of the default.

## Altman Z as reporting anchor

The underlying skill uses **Zmijewski** for the accounting PD inside Hybrid PD, because Zmijewski gives a logit-clean PD on [0, 1]. This adapter still produces Altman alongside, for a different reason: Altman is the score that non-quant operations and risk teams **recognize**. Reporting it lets a non-modeler reviewer sanity-check the headline number against a familiar scale. If the headline PD says "amber" but Altman Z'' lands in the safe zone, the reviewer knows to ask why. That's the workflow value of Altman here — not a calibration role.

Variant selection:

| Variant | When |
|---|---|
| **Z (original)** | Public manufacturers, classic Altman use case. Rare for our merchant universe. |
| **Z'** | Private merchants (any sector). Replaces the X4 market-cap term with book equity. |
| **Z''** | Public non-manufacturers — the bulk of merchant onboarding cases (SaaS, e-com, services). Drops the X5 sales-to-assets ratio. |

The adapter defaults to **Z''** for public merchants and **Z'** for private. Override only if the merchant is clearly a public manufacturer (vanishingly rare for typical processor portfolios).

Zone labels (for reporting only — operators recognize them):

| Zone | Z'' threshold |
|---|---|
| Safe | Z'' > 2.6 |
| Gray | 1.1 < Z'' ≤ 2.6 |
| Distress | Z'' ≤ 1.1 |

(Z' thresholds: safe > 2.9, gray 1.23–2.9, distress < 1.23.)

**PD mapping (Hillegeist-style logit calibration).** Earlier revisions of this skill used a discontinuous zone-to-PD anchor (safe=0.5% / gray=8% / distress=30%). The current implementation replaces that with a continuous Hillegeist-style logit:

```
PD_1y(Altman) = 1 / (1 + exp(-(-1.36 - 1.08 · Z_normalized)))
  Z_normalized = Z · (1.81 / distress_threshold[variant])
  distress_threshold = {Z: 1.81, Z': 1.23, Z'': 1.1}
```

The variant normalization re-scales each Altman variant's distress boundary onto the original-Z scale so a common logit can be applied. Indicative outputs:

| Z (original-scale) | 1y PD |
|---|---|
| 1.0 | ~8% |
| 1.81 (distress/gray) | ~3.5% |
| 2.99 (gray/safe) | ~1.0% |
| 4.0 | ~0.3% |

Hillegeist et al. (2004) explicitly argued Altman/Ohlson are inferior to Merton for predicting default but they also provided calibration data mapping Altman scores to empirical PDs via logistic regression on bankruptcy outcomes. The intercept/slope (-1.36, -1.08) and the variant-normalization step here are **illustrative** — they reproduce roughly the PD-by-Z-band shape that the Hillegeist literature reports, but exact calibration depends on the bankruptcy panel and reference period. A production implementation should re-estimate these on a current US bankruptcy sample. The variant normalization in particular is a pragmatic choice (the published Hillegeist paper calibrated against original Z only) and reviewers should be told as much.

The zone labels above are still reported in the rendered output and the dataclass return — they are the recognizable artifact operators want. Only the PD number itself comes from the logit.

For reference, the two variants used here:

```
Z'' (public non-manufacturers)
  = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4
  X1 = (current_assets − current_liabilities) / total_assets
  X2 = retained_earnings / total_assets
  X3 = EBIT_TTM / total_assets
  X4 = book_equity / total_liabilities

Z' (private)
  = 0.717·X1 + 0.847·X2 + 3.107·X3 + 0.420·X4 + 0.998·X5
  X1..X3 as above; X4 = book_equity / total_liabilities; X5 = sales_TTM / total_assets
```

Both variants drop the original X4 market-cap-to-liabilities term in favor of book-equity ratios, which is what makes them applicable to private merchants (Z') and to public non-manufacturers where the market cap ratio overstates the firm's safety (Z'').

**Disclose: the Hillegeist-style logit above uses illustrative parameters, not a freshly re-estimated calibration.** The (-1.36, -1.08) coefficients and the variant-normalization step reproduce the Hillegeist literature's PD-by-Z-band shape but are not themselves a re-estimation on a current bankruptcy panel. They are appropriate for sanity-checking a headline PD that is being driven by a structural model. They are not appropriate as the sole PD input to a reserve decision on a non-trivial exposure; for that, re-estimate against a defensible bankruptcy panel.

## Liquidity runway as parallel signal

Liquidity DD (`../merton_distance_to_default/SKILL.md` — "Liquidity DD" section) answers a different question from PD: "when does cash run out under realistic burn dispersion." For processor credit risk this is **critical**, because operational failure (cash exhausts, fulfillment stops, refunds back up) typically precedes balance-sheet default in merchant insolvencies. A merchant with a healthy PD on the structural model can still fail next quarter on a cash crunch, and the processor eats the same chargebacks either way.

Convert Liquidity DD to a more legible "runway in months" by:

```
runway_months = cash_and_equivalents / avg_quarterly_burn × 3
```

Where `avg_quarterly_burn = mean(max(0, -FCF_q) for last 4–8 quarters)`. Then compare against the chargeback horizon expressed in months (`horizon_months = T × 12`):

| Condition | Read |
|---|---|
| `runway_months ≥ horizon_months` | Cash covers the full chargeback exposure window |
| `runway_months ∈ [0.5 × horizon_months, horizon_months)` | Cash covers part of the window; raise / cost-cuts likely before T |
| `runway_months < 0.5 × horizon_months` | Going-concern conversation; expect impairment within the exposure window |

Liquidity is a **parallel signal** to the PD output, not an input to it. Report both; let the reader read both.

## Chargeback rate trend (optional operational hook)

This skill is fundamentally a **financial credit** assessment — balance-sheet structure, accounting health, runway, F-augmentation. The full operational signals layer (chargeback rates over time, fulfillment lag, complaint volume, refund-rate spike, customer-service escalation rate) is a separate skill, intended to sit on top of this one at `../operational_signals/` and run on a faster cadence.

A *single* operational signal is so directly load-bearing for processor risk, however, that this skill exposes a hook for it: the **chargeback rate**. The whole point of the assessment is to size reserve against chargeback exposure; if chargebacks are already trending up before the merchant has formally failed, that is leading information the reserve decision should respect.

The hook takes two optional inputs on `ProcessorRiskInputs`:

```
chargeback_rate_30d: Optional[float]   # fraction, e.g. 0.012 for 1.2%
chargeback_rate_90d: Optional[float]   # fraction
chargeback_threshold_visa_vamp: float = 0.009  # default Visa VAMP 0.9%
```

The Visa VAMP (Visa Acquirer Monitoring Program) threshold is **0.9% standard / 0.65% high-risk MCC**; both expressed as chargebacks-to-transaction-count. Callers can override the threshold for high-risk MCC merchants by setting `chargeback_threshold_visa_vamp=0.0065`. Mastercard's equivalent (Excessive Chargeback Merchant) program runs at different thresholds; if a portfolio is Mastercard-dominant, tune accordingly.

The hook fires two signals:

| Signal | Fires when |
|---|---|
| **Rising trend** | `chargeback_rate_30d / chargeback_rate_90d > 1.5` (chargebacks accelerating into the most recent month) |
| **Above network threshold** | `chargeback_rate_30d > chargeback_threshold_visa_vamp` (network-compliance risk; fines and program placement loom) |

Either signal augments the flag tier produced by reserve adequacy + runway:

| Structural flag | Trend > 1.5? | Above threshold? | Final flag |
|---|---|---|---|
| GREEN | yes | no | AMBER |
| GREEN | no | yes | AMBER |
| GREEN | yes | yes | AMBER |
| AMBER | yes | yes | RED |
| RED | * | * | RED (never overridden upward) |

The downgrade logic is deliberately asymmetric: a single chargeback signal can push GREEN down to AMBER (the merchant looks fine on credit but has a leading operational tell), but it takes **both** signals to push AMBER all the way to RED (we don't want a single threshold breach on a noisy month to red-flag a merchant that's already amber for structural reasons — both signals together is a much stronger statement).

The `structural_flag` is preserved on the output dataclass so a reviewer can see what the flag was *before* the chargeback overlay. The rendered report prints both when they differ.

**Important caveat: this hook is a partial leading indicator.** Chargeback rate alone is not the operational signals layer — fulfillment lag, refund rates, complaint volume, customer-service escalation, and many other indicators belong to that layer. The full operational signals skill at `../operational_signals/` is the proper home for them. The chargeback-rate hook lives in this skill only because chargebacks *are* the loss event this skill is sizing reserve against, so the directly observable trend in them belongs adjacent to the credit assessment.

## Flag tiering

The final adapter output is a flag (GREEN / AMBER / RED) plus the underlying numbers. The flag combines reserve adequacy and liquidity runway:

| Flag | Condition |
|---|---|
| **GREEN** | `reserve_adequacy ≥ 1.5×` AND (no operating burn OR `runway_months ≥ horizon_months`) |
| **AMBER** | `1.0× ≤ reserve_adequacy < 1.5×` OR `runway_months ∈ [0.5×, 1.0×) × horizon_months` |
| **RED** | `reserve_adequacy < 1.0×` OR `runway_months < 0.5 × horizon_months` |

Where:

```
reserve_adequacy = reserve_held / expected_loss
expected_loss    = blended_PD × outstanding_exposure × (1 − recovery_rate)
```

Default recovery rate is **0** unless the processor has explicit standing claims (e.g., personal guarantee, secured interest, factoring agreement on AR). Conservative; the processor is typically a general unsecured creditor in the merchant's bankruptcy and unsecured-trade recoveries in retail/SaaS bankruptcies are often single-digit cents on the dollar. If the processor holds collateral or has explicit reserve rights ahead of other creditors, model that as a separate input; do not bake it into the default `(1 − recovery)` term.

The tier is the **worse of the two** conditions — a merchant with 3× reserve adequacy but 3-month runway against a 12-month exposure window is RED, not GREEN. Cash runs out before the reserve gets its chance to absorb anything.

## How to invoke

The module exposes a dataclass API: `MerchantFinancials` for the merchant's balance-sheet / cash-flow inputs, `ProcessorRiskInputs` for the processor-specific inputs (merchant type, outstanding exposure, reserve held), `assess()` for the top-level call, and `format_report()` for the rendered output. A convenience function `fetch_public_merchant_financials(ticker)` populates the public-merchant fields from yfinance; **it does not populate the F-augmenter fields** (deferred revenue, customer prepayments, gift card liability) — those have to be filled in manually from the 10-K/10-Q.

### Public merchant — convenience path

```python
from financial_analysis.processor_credit_risk.processor_risk import (
    MerchantFinancials, ProcessorRiskInputs, assess, format_report,
    fetch_public_merchant_financials,
)

# Pull public fields from yfinance
fin = fetch_public_merchant_financials("LFMD")

# Fill in the F-augmenter fields manually — yfinance does not expose these reliably
fin.deferred_revenue = 12_000_000
fin.customer_prepayments = 0
fin.gift_card_liability = 0
# operating_lease_liability_current and preferred_dividends_annual default to 0
# if you don't override

inputs = ProcessorRiskInputs(
    financials=fin,
    merchant_type="subscription_annual",   # T = 1.25 years
    outstanding_exposure=2_400_000,        # charged-but-unfulfilled dollar balance
    reserve_held=180_000,                  # processor's reserve against this merchant
    # Optional operational hook — chargeback rate trend and VAMP threshold
    chargeback_rate_30d=0.011,             # 1.1% — above Visa VAMP 0.9%
    chargeback_rate_90d=0.007,             # 0.7% — 30d/90d ratio ~1.57x rising trend
    # chargeback_threshold_visa_vamp defaults to 0.009; override to 0.0065
    # for high-risk MCC merchants.
)
output = assess(inputs)
print(format_report(output))
```

### Private merchant — manually populated financials

```python
fin = MerchantFinancials(
    is_private=True,
    total_debt=500_000,
    equity_value=2_000_000,          # book equity (no market cap for private)
    equity_vol=None,                 # private — Merton/CG unavailable
    cash_and_equivalents=1_200_000,
    last_n_quarterly_fcfs=[-200_000, -180_000, -150_000, -220_000,
                           -190_000, -160_000],
    deferred_revenue=800_000,
    customer_prepayments=300_000,
    gift_card_liability=0,
    net_income_continuing_ops=-500_000,
    total_assets=3_500_000,
    total_liabilities=1_500_000,
    current_assets=1_800_000,
    current_liabilities=900_000,
    retained_earnings=-800_000,
    ebit_ttm=-400_000,
    sales_ttm=4_200_000,
)
inputs = ProcessorRiskInputs(
    financials=fin,
    merchant_type="custom_order",       # T = 0.75 years
    outstanding_exposure=500_000,
    reserve_held=50_000,
)
output = assess(inputs)
print(format_report(output))
```

### Expected output shape

`assess()` returns a dataclass / dict with at minimum:

- The chosen `T` and the merchant-type rationale
- `augmented_F` and its decomposition (base debt + each pre-funded line)
- The model subset that was run (per the decision tree)
- Each model's PD and DD (or "N/A — private" where applicable)
- The blended headline PD at horizon T
- `expected_loss`, `reserve_adequacy`, `runway_months`, `horizon_months`
- The final flag (GREEN / AMBER / RED)
- A list of caveats and approximations used in this run

`format_report()` renders the above as a fixed-format text block in the same spirit as the base Merton skill's output template.

### Sketch of a rendered report

The exact format is owned by `processor_risk.py`, but the rendered output should look roughly like:

```
Processor Credit Risk: Acme Subscription Co. (as of 2026-05-19)

Merchant profile:
  Type:                       subscription_annual
  Public/Private:             Public (ticker LFMD)
  T (chargeback horizon):     1.25 years (15 months)
  Outstanding exposure:       $2,400,000
  Reserve held:               $180,000

Augmented F decomposition:
  Total debt:                 $  6,500,000
  Deferred revenue:           $ 12,000,000
  Customer prepayments:       $          0
  Gift card liability:        $          0
  Lease current portion:      $          0
  Preferred dividends × T:    $          0
  -----
  augmented_F:                $ 18,500,000

Model routing:
  Leverage (base/equity):     3.4%
  Path:                       Public, low leverage → Hybrid PD with augmented F

Models:
  Hybrid PD (augmented F, 1y):   12.4%
  Hybrid PD scaled to T = 1.25:  15.3%
  Liquidity DD:                  4.6
  Runway (months):               38
  Altman Z'' zone:               Gray (Z'' = 1.9)

Headline:
  Blended PD over T:          15.3%
  Expected loss:              $367,200  (PD × exposure × (1 − 0))
  Reserve adequacy:           0.49×
  Horizon (months):           15
  Runway / horizon:           2.5×

Flag: RED
  Reason: reserve_adequacy < 1.0× (0.49 < 1.0)
  Cross-check: runway comfortable (2.5× horizon); failure mode is reserve sizing,
               not cash runout.

Caveats:
  - Altman zone is a non-calibrated approximation; reviewer anchor only.
  - Gift card liability set to $0 per merchant data; verify against latest 10-Q.
  - PD scaled 1y → T via constant-hazard assumption.
  - Expected loss is point estimate; portfolio-level reserve target should add
    correlation and severity buffer on top.
```

The point of the rendered block is that every number that goes into the flag is visible to a reviewer, and every approximation is called out at the bottom. Don't render flags without showing the decomposition; an opaque flag tier from this skill is harder to act on than no flag at all.

## Pitfalls and what NOT to do

- **Don't fetch financials from public sources for private merchants.** `fetch_public_merchant_financials` is a yfinance convenience and only applies to public tickers. For private merchants, the inputs must be procured directly from the merchant — typically as part of onboarding diligence. Trying to back-fill private merchant financials from public data sources will silently produce a wrong answer.
- **`fetch_public_merchant_financials` does not populate the F-augmenter fields.** yfinance does not reliably expose deferred revenue, customer prepayments, or gift card liability. Whoever runs the assessment must fill these in from the 10-K/10-Q before calling `assess()`. The function will not error if you skip them; it will silently treat them as zero, which understates `augmented_F` and the resulting PD.
- **Don't claim the Altman → PD mapping is freshly calibrated.** The Hillegeist-style logit used here has illustrative coefficients ((-1.36, -1.08) on a variant-normalized Z) that reproduce the literature's PD-by-Z-band shape but are not a fresh re-estimation on a current US bankruptcy sample. The Z' / Z'' variant normalization is a pragmatic step that the published Hillegeist paper did not perform (it calibrated original Z only). Use Altman as a reviewer-recognizable cross-check on a structural PD, not as the headline number for a non-trivial reserve decision.
- **Don't conflate this with operational distress signals.** Fulfillment lag, customer-complaint volume, refund-rate spike, customer-service escalation rate — these are leading indicators of merchant failure that this skill does not model. They are a separate, faster-moving monitoring layer that sits *on top* of this credit assessment, at `../operational_signals/`. A clean credit profile here does not mean operational metrics are clean.
- **The chargeback-rate hook is a partial leading indicator only.** This skill exposes `chargeback_rate_30d` / `chargeback_rate_90d` on `ProcessorRiskInputs` because the chargeback rate is the directly observable trend in the loss event itself. That hook is *not* a substitute for the full operational signals layer — it covers one observable out of many. When the full operational signals skill is built (`../operational_signals/`), it will be the proper home for the broader leading-indicator set; the hook here is a deliberate scoped intrusion of one operationally-flavored signal into a fundamentally financial-credit assessment.
- **Don't run Merton or CreditGrades on private merchants.** Without observable equity volatility, the 2-equation system cannot be solved and the closed-form CG approximation has no `σ_S` to plug in. The adapter will skip these for `is_private=True`; do not try to substitute book-equity stdev or peer-comp vol — both produce numbers that look plausible and aren't.
- **Don't size reserves directly from blended PD without a portfolio overlay.** This skill produces an **expected loss** — a single point estimate of the central tendency. Real reserve sizing also requires: (a) correlation across merchants in a portfolio (a downturn hits multiple merchants together), (b) severity distribution (worst-case losses can exceed expected by 3–5×), and (c) a confidence interval / VaR-style buffer. Treat `expected_loss` as the floor; the actual reserve target is some multiple of it driven by the portfolio's risk appetite.
- **Don't blend Liquidity DD into the PD.** Same rule as the base skill: Liquidity DD answers a different question from the structural PDs and the two should sit side-by-side. The flag tier in this skill is the place where they combine, and only through a logical OR — not a weighted average.
- **Don't override T downward to make a merchant look better.** The horizon is dictated by Visa/MC rules and the merchant's promised delivery schedule, not by what produces a comfortable reserve adequacy. If a merchant ships in 9 months, `T = 0.75` is the right answer regardless of whether the resulting flag is uncomfortable.

## Cross-references

- **Underlying credit math** — `../merton_distance_to_default/SKILL.md` (Merton DD, Hybrid PD, Liquidity DD, burn-adjusted barrier, CreditGrades). Do not re-derive any of those models here; this adapter calls them with augmented inputs.
- **Discussed but not yet built**:
  - **Operational distress signals** (`../operational_signals/`, planned) — fulfillment lag, complaint volume, refund-rate spike, customer-service escalation, social-sentiment shifts. Leading indicators on a faster cadence than credit. This skill already exposes a *partial* hook for the single most-load-bearing operational signal (chargeback rate trend + VAMP-threshold check); the full layer belongs in the separate skill once built.
  - **Campbell-Hilscher-Szilagyi (CHS) hazard model** — competitor to Zmijewski with a hazard-rate parameterization rather than a logit; better empirical fit on US public samples in published comparisons. Would slot in alongside Zmijewski in the model menu.
  - **Bharath-Shumway naive DD** — simplified Merton that skips the iterative solve. Useful when speed matters and full Merton is overkill. Would slot in as a screening-speed alternative.
  - **CDS-implied PD** — for the small subset of public merchants with traded CDS, the market-implied PD is a direct cross-check on the structural PDs. RiskMetrics' CreditGrades calibration was specifically against CDS; the broader cross-check is straightforward but requires a CDS data feed.
