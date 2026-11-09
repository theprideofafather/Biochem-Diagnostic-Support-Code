"""Range flags raised when an upload is stored (FR-FLG, DESIGN §6, D-043)."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.models import Biomarker, Flag, FlagStatus, FlagType, LabReport, ReferenceRange, Severity, TestResult
from app.services.uploads import save_upload
from tests.test_synthetic_evaluation import _load_script

HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit\n"


@pytest.fixture
def upload(db, seed_user, tmp_path):
    def upload(text: str):
        return save_upload(db, "report.csv", text.encode("utf-8"), seed_user, today=date(2026, 10, 28),
                           settings=Settings(upload_dir=tmp_path))
    return upload


def _outcome(db, stored):
    rows = db.execute(
        select(Biomarker.code, TestResult.raw_value, TestResult.range_status, Flag.severity, Flag.reference_range_id)
        .join(Biomarker).join(LabReport).outerjoin(Flag, Flag.result_id == TestResult.id)
        .where(LabReport.upload_id == stored.id).order_by(TestResult.id)).all()
    return [(code, value, str(status), severity and str(severity), range_id is not None)
            for code, value, status, severity, range_id in rows]


def test_each_stored_result_is_classified_and_abnormal_ones_flagged(db, upload):
    stored = upload(HEADER + "\n".join([
        "PT-0001,F,,54,2026-10-20,K,6.8,mmol/L",  # critical high (6.5)
        "PT-0001,F,,54,2026-10-20,Na,140,mmol/L",  # normal
        "PT-0001,F,,54,2026-10-20,ALT,35,U/L",  # high for a woman (33), normal for a man (41)
        "PT-0001,F,,54,2026-10-20,RBS,7.8,mmol/L",  # random glucose, not critical: no range, no flag
        "PT-0001,F,,54,2026-10-20,TC,200,mg/dL",  # at NCEP's 200 mg/dL cut-off, so High (D-034, D-075)
    ]) + "\n")

    assert _outcome(db, stored) == [
        ("K", "6.8", "critical_high", "critical", True), ("NA", "140", "normal", None, False),
        ("ALT", "35", "high", "abnormal", True), ("GLU_R", "7.8", "no_range", None, False),
        ("CHOL", "200", "high", "abnormal", True),
    ]


def test_a_flag_points_at_the_range_row_and_its_source(db, upload):
    stored = upload(HEADER + "PT-0001,M,,60,2026-10-20,K,2.4,mmol/L\n")

    flag = db.scalar(select(Flag).join(TestResult).join(LabReport).where(LabReport.upload_id == stored.id))
    used = db.get(ReferenceRange, flag.reference_range_id)
    assert (flag.flag_type, flag.status, flag.severity) == (FlagType.RANGE, FlagStatus.OPEN, Severity.CRITICAL)
    assert flag.reason == "Potassium 2.4 mmol/L is at or below the critical low limit of 2.5 mmol/L (reference for adults)."
    assert (flag.evidence["critical_low"], flag.evidence["source"]) == ("2.5", used.source)
    assert used.retired_at is None and "RCPath" in used.source


def test_a_lipid_printed_in_mg_dl_is_flagged_against_the_mg_dl_limits(db, upload):
    # Converted, 150 mg/dL triglycerides are 1.69 mmol/L, under the 1.70 cut-off; NCEP calls 150
    # borderline-high (D-075). HDL has no mg/dL limits: 39 mg/dL in a man is 1.01, over her 1.00 (D-082).
    stored = upload(HEADER + "PT-0001,M,,54,2026-10-20,TG,150,mg/dL\nPT-0001,M,,54,2026-10-20,HDL,39,mg/dL\n"
                    "PT-0001,M,,54,2026-10-20,TC,5.17,mmol/L\n")

    assert [(code, status) for code, _, status, _, _ in _outcome(db, stored)] == [
        ("TG", "high"), ("HDL", "normal"), ("CHOL", "normal")]
    reasons = db.scalars(select(Flag.reason).join(TestResult).join(LabReport)
                         .where(LabReport.upload_id == stored.id).order_by(Flag.id)).all()
    assert reasons == ["Triglycerides 150 mg/dL is at or above the cut-off of 150 mg/dL (reference for adults)."]
    assert db.scalar(select(TestResult.value).where(TestResult.raw_value == "150")) == Decimal("1.69")  # stored as converted


def test_a_bun_result_is_never_compared_with_urea_mg_dl_limits(db, upload):
    # Were urea given mg/dL limits, BUN 22 mg/dL would sit inside urea's 15–47 mg/dL. It is urea
    # 7.85 mmol/L, over 7.8, so it must be compared converted (D-011, D-075).
    urea = db.scalar(select(ReferenceRange).join(Biomarker).where(Biomarker.code == "UREA"))
    urea.conventional_unit, urea.conventional_low, urea.conventional_high = "mg/dL", Decimal(15), Decimal(47)
    urea.conventional_critical_high = Decimal(210)
    db.flush()

    stored = upload(HEADER + "PT-0001,M,,54,2026-10-20,BUN,22,mg/dL\nPT-0002,M,,54,2026-10-20,Urea,46,mg/dL\n")

    assert [(code, value, status) for code, value, status, _, _ in _outcome(db, stored)] == [
        ("UREA", "22", "high"), ("UREA", "46", "normal")]  # urea 46 mg/dL: as printed, under 47


def test_an_adult_age_from_the_date_of_birth_selects_the_range(db, upload):
    # "Adult" on the report; the date of birth on another row gives the age (R5-05).
    stored = upload(HEADER + "PT-0001,M,1972-10-21,,2026-09-01,ALT,40,U/L\nPT-0001,M,,Adult,2026-10-20,ALT,40,U/L\n")

    assert [status for _, _, status, _, _ in _outcome(db, stored)] == ["normal", "normal"]


def _a_result(db, upload):
    stored = upload(HEADER + "PT-0001,F,,54,2026-10-20,K,6.8,mmol/L\n")
    return db.scalar(select(Flag).join(TestResult).join(LabReport).where(LabReport.upload_id == stored.id))


@pytest.mark.parametrize("change", [
    {"reference_range_id": None},  # a range flag must name its range (FR-FLG-3)
    {"severity": Severity.ABNORMAL},  # a critical category is a critical severity
    {"status": FlagStatus.ACKNOWLEDGED},  # acknowledged by nobody
    {"review_note": "seen"},  # a note belongs to a review
])
def test_the_flags_table_refuses_inconsistent_flags(db, upload, change):
    flag = _a_result(db, upload)
    for column, value in change.items():
        setattr(flag, column, value)

    with pytest.raises(IntegrityError):
        db.flush()


def test_a_result_has_at_most_one_range_flag(db, upload):
    flag = _a_result(db, upload)
    db.add(Flag(result_id=flag.result_id, flag_type=FlagType.RANGE, category=flag.category, severity=flag.severity,
                reason="again", evidence={}, reference_range_id=flag.reference_range_id))

    with pytest.raises(IntegrityError):
        db.flush()


# The scientist's critical limits (Stage 2, D-034), typed here rather than read from the database,
# so this checks the stored flags against the source, not against themselves.
CRITICAL = {"K": (Decimal("2.5"), Decimal("6.5")), "GLU_R": (Decimal("2.2"), Decimal("25.0")),
            "NA": (Decimal(120), Decimal(160)), "GLU_F": (Decimal("2.2"), Decimal("25.0"))}


@pytest.mark.parametrize("layout", ["l1", "l2"])
def test_every_critical_value_in_the_synthetic_set_is_flagged_critical(db, seed_user, tmp_path, layout):
    # A first look at NFR-4 (100% critical sensitivity); Phase 8 measures it on the expert's set.
    generator = _load_script("generate_synthetic")
    generator.write(generator.generate(seed=7, patients=200, fault_rate=0.06, layout=layout), tmp_path, layout)
    stored = save_upload(db, "synthetic.csv", (tmp_path / "report.csv").read_bytes(), seed_user,
                         today=date(2026, 10, 28), settings=Settings(upload_dir=tmp_path / "uploads"))

    rows = db.execute(
        select(Biomarker.code, TestResult.value, Flag.severity).join(Biomarker).join(LabReport)
        .outerjoin(Flag, Flag.result_id == TestResult.id)
        .where(LabReport.upload_id == stored.id, Biomarker.code.in_(CRITICAL))).all()
    critical = [(code, value, severity) for code, value, severity in rows
                if value <= CRITICAL[code][0] or value >= CRITICAL[code][1]]
    assert len(critical) >= 5  # the generator plants critical potassium and glucose (6 in L2 at this seed)
    assert all(severity is Severity.CRITICAL for _, _, severity in critical), critical
    assert all(severity is not Severity.CRITICAL for code, value, severity in rows
               if CRITICAL[code][0] < value < CRITICAL[code][1])


def test_a_range_flag_is_never_merely_informational(db, upload):
    # Low and high are abnormal, critical is critical; "info" is for trends (Gemini review 13, R13-03).
    stored = upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,35,U/L\n")
    flag = db.scalar(select(Flag).join(TestResult).join(LabReport).where(LabReport.upload_id == stored.id))
    flag.severity = Severity.INFO

    with pytest.raises(IntegrityError):
        db.flush()


def test_reading_the_ranges_never_writes_a_result_that_has_no_status_yet(db, upload):
    # Gemini review 13, R13-04: a pending result without its status must not be flushed early.
    from app.services.flagging import active_ranges, classify_and_flag

    stored = upload(HEADER + "PT-0001,F,,54,2026-10-20,ALT,35,U/L\n")
    first = db.scalar(select(TestResult).join(LabReport).where(LabReport.upload_id == stored.id))
    pending = TestResult(report_id=first.report_id, biomarker_id=db.scalar(select(Biomarker.id).where(Biomarker.code == "K")),
                         value=Decimal("4.1"), comparator=first.comparator, raw_name="K", raw_value="4.1",
                         raw_unit="mmol/L", conversion_id=first.conversion_id)
    db.add(pending)

    classify_and_flag(db, [(pending, "F", 54)], active_ranges(db))

    assert str(pending.range_status) == "normal"
