"""The layout L1 parser (one row per result): every cell kept as the original text, file row numbers
kept, a malformed row sent to review, and a wrong header rejecting the whole file (D-022)."""

import pytest

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.csv_long import parse_csv_long

HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"


def test_reads_one_record_per_row_with_file_row_numbers():
    records = parse_csv_long(
        HEADER
        + "PT-0001,F,,54,2026-10-20,ALT,40,U/L,7-56\n"
        + "PT-0001,F,,54,2026-10-20,K,4.1,mmol/L,\n"
    )

    assert [r.source_row for r in records] == [2, 3]
    assert records[0].test_name == "ALT"
    assert records[0].value == "40"
    assert records[0].printed_range == "7-56"
    assert records[1].printed_range == ""


def test_keeps_every_cell_as_the_original_text():
    (record,) = parse_csv_long(HEADER + "PT-0001,F,,54,2026-10-20,Na,140.0,mmol/L,\n")

    assert record.value == "140.0"


def test_sodium_written_as_NA_is_not_read_as_missing():
    (record,) = parse_csv_long(HEADER + "PT-0001,F,,54,2026-10-20,NA,140,mmol/L,\n")

    assert record.test_name == "NA"


def test_header_names_ignore_case_and_spaces():
    (record,) = parse_csv_long(
        " Patient_Ref , SEX ,Age,Collected_At,Test,Value,Unit\nPT-0001,M,40,2026-10-20,ALT,40,U/L\n"
    )

    assert record.patient_ref == "PT-0001"
    assert record.dob == ""


def test_row_with_a_missing_comma_is_marked_for_review():
    # One comma short: every later cell would sit in the wrong column (Gemini review 2, F-02).
    (record,) = parse_csv_long(HEADER + "PT-0001,F,54,2026-10-20,ALT,40,U/L,\n")

    assert record.layout_problem == "Row has 8 values but the header has 9 columns."


def test_missing_comma_is_caught_when_the_header_ends_with_a_comma():
    # The row has as many cells as the named columns, but one fewer than the header (R7-01).
    (record,) = parse_csv_long(HEADER.rstrip("\n") + ",\nPT-0001,F,54,2026-10-20,ALT,40,U/L,7-56,\n")

    assert record.layout_problem == "Row has 9 values but the header has 10 columns."


def test_row_with_an_extra_value_is_marked_for_review():
    (record,) = parse_csv_long(HEADER + "Lab1,PT-0001,F,,54,2026-10-20,ALT,40,U/L,7-56\n")

    assert "outside the 9 named columns" in record.layout_problem


def test_trailing_comma_is_harmless():
    (record,) = parse_csv_long(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L,,\n")

    assert record.layout_problem == ""
    assert (record.patient_ref, record.value) == ("PT-0001", "40")


@pytest.mark.parametrize("extra_header", ["Value", "value", " VALUE "])
def test_a_column_named_twice_rejects_the_whole_file(extra_header):
    # Otherwise one of the two values would be used silently (Gemini review 2, F-07).
    with pytest.raises(LayoutError, match="more than once"):
        parse_csv_long(
            f"patient_ref,sex,age,collected_at,test,value,unit,{extra_header}\n"
            "PT-0001,F,54,2026-10-20,ALT,40,U/L,99\n"
        )


def test_blank_lines_do_not_shift_row_numbers():
    records = parse_csv_long(
        HEADER + "\nPT-0001,F,,54,2026-10-20,ALT,40,U/L,\n\nPT-0001,F,,54,2026-10-20,K,4.1,mmol/L,\n"
    )

    assert [r.source_row for r in records] == [3, 5]


def test_byte_order_mark_from_excel_is_ignored():
    (record,) = parse_csv_long("\ufeff" + HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L,\n")

    assert record.patient_ref == "PT-0001"


def test_quoted_test_name_may_contain_a_comma():
    (record,) = parse_csv_long(HEADER + 'PT-0001,F,,54,2026-10-20,"Bilirubin, total",9,µmol/L,\n')

    assert (record.test_name, record.value, record.layout_problem) == ("Bilirubin, total", "9", "")


def test_unclosed_quote_rejects_the_whole_file():
    with pytest.raises(LayoutError, match="Not a readable CSV"):
        parse_csv_long(HEADER + 'PT-0001,F,,54,2026-10-20,"ALT,40,U/L,\n')


def test_missing_required_column_rejects_the_whole_file():
    with pytest.raises(LayoutError, match="unit"):
        parse_csv_long("patient_ref,sex,age,collected_at,test,value\nPT-0001,F,54,2026-10-20,ALT,40\n")


def test_file_needs_dob_or_age_column():
    with pytest.raises(LayoutError, match="dob"):
        parse_csv_long("patient_ref,sex,collected_at,test,value,unit\nPT-0001,F,2026-10-20,ALT,40,U/L\n")


def test_empty_file_is_rejected():
    with pytest.raises(LayoutError):
        parse_csv_long("")


def test_unknown_column_rejects_the_whole_file():
    # "date_of_birth" instead of "dob" would otherwise be dropped without a word (R3-01).
    with pytest.raises(LayoutError, match="Unknown column 'date_of_birth'"):
        parse_csv_long(
            "patient_ref,sex,date_of_birth,age,collected_at,test,value,unit\n"
            "PT-0001,F,2014-05-01,18,2026-10-20,ALT,40,U/L\n"
        )


def test_trailing_comma_on_the_header_and_rows_is_harmless():
    (record,) = parse_csv_long(HEADER.rstrip("\n") + ",\nPT-0001,F,,54,2026-10-20,ALT,40,U/L,,\n")

    assert (record.value, record.layout_problem) == ("40", "")
