"""Data shapes passed between the ingestion steps. Nothing here touches the database."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from app.ingestion.reference_data import Conversion


class SetAsideKind(StrEnum):
    NEEDS_REVIEW = "needs_review"  # something is wrong; a person must look (quarantine)
    OUT_OF_SCOPE = "out_of_scope"  # a known test we don't cover (D-013)
    DUPLICATE = "duplicate"  # the report gives this result twice and the copies agree; kept once (D-037)


@dataclass(frozen=True)
class RawRecord:
    """One result exactly as it appeared in the file. Every field is kept as text."""

    source_row: int
    patient_ref: str
    sex: str
    dob: str
    age: str
    collected_at: str
    test_name: str
    value: str
    unit: str
    printed_range: str = ""
    layout_problem: str = ""  # set by the parser when the row's shape is wrong; the row is reviewed
    source_column: str = ""  # L2 only: the column the value came from, e.g. "ALT [U/L]"


@dataclass(frozen=True)
class AcceptedResult:
    raw: RawRecord
    patient_ref: str
    sex: str
    date_of_birth: date | None
    age_at_collection_years: int | None  # None: the report says only "Adult" (D-030)
    collected_at: datetime
    biomarker_code: str
    comparator: str
    value: Decimal  # in the canonical unit
    conversion: Conversion
    reported_value: Decimal  # the number as the lab printed it, before conversion (D-037)


@dataclass(frozen=True)
class SetAsideRecord:
    raw: RawRecord
    kind: SetAsideKind
    reason: str


@dataclass
class IngestionResult:
    layout: str = ""  # "L1" to "L4"; the upload record stores it (FR-ING-6)
    accepted: list[AcceptedResult] = field(default_factory=list)
    set_aside: list[SetAsideRecord] = field(default_factory=list)

    @property
    def quarantined(self) -> list[SetAsideRecord]:
        return [r for r in self.set_aside if r.kind is SetAsideKind.NEEDS_REVIEW]

    @property
    def out_of_scope(self) -> list[SetAsideRecord]:
        return [r for r in self.set_aside if r.kind is SetAsideKind.OUT_OF_SCOPE]

    @property
    def duplicates(self) -> list[SetAsideRecord]:
        return [r for r in self.set_aside if r.kind is SetAsideKind.DUPLICATE]
