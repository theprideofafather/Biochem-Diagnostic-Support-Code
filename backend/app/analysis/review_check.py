"""The critical check for a record sent to review (D-078).

A record goes to review because something about it is uncertain: its unit, what it measured (urea
or BUN), its patient's age or sex, or a copy that disagrees. Its value can still be critical, and
a person may not reach it for a while, so it is not left unchecked. Every reading the record
allows is classified:
- A reading outside the plausible limits is not a possible value and is dropped (D-024).
- If the printed unit gives a plausible reading of what the test name says was measured, the
  readings in that unit are kept: urea in mg/dL as urea and as BUN (D-011). Otherwise the unit may
  be wrong, as with glucose 450 "mmol/L" that is 450 mg/dL, so every plausible reading is kept
  (Gemini review 33, R33-01). Units that convert alike, such as U/L and IU/L, count once (R33-02).
- Both sexes are checked when the sex is unclear, and every adult band when the age is (D-032),
  including an age that disagrees with the date of birth (R33-04).
If any reading is critical, the record is a possible critical and goes to the top of the review
queue. Pure functions, like the range rules.
"""

from decimal import Decimal

from app.analysis.ranges import CRITICAL, Range, Result, classify
from app.ingestion.normalise import ADULT_AGE_YEARS, SEX_CODES, VALUE_PATTERN, implausible, parse_patient_fields, \
    to_canonical
from app.ingestion.records import RawRecord
from app.ingestion.reference_data import ReferenceData, normalise_answer, normalise_name, normalise_unit

SEX_WORDS = {"M": "a man", "F": "a woman"}


def _patient_bands(raw: RawRecord) -> tuple[list[str], int | None]:
    """The sexes and the age to check: both sexes when the sex is unclear, every adult band
    (None) when the age is."""
    sex = SEX_CODES.get(raw.sex.strip().lower())
    patient = parse_patient_fields(raw)
    known = not isinstance(patient, str) and patient.oldest_age >= ADULT_AGE_YEARS
    return ([sex] if sex else ["M", "F"]), (patient.age_at_collection_years if known else None)


def _possible_critical_coded(raw: RawRecord, ref: ReferenceData, ranges: dict[str, list[Range]],
                             code: str) -> str | None:
    """A coded result sent to review for another reason, such as a missing sex, whose answer is
    critical: GeneXpert with rifampicin resistance detected (D-145, Gemini review 68, R68-02). A
    wording that is unknown, or that is itself a review reason, has no answer to check."""
    rank = ref.answer_names.get((code, normalise_answer(raw.value)))
    if not isinstance(rank, int):
        return None
    biomarker = ref.biomarkers[code]
    sexes, age = _patient_bands(raw)
    critical = [c.reason for s in sexes if (c := classify(
        Result(biomarker.name, "", Decimal(rank), "=", s, age, answer=ref.answers[code][rank]),
        ranges.get(code, []))).status in CRITICAL]
    return f"Read as {raw.value.strip()}: {critical[0]}" if critical else None


def possible_critical(raw: RawRecord, ref: ReferenceData, ranges: dict[str, list[Range]]) -> str | None:
    """Why the record could be critical, naming each critical reading, or None if none is. A record
    whose test is unknown or whose value is not a number has nothing to check."""
    alias = ref.aliases.get(normalise_name(raw.test_name))
    if alias is not None and ref.is_coded(alias.biomarker_code):
        return _possible_critical_coded(raw, ref, ranges, alias.biomarker_code)
    match = VALUE_PATTERN.match(raw.value.strip())
    if alias is None or match is None:
        return None
    code = alias.biomarker_code
    biomarker = ref.biomarkers[code]
    comparator, printed = match.group(1) or "=", Decimal(match.group(2))

    readings = [(c, value) for (c_code, _, _), c in ref.conversions.items() if c_code == code
                and not implausible(value := to_canonical(printed, c, biomarker), comparator, biomarker)]
    unit = normalise_unit(raw.unit)
    in_unit = [(c, value) for c, value in readings if normalise_unit(c.from_unit) == unit]
    if any(c.measured_as == alias.measured_as for c, _ in in_unit):
        readings = in_unit
    # Only after keeping to the printed unit, so a record in mEq/L is described in mEq/L (R34-01).
    alike = {}
    for c, value in readings:
        alike.setdefault((c.measured_as, c.multiplier, c.offset), (c, value))
    readings = list(alike.values())

    sexes, age = _patient_bands(raw)  # age None: every adult band is checked

    reasons = []
    for c, value in readings:
        reported_unit = c.from_unit if c.measured_as == "standard" else ""
        critical = [(s, classification.reason) for s in sexes if (classification := classify(
            Result(biomarker.name, biomarker.canonical_unit, value, comparator, s, age, printed, reported_unit),
            ranges.get(code, []))).status in CRITICAL]
        reading = f"Read as {raw.value.strip()} {c.from_unit}"
        if c.measured_as != "standard":
            reading += f" of {c.measured_as.replace('_', ' ')}"
        if len(critical) == len(sexes) and len({reason for _, reason in critical}) == 1:
            reasons.append(f"{reading}: {critical[0][1]}")
        else:  # the sex isn't known and matters: name it for each (R33-03)
            reasons += [f"{reading} for {SEX_WORDS[s]}: {reason}" for s, reason in critical]
    return " ".join(reasons) or None
