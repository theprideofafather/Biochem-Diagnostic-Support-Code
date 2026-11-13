"""Reference data the normaliser needs: biomarkers, aliases, unit conversions, out-of-scope tests.

The same shapes are built from the seed CSV files or from PostgreSQL (`app.services.reference`),
through one function that checks them, so the parser and normaliser never see unchecked data.
"""

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


def normalise_name(text: str) -> str:
    """Lower-case and collapse whitespace. Matching on the result is exact, never by substring."""
    return " ".join(text.lower().split())


# Semi-quantitative levels GeneXpert MTB/RIF prints after "MTB DETECTED" (very low, low, medium,
# high). They don't change the answer, so they are left out when the wording is matched (D-145);
# the lab's own text is kept as printed. "Trace" is not among them: only Xpert Ultra prints it, and
# Ultra is out of scope, so such a result goes to review (Gemini review 68).
ANSWER_LEVEL_WORDS = frozenset({"very", "low", "medium", "high"})


def normalise_answer(text: str) -> str:
    """A coded result's wording, for matching: lower case, punctuation as spaces (but "+" kept, as
    in "2+"), and the semi-quantitative level words left out. Matching on the result is exact."""
    words = re.sub(r"[^a-z0-9+]+", " ", text.lower()).split()
    return " ".join(w for w in words if w not in ANSWER_LEVEL_WORDS)


def normalise_unit(text: str) -> str:
    """Lower-case, drop whitespace, and treat both micro characters (µ and μ) as "u"."""
    return "".join(text.split()).lower().replace("µ", "u").replace("μ", "u")


@dataclass(frozen=True)
class Biomarker:
    code: str
    name: str
    canonical_unit: str
    places: int  # decimal places a converted value is rounded to (D-023)
    plausible_min: Decimal
    plausible_max: Decimal


@dataclass(frozen=True)
class Alias:
    biomarker_code: str
    measured_as: str


@dataclass(frozen=True)
class Conversion:
    biomarker_code: str
    measured_as: str
    from_unit: str
    multiplier: Decimal
    offset: Decimal
    source: str

    def apply(self, value: Decimal) -> Decimal:
        return value * self.multiplier + self.offset

    @property
    def is_identity(self) -> bool:
        """True when the value is already in the canonical unit (or one equal to it, e.g. mEq/L)."""
        return (self.multiplier, self.offset) == (1, 0)


@dataclass(frozen=True)
class PrintedRangeCheck:
    """A printed reference range that shows the value is really another measurement, e.g. urea in
    mg/dL printed beside a BUN range (Stage 3, A2; D-052)."""

    max_upper: Decimal  # a printed upper limit at or below this sends the result to review
    reason: str
    source: str


@dataclass(frozen=True)
class ReferenceData:
    biomarkers: dict[str, Biomarker]
    aliases: dict[str, Alias]
    conversions: dict[tuple[str, str, str], Conversion]
    out_of_scope: dict[str, str]
    printed_range_checks: dict[tuple[str, str, str], PrintedRangeCheck]  # keyed like conversions
    # Coded tests (D-145): each one's answers by rank, and the wordings labs print for them. A
    # wording maps to a rank, or to the reason it goes to review (an invalid GeneXpert run).
    answers: dict[str, dict[int, str]]
    answer_names: dict[tuple[str, str], int | str]

    def is_coded(self, code: str) -> bool:
        return code in self.answers

    @property
    def units(self) -> frozenset[str]:
        """Every accepted unit, normalised."""
        return frozenset(unit for _, _, unit in self.conversions)


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            {key: value.strip() for key, value in row.items()}
            for row in csv.DictReader(file)
        ]


# Each table as rows of text, keyed by seed file name. The database loader produces the same shape.
Tables = dict[str, list[dict[str, str]]]
SEED_FILES = ("biomarkers", "biomarker_aliases", "unit_conversions", "out_of_scope_tests", "printed_range_checks",
              "coded_answers", "coded_answer_names")


def read_seed_tables(seeds_dir: Path) -> Tables:
    return {name: read_rows(seeds_dir / f"{name}.csv") for name in SEED_FILES}


def load_reference_data(seeds_dir: Path) -> ReferenceData:
    return build_reference_data(read_seed_tables(seeds_dir))


def build_reference_data(tables: Tables) -> ReferenceData:
    """Build and cross-check the reference data. Raises ValueError if it is inconsistent."""
    biomarkers: dict[str, Biomarker] = {}
    for row in tables["biomarkers"]:
        if row["code"] in biomarkers:
            raise ValueError(f"Duplicate biomarker code {row['code']!r}")
        biomarker = Biomarker(
            code=row["code"],
            name=row["name"],
            canonical_unit=row["canonical_unit"],
            places=int(row["canonical_places"]),
            plausible_min=Decimal(row["plausible_min"]),
            plausible_max=Decimal(row["plausible_max"]),
        )
        if biomarker.places < 0:
            raise ValueError(f"Biomarker {biomarker.code!r} has negative canonical_places")
        if biomarker.plausible_min >= biomarker.plausible_max:
            raise ValueError(f"Biomarker {biomarker.code!r} needs plausible_min below plausible_max")
        biomarkers[biomarker.code] = biomarker

    aliases: dict[str, Alias] = {}
    for row in tables["biomarker_aliases"]:
        key = normalise_name(row["alias"])
        if key in aliases:
            raise ValueError(f"Duplicate alias {row['alias']!r}")
        if row["biomarker_code"] not in biomarkers:
            raise ValueError(f"Alias {row['alias']!r} names unknown biomarker {row['biomarker_code']!r}")
        aliases[key] = Alias(row["biomarker_code"], row["measured_as"])

    conversions: dict[tuple[str, str, str], Conversion] = {}
    for row in tables["unit_conversions"]:
        conversion = Conversion(
            biomarker_code=row["biomarker_code"],
            measured_as=row["measured_as"],
            from_unit=row["from_unit"],
            multiplier=Decimal(row["multiplier"]),
            offset=Decimal(row["offset"]),
            source=row["source"],
        )
        key = (conversion.biomarker_code, conversion.measured_as, normalise_unit(conversion.from_unit))
        if key in conversions:
            raise ValueError(f"Duplicate conversion {key}")
        if conversion.biomarker_code not in biomarkers:
            raise ValueError(f"Conversion names unknown biomarker {conversion.biomarker_code!r}")
        # A positive multiplier keeps "<" and ">" pointing the same way after conversion.
        if conversion.multiplier <= 0:
            raise ValueError(f"Conversion {key} must have a positive multiplier")
        if not conversion.source:
            raise ValueError(f"Conversion {key} has no source")
        conversions[key] = conversion

    # An alias with no accepted unit would send every row that uses it to review.
    convertible = {(code, measured_as) for code, measured_as, _ in conversions}
    for name, alias in aliases.items():
        if (alias.biomarker_code, alias.measured_as) not in convertible:
            raise ValueError(f"Alias {name!r} has no unit conversion for {alias.measured_as!r}")

    out_of_scope: dict[str, str] = {}
    for row in tables["out_of_scope_tests"]:
        key = normalise_name(row["name"])
        if key in aliases:
            raise ValueError(f"{row['name']!r} is both an alias and out of scope")
        out_of_scope[key] = row["reason"]

    printed_range_checks: dict[tuple[str, str, str], PrintedRangeCheck] = {}
    for row in tables["printed_range_checks"]:
        key = (row["biomarker_code"], row["measured_as"], normalise_unit(row["from_unit"]))
        if key not in conversions:
            raise ValueError(f"Printed-range check {key} is for a unit that is not accepted")
        if key in printed_range_checks:
            raise ValueError(f"Duplicate printed-range check {key}")
        check = PrintedRangeCheck(Decimal(row["max_printed_upper"]), row["reason"], row["source"])
        if check.max_upper <= 0 or not check.reason or not check.source:
            raise ValueError(f"Printed-range check {key} needs a positive limit, a reason and a source")
        printed_range_checks[key] = check

    answers, answer_names = _coded_answers(tables, biomarkers, conversions)
    return ReferenceData(biomarkers, aliases, conversions, out_of_scope, printed_range_checks, answers, answer_names)


def _coded_answers(tables: Tables, biomarkers: dict[str, Biomarker],
                   conversions: dict[tuple[str, str, str], Conversion]) -> tuple[dict, dict]:
    """The coded tests' answer scales and wordings, checked (D-145). A coded test stores the rank
    of its answer as its value, so its ranks run 1, 2, 3... with no gap, its plausible limits are
    exactly the first and last rank, and it is never rounded. It has one conversion, for no unit."""
    answers: dict[str, dict[int, str]] = {}
    for row in tables["coded_answers"]:
        code = row["biomarker_code"]
        if code not in biomarkers:
            raise ValueError(f"Coded answer names unknown biomarker {code!r}")
        rank = int(row["rank"])
        if rank in answers.setdefault(code, {}):
            raise ValueError(f"{code} has rank {rank} twice")
        if not row["label"] or not row["source"]:
            raise ValueError(f"{code} rank {rank} needs a label and a source")
        answers[code][rank] = row["label"]
    for code, scale in answers.items():
        b = biomarkers[code]
        if sorted(scale) != list(range(1, len(scale) + 1)) or len(scale) < 2:
            raise ValueError(f"{code}'s ranks must run 1, 2, 3... with no gap")
        if (b.plausible_min, b.plausible_max, b.places) != (1, len(scale), 0):
            raise ValueError(f"{code} is coded: plausible limits must be 1 and {len(scale)}, with 0 places")
        if (code, "standard", "") not in conversions or len([k for k in conversions if k[0] == code]) != 1:
            raise ValueError(f"{code} is coded: it needs exactly one conversion, for no unit")
    names: dict[tuple[str, str], int | str] = {}
    for row in tables["coded_answer_names"]:
        code = row["biomarker_code"]
        if code not in answers:
            raise ValueError(f"Wording {row['wording']!r} is for {code!r}, which is not a coded test")
        key = (code, normalise_answer(row["wording"]))
        if not key[1] or key in names:
            raise ValueError(f"Wording {row['wording']!r} for {code} is empty or repeated")
        if bool(row["rank"]) == bool(row["review_reason"]):
            raise ValueError(f"Wording {row['wording']!r} for {code} needs a rank or a review reason, not both")
        if row["rank"] and int(row["rank"]) not in answers[code]:
            raise ValueError(f"Wording {row['wording']!r} for {code} names rank {row['rank']}, which has no answer")
        names[key] = int(row["rank"]) if row["rank"] else row["review_reason"]
    for code, scale in answers.items():
        named = {v for (c, _), v in names.items() if c == code and isinstance(v, int)}
        if named != set(scale):
            raise ValueError(f"Every answer of {code} needs at least one wording")
    return answers, names
