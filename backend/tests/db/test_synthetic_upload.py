"""End to end: a synthetic file saved through the upload service stores exactly what the answer key
expects (D-018, D-040). The parser is scored in tests/test_synthetic_evaluation.py; this checks that
nothing is lost or changed on the way into the database."""

import csv
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.config import Settings
from app.models import Biomarker, LabReport, Patient, QuarantinedRecord, TestResult
from app.services.uploads import save_upload
from tests.test_synthetic_evaluation import _load_script


@pytest.mark.parametrize("layout", ["l1", "l2"])
def test_a_synthetic_file_is_stored_exactly_as_the_answer_key_says(db, seed_user, tmp_path, layout):
    generator = _load_script("generate_synthetic")
    generator.write(generator.generate(seed=42, patients=25, fault_rate=0.06, layout=layout), tmp_path, layout)
    with (tmp_path / "answer_key.csv").open(encoding="utf-8", newline="") as file:
        key = list(csv.DictReader(file))

    upload = save_upload(db, f"synthetic_{layout}.csv", (tmp_path / "report.csv").read_bytes(), seed_user,
                         today=date(2026, 10, 28), settings=Settings(upload_dir=tmp_path / "uploads"))

    expected = Counter(row["expected"] for row in key)
    # The key scores the parser. Saving adds one check only the database can make: a child's row
    # that would be critical for an adult goes to review, in case the age is mistyped (review 71, C-02).
    records = db.scalars(select(QuarantinedRecord).where(QuarantinedRecord.upload_id == upload.id)).all()
    age_checks = [r for r in records if r.reason.endswith("so check the age.")]
    assert all(r.critical_reason for r in age_checks)
    assert len(age_checks) <= sum(row["expected"] == "out_of_scope" for row in key)
    assert (upload.accepted_count, upload.quarantined_count, upload.out_of_scope_count, upload.duplicate_count) == (
        expected["accepted"], expected["needs_review"] - _shape_fault_extra(key) + len(age_checks),
        expected["out_of_scope"] - len(age_checks), expected["duplicate"])
    stored = Counter(db.execute(
        select(Patient.anon_ref, Biomarker.code, TestResult.comparator, TestResult.value)
        .join(LabReport, TestResult.report_id == LabReport.id).join(Patient).join(Biomarker)
        .where(LabReport.upload_id == upload.id)).all())
    assert stored == Counter(
        (row["patient_ref"], row["biomarker_code"], row["comparator"], Decimal(row["value"]))
        for row in key if row["expected"] == "accepted")
    assert len(records) == len(key) - expected["accepted"] - _shape_fault_extra(key)


def _shape_fault_extra(key) -> int:
    """In L2, all results on a line with the wrong number of cells share one record (D-035)."""
    lines = Counter((row["source_row"], row["source_column"]) for row in key if row["expected"] != "accepted")
    return sum(count - 1 for count in lines.values())
