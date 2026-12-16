"""Coupled phosphorus, official GHWA0401 and its Godwin variant, DSSAT 4.8.6.4."""

import gzip
import re
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, printed_tolerance
from reference.validate_soybean import difference

from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.hedley import read_hedley
from cropsimpy.io.out import read_balance_report, read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.soil.soilpi_init import iphedley_inorg
from cropsimpy.weather import Weather

DAILY = {"PlantP.OUT": "plant_p", "SoilPi.OUT": "soil_p", "SOMLITP.OUT": "som_phosphorus"}
BALANCES = {
    "SoilPiBal.OUT": "inorganic_p_balance",
    "SoilPoBal.OUT": "organic_p_balance",
    "PlantPBal.OUT": "plant_p_balance",
}
# Residuals after subtracting nearly equal stocks (up to 6,000 kg P/ha for soil).
# These are absolute limits on closure, not relative allowances on the fluxes.
CLOSURE = {"CBAL": 0.0011, "DBAL": 0.0011, "CUMBAL": 0.0000041, "SPBAL": 0.0000021}


def genotype(entry):
    cultivar = Cultivar.from_cul(INPUTS / "MZCER048.CUL", entry.ingeno)
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / "MZCER048.ECO", cultivar.eco),
        Species.from_spe(INPUTS / "MZCER048.SPE"),
    )


@pytest.fixture(scope="module", params=("century", "godwin"))
def runs(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("phosphorus")
    with ZipFile(DATA / "ghwa0401_experiment" / "phosphorus.zip") as archive:
        archive.extractall(folder)
    ref = folder / request.param
    site = DATA / "ghwa0401_century"
    weather = []
    for year in ("03", "04"):
        path = folder / f"GHWA{year}01.WTH"
        path.write_bytes(gzip.decompress((site / (path.name + ".gz")).read_bytes()))
        weather.append(path)
    experiment = Experiment.from_filex(ref / "GHWA0401.MZX")
    results = simulate_treatments(
        experiment,
        weather=Weather.from_wth(*weather),
        soil=Soil.from_sol(site / "GH.SOL", experiment.field(1).id_soil),
        genotypes=genotype,
        outputs=set(DAILY) | set(BALANCES) | {"Summary.OUT", "SoilPBalSum.OUT"},
    )
    assert len(results) == 9
    return ref, results


def test_phosphorus_summary(runs):
    ref, results = runs
    for row, result in zip(read_summary_text(ref / "Summary.OUT"), results, strict=True):
        codes = row.keys() & result.summary.values.keys()
        assert len(codes) == 83
        for key in codes:
            value = result.summary[key]
            text = row[key]
            if isinstance(value, str):
                assert value.strip() == text
            else:
                assert abs(value - float(text)) <= printed_tolerance(text), (key, value, text)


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


@pytest.mark.parametrize("name", DAILY)
def test_phosphorus_daily(runs, name):
    ref, results = runs
    if name == "SOMLITP.OUT" and ref.name == "godwin":
        assert not (ref / name).exists()
        assert all(not r.som_phosphorus for r in results)
        return
    tables = read_out_text(ref / name)
    for n, (table, result) in enumerate(zip(tables, results, strict=True), 1):
        run, _, _, rows = table
        assert run == n and rows
        check_rows(rows, getattr(result, DAILY[name]), n, name)


@pytest.mark.parametrize("name", BALANCES)
def test_phosphorus_balances(runs, name):
    ref, results = runs
    reports = read_balance_report(ref / name)
    for n, (report, result) in enumerate(zip(reports, results, strict=True), 1):
        actual = getattr(result, BALANCES[name])
        assert report.run == n
        if ref.name == "century":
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


def test_p_balance_session(runs):
    ref, results = runs
    lines = (ref / "SoilPBalSum.OUT").read_text().splitlines()
    header = next(line[1:].split() for line in lines if line.startswith("@Run"))
    rows = [line.split() for line in lines if line.strip() and line.strip()[0].isdigit()]
    actual = [row for result in results for row in result.p_balance_summary]
    # Godwin calls the summary writer only once per run. CENTURY calls it twice.
    assert len(rows) == (10 if ref.name == "century" else 5)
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


def test_hedley_columns_and_fallback(tmp_path):
    path = tmp_path / "GHWA0401.MZH"
    path.write_text(
        "*HEDLEY\n! sample\n@ SLLB PIRES PIBIC PINAO PINAS PIHCL PIHCH PRESI POBIC\n"
        "    15     1     2     4     5     6     7     8   -99\n"
        "    30     3     4     8     5     6     7     8     1\n*END\n"
    )
    h = read_hedley(path)
    assert len(h.layers) == 2 and h.layers[0].pobic is None
    labile, active, stable = iphedley_inorg(h, [0, 15, 30], 2, "GHWA0401.MZX")
    assert labile[1:3] == [3, 7]
    assert active[1:3] == [2, 4]
    assert stable[1:3] == [24, 26]
    path.write_text(path.read_text().replace("     4", "     ?", 1))
    h = read_hedley(path)
    assert h.unreadable == ["pinao"]
    assert iphedley_inorg(h, [0, 15, 30], 2, "GHWA0401.MZX") is None
