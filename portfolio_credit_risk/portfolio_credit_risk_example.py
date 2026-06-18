"""End-to-end demo for portfolio_credit_risk.

Three cases:
  1. Small uniform portfolio (10 merchants, similar size, market correlation
     only) — sanity check vs. analytical single-factor Vasicek.
  2. Concentration stress — replace one merchant with a $20M position to
     show how concentration drives VaR and largest_contributors_to_var.
  3. Zero-correlation vs. high-correlation — same portfolio under rho=0 and
     rho=0.6 to demonstrate diversification benefit collapse.

Run from this directory:
    python portfolio_credit_risk_example.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from portfolio_credit_risk import (
    MerchantPosition,
    PortfolioRiskInputs,
    analytical_var_single_factor,
    format_report,
    simulate_portfolio_loss,
)


def _make_uniform_portfolio() -> list:
    """10 merchants, $1M-$2M each, mid-range PDs, market loading 0.30."""
    rows = [
        ("merch_a_saas",     0.015, 1_200_000, 0.85, 0.20),
        ("merch_b_ecom",     0.025, 1_800_000, 0.80, 0.18),
        ("merch_c_travel",   0.060, 2_000_000, 0.90, 0.15),
        ("merch_d_subbox",   0.035, 1_100_000, 0.85, 0.20),
        ("merch_e_custom",   0.040, 1_500_000, 0.88, 0.18),
        ("merch_f_marketpl", 0.020, 1_700_000, 0.78, 0.22),
        ("merch_g_dtc",      0.030, 1_300_000, 0.82, 0.20),
        ("merch_h_events",   0.080, 1_400_000, 0.92, 0.12),
        ("merch_i_app",      0.018, 1_600_000, 0.80, 0.20),
        ("merch_j_giftcard", 0.045, 1_500_000, 0.88, 0.16),
    ]
    return [
        MerchantPosition(
            merchant_id=mid,
            pd_horizon=pd,
            exposure=ex,
            lgd_mean=lgd_mean,
            lgd_std=lgd_std,
            correlation_factor_loadings={"market": 0.30},
        )
        for (mid, pd, ex, lgd_mean, lgd_std) in rows
    ]


def case_1_uniform_portfolio() -> None:
    print("=" * 78)
    print("CASE 1: Small uniform portfolio (10 merchants, market rho=0.30)")
    print("=" * 78)
    positions = _make_uniform_portfolio()
    inputs = PortfolioRiskInputs(
        positions=positions,
        reserve_pool=500_000,
        confidence_levels=[0.95, 0.99, 0.999],
        n_simulations=50_000,
        random_seed=42,
        horizon_label="Uniform book (T = 1y, market rho)",
    )
    output = simulate_portfolio_loss(inputs)
    print(format_report(output))

    print()
    print("Cross-check: analytical single-factor Vasicek vs. Monte Carlo")
    print("-" * 60)
    for q in (0.95, 0.99, 0.999):
        analytical = analytical_var_single_factor(inputs, confidence=q)
        mc = output.var_by_confidence[q]
        if analytical > 0:
            ratio = mc / analytical
            print(
                f"  q={q*100:>5.1f}%   "
                f"analytical Vasicek=${analytical:>12,.0f}   "
                f"MC=${mc:>12,.0f}   ratio MC/analytical={ratio:.2f}"
            )
        else:
            print(f"  q={q*100:>5.1f}%   analytical=0; skipping ratio")
    print()


def case_1b_large_uniform_asrf_check() -> None:
    """ASRF (analytical Vasicek) assumes infinite granularity; on 10-name
    portfolios it materially under-states VaR vs. MC. To verify the formula
    is implemented correctly, replicate the 10-name portfolio 20x into a
    200-name fine-grained book and check the agreement again.
    """
    print("=" * 78)
    print("CASE 1b: ASRF analytical vs. MC on a fine-grained 200-merchant book")
    print("=" * 78)
    base = _make_uniform_portfolio()
    big_positions = []
    for k in range(20):
        for p in base:
            big_positions.append(
                MerchantPosition(
                    merchant_id=f"{p.merchant_id}_{k:02d}",
                    pd_horizon=p.pd_horizon,
                    exposure=p.exposure / 20.0,  # keep total exposure same
                    lgd_mean=p.lgd_mean,
                    lgd_std=p.lgd_std,
                    correlation_factor_loadings=dict(p.correlation_factor_loadings),
                )
            )
    inputs = PortfolioRiskInputs(
        positions=big_positions,
        reserve_pool=500_000,
        confidence_levels=[0.95, 0.99, 0.999],
        n_simulations=50_000,
        random_seed=42,
        horizon_label="200-merchant fine-grained book",
    )
    output = simulate_portfolio_loss(inputs)
    print(
        f"  n_merchants={output.n_merchants}, total exposure={output.total_exposure:,.0f}"
    )
    for q in (0.95, 0.99, 0.999):
        analytical = analytical_var_single_factor(inputs, confidence=q)
        mc = output.var_by_confidence[q]
        if analytical > 0:
            ratio = mc / analytical
            print(
                f"  q={q*100:>5.1f}%   "
                f"analytical Vasicek=${analytical:>12,.0f}   "
                f"MC=${mc:>12,.0f}   ratio MC/analytical={ratio:.2f}"
            )
    print(
        "  Expected: ratio approaches 1.0x as granularity rises (ASRF asymptote)."
    )
    print()


def case_2_concentration_stress() -> None:
    print("=" * 78)
    print("CASE 2: Concentration stress (one $20M merchant + 9 small ones)")
    print("=" * 78)
    positions = _make_uniform_portfolio()
    # replace the largest into a concentration
    positions[2] = MerchantPosition(
        merchant_id="merch_c_travel_BIG",
        pd_horizon=0.060,
        exposure=20_000_000,
        lgd_mean=0.90,
        lgd_std=0.15,
        correlation_factor_loadings={"market": 0.30},
    )

    inputs = PortfolioRiskInputs(
        positions=positions,
        reserve_pool=500_000,
        confidence_levels=[0.95, 0.99, 0.999],
        n_simulations=50_000,
        random_seed=42,
        horizon_label="Concentrated book ($20M anchor + 9 small)",
    )
    output = simulate_portfolio_loss(inputs)
    print(format_report(output))
    print()

    # contrast: same total $ exposure spread evenly across 10 merchants
    total_exposure = sum(p.exposure for p in positions)
    per_merchant = total_exposure / len(positions)
    even_positions = []
    for p in positions:
        even_positions.append(
            MerchantPosition(
                merchant_id=p.merchant_id + "_EVEN",
                pd_horizon=p.pd_horizon,
                exposure=per_merchant,
                lgd_mean=p.lgd_mean,
                lgd_std=p.lgd_std,
                correlation_factor_loadings=dict(p.correlation_factor_loadings),
            )
        )
    even_inputs = PortfolioRiskInputs(
        positions=even_positions,
        reserve_pool=500_000,
        confidence_levels=[0.95, 0.99, 0.999],
        n_simulations=50_000,
        random_seed=42,
        horizon_label="Same $ exposure, spread evenly",
    )
    even_output = simulate_portfolio_loss(even_inputs)

    print("Concentration vs. even-spread comparison (same total exposure):")
    print("-" * 60)
    print(
        f"  Concentrated VaR_99:       ${output.var_by_confidence[0.99]:>14,.0f}"
    )
    print(
        f"  Even-spread VaR_99:        ${even_output.var_by_confidence[0.99]:>14,.0f}"
    )
    print(
        f"  Concentrated CVaR_99:      ${output.cvar_by_confidence[0.99]:>14,.0f}"
    )
    print(
        f"  Even-spread CVaR_99:       ${even_output.cvar_by_confidence[0.99]:>14,.0f}"
    )
    print(
        "  Same expected loss across the two (same PDs, same total exposure),\n"
        "  but concentration drives a meaningfully higher tail."
    )
    print()


def case_3_correlation_collapse() -> None:
    print("=" * 78)
    print("CASE 3: Diversification benefit — low vs. high correlation")
    print("=" * 78)
    base = _make_uniform_portfolio()

    low_corr_positions = [
        MerchantPosition(
            merchant_id=p.merchant_id,
            pd_horizon=p.pd_horizon,
            exposure=p.exposure,
            lgd_mean=p.lgd_mean,
            lgd_std=p.lgd_std,
            correlation_factor_loadings={"market": 0.10},
        )
        for p in base
    ]
    high_corr_positions = [
        MerchantPosition(
            merchant_id=p.merchant_id,
            pd_horizon=p.pd_horizon,
            exposure=p.exposure,
            lgd_mean=p.lgd_mean,
            lgd_std=p.lgd_std,
            correlation_factor_loadings={"market": 0.60},
        )
        for p in base
    ]

    low_out = simulate_portfolio_loss(PortfolioRiskInputs(
        positions=low_corr_positions,
        reserve_pool=500_000,
        n_simulations=50_000,
        random_seed=42,
        horizon_label="Low correlation (rho=0.10)",
    ))
    high_out = simulate_portfolio_loss(PortfolioRiskInputs(
        positions=high_corr_positions,
        reserve_pool=500_000,
        n_simulations=50_000,
        random_seed=42,
        horizon_label="High correlation (rho=0.60)",
    ))

    print(f"{'metric':<28} {'low rho=0.10':>18} {'high rho=0.60':>18}")
    print("-" * 70)
    print(
        f"{'Expected loss':<28} "
        f"${low_out.expected_loss:>17,.0f} ${high_out.expected_loss:>17,.0f}"
    )
    print(
        f"{'Loss std':<28} "
        f"${low_out.loss_std:>17,.0f} ${high_out.loss_std:>17,.0f}"
    )
    print(
        f"{'VaR_95':<28} "
        f"${low_out.var_by_confidence[0.95]:>17,.0f} "
        f"${high_out.var_by_confidence[0.95]:>17,.0f}"
    )
    print(
        f"{'VaR_99':<28} "
        f"${low_out.var_by_confidence[0.99]:>17,.0f} "
        f"${high_out.var_by_confidence[0.99]:>17,.0f}"
    )
    print(
        f"{'VaR_999':<28} "
        f"${low_out.var_by_confidence[0.999]:>17,.0f} "
        f"${high_out.var_by_confidence[0.999]:>17,.0f}"
    )
    print(
        f"{'CVaR_99':<28} "
        f"${low_out.cvar_by_confidence[0.99]:>17,.0f} "
        f"${high_out.cvar_by_confidence[0.99]:>17,.0f}"
    )
    print(
        f"{'Div benefit (indep-corr)@99':<28} "
        f"${low_out.diversification_benefit:>17,.0f} "
        f"${high_out.diversification_benefit:>17,.0f}"
    )
    print()
    print(
        "Expected loss is invariant to correlation; tail metrics (VaR, CVaR)\n"
        "balloon as rho rises because default events cluster."
    )
    print()


def main() -> None:
    case_1_uniform_portfolio()
    case_1b_large_uniform_asrf_check()
    case_2_concentration_stress()
    case_3_correlation_collapse()


if __name__ == "__main__":
    main()
