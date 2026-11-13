"""The reference range seed file is checked before anything reaches the database (D-040)."""

import pytest

from app.ingestion.reference_data import read_rows
from app.models import RangeSex
from app.services.reference import parse_range_rows
from tests.conftest import SEEDS_DIR


@pytest.fixture
def rows():
    return read_rows(SEEDS_DIR / "reference_ranges.csv")


def test_the_stage_2_ranges_are_complete_and_consistent(rows, ref):
    seeds = parse_range_rows(rows, ref)

    assert len(seeds) == 29  # 23 from Stage 2, ALP split by sex (D-047), 3 respiratory (D-143), 2 TB (D-145)
    by_key = {(s.biomarker_code, s.sex): s for s in seeds}
    potassium = by_key["K", RangeSex.ANY]
    assert [str(v) for v in (potassium.low, potassium.high, potassium.critical_low, potassium.critical_high)] == [
        "3.5", "5.1", "2.5", "6.5"]
    assert by_key["CHOL", RangeSex.ANY].high_is_cutoff  # NCEP "< 5.2": 5.2 itself is High (D-034)
    assert by_key["GLU_R", RangeSex.ANY].low is None  # critical limits only (D-014)
    respiratory = {"CRP", "PCT", "ADA_PF", "XPERT", "AFB"}
    assert all("consulting MLS" in s.source for s in seeds if s.biomarker_code not in respiratory)
    # The respiratory ranges were checked against published sources, not given by the scientist (D-143).
    assert all("checked against published guidance" in s.source and "MLS" not in s.source
               for s in seeds if s.biomarker_code in respiratory)
    # NCEP's own mg/dL figures, for lipids printed in mg/dL (D-075).
    tg = by_key["TG", RangeSex.ANY].conventional
    assert (tg.unit, tg.high, tg.critical_high) == ("mg/dL", 150, 1000)
    assert {s.biomarker_code for s in seeds if s.conventional} == {"CHOL", "LDL", "TG"}  # not HDL (D-082)


def _edit(rows, row_key, changes):
    edited = [dict(r) for r in rows]
    for row in edited:
        if (row["biomarker_code"], row["sex"]) == row_key:
            row.update(changes)
    return edited


@pytest.mark.parametrize(
    ("code", "sex", "changes", "message"),
    [
        ("K", "any", {"biomarker_code": "KK"}, "unknown biomarker"),
        ("K", "any", {"critical_low": "3.6"}, "critical low above low"),
        ("K", "any", {"critical_high": "5.0"}, "critical high below high"),
        ("K", "any", {"low": "5.2"}, "low must be below high"),
        ("K", "any", {"source": ""}, "needs a source"),
        ("K", "any", {"high": "5.15"}, "more than the 1 decimal places"),
        # Gemini review 11, R11-04: critical limits reversed, or beyond what can be measured.
        ("GLU_R", "any", {"critical_low": "25.0", "critical_high": "2.2"}, "critical low must be below critical high"),
        ("TG", "any", {"critical_low": "1.80"}, "critical low not below high"),
        ("EGFR", "any", {"critical_high": "50"}, "low not below critical high"),
        ("K", "any", {"critical_high": "20.0"}, "outside K's plausible range"),
        ("K", "any", {"sex": "X"}, "sex must be M, F or any"),
        ("GLU_R", "any", {"critical_low": "", "critical_high": ""}, "at least one limit"),
        ("ALT", "F", {"sex": "any"}, "overlaps"),
        ("ALT", "F", {"age_min_years": "40"}, "no ALT range for sex F from age 18"),
        # Gemini review 19, R19-01: these parse, then break a comparison or the database column.
        ("K", "any", {"high": "Infinity"}, "not a number"),
        ("K", "any", {"low": "NaN"}, "not a number"),
        ("K", "any", {"age_max_years": "40000"}, "adult years 18–130"),
        ("K", "any", {"age_min_years": "0"}, "adult years 18–130"),  # children are out of scope (D-019)
        # Conventional limits (D-075): the same limits, so the same shape, and close to the mmol/L ones.
        ("TG", "any", {"conventional_unit": ""}, "need a conventional unit"),
        ("TG", "any", {"conventional_unit": "g/L"}, "not a conventional unit accepted for TG"),
        ("TG", "any", {"conventional_unit": "mmol/L"}, "not a conventional unit accepted for TG"),
        ("TG", "any", {"conventional_critical_high": ""}, "conventional_critical_high must be given exactly when"),
        ("CHOL", "any", {"conventional_low": "100"}, "conventional_low must be given exactly when"),
        ("TG", "any", {"conventional_high": "15"}, "not within 2% of high 1.70 mmol/L"),
        # A different limit, not the same one rounded: NCEP's 50 mg/dL is 1.29, not her 1.20 (D-082).
        ("HDL", "F", {"conventional_unit": "mg/dL", "conventional_low": "50"}, "not within 2% of low 1.20 mmol/L"),
        ("HDL", "F", {"conventional_low": "Infinity"}, "not a number"),
    ],
)
def test_a_bad_row_rejects_the_file(rows, ref, code, sex, changes, message):
    with pytest.raises(ValueError, match=message):
        parse_range_rows(_edit(rows, (code, sex), changes), ref)


def test_a_missing_biomarker_is_caught(rows, ref):
    # Without a range, every HbA1c result would silently get "no range" in Phase 5.
    with pytest.raises(ValueError, match="no HBA1C range"):
        parse_range_rows([r for r in rows if r["biomarker_code"] != "HBA1C"], ref)
