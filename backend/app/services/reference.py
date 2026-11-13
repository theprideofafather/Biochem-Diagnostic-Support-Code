"""Reference data in the database: seeding it from backend/seeds, and reading it back for the
normaliser. Reference ranges are versioned, never overwritten (D-002).

Seeding only adds what is missing. A row that already exists with other values is listed, not
changed, because an admin may have changed it on purpose; ranges are the one exception, and only
when asked (`update_ranges`): the old row is retired and the new one added (D-040).
"""

from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.ranges import ConventionalLimits
from app.ingestion.normalise import ADULT_AGE_YEARS, MAX_AGE_YEARS
from app.ingestion.reference_data import (
    ReferenceData,
    Tables,
    build_reference_data,
    normalise_answer,
    normalise_name,
    normalise_unit,
    read_rows,
    read_seed_tables,
)
from app.models import (
    Biomarker,
    BiomarkerAlias,
    CodedAnswer,
    CodedAnswerName,
    OutOfScopeTestName,
    Panel,
    PrintedRangeCheck,
    RangeSex,
    ReferenceRange,
    UnitConversion,
    User,
)
from app.config import get_settings
from app.services import audit
from app.services.analysis_settings import (
    check_rule_reviews,
    read_rule_seeds,
    read_threshold_seeds,
    seed_rules,
    seed_thresholds,
)

ADULT_AGES = (ADULT_AGE_YEARS, MAX_AGE_YEARS + 1)  # inclusive start, exclusive end


@dataclass(frozen=True)
class RangeSeed:
    biomarker_code: str
    sex: RangeSex
    age_min_years: int
    age_max_years: int
    low: Decimal | None
    high: Decimal | None
    high_is_cutoff: bool
    critical_low: Decimal | None
    critical_high: Decimal | None
    source: str
    conventional: ConventionalLimits | None = None  # D-075

    @property
    def key(self) -> tuple[str, RangeSex, int, int]:
        return self.biomarker_code, self.sex, self.age_min_years, self.age_max_years

    @property
    def limits(self) -> tuple:
        return (self.low, self.high, self.high_is_cutoff, self.critical_low, self.critical_high, self.source,
                self.conventional)

    def describe(self) -> str:
        return f"{self.biomarker_code} {self.sex} {self.age_min_years}–{self.age_max_years - 1} years"


def _overlap(a_sex: RangeSex, a_ages: tuple[int, int], b_sex: RangeSex, b_ages: tuple[int, int]) -> bool:
    sexes = a_sex == b_sex or RangeSex.ANY in (a_sex, b_sex)
    return sexes and a_ages[0] < b_ages[1] and b_ages[0] < a_ages[1]


def _decimal(text: str, what: str) -> Decimal | None:
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{what}: {text!r} is not a number") from None
    if not value.is_finite():  # "Infinity" and "NaN" parse, then break comparisons (Gemini review 19, R19-01)
        raise ValueError(f"{what}: {text!r} is not a number")
    return value


def _order_problems(low: Decimal | None, high: Decimal | None, critical_low: Decimal | None,
                    critical_high: Decimal | None) -> list[tuple[bool, str]]:
    return [
        (None not in (low, high) and low >= high, "low must be below high"),
        (None not in (critical_low, low) and critical_low > low, "critical low above low"),
        (None not in (critical_high, high) and critical_high < high, "critical high below high"),
        (None not in (critical_low, critical_high) and critical_low >= critical_high,
         "critical low must be below critical high"),
        # With one side of the interval open, the critical limits must still face the right way
        # (Gemini review 11, R11-04).
        (None not in (critical_low, high) and critical_low >= high, "critical low not below high"),
        (None not in (low, critical_high) and low >= critical_high, "low not below critical high"),
    ]


CONVENTIONAL_TOLERANCE = Decimal("0.02")


def _conventional(row: dict[str, str], seed: RangeSeed, ref: ReferenceData, where: str) -> ConventionalLimits | None:
    """The range's limits in a conventional unit, if the row gives them (D-075). They are the same
    limits as the guideline writes them, so each must exist exactly when the canonical one does,
    face the same way, and convert to within 2% of it. Comparing as printed is right only when the
    canonical limit is that figure rounded: 150 mg/dL is 1.6935, given as 1.70 (0.4%); the widest
    seeded is LDL, 1.1%. A different limit, such as HDL's 40 mg/dL against the scientist's 1.00
    mmol/L (3.4%), is refused, and so is a slip such as 15 for 150 (D-082)."""
    names = ("conventional_low", "conventional_high", "conventional_critical_low", "conventional_critical_high")
    unit = row.get("conventional_unit", "").strip()
    limits = [_decimal(row.get(name, ""), f"{where}, {name}") for name in names]
    if not unit:
        if any(limit is not None for limit in limits):
            raise ValueError(f"{where}: conventional limits need a conventional unit")
        return None
    conversion = ref.conversions.get((seed.biomarker_code, "standard", normalise_unit(unit)))
    biomarker = ref.biomarkers[seed.biomarker_code]
    if conversion is None or normalise_unit(unit) == normalise_unit(biomarker.canonical_unit):
        raise ValueError(f"{where}: {unit!r} is not a conventional unit accepted for {seed.biomarker_code}")
    canonical = (seed.low, seed.high, seed.critical_low, seed.critical_high)
    for name, limit, same in zip(names, limits, canonical):
        what = name.removeprefix("conventional_")
        if (limit is None) != (same is None):
            raise ValueError(f"{where}: {name} must be given exactly when {what} is")
        if limit is not None and abs(limit * conversion.multiplier + conversion.offset - same) > CONVENTIONAL_TOLERANCE * same:
            raise ValueError(f"{where}: {name} {limit} {unit} is not within 2% of {what} {same} {biomarker.canonical_unit}")
    for failed, message in _order_problems(*limits):
        if failed:
            raise ValueError(f"{where}: conventional limits: {message}")
    return ConventionalLimits(conversion.from_unit, *limits)


def check_range_row(row: dict[str, str], ref: ReferenceData, where: str) -> RangeSeed:
    """One range, checked the way the database would and more. Used for the seed file and for a
    range an admin adds (D-056), so both pass the same checks. Raises ValueError with the reason."""
    code = row["biomarker_code"]
    biomarker = ref.biomarkers.get(code)
    if biomarker is None:
        raise ValueError(f"{where}: unknown biomarker {code!r}")
    try:
        sex = RangeSex(row["sex"])
        ages = int(row["age_min_years"]), int(row["age_max_years"])
    except ValueError:
        raise ValueError(f"{where}: sex must be M, F or any, and ages whole numbers") from None
    if row["high_is_cutoff"] not in ("true", "false"):
        raise ValueError(f"{where}: high_is_cutoff must be true or false")
    seed = RangeSeed(code, sex, *ages, *(_decimal(row[c], f"{where}, {c}") for c in ("low", "high")),
                     row["high_is_cutoff"] == "true",
                     *(_decimal(row[c], f"{where}, {c}") for c in ("critical_low", "critical_high")),
                     row["source"])
    limits = [seed.low, seed.high, seed.critical_low, seed.critical_high]
    problems = [
        (not seed.age_min_years < seed.age_max_years, "ages must have min below max"),
        # Adults only (D-019); this also keeps the ages inside the database's smallint (R19-01).
        (not ADULT_AGES[0] <= seed.age_min_years < seed.age_max_years <= ADULT_AGES[1],
         f"ages must lie within the adult years {ADULT_AGES[0]}–{ADULT_AGES[1] - 1}"),
        (all(limit is None for limit in limits), "needs at least one limit"),
        *_order_problems(*limits),
        # A limit outside the plausible range could never be reached: such a value is quarantined
        # as a typing error before it is flagged (D-024, D-029).
        (any(limit is not None and not biomarker.plausible_min <= limit <= biomarker.plausible_max for limit in limits),
         f"a limit lies outside {code}'s plausible range {biomarker.plausible_min}–{biomarker.plausible_max}"),
        (seed.high_is_cutoff and seed.high is None, "a cut-off needs a high limit"),
        (not seed.source, "needs a source"),
        # Converted values are rounded to canonical_places, so a limit with more places could
        # never be met exactly (D-023).
        (any(limit is not None and -limit.as_tuple().exponent > biomarker.places for limit in limits),
         f"a limit has more than the {biomarker.places} decimal places {code} is rounded to"),
    ]
    for failed, message in problems:
        if failed:
            raise ValueError(f"{where}: {message}")
    return replace(seed, conventional=_conventional(row, seed, ref, where))


def adult_gaps(ranges: list[tuple[RangeSex, int, int]]) -> list[tuple[RangeSex, int]]:
    """For one biomarker's ranges (sex, first age, age after the last), each sex and the first adult
    age no range covers. Empty when every adult of each sex has a range."""
    gaps = []
    for sex in (RangeSex.M, RangeSex.F):
        start = ADULT_AGES[0]
        for low, high in sorted((low, high) for s, low, high in ranges if s in (sex, RangeSex.ANY)):
            if low <= start < high:
                start = high
        if start < ADULT_AGES[1]:
            gaps.append((sex, start))
    return gaps


def parse_range_rows(rows: list[dict[str, str]], ref: ReferenceData) -> list[RangeSeed]:
    """Check the range rows: each as check_range_row does, no two may overlap, and every biomarker
    needs a range for every adult of each sex, or results would silently get no range at all.
    Raises ValueError on the first problem."""
    seeds = []
    for number, row in enumerate(rows, start=2):  # line 1 is the header
        where = f"reference_ranges.csv line {number}"
        seed = check_range_row(row, ref, where)
        code, sex, ages = seed.biomarker_code, seed.sex, seed.key[2:]
        for other in seeds:
            if other.biomarker_code == code and _overlap(other.sex, other.key[2:], sex, ages):
                raise ValueError(f"{where}: overlaps {other.describe()}")
        seeds.append(seed)

    for code in ref.biomarkers:
        for sex, start in adult_gaps([s.key[1:] for s in seeds if s.biomarker_code == code]):
            raise ValueError(f"reference_ranges.csv: no {code} range for sex {sex} from age {start}")
    return seeds


def read_range_seeds(seeds_dir: Path, ref: ReferenceData) -> list[RangeSeed]:
    return parse_range_rows(read_rows(seeds_dir / "reference_ranges.csv"), ref)


def _overlapping_active(session: Session, seed: RangeSeed, biomarker_id: int) -> list[ReferenceRange]:
    active = session.scalars(select(ReferenceRange).where(
        ReferenceRange.biomarker_id == biomarker_id, ReferenceRange.retired_at.is_(None))).all()
    return [r for r in active if _overlap(r.sex, (r.age_min_years, r.age_max_years),
                                          seed.sex, (seed.age_min_years, seed.age_max_years))]


def stored_conventional(r: ReferenceRange) -> ConventionalLimits | None:
    if r.conventional_unit is None:
        return None
    return ConventionalLimits(r.conventional_unit, r.conventional_low, r.conventional_high,
                              r.conventional_critical_low, r.conventional_critical_high)


def _stored_limits(r: ReferenceRange) -> tuple:
    return r.low, r.high, r.high_is_cutoff, r.critical_low, r.critical_high, r.source, stored_conventional(r)


def _describe_stored(r: ReferenceRange) -> str:
    return f"{r.sex} {r.age_min_years}–{r.age_max_years - 1} years {_stored_limits(r)}"


def add_range(session: Session, seed: RangeSeed, biomarker_id: int, user: User,
              replacing: list[ReferenceRange] = ()) -> ReferenceRange:
    """Add a range, retiring the ones it replaces. Overlapping active ranges are refused here, as
    the database only refuses exact duplicates (DESIGN §3)."""
    for other in _overlapping_active(session, seed, biomarker_id):
        if other not in replacing:
            raise ValueError(f"{seed.describe()} overlaps active range {other.id}")
    for old in replacing:
        old.retired_at = func.now()  # the transaction's time, so it can't precede valid_from
    session.flush()
    row = ReferenceRange(
        biomarker_id=biomarker_id, sex=seed.sex, age_min_years=seed.age_min_years, age_max_years=seed.age_max_years,
        low=seed.low, high=seed.high, high_is_cutoff=seed.high_is_cutoff, critical_low=seed.critical_low,
        critical_high=seed.critical_high, source=seed.source, created_by=user.id,
    )
    if c := seed.conventional:
        row.conventional_unit, row.conventional_low, row.conventional_high = c.unit, c.low, c.high
        row.conventional_critical_low, row.conventional_critical_high = c.critical_low, c.critical_high
    session.add(row)
    session.flush()
    return row


@dataclass
class SeedReport:
    added: Counter[str] = field(default_factory=Counter)
    ranges_replaced: int = 0
    thresholds_replaced: int = 0
    rules_replaced: int = 0
    printed_checks_updated: int = 0
    differences: list[str] = field(default_factory=list)  # existing rows that differ; left unchanged


def _differ(what: str, stored: tuple, seeded: tuple, report: SeedReport) -> None:
    if stored != seeded:
        report.differences.append(f"{what}: database has {stored}, seed file has {seeded}")


def seed_reference_data(session: Session, seeds_dir: Path, user: User, update_ranges: bool = False,
                        update_thresholds: bool = False, update_rules: bool = False) -> SeedReport:
    """Load the seed files into the database. Every file is checked first, so a bad file changes
    nothing. The caller commits."""
    tables = read_seed_tables(seeds_dir)
    ref = build_reference_data(tables)
    ranges = read_range_seeds(seeds_dir, ref)
    thresholds = read_threshold_seeds(seeds_dir, ref)
    rules = read_rule_seeds(seeds_dir, ref)
    if update_rules:
        check_rule_reviews(session, rules, get_settings().lab_timezone)
    report = SeedReport()

    biomarkers = {b.code: b for b in session.scalars(select(Biomarker))}
    for order, row in enumerate(tables["biomarkers"], start=1):
        values = (row["name"], Panel(row["panel"]), row["canonical_unit"], int(row["canonical_places"]),
                  Decimal(row["plausible_min"]), Decimal(row["plausible_max"]), row["loinc_code"] or None)
        stored = biomarkers.get(row["code"])
        if stored is None:
            stored = Biomarker(code=row["code"], name=values[0], panel=values[1], canonical_unit=values[2],
                               canonical_places=values[3], plausible_min=values[4], plausible_max=values[5],
                               loinc_code=values[6], display_order=order)
            session.add(stored)
            biomarkers[row["code"]] = stored
            report.added["biomarkers"] += 1
        else:
            _differ(f"biomarker {row['code']}", (stored.name, stored.panel, stored.canonical_unit, stored.canonical_places,
                                                 stored.plausible_min, stored.plausible_max, stored.loinc_code),
                    values, report)
    session.flush()
    ids = {code: b.id for code, b in biomarkers.items()}
    codes = {b.id: code for code, b in biomarkers.items()}

    aliases = {a.alias: a for a in session.scalars(select(BiomarkerAlias))}
    for row in tables["biomarker_aliases"]:
        name = normalise_name(row["alias"])
        stored = aliases.get(name)
        if stored is None:
            session.add(BiomarkerAlias(biomarker_id=ids[row["biomarker_code"]], alias=name, measured_as=row["measured_as"]))
            report.added["aliases"] += 1
        else:
            _differ(f"alias {name!r}", (codes[stored.biomarker_id], stored.measured_as),
                    (row["biomarker_code"], row["measured_as"]), report)

    conversions = {(codes[c.biomarker_id], c.measured_as, c.from_unit): c for c in session.scalars(select(UnitConversion))}
    for row in tables["unit_conversions"]:
        key = (row["biomarker_code"], row["measured_as"], row["from_unit"])
        values = (Decimal(row["multiplier"]), Decimal(row["offset"]), row["source"])
        stored = conversions.get(key)
        if stored is None:
            session.add(UnitConversion(biomarker_id=ids[key[0]], measured_as=key[1], from_unit=key[2],
                                       multiplier=values[0], offset=values[1], source=values[2]))
            report.added["unit conversions"] += 1
        else:
            _differ(f"conversion {key}", (stored.multiplier, stored.offset, stored.source), values, report)

    printed = {(codes[c.biomarker_id], c.measured_as, c.from_unit): c for c in session.scalars(select(PrintedRangeCheck))}
    for row in tables["printed_range_checks"]:
        key = (row["biomarker_code"], row["measured_as"], row["from_unit"])
        values = (Decimal(row["max_printed_upper"]), row["reason"], row["source"])
        stored = printed.get(key)
        if stored is None:
            session.add(PrintedRangeCheck(biomarker_id=ids[key[0]], measured_as=key[1], from_unit=key[2],
                                          max_printed_upper=values[0], reason=values[1], source=values[2]))
            report.added["printed-range checks"] += 1
        elif update_ranges and (old := (stored.max_printed_upper, stored.reason, stored.source)) != values:
            # Not versioned and nothing points at these rows (a review reason is copied as text), so
            # the row is changed in place; the audit entry keeps what it said before (D-137).
            stored.max_printed_upper, stored.reason, stored.source = values
            report.printed_checks_updated += 1
            audit.record(session, user, "update_printed_range_check", "printed_range_checks", stored.id,
                         {"before": {"max_printed_upper": str(old[0]), "reason": old[1], "source": old[2]},
                          "after": {"max_printed_upper": str(values[0]), "reason": values[1], "source": values[2]}})
        else:
            _differ(f"printed-range check {key}", (stored.max_printed_upper, stored.reason, stored.source), values, report)

    answers = {(codes[a.biomarker_id], a.rank): a for a in session.scalars(select(CodedAnswer))}
    for row in tables["coded_answers"]:
        key, values = (row["biomarker_code"], int(row["rank"])), (row["label"], row["source"])
        stored = answers.get(key)
        if stored is None:
            session.add(CodedAnswer(biomarker_id=ids[key[0]], rank=key[1], label=values[0], source=values[1]))
            report.added["coded answers"] += 1
        else:
            _differ(f"coded answer {key}", (stored.label, stored.source), values, report)

    wordings = {(codes[w.biomarker_id], w.wording): w for w in session.scalars(select(CodedAnswerName))}
    for row in tables["coded_answer_names"]:
        key = (row["biomarker_code"], normalise_answer(row["wording"]))
        values = (int(row["rank"]) if row["rank"] else None, row["review_reason"] or None)
        stored = wordings.get(key)
        if stored is None:
            session.add(CodedAnswerName(biomarker_id=ids[key[0]], wording=key[1], rank=values[0],
                                        review_reason=values[1]))
            report.added["answer wordings"] += 1
        else:
            _differ(f"answer wording {key}", (stored.rank, stored.review_reason), values, report)

    out_of_scope = {o.name: o for o in session.scalars(select(OutOfScopeTestName))}
    for row in tables["out_of_scope_tests"]:
        name = normalise_name(row["name"])
        stored = out_of_scope.get(name)
        if stored is None:
            session.add(OutOfScopeTestName(name=name, reason=row["reason"]))
            report.added["out-of-scope names"] += 1
        else:
            _differ(f"out-of-scope name {name!r}", (stored.reason,), (row["reason"],), report)
    session.flush()

    for seed in ranges:
        # Compared with every active range it overlaps, not only one with the same sex and ages: a
        # range for both sexes split into men and women overlaps both new rows (Gemini review 11, R11-03).
        overlapping = _overlapping_active(session, seed, ids[seed.biomarker_code])
        if not overlapping:
            add_range(session, seed, ids[seed.biomarker_code], user)
            report.added["reference ranges"] += 1
            continue
        stored = overlapping[0]
        if len(overlapping) == 1 and (stored.sex, stored.age_min_years, stored.age_max_years) == seed.key[1:] \
                and _stored_limits(stored) == seed.limits:
            continue
        if update_ranges:
            add_range(session, seed, ids[seed.biomarker_code], user, replacing=overlapping)
            report.ranges_replaced += len(overlapping)
        else:
            report.differences.append(
                f"range {seed.describe()}: database has {'; '.join(_describe_stored(r) for r in overlapping)}, "
                f"seed file has {seed.limits}")

    seed_thresholds(session, thresholds, ids, user, update_thresholds, report)
    seed_rules(session, rules, get_settings().lab_timezone, update_rules, report)

    audit.record(session, user, "seed_reference_data", "reference_data", None,
                 {"added": dict(report.added), "ranges_replaced": report.ranges_replaced,
                  "thresholds_replaced": report.thresholds_replaced, "rules_replaced": report.rules_replaced,
                  "printed_checks_updated": report.printed_checks_updated,
                  "differences": len(report.differences)})
    session.flush()
    return report


def load_reference_data_from_db(session: Session) -> ReferenceData:
    """The normaliser's reference data, read from the database and checked exactly as the seed
    files are."""
    biomarkers = session.scalars(select(Biomarker).order_by(Biomarker.display_order)).all()
    codes = {b.id: b.code for b in biomarkers}
    tables: Tables = {
        "biomarkers": [
            {"code": b.code, "name": b.name, "canonical_unit": b.canonical_unit,
             "canonical_places": str(b.canonical_places), "plausible_min": str(b.plausible_min),
             "plausible_max": str(b.plausible_max)}
            for b in biomarkers
        ],
        "biomarker_aliases": [
            {"alias": a.alias, "biomarker_code": codes[a.biomarker_id], "measured_as": a.measured_as}
            for a in session.scalars(select(BiomarkerAlias).order_by(BiomarkerAlias.id))
        ],
        "unit_conversions": [
            {"biomarker_code": codes[c.biomarker_id], "measured_as": c.measured_as, "from_unit": c.from_unit,
             "multiplier": str(c.multiplier), "offset": str(c.offset), "source": c.source}
            for c in session.scalars(select(UnitConversion).order_by(UnitConversion.id))
        ],
        "out_of_scope_tests": [
            {"name": o.name, "reason": o.reason}
            for o in session.scalars(select(OutOfScopeTestName).order_by(OutOfScopeTestName.id))
        ],
        "printed_range_checks": [
            {"biomarker_code": codes[c.biomarker_id], "measured_as": c.measured_as, "from_unit": c.from_unit,
             "max_printed_upper": str(c.max_printed_upper), "reason": c.reason, "source": c.source}
            for c in session.scalars(select(PrintedRangeCheck).order_by(PrintedRangeCheck.id))
        ],
        "coded_answers": [
            {"biomarker_code": codes[a.biomarker_id], "rank": str(a.rank), "label": a.label, "source": a.source}
            for a in session.scalars(select(CodedAnswer).order_by(CodedAnswer.id))
        ],
        "coded_answer_names": [
            {"biomarker_code": codes[w.biomarker_id], "wording": w.wording, "rank": "" if w.rank is None else str(w.rank),
             "review_reason": w.review_reason or ""}
            for w in session.scalars(select(CodedAnswerName).order_by(CodedAnswerName.id))
        ],
    }
    return build_reference_data(tables)
