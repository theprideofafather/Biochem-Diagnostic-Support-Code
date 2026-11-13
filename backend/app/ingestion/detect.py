"""Which supported layout a file uses (FR-ING-5). A PDF is L3 and a text file L4 (D-070); a CSV
file is L1 or L2, decided by its header."""

from enum import StrEnum

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.csv_common import read_csv
from app.ingestion.parsers.csv_wide import TEST_COLUMN


L1_ONLY_COLUMNS = frozenset({"test", "value", "unit", "ref_range"})


class Layout(StrEnum):
    CSV_LONG = "L1"
    CSV_WIDE = "L2"
    PDF_REPORT = "L3"
    TEXT_SLIP = "L4"


def detect_csv_layout(text: str) -> Layout:
    """Decided by the header alone: any of L1's own columns (test, value, unit, ref_range) means
    L1, and any column written "Name [unit]" means L2. The chosen parser then checks every column
    and names any that is wrong, e.g. an L1 file missing "value" (Gemini review 7, R7-05)."""
    header = next(read_csv(text), None)
    if header is None:
        raise LayoutError("The file is empty")
    names = [cell.strip() for cell in header[1] if cell.strip()]
    is_long = bool(L1_ONLY_COLUMNS & {" ".join(name.lower().split()) for name in names})
    is_wide = any(TEST_COLUMN.match(name) for name in names)
    if is_long and is_wide:
        raise LayoutError(
            "The header mixes L1 columns ('test', 'value', 'unit', 'ref_range') with L2 test "
            "columns ('Name [unit]'); a file must use one layout"
        )
    if is_long:
        return Layout.CSV_LONG
    if is_wide:
        return Layout.CSV_WIDE
    raise LayoutError(
        "The header matches no supported layout: L1 needs 'test', 'value' and 'unit' columns, "
        "L2 needs test columns written 'Name [unit]', e.g. 'ALT [U/L]'"
    )
