"""Run one file through layout detection, parsing and normalisation. Saving to the database is
services/uploads.py's job."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import combinations

from app.ingestion.detect import Layout, detect_csv_layout
from app.ingestion.normalise import (
    ADULT_AGE_YEARS,
    PatientFields,
    normalise_record,
    parse_collected_at,
    parse_patient_fields,
    shift_problem,
)
from app.ingestion.parsers.csv_long import parse_csv_long
from app.ingestion.parsers.csv_wide import parse_csv_wide
from app.ingestion.parsers.pdf_report import parse_pdf_report
from app.ingestion.parsers.text_slip import parse_text_slip
from app.ingestion.records import AcceptedResult, IngestionResult, RawRecord, SetAsideKind, SetAsideRecord
from app.ingestion.reference_data import Biomarker, ReferenceData, normalise_name


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February in a year that has none
        return day.replace(year=day.year - years, day=28)


def birth_window(patient: PatientFields) -> tuple[date, date]:
    """The earliest and latest birth dates that fit this row. A date of birth fixes it to one day;
    an age on a collection date allows one year, and "Adult" allows every adult age (D-030)."""
    if patient.date_of_birth is not None:
        return patient.date_of_birth, patient.date_of_birth
    day = patient.collected_at.date()
    return _years_before(day, patient.oldest_age + 1) + timedelta(days=1), _years_before(day, patient.youngest_age)


def _conflicting_patients(raws: list[RawRecord], today: date | None) -> tuple[dict[str, str], set[str]]:
    """Patients whose rows in this file can't all be right, with the reason (D-025). Every row
    whose patient details can be read counts, including rows set aside for another reason: a
    child's out-of-scope rows still say how old the child is. Rows whose cells are shifted don't.
    Also returns the patients whose rows set aside as a child's may really be an adult's: their
    ages conflict and some row gives an adult age (Gemini review 5, R5-03)."""
    sexes: dict[str, set[str]] = defaultdict(set)
    windows: dict[str, list[tuple[date, date]]] = defaultdict(list)
    some_row_adult: dict[str, bool] = defaultdict(bool)
    for raw in raws:
        if raw.layout_problem:
            continue
        patient = parse_patient_fields(raw, today)
        if isinstance(patient, str):
            continue
        sexes[patient.patient_ref].add(patient.sex)
        windows[patient.patient_ref].append(birth_window(patient))
        some_row_adult[patient.patient_ref] |= patient.oldest_age >= ADULT_AGE_YEARS

    conflicts, maybe_adult = {}, set()
    for patient_ref in sexes:
        problems = []
        if len(sexes[patient_ref]) > 1:
            problems.append(f"sex ({', '.join(sorted(sexes[patient_ref]))})")
        earliest = max(low for low, _ in windows[patient_ref])
        latest = min(high for _, high in windows[patient_ref])
        if earliest > latest:
            problems.append("ages or dates of birth")
            if some_row_adult[patient_ref]:
                maybe_adult.add(patient_ref)
        if problems:
            conflicts[patient_ref] = (
                f"Patient {patient_ref} has conflicting {' and '.join(problems)} in this file."
            )
    return conflicts, maybe_adult


PARSERS = {Layout.CSV_LONG: parse_csv_long, Layout.CSV_WIDE: parse_csv_wide}


def ingest_csv(text: str, ref: ReferenceData, today: date | None = None) -> IngestionResult:
    """Detect the CSV file's layout, split it into raw records, and normalise each one."""
    layout = detect_csv_layout(text)
    return _ingest_raws(layout, PARSERS[layout](text), ref, today)


def ingest_pdf_report(content: bytes, ref: ReferenceData, today: date | None = None) -> IngestionResult:
    """Layout L3: one report in a text-based PDF (D-070)."""
    return _ingest_raws(Layout.PDF_REPORT, parse_pdf_report(content), ref, today)


def ingest_text_slip(text: str, ref: ReferenceData, today: date | None = None) -> IngestionResult:
    """Layout L4: one analyser slip saved as plain text (D-070)."""
    return _ingest_raws(Layout.TEXT_SLIP, parse_text_slip(text), ref, today)


def _ingest_raws(layout: Layout, raws: list[RawRecord], ref: ReferenceData, today: date | None) -> IngestionResult:
    """Normalise each raw record, then the checks across records. Everything after the parser is
    the same for every layout."""
    result = IngestionResult(layout=layout)
    for raw in raws:
        outcome = normalise_record(raw, ref, today)
        if isinstance(outcome, AcceptedResult):
            result.accepted.append(outcome)
        else:
            result.set_aside.append(outcome)

    conflicts, maybe_adult = _conflicting_patients(raws, today)
    if conflicts:
        moved = [r.raw for r in result.accepted if r.patient_ref in conflicts]
        moved += [r.raw for r in result.set_aside if hidden_as_child(r, ref) and r.raw.patient_ref.strip() in maybe_adult]
        result.accepted = [r for r in result.accepted if r.patient_ref not in conflicts]
        result.set_aside = [r for r in result.set_aside if r.raw not in moved] + [
            SetAsideRecord(raw, SetAsideKind.NEEDS_REVIEW, conflicts[raw.patient_ref.strip()]) for raw in moved
        ]
        result.set_aside.sort(key=lambda r: r.raw.source_row)

    _review_mixed_times(result, raws, today)
    if result.layout == Layout.CSV_WIDE:
        _review_split_reports(result, raws, today)
    _resolve_duplicates(result, ref, today)
    return result


def hidden_as_child(record: SetAsideRecord, ref: ReferenceData) -> bool:
    """An in-scope test set aside only because the patient is under 18. If the age is a typo for an
    adult's, it may hide a critical result (Gemini review 4)."""
    return record.kind is SetAsideKind.OUT_OF_SCOPE and normalise_name(record.raw.test_name) in ref.aliases


def _move_to_review(result: IngestionResult, moved: list[AcceptedResult], reason: Callable[[AcceptedResult], str]) -> None:
    if moved:
        result.accepted = [r for r in result.accepted if r not in moved]
        result.set_aside = sorted([*result.set_aside, *(
            SetAsideRecord(r.raw, SetAsideKind.NEEDS_REVIEW, reason(r)) for r in moved
        )], key=lambda r: r.raw.source_row)


def _review_split_reports(result: IngestionResult, raws: list[RawRecord], today: date | None) -> None:
    """L2 only. One line is one report, so two lines for one patient and collection time can't both
    be right. Every line counts, even one whose values were all set aside: its unreadable value may
    be the real one (Gemini review 11, R11-02)."""
    lines: dict[tuple[str, datetime], set[int]] = defaultdict(set)
    for raw in raws:
        collected_at = parse_collected_at(raw.collected_at, today)
        if raw.layout_problem or not raw.patient_ref.strip() or isinstance(collected_at, str):
            continue
        lines[(raw.patient_ref.strip(), collected_at)].add(raw.source_row)
    split = {key: rows for key, rows in lines.items() if len(rows) > 1}
    _move_to_review(result, [r for r in result.accepted if (r.patient_ref, r.collected_at) in split], lambda r: (
        f"Lines {', '.join(map(str, sorted(split[(r.patient_ref, r.collected_at)])))} give patient {r.patient_ref} "
        f"the same collection time {r.collected_at}; one report must be one line."))


def _review_mixed_times(result: IngestionResult, raws: list[RawRecord], today: date | None) -> None:
    """When a patient's rows on one date give a collection time on some rows and not on others,
    nobody can tell whether they are one visit or two, so they are reviewed (Gemini review 9,
    R9-05). In L2 the rows are lines: two lines on one day, one timed, are just as unclear (R12-03)."""
    forms: dict[tuple[str, date], set[bool]] = defaultdict(set)
    for raw in raws:
        collected_at = parse_collected_at(raw.collected_at, today)
        if raw.layout_problem or not raw.patient_ref.strip() or isinstance(collected_at, str):
            continue
        forms[(raw.patient_ref.strip(), collected_at.date())].add(len(raw.collected_at.strip()) > len("YYYY-MM-DD"))
    mixed = {key for key, has_time in forms.items() if len(has_time) > 1}
    _move_to_review(result, [r for r in result.accepted if (r.patient_ref, r.collected_at.date()) in mixed], lambda r: (
        f"Rows for patient {r.patient_ref} on {r.collected_at.date()} give a collection time on some rows and not "
        "on others, so they can't be matched to one visit."))


def _agree(a: AcceptedResult, b: AcceptedResult, biomarker: Biomarker) -> bool:
    """Whether two copies can be one measurement printed twice (D-039).

    Copies converted the same way, e.g. both in mmol/L, must be the same number: "6.50" equals
    "6.5", but 7 and 6.5 are two results. Copies converted differently, e.g. 6.5% and 47 mmol/mol,
    or urea 34 mg/dL and BUN 15.9 mg/dL, are compared in the canonical unit. A converted value is
    rounded to the places the lab prints (D-023), and that rounding alone can move it by up to one
    printed step: 6.5% becomes 48 although the lab measured 47. A bigger gap is a real difference."""
    if a.comparator != b.comparator:
        return False
    if (a.conversion.multiplier, a.conversion.offset) == (b.conversion.multiplier, b.conversion.offset):
        return a.reported_value == b.reported_value
    return abs(a.value - b.value) <= Decimal(1).scaleb(-biomarker.places)


def _resolve_duplicates(result: IngestionResult, ref: ReferenceData, today: date | None) -> None:
    """One report may give the same test twice, e.g. HbA1c in % and in mmol/mol (sample template
    4). Copies that agree are kept once; otherwise every copy is reviewed, because the software
    never chooses between two numbers (D-036, D-037, D-039)."""
    wide = result.layout == Layout.CSV_WIDE

    def report_of(raw: RawRecord, collected_at: datetime | str) -> tuple:
        # In L2 a report is one line. In L1 it is one patient at one collection time, and in L3 and
        # L4 the whole file is one report, whose rows share that patient and time.
        return (raw.source_row,) if wide else (raw.patient_ref.strip(), collected_at)

    copies: dict[tuple, list[AcceptedResult]] = defaultdict(list)
    for accepted in result.accepted:
        copies[(*report_of(accepted.raw, accepted.collected_at), accepted.biomarker_code)].append(accepted)

    under_review: set[tuple] = set()  # reports with a copy of the test under review
    undated: set[tuple[str, str]] = set()  # L1: (patient, test) under review on a row with no usable date
    for record in result.quarantined:
        alias = ref.aliases.get(normalise_name(record.raw.test_name))
        if alias is None or not record.raw.patient_ref.strip() or shift_problem(record.raw, ref):
            continue
        collected_at = parse_collected_at(record.raw.collected_at, today)
        if wide or isinstance(collected_at, datetime):
            under_review.add((*report_of(record.raw, collected_at), alias.biomarker_code))
        else:
            # The row could belong to any of the patient's reports in the file (Gemini review 9, R9-03).
            undated.add((record.raw.patient_ref.strip(), alias.biomarker_code))

    outcome: dict[int, SetAsideRecord] = {}  # by id() of the accepted result it replaces
    kept_copies: dict[int, AcceptedResult] = {}
    for key, found in copies.items():
        biomarker = ref.biomarkers[key[-1]]
        if key in under_review or (found[0].patient_ref, key[-1]) in undated:
            reason = (
                f"Another {biomarker.name} result on this report needs review." if key in under_review else
                f"Another {biomarker.name} result for this patient needs review, and its collection date "
                "can't be used, so it may belong to this report."
            )
            outcome |= {id(r): SetAsideRecord(r.raw, SetAsideKind.NEEDS_REVIEW, reason) for r in found}
            continue
        if len(found) == 1:
            continue
        if not all(_agree(a, b, biomarker) for a, b in combinations(found, 2)):
            values = ", ".join(f"{r.raw.value.strip()} {r.raw.unit.strip()}" for r in found)
            reason = f"This report gives {biomarker.name} more than once, with different values ({values})."
            outcome |= {id(r): SetAsideRecord(r.raw, SetAsideKind.NEEDS_REVIEW, reason) for r in found}
            continue
        # Keep the copy that needed no conversion, so nothing stands between it and the lab's own
        # number; otherwise the first in the file.
        kept = next((r for r in found if r.conversion.is_identity), found[0])
        where = f"row {kept.raw.source_row}" + (f", column {kept.raw.source_column}" if kept.raw.source_column else "")
        reason = f"Same {biomarker.name} result as {where}; kept once."
        outcome |= {id(r): SetAsideRecord(r.raw, SetAsideKind.DUPLICATE, reason) for r in found if r is not kept}
        # One copy may say only "Adult" where another gives the date of birth (Gemini review 9, R9-03).
        kept_copies[id(kept)] = replace(
            kept,
            date_of_birth=next((r.date_of_birth for r in found if r.date_of_birth), None),
            age_at_collection_years=next(
                (r.age_at_collection_years for r in found if r.age_at_collection_years is not None), None
            ),
        )

    if outcome:
        result.accepted = [kept_copies.get(id(r), r) for r in result.accepted if id(r) not in outcome]
        result.set_aside = sorted([*result.set_aside, *outcome.values()], key=lambda r: r.raw.source_row)
