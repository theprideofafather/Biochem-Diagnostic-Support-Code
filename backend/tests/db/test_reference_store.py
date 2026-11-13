"""Seeding the reference data and reading it back (D-002, D-040)."""

import json
import shutil

import pytest
from sqlalchemy import delete, func, select

from app.ingestion.reference_data import load_reference_data
from app.models import (
    AnalysisThreshold,
    AuditEntry,
    Biomarker,
    BiomarkerAlias,
    CodedAnswer,
    CodedAnswerName,
    InsightRule,
    OutOfScopeTestName,
    PrintedRangeCheck,
    RangeSex,
    ReferenceRange,
    ReviewBasis,
    Role,
    UnitConversion,
)
from app.services.analysis_settings import active_rules
from app.services.reference import load_reference_data_from_db, seed_reference_data
from app.services.users import create_user
from tests.conftest import SEEDS_DIR


@pytest.fixture
def admin(db):
    # The test database comes seeded; these tests start from empty tables (rolled back afterwards).
    for model in (AuditEntry, ReferenceRange, AnalysisThreshold, InsightRule, PrintedRangeCheck, UnitConversion,
                  BiomarkerAlias, OutOfScopeTestName, CodedAnswerName, CodedAnswer, Biomarker):
        db.execute(delete(model))
    return create_user(db, "Admin@Example.org ", "Test Admin", Role.ADMIN, "a long test password")


def _count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


def test_seeding_an_empty_database(db, admin):
    report = seed_reference_data(db, SEEDS_DIR, admin)

    assert report.added["biomarkers"] == 24  # 19 routine, 3 respiratory (D-143), 2 TB coded tests (D-145)
    assert report.added["reference ranges"] == 29
    assert (report.added["coded answers"], report.added["answer wordings"]) == (9, 45)
    assert report.differences == []
    assert _count(db, AuditEntry, AuditEntry.action == "seed_reference_data") == 1


def test_the_database_gives_the_normaliser_the_same_reference_data_as_the_files(db, admin):
    seed_reference_data(db, SEEDS_DIR, admin)

    assert load_reference_data_from_db(db) == load_reference_data(SEEDS_DIR)


def test_seeding_twice_adds_nothing(db, admin):
    seed_reference_data(db, SEEDS_DIR, admin)

    report = seed_reference_data(db, SEEDS_DIR, admin)

    assert (sum(report.added.values()), report.ranges_replaced, report.differences) == (0, 0, [])


@pytest.fixture
def changed_seeds(tmp_path):
    """A copy of the seeds in which the potassium critical high is 6.0 instead of 6.5."""
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    ranges = tmp_path / "seeds" / "reference_ranges.csv"
    text = ranges.read_text(encoding="utf-8")
    assert "K,any,18,131,3.5,5.1,false,2.5,6.5," in text
    ranges.write_text(text.replace("K,any,18,131,3.5,5.1,false,2.5,6.5,", "K,any,18,131,3.5,5.1,false,2.5,6.0,"),
                      encoding="utf-8")
    return tmp_path / "seeds"


def _potassium_ranges(db):
    return db.scalars(select(ReferenceRange).join(Biomarker).where(Biomarker.code == "K")
                      .order_by(ReferenceRange.id)).all()


def test_a_changed_range_is_only_listed_unless_updating_is_asked_for(db, admin, changed_seeds):
    # An admin may have changed it on purpose; a seed run must not undo that silently.
    seed_reference_data(db, SEEDS_DIR, admin)

    report = seed_reference_data(db, changed_seeds, admin)

    assert len(report.differences) == 1 and report.differences[0].startswith("range K any 18–130 years")
    assert [str(r.critical_high) for r in _potassium_ranges(db)] == ["6.5"]


def test_updating_a_range_retires_the_old_row_and_keeps_it(db, admin, changed_seeds):
    seed_reference_data(db, SEEDS_DIR, admin)

    report = seed_reference_data(db, changed_seeds, admin, update_ranges=True)

    old, new = _potassium_ranges(db)
    assert report.ranges_replaced == 1
    assert (str(old.critical_high), old.retired_at is not None) == ("6.5", True)
    assert (str(new.critical_high), new.retired_at, new.sex) == ("6.0", None, RangeSex.ANY)


@pytest.fixture
def stage2_seeds(tmp_path):
    """The seeds as they were after Stage 2: one ALP range for both sexes. Stage 3 split it into men
    and women (D-047), so a database seeded before then must be reshaped."""
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    ranges = tmp_path / "seeds" / "reference_ranges.csv"
    lines = ranges.read_text(encoding="utf-8").splitlines()
    men = next(i for i, line in enumerate(lines) if line.startswith("ALP,M,"))
    lines[men:men + 2] = [lines[men].replace("ALP,M,", "ALP,any,")]
    ranges.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path / "seeds"


def _active_alp(db):
    return sorted((str(r.sex), str(r.low), str(r.high)) for r in db.scalars(
        select(ReferenceRange).join(Biomarker).where(Biomarker.code == "ALP", ReferenceRange.retired_at.is_(None))))


def test_splitting_a_range_by_sex_is_listed_not_crashed_on(db, admin, stage2_seeds):
    # The new rows have other keys than the stored one but overlap it (Gemini review 11, R11-03).
    seed_reference_data(db, stage2_seeds, admin)

    report = seed_reference_data(db, SEEDS_DIR, admin)

    assert [d.split(":")[0] for d in report.differences] == ["range ALP M 18–130 years", "range ALP F 18–130 years"]
    assert _active_alp(db) == [("any", "40", "129")]


def test_splitting_a_range_by_sex_retires_the_old_one_when_asked(db, admin, stage2_seeds):
    seed_reference_data(db, stage2_seeds, admin)

    report = seed_reference_data(db, SEEDS_DIR, admin, update_ranges=True)

    assert (report.ranges_replaced, report.added["reference ranges"]) == (1, 1)
    assert _active_alp(db) == [("F", "35", "104"), ("M", "40", "129")]


D1_NEW_MESSAGE = "ALT and AST are both raised: a reworded message for the test."


def reworded_rule_seeds(tmp_path, reviewed_on: str):
    """A copy of the seeds in which rule D1's message is reworded and the file carries this review date."""
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    path = tmp_path / "seeds" / "insight_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["reviewed_on"] = reviewed_on
    next(r for r in document["rules"] if r["code"] == "D1_HEPATOCELLULAR")["message"] = D1_NEW_MESSAGE
    path.write_text(json.dumps(document), encoding="utf-8")
    return tmp_path / "seeds"


def _d1_versions(db):
    return db.scalars(select(InsightRule).where(InsightRule.code == "D1_HEPATOCELLULAR")
                      .order_by(InsightRule.version)).all()


def test_a_changed_rule_is_only_listed_unless_updating_is_asked_for(db, admin, tmp_path):
    seed_reference_data(db, SEEDS_DIR, admin)

    report = seed_reference_data(db, reworded_rule_seeds(tmp_path, "2026-11-01"), admin)

    assert report.differences == ["insight rule D1_HEPATOCELLULAR: the database differs from the seed file"]
    assert [(r.version, r.retired_at) for r in _d1_versions(db)] == [(1, None)]


def test_updating_a_rule_retires_the_old_version_and_keeps_it(db, admin, tmp_path):
    seed_reference_data(db, SEEDS_DIR, admin)
    old_message = _d1_versions(db)[0].message

    report = seed_reference_data(db, reworded_rule_seeds(tmp_path, "2026-11-01"), admin, update_rules=True)

    old, new = _d1_versions(db)
    assert (report.rules_replaced, report.added["insight rules"], report.differences) == (1, 0, [])
    assert (old.version, old.message, old.is_active, old.retired_at is not None) == (1, old_message, False, True)
    assert (new.version, new.message, new.is_active, new.retired_at) == (2, D1_NEW_MESSAGE, True, None)
    assert new.expert_reviewed_at > old.expert_reviewed_at
    assert [r.code for r in active_rules(db)].count("D1_HEPATOCELLULAR") == 1
    audit = db.scalars(select(AuditEntry).where(AuditEntry.action == "seed_reference_data")
                       .order_by(AuditEntry.id.desc())).first()
    assert audit.details["rules_replaced"] == 1


def test_a_changed_rule_without_a_later_review_date_is_refused(db, admin, tmp_path):
    # The stored rules were reviewed on 2026-10-28; a reworded rule needs a new review (FR-INS-3).
    seed_reference_data(db, SEEDS_DIR, admin)

    with pytest.raises(ValueError, match="D1_HEPATOCELLULAR.*not after"):
        seed_reference_data(db, reworded_rule_seeds(tmp_path, "2026-10-28"), admin, update_rules=True)

    assert [(r.version, r.retired_at) for r in _d1_versions(db)] == [(1, None)]


def test_one_rule_without_a_new_review_stops_the_whole_update(db, admin, tmp_path):
    # Gemini review 48, R48-01: D1 is at version 2 (reviewed 1 Nov), D2 still at version 1 (28 Oct).
    # Both are edited and the file keeps 1 Nov: D2 must not be half-applied while D1 is refused.
    seed_reference_data(db, SEEDS_DIR, admin)
    seed_reference_data(db, reworded_rule_seeds(tmp_path / "first", "2026-11-01"), admin, update_rules=True)
    seeds = reworded_rule_seeds(tmp_path / "second", "2026-11-01")
    path = seeds / "insight_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    for rule in document["rules"]:
        if rule["code"] == "D1_HEPATOCELLULAR":
            rule["message"] = "Reworded once more."
    d2 = document["rules"][1]
    d2["message"] = "Reworded without a review."
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError, match="D1_HEPATOCELLULAR"):
        seed_reference_data(db, seeds, admin, update_rules=True)

    versions = db.scalars(select(InsightRule.version).where(InsightRule.code == d2["code"])).all()
    assert versions == [1]
    assert [r.version for r in _d1_versions(db)] == [1, 2]


def test_two_current_versions_of_a_rule_are_refused_by_the_database(db, admin):
    from sqlalchemy.exc import IntegrityError

    seed_reference_data(db, SEEDS_DIR, admin)
    (v1,) = _d1_versions(db)
    db.add(InsightRule(code=v1.code, name=v1.name, condition=v1.condition, message="another", version=2,
                       source_reference=v1.source_reference, expert_reviewed_by=v1.expert_reviewed_by,
                       expert_reviewed_at=v1.expert_reviewed_at, is_active=True))
    with pytest.raises(IntegrityError, match="uq_insight_rules_current"):
        db.flush()


def test_guidance_rules_are_stored_without_an_expert_reviewer(db, admin):
    # D-143: the respiratory rules were checked against published guidance, not reviewed by the expert.
    seed_reference_data(db, SEEDS_DIR, admin)

    rules = db.scalars(select(InsightRule)).all()
    guidance = [r for r in rules if r.review_basis is ReviewBasis.PUBLISHED_GUIDANCE]
    assert sorted(r.code for r in guidance) == ["R1_CRP_ABOVE_100", "R2_CRP_20_TO_100", "R3_PCT_AT_LEAST_0_5",
                                                "R4_CRP_RAISED_PCT_LOW", "R5_PLEURAL_ADA_TB", "R6_XPERT_MTB_DETECTED",
                                                "R7_XPERT_RIF_RESISTANCE", "R8_AFB_SEEN", "R9_AFB_SEEN_XPERT_NEGATIVE"]
    assert all(r.is_active and r.expert_reviewed_by is None and r.expert_reviewed_at is None
               and r.guidance_checked_at is not None for r in guidance)
    expert = [r for r in rules if r.review_basis is ReviewBasis.EXPERT]
    assert len(expert) == 16 and all(r.expert_reviewed_by and r.guidance_checked_at is None for r in expert)


@pytest.mark.parametrize("change", [
    {"expert_reviewed_by": "consulting Medical Laboratory Scientist (Chemical Pathology)"},  # a borrowed review
    {"guidance_checked_at": None},  # active with no check at all
])
def test_the_database_keeps_guidance_rules_apart_from_expert_review(db, admin, change):
    from sqlalchemy.exc import IntegrityError

    seed_reference_data(db, SEEDS_DIR, admin)
    rule = db.scalar(select(InsightRule).where(InsightRule.code == "R5_PLEURAL_ADA_TB"))
    for field, value in change.items():
        setattr(rule, field, value)
    with pytest.raises(IntegrityError, match="ck_insight_rules"):
        db.flush()


def test_a_changed_guidance_rule_needs_a_later_check_date(db, admin, tmp_path):
    seed_reference_data(db, SEEDS_DIR, admin)
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    path = tmp_path / "seeds" / "guidance_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["rules"][0]["message"] = "Reworded without a new check."
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError, match="R1_CRP_ABOVE_100.*not after"):
        seed_reference_data(db, tmp_path / "seeds", admin, update_rules=True)

    document["checked_on"] = "2026-12-01"
    path.write_text(json.dumps(document), encoding="utf-8")
    report = seed_reference_data(db, tmp_path / "seeds", admin, update_rules=True)
    assert report.rules_replaced == 1


def test_a_bad_seed_file_changes_nothing(db, admin, tmp_path):
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    ranges = tmp_path / "seeds" / "reference_ranges.csv"
    ranges.write_text(ranges.read_text(encoding="utf-8").replace(",any,18,131,3.5,5.1,", ",any,18,131,5.5,5.1,"),
                      encoding="utf-8")

    with pytest.raises(ValueError, match="low must be below high"):
        seed_reference_data(db, tmp_path / "seeds", admin)
    assert _count(db, Biomarker) == 0


def test_users_are_stored_with_a_normalised_email_and_a_hashed_password(db, admin):
    from app.services.users import find_user, password_matches

    assert admin.email == "admin@example.org"
    assert admin.password_hash.startswith("$argon2")
    assert find_user(db, "ADMIN@example.org") is admin
    assert password_matches(admin, "a long test password") and not password_matches(admin, "wrong password!")


@pytest.mark.parametrize(
    ("email", "password", "message"),
    [("admin@example.org", "another long one", "already exists"), ("nobody", "a long test password", "not an email"),
     ("new@example.org", "short", "at least 12")],
)
def test_bad_users_are_refused(db, admin, email, password, message):
    with pytest.raises(ValueError, match=message):
        create_user(db, email, "Someone", Role.CLINICIAN, password)


def test_a_change_to_a_rule_citation_alone_keeps_its_review(db, admin, tmp_path):
    # D-135: the unchecked Tietz page numbers were taken out of the citations. The name, condition
    # and message the expert reviewed are unchanged, so the review date stays; it is a new version.
    seed_reference_data(db, SEEDS_DIR, admin)
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    path = tmp_path / "seeds" / "insight_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    d1 = next(r for r in document["rules"] if r["code"] == "D1_HEPATOCELLULAR")
    d1["source_reference"] = "A shorter citation for the test"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = seed_reference_data(db, tmp_path / "seeds", admin, update_rules=True)

    old, new = _d1_versions(db)
    assert (report.rules_replaced, new.version, new.source_reference) == (1, 2, "A shorter citation for the test")
    assert new.expert_reviewed_at == old.expert_reviewed_at and new.message == old.message


def test_a_reworded_rule_with_a_new_citation_still_needs_a_new_review(db, admin, tmp_path):
    seed_reference_data(db, SEEDS_DIR, admin)
    seeds = reworded_rule_seeds(tmp_path, "2026-10-28")
    path = seeds / "insight_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    next(r for r in document["rules"] if r["code"] == "D1_HEPATOCELLULAR")["source_reference"] = "New citation"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError, match="D1_HEPATOCELLULAR.*not after"):
        seed_reference_data(db, seeds, admin, update_rules=True)


@pytest.fixture
def cited_printed_check(tmp_path):
    """A copy of the seeds in which the urea-as-BUN check still cites a Tietz page, as it did before
    D-137, so a database seeded then can be brought up to date."""
    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    path = tmp_path / "seeds" / "printed_range_checks.csv"
    text = path.read_text(encoding="utf-8")
    assert text.count("8th Ed.;") == 1
    path.write_text(text.replace("8th Ed.;", "8th Ed., p. 949;"), encoding="utf-8")
    return tmp_path / "seeds"


def _urea_check_source(db):
    return db.scalars(select(PrintedRangeCheck.source)).one()


def test_a_changed_printed_range_check_is_only_listed_unless_updating_is_asked_for(db, admin, cited_printed_check):
    seed_reference_data(db, cited_printed_check, admin)

    report = seed_reference_data(db, SEEDS_DIR, admin)

    assert [d.split(":")[0] for d in report.differences] == ["printed-range check ('UREA', 'standard', 'mg/dL')"]
    assert "p. 949" in _urea_check_source(db)


def test_updating_a_printed_range_check_changes_it_and_audits_the_old_values(db, admin, cited_printed_check):
    # D-137: the table is not versioned, so the audit entry is where the old citation is kept.
    seed_reference_data(db, cited_printed_check, admin)

    report = seed_reference_data(db, SEEDS_DIR, admin, update_ranges=True)

    assert (report.printed_checks_updated, report.differences) == (1, [])
    assert "p. 949" not in _urea_check_source(db) and "Tietz Fundamentals of Clinical Chemistry, 8th Ed.;" in _urea_check_source(db)
    entry = db.scalars(select(AuditEntry).where(AuditEntry.action == "update_printed_range_check")).one()
    assert entry.entity_type == "printed_range_checks"  # the table's name, as every other entry (R60-01)
    assert "p. 949" in entry.details["before"]["source"] and "p. 949" not in entry.details["after"]["source"]
