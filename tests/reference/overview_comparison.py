"""Compare soybean and canola OVERVIEW.OUT files in their original fixed-width format."""

import re
from decimal import Decimal

# Half-open slices of the stage fields that can differ in floating point arithmetic.
# Dates, day counts, stage names, reproductive stage and measurements stay exact.
_STAGE = ((23, 31), (32, 38), (39, 44), (45, 49), (50, 54), (55, 60), (61, 66), (67, 72), (73, 78))
_PHASES = (" Emergence ", " First Flower-", " First Seed -", " Planting to Harvest ...")
_STAMP = re.compile(r"\b[A-Z]{3} \d\d, \d{4} \d\d:\d\d:\d\d$")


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
        if "Soybean YIELD :" in line or "Canola YIELD :" in line:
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


def compare_overview(experiment, reference, text, run_count):
    """Compare a whole FileX in run order. Ignore only the wall-clock timestamp."""
    differences = {}
    assert text.endswith("\n") and text.count("*RUN ") == run_count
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
