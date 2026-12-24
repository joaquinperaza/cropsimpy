"""The phosphorus reports of a session of crops with pests, against DSSAT-CSM v4.8.6.4.

``P_Plant`` computes the P that pests take from the plant (``PestShutP``, ``PestRootP``,
``PestShelP``, ``PestSeedP``) in its integration and nowhere else, and keeps its variables from
one run to the next. A crop that ends while a pest feeds on it leaves the loss of its last day
to the next crop whose P is simulated, and ``OpPlantP`` adds it to the losses of that crop
every day from its planting to its first integration, when the plant has no P to lose yet:
``PlantPBal.OUT`` reports a loss to pests that the crop never had, and its balance does not
close by that amount. That is a defect of DSSAT-CSM, reproduced here as it is.

``P_Ceres`` sums the P of the roots senesced in a day over the layers and adds the sum to the
total of the season (``SENESCE % CumResE(P)``), in single precision. ``SoilPoBal.OUT`` writes
the difference of that total from a day to the next (``SENESP``): on a day without senescence
it is exactly zero, and never a negative zero.

DSSAT-CSM ran the treatments 7 and 8 of ``ITSA1415.SGX`` (CERES-Sorghum, with phosphorus) from
a batch file, with pests on both (``ITSA1415.SGT``, ``DISES = Y``) and the daily tables of the
balances (``VBOSE = D``): ``tests/data/itsa1415_pests_p_session``. ``P_CGRO`` calls the same
``P_Plant``: DSSAT-CSM also ran the treatments 4 and 5 of ``GHWA0205.PNX`` (CROPGRO peanut, with
phosphorus) with pests (``GHWA0205.PNT``): ``tests/data/ghwa0205_pests_p_session``. See "Pests
and phosphorus between runs" in ``tests/data/README.md``.
"""

import gzip
from functools import cache

import pytest
from conftest import DATA, INPUTS, arguments, as_written, read_summary
from reference.phosphorus import check_balance
from reference.validate_soybean import Inputs

from cropsimpy.core.fortran import f_fmt
from cropsimpy.core.session import Session
from cropsimpy.io.out import read_balance_report
from cropsimpy.management import Experiment

FOLDER = DATA / "itsa1415_pests_p_session"
WEATHER = ("SMKO1401.WTH", "SMKO1501.WTH")
OUTPUTS = {"PlantPBal.OUT", "SoilPoBal.OUT", "Summary.OUT", "Pest.OUT"}
PEANUT = DATA / "ghwa0205_pests_p_session"


@cache
def runs():
    session = Session("B", OUTPUTS)
    results = []
    for treatment in (7, 8):
        kw = arguments(FOLDER / "ITSA1415.SGX", treatment, WEATHER, "CERES-SG.SOL", "SGCER048")
        results.extend(session.run(**kw))
    return results


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    """The reports of DSSAT-CSM, unpacked."""
    folder = tmp_path_factory.mktemp("pests_p_session")
    for name in ("PlantPBal.OUT", "SoilPoBal.OUT"):
        (folder / name).write_bytes(gzip.decompress((FOLDER / f"{name}.gz").read_bytes()))
    return folder


def test_the_session_is_that_of_dssat():
    for position, result in enumerate(runs()):
        expected = read_summary(FOLDER / "Summary.OUT", position)
        for code in ("PDAT", "MDAT", "HWAM", "CWAM", "PI#M", "PICM", "PUPC", "SPAM"):
            assert as_written(expected[code], result.summary[code]), (position, code)


def test_a_crop_starts_with_the_pest_loss_of_p_of_the_crop_before(folder):
    first, second = runs()
    # The pests of the first crop take P from it until its last day
    last = first.plant_p_balance["daily"][-1]
    assert last["PPest"] > 0.01
    # ... and the second crop counts that loss on each of its days before its emergence,
    # when it has no P: the same value, five times
    start = second.plant_p_balance["daily"][:6]
    assert [row["DAP"] for row in start] == [0, 1, 2, 3, 4, 5]
    assert [row["PPest"] == last["PPest"] for row in start] == [True] * 5 + [False]
    assert [row["TOTPAD"] for row in start[:5]] == [0.0] * 5
    # Every day and the seasonal report of both runs, as DSSAT-CSM wrote them
    check_balance(folder, [first, second], "PlantPBal.OUT")
    season = second.plant_p_balance["season"].splitlines()
    expected = read_balance_report(folder / "PlantPBal.OUT")[1].season
    for label in ("Pest / disease damage", "Total P balance"):
        (line,) = [x.rstrip() for x in season if label in x]
        assert line in expected, label
    assert "   Pest / disease damage          -   0.065   0.065   0.000   0.000   0.000" in season
    assert " Total P balance                      0.065" in season


def test_the_senesced_p_of_a_day_is_written_as_dssat_writes_it(folder):
    results = runs()
    check_balance(folder, results, "SoilPoBal.OUT")
    reports = read_balance_report(folder / "SoilPoBal.OUT")
    days = 0
    for report, result in zip(reports, results, strict=True):
        rows = result.organic_p_balance["daily"]
        assert len(rows) == len(report.rows) > 100
        for expected, row in zip(report.rows, rows, strict=True):
            # The field as SoilPoBal_C writes it (F8.3). A day without senescence leaves the
            # total of the season as it was: 0.000, where a sum in double precision is off by
            # some 1e-11 kg/ha on a few days of each run and is written -0.000.
            assert f_fmt(row["SENESP"], 8, 3).strip() == expected["SENESP"], (report.run, row)
            days += float(expected["SENESP"]) > 0.0
    assert days > 10  # the roots of both crops senesce


@cache
def peanut_runs():
    filex = PEANUT / "GHWA0205.PNX"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(INPUTS / "crgro", INPUTS, "PN")
    inputs.start_experiment(filex)
    inputs.session = Session("B", OUTPUTS)
    return [inputs.run(experiment, treatment) for treatment in (4, 5)]


def test_a_cropgro_crop_starts_with_the_pest_loss_of_p_of_the_crop_before(tmp_path):
    first, second = peanut_runs()
    for position, result in enumerate((first, second)):
        expected = read_summary(PEANUT / "Summary.OUT", position)
        for code in ("PDAT", "MDAT", "HDAT", "HWAM", "CWAM", "PI#M", "PICM", "PUPC", "SPAM"):
            assert as_written(expected[code], result.summary[code]), (position, code)
    # A root worm feeds on the first crop until it ends, 38 days after its planting: DSSAT-CSM
    # counts a loss of P that is negative on that day (the roots have less P than nothing)
    last = first.plant_p_balance["daily"][-1]
    assert (last["DAP"], round(last["PPest"], 5)) == (38, -0.0025)
    # ... and the second crop counts it on each of its days before its emergence
    start = second.plant_p_balance["daily"][:7]
    assert [row["DAP"] for row in start] == [0, 1, 2, 3, 4, 5, 6]
    assert [row["PPest"] == last["PPest"] for row in start] == [True] * 6 + [False]
    (tmp_path / "PlantPBal.OUT").write_bytes(
        gzip.decompress((PEANUT / "PlantPBal.OUT.gz").read_bytes())
    )
    check_balance(tmp_path, [first, second], "PlantPBal.OUT")
    season = second.plant_p_balance["season"].splitlines()
    assert "   Pest / disease damage          -  -0.015   0.000  -0.015   0.000   0.000" in season
    assert " Total P balance                     -0.015" in season
