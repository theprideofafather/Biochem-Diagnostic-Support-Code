"""Flags raised on results (DESIGN §3, FR-FLG-3). Every flag keeps its reason and evidence, and a
range flag points at the exact reference-range row it used, which holds the clinical source."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, created_at_column, pg_enum


class FlagType(StrEnum):
    RANGE = "range"
    DELTA = "delta"  # Phase 5, part 2
    TREND = "trend"  # Phase 5, part 2


class FlagCategory(StrEnum):
    CRITICAL_LOW = "critical_low"
    LOW = "low"
    HIGH = "high"
    CRITICAL_HIGH = "critical_high"
    SIGNIFICANT_CHANGE = "significant_change"
    RISING = "rising"
    FALLING = "falling"


class Severity(StrEnum):
    CRITICAL = "critical"
    ABNORMAL = "abnormal"
    INFO = "info"


class FlagStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"


class Flag(IdMixin, Base):
    __tablename__ = "flags"
    __table_args__ = (
        UniqueConstraint("result_id", "flag_type"),  # one range flag per result, and so on
        # Every range flag reaches a source through its range row (FR-FLG-3, D-002).
        CheckConstraint("(flag_type = 'range') = (reference_range_id IS NOT NULL)", name="range_flag_has_range"),
        CheckConstraint("flag_type <> 'range' OR category IN ('critical_low', 'low', 'high', 'critical_high')",
                        name="range_flag_category"),
        # Critical is critical, low and high abnormal; "info" is never a range flag (R13-03).
        CheckConstraint("flag_type <> 'range'"
                        " OR severity = 'critical' AND category IN ('critical_low', 'critical_high')"
                        " OR severity = 'abnormal' AND category IN ('low', 'high')",
                        name="range_flag_severity"),
        # Delta and trend flags reach their source through the threshold row (FR-DLT-2, FR-TRD-2).
        CheckConstraint("(flag_type IN ('delta', 'trend')) = (threshold_id IS NOT NULL)", name="delta_trend_has_threshold"),
        CheckConstraint("flag_type <> 'delta' OR category = 'significant_change' AND severity IN ('info', 'abnormal')",
                        name="delta_flag_kind"),
        # Trends are information only, to avoid alarm fatigue (FR-TRD-3).
        CheckConstraint("flag_type <> 'trend' OR category IN ('rising', 'falling') AND severity = 'info'",
                        name="trend_flag_kind"),
        CheckConstraint("(status = 'acknowledged') = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
                        name="acknowledged_by_someone"),
        CheckConstraint("review_note IS NULL OR status = 'acknowledged'", name="note_on_review"),
        Index("ix_flags_status_severity", "status", "severity"),  # the flag queue
    )

    result_id: Mapped[int] = mapped_column(ForeignKey("test_results.id"))  # indexed by the unique key
    flag_type: Mapped[FlagType] = mapped_column(pg_enum(FlagType, "flag_type"))
    category: Mapped[FlagCategory] = mapped_column(pg_enum(FlagCategory, "flag_category"))
    severity: Mapped[Severity] = mapped_column(pg_enum(Severity, "flag_severity"))
    reason: Mapped[str] = mapped_column(Text)  # plain language
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)  # the values and limits compared
    reference_range_id: Mapped[int | None] = mapped_column(ForeignKey("reference_ranges.id"), index=True)
    threshold_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_thresholds.id"), index=True)
    status: Mapped[FlagStatus] = mapped_column(pg_enum(FlagStatus, "flag_status"), server_default=FlagStatus.OPEN.value)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
