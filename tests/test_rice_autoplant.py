"""Rice planting dates from DSSAT-CSM 4.8.6.4, Management/AUTPLT.for.

The boundary cases use AUTPLT directly, with INIT reading one planting window
from IPAPLT and RATE receiving the flood depth at the start of each day.
The soil has 10 cm layers, LL 0.1, DUL 0.3, and a management depth of 10 cm.
"""

import pytest

from cropsimpy.core.control import Control
from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.management.experiment import AutomaticPlanting
from cropsimpy.management.planting import AutPlt


def window(method="T", *, mode="A", crop="RI", first=1985246, last=1985254, pudltime=0):
    planting = AutomaticPlanting(
        pfrst=from_yrdoy(first),
        plast=from_yrdoy(last),
        ph2ol=40,
        ph2ou=100,
        ph2od=10,
        pstmn=10,
        pstmx=40,
    )
    return AutPlt(planting, mode, crop, -99, first, plme=method, pudltime=pudltime)


def day(planting, yrdoy, flood=0.0, *, temp=30.0, water=0.1, iswwat="Y"):
    return planting.rate(
        yrdoy, iswwat, [0, 10], [0, 0.3], [0, 0.1], [0, temp], [0, water], flood=flood
    )


@pytest.mark.parametrize("method", ["T", "N"])
def test_first_qualifying_flood_sets_the_date_once(method):
    p = window(method, last=1985256)
    assert day(p, 1985245, 50) == 9999999  # Before the window.
    assert day(p, 1985246, 50, temp=9) == 9999999
    assert day(p, 1985247, 25) == 9999999
    assert day(p, 1985248, 25.0000001) == 9999999  # Exactly 25 as REAL.
    assert p.pudltime == 0
    assert day(p, 1985249, 25.01, temp=10) == 9999999
    assert p.pudltime == 1985254
    for date in range(1985250, 1985254):
        assert day(p, date, 50) == 9999999
    # The flood has gone, the soil is dry and the temperature has fallen.
    assert day(p, 1985254, 0, temp=4) == 1985254
    assert day(p, 1985255) == 1985254


@pytest.mark.parametrize("method", ["T", "N"])
@pytest.mark.parametrize("mode", ["A", "F"])
def test_last_day_takes_precedence_over_the_scheduled_date(method, mode):
    p = window(method, mode=mode, last=1985251)
    assert day(p, 1985246, 26) == 9999999
    assert p.pudltime == p.pwdinl
    with collect(MessageLog(Control(yrdoy=p.pwdinl))) as log:
        date = day(p, p.pwdinl)
    if mode == "A":
        assert (date, p.mdate, p.cropstatus) == (-99, 1985251, 11)
        assert len(log.messages) == 1
        assert log.messages[0].errkey == "AUTPLT"
        # The transplant branch sets SOILWOK even in a dry soil.
        assert log.messages[0].lines == [
            "Conditions not met during defined window for planting",
            "between DAY 1985 246 and DAY 1985 251",
        ]
    else:
        assert (date, p.mdate, p.cropstatus) == (1985251, -99, -99)
        assert not log.messages


def test_the_window_is_compared_with_the_start_date_of_the_controls():
    """IPSIM looks at SDATE, before IPEXP takes the planting date for the start (START = P)."""
    planting = AutomaticPlanting(pfrst=from_yrdoy(1985246), plast=from_yrdoy(1985254))
    # The run starts on day 250, and SDATE is before the window
    assert AutPlt(planting, "A", "RI", -99, 1985250, sdate=1985200).pwdinf == 1985246
    assert AutPlt(planting, "A", "RI", -99, 1985250, sdate=-99).pwdinf == 1985246
    for dates in ({"sdate": 1985250}, {}):
        with pytest.raises(ValueError, match="planting window starts before the simulation"):
            AutPlt(planting, "A", "RI", -99, 1985250, **dates)


def test_no_flood_even_without_the_water_balance():
    p = window()
    assert day(p, p.pwdinf, iswwat="N") == 9999999
    assert day(p, p.pwdinl, iswwat="N") == -99
    forced = window(mode="F")
    assert day(forced, forced.pwdinl, temp=9) == forced.pwdinl


@pytest.mark.parametrize("crop,method", [("RI", "S"), ("RI", "P"), ("RI", "R"), ("MZ", "T")])
def test_other_planting_methods_and_crops_use_soil_moisture(crop, method):
    p = window(method, crop=crop)
    assert day(p, 1985246, 50, water=0.1) == 9999999
    assert day(p, 1985247, 0, water=0.2) == 1985247
    assert p.pudltime == 0


def test_pudltime_is_an_integer_sum_even_at_year_end():
    p = window(first=1985363, last=1986005)
    assert day(p, 1985363, 26) == 9999999
    assert p.pudltime == 1985368
    assert day(p, 1986003, 26) == 9999999
    assert day(p, 1986005, 26) == -99


def test_pudltime_survives_init_in_the_same_session():
    p = window(last=1985251)
    assert day(p, 1985246, 26) == 9999999
    assert day(p, 1985251) == -99
    # AUTPLT has SAVE and no PUDLTIME assignment in INIT, even after a failure.
    next_run = window(first=1986246, last=1986252, pudltime=p.pudltime)
    assert day(next_run, 1986246, 26) == 9999999
    assert day(next_run, 1986251) == 9999999
    assert day(next_run, 1986252) == -99
    fresh = window(first=1986246, last=1986252)
    assert day(fresh, 1986246, 26) == 9999999
    assert day(fresh, 1986251) == 1986251


def test_a_crop_that_is_never_planted_has_the_days_that_ri_opharv_writes():
    """``dscsm048 RICER048 A DTSP8502.RIX`` with PLANT = A and the window 1985-246 to 1985-291.

    No flood stays long enough in the window and no treatment is planted: YRPLT is -99.
    RI_OPHARV:356-369 asks for a planting date only for the days to maturity. Those to the
    panicle initiation are ``TIMDIF(-99, 9999999)``, 3653232, and those to an anthesis date
    of zero ``TIMDIF(-99, 0)``, 99: DSSAT-CSM 4.8.6.4 writes them in ``Evaluate.OUT`` and in
    ``OVERVIEW.OUT``. Every value of ``Summary.OUT`` and ``Evaluate.OUT`` of the six
    treatments is compared as DSSAT writes it.
    """
    from conftest import DATA, INPUTS, as_written
    from reference.validate_soybean import difference, read_reference
    from test_ceres_coupled import _genotypes, _soil

    from cropsimpy.core.session import simulate_treatments
    from cropsimpy.io.observed import read_observed_text
    from cropsimpy.management import Experiment
    from cropsimpy.weather import Weather

    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    for controls in experiment.simulation_controls:
        controls.management.plant = "A"
        controls.planting.pfrst = from_yrdoy(1985246)
        controls.planting.plast = from_yrdoy(1985291)
    profiles = [_soil(experiment, t, "RI") for t in experiment.treatments]
    results = simulate_treatments(
        experiment,
        weather=Weather.from_wth(INPUTS / "DTSP8501.WTH"),
        soil={soil.id: soil for soil in profiles},
        genotypes=_genotypes,
        observed=read_observed_text(INPUTS / "DTSP8502.RIA"),
        rnmode="A",
    )
    reference = read_reference(DATA / "dtsp8502_rice_unplanted")
    assert sorted(reference) == [1, 2, 3, 4, 5, 6]
    compared = 0
    for number, run in enumerate(results, 1):
        assert reference[number]["Summary"]["PDAT"] == "-99"
        assert (reference[number]["Evaluate"]["IDAPS"], run.evaluate["IDAPS"]) == (
            "3653232",
            3653232,
        )
        assert (reference[number]["Evaluate"]["ADAPS"], run.evaluate["ADAPS"]) == ("99", 99)
        assert (reference[number]["Evaluate"]["MDAPS"], run.evaluate["MDAPS"]) == ("-99", -99)
        (line,) = [x for x in run.overview.splitlines() if "Panicle Initiation day" in x]
        assert line.split()[-2:] == ["3653232", "-99"]
        for report, row in (("Summary", run.summary), ("Evaluate", run.evaluate)):
            for code, text in reference[number][report].items():
                value = row.get(code)
                assert difference(text, value, code)[0] == "match", (number, report, code)
                assert as_written(text, value), (number, report, code, text, value)
                compared += 1
    assert compared > 700
