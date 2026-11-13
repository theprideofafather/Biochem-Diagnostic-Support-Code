"""Classifying stored results against the active reference ranges and raising range flags
(DESIGN §6 steps 1–2, FR-FLG). The rules themselves are pure functions in app/analysis/ranges.py;
this module only reads ranges from the database and writes the outcome (D-043)."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.ranges import CRITICAL, FLAGGED, Range, Result, classify
from app.ingestion.normalise import printed_number
from app.models import (
    Biomarker,
    CodedAnswer,
    Flag,
    FlagCategory,
    FlagType,
    ReferenceRange,
    Severity,
    TestResult,
    UnitConversion,
)
from app.services.reference import stored_conventional


def printed_unit(conversion: UnitConversion) -> str:
    """The unit the lab printed, when it measured the biomarker itself: a BUN result stored as
    urea is not urea in mg/dL, so it is never compared as printed (D-011, D-075)."""
    return conversion.from_unit if conversion.measured_as == "standard" else ""


def range_of(r: ReferenceRange) -> Range:
    """A stored range in the shape the classifier takes."""
    return Range(r.id, str(r.sex), r.age_min_years, r.age_max_years, r.low, r.high, r.high_is_cutoff,
                 r.critical_low, r.critical_high, r.source, stored_conventional(r))


def active_ranges(session: Session) -> dict[int, list[Range]]:
    """Every active range, by biomarker id, in the shape the classifier takes."""
    ranges: dict[int, list[Range]] = defaultdict(list)
    with session.no_autoflush:  # a pending result may have no status yet (Gemini review 13, R13-04)
        rows = session.scalars(select(ReferenceRange).where(ReferenceRange.retired_at.is_(None))).all()
    for r in rows:
        ranges[r.biomarker_id].append(range_of(r))
    return ranges


def classify_and_flag(session: Session, results: list[tuple[TestResult, str, int | None]],
                      ranges: dict[int, list[Range]]) -> None:
    """Set each result's range status and add a flag for each low, high or critical one. Each item
    is a result in the session with the patient's sex and age at collection. The status is set
    before the result is written (the column is NOT NULL); the flags after, as they need its id."""
    with session.no_autoflush:  # the pending results have no status yet, so they mustn't be written now
        biomarkers = {b.id: b for b in session.scalars(select(Biomarker))}
        conversions = {c.id: c for c in session.scalars(select(UnitConversion))}
        answers = {(a.biomarker_id, a.rank): a.label for a in session.scalars(select(CodedAnswer))}
    flagged = []
    for result, sex, age in results:
        biomarker = biomarkers[result.biomarker_id]
        classification = classify(
            Result(biomarker.name, biomarker.canonical_unit, result.value, str(result.comparator), sex, age,
                   printed_number(result.raw_value), printed_unit(conversions[result.conversion_id]),
                   answers.get((result.biomarker_id, int(result.value)))),
            ranges[result.biomarker_id])
        result.range_status = classification.status
        result.range_status_certain = classification.evidence["certain"]
        result.reference_range_id = classification.range.id if classification.range else None
        if classification.status in FLAGGED:
            flagged.append((result, classification))
    session.flush()
    for result, classification in flagged:
        session.add(Flag(
            result_id=result.id, flag_type=FlagType.RANGE, category=FlagCategory(classification.status.value),
            severity=Severity.CRITICAL if classification.status in CRITICAL else Severity.ABNORMAL,
            reason=classification.reason, evidence=classification.evidence,
            reference_range_id=classification.range.id,
        ))
