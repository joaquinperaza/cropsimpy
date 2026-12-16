"""Coupled phosphorus, official GHWA0401 and its Godwin variant, DSSAT 4.8.6.4."""

import gzip
from zipfile import ZipFile

import pytest
from conftest import DATA, printed_tolerance
from reference.phosphorus import BALANCES, check_balance, check_rows, check_session, maize_genotype

from cropsimpy.core.session import simulate_treatments
from cropsimpy.io.hedley import read_hedley
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.soil.soilpi_init import iphedley_inorg
from cropsimpy.weather import Weather

DAILY = {"PlantP.OUT": "plant_p", "SoilPi.OUT": "soil_p", "SOMLITP.OUT": "som_phosphorus"}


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
        genotypes=maize_genotype,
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
    check_balance(ref, results, name, detailed=ref.name == "century")


def test_inorganic_p_closure_before_formatting(runs):
    """DSSAT-CSM 4.8.6.004, SoilPiBal.for immediately after adding DAYBAL to CUMBAL."""
    ref, results = runs
    if ref.name == "century":
        # GHWA0401 T7, DAS 239. This is the largest absolute cumulative
        # residual in the nine treatments, printed as 0.001 kg P/ha.
        day = results[6].inorganic_p_balance["daily"][239]
        assert (day["YEAR"], day["DOY"]) == (2004, 156)
        assert day["DBAL"] == 0.00045192427933216095
        assert day["CBAL"] == 0.001455958466976881
        # T8 starts with 5001 kg/ha of residue. PARTIT_C recovers its
        # phosphorus from C:P before assigning the two litter pools.
        assert results[7].inorganic_p_balance["daily"][1]["DBAL"] == 0.0002541840076446533


def test_p_balance_session(runs):
    ref, results = runs
    # Godwin calls the summary writer only once per run. CENTURY calls it twice.
    check_session(ref, results, count=10 if ref.name == "century" else 5)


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
