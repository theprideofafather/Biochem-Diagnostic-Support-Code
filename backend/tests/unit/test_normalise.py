"""The normaliser (FR-NRM): matching test names and aliases, converting units, keeping values such as
"<5", and setting aside what needs review or is out of scope, with the reason."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.ingestion.normalise import normalise_record
from app.ingestion.records import AcceptedResult, RawRecord, SetAsideKind, SetAsideRecord


def raw(test="ALT", value="40", unit="U/L", **overrides) -> RawRecord:
    fields = dict(
        source_row=2,
        patient_ref="PT-0001",
        sex="F",
        dob="",
        age="54",
        collected_at="2026-10-20",
        test_name=test,
        value=value,
        unit=unit,
    )
    fields.update(overrides)
    return RawRecord(**fields)


def accepted(record: RawRecord, ref) -> AcceptedResult:
    outcome = normalise_record(record, ref)
    assert isinstance(outcome, AcceptedResult), outcome
    return outcome


def set_aside(record: RawRecord, ref) -> SetAsideRecord:
    outcome = normalise_record(record, ref)
    assert isinstance(outcome, SetAsideRecord), outcome
    return outcome


# --- Urea and BUN (D-011) ---------------------------------------------------------------

def test_bun_in_mg_per_dl_uses_the_urea_nitrogen_factor(ref):
    result = accepted(raw("BUN", "30", "mg/dL"), ref)

    assert result.biomarker_code == "UREA"
    assert result.value == Decimal("10.7")
    assert result.conversion.measured_as == "urea_nitrogen"


def test_urea_in_mg_per_dl_uses_the_urea_factor(ref):
    result = accepted(raw("Urea", "30", "mg/dL"), ref)

    assert result.value == Decimal("5.0")


def test_urea_nitrogen_is_not_matched_as_plain_urea(ref):
    result = accepted(raw("Urea Nitrogen", "30", "mg/dL"), ref)

    assert result.conversion.measured_as == "urea_nitrogen"


def test_bun_in_mmol_per_litre_is_quarantined(ref):
    outcome = set_aside(raw("BUN", "6.2", "mmol/L"), ref)

    assert outcome.kind is SetAsideKind.NEEDS_REVIEW
    assert "not accepted" in outcome.reason


def test_urea_without_a_unit_is_quarantined(ref):
    outcome = set_aside(raw("Urea", "6.1", ""), ref)

    assert outcome.kind is SetAsideKind.NEEDS_REVIEW
    assert outcome.reason == "Missing unit."


# --- Test names (D-013) -----------------------------------------------------------------

def test_misspelled_name_is_quarantined(ref):
    outcome = set_aside(raw("Creatinin", "98", "µmol/L"), ref)

    assert outcome.kind is SetAsideKind.NEEDS_REVIEW
    assert outcome.reason == 'Unknown test name "Creatinin".'


@pytest.mark.parametrize("name", ["Calcium", "Direct bilirubin", "  total   PROTEIN ",
                                  "Gamma-GT (GGT)", "GGT (Gamma-GT)"])  # D-094
def test_known_out_of_scope_tests_skip_the_review_queue(ref, name):
    outcome = set_aside(raw(name, "2.3", "mmol/L"), ref)

    assert outcome.kind is SetAsideKind.OUT_OF_SCOPE


def test_name_matching_ignores_case_and_extra_spaces(ref):
    assert accepted(raw("  alanine   AMINOTRANSFERASE ", "40", "U/L"), ref).biomarker_code == "ALT"


# --- Glucose (D-014) --------------------------------------------------------------------

@pytest.mark.parametrize("name", ["Glucose", "RBS", "Random glucose"])
def test_glucose_without_fasting_stated_is_random_glucose(ref, name):
    assert accepted(raw(name, "5.6", "mmol/L"), ref).biomarker_code == "GLU_R"


@pytest.mark.parametrize("name", ["FBS", "FPG", "Glucose (fasting)"])
def test_glucose_named_as_fasting_is_fasting_glucose(ref, name):
    assert accepted(raw(name, "5.0", "mmol/L"), ref).biomarker_code == "GLU_F"


def test_glucose_in_mg_per_dl_is_converted(ref):
    assert accepted(raw("FBS", "90", "mg/dL"), ref).value == Decimal("5.0")


# --- Values and units -------------------------------------------------------------------

@pytest.mark.parametrize(
    ("text", "comparator", "value"),
    [("<5", "<", Decimal("5")), ("> 400", ">", Decimal("400")), ("4.2", "=", Decimal("4.2"))],
)
def test_censored_values_keep_their_comparator(ref, text, comparator, value):
    result = accepted(raw("ALT", text, "U/L"), ref)

    assert (result.comparator, result.value) == (comparator, value)


@pytest.mark.parametrize("text", ["", "NA", "positive", "4,2", "-3", "1e3"])
def test_non_numeric_values_are_quarantined(ref, text):
    assert set_aside(raw("ALT", text, "U/L"), ref).kind is SetAsideKind.NEEDS_REVIEW


def test_hba1c_percent_uses_multiplier_and_offset(ref):
    # 10.929 x (6.5 - 2.15) = 47.5415, printed as 48 mmol/mol (D-023).
    assert accepted(raw("HbA1c", "6.5", "%"), ref).value == Decimal("48")


@pytest.mark.parametrize(
    ("test", "value", "unit", "expected"),
    [("HbA1c", "6.5", "%", "48"), ("FBS", "126", "mg/dL", "7.0")],
)
def test_converted_values_at_a_diagnostic_cut_off_stay_on_it(ref, test, value, unit, expected):
    # Unrounded, these were 47.5415 and 6.9930: just below the 48 and 7.0 cut-offs (F-04).
    assert accepted(raw(test, value, unit), ref).value == Decimal(expected)


def test_value_already_in_the_canonical_unit_keeps_the_lab_precision(ref):
    assert accepted(raw("K", "4.25", "mmol/L"), ref).value == Decimal("4.25")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("<20", (Decimal("1.1"), "<")), (">450", (Decimal("25.0"), ">")), ("450", (Decimal("25.0"), "="))],
)
def test_converted_censored_bounds_round_like_exact_values(ref, text, expected):
    # ">450 mg/dL" must land on the 25.0 mmol/L critical limit just as "450" does (R3-02).
    result = accepted(raw("Glucose", text, "mg/dL"), ref)

    assert (result.value, result.comparator) == expected


@pytest.mark.parametrize(("test", "value", "unit"), [("HbA1c", "5.8", "mmol/mol"), ("Albumin", "4.2", "g/L")])
def test_conventional_value_labelled_with_the_si_unit_is_quarantined(ref, test, value, unit):
    # 5.8 is an HbA1c %, 4.2 an albumin g/dL: no living patient has these values in SI units (R3-04).
    assert "plausible limits" in set_aside(raw(test, value, unit), ref).reason


def test_unit_in_the_range_column_means_the_row_is_shifted(ref):
    outcome = set_aside(raw("ALT", "40", "7-56", printed_range="U/L"), ref)

    assert "looks like a unit" in outcome.reason


def test_a_real_printed_range_is_fine(ref):
    accepted(raw("ALT", "40", "U/L", printed_range="7-56"), ref)


@pytest.mark.parametrize("unit", ["µmol/L", "μmol/L", "umol/l", " µmol / L "])
def test_both_micro_signs_and_spacing_are_the_same_unit(ref, unit):
    assert accepted(raw("Creatinine", "98", unit), ref).value == Decimal("98")


def test_physically_impossible_value_is_quarantined(ref):
    outcome = set_aside(raw("K", "45", "mmol/L"), ref)

    assert outcome.kind is SetAsideKind.NEEDS_REVIEW
    assert "plausible limits" in outcome.reason


@pytest.mark.parametrize(
    ("test", "value", "unit"),
    [
        ("Creatinine", "0", "µmol/L"),
        ("ALT", "<0", "U/L"),
        ("Sodium", "<80", "mmol/L"),
        ("Sodium", ">200", "mmol/L"),
    ],
)
def test_zero_and_censored_values_beyond_the_limits_are_quarantined(ref, test, value, unit):
    # "<80" sodium means every possible value is below the lower limit (F-03, F-06).
    assert "plausible limits" in set_aside(raw(test, value, unit), ref).reason


@pytest.mark.parametrize(
    ("test", "value", "unit"),
    [
        ("AST", "12400", "U/L"),
        ("Triglycerides", "115", "mmol/L"),
        ("ALP", "6420", "U/L"),
        ("TBIL (Bilirubin Total)", "1185", "µmol/L"),
        ("HDL", "0.08", "mmol/L"),
        ("HbA1c", "9", "mmol/mol"),
        ("HbA1c", "22.0", "%"),
    ],
)
def test_extreme_but_survivable_values_are_accepted(ref, test, value, unit):
    # Paracetamol poisoning and severe hypertriglyceridaemia (F-08), biliary obstruction, sickle
    # cell crisis with hepatitis, severe cholestasis, HbSS and untreated diabetes (D-029): each
    # must reach critical flagging, not quarantine.
    accepted(raw(test, value, unit), ref)


# --- Names printed on Nigerian reports (D-029) -----------------------------------------------

@pytest.mark.parametrize(
    ("test", "value", "unit", "code"),
    [
        ("ALT (SGPT)", "84", "U/L", "ALT"),
        ("SGOT (AST)", "34", "IU/L", "AST"),
        ("Alk. Phosphatase (ALP)", "195", "IU/L", "ALP"),
        ("Bilirubin (Total)", "28", "umol/L", "TBIL"),
        ("Sodium (Na+)", "133", "mmol/L", "NA"),
        ("Total CO2", "25", "mEq/L", "HCO3"),
        ("tCO2", "23", "mmol/L", "HCO3"),
        ("Total Cholesterol (TC)", "6.42", "mmol/L", "CHOL"),
        ("Fasting Blood Sugar (FBS)", "7.8", "mmol/L", "GLU_F"),
        ("BUN (Blood Urea Nitrogen)", "15.9", "mg/dL", "UREA"),
    ],
)
def test_names_from_the_sample_templates_are_matched(ref, test, value, unit, code):
    assert accepted(raw(test, value, unit), ref).biomarker_code == code


@pytest.mark.parametrize(("test", "value", "unit"), [("HbA1c (NGSP)", "10.5", "mmol/mol"), ("HbA1c (IFCC)", "25", "%")])
def test_hba1c_unit_that_contradicts_the_scale_in_its_name_is_quarantined(ref, test, value, unit):
    # Accepted, these became 10.5 and 250 mmol/mol: a diabetic result read as normal and the
    # reverse (Gemini review 5, R5-01).
    assert "not accepted" in set_aside(raw(test, value, unit), ref).reason


@pytest.mark.parametrize(
    ("test", "value", "unit", "expected"),
    [("HbA1c (NGSP)", "6.5", "%", Decimal("48")), ("HbA1c (IFCC)", "48", "mmol/mol", Decimal("48"))],
)
def test_hba1c_named_with_its_scale_is_accepted_in_that_unit(ref, test, value, unit, expected):
    assert accepted(raw(test, value, unit), ref).value == expected


def test_bracketed_bun_keeps_the_urea_nitrogen_factor(ref):
    # 15.9 mg/dL urea nitrogen is 5.7 mmol/L urea; the urea factor would give 2.6 (D-011).
    assert accepted(raw("BUN (Blood Urea Nitrogen)", "15.9", "mg/dL"), ref).value == Decimal("5.7")


def test_cholesterol_on_the_200_mg_per_dl_cut_off_lands_on_5_2(ref):
    # One decimal place keeps the borderline-high cut-off on the cut-off (D-023, D-029).
    assert accepted(raw("Cholesterol", "200", "mg/dL"), ref).value == Decimal("5.2")


@pytest.mark.parametrize(
    "test", ["VLDL Cholesterol", "Coronary Risk Ratio (TC/HDL)", "2 Hours Post-Prandial (2HPP)", "Calcium (Total)",
             "Globulin", "Uric Acid", "D. Bilirubin"],
)
def test_extra_rows_on_nigerian_forms_are_out_of_scope(ref, test):
    assert set_aside(raw(test, "1.0", "mmol/L"), ref).kind is SetAsideKind.OUT_OF_SCOPE


def test_blood_count_and_malaria_rows_are_out_of_scope(ref):
    # As labelled on a primary health centre's form, with common short forms (D-164).
    for name in ("Hb in Adult women", "PCV in Adult women", "WBC in Adult", "Neutrophils", "Lymphocyte", "Monocyte",
                 "Eosinophils", "Malaria Parasite", "HGB", "Platelet Count", "MP"):
        assert set_aside(raw(name, "13.0", "g/dL"), ref).kind is SetAsideKind.OUT_OF_SCOPE, name
    # HbA1c is in scope: names match whole, so "Hb" does not catch it.
    assert accepted(raw("HbA1c", "6.5", "%"), ref).biomarker_code == "HBA1C"


def test_na_in_the_result_column_is_not_a_value(ref):
    # "NA" is sodium in the test column but "not available" in the result column.
    assert "not a number" in set_aside(raw("Sodium", "NA", "mmol/L"), ref).reason


# --- Patient fields ---------------------------------------------------------------------

def test_age_is_worked_out_from_date_of_birth(ref):
    result = accepted(raw(dob="1972-10-21", age=""), ref)

    assert result.age_at_collection_years == 53
    assert result.date_of_birth == date(1972, 10, 21)


def test_age_and_date_of_birth_that_disagree_are_quarantined(ref):
    assert "disagrees" in set_aside(raw(dob="1972-10-21", age="60"), ref).reason


def test_missing_age_and_date_of_birth_is_quarantined(ref):
    assert set_aside(raw(age=""), ref).reason == "Missing age and date of birth."


@pytest.mark.parametrize("sex", ["male", "Female", " m "])
def test_sex_words_are_accepted(ref, sex):
    assert accepted(raw(sex=sex), ref).sex in {"M", "F"}


@pytest.mark.parametrize("sex", ["", "U", "unknown"])
def test_missing_or_unknown_sex_is_quarantined(ref, sex):
    assert set_aside(raw(sex=sex), ref).kind is SetAsideKind.NEEDS_REVIEW


def test_the_sex_reason_is_plain_words_for_the_lab_scientist(ref):
    # D-152: no empty quotes when the sex is missing; what the report printed when it is not M or F.
    assert set_aside(raw(sex=""), ref).reason == "Sex is missing: it must be M or F."
    assert set_aside(raw(sex="U"), ref).reason == 'Sex must be M or F; the report has "U".'


def test_ambiguous_day_month_date_is_quarantined(ref):
    assert "YYYY-MM-DD" in set_aside(raw(collected_at="03/04/2026"), ref).reason


def test_collection_time_is_kept_when_given(ref):
    result = accepted(raw(collected_at="2026-10-20 09:15"), ref)

    assert result.collected_at == datetime(2026, 10, 20, 9, 15)


@pytest.mark.parametrize("text", ["2026-10-20 09:15:30", "2026-10-20T09:15", "2026-10-20T09:15:30"])
def test_iso_times_with_seconds_or_t_separator_are_accepted(ref, text):
    assert accepted(raw(collected_at=text), ref).collected_at.date() == date(2026, 10, 20)


def test_date_of_birth_with_a_time_is_quarantined(ref):
    assert "Date of birth must be" in set_aside(raw(dob="1972-10-21T00:00", age=""), ref).reason


def test_future_collection_date_is_quarantined(ref):
    outcome = normalise_record(raw(collected_at="2026-10-21"), ref, today=date(2026, 10, 20))

    assert outcome.reason == "Collection date 2026-10-21 is in the future."


@pytest.mark.parametrize("text", ["1926-10-20", "0206-10-20"])
def test_collection_year_typo_is_quarantined(ref, text):
    assert "likely a typing error" in set_aside(raw(collected_at=text), ref).reason


@pytest.mark.parametrize("age", ["5²", "٥٤", "54.0", "-3", "Elderly", "54 Yrs"])
def test_age_must_be_plain_digits(ref, age):
    # "5²".isdigit() is True but int("5²") crashes the upload (F-01).
    assert "whole number" in set_aside(raw(age=age), ref).reason


@pytest.mark.parametrize("age", ["Adult", "ADULT", " AD "])
def test_adult_without_an_age_is_accepted_with_the_age_unknown(ref, age):
    # Labs type "Adult" when the date of birth isn't on the request slip (D-030).
    assert accepted(raw(age=age), ref).age_at_collection_years is None


def test_adult_word_with_a_date_of_birth_uses_the_exact_age(ref):
    assert accepted(raw(dob="1972-10-21", age="Adult"), ref).age_at_collection_years == 53


def test_adult_word_that_disagrees_with_the_date_of_birth_is_quarantined(ref):
    assert "disagrees" in set_aside(raw(dob="2012-10-21", age="Adult"), ref).reason


def test_child_word_is_out_of_scope(ref):
    outcome = set_aside(raw(age="Child"), ref)

    assert outcome.kind is SetAsideKind.OUT_OF_SCOPE
    assert outcome.reason.startswith("Patient is a child;")


def test_patient_under_18_is_out_of_scope(ref):
    outcome = set_aside(raw(age="17"), ref)

    assert outcome.kind is SetAsideKind.OUT_OF_SCOPE
    assert "children's reference ranges are not configured" in outcome.reason


def test_patient_aged_18_is_accepted(ref):
    accepted(raw(age="18"), ref)


def test_row_with_a_layout_problem_is_quarantined_before_anything_else(ref):
    outcome = set_aside(raw(layout_problem="Row has 8 values but the header has 9 columns."), ref)

    assert outcome.reason == "Row has 8 values but the header has 9 columns."


def test_missing_patient_reference_is_quarantined(ref):
    assert set_aside(raw(patient_ref="  "), ref).reason == "Missing patient reference."


@pytest.mark.parametrize(("printed", "upper"), [
    ("7-20", "20"), ("10.0 – 50.0 mg/dL", "50.0"), ("< 26", "26"), ("Up to 40 IU/L", "40"), ("> 60", None), ("", None),
])
def test_the_upper_limit_of_a_printed_range(printed, upper):
    from app.ingestion.normalise import printed_upper_limit

    assert printed_upper_limit(printed) == (Decimal(upper) if upper else None)


@pytest.mark.parametrize(("test", "printed", "accepted"), [
    ("Urea", "7-20 mg/dL", False),  # a BUN range beside "urea": possibly BUN (Stage 3, A2; D-052)
    ("Urea", "<28", False),  # 28 is still a BUN range (Tietz, 8th Ed.)
    ("Urea", "10.0 – 50.0 mg/dL", True),  # a urea range
    ("Urea", "", True),  # no printed range: nothing to go on
    ("BUN", "7-20 mg/dL", True),  # labelled as what it is
])
def test_urea_printed_beside_a_bun_range_goes_to_review(ref, test, printed, accepted):
    outcome = normalise_record(raw(test=test, value="14", unit="mg/dL", printed_range=printed), ref)

    assert isinstance(outcome, AcceptedResult) is accepted
    if not accepted:
        assert outcome.reason.startswith("Possibly BUN mislabelled as urea")


@pytest.mark.parametrize(("printed", "upper"), [
    # Gemini review 16, R16-03: the first range is the one that matters.
    ("7-20 (18-60 yrs)", "20"), ("7 - 20 mg/100mL", "20"), ("15 - 45 mg/dL (2.5 - 7.5 mmol/L)", "45"),
    ("10 to 50", "50"), ("<= 26 mg/dL", "26"), ("≤ 26", "26"),
    # Gemini review 17, R17-01: a leading cut-off comes before a bracketed range after it.
    ("< 20 mg/dL (18-60 yrs)", "20"), ("Up to 45 mg/dL (2.5 - 7.5 mmol/L)", "45"),
])
def test_the_upper_limit_is_read_from_the_first_range(printed, upper):
    from app.ingestion.normalise import printed_upper_limit

    assert printed_upper_limit(printed) == Decimal(upper)
