"""Saving one uploaded file: the file checks, parsing, and storing everything it produced
(FR-ING-1 to FR-ING-8). The caller owns the transaction, so either all of it is stored or none.

On top of the checks within one file (D-025, D-037), this adds the checks only the database can
make, across uploads (D-040): a patient already stored must agree with the new file, and a result
already stored is not stored twice. Results failing either go to review with the reason; a new test
for a report already stored joins that report.
"""

import hashlib
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session

from app.analysis.review_check import possible_critical
from app.config import Settings, get_settings
from app.ingestion.normalise import (
    ADULT_AGE_YEARS,
    MAX_AGE_YEARS,
    PatientFields,
    parse_collected_at,
    parse_patient_fields,
    shift_problem,
)
from app.ingestion.parsers import LayoutError
from app.ingestion.pipeline import (
    birth_window,
    hidden_as_child,
    ingest_csv,
    ingest_pdf_report,
    ingest_text_slip,
)
from app.ingestion.records import AcceptedResult, IngestionResult, SetAsideKind, SetAsideRecord
from app.ingestion.reference_data import ReferenceData, normalise_name, normalise_unit
from app.models import (
    Biomarker,
    Comparator,
    FileFormat,
    LabReport,
    Patient,
    QuarantinedRecord,
    QuarantineStatus,
    Sex,
    TestResult,
    UnitConversion,
    Upload,
    UploadStatus,
    User,
)
from app.services import audit
from app.services.analysis import add_insights, analyse_series
from app.services.flagging import active_ranges, classify_and_flag
from app.services.reference import load_reference_data_from_db


class UploadRejected(ValueError):
    """The file is refused before anything is stored: wrong type, too big, empty, or uploaded before."""


class DuplicateUpload(UploadRejected):
    """This exact file was uploaded before (FR-ING-4)."""


# The file types accepted and the layouts they hold (FR-ING-5, D-070).
FORMATS = {".csv": FileFormat.CSV, ".pdf": FileFormat.PDF, ".txt": FileFormat.TXT}

# Any fixed number: the key of the PostgreSQL lock that lets one upload run at a time (D-055).
UPLOAD_LOCK_KEY = 6_204_715


def _age_on(dob: date, day: date) -> int:
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def check_file(session: Session, filename: str, content: bytes, settings: Settings) -> str:
    """The file's SHA-256 if it may be stored, or UploadRejected with the reason (FR-ING-1, 2, 4)."""
    if not content:
        raise UploadRejected("The file is empty.")
    if len(content) > settings.max_upload_bytes:
        raise UploadRejected(f"The file is larger than {settings.max_upload_bytes // 1024} KB.")
    if "\x00" in filename:
        raise UploadRejected("The file name contains a NUL character.")
    suffix = Path(filename).suffix.lower()
    if suffix not in FORMATS:
        raise UploadRejected("Only CSV (layouts L1 and L2), PDF (L3) and plain text (L4) files can be uploaded.")
    if suffix == ".pdf" and not content.startswith(b"%PDF-"):
        raise UploadRejected("The file is named .pdf but is not a PDF.")
    if suffix != ".pdf" and content.startswith(b"%PDF"):
        raise UploadRejected(f"The file is named {suffix} but is a PDF.")
    sha256 = hashlib.sha256(content).hexdigest()
    earlier = session.scalar(select(Upload).where(Upload.sha256 == sha256))
    if earlier is not None:
        raise DuplicateUpload(f"This exact file was already uploaded as {earlier.filename!r} (upload {earlier.id}).")
    return sha256


def save_upload(session: Session, filename: str, content: bytes, user: User, today: date | None = None,
                settings: Settings | None = None) -> Upload:
    settings = settings or get_settings()
    # The checks across uploads read what is stored, then write. Two uploads at once could both
    # pass them (the same file, or the same patient's report, twice), so uploads take turns; the
    # lock ends with the transaction (D-055).
    session.execute(sql("SELECT pg_advisory_xact_lock(:key)"), {"key": UPLOAD_LOCK_KEY})
    sha256 = check_file(session, filename, content, settings)
    suffix = Path(filename).suffix.lower()
    upload = Upload(filename=Path(filename).name, format=FORMATS[suffix], sha256=sha256,
                    storage_path=f"{sha256}{suffix}", uploaded_by=user.id, status=UploadStatus.PARSED,
                    accepted_count=0, quarantined_count=0, out_of_scope_count=0, duplicate_count=0)
    session.add(upload)

    today = today or lab_today(settings)
    analysis: dict[str, int] = {}
    ref = load_reference_data_from_db(session)
    try:
        result = _ingest(suffix, content, ref, today)
    except LayoutError as error:  # the whole file matches no layout, or can't be read (FR-ING-5)
        _fail(upload, str(error))
    else:
        session.flush()
        analysis = _store(session, upload, result, ref, today, settings)

    session.flush()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    stored_file = settings.upload_dir / upload.storage_path
    if not stored_file.exists():  # named by its hash, so an existing file has the same bytes
        stored_file.write_bytes(content)
    audit.record(session, user, "upload", "uploads", upload.id,
                 {"filename": upload.filename, "status": str(upload.status), "accepted": upload.accepted_count,
                  "quarantined": upload.quarantined_count} | analysis)
    session.flush()
    return upload


def _ingest(suffix: str, content: bytes, ref: ReferenceData, today: date) -> IngestionResult:
    if suffix == ".pdf":
        return ingest_pdf_report(content, ref, today)
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    # A NUL byte is valid UTF-8, but PostgreSQL text can't hold it, and Excel's "Unicode text"
    # files are full of them (Gemini review 11, R11-05).
    if text is None or "\x00" in text:
        raise LayoutError("The file is not plain UTF-8 text." + (
            ' In Excel, save it as "CSV UTF-8".' if suffix == ".csv" else ""))
    return ingest_csv(text, ref, today) if suffix == ".csv" else ingest_text_slip(text, ref, today)


def lab_today(settings: Settings, now: datetime | None = None) -> date:
    """Today's date where the lab is, not where the server is: just after midnight in Lagos, a
    server on UTC is still on yesterday, and a report from today would look like a future date
    (Gemini review 11, R11-06)."""
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(settings.lab_timezone)).date()


def _fail(upload: Upload, error: str) -> None:
    upload.status, upload.error = UploadStatus.FAILED, error


def _store(session: Session, upload: Upload, result: IngestionResult, ref: ReferenceData, today: date,
           settings: Settings) -> dict[str, int]:
    lab_tz = ZoneInfo(settings.lab_timezone)
    upload.layout = result.layout

    # Every readable row's patient details, set aside or not, as in the check within a file (D-025):
    # a row set aside as a child's still says how old the patient is (Gemini review 11, R11-01).
    file_rows: dict[str, list[PatientFields]] = defaultdict(list)
    for raw in [r.raw for r in result.accepted] + [r.raw for r in result.set_aside]:
        patient = None if shift_problem(raw, ref) else parse_patient_fields(raw, today)
        if isinstance(patient, PatientFields):
            file_rows[patient.patient_ref].append(patient)
    stored_patients = {p.anon_ref: p for p in session.scalars(select(Patient).where(Patient.anon_ref.in_(file_rows)))}
    stored_reports: dict[int, list[LabReport]] = defaultdict(list)
    for report in session.scalars(select(LabReport).where(
            LabReport.patient_id.in_([p.id for p in stored_patients.values()])).order_by(LabReport.collected_at)):
        stored_reports[report.patient_id].append(report)

    patient_problem: dict[str, str] = {}
    age_conflict: set[str] = set()  # patients whose ages can't all be right, so a child's row may be an adult's
    for patient_ref, rows in file_rows.items():
        stored = stored_patients.get(patient_ref)
        if stored is None:
            continue
        problems, ages_conflict = _disagreements(stored, stored_reports[stored.id], rows, lab_tz)
        if problems:
            patient_problem[patient_ref] = f"Patient {patient_ref} {'; '.join(problems)}."
        if ages_conflict:
            age_conflict.add(patient_ref)

    # A report already stored from an earlier upload takes the tests it doesn't hold yet, so a row
    # corrected after review joins its report. A test it already holds is not stored twice: the same
    # result is closed as already stored, a different one goes to review (review 71, C-01).
    biomarker_ids = dict(session.execute(select(Biomarker.code, Biomarker.id)).all())
    held: dict[tuple[int, int], TestResult] = {
        (r.report_id, r.biomarker_id): r for r in session.scalars(select(TestResult).where(
            TestResult.report_id.in_([r.id for reports in stored_reports.values() for r in reports])))}
    report_problem: dict[tuple[str, datetime, str], str] = {}
    already_stored: dict[tuple[str, datetime, str], str] = {}
    existing_reports: dict[tuple[str, datetime], LabReport] = {}
    for accepted in result.accepted:
        stored = stored_patients.get(accepted.patient_ref)
        when = accepted.collected_at.replace(tzinfo=lab_tz)
        earlier = stored and next((r for r in stored_reports[stored.id] if r.collected_at == when), None)
        if not earlier:
            continue
        key = (accepted.patient_ref, accepted.collected_at, accepted.biomarker_code)
        same_test = held.get((earlier.id, biomarker_ids[accepted.biomarker_code]))
        where = f"the report collected at {accepted.collected_at} (upload {earlier.upload_id})"
        if same_test is None:
            existing_reports[(accepted.patient_ref, accepted.collected_at)] = earlier
        elif same_test.value == accepted.value and str(same_test.comparator) == accepted.comparator:
            already_stored[key] = f"Already stored in {where}."
        else:
            report_problem[key] = (f"Patient {accepted.patient_ref} already has a different "
                                   f"{accepted.raw.test_name.strip()} result in {where}.")

    def problem(patient_ref: str, collected_at: datetime | str, code: str | None) -> str | None:
        return patient_problem.get(patient_ref) or report_problem.get((patient_ref, collected_at, code))

    codes = dict(session.execute(select(Biomarker.id, Biomarker.code)).all())
    ranges = {codes[biomarker_id]: rows for biomarker_id, rows in active_ranges(session).items()}
    kept, set_aside = [], []
    for accepted in result.accepted:
        key = (accepted.patient_ref, accepted.collected_at, accepted.biomarker_code)
        reason = problem(*key)
        if reason:
            set_aside.append(SetAsideRecord(accepted.raw, SetAsideKind.NEEDS_REVIEW, reason))
        elif key in already_stored:
            set_aside.append(SetAsideRecord(accepted.raw, SetAsideKind.DUPLICATE, already_stored[key]))
        else:
            kept.append(accepted)
    for record in result.set_aside:
        patient_ref = record.raw.patient_ref.strip()
        reason = None
        if record.kind is SetAsideKind.DUPLICATE:
            # Its kept copy goes to review, so it can't stay closed as "kept once" (R11-02).
            alias = ref.aliases.get(normalise_name(record.raw.test_name))
            reason = problem(patient_ref, parse_collected_at(record.raw.collected_at, today),
                             alias.biomarker_code if alias else None)
        elif hidden_as_child(record, ref) and patient_ref in age_conflict:
            # Only when the ages conflict can a child's row be an adult's; a sex conflict alone
            # leaves a genuine childhood visit out of scope, as within one file (Gemini review 12, R12-01).
            reason = patient_problem[patient_ref]
        elif hidden_as_child(record, ref) and possible_critical(record.raw, ref, ranges):
            # An age mistyped as a child's (7 for 70) must not hide a critical result (review 71, C-02).
            reason = f"{record.reason} Read with adult limits it could be critical, so check the age."
        set_aside.append(record if reason is None else SetAsideRecord(record.raw, SetAsideKind.NEEDS_REVIEW, reason))
    set_aside.sort(key=lambda r: r.raw.source_row)

    # A date of birth may sit only on a row set aside, e.g. an out-of-scope test (Gemini review 13, R13-05).
    file_dobs = {ref_: dob for ref_, rows in file_rows.items()
                 if (dob := next((r.date_of_birth for r in rows if r.date_of_birth), None))}
    analysis = _store_results(session, upload, kept, stored_patients, stored_reports, existing_reports, file_dobs, lab_tz)
    # A record sent to review is still checked for a critical value, every way it could be read (D-078).
    for record in set_aside:
        closed = record.kind is not SetAsideKind.NEEDS_REVIEW
        session.add(QuarantinedRecord(
            upload_id=upload.id, kind=record.kind, raw_record=asdict(record.raw), reason=record.reason,
            status=QuarantineStatus.CLOSED if closed else QuarantineStatus.PENDING,
            critical_reason=None if closed else possible_critical(record.raw, ref, ranges)))
    counts = {kind: sum(r.kind is kind for r in set_aside) for kind in SetAsideKind}
    upload.accepted_count = len(kept)
    upload.quarantined_count = counts[SetAsideKind.NEEDS_REVIEW]
    upload.out_of_scope_count = counts[SetAsideKind.OUT_OF_SCOPE]
    upload.duplicate_count = counts[SetAsideKind.DUPLICATE]
    # Out-of-scope and duplicate records alone don't make an upload partial (FR-ING-6).
    upload.status = UploadStatus.PARTIAL if upload.quarantined_count else UploadStatus.PARSED
    return analysis


def _disagreements(stored: Patient, reports: list[LabReport], rows: list[PatientFields],
                   lab_tz: ZoneInfo) -> tuple[list[str], bool]:
    """How this file's details of a patient disagree with what is stored, if they do (D-040, D-042).
    Like the check within one file (D-025), every stored fact and every row gives the birth dates it
    allows; if no birth date fits them all, they can't all be the same person. Returns the problems,
    and whether the ages or dates of birth are among them."""
    problems = []
    file_sexes = {r.sex for r in rows} - {stored.sex}
    if file_sexes:
        problems.append(f"is stored as sex {stored.sex} from earlier uploads, but this file says {', '.join(sorted(file_sexes))}")

    file_dob = next((r.date_of_birth for r in rows if r.date_of_birth), None)
    if stored.date_of_birth and file_dob and stored.date_of_birth != file_dob:
        problems.append(f"is stored with date of birth {stored.date_of_birth}, but this file says {file_dob}")
        return problems, True

    stored_facts, windows = [], [birth_window(r) for r in rows]
    if stored.date_of_birth:
        stored_facts.append(f"born {stored.date_of_birth}")
        windows.append((stored.date_of_birth, stored.date_of_birth))
    for report in reports:
        day = report.collected_at.astimezone(lab_tz).date()  # the database returns UTC (D-040)
        age = report.age_at_collection_years
        ages = (age, age) if age is not None else (ADULT_AGE_YEARS, MAX_AGE_YEARS)
        stored_facts.append(f"{'age ' + str(age) if age is not None else 'an adult'} on {day}")
        windows.append(birth_window(PatientFields(stored.anon_ref, stored.sex, None, *ages,
                                                  datetime.combine(day, time()))))
    if max(low for low, _ in windows) > min(high for _, high in windows):
        problems.append(f"has ages or a date of birth in this file that don't fit those stored from earlier uploads "
                        f"({'; '.join(stored_facts[:4])})")
        return problems, True
    return problems, False


def _store_results(session: Session, upload: Upload, kept: list[AcceptedResult], stored_patients: dict[str, Patient],
                   stored_reports: dict[int, list[LabReport]], existing_reports: dict[tuple[str, datetime], LabReport],
                   file_dobs: dict[str, date], lab_tz: ZoneInfo) -> dict[str, int]:
    biomarker_ids = {code: biomarker_id for code, biomarker_id in session.execute(select(Biomarker.code, Biomarker.id))}
    conversion_ids = {
        (code, measured_as, normalise_unit(from_unit)): conversion_id
        for code, measured_as, from_unit, conversion_id in session.execute(
            select(Biomarker.code, UnitConversion.measured_as, UnitConversion.from_unit, UnitConversion.id)
            .join(Biomarker, UnitConversion.biomarker_id == Biomarker.id))
    }

    patients = dict(stored_patients)
    # A stored report that gains a test is analysed again with the new reports (review 71, C-01).
    reports: dict[tuple[str, datetime], LabReport] = {
        key: report for key, report in existing_reports.items() if any(
            (a.patient_ref, a.collected_at) == key for a in kept)}
    for accepted in kept:
        patient = patients.get(accepted.patient_ref)
        if patient is None:
            patient = Patient(anon_ref=accepted.patient_ref, sex=Sex(accepted.sex), date_of_birth=None)
            session.add(patient)
            patients[accepted.patient_ref] = patient
        file_dob = accepted.date_of_birth or file_dobs.get(accepted.patient_ref)
        if file_dob and patient.date_of_birth is None:
            patient.date_of_birth = file_dob  # it fits, or _disagreements would have said
            # Earlier "Adult" reports get their age now, as within one file (R5-05; Gemini review 12, R12-02).
            for report in stored_reports.get(patient.id, []):
                if report.age_at_collection_years is None:
                    report.age_at_collection_years = _age_on(
                        patient.date_of_birth, report.collected_at.astimezone(lab_tz).date())
    session.flush()

    for accepted in kept:
        key = (accepted.patient_ref, accepted.collected_at)
        report = reports.get(key)
        if report is None:
            patient = patients[accepted.patient_ref]
            age = next((r.age_at_collection_years for r in kept
                        if (r.patient_ref, r.collected_at) == key and r.age_at_collection_years is not None), None)
            if age is None and patient.date_of_birth:
                # "Adult" on the report, but the date of birth is known (Gemini review 5, R5-05).
                age = _age_on(patient.date_of_birth, accepted.collected_at.date())
            report = LabReport(patient_id=patient.id, upload_id=upload.id,
                               collected_at=accepted.collected_at.replace(tzinfo=lab_tz), age_at_collection_years=age)
            session.add(report)
            reports[key] = report
    session.flush()

    ranges = active_ranges(session)  # read before any result is pending, so no flush writes one early
    stored = []
    for accepted in kept:
        c = accepted.conversion
        report = reports[(accepted.patient_ref, accepted.collected_at)]
        result = TestResult(
            report_id=report.id,
            biomarker_id=biomarker_ids[accepted.biomarker_code],
            value=accepted.value,
            comparator=Comparator(accepted.comparator),
            raw_name=accepted.raw.test_name,
            raw_value=accepted.raw.value,
            raw_unit=accepted.raw.unit,
            conversion_id=conversion_ids[(c.biomarker_code, c.measured_as, normalise_unit(c.from_unit))],
            printed_range_text=accepted.raw.printed_range.strip() or None,
        )
        session.add(result)
        stored.append((result, str(patients[accepted.patient_ref].sex), report.age_at_collection_years))
    # Every stored result is classified at once, against the ranges active now (D-043).
    classify_and_flag(session, stored, ranges)

    # Delta and trend along each series from its earliest new result, so a late, older report also
    # re-checks the results after it (FR-DLT-4); then the comments on each new report (D-052).
    touched: dict[tuple[int, int], datetime] = {}
    by_id = {report.id: report for report in reports.values()}
    for result, _, _ in stored:
        report = by_id[result.report_id]
        key = (report.patient_id, result.biomarker_id)
        touched[key] = min(touched.get(key, report.collected_at), report.collected_at)
    return {"earlier_results_reanalysed": analyse_series(session, touched, lab_tz, upload.id),
            "insights": add_insights(session, list(reports.values()))}
