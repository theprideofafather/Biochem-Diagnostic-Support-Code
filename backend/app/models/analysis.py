"""Analysis settings and output beyond range flags: delta and trend thresholds, interpretive
comment rules and the comments they raise (DESIGN §3, §4, §6; the scientist's Stage 3, D-047)."""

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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, created_at_column, pg_enum


class DeltaRuleKind(StrEnum):
    EITHER = "either"  # flagged when the absolute or the percentage change is exceeded
    BOTH = "both"  # flagged only when both are: enzymes, bilirubin, lipids (CLSI EP33)


class ReviewBasis(StrEnum):
    """What a comment rule was checked against before it was switched on (D-143)."""

    EXPERT = "expert"  # reviewed by the domain expert (FR-INS-3)
    PUBLISHED_GUIDANCE = "published_guidance"  # checked against the published guidance it cites


class InsightStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"


class AnalysisThreshold(IdMixin, Base):
    """Delta and trend settings for one biomarker, with their sources. Versioned like ranges (D-002):
    a change retires the row and adds a new one, and flags point at the row they used."""

    __tablename__ = "analysis_thresholds"
    __table_args__ = (
        CheckConstraint("delta_abs > 0 AND delta_pct > 0 AND delta_max_days > 0", name="delta_positive"),
        CheckConstraint("trend_slope_per_30_days > 0", name="trend_slope_positive"),
        CheckConstraint("trend_min_points >= 2 AND trend_window_n >= trend_min_points", name="trend_points"),
        CheckConstraint("trend_min_span_days > 0 AND trend_max_age_days >= trend_min_span_days", name="trend_days"),
        CheckConstraint("retired_at IS NULL OR retired_at >= valid_from", name="retired_after_valid"),
        Index("uq_analysis_thresholds_active", "biomarker_id", unique=True, postgresql_where=text("retired_at IS NULL")),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    delta_abs: Mapped[Decimal] = mapped_column(Numeric)  # canonical unit
    delta_pct: Mapped[Decimal] = mapped_column(Numeric)
    delta_rule: Mapped[DeltaRuleKind] = mapped_column(pg_enum(DeltaRuleKind, "delta_rule"))
    delta_max_days: Mapped[int] = mapped_column(Integer)
    trend_slope_per_30_days: Mapped[Decimal] = mapped_column(Numeric)  # canonical unit per 30 days
    trend_window_n: Mapped[int] = mapped_column(SmallInteger)
    trend_min_points: Mapped[int] = mapped_column(SmallInteger)
    trend_min_span_days: Mapped[int] = mapped_column(SmallInteger)
    trend_max_age_days: Mapped[int] = mapped_column(SmallInteger)
    delta_source: Mapped[str] = mapped_column(Text)
    trend_source: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class InsightRule(IdMixin, Base):
    """An interpretive comment rule: a JSON condition, never code (DESIGN §4, FR-INS-1).

    Versioned like ranges (D-002, D-111): a reviewed change retires the row and adds the next
    version under the same code, so comments already raised keep pointing at the rule they used.
    A rule is either expert-reviewed or checked against the published guidance it cites (D-143);
    the second kind never carries an expert reviewer."""

    __tablename__ = "insight_rules"
    __table_args__ = (
        # A rule is switched on only after it has been reviewed (FR-INS-3): by the domain expert, or
        # against the published guidance it cites (D-143). The two kinds never mix.
        CheckConstraint("NOT is_active OR (review_basis = 'expert' AND expert_reviewed_by IS NOT NULL"
                        " AND expert_reviewed_at IS NOT NULL) OR (review_basis = 'published_guidance'"
                        " AND guidance_checked_at IS NOT NULL)",
                        name="active_only_if_reviewed"),
        CheckConstraint("review_basis = 'expert' OR (expert_reviewed_by IS NULL AND expert_reviewed_at IS NULL)",
                        name="guidance_rule_has_no_expert"),
        CheckConstraint("review_basis = 'published_guidance' OR guidance_checked_at IS NULL",
                        name="expert_rule_has_no_guidance_check"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("retired_at IS NULL OR NOT is_active", name="retired_not_active"),
        UniqueConstraint("code", "version"),
        Index("uq_insight_rules_current", "code", unique=True, postgresql_where=text("retired_at IS NULL")),
    )

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    condition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    message: Mapped[str] = mapped_column(Text)
    source_reference: Mapped[str] = mapped_column(Text)
    expert_reviewed_by: Mapped[str | None] = mapped_column(Text)  # a role, never a name (D-033)
    expert_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_basis: Mapped[ReviewBasis] = mapped_column(pg_enum(ReviewBasis, "review_basis"),
                                                      server_default=ReviewBasis.EXPERT.value)
    guidance_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # replaced by the next version


class Insight(IdMixin, Base):
    """A comment raised on one report, with the results it looked at (FR-INS-2)."""

    __tablename__ = "insights"
    __table_args__ = (
        UniqueConstraint("report_id", "rule_id"),
        CheckConstraint("(status = 'acknowledged') = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
                        name="acknowledged_by_someone"),
        CheckConstraint("review_note IS NULL OR status = 'acknowledged'", name="note_on_review"),
    )

    report_id: Mapped[int] = mapped_column(ForeignKey("lab_reports.id"))  # indexed by the unique key
    rule_id: Mapped[int] = mapped_column(ForeignKey("insight_rules.id"), index=True)
    message: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[InsightStatus] = mapped_column(pg_enum(InsightStatus, "insight_status"),
                                                  server_default=InsightStatus.OPEN.value)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
