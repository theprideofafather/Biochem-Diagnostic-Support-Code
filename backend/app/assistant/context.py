"""What the AI assistant is told about one patient (D-144): sex, age, every result with its status
and the range it was compared with, the change and trend flags, and the rule-based comments.

Nothing that identifies the patient is included: no name (the system holds none), no reference,
no date of birth, and no calendar dates; reports are counted in days from the first one shown. Test
names are the system's own, never the raw text from the file, so nothing a file says can reach the
model as an instruction. Pure functions (D-004)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.analysis.ranges import Status
from app.models import ReviewBasis, Sex

MAX_REPORTS = 10  # the newest ones: enough for trends, and keeps the request small
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

STATUS_TEXT = {
    Status.CRITICAL_LOW: "critically low", Status.LOW: "low", Status.NORMAL: "within range",
    Status.HIGH: "high", Status.CRITICAL_HIGH: "critically high", Status.NO_RANGE: "no reference range",
}


@dataclass(frozen=True)
class RangeFact:
    low: Decimal | None
    high: Decimal | None
    high_is_cutoff: bool  # "< high": high itself is already high (D-034)
    critical_low: Decimal | None
    critical_high: Decimal | None


@dataclass(frozen=True)
class ResultFact:
    collected_on: date  # in the lab's time zone
    test: str  # the system's name for the test
    value: Decimal
    comparator: str  # "=", "<" or ">"
    unit: str
    status: Status
    status_certain: bool
    range_used: RangeFact | None
    answer: str | None = None  # a coded result's answer (D-145); its value is only the rank


@dataclass(frozen=True)
class NoteFact:
    """A change or trend flag, or a rule-based comment, with the day of its report."""

    collected_on: date
    text: str


def _number(value: Decimal) -> str:
    """As stored, without an exponent: 41, 5.0, 0.25."""
    return format(value, "f")


def range_text(r: RangeFact, unit: str) -> str:
    parts = []
    if r.low is not None and r.high is not None:
        cutoff = " (the upper limit itself is high)" if r.high_is_cutoff else ""
        parts.append(f"reference {_number(r.low)} to {_number(r.high)} {unit}{cutoff}")
    elif r.high is not None:
        parts.append(f"reference {'below' if r.high_is_cutoff else 'up to'} {_number(r.high)} {unit}")
    elif r.low is not None:
        parts.append(f"reference from {_number(r.low)} {unit}")
    if r.critical_low is not None:
        parts.append(f"critical below {_number(r.critical_low)}")
    if r.critical_high is not None:
        parts.append(f"critical above {_number(r.critical_high)}")
    return "; ".join(parts)


def relative_dates(text: str, first: date) -> str:
    """A trend flag's reason names its dates (2026-05-12 to 2026-09-29); they become days from the
    first report shown, so no calendar date is sent."""
    def day(match: re.Match) -> str:
        try:
            return f"day {(date(*map(int, match.groups())) - first).days}"
        except ValueError:  # not a real date: left as it was
            return match.group(0)
    return ISO_DATE.sub(day, text)


CODED_STATUS_TEXT = {Status.NORMAL: "normal", Status.HIGH: "abnormal", Status.CRITICAL_HIGH: "critical"}


def _result_line(r: ResultFact) -> str:
    if r.answer is not None:  # a coded result: its answer and how it was classed, never its rank (D-145)
        return f"- {r.test}: {r.answer} ({CODED_STATUS_TEXT.get(r.status, STATUS_TEXT[r.status])})"
    value = f"{'' if r.comparator == '=' else r.comparator}{_number(r.value)} {r.unit}"
    status = STATUS_TEXT[r.status]
    if not r.status_certain:
        status = f"possibly {status} (the lab reported only a bound)"
    line = f"- {r.test}: {value}, {status}"
    if r.range_used is not None:
        line += f" ({range_text(r.range_used, r.unit)})"
    return line


def build_context(sex: Sex, age: int | None, results: Sequence[ResultFact], flags: Sequence[NoteFact],
                  comments: Sequence[NoteFact]) -> str:
    """The text sent before the first question. Results must be in collection order."""
    days = sorted({r.collected_on for r in results})
    if not days:
        raise ValueError("A patient with no results has nothing to send")
    shown = days[-MAX_REPORTS:]
    first = shown[0]
    sex_text = {Sex.F: "female", Sex.M: "male"}[sex]
    lines = [f"Patient: {sex_text}, " + (f"{age} years old at the latest report." if age is not None
                                         else "adult (age not given).")]
    newest = f" (the newest {MAX_REPORTS} of {len(days)})" if len(days) > len(shown) else ""
    lines.append(f"Reports: {len(shown)}{newest}. Days are counted from the first report shown (day 0).")
    for day in shown:
        lines += ["", f"Day {(day - first).days}:"]
        lines += [_result_line(r) for r in results if r.collected_on == day]
    for title, notes in (("Changes and trends the system flagged:", flags),
                         ("Comments raised by the system's rules:", comments)):
        kept = [n for n in notes if n.collected_on >= first]
        if kept:
            lines += ["", title]
            lines += [f"- Day {(n.collected_on - first).days}: {relative_dates(n.text, first)}" for n in kept]
    return "\n".join(lines)


def comment_text(rule_name: str, message: str, basis: ReviewBasis) -> str:
    checked = "expert-reviewed rule" if basis is ReviewBasis.EXPERT else "rule checked against published guidance"
    return f"{rule_name}. {message} ({checked})"
