"""Reader and writer of DSSAT climate files (``.CLI``).

A climate file has a station section, the monthly means of the station and the parameters of
the WGEN weather generator, and may have other sections (range checks, counts of flagged
data), which DSSAT-CSM does not read::

    *CLIMATE : Gainesville,Florida,USA

    @ INSI      LAT     LONG  ELEV   TAV   AMP  SRAY  TMXY  TMNY  RAIY
      UFGA   29.630  -82.370    10  20.9  13.0  16.5  27.4  14.4  1300
    @START  DURN  ANGA  ANGB REFHT WNDHT SOURCE
      1958    49  0.25  0.50   2.0   3.0 Calculated_from_daily_data
    @ GSST  GSDU
         1   365

    *MONTHLY AVERAGES
    @  MTH  SAMN  XAMN  NAMN  RTOT  RNUM  SHMN  AMTH  BMTH
         1  10.9  19.7   6.1  84.0   8.1   -99 0.250 0.500
    ...
    *WGEN PARAMETERS
    @  MTH  SDMN  SDSD  SWMN  SWSD  XDMN  XDSD  XWMN  XWSD  NAMN  NASD ALPHA  RTOT   PDW  RNUM
         1  11.8   0.9   8.2   1.2  19.6   4.8  19.9   4.4   6.1   5.6 0.440  84.0 0.222   8.1
    ...

DSSAT-CSM finds a section by the first six characters of its title line (``*CLIMA``,
``*MONTH``, ``*WGEN ``, in any case) and reads the first data line of ``*CLIMATE`` and twelve
data lines of the monthly sections, one per month in file order, in fixed columns: the
station as ``(6X,2F9.0,F6.0,2F6.0)`` (latitude, longitude, elevation, ``TAV``, ``AMP``), the
monthly means as ``(I6,5(1X,F5.0))`` and the WGEN parameters as ``(I6,14(1X,F5.0))``. The
reader takes each value under its header, as for ``.WTH`` files: in the files that DSSAT's
tools write the two are the same columns, and the headers give the values that DSSAT-CSM does
not read their names. A blank latitude or longitude is zero, as the fixed-column read of
DSSAT-CSM gives it; any other value that is blank or ``-99`` is ``None``. Blank lines and lines
that begin with "!" are skipped.

Fortran sources: ``Weather/WGEN.for`` (``WGENIN``, ``SIMMIN``) and ``Utilities/READS.for``
(``FIND``, ``IGNORE``).
"""

import os
import re
from os import PathLike
from pathlib import Path

from cropsimpy.io.wth import _columns, _text
from cropsimpy.weather.climate import Climate, ClimateMonth, WgenMonth

MISSING = -99

# Station section: field, width and decimals of the layout that DSSAT's tools write. Each
# line of the section is a header line and a data line.
_STATION_LINES = (
    (("insi", 6, None), ("lat", 9, 3), ("long", 9, 3), ("elev", 6, 0), ("tav", 6, 1),
     ("amp", 6, 1), ("sray", 6, 1), ("tmxy", 6, 1), ("tmny", 6, 1), ("raiy", 6, 0)),
    (("start", 6, 0), ("durn", 6, 0), ("anga", 6, 2), ("angb", 6, 2), ("refht", 6, 1),
     ("wndht", 6, 1), ("source", 0, None)),
    (("gsst", 6, 0), ("gsdu", 6, 0)),
)  # fmt: skip
_MONTHLY = (
    ("mth", 6, 0), ("samn", 6, 1), ("xamn", 6, 1), ("namn", 6, 1), ("rtot", 6, 1),
    ("rnum", 6, 1), ("shmn", 6, 1), ("amth", 6, 3), ("bmth", 6, 3),
)  # fmt: skip
_WGEN = (
    ("mth", 6, 0), ("sdmn", 6, 1), ("sdsd", 6, 1), ("swmn", 6, 1), ("swsd", 6, 1),
    ("xdmn", 6, 1), ("xdsd", 6, 1), ("xwmn", 6, 1), ("xwsd", 6, 1), ("namn", 6, 1),
    ("nasd", 6, 1), ("alpha", 6, 3), ("rtot", 6, 1), ("pdw", 6, 3), ("rnum", 6, 1),
)  # fmt: skip
_INTEGERS = {"mth", "start", "durn", "gsst", "gsdu"}
_TEXT = {"insi", "source"}

# Header codes of each section, with the other spellings found in DSSAT's files.
_STATION = {name.upper(): name for line in _STATION_LINES for name, _, _ in line} | {"TAMP": "amp"}
_MONTHLY_FIELDS = {name.upper(): name for name, _, _ in _MONTHLY} | {"MONTH": "mth"}
_WGEN_FIELDS = {name.upper(): name for name, _, _ in _WGEN} | {"MONTH": "mth"}

_TITLE = re.compile(r"\*CLIMATE\s*:?\s*(.*)", re.IGNORECASE)


def read_cli(path: str | PathLike[str]) -> Climate:
    """Read a climate file."""
    title, section, columns = "", None, None
    station: dict = {"insi": "", "lat": 0.0, "long": 0.0}
    tables: dict[str, list] = {"monthly": [], "wgen": []}
    other: list[str] = []
    for number, line in enumerate(_text(path).replace("\x00", " ").splitlines(), start=1):
        if line.startswith("\x1a"):  # Ctrl-Z, the end-of-file mark of DOS
            break
        if line[:1] in ("*", "$"):
            # FIND: a section is known by the first six characters of its title line.
            key = line[:6].upper()
            section = {"*CLIMA": "station", "*MONTH": "monthly", "*WGEN ": "wgen"}.get(key)
            columns = None
            if section == "station" and (match := _TITLE.match(line)):
                title = match[1].strip()
            if section is None:
                section = "other"
                other.append(line)
            continue
        if section == "other":
            other.append(line)
            continue
        if not line.strip() or line[0] == "!" or section is None:
            continue
        if line[0] == "@":
            fields = {"station": _STATION, "monthly": _MONTHLY_FIELDS, "wgen": _WGEN_FIELDS}
            columns = _columns(line, fields[section])
            continue
        if columns is None:
            raise ValueError(f"{path}, line {number}: data without a header line")
        values = _values(line, columns, path, number)
        if section == "station":
            station.update(values)
        else:
            if "mth" not in values:
                raise ValueError(f"{path}, line {number}: no month")
            record = ClimateMonth if section == "monthly" else WgenMonth
            tables[section].append(record(**values))
    while other and not other[-1].strip():
        other.pop()
    climate = Climate(
        **station,
        title=title,
        monthly=tables["monthly"],
        wgen=tables["wgen"],
        other="\n".join(other),
    )
    # The file it was read from, which the messages of WGEN name: not part of the data.
    climate.__dict__["_path"] = os.fspath(path)
    return climate


def _values(line: str, columns, path, number: int) -> dict:
    values: dict = {}
    for i, (field, start, end) in enumerate(columns):
        if field is None:
            continue
        if field == "source":
            values[field] = line[start:].strip()  # text to the end of the line
            continue
        text = line[start:end].strip() if i < len(columns) - 1 else line[start:].strip()
        if field in _TEXT:
            values[field] = text
            continue
        if field in ("lat", "long"):
            # A blank field is zero in the fixed-column read of WGENIN; -99 is kept.
            values[field] = _number(text, path, number) if text else 0.0
            if values[field] is None:
                values[field] = float(MISSING)
            continue
        value = _number(text, path, number)
        if field in _INTEGERS and value is not None:
            if value != int(value):
                raise ValueError(f"{path}, line {number}: {field.upper()} is not a whole number")
            value = int(value)
        values[field] = value
    return values


def _number(text: str, path, number: int) -> float | None:
    """Read a number: ``None`` for a blank and for -99. Anything else stops DSSAT-CSM."""
    if not text:
        return None
    token = text.split()[0]
    try:
        value = float(token)
    except ValueError:
        raise ValueError(f"{path}, line {number}: {token!r} is not a number") from None
    return None if value == MISSING else value


def write_cli(climate: Climate, path: str | PathLike[str] | None = None) -> str:
    """Return a climate as the text of a ``.CLI`` file, and write it to ``path`` if given.

    The values are written in the columns that DSSAT-CSM reads, with the decimals of the files
    of DSSAT's tools, or more when a value needs them. A value that does not fit in its column
    raises ``ValueError``.
    """
    lines = [f"*CLIMATE : {climate.title}".rstrip(), ""]
    for layout in _STATION_LINES:
        names = [name for name, _, _ in layout]
        if layout is _STATION_LINES[1] and not climate.source:
            names = names[:-1]
        lines.append(_header(layout[: len(names)]))
        lines.append("".join(_cell(getattr(climate, name), width, decimals, name)
                             for name, width, decimals in layout[: len(names)]))  # fmt: skip
    for title, layout, months in (
        ("*MONTHLY AVERAGES", _MONTHLY, climate.monthly),
        ("*WGEN PARAMETERS", _WGEN, climate.wgen),
    ):
        if not months:
            continue
        lines += ["", title, _header(layout)]
        for month in months:
            lines.append("".join(_cell(getattr(month, name), width, decimals, name)
                                 for name, width, decimals in layout))  # fmt: skip
    if climate.other:
        lines += ["", climate.other]
    text = "\n".join(lines) + "\n"
    if path is not None:
        Path(path).write_text(text, encoding="utf-8")
    return text


def _header(layout) -> str:
    text = ""
    for name, width, _ in layout:
        text += (" " + name.upper()) if width == 0 else name.upper().rjust(width)
    return "@" + text[1:]


def _cell(value, width: int, decimals: int | None, name: str) -> str:
    if name == "insi":
        return f"  {value}".ljust(width) if len(value) <= 4 else f" {value}"
    if name == "source":
        return f" {value}"
    if value is None:
        return str(MISSING).rjust(width)
    if decimals == 0 and float(value) == int(value):
        text = str(int(value))
    else:
        # The decimals of DSSAT's tools, or more if the value has them, in the column.
        text = f"{value:.{decimals}f}"
        for more in range(decimals + 1, width):
            if float(text) == value:
                break
            longer = f"{value:.{more}f}"
            if len(longer) > width - 1:
                break
            text = longer
    if len(text) > width - 1:
        raise ValueError(f"{name.upper()} = {value} does not fit in the {width - 1} columns "
                         "that DSSAT-CSM reads")  # fmt: skip
    return text.rjust(width)
