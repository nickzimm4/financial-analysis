"""Currency-aware amount rendering for credit memos.

yfinance returns financials in the issuer's reporting currency. For non-US
listings (KOSPI, LSE, TSE, etc.) the raw figures are in local currency —
labelling them with "$" misleads the reader. This module detects the
currency from the ticker suffix and/or yfinance metadata, fetches a live
FX rate (with static fallback), and renders amounts with the correct
local symbol plus an approximate USD equivalent.

Standalone module — does NOT mutate credit_analysis.py. Wire in via the
INTEGRATION SPEC returned with the task brief.

Public API:
  detect_currency_from_ticker(ticker) -> str
  fetch_fx_to_usd(currency) -> tuple[float, str]
  resolve_currency_info(ticker, yf_currency=None) -> CurrencyInfo
  render_amount(amount, currency_info, show_usd=True, decimals=1,
                negative_suffix="") -> str

Usage:
  >>> info = resolve_currency_info("091810.KS", yf_currency="KRW")
  >>> render_amount(1_798_180_000_000, info)
  '₩1.8T (~$1.4B USD)'
  >>> info_us = resolve_currency_info("CCL", yf_currency="USD")
  >>> render_amount(26_980_000_000, info_us)
  '$27.0B'
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

SUFFIX_TO_CURRENCY = {
    ".KS": "KRW",      # KOSPI
    ".KQ": "KRW",      # KOSDAQ
    ".L":  "GBP",      # London
    ".TO": "CAD",      # Toronto
    ".V":  "CAD",      # TSX Venture
    ".HK": "HKD",      # Hong Kong
    ".T":  "JPY",      # Tokyo
    ".SS": "CNY",      # Shanghai
    ".SZ": "CNY",      # Shenzhen
    ".AX": "AUD",      # Australia
    ".NZ": "NZD",      # New Zealand
    ".SI": "SGD",      # Singapore
    ".BO": "INR",      # Bombay
    ".NS": "INR",      # NSE India
    ".SA": "BRL",      # São Paulo
    ".MX": "MXN",      # Mexico
    ".DE": "EUR",      # Frankfurt
    ".PA": "EUR",      # Paris
    ".MI": "EUR",      # Milan
    ".AS": "EUR",      # Amsterdam
    ".BR": "EUR",      # Brussels
    ".LS": "EUR",      # Lisbon
    ".MC": "EUR",      # Madrid
    ".IR": "EUR",      # Dublin
    ".HE": "EUR",      # Helsinki
    ".CO": "DKK",      # Copenhagen
    ".OL": "NOK",      # Oslo
    ".ST": "SEK",      # Stockholm
    ".SW": "CHF",      # Switzerland
    ".VI": "EUR",      # Vienna
    ".WA": "PLN",      # Warsaw
    ".IS": "TRY",      # Istanbul
    ".TA": "ILS",      # Tel Aviv
    ".JO": "ZAR",      # Johannesburg
}

CURRENCY_SYMBOLS = {
    "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CNY": "¥",
    "KRW": "₩", "INR": "₹", "CHF": "Fr", "CAD": "C$", "AUD": "A$",
    "HKD": "HK$", "SGD": "S$", "NZD": "NZ$", "MXN": "Mex$", "BRL": "R$",
    "ZAR": "R", "TRY": "₺", "ILS": "₪",
    "SEK": "kr", "NOK": "kr", "DKK": "kr", "PLN": "zł",
}

# Static fallback rates (rough mid-market, 2026). Used when yfinance FX
# fetch fails. Verify before client delivery.
STATIC_FALLBACK_FX_TO_USD = {
    "USD": 1.0,    "EUR": 1.08,  "GBP": 1.27,  "JPY": 0.0067, "CNY": 0.14,
    "KRW": 0.00076, "INR": 0.012, "CHF": 1.15,  "CAD": 0.74,   "AUD": 0.66,
    "HKD": 0.13,    "SGD": 0.75,  "NZD": 0.61,  "MXN": 0.058,  "BRL": 0.20,
    "ZAR": 0.054,   "TRY": 0.031, "ILS": 0.27,
    "SEK": 0.094,   "NOK": 0.094, "DKK": 0.14,  "PLN": 0.25,
}


@dataclass
class CurrencyInfo:
    code: str               # e.g., "KRW", "USD"
    symbol: str             # e.g., "₩", "$"
    fx_to_usd: float        # multiplier: usd_amount = local_amount * fx_to_usd
    fx_source: str          # provenance string
    note: Optional[str] = None


def detect_currency_from_ticker(ticker: str) -> str:
    """Return ISO currency code based on ticker suffix.

    Defaults to USD if no recognized suffix. yfinance currency field is
    a stronger signal — see resolve_currency_info.
    """
    if not ticker:
        return "USD"
    m = re.search(r"\.[A-Z]{1,3}$", ticker.upper())
    if not m:
        return "USD"
    return SUFFIX_TO_CURRENCY.get(m.group(0), "USD")


def fetch_fx_to_usd(currency: str) -> tuple[float, str]:
    """Fetch live FX rate from yfinance (e.g., 'KRWUSD=X').

    Returns (rate, source). `rate` is the multiplier such that
    `usd_amount = local_amount * rate`. Falls back to a static table if
    yfinance fails.
    """
    currency = currency.upper()
    if currency == "USD":
        return 1.0, "1.0 (USD)"

    try:
        import yfinance as yf
        pair = f"{currency}USD=X"
        tk = yf.Ticker(pair)
        hist = tk.history(period="5d")
        closes = hist["Close"].dropna()
        if len(closes) == 0:
            raise ValueError("empty close history")
        rate = float(closes.iloc[-1])
        if not (rate > 0):
            raise ValueError(f"non-positive rate {rate}")
        return rate, f"yfinance {pair} (latest close)"
    except Exception:
        fallback = STATIC_FALLBACK_FX_TO_USD.get(currency)
        if fallback is None:
            # Unknown currency — last-ditch 1.0 so we at least render the
            # local figure without crashing. Note flags the issue.
            return 1.0, f"unknown currency {currency}; FX=1.0 placeholder"
        return fallback, "static fallback rate (verify before client delivery)"


def resolve_currency_info(ticker: Optional[str], yf_currency: Optional[str] = None) -> CurrencyInfo:
    """Return CurrencyInfo for a company.

    Priority: yf_currency (if recognized) > ticker suffix > USD default.
    yfinance is authoritative when present because dual listings and ADRs
    can mislead suffix-based detection.
    """
    code: Optional[str] = None
    note: Optional[str] = None

    if yf_currency:
        candidate = yf_currency.strip().upper()
        if candidate:
            code = candidate
            if candidate not in CURRENCY_SYMBOLS and candidate not in STATIC_FALLBACK_FX_TO_USD:
                note = f"unrecognized yf currency '{candidate}'; rendering with code prefix"

    if code is None:
        code = detect_currency_from_ticker(ticker or "")

    symbol = CURRENCY_SYMBOLS.get(code, code + " ")
    fx, source = fetch_fx_to_usd(code)
    return CurrencyInfo(code=code, symbol=symbol, fx_to_usd=fx, fx_source=source, note=note)


def _abbrev(amount: float, decimals: int) -> str:
    """Abbreviate a positive amount with K/M/B/T suffix."""
    a = abs(amount)
    if a >= 1e12:
        return f"{amount / 1e12:.{decimals}f}T"
    if a >= 1e9:
        return f"{amount / 1e9:.{decimals}f}B"
    if a >= 1e6:
        return f"{amount / 1e6:.{decimals}f}M"
    if a >= 1e3:
        return f"{amount / 1e3:.{decimals}f}K"
    return f"{amount:.{decimals}f}"


def render_amount(amount: float, currency_info: CurrencyInfo,
                  show_usd: bool = True, decimals: int = 1,
                  negative_suffix: str = "") -> str:
    """Render an amount in local currency with optional USD equivalent.

    Negatives are wrapped in parens per accounting convention. When the
    currency is non-USD and show_usd is True, appends "(~$X.XB USD)".

    Examples:
        render_amount(1_798_180_000_000, krw_info)
            -> "₩1.8T (~$1.4B USD)"
        render_amount(2_400_000, usd_info)
            -> "$2.4M"
        render_amount(-91_000_000_000, krw_info, negative_suffix=" loss")
            -> "(₩91.0B) (~$69.2M USD loss)"
    """
    if amount is None:
        return "n/a"

    sym = currency_info.symbol
    is_neg = amount < 0
    abbr_local = _abbrev(abs(amount), decimals)
    local_str = f"({sym}{abbr_local})" if is_neg else f"{sym}{abbr_local}"

    if not show_usd or currency_info.code == "USD":
        return local_str

    usd_amount = abs(amount) * currency_info.fx_to_usd
    usd_abbr = _abbrev(usd_amount, decimals)
    suffix = negative_suffix if is_neg else ""
    return f"{local_str} (~$" + usd_abbr + f" USD{suffix})"
