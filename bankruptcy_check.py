"""Bankruptcy probability check - single CLI tool.

Usage:
    python bankruptcy_check.py LFMD                  # one ticker
    python bankruptcy_check.py LFMD HNI MSFT         # multiple
    python bankruptcy_check.py LFMD --ni -10e6       # override net income
    python bankruptcy_check.py LFMD --vol 0.40       # override equity vol
    python bankruptcy_check.py LFMD --debt 6.5e6     # override total debt

Outputs three bankruptcy probabilities per company:
    - within 12 months
    - within 36 months (cumulative)
    - during months 12-36 (conditional on surviving year 1)

Auto-selects the right credit model based on the company's debt profile:
    - Low leverage (debt/mcap < 10%):  Hybrid PD (Merton + Zmijewski accounting)
    - Moderate+ leverage (>= 10%):     CreditGrades (fat-tail, first-passage)
"""
from __future__ import annotations

import argparse
import math
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import yfinance as yf
from scipy.stats import norm
from scipy.optimize import fsolve


# ---------------------------------------------------------------------------
# Data pull
# ---------------------------------------------------------------------------

def safe_row(df, names):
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
    return float(s.iloc[0]) if s is not None else default


def pull_inputs(ticker, vol_window=252):
    tk = yf.Ticker(ticker)
    info = tk.info or {}

    market_cap = float(info.get("marketCap") or 0.0)
    px = tk.history(period=f"{vol_window + 30}d")["Close"].dropna()
    logret = np.log(px / px.shift(1)).dropna().tail(vol_window)
    sigma_E = float(logret.std() * np.sqrt(252))

    bs_q = tk.quarterly_balance_sheet
    bs = bs_q if (bs_q is not None and not bs_q.empty) else tk.balance_sheet

    short_term_debt = get_first(bs, ["Current Debt", "Short Term Debt",
                                     "Current Debt And Capital Lease Obligation"])
    long_term_debt = get_first(bs, ["Long Term Debt",
                                    "Long Term Debt And Capital Lease Obligation"])
    if short_term_debt == 0 and long_term_debt == 0:
        total_d = get_first(bs, ["Total Debt"])
        if total_d > 0:
            long_term_debt = total_d
    total_debt = short_term_debt + long_term_debt

    total_assets = get_first(bs, ["Total Assets"])
    total_liab = get_first(bs, ["Total Liabilities Net Minority Interest",
                                 "Total Liab", "Total Liabilities"])
    current_assets = get_first(bs, ["Current Assets"])
    current_liab = get_first(bs, ["Current Liabilities"])

    fin_q = tk.quarterly_financials
    if fin_q is not None and not fin_q.empty and fin_q.shape[1] >= 4:
        ni_row = safe_row(fin_q, ["Net Income", "Net Income Common Stockholders"])
        ni_ttm = float(ni_row.iloc[:4].sum()) if ni_row is not None else 0.0
        ebit_row = safe_row(fin_q, ["EBIT", "Operating Income"])
        ebit_ttm = float(ebit_row.iloc[:4].sum()) if ebit_row is not None else 0.0
    else:
        ni_ttm = get_first(tk.financials, ["Net Income", "Net Income Common Stockholders"])
        ebit_ttm = get_first(tk.financials, ["EBIT", "Operating Income"])

    return {
        "ticker": ticker,
        "name": info.get("longName") or info.get("shortName") or ticker,
        "sector": info.get("sector") or "-",
        "industry": info.get("industry") or "-",
        "market_cap": market_cap,
        "sigma_E": sigma_E,
        "short_term_debt": short_term_debt,
        "long_term_debt": long_term_debt,
        "total_debt": total_debt,
        "total_assets": total_assets,
        "total_liab": total_liab,
        "current_assets": current_assets,
        "current_liab": current_liab,
        "ni_ttm": ni_ttm,
        "ebit_ttm": ebit_ttm,
    }


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def merton_pd_1y(E, sigma_E, STD, LTD, r=0.045, T=1.0):
    D = STD + 0.5 * LTD
    if D <= 0:
        return 0.0

    def eqs(x):
        V, s = x
        if V <= 0 or s <= 0:
            return [1e9, 1e9]
        d1 = (np.log(V / D) + (r + 0.5 * s ** 2) * T) / (s * np.sqrt(T))
        d2 = d1 - s * np.sqrt(T)
        return [V * norm.cdf(d1) - D * np.exp(-r * T) * norm.cdf(d2) - E,
                norm.cdf(d1) * s * V - sigma_E * E]

    V, s = fsolve(eqs, [E + D, sigma_E * E / (E + D)], full_output=False)
    DD = (np.log(V / D) + (r - 0.5 * s ** 2) * T) / (s * np.sqrt(T))
    return float(norm.cdf(-DD))


def zmijewski_pd(ni, ta, tl, ca, cl):
    if ta <= 0:
        return None
    roa = ni / ta
    lev = tl / ta
    liq = (ca / cl) if cl > 0 else 0
    X = -4.336 - 4.513 * roa + 5.679 * lev + 0.004 * liq
    return float(1 / (1 + math.exp(-X)))


def hybrid_pd_1y(market_cap, total_debt, pd_merton, pd_acct, threshold=0.20):
    if market_cap <= 0:
        return None
    lev = total_debt / market_cap
    w = min(1.0, lev / threshold)
    return {"lev": lev, "w_merton": w, "pd_hybrid": w * pd_merton + (1 - w) * pd_acct}


def creditgrades_pd(E, sigma_E, total_debt, lbar=0.50, lambda_p=0.30, T=1.0):
    if total_debt <= 0:
        return 0.0
    sigma_V = sigma_E * E / (E + lbar * total_debt)
    d = (E + lbar * total_debt) / (lbar * total_debt) * math.exp(lambda_p ** 2)
    A_T = math.sqrt(sigma_V ** 2 * T + lambda_p ** 2)
    ln_d = math.log(d)
    P_surv = norm.cdf(-A_T / 2 + ln_d / A_T) - d * norm.cdf(-A_T / 2 - ln_d / A_T)
    P_surv = max(0.0, min(1.0, P_surv))
    return 1.0 - P_surv


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def compound_pd(pd_1y, years):
    """Convert 1-year PD to T-year cumulative PD under constant-hazard assumption."""
    if pd_1y >= 1.0:
        return 1.0
    return 1 - (1 - pd_1y) ** years


def forward_conditional(pd_1y, pd_3y):
    """P(default in months 12-36 | survived year 1)."""
    if pd_1y >= 1.0:
        return float("nan")
    return (pd_3y - pd_1y) / (1 - pd_1y)


def fmt_money(x):
    if x == 0:
        return "$0"
    sign = "-" if x < 0 else ""
    ax = abs(x)
    if ax >= 1e9:
        return f"{sign}${ax/1e9:.2f}B"
    if ax >= 1e6:
        return f"{sign}${ax/1e6:.1f}M"
    if ax >= 1e3:
        return f"{sign}${ax/1e3:.1f}K"
    return f"{sign}${ax:.0f}"


def fmt_pct(x):
    if x is None or (isinstance(x, float) and (math.isnan(x))):
        return "n/a"
    if x < 0.0001:
        return f"{x*100:.4f}%"
    if x < 0.01:
        return f"{x*100:.2f}%"
    return f"{x*100:.1f}%"


def assess(ticker, overrides=None):
    overrides = overrides or {}
    d = pull_inputs(ticker)

    # Apply overrides
    for k, v in overrides.items():
        if k in d and v is not None:
            d[k] = v

    if d["market_cap"] <= 0:
        print(f"\n[ERROR] {ticker}: no market cap available. Skipping.\n")
        return

    leverage = d["total_debt"] / d["market_cap"]

    # ----- HEADER -----
    bar = "=" * 72
    print(f"\n{bar}")
    print(f" BANKRUPTCY RISK - {d['name']} ({ticker})")
    print(f" {d['sector']} / {d['industry']}")
    print(bar)

    # ----- METHOD SELECTION -----
    if leverage < 0.10:
        method = "hybrid"
        method_label = "Hybrid PD (Merton + Zmijewski accounting blend)"
        method_reason = (f"Leverage {leverage:.1%} < 10% -> debt is too small "
                         f"for Merton alone; blend with accounting model")
    else:
        method = "creditgrades"
        method_label = "CreditGrades (fat-tail, first-passage credit PD)"
        method_reason = (f"Leverage {leverage:.1%} >= 10% -> use fat-tail "
                         f"structural credit model")

    # ----- COMPUTE -----
    if method == "hybrid":
        pd_m = merton_pd_1y(d["market_cap"], d["sigma_E"],
                             d["short_term_debt"], d["long_term_debt"])
        pd_z = zmijewski_pd(d["ni_ttm"], d["total_assets"], d["total_liab"],
                             d["current_assets"], d["current_liab"])
        if pd_z is None:
            print("\n[ERROR] Could not compute Zmijewski (missing total assets).\n")
            return
        h = hybrid_pd_1y(d["market_cap"], d["total_debt"], pd_m, pd_z)
        pd_12mo = h["pd_hybrid"]
        breakdown = (f"Hybrid 1y PD = {h['w_merton']:.0%} x Merton ({fmt_pct(pd_m)}) "
                     f"+ {1-h['w_merton']:.0%} x Zmijewski ({fmt_pct(pd_z)}) "
                     f"= {fmt_pct(pd_12mo)}")
    else:  # creditgrades
        pd_12mo = creditgrades_pd(d["market_cap"], d["sigma_E"], d["total_debt"], T=1.0)
        # Also compute Merton as cross-check
        pd_m = merton_pd_1y(d["market_cap"], d["sigma_E"],
                             d["short_term_debt"], d["long_term_debt"])
        breakdown = (f"CreditGrades 1y PD: {fmt_pct(pd_12mo)} "
                     f"(Merton cross-check: {fmt_pct(pd_m)})")

    pd_36mo = compound_pd(pd_12mo, 3)
    pd_forward = forward_conditional(pd_12mo, pd_36mo)

    # ----- HEADLINE OUTPUT -----
    print(f"\n  P(bankrupt within 12 months):        {fmt_pct(pd_12mo):>8}")
    print(f"  P(bankrupt within 36 months):        {fmt_pct(pd_36mo):>8}    (cumulative)")
    print(f"  P(bankrupt during months 12-36):     {fmt_pct(pd_forward):>8}    (if it survives year 1)")

    # ----- METHOD DETAIL -----
    print(f"\n  Method: {method_label}")
    print(f"  Reason: {method_reason}")
    print(f"  Math:   {breakdown}")
    print(f"  Note:   36-month figure assumes the annual bankruptcy rate stays")
    print(f"          constant (no info on how risk evolves over years 2-3).")

    # ----- INPUTS -----
    print(f"\n  Inputs (from yfinance):")
    print(f"    Market cap:                  {fmt_money(d['market_cap'])}")
    print(f"    Total debt:                  {fmt_money(d['total_debt'])}")
    print(f"    Leverage (debt / market cap): {leverage:.1%}")
    print(f"    Equity vol (252d annual):    {d['sigma_E']:.1%}")
    print(f"    Total assets:                {fmt_money(d['total_assets'])}")
    print(f"    Total liabilities:           {fmt_money(d['total_liab'])}")
    if d["current_liab"]:
        print(f"    Current ratio (CA/CL):       {d['current_assets']/d['current_liab']:.2f}")
    print(f"    Net income (TTM):            {fmt_money(d['ni_ttm'])}")
    print(f"    EBIT (TTM):                  {fmt_money(d['ebit_ttm'])}")

    # ----- WARNINGS -----
    warnings_list = []
    if d["ni_ttm"] > 0 and d["ebit_ttm"] < 0:
        warnings_list.append(
            "Net Income is POSITIVE but EBIT is NEGATIVE. This usually means "
            "one-time gains (discontinued ops, asset sales) are inflating NI. "
            "The bankruptcy probability is likely UNDERSTATED.\n"
            "    To fix: re-run with --ni <continuing-ops NI> (typically negative).")
    if d["sigma_E"] > 1.0:
        warnings_list.append(
            f"Equity volatility is very high ({d['sigma_E']:.0%} annualized). "
            "Recent trading was unusually volatile. Bankruptcy probabilities are "
            "more uncertain than normal.")
    if d["total_debt"] == 0:
        warnings_list.append(
            "No debt found on balance sheet. Credit-default models are degenerate "
            "here; the only failure mode is operational (cash burn -> equity raise "
            "or wind-down).")
    if warnings_list:
        print(f"\n  CAVEATS:")
        for w in warnings_list:
            print(f"    * {w}")

    print()


def main():
    p = argparse.ArgumentParser(description="Bankruptcy probability check.")
    p.add_argument("tickers", nargs="+", help="Ticker symbols (e.g., LFMD HNI)")
    p.add_argument("--ni", type=float, default=None,
                   help="Override Net Income TTM (e.g., continuing-ops)")
    p.add_argument("--ebit", type=float, default=None, help="Override EBIT TTM")
    p.add_argument("--vol", type=float, default=None,
                   help="Override annualized equity volatility (e.g., 0.40)")
    p.add_argument("--debt", type=float, default=None, help="Override total debt")
    p.add_argument("--mcap", type=float, default=None, help="Override market cap")
    args = p.parse_args()

    overrides = {}
    if args.ni is not None:
        overrides["ni_ttm"] = args.ni
    if args.ebit is not None:
        overrides["ebit_ttm"] = args.ebit
    if args.vol is not None:
        overrides["sigma_E"] = args.vol
    if args.debt is not None:
        overrides["total_debt"] = args.debt
        # Split: 20% STD, 80% LTD (conservative-ish default)
        overrides["short_term_debt"] = args.debt * 0.2
        overrides["long_term_debt"] = args.debt * 0.8
    if args.mcap is not None:
        overrides["market_cap"] = args.mcap

    # Only apply CLI overrides if exactly one ticker (otherwise it's ambiguous)
    apply_overrides = overrides if len(args.tickers) == 1 else {}
    if overrides and len(args.tickers) > 1:
        print("[warn] CLI overrides ignored when multiple tickers given. "
              "Run one ticker at a time to override inputs.\n")

    for tk in args.tickers:
        assess(tk, overrides=apply_overrides)


if __name__ == "__main__":
    main()
