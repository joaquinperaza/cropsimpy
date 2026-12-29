"""Compare soybean and canola OVERVIEW.OUT files in their original fixed-width format."""

import re

_STAMP = re.compile(r"\b[A-Z]{3} \d\d, \d{4} \d\d:\d\d:\d\d$")


def compare_overview(experiment, reference, text, run_count):
    """Compare a whole FileX in run order, line by line: every character must be DSSAT's.

    Only the wall-clock time of the run, at the end of the line of the version, is ignored.
    Returns the lines that differ, by experiment, run and line number.
    """
    differences = {}
    assert text.endswith("\n") and text.count("*RUN ") == run_count
    run = 0
    for number, (expected, actual) in enumerate(
        zip(reference.splitlines(), text.splitlines(), strict=True), 1
    ):
        if expected.startswith("*RUN "):
            run = int(expected[4:8])
        if expected == actual:
            continue
        if (
            expected.startswith("*DSSAT Cropping System Model Ver.")
            and _STAMP.search(actual)
            and _STAMP.sub("", actual) == _STAMP.sub("", expected)
        ):
            continue
        differences[experiment, run, number] = (expected, actual)
    return differences
