"""What the AI assistant is told about a patient (D-144): everything clinical, nothing identifying."""

from datetime import date
from decimal import Decimal

import pytest

from app.analysis.ranges import Status
from app.assistant.context import MAX_REPORTS, NoteFact, RangeFact, ResultFact, build_context, comment_text, relative_dates
from app.models import ReviewBasis, Sex

CRP_RANGE = RangeFact(None, Decimal("5.0"), True, None, None)
K_RANGE = RangeFact(Decimal("3.5"), Decimal("5.1"), False, Decimal("2.5"), Decimal("6.5"))


def _result(day: date, test="Potassium", value="4.0", status=Status.NORMAL, comparator="=", certain=True,
            unit="mmol/L", rng=K_RANGE):
    return ResultFact(day, test, Decimal(value), comparator, unit, status, certain, rng)


def test_results_are_grouped_by_day_counted_from_the_first_report():
    text = build_context(Sex.M, 52, [
        _result(date(2026, 5, 12)),
        _result(date(2026, 6, 16), value="6.8", status=Status.CRITICAL_HIGH),
        _result(date(2026, 6, 16), test="C-reactive protein", value="54.0", status=Status.HIGH, unit="mg/L", rng=CRP_RANGE),
    ], [], [])

    assert text.splitlines() == [
        "Patient: male, 52 years old at the latest report.",
        "Reports: 2. Days are counted from the first report shown (day 0).",
        "",
        "Day 0:",
        "- Potassium: 4.0 mmol/L, within range (reference 3.5 to 5.1 mmol/L; critical below 2.5; critical above 6.5)",
        "",
        "Day 35:",
        "- Potassium: 6.8 mmol/L, critically high (reference 3.5 to 5.1 mmol/L; critical below 2.5; critical above 6.5)",
        "- C-reactive protein: 54.0 mg/L, high (reference below 5.0 mg/L)",
    ]


def test_a_bound_is_never_stated_as_certain_and_an_unknown_age_is_said_plainly():
    text = build_context(Sex.F, None, [_result(date(2026, 1, 5), value="2.0", comparator="<",
                                               status=Status.CRITICAL_LOW, certain=False)], [], [])

    assert "adult (age not given)" in text
    assert "- Potassium: <2.0 mmol/L, possibly critically low (the lab reported only a bound)" in text


def test_only_the_newest_reports_are_sent_and_older_notes_are_left_out():
    days = [date(2026, 1, 1 + n) for n in range(MAX_REPORTS + 2)]
    notes = [NoteFact(days[0], "An old note."), NoteFact(days[-1], "A new note.")]

    text = build_context(Sex.F, 40, [_result(d) for d in days], notes, [])

    assert f"Reports: {MAX_REPORTS} (the newest {MAX_REPORTS} of {MAX_REPORTS + 2})" in text
    assert "An old note." not in text and f"- Day {MAX_REPORTS - 1}: A new note." in text


def test_dates_in_a_trend_reason_become_days():
    first = date(2026, 5, 12)
    reason = "Creatinine has been rising over the last 5 results (2026-05-12 to 2026-09-29)."

    assert relative_dates(reason, first) == "Creatinine has been rising over the last 5 results (day 0 to day 140)."
    assert relative_dates("Batch 2026-13-45", first) == "Batch 2026-13-45"  # not a date: left alone


def test_flags_and_comments_are_listed_with_their_basis():
    day = date(2026, 3, 3)
    text = build_context(Sex.F, 61, [_result(day)], [NoteFact(day, "Potassium rose from 4.0 to 5.0 (2026-03-03).")],
                         [NoteFact(day, comment_text("Pleural fluid ADA 40 U/L or higher", "Supports TB pleurisy.",
                                                     ReviewBasis.PUBLISHED_GUIDANCE)),
                          NoteFact(day, comment_text("ALT and AST both raised", "Hepatocellular.", ReviewBasis.EXPERT))])

    assert "- Day 0: Potassium rose from 4.0 to 5.0 (day 0)." in text
    assert "Pleural fluid ADA 40 U/L or higher. Supports TB pleurisy. (rule checked against published guidance)" in text
    assert "ALT and AST both raised. Hepatocellular. (expert-reviewed rule)" in text
    assert "2026" not in text


def test_a_patient_with_no_results_has_nothing_to_send():
    with pytest.raises(ValueError):
        build_context(Sex.M, 30, [], [], [])


def test_a_coded_result_is_sent_as_its_answer_never_its_rank():
    xpert = ResultFact(date(2026, 11, 3), "GeneXpert MTB/RIF", Decimal("4"), "=", "", Status.CRITICAL_HIGH, True,
                       RangeFact(None, Decimal("2"), True, None, Decimal("4")),
                       answer="MTB detected, rifampicin resistance detected")

    text = build_context(Sex.F, 41, [xpert], [], [])

    assert "- GeneXpert MTB/RIF: MTB detected, rifampicin resistance detected (critical)" in text
    assert ": 4" not in text and "reference" not in text
