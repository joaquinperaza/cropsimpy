import copy
import pickle
from calendar import isleap
from datetime import date, timedelta

import pytest

from cropsimpy.core.dates import (
    csincdat,
    cstimdif,
    expand_year,
    from_yrdoy,
    incdat,
    incyd,
    incyd_run,
    start_date,
    timdif,
    to_yrdoy,
    yr_doy,
)
from cropsimpy.crops.csuts import tfac4, yval1, yvalxy


def test_yrdoy_conversions():
    assert to_yrdoy(date(1982, 1, 15)) == 1982015
    assert from_yrdoy(1982015) == date(1982, 1, 15)
    assert from_yrdoy(81289) == date(1981, 10, 16)  # Two-digit year
    assert yr_doy(1981289) == (1981, 289)


def test_two_digit_years_cross_over_at_35():
    assert expand_year(35001) == 2035001
    assert expand_year(36001) == 1936001
    assert expand_year(1981289) == 1981289
    assert expand_year(-99) == -99


@pytest.mark.parametrize("year", [1, 4, 1900, 1981, 2000, 2023, 2024, 9999])
def test_the_yrdoy_of_every_day_of_a_year(year):
    days = [date.fromordinal(date(year, 1, 1).toordinal() + n) for n in range(365)]
    assert [to_yrdoy(day) for day in days] == [year * 1000 + n for n in range(1, 366)]
    assert to_yrdoy(date(year, 12, 31)) == year * 1000 + (366 if isleap(year) else 365)


def test_date_arithmetic_crosses_years():
    assert incyd(1981365, 1) == 1982001
    assert incyd(1982001, -1) == 1981365
    assert timdif(1981289, 1982174) == 250


def test_a_date_of_five_digits_keeps_its_four_digit_year_across_a_year():
    """`incyd` reads YYDDD as `from_yrdoy` does; INCYD of DSSAT-CSM (`incyd_run`) adds no century."""
    assert incyd(81365, 1) == 1982001
    assert incyd(82001, -1) == 1981365
    assert incyd(35365, 1) == 2036001  # The last two-digit year of the 2000s (Y4K_DOY)
    assert incyd(36001, -1) == 1935365
    assert incyd(81100, 30) == incyd(1981100, 30) == 1981130
    assert incyd_run(81365, 1) == 82001
    for day in (1899365, 1980059, 1981365, 2000366, 2100365):
        assert [incyd_run(day, n) for n in (-400, -1, 1, 400)] == [
            incyd(day, n) for n in (-400, -1, 1, 400)
        ]


def test_date_arithmetic_of_dates_that_are_not_of_the_calendar():
    """What INCYD, INCDAT, TIMDIF and YR_DOY of DSSAT-CSM return for a start on -99, 901, 1901."""
    dates = (-100, -99, 901, 1901)
    assert [incyd_run(day, -1) for day in dates] == [-736, -735, 2169, 3170]
    assert [incdat(day, -1) for day in dates] == [-736, -735, 2168, 3170]
    assert [incyd_run(day, 1) for day in dates] == [-734, -733, 2171, 3172]
    assert [incyd(day, 1) for day in (-100, -99)] == [-734, -733]  # A missing date has no century
    assert [timdif(day, 1980165) for day in dates] == [723459, 723458, 722458, 722093]
    assert [yr_doy(day) for day in dates] == [(0, -100), (0, -99), (0, 901), (1, 901)]


def test_a_start_that_is_not_a_day_of_the_calendar():
    start = start_date(-99)
    assert to_yrdoy(start) == -99
    assert to_yrdoy(start_date(901) - timedelta(days=1)) == 2169
    assert to_yrdoy(start_date(901) + timedelta(days=1)) == 2171
    assert (date(1980, 1, 1) - start).days == timdif(-99, 1980001)
    assert start < date(1899, 1, 1)
    assert [to_yrdoy(x) for x in (copy.copy(start), copy.deepcopy(start))] == [-99, -99]
    assert to_yrdoy(pickle.loads(pickle.dumps(start))) == -99
    assert start_date(1980165) == date(1980, 6, 13)


def test_the_starts_that_are_not_of_the_calendar_are_different_dates():
    """They compare by their YRDOY, as DSSAT-CSM compares its integers, and never equal a date."""
    first, second = start_date(-99), start_date(901)
    assert (to_yrdoy(first), to_yrdoy(second)) == (-99, 901)
    # The same code, in two instances
    assert first == start_date(-99) and (first != start_date(-99)) is False
    assert hash(first) == hash(start_date(-99))
    assert first <= start_date(-99) and first >= start_date(-99)
    assert second + timedelta(days=1) == start_date(2171)
    # Different codes
    assert first != second and (first == second) is False
    assert first < second and first <= second and second > first and second >= first
    assert not second < first and not first > second
    assert sorted([start_date(1901), second, first]) == [first, second, start_date(1901)]
    seasons = {first: "first", second: "second", start_date(-99): "first again"}
    assert seasons == {first: "first again", second: "second"}
    assert len({first, second, start_date(901), start_date(1901)}) == 3
    # Dates of the calendar, on either side: the one that every instance is built on too
    for day in (date(1, 1, 1), date(2, 6, 19), date(1980, 6, 13), date(9999, 12, 31)):
        for start in (first, second, start_date(2170)):
            assert start != day and day != start
            assert (start == day) is False and (day == start) is False
            assert start < day and start <= day and day > start and day >= start
            assert not start > day and not start >= day and not day < start and not day <= start
            assert len({start: 1, day: 2}) == 2
    assert min(date(1980, 6, 13), second, first) is first
    assert first != -99 and first != "start"
    with pytest.raises(TypeError):
        assert first < -99
    assert repr(second) == "Undated(901)"


def test_cstimdif_counts_days_and_goes_negative_for_a_stage_not_reached():
    assert cstimdif(1981289, 1981300) == 11
    assert cstimdif(1981289, 1982174) == 250
    assert cstimdif(9999999, 1981300) < 0


def test_csincdat_treats_every_fourth_year_as_a_leap_year():
    assert csincdat(1982141, 10) == 1982151
    assert csincdat(1981360, 10) == 1982005
    assert csincdat(1900365, 1) == 1900366  # 1900 was not a leap year; CSINCDAT thinks it was.


def test_tfac4_follows_the_four_cardinal_temperatures():
    cardinal = [0.0, 0.0, 26.0, 50.0, 60.0]  # Index 0 is not used.
    assert tfac4(cardinal, -5.0) == (0.0, 0.0)
    assert tfac4(cardinal, 13.0) == (0.5, 13.0)
    assert tfac4(cardinal, 40.0) == (1.0, 26.0)
    assert tfac4(cardinal, 55.0) == (0.5, 13.0)
    assert tfac4(cardinal, 70.0) == (0.0, 0.0)


def test_yvalxy_interpolates_and_holds_the_ends():
    x = [0.0, 0.0, 220.0, 330.0, 440.0, -99.0, -99.0, -99.0, -99.0, -99.0, -99.0]
    y = [0.0, 0.00, 0.71, 1.00, 1.08, -99.0, -99.0, -99.0, -99.0, -99.0, -99.0]
    assert yvalxy(x, y, 330.0) == pytest.approx(1.0)
    assert yvalxy(x, y, 385.0) == pytest.approx(1.04)
    assert yvalxy(x, y, -10.0) == 0.0
    assert yvalxy(x, y, 9999.0) == 1.08


def test_yval1_interpolates_between_stages_and_stops_at_the_last_value():
    values = [8.0, 6.4, 5.3, 4.0, -99.0, -99.0, -99.0, -99.0, -99.0, -99.0]
    assert yval1(values, 0, 9, 1.5) == pytest.approx(5.85)
    assert yval1(values, 0, 9, 3.0) == 4.0
    assert yval1(values, 0, 9, 7.2) == 4.0
