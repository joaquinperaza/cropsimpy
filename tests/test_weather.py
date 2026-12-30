from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import pytest

from cropsimpy.weather import Weather, WeatherDay

INPUTS = Path(__file__).parent / "data" / "inputs"
KSAS81 = INPUTS / "KSAS8101.WTH"
KSAS82 = INPUTS / "KSAS8201.WTH"


def read_text(tmp_path, text):
    path = tmp_path / "TEST0001.WTH"
    path.write_text(text, encoding="utf-8", newline="")
    return Weather.from_wth(path)


def test_station_header():
    weather = Weather.from_wth(KSAS81)

    # REFHT, WNDHT and CO2 are not in the file: they stay None.
    assert replace(weather, days=[]) == Weather(
        insi="KSAS", lat=37.18, long=-99.75, elev=226.0, tav=12.0, amp=32.0, title="KSAS8101"
    )


def test_daily_values():
    days = Weather.from_wth(KSAS81).days

    assert len(days) == 92
    assert days[0] == WeatherDay(date(1981, 10, 1), srad=18.9, tmax=23.3, tmin=10.0, rain=0.0)
    assert days[3] == WeatherDay(date(1981, 10, 4), srad=13.8, tmax=26.1, tmin=12.8, rain=34.0)
    assert days[-1] == WeatherDay(date(1981, 12, 31), srad=7.2, tmax=6.7, tmin=-6.7, rain=0.0)
    assert days[0].dewp is None  # a column that the file does not have


def test_first_and_last_date():
    assert Weather.from_wth(KSAS81).first_date == date(1981, 10, 1)
    assert Weather.from_wth(KSAS81).last_date == date(1981, 12, 31)
    assert Weather(insi="ABCD", lat=0.0, long=0.0).first_date is None


def test_two_files_are_read_as_one_series():
    weather = Weather.from_wth(KSAS82, KSAS81)

    assert weather.title == "KSAS8201"  # the station header of the first file
    assert len(weather.days) == 92 + 212
    assert (weather.first_date, weather.last_date) == (date(1981, 10, 1), date(1982, 7, 31))
    dates = [day.date for day in weather.days]
    assert all(after - before == timedelta(days=1) for before, after in pairwise(dates))
    assert weather.days == Weather.from_wth(KSAS81, KSAS82).days


def test_day_lookup():
    weather = Weather.from_wth(KSAS81, KSAS82)

    assert weather.day(date(1982, 1, 1)) is weather.days[92]
    assert weather.day(date(1982, 1, 1)).tmax == -2.2
    with pytest.raises(KeyError):
        weather.day(date(1982, 8, 1))


def test_day_lookup_follows_changes_to_the_days():
    weather = Weather.from_wth(KSAS81)
    weather.day(date(1981, 10, 1))

    weather.days.insert(0, WeatherDay(date(1981, 9, 30), tmax=25.0))
    replaced = weather.days[1] = WeatherDay(date(1981, 10, 1), tmax=20.0)

    assert weather.day(date(1981, 10, 1)) is replaced
    assert weather.day(date(1981, 9, 30)).tmax == 25.0
    assert weather.day(date(1981, 12, 31)) is weather.days[-1]


def test_day_lookup_of_a_repeated_date_gives_its_first_record():
    first, second = (WeatherDay(date(2001, 1, 1), tmax=tmax) for tmax in (20.0, 30.0))
    weather = Weather(insi="ABCD", lat=0.0, long=0.0, days=[first, second])

    assert weather.day(date(2001, 1, 1)) is first


def test_day_index_is_not_part_of_the_data():
    weather = Weather.from_wth(KSAS81)
    weather.day(date(1981, 10, 1))

    assert weather == Weather.from_wth(KSAS81)
    assert set(weather.to_dict()) == set(Weather.__dataclass_fields__)


def test_wth_round_trip(tmp_path):
    weather = Weather.from_wth(KSAS81, KSAS82)
    path = tmp_path / "KSAS8102.WTH"

    text = weather.to_wth(path)

    assert path.read_text(encoding="utf-8") == text
    assert Weather.from_wth(path) == weather


def test_wth_layout_is_the_one_of_dssat():
    lines = Weather.from_wth(KSAS81).to_wth().splitlines()

    assert lines[:6] == [
        "*WEATHER DATA : KSAS8101",
        "",
        "@ INSI      LAT     LONG  ELEV   TAV   AMP REFHT WNDHT",
        "  KSAS    37.18   -99.75 226.0  12.0  32.0   -99   -99",
        "@DATE  SRAD  TMAX  TMIN  RAIN",
        "81274  18.9  23.3  10.0   0.0",
    ]
    assert lines[5:] == KSAS81.read_text().splitlines()[5:]


def test_wth_round_trip_of_optional_columns_and_four_digit_years(tmp_path):
    weather = Weather(
        insi="TEST",
        lat=-34.5,
        long=-99.0,
        cco2=412.5,
        title="A station in the future",
        days=[
            WeatherDay(date(2050, 12, 31), srad=20.25, tmax=30.0, tmin=15.0, rain=0.0, wind=120.0),
            WeatherDay(date(2051, 1, 1), srad=21.0, tmax=-1234.5678, tmin=-2000.0, vapr=1.234),
        ],
    )

    lines = weather.to_wth(tmp_path / "TEST5001.WTH").splitlines()

    assert lines == [
        "$WEATHER DATA : A station in the future",
        "",
        "@ INSI      LAT     LONG  ELEV   TAV   AMP REFHT WNDHT  CCO2",
        "  TEST    -34.5    -99.0   -99   -99   -99   -99   -99 412.5",
        "@  DATE  SRAD       TMAX    TMIN  RAIN  WIND  VAPR",
        "2050365 20.25       30.0    15.0   0.0 120.0   -99",
        "2051001  21.0 -1234.5678 -2000.0   -99   -99 1.234",
    ]
    assert Weather.from_wth(tmp_path / "TEST5001.WTH") == weather


def test_reads_what_dssat_reads(tmp_path):
    weather = read_text(
        tmp_path,
        "$WEATHER DATA: Columns in another order\r\n"
        "! a comment\r\n"
        "@  INSI     LAT    LONG   ELEV   TAV   AMP REFHT WNDHT   CO2 ! not a column\r\n"
        "   ABCD  -34.50  -56.25    -99  17.5              10.0   400\r\n"
        "! another comment\r\n"
        "@  DATE  TMIN  TMAX  TDEW  RH2M  RAIN  SRAD.\r\n"
        "2001001  10.0  20.0 -99.0  55.0        15.5   !no rain\r\n"
        "\r\n"
        "@  DATE  TMIN  TMAX  TDEW  RH2M  RAIN  SRAD.\r\n"
        "2001002  11.0  21.0   9.5  55.0   NaN  16.5\r\n"
        "*END\r\n"
        "2001003  12.0  22.0   9.5  55.0   0.0  17.5\r\n",
    )

    assert replace(weather, days=[]) == Weather(
        insi="ABCD",
        lat=-34.5,
        long=-56.25,
        tav=17.5,
        wndht=10.0,
        cco2=400.0,
        title="Columns in another order",
    )
    assert weather.days == [
        WeatherDay(date(2001, 1, 1), srad=15.5, tmax=20.0, tmin=10.0),
        WeatherDay(date(2001, 1, 2), srad=16.5, tmax=21.0, tmin=11.0, dewp=9.5),
    ]


def test_two_digit_years_and_the_end_of_file_mark(tmp_path):
    weather = read_text(
        tmp_path,
        "*WEATHER : Two centuries\n"
        "@ INSI      LAT     LONG  ELEV   TAV   AMP REFHT WNDHT\n"
        "  ABCD   29.630  -82.370    10  20.9  13.0  2.00  3.00\n"
        "@DATE  SRAD  TMAX  TMIN  RAIN\n"
        "99365   5.3  18.3  13.3   4.8\n"
        "00001  11.1  18.3   8.3   0.0\n"
        "\x1a\n"
        "00002  11.1  18.3   8.3   0.0\n",
    )

    assert [day.date for day in weather.days] == [date(1999, 12, 31), date(2000, 1, 1)]


@pytest.mark.parametrize(
    "text",
    [
        "*WEATHER : No sections\n",
        "*WEATHER : No daily header\n@ INSI   LAT  LONG\n  ABCD  10.0  20.0\n",
        "@ INSI   LAT  LONG\n  ABCD  10.0  20.0\n@DATE  SRAD\nABCDE   5.3\n",
    ],
)
def test_a_file_that_is_not_a_weather_file_is_an_error(tmp_path, text):
    with pytest.raises(ValueError, match="TEST0001.WTH"):
        read_text(tmp_path, text)


def test_json_round_trip(tmp_path):
    weather = Weather.from_wth(KSAS81, KSAS82)
    path = tmp_path / "KSAS.json"

    text = weather.to_json(path)

    assert Weather.from_json(text) == weather
    assert Weather.from_json(path) == weather
    assert weather.to_dict()["days"][0] == {
        "date": "1981-10-01",
        "srad": 18.9,
        "tmax": 23.3,
        "tmin": 10.0,
        "rain": 0.0,
        "dewp": None,
        "wind": None,
        "par": None,
        "evap": None,
        "rhum": None,
        "vapr": None,
        "dco2": None,
        "ozon7": None,
    }


def test_a_file_that_ends_with_the_day_366_of_a_year_of_365(tmp_path):
    """UAFD0901.WTH and TXCH2101.WTH of DSSAT: the next day comes from another file.

    ``IPWTH`` compares the numbers of the dates, and 1983001 is after 1982366. cropsimpy took
    that record as the one of the first of January, and the season went on with it.
    """
    lines = (INPUTS / "UFGA8201.WTH").read_text("latin-1").splitlines()
    last = next(line for line in reversed(lines) if line.startswith("82365"))
    text = "\n".join([*lines[: lines.index(last) + 1], "82366" + last[5:]])
    (tmp_path / "UFGA8201.WTH").write_text(text + "\n", "latin-1")
    weather = Weather.from_wth(tmp_path / "UFGA8201.WTH")
    assert weather.last_date == date(1982, 12, 31)
    assert len(weather.days) == 365


def test_the_day_366_of_a_year_of_365_initializes_a_season_of_another_year(tmp_path):
    """IPWTH takes the last record of the file that a season starts with if it has no day of it.

    A fallow that starts on the planting date of the crop before does so (``START = P``): DSSAT
    looks for the file of the year of ``SDATE``, here UFGA8201.WTH, and the season is of 1984.
    """
    from cropsimpy.core.control import Control
    from cropsimpy.weather.weathr import Weathr

    lines = (INPUTS / "UFGA8201.WTH").read_text("latin-1").splitlines()
    last = next(line for line in reversed(lines) if line.startswith("82365"))
    kept = lines[: lines.index(last) + 1]
    found = {}
    for name, more in (("without", []), ("with", ["82366  11.1  22.2   3.3   4.4"])):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "UFGA8201.WTH").write_text("\n".join([*kept, *more]) + "\n", "latin-1")
        module = Weathr(Weather.from_wth(folder / "UFGA8201.WTH"), control=Control(run=1))
        module.initial_station = "UFGA8201"
        v = module.seasinit(date(1984, 3, 1))
        found[name] = tuple(round(x, 1) for x in (v.srad, v.tmax, v.tmin, v.rain))
    assert found["with"] == (11.1, 22.2, 3.3, 4.4)
    assert found["without"] == tuple(float(last[a : a + 6]) for a in (5, 11, 17, 23))


def test_the_end_of_each_file_is_kept():
    # DSSAT-CSM starts a season with the records of one file: the series keeps where each
    # file ended, in the order they were read.
    weather = Weather.from_wth(KSAS82, KSAS81)
    assert weather.ends == [date(1982, 7, 31), date(1981, 12, 31)]
    assert Weather.from_json(weather.to_json()).ends == weather.ends


@pytest.mark.parametrize("doy,latitude", [(15, -32.3), (172, 42.0), (250, 0.0)])
def test_shared_hourly_curves_match_hang_htemp_and_hrad(doy, latitude):
    from cropsimpy.weather.weathr import _hourly_weather, daylen, hang, hrad, htemp, solar

    dayl, dec, sunset, sunrise = daylen(doy, latitude)
    for maximum, minimum, radiation in [(28.0, 6.7, 19.0), (25.0, 6.7, 19.0), (25.0, 6.7, 12.0)]:
        _, isinb, _ = solar(dayl, dec, radiation, latitude)
        args = (dayl, dec, latitude, sunset, sunrise, maximum, minimum, isinb, radiation)
        curve = _hourly_weather(*args)
        assert _hourly_weather(*args) is curve
        temperatures, light, tavg, tday = curve
        total = daytime = 0.0
        count = 0
        for hour in range(1, 25):
            _, beta = hang(dec, hour, latitude)
            expected = htemp(dayl, hour, sunset, sunrise, maximum, minimum)
            assert temperatures[hour] == expected
            assert light[hour] == hrad(beta, hour, isinb, sunset, sunrise, radiation)
            total += expected
            if sunrise <= hour <= sunset:
                count += 1
                daytime += expected
        assert (tavg, tday) == (total / 24, daytime / count)
