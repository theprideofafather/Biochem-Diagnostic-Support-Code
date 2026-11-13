"""Reference data: biomarkers, the names labs use for them, accepted units, out-of-scope tests and
reference ranges. All of it lives here, not in code (AGENTS.md), and is seeded from backend/seeds."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, pg_enum


class Panel(StrEnum):
    LIVER = "liver"
    RENAL = "renal"
    ELECTROLYTES = "electrolytes"
    LIPIDS = "lipids"
    GLYCAEMIC = "glycaemic"
    RESPIRATORY = "respiratory"  # respiratory and infection markers (D-143)


class RangeSex(StrEnum):
    M = "M"
    F = "F"
    ANY = "any"


class Biomarker(IdMixin, Base):
    __tablename__ = "biomarkers"
    __table_args__ = (
        CheckConstraint("plausible_min < plausible_max", name="plausible_order"),
        CheckConstraint("canonical_places BETWEEN 0 AND 4", name="places_range"),
    )

    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    loinc_code: Mapped[str | None] = mapped_column(Text)  # filled once checked on loinc.org
    panel: Mapped[Panel] = mapped_column(pg_enum(Panel, "panel"))
    canonical_unit: Mapped[str] = mapped_column(Text)
    canonical_places: Mapped[int] = mapped_column(SmallInteger)  # D-023
    plausible_min: Mapped[Decimal] = mapped_column(Numeric)  # an error trap, not a clinical limit
    plausible_max: Mapped[Decimal] = mapped_column(Numeric)
    display_order: Mapped[int] = mapped_column(SmallInteger)


class BiomarkerAlias(IdMixin, Base):
    __tablename__ = "biomarker_aliases"
    __table_args__ = (CheckConstraint("alias = lower(alias)", name="alias_lower_case"),)

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    alias: Mapped[str] = mapped_column(Text, unique=True)  # stored as normalise_name gives it
    measured_as: Mapped[str] = mapped_column(Text, server_default="standard")  # D-011


class UnitConversion(IdMixin, Base):
    """The allow-list of accepted units (DESIGN §3). A unit with no row is quarantined."""

    __tablename__ = "unit_conversions"
    __table_args__ = (
        UniqueConstraint("biomarker_id", "measured_as", "from_unit"),
        # A positive multiplier keeps "<" and ">" pointing the same way after conversion.
        CheckConstraint("multiplier > 0", name="multiplier_positive"),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    measured_as: Mapped[str] = mapped_column(Text)
    from_unit: Mapped[str] = mapped_column(Text)
    multiplier: Mapped[Decimal] = mapped_column(Numeric)
    offset: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
    source: Mapped[str] = mapped_column(Text)


class CodedAnswer(IdMixin, Base):
    """One answer of a coded test (D-145), such as "MTB detected, rifampicin resistance detected"
    for GeneXpert, or "2+" for a sputum smear. A result stores its answer's rank as its value, so
    the ranges, flags and rules for numbers work on it unchanged; screens show the label."""

    __tablename__ = "coded_answers"
    __table_args__ = (
        UniqueConstraint("biomarker_id", "rank"),
        CheckConstraint("rank >= 1", name="rank_positive"),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    rank: Mapped[int] = mapped_column(SmallInteger)
    label: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)


class CodedAnswerName(IdMixin, Base):
    """A wording a lab prints for a coded answer, stored as normalise_answer gives it. It names the
    answer's rank, or the reason the result goes to review (an invalid GeneXpert run) (D-145)."""

    __tablename__ = "coded_answer_names"
    __table_args__ = (
        UniqueConstraint("biomarker_id", "wording"),
        CheckConstraint("(rank IS NULL) <> (review_reason IS NULL)", name="rank_or_review"),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    wording: Mapped[str] = mapped_column(Text)
    rank: Mapped[int | None] = mapped_column(SmallInteger)
    review_reason: Mapped[str | None] = mapped_column(Text)


class OutOfScopeTestName(IdMixin, Base):
    __tablename__ = "out_of_scope_test_names"
    __table_args__ = (CheckConstraint("name = lower(name)", name="name_lower_case"),)

    name: Mapped[str] = mapped_column(Text, unique=True)
    reason: Mapped[str] = mapped_column(Text)


class PrintedRangeCheck(IdMixin, Base):
    """A lab's printed range that shows a value is really another measurement (D-052): urea in mg/dL
    printed beside a range ending at 28 or less is probably BUN (Stage 3, A2)."""

    __tablename__ = "printed_range_checks"
    __table_args__ = (
        UniqueConstraint("biomarker_id", "measured_as", "from_unit"),
        CheckConstraint("max_printed_upper > 0", name="limit_positive"),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    measured_as: Mapped[str] = mapped_column(Text)
    from_unit: Mapped[str] = mapped_column(Text)
    max_printed_upper: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)


class ReferenceRange(IdMixin, Base):
    """One adult interval and critical limits per biomarker and sex, with its source. Rows are
    versioned, never overwritten: a change retires the old row and adds a new one (D-002)."""

    __tablename__ = "reference_ranges"
    __table_args__ = (
        CheckConstraint("age_min_years >= 0 AND age_min_years < age_max_years", name="age_order"),
        CheckConstraint("low IS NULL OR high IS NULL OR low < high", name="low_below_high"),
        CheckConstraint("critical_low IS NULL OR low IS NULL OR critical_low <= low", name="critical_low_order"),
        CheckConstraint("critical_high IS NULL OR high IS NULL OR high <= critical_high", name="critical_high_order"),
        # With one side of the interval open, the critical limits must still face the right way (R11-04).
        CheckConstraint("critical_low IS NULL OR critical_high IS NULL OR critical_low < critical_high",
                        name="critical_limits_order"),
        CheckConstraint("critical_low IS NULL OR high IS NULL OR critical_low < high", name="critical_low_below_high"),
        CheckConstraint("low IS NULL OR critical_high IS NULL OR low < critical_high", name="low_below_critical_high"),
        CheckConstraint(
            "num_nonnulls(low, high, critical_low, critical_high) > 0", name="has_a_limit"
        ),
        CheckConstraint("NOT high_is_cutoff OR high IS NOT NULL", name="cutoff_needs_high"),
        # The conventional unit's limits are the same limits as the guideline writes them, so each
        # exists exactly when the canonical one does (D-075).
        CheckConstraint(
            "CASE WHEN conventional_unit IS NULL"
            " THEN num_nonnulls(conventional_low, conventional_high, conventional_critical_low,"
            " conventional_critical_high) = 0"
            " ELSE (conventional_low IS NULL) = (low IS NULL) AND (conventional_high IS NULL) = (high IS NULL)"
            " AND (conventional_critical_low IS NULL) = (critical_low IS NULL)"
            " AND (conventional_critical_high IS NULL) = (critical_high IS NULL) END",
            name="conventional_limits_match"),
        CheckConstraint("retired_at IS NULL OR retired_at >= valid_from", name="retired_after_valid"),
        # Two active rows for the same group would make range selection ambiguous. Overlapping
        # but unequal age bands are refused by the service layer (DESIGN §3).
        Index(
            "uq_reference_ranges_active",
            "biomarker_id", "sex", "age_min_years", "age_max_years",
            unique=True,
            postgresql_where=text("retired_at IS NULL"),
        ),
    )

    biomarker_id: Mapped[int] = mapped_column(ForeignKey("biomarkers.id"), index=True)
    sex: Mapped[RangeSex] = mapped_column(pg_enum(RangeSex, "range_sex"))
    age_min_years: Mapped[int] = mapped_column(SmallInteger)  # inclusive
    age_max_years: Mapped[int] = mapped_column(SmallInteger)  # exclusive
    low: Mapped[Decimal | None] = mapped_column(Numeric)
    high: Mapped[Decimal | None] = mapped_column(Numeric)
    high_is_cutoff: Mapped[bool] = mapped_column(Boolean, server_default=false())  # D-034
    critical_low: Mapped[Decimal | None] = mapped_column(Numeric)
    critical_high: Mapped[Decimal | None] = mapped_column(Numeric)
    # The same limits in a conventional unit, as the guideline writes them (150 mg/dL, not 1.70
    # mmol/L): a result printed in that unit is compared as printed (D-075).
    conventional_unit: Mapped[str | None] = mapped_column(Text)
    conventional_low: Mapped[Decimal | None] = mapped_column(Numeric)
    conventional_high: Mapped[Decimal | None] = mapped_column(Numeric)
    conventional_critical_low: Mapped[Decimal | None] = mapped_column(Numeric)
    conventional_critical_high: Mapped[Decimal | None] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
