"""Run with PYTHONPATH=src python website/test_weather_stream.py."""
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from cropsimpy.weather import Weather
from ide.examples.weather_stream import convert_csv

DAILY = dict(
    station="code", lat="north", lon="east", date="day", tmin="low",
    tmax="high", rain="precip", srad="solar", temp_unit="C", rain_unit="mm",
    srad_unit="MJ/m2",
)
HEADER = "code,north,east,day,low,high,precip,solar\n"
ROW = "X001,-34,-57,2024-02-28,13,21,5,12\n"
HOURLY = dict(
    station="station", lat="latitude", lon="longitude", elev="altitude",
    date="date", hour="start", temp="air", rain="water", srad="flux",
    temp_unit="°F", rain_unit="in", srad_unit="W/m²",
    delimiter=";", decimal=",", date_format="%d/%m/%Y",
)


def hourly(hours=range(24)):
    rows = ["station;date;start;air;flux;water;latitude;longitude;altitude;unrelated"]
    for h in hours:
        rain = "0,1" if h == 0 else "0,0"
        rows.append(f"ABCD;29/02/2024;{h:02}:00;{32 + h};100;{rain};-34,1;-55;27;85")
    return "\n".join(rows) + "\n"


class LinesOnly(io.StringIO):
    """A streaming reader that forbids pulling all bytes/lines into memory."""

    def read(self, *args):
        raise AssertionError("Use streaming iteration")

    def readlines(self, *args):
        raise AssertionError("Use streaming iteration")


class WeatherStreamTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "output"

    def test_local_hourly_fixed_days_and_metadata(self):
        source = LinesOnly(hourly())
        counts = convert_csv(source, self.folder, **HOURLY)
        self.assertFalse(source.closed)
        self.assertEqual(counts, {"stations": 1, "days": 1, "rows": 24, "files": 2})
        weather = Weather.from_wth(self.folder / "ABCD2401.WTH")
        self.assertEqual(weather, Weather.from_json(self.folder / "ABCD2401.json"))
        self.assertEqual((weather.lat, weather.long, weather.elev), (-34.1, -55, 27))
        day, = weather.days
        self.assertEqual(day.date, date(2024, 2, 29))
        self.assertEqual((day.rain, day.srad), (2.54, 8.64))
        self.assertEqual((day.tmin, day.tmax), (0, round(23 * 5 / 9, 6)))
        self.assertIsNone(day.dewp)
        self.assertIsNone(day.par)

    def test_daily_multiple_stations_and_year_boundary(self):
        path = self.folder.parent / "data.csv"
        rows = [
            ROW.replace("2024-02-28", "2023-12-31"),
            ROW.replace("2024-02-28", "2024-01-01"),
            ROW.replace("X001", "X002"),
            ROW.replace("X001", "X002").replace("02-28", "02-29"),
        ]
        path.write_text(HEADER + "".join(rows), encoding="utf-8-sig")
        counts = convert_csv(path, self.folder, **DAILY, formats=".WTH")
        self.assertEqual(counts, {"stations": 2, "days": 4, "rows": 4, "files": 3})
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {"X0012301.WTH", "X0012401.WTH", "X0022401.WTH"})
        weather = Weather.from_wth(self.folder / "X0022401.WTH")
        self.assertEqual(len(weather.days), 2)
        self.assertEqual(weather.days[-1].date, date(2024, 2, 29))
        self.assertIsNone(weather.elev)

    def test_other_units_and_json_only(self):
        units = dict(DAILY, temp_unit="K", rain_unit="cm", srad_unit="W/m2")
        data = ROW.replace("13,21,5,12", "273.15,294.15,1.25,250")
        convert_csv(io.StringIO(HEADER + data), self.folder, **units, formats=["json"])
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        day, = Weather.from_json(self.folder / "X0012401.json").days
        self.assertEqual((day.tmin, day.tmax, day.rain, day.srad), (0, 21, 12.5, 21.6))

    def test_energy_per_interval_is_not_integrated_twice(self):
        for unit, expected in (("MJ/m2", 100), ("kJ/m2", 0.1), ("J/m2", 0.0001),
                               ("Wh/m2", 0.36), ("kWh/m2", 360)):
            directory = self.folder / unit.split("/")[0]
            convert_csv(io.StringIO(hourly()), directory, **dict(HOURLY, srad_unit=unit))
            day, = Weather.from_wth(directory / "ABCD2401.WTH").days
            self.assertAlmostEqual(day.srad, 24 * expected)

    def test_incomplete_repeated_or_shifted_hours(self):
        for hours in (range(23), range(1, 25), [0, *range(23)], range(25), reversed(range(24))):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                convert_csv(io.StringIO(hourly(hours)), self.folder, **HOURLY)
            self.assertFalse(self.folder.exists())

    def test_invalid_values_headers_and_station_order(self):
        for data in (
            "", HEADER, HEADER.replace("north", "east") + ROW,
            HEADER.replace("north", "missing") + ROW, HEADER + ROW + ROW,
            HEADER + ROW + ROW.replace("02-28", "03-01"),
            HEADER + ROW + ROW.replace("X001", "A000"),
            HEADER + ROW + ROW.replace("02-28", "02-29").replace("-34", "-33"),
            *(HEADER + ROW.replace(a, b) for a, b in (
                ("X001", "../x"), ("-34", "91"), ("-57", "192"), ("13", "23"),
                ("21", "NaN"), ("13", "-99"), ("5,", "-1,"), ("12", "-2"),
                ("12", "inf"), ("13", ""), ("02-28", "02-30"), (",12", ""),
            )),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                convert_csv(io.StringIO(data), self.folder, **DAILY)
            self.assertFalse(self.folder.exists())

    def test_rejects_ambiguous_columns_modes_and_units(self):
        for changes in (
            {"temp": "mean"}, {"tmin": None}, {"rain": "solar"}, {"formats": []},
            {"formats": ["csv"]}, {"srad_unit": "W"}, {"rain_unit": "cumulative"},
            {"temp_unit": "unknown"}, {"decimal": ","},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                convert_csv(io.StringIO(HEADER + ROW), self.folder, **(DAILY | changes))

    def test_late_error_does_not_publish_partial_output(self):
        data = HEADER + ROW + ROW.replace("X001", "X002").replace("13", "NaN")
        with self.assertRaises(ValueError):
            convert_csv(io.StringIO(data), self.folder, **DAILY)
        self.assertEqual(list(self.folder.parent.iterdir()), [])

    def test_detects_bad_round_trip_and_preserves_existing_directories(self):
        for method in ("from_wth", "from_json"):
            with patch.object(Weather, method, return_value=None), self.assertRaises(ValueError):
                convert_csv(io.StringIO(HEADER + ROW), self.folder, **DAILY)
            self.assertFalse(self.folder.exists())
        self.folder.mkdir()
        file = self.folder / "X0012401.WTH"
        file.write_text("original")
        with self.assertRaises(FileExistsError):
            convert_csv(io.StringIO(HEADER + ROW), self.folder, **DAILY)
        self.assertEqual(file.read_text(), "original")


if __name__ == "__main__":
    unittest.main()
