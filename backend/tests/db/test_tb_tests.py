"""The coded tuberculosis tests end to end (D-145): GeneXpert MTB/RIF and sputum AFB smear, with the
sample file in tests/fixtures/tb_report.csv."""

from datetime import date

import pytest
from decimal import Decimal

from sqlalchemy import select

from app.config import Settings
from app.models import (
    Biomarker,
    Flag,
    Insight,
    InsightRule,
    LabReport,
    Patient,
    QuarantinedRecord,
    Severity,
    TestResult,
)
from app.services import clinical
from app.services.uploads import save_upload
from tests.conftest import BACKEND_DIR

SAMPLE = BACKEND_DIR / "tests" / "fixtures" / "tb_report.csv"


def _upload(db, seed_user, tmp_path):
    return save_upload(db, "tb.csv", SAMPLE.read_bytes(), seed_user, today=date(2026, 11, 10),
                       settings=Settings(upload_dir=tmp_path))


def _patient_id(db, ref):
    return db.scalar(select(Patient.id).where(Patient.anon_ref == ref))


def test_wordings_are_matched_and_failed_runs_go_to_review(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    assert (upload.accepted_count, upload.quarantined_count) == (7, 3)
    reasons = sorted(q.reason for q in db.scalars(select(QuarantinedRecord).where(QuarantinedRecord.upload_id == upload.id)))
    starts = ("An invalid, error or no-result GeneXpert run", "The rifampicin resistance result is missing",
              "The smear grade is missing")
    assert [r.startswith(s) for r, s in zip(reasons, starts)] == [True, True, True]


def test_a_coded_result_is_stored_as_its_rank_and_shown_as_its_answer(db, seed_user, tmp_path):
    _upload(db, seed_user, tmp_path)

    results = {r.biomarker.code: r for r in clinical.latest_results(db, _patient_id(db, "TB-0001"))}

    xpert, afb = results["XPERT"], results["AFB"]
    assert (xpert.value, xpert.answer, xpert.range_status) == (Decimal("2"), "MTB detected, rifampicin resistance not detected", "high")
    assert xpert.raw_value == "MTB DETECTED MEDIUM; RIF Resistance NOT DETECTED"  # the lab's text, kept as printed
    assert (afb.value, afb.answer) == (Decimal("4"), "2+")


def test_rifampicin_resistance_is_a_critical_flag_worded_as_the_finding(db, seed_user, tmp_path):
    _upload(db, seed_user, tmp_path)

    (flag,) = clinical.flags(db, clinical.flag_query().where(LabReport.patient_id == _patient_id(db, "TB-0002")))

    assert (flag.severity, flag.category, flag.answer) == (Severity.CRITICAL, "critical_high",
                                                          "MTB detected, rifampicin resistance detected")
    assert flag.reason == "GeneXpert MTB/RIF: MTB detected, rifampicin resistance detected. This is a critical finding."
    assert "WHO" in flag.source


def test_each_pattern_raises_its_comments(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    rows = db.execute(select(Patient.anon_ref, InsightRule.code).select_from(Insight).join(InsightRule)
                      .join(LabReport).join(Patient).where(LabReport.upload_id == upload.id)).all()
    found: dict[str, set[str]] = {}
    for ref, code in rows:
        found.setdefault(ref, set()).add(code)
    assert found == {
        "TB-0001": {"R6_XPERT_MTB_DETECTED", "R8_AFB_SEEN"},
        "TB-0002": {"R6_XPERT_MTB_DETECTED", "R7_XPERT_RIF_RESISTANCE"},
        "TB-0003": {"R8_AFB_SEEN", "R9_AFB_SEEN_XPERT_NEGATIVE"},
        "TB-0005": {"R2_CRP_20_TO_100"},
    }


def test_coded_results_get_no_change_or_trend_check_and_the_chart_opens_on_one_only_without_numbers(db, seed_user, tmp_path):
    _upload(db, seed_user, tmp_path)
    save_upload(db, "tb-later.csv", (
        "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"
        "TB-0001,M,,34,2026-11-09 09:00,Sputum AFB,Negative,,\n").encode(), seed_user,
        today=date(2026, 11, 10), settings=Settings(upload_dir=tmp_path))

    flag_types = db.scalars(select(Flag.flag_type).join(TestResult).join(Biomarker, TestResult.biomarker_id == Biomarker.id)
                            .where(Biomarker.code == "AFB")).all()
    assert set(flag_types) == {"range"}  # 2+ then Negative: no "significant change"
    # Only coded results: the chart opens on the most serious finding, GeneXpert's "MTB detected",
    # not on the later negative smear (D-155).
    assert clinical.most_serious_test(db, _patient_id(db, "TB-0001")) == "XPERT"
    save_upload(db, "tb-numbers.csv", (
        "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"
        "TB-0001,M,,34,2026-11-09 10:00,Sodium,140,mmol/L,\n").encode(), seed_user,
        today=date(2026, 11, 10), settings=Settings(upload_dir=tmp_path))
    assert clinical.most_serious_test(db, _patient_id(db, "TB-0001")) == "NA"  # a number comes first, even a normal one


def test_thresholds_for_a_coded_test_are_refused(ref):
    from app.services.analysis_settings import check_threshold_row

    row = {"biomarker_code": "AFB", "delta_abs": "1", "delta_pct": "20", "delta_rule": "either", "delta_max_days": "30",
           "trend_slope_per_30_days": "1", "trend_window_n": "5", "trend_min_points": "3", "trend_min_span_days": "14",
           "trend_max_age_days": "730", "delta_source": "x", "trend_source": "x"}
    with pytest.raises(ValueError, match="reports a finding, not a number"):
        check_threshold_row(row, ref, "admin")


def test_an_xpert_ultra_trace_result_goes_to_review(ref):
    # Gemini review 68: only Ultra prints "trace", and Ultra is out of scope, so the word is not ignored.
    from app.ingestion.normalise import normalise_record
    from app.ingestion.records import RawRecord, SetAsideRecord

    raw = RawRecord(2, "TB-0009", "M", "", "40", "2026-11-03 09:00", "GeneXpert MTB/RIF",
                    "MTB DETECTED TRACE; RIF Resistance INDETERMINATE", "")
    record = normalise_record(raw, ref)

    assert isinstance(record, SetAsideRecord) and "is not a recognised result" in record.reason
