"""Range selection and classification (DESIGN §6 steps 1–2, FR-RNG, FR-FLG).

Pure functions: ranges come in as arguments and nothing touches the database (D-004), so the
critical-value rules can be tested with many cases in milliseconds (NFR-4).
"""

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.ingestion.normalise import ADULT_AGE_YEARS, MAX_AGE_YEARS
from app.ingestion.reference_data import normalise_unit

ADULT_AGES = (ADULT_AGE_YEARS, MAX_AGE_YEARS + 1)  # inclusive start, exclusive end: what "Adult" may mean (D-030)


class Status(StrEnum):
    CRITICAL_LOW = "critical_low"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL_HIGH = "critical_high"
    NO_RANGE = "no_range"  # nothing to compare with; never shown as normal (D-001)


FLAGGED = frozenset({Status.CRITICAL_LOW, Status.LOW, Status.HIGH, Status.CRITICAL_HIGH})
CRITICAL = frozenset({Status.CRITICAL_LOW, Status.CRITICAL_HIGH})


@dataclass(frozen=True)
class ConventionalLimits:
    """The same range's limits in a conventional unit, as the guideline writes them: NCEP's 150 mg/dL
    for triglycerides, not its rounded 1.70 mmol/L. A result printed in that unit is compared with
    these, exactly as printed (D-075). Which limits exist matches the range's own."""

    unit: str
    low: Decimal | None
    high: Decimal | None
    critical_low: Decimal | None
    critical_high: Decimal | None


@dataclass(frozen=True)
class Range:
    id: int
    sex: str  # "M", "F" or "any"
    age_min: int  # inclusive
    age_max: int  # exclusive
    low: Decimal | None
    high: Decimal | None
    high_is_cutoff: bool  # the source writes "< high", so high itself is High (D-034)
    critical_low: Decimal | None
    critical_high: Decimal | None
    source: str
    conventional: ConventionalLimits | None = None

    def fits(self, sex: str) -> bool:
        return self.sex in (sex, "any")

    def describe_band(self) -> str:
        sex = {"M": "men", "F": "women", "any": "adults"}[self.sex]
        return f"{sex} {self.age_min}–{self.age_max - 1} years" if (self.age_min, self.age_max) != ADULT_AGES else sex


@dataclass(frozen=True)
class Classification:
    status: Status
    range: Range | None  # the row compared with; None for no_range without one
    reason: str  # plain language, shown with the flag (FR-FLG-3)
    evidence: dict[str, Any]


@dataclass(frozen=True)
class Result:
    """What the classifier needs to know about one stored result."""

    name: str  # the biomarker's name, e.g. "Potassium"
    unit: str  # canonical unit
    value: Decimal  # canonical value
    comparator: str  # "=", "<" or ">" (a censored value, e.g. "<5")
    sex: str
    age: int | None  # None when the report says only "Adult" (D-030)
    reported_value: Decimal | None = None  # the number as the lab printed it, before conversion
    reported_unit: str = ""
    answer: str | None = None  # a coded result's answer, e.g. "MTB detected" (D-145); its value is the rank


def select_range(ranges: list[Range], sex: str, age: int | None) -> Range | None:
    """The active range for this sex and age (FR-RNG-1). With the age unknown ("Adult", D-030), only
    a range covering every adult age can be used."""
    for_sex = [r for r in ranges if r.fits(sex)]
    if age is not None:
        return next((r for r in for_sex if r.age_min <= age < r.age_max), None)
    return next((r for r in for_sex if r.age_min <= ADULT_AGES[0] and r.age_max >= ADULT_AGES[1]), None)


def adult_bands(ranges: list[Range], sex: str) -> list[Range]:
    """Every adult band for this sex, youngest first, for the critical check when the age is
    unknown and no single range covers all adults (Gemini review 5, R5-02)."""
    return sorted((r for r in ranges if r.fits(sex) and r.age_min < ADULT_AGES[1] and r.age_max > ADULT_AGES[0]),
                  key=lambda r: r.age_min)


def _shown(value: Decimal, comparator: str = "=") -> str:
    return f"{'' if comparator == '=' else comparator}{value.normalize():f}"


def _evidence(result: Result, r: Range | None, certain: bool = True) -> dict[str, Any]:
    evidence: dict[str, Any] = {"value": str(result.value), "comparator": result.comparator, "unit": result.unit,
                                "sex": result.sex, "age": result.age, "certain": certain}
    if r is not None:
        evidence |= {"range_id": r.id, "band": r.describe_band(), "source": r.source, "high_is_cutoff": r.high_is_cutoff}
        evidence |= {name: None if limit is None else str(limit) for name, limit in (
            ("low", r.low), ("high", r.high), ("critical_low", r.critical_low), ("critical_high", r.critical_high))}
    return evidence


def _point_status(value: Decimal, r: Range) -> Status | None:
    """The status of an exact value, or None if the range has no interval and the value isn't
    critical (random glucose). On a reference limit is normal (B1), on a critical limit critical
    (B2), and with a cut-off the limit itself is High (B3, D-034)."""
    if r.critical_low is not None and value <= r.critical_low:
        return Status.CRITICAL_LOW
    if r.critical_high is not None and value >= r.critical_high:
        return Status.CRITICAL_HIGH
    if r.low is None and r.high is None:
        return None
    if r.low is not None and value < r.low:
        return Status.LOW
    if r.high is not None and (value > r.high or value == r.high and r.high_is_cutoff):
        return Status.HIGH
    return Status.NORMAL


def _near_bound(bound: Decimal, below: bool, r: Range) -> Status | None:
    """The status of the values next to a censored bound: just under it for "<", just over it for ">"."""
    if r.critical_low is not None and (bound <= r.critical_low if below else bound < r.critical_low):
        return Status.CRITICAL_LOW
    if r.critical_high is not None and (bound > r.critical_high if below else bound >= r.critical_high):
        return Status.CRITICAL_HIGH
    if r.low is None and r.high is None:
        return None
    if r.low is not None and (bound <= r.low if below else bound < r.low):
        return Status.LOW
    if r.high is not None and (bound > r.high if below else bound >= r.high):
        return Status.HIGH
    return Status.NORMAL


def _far_end(below: bool, r: Range) -> Status | None:
    """The status of the values furthest from the bound: near zero for "<", very large for ">"."""
    critical, limit, status = ((r.critical_low, r.low, Status.LOW) if below else (r.critical_high, r.high, Status.HIGH))
    if critical is not None and (not below or critical > 0):
        return Status.CRITICAL_LOW if below else Status.CRITICAL_HIGH
    if r.low is None and r.high is None:
        return None
    if limit is not None and (not below or limit > 0):
        return status
    return Status.NORMAL


SEVERITY = {Status.CRITICAL_LOW: 2, Status.CRITICAL_HIGH: 2, Status.LOW: 1, Status.HIGH: 1, Status.NORMAL: 0, None: 0}


def _status(value: Decimal, comparator: str, r: Range) -> tuple[Status | None, bool]:
    """The status, and whether it is certain. A censored value ("<15", ">90") stands for every value
    it allows: everything under the bound, or everything over it. If all of them get one status,
    that status is certain: eGFR "<15" is critical, ">60" normal (B7). If not, the value gets the
    most serious status it could have, so nothing critical is hidden: potassium "<4.0" could be
    under 2.5. As status rises steadily with the value, the possible statuses run from one end of
    the interval to the other, and the most serious is at one of the two ends (Gemini review 13,
    R13-01 and R13-02; D-045)."""
    if comparator == "=":
        return _point_status(value, r), True
    below = comparator == "<"
    far, near = _far_end(below, r), _near_bound(value, below, r)
    if far == near:
        return far, True
    return max((far, near), key=SEVERITY.__getitem__), False  # a tie keeps the far end: "may be lower still"


def _limit_words(status: Status, r: Range, unit: str) -> str:
    match status:
        case Status.CRITICAL_LOW:
            return f"at or below the critical low limit of {_shown(r.critical_low)} {unit}"
        case Status.CRITICAL_HIGH:
            return f"at or above the critical high limit of {_shown(r.critical_high)} {unit}"
        case Status.LOW:
            return f"below the lower reference limit of {_shown(r.low)} {unit}"
        case Status.HIGH if r.high_is_cutoff:
            return f"at or above the cut-off of {_shown(r.high)} {unit}"
        case Status.HIGH:
            return f"above the upper reference limit of {_shown(r.high)} {unit}"
    return "within the reference range"


def _reason(result: Result, status: Status, certain: bool, r: Range) -> str:
    if result.answer is not None:  # a coded result: its answer, never its rank (D-145)
        return f"{result.name}: {result.answer}. This is {'a critical' if status in CRITICAL else 'an abnormal'} finding."
    shown = f"{result.name} {_shown(result.value, result.comparator)} {result.unit}"
    band = f" (reference for {r.describe_band()})"
    if certain:
        return f"{shown} is {_limit_words(status, r, result.unit)}{band}."
    side = "below" if result.comparator == "<" else "above"
    # The scientist's wording for a value that could be critical (Stage 3, A3; CLSI AUTO15, RCPath 2017).
    ending = "Potential critical — verify immediately." if status in CRITICAL else "Flagged so a person can check."
    return (f"{shown}: the lab reports only that it is {side} {_shown(result.value)}, so it could be "
            f"{_limit_words(status, r, result.unit)}{band}. {ending}")


def compared_as_printed(r: Range, reported_unit: str) -> bool:
    """Whether a result printed in this unit is compared with the range's conventional limits."""
    return r.conventional is not None and normalise_unit(reported_unit) == normalise_unit(r.conventional.unit)


def _as_printed(result: Result, r: Range) -> tuple[Result, Range]:
    """The result and limits to compare. A result printed in the range's conventional unit is
    compared as printed with the limits in that unit. Converting it first can put it on the other
    side of a cut-off: 150 mg/dL triglycerides, borderline-high for NCEP, become 1.69 mmol/L, under
    the 1.70 cut-off; no rounding avoids that for every value (D-075). Otherwise, the canonical
    value and limits."""
    if result.reported_value is None or not compared_as_printed(r, result.reported_unit):
        return result, r
    c = r.conventional
    return (replace(result, value=result.reported_value, unit=c.unit),
            replace(r, low=c.low, high=c.high, critical_low=c.critical_low, critical_high=c.critical_high))


def classify(result: Result, ranges: list[Range]) -> Classification:
    """Classify one result against its biomarker's active ranges (DESIGN §6 step 2)."""
    r = select_range(ranges, result.sex, result.age)
    if r is not None:
        result, r = _as_printed(result, r)
        status, certain = _status(result.value, result.comparator, r)
        if status is None:  # critical limits only, e.g. random glucose (D-014, FR-FLG-4)
            return Classification(Status.NO_RANGE, r, f"{result.name} {_shown(result.value, result.comparator)} "
                                  f"{result.unit}: no reference range (random sample); not critical.",
                                  _evidence(result, r))
        return Classification(status, r, _reason(result, status, certain, r), _evidence(result, r, certain))

    # "Adult" with ranges split by age band: critical against any band is critical, naming the band
    # breached for certain over one breached only possibly, then by the widest margin past the limit,
    # then the youngest (D-032; Gemini review 14, R14-01). Otherwise there is no one range.
    bands = adult_bands(ranges, result.sex) if result.age is None else []
    critical = []
    for band in bands:
        compared, r = _as_printed(result, band)
        status, certain = _status(compared.value, compared.comparator, r)
        if status in CRITICAL:
            # Signed: how far the value lies past the limit. Negative for a censored value that only
            # might be past it, the less negative the closer the limit.
            past = r.critical_low - compared.value if status is Status.CRITICAL_LOW else compared.value - r.critical_high
            critical.append((not certain, -past, r.age_min, status, certain, compared, r))
    if critical:
        *_, status, certain, compared, r = min(critical, key=lambda c: c[:3])
        reason = _reason(compared, status, certain, r) + " The report gives no exact age, so every adult band was checked."
        return Classification(status, r, reason, _evidence(compared, r, certain))
    why = ("the report gives no exact age and the adult range is split by age" if bands
           else "no reference range is configured for this sex and age")
    return Classification(Status.NO_RANGE, None, f"{result.name} {_shown(result.value, result.comparator)} "
                          f"{result.unit}: not checked against a range; {why}.", _evidence(result, None))
