"""Saving an uploaded file (FR-ING-1 to FR-ING-8, D-040)."""

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.models import (
    AuditEntry,
    Biomarker,
    Insight,
    InsightRule,
    LabReport,
    Patient,
    QuarantinedRecord,
    QuarantineStatus,
    SetAsideKind,
    TestResult,
    Upload,
    UploadStatus,
)
from app.services.uploads import UploadRejected, save_upload
from tests.conftest import FIXTURES_DIR

TODAY = date(2026, 10, 28)
HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit\n"


@pytest.fixture
def settings(tmp_path):
    return Settings(upload_dir=tmp_path / "uploads")


@pytest.fixture
def upload(db, seed_user, settings):
    def upload(text: str, filename: str = "report.csv") -> Upload:
        return save_upload(db, filename, text.encode("utf-8"), seed_user, today=TODAY, settings=settings)
    return upload


def _results(db, upload_row):
    return db.execute(
        select(Biomarker.code, TestResult.value, TestResult.raw_value, TestResult.raw_unit)
        .join(Biomarker).join(LabReport).where(LabReport.upload_id == upload_row.id).order_by(TestResult.id)
    ).all()


def _set_aside(db, upload_row):
    return db.scalars(select(QuarantinedRecord).where(QuarantinedRecord.upload_id == upload_row.id)
                      .order_by(QuarantinedRecord.id)).all()


def test_a_mixed_file_is_stored_with_every_record_accounted_for(db, upload, settings):
    stored = upload((FIXTURES_DIR / "csv_long_mixed.csv").read_text(encoding="utf-8"))

    assert (stored.status, stored.layout) == (UploadStatus.PARTIAL, "L1")
    assert (stored.accepted_count, stored.quarantined_count, stored.out_of_scope_count) == (6, 2, 2)
    assert _results(db, stored) == [
        ("ALT", Decimal(88), "88", "U/L"), ("AST", Decimal(70), "70", "IU/L"),
        ("UREA", Decimal("10.7"), "30", "mg/dL"),  # BUN 30 mg/dL is urea 10.7 mmol/L (DESIGN §3)
        ("NA", Decimal(140), "140", "mmol/L"),
        ("GLU_R", Decimal("7.8"), "7.8", "mmol/L"), ("HBA1C", Decimal(48), "6.5", "%"),
    ]
    review = [(r.kind, r.status, r.raw_record["source_row"]) for r in _set_aside(db, stored)]
    assert review == [
        (SetAsideKind.OUT_OF_SCOPE, QuarantineStatus.CLOSED, 6), (SetAsideKind.NEEDS_REVIEW, QuarantineStatus.PENDING, 7),
        (SetAsideKind.NEEDS_REVIEW, QuarantineStatus.PENDING, 10), (SetAsideKind.OUT_OF_SCOPE, QuarantineStatus.CLOSED, 11),
    ]
    assert (settings.upload_dir / stored.storage_path).read_bytes().startswith(b"patient_ref")
    assert db.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.action == "upload")) == 1


def test_collection_times_are_stored_as_lagos_time_and_ages_from_the_date_of_birth(db, upload):
    stored = upload(HEADER + "PT-0001,F,1972-10-21,,2026-10-20 09:15,ALT,88,U/L\n"
                    + "PT-0001,F,,Adult,2026-09-01,ALT,40,U/L\n")

    reports = db.scalars(select(LabReport).where(LabReport.upload_id == stored.id).order_by(LabReport.collected_at)).all()
    # 09:15 in Lagos is 08:15 UTC: WAT is UTC+1 all year (D-040).
    assert reports[1].collected_at == datetime(2026, 10, 20, 8, 15, tzinfo=timezone.utc)
    # The "Adult" visit gets its age from the date of birth on the other row (R5-05).
    assert [r.age_at_collection_years for r in reports] == [53, 53]
    assert db.scalar(select(Patient.date_of_birth).where(Patient.anon_ref == "PT-0001")) == date(1972, 10, 21)


def test_a_wide_file_is_stored_and_keeps_each_records_column(db, upload):
    stored = upload("patient_ref,sex,dob,age,collected_at,HbA1c (NGSP) [%],HbA1c (IFCC) [mmol/mol],Calcium [mmol/L]\n"
                    "PT-0004,F,1985-11-04,,2026-10-22 11:10,6.5,48,2.38\n", filename="wide.csv")

    assert (stored.layout, stored.accepted_count, stored.duplicate_count, stored.out_of_scope_count) == ("L2", 1, 1, 1)
    assert stored.status is UploadStatus.PARSED  # duplicates and out-of-scope records alone aren't partial
    duplicate = next(r for r in _set_aside(db, stored) if r.kind is SetAsideKind.DUPLICATE)
    assert (duplicate.status, duplicate.raw_record["source_column"]) == (QuarantineStatus.CLOSED, "HbA1c (NGSP) [%]")


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("report.docx", b"PK...", "Only CSV"),
        ("report.pdf", b"Hospital No: H-1", "named .pdf but is not a PDF"),
        ("report.csv", b"%PDF-1.7 ...", "is a PDF"),
        ("printout.txt", b"%PDF-1.7 ...", "is a PDF"),
        ("report.csv", b"", "empty"),
        ("report.csv", b"x" * 200, "larger than"),
    ],
)
def test_files_refused_before_anything_is_stored(db, seed_user, tmp_path, filename, content, message):
    settings = Settings(upload_dir=tmp_path, max_upload_bytes=100)

    with pytest.raises(UploadRejected, match=message):
        save_upload(db, filename, content, seed_user, today=TODAY, settings=settings)
    assert db.scalar(select(func.count()).select_from(Upload)) == 0


def test_the_same_file_twice_is_refused(db, upload):
    text = HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\n"
    first = upload(text)

    with pytest.raises(UploadRejected, match=f"already uploaded as 'report.csv' \\(upload {first.id}\\)"):
        upload(text, filename="renamed.csv")


@pytest.mark.parametrize(
    ("content", "message"),
    [("Name,Hospital No,Result\nx,1,2\n".encode(), "matches no supported layout"),
     (HEADER.encode() + "PT-0001,F,,54,2026-10-20,TBIL,9,µmol/L\n".encode("cp1252"), "not plain UTF-8"),
     # PostgreSQL text can't hold a NUL byte (Gemini review 11, R11-05).
     (HEADER.encode() + b"PT-0001,F,,54,2026-10-20,ALT\x00,40,U/L\n", "not plain UTF-8")],
)
def test_a_file_that_cant_be_read_is_stored_as_failed_with_the_reason(db, seed_user, settings, content, message):
    stored = save_upload(db, "bad.csv", content, seed_user, today=TODAY, settings=settings)

    assert stored.status is UploadStatus.FAILED and message in stored.error
    assert stored.accepted_count == 0
    assert (settings.upload_dir / stored.storage_path).exists()  # kept, so the reviewer can see it


SLIP = """SAMPLE ID : 0042        PAT ID : LMU-004211
SEX       : M           AGE    : ADULT
DATE      : 24/10/2026  TIME   : 10:18:04
------------------------------------------
ITEM     RESULT     UNIT     FLAG  REF.R
------------------------------------------
ALT      38         U/L            0-41
K+       2.3        mmol/L   L*    3.5-5.1
FBS      126        mg/dL    H     70-110
==========================================
"""


def test_an_analyser_slip_is_stored_as_layout_l4(db, upload, settings):
    stored = upload(SLIP, filename="slip.txt")

    assert (stored.status, stored.layout, stored.format, stored.accepted_count) == (UploadStatus.PARSED, "L4", "txt", 3)
    assert stored.storage_path.endswith(".txt") and (settings.upload_dir / stored.storage_path).exists()
    assert _results(db, stored) == [("ALT", Decimal(38), "38", "U/L"), ("K", Decimal("2.3"), "2.3", "mmol/L"),
                                    ("GLU_F", Decimal("7.0"), "126", "mg/dL")]
    report = db.scalar(select(LabReport).where(LabReport.upload_id == stored.id))
    assert report.collected_at == datetime(2026, 10, 24, 10, 18, 4, tzinfo=ZoneInfo("Africa/Lagos"))  # lab time


def test_a_pdf_report_is_stored_as_layout_l3(db, seed_user, settings):
    from tests.unit.test_report_layouts import documents, template_4

    stored = save_upload(db, "apexcare.pdf", documents.render_pdf(template_4()), seed_user, today=TODAY,
                         settings=settings)

    assert (stored.status, stored.layout, stored.format) == (UploadStatus.PARSED, "L3", "pdf")
    assert (stored.accepted_count, stored.duplicate_count, stored.out_of_scope_count) == (4, 1, 1)
    assert stored.storage_path.endswith(".pdf")


def test_a_pdf_with_no_text_is_stored_as_failed(db, seed_user, settings):
    from tests.unit.test_report_layouts import _blank_pdf

    stored = save_upload(db, "scan.pdf", _blank_pdf(), seed_user, today=TODAY, settings=settings)

    assert stored.status is UploadStatus.FAILED and "may be a scan" in stored.error


def _reviewed(db, stored):
    return [(r.raw_record["source_row"], r.reason) for r in _set_aside(db, stored) if r.kind is SetAsideKind.NEEDS_REVIEW]


@pytest.mark.parametrize(
    ("first", "second", "reason"),
    [
        # Another sex than stored.
        ("PT-0001,F,,54,2026-09-01,ALT,40,U/L", "PT-0001,M,,54,2026-10-20,ALT,41,U/L",
         "is stored as sex F from earlier uploads, but this file says M"),
        # Another date of birth than stored.
        ("PT-0001,F,1972-10-21,,2026-09-01,ALT,40,U/L", "PT-0001,F,1973-10-21,,2026-10-20,ALT,41,U/L",
         "is stored with date of birth 1972-10-21, but this file says 1973-10-21"),
        # An age that doesn't fit the stored date of birth.
        ("PT-0001,F,1972-10-21,,2026-09-01,ALT,40,U/L", "PT-0001,F,,60,2026-10-20,ALT,41,U/L",
         "don't fit those stored from earlier uploads (born 1972-10-21; age 53 on 2026-09-01)"),
        # "Adult", but the stored date of birth makes the patient 16 then.
        ("PT-0001,F,2008-01-10,,2026-09-01,ALT,40,U/L", "PT-0001,F,,Adult,2024-06-01,ALT,41,U/L",
         "(born 2008-01-10; age 18 on 2026-09-01)"),
        # A first date of birth that doesn't fit an age already stored.
        ("PT-0001,F,,54,2026-09-01,ALT,40,U/L", "PT-0001,F,1960-01-01,,2026-10-20,ALT,41,U/L",
         "(age 54 on 2026-09-01)"),
        # Ages alone, with no date of birth on either side (Gemini review 11, R11-01).
        ("PT-0001,F,,25,2026-10-20,ALT,40,U/L", "PT-0001,F,,75,2026-10-21,AST,30,U/L", "(age 25 on 2026-10-20)"),
        # A date of birth that makes a stored "Adult" visit a child's (R11-01).
        ("PT-0001,F,,Adult,2024-01-10,ALT,40,U/L", "PT-0001,F,2008-06-01,18,2026-10-20,AST,30,U/L",
         "(an adult on 2024-01-10)"),
        # A known adult's age mistyped as 15: the critical potassium must not hide as a child's (R11-01).
        ("PT-0001,F,1972-10-21,54,2026-10-22,ALT,40,U/L", "PT-0001,F,,15,2026-10-21,K,7.1,mmol/L",
         "(born 1972-10-21; age 54 on 2026-10-22)"),
        # The same test of the same report again, in a different file, with another value (review 71, C-01).
        ("PT-0001,F,,54,2026-10-20,ALT,40,U/L", "PT-0001,F,,54,2026-10-20,ALT,41,U/L\nPT-0002,M,,40,2026-10-20,K,4,mmol/L",
         "already has a different ALT result in the report collected at 2026-10-20 00:00:00"),
    ],
)
def test_a_second_file_that_disagrees_with_what_is_stored_goes_to_review(db, upload, first, second, reason):
    # Only a person can tell which file is right (D-040).
    upload(HEADER + first + "\n", filename="first.csv")

    stored = upload(HEADER + second + "\n", filename="second.csv")

    (row, why), = _reviewed(db, stored)
    assert row == 2 and reason in why
    assert stored.accepted_count == second.count("\n")  # the other patient, if any, is stored


def test_a_second_file_that_agrees_adds_reports_and_fills_in_the_date_of_birth(db, upload):
    upload(HEADER + "PT-0001,F,,53,2026-09-01,ALT,40,U/L\n", filename="first.csv")

    stored = upload(HEADER + "PT-0001,F,1972-10-21,,2026-10-20,ALT,41,U/L\n", filename="second.csv")

    assert (stored.status, stored.accepted_count) == (UploadStatus.PARSED, 1)
    patient = db.scalar(select(Patient).where(Patient.anon_ref == "PT-0001"))
    assert patient.date_of_birth == date(1972, 10, 21)
    assert db.scalar(select(func.count()).select_from(LabReport).where(LabReport.patient_id == patient.id)) == 2


def _report_tests(db, patient_ref):
    return db.execute(select(LabReport.id, Biomarker.code).join(Patient).join(TestResult).join(Biomarker)
                      .where(Patient.anon_ref == patient_ref).order_by(Biomarker.code)).all()


def test_a_corrected_row_joins_its_report_already_stored(db, upload):
    # The AST row had no unit, so it went to review; the scientist uploads the corrected row (review 71, C-01).
    first = upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\nPT-0001,F,,54,2026-10-20,AST,30,\n", filename="first.csv")
    assert (first.accepted_count, first.quarantined_count) == (1, 1)

    second = upload(HEADER + "PT-0001,F,,54,2026-10-20,AST,30,U/L\n", filename="second.csv")

    assert (second.status, second.accepted_count, second.quarantined_count) == (UploadStatus.PARSED, 1, 0)
    (report_a, alt), (report_b, ast) = _report_tests(db, "PT-0001")
    assert (alt, ast) == ("ALT", "AST") and report_a == report_b  # one report, both results


def test_the_corrected_whole_file_stores_the_fixed_row_and_closes_the_rest_as_already_stored(db, upload):
    upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\nPT-0001,F,,54,2026-10-20,AST,30,\n", filename="first.csv")

    second = upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\nPT-0001,F,,54,2026-10-20,AST,30,U/L\n",
                    filename="corrected.csv")

    assert (second.status, second.accepted_count, second.duplicate_count, second.quarantined_count) == (
        UploadStatus.PARSED, 1, 1, 0)
    (closed,) = _set_aside(db, second)
    assert closed.status is QuarantineStatus.CLOSED
    assert closed.reason.startswith("Already stored in the report collected at")
    assert [code for _, code in _report_tests(db, "PT-0001")] == ["ALT", "AST"]


def test_a_report_that_gains_a_result_gains_only_the_new_comments(db, upload):
    upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,88,U/L\nPT-0001,F,,54,2026-10-20,EGFR,45,mL/min/1.73m2\n"
           "PT-0001,F,,54,2026-10-20,AST,70,\n", filename="first.csv")

    upload(HEADER + "PT-0001,F,,54,2026-10-20,AST,70,U/L\n", filename="second.csv")

    codes = db.scalars(select(InsightRule.code).join(Insight).join(LabReport).join(Patient)
                       .where(Patient.anon_ref == "PT-0001").order_by(InsightRule.code)).all()
    assert codes == ["D1_HEPATOCELLULAR", "D4_EGFR_BELOW_60"]  # D1 now that AST is in; D4 not raised twice


def test_two_wide_lines_for_one_patient_and_time_go_to_review(db, upload):
    stored = upload("patient_ref,sex,dob,age,collected_at,ALT [U/L],K [mmol/L]\n"
                    "PT-0001,F,,54,2026-10-20,40,\nPT-0001,F,,54,2026-10-20,,4.1\n", filename="wide.csv")

    assert stored.accepted_count == 0
    assert [row for row, _ in _reviewed(db, stored)] == [2, 3]


def test_a_wide_line_whose_value_is_unreadable_still_counts_as_a_second_report(db, upload):
    # Line 3's unreadable potassium may be the real one (Gemini review 11, R11-02).
    stored = upload("patient_ref,sex,dob,age,collected_at,K [mmol/L]\n"
                    "PT-0001,F,,54,2026-10-20,4.1\nPT-0001,F,,54,2026-10-20,7.1 (H)\n", filename="wide.csv")

    assert stored.accepted_count == 0
    assert [row for row, _ in _reviewed(db, stored)] == [2, 3]


def test_a_duplicate_does_not_stay_closed_when_its_kept_copy_goes_to_review(db, upload):
    upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,40,U/L\n", filename="first.csv")

    stored = upload("patient_ref,sex,dob,age,collected_at,HbA1c (NGSP) [%],HbA1c (IFCC) [mmol/mol]\n"
                    "PT-0001,M,,54,2026-10-21,6.5,48\n", filename="second.csv")

    assert (stored.accepted_count, stored.duplicate_count, stored.quarantined_count) == (0, 0, 2)


def test_a_sex_conflict_alone_leaves_a_childs_earlier_visit_out_of_scope(db, upload):
    # The ages agree (17 in 2024, 19 in 2026), so the 2024 row really is a child's; only the sex
    # disagrees. Same rule as within one file (Gemini review 12, R12-01).
    upload(HEADER + "PT-0001,M,,19,2026-10-20,AST,30,U/L\n", filename="first.csv")

    stored = upload(HEADER + "PT-0001,F,,17,2024-10-20,ALT,40,U/L\n", filename="second.csv")

    assert [(r.kind, r.raw_record["test_name"]) for r in _set_aside(db, stored)] == [(SetAsideKind.OUT_OF_SCOPE, "ALT")]


def test_a_date_of_birth_learned_later_fills_in_the_age_of_earlier_adult_reports(db, upload):
    # Gemini review 12, R12-02; the same rule as within one file (R5-05).
    upload(HEADER + "PT-0001,F,,Adult,2025-10-20,ALT,40,U/L\n", filename="first.csv")

    upload(HEADER + "PT-0001,F,1972-10-21,,2026-10-20,ALT,38,U/L\n", filename="second.csv")

    ages = db.scalars(select(LabReport.age_at_collection_years).join(Patient)
                      .where(Patient.anon_ref == "PT-0001").order_by(LabReport.collected_at)).all()
    assert ages == [52, 53]


def test_a_date_of_birth_on_an_out_of_scope_row_still_gives_the_age(db, upload):
    # The only date of birth is on the calcium row (Gemini review 13, R13-05).
    stored = upload(HEADER + "PT-0001,F,1972-10-21,,2026-10-20,Calcium,2.3,mmol/L\nPT-0001,F,,Adult,2026-10-20,ALT,40,U/L\n")

    report = db.scalar(select(LabReport).where(LabReport.upload_id == stored.id))
    assert report.age_at_collection_years == 53
    assert db.scalar(select(Patient.date_of_birth).where(Patient.anon_ref == "PT-0001")) == date(1972, 10, 21)


def test_today_is_the_date_in_lagos_not_on_the_server():
    # 23:30 UTC on 28 October is 00:30 on 29 October in Lagos (Gemini review 11, R11-06).
    from app.services.uploads import lab_today

    assert lab_today(Settings(), now=datetime(2026, 10, 28, 23, 30, tzinfo=timezone.utc)) == date(2026, 10, 29)


def test_a_childs_row_that_would_be_critical_for_an_adult_goes_to_review(db, upload):
    # A new patient's age mistyped as a child's (7 for 70) must not hide a critical potassium (review 71, C-02).
    stored = upload(HEADER + "PT-0001,F,,7,2026-10-20,K,7.1,mmol/L\nPT-0002,F,,7,2026-10-20,K,4.2,mmol/L\n")

    critical, normal = _set_aside(db, stored)
    assert (critical.kind, critical.status) == (SetAsideKind.NEEDS_REVIEW, QuarantineStatus.PENDING)
    assert critical.reason == ("Patient is 7; children's reference ranges are not configured. "
                               "Read with adult limits it could be critical, so check the age.")
    assert critical.critical_reason
    assert (normal.kind, normal.status) == (SetAsideKind.OUT_OF_SCOPE, QuarantineStatus.CLOSED)
    assert (stored.quarantined_count, stored.out_of_scope_count) == (1, 1)
