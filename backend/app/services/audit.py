"""Writing the audit log. Entries are only ever added (DESIGN §3)."""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, Flag, Insight, LabReport, Patient, TestResult, User


def record(session: Session, user: User, action: str, entity_type: str, entity_id: int | None,
           details: dict[str, Any] | None = None) -> None:
    session.add(AuditEntry(user_id=user.id, action=action, entity_type=entity_type, entity_id=entity_id,
                           details=details or {}))


# For each kind of record that belongs to one patient: its id column, and a query from it to the
# patient's anonymised reference.
_TO_PATIENT = {
    "patients": (Patient.id, select(Patient.id, Patient.anon_ref)),
    "lab_reports": (LabReport.id, select(LabReport.id, Patient.anon_ref)
                    .join(Patient, LabReport.patient_id == Patient.id)),
    "flags": (Flag.id, select(Flag.id, Patient.anon_ref)
              .join(TestResult, Flag.result_id == TestResult.id)
              .join(LabReport, TestResult.report_id == LabReport.id)
              .join(Patient, LabReport.patient_id == Patient.id)),
    "insights": (Insight.id, select(Insight.id, Patient.anon_ref)
                 .join(LabReport, Insight.report_id == LabReport.id)
                 .join(Patient, LabReport.patient_id == Patient.id)),
}


def patient_refs(session: Session, entries: Iterable[AuditEntry]) -> dict[tuple[str, int], str]:
    """The anonymised reference of the patient behind each entry's record, keyed by (entity type,
    entity id), so the log can say "PT-0042" rather than a database id. Only the reference, never
    results (D-056). One query per kind of record, whatever the number of entries."""
    wanted: defaultdict[str, set[int]] = defaultdict(set)
    for entry in entries:
        if entry.entity_id is not None and entry.entity_type in _TO_PATIENT:
            wanted[entry.entity_type].add(entry.entity_id)
    found: dict[tuple[str, int], str] = {}
    for kind, ids in wanted.items():
        id_column, query = _TO_PATIENT[kind]
        for entity_id, ref in session.execute(query.where(id_column.in_(ids))):
            found[(kind, entity_id)] = ref
    return found
