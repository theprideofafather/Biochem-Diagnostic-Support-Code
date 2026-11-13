"""Layout L4: an analyser printout saved as plain text, one result per line (REQUIREMENTS §5, D-070).

A slip is printed in a fixed-width font, so a chunk is a run of text with no two spaces in a row,
and its position is its character column. Reading the header and the results table is shared with
L3 (report_text).
"""

import re

from app.ingestion.parsers.report_text import Chunk, Line, parse_report_lines
from app.ingestion.records import RawRecord

CHUNK = re.compile(r"\S+(?: \S+)*")


def text_lines(text: str) -> list[Line]:
    return [
        Line(number, tuple(Chunk(match.group(0), match.start()) for match in CHUNK.finditer(line.expandtabs(8))))
        for number, line in enumerate(text.removeprefix("﻿").splitlines(), start=1)
    ]


def parse_text_slip(text: str) -> list[RawRecord]:
    # A cell may start one character left of its heading, e.g. a value printed one place wider.
    return parse_report_lines(text_lines(text), slack=1)
