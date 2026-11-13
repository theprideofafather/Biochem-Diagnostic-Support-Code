"""Interpretive comments: expert-reviewed rules over a report's result statuses and values
(DESIGN §4 and §6 step 6, FR-INS, the scientist's Stage 3 Part D, D-047).

A rule's condition is JSON read by this small evaluator; nothing is ever executed, so the
database can't run code. Pure functions (D-004).

Condition grammar:
  {"all": [c, ...]} / {"any": [c, ...]}  — every / at least one sub-condition
  {"biomarker": "ALT", "status_in": ["high", "critical_high"]}
  {"biomarker": "GLU_F", "value_at_least": "6.1", "value_below": "7.0"}  — either bound may be left out
  {"biomarker": "CRP", "value_above": "100"}, {"biomarker": "CRP", "value_at_least": "20", "value_at_most": "100"}
      — a lower bound is value_at_least (≥) or value_above (>), an upper one value_below (<) or value_at_most (≤)
  {"biomarker": "LDL", "present": true}
A test missing from the report never meets a condition on it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from app.analysis.ranges import Status
from app.ingestion.reference_data import Biomarker

LOWER_BOUNDS = ("value_at_least", "value_above")
UPPER_BOUNDS = ("value_below", "value_at_most")
LEAF_KEYS = {"biomarker", "status_in", *LOWER_BOUNDS, *UPPER_BOUNDS, "present"}
NO_INSIGHTS = {"GLU_R"}  # random glucose gets no insight rules (D-014)


@dataclass(frozen=True)
class Fact:
    """What a rule may know about one result on the report."""

    status: str
    value: Decimal
    comparator: str
    unit: str
    certain: bool = True  # False for a censored value's worst-case status (D-045)


def validate_condition(condition: Any, biomarkers: Mapping[str, Biomarker]) -> list[str]:
    """Every biomarker code the condition names. Raises ValueError if it isn't well formed, or if
    a bound could never be met by a stored result."""
    if not isinstance(condition, dict) or not condition:
        raise ValueError(f"A condition must be an object, got {condition!r}")
    for combinator in ("all", "any"):
        if combinator in condition:
            parts = condition[combinator]
            if set(condition) != {combinator} or not isinstance(parts, list) or not parts:
                raise ValueError(f"'{combinator}' takes a non-empty list and nothing else: {condition!r}")
            return [code for part in parts for code in validate_condition(part, biomarkers)]
    if not set(condition) <= LEAF_KEYS or "biomarker" not in condition or len(condition) < 2:
        raise ValueError(f"Unknown or incomplete condition: {condition!r}")
    code = condition["biomarker"]
    if code not in biomarkers:
        raise ValueError(f"Unknown biomarker {code!r}")
    if code in NO_INSIGHTS:
        raise ValueError(f"{code} gets no insight rules (D-014)")
    if "status_in" in condition:
        statuses = condition["status_in"]
        if not statuses or not set(statuses) <= {s.value for s in Status}:
            raise ValueError(f"Unknown status in {statuses!r}")
    for bounds in (LOWER_BOUNDS, UPPER_BOUNDS):
        if all(b in condition for b in bounds):
            raise ValueError(f"Use one of {' or '.join(bounds)}, not both: {condition!r}")
    for bound in (*LOWER_BOUNDS, *UPPER_BOUNDS):
        if bound in condition:
            # Text, so a cut-off is exact: JSON 6.1 is a float (Gemini review 16, R16-05).
            if not isinstance(condition[bound], str):
                raise ValueError(f"{bound} must be a number written as text, got {condition[bound]!r}")
            try:
                limit = Decimal(condition[bound])
            except InvalidOperation:
                limit = None
            # "NaN" and "Infinity" parse, then fail when compared (Gemini review 17, R17-02).
            if limit is None or not limit.is_finite():
                raise ValueError(f"{bound} must be a number written as text, got {condition[bound]!r}")
            # A value outside the plausible limits is quarantined (FR-NRM-4), so such a bound would
            # never be met; it is a typing error in the rule.
            low, high = biomarkers[code].plausible_min, biomarkers[code].plausible_max
            if (limit > high or limit < low or bound == "value_below" and limit == low
                    or bound == "value_above" and limit == high):
                raise ValueError(f"{bound} {limit} is outside {code}'s plausible limits ({low} to {high})")
    lower = next((b for b in LOWER_BOUNDS if b in condition), None)
    upper = next((b for b in UPPER_BOUNDS if b in condition), None)
    if lower and upper and Decimal(condition[lower]) >= Decimal(condition[upper]):
        raise ValueError(f"{lower} must be below its {upper}: {condition!r}")
    if "present" in condition and condition["present"] is not True:
        raise ValueError("'present' can only be true")
    return [code]


def _value_meets(fact: Fact, bounds: dict[str, Decimal]) -> bool:
    """True only if every value the result allows meets the bounds (D-045): ">7.5" is at least 7.0,
    but "<7.5" may not be; "<6.9" is below 7.0, but ">6.9" may not be; ">100" is above 100, "100" is not."""
    value, comparator = fact.value, fact.comparator
    if (limit := bounds.get("value_at_least")) is not None and (comparator == "<" or value < limit):
        return False
    if (limit := bounds.get("value_above")) is not None and (
            comparator == "<" or value < limit or value == limit and comparator == "="):
        return False
    if (limit := bounds.get("value_below")) is not None and (
            comparator == ">" or value > limit or value == limit and comparator == "="):
        return False
    if (limit := bounds.get("value_at_most")) is not None and (comparator == ">" or value > limit):
        return False
    return True


def matches(condition: dict[str, Any], facts: dict[str, Fact]) -> bool:
    if "all" in condition:
        return all(matches(part, facts) for part in condition["all"])
    if "any" in condition:
        return any(matches(part, facts) for part in condition["any"])
    fact = facts.get(condition["biomarker"])
    if fact is None:
        return False
    # A worst-case status is a reason to look, not a finding: "<60" eGFR is not known to be at or
    # below 15, so no comment says it is (Gemini review 16, R16-01; D-053).
    if "status_in" in condition and (not fact.certain or fact.status not in condition["status_in"]):
        return False
    return _value_meets(fact, {b: Decimal(condition[b]) for b in (*LOWER_BOUNDS, *UPPER_BOUNDS) if b in condition})


def evidence_for(condition: dict[str, Any], facts: dict[str, Fact]) -> dict[str, Any]:
    """The results a rule looked at, as stored with the insight (FR-INS-2)."""
    return {code: {"status": facts[code].status, "value": str(facts[code].value),
                   "comparator": facts[code].comparator, "unit": facts[code].unit}
            for code in dict.fromkeys(_codes(condition)) if code in facts}


def _codes(condition: dict[str, Any]) -> list[str]:
    for combinator in ("all", "any"):
        if combinator in condition:
            return [code for part in condition[combinator] for code in _codes(part)]
    return [condition["biomarker"]]
