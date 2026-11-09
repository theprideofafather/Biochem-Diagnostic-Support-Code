"""Layout L2: CSV with one row per report and one column per test (REQUIREMENTS §5).

The patient columns are the same as L1's. Every other column is one test, with its unit in square
brackets: "ALT (SGPT) [U/L]". Square brackets, because test names already use round ones. A cell
holds one result, and an empty cell means the test wasn't done. Like L1, the parser keeps every
cell as text and leaves judging values to the normaliser (D-035).
"""

import re
from dataclasses import dataclass

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.csv_common import (
    AGE_COLUMNS,
    PATIENT_COLUMNS,
    check_patient_columns,
    layout_problem,
    read_csv,
)
from app.ingestion.records import RawRecord
from app.ingestion.reference_data import normalise_name, normalise_unit

TEST_COLUMN = re.compile(r"^(?P<name>[^\[\]]*)\[(?P<unit>[^\[\]]*)\]$")


@dataclass(frozen=True)
class TestColumn:
    header: str
    name: str
    unit: str


def _read_header(cells: list[str]) -> tuple[dict[str, int], dict[int, TestColumn]]:
    patient: dict[str, int] = {}
    tests: dict[int, TestColumn] = {}
    seen: set[str | tuple[str, str]] = set()
    for position, cell in enumerate(cells):
        header = cell.strip()
        if not header:
            continue  # an unnamed column, e.g. from a trailing comma; its cells must stay empty
        if match := TEST_COLUMN.match(header):
            name, unit = match["name"].strip(), match["unit"].strip()
            if not name or not unit:
                raise LayoutError(f"Column {header!r} needs both a test name and a unit, e.g. 'ALT [U/L]'")
            # Compared the way the normaliser reads them, so "Sodium[mmol/L]" or "µmol/L" written
            # with a Greek mu still counts as the same column (Gemini review 7, R7-02).
            key: str | tuple[str, str] = (normalise_name(name), normalise_unit(unit))
            tests[position] = TestColumn(header, name, unit)
        else:
            key = normalise_name(header)
            if key not in PATIENT_COLUMNS | AGE_COLUMNS:
                # An unknown name could be a misspelt patient column ("date_of_birth") or a test
                # with no unit. Either way, guessing would read the column wrongly (R3-01).
                raise LayoutError(
                    f"Column {header!r} is neither a patient column "
                    f"({', '.join(sorted(PATIENT_COLUMNS | AGE_COLUMNS))}) nor a test written 'Name [unit]'"
                )
            patient[key] = position
        if key in seen:
            raise LayoutError(f"Column {header!r} appears more than once")
        seen.add(key)
    check_patient_columns(set(patient))
    if not tests:
        raise LayoutError("No test columns; L2 test columns are written 'Name [unit]', e.g. 'ALT [U/L]'")
    return patient, tests


def parse_csv_wide(text: str) -> list[RawRecord]:
    rows = read_csv(text)
    header = next(rows, None)
    if header is None:
        raise LayoutError("The file is empty")
    patient, tests = _read_header(header[1])
    width, named = len(header[1]), set(patient.values()) | tests.keys()

    records = []
    for line, cells in rows:
        details = {
            column: cells[patient[column]] if column in patient and patient[column] < len(cells) else ""
            for column in ("patient_ref", "sex", "dob", "age", "collected_at")
        }
        if problem := layout_problem(cells, width, named):
            # The cells may sit under the wrong tests, so no value can be tied to a test. The row
            # is reviewed as one record, not as one record per guessed test.
            records.append(RawRecord(source_row=line, **details, test_name="", value="", unit="",
                                     layout_problem=problem))
            continue
        results = [
            RawRecord(source_row=line, **details, test_name=test.name, value=cells[position], unit=test.unit,
                      source_column=test.header)
            for position, test in tests.items()
            if cells[position].strip()
        ]
        # A report line with no results is still reviewed, and its patient details still take part
        # in the check that one patient's rows agree (D-025; Gemini review 7, R7-04).
        records += results or [RawRecord(source_row=line, **details, test_name="", value="", unit="")]
    return records
