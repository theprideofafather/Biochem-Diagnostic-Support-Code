"""Layout L3: a text-based PDF report, a header block then a results table (REQUIREMENTS §5, D-070).

pdfplumber gives every character with its position (D-005). Characters are grouped into lines by
height on the page, and a line into chunks wherever the gap between two characters is wider than
about two spaces; a single space keeps the words of one cell together. Reading the header and the
results table is shared with L4 (report_text). Scanned PDFs have no characters to read and are
refused: OCR is out of scope (proposal §5).
"""

import io

import pdfplumber

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.report_text import Chunk, Line, parse_report_lines
from app.ingestion.records import RawRecord

MAX_PAGES = 20  # a report is a page or two; this stops a crafted file tying up the server
# Gaps as a share of the font size. A space in common fonts is about 0.25 to 0.3 of it.
WORD_GAP = 0.15  # wider than this, the two characters are separate words
CELL_GAP = 0.6  # wider than this, about two spaces, they are in separate cells
# A cell may start this many points left of its heading, e.g. a value printed a little wider.
SLACK_POINTS = 2.0


def _page_lines(chars: list[dict], first_number: int) -> list[Line]:
    rows: list[list[dict]] = []
    for char in sorted((c for c in chars if c["text"].strip()), key=lambda c: (c["top"], c["x0"])):
        if rows and char["top"] - rows[-1][0]["top"] <= 0.5 * rows[-1][0]["size"]:
            rows[-1].append(char)
        else:
            rows.append([char])
    lines = []
    for number, row in enumerate(rows, start=first_number):
        chunks: list[Chunk] = []
        text, x0, previous = "", 0.0, None
        for char in sorted(row, key=lambda c: c["x0"]):
            gap = char["x0"] - previous["x1"] if previous else 0.0
            if previous is not None and gap > CELL_GAP * char["size"]:
                chunks.append(Chunk(text, x0))
                text = ""
            if not text:
                x0 = char["x0"]
            elif gap > WORD_GAP * char["size"]:
                text += " "
            text += char["text"]
            previous = char
        chunks.append(Chunk(text, x0))
        lines.append(Line(number, tuple(chunks)))
    return lines


def pdf_lines(content: bytes) -> list[Line]:
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise LayoutError(f"The PDF has {len(pdf.pages)} pages; a report may have at most {MAX_PAGES}.")
            lines: list[Line] = []
            for page in pdf.pages:
                lines += _page_lines(page.chars, len(lines) + 1)
    except LayoutError:
        raise
    except Exception as error:  # noqa: BLE001
        # The file comes from outside. pdfminer raises many kinds of error on a damaged or crafted
        # PDF, from inside many parsing steps; each means the same to the user: it can't be read.
        raise LayoutError(f"Not a readable PDF ({type(error).__name__}).") from error
    if not lines:
        raise LayoutError("The PDF has no text to read; it may be a scan. Reading scanned reports (OCR) is out of "
                          "scope.")
    return lines


def parse_pdf_report(content: bytes) -> list[RawRecord]:
    return parse_report_lines(pdf_lines(content), slack=SLACK_POINTS)
