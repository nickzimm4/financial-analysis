"""Excel-spread reader for credit_analysis.CompanyFinancials.

Reads the institutional financial-spread workbooks produced by the
financial-spread skill (see ../financial_spread_skills_md.md) and produces
a populated CompanyFinancials dataclass plus optional history.

The spread layout — per the skill — is:
  Row 2: Title
  Row 3: Company Identifier (e.g. "NYSE:HNI")
  Rows 4-7: Name, Industry, Market Cap, TEV (label in col A or B; value next col)
  Row 10 (or 11): Period headers (FY-4..FY0, LTM)
  Row 11 (or 12): Period end dates
  Row 13 (or 15): INCOME STATEMENT section header
  Rows 14-27: IS line items
  Row 28: Adj. EBITDA
  Row 29: BALANCE SHEET section header
  Rows 30-43: BS line items
  Row 44: CASH FLOW section header
  Rows 45-52: CF line items
The reader does NOT assume the row offsets are exact — instead it scans
column A and B for label matches via a fuzzy alias table. This handles
the LFMD/SAP variant (label column = A, period row = 11) just as well
as the HNI variant (label column = B, period row = 10).

Currency convention: the spread layout uses $M. Output values are
multiplied by 1e6 to express in DOLLARS, consistent with the
CompanyFinancials convention in credit_analysis.py.

Requirements:
  pip install openpyxl

Usage:
  >>> from credit_analysis_excel import read_spread, discover_layout
  >>> result = read_spread(r"C:\\path\\to\\HNI Financial Spread.xlsx",
  ...                       period="LTM", extract_history=True)
  >>> fin = result.financials      # CompanyFinancials, populated
  >>> print(fin.company_name, fin.ticker, fin.sales_ttm)
  >>> for hist, label in zip(result.historical_financials,
  ...                        result.historical_period_labels):
  ...     print(label, hist.sales_ttm)
  >>>
  >>> # Debug a non-standard spread
  >>> rpt = discover_layout(r"C:\\path\\to\\weird_spread.xlsx")
  >>> print(rpt["period_columns"], rpt["matched_rows"], rpt["unmatched_labels"])

  >>> # Feed into the credit analyzer
  >>> from credit_analysis import analyze
  >>> out = analyze(result.financials)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

@dataclass
class ExcelReadResult:
    """Result of reading a financial spread Excel file.

    Attributes:
        financials: CompanyFinancials populated from the selected period column.
        period_read: The period label actually used (e.g. "LTM", "FY0", "FY2025").
        n_historical_periods: Number of prior periods extracted.
        historical_financials: list[CompanyFinancials], oldest -> newest, EXCLUDING
            the current period. Empty if extract_history=False.
        historical_period_labels: parallel list of period labels.
        sheet_used: Name of the worksheet that was read.
        row_mapping: dict mapping CompanyFinancials field name to (sheet_row, sheet_col)
            for transparency. col is the letter, row is the integer.
        notes: list[str] of warnings, ambiguities, missing fields.
    """
    financials: Any                       # CompanyFinancials, but imported lazily
    period_read: str
    n_historical_periods: int
    historical_financials: list           # list[CompanyFinancials]
    historical_period_labels: list
    sheet_used: str
    row_mapping: dict
    notes: list


# ---------------------------------------------------------------------------
# Label aliases — fuzzy matching from row labels to CompanyFinancials fields
# ---------------------------------------------------------------------------
# Each canonical key maps to a list of regex patterns. We match
# case-insensitively after stripping leading/trailing whitespace and bullets.
# The patterns are ordered by preference — first match wins.

_INCOME_STATEMENT_ALIASES: dict[str, list[str]] = {
    "sales_ttm": [
        r"^total revenue$",
        r"^net sales$",
        r"^revenue$",
        r"^revenues$",
        r"^sales$",
        r"^total sales$",
        r"^operating revenue$",
    ],
    "ebit_ttm": [
        r"^operating income( \(loss\))?$",
        r"^op(\.|erating)? income$",
        r"^opinc$",
        r"^ebit$",
        r"^operating profit$",
    ],
    "ebitda_ttm": [
        r"^ebitda$",
        r"^ebitda \(opinc \+ d&a\)$",
        r"^ebitda \(op\.? \+ d&a\)$",
    ],
    "_adj_ebitda": [
        r"^adj\.?\s*ebitda$",
        r"^adjusted ebitda$",
        r"^adj\.?\s*ebitda\s*[–—\-]\s*v1.*$",  # SAP V1 default
    ],
    "interest_expense_ttm": [
        r"^net interest expense$",
        r"^interest expense$",
        r"^intexp$",
        r"^int\.? exp\.?$",
        r"^finance costs?$",
    ],
    "net_income_continuing_ops": [
        r"^ni from continuing ops$",
        r"^net income\s*[–—\-]\s*continuing ops$",
        r"^net income\s*from\s*continuing\s*ops$",
        r"^net income\s*\(continuing ops\)$",
        r"^net income$",
        r"^net income \(reported\)$",
        r"^ni$",
    ],
    "_dna": [
        r"^d&a$",
        r"^depreciation & amortization$",
        r"^depreciation and amortization$",
        r"^d\&a$",
    ],
}

_BALANCE_SHEET_ALIASES: dict[str, list[str]] = {
    "cash_and_equivalents": [
        r"^cash & st investments$",
        r"^cash \+ st inv\.?$",
        r"^cash and st investments$",
        r"^cash & cash equivalents$",
        r"^cash and cash equivalents$",
        r"^cash$",
    ],
    "current_assets": [
        r"^total current assets$",
        r"^tca$",
    ],
    "total_assets": [
        r"^total assets$",
        r"^ta$",
    ],
    "current_liabilities": [
        r"^total current liabilities$",
        r"^tcl$",
    ],
    "long_term_debt": [
        r"^long.?term debt$",
        r"^long.?term debt \+ cap leases$",
        r"^ltd$",
        r"^long.?term borrowings?$",
        r"^non.?current debt$",
        r"^total non.?current borrowings?$",
    ],
    "total_debt": [
        r"^total debt$",
        r"^total borrowings.*$",
        r"^totdebt$",
    ],
    "total_liabilities": [
        r"^total liabilities$",
        r"^totliab$",
    ],
    "equity_value": [
        r"^total equity$",
        r"^total stockholders'? equity$",
        r"^totequity$",
        r"^shareholders'? equity$",
        r"^total shareholders'? equity$",
    ],
    "short_term_debt": [
        r"^short.?term debt$",
        r"^current portion of long.?term debt$",
        r"^current portion of borrowings?$",
        r"^current debt$",
        r"^std$",
    ],
    "retained_earnings": [
        r"^retained earnings$",
        r"^retained earnings \(accumulated deficit\)$",
        r"^accumulated deficit$",
    ],
}

_CASH_FLOW_ALIASES: dict[str, list[str]] = {
    "fcf_ttm": [
        r"^free cash flow$",
        r"^levered free cash flow$",
        r"^fcf$",
    ],
}

# Combined for discovery (key -> patterns)
_ALL_ALIASES: dict[str, list[str]] = {
    **_INCOME_STATEMENT_ALIASES,
    **_BALANCE_SHEET_ALIASES,
    **_CASH_FLOW_ALIASES,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PERIOD_RE = re.compile(
    r"^\s*("
    r"FY[\-–—]?\d+"           # FY-4, FY0, FY2025, FY22
    r"|LTM"                              # LTM
    r"|TTM"                              # TTM
    r"|Q\d[\s'\d]*"                      # Q1'25
    r"|LTM\s+\d+[\/\-]\d+"               # LTM 12/25, LTM 3/26
    r")\b.*$",
    re.IGNORECASE,
)


def _norm_label(s: Any) -> str:
    """Normalize a label cell for matching: lowercase, strip bullets/whitespace."""
    if s is None:
        return ""
    s = str(s).strip()
    # Strip leading bullets/dashes/spaces
    s = re.sub(r"^[\s–—\-\* ]+", "", s)
    s = re.sub(r"[\s ]+$", "", s)
    return s.lower()


def _looks_like_period(s: Any) -> bool:
    if s is None:
        return False
    return bool(_PERIOD_RE.match(str(s).strip()))


def _canonicalize_period(s: Any) -> str:
    """Convert a raw period header to a canonical label.

    Recognized:
      "FY2025" / "FY25" / "FY-1" / "FY0" / "LTM" / "LTM 12/25" / "Q1'25"
    """
    if s is None:
        return ""
    text = str(s).strip()
    m = re.match(r"^\s*(LTM|TTM)\b.*$", text, re.IGNORECASE)
    if m:
        # preserve any trailing date hint
        return text.upper()
    m = re.match(r"^\s*FY[\-–—]?(\d+)\s*$", text, re.IGNORECASE)
    if m:
        return f"FY{m.group(1)}"
    m = re.match(r"^\s*Q\d.*$", text, re.IGNORECASE)
    if m:
        return text
    return text


def _to_float(v: Any) -> Optional[float]:
    """Parse a cell value as a float, returning None for empty / na / non-numeric."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (v != v):  # NaN
            return None
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if s.lower() in {"n/a", "na", "n.a.", "-", "—", "–", "nm", "nmf"}:
        return None
    # Strip $ , and parentheses-for-negative
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    s = s.replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        f = float(s)
        return -f if neg else f
    except ValueError:
        return None


def _column_letter(col_idx: int) -> str:
    """1 -> A, 27 -> AA, etc. Used so row_mapping has letter+row pairs."""
    s = ""
    while col_idx > 0:
        col_idx, rem = divmod(col_idx - 1, 26)
        s = chr(65 + rem) + s
    return s


def _match_field(label_norm: str, aliases: dict[str, list[str]]) -> Optional[str]:
    """Return the canonical field-key whose regex list matches `label_norm`, else None.

    First match wins (iterated in dict-insertion order).
    """
    for key, patterns in aliases.items():
        for pat in patterns:
            if re.match(pat, label_norm, re.IGNORECASE):
                return key
    return None


def _extract_ticker(identifier: Optional[str]) -> Optional[str]:
    """Pull the ticker from "NYSE:HNI" / "NASDAQ:LFMD" / "NYSE:SAP, XETR:SAP" etc."""
    if not identifier:
        return None
    text = str(identifier).strip()
    m = re.search(r"\b(?:NYSE|NASDAQ|NASDAQGS|NASDAQGM|AMEX|OTC|XETR|LSE|TSX|TSE|HKEX)\s*:\s*([A-Z0-9\.\-]+)",
                  text, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    # Bare ticker fallback
    m = re.match(r"^([A-Z]{1,6})$", text)
    if m:
        return m.group(1)
    return None


# ---------------------------------------------------------------------------
# Layout discovery
# ---------------------------------------------------------------------------

def _find_quarterly_section_start(ws, label_col: int) -> Optional[int]:
    """Return the row at which the quarterly section begins, or None.

    Per the spread skill, the quarterly section header is "QUARTERLY ..."
    starting around row 82. SAP variants place it deeper (row 135). We just
    look for a label cell starting with "quarterly".
    """
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=label_col).value
        if v is None:
            continue
        if str(v).strip().lower().startswith("quarterly"):
            return r
    return None


def _find_label_column(ws, max_scan_row: int = 60) -> int:
    """Choose label column: 1 (A) or 2 (B), whichever has more known-label hits.

    Falls back to column 1 if a tie / no hits.
    """
    counts = {1: 0, 2: 0}
    for col in (1, 2):
        for r in range(1, min(ws.max_row, max_scan_row) + 1):
            v = ws.cell(row=r, column=col).value
            if v is None:
                continue
            label_norm = _norm_label(v)
            if not label_norm:
                continue
            if _match_field(label_norm, _ALL_ALIASES):
                counts[col] += 1
    if counts[2] > counts[1]:
        return 2
    return 1


def _find_period_row(ws, label_col: int, max_scan_row: int = 30) -> Optional[int]:
    """Find the row whose cells (to the right of the label column) look like periods.

    Returns row index or None if no plausible row found.
    """
    best_row = None
    best_count = 0
    for r in range(1, min(ws.max_row, max_scan_row) + 1):
        count = 0
        for c in range(label_col + 1, ws.max_column + 1):
            if _looks_like_period(ws.cell(row=r, column=c).value):
                count += 1
        if count >= 2 and count > best_count:
            best_count = count
            best_row = r
    return best_row


def _detect_period_columns(ws, period_row: int, label_col: int) -> dict[str, int]:
    """Walk the period header row -> {canonical_period: column_index}."""
    out: dict[str, int] = {}
    if period_row is None:
        return out
    for c in range(label_col + 1, ws.max_column + 1):
        v = ws.cell(row=period_row, column=c).value
        if _looks_like_period(v):
            key = _canonicalize_period(v)
            # Avoid overwriting a duplicate period key
            if key and key not in out:
                out[key] = c
    return out


def _scan_label_rows(ws, label_col: int, max_row: Optional[int] = None,
                      stop_row: Optional[int] = None) -> tuple[
    dict[str, int], dict[str, int], list[tuple[int, str]]
]:
    """Walk the label column for the first match per canonical field.

    Args:
        ws: worksheet
        label_col: 1 or 2
        max_row: highest row to scan (default ws.max_row)
        stop_row: hard stop — used to cut off scanning before a quarterly
            section that would otherwise pollute matches.

    Returns:
        is_bs_cf_map: dict canonical-field -> row
        adj_aux_map: dict aux-key (e.g. "_adj_ebitda", "_dna") -> row
        unmatched: list[(row, label)] for labels that look like data rows
                   (i.e., not blank, not section headers) but didn't match.
    """
    if max_row is None:
        max_row = ws.max_row
    if stop_row is not None:
        max_row = min(max_row, stop_row - 1)
    matched: dict[str, int] = {}
    aux: dict[str, int] = {}
    unmatched: list[tuple[int, str]] = []

    section_headers = {
        "income statement", "balance sheet", "cash flow",
        "margins & growth", "leverage & returns", "valuation",
    }

    for r in range(1, max_row + 1):
        v = ws.cell(row=r, column=label_col).value
        if v is None:
            continue
        label = _norm_label(v)
        if not label:
            continue
        # Skip section headers and decorative rows
        if any(label.startswith(h) for h in section_headers):
            continue
        if label.startswith("memo:") or label.startswith("(") or label.startswith("notes"):
            continue
        # Skip period header / company identifier rows
        if label in {"period end", "company identifier", "company name",
                     "industry", "sector / industry", "market cap ($m)",
                     "tev ($m)", "enterprise value ($m)",
                     "last close / 52w range", "last price (adr)",
                     "shares outstanding (m)", "reporting currency",
                     "filing source", "usd/eur rate (avg or end)",
                     "($m unless noted)", "($ in millions)"}:
            continue

        key = _match_field(label, _ALL_ALIASES)
        if key is None:
            unmatched.append((r, str(v).strip()))
            continue

        if key.startswith("_"):
            if key not in aux:
                aux[key] = r
            continue
        if key not in matched:
            matched[key] = r
    return matched, aux, unmatched


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def discover_layout(file_path: str | Path, sheet_name: Optional[str] = None) -> dict:
    """Return a discovery report for a spread workbook.

    Keys:
      sheet: worksheet name read
      label_column: "A" or "B"
      period_row: the row holding period headers
      period_columns: { canonical_period: column_letter }
      matched_rows: { canonical_field: row_number }
      aux_rows: { aux_key (_adj_ebitda, _dna): row_number }
      unmatched_labels: list[(row, raw_label)] — for debugging non-standard rows
      notes: list[str]
    """
    import openpyxl  # local import — only when reader is invoked
    notes: list[str] = []
    wb = openpyxl.load_workbook(file_path, data_only=True, read_only=False)
    if sheet_name is None:
        sheet_name = wb.sheetnames[0]
    elif sheet_name not in wb.sheetnames:
        notes.append(f"sheet '{sheet_name}' not in workbook; using first sheet "
                     f"'{wb.sheetnames[0]}' instead")
        sheet_name = wb.sheetnames[0]
    ws = wb[sheet_name]

    label_col = _find_label_column(ws)
    period_row = _find_period_row(ws, label_col)
    if period_row is None:
        notes.append("no period row detected; using fallback row 10")
        period_row = 10

    period_cols = _detect_period_columns(ws, period_row, label_col)
    qtr_start = _find_quarterly_section_start(ws, label_col)
    matched, aux, unmatched = _scan_label_rows(ws, label_col, stop_row=qtr_start)
    if qtr_start is not None:
        notes.append(f"quarterly section starts at row {qtr_start}; annual scan capped there")

    return {
        "sheet": sheet_name,
        "label_column": _column_letter(label_col),
        "period_row": period_row,
        "period_columns": {k: _column_letter(v) for k, v in period_cols.items()},
        "matched_rows": matched,
        "aux_rows": aux,
        "unmatched_labels": unmatched,
        "quarterly_section_row": qtr_start,
        "notes": notes,
    }


def _read_company_metadata(ws, label_col: int) -> dict:
    """Pull company identifier, name, industry, market cap from rows 2-8.

    Returns dict with keys: title, ticker, company_name, industry, sector,
    market_cap_m, tev_m. Values may be None.
    """
    out: dict[str, Any] = {
        "title": None, "ticker": None, "company_name": None,
        "industry": None, "sector": None,
        "market_cap_m": None, "tev_m": None,
    }
    # Title is the first non-empty cell in row 2
    for c in range(1, ws.max_column + 1):
        v = ws.cell(row=2, column=c).value
        if v is not None and str(v).strip():
            out["title"] = str(v).strip()
            break

    # Scan rows 3-9 in label column for known labels, take next non-empty cell as value
    for r in range(3, 10):
        label = _norm_label(ws.cell(row=r, column=label_col).value)
        if not label:
            continue
        value_cell = None
        for c in range(label_col + 1, ws.max_column + 1):
            cv = ws.cell(row=r, column=c).value
            if cv is not None and str(cv).strip():
                value_cell = cv
                break
        if value_cell is None:
            continue
        if "company identifier" in label or "identifier" in label:
            out["ticker"] = _extract_ticker(str(value_cell))
        elif "company name" in label or label == "name":
            out["company_name"] = str(value_cell).strip()
        elif "industry" in label:
            text = str(value_cell).strip()
            if "/" in text:
                # "Healthcare / Health Information Services"
                parts = [p.strip() for p in text.split("/", 1)]
                out["sector"] = parts[0] or None
                out["industry"] = parts[1] if len(parts) > 1 else None
            else:
                out["industry"] = text
        elif "sector" in label:
            out["sector"] = str(value_cell).strip()
        elif "market cap" in label:
            out["market_cap_m"] = _to_float(value_cell)
        elif "tev" in label or "enterprise value" in label:
            out["tev_m"] = _to_float(value_cell)

    # Fallback: derive ticker from title "LifeMD, Inc. (NASDAQ:LFMD)..."
    if not out["ticker"] and out["title"]:
        out["ticker"] = _extract_ticker(out["title"])

    return out


def _build_financials_for_column(
    CompanyFinancials,            # the class (passed in to avoid circular import)
    ws,
    col_idx: int,
    period_label: str,
    matched: dict,
    aux: dict,
    meta: dict,
    *,
    is_private: bool,
    is_manufacturer: bool,
    company_name_override: Optional[str],
    millions_scale: float = 1e6,
) -> tuple[Any, list[str]]:
    """Construct one CompanyFinancials from a single period column."""
    col_notes: list[str] = []

    def read(field_key: str) -> Optional[float]:
        row = matched.get(field_key)
        if row is None:
            return None
        return _to_float(ws.cell(row=row, column=col_idx).value)

    def read_aux(key: str) -> Optional[float]:
        row = aux.get(key)
        if row is None:
            return None
        return _to_float(ws.cell(row=row, column=col_idx).value)

    def scale(x: Optional[float]) -> Optional[float]:
        if x is None:
            return None
        return x * millions_scale

    # Income statement
    sales = scale(read("sales_ttm"))
    ebit = scale(read("ebit_ttm"))
    ebitda = scale(read("ebitda_ttm"))
    if ebitda is None:
        adj = scale(read_aux("_adj_ebitda"))
        if adj is not None:
            ebitda = adj
            col_notes.append(
                f"period {period_label}: standard EBITDA missing; using Adj. EBITDA as fallback"
            )
    # If both are present, just keep standard EBITDA and note Adj. EBITDA is also available
    elif aux.get("_adj_ebitda") is not None:
        col_notes.append(f"period {period_label}: Adj. EBITDA available on row {aux['_adj_ebitda']}")

    int_exp = scale(read("interest_expense_ttm"))
    if int_exp is not None and int_exp < 0:
        # Some spreads (SAP) record finance costs as negative
        int_exp = abs(int_exp)
    ni_cont = scale(read("net_income_continuing_ops"))

    # Balance sheet
    cash = scale(read("cash_and_equivalents")) or 0.0
    ta = scale(read("total_assets"))
    tl = scale(read("total_liabilities"))
    ca = scale(read("current_assets"))
    cl = scale(read("current_liabilities"))
    ltd = scale(read("long_term_debt")) or 0.0
    total_debt = scale(read("total_debt")) or 0.0
    std = scale(read("short_term_debt"))
    if std is None:
        if total_debt > 0 and ltd > 0:
            inferred = total_debt - ltd
            std = max(0.0, inferred)
        else:
            std = 0.0
            if total_debt == 0 and ltd == 0:
                col_notes.append(
                    f"period {period_label}: no debt rows found; std/ltd/total_debt all 0"
                )
    re_val = scale(read("retained_earnings"))
    if re_val is None:
        col_notes.append(f"period {period_label}: retained_earnings not found in spread")

    book_equity = scale(read("equity_value")) or 0.0

    # Equity value: public -> prefer market cap; private -> book equity
    if is_private:
        equity_value = book_equity
    else:
        if meta.get("market_cap_m") is not None:
            equity_value = meta["market_cap_m"] * millions_scale
        elif book_equity > 0:
            equity_value = book_equity
            col_notes.append(
                f"period {period_label}: public company but no market cap in metadata; "
                "using book equity"
            )
        else:
            equity_value = 0.0

    # Cash flow
    fcf = scale(read("fcf_ttm"))

    # Company name precedence: arg > metadata > file basename (resolved by caller)
    name = company_name_override or meta.get("company_name") or meta.get("title") or "Unknown"

    fin = CompanyFinancials(
        company_name=name,
        ticker=meta.get("ticker"),
        is_private=is_private,
        industry=meta.get("industry"),
        sector=meta.get("sector"),
        is_manufacturer=is_manufacturer,
        short_term_debt=std,
        long_term_debt=ltd,
        total_debt=total_debt if total_debt > 0 else (std + ltd),
        equity_value=equity_value,
        sales_ttm=sales,
        ebit_ttm=ebit,
        ebitda_ttm=ebitda,
        interest_expense_ttm=int_exp,
        net_income_continuing_ops=ni_cont,
        cash_and_equivalents=cash,
        fcf_ttm=fcf,
        total_assets=ta,
        total_liabilities=tl,
        current_assets=ca,
        current_liabilities=cl,
        retained_earnings=re_val,
    )
    return fin, col_notes


def _choose_period_column(
    period_request: str,
    period_columns: dict[str, int],
    notes: list[str],
) -> tuple[Optional[str], Optional[int]]:
    """Pick which period column populates the primary financials.

    Preference order if period_request='LTM':
      1) any key starting with 'LTM' or 'TTM' (case-insensitive)
      2) the highest-numbered FY key
    Otherwise:
      1) exact match on period_request (case-insensitive)
      2) prefix match (e.g. period_request='LTM' matches 'LTM 12/25')
      3) fall back to highest FY
    """
    if not period_columns:
        return None, None

    keys = list(period_columns.keys())
    req = period_request.strip().upper()

    # Exact (case-insensitive)
    for k in keys:
        if k.strip().upper() == req:
            return k, period_columns[k]

    # Prefix (LTM matches LTM 12/25)
    if req in {"LTM", "TTM"}:
        for k in keys:
            ku = k.strip().upper()
            if ku.startswith("LTM") or ku.startswith("TTM"):
                return k, period_columns[k]
        # Fallback: highest FY
        fy_keys = [k for k in keys if k.upper().startswith("FY")]
        if fy_keys:
            chosen = _sort_fy_keys(fy_keys)[-1]
            notes.append(
                f"requested period 'LTM' not present; falling back to most-recent FY '{chosen}'"
            )
            return chosen, period_columns[chosen]
    else:
        # Generic prefix match
        for k in keys:
            if k.strip().upper().startswith(req):
                return k, period_columns[k]
        # Last resort
        notes.append(f"requested period '{period_request}' not present; using first available '{keys[0]}'")
        return keys[0], period_columns[keys[0]]

    return None, None


def _sort_fy_keys(fy_keys: list[str]) -> list[str]:
    """Sort FY keys by numeric year/index. Handles FY-4..FY0 and FY2020..FY2025 mixed."""
    def fy_num(k: str) -> int:
        m = re.match(r"FY[\-–—]?(\d+)$", k.upper())
        if not m:
            return -10000
        n = int(m.group(1))
        # FY-4, FY-3 in the negative-indexed convention come back as positive ints
        # via the raw match; canonicalization stripped the sign. Heuristic:
        # values < 100 are relative indexes (FY-4..FY0), >=100 are years.
        return n
    return sorted(fy_keys, key=fy_num)


_YF_SUPPLEMENT_FIELDS = (
    # Always-supplement when missing on spread:
    "retained_earnings",
    "equity_vol",
    "equity_vol_90d",
    "last_price",
    "ret_1y",
    # Frequently incomplete in templates — supplement only when missing:
    "sales_ttm",
    "ebitda_ttm",
    "ebit_ttm",
    "interest_expense_ttm",
    "net_income_continuing_ops",
)


def _supplement_from_yfinance(fin, notes: list) -> bool:
    """Fill missing fields on `fin` by pulling from yfinance.

    Only runs when fin.ticker is set and is_private is False. Reuses
    credit_analysis.fetch_public_company_financials to avoid re-implementing
    the yfinance plumbing. Returns True if any fields were filled.

    Fields supplemented: retained_earnings, equity_vol, equity_vol_90d,
    last_price, ret_1y, plus sales/EBITDA/EBIT/IntExp/NI if missing on spread.
    """
    if not fin.ticker or fin.is_private:
        return False
    try:
        from credit_analysis import fetch_public_company_financials  # lazy
    except Exception as e:
        notes.append(f"yfinance supplement skipped: cannot import helper ({e})")
        return False
    try:
        yf_fin = fetch_public_company_financials(fin.ticker)
    except Exception as e:
        notes.append(f"yfinance supplement skipped: fetch failed for {fin.ticker} ({e})")
        return False

    filled = []
    for field in _YF_SUPPLEMENT_FIELDS:
        current = getattr(fin, field, None)
        if current is None or current == 0.0 and field in (
            "retained_earnings",  # 0 is unusual but valid for retained earnings
        ):
            yf_val = getattr(yf_fin, field, None)
            if yf_val is not None:
                setattr(fin, field, yf_val)
                filled.append(field)
    if filled:
        notes.append(
            f"yfinance supplement for {fin.ticker}: filled "
            + ", ".join(filled)
        )
    return bool(filled)


def _apply_overrides(fin, overrides: dict, notes: list) -> None:
    """Apply caller-supplied field overrides to a CompanyFinancials.

    Used to inject fields that aren't in the spread and can't be fetched
    (typical case: retained earnings for private companies).
    """
    if not overrides:
        return
    applied = []
    skipped = []
    for k, v in overrides.items():
        if hasattr(fin, k):
            setattr(fin, k, v)
            applied.append(k)
        else:
            skipped.append(k)
    if applied:
        notes.append(f"applied {len(applied)} overrides: " + ", ".join(applied))
    if skipped:
        notes.append(f"ignored {len(skipped)} unknown override keys: " + ", ".join(skipped))


def read_spread(
    file_path: str | Path,
    sheet_name: Optional[str] = None,
    period: str = "LTM",
    extract_history: bool = True,
    company_name: Optional[str] = None,
    is_private: bool = False,
    is_manufacturer: bool = False,
    supplement_from_yfinance: bool = True,
    overrides: Optional[dict] = None,
) -> ExcelReadResult:
    """Read a financial spread workbook and populate CompanyFinancials.

    Args:
        file_path: path to .xlsx
        sheet_name: if None, uses the first sheet
        period: which period column populates the primary financials.
                Default 'LTM'; falls back to most-recent FY if LTM not present.
        extract_history: if True, also build historical_financials list for
            every prior period column (oldest -> newest, excluding the current).
        company_name: override the company name (otherwise pulled from row 4)
        is_private: stamps the is_private flag on the CompanyFinancials
        is_manufacturer: stamps the is_manufacturer flag (drives Altman variant)
        supplement_from_yfinance: when True and the spread parses a ticker AND
            is_private is False, missing fields (retained_earnings, equity_vol,
            last_price, ret_1y, plus sales/EBITDA/EBIT/IntExp/NI if missing on
            spread) are filled from yfinance. Default True — closes the
            standard-template gap where retained earnings isn't a row.
        overrides: optional dict of CompanyFinancials field overrides applied
            AFTER yfinance supplement (so caller overrides always win). Used
            for private companies where retained earnings (or any other field)
            comes from a source outside the spread.

    Returns:
        ExcelReadResult.
    """
    import openpyxl  # local import — only when reader is invoked

    # Import CompanyFinancials lazily to avoid circular imports
    try:
        from credit_analysis import CompanyFinancials  # type: ignore
    except ImportError:
        # When this module is imported standalone (e.g. tests), allow direct relative
        from .credit_analysis import CompanyFinancials  # type: ignore

    notes: list[str] = []
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"spread not found: {path}")

    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    if sheet_name is None:
        sheet_name = wb.sheetnames[0]
    elif sheet_name not in wb.sheetnames:
        notes.append(f"sheet '{sheet_name}' not in workbook; using first sheet '{wb.sheetnames[0]}'")
        sheet_name = wb.sheetnames[0]
    ws = wb[sheet_name]

    label_col = _find_label_column(ws)
    period_row = _find_period_row(ws, label_col)
    if period_row is None:
        notes.append("no period row detected via scan; defaulting to row 10")
        period_row = 10

    period_cols = _detect_period_columns(ws, period_row, label_col)
    if not period_cols:
        notes.append("no period columns detected — output will be empty")

    qtr_start = _find_quarterly_section_start(ws, label_col)
    if qtr_start is not None:
        notes.append(f"quarterly section starts at row {qtr_start}; annual scan capped there")
    matched, aux, unmatched = _scan_label_rows(ws, label_col, stop_row=qtr_start)
    if unmatched:
        notes.append(
            f"{len(unmatched)} label rows did not match any known field "
            "(see discover_layout for details)"
        )

    meta = _read_company_metadata(ws, label_col)

    # Pick primary period
    chosen_label, chosen_col = _choose_period_column(period, period_cols, notes)
    if chosen_col is None:
        # Empty result — return a near-blank financials to avoid crashing the caller
        notes.append("could not pick a period column; returning empty financials")
        fin = CompanyFinancials(
            company_name=company_name or meta.get("company_name") or path.stem,
            ticker=meta.get("ticker"),
            is_private=is_private,
            is_manufacturer=is_manufacturer,
        )
        return ExcelReadResult(
            financials=fin, period_read="", n_historical_periods=0,
            historical_financials=[], historical_period_labels=[],
            sheet_used=sheet_name,
            row_mapping={}, notes=notes,
        )

    # Build the primary financials
    fin, col_notes = _build_financials_for_column(
        CompanyFinancials, ws, chosen_col, chosen_label,
        matched, aux, meta,
        is_private=is_private,
        is_manufacturer=is_manufacturer,
        company_name_override=company_name,
    )
    notes.extend(col_notes)

    # Supplement missing fields from yfinance when ticker known
    if supplement_from_yfinance:
        _supplement_from_yfinance(fin, notes)

    # Apply caller-supplied overrides (these always win)
    if overrides:
        _apply_overrides(fin, overrides, notes)

    # Build historical
    historical: list = []
    historical_labels: list[str] = []
    if extract_history:
        # All other columns, ordered left-to-right (oldest -> newest typically),
        # EXCLUDING the chosen primary column
        ordered = sorted(period_cols.items(), key=lambda kv: kv[1])
        for label, col in ordered:
            if col == chosen_col:
                continue
            hist_fin, hist_notes = _build_financials_for_column(
                CompanyFinancials, ws, col, label,
                matched, aux, meta,
                is_private=is_private,
                is_manufacturer=is_manufacturer,
                company_name_override=company_name,
            )
            historical.append(hist_fin)
            historical_labels.append(label)
            # Don't append per-column notes to the main notes list — too verbose

    # Build the row_mapping (field_name -> (col_letter, row))
    chosen_col_letter = _column_letter(chosen_col)
    row_mapping: dict = {}
    for key, row in matched.items():
        row_mapping[key] = (chosen_col_letter, row)
    for key, row in aux.items():
        row_mapping[key] = (chosen_col_letter, row)

    return ExcelReadResult(
        financials=fin,
        period_read=chosen_label or "",
        n_historical_periods=len(historical),
        historical_financials=historical,
        historical_period_labels=historical_labels,
        sheet_used=sheet_name,
        row_mapping=row_mapping,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# CLI entry point — quick smoke test of a spread
# ---------------------------------------------------------------------------

if __name__ == "__main__":  # pragma: no cover
    import sys
    if len(sys.argv) < 2:
        print("usage: python credit_analysis_excel.py <path-to-spread.xlsx>")
        sys.exit(1)
    path = sys.argv[1]
    print(f"\n=== discover_layout({path}) ===")
    rpt = discover_layout(path)
    for k, v in rpt.items():
        print(f"  {k}: {v}")
    print(f"\n=== read_spread({path}) ===")
    r = read_spread(path)
    f = r.financials
    print(f"  company: {f.company_name}   ticker: {f.ticker}")
    print(f"  period: {r.period_read}   sheet: {r.sheet_used}")
    print(f"  sales_ttm:                  {f.sales_ttm}")
    print(f"  ebit_ttm:                   {f.ebit_ttm}")
    print(f"  ebitda_ttm:                 {f.ebitda_ttm}")
    print(f"  interest_expense_ttm:       {f.interest_expense_ttm}")
    print(f"  net_income_continuing_ops:  {f.net_income_continuing_ops}")
    print(f"  cash_and_equivalents:       {f.cash_and_equivalents}")
    print(f"  total_assets:               {f.total_assets}")
    print(f"  total_liabilities:          {f.total_liabilities}")
    print(f"  current_assets:             {f.current_assets}")
    print(f"  current_liabilities:        {f.current_liabilities}")
    print(f"  total_debt:                 {f.total_debt}")
    print(f"  long_term_debt:             {f.long_term_debt}")
    print(f"  short_term_debt:            {f.short_term_debt}")
    print(f"  retained_earnings:          {f.retained_earnings}")
    print(f"  equity_value:               {f.equity_value}")
    print(f"  fcf_ttm:                    {f.fcf_ttm}")
    print(f"  historical periods:         {r.n_historical_periods} ({r.historical_period_labels})")
    if r.notes:
        print("\n  notes:")
        for n in r.notes:
            print(f"    - {n}")
