"""Daily weather data of one station.

A `Weather` holds what a DSSAT weather file (``.WTH``) holds: the station header and one
`WeatherDay` per day. Field names are the DSSAT header codes in lowercase and a value that
is missing in the file (``-99``) is ``None``.

The file format is handled by `cropsimpy.io.wth`.
"""

import datetime
from dataclasses import dataclass, field
from os import PathLike

from cropsimpy.io.serialization import JsonMixin


@dataclass(eq=False)
class WeatherSource:
    """A weather file that records of a `Weather` were read from.

    DSSAT-CSM names the file, and the line of a record, in its messages about the weather
    (``WARNING.OUT``, ``INFO.OUT``). The reader of ``.WTH`` files keeps them: the series
    gives its files as `Weather.sources`, and `Weather.source_of` gives the file and the line
    of a record. A series built in Python, or read from JSON, has none.
    """

    path: str  # the path the file was read from
    headers: list[tuple[str, int, int]]  # daily headers, with their first and last column
    y4k: bool = False  # a "$WEATHER" title and a first date of seven digits (MAKEFILEW)
    first_date: int = -99  # that first date, YRDOY (FirstWeatherDate)
    lat_error: bool = False  # the latitude is NaN: IPWTH takes zero and warns
    # The first record dated before the one above it: its number and date, and those of the
    # record above it (IpWRec stops on it).
    nonsequential: tuple[int, int, int, int] | None = None
    lines: int = 0  # the lines that IPWTH reads down to the end of its records
    # Its lines: DSSAT-CSM may read the records with the columns or the digits of another file
    # (`Weathr._ipwrec`).
    text: list[str] = field(default_factory=list, repr=False)


@dataclass
class WeatherDay(JsonMixin):
    """The weather of one day."""

    date: datetime.date
    srad: float | None = None  # solar radiation, MJ m-2 d-1
    tmax: float | None = None  # maximum air temperature, deg C
    tmin: float | None = None  # minimum air temperature, deg C
    rain: float | None = None  # precipitation, mm
    dewp: float | None = None  # dew point temperature, deg C
    wind: float | None = None  # wind run, km d-1
    par: float | None = None  # photosynthetically active radiation, mol m-2 d-1
    evap: float | None = None  # pan evaporation, mm
    rhum: float | None = None  # relative humidity, %
    vapr: float | None = None  # vapor pressure, kPa
    dco2: float | None = None  # atmospheric CO2 of the day (header DCO2 or CO2), ppm
    ozon7: float | None = None  # mean ozone concentration from 9:00 to 16:00, ppb


@dataclass
class Weather(JsonMixin):
    """A weather station and its daily records, in date order.

    ``ends`` keeps where each weather file of the series ended, when it was read from files:
    DSSAT-CSM starts a season with the records of one file, the one of the start date, and
    when the record of the day before the start is missing it takes the last record of that
    file. A series without ``ends`` is taken as one file.

    Examples:
        Read two yearly files of a station as one series, look at it, and export a day as JSON.
        Press **Run**: the code runs in your browser.

        ```pyrun
        from cropsimpy.weather import Weather

        weather = Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH")

        print(f"Station {weather.insi}, latitude {weather.lat}, longitude {weather.long}")
        print(f"{len(weather.days)} days, from {weather.first_date} to {weather.last_date}")
        print(f"Rain: {sum(day.rain for day in weather.days):.0f} mm")
        print(f"Coldest night: {min(day.tmin for day in weather.days)} deg C")

        print(weather.days[0].to_json())
        ```

        The records are plain objects: change them before a simulation to try another season.

        ```pyrun
        from datetime import date

        from cropsimpy.weather import Weather

        weather = Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH")

        storm = weather.day(date(1982, 5, 1))
        print("Before:", storm.rain, "mm")
        storm.rain += 40.0
        print("After: ", weather.day(date(1982, 5, 1)).rain, "mm")

        # A warmer season: two degrees more, every day.
        for day in weather.days:
            day.tmax += 2.0
            day.tmin += 2.0
        print("Legacy format, first lines:")
        print("\\n".join(weather.to_wth().splitlines()[:6]))
        ```
    """

    insi: str  # station code
    lat: float  # latitude, degrees (north is positive)
    long: float  # longitude, degrees (east is positive)
    elev: float | None = None  # elevation, m
    tav: float | None = None  # average annual temperature, deg C
    amp: float | None = None  # amplitude of the annual temperature cycle, deg C
    refht: float | None = None  # height of the temperature measurements, m
    wndht: float | None = None  # height of the wind measurements, m
    cco2: float | None = None  # atmospheric CO2 (header column CO2 or CCO2), ppm
    title: str = ""  # text of the title line, after "*WEATHER DATA :"
    ends: list[datetime.date] = field(default_factory=list, compare=False)  # last date of each file
    days: list[WeatherDay] = field(default_factory=list)

    @classmethod
    def from_wth(cls, *paths: str | PathLike[str]) -> "Weather":
        """Read one or more ``.WTH`` files of the same station as a single series.

        The station header is taken from the first file and the days of all the files are put
        in date order.
        """
        from cropsimpy.io.wth import read_wth  # not at the top: that module imports this one

        return read_wth(*paths)

    def to_wth(self, path: str | PathLike[str] | None = None) -> str:
        """Return the series as the text of a ``.WTH`` file, and write it to ``path`` if given."""
        from cropsimpy.io.wth import write_wth

        return write_wth(self, path)

    def day(self, date: datetime.date) -> WeatherDay:
        """Return the record of a date. Raises ``KeyError`` if the series does not have it.

        If a date is repeated, its first record is returned: it is the one DSSAT-CSM uses.
        """
        # The index gives the position of each date in ``days``. It is a plain attribute, not a
        # dataclass field, so it stays out of the JSON and of comparisons. A position that no
        # longer holds the date means that ``days`` has changed: the index is then built again.
        for rebuild in (False, True):
            if rebuild or "_index" not in self.__dict__:
                positions = reversed(range(len(self.days)))  # so that the first record wins
                self._index = {self.days[i].date: i for i in positions}
            i = self._index.get(date, len(self.days))
            if i < len(self.days) and self.days[i].date == date:
                return self.days[i]
        raise KeyError(date)

    @property
    def sources(self) -> list[WeatherSource]:
        """The files the series was read from, in the order they were read.

        Empty for a series built in Python or read from JSON. It is not part of the data: it
        stays out of the JSON and of comparisons.
        """
        return self.__dict__.get("_sources", [])

    @staticmethod
    def source_of(record: WeatherDay) -> tuple[WeatherSource | None, int]:
        """Return the file a record was read from and its line in it.

        ``(None, 0)`` for a record that was not read from a file.
        """
        return record.__dict__.get("_source"), record.__dict__.get("_line", 0)

    @property
    def first_date(self) -> datetime.date | None:
        """The earliest date of the series, or ``None`` if it has no days."""
        return min((day.date for day in self.days), default=None)

    @property
    def last_date(self) -> datetime.date | None:
        """The latest date of the series, or ``None`` if it has no days."""
        return max((day.date for day in self.days), default=None)
