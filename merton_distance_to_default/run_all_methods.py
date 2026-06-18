"""Run all nine structural credit methods from SKILL.md against a ticker.

Methods:
  1) Base Merton DD
  2) Hybrid PD (capital-structure weighted Merton + Zmijewski / Ohlson / CHS)
  3) Liquidity DD (cash runway under burn-vol)
  4) Burn-adjusted barrier (F' = base D + leases + preferreds + forward burn)
  5) Capitalized-op-losses sensitivity (kappa sweep)
  6) CreditGrades (first-passage, stochastic barrier)
  7) Campbell-Hilscher-Szilagyi (2008) hazard PD
  8) Bharath-Shumway (2008) naive DD (closed-form Merton approximation)
  9) CDS-implied PD (caller-supplied spread; not auto-fetched)

Output: a single comparison block per ticker.
"""
from __future__ import annotations

import math
import sys
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import yfinance as yf
from scipy.stats import norm
from scipy.optimize import fsolve


# ---------------------------------------------------------------------------
# Data pull helpers
# ---------------------------------------------------------------------------

def safe_row(df, names):
    """Return first matching row from a yfinance DataFrame (index = field name)."""
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            if not s.empty:
                return s
    return None


def get_first(df, names, default=0.0):
    s = safe_row(df, names)
    if s is None:
        return default
    return float(s.iloc[0])


def annualized_log_vol(prices, window):
    logret = np.log(prices / prices.shift(1)).dropna().tail(window)
    return float(logret.std() * np.sqrt(252))


def pull_inputs(ticker: str, vol_window: int = 252):
    """Pull everything we'll need from yfinance in one shot."""
    tk = yf.Ticker(ticker)
    info = tk.info or {}

    market_cap = info.get("marketCap") or 0.0
    # Pull enough history for both vol windows AND a 1y trailing return for naive_dd.
    hist_days = max(vol_window + 30, 280)
    px = tk.history(period=f"{hist_days}d")["Close"].dropna()
    sigma_E = annualized_log_vol(px, vol_window)
    sigma_E_90d = annualized_log_vol(px, 90) if len(px) >= 90 else sigma_E

    last_price = float(info.get("currentPrice") or (px.iloc[-1] if len(px) else 0.0))
    if len(px) >= 252:
        ret_1y = float(px.iloc[-1] / px.iloc[-252] - 1.0)
    elif len(px) >= 2:
        # Best we can do; flag in note via attribute (not blocking).
        ret_1y = float(px.iloc[-1] / px.iloc[0] - 1.0)
    else:
        ret_1y = 0.0

    bs_a = tk.balance_sheet
    bs_q = tk.quarterly_balance_sheet
    fin_a = tk.financials
    fin_q = tk.quarterly_financials
    cf_a = tk.cashflow
    cf_q = tk.quarterly_cashflow

    bs = bs_q if (bs_q is not None and not bs_q.empty) else bs_a

    short_term_debt = get_first(bs, ["Current Debt", "Current Debt And Capital Lease Obligation",
                                     "Short Term Debt"])
    long_term_debt = get_first(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
    if short_term_debt == 0 and long_term_debt == 0:
        total_debt_field = get_first(bs, ["Total Debt"])
        if total_debt_field > 0:
            long_term_debt = total_debt_field

    total_debt = short_term_debt + long_term_debt

    cash = get_first(bs, ["Cash And Cash Equivalents",
                          "Cash Cash Equivalents And Short Term Investments",
                          "Cash And Short Term Investments"])

    total_assets = get_first(bs, ["Total Assets"])
    total_liab = get_first(bs, ["Total Liabilities Net Minority Interest",
                                 "Total Liab", "Total Liabilities"])
    current_assets = get_first(bs, ["Current Assets"])
    current_liab = get_first(bs, ["Current Liabilities"])

    fin = fin_q if (fin_q is not None and not fin_q.empty) else fin_a
    if fin_q is not None and not fin_q.empty and fin_q.shape[1] >= 4:
        ni_ttm_row = safe_row(fin_q, ["Net Income", "Net Income Common Stockholders",
                                       "Net Income From Continuing Operation Net Minority Interest"])
        ni_ttm = float(ni_ttm_row.iloc[:4].sum()) if ni_ttm_row is not None else 0.0
        ebit_row = safe_row(fin_q, ["EBIT", "Operating Income"])
        ebit_ttm = float(ebit_row.iloc[:4].sum()) if ebit_row is not None else 0.0
    else:
        ni_ttm = get_first(fin, ["Net Income", "Net Income Common Stockholders"])
        ebit_ttm = get_first(fin, ["EBIT", "Operating Income"])

    fcf_q_series = safe_row(cf_q, ["Free Cash Flow"])
    if fcf_q_series is None and cf_q is not None and not cf_q.empty:
        ocf_q = safe_row(cf_q, ["Operating Cash Flow", "Total Cash From Operating Activities"])
        capex_q = safe_row(cf_q, ["Capital Expenditure", "Capital Expenditures"])
        if ocf_q is not None and capex_q is not None:
            fcf_q_series = ocf_q + capex_q
    fcf_q = fcf_q_series.head(8).astype(float).values if fcf_q_series is not None else np.array([])
    fcf_ttm = float(fcf_q[:4].sum()) if len(fcf_q) >= 4 else (
        get_first(cf_a, ["Free Cash Flow"]))

    return {
        "ticker": ticker,
        "market_cap": float(market_cap),
        "sigma_E_252d": sigma_E,
        "sigma_E_90d": sigma_E_90d,
        "short_term_debt": float(short_term_debt),
        "long_term_debt": float(long_term_debt),
        "total_debt": float(total_debt),
        "cash": float(cash),
        "total_assets": float(total_assets),
        "total_liab": float(total_liab),
        "current_assets": float(current_assets),
        "current_liab": float(current_liab),
        "ni_ttm": float(ni_ttm),
        "ebit_ttm": float(ebit_ttm),
        "fcf_ttm": float(fcf_ttm),
        "fcf_q": fcf_q,
        "last_price": float(last_price),
        "ret_1y": float(ret_1y),
        "sector": info.get("sector") or "",
        "industry": info.get("industry") or "",
    }


# ---------------------------------------------------------------------------
# Method 1: base Merton
# ---------------------------------------------------------------------------

def merton_dd(E, sigma_E, STD, LTD, r=0.045, T=1.0):
    D = STD + 0.5 * LTD
    if D <= 0:
        return {"DD": float("inf"), "PD": 0.0, "V_A": E, "sigma_A": sigma_E, "D": 0.0,
                "note": "no debt; DD undefined (infinite)"}

    def eqs(x):
        V, s = x
        if V <= 0 or s <= 0:
            return [1e9, 1e9]
        d1 = (np.log(V / D) + (r + 0.5 * s ** 2) * T) / (s * np.sqrt(T))
        d2 = d1 - s * np.sqrt(T)
        return [V * norm.cdf(d1) - D * np.exp(-r * T) * norm.cdf(d2) - E,
                norm.cdf(d1) * s * V - sigma_E * E]

    V0 = E + D
    s0 = sigma_E * E / (E + D)
    V, s = fsolve(eqs, [V0, s0], full_output=False)
    DD = (np.log(V / D) + (r - 0.5 * s ** 2) * T) / (s * np.sqrt(T))
    PD = float(norm.cdf(-DD))
    return {"DD": float(DD), "PD": PD, "V_A": float(V), "sigma_A": float(s), "D": D}


# ---------------------------------------------------------------------------
# Method 2: Zmijewski accounting PD + Hybrid PD
# ---------------------------------------------------------------------------

def zmijewski_pd(ni, ta, tl, ca, cl):
    if ta <= 0:
        return None
    roa = ni / ta
    lev = tl / ta if ta > 0 else 0
    liq = (ca / cl) if cl > 0 else 0
    X = -4.336 - 4.513 * roa + 5.679 * lev + 0.004 * liq
    return {"X": float(X), "PD": float(1 / (1 + math.exp(-X)))}


def hybrid_pd(total_debt, market_cap, pd_merton, pd_accounting, threshold_lev=0.20):
    if market_cap <= 0:
        return None
    lev = total_debt / market_cap
    w = min(1.0, lev / threshold_lev)
    pd_h = w * pd_merton + (1 - w) * pd_accounting
    return {"lev": lev, "w_merton": w, "pd_hybrid": float(pd_h),
            "trigger_low_lev": lev < 0.10}


# ---------------------------------------------------------------------------
# Method 3: Liquidity DD
# ---------------------------------------------------------------------------

def liquidity_dd(cash, st_obligations, fcf_q, T=1.0):
    n = len(fcf_q)
    if n < 6:
        runway_yrs = (cash / abs(np.sum(fcf_q))) if (n > 0 and np.sum(fcf_q) != 0) else float("inf")
        return {"DD_liq": None, "note": f"only {n} quarters of FCF; runway ~ {runway_yrs:.2f} yrs"}
    sigma_q = float(np.std(fcf_q, ddof=1))
    sigma_burn = sigma_q * 2.0
    if sigma_burn <= 0:
        return {"DD_liq": float("inf"), "sigma_burn": sigma_burn,
                "note": "sigma_burn ~ 0; firm not burning. Not informative."}
    num = cash - st_obligations
    denom = sigma_burn * np.sqrt(T)
    return {"DD_liq": float(num / denom), "sigma_burn": sigma_burn,
            "n_quarters": n, "cash_minus_st": num}


# ---------------------------------------------------------------------------
# Method 4: Burn-adjusted barrier
# ---------------------------------------------------------------------------

def burn_adjusted_barrier(STD, LTD, fcf_ttm, lease_current=0.0,
                          preferred_div_annual=0.0, other=0.0, T=1.0):
    base = STD + 0.5 * LTD
    burn_add = max(0.0, -fcf_ttm * T)
    lease_add = lease_current * T
    pref_add = preferred_div_annual * T
    other_add = other * T
    F_prime = base + burn_add + lease_add + pref_add + other_add
    overlay_pct = (F_prime - base) / base if base > 0 else float("inf")
    return {"base_D": base, "burn_add": burn_add, "lease_add": lease_add,
            "pref_add": pref_add, "other_add": other_add, "F_prime": F_prime,
            "overlay_pct": overlay_pct,
            "trigger_fired": overlay_pct >= 0.25 if base > 0 else burn_add + lease_add + pref_add > 0}


# ---------------------------------------------------------------------------
# Method 5: Capitalized-op-losses sensitivity
# ---------------------------------------------------------------------------

def op_loss_sensitivity(E, sigma_E, STD, LTD, ebit_ttm, kappas=(3, 5, 10),
                        r=0.045, T=1.0):
    base_F = STD + 0.5 * LTD
    if ebit_ttm >= 0:
        m = merton_dd(E, sigma_E, STD, LTD, r=r, T=T)
        return {"note": "EBIT >= 0; adjustment is zero. Returning base Merton.",
                "base_F": base_F, "ebit_ttm": ebit_ttm,
                "table": [{"kappa": k, "F_pp": base_F, "DD": m["DD"], "PD": m["PD"]}
                          for k in kappas]}
    qd = -ebit_ttm
    rows = []
    for k in kappas:
        F_pp = base_F + k * qd
        m = merton_dd(E, sigma_E, F_pp, 0.0, r=r, T=T)
        rows.append({"kappa": k, "F_pp": F_pp, "DD": m["DD"], "PD": m["PD"]})
    return {"base_F": base_F, "ebit_ttm": ebit_ttm, "table": rows}


# ---------------------------------------------------------------------------
# Method 6: CreditGrades
# ---------------------------------------------------------------------------

def creditgrades_pd(S, sigma_S, total_debt, lbar=0.50, lambda_p=0.30, T=1.0):
    if total_debt <= 0:
        return {"PD": 0.0, "DD_equiv": float("inf"),
                "note": "zero debt; CG degenerate (same as Merton)."}
    sigma_V = sigma_S * S / (S + lbar * total_debt)
    d = (S + lbar * total_debt) / (lbar * total_debt) * math.exp(lambda_p ** 2)
    A_T = math.sqrt(sigma_V ** 2 * T + lambda_p ** 2)
    ln_d = math.log(d)
    P_surv = norm.cdf(-A_T / 2 + ln_d / A_T) - d * norm.cdf(-A_T / 2 - ln_d / A_T)
    P_surv = max(0.0, min(1.0, P_surv))
    PD = 1.0 - P_surv
    DD_equiv = -norm.ppf(PD) if 0 < PD < 1 else float("inf")
    return {"PD": float(PD), "DD_equiv": float(DD_equiv),
            "sigma_V": float(sigma_V), "d": float(d), "A_T": float(A_T),
            "lbar": lbar, "lambda_p": lambda_p}


# ---------------------------------------------------------------------------
# Method 7: Campbell-Hilscher-Szilagyi (2008) hazard PD
# ---------------------------------------------------------------------------

# Coefficients from Campbell, Hilscher, Szilagyi (2008), "In Search of Distress
# Risk," Journal of Finance, Table IV model 3 (12-month forward bankruptcy logit).
# Fitted on 1981-2003 U.S. data; treat as ordinal rather than absolute on 2026
# names without recalibration.
_CHS = {
    "intercept": -9.16,
    "NIMTAAVG": -20.26,
    "TLMTA":      1.42,
    "EXRETAVG":  -7.13,
    "SIGMA":      1.41,
    "RSIZE":     -0.045,
    "CASHMTA":   -2.13,
    "MB":         0.075,
    "PRICE":      0.058,
}
# Rough proxy for the total U.S. equity-market cap (used in RSIZE). Originally
# CHS used the CRSP value-weighted index market cap month by month; we use a
# static $50T as a defensible 2026 approximation. Move with the cycle if you care.
_US_TOTAL_MCAP_PROXY = 50e12


def chs_pd(market_cap, total_liab, ni_ttm, sigma_E_90d, cash, total_assets,
           last_price, exret_avg=0.0, T=1.0):
    """Campbell-Hilscher-Szilagyi (2008) hazard PD.

    12-month forward bankruptcy logit. Returns risk-neutral-ish PD over T via
    constant-hazard scaling from the native 12-month estimate.

    Approximations vs the published spec:
      - NIMTAAVG: single-quarter NI / (mcap + total_liab), not the 12-month
        geometrically weighted average from the paper. Adequate for screening,
        understates noise in lumpy-earnings names.
      - RSIZE: ln(market_cap / 50e12), using static $50T as total US mcap
        instead of the time-varying CRSP value-weighted index.
      - PRICE: ln(min(last_price, 15)), per CHS cap.
      - EXRETAVG: defaults to 0 (caller's responsibility — requires monthly
        log excess return vs S&P 500 over 12 months).

    Returns dict with keys: logit, PD_12m, PD_T, components.
    """
    book_equity = total_assets - total_liab
    mcap_plus_liab = market_cap + total_liab
    if mcap_plus_liab <= 0:
        return {"logit": float("nan"), "PD_12m": float("nan"), "PD_T": float("nan"),
                "components": {}, "note": "mcap + total_liab <= 0; CHS not computable"}

    NIMTAAVG = ni_ttm / mcap_plus_liab
    TLMTA = total_liab / mcap_plus_liab
    EXRETAVG = float(exret_avg)
    SIGMA = float(sigma_E_90d)
    RSIZE = math.log(max(market_cap, 1.0) / _US_TOTAL_MCAP_PROXY)
    CASHMTA = cash / mcap_plus_liab
    MB = market_cap / max(book_equity, 1.0)
    PRICE = math.log(min(max(last_price, 1e-6), 15.0))

    components = {
        "NIMTAAVG": NIMTAAVG, "TLMTA": TLMTA, "EXRETAVG": EXRETAVG,
        "SIGMA": SIGMA, "RSIZE": RSIZE, "CASHMTA": CASHMTA,
        "MB": MB, "PRICE": PRICE,
    }

    logit = (
        _CHS["intercept"]
        + _CHS["NIMTAAVG"] * NIMTAAVG
        + _CHS["TLMTA"]    * TLMTA
        + _CHS["EXRETAVG"] * EXRETAVG
        + _CHS["SIGMA"]    * SIGMA
        + _CHS["RSIZE"]    * RSIZE
        + _CHS["CASHMTA"]  * CASHMTA
        + _CHS["MB"]       * MB
        + _CHS["PRICE"]    * PRICE
    )
    PD_12m = 1.0 / (1.0 + math.exp(-logit))
    # Constant-hazard scaling: P(default by T) = 1 - (1 - PD_12m)**T.
    PD_T = 1.0 - (1.0 - PD_12m) ** T if T != 1.0 else PD_12m
    return {"logit": float(logit), "PD_12m": float(PD_12m), "PD_T": float(PD_T),
            "components": components}


# ---------------------------------------------------------------------------
# Method 8: Bharath-Shumway (2008) naive DD
# ---------------------------------------------------------------------------

def naive_dd(E, sigma_E, total_debt, ret_1y, r=0.045, T=1.0):
    """Bharath-Shumway (2008) closed-form Merton approximation.

    No iterative solve. Uses raw 1-year equity return as expected asset drift,
    capped at r (per B&S convention — uncapped, mu can blow up after a big run).

      naive_V       = E + D
      naive_sigma_D = 0.05 + 0.25 * sigma_E
      naive_sigma_V = (E/(E+D)) * sigma_E + (D/(E+D)) * naive_sigma_D
      naive_mu      = min(ret_1y, r)         # cap at risk-free
      naive_DD      = (ln((E+D)/D) + (mu - 0.5*sigma_V**2)*T) / (sigma_V*sqrt(T))
      naive_PD      = N(-naive_DD)

    Returns dict with naive_V, naive_sigma_V, naive_mu, naive_DD, naive_PD.
    """
    D = total_debt
    if D <= 0:
        return {"naive_V": E, "naive_sigma_V": sigma_E,
                "naive_mu": min(ret_1y, r), "naive_DD": float("inf"),
                "naive_PD": 0.0, "note": "no debt; naive DD undefined (infinite)"}

    naive_V = E + D
    naive_sigma_D = 0.05 + 0.25 * sigma_E
    w_E = E / naive_V
    w_D = D / naive_V
    naive_sigma_V = w_E * sigma_E + w_D * naive_sigma_D
    naive_mu = min(ret_1y, r)  # B&S cap: don't let a hot year inflate drift

    if naive_sigma_V <= 0:
        return {"naive_V": float(naive_V), "naive_sigma_V": float(naive_sigma_V),
                "naive_mu": float(naive_mu), "naive_DD": float("nan"),
                "naive_PD": float("nan"), "note": "naive_sigma_V <= 0; not computable"}

    naive_DD = (math.log(naive_V / D) + (naive_mu - 0.5 * naive_sigma_V ** 2) * T) / \
               (naive_sigma_V * math.sqrt(T))
    naive_PD = float(norm.cdf(-naive_DD))
    return {"naive_V": float(naive_V), "naive_sigma_V": float(naive_sigma_V),
            "naive_sigma_D": float(naive_sigma_D), "naive_mu": float(naive_mu),
            "naive_DD": float(naive_DD), "naive_PD": naive_PD}


# ---------------------------------------------------------------------------
# Method 9: CDS-implied PD
# ---------------------------------------------------------------------------

def cds_implied_pd(spread_bps, recovery=0.40, T=1.0):
    """CDS-implied risk-neutral PD via the credit-triangle approximation.

      PD_T ~= 1 - exp(-(spread/10000) * T / (1 - R))

    Caller supplies spread_bps (no auto-fetch — CDS data is not free on yfinance
    and quotes are stale on illiquid names). Recovery defaults to Moody's senior
    unsecured 40%.

    This is RISK-NEUTRAL PD priced under Q with credit-risk premia baked in.
    Typically 2-5x larger than actuarial / physical PD. See the top of SKILL.md
    on risk-neutral vs physical PD.

    Returns dict with PD, hazard_rate, spread_bps, recovery, T.
    """
    if spread_bps is None or spread_bps < 0:
        return {"PD": None, "hazard_rate": None, "spread_bps": spread_bps,
                "recovery": recovery, "T": T,
                "note": "spread_bps missing or negative; CDS PD not computable"}
    if recovery >= 1.0:
        return {"PD": None, "hazard_rate": None, "spread_bps": spread_bps,
                "recovery": recovery, "T": T,
                "note": "recovery >= 1 implies zero LGD; PD not meaningful"}
    hazard_rate = (spread_bps / 10000.0) / (1.0 - recovery)
    PD = 1.0 - math.exp(-hazard_rate * T)
    return {"PD": float(PD), "hazard_rate": float(hazard_rate),
            "spread_bps": float(spread_bps), "recovery": float(recovery), "T": float(T)}


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def fmt_money(x):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return str(x)
    if abs(x) >= 1e9:
        return f"${x/1e9:.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:.1f}K"
    return f"${x:.0f}"


def fmt_pct(x):
    if x is None:
        return "n/a"
    if isinstance(x, float) and math.isnan(x):
        return "nan"
    if x == 0:
        return "0.00%"
    if abs(x) < 1e-6:
        return f"{x:.2e}"
    return f"{x*100:.4f}%"


def run_ticker(ticker, r=0.045, T=1.0):
    print("=" * 78)
    print(f"  STRUCTURAL CREDIT ALL-METHODS REPORT — {ticker}")
    print("=" * 78)

    d = pull_inputs(ticker)

    print(f"\nProfile: {d['sector']} / {d['industry']}")
    print(f"\nInputs (from yfinance):")
    print(f"  Market cap (E):                  {fmt_money(d['market_cap'])}")
    print(f"  Equity vol sigma_E (252d, ann.): {d['sigma_E_252d']:.1%}")
    print(f"  Equity vol sigma_E (90d, ann.):  {d['sigma_E_90d']:.1%}")
    print(f"  Short-term debt (STD):           {fmt_money(d['short_term_debt'])}")
    print(f"  Long-term debt (LTD):            {fmt_money(d['long_term_debt'])}")
    print(f"  Total debt:                      {fmt_money(d['total_debt'])}")
    print(f"  Cash + ST investments:           {fmt_money(d['cash'])}")
    print(f"  Total assets:                    {fmt_money(d['total_assets'])}")
    print(f"  Total liabilities:               {fmt_money(d['total_liab'])}")
    print(f"  Current assets / current liab:   {d['current_assets']/d['current_liab'] if d['current_liab'] else 0:.2f}")
    print(f"  Net income TTM:                  {fmt_money(d['ni_ttm'])}")
    print(f"  EBIT TTM:                        {fmt_money(d['ebit_ttm'])}")
    print(f"  FCF TTM:                         {fmt_money(d['fcf_ttm'])}")
    print(f"  Quarterly FCFs available:        {len(d['fcf_q'])}")
    print(f"  Last price:                      ${d['last_price']:.2f}")
    print(f"  Trailing 1y total return:        {d['ret_1y']*100:+.1f}%")
    lev = d['total_debt'] / d['market_cap'] if d['market_cap'] > 0 else 0
    print(f"  Total debt / market cap:         {lev:.1%}")

    # ---------------------------------------------------------------------
    # Method 1: base Merton
    # ---------------------------------------------------------------------
    print(f"\n[1] Base Merton DD (r={r:.2%}, T={T:.1f}y)")
    print("-" * 78)
    m = merton_dd(d['market_cap'], d['sigma_E_252d'],
                  d['short_term_debt'], d['long_term_debt'], r=r, T=T)
    print(f"  Default point D = STD + 0.5*LTD:   {fmt_money(m['D'])}")
    if math.isfinite(m['DD']):
        print(f"  Asset value V_A:                   {fmt_money(m['V_A'])}")
        print(f"  Asset vol sigma_A:                 {m['sigma_A']:.2%}")
        print(f"  DD:                                {m['DD']:.2f}")
        print(f"  PD (risk-neutral):                 {fmt_pct(m['PD'])}")
    else:
        print(f"  {m.get('note', 'DD infinite')}")

    # ---------------------------------------------------------------------
    # Method 2: Hybrid PD
    # ---------------------------------------------------------------------
    print(f"\n[2] Hybrid PD (Merton + Zmijewski blend by leverage)")
    print("-" * 78)
    z = zmijewski_pd(d['ni_ttm'], d['total_assets'], d['total_liab'],
                     d['current_assets'], d['current_liab'])
    if z is None:
        print("  Zmijewski not computable (missing total assets)")
        h = None
    else:
        print(f"  Zmijewski X:                       {z['X']:.3f}")
        print(f"  Zmijewski PD:                      {fmt_pct(z['PD'])}")
        pd_m = m['PD'] if math.isfinite(m['DD']) else 0.0
        h = hybrid_pd(d['total_debt'], d['market_cap'], pd_m, z['PD'])
        print(f"  Leverage:                          {h['lev']:.1%}")
        print(f"  w_merton:                          {h['w_merton']:.2f}")
        print(f"  w_accounting:                      {1 - h['w_merton']:.2f}")
        print(f"  PD_hybrid:                         {fmt_pct(h['pd_hybrid'])}")
        print(f"  Trigger (lev < 10%):               {'FIRED' if h['trigger_low_lev'] else 'not fired'}")

    # ---------------------------------------------------------------------
    # Method 3: Liquidity DD
    # ---------------------------------------------------------------------
    print(f"\n[3] Liquidity DD (cash runway under burn-vol)")
    print("-" * 78)
    L = liquidity_dd(d['cash'], 0.0, d['fcf_q'], T=T)
    if L.get("DD_liq") is None:
        print(f"  {L['note']}")
    else:
        print(f"  Cash:                              {fmt_money(d['cash'])}")
        print(f"  ST obligations:                    {fmt_money(0.0)}")
        print(f"  sigma_burn (annual, x2):           {fmt_money(L['sigma_burn'])}")
        print(f"  n quarters:                        {L['n_quarters']}")
        if math.isfinite(L['DD_liq']):
            print(f"  DD_liq:                            {L['DD_liq']:.2f}")
        else:
            print(f"  DD_liq:                            {L['DD_liq']}")
            if L.get("note"):
                print(f"  note:                              {L['note']}")

    # ---------------------------------------------------------------------
    # Method 4: Burn-adjusted barrier
    # ---------------------------------------------------------------------
    print(f"\n[4] Burn-adjusted barrier (F' = base D + leases + preferreds + burn)")
    print("-" * 78)
    b = burn_adjusted_barrier(d['short_term_debt'], d['long_term_debt'], d['fcf_ttm'],
                              lease_current=0.0, preferred_div_annual=0.0, T=T)
    print(f"  Base D:                            {fmt_money(b['base_D'])}")
    print(f"  + burn add-on:                     {fmt_money(b['burn_add'])}")
    print(f"  + lease add-on (n/a from yf):      {fmt_money(b['lease_add'])}")
    print(f"  + preferred add-on (n/a from yf):  {fmt_money(b['pref_add'])}")
    print(f"  = F':                              {fmt_money(b['F_prime'])}")
    print(f"  Overlay vs base:                   {b['overlay_pct']*100:.1f}%")
    print(f"  Trigger (overlay >= 25%):          {'FIRED' if b['trigger_fired'] else 'not fired'}")
    if b['F_prime'] > 0 and b['F_prime'] != b['base_D']:
        m_adj = merton_dd(d['market_cap'], d['sigma_E_252d'], b['F_prime'], 0.0, r=r, T=T)
        if math.isfinite(m_adj['DD']):
            print(f"  Burn-adjusted DD:                  {m_adj['DD']:.2f} "
                  f"(base Merton DD was {m['DD']:.2f})")
            print(f"  Burn-adjusted PD:                  {fmt_pct(m_adj['PD'])}")

    # ---------------------------------------------------------------------
    # Method 5: Capitalized-op-losses sensitivity
    # ---------------------------------------------------------------------
    print(f"\n[5] Capitalized op-losses sensitivity (kappa sweep) — STRESS ONLY")
    print("-" * 78)
    s = op_loss_sensitivity(d['market_cap'], d['sigma_E_252d'],
                            d['short_term_debt'], d['long_term_debt'],
                            d['ebit_ttm'], kappas=(3, 5, 10), r=r, T=T)
    print(f"  EBIT_TTM:                          {fmt_money(s['ebit_ttm'])}")
    print(f"  Base F:                            {fmt_money(s['base_F'])}")
    if s.get("note"):
        print(f"  {s['note']}")
    print(f"  {'kappa':>6} {'F_pp':>14} {'DD':>10} {'PD':>14}")
    for row in s['table']:
        print(f"  {row['kappa']:>6} {fmt_money(row['F_pp']):>14} "
              f"{row['DD']:>10.2f} {fmt_pct(row['PD']):>14}")

    # ---------------------------------------------------------------------
    # Method 6: CreditGrades
    # ---------------------------------------------------------------------
    print(f"\n[6] CreditGrades (first-passage, stochastic barrier; lbar=0.50, lambda=0.30)")
    print("-" * 78)
    cg = creditgrades_pd(d['market_cap'], d['sigma_E_252d'], d['total_debt'], T=T)
    if cg.get("note"):
        print(f"  {cg['note']}")
    else:
        print(f"  sigma_V (closed-form):             {cg['sigma_V']:.2%}")
        print(f"  d:                                 {cg['d']:.2f}")
        print(f"  A_T:                               {cg['A_T']:.3f}")
        print(f"  PD_CG (risk-neutral):              {fmt_pct(cg['PD'])}")
        print(f"  DD_CG_equiv:                       {cg['DD_equiv']:.2f}")

    # ---------------------------------------------------------------------
    # Method 7: Campbell-Hilscher-Szilagyi (2008) hazard PD
    # ---------------------------------------------------------------------
    print(f"\n[7] Campbell-Hilscher-Szilagyi (2008) hazard PD (12m forward, scaled to T)")
    print("-" * 78)
    chs = chs_pd(d['market_cap'], d['total_liab'], d['ni_ttm'], d['sigma_E_90d'],
                 d['cash'], d['total_assets'], d['last_price'], exret_avg=0.0, T=T)
    if chs.get("note"):
        print(f"  {chs['note']}")
    else:
        c = chs['components']
        print(f"  NIMTAAVG (ni/(mcap+liab)):         {c['NIMTAAVG']:+.4f}")
        print(f"  TLMTA (liab/(mcap+liab)):          {c['TLMTA']:.4f}")
        print(f"  SIGMA (90d eq vol):                {c['SIGMA']:.4f}")
        print(f"  RSIZE (ln mcap/50T):               {c['RSIZE']:.4f}")
        print(f"  CASHMTA:                           {c['CASHMTA']:.4f}")
        print(f"  MB (mcap/book equity):             {c['MB']:.2f}")
        print(f"  PRICE (ln min(px,15)):             {c['PRICE']:.4f}")
        print(f"  EXRETAVG (caller-supplied, 0):     {c['EXRETAVG']:.4f}")
        print(f"  logit:                             {chs['logit']:.3f}")
        print(f"  PD_12m:                            {fmt_pct(chs['PD_12m'])}")
        if T != 1.0:
            print(f"  PD_T (constant-hazard, T={T}):     {fmt_pct(chs['PD_T'])}")

    # ---------------------------------------------------------------------
    # Method 8: Bharath-Shumway (2008) naive DD
    # ---------------------------------------------------------------------
    print(f"\n[8] Bharath-Shumway (2008) naive DD (closed-form Merton approx)")
    print("-" * 78)
    nd = naive_dd(d['market_cap'], d['sigma_E_252d'], d['total_debt'],
                  d['ret_1y'], r=r, T=T)
    if nd.get("note"):
        print(f"  {nd['note']}")
    else:
        print(f"  naive_V (E + D):                   {fmt_money(nd['naive_V'])}")
        print(f"  naive_sigma_D (0.05+0.25*sigma_E): {nd['naive_sigma_D']:.2%}")
        print(f"  naive_sigma_V (weighted):          {nd['naive_sigma_V']:.2%}")
        print(f"  naive_mu (min(ret_1y, r)):         {nd['naive_mu']*100:+.2f}%")
        if math.isfinite(nd['naive_DD']):
            print(f"  naive_DD:                          {nd['naive_DD']:.2f}  "
                  f"(iterative Merton DD was {m['DD'] if math.isfinite(m['DD']) else 'inf'})")
            print(f"  naive_PD:                          {fmt_pct(nd['naive_PD'])}")

    # ---------------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------------
    print(f"\n[SUMMARY] {ticker} headline picks")
    print("-" * 78)
    lev_pct = h['lev'] if h else lev
    if lev_pct < 0.10:
        print(f"  Leverage {lev_pct:.1%} < 10% — HYBRID PD is the credit headline.")
        if h:
            print(f"  Credit headline:                  PD_hybrid = {fmt_pct(h['pd_hybrid'])}")
        if z is not None:
            print(f"  Zmijewski (accounting input):     PD = {fmt_pct(z['PD'])}")
        if not chs.get("note"):
            print(f"  CHS hazard (alt accounting):      PD_12m = {fmt_pct(chs['PD_12m'])}")
        if L.get("DD_liq") is not None and math.isfinite(L.get("DD_liq", float('nan'))):
            print(f"  Runway read:                      DD_liq    = {L['DD_liq']:.2f}")
        if not nd.get("note") and math.isfinite(nd['naive_DD']):
            print(f"  Naive DD (sanity check):          DD = {nd['naive_DD']:.2f}, "
                  f"PD = {fmt_pct(nd['naive_PD'])}")
        print(f"  CG noted as degenerate at this leverage; not a primary signal here.")
    elif lev_pct < 0.20:
        print(f"  Leverage {lev_pct:.1%} in 10-20% gray zone — report Merton, Hybrid, CG side-by-side.")
        if math.isfinite(m['DD']):
            print(f"  Merton (iterative):               DD = {m['DD']:.2f}, PD = {fmt_pct(m['PD'])}")
        if not nd.get("note") and math.isfinite(nd['naive_DD']):
            print(f"  Naive DD (B&S closed-form):       DD = {nd['naive_DD']:.2f}, "
                  f"PD = {fmt_pct(nd['naive_PD'])}")
        if h:
            print(f"  Hybrid:                           PD_hybrid = {fmt_pct(h['pd_hybrid'])}")
        if not chs.get("note"):
            print(f"  CHS hazard:                       PD_12m = {fmt_pct(chs['PD_12m'])}")
        if "PD" in cg:
            print(f"  CreditGrades:                     PD = {fmt_pct(cg['PD'])}, "
                  f"DD_equiv = {cg['DD_equiv']:.2f}")
    else:
        print(f"  Leverage {lev_pct:.1%} >= 20% — MERTON is primary; CG as fat-tail cross-check.")
        if math.isfinite(m['DD']):
            print(f"  Credit headline:                  Merton DD = {m['DD']:.2f}, "
                  f"PD = {fmt_pct(m['PD'])}")
        if not nd.get("note") and math.isfinite(nd['naive_DD']):
            print(f"  Naive DD (B&S sanity check):      DD = {nd['naive_DD']:.2f}, "
                  f"PD = {fmt_pct(nd['naive_PD'])}")
        if "PD" in cg:
            print(f"  Fat-tail cross-check:             CG PD = {fmt_pct(cg['PD'])}, "
                  f"DD_equiv = {cg['DD_equiv']:.2f}")
            ratio = cg['PD'] / m['PD'] if m['PD'] > 0 else float("inf")
            print(f"  CG / Merton PD ratio:             {ratio:.1f}x")
        if not chs.get("note"):
            print(f"  CHS hazard (alt accounting):      PD_12m = {fmt_pct(chs['PD_12m'])}")
    print()


if __name__ == "__main__":
    tickers = sys.argv[1:] if len(sys.argv) > 1 else ["LFMD", "HNI"]
    for tk in tickers:
        run_ticker(tk)
