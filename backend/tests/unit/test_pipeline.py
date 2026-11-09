"""A whole file through detection, parsing and normalisation: the checks across the rows of one file,
such as one patient's sex, date of birth and age agreeing, and copies of one result kept once."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.ingestion.normalise import PatientFields
from app.ingestion.pipeline import birth_window, ingest_csv
from tests.conftest import FIXTURES_DIR


def test_mixed_file_is_split_into_accepted_quarantined_and_out_of_scope(ref):
    text = (FIXTURES_DIR / "csv_long_mixed.csv").read_text(encoding="utf-8")

    result = ingest_csv(text, ref)

    assert [r.biomarker_code for r in result.accepted] == ["ALT", "AST", "UREA", "NA", "GLU_R", "HBA1C"]
    assert [r.raw.source_row for r in result.quarantined] == [7, 10]
    assert [r.raw.test_name for r in result.out_of_scope] == ["Calcium", "Direct bilirubin"]


HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit\n"


def test_patient_with_conflicting_sex_in_one_file_is_reviewed(ref):
    # Each row passes alone, but they can't both be right (D-025).
    text = (
        HEADER
        + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\n"
        + "PT-0001,M,,54,2026-10-20,AST,30,U/L\n"
        + "PT-0002,M,,61,2026-10-20,ALT,22,U/L\n"
    )

    result = ingest_csv(text, ref)

    assert [r.patient_ref for r in result.accepted] == ["PT-0002"]
    assert [r.raw.source_row for r in result.quarantined] == [2, 3]
    assert result.quarantined[0].reason == "Patient PT-0001 has conflicting sex (F, M) in this file."


def test_patient_with_conflicting_dates_of_birth_is_reviewed(ref):
    text = HEADER + "PT-0001,F,1972-10-21,,2026-10-20,ALT,40,U/L\nPT-0001,F,1973-10-21,,2026-10-20,AST,30,U/L\n"

    assert "ages or dates of birth" in ingest_csv(text, ref).quarantined[0].reason


@pytest.mark.parametrize(
    "rows",
    [
        # A date of birth on one row, an age that doesn't fit it on another (R3-03).
        ["PT-0001,F,1972-10-21,,2026-10-20,ALT,40,U/L", "PT-0001,F,,80,2026-10-20,AST,30,U/L"],
        # Two different ages on the same day.
        ["PT-0001,F,,25,2026-10-20,ALT,40,U/L", "PT-0001,F,,75,2026-10-20,AST,30,U/L"],
        # Younger at a later visit.
        ["PT-0001,F,,60,2025-01-10,ALT,40,U/L", "PT-0001,F,,50,2026-01-10,AST,30,U/L"],
    ],
)
def test_ages_that_cant_belong_to_one_person_are_reviewed(ref, rows):
    result = ingest_csv(HEADER + "\n".join(rows) + "\n", ref)

    assert result.accepted == []
    assert len(result.quarantined) == 2


def test_ages_that_move_on_with_the_visits_are_accepted(ref):
    text = HEADER + "PT-0001,F,,54,2025-10-20,ALT,40,U/L\nPT-0001,F,,55,2026-10-20,ALT,38,U/L\n"

    assert len(ingest_csv(text, ref).accepted) == 2


def test_adult_row_mistyped_as_a_child_is_reviewed_not_hidden(ref):
    # Alone, the potassium row would be out of scope as a child's: a critical 7.1 never seen (R4-01).
    text = HEADER + "PT-0001,F,,45,2026-10-20,Calcium,2.3,mmol/L\nPT-0001,F,,15,2026-10-20,K,7.1,mmol/L\n"

    result = ingest_csv(text, ref)

    assert [r.raw.test_name for r in result.quarantined] == ["K"]
    assert [r.raw.test_name for r in result.out_of_scope] == ["Calcium"]


def test_child_row_mistyped_as_an_adult_is_reviewed(ref):
    # The child's out-of-scope rows still say how old the child is (R3-03). With the ages in
    # conflict, nobody can tell child from adult, so both in-scope rows go to review (R4-01).
    text = HEADER + "PT-0001,M,,12,2026-10-20,ALT,40,U/L\nPT-0001,M,,21,2026-10-20,ALP,350,U/L\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert [r.kind.value for r in result.set_aside] == ["needs_review", "needs_review"]


def test_adult_word_and_a_numeric_age_can_belong_to_one_person(ref):
    text = HEADER + "PT-0001,F,,ADULT,2025-10-20,ALT,40,U/L\nPT-0001,F,,55,2026-10-20,ALT,38,U/L\n"

    assert len(ingest_csv(text, ref).accepted) == 2


@pytest.mark.parametrize("age", ["15", "Child"])
def test_adult_word_conflicts_with_a_childs_age(ref, age):
    # "Adult" on one row and a child's age on another can't both be right: a critical potassium
    # must not be filed as a child's (D-030, R4-01).
    text = HEADER + f"PT-0001,F,,Adult,2026-10-20,ALT,40,U/L\nPT-0001,F,,{age},2026-10-20,K,7.1,mmol/L\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert [r.raw.test_name for r in result.quarantined] == ["ALT", "K"]


@pytest.mark.parametrize(
    "rows",
    [
        ["PT-0001,F,,10,2026-10-20,ALT,40,U/L", "PT-0001,M,,10,2026-10-20,AST,30,U/L"],
        ["PT-0001,F,,8,2026-10-20,ALT,40,U/L", "PT-0001,F,,12,2026-10-20,AST,30,U/L"],
    ],
)
def test_a_conflict_with_no_adult_age_leaves_a_childs_rows_out_of_scope(ref, rows):
    # No row could be an adult's, so no adult result can be hiding (Gemini review 5, R5-03).
    result = ingest_csv(HEADER + "\n".join(rows) + "\n", ref)

    assert [r.kind.value for r in result.set_aside] == ["out_of_scope", "out_of_scope"]


def test_a_sex_conflict_alone_leaves_a_childs_earlier_visit_out_of_scope(ref):
    # The ages agree, so the visit at 17 really is a child's; only the adult visit goes to review.
    text = HEADER + "PT-0001,F,,17,2024-10-20,ALT,40,U/L\nPT-0001,M,,19,2026-10-20,AST,30,U/L\n"

    result = ingest_csv(text, ref)

    assert [(r.raw.test_name, r.kind.value) for r in result.set_aside] == [
        ("ALT", "out_of_scope"), ("AST", "needs_review")
    ]


WIDE_HEADER = "patient_ref,sex,dob,age,collected_at,SGPT [IU/L],Cholesterol [mg/dL],Calcium [mmol/L],ALTT [U/L]\n"


def test_wide_file_goes_through_the_same_normaliser(ref):
    text = WIDE_HEADER + "PT-0001,F,,Adult,2026-10-20,48,200,2.38,\nPT-0002,M,,61,2026-10-20,,,,40\n"

    result = ingest_csv(text, ref)

    assert result.layout == "L2"
    # 200 mg/dL converts to 5.2 mmol/L (D-023), the cholesterol cut-off case from template 3.
    assert [(r.biomarker_code, r.value) for r in result.accepted] == [("ALT", 48), ("CHOL", Decimal("5.2"))]
    assert [r.raw.test_name for r in result.out_of_scope] == ["Calcium"]
    assert [(r.raw.source_column, r.reason) for r in result.quarantined] == [
        ("ALTT [U/L]", 'Unknown test name "ALTT".')
    ]


def test_wide_file_reports_with_conflicting_sex_are_reviewed(ref):
    text = WIDE_HEADER + "PT-0001,F,,54,2026-10-20,48,,,\nPT-0001,M,,54,2026-09-20,30,180,,\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert [r.raw.source_row for r in result.quarantined] == [2, 3, 3]


def test_wide_report_line_with_no_results_is_reviewed_and_still_checked(ref):
    # Line 3 has no results, but its sex contradicts line 2 (Gemini review 7, R7-04).
    text = WIDE_HEADER + "PT-0001,F,,54,2026-10-20,48,,,\nPT-0001,M,,54,2026-10-20,,,,\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert [(r.raw.source_row, r.reason) for r in result.quarantined] == [
        (2, "Patient PT-0001 has conflicting sex (F, M) in this file."),
        (3, "The row holds no test result."),
    ]


def test_long_file_is_detected_as_l1(ref):
    assert ingest_csv(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\n", ref).layout == "L1"


def test_birth_window_matches_age_on_every_day():
    # Whatever the birthday, including 29 February, an age fits exactly the dates in its window.
    days = [date(2024, 2, 29), date(2025, 2, 28), date(2025, 3, 1), date(2026, 1, 1), date(2026, 12, 31)]
    births = [date(1972, 2, 29), date(1972, 3, 1), date(1980, 12, 31), date(2000, 1, 1), date(2001, 2, 28)]
    for day in days:
        for birth in births:
            age = day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))
            patient = PatientFields("P", "F", None, age, age, datetime.combine(day, datetime.min.time()))
            low, high = birth_window(patient)
            assert low <= birth <= high, (day, birth)
            assert _age_after(low - timedelta(days=1), day) != age and _age_after(high + timedelta(days=1), day) != age


def _age_after(birth, day):
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


# The same test twice in one report (D-036, D-037, D-039).

def test_template_4_hba1c_in_both_units_is_kept_once(ref):
    # 6.5% converts to 48 mmol/mol, so the two copies agree; the mmol/mol copy is kept as printed.
    text = (
        "patient_ref,sex,dob,age,collected_at,HbA1c (NGSP) [%],HbA1c (IFCC) [mmol/mol]\n"
        "PT-0004,F,1985-11-04,,2026-10-22 11:10,6.5,48\n"
    )

    result = ingest_csv(text, ref)

    assert [(r.biomarker_code, r.value, r.raw.unit) for r in result.accepted] == [("HBA1C", 48, "mmol/mol")]
    (duplicate,) = result.duplicates
    assert duplicate.raw.unit == "%"
    assert duplicate.reason.endswith("as row 2, column HbA1c (IFCC) [mmol/mol]; kept once.")


@pytest.mark.parametrize(
    ("rows", "kept"),
    [
        # 47 mmol/mol is 6.45%, printed as 6.5%; converting 6.5% back gives 48. One printed step.
        (["PT-0001,F,,54,2026-10-20,HbA1c (NGSP),6.5,%", "PT-0001,F,,54,2026-10-20,HbA1c (IFCC),47,mmol/mol"], 3),
        # An analyser prints 5.17 mmol/L; 200 mg/dL converts to 5.2 (D-023).
        (["PT-0001,F,,54,2026-10-20,Cholesterol,200,mg/dL", "PT-0001,F,,54,2026-10-20,TC,5.17,mmol/L"], 3),
        # Padded zeros don't make two numbers different (Gemini review 9, R9-04).
        (["PT-0001,F,,54,2026-10-20,HbA1c (NGSP),6.50,%", "PT-0001,F,,54,2026-10-20,HbA1c (IFCC),48.0,mmol/mol"], 3),
        (["PT-0001,F,,54,2026-10-20,K,4.10,mmol/L", "PT-0001,F,,54,2026-10-20,Potassium,4.1,mEq/L"], 2),
        # Sample template 3: urea 34.0 mg/dL and BUN 15.9 mg/dL are both 5.7 mmol/L of urea.
        (["PT-0001,F,,54,2026-10-20,Urea,34.0,mg/dL", "PT-0001,F,,54,2026-10-20,BUN,15.9,mg/dL"], 2),
    ],
)
def test_copies_that_can_be_one_measurement_are_kept_once(ref, rows, kept):
    result = ingest_csv(HEADER + "\n".join(rows) + "\n", ref)

    assert [r.raw.source_row for r in result.accepted] == [kept]
    assert len(result.duplicates) == 1


@pytest.mark.parametrize(
    "rows",
    [
        ["PT-0001,F,,54,2026-10-20,HbA1c (NGSP),6.5,%", "PT-0001,F,,54,2026-10-20,HbA1c (IFCC),52,mmol/mol"],
        ["PT-0001,F,,54,2026-10-20,Na,140,mmol/L", "PT-0001,F,,54,2026-10-20,Sodium,148,mmol/L"],
        ["PT-0001,F,,54,2026-10-20,ALT,<5,U/L", "PT-0001,F,,54,2026-10-20,SGPT,5,U/L"],
        # In one unit, two different numbers are two results, at any precision.
        ["PT-0001,F,,54,2026-10-20,TC,5.2,mmol/L", "PT-0001,F,,54,2026-10-20,Total cholesterol,5.17,mmol/L"],
        # A whole number is not a coarse number: 7 is critical, 6.5 is not (Gemini review 9, R9-01).
        ["PT-0001,F,,54,2026-10-20,K,7,mmol/L", "PT-0001,F,,54,2026-10-20,Potassium,6.5,mmol/L"],
        ["PT-0001,F,,54,2026-10-20,TC,5,mmol/L", "PT-0001,F,,54,2026-10-20,Cholesterol,210,mg/dL"],
        ["PT-0001,F,,54,2026-10-20,FBS,6,mmol/L", "PT-0001,F,,54,2026-10-20,Fasting glucose,116,mg/dL"],
        ["PT-0001,F,,54,2026-10-20,Creatinine,1,mg/dL", "PT-0001,F,,54,2026-10-20,CREAT,132,µmol/L"],
        ["PT-0001,F,,54,2026-10-20,HbA1c (NGSP),6,%", "PT-0001,F,,54,2026-10-20,HbA1c (IFCC),47,mmol/mol"],
    ],
)
def test_copies_that_disagree_are_all_reviewed(ref, rows):
    result = ingest_csv(HEADER + "\n".join(rows) + "\n", ref)

    assert result.accepted == []
    assert result.duplicates == []
    assert [r.raw.source_row for r in result.quarantined] == [2, 3]
    assert "more than once, with different values" in result.quarantined[0].reason


def test_the_kept_copy_takes_the_date_of_birth_from_its_twin(ref):
    # The kept mmol/mol copy says only "Adult" (Gemini review 9, R9-03).
    text = (
        HEADER
        + "PT-0001,F,1972-10-21,53,2026-10-20,HbA1c (NGSP),6.5,%\n"
        + "PT-0001,F,,Adult,2026-10-20,HbA1c (IFCC),48,mmol/mol\n"
    )

    (kept,) = ingest_csv(text, ref).accepted

    assert (kept.raw.source_row, kept.date_of_birth, kept.age_at_collection_years) == (3, date(1972, 10, 21), 53)


def test_a_copy_under_review_sends_the_other_copy_to_review(ref):
    # The unreadable copy may hold the lab's real value, e.g. a critical potassium.
    text = HEADER + "PT-0001,F,,54,2026-10-20,K,4.1,mmol/L\nPT-0001,F,,54,2026-10-20,Potassium,7.1 (H),mmol/L\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert [(r.raw.source_row, r.reason) for r in result.quarantined] == [
        (2, "Another Potassium result on this report needs review."),
        (3, 'Value "7.1 (H)" is not a number.'),
    ]


@pytest.mark.parametrize("bad_date", ["20/10/2026", "2062-10-20", "1926-10-20"])
def test_in_l1_a_copy_with_no_usable_date_reviews_the_test_on_every_visit(ref, bad_date):
    # The row could belong to any visit of the patient in the file (Gemini review 9, R9-03).
    text = (
        HEADER
        + "PT-0001,F,,54,2026-10-20,K,4.1,mmol/L\n"
        + "PT-0001,F,,54,2026-09-01,K,4.4,mmol/L\n"
        + f"PT-0001,F,,54,{bad_date},Potassium,7.1,mmol/L\n"
        + "PT-0001,F,,54,2026-10-20,Na,140,mmol/L\n"
    )

    result = ingest_csv(text, ref)

    assert [r.biomarker_code for r in result.accepted] == ["NA"]
    assert [r.raw.source_row for r in result.quarantined] == [2, 3, 4]
    assert "its collection date can't be used" in result.quarantined[0].reason


@pytest.mark.parametrize(
    "shifted_row",
    [
        # A missing comma moves "NA" (not available) into the test column, where it reads as sodium.
        "PT-0001,F,1972-10-21,2026-10-20,ALT,NA,U/L,7-56",
        # The same row shifted the other way: the unit lands in the range column.
        "PT-0001,F,,53,2026-10-20,Na,,140,mmol/L",
    ],
)
def test_a_shifted_row_is_never_used_to_link_other_results(ref, shifted_row):
    # Its cells may be in the wrong columns, so its test and date mean nothing (Gemini review 10, R10-01).
    header = "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"
    text = header + "PT-0001,F,1972-10-21,53,2026-09-01,Na,140,mmol/L,135-145\n" + shifted_row + "\n"

    result = ingest_csv(text, ref)

    assert [r.raw.source_row for r in result.accepted] == [2]
    assert [r.raw.source_row for r in result.quarantined] == [3]


def test_in_l2_a_line_with_a_bad_date_is_its_own_report(ref):
    # Each L2 line is one report, so another line's potassium is not a copy of it.
    text = (
        "patient_ref,sex,dob,age,collected_at,K [mmol/L]\n"
        "PT-0001,F,,54,2026-10-20,4.1\n"
        "PT-0001,F,,54,20/10/2026,7.1\n"
    )

    result = ingest_csv(text, ref)

    assert [r.raw.source_row for r in result.accepted] == [2]
    assert [r.raw.source_row for r in result.quarantined] == [3]


def test_in_l2_copies_on_one_line_are_one_report(ref):
    text = "patient_ref,sex,dob,age,collected_at,K [mmol/L],Potassium [mmol/L]\nPT-0001,F,,54,2026-10-20,4.1,7.1\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert len(result.quarantined) == 2


def test_l1_rows_mixing_date_only_and_timed_on_one_day_are_reviewed(ref):
    # One visit or two? Nobody can tell (Gemini review 9, R9-05).
    text = (
        HEADER
        + "PT-0001,F,,54,2026-10-20 08:30,HbA1c (NGSP),6.5,%\n"
        + "PT-0001,F,,54,2026-10-20,HbA1c (IFCC),58,mmol/mol\n"
        + "PT-0001,F,,54,2026-10-21 09:00,K,4.1,mmol/L\n"
    )

    result = ingest_csv(text, ref)

    assert [r.raw.source_row for r in result.accepted] == [4]
    assert [r.raw.source_row for r in result.quarantined] == [2, 3]
    assert "collection time on some rows and not on others" in result.quarantined[0].reason


def test_l2_lines_mixing_date_only_and_timed_on_one_day_are_reviewed(ref):
    # One visit or two? Same rule as L1 (Gemini review 12, R12-03).
    text = "patient_ref,sex,dob,age,collected_at,ALT [U/L]\nPT-0001,F,,54,2026-10-20 08:30,40\nPT-0001,F,,54,2026-10-20,85\n"

    result = ingest_csv(text, ref)

    assert result.accepted == []
    assert "collection time on some rows and not on others" in result.quarantined[0].reason


def test_the_same_test_on_different_visits_is_not_a_duplicate(ref):
    text = HEADER + "PT-0001,F,,54,2026-10-20,K,4.1,mmol/L\nPT-0001,F,,54,2026-10-21,K,4.6,mmol/L\n"

    assert len(ingest_csv(text, ref).accepted) == 2
