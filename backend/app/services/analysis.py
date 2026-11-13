"""Delta, trend and interpretive comments for stored results (DESIGN §6 steps 3–6, FR-DLT, FR-TRD,
FR-INS, D-052). The rules are pure functions in app/analysis; this module reads series from the
database and writes flags and insights.

A range flag never changes once raised (Stage 3, A5). A delta or trend flag describes a result
against the results before it, so when an older report arrives later, the open delta and trend
flags of the results after it are recomputed (FR-DLT-4). An acknowledged flag is never changed.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.delta import Finding, Point, delta_check
from app.analysis.insights import Fact, evidence_for, matches
from app.analysis.ranges import FLAGGED
from app.analysis.trend import trend_check
from app.models import (
    Biomarker,
    Flag,
    FlagCategory,
    FlagStatus,
    FlagType,
    Insight,
    LabReport,
    Severity,
    TestResult,
)
from app.services.analysis_settings import active_rules, active_thresholds


def analyse_series(session: Session, touched: dict[tuple[int, int], datetime], lab_tz: ZoneInfo,
                   upload_id: int) -> int:
    """Run the delta and trend checks along each (patient id, biomarker id) series, for every result
    collected at or after the given time. Returns how many results from earlier uploads had a delta
    or trend flag added, changed or removed, so the upload can log a late report's effect."""
    thresholds = active_thresholds(session)
    biomarkers = {b.id: b for b in session.scalars(select(Biomarker))}
    touched = {key: since for key, since in touched.items() if key[1] in thresholds}  # not random glucose (D-014)
    if not touched:
        return 0

    # Every series in two queries, not one per series: a file of 200 patients touches thousands.
    all_series: dict[tuple[int, int], list] = {key: [] for key in touched}
    for result, patient_id, collected_at, result_upload in session.execute(
            select(TestResult, LabReport.patient_id, LabReport.collected_at, LabReport.upload_id).join(LabReport)
            .where(LabReport.patient_id.in_({p for p, _ in touched}),
                   TestResult.biomarker_id.in_({b for _, b in touched}))
            .order_by(LabReport.collected_at)):
        if (patient_id, result.biomarker_id) in all_series:
            all_series[(patient_id, result.biomarker_id)].append((result, collected_at, result_upload))
    existing = {(f.result_id, f.flag_type): f for f in session.scalars(
        select(Flag).where(Flag.result_id.in_([r.id for series in all_series.values() for r, _, _ in series]),
                           Flag.flag_type.in_([FlagType.DELTA, FlagType.TREND])))}

    changed_earlier = 0
    for (patient_id, biomarker_id), since in touched.items():
        delta_rule, trend_rule = thresholds[biomarker_id]
        biomarker = biomarkers[biomarker_id]
        series = all_series[(patient_id, biomarker_id)]
        points = [Point(r.value, str(r.comparator), at.astimezone(lab_tz)) for r, at, _ in series]
        for i, (result, collected_at, result_upload) in enumerate(series):
            if collected_at < since:
                continue
            delta = delta_check(points[i - 1] if i else None, points[i], delta_rule, biomarker.name,
                                biomarker.canonical_unit)
            trend = trend_check(points[:i + 1], trend_rule, biomarker.name, biomarker.canonical_unit)
            # Informational unless the result is also out of range (Stage 3, B3); trends are always
            # informational (FR-TRD-3).
            delta_severity = Severity.ABNORMAL if result.range_status in FLAGGED else Severity.INFO
            changed = _put_flag(session, existing.get((result.id, FlagType.DELTA)), result, FlagType.DELTA, delta,
                                delta_severity, delta_rule.id)
            changed |= _put_flag(session, existing.get((result.id, FlagType.TREND)), result, FlagType.TREND, trend,
                                 Severity.INFO, trend_rule.id)
            changed_earlier += changed and result_upload != upload_id
    session.flush()
    return changed_earlier


def _put_flag(session: Session, flag: Flag | None, result: TestResult, flag_type: FlagType,
              finding: Finding | None, severity: Severity, threshold_id: int) -> bool:
    """Make the stored flag match the finding. True if anything changed."""
    if flag is not None and flag.status is FlagStatus.ACKNOWLEDGED:
        return False  # a person has seen it; it stays as they saw it
    if finding is None:
        if flag is None:
            return False
        session.delete(flag)
        return True
    values = dict(category=FlagCategory(finding.category), severity=severity, reason=finding.reason,
                  evidence=finding.evidence, threshold_id=threshold_id)
    if flag is None:
        session.add(Flag(result_id=result.id, flag_type=flag_type, **values))
        return True
    if all(getattr(flag, k) == v for k, v in values.items()):
        return False
    for k, v in values.items():
        setattr(flag, k, v)
    return True


def add_insights(session: Session, reports: list[LabReport]) -> int:
    """Evaluate every active, reviewed rule against each new report (FR-INS-2). A stored report that
    gains a result keeps the comments it already has and gains only new ones. Returns how many
    insights were raised."""
    rules = active_rules(session)
    raised_before = {(report_id, rule_id) for report_id, rule_id in session.execute(
        select(Insight.report_id, Insight.rule_id).where(Insight.report_id.in_([report.id for report in reports])))}
    biomarkers = {b.id: b for b in session.scalars(select(Biomarker))}
    facts_by_report: dict[int, dict[str, Fact]] = {report.id: {} for report in reports}
    for r in session.scalars(select(TestResult).where(TestResult.report_id.in_(facts_by_report))):  # one query
        biomarker = biomarkers[r.biomarker_id]
        facts_by_report[r.report_id][biomarker.code] = Fact(str(r.range_status), r.value, str(r.comparator),
                                                            biomarker.canonical_unit, r.range_status_certain)
    raised = 0
    for report in reports:
        facts = facts_by_report[report.id]
        for rule in rules:
            if (report.id, rule.id) not in raised_before and matches(rule.condition, facts):
                session.add(Insight(report_id=report.id, rule_id=rule.id, message=rule.message,
                                    evidence=evidence_for(rule.condition, facts) | {"rule_version": rule.version,
                                                                                    "source": rule.source_reference}))
                raised += 1
    session.flush()
    return raised
