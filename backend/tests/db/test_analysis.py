"""Delta, trend and interpretive comments stored when uploads are saved (FR-DLT, FR-TRD, FR-INS, D-052)."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.config import Settings
from app.models import (
    AnalysisThreshold,
    AuditEntry,
    Biomarker,
    Flag,
    FlagStatus,
    FlagType,
    Insight,
    InsightRule,
    LabReport,
    Severity,
    TestResult,
)
from app.services.uploads import save_upload

HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit\n"


@pytest.fixture
def upload(db, seed_user, tmp_path):
    names = iter(range(1, 100))

    def upload(*rows: str):
        return save_upload(db, f"file{next(names)}.csv", (HEADER + "\n".join(rows) + "\n").encode(), seed_user,
                           today=date(2026, 10, 28), settings=Settings(upload_dir=tmp_path))
    return upload


def _flags(db, flag_type, code="K"):
    return db.execute(
        select(TestResult.raw_value, Flag.category, Flag.severity, Flag.threshold_id, Flag.reason)
        .join(TestResult, Flag.result_id == TestResult.id).join(Biomarker).join(LabReport)
        .where(Flag.flag_type == flag_type, Biomarker.code == code).order_by(LabReport.collected_at)).all()


def test_a_significant_change_is_flagged_for_information_while_in_range(db, upload):
    upload("PT-0001,F,,54,2026-10-01,K,4.1,mmol/L")
    upload("PT-0001,F,,54,2026-10-10,K,5.0,mmol/L")  # +0.9 mmol/L in 9 days, still normal

    ((value, category, severity, threshold_id, reason),) = _flags(db, FlagType.DELTA)
    assert (value, str(category), severity) == ("5.0", "significant_change", Severity.INFO)  # Stage 3, B3
    assert "CLSI EP33" in db.get(AnalysisThreshold, threshold_id).delta_source
    assert reason.startswith("Potassium rose from 4.1 to 5 mmol/L")


def test_a_significant_change_to_an_abnormal_value_is_abnormal(db, upload):
    upload("PT-0001,F,,54,2026-10-01,K,4.1,mmol/L", "PT-0001,F,,54,2026-10-10,K,5.6,mmol/L")

    assert [(v, s) for v, _, s, _, _ in _flags(db, FlagType.DELTA)] == [("5.6", Severity.ABNORMAL)]


def test_a_steady_rise_is_a_trend_for_information(db, upload):
    upload(*[f"PT-0001,M,,60,2026-0{m}-01,Creatinine,{v},µmol/L" for m, v in zip(range(3, 8), (70, 80, 90, 100, 105))])

    trends = _flags(db, FlagType.TREND, "CREA")
    assert {(str(c), s) for _, c, s, _, _ in trends} == {("rising", Severity.INFO)}  # FR-TRD-3
    assert [v for v, *_ in trends] == ["90", "100", "105"]  # from the third result on (C2)


def test_random_glucose_gets_no_delta_or_trend(db, upload):
    upload(*[f"PT-0001,F,,54,2026-0{m}-01,RBS,{v},mmol/L" for m, v in zip(range(3, 8), (5, 9, 13, 17, 21))])

    assert _flags(db, FlagType.DELTA, "GLU_R") == [] and _flags(db, FlagType.TREND, "GLU_R") == []  # D-014


def test_a_late_older_report_rechecks_the_results_after_it(db, upload):
    # Creatinine 80 on 1 Jan and 82 on 1 Mar: no change worth a flag.
    upload("PT-0001,M,,60,2026-01-01,Creatinine,80,µmol/L", "PT-0001,M,,60,2026-03-01,Creatinine,82,µmol/L")
    assert _flags(db, FlagType.DELTA, "CREA") == []

    # A February report arrives later: 80 → 110 → 82. Both later results now changed sharply (FR-DLT-4).
    late = upload("PT-0001,M,,60,2026-02-01,Creatinine,110,µmol/L")

    assert [v for v, *_ in _flags(db, FlagType.DELTA, "CREA")] == ["110", "82"]
    entry = db.scalar(select(AuditEntry).where(AuditEntry.action == "upload", AuditEntry.entity_id == late.id))
    assert entry.details["earlier_results_reanalysed"] == 1


def test_an_acknowledged_flag_is_never_changed_by_a_recheck(db, upload, seed_user):
    upload("PT-0001,M,,60,2026-01-01,Creatinine,80,µmol/L", "PT-0001,M,,60,2026-03-01,Creatinine,110,µmol/L")
    flag = db.scalar(select(Flag).where(Flag.flag_type == FlagType.DELTA))
    flag.status, flag.reviewed_by, flag.reviewed_at = FlagStatus.ACKNOWLEDGED, seed_user.id, datetime.now(timezone.utc)
    reason = flag.reason

    upload("PT-0001,M,,60,2026-02-01,Creatinine,108,µmol/L")  # now 110 is only +2 from February

    db.refresh(flag)
    assert (flag.status, flag.reason) == (FlagStatus.ACKNOWLEDGED, reason)


def test_reviewed_rules_raise_comments_with_their_evidence(db, upload):
    stored = upload("PT-0001,F,,54,2026-10-20,ALT,88,U/L", "PT-0001,F,,54,2026-10-20,AST,70,U/L",
                    "PT-0001,F,,54,2026-10-20,FBS,6.5,mmol/L")

    insights = db.execute(select(InsightRule.code, Insight.evidence).join(InsightRule).join(LabReport)
                          .where(LabReport.upload_id == stored.id).order_by(InsightRule.code)).all()
    assert [code for code, _ in insights] == ["D1_HEPATOCELLULAR", "D5_IMPAIRED_FASTING_GLUCOSE"]
    assert insights[0][1]["ALT"] == {"status": "high", "value": "88", "comparator": "=", "unit": "U/L"}
    assert "Tietz" in insights[0][1]["source"]


def test_a_replaced_rule_keeps_its_comments_and_new_reports_get_the_new_version(db, upload, seed_user, tmp_path):
    # D-111: a comment keeps the wording, version and source it was raised with.
    from app.services.reference import seed_reference_data
    from tests.db.test_reference_store import D1_NEW_MESSAGE, reworded_rule_seeds

    upload("PT-0001,F,,54,2026-10-20,ALT,88,U/L", "PT-0001,F,,54,2026-10-20,AST,70,U/L")
    seed_reference_data(db, reworded_rule_seeds(tmp_path, "2026-11-01"), seed_user, update_rules=True)
    upload("PT-0002,M,,61,2026-10-21,ALT,90,U/L", "PT-0002,M,,61,2026-10-21,AST,75,U/L")

    rows = db.execute(select(Insight.message, Insight.evidence, InsightRule.version, InsightRule.is_active)
                      .join(InsightRule).where(InsightRule.code == "D1_HEPATOCELLULAR").order_by(Insight.id)).all()
    assert [(version, active) for _, _, version, active in rows] == [(1, False), (2, True)]
    (old_message, old_evidence, _, _), (new_message, new_evidence, _, _) = rows
    assert old_message.startswith("ALT and AST are both above the reference range")
    assert (old_evidence["rule_version"], new_message, new_evidence["rule_version"]) == (1, D1_NEW_MESSAGE, 2)


def test_a_delta_or_trend_flag_must_name_its_threshold(db, upload):
    from sqlalchemy.exc import IntegrityError

    upload("PT-0001,F,,54,2026-10-01,K,4.1,mmol/L", "PT-0001,F,,54,2026-10-10,K,5.0,mmol/L")
    flag = db.scalar(select(Flag).where(Flag.flag_type == FlagType.DELTA))
    flag.threshold_id = None

    with pytest.raises(IntegrityError):
        db.flush()


def test_a_censored_value_flagged_as_possibly_critical_gets_no_comment_claiming_it(db, upload):
    # eGFR "<60" is flagged "potential critical" (D-045), but it is not known to be ≤15, so the
    # kidney-failure comment must not fire (Gemini review 16, R16-01).
    stored = upload("PT-0001,M,,54,2026-10-20,eGFR,<60,mL/min/1.73m2")

    result = db.scalar(select(TestResult).join(LabReport).where(LabReport.upload_id == stored.id))
    assert (str(result.range_status), result.range_status_certain) == ("critical_low", False)
    assert db.scalar(select(Insight).join(LabReport).where(LabReport.upload_id == stored.id)) is None
