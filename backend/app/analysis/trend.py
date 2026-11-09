"""Trend check: a steady drift over several visits, even while every value is in range
(DESIGN §6 step 4, FR-TRD, the scientist's Stage 3 Part C, D-047).

Pure functions: thresholds come in as arguments, nothing touches the database (D-004).
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from app.analysis.delta import Finding, Point


@dataclass(frozen=True)
class TrendRule:
    id: int  # the analysis_thresholds row, which holds the source
    per_30_days: Decimal  # rising or falling if the fitted line changes more than this per 30 days
    window_n: int  # the most recent results the line is fitted through (5)
    min_points: int  # at least this many results (3)...
    min_span_days: int  # ...spread over at least this many days (14), so one admission's repeats don't count
    max_age_days: int  # results older than this, before the latest, are left out (730)
    source: str


def _slope_per_day(points: list[Point]) -> float:
    """Least-squares slope of value against time, in units per day."""
    start = points[0].collected_at
    xs = [(p.collected_at - start).total_seconds() / 86400 for p in points]
    ys = [float(p.value) for p in points]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    spread = sum((x - mean_x) ** 2 for x in xs)
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / spread


def trend_check(history: list[Point], rule: TrendRule, name: str, unit: str) -> Finding | None:
    """A Finding if the series up to and including its last point is rising or falling, otherwise
    None (stable, or too few results). `history` is in collection order and ends with the result
    being checked. Censored values ("<5") have no exact value and are left out of the fit."""
    # A censored result has no exact value on the line, so the line can't describe it: a recovery to
    # eGFR ">90" after 80, 70, 60 is not "falling" (Gemini review 16, R16-02).
    if not history or history[-1].comparator != "=":
        return None
    latest = history[-1].collected_at
    window = [p for p in history if p.comparator == "=" and p.collected_at >= latest - timedelta(days=rule.max_age_days)]
    window = window[-rule.window_n:]
    if len(window) < rule.min_points:
        return None
    span_days = (window[-1].collected_at - window[0].collected_at).total_seconds() / 86400
    if span_days < rule.min_span_days:
        return None
    per_30 = _slope_per_day(window) * 30
    if abs(per_30) <= float(rule.per_30_days):
        return None
    # The fitted line must also change by at least one month's limit across the window. Otherwise a
    # single printed step over two weeks (albumin 43, 43, 44 g/L) reads as "2.1 g/L a month": the
    # same short-burst problem the scientist's 14-day rule addresses (Stage 3, C2; D-052).
    if abs(per_30) / 30 * span_days < float(rule.per_30_days):
        return None

    direction = "rising" if per_30 > 0 else "falling"
    reason = (f"{name} has been {direction} by about {abs(per_30):.2g} {unit} per month over the last {len(window)} "
              f"results ({window[0].collected_at.date()} to {window[-1].collected_at.date()}); a trend of more than "
              f"{rule.per_30_days.normalize():f} {unit} per month is flagged. For information.")
    evidence = {"points": [{"value": str(p.value), "collected_at": p.collected_at.isoformat()} for p in window],
                "unit": unit, "change_per_30_days": round(per_30, 4), "limit_per_30_days": str(rule.per_30_days),
                "window_n": rule.window_n, "min_points": rule.min_points, "min_span_days": rule.min_span_days,
                "max_age_days": rule.max_age_days, "threshold_id": rule.id, "source": rule.source}
    return Finding(direction, reason, evidence)
