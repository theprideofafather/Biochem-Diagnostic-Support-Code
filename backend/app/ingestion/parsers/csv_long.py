"""Layout L1: CSV with one row per result (REQUIREMENTS §5).

The parser only splits the file into raw records. It doesn't judge any value; that is the
normaliser's job. It uses Python's csv module, which keeps every cell as text and never guesses
the file's structure (D-022).
"""

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.csv_common import (
    AGE_COLUMNS,
    PATIENT_COLUMNS,
    check_patient_columns,
    layout_problem,
    read_csv,
)
from app.ingestion.records import RawRecord

REQUIRED_COLUMNS = PATIENT_COLUMNS | {"test", "value", "unit"}
# L1 is our own layout, so any other name is a mistake, e.g. "date_of_birth" for "dob". Ignoring
# it would silently drop that column (Gemini review 3, R3-01).
KNOWN_COLUMNS = REQUIRED_COLUMNS | AGE_COLUMNS | {"ref_range"}


def _read_header(cells: list[str]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for position, cell in enumerate(cells):
        name = cell.strip().lower()
        if not name:
            continue  # an unnamed column, e.g. from a trailing comma; its cells must stay empty
        if name in columns:
            raise LayoutError(f"Column {name!r} appears more than once")
        if name not in KNOWN_COLUMNS:
            raise LayoutError(f"Unknown column {name!r}; L1 columns are {', '.join(sorted(KNOWN_COLUMNS))}")
        columns[name] = position
    missing = {"test", "value", "unit"} - columns.keys()
    if missing:
        raise LayoutError(f"Missing required columns: {', '.join(sorted(missing))}")
    check_patient_columns(set(columns))
    return columns


def parse_csv_long(text: str) -> list[RawRecord]:
    rows = read_csv(text)
    header = next(rows, None)
    if header is None:
        raise LayoutError("The file is empty")
    columns = _read_header(header[1])
    width, named = len(header[1]), set(columns.values())

    def cell(cells: list[str], column: str) -> str:
        position = columns.get(column)
        return cells[position] if position is not None and position < len(cells) else ""

    return [
        RawRecord(
            source_row=line,
            patient_ref=cell(cells, "patient_ref"),
            sex=cell(cells, "sex"),
            dob=cell(cells, "dob"),
            age=cell(cells, "age"),
            collected_at=cell(cells, "collected_at"),
            test_name=cell(cells, "test"),
            value=cell(cells, "value"),
            unit=cell(cells, "unit"),
            printed_range=cell(cells, "ref_range"),
            layout_problem=layout_problem(cells, width, named),
        )
        for line, cells in rows
    ]
