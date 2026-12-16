"""Stream daily or hourly weather CSVs into verified cropsimpy station-year files.

Import convert_csv in your own script. Pass CSV column names and explicitly
specify units. Only the current station-year of daily records stays in memory.
"""
import csv
import math
from contextlib import nullcontext
from datetime import datetime, timedelta
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory

from cropsimpy.weather import Weather, WeatherDay


def _write_year(weather, folder, formats):
    stem = f"{weather.insi}{weather.days[0].date.year % 100:02}01"
    for fmt in formats:
        path = folder / (stem + (".WTH" if fmt == "wth" else ".json"))
        if path.exists():
            raise ValueError(f"Station-year filename collision for {path.name}")
        if fmt == "wth":
            weather.to_wth(path)
            restored = Weather.from_wth(path)
        else:
            weather.to_json(path, indent=None)
            restored = Weather.from_json(path)
        if restored != weather:
            raise ValueError(f"Data changed on reading back {path.name}")


def convert_csv(
    source, output="weather", *, station, lat, lon, date, rain, srad,
    temp_unit, rain_unit, srad_unit, elev=None, hour=None, temp=None, tmax=None, tmin=None,
    delimiter=",", decimal=".", date_format="%Y-%m-%d", formats=("wth", "json"),
    encoding="utf-8-sig",
):
    """Read a path or text stream ordered by station code, date and local hour.

    Map station (4 ASCII letters/digits), lat and lon (degrees), optional elev
    (meters), date, rain and srad to column names. For daily rows map tmax
    and tmin. For hourly rows map temp and hour (0–23 or HH:00). Each day
    must contain 24 one-hour intervals in fixed local time. Dates within
    a station must be consecutive. Partial first/last years are allowed.

    Temperatures use C, F or K. Rain is the interval increment in mm, cm
    or in. Radiation is interval energy in MJ/m2, kJ/m2, J/m2, Wh/m2 or
    kWh/m2, or the mean flux in W/m2 over each complete interval.
    Result units are °C, mm and MJ/m²/day, rounded to six decimal places.

    Output must be a new directory. Writes INSIYY01.WTH and/or .json after
    checking each file by reading it back. Returns a dictionary with keys
    "stations", "days", "rows" and "files" (total files across all formats). Does not impute missing measurements or interpret cumulative gauges.
    """
    hourly = hour is not None
    if hourly and (temp is None or tmax is not None or tmin is not None):
        raise ValueError("Hourly data require hour and temp, without tmax or tmin")
    if not hourly and (temp is not None or tmax is None or tmin is None):
        raise ValueError("Daily data require tmax and tmin, without hour or temp")
    if decimal not in (".", ",") or decimal == delimiter:
        raise ValueError("Choose a decimal mark ('.' or ',') different from the delimiter")
    if isinstance(formats, str):
        formats = (formats,)
    formats = {fmt.lower().lstrip(".") for fmt in formats}
    if not formats or not formats <= {"wth", "json"}:
        raise ValueError("Choose wth, json or both")
    step = 24 if hourly else 1
    try:
        factor, offset = {"C": (1, 0), "F": (5 / 9, 32), "K": (1, 273.15)}[
            temp_unit.upper().lstrip("°")
        ]
        rain_scale = {"mm": 1, "cm": 10, "in": 25.4}[rain_unit.lower()]
        solar_scale = {
            "mj/m2": 1, "kj/m2": 0.001, "j/m2": 1e-6, "wh/m2": 0.0036,
            "kwh/m2": 3.6, "w/m2": 0.0864 / step,
        }[srad_unit.lower().replace("²", "2").replace("^", "")]
    except KeyError as exc:
        raise ValueError(f"Unsupported measurement unit {exc}") from None

    def number(text):
        if "_" in text or (decimal == "," and "." in text):
            raise ValueError(f"Invalid numeric format {text[:32]!r}")
        value = float(text.replace(decimal, "."))
        if not math.isfinite(value):
            raise ValueError("Non-finite measurement")
        return value

    def temperature(text):
        raw = number(text)
        value = (raw - offset) * factor
        if raw == -99 or not -273.15 <= value < math.inf or round(value, 6) == -99:
            raise ValueError("Missing or invalid temperature")
        return value

    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Choose a new output directory. {output} already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    stream = (nullcontext(source) if hasattr(source, "read")
              else open(source, newline="", encoding=encoding))
    counts = dict(stations=0, days=0, rows=0, files=0)
    with stream as file, TemporaryDirectory(dir=output.parent) as staging:
        folder = Path(staging) / "verified"
        folder.mkdir()
        reader = csv.reader(file, delimiter=delimiter, strict=True)
        header = next(reader, [])
        if not header or "" in header or len(set(header)) != len(header):
            raise ValueError("Expected a header with unique, nonempty CSV column names")
        fields = [station, lat, lon, date, rain, srad]
        fields += [hour, temp] if hourly else [tmin, tmax]
        if elev is not None:
            fields.append(elev)
        if len(set(fields)) != len(fields):
            raise ValueError("Map each weather field to a different column")
        missing = [name for name in fields if name not in header]
        if missing:
            raise ValueError(f"Missing CSV columns: {missing}")
        cols = {name: header.index(name) for name in fields}
        coordinates = [cols[lat], cols[lon]] + ([] if elev is None else [cols[elev]])
        time_codes = [{f"{h:{width}}{suffix}" for width in ("d", "02d")
                       for suffix in ("", ":00", ":00:00")} for h in range(24)]

        def records():
            for row in reader:
                if not row:
                    continue
                if len(row) != len(header):
                    raise ValueError("Wrong number of CSV columns")
                yield row

        current = previous = None
        key = itemgetter(cols[station], cols[date])
        try:
            for (code, text), group in groupby(records(), key=key):
                if len(code) != 4 or not code.isascii() or not code.isalnum():
                    raise ValueError("Station must be four ASCII letters or digits")
                stamp = datetime.strptime(text, date_format)
                if stamp.time() != datetime.min.time() or stamp.tzinfo:
                    raise ValueError("Use a local date and a separate hour column")
                day = stamp.date()
                new_station = current is None or code != current.insi
                if current is not None:
                    if code < current.insi:
                        raise ValueError("Sort CSV rows by station, date and hour")
                    if not new_station and day != previous + timedelta(days=1):
                        raise ValueError(f"Missing, repeated or unordered date at {code} {day}")
                    if new_station or previous.year != day.year:
                        _write_year(current, folder, formats)
                        counts["files"] += len(formats)
                        current = None

                temperatures, rainfall, radiation = [], [], []
                for i, row in enumerate(group):
                    if i >= step or (hourly and row[cols[hour]] not in time_codes[i]):
                        raise ValueError(f"Repeated or unordered interval at {code} {day}")
                    location = tuple(number(row[index]) for index in coordinates)
                    if new_station and i == 0:
                        if not (-90 <= location[0] <= 90 and -180 <= location[1] <= 180):
                            raise ValueError(f"Coordinates out of range at {code}")
                        if elev is not None and location[2] == -99:
                            raise ValueError(f"Missing elevation at {code}")
                        station_location = location
                        counts["stations"] += 1
                    if location != station_location:
                        raise ValueError(f"Station coordinates or elevation changed at {code}")
                    if hourly:
                        temperatures.append(temperature(row[cols[temp]]))
                    else:
                        low = temperature(row[cols[tmin]])
                        high = temperature(row[cols[tmax]])
                        if low > high:
                            raise ValueError(f"TMIN exceeds TMAX at {code} {day}")
                        temperatures.extend((low, high))
                    rainfall.append(number(row[cols[rain]]) * rain_scale)
                    radiation.append(number(row[cols[srad]]) * solar_scale)
                if len(rainfall) != step:
                    raise ValueError(f"Incomplete day at {code} {day}, expected {step} intervals")
                if min(rainfall) < 0 or min(radiation) < 0:
                    raise ValueError(f"Negative rain or radiation at {code} {day}")
                total_rain, total_srad = math.fsum(rainfall), math.fsum(radiation)
                if not math.isfinite(total_rain) or not math.isfinite(total_srad):
                    raise ValueError(f"Non-finite daily total at {code} {day}")
                if current is None:
                    current = Weather(code, *station_location)
                current.days.append(WeatherDay(
                    date=day, srad=round(total_srad, 6), rain=round(total_rain, 6),
                    tmin=round(min(temperatures), 6), tmax=round(max(temperatures), 6),
                ))
                previous = day
                counts["days"] += 1
                counts["rows"] += step
        except (ValueError, csv.Error, OverflowError) as exc:
            raise ValueError(f"CSV near line {reader.line_num}: {exc}") from exc
        if current is None:
            raise ValueError("No weather observations")
        _write_year(current, folder, formats)
        counts["files"] += len(formats)
        folder.rename(output)
    return counts
