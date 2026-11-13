"""Turn one raw record into an accepted result, or set it aside with a reason (FR-NRM).

Pure function: reference data comes in as an argument, nothing touches the database (D-004).
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.ingestion.records import (
    AcceptedResult,
    RawRecord,
    SetAsideKind,
    SetAsideRecord,
)
from app.ingestion.reference_data import (
    Alias,
    Biomarker,
    Conversion,
    ReferenceData,
    normalise_answer,
    normalise_name,
    normalise_unit,
)

# A number with an optional "<" or ">" in front, e.g. "5", "4.2", "<5", "> 400".
VALUE_PATTERN = re.compile(r"^([<>])?\s*(\d+(?:\.\d+)?)$")


def printed_number(text: str) -> Decimal | None:
    """The number in a value as the lab printed it ("<5" gives 5), or None if there is none."""
    match = VALUE_PATTERN.match(text.strip())
    return Decimal(match.group(2)) if match else None
PRINTED_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
PRINTED_CUTOFF = re.compile(r"^\s*(?:<=?|≤|up\s+to)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


def printed_upper_limit(text: str) -> Decimal | None:
    """The upper limit of a lab's printed range, from its first range: 20 in "7–20 mg/dL",
    "7 - 20 (18-60 yrs)" or "7 - 20 mg/100mL"; 45 in "15 - 45 mg/dL (2.5 - 7.5 mmol/L)"; 20 in
    "< 20" or "Up to 20"; none in "> 60", a lower limit only (Gemini review 16, R16-03). A leading
    cut-off is read before any range after it: 20 in "< 20 mg/dL (18-60 yrs)" (Gemini review 17,
    R17-01). Used only for checks such as D-052's, never to flag."""
    if match := PRINTED_CUTOFF.search(text):
        return Decimal(match.group(1))
    if match := PRINTED_RANGE.search(text):
        return Decimal(match.group(2))
    return None
AGE_PATTERN = re.compile(r"^[0-9]+$")  # ASCII digits only: "5²".isdigit() is True but int() fails
SEX_CODES = {"m": "M", "male": "M", "f": "F", "female": "F"}
ADULT_AGE_YEARS = 18  # proposal §5: adults only; children's ranges are not configured (D-019)
MAX_AGE_YEARS = 130
# Words labs type in the age box when the date of birth is unknown, as the youngest and oldest
# age they allow (D-030).
AGE_WORDS = {
    "adult": (ADULT_AGE_YEARS, MAX_AGE_YEARS),
    "ad": (ADULT_AGE_YEARS, MAX_AGE_YEARS),
    "child": (0, ADULT_AGE_YEARS - 1),
}
# L1 accepts ISO dates only. "03/04/2026" could be 3 April or 4 March, so it is never guessed.
DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d",
)
# Digital lab reports in scope are recent. An earlier year is far more likely a typing error
# ("0206", "1926") and would put the result in the wrong place in the patient's history.
EARLIEST_COLLECTION = date(2000, 1, 1)


def _review(raw: RawRecord, reason: str) -> SetAsideRecord:
    return SetAsideRecord(raw, SetAsideKind.NEEDS_REVIEW, reason)


def _parse_datetime(text: str) -> datetime | None:
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def _parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def to_canonical(value: Decimal, conversion: Conversion, biomarker: Biomarker) -> Decimal:
    """Convert to the canonical unit. A converted value is rounded the way a lab would print it in
    that unit, so 6.5% HbA1c becomes 48 mmol/mol, not 47.5415, which would fall just below the
    48 cut-off (D-023). Censored bounds round the same way, so ">450 mg/dL" glucose lands on the
    25.0 mmol/L critical limit just as "450" does. A value already in the canonical unit keeps the
    lab's own precision."""
    if conversion.is_identity:
        return value
    step = Decimal(1).scaleb(-biomarker.places)
    return conversion.apply(value).quantize(step, ROUND_HALF_UP)


def implausible(value: Decimal, comparator: str, biomarker: Biomarker) -> bool:
    """True if the value can't be a real measurement (D-024). For "<5" every possible true value is
    below 5, so the bound itself must lie above the lower limit; ">" is the mirror case."""
    low, high = biomarker.plausible_min, biomarker.plausible_max
    if value <= 0 or not low <= value <= high:
        return True
    return (comparator == "<" and value <= low) or (comparator == ">" and value >= high)


def _age_on(dob: date, day: date) -> int:
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


@dataclass(frozen=True)
class PatientFields:
    patient_ref: str
    sex: str
    date_of_birth: date | None
    youngest_age: int  # an exact age has youngest == oldest; "Adult" allows 18 to 130 (D-030)
    oldest_age: int
    collected_at: datetime

    @property
    def age_at_collection_years(self) -> int | None:
        """The exact age, or None when the report gives only a word such as "Adult"."""
        return self.youngest_age if self.youngest_age == self.oldest_age else None


def parse_collected_at(text: str, today: date | None = None) -> datetime | str:
    """The collection date and time, or the reason it can't be used."""
    collected_at = _parse_datetime(text)
    if collected_at is None:
        return f'Collection date must be YYYY-MM-DD, optionally with a time, got "{text.strip()}".'
    if collected_at.date() > (today or date.today()):
        return f"Collection date {collected_at.date()} is in the future."
    if collected_at.date() < EARLIEST_COLLECTION:
        return f"Collection date {collected_at.date()} is before {EARLIEST_COLLECTION.year}; likely a typing error."
    return collected_at


def parse_patient_fields(raw: RawRecord, today: date | None = None) -> PatientFields | str:
    """The row's patient details, or the reason they can't be used. Also used by the pipeline to
    compare one patient's rows (D-025). `today` is passed in by tests so the future-date check
    doesn't depend on the clock."""
    patient_ref = raw.patient_ref.strip()
    if not patient_ref:
        return "Missing patient reference."
    sex = SEX_CODES.get(raw.sex.strip().lower())
    if sex is None:  # worded for the lab scientist who reads it in the review queue (D-152)
        printed = raw.sex.strip()
        return f'Sex must be M or F; the report has "{printed}".' if printed else "Sex is missing: it must be M or F."

    collected_at = parse_collected_at(raw.collected_at, today)
    if isinstance(collected_at, str):
        return collected_at

    dob = None
    if raw.dob.strip():
        dob = _parse_date(raw.dob)
        if dob is None:
            return f'Date of birth must be YYYY-MM-DD, got "{raw.dob.strip()}".'
        if dob > collected_at.date():
            return "Date of birth is after the collection date."

    age_text = raw.age.strip()
    ages = None
    if age_text:
        if AGE_PATTERN.match(age_text):
            ages = (int(age_text), int(age_text))
        elif age_text.lower() in AGE_WORDS:
            ages = AGE_WORDS[age_text.lower()]
        else:
            return f'Age must be a whole number of years, "Adult" or "Child", got "{age_text}".'
    if dob is not None:
        age_from_dob = _age_on(dob, collected_at.date())
        if ages is not None and not ages[0] <= age_from_dob <= ages[1]:
            return f'Age "{age_text}" disagrees with date of birth (age {age_from_dob} at collection).'
        ages = (age_from_dob, age_from_dob)
    if ages is None:
        return "Missing age and date of birth."
    if ages[0] > MAX_AGE_YEARS:
        return f"Age {ages[0]} is not plausible."
    return PatientFields(patient_ref, sex, dob, *ages, collected_at)


def shift_problem(raw: RawRecord, ref: ReferenceData) -> str:
    """Why the row's cells may sit in the wrong columns, or "" if they don't. A shifted row can't
    be trusted to name a test, a patient or a date, so the pipeline never uses one to link other
    results (D-025; Gemini review 10, R10-01)."""
    if raw.layout_problem:
        return raw.layout_problem
    # A unit in the range column means a missing comma shifted the row's cells (Gemini review 3).
    if raw.printed_range.strip() and normalise_unit(raw.printed_range) in ref.units:
        return f'Reference range "{raw.printed_range.strip()}" looks like a unit; the row may be shifted.'
    return ""


def _coded(raw: RawRecord, ref: ReferenceData, alias: Alias, patient: PatientFields) -> AcceptedResult | SetAsideRecord:
    """A coded test's result (D-145): the lab's wording is matched to an answer, whose rank is
    stored as the value. The unit column is not used: a coded result has none, and labs print a
    dash or nothing there. A wording that is not known, or that means the run failed, is reviewed."""
    biomarker = ref.biomarkers[alias.biomarker_code]
    found = ref.answer_names.get((alias.biomarker_code, normalise_answer(raw.value)))
    if found is None:
        return _review(raw, f'"{raw.value.strip()}" is not a recognised result for {biomarker.name}.')
    if isinstance(found, str):
        return _review(raw, found)
    rank = Decimal(found)
    return AcceptedResult(
        raw=raw, patient_ref=patient.patient_ref, sex=patient.sex, date_of_birth=patient.date_of_birth,
        age_at_collection_years=patient.age_at_collection_years, collected_at=patient.collected_at,
        biomarker_code=alias.biomarker_code, comparator="=", value=rank,
        conversion=ref.conversions[(alias.biomarker_code, alias.measured_as, "")], reported_value=rank,
    )


def normalise_record(
    raw: RawRecord, ref: ReferenceData, today: date | None = None
) -> AcceptedResult | SetAsideRecord:
    if shift := shift_problem(raw, ref):
        return _review(raw, shift)
    name = normalise_name(raw.test_name)
    if not name:
        return _review(raw, "Missing test name." if raw.value.strip() else "The row holds no test result.")
    if name in ref.out_of_scope:
        return SetAsideRecord(raw, SetAsideKind.OUT_OF_SCOPE, ref.out_of_scope[name])
    alias = ref.aliases.get(name)
    if alias is None:
        return _review(raw, f'Unknown test name "{raw.test_name.strip()}".')

    patient = parse_patient_fields(raw, today)
    if isinstance(patient, str):
        return _review(raw, patient)
    if patient.oldest_age < ADULT_AGE_YEARS:
        shown = patient.age_at_collection_years if patient.age_at_collection_years is not None else "a child"
        return SetAsideRecord(
            raw,
            SetAsideKind.OUT_OF_SCOPE,
            f"Patient is {shown}; children's reference ranges are not configured (D-019).",
        )

    if ref.is_coded(alias.biomarker_code):
        return _coded(raw, ref, alias, patient)

    match = VALUE_PATTERN.match(raw.value.strip())
    if match is None:
        return _review(raw, f'Value "{raw.value.strip()}" is not a number.')
    comparator = match.group(1) or "="

    unit = normalise_unit(raw.unit)
    if not unit:
        return _review(raw, "Missing unit.")
    conversion = ref.conversions.get((alias.biomarker_code, alias.measured_as, unit))
    if conversion is None:
        return _review(raw, f'Unit "{raw.unit.strip()}" is not accepted for "{raw.test_name.strip()}".')
    check = ref.printed_range_checks.get((alias.biomarker_code, alias.measured_as, unit))
    upper = printed_upper_limit(raw.printed_range)
    if check is not None and upper is not None and upper <= check.max_upper:
        return _review(raw, f'{check.reason} Printed range: "{raw.printed_range.strip()}".')

    biomarker = ref.biomarkers[alias.biomarker_code]
    value = to_canonical(Decimal(match.group(2)), conversion, biomarker)
    if implausible(value, comparator, biomarker):
        shown = value if comparator == "=" else f"{comparator}{value}"
        return _review(
            raw,
            f"{biomarker.name} {shown} {biomarker.canonical_unit} is outside the plausible limits "
            f"({biomarker.plausible_min}–{biomarker.plausible_max}); likely a typing or unit error.",
        )

    return AcceptedResult(
        raw=raw,
        patient_ref=patient.patient_ref,
        sex=patient.sex,
        date_of_birth=patient.date_of_birth,
        age_at_collection_years=patient.age_at_collection_years,
        collected_at=patient.collected_at,
        biomarker_code=alias.biomarker_code,
        comparator=comparator,
        value=value,
        conversion=conversion,
        reported_value=Decimal(match.group(2)),
    )
