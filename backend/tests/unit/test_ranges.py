"""Range selection and classification against the Stage 2 ranges (DESIGN §6, FR-RNG, FR-FLG, D-034)."""

from decimal import Decimal

import pytest

from app.analysis.ranges import CRITICAL, ConventionalLimits, Range, Result, Status, classify
from app.ingestion.reference_data import read_rows
from app.services.reference import parse_range_rows
from tests.conftest import SEEDS_DIR


@pytest.fixture(scope="module")
def stage2(ref):
    """The seed ranges as the classifier sees them, by biomarker code."""
    ranges: dict[str, list[Range]] = {}
    for number, seed in enumerate(parse_range_rows(read_rows(SEEDS_DIR / "reference_ranges.csv"), ref), start=1):
        ranges.setdefault(seed.biomarker_code, []).append(Range(
            number, str(seed.sex), seed.age_min_years, seed.age_max_years, seed.low, seed.high, seed.high_is_cutoff,
            seed.critical_low, seed.critical_high, seed.source, seed.conventional))
    return ranges


def _classify(stage2, code, value, sex="F", age=54, comparator="="):
    return classify(Result(code, "unit", Decimal(value), comparator, sex, age), stage2[code])


def _printed(stage2, code, printed, unit, converted, sex="F", age=54, comparator="="):
    """A result as the lab printed it, with the value conversion gave (rounded as stored)."""
    return classify(Result(code, "mmol/L", Decimal(converted), comparator, sex, age, Decimal(printed), unit),
                    stage2[code])


@pytest.mark.parametrize(
    ("code", "value", "status"),
    [
        # B1: a value on a reference limit is normal; B2: a value on a critical limit is critical.
        ("K", "3.5", Status.NORMAL), ("K", "5.1", Status.NORMAL), ("K", "5.2", Status.HIGH), ("K", "3.4", Status.LOW),
        ("K", "2.5", Status.CRITICAL_LOW), ("K", "2.6", Status.LOW), ("K", "6.4", Status.HIGH),
        ("K", "6.5", Status.CRITICAL_HIGH), ("K", "7.1", Status.CRITICAL_HIGH),
        ("NA", "120", Status.CRITICAL_LOW), ("NA", "160", Status.CRITICAL_HIGH), ("NA", "140", Status.NORMAL),
        # B3: NCEP writes "< 5.2", so 5.2 itself is High; 5.15 from an analyser is not (D-034).
        ("CHOL", "5.1", Status.NORMAL), ("CHOL", "5.15", Status.NORMAL), ("CHOL", "5.2", Status.HIGH),
        ("TG", "1.69", Status.NORMAL), ("TG", "1.70", Status.HIGH), ("TG", "11.30", Status.CRITICAL_HIGH),
        ("LDL", "3.4", Status.HIGH),
        # B4: fasting glucose High from 6.1, HbA1c High from 42.
        ("GLU_F", "6.0", Status.NORMAL), ("GLU_F", "6.1", Status.HIGH), ("GLU_F", "2.2", Status.CRITICAL_LOW),
        ("HBA1C", "41", Status.NORMAL), ("HBA1C", "42", Status.HIGH), ("HBA1C", "120", Status.HIGH),
        # B5 and D-014: random glucose has critical limits only.
        ("GLU_R", "2.2", Status.CRITICAL_LOW), ("GLU_R", "25.0", Status.CRITICAL_HIGH), ("GLU_R", "7.8", Status.NO_RANGE),
        ("GLU_R", "2.3", Status.NO_RANGE),
        # A lower limit only (KDIGO eGFR, HDL).
        ("EGFR", "59", Status.LOW), ("EGFR", "60", Status.NORMAL), ("EGFR", "15", Status.CRITICAL_LOW),
        ("ALB", "15", Status.CRITICAL_LOW), ("ALB", "60", Status.HIGH),
    ],
)
def test_stage_2_boundaries(stage2, code, value, status):
    assert _classify(stage2, code, value).status is status


@pytest.mark.parametrize(
    ("code", "value", "comparator", "status"),
    [
        # Every value the bound allows has one status, so it is certain. B7: ">60" and ">90" are
        # normal, "<15" is critical. These are the censored values labs actually print.
        ("EGFR", "60", ">", Status.NORMAL), ("EGFR", "90", ">", Status.NORMAL), ("EGFR", "15", "<", Status.CRITICAL_LOW),
        ("ALT", "5", "<", Status.NORMAL), ("TBIL", "2", "<", Status.LOW),
        ("GLU_R", "25.0", ">", Status.CRITICAL_HIGH), ("GLU_R", "33.3", ">", Status.CRITICAL_HIGH),
        ("GLU_R", "2.2", "<", Status.CRITICAL_LOW), ("GLU_R", "1.1", "<", Status.CRITICAL_LOW),
    ],
)
def test_a_censored_value_with_one_possible_status_is_certain(stage2, code, value, comparator, status):
    classification = _classify(stage2, code, value, comparator=comparator)

    assert (classification.status, classification.evidence["certain"]) == (status, True)


@pytest.mark.parametrize(
    ("code", "value", "comparator", "status", "could_be"),
    [
        # Gemini review 13, R13-02: it could be critical, so it must not pass as normal or "not critical".
        ("K", "4.0", "<", Status.CRITICAL_LOW, "at or below the critical low limit of 2.5"),
        ("K", "3.0", "<", Status.CRITICAL_LOW, "at or below the critical low limit of 2.5"),
        ("GLU_R", "3.0", "<", Status.CRITICAL_LOW, "at or below the critical low limit of 2.2"),
        ("GLU_R", "20.0", ">", Status.CRITICAL_HIGH, "at or above the critical high limit of 25"),
        ("K", "5.1", ">", Status.CRITICAL_HIGH, "at or above the critical high limit of 6.5"),
        # R13-01: "<50" can't be said to be above 41, only that it could be.
        ("ALT", "50", "<", Status.HIGH, "above the upper reference limit of 33"),
        ("EGFR", "50", ">", Status.LOW, "below the lower reference limit of 60"),
    ],
)
def test_a_censored_value_that_could_be_worse_gets_the_worst_status_it_could_have(
        stage2, code, value, comparator, status, could_be):
    classification = _classify(stage2, code, value, comparator=comparator)

    assert (classification.status, classification.evidence["certain"]) == (status, False)
    assert f"so it could be {could_be}" in classification.reason
    ending = "Potential critical — verify immediately." if status in CRITICAL else "Flagged so a person can check."
    assert classification.reason.endswith(ending)  # Stage 3, A3
    assert "is above the" not in classification.reason and "is below the" not in classification.reason


@pytest.mark.parametrize(("sex", "status"), [("F", Status.HIGH), ("M", Status.NORMAL)])
def test_alp_has_its_own_range_for_women(stage2, sex, status):
    # Stage 3, A1: women 35-104 U/L, men 40-129 (Roche ALP2; Tietz), so 110 is High only for a woman.
    assert _classify(stage2, "ALP", "110", sex=sex).status is status


@pytest.mark.parametrize(("sex", "status"), [("F", Status.HIGH), ("M", Status.NORMAL)])
def test_the_range_for_the_patients_sex_is_used(stage2, sex, status):
    # ALT upper limit: 33 U/L for women, 41 for men (Stage 2).
    classification = _classify(stage2, "ALT", "35", sex=sex)

    assert classification.status is status
    assert classification.range.sex == sex


def test_a_flagged_result_explains_itself_and_names_its_source(stage2):
    classification = _classify(stage2, "K", "6.8")

    assert classification.reason == (
        "K 6.8 unit is at or above the critical high limit of 6.5 unit (reference for adults).")
    assert classification.evidence["range_id"] == classification.range.id
    assert "RCPath 2017" in classification.evidence["source"]
    assert classification.evidence["critical_high"] == "6.5"


def test_random_glucose_between_the_critical_limits_is_never_called_normal(stage2):
    classification = _classify(stage2, "GLU_R", "7.8")

    assert classification.status is Status.NO_RANGE
    assert "no reference range (random sample)" in classification.reason


def test_adult_with_one_band_for_all_adults_is_classified_in_full(stage2):
    # B6: one adult interval per sex, so "Adult" gets the whole check (D-030).
    assert _classify(stage2, "K", "5.5", age=None).status is Status.HIGH


def test_no_range_for_the_patients_sex_is_no_range_not_normal():
    men_only = [Range(1, "M", 18, 131, Decimal(1), Decimal(2), False, None, None, "test")]

    classification = classify(Result("X", "u", Decimal("1.5"), "=", "F", 40), men_only)

    assert (classification.status, classification.range) == (Status.NO_RANGE, None)  # D-001
    assert "no reference range is configured" in classification.reason


@pytest.fixture
def banded():
    """Adult ranges split by age: the case DESIGN §6 keeps a rule for (R5-02)."""
    return [Range(1, "any", 18, 60, Decimal(3), Decimal(5), False, Decimal(2), Decimal(7), "young"),
            Range(2, "any", 60, 131, Decimal(3), Decimal(6), False, Decimal(2), Decimal(8), "old")]


@pytest.mark.parametrize(("value", "status", "band"), [
    ("7.5", Status.CRITICAL_HIGH, 1),  # critical for 18–59 only
    ("9", Status.CRITICAL_HIGH, 1),  # breaches 7 by 2 and 8 by 1: the wider margin names the band
    ("1", Status.CRITICAL_LOW, 1),  # both bands share 2; the youngest is named
    ("5.5", Status.NO_RANGE, None),  # high for one band, normal for the other: no single range
])
def test_adult_with_age_bands_is_checked_against_every_bands_critical_limits(banded, value, status, band):
    classification = classify(Result("X", "u", Decimal(value), "=", "F", None), banded)

    assert classification.status is status
    assert (classification.range.id if classification.range else None) == band


def test_adult_with_age_bands_catches_a_censored_value_that_could_be_critical(banded):
    # "<4" could be under the critical low of 2 in both bands (Gemini review 13, R13-02).
    classification = classify(Result("X", "u", Decimal(4), "<", "F", None), banded)

    assert (classification.status, classification.evidence["certain"]) == (Status.CRITICAL_LOW, False)


@pytest.fixture
def potassium_bands():
    """Gemini review 14, R14-01: two adult potassium bands with different critical lows."""
    return [Range(1, "F", 18, 50, Decimal("3.5"), Decimal("5.1"), False, Decimal("2.5"), Decimal("6.5"), "young"),
            Range(2, "F", 50, 131, Decimal("3.5"), Decimal("5.1"), False, Decimal("2.8"), Decimal("6.5"), "old")]


@pytest.mark.parametrize(("value", "band", "certain"), [
    ("2.7", 2, True),  # certainly under 2.8, only possibly under 2.5: the certain breach is named
    ("4.0", 2, False),  # possibly under either: the nearer limit, 2.8, is named
])
def test_adult_bands_prefer_a_certain_breach_then_the_nearest_limit(potassium_bands, value, band, certain):
    classification = classify(Result("Potassium", "mmol/L", Decimal(value), "<", "F", None), potassium_bands)

    assert (classification.status, classification.range.id, classification.evidence["certain"]) == (
        Status.CRITICAL_LOW, band, certain)


# --- lipids printed in mg/dL (D-075) --------------------------------------------------------------
# NCEP writes its cut-offs in mg/dL; the mmol/L figures are rounded conversions of them. Converted
# first, a value on a cut-off can land on the other side: 150 mg/dL triglycerides become 1.69.

@pytest.mark.parametrize(
    ("code", "printed", "converted", "sex", "status"),
    [
        ("TG", "150", "1.69", "F", Status.HIGH), ("TG", "149", "1.68", "F", Status.NORMAL),
        ("CHOL", "200", "5.17", "F", Status.HIGH), ("CHOL", "199", "5.15", "F", Status.NORMAL),
        ("LDL", "130", "3.36", "F", Status.HIGH), ("LDL", "129", "3.34", "F", Status.NORMAL),
        # The critical limit too: 1000 mg/dL is the 11.30 mmol/L the scientist gave.
        ("TG", "1000", "11.29", "F", Status.CRITICAL_HIGH), ("TG", "999", "11.28", "F", Status.HIGH),
    ],
)
def test_a_lipid_printed_in_mg_dl_is_compared_with_the_guidelines_mg_dl_limits(stage2, code, printed, converted,
                                                                               sex, status):
    assert _printed(stage2, code, printed, "mg/dL", converted, sex=sex).status is status


@pytest.mark.parametrize(("printed", "converted", "sex", "status"), [
    ("39", "1.01", "M", Status.NORMAL), ("38", "0.98", "M", Status.LOW),
    ("49", "1.27", "F", Status.NORMAL), ("46", "1.19", "F", Status.LOW),
])
def test_hdl_printed_in_mg_dl_is_compared_with_the_scientists_limits(stage2, printed, converted, sex, status):
    # Her 1.00 and 1.20 mmol/L are not roundings of NCEP's 40 and 50 mg/dL, so HDL has no mg/dL
    # limits and is compared converted, against her limits, until she confirms them (D-082).
    assert _printed(stage2, "HDL", printed, "mg/dL", converted, sex=sex).status is status


def test_a_lipid_printed_in_mmol_l_keeps_the_mmol_l_limits(stage2):
    # Native 5.17 mmol/L is under the 5.2 cut-off, though 200 mg/dL converts to it.
    assert _printed(stage2, "CHOL", "5.17", "mmol/L", "5.17").status is Status.NORMAL
    assert _printed(stage2, "TG", "1.70", "mmol/L", "1.70").status is Status.HIGH


def test_the_printed_unit_is_matched_however_it_is_written(stage2):
    assert _printed(stage2, "TG", "150", "MG / DL", "1.69").status is Status.HIGH


def test_a_mg_dl_flag_gives_its_reason_and_evidence_in_mg_dl(stage2):
    classification = _printed(stage2, "TG", "150", "mg/dL", "1.69")

    assert classification.reason == "TG 150 mg/dL is at or above the cut-off of 150 mg/dL (reference for adults)."
    assert (classification.evidence["value"], classification.evidence["unit"], classification.evidence["high"]) == (
        "150", "mg/dL", "150")
    assert "NCEP ATP III" in classification.evidence["source"]


def test_a_censored_mg_dl_value_is_compared_as_printed(stage2):
    # ">1000" is certainly at or above the 1000 mg/dL critical limit.
    classification = _printed(stage2, "TG", "1000", "mg/dL", "11.29", comparator=">")

    assert (classification.status, classification.evidence["certain"]) == (Status.CRITICAL_HIGH, True)


def test_a_range_without_conventional_limits_ignores_the_printed_unit(stage2):
    # Glucose has no mg/dL limits: the converted value is compared with the mmol/L ones.
    assert _printed(stage2, "GLU_F", "110", "mg/dL", "6.1").status is Status.HIGH


def test_adult_bands_each_compare_a_printed_value_with_their_own_conventional_limits():
    mg = ConventionalLimits("mg/dL", None, Decimal(150), None, Decimal(1000))
    bands = [Range(1, "any", 18, 60, None, Decimal("1.70"), True, None, Decimal("11.30"), "young", mg),
             Range(2, "any", 60, 131, None, Decimal("2.00"), True, None, Decimal("12.00"), "old")]

    classification = classify(Result("TG", "mmol/L", Decimal("11.29"), "=", "F", None, Decimal(1000), "mg/dL"), bands)

    assert (classification.status, classification.range.id, classification.evidence["unit"]) == (
        Status.CRITICAL_HIGH, 1, "mg/dL")
