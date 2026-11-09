"""Uploaded files and what came out of them: lab reports, their results, and set-aside records."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.analysis.ranges import Status
from app.ingestion.records import SetAsideKind
from app.models.base import Base, IdMixin, created_at_column, pg_enum


class FileFormat(StrEnum):
    CSV = "csv"
    PDF = "pdf"
    TXT = "txt"


class UploadStatus(StrEnum):
    PARSED = "parsed"
    PARTIAL = "partial"  # at least one record needs review
    FAILED = "failed"  # the whole file was rejected, e.g. no supported layout


class Comparator(StrEnum):
    EQ = "="
    LT = "<"
    GT = ">"


class QuarantineStatus(StrEnum):
    PENDING = "pending"
    REJECTED = "rejected"
    CLOSED = "closed"  # nothing to do: out of scope, or a duplicate kept once


class Upload(IdMixin, Base):
    __tablename__ = "uploads"
    __table_args__ = (
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
        CheckConstraint(
            "accepted_count >= 0 AND quarantined_count >= 0 AND out_of_scope_count >= 0 AND duplicate_count >= 0",
            name="counts_not_negative",
        ),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error_iff_failed"),
    )

    filename: Mapped[str] = mapped_column(Text)  # display only
    format: Mapped[FileFormat] = mapped_column(pg_enum(FileFormat, "file_format"))
    layout: Mapped[str | None] = mapped_column(Text)  # L1–L4, set after detection
    sha256: Mapped[str] = mapped_column(CHAR(64), unique=True)  # FR-ING-4
    storage_path: Mapped[str] = mapped_column(Text)  # relative to the upload folder
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    uploaded_at: Mapped[datetime] = created_at_column()
    status: Mapped[UploadStatus] = mapped_column(pg_enum(UploadStatus, "upload_status"))
    accepted_count: Mapped[int] = mapped_column(Integer)
    quarantined_count: Mapped[int] = mapped_column(Integer)
    out_of_scope_count: Mapped[int] = mapped_column(Integer)
    duplicate_count: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class LabReport(IdMixin, Base):
    __tablename__ = "lab_reports"
    __table_args__ = (
        # One report per patient and collection time, across all uploads (D-040).
        UniqueConstraint("patient_id", "collected_at"),
        # Only adults are stored (D-019); null means the report said only "Adult" (D-030).
        CheckConstraint(
            "age_at_collection_years IS NULL OR age_at_collection_years BETWEEN 18 AND 130", name="adult_age"
        ),
    )

    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))  # indexed by the unique key
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id"), index=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    age_at_collection_years: Mapped[int | None] = mapped_column(SmallInteger)
    source_report_ref: Mapped[str | None] = mapped_column(Text)  # the lab's own report number


class TestResult(IdMixin, Base):
    __tablename__ = "test_results"
    __test__ = False  # not a pytest test class
    __table_args__ = (
        UniqueConstraint("report_id", "biomarker_id"),  # D-037 keeps one copy per report
        # A status other than "no range" was found by comparing with a range row (D-055).
        CheckConstraint("range_status = 'no_range' OR reference_range_id IS NOT NULL", name="status_has_range"),
        Index("ix_test_results_biomarker_report", "biomarker_id", "report_id"),
    )

    report_id: Mapped[int] = mapped_column(ForeignKey("lab_reports.id"))  # indexed by the unique key
    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"))  # indexed above
    value: Mapped[Decimal] = mapped_column(Numeric)  # in the canonical unit
    comparator: Mapped[Comparator] = mapped_column(pg_enum(Comparator, "comparator"))
    raw_name: Mapped[str] = mapped_column(Text)  # exactly what the file said
    raw_value: Mapped[str] = mapped_column(Text)
    raw_unit: Mapped[str] = mapped_column(Text)
    conversion_id: Mapped[int] = mapped_column(ForeignKey("unit_conversions.id"), index=True)
    printed_range_text: Mapped[str | None] = mapped_column(Text)  # display only (Q8, D-038)
    range_status: Mapped[Status] = mapped_column(pg_enum(Status, "range_status"))  # DESIGN §6, D-043
    # False for a censored value given the worst status it could have (D-045); comment rules
    # use only certain statuses (D-053).
    range_status_certain: Mapped[bool] = mapped_column(Boolean)
    # The range row compared with, normal results included, so a screen shows the range used (D-055).
    # None when no range applied.
    reference_range_id: Mapped[int | None] = mapped_column(ForeignKey("reference_ranges.id"), index=True)


class QuarantinedRecord(IdMixin, Base):
    """Every record that was not stored as a result, with its reason (proposal §8.3)."""

    __tablename__ = "quarantined_records"
    __table_args__ = (
        # Only records needing review wait for a person; the others are closed at once.
        CheckConstraint(
            "(kind = 'needs_review') = (status IN ('pending', 'rejected'))", name="status_matches_kind"
        ),
        CheckConstraint("(resolved_by IS NULL) = (resolved_at IS NULL)", name="resolved_together"),
        CheckConstraint("critical_reason IS NULL OR kind = 'needs_review'", name="critical_only_for_review"),
        Index("ix_quarantined_records_kind_status", "kind", "status"),
    )

    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id"), index=True)
    kind: Mapped[SetAsideKind] = mapped_column(pg_enum(SetAsideKind, "set_aside_kind"))
    raw_record: Mapped[dict[str, Any]] = mapped_column(JSONB)  # the record exactly as parsed
    reason: Mapped[str] = mapped_column(Text)
    # Set when some reading of the record would be critical; it then heads the review queue (D-078).
    critical_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[QuarantineStatus] = mapped_column(pg_enum(QuarantineStatus, "quarantine_status"))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
