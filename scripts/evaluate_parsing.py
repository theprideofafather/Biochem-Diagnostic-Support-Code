"""Measure parsing accuracy against an answer key (proposal §9): CSV layouts L1 and L2 (NFR-1,
at least 98%), PDF reports L3 and analyser slips L4 (NFR-2, at least 90%).

Runs the real layout detection, parser and normaliser over a dataset folder, then compares every
result with the expected outcome. A CSV dataset holds report.csv, and a result is found by its file
row and, in L2, its column. A printed dataset holds one file per report in reports/, and a result is
found by its file, its printed test name and its unit (D-070).

Usage (from the repo root, with the backend virtual environment):
    backend/.venv/Scripts/python scripts/evaluate_parsing.py data/synthetic/l1_seed42
    backend/.venv/Scripts/python scripts/evaluate_parsing.py data/synthetic/l3_seed42 --target 90
"""

import argparse
import csv
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.ingestion.parsers import LayoutError  # noqa: E402
from app.ingestion.pipeline import ingest_csv, ingest_pdf_report, ingest_text_slip  # noqa: E402
from app.ingestion.records import AcceptedResult  # noqa: E402
from app.ingestion.reference_data import load_reference_data  # noqa: E402

SEEDS_DIR = BACKEND_DIR / "seeds"


@dataclass
class Evaluation:
    total_rows: int = 0
    outcome_matches: int = 0
    expected_accepted: int = 0
    values_correct: int = 0
    wrong_acceptances: int = 0  # accepted, but some field differs from the key: a silent wrong value
    false_acceptances: int = 0  # accepted although it should have been set aside
    filed_away: int = 0  # should be accepted or reviewed, but was filed as out of scope or duplicate: nobody sees it
    lost_rows: int = 0  # in the answer key but missing from the output: a row nobody will ever see
    unexpected_records: int = 0  # in the output but not in the answer key, e.g. a result invented from an empty cell
    mismatches: list[str] = field(default_factory=list)

    @property
    def value_accuracy(self) -> float:
        return 100 * self.values_correct / self.expected_accepted if self.expected_accepted else 100.0

    def passed(self, target: float) -> bool:
        """A good row sent to review only costs time, so up to 100 - target percent is allowed.
        A wrong row that nobody sees can cause a wrong flag, so none is allowed (D-026)."""
        silent_errors = (self.wrong_acceptances + self.false_acceptances + self.filed_away + self.lost_rows
                         + self.unexpected_records)
        return self.value_accuracy >= target and silent_errors == 0


def _describe(result: AcceptedResult) -> str:
    return (f"{result.patient_ref} {result.sex} {result.date_of_birth or ''} age {result.age_at_collection_years} "
            f"{result.collected_at} "
            f"{result.biomarker_code} {result.comparator} {result.value}")


def _matches(result: AcceptedResult, key: dict[str, str]) -> bool:
    return (
        result.patient_ref == key["patient_ref"]
        and result.sex == key["sex"]
        and result.date_of_birth == (date.fromisoformat(key["dob"]) if key["dob"] else None)
        and result.age_at_collection_years == (int(key["age"]) if key["age"] else None)
        and result.collected_at == datetime.fromisoformat(key["collected_at"])
        and result.biomarker_code == key["biomarker_code"]
        and result.comparator == key["comparator"]
        and result.value == Decimal(key["value"])
    )


def _records(result) -> list[tuple[str, object]]:
    return [("accepted", r) for r in result.accepted] + [(str(r.kind), r) for r in result.set_aside]


def _csv_records(dataset_dir: Path, ref) -> dict[tuple, list]:
    """Every record the parser produced, by file row and (L2) column. A list, so that two records in
    one place are both seen, not one silently replacing the other (Gemini review 7, R7-03)."""
    actual: dict[tuple, list] = defaultdict(list)
    for kind, record in _records(ingest_csv((dataset_dir / "report.csv").read_text(encoding="utf-8"), ref)):
        actual[(record.raw.source_row, record.raw.source_column)].append((kind, record))
    return actual


def _printed_records(dataset_dir: Path, ref) -> tuple[dict[tuple, list], list[str]]:
    """Every record from every report file, by file, printed test name and unit; and the files
    refused whole, whose results then all count as lost."""
    actual: dict[tuple, list] = defaultdict(list)
    refused = []
    for path in sorted((dataset_dir / "reports").iterdir()):
        try:
            if path.suffix == ".pdf":
                result = ingest_pdf_report(path.read_bytes(), ref)
            else:
                result = ingest_text_slip(path.read_text(encoding="utf-8"), ref)
        except LayoutError as error:
            refused.append(f"{path.name}: refused: {error}")
            continue
        for kind, record in _records(result):
            actual[(path.name, record.raw.test_name, record.raw.unit)].append((kind, record))
    return actual, refused


def evaluate(dataset_dir: Path, seeds_dir: Path = SEEDS_DIR) -> Evaluation:
    ref = load_reference_data(seeds_dir)
    printed = (dataset_dir / "reports").is_dir()
    refused: list[str] = []
    if printed:
        actual, refused = _printed_records(dataset_dir, ref)
    else:
        actual = _csv_records(dataset_dir, ref)
    used: set[tuple] = set()

    evaluation = Evaluation(mismatches=refused)
    with (dataset_dir / "answer_key.csv").open(encoding="utf-8", newline="") as file:
        for key in csv.DictReader(file):
            evaluation.total_rows += 1
            # The key says exactly where the record must be. An L2 row with the wrong number of cells
            # is one record with no column, and the key says so (Gemini review 8, R8-01).
            if printed:
                place = (key["file"], key["test"], key["unit"])
            else:
                place = (int(key["source_row"]), key["source_column"])
            where = " ".join(str(part) for part in place)
            kind, outcome = actual[place][0] if place in actual else ("missing", None)
            used.add(place)
            if kind == "missing":
                evaluation.lost_rows += 1
            if kind == key["expected"]:
                evaluation.outcome_matches += 1

            if key["expected"] == "accepted":
                evaluation.expected_accepted += 1
                if kind == "accepted" and _matches(outcome, key):
                    evaluation.values_correct += 1
                    continue
                if kind == "accepted":
                    evaluation.wrong_acceptances += 1
                    got = _describe(outcome)
                else:
                    got = f"{kind}: {getattr(outcome, 'reason', '')}"
                    if kind in ("out_of_scope", "duplicate"):  # unlike review, nobody looks (R9-02)
                        evaluation.filed_away += 1
                expected = " ".join(key[f] for f in ("patient_ref", "sex", "dob", "age", "collected_at",
                                                     "biomarker_code", "comparator", "value"))
                evaluation.mismatches.append(f"{where}: expected {expected}, got {got}")
            elif kind != key["expected"]:
                if kind == "accepted":
                    evaluation.false_acceptances += 1
                elif key["expected"] == "needs_review" and kind in ("out_of_scope", "duplicate"):
                    evaluation.filed_away += 1
                evaluation.mismatches.append(
                    f"{where}: expected {key['expected']} ({key['note']}), got {kind}"
                )

    # The other direction: anything in the output that the answer key doesn't expect.
    for place, found in actual.items():
        for kind, _ in found[1:] if place in used else found:
            evaluation.unexpected_records += 1
            evaluation.mismatches.append(f"{' '.join(map(str, place))}: {kind} record that is not in the answer key")
    return evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path, help="folder with answer_key.csv and report.csv or reports/")
    parser.add_argument("--target", type=float, default=98.0,
                        help="minimum value accuracy in percent: 98 for CSV (NFR-1), 90 for PDF and text (NFR-2)")
    args = parser.parse_args()

    ev = evaluate(args.dataset)
    print(f"Results in answer key:    {ev.total_rows}")
    print(f"Outcome agreement:        {ev.outcome_matches}/{ev.total_rows}"
          f" ({100 * ev.outcome_matches / ev.total_rows:.2f}%)")
    print(f"Value accuracy:           {ev.values_correct}/{ev.expected_accepted}"
          f" ({ev.value_accuracy:.2f}%), target {args.target:g}%")
    print(f"Accepted with wrong data: {ev.wrong_acceptances} (must be 0)")
    print(f"Wrongly accepted results: {ev.false_acceptances} (must be 0)")
    print(f"Results filed away:       {ev.filed_away} (must be 0)")
    print(f"Results lost:             {ev.lost_rows} (must be 0)")
    print(f"Records not in the key:   {ev.unexpected_records} (must be 0)")
    for line in ev.mismatches[:20]:
        print("  " + line)
    if len(ev.mismatches) > 20:
        print(f"  ... and {len(ev.mismatches) - 20} more")

    sys.exit(0 if ev.passed(args.target) else 1)


if __name__ == "__main__":
    main()
