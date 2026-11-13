"""Interpretive comment rules from the scientist's Stage 3 Part D (D-047, D-052)."""

import json
from decimal import Decimal

import pytest

from app.analysis.insights import Fact, evidence_for, matches, validate_condition
from app.models import ReviewBasis
from app.services.analysis_settings import parse_guidance_rules, parse_rules, read_rule_seeds
from tests.conftest import SEEDS_DIR


@pytest.fixture(scope="module")
def rules(ref):
    return {r.code: r for r in read_rule_seeds(SEEDS_DIR, ref)}


def _facts(**results):
    """ALT="high:88" → ALT high, value 88."""
    facts = {}
    for code, text in results.items():
        status, value = text.split(":")
        comparator = value[0] if value[0] in "<>" else "="
        facts[code] = Fact(status, Decimal(value.lstrip("<>")), comparator, "u")
    return facts


def test_all_reviewed_rules_load(rules):
    expert = [r for r in rules.values() if r.basis is ReviewBasis.EXPERT]
    assert len(expert) == 16  # D1–D15 and D4B
    assert {r.reviewed_by for r in expert} == {"consulting Medical Laboratory Scientist (Chemical Pathology)"}


def test_guidance_rules_load_without_a_reviewer(rules):
    # D-143: checked against the guidance each one cites; no expert is named.
    guidance = [r for r in rules.values() if r.basis is ReviewBasis.PUBLISHED_GUIDANCE]
    assert len(guidance) == 9  # 5 respiratory (D-143), 4 tuberculosis (D-145)
    assert all(r.reviewed_by is None and r.code.startswith("R") for r in guidance)


def test_a_guidance_rules_file_may_not_name_a_reviewer(ref):
    document = json.loads((SEEDS_DIR / "guidance_rules.json").read_text(encoding="utf-8"))
    document["reviewed_by"] = "consulting Medical Laboratory Scientist (Chemical Pathology)"

    with pytest.raises(ValueError, match="not expert-reviewed"):
        parse_guidance_rules(document, ref)


def test_a_rule_code_in_both_files_is_refused(ref, tmp_path):
    import shutil

    shutil.copytree(SEEDS_DIR, tmp_path / "seeds")
    path = tmp_path / "seeds" / "guidance_rules.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["rules"][0]["code"] = "D1_HEPATOCELLULAR"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError, match="D1_HEPATOCELLULAR appear in both"):
        read_rule_seeds(tmp_path / "seeds", ref)


@pytest.mark.parametrize(("code", "facts", "matched"), [
    ("R1_CRP_ABOVE_100", {"CRP": "high:100.1"}, True),
    ("R1_CRP_ABOVE_100", {"CRP": "high:100.0"}, False),  # NICE: above 100
    ("R2_CRP_20_TO_100", {"CRP": "high:100.0"}, True),
    ("R2_CRP_20_TO_100", {"CRP": "high:20.0"}, True),
    ("R2_CRP_20_TO_100", {"CRP": "high:19.9"}, False),
    ("R3_PCT_AT_LEAST_0_5", {"PCT": "high:0.50"}, True),
    ("R3_PCT_AT_LEAST_0_5", {"PCT": "high:0.49"}, False),
    ("R4_CRP_RAISED_PCT_LOW", {"CRP": "high:45.0", "PCT": "normal:0.08"}, True),
    ("R4_CRP_RAISED_PCT_LOW", {"CRP": "high:45.0", "PCT": "high:0.25"}, False),
    ("R4_CRP_RAISED_PCT_LOW", {"CRP": "high:45.0"}, False),  # no procalcitonin on the report
    ("R5_PLEURAL_ADA_TB", {"ADA_PF": "high:40"}, True),
    ("R5_PLEURAL_ADA_TB", {"ADA_PF": "normal:39"}, False),
])
def test_guidance_rules_match_their_cited_cut_offs(rules, code, facts, matched):
    assert matches(rules[code].condition, _facts(**facts)) is matched


@pytest.mark.parametrize(("code", "facts", "matched"), [
    ("D1_HEPATOCELLULAR", {"ALT": "high:88", "AST": "high:70"}, True),
    ("D1_HEPATOCELLULAR", {"ALT": "high:88", "AST": "normal:30"}, False),
    ("D1_HEPATOCELLULAR", {"ALT": "critical_high:1200"}, False),  # AST not on the report
    ("D4_EGFR_BELOW_60", {"EGFR": "low:45"}, True),
    ("D4_EGFR_BELOW_60", {"EGFR": "critical_low:12"}, False),  # D4B covers it
    ("D4B_EGFR_AT_OR_BELOW_15", {"EGFR": "critical_low:12"}, True),
    ("D5_IMPAIRED_FASTING_GLUCOSE", {"GLU_F": "high:6.5"}, True),
    ("D5_IMPAIRED_FASTING_GLUCOSE", {"GLU_F": "high:7.0"}, False),
    ("D6_FASTING_GLUCOSE_DIABETES_RANGE", {"GLU_F": "high:7.0"}, True),
    ("D6_FASTING_GLUCOSE_DIABETES_RANGE", {"GLU_F": "high:>6.9"}, False),  # may be under 7.0 (D-045)
    ("D6_FASTING_GLUCOSE_DIABETES_RANGE", {"GLU_F": "critical_high:>25.0"}, True),
    ("D7_HBA1C_RAISED_RISK", {"HBA1C": "high:47"}, True),
    ("D8_HBA1C_DIABETES_RANGE", {"HBA1C": "high:48"}, True),
    ("D11_ISOLATED_BILIRUBIN", {"TBIL": "high:40", "ALT": "normal:20", "AST": "normal:25", "ALP": "normal:80"}, True),
    ("D11_ISOLATED_BILIRUBIN", {"TBIL": "high:40", "ALT": "normal:20", "AST": "normal:25"}, False),  # ALP missing
    ("D12_UREA_DISPROPORTIONATE", {"UREA": "high:12", "CREA": "normal:80"}, True),
    ("D13_FRIEDEWALD_UNRELIABLE", {"TG": "high:4.52", "LDL": "normal:2.9"}, True),
    ("D13_FRIEDEWALD_UNRELIABLE", {"TG": "high:4.51", "LDL": "normal:2.9"}, False),
    ("D13_FRIEDEWALD_UNRELIABLE", {"TG": "high:6.0"}, False),  # no LDL on the report
    ("D14_ALBUMIN_LOW", {"ALB": "critical_low:14"}, True),
])
def test_rules_match_as_the_scientist_wrote_them(rules, code, facts, matched):
    assert matches(rules[code].condition, _facts(**facts)) is matched


def test_an_insight_keeps_the_results_it_looked_at(rules):
    facts = _facts(ALT="high:88", AST="high:70", NA="normal:140")

    assert evidence_for(rules["D1_HEPATOCELLULAR"].condition, facts) == {
        "ALT": {"status": "high", "value": "88", "comparator": "=", "unit": "u"},
        "AST": {"status": "high", "value": "70", "comparator": "=", "unit": "u"},
    }


@pytest.mark.parametrize(("condition", "message"), [
    ({"biomarker": "XYZ", "status_in": ["high"]}, "Unknown biomarker"),
    ({"biomarker": "GLU_R", "status_in": ["critical_high"]}, "no insight rules"),  # D-014
    ({"biomarker": "K", "status_in": ["raised"]}, "Unknown status"),
    ({"biomarker": "K", "value_over": "5"}, "Unknown or incomplete"),
    ({"biomarker": "K"}, "Unknown or incomplete"),
    ({"all": []}, "non-empty list"),
    ({"biomarker": "K", "value_at_least": "five"}, "number written as text"),
    ("K high", "must be an object"),
])
def test_a_malformed_condition_is_refused(ref, condition, message):
    with pytest.raises(ValueError, match=message):
        validate_condition(condition, ref.biomarkers)


def test_rules_need_a_reviewer_and_a_date(ref):
    document = json.loads((SEEDS_DIR / "insight_rules.json").read_text(encoding="utf-8"))
    del document["reviewed_by"]

    with pytest.raises(ValueError, match="reviewed_by"):
        parse_rules(document, ref)


@pytest.mark.parametrize(("code", "facts"), [
    ("D4B_EGFR_AT_OR_BELOW_15", {"EGFR": "critical_low:<60"}),  # "<60" could be 30; it isn't known to be ≤15
    ("D14_ALBUMIN_LOW", {"ALB": "critical_low:<40"}),  # "<40" could be a normal 38
    ("D1_HEPATOCELLULAR", {"ALT": "high:<50", "AST": "high:55"}),  # "<50" could be a normal 30
])
def test_an_uncertain_status_meets_no_status_condition(rules, code, facts):
    # Gemini review 16, R16-01: a censored value's worst-case status (D-045) is a flag, not a fact.
    built = {k: Fact(f.status, f.value, f.comparator, f.unit, certain=False) for k, f in _facts(**facts).items()}
    built |= {k: f for k, f in _facts(**facts).items() if f.comparator == "="}
    assert matches(rules[code].condition, built) is False


@pytest.mark.parametrize(("condition", "message"), [
    ({"biomarker": "GLU_F", "value_at_least": 6.1}, "number written as text"),  # R16-05
    ({"biomarker": "GLU_F", "value_at_least": True}, "number written as text"),
    ({"biomarker": "GLU_F", "value_at_least": "7.0", "value_below": "6.1"}, "below its"),
    # Gemini review 17, R17-02: these parse as Decimals but break comparisons or can never match.
    ({"biomarker": "GLU_F", "value_at_least": "NaN"}, "number written as text"),
    ({"biomarker": "GLU_F", "value_below": "Infinity"}, "number written as text"),
    ({"biomarker": "GLU_F", "value_at_least": "500"}, "outside GLU_F's plausible limits"),  # max 150
    ({"biomarker": "GLU_F", "value_below": "0.2"}, "outside GLU_F's plausible limits"),  # min 0.2
    ({"biomarker": "CRP", "value_at_least": "20", "value_above": "20"}, "not both"),
    ({"biomarker": "CRP", "value_below": "100", "value_at_most": "100"}, "not both"),
    ({"biomarker": "CRP", "value_above": "100", "value_at_most": "20"}, "below its"),
    ({"biomarker": "CRP", "value_above": "1000"}, "outside CRP's plausible limits"),  # max 1000: never met
])
def test_value_bounds_must_be_text_and_in_order(ref, condition, message):
    with pytest.raises(ValueError, match=message):
        validate_condition(condition, ref.biomarkers)


GUIDANCE = json.loads((SEEDS_DIR / "guidance_rules.json").read_text(encoding="utf-8"))
CRP_RULES = {r["code"]: r["condition"] for r in GUIDANCE["rules"] if r["code"].startswith(("R1_", "R2_"))}


@pytest.mark.parametrize(("crp", "expected"), [
    ("19.9", set()),
    ("20", {"R2_CRP_20_TO_100"}),
    ("100", {"R2_CRP_20_TO_100"}),
    ("100.05", {"R1_CRP_ABOVE_100"}),  # mg/L as printed keeps the lab's decimals (review 71, C-04)
    (">100", {"R1_CRP_ABOVE_100"}),
    ("<100", set()),  # could be 15 or 99: neither band is certain
    ("150", {"R1_CRP_ABOVE_100"}),
])
def test_crp_bands_follow_nice_above_100_and_20_to_100(crp, expected):
    comparator = crp[0] if crp[0] in "<>" else "="
    fact = {"CRP": Fact("high", Decimal(crp.lstrip("<>")), comparator, "mg/L")}
    assert {code for code, condition in CRP_RULES.items() if matches(condition, fact)} == expected
