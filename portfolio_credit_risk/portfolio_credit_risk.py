"""Portfolio-level credit risk for a payment-processor merchant book.

Extends the single-merchant expected-loss output of ../processor_credit_risk/
to a portfolio-level VaR / CVaR / reserve-shortfall view via:

  1. LGD as a Beta-distributed random variable (mean + std)
  2. Default correlation via a multi-factor Gaussian copula (Vasicek-style)
  3. Monte Carlo loss-distribution simulation
  4. Closed-form single-factor Vasicek VaR as an analytical cross-check

Single-merchant inputs (PD, exposure, LGD mean/std, factor loadings) are
caller-supplied; this module does NOT import the structural credit math —
it operates on already-computed PDs.

Public API:
    simulate_portfolio_loss(inputs) -> PortfolioRiskOutput
    analytical_var_single_factor(inputs, confidence=0.99) -> float
    format_report(output) -> str
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from scipy.stats import norm, beta as beta_dist


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclass
class MerchantPosition:
    """One merchant in the portfolio.

    pd_horizon: probability of default over the relevant exposure horizon
                (from the processor_credit_risk adapter or your own credit model)
    exposure: outstanding-orders $ exposure (the EAD)
    lgd_mean: expected loss given default as fraction (e.g., 0.85 = 85% loss
              after recoveries from reserve/clawback/etc.)
    lgd_std: stdev of LGD (LGD treated as Beta-distributed when > 0)
    correlation_factor_loadings: dict of {factor_name: loading} — exposure to
              systemic factors. If unspecified, defaults to {"market": 0.30}.
              Loadings should be in [0, 1]; sum of squares < 1.
    """
    merchant_id: str
    pd_horizon: float
    exposure: float
    lgd_mean: float = 0.85
    lgd_std: float = 0.20
    correlation_factor_loadings: dict = field(
        default_factory=lambda: {"market": 0.30}
    )


@dataclass
class PortfolioRiskInputs:
    positions: list  # list[MerchantPosition]
    reserve_pool: float
    confidence_levels: list = field(default_factory=lambda: [0.95, 0.99, 0.999])
    n_simulations: int = 50_000
    random_seed: int = 42
    horizon_label: str = ""


@dataclass
class PortfolioRiskOutput:
    n_merchants: int
    total_exposure: float
    reserve_pool: float
    expected_loss: float
    loss_std: float
    var_by_confidence: dict
    cvar_by_confidence: dict
    reserve_shortfall_99: float
    diversification_benefit: float
    largest_contributors_to_var: list
    simulation_summary: dict
    notes: list


# ---------------------------------------------------------------------------
# LGD: Beta calibration
# ---------------------------------------------------------------------------

def _beta_params_from_mean_std(
    mean: float, std: float
) -> Optional[tuple[float, float]]:
    """Calibrate Beta(alpha, beta) to a target (mean, std).

    Returns None if the requested std is infeasible for a Beta on [0, 1]
    with the given mean (i.e., std^2 >= mean * (1 - mean)). Caller should
    fall back to a point estimate at lgd_mean.
    """
    if mean <= 0.0 or mean >= 1.0 or std <= 0.0:
        return None
    max_var = mean * (1.0 - mean)
    var = std * std
    if var >= max_var:
        return None
    common = max_var / var - 1.0
    alpha = mean * common
    beta = (1.0 - mean) * common
    if alpha <= 0.0 or beta <= 0.0:
        return None
    return float(alpha), float(beta)


def _sample_lgd(
    rng: np.random.Generator,
    mean: float,
    std: float,
    n: int,
) -> np.ndarray:
    """Sample n LGD draws from Beta(mean, std), or return a constant array
    if the Beta calibration is infeasible (degenerate to point estimate).
    """
    if n <= 0:
        return np.empty(0, dtype=float)
    params = _beta_params_from_mean_std(mean, std)
    if params is None:
        return np.full(n, float(np.clip(mean, 0.0, 1.0)))
    alpha, beta = params
    return rng.beta(alpha, beta, size=n)


# ---------------------------------------------------------------------------
# Factor-loading utilities
# ---------------------------------------------------------------------------

def _collect_factors(positions: list) -> list:
    """Stable ordering of all factor names referenced by any position."""
    seen: dict = {}
    for p in positions:
        for f in p.correlation_factor_loadings.keys():
            if f not in seen:
                seen[f] = None
    return list(seen.keys())


def _build_loading_matrix(
    positions: list, factors: list
) -> tuple[np.ndarray, np.ndarray]:
    """Return (A, idio_w) where A is (n_positions, n_factors) factor loadings
    and idio_w is (n_positions,) idiosyncratic weights such that
    Z_i = sum_f A[i,f] * M_f + idio_w[i] * eps_i  is unit-variance.

    Clamps sum_f A[i,f]^2 to <= 0.9999 to keep idio variance positive.
    """
    n = len(positions)
    k = len(factors)
    A = np.zeros((n, k), dtype=float)
    f_index = {f: j for j, f in enumerate(factors)}
    for i, p in enumerate(positions):
        for f, load in p.correlation_factor_loadings.items():
            A[i, f_index[f]] = float(load)
    ss = np.sum(A * A, axis=1)
    # Numerical guard: if total systemic variance >= 1, shrink loadings.
    over = ss >= 1.0
    if np.any(over):
        scale = np.where(over, np.sqrt(0.9999 / np.maximum(ss, 1e-12)), 1.0)
        A = A * scale[:, None]
        ss = np.sum(A * A, axis=1)
    idio_w = np.sqrt(np.clip(1.0 - ss, 0.0, 1.0))
    return A, idio_w


# ---------------------------------------------------------------------------
# Monte Carlo simulation
# ---------------------------------------------------------------------------

def _simulate_loss_distribution(
    positions: list,
    n_simulations: int,
    random_seed: int,
    zero_correlation: bool = False,
) -> np.ndarray:
    """Return an array of portfolio losses, one entry per simulation."""
    n = len(positions)
    if n == 0:
        return np.zeros(n_simulations, dtype=float)

    rng = np.random.default_rng(random_seed)

    pd_vec = np.array([p.pd_horizon for p in positions], dtype=float)
    pd_vec = np.clip(pd_vec, 1e-12, 1.0 - 1e-12)
    thresholds = norm.ppf(pd_vec)  # default if Z_i < threshold_i
    exposures = np.array([p.exposure for p in positions], dtype=float)
    lgd_means = np.array([p.lgd_mean for p in positions], dtype=float)
    lgd_stds = np.array([p.lgd_std for p in positions], dtype=float)

    if zero_correlation:
        # Pure idiosyncratic — Z_i ~ N(0,1) independently.
        Z = rng.standard_normal(size=(n_simulations, n))
    else:
        factors = _collect_factors(positions)
        A, idio_w = _build_loading_matrix(positions, factors)
        k = len(factors)
        if k > 0:
            M = rng.standard_normal(size=(n_simulations, k))
            systemic = M @ A.T  # (n_simulations, n)
        else:
            systemic = np.zeros((n_simulations, n))
        eps = rng.standard_normal(size=(n_simulations, n))
        Z = systemic + idio_w[None, :] * eps

    defaults = Z < thresholds[None, :]

    # LGD sample per position, broadcast across sims via per-merchant draws
    # (defaults are sparse — sampling LGDs only when defaulted saves time).
    losses = np.zeros((n_simulations, n), dtype=float)
    for i in range(n):
        idx = np.where(defaults[:, i])[0]
        if idx.size == 0:
            continue
        lgd_draws = _sample_lgd(rng, lgd_means[i], lgd_stds[i], idx.size)
        losses[idx, i] = exposures[i] * lgd_draws
    return losses.sum(axis=1)


def _var_cvar(losses: np.ndarray, q: float) -> tuple[float, float]:
    """Quantile-based VaR_q and CVaR_q (expected loss given loss >= VaR_q)."""
    if losses.size == 0:
        return 0.0, 0.0
    var = float(np.quantile(losses, q))
    tail = losses[losses >= var]
    if tail.size == 0:
        cvar = var
    else:
        cvar = float(tail.mean())
    return var, cvar


# ---------------------------------------------------------------------------
# Contributors to VaR
# ---------------------------------------------------------------------------

def _conditional_pd_at_quantile(
    pd_i: float, loading_sq: float, q: float
) -> float:
    """Vasicek conditional PD given the systemic factor at the (1-q) tail.

    p_c = Phi( (Phi^{-1}(p_i) - sqrt(rho) * Phi^{-1}(1-q)) / sqrt(1 - rho) )
    where rho is total systemic variance (sum of squared factor loadings).
    """
    pd_i = float(np.clip(pd_i, 1e-12, 1.0 - 1e-12))
    rho = float(np.clip(loading_sq, 0.0, 0.9999))
    num = norm.ppf(pd_i) - np.sqrt(rho) * norm.ppf(1.0 - q)
    den = np.sqrt(max(1.0 - rho, 1e-12))
    return float(norm.cdf(num / den))


def _largest_contributors(
    positions: list, q: float, top_n: int = 10
) -> list:
    """Approximate marginal contribution to VaR_q:
    rank by exposure_i * lgd_mean_i * conditional_PD_i_at_q.
    """
    rows: list = []
    for p in positions:
        loading_sq = float(
            sum(load * load for load in p.correlation_factor_loadings.values())
        )
        p_c = _conditional_pd_at_quantile(p.pd_horizon, loading_sq, q)
        contrib = p.exposure * p.lgd_mean * p_c
        rows.append({
            "merchant_id": p.merchant_id,
            "exposure": float(p.exposure),
            "pd_horizon": float(p.pd_horizon),
            "lgd_mean": float(p.lgd_mean),
            "systemic_rho": float(loading_sq),
            "conditional_pd_at_q": p_c,
            "expected_contribution_at_q": float(contrib),
        })
    rows.sort(key=lambda r: r["expected_contribution_at_q"], reverse=True)
    return rows[:top_n]


# ---------------------------------------------------------------------------
# Analytical single-factor Vasicek
# ---------------------------------------------------------------------------

def analytical_var_single_factor(
    inputs: PortfolioRiskInputs, confidence: float = 0.99
) -> float:
    """Closed-form Vasicek VaR using each merchant's effective single-factor rho.

    For position i with total systemic variance rho_i = sum_f a_{i,f}^2:
        p_c_i(q) = Phi( (Phi^{-1}(p_i) - sqrt(rho_i) * Phi^{-1}(1-q)) /
                        sqrt(1 - rho_i) )
        VaR_q  ~= sum_i exposure_i * lgd_mean_i * p_c_i(q)

    This is exact in the asymptotic single-factor model with infinite fine-
    grained positions and uniform correlation; it is an approximation for
    finite, concentrated portfolios and serves as a sanity check on MC.
    """
    total = 0.0
    for p in inputs.positions:
        loading_sq = float(
            sum(load * load for load in p.correlation_factor_loadings.values())
        )
        p_c = _conditional_pd_at_quantile(p.pd_horizon, loading_sq, confidence)
        total += p.exposure * p.lgd_mean * p_c
    return float(total)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def simulate_portfolio_loss(
    inputs: PortfolioRiskInputs,
) -> PortfolioRiskOutput:
    """Run the Monte Carlo and assemble the portfolio risk output."""
    positions = list(inputs.positions)
    n = len(positions)
    notes: list = []

    if n == 0:
        return PortfolioRiskOutput(
            n_merchants=0,
            total_exposure=0.0,
            reserve_pool=float(inputs.reserve_pool),
            expected_loss=0.0,
            loss_std=0.0,
            var_by_confidence={q: 0.0 for q in inputs.confidence_levels},
            cvar_by_confidence={q: 0.0 for q in inputs.confidence_levels},
            reserve_shortfall_99=0.0,
            diversification_benefit=0.0,
            largest_contributors_to_var=[],
            simulation_summary={"n_simulations": 0, "n_merchants": 0},
            notes=["empty portfolio"],
        )

    total_exposure = float(sum(p.exposure for p in positions))

    # -- correlated Monte Carlo
    losses = _simulate_loss_distribution(
        positions,
        inputs.n_simulations,
        inputs.random_seed,
        zero_correlation=False,
    )
    expected_loss = float(losses.mean())
    loss_std = float(losses.std(ddof=1)) if losses.size > 1 else 0.0

    var_by_q: dict = {}
    cvar_by_q: dict = {}
    for q in inputs.confidence_levels:
        v, c = _var_cvar(losses, q)
        var_by_q[q] = v
        cvar_by_q[q] = c

    # -- independent MC for diversification benefit
    indep_losses = _simulate_loss_distribution(
        positions,
        inputs.n_simulations,
        inputs.random_seed + 1,  # decorrelate the seed for the independent run
        zero_correlation=True,
    )
    indep_var_99, _ = _var_cvar(indep_losses, 0.99)
    correlated_var_99 = var_by_q.get(0.99) or _var_cvar(losses, 0.99)[0]
    # canonical definition: independent - correlated; positive = correlation cost
    diversification_benefit = float(indep_var_99 - correlated_var_99)

    # -- reserve shortfall at the 99% level
    reserve_pool = float(inputs.reserve_pool)
    reserve_shortfall_99 = float(max(0.0, correlated_var_99 - reserve_pool))

    # -- top contributors at the 99% level
    largest = _largest_contributors(positions, 0.99, top_n=10)

    # -- simulation summary
    sim_summary = {
        "n_simulations": int(inputs.n_simulations),
        "n_merchants": n,
        "horizon_label": inputs.horizon_label,
        "random_seed": int(inputs.random_seed),
        "independent_var_99": float(indep_var_99),
        "correlated_var_99": float(correlated_var_99),
        "loss_min": float(losses.min()),
        "loss_max": float(losses.max()),
    }

    # -- caveat notes
    if inputs.n_simulations < 100_000 and 0.999 in inputs.confidence_levels:
        notes.append(
            "n_simulations < 100k: 99.9% VaR/CVaR will be noisy. "
            "Bump to 200k+ for stable tail estimates."
        )
    notes.append(
        "Gaussian copula underestimates tail co-movement vs. realized credit "
        "downturns. Consider a Student-t copula extension for stress sizing."
    )
    notes.append(
        "Factor loadings should be calibrated from sector default-correlation "
        "priors; observed-default panels rarely have enough events to estimate "
        "rho directly."
    )

    return PortfolioRiskOutput(
        n_merchants=n,
        total_exposure=total_exposure,
        reserve_pool=reserve_pool,
        expected_loss=expected_loss,
        loss_std=loss_std,
        var_by_confidence=var_by_q,
        cvar_by_confidence=cvar_by_q,
        reserve_shortfall_99=reserve_shortfall_99,
        diversification_benefit=diversification_benefit,
        largest_contributors_to_var=largest,
        simulation_summary=sim_summary,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def _fmt_money(x: float) -> str:
    if x is None:
        return "—"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not np.isfinite(x):
        return str(x)
    if abs(x) >= 1e9:
        return f"${x/1e9:.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:.2f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:.1f}K"
    return f"${x:.0f}"


def _fmt_pct(x: float) -> str:
    if x is None:
        return "—"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return f"{x*100:.2f}%"


def format_report(output: PortfolioRiskOutput) -> str:
    """Portfolio-level reserve-sizing summary, ops-team readable."""
    o = output
    lines: list = []
    label = o.simulation_summary.get("horizon_label", "")
    title = "Portfolio Credit Risk"
    if label:
        title += f" — {label}"
    lines.append(title)
    lines.append("=" * 60)
    lines.append(f"Merchants in portfolio:      {o.n_merchants}")
    lines.append(f"Total exposure (EAD):        {_fmt_money(o.total_exposure)}")
    lines.append(f"Reserve pool held:           {_fmt_money(o.reserve_pool)}")
    lines.append(f"Simulations:                 {o.simulation_summary.get('n_simulations'):,}")
    lines.append("")

    lines.append("Loss distribution:")
    lines.append(f"  Expected loss:             {_fmt_money(o.expected_loss)}")
    lines.append(f"  Std dev of loss:           {_fmt_money(o.loss_std)}")
    lines.append(
        f"  Loss range:                "
        f"[{_fmt_money(o.simulation_summary.get('loss_min'))}, "
        f"{_fmt_money(o.simulation_summary.get('loss_max'))}]"
    )
    lines.append("")

    lines.append("VaR / CVaR by confidence level:")
    for q in sorted(o.var_by_confidence.keys()):
        v = o.var_by_confidence[q]
        c = o.cvar_by_confidence[q]
        lines.append(
            f"  q={q*100:>5.1f}%:                 "
            f"VaR={_fmt_money(v):>10}   CVaR={_fmt_money(c):>10}"
        )
    lines.append("")

    lines.append("Reserve adequacy (99% VaR):")
    var_99 = o.var_by_confidence.get(0.99, 0.0)
    if o.reserve_pool > 0:
        coverage = o.reserve_pool / var_99 if var_99 > 0 else float("inf")
        lines.append(f"  VaR_99:                    {_fmt_money(var_99)}")
        lines.append(f"  Reserve / VaR_99:          {coverage:.2f}x")
    else:
        lines.append(f"  VaR_99:                    {_fmt_money(var_99)}")
        lines.append("  Reserve / VaR_99:          n/a (no reserve held)")
    if o.reserve_shortfall_99 > 0:
        lines.append(
            f"  Reserve shortfall:         {_fmt_money(o.reserve_shortfall_99)}  "
            f"[UNDER-RESERVED at 99% confidence]"
        )
    else:
        lines.append("  Reserve shortfall:         $0   [reserve covers VaR_99]")
    lines.append("")

    lines.append("Diversification benefit:")
    indep_99 = o.simulation_summary.get("independent_var_99", 0.0)
    corr_99 = o.simulation_summary.get("correlated_var_99", 0.0)
    lines.append(f"  Independent VaR_99:        {_fmt_money(indep_99)}")
    lines.append(f"  Correlated  VaR_99:        {_fmt_money(corr_99)}")
    lines.append(
        f"  Diversification benefit:   {_fmt_money(o.diversification_benefit)}  "
        f"(indep - corr; negative = correlation costs more reserve)"
    )
    lines.append("")

    lines.append("Top contributors to VaR_99 (expected loss given systemic tail):")
    header = (
        f"  {'#':>2}  {'merchant':<24} {'exposure':>12} {'pd':>7} "
        f"{'lgd':>6} {'rho':>6} {'p_c':>7} {'$contrib':>12}"
    )
    lines.append(header)
    for i, row in enumerate(o.largest_contributors_to_var, start=1):
        lines.append(
            f"  {i:>2}  {row['merchant_id'][:24]:<24} "
            f"{_fmt_money(row['exposure']):>12} "
            f"{row['pd_horizon']*100:>6.2f}% "
            f"{row['lgd_mean']*100:>5.1f}% "
            f"{row['systemic_rho']:>6.2f} "
            f"{row['conditional_pd_at_q']*100:>6.2f}% "
            f"{_fmt_money(row['expected_contribution_at_q']):>12}"
        )
    lines.append("")

    if o.notes:
        lines.append("Notes:")
        for note in o.notes:
            lines.append(f"  - {note}")
    return "\n".join(lines)
