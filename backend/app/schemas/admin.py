"""What the admin screens send and receive (WIREFRAMES §7). Every add form needs a source."""

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.normalise import ADULT_AGE_YEARS, MAX_AGE_YEARS
from app.models import DeltaRuleKind, RangeSex, Role
from app.schemas.common import LabTime, Text


class UserAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role
    is_active: bool
    created_at: LabTime


class UserCreate(BaseModel):
    email: Text = Field(max_length=320)
    full_name: Text = Field(max_length=200)
    role: Role
    password: Text = Field(max_length=1024)


class UserUpdate(BaseModel):
    """Only the fields given are changed. The email only while the account is unused (D-139)."""

    full_name: Text | None = Field(default=None, max_length=200)
    email: Text | None = Field(default=None, max_length=320)
    role: Role | None = None
    is_active: bool | None = None
    password: Text | None = Field(default=None, max_length=1024)


class RangeIn(BaseModel):
    """One adult range. Ages: the first year included and the first year after; the default is
    every adult."""

    biomarker_code: Text = Field(max_length=20)
    sex: RangeSex
    age_min_years: int = ADULT_AGE_YEARS
    age_max_years: int = MAX_AGE_YEARS + 1
    low: Decimal | None = None
    high: Decimal | None = None
    high_is_cutoff: bool = False
    critical_low: Decimal | None = None
    critical_high: Decimal | None = None
    # The same limits as the guideline writes them in a conventional unit, e.g. mg/dL (D-075).
    conventional_unit: Text | None = Field(default=None, max_length=20)
    conventional_low: Decimal | None = None
    conventional_high: Decimal | None = None
    conventional_critical_low: Decimal | None = None
    conventional_critical_high: Decimal | None = None
    source: Text = Field(max_length=2000)

    def as_row(self) -> dict[str, str]:
        """The shape of a line in reference_ranges.csv, so the same checks apply (D-056)."""
        def text(value) -> str:
            return "" if value is None else str(value)
        return {"biomarker_code": self.biomarker_code, "sex": self.sex.value, "age_min_years": str(self.age_min_years),
                "age_max_years": str(self.age_max_years), "low": text(self.low), "high": text(self.high),
                "high_is_cutoff": "true" if self.high_is_cutoff else "false", "critical_low": text(self.critical_low),
                "critical_high": text(self.critical_high), "conventional_unit": text(self.conventional_unit),
                "conventional_low": text(self.conventional_low), "conventional_high": text(self.conventional_high),
                "conventional_critical_low": text(self.conventional_critical_low),
                "conventional_critical_high": text(self.conventional_critical_high), "source": self.source.strip()}


class RangeChange(BaseModel):
    """Add these ranges and retire those they replace, as one change (D-002, D-056)."""

    ranges: list[RangeIn] = Field(max_length=20)
    replaces: list[int] = Field(default=[], max_length=20)


class RangeAdminOut(BaseModel):
    id: int
    biomarker_code: str
    sex: RangeSex
    age_min_years: int
    age_max_years: int
    low: Decimal | None
    high: Decimal | None
    high_is_cutoff: bool
    critical_low: Decimal | None
    critical_high: Decimal | None
    conventional_unit: str | None
    conventional_low: Decimal | None
    conventional_high: Decimal | None
    conventional_critical_low: Decimal | None
    conventional_critical_high: Decimal | None
    source: str
    valid_from: LabTime
    retired_at: LabTime | None
    created_by: int


class ThresholdIn(BaseModel):
    biomarker_code: Text = Field(max_length=20)
    delta_abs: Decimal
    delta_pct: Decimal
    delta_rule: DeltaRuleKind
    delta_max_days: int
    trend_slope_per_30_days: Decimal
    trend_window_n: int
    trend_min_points: int
    trend_min_span_days: int
    trend_max_age_days: int
    delta_source: Text = Field(max_length=2000)
    trend_source: Text = Field(max_length=2000)

    def as_row(self) -> dict[str, str]:
        """The shape of a line in analysis_thresholds.csv, so the same checks apply (D-056)."""
        row = {name: str(value) for name, value in self.model_dump(mode="json").items()}
        return row | {"delta_source": self.delta_source.strip(), "trend_source": self.trend_source.strip()}


class ThresholdOut(BaseModel):
    id: int
    biomarker_code: str
    delta_abs: Decimal
    delta_pct: Decimal
    delta_rule: DeltaRuleKind
    delta_max_days: int
    trend_slope_per_30_days: Decimal
    trend_window_n: int
    trend_min_points: int
    trend_min_span_days: int
    trend_max_age_days: int
    delta_source: str
    trend_source: str
    valid_from: LabTime
    retired_at: LabTime | None
    created_by: int


class AliasIn(BaseModel):
    alias: Text = Field(max_length=200)
    measured_as: Text = Field(default="standard", max_length=50)  # e.g. "urea_nitrogen" for BUN (D-011)


class AliasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    biomarker_id: int
    alias: str
    measured_as: str


class AuditOut(BaseModel):
    id: int
    at: LabTime
    user_id: int
    user_email: str
    action: str
    entity_type: str
    entity_id: int | None
    patient_ref: str | None  # the patient behind the record, if any (anonymised reference)
    details: dict[str, Any]
