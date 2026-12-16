"""Check the CROPGRO interface from planting through the last day in DSSAT mode A."""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import DATA


@pytest.mark.parametrize("options", [(), ("--isolated",)], ids=["coupled", "isolated"])
def test_daily_reserves_and_cohorts(options):
    # Exercise the same standalone trace reader used for full audits. The
    # ordinary coupled simulations in test_soybean_reports use no trace inputs.
    tests = Path(__file__).parent
    result = subprocess.run(
        [
            sys.executable,
            str(tests / "reference/crgro_interface.py"),
            str(DATA / "crgro_interface"),
            *options,
            "--workers",
            "2",
        ],
        text=True,
        stdout=subprocess.PIPE,
        check=True,
        env={**os.environ, "PYTHONPATH": str(tests.parent / "src")},
    )
    counts = {
        name: ast.literal_eval(row)
        for name, row in (line.split(" ", 1) for line in result.stdout.splitlines())
    }
    assert {name: (row["runs"], row["days"]) for name, row in counts.items()} == {
        "UFGA7801": (2, 245),
        "UFGA7902": (4, 425),
        "UFGW8801": (1, 133),
        "USON0801": (1, 201),
        "TOTAL": (8, 1004),
    }
    assert counts["TOTAL"]["reproductive"] == 597
    assert counts["TOTAL"]["values"] == 191_040
