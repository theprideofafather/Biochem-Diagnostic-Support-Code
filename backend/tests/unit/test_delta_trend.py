"""Delta and trend checks against the scientist's Stage 3 thresholds (D-047, D-052)."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.analysis.delta import DeltaRule, Point, delta_check
from app.analysis.trend import TrendRule, trend_check
from app.models import DeltaRuleKind
from app.services.analysis_settings import read_threshold_seeds
from tests.conftest import SEEDS_DIR

START = datetime(2026, 1, 5, 9, 0)


@pytest.fixture(scope="module")
def rules(ref):
    return {s.biomarker_code: (
        DeltaRule(n, s.delta_abs, s.delta_pct, s.delta_rule is DeltaRuleKind.BOTH, s.delta_max_days, s.delta_source),
        TrendRule(n, s.trend_slope_per_30_days, s.trend_window_n, s.trend_min_points, s.trend_min_span_days,
                  s.trend_max_age_days, s.trend_source))
        for n, s in enumerate(read_threshold_seeds(SEEDS_DIR, ref), start=1)}


def _point(value, days=0, comparator="="):
    return Point(Decimal(value), comparator, START + timedelta(days=days))


def _delta(rules, code, before, after, days=7, comparators=("=", "=")):
    return delta_check(_point(before, 0, comparators[0]), _point(after, days, comparators[1]), rules[code][0], code, "u")


@pytest.mark.parametrize(("code", "before", "after", "flagged"), [
    # Either limit (electrolytes, renal, albumin, glucose, HbA1c): potassium 0.8 mmol/L or 20%.
    ("K", "4.1", "5.0", True),  # +0.9 mmol/L
    ("K", "4.1", "4.8", False),  # +0.7, 17%
    ("K", "2.0", "2.5", True),  # +0.5 but 25%
    ("NA", "140", "146", True),  # +6 > 5
    ("CREA", "110", "137", True),  # +27 (25%): KDIGO's 26.5 µmol/L rise
    ("CREA", "110", "136", False),  # +26 and 24%: neither limit passed
    ("CREA", "80", "106", True),  # +26 is not past 26, but 33% is past 25% (either)
    ("EGFR", "70", "50", True),  # a fall counts too (B2)
    # Both limits (enzymes, bilirubin, lipids), so small changes at low values pass (B1).
    ("ALT", "8", "12", False),  # +50% but only 4 U/L
    ("ALT", "100", "125", False),  # +25 U/L but only 25%
    ("ALT", "40", "70", True),  # +30 U/L and 75%
    ("TG", "1.20", "2.00", True),  # +0.80 and 67%
])
def test_delta_uses_the_scientists_limits(rules, code, before, after, flagged):
    assert (_delta(rules, code, before, after) is not None) is flagged


def test_a_flagged_change_explains_itself(rules):
    finding = _delta(rules, "K", "4.1", "5.0", days=9)

    assert finding.category == "significant_change"
    assert finding.reason == ("K rose from 4.1 to 5 u (+0.9 u, 22%) in 9 days; a change of more than 0.8 u or 20% "
                              "is significant.")
    assert "CLSI EP33" in finding.evidence["source"]


@pytest.mark.parametrize(("days", "comparators"), [
    (15, ("=", "=")),  # potassium is compared only within 14 days (FR-DLT-3)
    (0, ("=", "=")),  # the same moment is not a later result
    (7, ("<", "=")),  # a censored value has no exact value to subtract
    (7, ("=", ">")),
])
def test_no_delta_when_the_results_cant_be_compared(rules, days, comparators):
    assert _delta(rules, "K", "3.0", "6.0", days=days, comparators=comparators) is None


def _trend(rules, code, values, gap_days=30, comparators=None):
    points = [_point(v, i * gap_days, (comparators or "=" * len(values))[i]) for i, v in enumerate(values)]
    return trend_check(points, rules[code][1], code, "u")


def test_a_steady_rise_in_range_is_a_trend(rules):
    # Creatinine +10 µmol/L a month, all still normal: the limit is 5 a month (Stage 3, C).
    finding = _trend(rules, "CREA", ["70", "80", "90", "100", "105"])

    assert (finding.category, round(finding.evidence["change_per_30_days"], 1)) == ("rising", 9.0)
    assert finding.reason.endswith("For information.")


def test_a_falling_trend(rules):
    assert _trend(rules, "EGFR", ["80", "77", "75", "72"]).category == "falling"  # about -2.6 a month


@pytest.mark.parametrize(("values", "gap_days"), [
    (["80", "82", "79", "81", "80"], 30),  # noise around 80
    (["80", "120"], 30),  # two results are a delta, not a trend (C2)
    (["80", "100", "120"], 2),  # three repeats in four days are one admission (C2: 14 days)
])
def test_no_trend(rules, values, gap_days):
    assert _trend(rules, "CREA", values, gap_days) is None


def test_only_the_last_five_results_count(rules):
    # Falling, then rising over the last five: the trend is the recent one (C1).
    assert _trend(rules, "CREA", ["150", "120", "90", "70", "80", "90", "100", "110"]).category == "rising"


def test_results_older_than_two_years_are_left_out(rules):
    # One result 3 years back would make a rise; within 730 days there are only two (C3).
    points = [_point("60", 0), _point("100", 1100), _point("101", 1130)]
    assert trend_check(points, rules["CREA"][1], "CREA", "u") is None


def test_censored_values_are_left_out_of_the_fit(rules):
    assert _trend(rules, "CREA", ["70", "80", "90"], comparators="<==") is None  # two exact values only


@pytest.mark.parametrize(("values", "trending"), [
    (["43", "43", "44"], False),  # one printed step in two weeks: "2.1 a month", but only 1 g/L of change
    (["43", "45", "47"], True),  # 4 g/L in two weeks is past the 1.5 monthly limit in real change too
])
def test_a_trend_needs_a_months_worth_of_real_change(rules, values, trending):
    # D-052: the fitted change across the window must reach one month's limit.
    assert (_trend(rules, "ALB", values, gap_days=7) is not None) is trending


def test_no_trend_is_attached_to_a_censored_result(rules):
    # eGFR 80, 70, 60, then ">90": the patient recovered; "falling" would be wrong (Gemini review 16, R16-02).
    points = [_point("80", 0), _point("70", 14), _point("60", 31), _point("90", 61, ">")]
    assert trend_check(points, rules["EGFR"][1], "EGFR", "u") is None


def test_a_trend_exactly_on_the_guard_is_found(rules):
    # 80, 82, 85 over 14 days: the fitted change is exactly 5, the creatinine limit (R16-04).
    points = [_point("80", 0), _point("82", 7), _point("85", 14)]
    assert trend_check(points, rules["CREA"][1], "CREA", "u").category == "rising"
