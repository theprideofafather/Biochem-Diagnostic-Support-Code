"""The reference data seed files: what they must cover, and the loader refusing a bad file."""

import shutil

import pytest

from app.ingestion.reference_data import load_reference_data, normalise_unit
from tests.conftest import SEEDS_DIR


def test_seeds_cover_the_routine_respiratory_and_tb_biomarkers(ref):
    assert len(ref.biomarkers) == 24
    assert {"CRP", "PCT", "ADA_PF", "XPERT", "AFB"} <= set(ref.biomarkers)  # D-143, D-145
    assert {code for code in ref.biomarkers if ref.is_coded(code)} == {"XPERT", "AFB"}


def test_every_biomarker_accepts_its_canonical_unit(ref):
    for code, biomarker in ref.biomarkers.items():
        conversion = ref.conversions.get((code, "standard", normalise_unit(biomarker.canonical_unit)))
        assert conversion is not None, code
        assert (conversion.multiplier, conversion.offset) == (1, 0), code


def test_every_biomarker_has_at_least_one_alias(ref):
    aliased = {alias.biomarker_code for alias in ref.aliases.values()}
    assert aliased == set(ref.biomarkers)


def test_urea_nitrogen_in_mmol_per_litre_is_deliberately_missing(ref):
    # Two conventions exist, so it stays quarantined until the expert confirms one (D-011).
    assert ("UREA", "urea_nitrogen", "mmol/l") not in ref.conversions


@pytest.mark.parametrize("name", ["total co2", "tco2"])
def test_total_co2_is_an_alias_of_bicarbonate(ref, name):
    # Over 95% of total CO2 in serum is bicarbonate, and labs use the same range (D-029).
    assert ref.aliases[name].biomarker_code == "HCO3"


def test_bare_co2_is_not_an_alias(ref):
    # On a blood-gas report "CO2" can mean pCO2, a different measurement (D-029).
    assert "co2" not in ref.aliases


@pytest.fixture
def seeds_copy(tmp_path):
    target = tmp_path / "seeds"
    shutil.copytree(SEEDS_DIR, target)
    return target


def test_loader_rejects_a_duplicate_alias(seeds_copy):
    with (seeds_copy / "biomarker_aliases.csv").open("a", encoding="utf-8") as file:
        file.write("  bun ,UREA,standard\n")

    with pytest.raises(ValueError, match="Duplicate alias"):
        load_reference_data(seeds_copy)


def test_loader_rejects_a_name_that_is_both_alias_and_out_of_scope(seeds_copy):
    with (seeds_copy / "out_of_scope_tests.csv").open("a", encoding="utf-8") as file:
        file.write("Urea,testing\n")

    with pytest.raises(ValueError, match="both an alias and out of scope"):
        load_reference_data(seeds_copy)


def test_loader_rejects_a_conversion_without_a_positive_multiplier(seeds_copy):
    with (seeds_copy / "unit_conversions.csv").open("a", encoding="utf-8") as file:
        file.write("K,standard,mg/dL,0,0,testing\n")

    with pytest.raises(ValueError, match="positive multiplier"):
        load_reference_data(seeds_copy)


def test_loader_rejects_plausible_limits_in_the_wrong_order(seeds_copy):
    path = seeds_copy / "biomarkers.csv"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("mmol/L,0,,80,200", "mmol/L,0,,200,80"), encoding="utf-8")

    with pytest.raises(ValueError, match="plausible_min below plausible_max"):
        load_reference_data(seeds_copy)


def test_loader_rejects_an_alias_with_no_unit_it_can_convert(seeds_copy):
    with (seeds_copy / "biomarker_aliases.csv").open("a", encoding="utf-8") as file:
        file.write("Urea N,UREA,urea_typo\n")

    with pytest.raises(ValueError, match="no unit conversion"):
        load_reference_data(seeds_copy)


def test_loader_rejects_negative_decimal_places(seeds_copy):
    path = seeds_copy / "biomarkers.csv"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("Sodium,electrolytes,mmol/L,0,", "Sodium,electrolytes,mmol/L,-1,"), encoding="utf-8")

    with pytest.raises(ValueError, match="negative canonical_places"):
        load_reference_data(seeds_copy)
