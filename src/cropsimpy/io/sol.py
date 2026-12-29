"""Reader and writer of DSSAT soil files (``.SOL``).

The reader follows the soil input routine of DSSAT-CSM v4.8.6.4, ``IPSOIL_Inp`` in
``InputModule/IPSOIL_Inp.for``, and the routines it calls in ``Utilities/READS.for``
(``IGNORE``, ``IGNORE2``, ``IGNORE3`` and ``PARSE_HEADERS``):

* A profile starts at a line with ``*`` in column 1 and ends at the next such line. Blank lines
  and lines that start with ``!`` are skipped.
* The profile line and the site line are read in fixed columns (``FORMAT`` 5030 and 5035), which
  Fortran counts in bytes. The site line is the first data line after the first ``@`` line.
* Every other line belongs to a table. A header line (``@`` in column 1) names the columns, and
  a value is read from the characters under its header: from the second character after the
  previous header to the last character of its own. A table whose first column is ``SLB`` holds
  layers; its rows are matched to the layers by position, tier after tier, and the last tier
  gives the layers their depth and their number.

It departs from the Fortran code in four places:

* The ``*SOILS`` title line is recognized in any case.
* The numbers of the two fixed lines (depth, latitude and longitude) are read as written, and
  their fields reach to the text field that follows. Many files have them a column to the right
  of the ``FORMAT``, where DSSAT reads a depth of 120 as 12, and ``F8.3`` divides by 1000 a
  number that has no decimal point (a latitude of ``-99`` becomes -0.099). DSSAT only echoes
  these three numbers.
* A value that cannot be read is missing instead of an error, except the depth of a layer.
* Columns that the classes have no field for are ignored: ``SGRP``.
"""

import re
from decimal import Decimal
from os import PathLike
from pathlib import Path

from cropsimpy.soil.soil import Soil, SoilLayer

# Columns of the tables, in file order.
_PROFILE = ["scom", "salb", "slu1", "sldr", "slro", "slnf", "slpf", "smhb", "smpx", "smke"]
_TIER1 = ["slb", "slmh", "slll", "sdul", "ssat", "srgf", "ssks", "sbdm", "sloc"]
_TIER1 += ["slcl", "slsi", "slcf", "slni", "slhw", "slhb", "scec", "sadc"]
_TIER2 = ["slb", "slpx", "slpt", "slpo", "caco3", "slal", "slfe", "slmn", "slbs"]
_TIER2 += ["slpa", "slpb", "slke", "slmg", "slna", "slsu", "slec", "slca"]
_TIER3 = ["slb", "alfvg", "mvg", "nvg", "wcres"]  # Van Genuchten parameters
_TEXT = {"scom", "smhb", "smpx", "smke", "slmh"}  # the columns that hold text


def read_sol_ids(path: str | PathLike[str]) -> list[str]:
    """Return the ids of the profiles of a soil file, in file order."""
    return [_id(block) for block in _blocks(path)]


def read_sol(path: str | PathLike[str], soil_id: str) -> Soil:
    """Read one profile of a soil file. Raises ``KeyError`` if it is not there."""
    for block in _blocks(path):
        if _id(block) == soil_id.strip():
            return _parse(block)
    raise KeyError(f"soil {soil_id!r} not found in {path}")


def write_sol(soil: Soil, path: str | PathLike[str] | None = None) -> str:
    """Return ``soil`` as a profile block of a soil file, and write it to ``path`` if one is given.

    Text is cut to the width of DSSAT's fixed columns. A table column is as wide as its values
    need, five characters or more, which DSSAT accepts because it takes the width from the header.
    """
    lines = [
        (
            f"*{_pad(soil.id, 10)}  {_pad(soil.source, 11)} {_pad(soil.texture, 5)}"
            f" {_fixed(soil.depth, 5, 0)} {_pad(soil.description, 50)}"
        ),
        "@SITE        COUNTRY          LAT     LONG SCS FAMILY",
        (
            f" {_pad(soil.site, 11)} {_pad(soil.country, 11)} {_fixed(soil.lat, 8, 3)}"
            f" {_fixed(soil.long, 8, 3)} {_pad(soil.family, 50)}"
        ),
        *_table(_PROFILE, [soil]),
        *_table(_TIER1, soil.layers),
    ]
    if any(getattr(layer, name) is not None for layer in soil.layers for name in _TIER2[1:]):
        lines += _table(_TIER2, soil.layers)
    if any(getattr(layer, name) is not None for layer in soil.layers for name in _TIER3[1:]):
        lines += _table(_TIER3, soil.layers)
    text = "\n".join(line.rstrip() for line in lines) + "\n"
    if path is not None:
        Path(path).write_text(text, encoding="utf-8")
    return text


def _blocks(path: str | PathLike[str]) -> list[list[str]]:
    """Split a soil file into profiles: the ``*`` line of each one and the lines that follow it.

    A line is decoded as Latin-1, one character per byte, so that columns count bytes.
    """
    blocks: list[list[str]] = []
    for raw in Path(path).read_bytes().splitlines():
        line = raw.decode("latin-1")
        if line.startswith("\x1a"):  # the end-of-file mark of DOS, as in IGNORE
            break
        if line.startswith("*"):
            blocks.append([line])
        elif blocks and line.strip() and not line.startswith("!"):
            blocks[-1].append(line)
    return [block for block in blocks if block[0][1:5].upper() != "SOIL"]


def _id(block: list[str]) -> str:
    return block[0][1:11].strip()


def _remember_field(soil: Soil, name: str, field: str) -> None:
    """Keep the initial blanks of an A50 field outside the public JSON data, and whether a field
    without a value was blank or -99: DSSAT-CSM echoes what it reads."""
    value = getattr(soil, name)
    if not value:
        soil.__dict__.setdefault("_text", {})[name] = field.rstrip() or " "
    elif field.startswith(" "):
        padding = len(field) - len(field.lstrip())
        soil.__dict__.setdefault("_text", {})[name] = " " * padding + value


def _field(soil: Soil, name: str) -> str:
    """Return a field as read, unless the caller has changed its value."""
    value = getattr(soil, name) or ""
    original = soil.__dict__.get("_text", {}).get(name, "")
    same = original.strip() == value or not value and original.strip() == "-99"
    return original if same else value


def texture_field(soil: Soil) -> str:
    """Return the five columns of the texture as IPSOIL reads them (SLTXS)."""
    return _field(soil, "texture")


def description_field(soil: Soil) -> str:
    """Return the description as OPHEAD and SOILDYN echo it."""
    return _field(soil, "description")


def family_field(soil: Soil) -> str:
    """Return the SCS family as SOILDYN echoes it."""
    return _field(soil, "family")


def _parse(block: list[str]) -> Soil:
    head = block[0]  # FORMAT 5030: 1X,A10,2X,A11,1X,A5,1X,F5.0,1X,A50
    soil = Soil(
        id=_id(block),
        source=_text(head[13:24]),
        texture=_text(head[25:30]),
        depth=_real(_first(head[31:37])),
        description=_text(head[37:87]) or "",
    )
    _remember_field(soil, "description", head[37:87])
    _remember_field(soil, "texture", head[25:30])
    lines = iter(block[1:])
    if next(lines, "").startswith("@"):
        site = next((line for line in lines if not line.startswith("@")), "")
        # FORMAT 5035: 2(1X,A11),2(1X,F8.3),1X,A50
        soil.site, soil.country = _text(site[1:12]), _text(site[13:24])
        soil.family = _text(site[43:93])
        _remember_field(soil, "family", site[43:93])
        numbers = site[25:43].split()
        lat, long = numbers if len(numbers) == 2 else (site[25:33], site[34:42])
        soil.lat, soil.long = _real(lat), _real(long)

    columns: list[tuple[str, int, int]] = []
    layers: list[dict] = []
    row = count = 0
    for line in lines:
        if line.startswith("@"):
            columns, row = _columns(line), 0
        elif columns and columns[0][0] == "slb":
            values = _values(line, columns, _TIER1 + _TIER2 + _TIER3)
            if values["slb"] is None:
                raise ValueError(f"soil {soil.id}: layer without a depth: {line!r}")
            if row == len(layers):
                layers.append({})
            layers[row].update(values)
            row = count = row + 1
        else:
            for name, value in _values(line, columns, _PROFILE).items():
                setattr(soil, name, value)
    soil.layers = [SoilLayer(**layer) for layer in layers[:count]]  # NLAYRI of IPSOIL_Inp
    return soil


def _columns(header: str) -> list[tuple[str, int, int]]:
    """Return the name and the character range of each column of a header line.

    Port of ``PARSE_HEADERS``. A ``!`` ends the headers and their trailing periods are dropped.
    """
    columns, start = [], 0
    for match in re.finditer(r"\S+", header.split("!")[0][1:]):
        end = match.end() + 1
        columns.append((match.group().rstrip(".").lower(), start, end))
        start = end + 1
    return columns


def _values(line: str, columns: list[tuple[str, int, int]], names: list[str]) -> dict:
    """Read the cells of a table row whose columns are in ``names``."""
    values = {}
    for name, start, end in columns:
        if name in names:
            token = _first(line[start:end])
            values[name] = _text(token) if name in _TEXT else _real(token)
    return values


def _first(cell: str) -> str:
    """Return the first value in some columns, which is what a list-directed ``READ`` takes."""
    return (cell.split() or [""])[0]


def _text(field: str) -> str | None:
    """Return the text of a field, or ``None`` if it is blank or ``-99``."""
    try:
        field = field.encode("latin-1").decode("utf-8")
    except UnicodeDecodeError:
        pass  # not UTF-8, so a single-byte encoding: keep it as Latin-1
    return None if field.strip() in ("", "-99") else field.strip()


def _real(field: str) -> float | None:
    """Return the number in a field, or ``None`` if it is blank, unreadable or ``-99``."""
    try:
        value = float(field)
    except ValueError:
        return None
    return None if value == -99 else value


def _pad(text: str | None, width: int, right: bool = False) -> str:
    """Cut and pad text to ``width`` bytes, the unit in which Fortran counts columns."""
    text = (text or "-99").encode()[:width].decode(errors="ignore")
    blanks = " " * (width - len(text.encode()))
    return blanks + text if right else text + blanks


def _decimals(value: float) -> int:
    """Return how many decimals the shortest exact notation of a number has."""
    return max(0, -Decimal(repr(float(value))).normalize().as_tuple().exponent)


def _fixed(value: float | None, width: int, decimals: int) -> str:
    """Format a number for an ``Fw.d`` field, with more decimals than ``d`` if it has them."""
    text = "-99" if value is None else f"{value:.{max(decimals, _decimals(value))}f}"
    return text[:width].rjust(width)


def _table(names: list[str], rows: list) -> list[str]:
    """Format a header line and a line per row; the numbers of a column share their decimals."""
    columns = []
    for name in names:
        values = [getattr(row, name) for row in rows]
        if name in _TEXT:
            cells = [value or "-99" for value in values]
        else:
            decimals = max((_decimals(value) for value in values if value is not None), default=0)
            cells = ["-99" if value is None else f"{value:.{decimals}f}" for value in values]
        width = max([5, *(len(cell.encode()) for cell in cells)])
        columns.append([_pad(cell, width, right=True) for cell in [name.upper(), *cells]])
    header, *data = (" ".join(cells) for cells in zip(*columns))
    return ["@" + header, *(" " + line for line in data)]
