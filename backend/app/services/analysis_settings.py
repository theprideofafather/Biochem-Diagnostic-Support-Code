"""Delta and trend thresholds and interpretive comment rules: checking the seed files, loading them
into the database, and reading them back for the analysis (Stage 3, D-047, D-052).

Thresholds and rules are versioned like reference ranges (D-002, D-111): a changed one is retired
and replaced only when asked, and is otherwise listed, not overwritten, as an admin may have
changed it on purpose.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.delta import DeltaRule
from app.analysis.insights import validate_condition
from app.analysis.trend import TrendRule
from app.ingestion.reference_data import ReferenceData, read_rows
from app.models import AnalysisThreshold, DeltaRuleKind, InsightRule, ReviewBasis, User

NO_DELTA_OR_TREND = {"GLU_R"}  # random glucose: critical limits only (D-014)
# The respiratory markers have no delta or trend thresholds yet, so the seed file need not list them:
# CRP and procalcitonin move within hours to days in an acute illness, and pleural fluid is rarely
# sampled twice. An admin may add a sourced threshold for one later, like for any test (D-143,
# Gemini review 66).
THRESHOLDS_OPTIONAL = {"CRP", "PCT", "ADA_PF"}
MAX_DELTA_PCT = 1000
MAX_TREND_POINTS = 100
MAX_DAYS = 3650  # ten years


@dataclass(frozen=True)
class ThresholdSeed:
    biomarker_code: str
    delta_abs: Decimal
    delta_pct: Decimal
    delta_rule: DeltaRuleKind
    delta_max_days: int
    trend_slope_per_30_days: Decimal
    trend_window_n: int
    trend_min_points: int
    trend_min_span_days: int
    trend_max_age_days: int
    delta_source: str
    trend_source: str

    def values(self) -> tuple:
        return (self.delta_abs, self.delta_pct, self.delta_rule, self.delta_max_days, self.trend_slope_per_30_days,
                self.trend_window_n, self.trend_min_points, self.trend_min_span_days, self.trend_max_age_days,
                self.delta_source, self.trend_source)


def _number(text: str, where: str, kind=Decimal):
    try:
        value = kind(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{where}: {text!r} is not a number") from None
    if kind is Decimal and not value.is_finite():  # "Infinity", "NaN" (Gemini review 19, R19-01)
        raise ValueError(f"{where}: {text!r} is not a number")
    if value <= 0:
        raise ValueError(f"{where}: must be above zero")
    return value


def check_threshold_row(row: dict[str, str], ref: ReferenceData, where: str) -> ThresholdSeed:
    """One biomarker's thresholds, checked. Used for the seed file and for thresholds an admin adds
    (D-056), so both pass the same checks. Raises ValueError with the reason."""
    code = row["biomarker_code"]
    if code not in ref.biomarkers:
        raise ValueError(f"{where}: unknown biomarker {code!r}")
    if code in NO_DELTA_OR_TREND:
        raise ValueError(f"{where}: {code} gets no delta or trend check (D-014)")
    if ref.is_coded(code):
        raise ValueError(f"{where}: {code} reports a finding, not a number, so it gets no delta or trend check (D-145)")
    if row["delta_rule"] not in {k.value for k in DeltaRuleKind}:
        raise ValueError(f"{where}: delta_rule must be either or both")
    seed = ThresholdSeed(
        code, _number(row["delta_abs"], f"{where}, delta_abs"), _number(row["delta_pct"], f"{where}, delta_pct"),
        DeltaRuleKind(row["delta_rule"]), _number(row["delta_max_days"], f"{where}, delta_max_days", int),
        _number(row["trend_slope_per_30_days"], f"{where}, trend_slope_per_30_days"),
        *(_number(row[c], f"{where}, {c}", int) for c in ("trend_window_n", "trend_min_points",
                                                          "trend_min_span_days", "trend_max_age_days")),
        row["delta_source"], row["trend_source"])
    if not seed.delta_source or not seed.trend_source:
        raise ValueError(f"{where}: needs a delta source and a trend source")
    if not 2 <= seed.trend_min_points <= seed.trend_window_n:
        raise ValueError(f"{where}: need 2 <= trend_min_points <= trend_window_n")
    if seed.trend_max_age_days < seed.trend_min_span_days:
        raise ValueError(f"{where}: trend_max_age_days is shorter than trend_min_span_days")
    # Upper bounds, so a typing error can't switch a check off in effect, and the days fit the
    # database's columns (Gemini review 19, R19-01). A change larger than the whole plausible span
    # could never happen; ten years is longer than any history this system holds.
    span = ref.biomarkers[code].plausible_max - ref.biomarkers[code].plausible_min
    too_big = [
        (seed.delta_pct > MAX_DELTA_PCT, f"delta_pct above {MAX_DELTA_PCT}"),
        (seed.delta_abs > span, f"delta_abs larger than {code}'s whole plausible span ({span})"),
        (seed.trend_slope_per_30_days > span, f"trend_slope_per_30_days larger than {code}'s plausible span ({span})"),
        (seed.trend_window_n > MAX_TREND_POINTS, f"trend_window_n above {MAX_TREND_POINTS}"),
        (max(seed.delta_max_days, seed.trend_min_span_days, seed.trend_max_age_days) > MAX_DAYS,
         f"a number of days above {MAX_DAYS}"),
    ]
    for failed, message in too_big:
        if failed:
            raise ValueError(f"{where}: {message}")
    if -seed.delta_abs.as_tuple().exponent > ref.biomarkers[code].places:
        raise ValueError(f"{where}: delta_abs has more decimal places than {code} is rounded to (D-023)")
    return seed


def parse_threshold_rows(rows: list[dict[str, str]], ref: ReferenceData) -> list[ThresholdSeed]:
    """Check the threshold rows. Every biomarker except random glucose needs exactly one, or its
    results would silently get no delta or trend check."""
    seeds: dict[str, ThresholdSeed] = {}
    for number, row in enumerate(rows, start=2):
        where = f"analysis_thresholds.csv line {number}"
        if row["biomarker_code"] in seeds:
            raise ValueError(f"{where}: {row['biomarker_code']} appears twice")
        seed = check_threshold_row(row, ref, where)
        seeds[seed.biomarker_code] = seed
    coded = {code for code in ref.biomarkers if ref.is_coded(code)}
    missing = set(ref.biomarkers) - NO_DELTA_OR_TREND - THRESHOLDS_OPTIONAL - coded - set(seeds)
    if missing:
        raise ValueError(f"analysis_thresholds.csv: no row for {', '.join(sorted(missing))}")
    return list(seeds.values())


def read_threshold_seeds(seeds_dir: Path, ref: ReferenceData) -> list[ThresholdSeed]:
    return parse_threshold_rows(read_rows(seeds_dir / "analysis_thresholds.csv"), ref)


@dataclass(frozen=True)
class RuleSeed:
    code: str
    name: str
    condition: dict[str, Any]
    message: str
    source_reference: str
    reviewed_by: str | None  # the expert's role; None for a guidance-checked rule (D-143)
    reviewed_on: date  # the expert review, or the check against the guidance
    basis: ReviewBasis = ReviewBasis.EXPERT


RULE_FIELDS = {"code", "name", "condition", "message", "source_reference"}
EXPERT_RULES = "insight_rules.json"
GUIDANCE_RULES = "guidance_rules.json"


def _parse_rule_list(rules: list[dict[str, Any]], ref: ReferenceData, file: str, reviewed_by: str | None,
                     reviewed_on: date, basis: ReviewBasis) -> list[RuleSeed]:
    seeds: dict[str, RuleSeed] = {}
    for rule in rules:
        code = rule.get("code", "")
        if not code or code in seeds:
            raise ValueError(f"{file}: missing or repeated code {code!r}")
        if set(rule) != RULE_FIELDS:
            raise ValueError(f"{file}, {code}: unexpected or missing fields")
        if not all(rule[f] for f in ("name", "message", "source_reference")):
            raise ValueError(f"{file}, {code}: needs a name, a message and a source")
        try:
            validate_condition(rule["condition"], ref.biomarkers)
        except ValueError as error:
            raise ValueError(f"{file}, {code}: {error}") from None
        seeds[code] = RuleSeed(code, rule["name"], rule["condition"], rule["message"], rule["source_reference"],
                               reviewed_by, reviewed_on, basis)
    return list(seeds.values())


def parse_rules(document: dict[str, Any], ref: ReferenceData) -> list[RuleSeed]:
    """Check the expert-reviewed rules file: who reviewed it and when (FR-INS-3), and every rule's
    condition, wording and source."""
    reviewed_by, reviewed_on = document.get("reviewed_by"), document.get("reviewed_on")
    if not reviewed_by or not reviewed_on:
        raise ValueError(f"{EXPERT_RULES}: needs reviewed_by (a role, D-033) and reviewed_on")
    return _parse_rule_list(document["rules"], ref, EXPERT_RULES, reviewed_by, date.fromisoformat(reviewed_on),
                            ReviewBasis.EXPERT)


def parse_guidance_rules(document: dict[str, Any], ref: ReferenceData) -> list[RuleSeed]:
    """Check the rules checked against published guidance (D-143): when the check was made, and
    every rule's condition, wording and source. They name no reviewer, because no expert has
    reviewed them; the guidance each one cites is what it was checked against."""
    if "reviewed_by" in document:
        raise ValueError(f"{GUIDANCE_RULES}: these rules are not expert-reviewed; use checked_on, not reviewed_by")
    checked_on = document.get("checked_on")
    if not checked_on:
        raise ValueError(f"{GUIDANCE_RULES}: needs checked_on")
    return _parse_rule_list(document["rules"], ref, GUIDANCE_RULES, None, date.fromisoformat(checked_on),
                            ReviewBasis.PUBLISHED_GUIDANCE)


def read_rule_seeds(seeds_dir: Path, ref: ReferenceData) -> list[RuleSeed]:
    """Both rules files. A code may appear in only one of them."""
    seeds = parse_rules(json.loads((seeds_dir / EXPERT_RULES).read_text(encoding="utf-8")), ref)
    guidance = seeds_dir / GUIDANCE_RULES
    if guidance.exists():
        seeds += parse_guidance_rules(json.loads(guidance.read_text(encoding="utf-8")), ref)
    codes = [s.code for s in seeds]
    repeated = sorted({c for c in codes if codes.count(c) > 1})
    if repeated:
        raise ValueError(f"{', '.join(repeated)} appear in both {EXPERT_RULES} and {GUIDANCE_RULES}")
    return seeds


def _stored_values(t: AnalysisThreshold) -> tuple:
    return (t.delta_abs, t.delta_pct, t.delta_rule, t.delta_max_days, t.trend_slope_per_30_days, t.trend_window_n,
            t.trend_min_points, t.trend_min_span_days, t.trend_max_age_days, t.delta_source, t.trend_source)


def seed_thresholds(session: Session, seeds: list[ThresholdSeed], ids: dict[str, int], user: User,
                    update: bool, report) -> None:
    active = {t.biomarker_id: t for t in session.scalars(
        select(AnalysisThreshold).where(AnalysisThreshold.retired_at.is_(None)))}
    for seed in seeds:
        stored = active.get(ids[seed.biomarker_code])
        if stored is not None and _stored_values(stored) == seed.values():
            continue
        if stored is not None and not update:
            report.differences.append(f"thresholds {seed.biomarker_code}: database has {_stored_values(stored)}, "
                                      f"seed file has {seed.values()}")
            continue
        if stored is not None:
            stored.retired_at = func.now()  # the transaction's time, so it can't precede valid_from
            session.flush()
            report.thresholds_replaced += 1
        else:
            report.added["analysis thresholds"] += 1
        session.add(AnalysisThreshold(
            biomarker_id=ids[seed.biomarker_code], delta_abs=seed.delta_abs, delta_pct=seed.delta_pct,
            delta_rule=seed.delta_rule, delta_max_days=seed.delta_max_days,
            trend_slope_per_30_days=seed.trend_slope_per_30_days, trend_window_n=seed.trend_window_n,
            trend_min_points=seed.trend_min_points, trend_min_span_days=seed.trend_min_span_days,
            trend_max_age_days=seed.trend_max_age_days, delta_source=seed.delta_source,
            trend_source=seed.trend_source, created_by=user.id))
    session.flush()


def _current_rules(session: Session) -> dict[str, InsightRule]:
    return {r.code: r for r in session.scalars(select(InsightRule).where(InsightRule.retired_at.is_(None)))}


def _rule_values(rule: InsightRule) -> tuple:
    return rule.name, rule.condition, rule.message, rule.source_reference, rule.expert_reviewed_by, rule.review_basis


def _seed_values(seed: RuleSeed) -> tuple:
    return seed.name, seed.condition, seed.message, seed.source_reference, seed.reviewed_by, seed.basis


def _reviewed_values(values: tuple) -> tuple:
    """What was reviewed: everything but the source citation (D-135)."""
    name, condition, message, _source_reference, reviewed_by, basis = values
    return name, condition, message, reviewed_by, basis


def _reviewed_at(rule: InsightRule) -> datetime | None:
    return rule.expert_reviewed_at if rule.review_basis is ReviewBasis.EXPERT else rule.guidance_checked_at


def check_rule_reviews(session: Session, seeds: list[RuleSeed], lab_timezone: str) -> None:
    """Before an update changes anything: every changed rule needs a review date later than its
    stored version's, so a reworded rule never goes live under the old review (FR-INS-3, D-111).
    A change to the source citation alone keeps the review it had: the name, condition and
    message the expert reviewed are unchanged (D-135). It is still a new version.
    One stale rule refuses the whole file, so an update is never half applied (Gemini review 48,
    R48-01)."""
    tz = ZoneInfo(lab_timezone)
    current = _current_rules(session)
    stale = [seed.code for seed in seeds
             if (rule := current.get(seed.code)) is not None
             and _reviewed_values(_rule_values(rule)) != _reviewed_values(_seed_values(seed))
             and (reviewed_at := _reviewed_at(rule)) is not None
             and seed.reviewed_on <= reviewed_at.astimezone(tz).date()]
    if stale:
        raise ValueError(f"Comment rules {', '.join(stale)} changed, but the review date (reviewed_on, or "
                         f"checked_on for guidance rules) is not after the stored version's; set the date of "
                         f"the review that approved the change")


def seed_rules(session: Session, seeds: list[RuleSeed], lab_timezone: str, update: bool, report) -> None:
    """Add new rules by code. A changed rule is listed, unless updating is asked for: then the
    stored version is retired and the next one added (D-111). With update, check_rule_reviews has
    already refused any change without a new review. Comments already raised keep their own copy
    of the wording."""
    tz = ZoneInfo(lab_timezone)
    current = _current_rules(session)
    for seed in seeds:
        rule = current.get(seed.code)
        if rule is not None and _rule_values(rule) == _seed_values(seed):
            continue
        if rule is not None and not update:
            report.differences.append(f"insight rule {seed.code}: the database differs from the seed file")
            continue
        version = 1
        if rule is not None:
            rule.retired_at = func.now()
            rule.is_active = False
            session.flush()  # before the new version, which the current-code index would refuse
            version = rule.version + 1
            report.rules_replaced += 1
        else:
            report.added["insight rules"] += 1
        reviewed_at = datetime.combine(seed.reviewed_on, time(), tz)
        expert = seed.basis is ReviewBasis.EXPERT
        session.add(InsightRule(code=seed.code, name=seed.name, condition=seed.condition, message=seed.message,
                                source_reference=seed.source_reference, review_basis=seed.basis,
                                expert_reviewed_by=seed.reviewed_by if expert else None,
                                expert_reviewed_at=reviewed_at if expert else None,
                                guidance_checked_at=None if expert else reviewed_at,
                                is_active=True, version=version))
    session.flush()


def active_thresholds(session: Session) -> dict[int, tuple[DeltaRule, TrendRule]]:
    """The active delta and trend rules, by biomarker id, in the shape the analysis takes."""
    with session.no_autoflush:  # a pending result may have no status yet (R13-04)
        rows = session.scalars(select(AnalysisThreshold).where(AnalysisThreshold.retired_at.is_(None))).all()
    return {t.biomarker_id: (
        DeltaRule(t.id, t.delta_abs, t.delta_pct, t.delta_rule is DeltaRuleKind.BOTH, t.delta_max_days, t.delta_source),
        TrendRule(t.id, t.trend_slope_per_30_days, t.trend_window_n, t.trend_min_points, t.trend_min_span_days,
                  t.trend_max_age_days, t.trend_source),
    ) for t in rows}


def active_rules(session: Session) -> list[InsightRule]:
    with session.no_autoflush:
        return list(session.scalars(select(InsightRule).where(InsightRule.is_active).order_by(InsightRule.code)))

