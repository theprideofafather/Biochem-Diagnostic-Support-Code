"""The respiratory and infection panel end to end, with the sample file in tests/fixtures/respiratory_report.csv (D-143)."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.config import Settings
from app.models import Biomarker, Flag, FlagType, Insight, InsightRule, LabReport, Patient, TestResult
from app.services.uploads import save_upload
from tests.conftest import BACKEND_DIR

SAMPLE = BACKEND_DIR / "tests" / "fixtures" / "respiratory_report.csv"


def _upload(db, seed_user, tmp_path):
    return save_upload(db, "respiratory.csv", SAMPLE.read_bytes(), seed_user, today=date(2026, 11, 10),
                       settings=Settings(upload_dir=tmp_path))


def _comments(db, upload_id):
    rows = db.execute(select(Patient.anon_ref, InsightRule.code).select_from(Insight).join(InsightRule)
                      .join(LabReport).join(Patient).where(LabReport.upload_id == upload_id)).all()
    found: dict[str, set[str]] = {}
    for ref, code in rows:
        found.setdefault(ref, set()).add(code)
    return found


def test_the_sample_file_is_read_and_the_bare_ada_set_aside(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    # 15 rows: "ADA" with no specimen is out of scope; only pleural fluid ADA is covered.
    assert (upload.accepted_count, upload.out_of_scope_count, upload.quarantined_count) == (14, 1, 0)


def test_crp_in_mg_per_dl_and_pct_in_micrograms_per_litre_are_converted(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    values = dict(db.execute(select(Biomarker.code, TestResult.value)
                             .join(Biomarker, TestResult.biomarker_id == Biomarker.id)
                             .join(LabReport, TestResult.report_id == LabReport.id).join(Patient)
                             .where(LabReport.upload_id == upload.id, Patient.anon_ref == "RESP-0005")).all())
    assert values == {"CRP": Decimal("90.0"), "PCT": Decimal("0.60")}


def test_each_pattern_raises_the_comments_its_guidance_gives(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    assert _comments(db, upload.id) == {
        "RESP-0001": {"R1_CRP_ABOVE_100", "R3_PCT_AT_LEAST_0_5", "D14_ALBUMIN_LOW"},
        "RESP-0002": {"R2_CRP_20_TO_100", "R4_CRP_RAISED_PCT_LOW"},
        "RESP-0003": {"R2_CRP_20_TO_100", "R4_CRP_RAISED_PCT_LOW", "R5_PLEURAL_ADA_TB", "D14_ALBUMIN_LOW"},
        "RESP-0005": {"R2_CRP_20_TO_100", "R3_PCT_AT_LEAST_0_5"},
    }  # RESP-0004 is normal throughout


def test_raised_markers_are_flagged_and_get_no_delta_or_trend_check(db, seed_user, tmp_path):
    upload = _upload(db, seed_user, tmp_path)

    flags = db.execute(select(Patient.anon_ref, Biomarker.code, Flag.flag_type).select_from(Flag)
                       .join(TestResult, Flag.result_id == TestResult.id)
                       .join(Biomarker, TestResult.biomarker_id == Biomarker.id)
                       .join(LabReport, TestResult.report_id == LabReport.id).join(Patient)
                       .where(LabReport.upload_id == upload.id)).all()
    assert ("RESP-0001", "CRP", FlagType.RANGE) in flags
    assert ("RESP-0003", "ADA_PF", FlagType.RANGE) in flags
    assert not any(code == "PCT" and ref == "RESP-0002" for ref, code, _ in flags)  # 0.07 is in range
    assert {flag_type for *_, flag_type in flags} == {FlagType.RANGE}
