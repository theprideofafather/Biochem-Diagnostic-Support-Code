"""Delta check: a change from the patient's previous result too large for normal day-to-day
variation (DESIGN §6 step 3, FR-DLT, the scientist's Stage 3 Part B, D-047).

Pure functions: thresholds come in as arguments, nothing touches the database (D-004).
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Point:
    """One stored result of a series: one patient, one biomarker, in the canonical unit."""

    value: Decimal
    comparator: str  # "=", "<" or ">"
    collected_at: datetime


@dataclass(frozen=True)
class DeltaRule:
    id: int  # the analysis_thresholds row, which holds the source
    abs_limit: Decimal  # flagged if the change is more than this...
    pct_limit: Decimal  # ...or more than this percentage of the previous value
    needs_both: bool  # enzymes, bilirubin and lipids need both, so small changes at low values pass (CLSI EP33)
    max_days: int  # an older previous result is not compared (FR-DLT-3)
    source: str


@dataclass(frozen=True)
class Finding:
    """A delta or trend that should raise a flag."""

    category: str  # "significant_change", "rising" or "falling"
    reason: str
    evidence: dict[str, Any]


def _shown(value: Decimal) -> str:
    return f"{value.normalize():f}"


def delta_check(previous: Point | None, current: Point, rule: DeltaRule, name: str, unit: str) -> Finding | None:
    """A Finding if the change from the previous result exceeds the rule, otherwise None. Both
    directions count (Stage 3, B2). A censored value ("<5") has no exact value to subtract, so it is
    never compared."""
    if previous is None or previous.comparator != "=" or current.comparator != "=":
        return None
    days = (current.collected_at - previous.collected_at).total_seconds() / 86400
    if not 0 < days <= rule.max_days:
        return None
    change = current.value - previous.value
    pct = abs(change) / previous.value * 100
    over_abs, over_pct = abs(change) > rule.abs_limit, pct > rule.pct_limit
    if not ((over_abs and over_pct) if rule.needs_both else (over_abs or over_pct)):
        return None

    verb = "rose" if change > 0 else "fell"
    joiner = "and" if rule.needs_both else "or"
    whole_days = int(days)
    span = f"{whole_days} day{'s' if whole_days != 1 else ''}" if whole_days else "the same day"
    reason = (f"{name} {verb} from {_shown(previous.value)} to {_shown(current.value)} {unit} "
              f"({'+' if change > 0 else '−'}{_shown(abs(change))} {unit}, {pct:.0f}%) in {span}; a change of more than "
              f"{_shown(rule.abs_limit)} {unit} {joiner} {_shown(rule.pct_limit)}% is significant.")
    evidence = {"previous_value": str(previous.value), "previous_collected_at": previous.collected_at.isoformat(),
                "value": str(current.value), "unit": unit, "change": str(change), "change_pct": f"{pct:.1f}",
                "days": round(days, 2), "abs_limit": str(rule.abs_limit), "pct_limit": str(rule.pct_limit),
                "needs_both": rule.needs_both, "max_days": rule.max_days, "threshold_id": rule.id,
                "source": rule.source}
    return Finding("significant_change", reason, evidence)
