"""The layout L2 parser (one row per report, one column per test): one record per filled cell, an
empty cell meaning the test was not done, and a wrong header rejecting the whole file (D-035)."""

import pytest

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.csv_wide import parse_csv_wide

HEADER = "patient_ref,sex,dob,age,collected_at,ALT (SGPT) [U/L],Sodium [mmol/L],Glucose [mg/dL]\n"


def test_reads_one_record_per_filled_cell():
    records = parse_csv_wide(HEADER + "PT-0001,F,,54,2026-10-20,40,140,98\n")

    assert [(r.test_name, r.value, r.unit) for r in records] == [
        ("ALT (SGPT)", "40", "U/L"), ("Sodium", "140", "mmol/L"), ("Glucose", "98", "mg/dL"),
    ]
    assert {(r.source_row, r.patient_ref, r.sex, r.age, r.collected_at) for r in records} == {
        (2, "PT-0001", "F", "54", "2026-10-20"),
    }
    assert [r.source_column for r in records] == ["ALT (SGPT) [U/L]", "Sodium [mmol/L]", "Glucose [mg/dL]"]


def test_empty_cell_means_the_test_was_not_done():
    records = parse_csv_wide(HEADER + "PT-0001,F,,54,2026-10-20,,140, \n")

    assert [r.test_name for r in records] == ["Sodium"]


def test_text_in_a_result_cell_is_kept_for_the_normaliser():
    # "N/A" means "not available"; it goes to review instead of being dropped (D-035).
    (record,) = parse_csv_wide(HEADER + "PT-0001,F,,54,2026-10-20,N/A,,\n")

    assert (record.test_name, record.value) == ("ALT (SGPT)", "N/A")


def test_rows_are_numbered_by_file_line():
    records = parse_csv_wide(HEADER + "PT-0001,F,,54,2026-10-20,40,,\n\nPT-0002,M,,61,2026-10-21,22,,\n")

    assert [(r.source_row, r.patient_ref) for r in records] == [(2, "PT-0001"), (4, "PT-0002")]


def test_row_with_a_missing_comma_becomes_one_review_record():
    # Every later cell would sit under the wrong test, so no value can be tied to a test.
    (record,) = parse_csv_wide(HEADER + "PT-0001,F,54,2026-10-20,40,140,98\n")

    assert record.layout_problem == "Row has 7 values but the header has 8 columns."
    assert (record.test_name, record.value, record.source_row) == ("", "", 2)


def test_row_with_an_extra_value_becomes_one_review_record():
    (record,) = parse_csv_wide(HEADER + "PT-0001,F,,54,2026-10-20,40,140,98,7\n")

    assert "outside the 8 named columns" in record.layout_problem


def test_missing_comma_is_caught_when_the_header_ends_with_a_comma():
    # Counting only named columns, the row's 8 cells would look complete, and sodium 98 and
    # ALT 140 would be read from the wrong columns (Gemini review 7, R7-01).
    (record,) = parse_csv_wide(HEADER.rstrip("\n") + ",\nPT-0001,F,,54,2026-10-20,140,98,\n")

    assert record.layout_problem == "Row has 8 values but the header has 9 columns."


def test_report_line_with_no_results_is_kept_as_one_record():
    # It is reviewed, and its patient details still count in the cross-row check (R7-04).
    (record,) = parse_csv_wide(HEADER + "PT-0001,M,,54,2026-10-20,,,\n")

    assert (record.patient_ref, record.sex, record.test_name, record.value, record.layout_problem) == (
        "PT-0001", "M", "", "", ""
    )


def test_trailing_comma_is_harmless():
    records = parse_csv_wide(HEADER.rstrip("\n") + ",\nPT-0001,F,,54,2026-10-20,40,140,98,\n")

    assert len(records) == 3
    assert all(r.layout_problem == "" for r in records)


def test_patient_column_names_ignore_case_and_test_names_keep_theirs():
    (record,) = parse_csv_wide(" Patient_Ref , SEX ,Age,Collected_At, NA [mmol/L] \nPT-0001,M,40,2026-10-20,140\n")

    assert (record.patient_ref, record.test_name, record.unit) == ("PT-0001", "NA", "mmol/L")


def test_quoted_test_column_may_contain_a_comma():
    (record,) = parse_csv_wide('patient_ref,sex,age,collected_at,"Bilirubin, total [µmol/L]"\nPT-0001,F,54,2026-10-20,9\n')

    assert (record.test_name, record.unit, record.value) == ("Bilirubin, total", "µmol/L", "9")


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ("patient_ref,sex,age,collected_at,Sodium [mmol/L],sodium  [mmol/L]", "more than once"),
        # Same test and unit, written differently (Gemini review 7, R7-02).
        ("patient_ref,sex,age,collected_at,Sodium [mmol/L],Sodium[ mmol/l ]", "more than once"),
        ("patient_ref,sex,age,collected_at,Creatinine [µmol/L],Creatinine [μmol/L]", "more than once"),
        ("patient_ref,sex,age,age,collected_at,Sodium [mmol/L]", "more than once"),
        # A unit in round brackets can't be told from a name like "ALT (SGPT)".
        ("patient_ref,sex,age,collected_at,Sodium (mmol/L)", "neither a patient column"),
        # A misspelt patient column would otherwise be dropped without a word (R3-01).
        ("patient_ref,sex,date_of_birth,age,collected_at,Sodium [mmol/L]", "'date_of_birth'"),
        ("patient_ref,sex,age,collected_at,Sodium []", "needs both a test name and a unit"),
        ("patient_ref,sex,age,collected_at,[mmol/L]", "needs both a test name and a unit"),
        ("patient_ref,sex,age,collected_at", "No test columns"),
        ("patient_ref,age,collected_at,Sodium [mmol/L]", "Missing required columns: sex"),
        ("patient_ref,sex,collected_at,Sodium [mmol/L]", "'dob' or an 'age'"),
    ],
)
def test_a_wrong_header_rejects_the_whole_file(header, message):
    with pytest.raises(LayoutError, match=message):
        parse_csv_wide(header + "\nPT-0001,F,54,2026-10-20,140\n")


def test_empty_file_is_rejected():
    with pytest.raises(LayoutError, match="empty"):
        parse_csv_wide("\n\n")
