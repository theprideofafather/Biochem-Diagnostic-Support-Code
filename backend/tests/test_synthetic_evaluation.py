"""End-to-end check: generate a synthetic L1 or L2 dataset, then score the parser against its answer key."""

import importlib.util
import shutil
from pathlib import Path

import pytest

from tests.conftest import SEEDS_DIR

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dataset(tmp_path, patients=25, layout="l1"):
    generator = _load_script("generate_synthetic")
    rows = generator.generate(seed=42, patients=patients, fault_rate=0.06, layout=layout)
    generator.write(rows, tmp_path, layout)
    return rows


@pytest.mark.parametrize("layout", ["l1", "l2"])
def test_parser_meets_nfr1_on_synthetic_dataset(tmp_path, layout):
    rows = _dataset(tmp_path, layout=layout)

    ev = _load_script("evaluate_parsing").evaluate(tmp_path)

    assert ev.total_rows == len(rows)
    assert {row.expected for row in rows} == {"accepted", "needs_review", "out_of_scope", "duplicate"}
    assert (ev.wrong_acceptances, ev.false_acceptances, ev.filed_away) == (0, 0, 0), ev.mismatches
    assert ev.passed(target=98.0), ev.mismatches


def test_evaluation_fails_when_the_parser_invents_results(tmp_path, monkeypatch):
    # Results made up from empty L2 cells are in no answer key, so they must count as errors
    # (Gemini review 7, R7-03).
    import app.ingestion.parsers.csv_wide as csv_wide

    original = csv_wide.read_csv

    def fill_empty_cells(text):
        rows = original(text)
        yield next(rows)
        for line, cells in rows:
            yield line, cells[:5] + [cell if cell.strip() else "100" for cell in cells[5:]]

    _dataset(tmp_path, layout="l2")
    monkeypatch.setattr(csv_wide, "read_csv", fill_empty_cells)

    ev = _load_script("evaluate_parsing").evaluate(tmp_path)

    assert ev.unexpected_records > 0
    assert not ev.passed(target=98.0)


def test_evaluation_fails_when_a_conversion_factor_is_wrong(tmp_path):
    # The check must catch a small factor error even when accuracy stays above 98% (D-026). Most
    # BUN values round to the same mmol/L under 0.36 and 0.357, so 25 patients may show none.
    _dataset(tmp_path / "data", patients=100)
    seeds = tmp_path / "seeds"
    shutil.copytree(SEEDS_DIR, seeds)
    conversions = seeds / "unit_conversions.csv"
    text = conversions.read_text(encoding="utf-8")
    conversions.write_text(text.replace("urea_nitrogen,mg/dL,0.357,", "urea_nitrogen,mg/dL,0.36,"), encoding="utf-8")

    ev = _load_script("evaluate_parsing").evaluate(tmp_path / "data", seeds)

    assert ev.wrong_acceptances > 0
    assert not ev.passed(target=98.0)


@pytest.mark.parametrize("layout", ["l3", "l4"])
def test_parser_meets_nfr2_on_synthetic_printed_reports(tmp_path, layout):
    rows = _dataset(tmp_path, layout=layout)

    ev = _load_script("evaluate_parsing").evaluate(tmp_path)

    assert ev.total_rows == len(rows) and len(list((tmp_path / "reports").iterdir())) > 50
    assert {row.expected for row in rows} == {"accepted", "needs_review", "out_of_scope", "duplicate"}
    assert (ev.wrong_acceptances, ev.false_acceptances, ev.filed_away, ev.lost_rows) == (0, 0, 0, 0), ev.mismatches
    assert ev.passed(target=90.0), ev.mismatches


def test_evaluation_fails_when_printed_dates_are_read_month_first(tmp_path, monkeypatch):
    # "03/04/2026" read as 4 March files results on the wrong date with no error raised: the
    # evaluation must catch that (D-070).
    import app.ingestion.parsers.report_text as report_text

    original = report_text._iso_date
    _dataset(tmp_path, layout="l4")
    monkeypatch.setattr(report_text, "_iso_date", lambda day, month, year: original(month, day, year))

    ev = _load_script("evaluate_parsing").evaluate(tmp_path)

    assert ev.wrong_acceptances > 0
    assert not ev.passed(target=90.0)
