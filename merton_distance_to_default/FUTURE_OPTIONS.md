# Merton DD — Future enhancement options

**Status as of 2026-05-11: all six methods have been shipped to SKILL.md.** This document is preserved as the design rationale and worked-examples reference. See SKILL.md for the canonical implementations.

| Option | Status | SKILL.md section |
|---|---|---|
| Option 1 — Burn-adjusted barrier | Shipped 2026-05-11 | "Burn-adjusted default barrier" |
| Option 2 — Liquidity DD | Shipped 2026-05-11 | "Liquidity DD: runway-based parallel signal" |
| Option 3 — Hybrid PD | Shipped 2026-05-10 | "Low-leverage edge case: Hybrid PD" |
| Option 4 — Capitalized op losses | Shipped 2026-05-11 | "Sensitivity-only: capitalized operating losses" |
| Option 5 — V-X equity drawdown | **Removed 2026-05-11** — not relevant to credit-risk focus; equity-drawdown PD is not a credit measure | — |
| Option 6 — CreditGrades | Shipped 2026-05-11 | "CreditGrades: first-passage PD with stochastic default barrier" |

The standard Merton model gives misleadingly benign signals for cash-burning, low-debt firms (LFMD is the canonical example: DD = 10.15 even with continuing-ops loss of −$10M, because debt is only $6.3M against $191M equity). The five options below are alternatives or complements; the SKILL.md sections discuss which to use together.

---

## Option 1 — Burn-adjusted default barrier

**Idea**: Expand the default point F to include forward operating cash needs over horizon T, not just contractual debt service.

```
F' = STD + 0.5·LTD
   + max(0, -FCF_TTM × T)
   + lease_obligations_due_in_T
   + preferred_dividends_due_in_T
   + other_contractual_commitments_in_T
```

**LFMD worked example**:
- Base F = $3.5M (KMV convention)
- Forward burn (TTM FCF = -$1.2M): add ~$1.2M
- Operating lease current portion: ~$3M
- Preferred dividends (Series A, 8.875%): ~$3.1M
- **F' = ~$10.8M**, recompute DD: 10.15 → ~7.5

On continuing-ops basis (burn ~$8M/yr):
- **F' = ~$17.5M**, DD ≈ 6.5

**Pros**: keeps the Merton framework intact, defensible as "we modeled the going-concern barrier rather than just the debt barrier." Easy to disclose.
**Cons**: still gives investment-grade DD for LFMD because the equity buffer is enormous. The model is mechanically coherent but practically not very informative for our case.
**When to use**: combine with hybrid PD; this is a refinement, not a replacement.

---

## Option 2 — Liquidity-only / runway DD (parallel signal)

**Idea**: Don't fix Merton — replace it for low-debt cases with a "cash runway distance" formulation. Default event becomes "cash balance hits zero" rather than "debt service missed."

```
DD_liq = (Cash − F_short_term_obligations) / (σ_burn × √T)
```

where `σ_burn` = volatility of TTM quarterly FCF (use last 8 quarters).

**LFMD worked example**:
- Cash = $36.8M (end-FY25, post-RexMD)
- F_short_term ≈ $0 (no near-term debt amort beyond lease current portion)
- σ_burn ≈ $4M/quarter × 2 = $8M annualized
- **DD_liq = 36.8 / 8 ≈ 4.6**

This is the "real" DD for LFMD — investment-grade-ish on liquidity, but for the right reason (cash on hand vs operating burn variability).

**Pros**: directly answers the question that matters for early-stage / unprofitable names. Easy to compute, no iterative solving needed.
**Cons**: not Merton; needs a separate methodology section. σ_burn estimation is noisy with 8 quarters.
**When to use**: print alongside hybrid PD as a *second* model for low-debt names. Don't replace the structural model — present both.

---

## Option 4 — Capitalize operating losses as quasi-debt

**Idea**: Treat persistent operating losses as an implicit liability. Capitalize -EBIT_TTM at some multiple (e.g., 5×) and add to F as a "going-concern obligation."

```
F'' = STD + 0.5·LTD + max(0, -EBIT_TTM × κ)
```

where κ ≈ 5 (rough discount factor; tunable).

**LFMD worked example**:
- Base F = $3.5M
- κ × |EBIT_TTM| = 5 × $7.7M = $38.5M
- **F'' = $42M**, DD recomputes to ~3.6 → BBB-equivalent

**Pros**: forces the model to acknowledge that an operating-loss machine has obligations beyond stated debt. Captures going-concern risk in a single number.
**Cons**: κ is arbitrary and political. Easy to manipulate. Hard to defend against the question "why 5× and not 3× or 10×?"
**When to use**: stress-test / sensitivity analysis only. Don't make this the headline number.

---

## Option 5 — Vassalou-Xing equity-volatility decomposition (REMOVED 2026-05-11)

Built 2026-05-11 and removed the same day. The method computes equity-drawdown probabilities (P[ΔS/S < −x]) under lognormal returns and was intended for low-debt cash-burning names where the realistic adverse outcome is a down-round, not bankruptcy. **Removed because it is not a credit measure** — it answers an equity-distribution question, and including it muddied the cross-model comparison with the actual credit PDs (Merton, Hybrid, CreditGrades). If equity-tail analysis is wanted in the future, build it as a separate skill rather than mixing it into the structural-credit family.

Design notes (for archive): formula was `P(ΔS/S < −x) = N((ln(1−x) + 0.5σ²T)/(σ√T))` with zero drift; default thresholds x ∈ {0.50, 0.70}; inputs were σ_E (252d realized) and T. Implementation lived in `equity_drawdown_pd(...)` in `run_all_methods.py` before deletion.

---

## Option 6 — CreditGrades (fat-tail / first-passage)

**Idea**: Extend Merton with (a) a *stochastic* default barrier — recovery rate ℓ is lognormally distributed, which fattens the left tail of barrier outcomes — and (b) *first-passage* default, where the firm defaults the first time assets cross the barrier any t ∈ [0, T], not only at maturity. Published as Finger et al. (2002), CreditGrades Technical Document, RiskMetrics Group. Calibrated against traded CDS spreads; produces a closed-form survival probability (no iterative solve).

Defaults: ℓ̄ = 0.50 (global mean recovery), λ = 0.30 (recovery vol).

**Hypothetical MidCo worked example**: market cap $5B, σ_E = 35%, total debt $2B (lev 40%).
- Merton DD = 5.75, PD ≈ 3 × 10⁻⁷%
- CG: σ_V = 0.292, d = 6.57, A_T = 0.418, PD ≈ 0.0017% (1.7 bps), DD_equiv = 4.14
- CG / Merton PD ratio ≈ 4,000× at this point. As σ_E rises to 50%, CG PD ≈ 0.062% vs Merton ≈ 0.0044% — the regime CG is designed to register.

**LFMD worked example**: same degeneracy as Merton — barrier ℓ̄ · D̄ = $3.25M is trivial against $191M market cap; PD rounds to zero. CG does not fix low-leverage cases; Hybrid PD does.

**Pros**: addresses the lognormal-thin-tail criticism that all the other 5 methods inherit; closed-form (fast); first-passage is more conservative and realistic for path-dependent default events; calibrated to CDS markets for names with liquid spreads.
**Cons**: still degenerate at zero debt (same wall the Merton family hits); the σ_V approximation is exact only in the limit (5–10% off full Merton solve at moderate leverage); risk-neutral, not physical; CDS-calibration benefit is unavailable for names without a CDS curve.
**When to use**: report alongside Merton DD as a fat-tail cross-check whenever leverage ≥ 10% (i.e., the Hybrid PD trigger does NOT fire). In the 10–20% gray zone, report Merton + Hybrid + CG and let the reader pick.

---

## Recommended sequencing (historical — all shipped 2026-05-11)

1. **Option 3 — Hybrid PD** (shipped 2026-05-10) — headline credit number for low-debt names.
2. **Option 2 — Liquidity DD** (shipped 2026-05-11) — parallel runway signal; recommended report-alongside for any Hybrid PD trigger fire.
3. **Option 1 — Burn-adjusted barrier** (shipped 2026-05-11) — refinement; trigger when leases/preferreds/burn > 25% of base D.
4. **Option 4 — Capitalized op losses** (shipped 2026-05-11) — sensitivity-only across κ ∈ {3, 5, 10}; never a single headline number.
5. **Option 6 — CreditGrades** (shipped 2026-05-11) — fat-tail / first-passage credit PD; report alongside Merton for any lev ≥ 10% name.

Option 5 (V-X equity drawdown) was built and then removed 2026-05-11 — it answered an equity-drawdown question, not a credit question, and was out of scope.

The five remaining methods complement each other. For a **low-debt cash-burner** (LFMD-style): Hybrid PD as credit headline, Liquidity DD for runway, Burn-adjusted DD as structural cross-check, and capitalized-loss sensitivity as a stress lens. For a **moderate-to-high-leverage** name (MidCo-style): Merton DD as primary + CreditGrades as fat-tail cross-check. Use the SKILL.md cross-references to navigate.
