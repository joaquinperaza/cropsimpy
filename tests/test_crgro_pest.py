"""Defoliation in the six treatments with ISWDIS=Y of DSSAT's soybean experiments."""

import pytest
from conftest import DATA

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.pest import Pest
from cropsimpy.crops.crgro.state import State


def _start(case, number, yrplt):
    pest = Pest(DATA / "soybean" / case / f"{case}.SBT", number, yrplt)
    state = State(yrplt=yrplt)
    pest.seasinit(state)
    return pest, state


def _day(pest, s, day, plant=(0.0, 0.0, 0.0, 0.0)):
    s.yrdoy = day
    s.das = day - s.yrplt + 1
    s.clw, s.wtlf, s.sla, s.sldot = map(single, plant)
    pest.rate(s)
    pest.integrate(s)
    return pest.output(s)


@pytest.mark.parametrize(
    ("number", "plant", "lost", "area"),
    [
        (1, (0.0, 0.0, 0.0, 0.0), 0.0, 0.0),
        (2, (0.0, 0.0, 0.0, 0.0), 0.0, 0.0),
        (3, (19.1526451, 19.5495853, 332.058655, 0.0414420851), 0.547023773, 0.0181643981),
        (4, (19.2210426, 19.2904987, 331.858246, 0.0427644849), 0.218902588, 0.00726446323),
    ],
)
def test_cew6(number, plant, lost, area):
    # Leaf mass and specific area at entry to PEST, and the resulting rates, DOY 194.
    pest, s = _start("UFGA7802", number, 1978166)
    for day in range(s.yrplt, 1978194):
        _day(pest, s, day)
    row = _day(pest, s, 1978194, plant)
    assert row["DAP"] == 28
    assert pest.pclmt == (1.0 if number > 2 else 0.0)
    assert s.wlidot == single(lost)
    assert row["DLAI"] == single(area)


def test_pcla_cumulative_damage():
    pest, s = _start("UFQU7902", 2, 1979176)
    for day in range(s.yrplt, 1979243):
        _day(pest, s, day)
    # CLW, WTLF, SLA, SLDOT from CROPGRO before the RATE call, then PCLMT and the two
    # output columns from Pest.OUT. CLFM rounds the accumulated loss once, in kg/ha.
    expected = [
        ((169.922577, 155.468445, 259.066772, 0.548609614), 6.45714283, 0, 0),
        ((174.172531, 159.123932, 253.941315, 0.567407072), 9.68571472, 13, 13),
        ((177.898804, 160.809692, 249.750397, 0.598876774), 12.9142857, 53, 65),
        ((181.343903, 158.119370, 245.606842, 0.618288457), 16.1428566, 54, 120),
        ((184.378632, 154.785355, 241.771774, 0.619955540), 19.3714275, 55, 175),
    ]
    for day, (plant, percent, daily, cumulative) in enumerate(expected, start=1979243):
        row = _day(pest, s, day, plant)
        assert pest.pclmt == single(percent)
        assert row["DLFM"] == daily
        assert row["CLFM"] == cumulative
    for day in range(1979248, 1979304):
        _day(pest, s, day)
    assert pest.pclmt == single(99.9999542)


def test_missing_observations():
    pest, s = _start("UFQU7902", 1, 1979176)
    for day in range(s.yrplt, 1979304):
        row = _day(pest, s, day, (100, 100, 300, 0))
        assert row["CLFM"] == 0.0


def test_progress_replicates_and_dates(tmp_path):
    path = tmp_path / "TEST.SBT"
    path.write_text(
        "@TRNO   DATE  PCLA\n"
        "     1 78165    30\n"
        "     1 78166    40\n"
        "     1 78167    10\n"
        "     1 78167    20\n"
        "     1 78168   -99\n"
        "     1 78169    25\n"
    )
    pest = Pest(path, 1, 1978166)
    s = State(yrplt=1978166)
    pest.seasinit(s)
    for day, level in enumerate([0, 15, 20, 25, 0], start=s.yrplt):
        _day(pest, s, day)
        assert pest.pclmt == level
