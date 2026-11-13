"""Migrations that move existing data, run against rows made for the purpose, inside the test's
transaction so everything is rolled back."""

from datetime import date
from decimal import Decimal

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.config import Settings
from app.models import Biomarker, LabReport, Patient, RangeSex, ReferenceRange, TestResult
from app.services.reference import RangeSeed, add_range
from app.services.uploads import save_upload
from tests.conftest import BACKEND_DIR

HEADER = "patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range\n"


def _migrate(db, direction: str, revision: str) -> None:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["configure_logger"] = False
    config.attributes["connection"] = db.connection()
    getattr(command, direction)(config, revision)
    db.expire_all()


def _links(db, upload_id: int) -> dict[str, tuple[str, int | None]]:
    """Each patient's result: its status and the range it names."""
    return {ref: (str(status), range_id) for ref, status, range_id in db.execute(
        select(Patient.anon_ref, TestResult.range_status, TestResult.reference_range_id)
        .join(LabReport, TestResult.report_id == LabReport.id).join(Patient, LabReport.patient_id == Patient.id)
        .where(LabReport.upload_id == upload_id))}


def test_migration_5_links_each_result_to_the_range_the_classifier_used(db, seed_user, tmp_path):
    # Potassium split at age 50, so an "Adult" with a normal value is checked against no range.
    k = db.scalar(select(Biomarker).where(Biomarker.code == "K"))
    current = db.scalar(select(ReferenceRange).where(ReferenceRange.biomarker_id == k.id,
                                                     ReferenceRange.retired_at.is_(None)))
    limits = (Decimal("3.5"), Decimal("5.1"), False, Decimal("2.5"), Decimal("6.5"), "test")
    add_range(db, RangeSeed("K", RangeSex.ANY, 18, 50, *limits), k.id, seed_user, replacing=[current])
    band_50 = add_range(db, RangeSeed("K", RangeSex.ANY, 50, 131, *limits), k.id, seed_user)
    upload = save_upload(db, "migration.csv", (HEADER +
        "PT-0801,F,,Adult,2026-09-01 09:00,K,4.0,mmol/L,\n"     # no range: "Adult", and K split by age
        "PT-0802,F,,60,2026-09-01 09:00,K,4.0,mmol/L,\n"        # normal, against the 50+ band
        "PT-0803,F,,60,2026-09-01 09:00,K,5.8,mmol/L,\n"        # high: its flag names the band
        "PT-0804,F,,60,2026-09-01 09:00,Glucose,5.0,mmol/L,\n"  # random glucose: a critical-only row
    ).encode(), seed_user, today=date(2026, 10, 28), settings=Settings(upload_dir=tmp_path))
    stored = _links(db, upload.id)
    assert stored["PT-0801"] == ("no_range", None) and stored["PT-0802"] == ("normal", band_50.id)

    _migrate(db, "downgrade", "d2951e226486")
    # A later upload gives PT-0801's date of birth: the age is filled in, the result not
    # re-classified (Gemini review 12, R12-02).
    adult = db.scalar(select(LabReport).join(Patient).where(Patient.anon_ref == "PT-0801"))
    adult.age_at_collection_years = 54
    db.flush()
    _migrate(db, "upgrade", "head")

    # The backfill gives every result the range the classifier used; for PT-0801 that is none,
    # though its age now fits the 50+ band (Gemini review 18, R18-03).
    assert _links(db, upload.id) == stored
