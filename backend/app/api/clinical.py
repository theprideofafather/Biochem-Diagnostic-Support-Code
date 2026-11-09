"""Patients, reports, the flag queue and acknowledgements (FR-DSH-1 to FR-DSH-8). Lab scientists
and clinicians only: admins manage the system without seeing patient data (REQUIREMENTS §2).
Every read of patient data is written to the audit log (FR-SEC-4)."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import ClinicalUser, SessionDep, SettingsDep
from app.api.errors import ApiError
from app.api.pagination import PageDep, count
from app.models import Biomarker, Flag, FlagStatus, FlagType, Insight, InsightStatus, LabReport, Severity, TestResult, Upload
from app.schemas.clinical import (
    AcknowledgeRequest,
    FlagOut,
    InsightOut,
    PatientOut,
    PatientSummary,
    ReportDetail,
    ReportListItem,
    Series,
    SeriesPoint,
)
from app.schemas.common import Page, Text
from app.services import audit, clinical
from app.services.clinical import AlreadyReviewed

router = APIRouter(tags=["clinical"])


def _patient(session, patient_id: int) -> PatientOut:
    patient = clinical.get_patient(session, patient_id)
    if patient is None:
        raise ApiError(404, "not_found", f"There is no patient {patient_id}.")
    return patient


@router.get("/patients")
def search_patients(user: ClinicalUser, session: SessionDep, page: PageDep,
                    q: Annotated[Text, Query(max_length=100)] = "") -> Page[PatientOut]:
    items, total = clinical.search_patients(session, q, page.limit, page.offset)
    audit.record(session, user, "search_patients", "patients", None, {"q": q})
    session.commit()
    return Page(items=items, total=total, **page.model_dump())


@router.get("/patients/{patient_id}")
def get_patient(patient_id: int, user: ClinicalUser, session: SessionDep) -> PatientOut:
    patient = _patient(session, patient_id)
    audit.record(session, user, "view_patient", "patients", patient_id)
    session.commit()
    return patient


@router.get("/patients/{patient_id}/reports")
def patient_reports(patient_id: int, user: ClinicalUser, session: SessionDep) -> list[ReportListItem]:
    _patient(session, patient_id)
    reports = clinical.patient_reports(session, patient_id)
    audit.record(session, user, "view_patient_reports", "patients", patient_id)
    session.commit()
    return reports


# The overview shows the most serious open flags; the rest come from /patients/{id}/flags when
# asked for. A patient never acknowledged can have hundreds, and drawing them all made the page
# slow to load (D-084). The patient's open_flag_count is always the full number.
SUMMARY_FLAGS = 20


def _open_flags(patient_id: int):
    return clinical.queue_order(clinical.flag_query().where(LabReport.patient_id == patient_id,
                                                            Flag.status == FlagStatus.OPEN))


@router.get("/patients/{patient_id}/summary")
def patient_summary(patient_id: int, user: ClinicalUser, session: SessionDep) -> PatientSummary:
    patient = _patient(session, patient_id)
    of_patient = LabReport.patient_id == patient_id
    summary = PatientSummary(
        patient=patient,
        latest_results=clinical.latest_results(session, patient_id),
        open_flags=clinical.flags(session, _open_flags(patient_id).limit(SUMMARY_FLAGS)),
        open_insights=clinical.insights(session, of_patient, Insight.status == InsightStatus.OPEN),
    )
    audit.record(session, user, "view_patient_summary", "patients", patient_id)
    session.commit()
    return summary


@router.get("/patients/{patient_id}/flags")
def patient_open_flags(patient_id: int, user: ClinicalUser, session: SessionDep, page: PageDep) -> Page[FlagOut]:
    """Every open flag of one patient, in the order the summary starts (critical first, newest first)."""
    _patient(session, patient_id)
    query = _open_flags(patient_id)
    items = clinical.flags(session, query.limit(page.limit).offset(page.offset))
    audit.record(session, user, "view_patient_flags", "patients", patient_id, {"offset": page.offset})
    session.commit()
    return Page(items=items, total=count(session, query), **page.model_dump())


@router.get("/patients/{patient_id}/series")
def patient_series(patient_id: int, user: ClinicalUser, session: SessionDep, settings: SettingsDep,
                   biomarker: Annotated[Text | None, Query(max_length=20, description=(
                       "A biomarker code, e.g. K. Without one, the test of the patient's most serious "
                       "latest result, the one the chart opens on"))] = None,
                   start: Annotated[date | None, Query(alias="from")] = None,
                   end: Annotated[date | None, Query(alias="to")] = None) -> Series:
    """One test over time for the chart, each point with the range that applied to it and its
    flags (FR-DSH-4). from and to are dates in the lab's time zone, both included."""
    _patient(session, patient_id)
    if biomarker is None and (biomarker := clinical.most_serious_test(session, patient_id)) is None:
        raise ApiError(404, "not_found", "This patient has no results to chart.")
    found = session.scalar(select(Biomarker).where(Biomarker.code == biomarker))
    if found is None:
        raise ApiError(404, "not_found", f"There is no biomarker {biomarker!r}.")
    if start and end and start > end:
        raise ApiError(422, "invalid_request", "'from' is after 'to'.")
    points = clinical.results(session, LabReport.patient_id == patient_id, TestResult.biomarker_id == found.id,
                              *clinical.day_window(LabReport.collected_at, start, end, settings.lab_timezone))
    by_result: dict[int, list[FlagOut]] = {p.id: [] for p in points}
    for flag in clinical.flags(session, clinical.flag_query().where(Flag.result_id.in_(by_result))
                               .order_by(Flag.id)):
        by_result[flag.result_id].append(flag)
    audit.record(session, user, "view_patient_series", "patients", patient_id, {"biomarker": found.code})
    session.commit()
    return Series(patient_id=patient_id, biomarker=clinical.biomarker_out(found),
                  points=[SeriesPoint(result=p, flags=by_result[p.id]) for p in points])


@router.get("/reports/{report_id}")
def get_report(report_id: int, user: ClinicalUser, session: SessionDep) -> ReportDetail:
    """One report's results, flags and comments (FR-DSH-5)."""
    row = session.execute(select(LabReport, Upload).join(Upload, LabReport.upload_id == Upload.id)
                          .where(LabReport.id == report_id)).one_or_none()
    if row is None:
        raise ApiError(404, "not_found", f"There is no report {report_id}.")
    report, upload = row
    of_report = LabReport.id == report_id
    detail = ReportDetail(
        id=report.id, patient=_patient(session, report.patient_id), collected_at=report.collected_at,
        age_at_collection_years=report.age_at_collection_years, source_report_ref=report.source_report_ref,
        upload_id=upload.id, filename=upload.filename, layout=upload.layout,
        results=clinical.results(session, of_report),
        flags=clinical.flags(session, clinical.queue_order(clinical.flag_query().where(of_report))),
        insights=clinical.insights(session, Insight.report_id == report_id),
    )
    audit.record(session, user, "view_report", "lab_reports", report_id)
    session.commit()
    return detail


@router.get("/flags")
def flag_queue(user: ClinicalUser, session: SessionDep, page: PageDep,
               status: Literal["open", "acknowledged", "all"] = "open", severity: Severity | None = None,
               flag_type: Annotated[FlagType | None, Query(alias="type")] = None) -> Page[FlagOut]:
    """The flag queue (FR-DSH-1): open flags by default, critical first, newest first;
    ?status=all for every flag."""
    query = clinical.flag_query()
    if status != "all":
        query = query.where(Flag.status == FlagStatus(status))
    if severity is not None:
        query = query.where(Flag.severity == severity)
    if flag_type is not None:
        query = query.where(Flag.flag_type == flag_type)
    items = clinical.flags(session, clinical.queue_order(query).limit(page.limit).offset(page.offset))
    audit.record(session, user, "view_flag_queue", "flags", None,
                 {"status": status, "severity": severity and str(severity),
                  "type": flag_type and str(flag_type), "offset": page.offset})
    session.commit()
    return Page(items=items, total=count(session, query), **page.model_dump())


@router.post("/flags/{flag_id}/acknowledge")
def acknowledge_flag(flag_id: int, body: AcknowledgeRequest, user: ClinicalUser, session: SessionDep) -> FlagOut:
    try:
        flag = clinical.acknowledge_flag(session, flag_id, user, body.note)
    except AlreadyReviewed as error:
        raise ApiError(409, "already_acknowledged", str(error)) from None
    if flag is None:
        raise ApiError(404, "not_found", f"There is no flag {flag_id}.")
    audit.record(session, user, "acknowledge_flag", "flags", flag_id, {"note": flag.review_note is not None})
    session.commit()
    return clinical.flags(session, clinical.flag_query().where(Flag.id == flag_id))[0]


@router.post("/insights/{insight_id}/acknowledge")
def acknowledge_insight(insight_id: int, body: AcknowledgeRequest, user: ClinicalUser,
                        session: SessionDep) -> InsightOut:
    try:
        insight = clinical.acknowledge_insight(session, insight_id, user, body.note)
    except AlreadyReviewed as error:
        raise ApiError(409, "already_acknowledged", str(error)) from None
    if insight is None:
        raise ApiError(404, "not_found", f"There is no comment {insight_id}.")
    audit.record(session, user, "acknowledge_insight", "insights", insight_id,
                 {"note": insight.review_note is not None})
    session.commit()
    return clinical.insights(session, Insight.id == insight_id)[0]

