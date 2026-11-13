"""What the report layouts L3 (text-based PDF) and L4 (analyser slip as plain text) share
(REQUIREMENTS §5, D-070).

A printed lab report is a header block of "Label: value" pairs, then a results table whose columns
are found from its heading line: Test, Result and Unit, and optionally Flag and Reference range.
Both layouts arrive here as lines of chunks. A chunk is a run of text with no wide gap in it, with
the position where it starts: in a PDF, points from the left edge (pdfplumber); in a text slip,
the character column. A cell of the table is every chunk that starts under that column's heading.

Like the CSV parsers, this only copies text into raw records; the normaliser judges every value
(D-004). It does translate what these labs print into the common form: dates are printed day
first (DD/MM/YYYY, D-029) and become ISO dates, and "54 Yrs (DOB: 12/05/1972)" becomes an age and
a date of birth. Whatever it can't read with certainty goes to review with the reason, never a
guess.
"""

import re
from dataclasses import dataclass
from datetime import datetime

from app.ingestion.parsers import LayoutError
from app.ingestion.records import RawRecord


@dataclass(frozen=True)
class Chunk:
    text: str
    x0: float


@dataclass(frozen=True)
class Line:
    number: int  # 1-based, counted through the whole report; shown to the reviewer as the row
    chunks: tuple[Chunk, ...]


def _key(text: str) -> str:
    """A heading or label as compared: lower case, single spaces, no space around "/"."""
    return re.sub(r"\s*/\s*", "/", " ".join(text.lower().split())).strip(" :")


# --- The results table ---------------------------------------------------------------------------

# The headings each column may have, from the five sample templates and common variants. A heading
# matches if it equals one of these or starts with one followed by a space or "(", as in
# "Reference Value (Kit Insert)". The longest match wins.
COLUMN_HEADINGS = {
    "test": ("investigation", "investigations", "test", "tests", "test name", "test parameters", "parameter",
             "parameters", "assay", "assay code/name", "analyte", "item", "examination",
             "biomarker", "biomarkers"),  # held-out template 8, added after the held-out run (D-094)
    "value": ("result", "results", "patient value", "patient result", "value"),
    "unit": ("unit", "units", "uom"),
    "flag": ("flag", "flags", "remark", "remarks", "h/l", "status"),
    "range": ("reference", "reference interval", "adult reference interval", "reference range", "normal range",
              "normal value", "normal values", "reference value", "reference values", "ref range", "ref. range",
              "ref.r", "ref. interval", "biological reference interval"),
    # A column the reader does not use. Named so that "Test Method" is not taken for a second test
    # column (D-130).
    "ignore": ("method", "methods", "test method", "methodology"),
}
REQUIRED_COLUMNS = ("test", "value", "unit")
COLUMN_NAMES = {"test": "test", "value": "result", "unit": "unit", "flag": "flag", "range": "reference range"}
# A line of only these characters rules off the table in a text slip.
RULE = re.compile(r"^[=\-_*~ ]+$")
# A line that is a label, such as "Comment:", "Method: Calculated" or "Sample Type   : SERUM", is a
# note, not a result: a test name never ends in a colon. A note does not end the table, because
# some labs print one under a result, inside the table; results after it are still read (D-130).
LABEL_START = re.compile(r"^[A-Za-z][^:]*:(\s|$)")
# "*** End Of Report ***", "~~~ End of report ~~~", "--- End of Lab Report ---": nothing after
# this line is a result.
END_OF_REPORT = re.compile(r"^[^A-Za-z0-9]*end of (?:the )?(?:(?:test|lab|laboratory) )?report[^A-Za-z0-9]*$",
                           re.IGNORECASE)
# The labels that start a report's footer. After one, only a line that looks like a result is read:
# a result printed after a comment is still read, while signatures and the wrapped lines of a
# comment are not sent to review as results (review 56 R56-01, review 57 R57-01).
FOOTER_LABEL = re.compile(r"^(?:clinical )?(?:comments?|remarks?|notes?|interpretation|advice|signature|sign"
                          r"|(?:reviewed|authori[sz]ed|verified|checked|released|entered|printed|reported) by"
                          r"|lab scientist\b.*)$")
# A value that is a number, as in "6.8", "1,185" or "< 5". A labelled line whose value is a number
# is a result with its unit missing, not a note (review 56, question 2).
NUMBER_VALUE = re.compile(r"^[<>]?=?\s*\d[\d.,]*$")
# What labs print in the result column for a test that wasn't done (D-029: "NA" means not available).
NOT_DONE = frozenset({"na", "n/a", "nd", "-", "--", "not done"})
# A lab's own high/low mark printed after the number, as in "6.42 (H)" or "2.3 L*". The system
# flags from its own ranges, so the mark is dropped; the number is kept exactly as printed.
INLINE_FLAG = re.compile(r"\s*(\((?:H|L|HH|LL|H\*|L\*)\)|\b(?:H|L|HH|LL)\*?|\*+)$", re.IGNORECASE)


def _column_kind(heading: str) -> str | None:
    text = _key(heading)
    best, best_length = None, -1
    for kind, headings in COLUMN_HEADINGS.items():
        for candidate in headings:
            if (text == candidate or text.startswith(candidate + " ") or text.startswith(candidate + "(")) \
                    and len(candidate) > best_length:
                best, best_length = kind, len(candidate)
    return best


@dataclass(frozen=True)
class Columns:
    starts: tuple[tuple[float, str | None], ...]  # (left edge, kind or None for a column we don't use)

    def cells(self, line: Line, slack: float) -> dict[str, str]:
        """Each chunk goes to the last column that starts at or before it; text left of the first
        column belongs to the first."""
        found: dict[str, list[str]] = {}
        for chunk in line.chunks:
            kind = self.starts[0][1]
            for start, column_kind in self.starts:
                if chunk.x0 >= start - slack:
                    kind = column_kind
            if kind is not None:
                found.setdefault(kind, []).append(chunk.text)
        return {kind: " ".join(texts) for kind, texts in found.items()}


def _heading_columns(line: Line) -> Columns | None:
    """The table's columns if this line is its heading: a Test, a Result and a Unit column."""
    starts = [(chunk.x0, None if (kind := _column_kind(chunk.text)) == "ignore" else kind) for chunk in line.chunks]
    kinds = [kind for _, kind in starts if kind is not None]
    if not all(kind in kinds for kind in REQUIRED_COLUMNS):
        return None
    repeated = sorted({kind for kind in kinds if kinds.count(kind) > 1})
    if repeated:
        raise LayoutError(
            f"Line {line.number}: the results table has more than one "
            f"{' and '.join(COLUMN_NAMES[kind] for kind in repeated)} column; a report with several result "
            "columns (for example a cumulative report) is not a supported layout."
        )
    return Columns(tuple(starts))


def _value_text(text: str) -> str:
    # Some labs print the result after a colon, as in "Serum Creatinine   : 0.95   mg/dl" (D-130).
    return INLINE_FLAG.sub("", text.strip().removeprefix(":").strip()).strip()


# --- The header block ------------------------------------------------------------------------------

# Label words for each patient field. A label may combine several, joined by "/", as in
# "Age / DOB" or "DOB / Age / Sex"; its value then holds each part.
LABEL_FIELDS = {
    "hospital no": "patient_ref", "hospital number": "patient_ref", "hosp no": "patient_ref",
    "hosp. no": "patient_ref", "hosp/lab no": "patient_ref", "patient id": "patient_ref", "pat id": "patient_ref",
    "patient no": "patient_ref", "patient number": "patient_ref", "mrn": "patient_ref", "folder no": "patient_ref",
    "card no": "patient_ref",
    "sex": "sex", "gender": "sex",
    "age": "age",
    "dob": "dob", "d.o.b": "dob", "d.o.b.": "dob", "date of birth": "dob",
    "sample collected": "collected", "collected": "collected", "collection date": "collected",
    "date collected": "collected", "specimen collected": "collected", "sample date": "collected",
    "date/time collected": "collected", "collected on": "collected",
    # Only when no label says it is the collection date. "Date of test" may be the day the sample
    # was analysed rather than collected, so it is read like a bare "Date" (held-out template 7, D-094).
    "date": "date", "date of test": "date", "test date": "date",
    "time": "time", "collection time": "time",
    "name": "name", "patient name": "name", "pat name": "name",
}
# A label is text at the start of a chunk, ending in a colon followed by a space or the end.
# "(DOB: 12/05/1972)" is inside a chunk, so it is part of a value, and "08:35" has no space after
# its colon.
LABEL = re.compile(r"(?:^|\t)\s*([A-Za-z][^\t:]*?)\s*:(?=\s|$)")
DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
TIME = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?\b")
AGE_YEARS = re.compile(r"\b(\d{1,3})\s*(?:y|yr|yrs|year|years)\b\.?", re.IGNORECASE)
AGE_WORD = re.compile(r"^(adult|ad|child)$", re.IGNORECASE)
SEX = re.compile(r"\b(male|female|m|f)\b", re.IGNORECASE)
# A hospital number is one run of letters, digits and / . - _; anything else (a space, brackets,
# "[REDACTED]") could join two patients' results under one wrong reference.
PATIENT_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/._-]*$")


def _labelled_values(line: Line) -> list[tuple[str, str]]:
    """The "Label: value" pairs on one line. A value runs to the next label."""
    text = "\t".join(chunk.text for chunk in line.chunks)
    matches = list(LABEL.finditer(text))
    pairs = []
    for match, following in zip(matches, [*matches[1:], None]):
        end = following.start() if following else len(text)
        pairs.append((_key(match.group(1)), " ".join(text[match.end():end].split())))
    return pairs


def _label_fields(label: str) -> list[str]:
    if label in LABEL_FIELDS:
        return [LABEL_FIELDS[label]]
    parts = [LABEL_FIELDS.get(part.strip()) for part in label.split("/")]
    return [part for part in parts if part is not None] if any(parts) else []


def _iso_date(day: str, month: str, year: str) -> str | None:
    try:
        return datetime(int(year), int(month), int(day)).date().isoformat()
    except ValueError:
        return None


def _iso_time(match: re.Match) -> str | None:
    hour, minute, second, half = int(match.group(1)), int(match.group(2)), int(match.group(3) or 0), match.group(4)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return f"{hour:02d}:{minute:02d}" + (f":{second:02d}" if match.group(3) else "")


@dataclass
class _Header:
    patient_ref: str = ""
    sex: str = ""
    age: str = ""
    dob: str = ""
    collected_at: str = ""
    problems: list[str] | None = None

    def problem(self, text: str) -> None:
        self.problems = [*(self.problems or []), text]


def read_header(lines: list[Line]) -> _Header:
    """The patient and collection details from the lines outside the results table."""
    pairs = [(_label_fields(label), value) for line in lines for label, value in _labelled_values(line)]
    found: dict[str, set[str]] = {}
    for fields, value in pairs:
        for field in fields:
            if value:
                found.setdefault(field, set()).add(value)
    header = _Header()

    def single(values: set[str], shown: str) -> str:
        if len(values) > 1:
            header.problem(f"The report gives more than one {shown}: {', '.join(sorted(values))}.")
            return ""
        return next(iter(values), "")

    # The patient reference: the first part of a value like "AP-00123 / Jane Doe".
    ref_text = single(found.get("patient_ref", set()), "hospital number")
    patient_ref = re.split(r"\s+/\s+", ref_text)[0].strip()
    if not ref_text and not header.problems:
        header.problem("The report gives no hospital number or patient ID, so its results can't be filed under a "
                       "patient.")
    elif ref_text and not PATIENT_REF.match(patient_ref):
        header.problem(f'Hospital number "{ref_text}" is not a usable reference: it must be letters, digits and '
                       "/ . - _ only, with no spaces.")
    else:
        header.patient_ref = patient_ref

    # Sex, age and date of birth may share one value, as in "04/11/1985 (40 Yrs) / Female". Each
    # part is read only if the label names it.
    sexes, ages, dobs = set(), set(), set()
    for fields, value in pairs:
        text = value
        if "dob" in fields:
            for day, month, year in DATE.findall(text):
                iso = _iso_date(day, month, year)
                if iso is None:
                    header.problem(f'Date of birth "{day}/{month}/{year}" is not a real date (DD/MM/YYYY).')
                else:
                    dobs.add(iso)
            text = DATE.sub(" ", text)
        if "age" in fields:
            years = AGE_YEARS.findall(text)
            ages.update(years)
            text = AGE_YEARS.sub(" ", text)
            for word in re.sub(r"[()/,]", " ", text).split():
                if AGE_WORD.match(word):
                    ages.add(word.lower())
                elif word.isdigit() and not years:
                    ages.add(word)
        if "sex" in fields:
            sexes.update(match.lower()[0] for match in SEX.findall(text))
    header.sex = single(sexes, "sex").upper()
    header.age = single(ages, "age")
    header.dob = single(dobs, "date of birth")

    collected = single(found.get("collected", set()), "collection date") or single(found.get("date", set()), "date")
    if not collected:
        header.problem("The report gives no collection date.")
        return header
    dates = DATE.findall(collected)
    if len(dates) != 1:
        header.problem(f'Collection date "{collected}" is not one date written DD/MM/YYYY.')
        return header
    day = _iso_date(*dates[0])
    if day is None:
        header.problem(f'Collection date "{collected}" is not a real date (DD/MM/YYYY).')
        return header
    # The time may follow the date, or have its own label as on an analyser slip.
    time_text = DATE.sub(" ", collected).strip() or single(found.get("time", set()), "collection time")
    clock = TIME.search(time_text) if time_text else None
    if time_text and clock is None:
        header.problem(f'Collection time "{time_text}" is not a time.')
        return header
    time = _iso_time(clock) if clock else ""
    if time is None:
        header.problem(f'Collection time "{clock.group(0)}" is not a real time.')
        return header
    header.collected_at = f"{day} {time}".strip()
    return header


# --- The whole report ------------------------------------------------------------------------------

def parse_report_lines(lines: list[Line], slack: float = 0) -> list[RawRecord]:
    """Split one report into raw records, one per row of its results table.

    `slack` is how far left of its heading a cell may start and still belong to that column."""
    start, columns = next(((index, found) for index, line in enumerate(lines)
                           if (found := _heading_columns(line)) is not None), (0, None))
    if columns is None:
        raise LayoutError(
            "No results table found: the report needs a heading line naming a test, a result and a unit "
            "column, e.g. \"Test  Result  Unit  Reference range\"."
        )

    rows, outside = [], list(lines[:start])
    ended = in_footer = False
    for line in lines[start + 1:]:
        text = "  ".join(chunk.text for chunk in line.chunks).strip()
        if ended:
            outside.append(line)
            continue
        if _heading_columns(line) is not None:
            continue  # the heading printed again on a new page
        if RULE.match(text):
            if rows:
                ended = True
            continue
        if END_OF_REPORT.match(text):
            ended = True
            continue
        cells = columns.cells(line, slack)
        first = line.chunks[0].text if line.chunks else ""
        labelled = LABEL_START.match(first) or (len(line.chunks) > 1 and line.chunks[1].text.startswith(":"))
        # A result has a number in the result column, or a value and a unit ("haemolysed   mmol/L",
        # sent to review). Footer text may fill one of those columns but not both, as in
        # "Analytical system:   Responsible specialist:" (unit column only) or a signature line
        # (result column only), so it is not taken for a result (review 56 R56-01, review 57 R57-01).
        value = _value_text(cells.get("value", ""))
        result_like = bool(NUMBER_VALUE.match(value)) or bool(value and cells.get("unit", "").strip())
        # A labelled line that looks like a result was printed as "Test   : 0.95   mg/dl"; any other
        # labelled line is a note. Notes go to the header reader, and reading goes on (D-130).
        if labelled and not result_like:
            in_footer = in_footer or bool(FOOTER_LABEL.match(_key(first.split(":", 1)[0])))
            outside.append(line)
            continue
        if in_footer and not result_like:
            outside.append(line)
            continue
        rows.append((line, cells))

    header = read_header(outside)
    problem = " ".join(header.problems or [])
    records = []
    for line, cells in rows:
        test = cells.get("test", "")
        value = _value_text(cells.get("value", ""))
        others = any(cells.get(kind, "").strip() for kind in ("value", "unit", "flag", "range"))
        if not others:
            continue  # a section heading such as "LIVER FUNCTION TEST (LFT)", or a line of prose
        if not test.strip() and not value:
            continue  # the rest of a wrapped reference range or remark
        if value.lower() in NOT_DONE:
            continue  # not done, like an empty cell in layout L2
        records.append(RawRecord(
            source_row=line.number,
            patient_ref=header.patient_ref,
            sex=header.sex,
            dob=header.dob,
            age=header.age,
            collected_at=header.collected_at,
            test_name=test,
            value=value,
            unit=cells.get("unit", ""),
            printed_range=cells.get("range", ""),
            layout_problem=problem,
        ))
    if not records:
        raise LayoutError("The results table has no results.")
    return records
