"""What the CSV layouts L1 and L2 share: reading the file, the patient columns, and the row-shape
check. Python's csv module keeps every cell as text and never guesses the file's structure (D-022).
"""

import csv
import io
from collections.abc import Iterator

from app.ingestion.parsers import LayoutError

PATIENT_COLUMNS = frozenset({"patient_ref", "sex", "collected_at"})
AGE_COLUMNS = frozenset({"dob", "age"})


def read_csv(text: str) -> Iterator[tuple[int, list[str]]]:
    """Every row that isn't blank, header first, with the file line it starts on, so a reviewer
    can find it. Blank lines are skipped without shifting the line numbers."""
    # Excel's "CSV UTF-8" adds a byte-order mark, which would otherwise stick to the first header.
    reader = csv.reader(io.StringIO(text.removeprefix("﻿")), skipinitialspace=True, strict=True)
    line = 0
    try:
        for cells in reader:
            first_line, line = line + 1, reader.line_num  # a quoted cell may span several lines
            if any(cell.strip() for cell in cells):
                yield first_line, cells
    except csv.Error as error:
        raise LayoutError(f"Not a readable CSV file (line {reader.line_num}): {error}") from error


def check_patient_columns(columns: set[str]) -> None:
    missing = PATIENT_COLUMNS - columns
    if missing:
        raise LayoutError(f"Missing required columns: {', '.join(sorted(missing))}")
    if not AGE_COLUMNS & columns:
        raise LayoutError("Needs a 'dob' or an 'age' column")


def layout_problem(cells: list[str], width: int, named: set[int]) -> str:
    """Why a row's shape can't be trusted, or "" if it can. A row with a missing or extra comma
    shifts every later cell into the wrong column, so it is never read as if it were fine.

    `width` counts every header cell, including an unnamed one from a trailing comma. Counting
    only the named columns would pass a row that lacks a comma in the middle but ends with a
    trailing one (Gemini review 7, R7-01)."""
    if len(cells) < width:
        return f"Row has {len(cells)} values but the header has {width} columns."
    if any(cell.strip() for position, cell in enumerate(cells) if position not in named):
        return f"Row has values outside the {len(named)} named columns."
    return ""
