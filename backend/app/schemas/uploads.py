"""What the upload and review queue screens send and receive (WIREFRAMES §5 and §6): what became of
an upload, each record set aside with its reason, and rejecting records that share a reason."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import FileFormat, QuarantineStatus, SetAsideKind, UploadStatus
from app.schemas.common import LabTime


class UploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    format: FileFormat
    layout: str | None
    status: UploadStatus
    accepted_count: int
    quarantined_count: int
    out_of_scope_count: int
    duplicate_count: int
    error: str | None
    uploaded_at: LabTime
    uploaded_by: int


class SetAsideOut(BaseModel):
    """A record that was not stored as a result, exactly as it was read, with the reason."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    upload_id: int
    kind: SetAsideKind
    raw_record: dict[str, Any]
    reason: str
    critical_reason: str | None  # why some reading of it would be critical (D-078)
    status: QuarantineStatus
    resolved_by: int | None
    resolved_at: LabTime | None


class QueuedRecordOut(SetAsideOut):
    filename: str  # of the upload it came from
    # Records in the queue with exactly this reason, this one included, and how many of them could
    # be critical: what "reject all with this reason" would reject (D-107).
    same_reason_count: int
    same_reason_critical: int
    same_reason_last_id: int  # the newest of them: anything newer arrived after the queue was shown


class RejectSameReasonIn(BaseModel):
    # How many records the person was told would be rejected, and the newest of them. If the group
    # has changed since, nothing is rejected, so a record they never saw is never rejected with the
    # rest (D-107, D-108).
    expected: int = Field(ge=1)
    last_id: int


class RejectSameReasonOut(BaseModel):
    rejected: int
