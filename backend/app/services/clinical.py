"""Reading patients, reports, results, flags and comments for the screens (FR-DSH-1 to FR-DSH-5),
and acknowledging flags and comments (FR-DSH-8). Each read is a few batched queries, never one
query per row, so a patient with 50 reports stays fast (NFR-5)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Select, case, func, select, true
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.analysis.ranges import CRITICAL, FLAGGED, Status, compared_as_printed
from app.models import (
    AnalysisThreshold,
    Biomarker,
    CodedAnswer,
    Comparator,
    Flag,
    FlagStatus,
    FlagType,
    Insight,
    InsightRule,
    InsightStatus,
    LabReport,
    Panel,
    Patient,
    ReferenceRange,
    Severity,
    TestResult,
    UnitConversion,
    Upload,
    User,
)
from app.schemas.clinical import (
    BiomarkerOut,
    ConversionOut,
    FlagOut,
    InsightOut,
    LimitsOut,
    PatientOut,
    RangeOut,
    ReportListItem,
    ResultOut,
)
from app.services.flagging import printed_unit, range_of


class AlreadyReviewed(ValueError):
    """The flag or comment was acknowledged before, by someone else or in another tab."""


SEVERITY_ORDER = case({Severity.CRITICAL: 0, Severity.ABNORMAL: 1, Severity.INFO: 2}, value=Flag.severity)


def biomarker_out(b: Biomarker) -> BiomarkerOut:
    return BiomarkerOut(id=b.id, code=b.code, name=b.name, panel=b.panel, canonical_unit=b.canonical_unit,
                        display_order=b.display_order)


def _range_out(r: ReferenceRange | None, conversion: UnitConversion) -> RangeOut | None:
    """The range a result was compared with, and its limits in the printed unit if the result was
    compared as printed (D-075)."""
    if r is None:
        return None
    used = range_of(r)
    as_printed = None
    if compared_as_printed(used, printed_unit(conversion)):
        as_printed = LimitsOut(unit=r.conventional_unit, low=r.conventional_low, high=r.conventional_high,
                               critical_low=r.conventional_critical_low, critical_high=r.conventional_critical_high)
    return RangeOut(id=r.id, band=used.describe_band(), low=r.low, high=r.high, high_is_cutoff=r.high_is_cutoff,
                    critical_low=r.critical_low, critical_high=r.critical_high, source=r.source, as_printed=as_printed)


# --- patients -------------------------------------------------------------------------------------

_last_report = (select(LabReport.collected_at, LabReport.age_at_collection_years)
                .where(LabReport.patient_id == Patient.id).correlate(Patient)
                .order_by(LabReport.collected_at.desc()).limit(1).lateral("last_report"))


def _patient_query() -> Select:
    """Each patient with their latest report's date and age, and their counts of reports and
    open flags."""
    reports = (select(func.count(LabReport.id)).where(LabReport.patient_id == Patient.id)
               .correlate(Patient).scalar_subquery())
    open_flags = (select(func.count(Flag.id)).select_from(Flag).join(TestResult).join(LabReport)
                  .where(LabReport.patient_id == Patient.id, Flag.status == FlagStatus.OPEN)
                  .correlate(Patient).scalar_subquery())
    return (select(Patient, _last_report.c.collected_at, _last_report.c.age_at_collection_years,
                   reports, open_flags)
            .outerjoin(_last_report, true()))


def _patient_out(row) -> PatientOut:
    patient, last_collected_at, age, report_count, open_flag_count = row
    return PatientOut(id=patient.id, anon_ref=patient.anon_ref, sex=patient.sex, date_of_birth=patient.date_of_birth,
                      age_at_last_report=age, last_collected_at=last_collected_at, report_count=report_count,
                      open_flag_count=open_flag_count)


def search_patients(session: Session, q: str, limit: int, offset: int) -> tuple[list[PatientOut], int]:
    """Patients whose anonymised reference contains q, ignoring case (FR-DSH-2), most recently
    seen first. q is matched as plain text: "%" and "_" are not wildcards."""
    conditions = []
    if q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(Patient.anon_ref.ilike(f"%{escaped}%", escape="\\"))
    total = session.scalar(select(func.count(Patient.id)).where(*conditions))
    rows = session.execute(_patient_query().where(*conditions)
                           .order_by(_last_report.c.collected_at.desc().nulls_last(), Patient.anon_ref)
                           .limit(limit).offset(offset)).all()
    return [_patient_out(r) for r in rows], total


def get_patient(session: Session, patient_id: int) -> PatientOut | None:
    row = session.execute(_patient_query().where(Patient.id == patient_id)).one_or_none()
    return None if row is None else _patient_out(row)


def patient_reports(session: Session, patient_id: int) -> list[ReportListItem]:
    """Every report of one patient, newest first (FR-DSH-5)."""
    def per_report(query: Select):
        return query.where(TestResult.report_id == LabReport.id).correlate(LabReport).scalar_subquery()
    result_count = per_report(select(func.count(TestResult.id)))
    flag_count = per_report(select(func.count(Flag.id)).select_from(Flag).join(TestResult))
    open_count = per_report(select(func.count(Flag.id)).select_from(Flag).join(TestResult)
                            .where(Flag.status == FlagStatus.OPEN))
    rows = session.execute(
        select(LabReport, Upload.filename, Upload.layout, result_count, flag_count, open_count)
        .join(Upload, LabReport.upload_id == Upload.id)
        .where(LabReport.patient_id == patient_id).order_by(LabReport.collected_at.desc())).all()
    return [ReportListItem(id=r.id, collected_at=r.collected_at, age_at_collection_years=r.age_at_collection_years,
                           source_report_ref=r.source_report_ref, upload_id=r.upload_id, filename=filename,
                           layout=layout, result_count=n_results, flag_count=n_flags, open_flag_count=n_open)
            for r, filename, layout, n_results, n_flags, n_open in rows]


# --- results --------------------------------------------------------------------------------------

def results(session: Session, *conditions) -> list[ResultOut]:
    """Results matching the conditions, with their test, conversion and the range used, in
    collection order and then the usual order of the tests."""
    rows = session.execute(
        select(TestResult, LabReport.collected_at, Biomarker, UnitConversion, ReferenceRange, CodedAnswer.label)
        .join(LabReport, TestResult.report_id == LabReport.id)
        .join(Biomarker, TestResult.biomarker_id == Biomarker.id)
        .join(UnitConversion, TestResult.conversion_id == UnitConversion.id)
        .outerjoin(ReferenceRange, TestResult.reference_range_id == ReferenceRange.id)
        .outerjoin(CodedAnswer, _answer_of_result())
        .where(*conditions).order_by(LabReport.collected_at, Biomarker.display_order)).all()
    return [ResultOut(
        id=t.id, report_id=t.report_id, collected_at=collected_at, biomarker=biomarker_out(b), value=t.value,
        comparator=t.comparator, unit=b.canonical_unit, raw_name=t.raw_name, raw_value=t.raw_value,
        raw_unit=t.raw_unit, printed_range_text=t.printed_range_text, range_status=t.range_status,
        range_status_certain=t.range_status_certain, range_used=_range_out(r, c), answer=answer,
        conversion=ConversionOut(from_unit=c.from_unit, measured_as=c.measured_as, multiplier=c.multiplier,
                                 offset=c.offset, source=c.source),
    ) for t, collected_at, b, c, r, answer in rows]


def latest_results(session: Session, patient_id: int) -> list[ResultOut]:
    """The newest result of each test for this patient (FR-DSH-3)."""
    latest = (select(TestResult.id).join(LabReport).where(LabReport.patient_id == patient_id)
              .ext(distinct_on(TestResult.biomarker_id))
              .order_by(TestResult.biomarker_id, LabReport.collected_at.desc()))
    return sorted(results(session, TestResult.id.in_(latest)), key=lambda r: r.biomarker.display_order)


def most_serious_test(session: Session, patient_id: int) -> str | None:
    """The test the chart opens on: that of the patient's most serious latest numeric result (critical,
    then high or low, then normal, then no range), the first in panel and display order on a tie;
    with no numeric result, that of the most serious coded one. None only for no results at all. The
    server chooses it so the page can ask for the chart with the summary, not after it (D-088)."""
    def seriousness(r: ResultOut) -> int:
        return 3 if r.range_status in CRITICAL else 2 if r.range_status in FLAGGED else int(r.range_status == Status.NORMAL)

    # A coded result (D-145) is a finding, not a point on a line, so the chart opens on a number when
    # the patient has one; a patient with only coded results opens on the most serious finding, which
    # the page lists rather than draws (D-155).
    latest = latest_results(session, patient_id)
    panels = list(Panel)
    first = min(latest, default=None,
                key=lambda r: (r.answer is not None, -seriousness(r), panels.index(r.biomarker.panel),
                               r.biomarker.display_order))
    return first.biomarker.code if first else None


# --- flags and comments ---------------------------------------------------------------------------

def _answer_of_result():
    """A coded result's answer: the one whose rank its value is (D-145). None for a number."""
    return (CodedAnswer.biomarker_id == TestResult.biomarker_id) & (CodedAnswer.rank == TestResult.value)


def flag_query() -> Select:
    """Flags with what the screens show beside them: the patient, the test, the value, the
    source of the range or threshold the flag was raised against, and the name of whoever
    acknowledged it (D-114)."""
    source = func.coalesce(ReferenceRange.source,
                           case((Flag.flag_type == FlagType.DELTA, AnalysisThreshold.delta_source),
                                else_=AnalysisThreshold.trend_source))
    return (select(Flag, TestResult, LabReport, Patient, Biomarker, source, User.full_name.label("reviewed_by_name"),
                   CodedAnswer.label)
            .join(TestResult, Flag.result_id == TestResult.id)
            .join(LabReport, TestResult.report_id == LabReport.id)
            .join(Patient, LabReport.patient_id == Patient.id)
            .join(Biomarker, TestResult.biomarker_id == Biomarker.id)
            .outerjoin(ReferenceRange, Flag.reference_range_id == ReferenceRange.id)
            .outerjoin(AnalysisThreshold, Flag.threshold_id == AnalysisThreshold.id)
            .outerjoin(User, Flag.reviewed_by == User.id)
            .outerjoin(CodedAnswer, _answer_of_result()))


def queue_order(query: Select) -> Select:
    """Critical first, then abnormal, then information; newest collection first (FR-DSH-1)."""
    return query.order_by(SEVERITY_ORDER, LabReport.collected_at.desc(), Flag.id)


def _as_compared(f: Flag, t: TestResult, b: Biomarker) -> tuple[Decimal, Comparator, str]:
    """The value, comparator and unit the flag's limits are in. A range flag on a result compared as
    printed (a lipid in mg/dL) has its evidence in that unit, so the flag shows its value in that
    unit too, beside the strip and the reason (D-075; Gemini review 31)."""
    if f.flag_type is FlagType.RANGE and f.evidence.get("unit", b.canonical_unit) != b.canonical_unit:
        return Decimal(f.evidence["value"]), Comparator(f.evidence["comparator"]), f.evidence["unit"]
    return t.value, t.comparator, b.canonical_unit


def flags(session: Session, query: Select) -> list[FlagOut]:
    out = []
    for f, t, report, patient, b, source, reviewer, answer in session.execute(query):
        value, comparator, unit = _as_compared(f, t, b)
        out.append(FlagOut(
            id=f.id, flag_type=f.flag_type, category=f.category, severity=f.severity, reason=f.reason,
            evidence=f.evidence, source=source, status=f.status, reviewed_by=f.reviewed_by, reviewed_by_name=reviewer,
            reviewed_at=f.reviewed_at, review_note=f.review_note, created_at=f.created_at, result_id=t.id, report_id=report.id,
            patient_id=patient.id, patient_ref=patient.anon_ref, biomarker_code=b.code, biomarker_name=b.name,
            value=value, comparator=comparator, unit=unit, answer=answer, collected_at=report.collected_at,
        ))
    return out


def insights(session: Session, *conditions) -> list[InsightOut]:
    rows = session.execute(
        select(Insight, InsightRule, LabReport, Patient, User.full_name)
        .join(InsightRule, Insight.rule_id == InsightRule.id)
        .join(LabReport, Insight.report_id == LabReport.id)
        .join(Patient, LabReport.patient_id == Patient.id)
        .outerjoin(User, Insight.reviewed_by == User.id)
        .where(*conditions).order_by(LabReport.collected_at.desc(), Insight.id))
    # The source stored with the comment is the one its rule had then; the rule may change later.
    return [InsightOut(
        id=i.id, rule_code=rule.code, rule_name=rule.name, message=i.message, evidence=i.evidence,
        source=i.evidence.get("source", rule.source_reference), review_basis=rule.review_basis, status=i.status, reviewed_by=i.reviewed_by,
        reviewed_by_name=reviewer, reviewed_at=i.reviewed_at, review_note=i.review_note, created_at=i.created_at, report_id=report.id,
        patient_id=patient.id, patient_ref=patient.anon_ref, collected_at=report.collected_at,
    ) for i, rule, report, patient, reviewer in rows]


def day_window(column, start: date | None, end: date | None, lab_timezone: str) -> list:
    """Conditions for a time column between two dates in the lab's time zone, both days included."""
    tz = ZoneInfo(lab_timezone)
    conditions = []
    if start is not None:
        conditions.append(column >= datetime.combine(start, time(), tz))
    if end is not None and end < date.max:  # the day after 9999-12-31 can't be written (R18-02)
        conditions.append(column < datetime.combine(end + timedelta(days=1), time(), tz))
    return conditions


def _note(note: str | None) -> str | None:
    return (note or "").strip() or None


def acknowledge_flag(session: Session, flag_id: int, user: User, note: str | None) -> Flag | None:
    """Mark a flag reviewed by this user (FR-DSH-8). None if there is no such flag. The row is
    locked, so two people acknowledging at once can't both succeed."""
    flag = session.scalar(select(Flag).where(Flag.id == flag_id).with_for_update())
    if flag is None:
        return None
    if flag.status is FlagStatus.ACKNOWLEDGED:
        raise AlreadyReviewed(f"Flag {flag_id} was already acknowledged.")
    flag.status, flag.reviewed_by, flag.reviewed_at, flag.review_note = (
        FlagStatus.ACKNOWLEDGED, user.id, func.now(), _note(note))
    return flag


def acknowledge_insight(session: Session, insight_id: int, user: User, note: str | None) -> Insight | None:
    insight = session.scalar(select(Insight).where(Insight.id == insight_id).with_for_update())
    if insight is None:
        return None
    if insight.status is InsightStatus.ACKNOWLEDGED:
        raise AlreadyReviewed(f"Comment {insight_id} was already acknowledged.")
    insight.status, insight.reviewed_by, insight.reviewed_at, insight.review_note = (
        InsightStatus.ACKNOWLEDGED, user.id, func.now(), _note(note))
    return insight
