---
name: operational-signals
description: Score a payment-processor merchant on non-financial operational distress signals — chargeback rate and trend, refund spikes, fulfillment lag, customer complaint volume, network compliance proximity — to surface leading indicators of merchant failure. Use this skill whenever the question is "is this merchant operationally healthy," "are we seeing fulfillment slip / complaints rising / chargebacks creeping toward VAMP," or any framing where the loss-of-interest is operational distress that precedes financial distress. This skill is INDEPENDENT of credit math — it takes operational metrics and outputs an operational risk flag. The processor adapter in `../processor_credit_risk/` can optionally consume this output and downgrade its financial flag. Do not use this skill for credit math (use `../processor_credit_risk/` or `../merton_distance_to_default/`).
---

# Operational Distress Signals

The leading-indicator layer for payment-processor merchant monitoring. Sits alongside — not on top of — the structural credit math. Takes a small bundle of non-financial operational metrics about a merchant and produces an operational risk flag (GREEN / AMBER / RED) plus an itemized list of which signals tripped and why.

Operational distress leads financial distress. A merchant that has stopped shipping, is bleeding refunds, and is logging surging complaint volume will almost always show financial distress 30-90 days later. By that time the structural credit model finally sees the deterioration in the balance sheet — but the processor has already eaten three months of chargebacks. This skill exists to surface that early signal independently of the credit math.

## When to use this skill

Use this skill when the question is framed around the merchant's operational health right now, on a faster cadence than financials update. Use the credit skills when the question is "what's our dollar exposure" or "what reserve should we hold."

| Question | Use |
|---|---|
| "Are this merchant's chargebacks creeping toward Visa VAMP?" | **This skill** |
| "Is fulfillment slipping?" | **This skill** |
| "BBB complaint volume just spiked — should I worry?" | **This skill** |
| "What's our expected loss if this merchant fails?" | `../processor_credit_risk/` |
| "What reserve should we hold against this merchant?" | `../processor_credit_risk/` |
| "What's the 1-year PD on a public name?" | `../merton_distance_to_default/` |

A useful mental model: the credit skill answers "how big could the loss be if the merchant fails," and this skill answers "is the merchant about to fail." Different questions, different cadences, different inputs.

## Why operational signals matter (and why the credit model misses them)

Structural credit models — Merton, CreditGrades, Hybrid PD — read the balance sheet and the equity-vol signal. They are excellent at detecting deterioration that has already shown up in financials. They are terrible at detecting the *transition* from operational health to operational failure, for three reasons:

1. **Lag.** A merchant that stopped shipping last week has not yet reported it. Financials update quarterly (public) or annually (private); operational metrics update daily.
2. **Off-balance-sheet.** Deferred revenue is on the balance sheet but the *rate at which the merchant is delivering against it* is not. A subscription merchant with $50M of deferred revenue and pristine GAAP can be silently failing to deliver to half its subscribers — invisible to the structural model until the chargeback wave hits.
3. **Composition.** Even when financial distress shows up, the structural model sees it as "cash dropped" — it doesn't see *why*. A cash drop because of a one-time bad quarter looks identical to a cash drop because the merchant stopped fulfilling orders three months ago. The operational layer disambiguates.

The five categories below cover the operational dimensions that historically lead merchant failure. None of them are credit math. All of them are observable on a daily or weekly cadence.

## The five signal categories

Each category is evaluated independently. Inputs can be `None` (caller did not measure that metric); a missing input is reported as OK / skipped, not as a failure. This makes the skill robust to partial observability — a typical processor will have chargeback and refund metrics in-house but will need a third-party feed for BBB and social signals.

### 1. Chargeback signals

The most directly load-bearing category. Chargeback rate is what gets the merchant terminated by the card networks; trend in chargeback rate is what predicts trajectory.

| Signal | Source / rationale |
|---|---|
| `chargeback_rate_30d` | Processor-internal data. Fraction of monthly sales charged back. |
| `chargeback_rate_90d` | Same, baseline for trend. |
| `chargeback_trend_ratio` | Computed as 30d / 90d. >1.0 means recent worse than baseline. |
| `visa_vamp_threshold` | Visa Acquirer Monitoring Program — 0.9% standard; 0.65% for high-risk MCCs. Caller must override for high-risk merchants. |
| `mastercard_cmp_threshold` | Mastercard Excessive Chargeback Program (formerly CMP) — 1.5%. |

Triggers:

| Condition | Level |
|---|---|
| `rate_30d ≥ visa_vamp_threshold` | ALARM |
| `rate_30d ≥ mastercard_cmp_threshold` | ALARM |
| `rate_30d ≥ 0.80 × visa_vamp_threshold` AND trend not improving | WARNING |
| `trend_ratio ≥ 2.0` | ALARM (rapid deterioration) |
| `trend_ratio ≥ 1.5` | WARNING |

Rationale: the 80%-of-threshold WARNING band gives a one-month buffer before the merchant trips network monitoring. Trend ALARM at 2.0x catches the rapid-deterioration case where the absolute rate is still under threshold but is doubling month-over-month — a merchant goes from 0.4% to 0.8% (still under VAMP) but at this rate will trip in 30 days.

### 2. Refund signals

Refunds are a leading indicator of chargebacks by 30-90 days. Customers complain first, request refund; if the merchant runs out of cash to honor refunds, the customer goes to their card network and the chargeback hits.

| Signal | Source / rationale |
|---|---|
| `refund_rate_30d` | Processor-internal. Fraction of transactions refunded. |
| `refund_rate_90d` | Baseline. |
| `refund_trend_ratio` | 30d / 90d. |

Triggers:

| Condition | Level |
|---|---|
| `rate_30d > 0.25` | ALARM |
| `rate_30d > 0.15` | WARNING |
| `trend_ratio > 1.5` | WARNING |

Rationale on absolute thresholds: industry-norm baselines vary widely — apparel sees 20%+ baseline returns and is fine; SaaS refunds above 5% are unusual. The 15% / 25% bands are operational rules of thumb that fire across most merchant categories. **For category-tuned bands, the caller should pre-filter or override.** A future enhancement is per-MCC baseline tables.

### 3. Fulfillment signals

The single most predictive operational signal. Failing merchants typically stop shipping weeks before they admit cash distress — they delay to conserve cash, hope the next funding round closes, and pile up unshipped orders. This is the canary that the structural credit model cannot see at all.

| Signal | Source / rationale |
|---|---|
| `avg_days_to_fulfill_30d` | Order-management system. Days from charge to ship-confirm. |
| `avg_days_to_fulfill_90d` | Baseline for trend. |
| `pct_orders_late_30d` | Fraction of orders past promised ship date. |
| `pct_orders_undelivered_30d` | Fraction never shipped within window. |

Thresholds depend on merchant_type — a custom furniture maker that takes 90 days is normal; a standard e-com merchant that takes 7 days is in trouble.

| Merchant type | days warn | days alarm | Other |
|---|---|---|---|
| `standard_ecom` | > 7 | > 14 | — |
| `custom_order` | > 90 | > 120 | — |
| `gift_card_heavy` | > 7 | > 14 | (treats like e-com on redemption) |
| `subscription_annual` | n/a | n/a | `pct_undelivered > 0.02` WARN, `> 0.05` ALARM |
| `preorder` | n/a | n/a | absolute days expected long; only trend matters |
| `travel_events` | n/a | n/a | absolute days expected long; only trend matters |

Trend deterioration applies to all merchant types: `trend_ratio > 1.5` → WARNING regardless of category. A custom-order merchant whose fulfillment goes from 60 days to 95 days is still under the alarm threshold but is sliding visibly.

`pct_orders_late_30d > 0.20` fires a separate WARNING. Late-but-shipped is less severe than undelivered, but >20% of orders missing their promised date is operationally noisy and tends to drive complaint volume.

### 4. Customer complaint signals

External-facing complaint signals. All inputs are optional and require third-party data:

| Signal | Source / rationale |
|---|---|
| `bbb_complaints_30d` | BBB consumer complaint count for the last 30 days. Useful for US consumer-facing merchants; noisy for B2B and non-US. |
| `bbb_complaints_90d` | Baseline for trend. |
| `bbb_rating` | BBB letter grade A+ through F. |
| `social_complaint_volume_index` | Caller-supplied 0-100 measure from a brand-monitoring service (Brandwatch, Talkwalker, ZeroFox). Compares current social-media complaint volume to merchant's own baseline. |
| `chargeback_to_complaint_ratio` | chargebacks_30d / complaints_30d. High ratio means customers are going direct to the network. |

Triggers (complaint trend uses per-month rate: `(complaints_30d) / (complaints_90d / 3)`):

| Condition | Level |
|---|---|
| `complaint_trend > 3.0` | ALARM |
| `complaint_trend > 2.0` | WARNING |
| `bbb_rating` worse than D | ALARM |
| `bbb_rating` worse than B | WARNING |
| `chargeback_to_complaint_ratio > 0.5` | WARNING |
| `social_complaint_volume_index > 90` | ALARM |
| `social_complaint_volume_index > 70` | WARNING |

Rationale on `chargeback_to_complaint_ratio`: the natural workflow is customer-complaint → merchant-resolution → no-chargeback. A high ratio of chargebacks per complaint means customers are skipping the merchant entirely. That can be because the merchant is unresponsive (operational distress), or because the merchant has explicitly stopped honoring refunds (cash distress), or because the merchant's customer-service line is dark (the merchant is dead). All three are bad signs and they all show up in this ratio.

Rationale on `social_complaint_volume_index`: a brand-monitoring service produces this number by comparing current social-media complaint mentions to the merchant's own historical baseline. We do not try to compute it from raw social data inside this skill — the data plumbing, NLP, and brand-recognition layers are out of scope. The skill takes the index as an input.

### 5. Network compliance proximity

How close is the merchant to being terminated by the card networks. Enrollment in a monitoring program is essentially a death sentence — most enrolled merchants do not exit.

| Signal | Source / rationale |
|---|---|
| `visa_vamp_excess_months_12mo` | Number of last-12 months above Visa VAMP threshold. |
| `mastercard_cmp_excess_months_12mo` | Same for Mastercard CMP. |
| `merchant_monitoring_program_enrolled` | Has the merchant been formally placed in a network remediation / monitoring program. |

Triggers:

| Condition | Level |
|---|---|
| `merchant_monitoring_program_enrolled` | ALARM |
| `visa_vamp_excess_months > 3` or `mc_cmp_excess_months > 3` | ALARM |
| `visa_vamp_excess_months > 0` or `mc_cmp_excess_months > 0` | WARNING |

Rationale on enrollment-as-ALARM: Visa and Mastercard place merchants in monitoring programs when they sustain excessive chargeback rates over multiple consecutive months. The program imposes fines, requires a written remediation plan, and ramps up scrutiny. Exit requires sustained below-threshold performance — many enrolled merchants never exit and are eventually terminated. For a processor, an enrolled merchant is an immediate red flag regardless of any other signal.

## Severity scaling: WARNING vs ALARM

The skill grades each individual signal as `OK`, `WARNING`, or `ALARM`. The aggregation rule across all signals determines the overall flag:

| Condition | Overall flag |
|---|---|
| 0 ALARMS, 0 WARNINGS | GREEN |
| 0 ALARMS, 1-3 WARNINGS | AMBER |
| 0 ALARMS, 4+ WARNINGS | RED |
| 1+ ALARMS | RED (always) |

A single ALARM is enough to flip the merchant to RED. The reasoning: ALARMS are individually severe (above a network compliance threshold, fulfillment past the alarm band, monitoring program enrollment) — none of them should be allowed to hide inside a friendly aggregation rule.

Multiple WARNINGS aggregate to RED at 4+. The threshold is chosen so that a few isolated WARNINGS (refund trend a bit elevated, complaints a bit elevated, fulfillment slightly slow) keeps the merchant in AMBER for monitoring without panicking; but a pattern of WARNINGS across categories — which is what operational distress actually looks like before it becomes ALARM-grade — escalates to RED.

GREEN is reserved for genuinely clean merchants. A WARNING anywhere takes the merchant out of GREEN. This is intentional: GREEN should mean "nothing concerning."

## Integration with the credit adapter

The processor credit adapter in `../processor_credit_risk/processor_risk.py` already has a tiny chargeback-rate hook in its inputs (chargeback_rate_30d, chargeback_rate_90d, chargeback_threshold_visa_vamp). That hook is a strict subset of this skill's chargeback category. The fuller integration is via `overlay_on_credit_flag`:

```python
from operational_signals import evaluate, overlay_on_credit_flag

op_output = evaluate(operational_inputs)

# Later, from the processor credit adapter:
credit_output = assess(processor_credit_inputs)   # returns flag GREEN/AMBER/RED
combined_flag = overlay_on_credit_flag(credit_output.flag, op_output)
```

The overlay returns the **worse of the two** flags. Specifically:

- credit GREEN + operational RED → **RED** (operational concern overrides clean financials)
- credit RED + operational GREEN → **RED** (credit concern unchanged by clean operations)
- credit AMBER + operational AMBER → AMBER

The overlay is intentionally one-directional: operational signals can only **downgrade** a credit flag, never upgrade. A merchant with poor structural credit metrics does not become safe because customers haven't complained yet — the financial signal has its own information content that operational data cannot refute. Conversely, a merchant with pristine financials but a fulfillment collapse should be downgraded immediately, because operational distress leads financial distress.

A processor adapter using this overlay should report both flags AND the combined flag in its output, so the reviewer can see which layer was the binding constraint.

## How to invoke

```python
from operational_signals import (
    MerchantOperationalInputs,
    ChargebackSignals,
    RefundSignals,
    FulfillmentSignals,
    ComplaintSignals,
    NetworkComplianceSignals,
    evaluate,
    format_report,
    overlay_on_credit_flag,
)

inputs = MerchantOperationalInputs(
    merchant_id="ACME-001",
    merchant_type="custom_order",
    chargeback=ChargebackSignals(
        chargeback_rate_30d=0.012,
        chargeback_rate_90d=0.008,
        visa_vamp_threshold=0.009,        # use 0.0065 for high-risk MCCs
        mastercard_cmp_threshold=0.015,
    ),
    refund=RefundSignals(
        refund_rate_30d=0.18,
        refund_rate_90d=0.10,
    ),
    fulfillment=FulfillmentSignals(
        avg_days_to_fulfill_30d=95.0,
        avg_days_to_fulfill_90d=70.0,
        pct_orders_late_30d=0.25,
        pct_orders_undelivered_30d=0.04,
    ),
    complaints=ComplaintSignals(
        bbb_complaints_30d=22,
        bbb_complaints_90d=30,            # per-month: 22 vs 10
        bbb_rating="C-",
        social_complaint_volume_index=75.0,
        chargeback_to_complaint_ratio=0.40,
    ),
    network_compliance=NetworkComplianceSignals(
        visa_vamp_excess_months_12mo=2,
        mastercard_cmp_excess_months_12mo=0,
        merchant_monitoring_program_enrolled=False,
    ),
)
output = evaluate(inputs)
print(format_report(output))

# Optional: combine with financial credit flag from processor adapter
combined = overlay_on_credit_flag(credit_flag="GREEN", operational_output=output)
print(f"Combined flag: {combined}")
```

Every field on the dataclasses is optional except `merchant_id` and `merchant_type`. A caller that only has chargeback and refund data can pass exactly that and the other categories will be reported as "no inputs supplied; skipped." This is the expected mode of partial observability.

## Pitfalls and what NOT to do

- **Don't use this skill for credit math.** It does not compute PD, expected loss, or reserve adequacy. For that, use `../processor_credit_risk/` (which calls into `../merton_distance_to_default/`). This skill is faster-moving than the credit math and answers a different question.
- **Don't trust BBB complaint counts uncritically.** BBB data is noisy: review-bombing campaigns inflate counts, B2B merchants don't appear at all, non-US merchants have sparse coverage. Treat BBB as one signal among several, not as ground truth. The chargeback_to_complaint_ratio derived from BBB counts is similarly noisy.
- **Don't compute the social_complaint_volume_index from raw social data inside this skill.** The skill takes the index as a number; producing it requires a brand-monitoring service (NLP, brand-recognition, baseline calibration), which is out of scope here. If a caller has no brand monitoring, leave the input as None — the signal will be skipped cleanly, not zero-valued.
- **Don't apply absolute fulfillment thresholds to merchant types that ship long by design.** Travel/events merchants legitimately don't ship for months; preorder/crowdfund merchants legitimately ship in 6-12 months. The skill auto-suppresses absolute fulfillment alarms for these types and falls back to trend-only. Caller should not override the merchant_type to make these signals fire.
- **Don't tune visa_vamp_threshold downward to make a merchant look safer.** The Visa VAMP threshold for high-risk MCCs is 0.65%, lower than the 0.9% default — caller MUST override to 0.0065 for adult, MLM, nutraceuticals, etc. Failing to override means the skill silently uses the standard threshold and underweights chargeback risk for the highest-risk merchant categories.
- **Don't treat operational AMBER as a recovery signal.** Operational signals fire BEFORE financial distress, sometimes by months. A merchant that trips AMBER and then recovers is the false-positive case; a merchant that trips AMBER and then trips RED 60 days later is the true-positive case. There is no clean way to distinguish ex ante. Treat AMBER as a watch-list trigger, not a decision-grade signal. Decision-grade is RED, or AMBER persisting across multiple monitoring cycles.
- **Don't compose this skill with credit math by averaging flags or PDs.** The overlay function returns worst-of, not a blended score. Operational and structural credit signals are answering different questions on different timescales; averaging them would smudge that distinction. Worst-of preserves both layers' veto power.
- **Don't expect this skill to replace human review on edge cases.** A merchant that just changed product mix will look operationally noisy (refund rates spike because returns policies need to be reset, fulfillment lags because warehouses are reorganizing) without being in actual distress. The skill cannot tell those cases apart from real failure. Surface the signals; let an analyst judge.

## Cross-references

- **Financial credit math** — `../processor_credit_risk/SKILL.md` (chargeback-driven expected loss, reserve adequacy, GREEN/AMBER/RED financial flag). Use this skill's `overlay_on_credit_flag` to combine the two.
- **Underlying structural credit models** — `../merton_distance_to_default/SKILL.md` (Merton DD, CreditGrades, Hybrid PD, Liquidity DD). This skill does not call any of them; mentioned here for completeness so a reviewer knows where the credit layer's machinery lives.
- **Card-network rules** — Visa VAMP / Mastercard ECP (formerly CMP) program documentation. Thresholds in this skill default to the public-facing standards; real-world thresholds for a specific processor or acquirer may differ slightly under negotiated terms. Document any overrides.
- **Discussed but not yet built**:
  - **Per-MCC refund/chargeback baselines.** Replace the global 15% / 25% / 0.9% bands with MCC-specific calibrated baselines. Useful for apparel (high baseline returns) vs SaaS (low baseline returns) vs travel (different chargeback rule set).
  - **Time-series scoring.** Currently the skill scores a single point in time. A time-series mode that tracks how many consecutive monitoring cycles the merchant has been AMBER or worse would distinguish recoverable AMBERs from persistent ones.
  - **Trade-shipped / shipping-data feed integration.** Today fulfillment metrics are caller-supplied. A direct integration with shipping-data feeds (ShipStation, EasyPost, ParcelLab, FedEx/UPS APIs) would automate the canary.
  - **Adverse-media / regulatory feeds.** Lawsuit filings, state AG actions, FTC consent decrees — all are operational distress signals at the legal/regulatory edge. Out of scope for this skill but a logical sixth category.
