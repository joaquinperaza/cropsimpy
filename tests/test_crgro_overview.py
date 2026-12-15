"""Compare the complete soybean OVERVIEW.OUT from every mode-A run with DSSAT-CSM."""

from decimal import Decimal

import pytest
from conftest import INPUTS
from reference.overview_comparison import compare_overview

from cropsimpy.io.sol import description_field, family_field
from cropsimpy.soil import Soil


def test_soil_labels_preserve_blanks_until_edited():
    soil = Soil.from_sol(INPUTS / "soybean/Soil/BR.SOL", "BRPA080004")
    assert (soil.description, soil.family) == ("Oxisol", "Oxisols")
    assert (description_field(soil), family_field(soil)) == ("  Oxisol", "    Oxisols")
    assert "_text" not in soil.to_json()
    soil.description, soil.family = "Updated soil", "Updated family"
    assert (description_field(soil), family_field(soil)) == (soil.description, soil.family)


@pytest.fixture(scope="module")
def overview_differences(soybean_reference, soybean_supplemental):
    """Check every run, including the file title and separators between runs."""
    differences = {}
    experiments = sorted({experiment for experiment, _ in soybean_supplemental})
    assert len(experiments) == 36
    for experiment in experiments:
        path = soybean_reference / experiment / "OVERVIEW.OUT"
        reference = path.read_text(encoding="latin-1")
        runs = [key for key in sorted(soybean_supplemental) if key[0] == experiment]
        text = "".join(soybean_supplemental[key].overview for key in runs)
        differences.update(compare_overview(experiment, reference, text, len(runs)))
    return differences


# Each discrepancy here is also checked against its previous error. Never
# exempt an entire row, variable, or treatment from the comparison.
KNOWN = {
    ("LUGO9501", 12, "Phys. Mat", 66): ("0.02", "0.03"),
    ("NCRM8701", 8, "Stem N at maturity (kg/ha)", 64): ("9", "8"),
    ("NCRM8701", 10, "First Flower-First Seed", 146): ("0.006", "0.005"),
    ("PARA1801", 12, "Harv. Mat", 66): ("0.17", "0.18"),
    ("PARA1801", 12, "Planting to Harvest ...", 146): ("0.027", "0.029"),
}


def test_complete_soybean_overview(overview_differences):
    for key, (reference, value) in overview_differences.items():
        assert key in KNOWN, (key, reference, value)
        old_reference, old_value = KNOWN[key]
        assert reference == old_reference
        expected = Decimal(reference)
        assert abs(Decimal(value) - expected) <= abs(Decimal(old_value) - expected), key


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="CROPGRO nitrogen vs DSSAT 4.8.6.4")
def test_soybean_overview_nitrogen(overview_differences):
    assert not overview_differences, overview_differences
