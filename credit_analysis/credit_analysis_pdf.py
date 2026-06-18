"""Render credit-memo Markdown to professional PDF.

Standalone helper for the credit-analysis skill. Takes the Markdown string
emitted by ``credit_analysis.format_memo`` and writes a polished PDF suitable
for client delivery.

Backends, tried in this order when ``method="auto"``:

  1. ``weasyprint``  -- best fidelity. Markdown is converted to HTML via the
     ``markdown`` package, then to PDF with a small, professional CSS sheet.
     Requires ``pip install markdown weasyprint`` AND the GTK / Pango native
     libraries on Windows (see WeasyPrint install docs).
  2. ``pandoc``      -- if ``pandoc`` is on PATH plus a PDF engine
     (``wkhtmltopdf`` or ``pdflatex``).
  3. ``reportlab_fallback`` -- pure-Python, always available with
     ``pip install reportlab``. Lower fidelity but works everywhere.

Usage::

    import credit_analysis_pdf as cp
    cp.render_memo_to_pdf(md_string, "memo.pdf", title="Acme Corp")

    # Or from a CreditAnalysisOutput directly:
    cp.render_from_credit_output(output, "memo.pdf")

    # See which backends are usable in this environment:
    cp.check_available_methods()
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# CSS for the weasyprint path.  Kept short and editable.
# ---------------------------------------------------------------------------
DEFAULT_CSS = """
@page { size: Letter; margin: 0.75in; }
body { font-family: "Helvetica", "Arial", sans-serif; font-size: 11pt;
       line-height: 1.25; color: #1f1f1f; }
h1 { color: #305496; font-size: 20pt; margin: 0 0 0.4em 0;
     border-bottom: 2px solid #305496; padding-bottom: 4px; }
h2 { color: #305496; font-size: 13pt; margin: 1.1em 0 0.35em 0;
     letter-spacing: 0.02em; }
h3 { color: #305496; font-size: 11.5pt; margin: 0.9em 0 0.3em 0; }
p  { margin: 0.35em 0; }
hr { border: none; border-top: 1px solid #cccccc; margin: 0.9em 0; }
strong { color: #000000; }
code, pre { font-family: "Consolas", "Courier New", monospace; font-size: 10pt;
            background: #f4f4f4; padding: 1px 3px; border-radius: 2px; }
pre { padding: 6px 8px; }
ul, ol { margin: 0.3em 0 0.3em 1.4em; padding: 0; }
li { margin: 0.15em 0; }
table { border-collapse: collapse; width: 100%; margin: 0.4em 0 0.6em 0;
        font-size: 10.5pt; }
th { background: #e8eef7; color: #1f1f1f; text-align: left;
     border: 1px solid #bfbfbf; padding: 5px 8px; font-weight: 600; }
td { border: 1px solid #d9d9d9; padding: 4px 8px; vertical-align: top; }
tr:nth-child(even) td { background: #fafbfd; }
"""


# ---------------------------------------------------------------------------
# Availability checks
# ---------------------------------------------------------------------------
def _weasyprint_works() -> bool:
    """weasyprint is installed AND its native libs load.

    On Windows ``pip install weasyprint`` may succeed but GTK/Pango may be
    missing, so we try a real import. WeasyPrint prints an install banner to
    stderr when its native libs fail to load; that banner is harmless noise
    and we let it pass through (the caller can swallow stderr if they care).
    """
    if importlib.util.find_spec("weasyprint") is None:
        return False
    try:
        import weasyprint  # noqa: F401
        return True
    except Exception:
        return False


def _markdown_available() -> bool:
    return importlib.util.find_spec("markdown") is not None


def _pandoc_available() -> bool:
    if shutil.which("pandoc") is None:
        return False
    # need a PDF engine too
    return (shutil.which("wkhtmltopdf") is not None
            or shutil.which("pdflatex") is not None
            or shutil.which("xelatex") is not None)


def _reportlab_available() -> bool:
    return importlib.util.find_spec("reportlab") is not None


def check_available_methods() -> dict:
    """Return which backends are actually usable in this environment."""
    return {
        "weasyprint": _weasyprint_works() and _markdown_available(),
        "pandoc": _pandoc_available(),
        "reportlab": _reportlab_available(),
    }


# ---------------------------------------------------------------------------
# Method 1 -- weasyprint
# ---------------------------------------------------------------------------
def _render_weasyprint(markdown_str: str, output_path: Path,
                       title: str) -> Path:
    import markdown
    import weasyprint

    html_body = markdown.markdown(
        markdown_str,
        extensions=["tables", "fenced_code", "sane_lists"],
    )
    safe_title = (title or "Credit Memo").replace("<", "&lt;").replace(">", "&gt;")
    html_doc = (
        f"<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        f"<title>{safe_title}</title><style>{DEFAULT_CSS}</style>"
        f"</head><body>{html_body}</body></html>"
    )
    weasyprint.HTML(string=html_doc).write_pdf(str(output_path))
    return output_path


# ---------------------------------------------------------------------------
# Method 2 -- pandoc
# ---------------------------------------------------------------------------
def _render_pandoc(markdown_str: str, output_path: Path, title: str) -> Path:
    if shutil.which("wkhtmltopdf") is not None:
        pdf_engine = "wkhtmltopdf"
    elif shutil.which("xelatex") is not None:
        pdf_engine = "xelatex"
    else:
        pdf_engine = "pdflatex"

    cmd = [
        "pandoc", "-f", "markdown", "-o", str(output_path),
        f"--pdf-engine={pdf_engine}",
        "-V", "geometry:margin=0.75in",
        "-V", f"title={title or 'Credit Memo'}",
        "-",
    ]
    result = subprocess.run(
        cmd, input=markdown_str.encode("utf-8"),
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"pandoc failed (exit {result.returncode}): "
            f"{result.stderr.decode('utf-8', errors='replace')[:500]}"
        )
    return output_path


# ---------------------------------------------------------------------------
# Method 3 -- reportlab fallback (pure-Python)
# ---------------------------------------------------------------------------
_BOLD_RX = re.compile(r"\*\*(.+?)\*\*")
_ITAL_RX = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_CODE_RX = re.compile(r"`([^`]+)`")


def _md_inline_to_rl(text: str) -> str:
    """Convert inline markdown (**bold**, *italic*, `code`) to reportlab markup.

    reportlab Paragraph supports a small HTML-ish subset; we escape angle
    brackets first.
    """
    text = (text.replace("&", "&amp;")
                .replace("<", "&lt;").replace(">", "&gt;"))
    text = _CODE_RX.sub(r"<font face='Courier'>\1</font>", text)
    text = _BOLD_RX.sub(r"<b>\1</b>", text)
    text = _ITAL_RX.sub(r"<i>\1</i>", text)
    return text


def _parse_table_row(line: str) -> list[str]:
    # strip the outer pipes then split
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [c.strip() for c in inner.split("|")]


def _is_table_separator(line: str) -> bool:
    s = line.strip()
    if not s.startswith("|"):
        return False
    cells = _parse_table_row(s)
    return all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c)


def _render_reportlab(markdown_str: str, output_path: Path,
                      title: str) -> Path:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        ListFlowable, ListItem, HRFlowable, KeepTogether,
    )

    NAVY = colors.HexColor("#305496")
    HEADER_BG = colors.HexColor("#e8eef7")
    ALT_ROW = colors.HexColor("#fafbfd")
    BORDER = colors.HexColor("#bfbfbf")
    SOFT_BORDER = colors.HexColor("#d9d9d9")

    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "body", parent=styles["BodyText"],
        fontName="Helvetica", fontSize=11, leading=13.2,
        textColor=colors.HexColor("#1f1f1f"),
        spaceBefore=2, spaceAfter=2, alignment=TA_LEFT,
    )
    h1_style = ParagraphStyle(
        "h1", parent=body_style,
        fontName="Helvetica-Bold", fontSize=18, leading=22,
        textColor=NAVY, spaceBefore=0, spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "h2", parent=body_style,
        fontName="Helvetica-Bold", fontSize=13, leading=16,
        textColor=NAVY, spaceBefore=10, spaceAfter=3,
    )
    h3_style = ParagraphStyle(
        "h3", parent=body_style,
        fontName="Helvetica-Bold", fontSize=11.5, leading=14,
        textColor=NAVY, spaceBefore=8, spaceAfter=2,
    )
    table_cell = ParagraphStyle(
        "tcell", parent=body_style, fontSize=10, leading=12,
        spaceBefore=0, spaceAfter=0,
    )
    table_head = ParagraphStyle(
        "thead", parent=table_cell, fontName="Helvetica-Bold",
    )

    story: list = []
    lines = markdown_str.splitlines()
    i = 0
    n = len(lines)

    def flush_paragraph(buf: list[str]) -> None:
        if not buf:
            return
        text = " ".join(s.strip() for s in buf if s.strip())
        if text:
            story.append(Paragraph(_md_inline_to_rl(text), body_style))

    para_buf: list[str] = []

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Blank line: close paragraph
        if not stripped:
            flush_paragraph(para_buf)
            para_buf = []
            story.append(Spacer(1, 4))
            i += 1
            continue

        # Horizontal rule
        if re.fullmatch(r"-{3,}", stripped):
            flush_paragraph(para_buf)
            para_buf = []
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.5,
                                     color=colors.HexColor("#cccccc")))
            story.append(Spacer(1, 4))
            i += 1
            continue

        # Headings
        if stripped.startswith("# "):
            flush_paragraph(para_buf); para_buf = []
            story.append(Paragraph(_md_inline_to_rl(stripped[2:]), h1_style))
            story.append(HRFlowable(width="100%", thickness=1.5, color=NAVY,
                                     spaceBefore=2, spaceAfter=4))
            i += 1
            continue
        if stripped.startswith("## "):
            flush_paragraph(para_buf); para_buf = []
            story.append(Paragraph(_md_inline_to_rl(stripped[3:]), h2_style))
            i += 1
            continue
        if stripped.startswith("### "):
            flush_paragraph(para_buf); para_buf = []
            story.append(Paragraph(_md_inline_to_rl(stripped[4:]), h3_style))
            i += 1
            continue

        # Table: start with a "|" line whose next line is a separator
        if stripped.startswith("|") and i + 1 < n and _is_table_separator(lines[i + 1]):
            flush_paragraph(para_buf); para_buf = []
            header = _parse_table_row(stripped)
            i += 2  # skip header + separator
            body_rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                body_rows.append(_parse_table_row(lines[i].strip()))
                i += 1
            # Normalise width
            ncols = max(len(header), *(len(r) for r in body_rows)) \
                if body_rows else len(header)
            def _pad(row: list[str]) -> list[str]:
                return row + [""] * (ncols - len(row))
            data = [
                [Paragraph(_md_inline_to_rl(c), table_head) for c in _pad(header)]
            ]
            for r in body_rows:
                data.append([Paragraph(_md_inline_to_rl(c), table_cell)
                             for c in _pad(r)])

            tbl = Table(data, repeatRows=1, hAlign="LEFT")
            ts = TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, SOFT_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ])
            # Alternating row shading
            for r_idx in range(2, len(data), 2):
                ts.add("BACKGROUND", (0, r_idx), (-1, r_idx), ALT_ROW)
            tbl.setStyle(ts)
            story.append(tbl)
            story.append(Spacer(1, 4))
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            flush_paragraph(para_buf); para_buf = []
            items = []
            while i < n and re.match(r"^[-*+]\s+", lines[i].strip()):
                content = re.sub(r"^[-*+]\s+", "", lines[i].strip())
                items.append(ListItem(
                    Paragraph(_md_inline_to_rl(content), body_style),
                    leftIndent=10,
                ))
                i += 1
            story.append(ListFlowable(items, bulletType="bullet",
                                       start="circle", leftIndent=14))
            story.append(Spacer(1, 2))
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            flush_paragraph(para_buf); para_buf = []
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                content = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(ListItem(
                    Paragraph(_md_inline_to_rl(content), body_style),
                    leftIndent=10,
                ))
                i += 1
            story.append(ListFlowable(items, bulletType="1",
                                       leftIndent=18))
            story.append(Spacer(1, 2))
            continue

        # Default: accumulate paragraph
        para_buf.append(stripped)
        i += 1

    flush_paragraph(para_buf)

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=LETTER,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        title=title or "Credit Memo",
    )
    doc.build(story)
    return output_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def render_memo_to_pdf(
    markdown_str: str,
    output_path: str | Path,
    title: Optional[str] = None,
    method: str = "auto",
) -> Path:
    """Render a credit memo markdown to a PDF file.

    Tries methods in order of fidelity:
      1. weasyprint   (best CSS support)
      2. pandoc       (needs pandoc + a LaTeX/wkhtmltopdf engine on PATH)
      3. reportlab    (always works once ``pip install reportlab``)

    Returns the resolved output ``Path``.
    """
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    available = check_available_methods()

    if method == "auto":
        order = ["weasyprint", "pandoc", "reportlab_fallback"]
    else:
        order = [method]

    errors: list[str] = []
    for m in order:
        try:
            if m == "weasyprint":
                if not available["weasyprint"]:
                    raise RuntimeError(
                        "weasyprint or markdown not importable (Windows users "
                        "may need GTK runtime; see WeasyPrint docs)")
                return _render_weasyprint(markdown_str, out,
                                          title or "Credit Memo")
            if m == "pandoc":
                if not available["pandoc"]:
                    raise RuntimeError(
                        "pandoc + a PDF engine not found on PATH")
                return _render_pandoc(markdown_str, out,
                                      title or "Credit Memo")
            if m in ("reportlab", "reportlab_fallback"):
                if not available["reportlab"]:
                    raise RuntimeError("reportlab not installed")
                return _render_reportlab(markdown_str, out,
                                         title or "Credit Memo")
            raise ValueError(f"Unknown method: {m!r}")
        except Exception as e:
            errors.append(f"{m}: {e}")
            continue

    raise ImportError(
        "No PDF backend succeeded. Install one of:\n"
        "  pip install markdown weasyprint   (best fidelity; on Windows also "
        "install the GTK runtime)\n"
        "  pip install reportlab             (pure-Python fallback)\n"
        "  or install pandoc + wkhtmltopdf / pdflatex\n"
        "Failures:\n  " + "\n  ".join(errors)
    )


def render_from_credit_output(
    credit_output,
    output_path: str | Path,
    method: str = "auto",
) -> Path:
    """Convenience: take a ``CreditAnalysisOutput``, run ``format_memo``,
    then render to PDF."""
    # Lazy import to avoid any circular dependency at import time.
    from credit_analysis import format_memo  # type: ignore
    md = format_memo(credit_output)
    title = getattr(credit_output, "company_name", None)
    return render_memo_to_pdf(md, output_path, title=title, method=method)


__all__ = [
    "render_memo_to_pdf",
    "render_from_credit_output",
    "check_available_methods",
    "DEFAULT_CSS",
]
