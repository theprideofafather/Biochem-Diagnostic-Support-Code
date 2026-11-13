"""What the clinical screens are sent (WIREFRAMES §2–4). Every flag and comment carries its reason
and source (AGENTS.md), and every comment the decision-support label (FR-INS-4)."""

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from app.analysis.ranges import Status
from app.models import (
    Comparator,
    FlagCategory,
    FlagStatus,
    FlagType,
    InsightStatus,
    ReviewBasis,
    Panel,
    Severity,
    Sex,
)
from app.schemas.common import DISCLAIMER, LabTime, Text


class BiomarkerOut(BaseModel):
    id: int
    code: str
    name: str
    panel: Panel
    canonical_unit: str
    display_order: int
    coded: bool = False  # reports a finding, such as "MTB detected", not a number (D-145)


class LimitsOut(BaseModel):
    unit: str
    low: Decimal | None
    high: Decimal | None
    critical_low: Decimal | None
    critical_high: Decimal | None


class RangeOut(BaseModel):
    """The reference-range row a result was compared with, and its clinical source."""

    id: int
    band: str  # e.g. "women", "men 18–49 years"
    low: Decimal | None
    high: Decimal | None
    high_is_cutoff: bool  # "< high": high itself is already high (D-034)
    critical_low: Decimal | None
    critical_high: Decimal | None
    source: str
    # Set when this result was compared as printed, with the range's limits in the printed unit
    # (D-075; Gemini review 31): the screens show these, not the canonical ones.
    as_printed: LimitsOut | None = None


class ConversionOut(BaseModel):
    """How the lab's value became the canonical one: canonical = raw × multiplier + offset."""

    from_unit: str
    measured_as: str  # e.g. "urea_nitrogen" for a BUN result stored as urea (D-011)
    multiplier: Decimal
    offset: Decimal
    source: str


class ResultOut(BaseModel):
    id: int
    report_id: int
    collected_at: LabTime
    biomarker: BiomarkerOut
    value: Decimal  # canonical unit
    comparator: Comparator  # "<" or ">" for a censored value such as "<5"
    unit: str
    raw_name: str  # exactly as in the file
    raw_value: str
    raw_unit: str
    conversion: ConversionOut
    printed_range_text: str | None  # the lab's own range, for comparison only (Q8)
    range_status: Status
    range_status_certain: bool  # False: a censored value given the worst status it could have (D-045)
    range_used: RangeOut | None  # None: no range applied ("no reference range")
    answer: str | None = None  # a coded result's answer (D-145); then value is only its rank


class FlagOut(BaseModel):
    id: int
    flag_type: FlagType
    category: FlagCategory
    severity: Severity
    reason: str
    evidence: dict[str, Any]
    source: str  # the range's or threshold's clinical source
    status: FlagStatus
    reviewed_by: int | None
    reviewed_by_name: str | None  # the account's full name, so others see who acknowledged it
    reviewed_at: LabTime | None
    review_note: str | None
    created_at: LabTime
    result_id: int
    report_id: int
    patient_id: int
    patient_ref: str
    biomarker_code: str
    biomarker_name: str
    value: Decimal
    comparator: Comparator
    unit: str
    answer: str | None = None  # a coded result's answer (D-145); then value is only its rank
    collected_at: LabTime


class InsightOut(BaseModel):
    id: int
    rule_code: str
    rule_name: str
    message: str
    evidence: dict[str, Any]
    source: str
    review_basis: ReviewBasis  # expert-reviewed, or checked against published guidance (D-143)
    disclaimer: str = DISCLAIMER
    status: InsightStatus
    reviewed_by: int | None
    reviewed_by_name: str | None  # the account's full name, so others see who acknowledged it
    reviewed_at: LabTime | None
    review_note: str | None
    created_at: LabTime
    report_id: int
    patient_id: int
    patient_ref: str
    collected_at: LabTime


class PatientOut(BaseModel):
    id: int
    anon_ref: str
    sex: Sex
    date_of_birth: date | None
    age_at_last_report: int | None  # None if the reports say only "Adult"
    last_collected_at: LabTime | None
    report_count: int
    open_flag_count: int


class ReportListItem(BaseModel):
    id: int
    collected_at: LabTime
    age_at_collection_years: int | None
    source_report_ref: str | None
    upload_id: int
    filename: str
    layout: str | None
    result_count: int
    flag_count: int
    open_flag_count: int


class PatientSummary(BaseModel):
    """The patient overview: latest value per test, and everything still open (FR-DSH-3)."""

    patient: PatientOut
    latest_results: list[ResultOut]
    open_flags: list[FlagOut]
    open_insights: list[InsightOut]


class SeriesPoint(BaseModel):
    result: ResultOut
    flags: list[FlagOut]


class Series(BaseModel):
    """One test over time, for the chart (FR-DSH-4). Each point carries the range that applied to
    it, so a later change of range never redraws older points (D-002)."""

    patient_id: int
    biomarker: BiomarkerOut
    points: list[SeriesPoint]


class ReportDetail(BaseModel):
    id: int
    patient: PatientOut
    collected_at: LabTime
    age_at_collection_years: int | None
    source_report_ref: str | None
    upload_id: int
    filename: str
    layout: str | None
    results: list[ResultOut]
    flags: list[FlagOut]
    insights: list[InsightOut]


class AcknowledgeRequest(BaseModel):
    note: Text | None = Field(default=None, max_length=2000)


class InsightRuleOut(BaseModel):
    code: str
    name: str
    condition: dict[str, Any]
    message: str
    source_reference: str
    expert_reviewed_by: str | None
    expert_reviewed_at: LabTime | None
    review_basis: ReviewBasis
    guidance_checked_at: LabTime | None
    is_active: bool
    version: int
    retired_at: LabTime | None
