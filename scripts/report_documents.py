"""Print a synthetic lab report as a PDF (layout L3) or as an analyser slip in plain text (L4).

Used by the tests and the synthetic generator, so both read files shaped like the LASU contact's
sample templates (docs/expert-input/, D-029): a title, a header block of "Label: value" pairs, a
results table with section headings, and a footer. The content is always invented (NFR-8).
"""

import io
from dataclasses import dataclass, field

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table


@dataclass
class PrintedReport:
    title: list[str]
    header: list[tuple[str, str]]  # (label, value) pairs, printed two to a line
    columns: list[str]  # the results table's headings
    rows: list[list[str]]  # one cell per column; a row of one cell is a section heading
    footer: list[str] = field(default_factory=list)
    ruled: bool = True  # PDF only: grid lines round the results table


def render_pdf(report: PrintedReport) -> bytes:
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    story = [Paragraph(line, styles["Heading3"] if index == 0 else body) for index, line in enumerate(report.title)]
    pairs = report.header
    header_rows = [
        [cell for label, value in pairs[i:i + 2] for cell in (f"{label}:", value)]
        for i in range(0, len(pairs), 2)
    ]
    if header_rows:
        story += [Spacer(1, 6), Table(header_rows, hAlign="LEFT")]
    width = len(report.columns)
    table_rows = [report.columns] + [row if len(row) == width else row + [""] * (width - len(row)) for row in report.rows]
    style = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 9)]
    for index, row in enumerate(report.rows, start=1):
        if len(row) == 1:
            style += [("SPAN", (0, index), (-1, index)), ("FONTNAME", (0, index), (-1, index), "Helvetica-Bold")]
    if report.ruled:
        style.append(("GRID", (0, 0), (-1, -1), 0.5, colors.grey))
    story += [Spacer(1, 10), Table(table_rows, style=style, hAlign="LEFT", repeatRows=1), Spacer(1, 10)]
    story += [Paragraph(line, body) for line in report.footer]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title="Synthetic lab report", author="Synthetic data generator").build(story)
    return buffer.getvalue()


def render_slip(report: PrintedReport, width: int = 42) -> str:
    rule, thin = "=" * width, "-" * width
    lines = [rule, *(line.center(width).rstrip() for line in report.title), rule]
    label_width = max((len(label) for label, _ in report.header), default=0)
    for i in range(0, len(report.header), 2):
        cells = [f"{label.ljust(label_width)} : {value}" for label, value in report.header[i:i + 2]]
        lines.append("    ".join(cell.ljust(24) for cell in cells).rstrip())
    widths = [max(len(row[c]) for row in [report.columns, *report.rows] if len(row) > c) + 2
              for c in range(len(report.columns))]
    lines += [thin, "".join(h.ljust(w) for h, w in zip(report.columns, widths)).rstrip(), thin]
    lines += ["".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in report.rows]
    lines += [rule, *(line.center(width).rstrip() for line in report.footer)]
    return "\n".join(lines) + "\n"
