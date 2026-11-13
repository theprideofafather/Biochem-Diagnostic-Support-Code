"""The critical check for records sent to review (D-078)."""

from decimal import Decimal

import pytest

from app.analysis.ranges import Range
from app.analysis.review_check import possible_critical
from app.ingestion.records import RawRecord
from app.ingestion.reference_data import read_rows
from app.services.reference import parse_range_rows
from tests.conftest import SEEDS_DIR


@pytest.fixture(scope="module")
def ranges(ref):
    """The seed ranges as the classifier sees them, by biomarker code."""
    by_code: dict[str, list[Range]] = {}
    for number, seed in enumerate(parse_range_rows(read_rows(SEEDS_DIR / "reference_ranges.csv"), ref), start=1):
        by_code.setdefault(seed.biomarker_code, []).append(Range(
            number, str(seed.sex), seed.age_min_years, seed.age_max_years, seed.low, seed.high, seed.high_is_cutoff,
            seed.critical_low, seed.critical_high, seed.source, seed.conventional))
    return by_code


def _raw(test, value, unit, sex="F", age="54"):
    return RawRecord(source_row=2, patient_ref="PT-0001", sex=sex, dob="", age=age, collected_at="2026-10-20",
                     test_name=test, value=value, unit=unit)


def test_urea_that_may_be_bun_is_checked_both_ways(ref, ranges):
    # 100 mg/dL is urea 16.7 mmol/L, not critical, but as BUN it is urea 35.7, over the 35.0 limit.
    reason = possible_critical(_raw("Urea", "100", "mg/dL"), ref, ranges)

    assert reason == ("Read as 100 mg/dL of urea nitrogen: Urea 35.7 mmol/L is at or above the critical high "
                      "limit of 35 mmol/L (reference for adults).")


def test_a_value_critical_in_no_reading_is_not_marked(ref, ranges):
    assert possible_critical(_raw("Urea", "50", "mg/dL"), ref, ranges) is None  # urea 8.3 or 17.9: neither


def test_a_missing_unit_is_read_in_every_accepted_unit(ref, ranges):
    # 450 can't be mmol/L (over the plausible 150), but 450 mg/dL is 25.0 mmol/L: critical.
    reason = possible_critical(_raw("Glucose", "450", ""), ref, ranges)

    assert reason.startswith("Read as 450 mg/dL: ") and "critical high limit of 25 mmol/L" in reason


def test_an_unknown_sex_checks_both_and_names_the_one_that_matters(ref):
    men_only = {"K": [Range(1, "M", 18, 131, Decimal("3.5"), Decimal("5.1"), False, None, Decimal("6.0"), "test"),
                      Range(2, "F", 18, 131, Decimal("3.5"), Decimal("5.1"), False, None, Decimal("6.5"), "test")]}

    reason = possible_critical(_raw("Potassium", "6.2", "mmol/L", sex=""), ref, men_only)

    assert reason.startswith("Read as 6.2 mmol/L for a man: ")


def test_an_unknown_sex_critical_either_way_names_neither(ref, ranges):
    assert possible_critical(_raw("Potassium", "6.8", "mmol/L", sex="?"), ref, ranges) == (
        "Read as 6.8 mmol/L: Potassium 6.8 mmol/L is at or above the critical high limit of 6.5 mmol/L "
        "(reference for adults).")


def test_a_censored_value_that_could_be_critical_is_marked(ref, ranges):
    assert "Potential critical" in possible_critical(_raw("Potassium", "<3.0", "mmol/L"), ref, ranges)


def test_a_lipid_in_mg_dl_is_compared_as_printed(ref, ranges):
    assert "1000 mg/dL" in possible_critical(_raw("Triglycerides", "1000", "mg/dL"), ref, ranges)  # D-075


@pytest.mark.parametrize(("test", "value", "unit"), [
    ("Mystery test", "99", "mmol/L"),  # nothing to check it against
    ("Potassium", "high", "mmol/L"),  # not a number
    ("Potassium", "45", "mmol/L"),  # a typing error, not a possible value (D-024)
])
def test_a_record_with_nothing_to_check_is_not_marked(ref, ranges, test, value, unit):
    assert possible_critical(_raw(test, value, unit), ref, ranges) is None


# --- Gemini review 33 ---------------------------------------------------------------------------

@pytest.mark.parametrize(("test", "value", "unit", "reading"), [
    ("Glucose", "450", "mmol/L", "Read as 450 mg/dL:"),  # impossible as mmol/L: 450 mg/dL is 25.0
    ("Glucose", "1.8", "mg/dL", "Read as 1.8 mmol/L:"),  # impossible as mg/dL (0.1 mmol/L): 1.8 mmol/L
    ("BUN", "160", "mmol/L", "Read as 160 mg/dL of urea nitrogen:"),  # BUN is never in mmol/L here
])
def test_a_critical_value_with_the_wrong_unit_is_still_marked(ref, ranges, test, value, unit, reading):
    # R33-01: the printed unit gives no plausible reading of what was measured, so every unit is tried.
    assert possible_critical(_raw(test, value, unit), ref, ranges).startswith(reading)


@pytest.mark.parametrize(("test", "value", "unit"), [("Glucose", "5.0", "mmol/L"), ("Glucose", "90", "mg/dL")])
def test_a_plausible_value_in_its_printed_unit_is_not_read_in_another(ref, ranges, test, value, unit):
    # 5.0 mmol/L read as mg/dL would be 0.3 mmol/L, under the 2.2 critical limit: a false alarm.
    assert possible_critical(_raw(test, value, unit), ref, ranges) is None


def test_units_that_convert_alike_give_one_reading(ref, ranges):
    # R33-02: "mL/min/1.73m2" and "mL/min/1.73m²" are the same unit.
    assert possible_critical(_raw("eGFR", "10", ""), ref, ranges).count("Read as") == 1


def test_an_unknown_sex_names_each_sexs_range_when_they_differ(ref, ranges):
    # R33-03: creatinine has a range for men and one for women; neither may be called "the" range.
    reason = possible_critical(_raw("Creatinine", "600", "umol/L", sex=""), ref, ranges)

    assert "for a man: " in reason and "(reference for men)" in reason
    assert "for a woman: " in reason and "(reference for women)" in reason


def test_an_age_contradicting_the_date_of_birth_checks_every_adult_band(ref):
    # R33-04: "25" disagrees with a 1950 date of birth, so the age is unknown and both bands count.
    bands = {"K": [Range(1, "any", 18, 60, None, None, False, None, Decimal("12.0"), "young"),
                   Range(2, "any", 60, 131, None, None, False, None, Decimal("10.0"), "old")]}
    record = RawRecord(source_row=2, patient_ref="PT-0001", sex="F", dob="1950-01-01", age="25",
                       collected_at="2026-10-20", test_name="Potassium", value="11.0", unit="mmol/L")

    assert "critical high limit of 10 mmol/L" in possible_critical(record, ref, bands)


def test_a_record_in_an_equivalent_unit_is_described_in_its_own_unit(ref, ranges):
    # R34-01: mEq/L converts like mmol/L, but the record said mEq/L.
    assert possible_critical(_raw("Potassium", "6.8", "mEq/L"), ref, ranges).startswith("Read as 6.8 mEq/L: ")


@pytest.mark.parametrize(("value", "sex", "critical"), [
    ("MTB DETECTED LOW; RIF Resistance DETECTED", "", True),  # sent to review for the missing sex
    ("MTB DETECTED LOW; RIF Resistance NOT DETECTED", "", False),  # abnormal, not critical
    ("INVALID", "", False),  # a review reason, not an answer
    ("MTB DETECTED TRACE; RIF Resistance DETECTED", "F", False),  # an Ultra wording: not recognised
])
def test_a_coded_result_in_review_is_checked_for_a_critical_answer(ref, ranges, value, sex, critical):
    # D-145, Gemini review 68, R68-02: the words are matched like an accepted result's.
    reason = possible_critical(_raw("GeneXpert MTB/RIF", value, "", sex=sex), ref, ranges)

    if critical:
        assert reason == (f"Read as {value}: GeneXpert MTB/RIF: MTB detected, rifampicin resistance detected. "
                          "This is a critical finding.")
    else:
        assert reason is None
