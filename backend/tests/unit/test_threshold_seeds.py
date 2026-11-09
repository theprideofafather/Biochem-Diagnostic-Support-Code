"""The delta and trend threshold file is checked before anything reaches the database (D-052);
an admin's thresholds pass the same checks (D-056)."""

import pytest

from app.ingestion.reference_data import read_rows
from app.services.analysis_settings import parse_threshold_rows
from tests.conftest import SEEDS_DIR


@pytest.fixture
def rows():
    return read_rows(SEEDS_DIR / "analysis_thresholds.csv")


def test_the_stage_3_thresholds_load(rows, ref):
    assert len(parse_threshold_rows(rows, ref)) == len(ref.biomarkers) - 1  # all but random glucose


@pytest.mark.parametrize(("changes", "message"), [
    # Gemini review 19, R19-01: values that parse but would switch a check off or overflow a column.
    ({"delta_pct": "Infinity"}, "not a number"),
    ({"delta_abs": "NaN"}, "not a number"),
    ({"delta_pct": "1001"}, "delta_pct above 1000"),
    ({"delta_abs": "20.0"}, "larger than K's whole plausible span"),  # K is plausible from 0.5 to 15
    ({"trend_slope_per_30_days": "100"}, "larger than K's plausible span"),
    ({"trend_window_n": "101"}, "trend_window_n above 100"),
    ({"trend_max_age_days": "40000"}, "days above 3650"),
])
def test_a_bad_threshold_rejects_the_file(rows, ref, changes, message):
    edited = [dict(r) | changes if r["biomarker_code"] == "K" else r for r in rows]

    with pytest.raises(ValueError, match=message):
        parse_threshold_rows(edited, ref)
