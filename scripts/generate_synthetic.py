"""Generate synthetic lab reports in layout L1 or L2 (CSV), L3 (PDF) or L4 (analyser slip), plus an
answer key.

Every patient, value and date here is invented. This script deliberately imports nothing from the
backend: it keeps its own list of test names and units, so a gap in the parser's seed data shows
up as a disagreement during evaluation instead of being copied into the answer key.

Usage (from the repo root):
    python scripts/generate_synthetic.py --seed 42 --patients 25 --out data/synthetic/l1_seed42
    python scripts/generate_synthetic.py --layout l2 --seed 42 --patients 25 --out data/synthetic/l2_seed42
    python scripts/generate_synthetic.py --layout l3 --seed 42 --patients 25 --out data/synthetic/l3_seed42

Every layout holds the same invented results. In L2 a visit's results share one line, so a fault in
the patient details or in the row's shape affects every result on that line (D-035). In L3 and L4
each visit is one printed report, a file of its own, in the style of one of the LASU contact's
sample templates (D-070); a fault in its header sends the whole report to review.
"""

import argparse
import csv
import random
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

REPORT_HEADER = ["patient_ref", "sex", "dob", "age", "collected_at", "test", "value", "unit", "ref_range"]
PATIENT_FIELDS = ("patient_ref", "sex", "dob", "age", "collected_at")
KEY_HEADER = ["source_row", "source_column", "expected", *PATIENT_FIELDS, "biomarker_code", "comparator", "value", "note"]

FIRST_VISIT_FROM = date(2024, 1, 1)
LAST_VISIT_BEFORE = date(2026, 10, 1)


@dataclass(frozen=True)
class Unit:
    label: str
    factor: Decimal = Decimal(1)
    offset: Decimal = Decimal(0)
    places: int = 0  # decimal places a lab would print

    def to_reported(self, canonical: float) -> Decimal:
        step = Decimal(1).scaleb(-self.places)
        raw = (Decimal(str(canonical)) - self.offset) / self.factor
        return max(raw.quantize(step, ROUND_HALF_UP), step)

    def to_canonical(self, reported: Decimal) -> Decimal:
        return reported * self.factor + self.offset


@dataclass(frozen=True)
class Marker:
    """How to invent values for one biomarker. Centre and spread are generation settings, not
    reference ranges: they only make the fake data look realistic."""

    code: str
    centre: float
    spread: float
    names: tuple[str, ...]
    canonical: Unit
    other_units: tuple[Unit, ...] = ()
    special: tuple[tuple[str, Unit], ...] = ()  # name and unit that only go together, e.g. BUN

    def canonical_value(self, unit: Unit, reported: Decimal) -> Decimal:
        """What a lab would print in the canonical unit: converted values are rounded to its
        usual decimal places; a value already in the canonical unit is kept as reported."""
        if unit is self.canonical:
            return reported
        return unit.to_canonical(reported).quantize(Decimal(1).scaleb(-self.canonical.places), ROUND_HALF_UP)


BUN_MG_DL = Unit("mg/dL", Decimal("0.357"))
CHOL_MG_DL = Unit("mg/dL", Decimal("0.02586"))
A1C_MMOL_MOL = Unit("mmol/mol")
A1C_PERCENT = Unit("%", Decimal("10.929"), Decimal("-23.497"), places=1)

MARKERS = {
    m.code: m
    for m in (
        Marker("ALT", 25, 10, ("ALT", "SGPT", "Alanine aminotransferase", "Alanine transaminase", "GPT",
                              "ALT (SGPT)", "SGPT (ALT)"), Unit("U/L"), (Unit("IU/L"),)),
        Marker("AST", 24, 8, ("AST", "SGOT", "Aspartate aminotransferase", "Aspartate transaminase", "GOT",
                              "AST (SGOT)", "SGOT (AST)"), Unit("U/L"), (Unit("IU/L"),)),
        Marker("ALP", 80, 25, ("ALP", "Alkaline phosphatase", "Alk. Phos", "Alk Phos", "Alk. Phosphatase",
                               "Alk. Phosphatase (ALP)", "ALP (Alkaline Phosphatase)"), Unit("U/L"), (Unit("IU/L"),)),
        Marker("TBIL", 10, 4, ("Total bilirubin", "Bilirubin", "T. bilirubin", "Bilirubin total", "Bilirubin, total",
                               "Bilirubin (Total)", "T.Bil", "T-Bil", "Total Bil.", "BIL-T", "TBIL",
                               "TBIL (Bilirubin Total)"), Unit("µmol/L"), (Unit("mg/dL", Decimal("17.1"), places=1),)),
        Marker("ALB", 42, 4, ("Albumin", "ALB", "Serum albumin"), Unit("g/L"),
               (Unit("g/dL", Decimal("10"), places=1),)),
        Marker("UREA", 5.0, 1.5, ("Urea", "Blood urea", "Serum urea"), Unit("mmol/L", places=1),
               (Unit("mg/dL", Decimal("0.1665")),),
               special=(("BUN", BUN_MG_DL), ("BUN (Blood Urea Nitrogen)", BUN_MG_DL), ("Urea nitrogen", BUN_MG_DL),
                        ("Blood urea nitrogen", BUN_MG_DL))),
        Marker("CREA", 80, 18, ("Creatinine", "Serum creatinine", "CREAT", "Creat.", "CREA", "CRE", "Cr"),
               Unit("µmol/L"), (Unit("mg/dL", Decimal("88.4"), places=2),)),
        Marker("EGFR", 95, 15, ("eGFR", "eGFR (CKD-EPI)"), Unit("mL/min/1.73m2"), (Unit("mL/min/1.73m²"),)),
        Marker("NA", 140, 2.5, ("Sodium", "Sodium (Na+)", "Serum sodium", "Na", "NA", "Na+"), Unit("mmol/L"),
               (Unit("mEq/L"),)),
        Marker("K", 4.2, 0.4, ("Potassium", "Potassium (K+)", "Serum potassium", "K", "K+"),
               Unit("mmol/L", places=1), (Unit("mEq/L", places=1),)),
        Marker("CL", 102, 3, ("Chloride", "Chloride (Cl-)", "Serum chloride", "Cl", "Cl-"), Unit("mmol/L"),
               (Unit("mEq/L"),)),
        Marker("HCO3", 25, 2.5, ("Bicarbonate", "Bicarbonate (HCO3-)", "Bicarb", "HCO3", "HCO3-",
                                  "Total CO2", "tCO2", "TCO2"), Unit("mmol/L"), (Unit("mEq/L"),)),
        Marker("CHOL", 4.9, 0.9, ("Total cholesterol", "Total Cholesterol (TC)", "Cholesterol", "Cholesterol, total",
                                  "Serum cholesterol", "Total Chol", "T.Chol", "CHOL", "TC"), Unit("mmol/L", places=1),
               (CHOL_MG_DL,)),
        Marker("LDL", 2.9, 0.8, ("LDL", "LDL cholesterol", "LDL Cholesterol (Calculated)", "LDL-C", "LDL-Chol"),
               Unit("mmol/L", places=1), (CHOL_MG_DL,)),
        Marker("HDL", 1.3, 0.3, ("HDL", "HDL cholesterol", "HDL-C", "HDL-Chol"), Unit("mmol/L", places=2),
               (CHOL_MG_DL,)),
        Marker("TG", 1.4, 0.6, ("Triglycerides", "Triglycerides (TG)", "Triglyceride", "Triacylglycerol", "TG",
                                  "TGL", "TRIG", "TRIGS"), Unit("mmol/L", places=2),
               (Unit("mg/dL", Decimal("0.01129")),)),
        Marker("GLU_F", 5.2, 0.6, ("FBS", "FPG", "Fasting blood sugar", "Fasting blood glucose", "Fasting plasma glucose",
                                    "Fasting glucose", "Glucose (fasting)", "Fasting Blood Sugar (FBS)",
                                    "Fasting Plasma Glucose (FPG)", "GLU (F)"),
               Unit("mmol/L", places=1), (Unit("mg/dL", Decimal("0.0555")),)),
        Marker("GLU_R", 6.0, 1.5, ("Glucose", "GLU", "GLU (R)", "RBS", "Random blood sugar",
                                    "Random Blood Sugar (RBS)", "Random glucose", "Random plasma glucose",
                                    "Random Plasma Glucose (RPG)", "RPG",
                                    "Casual blood glucose", "Blood glucose"),
               Unit("mmol/L", places=1), (Unit("mg/dL", Decimal("0.0555")),)),
        Marker("HBA1C", 38, 7, ("HbA1c", "HbA1c (Glycated Haemoglobin)", "A1c", "Glycated haemoglobin",
                                "Glycated hemoglobin", "Glycosylated haemoglobin", "Glycosylated hemoglobin"),
               A1C_MMOL_MOL, (A1C_PERCENT,),
               special=(("HbA1c (NGSP)", A1C_PERCENT), ("HbA1c (IFCC)", A1C_MMOL_MOL))),
    )
}

PANELS = {
    "liver": ("ALT", "AST", "ALP", "TBIL", "ALB"),
    "renal": ("UREA", "CREA", "EGFR"),
    "electrolytes": ("NA", "K", "CL", "HCO3"),
    "lipids": ("CHOL", "LDL", "HDL", "TG"),
    "glycaemic": (),  # chosen per visit: fasting or random glucose, sometimes HbA1c
}

# A patient's overall pattern: multipliers on the centre value of some markers.
PROFILES = (
    ("none", 0.55, {}),
    ("liver", 0.15, {"ALT": 3.0, "AST": 2.5, "ALP": 1.5}),
    ("renal", 0.15, {"UREA": 2.2, "CREA": 2.5, "EGFR": 0.4, "K": 1.2}),
    ("diabetes", 0.15, {"GLU_F": 1.6, "GLU_R": 1.8, "HBA1C": 1.5, "TG": 1.5}),
)

CENSOR_BELOW = {"ALT": 5, "AST": 5, "TBIL": 2}
CENSOR_ABOVE = {"EGFR": 90}  # many labs print eGFR as ">90"

OUT_OF_SCOPE_TESTS = (
    ("Calcium", "mmol/L", 2.1, 2.6, 2),
    ("Total protein", "g/L", 60, 80, 0),
    ("Direct bilirubin", "µmol/L", 1, 5, 0),
    ("Uric acid", "µmol/L", 200, 420, 0),
    ("GGT", "U/L", 10, 60, 0),
    ("VLDL cholesterol", "mmol/L", 0.2, 0.8, 2),
    ("Coronary risk ratio", "Ratio", 3, 6, 1),
    ("2HPP", "mmol/L", 5, 9, 1),
    ("Anion gap", "mmol/L", 8, 16, 0),
)

KNOWN_NAMES = {
    name.lower()
    for marker in MARKERS.values()
    for name in (*marker.names, *(special_name for special_name, _ in marker.special))
} | {test[0].lower() for test in OUT_OF_SCOPE_TESTS}

FAULTS = (
    "typo", "missing_unit", "non_numeric", "ambiguous_date", "decimal_slip", "missing_sex", "bun_in_mmol",
    "year_typo", "future_date", "extra_field", "missing_field", "a1c_wrong_scale",
)
# Faults in the patient details or the row's shape. In L2 they hit the whole line, so they are
# drawn once per line there, and the others once per result.
LINE_FAULTS = ("ambiguous_date", "missing_sex", "year_typo", "future_date", "extra_field", "missing_field")
SHAPE_FAULTS = ("extra_field", "missing_field")  # no value can be tied to a test, so all are reviewed
# In L2 the unit sits in the column header, and a column with no unit rejects the whole file.
L2_RESULT_FAULTS = tuple(f for f in FAULTS if f not in LINE_FAULTS and f != "missing_unit")
# A copy of a result given twice can only send its twin to review if it is still recognisable as
# the same test on the same report, so it gets only faults that keep name, patient and date
# (D-037). Copies whose name is garbled are covered by unit tests.
TWIN_FAULTS = ("non_numeric", "decimal_slip", "a1c_wrong_scale")
DATE_FAULTS = ("ambiguous_date", "year_typo", "future_date")  # leave no usable collection date
# Printed reports (L3, L4): faults in one result, and faults in the header, drawn once per report.
# Patient details can't disagree inside one report, and dates are printed day first, so the CSV
# date and conflict faults don't apply (D-070).
PRINTED_RESULT_FAULTS = ("typo", "missing_unit", "non_numeric", "decimal_slip", "bun_in_mmol", "a1c_wrong_scale")
HEADER_FAULTS = ("no_hospital_number", "impossible_date", "missing_sex")
PRINTED_LAYOUTS = ("l3", "l4")
TWIN_SHARE = 0.3  # HbA1c printed in both units, as sample template 4 does
TWIN_DISAGREE_SHARE = 0.2
ADULT_WORDS = ("Adult", "ADULT", "AD")  # typed in the age box when the date of birth is unknown (D-030)
CHILD_SHARE = 0.05  # patients under 18: every row is out of scope (D-019)
CONFLICT_SHARE = 0.04  # patients given a different sex, or an age 12 years off, on one row (D-025)


@dataclass
class Row:
    cells: dict[str, str]
    expected: str
    code: str = ""
    comparator: str = ""
    value: str = ""
    note: str = ""
    is_result: bool = False
    canonical_unit: bool = False
    patient: dict[str, str] = field(default_factory=dict)  # expected patient fields once accepted
    report: str = ""  # one per visit; in L2 a report is one line of the file
    marker_code: str = ""  # the biomarker, kept when the row is set aside
    twin: Row | None = field(default=None, repr=False, compare=False)  # the same test again on this report

    def set_aside(self, expected: str, note: str) -> None:
        self.expected, self.code, self.comparator, self.value, self.note = expected, "", "", "", note


def _age_on(birth: date, day: date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def _visit_dates(rng: random.Random) -> list[date]:
    day = FIRST_VISIT_FROM + timedelta(days=rng.randrange(540))
    dates = []
    for _ in range(rng.randint(1, 6)):
        if day >= LAST_VISIT_BEFORE:
            break
        dates.append(day)
        day += timedelta(days=rng.randint(30, 240))
    return dates


def _result_row(
    rng: random.Random, base: dict[str, str], patient: dict[str, str], marker: Marker, value: float
) -> Row:
    if rng.random() < 0.7:
        name, unit = rng.choice(marker.names), marker.canonical
    else:
        pool = [(n, u) for n in marker.names for u in marker.other_units] + list(marker.special)
        name, unit = rng.choice(pool) if pool else (rng.choice(marker.names), marker.canonical)

    reported = unit.to_reported(value)
    comparator, notes = "=", []
    if marker.code in CENSOR_BELOW and rng.random() < 0.05:
        reported, comparator = unit.to_reported(CENSOR_BELOW[marker.code]), "<"
    elif marker.code in CENSOR_ABOVE and reported > unit.to_reported(CENSOR_ABOVE[marker.code]) and rng.random() < 0.5:
        reported, comparator = unit.to_reported(CENSOR_ABOVE[marker.code]), ">"
    text = str(reported) if comparator == "=" else f"{comparator}{reported}"
    if comparator != "=":
        notes.append("censored value")
    if unit is not marker.canonical:
        notes.append(f"converted from {unit.label}")

    return Row(
        cells={**base, "test": name, "value": text, "unit": unit.label, "ref_range": ""},
        expected="accepted",
        code=marker.code,
        marker_code=marker.code,
        comparator=comparator,
        value=str(marker.canonical_value(unit, reported)),
        note=", ".join(notes),
        is_result=True,
        canonical_unit=unit is marker.canonical,
        patient=patient,
    )


def _twin_row(rng: random.Random, row: Row, marker: Marker) -> Row:
    """The same HbA1c printed again in the other unit, named for its scale."""
    unit, name = (A1C_PERCENT, "HbA1c (NGSP)") if row.canonical_unit else (A1C_MMOL_MOL, "HbA1c (IFCC)")
    reported = unit.to_reported(float(row.value))
    note = "HbA1c in both units"
    if rng.random() < TWIN_DISAGREE_SHARE:
        reported += Decimal("0.6") if unit is A1C_PERCENT else Decimal(6)
        note += ", copies disagree"
    twin = Row(
        cells={**row.cells, "test": name, "value": str(reported), "unit": unit.label},
        expected="accepted",
        code=marker.code,
        marker_code=marker.code,
        comparator="=",
        value=str(marker.canonical_value(unit, reported)),
        note=note,
        is_result=True,
        canonical_unit=unit is marker.canonical,
        patient=row.patient,
        report=row.report,
        twin=row,
    )
    row.twin = twin
    return twin


def _twins_agree(row: Row, twin: Row) -> bool:
    """Twins are always in different units, so they agree when their mmol/mol values differ by at
    most one printed step: rounding a converted value can do that alone (6.5% becomes 48 next to
    a measured 47)."""
    return abs(Decimal(row.value) - Decimal(twin.value)) <= Decimal(1).scaleb(-A1C_MMOL_MOL.places)


def _review_undated_tests(rows: list[Row]) -> None:
    """L1 only: a row whose date can't be used could belong to any of the patient's visits, so the
    patient's other results for that test are reviewed too (D-039)."""
    undated = {row.marker_code for row in rows if row.note in {f"fault: {fault}" for fault in DATE_FAULTS}}
    for row in rows:
        if row.expected == "accepted" and row.marker_code in undated:
            row.set_aside("needs_review", "fault: undated copy of this test")


def _resolve_twins(rows: list[Row]) -> None:
    """The expected outcome for each result given twice (D-037), worked out here independently of
    the backend: copies that agree are kept once, in the canonical unit; copies that disagree, or
    next to a copy under review, are all reviewed."""
    for row in rows:
        twin = row.twin
        if twin is None or id(row) > id(twin):
            continue  # each pair once
        expected = {row.expected, twin.expected}
        if expected == {"accepted"}:
            if _twins_agree(row, twin):
                (twin if row.canonical_unit else row).set_aside("duplicate", "same result in the other unit")
            else:
                for each in (row, twin):
                    each.set_aside("needs_review", "copies disagree")
        elif expected == {"accepted", "needs_review"}:
            for each in (row, twin):
                if each.expected == "accepted":
                    each.set_aside("needs_review", "its twin needs review")


def _patient_rows(rng: random.Random, patient_ref: str, child: bool) -> list[Row]:
    sex = rng.choice("MF")
    # Children are born late enough to stay under 18 at every visit (visits end before 2027).
    born_from, born_before = (
        (date(2010, 1, 1), date(2018, 1, 1)) if child else (date(1940, 1, 1), date(2006, 1, 1))
    )
    birth = born_from + timedelta(days=rng.randrange((born_before - born_from).days))
    id_mode = rng.choice(("dob", "age", "both", "word"))  # "word": mostly "Adult" or "Child", sometimes the age
    _, _, multipliers = rng.choices(PROFILES, weights=[p[1] for p in PROFILES])[0]
    baseline = {
        code: m.centre * multipliers.get(code, 1) + rng.gauss(0, m.spread * 0.5) for code, m in MARKERS.items()
    }
    drift_per_year = {code: rng.gauss(0, m.spread * 0.3) for code, m in MARKERS.items()}

    rows = []
    visits = _visit_dates(rng)
    for visit, day in enumerate(visits):
        collected = day.isoformat()
        if rng.random() < 0.6:
            collected += f" {rng.randint(7, 11):02d}:{rng.choice((0, 15, 30, 45)):02d}"
        age = str(_age_on(birth, day))
        age_text = age if id_mode in ("age", "both") else ""
        if id_mode == "word":
            age_text = ("Child" if child else rng.choice(ADULT_WORDS)) if rng.random() < 0.7 else age
        base = {
            "patient_ref": patient_ref,
            "sex": sex,
            "dob": birth.isoformat() if id_mode in ("dob", "both") else "",
            "age": age_text,
            "collected_at": collected,
        }
        patient = {
            "patient_ref": patient_ref, "sex": sex, "dob": base["dob"],
            "age": age if age_text.isdigit() or base["dob"] else "",  # unknown when only "Adult" is given
            "collected_at": collected,
        }
        years = (day - visits[0]).days / 365.25

        codes: list[str] = []
        for panel in rng.sample(list(PANELS), k=rng.randint(1, len(PANELS))):
            if panel == "glycaemic":
                codes.append(rng.choice(("GLU_F", "GLU_R")))
                if rng.random() < 0.5:
                    codes.append("HBA1C")
            else:
                codes.extend(PANELS[panel])

        for code in codes:
            m = MARKERS[code]
            value = baseline[code] + drift_per_year[code] * years + rng.gauss(0, m.spread * 0.3)
            # Occasional extreme values, so later flagging tests have critical results to find.
            if code == "K" and rng.random() < 0.03:
                value = rng.uniform(6.6, 7.2)
            if code == "GLU_R" and rng.random() < 0.03:
                value = rng.uniform(1.8, 2.4)
            row = _result_row(rng, base, patient, m, max(value, m.centre * 0.3))
            row.report = f"{patient_ref}#{visit}"
            pair = [row]
            if code == "HBA1C" and rng.random() < TWIN_SHARE:
                pair.append(_twin_row(rng, row, m))
            for each in pair:
                if child:
                    each.set_aside("out_of_scope", "child patient")
                rows.append(each)

        if rng.random() < 0.4:
            for name, unit, low, high, places in rng.sample(OUT_OF_SCOPE_TESTS, k=rng.randint(1, 2)):
                value = round(rng.uniform(low, high), places)
                rows.append(Row(
                    cells={**base, "test": name, "value": str(value), "unit": unit, "ref_range": ""},
                    expected="out_of_scope",
                    note="out-of-scope test",
                    report=f"{patient_ref}#{visit}",
                ))
    return rows


def _apply_fault(fault: str, rng: random.Random, row: Row) -> bool:
    cells = row.cells
    match fault:
        case "typo":
            name = cells["test"]
            if len(name) < 6:
                return False
            for _ in range(10):
                i = rng.randrange(1, len(name) - 1)
                mutated = name[:i] + name[i + 1:]
                if mutated.lower() not in KNOWN_NAMES:
                    cells["test"] = mutated
                    return True
            return False
        case "missing_unit":
            cells["unit"] = ""
        case "non_numeric":
            cells["value"] = rng.choice(("haemolysed", "see comment", "pending"))
        case "ambiguous_date":
            cells["collected_at"] = date.fromisoformat(cells["collected_at"][:10]).strftime("%d/%m/%Y")
        case "decimal_slip":
            if not row.canonical_unit or row.comparator != "=":
                return False
            cells["value"] = str(Decimal(cells["value"]) * 10000)
        case "missing_sex":
            cells["sex"] = ""
        case "bun_in_mmol":
            if row.code != "UREA":
                return False
            cells["test"], cells["unit"] = "BUN", "mmol/L"
        case "a1c_wrong_scale":
            if row.code != "HBA1C":
                return False
            # The name states one scale and the unit the other (Gemini review 5, R5-01).
            cells["test"] = "HbA1c (NGSP)" if row.canonical_unit else "HbA1c (IFCC)"
        case "year_typo":
            cells["collected_at"] = "19" + cells["collected_at"][2:]
        case "future_date":
            cells["collected_at"] = str(int(cells["collected_at"][:4]) + 50) + cells["collected_at"][4:]
        case "extra_field":
            cells["_extra"] = rng.choice(("x", "1"))
        case "missing_field":
            cells["_drop"] = rng.choice(("sex", "dob", "age"))
    return True


def _inject_fault(rng: random.Random, row: Row, faults: tuple[str, ...], line: list[Row] | None = None) -> None:
    """Give the row one of the faults. In L2 a line fault is copied to every row on the line."""
    for fault in rng.sample(faults, len(faults)):
        if _apply_fault(fault, rng, row):
            for other in line or [row]:
                other.cells.update({k: v for k, v in row.cells.items() if k in (*PATIENT_FIELDS, "_extra", "_drop")})
                # A test that is out of scope is set aside before the patient details are read, so
                # only a fault in the row's shape sends it to review.
                if other.expected == "accepted" or fault in SHAPE_FAULTS:
                    other.set_aside("needs_review", f"fault: {fault}")
            return


LineOf = Callable[[Row], list[Row]]


def _line_finder(rows: list[Row], layout: str) -> LineOf:
    """The rows written on the same file line as a given row: only itself in L1, its visit in L2."""
    if layout == "l1":
        return lambda row: [row]
    return lambda row: [other for other in rows if other.report == row.report]


def _line_count(rows: list[Row], line_of: LineOf) -> int:
    return len({id(line_of(row)[0]) for row in rows})


def _set_on_line(line: list[Row], **cells: str) -> None:
    for row in line:
        row.cells.update(cells)


# The conflicts below need the patient's rows on at least two lines: every result on one line
# shares the same patient details, so they can't disagree.

def _give_conflicting_sex(rng: random.Random, rows: list[Row], line_of: LineOf) -> None:
    """One row says the other sex. The rows can't all be right, so all of them need review."""
    accepted = [row for row in rows if row.expected == "accepted"]
    if _line_count(accepted, line_of) < 2:
        return
    flipped = rng.choice(accepted)
    _set_on_line(line_of(flipped), sex={"M": "F", "F": "M"}[flipped.patient["sex"]])
    for row in accepted:
        row.set_aside("needs_review", "fault: conflicting_sex")


def _give_conflicting_age(rng: random.Random, rows: list[Row], line_of: LineOf) -> None:
    """One row puts the birth 12 years earlier, consistently within the row. The rows can't all be
    right, so all of them need review."""
    accepted = [row for row in rows if row.expected == "accepted"]
    # "Adult" fits the shifted age too, so another row must give an exact age or date of birth.
    candidates = [row for row in accepted if row.cells["dob"] or row.cells["age"].isdigit()]
    if _line_count(candidates, line_of) < 2:
        return
    chosen = rng.choice(candidates)
    cells = chosen.cells
    _set_on_line(
        line_of(chosen),
        dob=str(int(cells["dob"][:4]) - 12) + cells["dob"][4:] if cells["dob"] else "",  # 12: keeps 29 February valid
        age=str(int(cells["age"]) + 12) if cells["age"].isdigit() else cells["age"],
    )
    for row in accepted:
        row.set_aside("needs_review", "fault: conflicting_age")


def _give_adult_a_child_age(rng: random.Random, rows: list[Row], line_of: LineOf) -> None:
    """An adult's age is mistyped as 12 on one row. Alone, that row would be set aside as a child's
    and its result never seen; the other rows show it can't be right (Gemini review 4)."""
    accepted = [row for row in rows if row.expected == "accepted"]
    candidates = [row for row in accepted if row.cells["age"] and not row.cells["dob"]]
    if _line_count(accepted, line_of) < 2 or not candidates:
        return
    # 12, not 15: visits span up to about three and a half years, so a 15-year-old could be 18 at a
    # later visit. In L1 a row from the same day still showed the conflict; L2 has no such row.
    _set_on_line(line_of(rng.choice(candidates)), age="12")
    for row in accepted:
        row.set_aside("needs_review", "fault: adult_age_typo")


def _give_adult_word_a_child_age(rng: random.Random, rows: list[Row], line_of: LineOf) -> None:
    """Every accepted row says only "Adult", and one is mistyped as 12. Only the word itself shows
    that the rows can't all be right (D-030)."""
    accepted = [row for row in rows if row.expected == "accepted"]
    if _line_count(accepted, line_of) < 2 or any(row.cells["dob"] or row.cells["age"].isdigit() for row in accepted):
        return
    # 12, not 15: visits span under three years, so a 15-year-old could be an adult at a later
    # visit and the rows would rightly not conflict (Gemini review 5, R5-04).
    _set_on_line(line_of(rng.choice(accepted)), age="12")
    for row in accepted:
        row.set_aside("needs_review", "fault: adult_word_age_typo")


def _give_child_an_adult_age(rng: random.Random, rows: list[Row], line_of: LineOf) -> None:
    """A child's age is mistyped as an adult's on one row. Alone, that row would pass as an adult;
    the child's other rows show it can't be right. With the ages in conflict, nobody can tell child
    from adult, so every in-scope result of the patient needs review."""
    results = [row for row in rows if row.is_result]
    candidates = [row for row in results if row.cells["age"].isdigit()]
    if _line_count(candidates, line_of) < 2:
        return
    typo = rng.choice(candidates)
    line = line_of(typo)
    _set_on_line(line, age=str(int(typo.cells["age"]) + 20))
    # With a date of birth on the same row, the row contradicts itself and only it is reviewed.
    for row in [row for row in line if row.is_result] if typo.cells["dob"] else results:
        row.set_aside("needs_review", "fault: child_age_typo")


def generate(seed: int, patients: int, fault_rate: float, layout: str = "l1", prefix: str = "SYN") -> list[Row]:
    rng = random.Random(seed)
    rows = []
    for n in range(1, patients + 1):
        child = rng.random() < CHILD_SHARE
        patient_rows = _patient_rows(rng, f"{prefix}-{n:04d}", child)
        line_of = _line_finder(patient_rows, layout)
        if layout in PRINTED_LAYOUTS:
            if not child:
                _inject_printed_faults(rng, patient_rows, fault_rate)
        elif child:
            if rng.random() < 0.5:  # children are few, so this fault is common among them
                _give_child_an_adult_age(rng, patient_rows, line_of)
        else:
            if layout == "l1":
                for row in patient_rows:
                    if row.is_result and rng.random() < fault_rate:
                        _inject_fault(rng, row, TWIN_FAULTS if row.twin else FAULTS)
            else:
                for line in {id(line_of(row)[0]): line_of(row) for row in patient_rows}.values():
                    results = [row for row in line if row.is_result]
                    if results and rng.random() < fault_rate:
                        _inject_fault(rng, rng.choice(results), LINE_FAULTS, line)
                    for row in results:
                        if rng.random() < fault_rate:
                            _inject_fault(rng, row, TWIN_FAULTS if row.twin else L2_RESULT_FAULTS)
            if rng.random() < CONFLICT_SHARE:
                _give_conflicting_sex(rng, patient_rows, line_of)
            if rng.random() < CONFLICT_SHARE:
                _give_conflicting_age(rng, patient_rows, line_of)
            if rng.random() < CONFLICT_SHARE:
                _give_adult_a_child_age(rng, patient_rows, line_of)
            if rng.random() < 0.3:  # few patients give only "Adult", so this fault is common among them
                _give_adult_word_a_child_age(rng, patient_rows, line_of)
        if layout == "l1":
            _review_undated_tests(patient_rows)
        _resolve_twins(patient_rows)
        rows += patient_rows
    return rows


def _inject_printed_faults(rng: random.Random, rows: list[Row], fault_rate: float) -> None:
    """L3 and L4. A header fault leaves the report with no usable hospital number, date or sex. The
    parser then sends every row to review, out-of-scope tests too, as it can't trust the header
    (D-070). A missing sex is the exception: it is read only once a test is known to be in scope."""
    reports: dict[str, list[Row]] = {}
    for row in rows:
        reports.setdefault(row.report, []).append(row)
    for report in reports.values():
        for row in report:
            if row.is_result and rng.random() < fault_rate:
                _inject_fault(rng, row, TWIN_FAULTS if row.twin else PRINTED_RESULT_FAULTS)
        if rng.random() < fault_rate:
            fault = rng.choice(HEADER_FAULTS)
            for row in report:
                row.cells["_header_fault"] = fault
                if row.expected == "accepted" or fault != "missing_sex":
                    row.set_aside("needs_review", f"fault: {fault}")


def _write_long(rows: list[Row], writer) -> list[tuple[int, str]]:
    writer.writerow(REPORT_HEADER)
    writer.writerows(
        [row.cells[column] for column in REPORT_HEADER if column != row.cells.get("_drop")]
        + ([row.cells["_extra"]] if "_extra" in row.cells else [])
        for row in rows
    )
    return [(index + 2, "") for index in range(len(rows))]


def _write_wide(rows: list[Row], writer) -> list[tuple[int, str]]:
    """One line per visit and one column per test name and unit, in order of first use. Names that
    differ only in case ("Na", "NA") share a column, as the parser would reject them as one column
    written twice."""
    spellings: dict[str, str] = {}
    for row in rows:
        header = f"{row.cells['test']} [{row.cells['unit']}]"
        spellings.setdefault(" ".join(header.lower().split()), header)

    def column_of(row: Row) -> str:
        return spellings[" ".join(f"{row.cells['test']} [{row.cells['unit']}]".lower().split())]

    lines: dict[str, list[Row]] = {}
    for row in rows:
        lines.setdefault(row.report, []).append(row)
    columns = list(spellings.values())
    writer.writerow([*PATIENT_FIELDS, *columns])

    places = {}
    for number, line in enumerate(lines.values(), start=2):
        values = {}
        for row in line:
            assert column_of(row) not in values, f"{row.report} has two results for {column_of(row)}"
            values[column_of(row)] = row.cells["value"]
            # A line with the wrong number of cells is one record with no column (D-035).
            places[id(row)] = (number, "" if {"_extra", "_drop"} & line[0].cells.keys() else column_of(row))
        first = line[0].cells
        writer.writerow(
            [first[f] for f in PATIENT_FIELDS if f != first.get("_drop")]
            + [values.get(column, "") for column in columns]
            + ([first["_extra"]] if "_extra" in first else [])
        )
    return [places[id(row)] for row in rows]


def write(rows: list[Row], out_dir: Path, layout: str = "l1") -> None:
    if layout in PRINTED_LAYOUTS:
        _write_printed(rows, out_dir, layout)
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "report.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        places = (_write_long if layout == "l1" else _write_wide)(rows, writer)
    with (out_dir / "answer_key.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(KEY_HEADER)
        writer.writerows(
            [source_row, source_column, row.expected, *(row.patient.get(f, "") for f in PATIENT_FIELDS),
             row.code, row.comparator, row.value, row.note]
            for (source_row, source_column), row in zip(places, rows, strict=True)
        )


# --- Printed reports (L3, L4) ---------------------------------------------------------------------

PRINTED_KEY_HEADER = ["file", "test", "unit", "expected", *PATIENT_FIELDS, "biomarker_code", "comparator", "value",
                      "note"]
PANEL_TITLES = {
    "liver": "LIVER FUNCTION TEST (LFT)", "renal": "RENAL FUNCTION", "electrolytes": "ELECTROLYTES",
    "lipids": "LIPID PROFILE", "glycaemic": "BLOOD GLUCOSE & GLYCATED HAEMOGLOBIN",
}
PANEL_OF = {code: panel for panel, codes in PANELS.items() for code in codes} | {
    "GLU_F": "glycaemic", "GLU_R": "glycaemic", "HBA1C": "glycaemic"}
# Title, column headings and grid lines of each sample template's style (D-029). t5 is the slip.
PRINTED_STYLES = {
    "t1": (["LAGOS METROPOLITAN UNIVERSITY TEACHING HOSPITAL (LMUTH)", "DEPARTMENT OF CHEMICAL PATHOLOGY"],
           ["Investigation", "Result", "Unit", "Flag", "Adult Reference Interval"], True),
    "t2": (["MAINLAND GENERAL HOSPITAL - PATHOLOGY LABORATORY", "CLINICAL BIOCHEMISTRY RESULT SHEET"],
           ["TEST PARAMETERS", "PATIENT VALUE", "UNITS", "NORMAL RANGE"], False),
    "t3": (["LIFECARE MEDICAL DIAGNOSTICS & BIOMEDICAL SERVICES LTD."],
           ["Test Name", "Result", "Units", "Remark", "Reference Value (Kit Insert)"], True),
    "t4": (["APEXCARE REFERENCE LABORATORIES NIGERIA"],
           ["Assay Code / Name", "Result", "Units", "Flag", "Reference Interval"], True),
    "t5": (["MINDRAY BS-240 AUTO ANALYSER", "BIOCHEMISTRY DEPT SLIP"], ["ITEM", "RESULT", "UNIT", "FLAG", "REF.R"],
           False),
}


def _report_documents():
    """The printing helpers, which need reportlab, a development dependency. Imported only for L3
    and L4, from this script's own folder."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import report_documents  # noqa: PLC0415

    return report_documents


def _day_first(iso: str, separator: str = "/") -> str:
    return date.fromisoformat(iso[:10]).strftime(f"%d{separator}%m{separator}%Y")


def _printed_header(style: str, first: Row, rng: random.Random) -> list[tuple[str, str]]:
    """The header block of one report in the style of sample template 1 to 5 (D-029). The values
    are the row's own, printed as these labs print them: dates day first, "54 Yrs", "Male". A
    header fault leaves a value out or prints a date that doesn't exist."""
    cells, fault = first.cells, first.cells.get("_header_fault", "")
    ref = "" if fault == "no_hospital_number" else cells["patient_ref"]
    sex = "" if fault == "missing_sex" else cells["sex"]
    long_sex = {"M": "Male", "F": "Female"}.get(sex, "")
    collected, time = cells["collected_at"], cells["collected_at"][11:16]
    separator = "-" if style == "t3" else "/"
    when = _day_first(collected, separator)
    if fault == "impossible_date":
        when = f"31{separator}02{separator}{collected[:4]}"
    dob = _day_first(cells["dob"]) if cells["dob"] else ""
    age = cells["age"]
    years = f"{age} Yrs" if age.isdigit() else age
    name = "SYNTHETIC PATIENT"
    if style == "t1":
        twelve = datetime.strptime(time, "%H:%M").strftime("%I:%M %p") if time else ""
        return [("Patient Name", name), ("Lab Accession No", f"CHM/26/{rng.randint(1000, 99999):05d}"),
                ("Hospital No", ref), ("Sample Collected", f"{when}  {twelve}".strip()),
                ("Age / DOB", " ".join(p for p in (years, f"(DOB: {dob})" if dob else "") if p)),
                ("Report Authorised", when), ("Sex", long_sex)]
    if style == "t2":
        return [("SURNAME & OTHER NAMES", name), ("DATE", f"{when} {time}".strip()), ("AGE", age), ("SEX", sex),
                ("HOSP / LAB NO", ref), ("DOB", dob), ("WARD / CLINIC", "GOPD")]
    if style == "t3":
        age_years = f"{age} Years" if age.isdigit() else age
        return [("Patient Name", name), ("Sample Date", f"{when} {time}".strip()),
                ("Age / Gender", " / ".join(p for p in (age_years, long_sex) if p)), ("Report Date", when),
                ("Date of Birth", dob), ("Patient ID", ref)]
    if style == "t4":
        dob_age = " ".join(p for p in (dob, f"({years})" if age else "") if p)
        return [("Patient ID / Name", f"{ref} / {name}" if ref else name), ("Collected", f"{when} {time}".strip()),
                ("DOB / Age / Sex", " / ".join(p for p in (dob_age, long_sex) if p)), ("Reported", when)]
    return [("SAMPLE ID", f"{rng.randint(1, 9999):04d}"), ("POS", f"A-{rng.randint(1, 40)}"), ("PAT ID", ref),
            ("SEX", sex), ("AGE", age), ("DOB", dob), ("DATE", when), ("TIME", time)]


def _printed_report(report: list[Row], style: str, rng: random.Random):
    title, columns, ruled = PRINTED_STYLES[style]
    rows: list[list[str]] = []
    panel = None
    for row in report:
        this_panel = PANEL_OF.get(row.marker_code or row.code)
        if style != "t5" and this_panel and this_panel != panel:
            rows.append([PANEL_TITLES[this_panel]])
            panel = this_panel
        test, value, unit = row.cells["test"], row.cells["value"], row.cells["unit"]
        mark = rng.choice(("", "", "", "H", "L"))  # the lab's own flag, which the parser ignores
        if style == "t2":
            rows.append([test, f"{value} ({mark})" if mark else value, unit, ""])
        elif style == "t3":
            rows.append([test, value, unit, {"H": "High", "L": "Low"}.get(mark, "Normal"), ""])
        else:
            rows.append([test, value, unit, mark, ""])
    footer = ["* END OF ANALYSER PRINT-OUT *"] if style == "t5" else [
        "Comment: synthetic report for testing; no real patient data.", "Reviewed By: MLS (synthetic)"]
    header = [(label, value) for label, value in _printed_header(style, report[0], rng) if value]
    return _report_documents().PrintedReport(title=title, header=header, columns=columns, rows=rows,
                                             footer=footer, ruled=ruled)


def _write_printed(rows: list[Row], out_dir: Path, layout: str) -> None:
    """One file per report in reports/, and an answer key that finds each result by its file,
    its printed test name and its unit."""
    documents = _report_documents()
    (out_dir / "reports").mkdir(parents=True, exist_ok=True)
    reports: dict[str, list[Row]] = {}
    for row in rows:
        reports.setdefault(row.report, []).append(row)
    files: dict[int, str] = {}
    for number, (report_id, report) in enumerate(reports.items(), start=1):
        rng = random.Random(report_id)  # the same report always prints the same way
        style = "t5" if layout == "l4" else rng.choice(("t1", "t2", "t3", "t4"))
        printed = _printed_report(report, style, rng)
        name = f"report_{number:04d}." + ("pdf" if layout == "l3" else "txt")
        if layout == "l3":
            (out_dir / "reports" / name).write_bytes(documents.render_pdf(printed))
        else:
            (out_dir / "reports" / name).write_text(documents.render_slip(printed), encoding="utf-8")
        files |= {id(row): name for row in report}
    with (out_dir / "answer_key.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(PRINTED_KEY_HEADER)
        writer.writerows(
            [files[id(row)], row.cells["test"], row.cells["unit"], row.expected,
             *(row.patient.get(f, "") for f in PATIENT_FIELDS), row.code, row.comparator, row.value, row.note]
            for row in rows
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--layout", choices=("l1", "l2", "l3", "l4"), default="l1",
                        help="l1: one row per result; l2: one row per visit, one column per test; "
                             "l3: one PDF per visit; l4: one analyser slip per visit")
    parser.add_argument("--seed", type=int, default=42, help="same seed gives the same files")
    parser.add_argument("--patients", type=int, default=25)
    parser.add_argument("--fault-rate", type=float, default=0.06, help="share of result rows given a fault")
    parser.add_argument("--out", type=Path, required=True, help="output folder")
    parser.add_argument("--prefix", default="SYN",
                        help="patient references start with this, so files for another database don't meet its patients")
    args = parser.parse_args()

    rows = generate(args.seed, args.patients, args.fault_rate, args.layout, args.prefix)
    write(rows, args.out, args.layout)
    counts = {kind: sum(row.expected == kind for row in rows)
              for kind in ("accepted", "needs_review", "out_of_scope", "duplicate")}
    print(f"Wrote {len(rows)} results in {args.layout.upper()} to {args.out}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
