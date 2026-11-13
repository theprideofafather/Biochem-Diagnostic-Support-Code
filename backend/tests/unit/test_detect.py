"""Telling layout L1 from L2 by the CSV header, and refusing a header that fits neither or both
(FR-ING-5)."""

import pytest

from app.ingestion.detect import Layout, detect_csv_layout
from app.ingestion.parsers import LayoutError


@pytest.mark.parametrize(
    ("header", "layout"),
    [
        ("patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range", Layout.CSV_LONG),
        ("﻿Patient_Ref,Sex,Age,Collected_At,Test,Value,Unit", Layout.CSV_LONG),
        ("patient_ref,sex,age,collected_at,ALT [U/L],Sodium [mmol/L]", Layout.CSV_WIDE),
        ("patient_ref,sex,age,collected_at,ALT (SGPT) [U/L]", Layout.CSV_WIDE),
        # An L1 file missing a column goes to the L1 parser, which names it (R7-05).
        ("patient_ref,sex,age,collected_at,test,unit", Layout.CSV_LONG),
    ],
)
def test_layout_is_read_from_the_header(header, layout):
    assert detect_csv_layout(header + "\nPT-0001,F,54,2026-10-20,40\n") is layout


@pytest.mark.parametrize(
    "header",
    ["patient_ref,sex,age,collected_at,test,value,unit,ALT [U/L]", "patient_ref,sex,age,collected_at,test,ALT [U/L]"],
)
def test_header_with_both_layouts_is_rejected(header):
    with pytest.raises(LayoutError, match="one layout"):
        detect_csv_layout(header + "\n")


@pytest.mark.parametrize(
    "text",
    [
        "patient_ref,sex,age,collected_at,Sodium (mmol/L)\n",  # unit in round brackets
        "Name,Hospital No,Result\n",
    ],
)
def test_header_matching_no_layout_is_rejected_with_the_rules(text):
    with pytest.raises(LayoutError, match="no supported layout.*'Name \\[unit\\]'"):
        detect_csv_layout(text)


def test_empty_file_is_rejected():
    with pytest.raises(LayoutError, match="empty"):
        detect_csv_layout("")
