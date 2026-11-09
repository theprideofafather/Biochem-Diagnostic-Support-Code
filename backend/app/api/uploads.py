"""Uploading files and reviewing what was set aside (FR-ING, FR-DSH-6, FR-DSH-7). Lab scientists only."""

from typing import Annotated

from fastapi import APIRouter, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import LabScientist, SessionDep, SettingsDep
from app.api.errors import ApiError
from app.api.pagination import PageDep, count
from app.models import QuarantinedRecord, QuarantineStatus, SetAsideKind, Upload
from app.schemas.common import Page
from app.schemas.uploads import (
    QueuedRecordOut,
    RejectSameReasonIn,
    RejectSameReasonOut,
    SetAsideOut,
    UploadOut,
)
from app.services import audit
from app.services.uploads import DuplicateUpload, UploadRejected, save_upload

router = APIRouter(tags=["uploads"])


@router.post("/uploads", status_code=201)
def upload_file(file: UploadFile, user: LabScientist, session: SessionDep, settings: SettingsDep) -> UploadOut:
    """Check, parse and store one file. A file that matches no layout is still recorded, as failed,
    with the reason; a file refused outright (wrong type, too big, uploaded before) stores nothing."""
    # One byte past the limit is enough to know it is too big, without reading a huge file.
    content = file.file.read(settings.max_upload_bytes + 1)
    try:
        upload = save_upload(session, file.filename or "", content, user, settings=settings)
        session.commit()
    except DuplicateUpload as error:
        raise ApiError(409, "duplicate_file", str(error)) from None
    except UploadRejected as error:
        raise ApiError(400, "upload_rejected", str(error)) from None
    except IntegrityError:
        # The lock in save_upload makes this unexpected; if it happens, nothing was stored.
        session.rollback()
        raise ApiError(409, "conflict", "The upload clashed with data stored at the same moment. Nothing "
                                        "was saved; upload the file again.") from None
    return UploadOut.model_validate(upload)


@router.get("/uploads")
def list_uploads(user: LabScientist, session: SessionDep, page: PageDep) -> Page[UploadOut]:
    query = select(Upload).order_by(Upload.uploaded_at.desc(), Upload.id.desc())
    rows = session.scalars(query.limit(page.limit).offset(page.offset)).all()
    return Page(items=[UploadOut.model_validate(r) for r in rows], total=count(session, query), **page.model_dump())


def _get_upload(session, upload_id: int) -> Upload:
    upload = session.get(Upload, upload_id)
    if upload is None:
        raise ApiError(404, "not_found", f"There is no upload {upload_id}.")
    return upload


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: int, user: LabScientist, session: SessionDep) -> UploadOut:
    return UploadOut.model_validate(_get_upload(session, upload_id))


@router.get("/uploads/{upload_id}/records")
def upload_records(upload_id: int, user: LabScientist, session: SessionDep, page: PageDep,
                   kind: Annotated[SetAsideKind | None, Query()] = None) -> Page[SetAsideOut]:
    """The records of one upload that were set aside, e.g. its out-of-scope tests (FR-DSH-6)."""
    _get_upload(session, upload_id)
    query = select(QuarantinedRecord).where(QuarantinedRecord.upload_id == upload_id)
    if kind is not None:
        query = query.where(QuarantinedRecord.kind == kind)
    query = query.order_by(QuarantinedRecord.id)
    rows = session.scalars(query.limit(page.limit).offset(page.offset)).all()
    # Raw records hold patient references and values: a read of patient data (FR-SEC-4).
    audit.record(session, user, "view_set_aside", "uploads", upload_id, {"kind": kind and str(kind)})
    session.commit()
    return Page(items=[SetAsideOut.model_validate(r) for r in rows], total=count(session, query), **page.model_dump())


def _pending_review():
    return select(QuarantinedRecord).where(QuarantinedRecord.kind == SetAsideKind.NEEDS_REVIEW,
                                           QuarantinedRecord.status == QuarantineStatus.PENDING)


@router.get("/quarantine")
def review_queue(user: LabScientist, session: SessionDep, page: PageDep) -> Page[QueuedRecordOut]:
    """Records waiting for a person: those that could be critical first, then oldest first.
    Out-of-scope and duplicate records never appear here (FR-DSH-7, D-078). Each says how many
    records in the queue share its exact reason, how many of those could be critical, and the
    newest of them (D-107, D-108)."""
    group = {"partition_by": QuarantinedRecord.reason}
    query = (_pending_review()
             .add_columns(Upload.filename, func.count().over(**group),
                          func.count(QuarantinedRecord.critical_reason).over(**group),
                          func.max(QuarantinedRecord.id).over(**group))
             .join(Upload)
             .order_by(QuarantinedRecord.critical_reason.is_(None), QuarantinedRecord.id))
    rows = session.execute(query.limit(page.limit).offset(page.offset)).all()
    audit.record(session, user, "view_quarantine", "quarantined_records", None, {"offset": page.offset})
    session.commit()
    items = [QueuedRecordOut(**SetAsideOut.model_validate(record).model_dump(), filename=filename,
                             same_reason_count=count_, same_reason_critical=critical, same_reason_last_id=last_id)
             for record, filename, count_, critical, last_id in rows]
    return Page(items=items, total=count(session, query), **page.model_dump())


def _pending_record(session, record_id: int) -> QuarantinedRecord:
    """The record, locked, if it is still waiting for review; otherwise the error to show."""
    record = session.scalar(select(QuarantinedRecord).where(QuarantinedRecord.id == record_id).with_for_update())
    if record is None or record.kind != SetAsideKind.NEEDS_REVIEW:
        raise ApiError(404, "not_found", f"There is no record {record_id} waiting for review.")
    if record.status != QuarantineStatus.PENDING:
        raise ApiError(409, "already_resolved", f"Record {record_id} was already {record.status}.")
    return record


def _reject(session, user, record: QuarantinedRecord, details: dict | None = None) -> None:
    record.status, record.resolved_by, record.resolved_at = QuarantineStatus.REJECTED, user.id, func.now()
    audit.record(session, user, "reject_record", "quarantined_records", record.id, details)


@router.post("/quarantine/{record_id}/reject")
def reject_record(record_id: int, user: LabScientist, session: SessionDep) -> SetAsideOut:
    """Mark a record as rejected. The fix is to correct the file and upload it again (Q11)."""
    record = _pending_record(session, record_id)
    _reject(session, user, record)
    session.commit()
    session.refresh(record)
    return SetAsideOut.model_validate(record)


@router.post("/quarantine/{record_id}/reject-same-reason")
def reject_same_reason(record_id: int, body: RejectSameReasonIn, user: LabScientist,
                       session: SessionDep) -> RejectSameReasonOut:
    """Reject this record and every other record in the queue with exactly the same reason, in one
    step (D-107). Each is recorded in the audit log as its own rejection, naming the record the
    person chose. If the group is not the one they were shown (another count, or a record newer
    than the newest shown), nothing is rejected."""
    record = session.get(QuarantinedRecord, record_id)
    if record is None or record.kind != SetAsideKind.NEEDS_REVIEW:
        raise ApiError(404, "not_found", f"There is no record {record_id} waiting for review.")
    # The chosen record is not locked on its own first: the whole group is locked in one go, in id
    # order, so two people starting from different records of it can't deadlock (R46-01). The
    # second to arrive waits, then finds the group gone.
    matching = session.scalars(_pending_review().where(QuarantinedRecord.reason == record.reason)
                               .order_by(QuarantinedRecord.id).with_for_update()).all()
    if record not in matching:
        session.refresh(record)
        raise ApiError(409, "already_resolved", f"Record {record_id} was already {record.status}.")
    if len(matching) != body.expected:
        raise ApiError(409, "queue_changed", f"{len(matching)} records now have this reason, not {body.expected}. "
                                             "Nothing was rejected; check the queue and try again.")
    # Same count, different records: one was rejected elsewhere and a new one arrived (R46, question 2).
    # A new record always has a higher id than every record already shown: ids only go up, and
    # uploads take turns (D-055), so none commits late with an older id.
    if matching[-1].id > body.last_id:
        raise ApiError(409, "queue_changed", "A record with this reason arrived after the queue was shown. "
                                             "Nothing was rejected; check the queue and try again.")
    for each in matching:
        _reject(session, user, each, {"same_reason_as": record.id})
    session.commit()
    return RejectSameReasonOut(rejected=len(matching))
