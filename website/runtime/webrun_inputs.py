"""Cropsimpy input editors shared by the web and desktop IDEs.

Only data crosses this interface. The path is a label for format detection, never a path to
open. DSSAT readers get a private scratch file, regardless of the workspace or current cell.
"""

import json
import math
import re
from calendar import isleap
from dataclasses import is_dataclass
from datetime import date
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import get_args, get_origin, get_type_hints

from cropsimpy.core.dates import expand_year
from cropsimpy.io import filex, sol, wth
from cropsimpy.io.genotype import _fixed_real
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil, SoilLayer
from cropsimpy.weather import Weather, WeatherDay

MODELS = {"soil": Soil, "weather": Weather, "experiment": Experiment}
LEVELS = {
    "cu": "cultivars",
    "fl": "fields",
    "sa": "soil_analyses",
    "ic": "initial_conditions",
    "mp": "plantings",
    "mi": "irrigations",
    "mf": "fertilizers",
    "mr": "residues",
    "mc": "chemicals",
    "mt": "tillages",
    "me": "environments",
    "mh": "harvests",
    "sm": "simulation_controls",
}


def _starter(kind, text):
    if kind == "experiment":
        # The IDE supplies the chosen FileX from its bundled, offline examples.
        if not text:
            raise ValueError("Choose an example to start the experiment.")
        return _read(kind, text)
    if kind == "soil":
        return Soil(
            id="UYDE260001",
            source="Example",
            texture="L",
            depth=100,
            description="Sample loam",
            country="Uruguay",
            lat=-34,
            long=-57,
            salb=0.13,
            slu1=6,
            sldr=0.5,
            slro=73,
            slnf=1,
            slpf=1,
            layers=[
                SoilLayer(
                    slb=base,
                    slll=ll,
                    sdul=ul,
                    ssat=sat,
                    srgf=root,
                    ssks=ks,
                    sbdm=density,
                    sloc=carbon,
                    slcl=clay,
                    slsi=40,
                    slhw=6.5,
                )
                for base, ll, ul, sat, root, ks, density, carbon, clay in (
                    (20, 0.12, 0.27, 0.46, 1.0, 2.5, 1.30, 1.8, 20),
                    (50, 0.14, 0.29, 0.44, 0.7, 1.8, 1.40, 1.0, 24),
                    (100, 0.16, 0.30, 0.42, 0.3, 1.2, 1.45, 0.5, 27),
                )
            ],
        )
    days = [
        WeatherDay(date(2026, 1, 1), srad=22, tmax=28, tmin=16, rain=0),
        WeatherDay(date(2026, 1, 2), srad=18, tmax=26, tmin=17, rain=5),
        WeatherDay(date(2026, 1, 3), srad=24, tmax=29, tmin=16, rain=0),
    ]
    return Weather(
        insi="UYDE",
        title="Example station",
        lat=-34,
        long=-57,
        elev=50,
        tav=17,
        amp=13,
        refht=2,
        wndht=2,
        days=days,
        ends=[days[-1].date],
    )


def _json_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON keys would overwrite input data.")
    return obj


@cache
def _hints(cls):
    return get_type_hints(cls)


def _types(value, hint, path):
    # JsonMixin converts dates and rejects unknown keys, but accepts wrong scalar types.
    if get_origin(hint) is list:
        if not isinstance(value, list):
            raise ValueError(f"{path} must be a list.")
        (item,) = get_args(hint)
        for i, row in enumerate(value, 1):
            _types(row, item, f"{path} row {i}")
        return
    if type(None) in get_args(hint):
        if value is None:
            return
        hint = get_args(hint)[0]
    if is_dataclass(hint):
        if not isinstance(value, dict):
            raise ValueError(f"{path} must be an object.")
        for key, child in _hints(hint).items():
            if key in value:
                _types(value[key], child, f"{path}.{key}")
    elif hint in (float, int):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{path} must be a finite number.")
        if hint is int and type(value) is not int:
            raise ValueError(f"{path} must be an integer.")
    elif hint in (str, date) and not isinstance(value, str):
        raise ValueError(f"{path} must be text.")


def _decode(kind, data):
    if kind == "soil" and isinstance(data, dict) and "profiles" in data:
        if set(data) != {"profiles"} or not isinstance(data["profiles"], list):
            raise ValueError("A soil collection must contain only a profiles list.")
        _types(data["profiles"], list[Soil], "profiles")
        return [Soil.from_dict(item) for item in data["profiles"]]
    model = MODELS[kind]
    _types(data, model, kind)
    return model.from_dict(data)


def _encode(model):
    if isinstance(model, list):
        return {"profiles": [profile.to_dict() for profile in model]}
    return model.to_dict()


def _required(value, name):
    if not value or not value.strip() or value.strip() == "-99":
        raise ValueError(f"Enter a {name}.")


def _validate(model):
    if isinstance(model, (Soil, list)):
        profiles = model if isinstance(model, list) else [model]
        if not profiles or len({p.id for p in profiles}) != len(profiles):
            raise ValueError("Provide at least one profile and a unique ID for each soil.")
        for soil in profiles:
            _required(soil.id, "soil ID")
            if not soil.layers:
                raise ValueError(f"Soil {soil.id} needs at least one layer.")
            top = 0
            for layer in soil.layers:
                if layer.slb <= top:
                    raise ValueError(f"Soil {soil.id} layer depths must increase from zero.")
                top = layer.slb
                water = [v for v in (layer.slll, layer.sdul, layer.ssat) if v is not None]
                if water != sorted(water) or any(v < 0 or v > 1 for v in water):
                    raise ValueError(
                        f"Soil {soil.id} at {top:g} cm needs 0 ≤ SLLL ≤ SDUL ≤ SSAT ≤ 1."
                    )
    elif isinstance(model, Weather):
        _required(model.insi, "weather station code")
        if not (-90 <= model.lat <= 90 and -180 <= model.long <= 180):
            raise ValueError("Enter valid station coordinates in decimal degrees.")
        if not model.days:
            raise ValueError("Enter at least one day of weather.")
        previous = date.min
        for day in model.days:
            if day.date <= previous:
                raise ValueError("Weather dates must be unique and in increasing order.")
            previous = day.date
            if day.tmin is not None and day.tmax is not None and day.tmin > day.tmax:
                raise ValueError(f"{day.date} minimum temperature exceeds the maximum.")
            if all(getattr(day, key) is None for key in wth._DAILY_FIELDS):
                raise ValueError(f"Enter weather measurements for {day.date}.")
    else:
        _required(model.name, "name for the experiment")
        if not model.treatments or not model.fields or not model.cultivars or not model.plantings:
            raise ValueError(
                "An experiment needs treatments, fields, cultivars and planting details."
            )
        for code, section in LEVELS.items():
            records = getattr(model, section)
            levels = {record.level for record in records}
            if len(levels) != len(records) or any(n < 1 for n in levels):
                raise ValueError(f"Use unique positive levels in {section.replace('_', ' ')}.")
            for t in model.treatments:
                level = getattr(t, code)
                if t.n < 1 or (level and level not in levels):
                    raise ValueError(
                        f"Check treatment {t.n} and its {code.upper()} level ({level})."
                    )


def _unknown(names):
    if names:
        raise ValueError(f"Unsupported column {min(names).upper()}. Use the text editor.")


def _check_tables(kind, text):
    """Reject malformed numbers the permissive DSSAT readers would turn into missing values."""
    daily = False
    columns = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("!"):
            continue
        if line.startswith(("*", "$")):
            if daily:
                raise ValueError("Only one weather station can be edited in a WTH file.")
            columns = []
            continue
        if line.startswith("@"):
            if kind == "weather":
                daily = bool(columns)
                columns = wth._columns(line, wth._DAILY if daily else wth._STATION)
            else:
                columns = [] if "SITE" in line.upper() else sol._columns(line)
            names = [key for key, _, _ in columns]
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate columns on line {number}.")
            continue
        if daily:
            code = line[:7] if line[:7].isdigit() else line[:5]
            if (
                not code.isdigit()
                or len(code) < 5
                or not 1 <= int(code[-3:]) <= 365 + isleap(expand_year(int(code)) // 1000)
            ):
                raise ValueError(f"Invalid weather date on line {number}.")
        for key, start, end in columns:
            if not key or key == "insi" or key in sol._TEXT:
                continue
            cell = line[start:end].strip()
            if cell:
                try:
                    if not math.isfinite(float(cell)):
                        raise ValueError
                except ValueError:
                    raise ValueError(f"Check {key.upper()} on line {number}.") from None


def _check_headers(kind, text):
    """DSSAT readers deliberately skip some columns. Never silently discard them on save."""
    headers = [line for line in text.splitlines() if line.startswith("@")]
    if kind == "weather":
        if len(headers) != 2:
            raise ValueError("Expected one station and one daily weather table.")
        station, days = [h[1:].upper().split("!")[0].split() for h in headers]
        if not days or days[0].strip(".") != "DATE":
            raise ValueError("Expected a DATE column in the weather table.")
        _unknown({key.rstrip(".") for key in station} - wth._STATION.keys())
        _unknown({key.rstrip(".") for key in days[1:]} - wth._DAILY.keys())
        if not {"insi", "lat", "long"} <= {wth._STATION.get(key.rstrip(".")) for key in station}:
            raise ValueError("Weather headers must include station code, latitude and longitude.")
        if not set(wth._REQUIRED) <= {wth._DAILY.get(key.rstrip(".")) for key in days}:
            raise ValueError("Weather headers must include SRAD, TMAX, TMIN and RAIN.")
    elif kind == "soil":
        for header in headers:
            columns = [key for key, _, _ in sol._columns(header)]
            if columns and columns[0] == "site":
                _unknown(set(columns) - {"site", "country", "lat", "long", "scs", "family"})
            else:
                names = sol._TIER1 + sol._TIER2 + sol._TIER3 if "slb" in columns else sol._PROFILE
                _unknown(set(columns) - set(names))
    else:
        section = ""
        for line in text.splitlines():
            if line.startswith(("*", "$")):
                section = line[1:6].upper()
                if section not in filex._SECTIONS and section not in {
                    "EXP.D",
                    "GENER",
                    "TREAT",
                    "CHEMI",
                    "ENVIR",
                }:
                    raise ValueError(f"Unsupported section {line[:40]}. Use the text editor.")
            elif line.startswith("@"):
                names = [name for name, _ in filex._columns(line)]
                if section in ("GENER", "EXP.D"):
                    names[0] = names[0].lstrip("@")
                    _unknown(set(names) - {""} - _hints(filex.General).keys())
                elif section == "TREAT":
                    _unknown(set(names[1:]) - _hints(filex.Treatment).keys())
                elif section in ("CHEMI", "ENVIR"):
                    header = (
                        filex._CHEMICAL_HEADER if section == "CHEMI" else filex._ENVIRONMENT_HEADER
                    )
                    _unknown(set(names[1:]) - {name for name, _ in filex._columns(header)})
                elif section == "SIMUL":
                    if names == ["@", "automatic", "management"]:
                        continue
                    groups = filex._kinds(filex.SimulationControls)
                    if len(names) < 2 or not is_dataclass(groups.get(names[1])):
                        raise ValueError(f"Unsupported simulation header {line[:30]}.")
                    _unknown(set(names[2:]) - _hints(groups[names[1]]).keys())
                elif section in filex._SECTIONS:
                    _, cls, *extra = filex._SECTIONS[section]
                    allowed = set(_hints(cls))
                    if extra:
                        allowed.update(_hints(extra[-1]))
                    _unknown(set(names[1:]) - allowed)


def _read(kind, text):
    text = text.removeprefix("\ufeff").split("\x1a", 1)[0]
    _check_headers(kind, text)
    if kind in ("soil", "weather"):
        _check_tables(kind, text)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "input"
        path.write_bytes(text.encode("utf-8"))
        try:
            if kind == "soil":
                # Parse in a single pass, including every profile, even in a large collection.
                profiles = [sol._parse(block) for block in sol._blocks(path)]
                return profiles[0] if len(profiles) == 1 else profiles
            if kind == "weather":
                weather = Weather.from_wth(path)
                if weather.sources[0].nonsequential:
                    raise ValueError("Weather dates must be in increasing order.")
                return weather
            return Experiment.from_filex(path)
        except ValueError as error:
            raise ValueError(str(error).replace(str(path), "Input")) from None


def _write(model):
    if isinstance(model, list):
        return "\n".join(profile.to_sol() for profile in model)
    if isinstance(model, Soil):
        return model.to_sol()
    if isinstance(model, Weather):
        return model.to_wth()
    return model.to_filex()


def _comments(original, replacement):
    """Keep full-line comments near their original rows when rewriting a changed block."""
    lines = replacement.splitlines(keepends=True)
    for i, line in enumerate(original.splitlines(keepends=True)):
        if line.startswith("!"):
            lines.insert(i, line if line.endswith("\n") else line + "\n")
    return "".join(lines)


def _preserve(kind, original, before, after):
    """Keep untouched profile and experiment sections verbatim, including their comments."""
    if before == after:
        return original
    newline = "\r\n" if "\r\n" in original else "\n"
    content, marker, tail = original.replace("\r\n", "\n").partition("\x1a")
    bom = "\ufeff" if content.startswith("\ufeff") else ""
    content = content.removeprefix(bom)
    if kind == "soil":
        # The title, provenance and following notes are distinct from the first profile.
        parts = re.split(r"(?im)(?=^\*(?!soil))", content)
        profiles = before if isinstance(before, list) else [before]
        edits = after if isinstance(after, list) else [after]
        if len(parts) != len(profiles) + 1 or len(edits) != len(profiles):
            raise ValueError("Keep all soil profiles when editing a collection.")
        text = parts[0] + "".join(
            raw if old == new else _comments(raw, new.to_sol() + "\n")
            for raw, old, new in zip(parts[1:], profiles, edits, strict=True)
        )
    elif kind == "experiment":

        def sections(text):
            return re.split(r"(?m)(?=^[*$])", text)

        raw = sections(content)
        old = {part[1:6].upper(): part for part in sections(before.to_filex())[1:]}
        new = {part[1:6].upper(): part for part in sections(after.to_filex())[1:]}
        # Preserve section order from the source, and append any newly created sections.
        result = [raw[0]]
        for block in raw[1:]:
            name = block[1:6].upper()
            replacement = new.pop(name, "")
            result.append(block if old.get(name) == replacement else _comments(block, replacement))
        text = "".join(result + list(new.values()))
    else:
        text = _comments(content, after.to_wth())
    return (bom + text + marker + tail).replace("\n", newline)


def _difference(left, right, path="input"):
    """Name the field that a fixed-width DSSAT column would truncate or round."""
    if isinstance(left, dict) and isinstance(right, dict):
        for key, value in left.items():
            if value != right.get(key):
                return _difference(value, right.get(key), f"{path}.{key}")
    if isinstance(left, list) and isinstance(right, list):
        for index, (a, b) in enumerate(zip(left, right), 1):
            if a != b:
                return _difference(a, b, f"{path} row {index}")
    return path


def _fixed_cultivar(columns):
    """IPVAR format 800. P2R alone does not distinguish rice from sorghum."""
    return columns[:3] in (["P1", "P2R", "P5"], ["P1", "P2", "P2O"])


def _separated(cul, named, columns):
    """Whether a genotype table is read as whitespace-separated values.

    Match the SDK reader. Cultivars read by IPVAR format 800 can have
    adjacent six-character values. Older readers still split on whitespace.
    """
    return not named or (cul and columns[:2] != ["CSDL", "PPSEN"] and not _fixed_cultivar(columns))


def _genotype_table(text, extension):
    """Parse all rows once, keeping line offsets to patch only changed cells.

    Preserve fixed-width values, optional cells and the original line endings.
    """
    lines = text.splitlines(keepends=True)
    cul = extension == "CUL"
    cropgro = not cul and any(line.upper().startswith(("*SOYBEAN ECOTYPE", "*CANOLA ECOTYPE"))
                             for line in lines)
    records, codes, blocks, lookup = [], [], [], {}
    named = cul
    fields = None
    for number, raw in enumerate(lines):
        line = raw.split("!", 1)[0].rstrip("\r\n")
        if not line.strip() or line.startswith(("*", "$")):
            continue
        if line.startswith("@"):
            header = line.split()
            if header[0] != ("@VAR#" if cul else "@ECO#"):
                raise ValueError(f"Unexpected {extension} header on line {number + 1}.")
            named = cul or (len(header) > 1 and header[1].startswith("ECONAME"))
            columns = header[4 if cul else 2 if named else 1:]
            if (not columns or len(set(columns)) != len(columns) or
                    (cul and header[3] != "ECO#") or
                    (not cul and cropgro != (columns[:2] == ["MG", "TM"]))):
                raise ValueError(f"Check {extension} columns on line {number + 1}.")
            start = 36 if cul else 24 if named else 6
            if fields is not None and columns == list(fields) and start == blocks[-1][0]:
                continue  # A repeated page header.
            # Unnamed ecotype files may split their columns across several
            # tables with the same IDs in different orders.
            if codes and (cul or named or blocks[0][0] != 6 or set(columns).intersection(codes)):
                raise ValueError("Incompatible genotype tables. Use the text editor.")
            offset = start
            fields = {}
            # SG_CERES format 3100 uses 1X,F5.0. The leading character of
            # each six-column slot is skipped, even for a full-width value.
            sorghum_eco = not cul and named and columns[-2:] == ["TILFC", "PLAM"]
            fixed = sorghum_eco or (cul and _fixed_cultivar(columns))
            name_end = 23 if cul or sorghum_eco else 24
            optional = {"PBASE", "PSAT"} if cul and "PANTH" in columns else set()
            for key in columns:
                width = 3 if cropgro and key in ("MG", "TM") else 6
                fields[key] = slice(offset + int(sorghum_eco), offset + width)
                offset += width
            codes.extend(columns)
            rows = {}
            blocks.append((start, fields, rows))
            continue
        if fields is None:
            raise ValueError(f"Expected a {extension} header before line {number + 1}.")
        ident = line[:6].strip()
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,6}", ident)
                or (cropgro and len(ident) != 6) or line[6:7] != " "):
            raise ValueError(f"Check the ID on line {number + 1}.")
        if len(blocks) == 1:
            index = len(records)
            lookup[ident] = index
            records.append({"id": ident, "name": line[7:name_end].strip() if named else "",
                            "expno": line[23:29].strip() if cul else "",
                            "eco": line[29:36].strip() if cul else "", "coefficients": {}})
        else:
            index = lookup.get(ident)
            if index is None or index in rows:
                raise ValueError(f"Unexpected ecotype {ident} on line {number + 1}.")
        rows[index] = number
        if line[offset:].strip():
            raise ValueError(f"Extra {extension} values on line {number + 1}.")
        if _separated(cul, named, columns) and len(line[start:].split()) != len(columns):
            raise ValueError(f"Expected {len(columns)} separate coefficients on line {number + 1}.")
        for key, span in fields.items():
            cell = line[span].strip()
            if (cropgro and cell in ("", ".")) or (key in optional and not cell):
                value = None
            else:
                try:
                    value = _fixed_real(cell) if fixed else float(cell)
                    if not math.isfinite(value) or (sorghum_eco and key == "PLAM" and value <= 0):
                        raise ValueError
                except ValueError:
                    raise ValueError(f"Check {key} on line {number + 1}.") from None
            records[index]["coefficients"][key] = value

    if not records or any(len(rows) != len(records) for _, _, rows in blocks):
        raise ValueError(f"Expected a complete {extension} table.")
    return {"extension": extension, "named": named, "codes": codes, "records": records}, lines, blocks


def _genotype_line(line, before, after, fields, extension, named):
    """Keep the original spelling and alignment of every untouched field."""
    def put(line, span, value):
        width = span.stop - span.start
        # Optional coefficients can be missing at the end of a short row.
        if len(line.rstrip("\r\n").split("!", 1)[0]) < span.stop:
            body, marker, comment = line.rstrip("\r\n").partition("!")
            line = body.ljust(span.stop) + marker + comment + line[len(line.rstrip("\r\n")):]
        return line[:span.start] + value.rjust(width) + line[span.stop:]

    columns = {"id": slice(0, 6)}
    if extension == "CUL":
        columns.update(name=slice(7, 23), expno=slice(23, 29), eco=slice(29, 36))
        if {"PANTH", "PBASE", "PSAT"} <= fields.keys():
            # Preserve legacy rows with one value but never introduce a lone
            # optional day length. DSSAT only uses the two as a pair.
            pair = ("PBASE", "PSAT")
            values = [after["coefficients"][key] for key in pair]
            if values != [before["coefficients"][key] for key in pair] and values.count(None) == 1:
                raise ValueError("Enter both PBASE and PSAT or leave both blank.")
    elif named:
        columns["name"] = slice(7, 23 if list(fields)[-2:] == ["TILFC", "PLAM"] else 24)
    for key, span in columns.items():
        value = after[key]
        if value != before[key]:
            if (not isinstance(value, str) or not value.isascii() or not value.isprintable()
                    or "!" in value or value != value.strip()):
                raise ValueError(f"Check {key}. Use printable ASCII without comment markers.")
            if key == "eco" and not re.fullmatch(r"[A-Za-z0-9_.-]{0,6}", value):
                raise ValueError("Check the ecotype ID. Use at most six characters.")
            width = span.stop - span.start
            if len(value) > width:
                raise ValueError(f"Check {key}. Use at most {width} characters.")
            if key in ("id", "name"):
                value = value.ljust(width)
            line = put(line, span, value)
    # A value that fills its whole slot would merge with the previous one.
    gap = 1 if _separated(extension == "CUL", named, list(fields)) else 0
    for key, span in fields.items():
        value = after["coefficients"][key]
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError(f"Check {key}. Use a finite number.")
        if value == before["coefficients"][key]:
            continue
        if value is None:
            token = "." if key in ("MG", "TM") else ""
        else:
            width = span.stop - span.start
            token = str(value).removesuffix(".0")
            if len(token) >= width:
                token = re.sub(r"^(-?)0\.", r"\1.", token)
            if len(token) > width - gap:
                raise ValueError(f"{key} must fit in {width - gap} characters without rounding.")
        line = put(line, span, token)
    return line


def _genotype_edit(action, path, text, data):
    if "\ufffd" in text:
        raise ValueError("The genotype file contains undecodable characters. Reopen it as UTF-8.")
    marker = "\ufeff" if text.startswith("\ufeff") else ""
    body, end, tail = text.removeprefix("\ufeff").partition("\x1a")
    extension = path.rsplit(".", 1)[-1].upper()
    if not path:
        header = next((line for line in body.splitlines() if line.startswith("@")), "")
        extension = "CUL" if header.startswith("@VAR#") else "ECO" if header.startswith("@ECO#") else ""
    if extension not in ("CUL", "ECO"):
        raise ValueError("Choose a .CUL or .ECO file.")
    source, lines, blocks = _genotype_table(body, extension)
    result = {"kind": "cultivar", "format": "dssat", "data": source}
    if action == "parse":
        return result
    if action == "new":
        return dict(result, text=text)

    if (not isinstance(data, dict) or data.keys() != source.keys()
            or any(data[key] != source[key] for key in ("extension", "codes", "named"))):
        raise ValueError("The genotype columns changed. Reopen the file.")
    original, records = source["records"], data["records"]
    if not isinstance(records, list) or len(records) < len(original):
        raise ValueError("Use the text editor to remove genotypes.")
    expected, seen, templates = [], {}, []
    for i, record in enumerate(records):
        if (not isinstance(record, dict) or record.keys() - {"copyOf"} != original[0].keys()
                or not isinstance(record["coefficients"], dict)
                or record["coefficients"].keys() != original[0]["coefficients"].keys()):
            raise ValueError(f"Check fields on genotype {i + 1}.")
        ident = record["id"]
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,6}", ident):
            raise ValueError(f"Check genotype {i + 1}. Use an ID of 1–6 letters, digits, _, or -.")
        # Some legacy files already contain duplicate IDs. Keep both rows
        # addressable by their position but never introduce another collision.
        key = ident.upper()
        if key in seen and (i >= len(original) or original[i]["id"] != ident or
                            original[seen[key]]["id"] != ident):
            raise ValueError(f"Duplicate ID {ident}. Choose a unique ID.")
        seen[key] = i
        template = i if i < len(original) else record.get("copyOf")
        if i >= len(original) and (type(template) is not int or not 0 <= template < i):
            raise ValueError("Choose a valid source for the duplicate.")
        # A user may duplicate a draft copy before the first save.
        templates.append(template if template < len(original) else templates[template])
        expected.append({k: record[k] for k in original[0]})

    newline = "\r\n" if "\r\n" in body else "\n"
    original_lines = lines.copy()
    for _, fields, rows in blocks:
        last = max(rows.values())
        copies = []
        for i, record in enumerate(records):
            template = templates[i]
            number = rows[template]
            line = _genotype_line(original_lines[number], original[template], record, fields,
                                  extension, source["named"])
            if i < len(original):
                lines[number] = line
            else:
                copies.append(line.rstrip("\r\n"))
        if copies:
            original_line = lines[last]
            content = original_line.rstrip("\r\n")
            lines[last] = newline.join([content, *copies]) + original_line[len(content):]
    saved = "".join(lines)
    checked, _, _ = _genotype_table(saved, extension)
    if checked["records"] != expected:
        raise ValueError("The genotype cannot be represented exactly. Check field widths and values.")
    return dict(result, data=checked, text=marker + saved + end + tail)


def _review_script(text):
    """Read syntax only. Resolve imports against the installed SDK, never the script."""
    import ast
    import inspect
    from collections import Counter
    from difflib import get_close_matches
    from typing import Self

    from cropsimpy import management, soil, weather
    from cropsimpy.crops import genotype

    if not isinstance(text, str) or len(text) > 48000:
        return []
    try:
        # The IDE handles pip magics separately, preserving their line numbers.
        tree = ast.parse(re.sub(r"(?m)^([ \t]*)[%!]pip[ \t]+install\b.*$", r"\1pass", text))
    except SyntaxError as error:
        return [f"Line {error.lineno}: invalid Python syntax."]
    except (ValueError, RecursionError):
        return []

    # Only use public dataclasses and their own type annotations. Do not import,
    # evaluate or resolve annotations, descriptors or names from user code.
    models = {}
    for module in (management, soil, weather, genotype):
        exports = getattr(module, "__all__", None)
        if exports is None:
            exports = [name for name, cls in vars(module).items() if not name.startswith("_")
                       and isinstance(cls, type) and cls.__module__ == module.__name__]
        for name in exports:
            cls = vars(module)[name]
            if isinstance(cls, type) and is_dataclass(cls):
                models[f"{module.__name__}.{name}"] = models[f"{cls.__module__}.{name}"] = cls
    nodes = sorted(ast.walk(tree), key=lambda n: getattr(n, "lineno", 0))
    bindings, objects = {}, {}
    writes = Counter()
    dynamic = set()
    protected, sessions = {}, set()
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            writes[node.id] += 1
        elif isinstance(node, ast.arg):
            writes[node.arg] += 1
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            writes[node.name] += 1
        elif isinstance(node, (ast.Try, ast.TryStar)):
            protected.update((handler, node.body) for handler in node.handlers)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            writes[node.name] += 1
        elif isinstance(node, (ast.ImportFrom, ast.Import)):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                writes[name] += 1
                if isinstance(node, ast.ImportFrom) and not node.level:
                    bindings[name] = f"{node.module}.{alias.name}"
                elif isinstance(node, ast.Import):
                    bindings[name] = alias.name if alias.asname else name
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            dynamic.add(node.attr)
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id == "setattr" and len(node.args) >= 2):
            key = node.args[1]
            dynamic.add(key.value if isinstance(key, ast.Constant) else None)

    def model(node, depth=0):
        if depth > 8:
            return ""
        if isinstance(node, ast.Name) and writes[node.id] == 1:
            return bindings.get(node.id, "")
        if isinstance(node, ast.Attribute) and node.attr not in dynamic:
            return model(node.value, depth + 1) + "." + node.attr
        return ""

    def signature_issue(call):
        # Only direct constructors and class readers have a reliable signature.
        # AST arguments serve as placeholders; never resolve their values.
        fn = call.func
        if (None in dynamic or any(isinstance(arg, ast.Starred) for arg in call.args)
                or any(kw.arg is None for kw in call.keywords)):
            return
        target = models.get(model(fn))
        if target is not None:
            if dynamic.intersection({"__init__", "__new__", "__signature__"}):
                return
            name = target.__name__
        elif isinstance(fn, ast.Attribute) and fn.attr.startswith("from_") and fn.attr not in dynamic:
            cls = models.get(model(fn.value))
            if cls is None or not isinstance(inspect.getattr_static(cls, fn.attr, None),
                                             (classmethod, staticmethod)):
                return
            target = getattr(cls, fn.attr)
            name = f"{cls.__name__}.{fn.attr}"
        else:
            return
        try:
            sig = inspect.signature(target)
        except (TypeError, ValueError):
            return
        try:
            sig.bind(*call.args, **{kw.arg: kw.value for kw in call.keywords})
        except TypeError as error:
            params = [p.replace(annotation=inspect.Parameter.empty) for p in sig.parameters.values()]
            expected = str(sig.replace(parameters=params, return_annotation=inspect.Signature.empty))
            if len(expected) > 200:
                expected = expected[:196] + "...)"
            return f"Line {call.lineno}: {name}{expected}: {str(error)[:160]}."

    session_class = "cropsimpy.core.session.Session"
    simulations = {
        "cropsimpy.core.simulation.simulate", session_class + ".run",
        "cropsimpy.core.session.simulate_forecast", "cropsimpy.core.session.simulate_seasons",
        "cropsimpy.core.session.simulate_sequence", "cropsimpy.core.session.simulate_treatments",
    }

    def session_instance(value):
        return isinstance(value, ast.Call) and model(value.func) == session_class

    def simulation_value(value, results):
        # Follow direct result access (including .summary.get and session.run()[i]).
        # A reference in an unrelated call, lazy function or nested scope is insufficient.
        while isinstance(value, (ast.Attribute, ast.Subscript, ast.Call)):
            if isinstance(value, ast.Call):
                fn = value.func
                if model(fn) in simulations:
                    return True
                if (isinstance(fn, ast.Name) and fn.id in {"float", "int", "round"}
                        and not writes[fn.id] and value.args):
                    value = value.args[0]
                    continue
                if not isinstance(fn, ast.Attribute):
                    return False
                owner = fn.value
                if fn.attr == "run" and "run" not in dynamic and (
                        session_instance(owner) or isinstance(owner, ast.Name) and owner.id in sessions):
                    return True
                value = owner
            else:
                value = value.value
        return isinstance(value, ast.Name) and value.id in results

    def destinations(stmt):
        if isinstance(stmt, ast.Return):
            return {None}  # A return in both branches is also a replacement.
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            return {t.id for t in targets if isinstance(t, ast.Name)}
        return set()

    def masks_simulation(handler):
        # Only a plain numeric fallback is unambiguous. Reporting the failure,
        # marking the run as failed or propagating the exception is allowed.
        zeros = set()
        for stmt in handler.body:
            if isinstance(stmt, ast.Pass):
                continue
            names = destinations(stmt)
            if not names or not isinstance(stmt.value, ast.Constant):
                return False
            if type(stmt.value.value) not in (int, float) or stmt.value.value != 0:
                return False
            zeros.update(names)
        if not zeros:
            return False
        results = set()
        for stmt in protected[handler]:
            names = destinations(stmt)
            if names and simulation_value(stmt.value, results):
                results.update(names)
            else:
                results.difference_update(names)
        return not zeros.isdisjoint(results)

    def record(hint):
        if type(None) in get_args(hint):
            parts = [arg for arg in get_args(hint) if arg is not type(None)]
            hint = parts[0] if len(parts) == 1 else None
        if isinstance(hint, type) and is_dataclass(hint) and hint.__module__.startswith("cropsimpy."):
            return hint
        if get_origin(hint) is list:
            return hint
        return None

    def infer(node, depth=0):
        if depth > 8:
            return None
        if isinstance(node, ast.Name):
            return objects.get(node.id)
        if isinstance(node, ast.Attribute):
            owner = infer(node.value, depth + 1)
            if is_dataclass(owner):
                return record(_hints(owner).get(node.attr))
        if isinstance(node, ast.Subscript) and not isinstance(node.slice, ast.Slice):
            seq = infer(node.value, depth + 1)
            if get_origin(seq) is list:
                return record(get_args(seq)[0])
        if isinstance(node, ast.Call):
            if cls := models.get(model(node.func)):
                return cls
            if isinstance(node.func, ast.Attribute) and not node.func.attr.startswith("_"):
                base = node.func.value
                owner = models.get(model(base)) or infer(base, depth + 1)
                if is_dataclass(owner):
                    method = getattr(owner, node.func.attr, None)
                    if callable(method):
                        hint = _hints(method).get("return")
                        return owner if hint is Self else record(hint)
        return None

    issues = []
    for node in nodes:
        if len(issues) >= 5:
            break
        if isinstance(node, ast.ExceptHandler):
            broad = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}
            )
            if broad and all(isinstance(s, (ast.Pass, ast.Continue)) for s in node.body):
                issues.append(f"Line {node.lineno}: do not silently discard errors. "
                              "Report the affected input and error or let it propagate.")
            elif None not in dynamic and masks_simulation(node):
                issues.append(f"Line {node.lineno}: do not replace a failed simulation with zero. "
                              "Report the error and mark the result as missing, or let it propagate.")
        elif isinstance(node, ast.Call):
            if issue := signature_issue(node):
                issues.append(issue)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.For)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name) or writes[target.id] != 1:
                    continue
                if isinstance(node, ast.For):
                    seq = infer(node.iter)
                    if get_origin(seq) is list:
                        objects[target.id] = record(get_args(seq)[0])
                else:
                    if session_instance(node.value):
                        sessions.add(target.id)
                    objects[target.id] = infer(node.value)
        elif (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
              and not node.attr.startswith("_") and node.attr not in dynamic and None not in dynamic):
            cls = infer(node.value)
            if not is_dataclass(cls) or hasattr(cls, node.attr) or hasattr(cls, "__getattr__"):
                continue
            fields = _hints(cls)
            if node.attr in fields:
                continue
            paths = [f"{key}.{node.attr}" for key, hint in fields.items()
                     if is_dataclass(child := record(hint)) and node.attr in _hints(child)]
            if not paths:
                close = get_close_matches(node.attr, fields, n=3, cutoff=0.35)
                paths = list(dict.fromkeys([*close, *fields]))[:6]
            name = node.value.id[:40] if isinstance(node.value, ast.Name) else cls.__name__
            options = ", ".join(f"{name}.{path}" for path in paths[:6])
            issues.append(f"Line {node.lineno}: {cls.__name__} has no field {node.attr[:60]}. "
                          f"Check {options}.")
    return issues


def edit(request):
    action = request.get("action")
    if action == "review_script":
        return {"issues": _review_script(request.get("text"))}
    if action not in {"parse", "new", "format"}:
        raise ValueError("Unknown input editor action.")
    kind = request.get("kind")
    path = request.get("path", "").lower()
    text = request.get("text") or ""
    fmt = request.get("format") or ("json" if path.endswith(".json") else "dssat")
    data = request.get("data")
    if kind == "cultivar" or (not kind and path.endswith((".cul", ".eco"))):
        if fmt != "dssat":
            raise ValueError("Choose a .CUL or .ECO file.")
        return _genotype_edit(action, path, text, data)
    json_source = text.lstrip("\ufeff \r\n\t").startswith("{")
    if action == "parse" and (fmt == "json" or json_source):
        fmt = "json"
        data = json.loads(text.removeprefix("\ufeff"), object_pairs_hook=_json_object)
    if not kind or (kind == "json" and action == "parse"):
        if isinstance(data, dict):
            if "layers" in data or "profiles" in data:
                kind = "soil"
            elif "days" in data:
                kind = "weather"
            elif "treatments" in data:
                kind = "experiment"
        elif path.endswith(".sol"):
            kind = "soil"
        elif path.endswith((".wth", ".wtg")):
            kind = "weather"
        elif re.search(r"\.[a-z]{2}x$", path):
            kind = "experiment"
    if kind not in MODELS or fmt not in {"json", "dssat"}:
        raise ValueError("Expected a cropsimpy soil, weather or experiment input.")

    if action == "new":
        model = _starter(kind, text)
    elif action == "parse" and fmt == "dssat":
        model = _read(kind, text)
    else:
        model = _decode(kind, data)
    _validate(model)
    if action == "format" and kind == "weather":
        if len(model.ends) <= 1 and (model.ends or fmt == "dssat"):
            model.ends = [model.days[-1].date]
        elif fmt == "dssat":
            raise ValueError("This series spans several weather files. Keep it as JSON.")
    value = {"kind": kind, "format": fmt, "data": _encode(model)}
    if action == "parse":
        return value

    if fmt == "json":
        value["text"] = (
            json.dumps(value["data"], indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        )
    else:
        if kind == "soil":
            for profile in model if isinstance(model, list) else [model]:
                if profile.id.upper().startswith("SOIL"):
                    raise ValueError(
                        "Use an ID that does not start with SOIL, a reserved DSSAT header."
                    )
                if len(profile.id.encode()) > 10:
                    raise ValueError(
                        "DSSAT input.id is limited to 10 bytes. Shorten it or use JSON."
                    )
        if text and not json_source:
            original = model if action == "new" else _read(kind, text)
            value["text"] = _preserve(kind, text, original, model)
        else:
            value["text"] = _write(model)
        reread = _encode(_read(kind, value["text"]))
        if value["data"] != reread:
            key = _difference(value["data"], reread)
            raise ValueError(
                f"DSSAT cannot represent {key} exactly. Adjust the value or save as JSON."
            )
    return value


def reply(request):
    """Return a worker reply. Do not expose a Python traceback for an invalid draft."""
    try:
        value = edit(request)
        # Native stdout is JSON too. Neither runtime can deliver Infinity or NaN to the IDE.
        json.dumps(value, allow_nan=False)
        return {"value": value}
    except Exception as error:  # noqa: BLE001 - the next input request must still be usable
        return {"error": str(error) or "Invalid input."}


def edit_json(request):
    """Pyodide receives and returns JSON strings, never executable objects."""
    return json.dumps(reply(json.loads(request)), ensure_ascii=False)
