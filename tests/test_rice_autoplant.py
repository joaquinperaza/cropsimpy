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
