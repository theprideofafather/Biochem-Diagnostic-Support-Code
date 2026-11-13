"""Evaluation of the delta and trend checks on synthetic histories with planted changes (proposal
§9; pass mark "every planted change found", REQUIREMENTS §6; D-052, D-137). For every biomarker with
thresholds, it plants a sharp rise, a sharp fall, a steady upward drift and a steady downward drift, each sized at 1.5 times what
the scientist's threshold needs, and a stable series whose noise is well inside every threshold.
Every planted change must be found, and the stable series must raise nothing."""

import random
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.analysis.delta import DeltaRule, Point, delta_check
from app.analysis.trend import TrendRule, trend_check
from app.ingestion.reference_data import read_rows
from app.models import DeltaRuleKind
from app.services.analysis_settings import read_threshold_seeds
from app.services.reference import parse_range_rows
from tests.conftest import SEEDS_DIR

START = datetime(2025, 1, 6, 9, 0)


def _baseline(ranges, code) -> float:
    """A normal value for the biomarker, from the scientist's range for women (or both sexes)."""
    r = next(r for r in ranges if r.biomarker_code == code and str(r.sex) in ("F", "any"))
    if r.low is not None and r.high is not None:
        return float(r.low + r.high) / 2
    return float(r.high) * 0.75 if r.high is not None else float(r.low) * 1.3


@pytest.fixture(scope="module")
def cases(ref):
    ranges = parse_range_rows(read_rows(SEEDS_DIR / "reference_ranges.csv"), ref)
    built = []
    for n, s in enumerate(read_threshold_seeds(SEEDS_DIR, ref), start=1):
        places = ref.biomarkers[s.biomarker_code].places
        step = Decimal(1).scaleb(-places)
        built.append(dict(
            code=s.biomarker_code, base=_baseline(ranges, s.biomarker_code),
            to_value=lambda x, step=step: Decimal(str(x)).quantize(step, ROUND_HALF_UP),
            delta=DeltaRule(n, s.delta_abs, s.delta_pct, s.delta_rule is DeltaRuleKind.BOTH, s.delta_max_days, ""),
            trend=TrendRule(n, s.trend_slope_per_30_days, s.trend_window_n, s.trend_min_points,
                            s.trend_min_span_days, s.trend_max_age_days, ""),
        ))
    return built


def _series(case, values, gap_days):
    return [Point(case["to_value"](v), "=", START + timedelta(days=i * gap_days)) for i, v in enumerate(values)]


def test_every_planted_sharp_change_is_detected(cases):
    found = 0
    for case in cases:
        rule, base = case["delta"], case["base"]
        pct = float(rule.pct_limit) / 100
        rise = 1.5 * max(float(rule.abs_limit), pct * base)  # past both limits, so "either" and "both" agree
        fall = 1.5 * max(float(rule.abs_limit), pct / (1 - pct) * base)  # measured from the higher value
        gap = min(7, rule.max_days)
        for before, after in ((base, base + rise), (base + fall, base)):
            previous, current = _series(case, [before, after], gap)
            assert delta_check(previous, current, rule, case["code"], "u") is not None, (case["code"], before, after)
            found += 1
    assert found == 2 * len(cases) == 36


def test_every_planted_drift_is_detected(cases):
    found = 0
    for case in cases:
        rule, base = case["trend"], case["base"]
        per_30 = 1.5 * float(rule.per_30_days)
        for direction in (1, -1):
            # Five monthly results drifting at 1.5 times the limit. Starting high enough for a fall
            # to stay above zero.
            start = base + (0 if direction > 0 else 4 * per_30)
            points = _series(case, [start + direction * per_30 * i for i in range(5)], 30)
            finding = trend_check(points, rule, case["code"], "u")
            assert finding is not None and finding.category == ("rising" if direction > 0 else "falling"), case["code"]
            found += 1
    assert found == 2 * len(cases) == 36


def test_a_stable_series_raises_nothing(cases):
    rng = random.Random(2026)
    for case in cases:
        delta, trend, base = case["delta"], case["trend"], case["base"]
        # Noise well inside every limit: a quarter of the smallest of them.
        quiet = 0.25 * min(float(delta.abs_limit), float(delta.pct_limit) / 100 * base, float(trend.per_30_days))
        points = _series(case, [base + rng.uniform(-quiet, quiet) for _ in range(8)], min(7, delta.max_days))
        for i in range(1, len(points)):
            assert delta_check(points[i - 1], points[i], delta, case["code"], "u") is None, case["code"]
            assert trend_check(points[:i + 1], trend, case["code"], "u") is None, case["code"]
