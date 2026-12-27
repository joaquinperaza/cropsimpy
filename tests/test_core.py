from calendar import isleap
from datetime import date

import pytest

from cropsimpy.core.dates import (
    csincdat,
    cstimdif,
    expand_year,
    from_yrdoy,
    incyd,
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
