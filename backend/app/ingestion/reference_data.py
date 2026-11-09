"""Reference data the normaliser needs: biomarkers, aliases, unit conversions, out-of-scope tests.

The same shapes are built from the seed CSV files or from PostgreSQL (`app.services.reference`),
through one function that checks them, so the parser and normaliser never see unchecked data.
"""

import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


def normalise_name(text: str) -> str:
    """Lower-case and collapse whitespace. Matching on the result is exact, never by substring."""
    return " ".join(text.lower().split())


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
SEED_FILES = ("biomarkers", "biomarker_aliases", "unit_conversions", "out_of_scope_tests", "printed_range_checks")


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

    return ReferenceData(biomarkers, aliases, conversions, out_of_scope, printed_range_checks)
