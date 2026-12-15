"""Compare the complete soybean OVERVIEW.OUT from every mode-A run with DSSAT-CSM."""

import re
from decimal import Decimal

import pytest
from conftest import INPUTS

from cropsimpy.io.sol import description_field, family_field
from cropsimpy.soil import Soil

# Half-open slices of the stage fields that can differ in floating point arithmetic.
# Dates, day counts, stage names, reproductive stage and measurements stay exact.
_STAGE = ((23, 31), (32, 38), (39, 44), (45, 49), (50, 54), (55, 60), (61, 66), (67, 72), (73, 78))
_PHASES = (" Emergence ", " First Flower-", " First Seed -", " Planting to Harvest ...")
_STAMP = re.compile(r"\b[A-Z]{3} \d\d, \d{4} \d\d:\d\d:\d\d$")


def test_soil_labels_preserve_blanks_until_edited():
    soil = Soil.from_sol(INPUTS / "soybean/Soil/BR.SOL", "BRPA080004")
    assert (soil.description, soil.family) == ("Oxisol", "Oxisols")
    assert (description_field(soil), family_field(soil)) == ("  Oxisol", "    Oxisols")
    assert "_text" not in soil.to_json()
    soil.description, soil.family = "Updated soil", "Updated family"
    assert (description_field(soil), family_field(soil)) == (soil.description, soil.family)


def numeric_fields(line, section):
    """Return the slices and names of simulated values in the Fortran formats."""
    if section == "*SIMULATED" and re.match(r"^ [ \d]\d [A-Z]{3} ", line):
        return line[13:23].strip(), _STAGE
    if section == "*MAIN" and len(line) == 77 and "(dap)" not in line:
        return line[:56].strip(), ((56, 64),)
    if section == "*ENVIRONMENTAL" and line.startswith(_PHASES):
        # Water use and stress, excluding the observed weather and number of days.
        return line[:24].strip(), tuple((i - 7, i) for i in (81, 88, 125, 132, 139, 146, 153, 160))
    if section == "*Resource":
        if "Soybean YIELD :" in line:
            return "Yield", ((35, 43),)
        if "Productivity" in line or "during growing season" in line:
            spans = ((41, 48), (75, 82)) if line[74:75] == "=" else ((41, 48),)
            return line[:41].strip(), spans
    return "", ()


def compare_line(expected, produced, section):
    """Check every character, allowing up to 5% only in simulated numeric fields."""
    if expected.startswith("*DSSAT Cropping System Model Ver."):
        assert _STAMP.search(produced) and _STAMP.sub("", produced) == _STAMP.sub("", expected)
        return
    name, fields = numeric_fields(expected, section)
    start = 0
    for left, right in fields:
        assert expected[start:left] == produced[start:left]
        start = right
        ref, value = expected[left:right], produced[left:right]
        if ref == value:
            continue
        assert re.fullmatch(r" *-?\d+(?:\.\d*)?", value)
        assert ref.find(".") == value.find(".")
        a, b = Decimal(ref), Decimal(value)
        assert a not in (0, -99) and b != -99
        if abs(a - b) > abs(a) * Decimal("0.05"):
            yield name, right, ref.strip(), value.strip()
    assert expected[start:] == produced[start:]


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
        assert text.endswith("\n") and text.count("*RUN ") == len(runs)
        section = ""
        run = 0
        for number, (expected, actual) in enumerate(
            zip(reference.splitlines(), text.splitlines(), strict=True), 1
        ):
            if expected.startswith("*"):
                section = expected.split()[0]
            if expected.startswith("*RUN "):
                run = int(expected[4:8])
            if expected == actual:
                continue
            try:
                for name, end, ref, value in compare_line(expected, actual, section):
                    key = (experiment, run, name, end)
                    assert key not in differences
                    differences[key] = (ref, value)
            except AssertionError as exc:
                raise AssertionError(
                    f"{experiment} run {run} OVERVIEW.OUT line {number}\n"
                    f"DSSAT: {expected!r}\nPython: {actual!r}"
                ) from exc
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
