"""Reader of DSSAT experiment files (FileX, e.g. ``KSAS8101.WHX``).

The reader follows the input routines of DSSAT-CSM v4.8.6.4: ``IPEXP``, ``IPPLNT_Inp`` and
``IPFLD`` in ``InputModule/ipexp.for``, ``IPSIM`` in ``InputModule/IPSIM.for``, ``IPIRR``,
``IPRES``, ``IPFERT``, ``IPHAR`` and ``IPCUL`` in ``InputModule/IPMAN.for``, ``IPTILL`` in
``InputModule/IPTILL.for``, ``IPSLIN`` in
``InputModule/IPSLIN.for``, and ``FIND`` and ``IGNORE`` in ``Utilities/READS.for``:

* A section starts at a line with ``*`` in column 1 and is known by the five characters that
  follow it. Blank lines and lines that start with ``!`` are skipped, and a line that starts
  with the character 26 (Ctrl-Z) ends the file.
* A data line starts with its level number, in the first three characters. The treatments are
  the exception: their number takes two characters, as it does when DSSAT runs a sequence
  (``FORMAT`` 56 of ``IPEXP``), or three if they are all digits (``FORMAT`` 55).

Fortran reads the rest of a data line in fixed columns, whatever the header says. Here the
columns come from the header line (``@`` in column 1) that precedes the data line, so that
a file may lack columns. A cell starts where the previous one ends, and with the standard
headers it ends where the field of the Fortran ``FORMAT`` does:

* A value is right-aligned under its header: its cell ends at the last character of the header.
  ``SLDP`` is the exception: its ``FORMAT`` field ends one character after its header.
* The text columns in ``_LEFT`` are left-aligned: the cell ends where the next header starts, or
  at the end of the line. Where periods pad the header (``TNAME....``), the cell ends with them.

It departs from the Fortran code in these places:

* A line of the simulation controls belongs to the group that its header names (``GENERAL``,
  ``OPTIONS``...), not to the one that its position tells. The first line of a group is kept
  for each level. Automatic irrigation is the exception: DSSAT accepts more lines of it, one
  per growth stage, and those are kept in ``irrigation_stages``. Its two last columns, the
  water available for irrigation and the shortest time between irrigations, have no header
  code in DSSAT's files: they are read under the headers ``AVWAT`` and ``IFREQ``, the names
  that ``IPSIM`` gives them.
* The century of a two-digit year is the one that `cropsimpy.core.dates.from_yrdoy` gives.
  ``Y4K_DOY`` prefers the century that puts the date after the first day of the weather file.
* The date of an irrigation, a fertilizer or residue application or a harvest is a number of
  days after planting when it is written with less than four digits. DSSAT takes it as such
  when the management option of the simulation controls is ``D``; the reader does not look at
  the option, because a level may be used with several simulation controls.
* A date whose day of the year is 0, which is a day that DSSAT never reaches, is missing.
* Text is as long as the file has it, not cut to the width of the ``FORMAT`` (``CNAME``), and a
  ``-99`` that is wider than its ``FORMAT`` field (``PCR``, ``PLDS``) is a missing value.

The lines of ``*ENVIRONMENT MODIFICATIONS`` are read in the fixed columns of ``IPENV``
(``InputModule/IPENV.for``), because their headers do not stand over their values.

The reader of ``*SOIL ANALYSIS`` follows ``IPSLAN`` in ``InputModule/IPSLIN.for``.

The sections that the classes have no place for are skipped: ``*GENERAL``
and ``*CHEMICAL APPLICATIONS``. So are the columns that they have no field for.
"""

import dataclasses
import functools
import re
import types
import typing
from datetime import date
from os import PathLike
from pathlib import Path
from typing import Any

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.management.experiment import (
    CultivarEntry,
    EnvironmentModification,
    EnvironmentModifications,
    Experiment,
    Fertilizer,
    FertilizerApplication,
    Field,
    Harvest,
    HarvestEvent,
    InitialConditions,
    InitialLayer,
    Irrigation,
    IrrigationEvent,
    Planting,
    Residue,
    ResidueApplication,
    SimulationControls,
    SoilAnalysis,
    SoilAnalysisLayer,
    Tillage,
    TillageEvent,
    Treatment,
)

# Section -> the list of the experiment, the class of its levels and, for the sections with
# several lines per level, the column that tells those lines, their list and their class.
_SECTIONS: dict[str, tuple] = {
    "CULTI": ("cultivars", CultivarEntry),
    "FIELD": ("fields", Field),
    "SOIL ": ("soil_analyses", SoilAnalysis, "sabl", "layers", SoilAnalysisLayer),
    "INITI": ("initial_conditions", InitialConditions, "icbl", "layers", InitialLayer),
    "PLANT": ("plantings", Planting),
    "IRRIG": ("irrigations", Irrigation, "idate", "events", IrrigationEvent),
    "FERTI": ("fertilizers", Fertilizer, "fdate", "applications", FertilizerApplication),
    "RESID": ("residues", Residue, "rdate", "applications", ResidueApplication),
    "TILLA": ("tillages", Tillage, "tdate", "events", TillageEvent),
    "HARVE": ("harvests", Harvest, "hdate", "events", HarvestEvent),
    "SIMUL": ("simulation_controls", SimulationControls),
}
# The left-aligned columns
_LEFT = {"tname", "wsta", "sltx", "id_soil", "sname", "smodel", "cname", "flname", "icname"}
_LEFT |= {"plname", "irname", "fername", "rename", "hname", "saname"}
_ALIASES = {"model": "smodel", "long": "vbose"}  # headers of old files
# Date columns that may hold days after planting instead, and the fields for those
_DAYS = {"idate": "iday", "fdate": "fday", "rdate": "rday", "hdate": "hday"}


def read_filex(path: str | PathLike[str]) -> Experiment:
    """Read a DSSAT experiment file. Raises ``ValueError`` if a line cannot be read."""
    experiment = Experiment(name="")
    section = ""
    columns: list[tuple[str, int | None]] = []
    # A line is decoded as Latin-1, one character per byte, so that columns count bytes.
    for number, raw in enumerate(Path(path).read_bytes().splitlines(), 1):
        line = raw.decode("latin-1").rstrip()
        if line.startswith("\x1a"):
            break
        if not line or line.startswith("!"):
            continue
        if line[0] in "*$":
            section, columns = line[1:6].upper(), []
            if section == "EXP.D":
                name, _, description = line.partition(":")[2].strip().partition(" ")
                experiment.name, experiment.description = name, _text(description.strip())
        elif line[0] == "@":
            columns = _columns(line)
        elif section == "ENVIR":
            try:
                _add_environment(experiment, line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
        elif section == "TREAT" or section in _SECTIONS:
            try:
                _add(experiment, section, _cells(line, columns, section == "TREAT"))
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
    if not experiment.treatments:
        raise ValueError(f"{path}: not an experiment file, it has no treatments")
    # Remember the FileX location to find measurements in FileA and pest data in FileT.
    # A local path does not belong in the JSON of the experiment.
    experiment._source_path = Path(path).resolve()
    return experiment


def _columns(header: str) -> list[tuple[str, int | None]]:
    """Return the name of each column of a header line and where its cells end."""
    columns: list[tuple[str, int | None]] = []
    marks = list(re.finditer(r"\S+", header))
    for mark, following in zip(marks, [*marks[1:], None]):
        name = mark.group().strip(".").lower()
        name = _ALIASES.get(name, name)
        end = mark.end() + (name == "sldp")  # FORMAT 60 of IPFLD: one character more
        if name in _LEFT and not mark.group().endswith("."):
            end = following.start() if following else None
        columns.append((name, end))
    return columns


def _cells(line: str, columns: list[tuple[str, int | None]], treatment: bool) -> dict[str, str]:
    """Cut a data line into the text of its level number and of each column, by name."""
    if not columns:
        raise ValueError("data line without a header line")
    start = 2 if treatment and not line[:3].isdigit() else 3
    cells = {"level": line[:start]}
    for name, end in columns[1:]:
        cells[name] = line[start:end].strip()
        start = max(start, end or 0)
    return cells


def _add(experiment: Experiment, section: str, cells: dict[str, str]) -> None:
    """Put the cells of a data line in the record of its level, which is made if it is new."""
    level = _value(cells.pop("level").strip(), int)
    if level is None:
        raise ValueError("the line does not start with a level number")
    if section == "TREAT":
        experiment.treatments.append(_fill(Treatment(n=level), cells))
        return
    name, cls, *several = _SECTIONS[section]
    records = getattr(experiment, name)
    record = next((record for record in records if record.level == level), None)
    if record is None:
        record = cls(level=level)
        records.append(record)
    if several and several[0] in cells:
        getattr(record, several[1]).append(_fill(several[2](), cells))
    else:
        _fill(record, cells)


def _add_environment(experiment: Experiment, line: str) -> None:
    """Read a line of environmental modifications, in the fixed columns of ``IPENV``.

    Its headers do not stand over its values: each of the eight variables takes six
    characters, a blank, the code of the adjustment and four characters of amount
    (``FORMAT (I3,I5,5(1X,A1,F4.0),1X,A1,F4.0,2(1X,A1,F4.0))``); the name follows.
    """
    level = _value(line[:2].strip(), int)
    if level is None:
        raise ValueError("the line does not start with a level number")
    record = next((item for item in experiment.environments if item.level == level), None)
    if record is None:
        record = EnvironmentModifications(level=level)
        experiment.environments.append(record)
    modification = EnvironmentModification(odate=_value(line[3:8].strip(), date, "odate"))
    names = ("eday", "erad", "emax", "emin", "erain", "eco2", "edew", "ewind")
    for number, name in enumerate(names):
        start = 8 + 6 * number
        code = line[start + 1 : start + 2].strip()
        setattr(modification, name + "c", code.upper() or None)
        setattr(modification, name, _value(line[start + 2 : start + 6].strip(), float, name))
    modification.envname = _value(line[57:].strip(), str)
    record.modifications.append(modification)


def _fill(record: Any, cells: dict[str, str]) -> Any:
    """Set the fields of a record from the cells that are named as they are.

    A missing value leaves the field as it is. A field that is a record (a group of the
    simulation controls) is made from the same cells, unless the level already has it.
    """
    kinds = _kinds(type(record))
    for name, text in cells.items():
        if name in _DAYS and text.isdigit() and len(text) < 4:
            name = _DAYS[name]
        kind = kinds.get(name)
        if dataclasses.is_dataclass(kind):
            if getattr(record, name) is None:
                setattr(record, name, _fill(kind(), cells))
            elif name == "irrigation":
                # More lines of automatic irrigation: one per growth stage (IPSIM).
                record.irrigation_stages.append(_fill(kind(), cells))
        elif kind is not None and (value := _value(text, kind, name)) is not None:
            setattr(record, name, value)
    return record


@functools.cache
def _kinds(cls: type) -> dict[str, Any]:
    """Return the type of each field of a record class, without its ``| None``."""
    kinds = {}
    for name, hint in typing.get_type_hints(cls).items():
        if typing.get_origin(hint) in (typing.Union, types.UnionType):
            (hint,) = (arg for arg in typing.get_args(hint) if arg is not type(None))
        kinds[name] = hint
    return kinds


def _value(text: str, kind: type, name: str = "level") -> Any:
    """Return the value of a cell, or ``None`` if it is blank or ``-99``."""
    if text in ("", "-99"):
        return None
    if kind is str:
        return _text(text)
    try:
        number = float(text) if kind is float else int(text)
        if kind is date:
            if number <= 0 or number % 1000 == 0:
                return None
            if number % 1000 > 366:
                raise ValueError
            return from_yrdoy(number)
    except (ValueError, OverflowError):
        what = "date" if kind is date else "number"
        raise ValueError(f"{name.upper()} is not a {what}: {text!r}") from None
    return None if number == -99 else number


def _text(text: str) -> str:
    """Return text that was decoded as Latin-1 as what it is, if it is UTF-8."""
    try:
        return text.encode("latin-1").decode("utf-8")
    except UnicodeDecodeError:
        return text  # not UTF-8, so a single-byte encoding: keep it as Latin-1
