"""Reader and writer of DSSAT weather files (``.WTH``).

A weather file has a title line, a station section and a daily section::

    *WEATHER DATA : Gainesville, Florida, USA

    @ INSI      LAT     LONG  ELEV   TAV   AMP REFHT WNDHT
      UFGA   29.630  -82.370    10  20.9  13.0  2.00  3.00
    @DATE  SRAD  TMAX  TMIN  RAIN
    78001   5.3  18.3  13.3   4.8

The file is read as DSSAT-CSM reads it. The header line of a section ("@" in column 1) names
its columns, which may come in any order, and a value is looked for under its header: a column
ends at the last character of its header and begins after the header before it. Blank lines and
lines that begin with "!" are skipped. The date is at the start of the line, as YYDDD or as
YYYYDDD. A field of the station line whose first ten characters are blank is not read, and a
latitude given as NaN is zero, as in IPWTH.

The reader also keeps the station header of each file, which DSSAT-CSM reads again in every file
that starts a season, and what its messages about the weather name (`WeatherSource`): the
path of each file, the line of each record, the headers of the daily section and their
columns, whether ``MAKEFILEW`` finds dates of seven digits, a latitude given as NaN
and the first record dated before the record above it.

Fortran sources: ``Weather/IPWTH_alt.for`` (``IPWTH``, ``IpWRec``), ``Utilities/READS.for``
(``PARSE_HEADERS``, ``IGNORE``, ``IGNORE2``, ``IGNORE4``) and ``InputModule/MAKEFILEW.f90``
(dates with four-digit years under a ``$WEATHER`` title).
"""

import math
import os
import re
from dataclasses import replace
from operator import attrgetter
from os import PathLike
from pathlib import Path

from cropsimpy.core.dates import from_yrdoy, to_yrdoy
from cropsimpy.weather.weather import Weather, WeatherDay, WeatherSource

MISSING = -99

# Fields of the station section in the order they are written, with the usual column widths.
_STATION_WIDTHS = {
    "insi": 6,
    "lat": 9,
    "long": 9,
    "elev": 6,
    "tav": 6,
    "amp": 6,
    "refht": 6,
    "wndht": 6,
    "cco2": 6,
}
# Fields of the daily section in the order they are written. IPWTH requires the first four.
_DAILY_FIELDS = (
    "srad", "tmax", "tmin", "rain", "dewp", "wind", "par", "evap", "rhum", "vapr", "dco2", "ozon7",
)  # fmt: skip
_REQUIRED = _DAILY_FIELDS[:4]

# Header codes of each section, with the other spellings that IPWTH accepts.
_STATION = {name.upper(): name for name in _STATION_WIDTHS} | {
    "WTHLAT": "lat",
    "WTHLONG": "long",
    "WELEV": "elev",
    "CO2": "cco2",
}
_DAILY = {name.upper(): name for name in _DAILY_FIELDS} | {
    "TDEW": "dewp",
    "VPRS": "vapr",
    "CO2": "dco2",
}

_TITLE = re.compile(r"[*$]+\s*WEATHER(?:\s+DATA\b)?\s*:?\s*(.*)", re.IGNORECASE)

# The station fields whose text Summary.OUT copies (the site of the run)
_SITE = ("lat", "long", "elev")


class _Codes(dict):
    """The header codes as they are: `_columns` with it gives the code of each column."""

    def get(self, key, default=None):
        return key


_CODES = _Codes()

_Column = tuple[str | None, int, int]  # field, and the slice of the line that holds its data


def read_wth(*paths: str | PathLike[str]) -> Weather:
    """Read one or more weather files of the same station as a single series.

    The station header is taken from the first file and the days of all the files are put in
    date order.
    """
    if not paths:
        raise ValueError("no weather file to read")
    weather, *others = (_read_file(path) for path in paths)
    # The last date of each file: DSSAT-CSM starts a season with the records of one file.
    weather.ends = [max(day.date for day in part.days) for part in (weather, *others) if part.days]
    weather._sources = [part._sources[0] for part in (weather, *others)]
    for other in others:
        weather.days += other.days
    weather.days.sort(key=attrgetter("date"))
    return weather


def _read_file(path: str | PathLike[str]) -> Weather:
    title, columns, station, daily, days = "", None, None, None, []
    headers: list[tuple[str, int, int]] = []
    lines = _text(path).replace("\x00", " ").splitlines()
    first_date = _first_date(lines)
    source = WeatherSource(
        os.fspath(path), headers, first_date > 0, first_date=first_date, text=lines
    )
    previous = 0
    overrun = False
    for number, line in enumerate(lines, start=1):
        source.lines = number
        if line.startswith("\x1a"):  # Ctrl-Z, the end-of-file mark of DOS
            break
        if not line.strip() or line[0] == "!":
            continue
        if line[0] == "@":
            if columns is None:
                columns = _columns(line, _STATION)
            elif station is not None and daily is None:
                # The first column is the date, whatever its header says.
                daily = [column for column in _columns(line, _DAILY)[1:] if column[0]]
                headers += [(code, start + 1, end) for code, start, end in _columns(line, _CODES)]
        elif line[0] in "*$":
            if daily is not None:  # a new section ends the daily records
                break
            if not title and (match := _TITLE.match(line)):
                title = match[1].strip()
        elif daily is not None:
            try:
                day = _day(line, daily)
            except (ValueError, OverflowError):
                raise ValueError(f"{path}, line {number}: no date in {line[:7]!r}") from None
            # Where the record is, for the messages: not a field, so not part of the data.
            day.__dict__["_source"] = source
            day.__dict__["_line"] = number
            yrdoy = to_yrdoy(day.date)
            if yrdoy < previous and source.nonsequential is None:
                # IpWRec: a record dated before the one above it stops the reading.
                source.nonsequential = (len(days), previous, len(days) + 1, yrdoy)
            previous = yrdoy
            overrun = int(line[: _digits(line)]) % 1000 != yrdoy % 1000
            days.append(day)
        elif columns is not None and station is None:
            station, source.lat_error = _station(line, columns)
            # The header of this file: the series takes that of its first file.
            source.__dict__["_station"] = dict(station)
            # The text of the latitude, longitude and elevation columns, which OPSUM copies
            # to Summary.OUT (cropsimpy.crops.summary.SiteData). Not a field of the source.
            source.__dict__["_station_text"] = {
                field: line[start:end] for field, start, end in columns if field in _SITE
            }
    if station is None or daily is None:
        raise ValueError(f"{path}: the station section or the daily header is missing")
    if overrun and len(days) > 1:
        # The last record is of the day 366 of a year of 365 (UAFD0901.WTH and TXCH2101.WTH of
        # the DSSAT-CSM data). IPWTH compares the numbers: the first day of the next year is
        # after it, and has to come from another file. (In the middle of a file the record is
        # taken for that day, and the one that has its date is a repeated one.) IPWTH takes it
        # only as the last record, to initialize a season that starts on a day of another file.
        source.__dict__["_overrun"] = days.pop()
    weather = Weather(**station, title=title, days=days)
    weather._sources = [source]
    return weather


def _first_date(lines: list[str]) -> int:
    """Return the first date of seven digits that ``MAKEFILEW`` finds in the file, or -99.

    It finds one when a "$WEATHER" title comes before the header of the dates, and the line
    after that header begins with seven characters without a blank.
    """
    found = False  # ICASAF
    for number, line in enumerate(lines):
        if "$WEATHER" in line and not found:
            found = True
        elif found and line[:1] == "@" and "DATE" in line:
            first = lines[number + 1][:7].ljust(7) if number + 1 < len(lines) else " " * 7
            return int(first) if " " not in first and first.isdigit() and int(first) > 0 else -99
        elif found and line[:1] == "@" and "YEAR" in line:
            following = lines[number + 1] if number + 1 < len(lines) else ""
            year, doy = following[:4].strip(), following[5:8].strip()
            if year.isdigit() and doy.isdigit() and int(year) * 1000 + int(doy) > 0:
                return int(year) * 1000 + int(doy)
            return -99
    return -99


def _text(path: str | PathLike[str]) -> str:
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _columns(header: str, fields: dict[str, str]) -> list[_Column]:
    """Return the columns of a header line: the field of each one and where its data are.

    As in ``PARSE_HEADERS``, the header codes are separated by blanks, a "!" ends the header,
    and the data of a column go from the blank after the previous code to the end of its own.
    The field is ``None`` if the code is not one of ``fields``.
    """
    columns, start = [], 0
    for match in re.finditer("[^ ]+", header.split("!")[0][1:]):
        end = match.end() + 1  # the "@" in column 1 is not in the text searched
        columns.append((fields.get(match[0].rstrip(".").upper()), start, end))
        start = end + 1
    return columns


def _station(line: str, columns: list[_Column]) -> tuple[dict[str, str | float | None], bool]:
    """Return the values of the station line, and whether the latitude is NaN."""
    station: dict[str, str | float | None] = {"insi": "", "lat": None, "long": None}
    lat_error = False
    for field, start, end in columns:
        text = line[start:end]
        # IPWTH reads a field only when the first ten characters of its columns are not blank.
        if field and text[:10].strip():
            station[field] = text.strip() if field == "insi" else _number(text)
            if field == "lat":
                # NaN: IPWTH takes zero and warns. A latitude that is not a number keeps the
                # missing value, without a warning: the error code of its READ is overwritten
                # by the READ that follows it, of the same text as characters.
                try:
                    lat_error = math.isnan(float(text.split()[0]))
                except ValueError:
                    lat_error = False
                if lat_error:
                    station[field] = 0.0
    for field in ("lat", "long"):  # these are not optional: they keep the missing-value code
        if station[field] is None:
            station[field] = float(MISSING)
    return station, lat_error


def _digits(line: str) -> int:
    """The digits of the date of a record: YYYYDDD or YYDDD."""
    return 7 if line[:7].isdigit() else 5


def _day(line: str, columns: list[_Column]) -> WeatherDay:
    date = from_yrdoy(int(line[: _digits(line)]))
    return WeatherDay(date, **{field: _number(line[start:end]) for field, start, end in columns})


def reread(day: WeatherDay, headers: list[tuple[str, int, int]]) -> WeatherDay:
    """Return a record with the values that its line has in the columns of another file.

    IPWTH does not read the header of the file of the next year when a season goes on in it: it
    looks for the values where the header of the file that started the season has them. A value
    that is no longer the one of the file, because the record was changed, stays.
    """
    source, number = Weather.source_of(day)
    assert source is not None
    line = source.text[number - 1]
    own, other = (_day(line, _daily_columns(columns)) for columns in (source.headers, headers))
    values = {
        name: getattr(other, name)
        for name in _DAILY_FIELDS
        if name != "evap" and getattr(day, name) == getattr(own, name)
    }
    again = replace(day, **values)
    again.__dict__["_source"], again.__dict__["_line"] = source, number
    return again


def _daily_columns(headers: list[tuple[str, int, int]]) -> list[_Column]:
    """The columns of the daily values, from the headers that a file keeps (`WeatherSource`)."""
    return [(_DAILY[code], start - 1, end) for code, start, end in headers[1:] if code in _DAILY]


def _number(text: str) -> float | None:
    """Read a number as a list-directed ``READ`` does: the first item of the text.

    ``None`` is returned for the missing value (-99) and for what IPWTH replaces with it: a
    blank, a NaN and anything that is not a number.
    """
    try:
        value = float(text.split()[0])
    except (IndexError, ValueError):
        return None
    return value if math.isfinite(value) and value != MISSING else None


def write_wth(weather: Weather, path: str | PathLike[str] | None = None) -> str:
    """Return a weather series as the text of a ``.WTH`` file, and write it to ``path`` if given.

    Dates are written as YYDDD when the two-digit years give back the same dates. Otherwise they
    are written as YYYYDDD under a ``$WEATHER`` title, which is how DSSAT-CSM 4.8 knows them.
    """
    days = weather.days
    digits = 7 if any(from_yrdoy(to_yrdoy(day.date) % 100000) != day.date for day in days) else 5
    station = [name for name in _STATION_WIDTHS if name != "cco2" or weather.cco2 is not None]
    daily = [
        name
        for name in _DAILY_FIELDS
        if name in _REQUIRED or any(getattr(day, name) is not None for day in days)
    ]
    lines = [f"{'$' if digits == 7 else '*'}WEATHER DATA : {weather.title}".rstrip(), ""]
    lines += _table(
        station,
        [_STATION_WIDTHS[name] for name in station],
        [[weather.insi, *(_cell(getattr(weather, name)) for name in station[1:])]],
    )
    lines += _table(
        ["date", *daily],
        [digits, *(6 for _ in daily)],
        [
            [f"{to_yrdoy(day.date):07d}"[-digits:], *(_cell(getattr(day, name)) for name in daily)]
            for day in days
        ],
    )
    text = "\n".join(lines) + "\n"
    if path is not None:
        Path(path).write_text(text, encoding="utf-8")
    return text


def _cell(value: float | None) -> str:
    return str(MISSING) if value is None else repr(float(value))


def _table(names: list[str], widths: list[int], rows: list[list[str]]) -> list[str]:
    """Lay out a header line and its data lines, each value right-aligned under its header.

    The widths are the usual ones of the format. A column is widened if a value needs it, so
    that a blank always separates it from the column before.
    """
    fitted = []
    for i, (name, width) in enumerate(zip(names, widths)):
        longest = max((len(row[i]) for row in rows), default=0)
        fitted.append(max(width, len(name) + 1, longest + (1 if i else 0)))
    lines = ["".join(map(str.rjust, row, fitted)) for row in [names, *rows]]
    lines[0] = "@" + lines[0][1:].upper()
    return lines
