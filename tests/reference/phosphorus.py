"""Shared verification of crop and soil P against native DSSAT reports."""

import re

from conftest import INPUTS
from reference.validate_soybean import difference

from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_balance_report

BALANCES = {
    "SoilPiBal.OUT": "inorganic_p_balance",
    "SoilPoBal.OUT": "organic_p_balance",
    "PlantPBal.OUT": "plant_p_balance",
}
# Residuals after subtracting nearly equal stocks (up to 7,000 kg P/ha for soil).
# These are absolute limits on closure, not relative allowances on the fluxes.
CLOSURE = {"CBAL": 0.0011, "DBAL": 0.0011, "CUMBAL": 0.0000041, "SPBAL": 0.0000021}


def maize_genotype(entry):
    cultivar = Cultivar.from_cul(INPUTS / "MZCER048.CUL", entry.ingeno)
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / "MZCER048.ECO", cultivar.eco),
        Species.from_spe(INPUTS / "MZCER048.SPE"),
    )


def check_rows(expected, actual, run, report):
    for i, (row, simulated) in enumerate(zip(expected, actual, strict=True)):
        for key, text in row.items():
            value = simulated[key]
            if key in CLOSURE and abs(float(text)) <= CLOSURE[key]:
                assert abs(value - float(text)) <= CLOSURE[key], (run, report, i, key)
                assert abs(value) <= CLOSURE[key]
                continue
            status, error, _ = difference(text, value, key)
            assert status in ("match", "difference"), (run, report, i, key, text, value, error)


def check_balance(ref, results, name, *, detailed=False):
    reports = read_balance_report(ref / name)
    for n, (report, result) in enumerate(zip(reports, results, strict=True), 1):
        actual = getattr(result, BALANCES[name])
        assert report.run == n
        if detailed:
            assert len(report.rows) == (126 if name == "PlantPBal.OUT" else 378)
        check_rows(report.rows, actual["daily"], n, name)
        season = actual["season"].rstrip().removesuffix("*" * 80).rstrip().splitlines()
        # Compare the dates, labels and every printed numeric field of the closing report.
        number = r"[-+]?\d+\.\d+"
        for line, got in zip(report.season, season, strict=True):
            assert re.sub(number, "", line).split() == re.sub(number, "", got).split()
            for x, y in zip(re.findall(number, line), re.findall(number, got), strict=True):
                if "Difference:" in line:
                    assert max(abs(float(x)), abs(float(y))) <= 0.002
                else:
                    assert difference(x, y)[0] in ("match", "difference"), (n, name, line, got)


def check_session(ref, results, count):
    lines = (ref / "SoilPBalSum.OUT").read_text().splitlines()
    header = next(line[1:].split() for line in lines if line.startswith("@Run"))
    rows = [line.split() for line in lines if line.strip() and line.strip()[0].isdigit()]
    actual = [row for result in results for row in result.p_balance_summary]
    assert len(rows) == count
    for row, got in zip(rows, actual, strict=True):
        assert len(row) == len(got)
        for key, text in zip(header, row, strict=False):
            if key == "SEASBAL":
                assert max(abs(float(text)), abs(got[key])) <= 0.002
            else:
                assert difference(text, got[key], key)[0] in ("match", "difference"), (
                    key,
                    row,
                    got,
                )
