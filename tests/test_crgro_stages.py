"""CROPGRO development under controlled rates, including coincident transitions."""

import pytest

from cropsimpy.crops.crgro.stages import NOT_REACHED, Stages

# The phase dependencies in SBGRO048.SPE, with short synthetic thermal requirements.
NPRIOR = [0, 1, 2, 2, 4, 5, 6, 6, 6, 9, 9, 11, 6, 6]
PHTHRS = [0.0, 2.0, 3.0, 7.0, 3.0, 9.0, 6.0, 6.0, 12.0, 23.0, 36.0, 0.0, 18.0, 19.0]
ONE = [1.0] * 14


def test_stage_dates_and_nodes_at_optimum_temperature_and_day_length():
    # RSTAGES and VSTAGES of DSSAT-CSM 4.8.6.4, called from day 4 with all
    # development factors equal to one and no stress or partitioning to pods.
    s = Stages(1998001, 1998004, PHTHRS, NPRIOR, sdepth=2.0)
    for das in range(4, 75):
        yrdoy = 1998000 + das
        s.rate(das)
        s.rstages(das, yrdoy, ONE, ONE, ONE, ONE, ONE)
        s.vstages(das, yrdoy, dtx=1.0, evmodc=0.0, trifol=0.25, turfac=1.0, xpod=0.0)
        if das == 7:
            # Fractions left from emergence enter V1 and the juvenile phase in parallel.
            assert s.phzacc[2] == s.phzacc[3] == pytest.approx(0.79999197)
        if das == 48:
            assert s.rvstge == 0.25
        if das == 49:
            assert s.rvstge == 0.0

    assert s.nvalph[1:15] == [1, 7, 10, 14, 17, 26, 32, 32, 38, 61, 74, 74, 44, 45]
    assert s.yrnr2 == s.yrnr3 == 1998032
    assert s.stgdoy[6:8] == [1998032, NOT_REACHED]
    assert s.stgdoy[14:16] == [1998001, 1998004]
    assert s.rstage == 8 and s.cropstatus == 1 and s.mdate == 1998074
    assert s.vstage == pytest.approx(9.68333054)
    assert s.seedfrac == pytest.approx(1.02222109)
    assert s.vegfrac == pytest.approx(1.02580547)


def test_reported_emergence_and_acceleration_after_first_seed():
    s = Stages(1998001, 1998004, PHTHRS, NPRIOR, sdepth=5.0, isimi="E")
    fsw = ONE.copy()
    fsw[2] = 0.7
    fsw[9] = fsw[10] = 1.4
    s.rstages(4, 1998004, ONE, ONE, fsw, ONE, ONE)
    assert s.yremrg == 1998004
    assert s.phzacc[2] == pytest.approx(0.7)
    assert s.phzacc[3] == 1.0
    for das in range(5, 41):
        old = s.phzacc[10]
        s.rstages(das, 1998000 + das, ONE, ONE, fsw, ONE, ONE)
    assert s.nr5 < 40
    assert s.phzacc[10] - old == pytest.approx(1.4)
    assert s.phzacc[9] == s.phzacc[10]


def test_transplant_thermal_time_and_prior_day_node_rate():
    s = Stages(1998001, 1998004, PHTHRS, NPRIOR, sdepth=2.0, plme="T")
    s.phzacc[2] = 11.0  # Temperature response times age, as supplied by PHENOL.
    s.rate(4)
    s.rstages(4, 1998004, ONE, ONE, ONE, ONE, ONE)
    assert s.nveg0 == s.nveg1 == s.jpend == 4
    assert s.stgdoy[1:4] == [NOT_REACHED] * 3
    assert s.phzacc[4] == 2.0
    s.vstages(4, 1998004, dtx=1.0, evmodc=0.0, trifol=0.25, turfac=0.5, xpod=0.5)
    assert s.vstage == 3.0625
    s.rate(5)
    assert s.rvstge == 3.0625
