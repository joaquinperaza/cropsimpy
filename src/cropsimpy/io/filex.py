"""Reader and writer of DSSAT experiment files (FileX, e.g. ``KSAS8101.WHX``).

The reader follows the input routines of DSSAT-CSM v4.8.6.4: ``IPEXP``, ``IPPLNT_Inp`` and
``IPFLD`` in ``InputModule/ipexp.for``, ``IPSIM`` in ``InputModule/IPSIM.for``, ``IPIRR``,
``IPRES``, ``IPFERT``, ``IPHAR`` and ``IPCUL`` in ``InputModule/IPMAN.for``, ``IPTILL`` in
``InputModule/IPTILL.for``, ``IPSLIN`` in
``InputModule/IPSLIN.for``, and ``FIND`` and ``IGNORE`` in ``Utilities/READS.for``:

* A section starts at a line with ``*`` in column 1 and is known by the five characters that
  follow it. If a file has a section twice, only the first is read. Blank lines and lines that start with ``!`` are skipped, and a line that starts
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
* The columns that DSSAT reads as one character, the options of the simulation controls
  (``5X,A1``, and ``I1`` for ``NSWIT``) and the planting method and distribution, are read as
  Fortran reads them: the character under the last character of the header. A code one column
  to its left is not read, as DSSAT does not read it; a ``-99`` is missing.

It departs from the Fortran code in these places:

* A line of the simulation controls belongs to the group that its header names (``GENERAL``,
  ``OPTIONS``...), not to the one that its position tells. The first line of a group is kept
  for each level. Automatic irrigation is the exception: DSSAT accepts more lines of it, one
  per growth stage, and those are kept in ``irrigation_stages``. Its two last columns, the
  water available for irrigation and the shortest time between irrigations, have no header
  code in DSSAT's files: they are read under the headers ``AVWAT`` and ``IFREQ``, the names
  that ``IPSIM`` gives them.
* The century of a two-digit year is the one that `cropsimpy.core.dates.from_yrdoy` gives.
  ``Y4K_DOY`` prefers the century that puts the date after the first day of a weather file
  with dates of seven digits: the simulation gives it to all of them when it reads them
  (`cropsimpy.core.dates.weather_century`).
* The date of an irrigation, a fertilizer or residue application or a harvest is a number of
  days after planting when written with fewer than four digits or entirely with zeros.
  DSSAT reads the latter as day 0 at planting under management option ``D``. Parsing
  does not depend on the option because a level may serve several simulation controls.
* A date whose day of the year is 0, which is a day that DSSAT never reaches, is missing.
* An irrigation event of an old file may have a fourth value with no header, ``IIRV`` (a
  single, permanent or continuous flood of rice): it is read in the fixed columns of
  ``IPIRR``'s ``FORMAT``, as DSSAT reads the whole line.
* Text is as long as the file has it, not cut to the width of the ``FORMAT`` (``CNAME``), and a
  ``-99`` that is wider than its ``FORMAT`` field (``PCR``, ``PLDS``) is a missing value.

The lines of ``*ENVIRONMENT MODIFICATIONS`` are read in the fixed columns of ``IPENV``
(``InputModule/IPENV.for``), because their headers do not stand over their values.

The lines of ``*CHEMICAL APPLICATIONS`` are read in the fixed columns of ``IPCHEM``
(``InputModule/IPCHEM.for``), because two of their header codes are joined (``CHT..CHNAME``).
The reader of ``*SOIL ANALYSIS`` follows ``IPSLAN`` in ``InputModule/IPSLIN.for``.

The section ``*GENERAL``, which DSSAT does not read, becomes a `General`: the text under
``@PEOPLE``, ``@ADDRESS``, ``@SITE`` and ``@NOTES`` (also when those headers come before the
``*GENERAL`` line, as in some old files), and the line of the plots (``PAREA``...). A value of
that line that cannot be read is missing, instead of an error. Columns that the classes have no
field for are skipped.

The writer, `write_filex`, writes the layout of DSSAT's own files, with their headers, so that
the ``FORMAT`` of each input routine reads every value:

* Each value is in the columns of its ``FORMAT`` field: right-aligned under its header, or
  left-aligned where DSSAT's files have the text so (``WSTA``, ``SLTX``, ``ID_SOIL``, the names).
  A number is written in its shortest exact form; one that does not fit its field is rounded to
  the decimals that fit, and one whose integer part does not fit is an error (``ValueError``),
  because DSSAT could not read it. Text is cut to the width of its field, except the name at the
  end of a line. Text is UTF-8, and its columns are counted in bytes, as Fortran counts them.
* A date is written as ``YYDDD``, because the input routines read dates with ``I5``: DSSAT
  takes the century from the weather file (``Y4K_DOY``), the reader from
  `cropsimpy.core.dates.from_yrdoy`, which give back the same date from 1936 to 2035 (a
  later window of the automatic management is written with the two digits of its year). The
  dates of the line ``SIMDATES`` are the exception: ``IPSIM`` reads them with ``I8`` and DSSAT's
  files write them as ``YYYYDDD``. Where a date is missing and the number of days after planting
  is given (``iday``, ``fday``, ``rday``, ``hday``), the days are written in its place.
* A missing value is ``-99``, as in DSSAT's files, also in a one-character text column, which
  DSSAT reads as ``9`` (``PLDS``). Where DSSAT's files leave a missing value blank, so does the
  writer, which is also what DSSAT reads from the files that lack the column: ``SNAME`` and
  ``SMODEL`` (a ``-99`` would name a crop model), ``CO2``, ``MESEV``, ``MESOL`` and
  ``FMOPT``, and integers of one or two digits (``NSWIT``, ``FROPT``). The columns that DSSAT
  reads but its distributed files do not have are written only if a record of the table has a
  value in them or in such a column after them: ``METMP``, ``MEGHG``, ``AVWAT``, ``IFREQ``, the
  automatic mowing of forages (``HMFRQ`` to ``HMVS``), ``SAEA``, the third line of the fields
  (``PMALB``, ``PMWD``), the line ``SIMDATES`` and ``IIRV``, in the fixed columns 25 and 26
  of an irrigation event, under no header.
* A blank number is zero, as DSSAT reads it: a residue without ``RINP`` stays on the surface, and
  one of ``-99`` is buried as much as its depth says. The numbers of the columns that DSSAT's
  files do not all have are missing when they are blank, and so is a blank text.
* What the data classes do not hold cannot be written: a date on day 0, which DSSAT accepts and never
  reaches, is ``None`` too, and a number loses the form it had (``1850.00`` becomes ``1850``,
  which matters for ``XCRD``, ``YCRD`` and ``ELEV``, whose text DSSAT copies to
  ``Summary.OUT``). And a value that a file has out of the columns of its ``FORMAT`` field,
  which the reader finds under its header and DSSAT does not read whole, is written in those
  columns (the line ``GENERAL`` of DSSAT's ``EBAF1101.SQX`` is one column to the left from
  ``START`` on: DSSAT reads its ``SDATE`` as ``1244``).
* A treatment's number and rotation number take two characters each, so that ``FORMAT`` 55
  (``I3,I1``) and ``FORMAT`` 56 (``2I2``, a sequence run) read the same numbers. A treatment
  number of three digits is written as ``FORMAT`` 55 reads it, and a rotation number of two
  digits as ``FORMAT`` 56 does, as in DSSAT's sequence files: outside a sequence run DSSAT
  reads ``" 110"`` as treatment 11 and rotation 0, and the reader does too when the treatment
  number has two digits.
* The first lines of all the fields go under one header and the second lines under another,
  because ``MAKEFILEW`` looks for the field of a treatment in the lines that follow the first
  header. The simulation controls of each level are a block, and their lines are read by their
  position: a group that is ``None`` before the last one that is not is written as a line of
  missing values, so that each line stays in its place. DSSAT reads the first five lines of a
  level, and the five lines of automatic management if the first of them is there.
"""

import dataclasses
import functools
import math
import re
import types
import typing
from datetime import date
from decimal import Decimal
from os import PathLike
from pathlib import Path
from typing import Any, NamedTuple

from cropsimpy.core.dates import from_yrdoy, to_yrdoy
from cropsimpy.management.experiment import (
    ChemicalApplication,
    Chemicals,
    CultivarEntry,
    EnvironmentModification,
    EnvironmentModifications,
    Experiment,
    Fertilizer,
    FertilizerApplication,
    Field,
    General,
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
_LEFT |= {"plname", "irname", "fername", "rename", "hname", "saname", "fwfile", "foname"}
_ALIASES = {"model": "smodel", "long": "vbose", "amvs": "hmvs"}  # headers of old files
# Date columns that may hold days after planting instead, and the fields for those
_DAYS = {"idate": "iday", "fdate": "fday", "rdate": "rday", "hdate": "hday", "fodat": "foday"}
# The numbers that DSSAT's files leave blank, or have no column for, where a value is missing
_OPTIONAL = {"iirv", "saea", "pmalb", "pmwd", "avwat", "ifreq", "sdur", "fstryr", "fendyr"}
_OPTIONAL |= {"hmfrq", "hmgdd", "hmcut", "hmmow", "hrspl", "hmvs"}
# The headers of the text of the section *GENERAL
_GENERAL_TEXTS = ("people", "address", "site", "notes")
# The columns that DSSAT reads as one character (5X,A1 or I1): the simulation options of IPSIM
# (FORMAT 55, 60, 61 and 65) and the planting method and distribution of IPPLNT_Inp (FORMAT 60)
_ONE_CHARACTER = {
    "start", "water", "nitro", "symbi", "phosp", "potas", "dises", "chem", "till", "co2",
    "wther", "incon", "light", "evapo", "infil", "photo", "hydro", "nswit", "mesom", "mesev",
    "mesol", "metmp", "meghg", "plant", "irrig", "ferti", "resid", "harvs", "fname", "ovvew",
    "sumry", "grout", "caout", "waout", "niout", "miout", "diout", "vbose", "chout", "opout",
    "fmopt", "plme", "plds",
}  # fmt: skip


def read_filex(path: str | PathLike[str]) -> Experiment:
    """Read a DSSAT experiment file. Raises ``ValueError`` if a line cannot be read."""
    experiment = Experiment(name="")
    section = ""
    found: set[str] = set()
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
            if section in found:
                section = ""  # FIND looks for a section from the start of the file
            found.add(section)
            if section == "EXP.D":
                name, _, description = line.partition(":")[2].strip().partition(" ")
                experiment.name, experiment.description = name, _text(description.strip())
            elif section == "GENER" and experiment.general is None:
                experiment.general = General()
        elif line[0] == "@":
            columns = _columns(line)
        elif section in ("GENER", "EXP.D"):
            _add_general(experiment, line, columns)
        elif section == "ENVIR":
            try:
                _add_environment(experiment, line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
        elif section == "CHEMI":
            try:
                _add_chemical(experiment, line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
        elif section == "TREAT" or section in _SECTIONS:
            try:
                cells = _cells(line, columns, section)
                if section == "FIELD" and "slas" in cells:
                    # IPFLD format 80 reads the last A5,I6 even when an old header
                    # ends at SLAS. A blank duration is zero, an explicit -99 is missing.
                    cells.setdefault("flhst", line[81:86].strip())
                    if not cells.get("fhdur"):
                        cells["fhdur"] = line[86:92].replace(" ", "") or "0"
                if section == "IRRIG" and "irop" in cells and "iirv" not in cells:
                    # The fourth value of an irrigation event of an old file, which has no
                    # header: IPIRR reads it in the fixed columns of its FORMAT 60.
                    cells["iirv"] = line[24:26].strip()
                _add(experiment, section, cells)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
    if not experiment.treatments:
        raise ValueError(f"{path}: not an experiment file, it has no treatments")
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


def _cells(line: str, columns: list[tuple[str, int | None]], section: str) -> dict[str, str]:
    """Cut a data line into the text of its level number and of each column, by name."""
    if not columns:
        raise ValueError("data line without a header line")
    start = 2 if section == "TREAT" and not line[:3].isdigit() else 3
    fields = _AFTER_A_COLUMN.get(section, {})
    cells = {"level": line[:start]}
    for name, end in columns[1:]:
        cells[name] = line[start:end].strip()
        if name in _ONE_CHARACTER and end and cells[name] != "-99":
            # IPSIM reads an option as one character (5X,A1), and the nitrogen switch as one
            # digit (FORMAT 61), under the last character of the header: a switch of 10 cannot
            # be given in an experiment file, and a code one column to the left is not read.
            cells[name] = line[end - 1 : end].strip()
        if name in fields and end and (name != "pcr" or cells[name] != "-99"):
            before, after = fields[name]
            cells[name] = line[max(start, end - before) : end + after].strip()
        start = max(start, end or 0)
    if "sdate" in cells:
        # FORMAT 55 ends in 1X,A25,1X,A8. Leading spaces in CRMODEL are significant
        # to MODEL_NAME. A right-aligned five-letter code does not pass ValidModel.
        if "smodel" in cells:
            cells["smodel"] = line[71:79].rstrip()
        # The line GENERAL: IPSIM reads its numbers in the fields of its FORMAT 55
        # (I3,11X,2(1X,I5),5X,A1,1X,I5,1X,I5), where a blank is no digit (BLANK = 'NULL'). A
        # number one column to the left of its field is read without its first digit, as
        # DSSAT reads the SDATE of EBAF1101.SQX (11244 in columns 33 to 37: 1244).
        for name, first, last in _GENERAL_FIELDS:
            if name in cells:
                field_ = line[first:last].replace(" ", "")
                cells[name] = field_ if field_ else cells[name]
    return cells


def _after_a_column(names: str, **others: tuple[int, int]) -> dict[str, tuple[int, int]]:
    """Return the fields of a section: five columns up to the end of the header, and others."""
    return dict.fromkeys(names.split(), (5, 0)) | others


# The fields that DSSAT-CSM reads after one or more columns that it skips (1X,F5.0, 1X,I5, 1X,A5),
# by section: how many columns up to the end of the header, and how many after it. Of a number that
# fills the six columns of its header, DSSAT reads the last five: a FAMN of 1090.5 is 90.5. Of FROPT
# (4X,I2) it reads two: 103 is 3, and 100 is 0. IPSLAN reads SASC and SAEA with F6.0 from the second
# column of theirs, as IPSIM reads IFREQ. SLTX and ID_SOIL are left-aligned: their cells end where
# the next header starts. The columns of the automatic mowing (HMFRQ to HMVS) are not here.
_AFTER_A_COLUMN = {
    "TREAT": _after_a_column("", o=(1, 0), c=(1, 0), tname=(25, 0)),  # ipexp, FORMAT 55 and 56
    "CULTI": _after_a_column("", ingeno=(6, 0)),  # IPCUL
    "FIELD": _after_a_column(  # IPFLD, FORMAT 60 and 80
        "flsa flob fldt fldd flds flst sldp slen flwr slas flhst",
        wsta=(8, 0), sltx=(6, -1), id_soil=(11, -1), ycrd=(15, 0), elev=(9, 0), area=(17, 0),
    ),
    "SOIL ": _after_a_column(  # IPSLAN, FORMAT 55 and 60
        "smhb smpx smke sadm saoc sani saphw saphb sapx sake", sasc=(5, 1), saea=(5, 1)
    ),
    "INITI": _after_a_column(  # IPSLIN, FORMAT 55 and 60
        "icdat icrt icnd icrn icre icwd icres icren icrep icrip icrid sh2o snh4 sno3", pcr=(2, 0)
    ),
    "PLANT": _after_a_column("edate plrs plrd pldp plwt page penv plph sprl"),  # IPPLNT_Inp
    "IRRIG": _after_a_column("idep ithr iept ioff iame iamt irop irval"),  # IPIRR
    "FERTI": _after_a_column("fmcd facd fdep famn famp famk famc famo focd"),  # IPFERT
    "RESID": _after_a_column("rcod ramt resn resp resk rinp rdep rmet"),  # IPRES
    "TILLA": _after_a_column("timpl tdep"),  # IPTILL
    "HARVE": _after_a_column("hstg hcom hsize hpc hbpc"),  # IPHAR
    "SIMUL": _after_a_column(  # IPSIM, FORMAT 55, 65 to 69 and 71
        "pfrst plast ph2ol ph2ou ph2od pstmx pstmn imdep ithrl ithru iroff imeth iramt ireff "
        "avwat nmdep nmthr namnt ncode naoff ripcn rtime ridep hfrst hlast hpcnp hpcnr",
        sname=(25, 0), fropt=(2, 0), ifreq=(5, 1),
    ),
}  # fmt: skip

# The numbers of the line GENERAL of the simulation controls, in the fields of IPSIM's FORMAT
# 55: name, first column (from 0) and the column after the last
_GENERAL_FIELDS = (("nyers", 15, 20), ("nreps", 21, 26), ("sdate", 33, 38), ("rseed", 39, 44))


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
        if section == "FIELD":
            # The text of the coordinates and of the elevation, which OPSUM copies to
            # Summary.OUT (cropsimpy.crops.summary.SiteData). Not a field: not in the JSON.
            texts = {name: cells[name] for name in ("xcrd", "ycrd", "elev") if name in cells}
            record.__dict__.setdefault("_text", {}).update(texts)
            if "slas" in cells:
                # IPFLD reads the second line of a field with its FORMAT 80, which ends with
                # the field history (1X,A5,I6): on a line without those columns, or with
                # blanks in them, the code is blank and the duration zero years, not missing
                # (SAUR9001.BRX). CENTURY then looks for a blank history and says so.
                if not cells.get("flhst"):
                    record.flhst = ""
                if not cells.get("fhdur"):
                    record.fhdur = 0


def _add_general(experiment: Experiment, line: str, columns: list[tuple[str, int | None]]) -> None:
    """Add a line of the section ``*GENERAL``: text under ``@PEOPLE``..., or the plots' line.

    A line of text is added to the text of its header, with ``"\\n"`` between lines. The line
    of the plots has no level number. DSSAT does not read the section, so a value of that line
    that cannot be read is missing instead of an error.
    """
    topic = columns[0][0].lstrip("@") if columns else ""
    if topic not in _GENERAL_TEXTS and len(columns) < 2:
        return  # a line under no header, or under one that the class has no field for
    general = experiment.general = experiment.general or General()
    if topic in _GENERAL_TEXTS:
        text = _text(line if topic == "notes" else line.strip())
        if text.strip() != "-99":
            old = getattr(general, topic)
            setattr(general, topic, text if old is None else f"{old}\n{text}")
        return
    kinds = _kinds(General)
    start = 0
    for name, end in columns[1:]:
        if name in kinds:
            try:
                value = _value(line[start:end].strip(), kinds[name], name)
            except ValueError:
                value = None
            if value is not None:
                setattr(general, name, value)
        start = max(start, end or 0)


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
    for number, name in enumerate(_ENVIRONMENT):
        start = 8 + 6 * number
        code = line[start + 1 : start + 2].strip()
        setattr(modification, name + "c", code.upper() or None)
        setattr(modification, name, _value(line[start + 2 : start + 6].strip(), float, name))
    modification.envname = _value(line[57:].strip(), str)
    record.modifications.append(modification)


def _add_chemical(experiment: Experiment, line: str) -> None:
    """Read a line of chemical applications, in the fixed columns of ``IPCHEM``.

    Its last header joins two codes (``CHT..CHNAME``): the line is read as ``IPCHEM`` reads
    it, ``FORMAT (I3,I5,1X,A5,1X,F5.0,1X,A5,1X,F5.0,1X,A5,A42)``.
    """
    level = _value(line[:3].strip(), int)
    if level is None:
        raise ValueError("the line does not start with a level number")
    record = next((item for item in experiment.chemicals if item.level == level), None)
    if record is None:
        record = Chemicals(level=level)
        experiment.chemicals.append(record)
    text = line.ljust(80)
    record.applications.append(
        ChemicalApplication(
            cdate=_value(text[3:8].strip(), date, "cdate"),
            chcod=_value(text[9:14].strip(), str),
            chamt=_value(text[15:20].strip(), float, "chamt"),
            chme=_value(text[21:26].strip(), str),
            chdep=_value(text[27:32].strip(), float, "chdep"),
            cht=_value(text[33:38].strip(), str),
            chname=_value(text[38:80].strip(), str),
        )
    )


def _fill(record: Any, cells: dict[str, str]) -> Any:
    """Set the fields of a record from the cells that are named as they are.

    A missing value leaves the field as it is. A field that is a record (a group of the
    simulation controls) is made from the same cells, unless the level already has it.
    """
    kinds = _kinds(type(record))
    for name, text in cells.items():
        if name in _DAYS and text.isdigit() and (len(text) < 4 or int(text) == 0):
            name = _DAYS[name]
        elif name == "hdate" and (not text or text.isdigit() and not 0 < int(text) % 1000 < 367):
            # IPHAR reads any number, zero from a blank, and most harvest options do not use it
            name, text = _DAYS[name], text or "0"
        elif name == "fodat" and not text:
            # IPSIM reads zero from a blank, not a missing date (-99): FORCST stops with it
            name, text = _DAYS[name], "0"
        kind = kinds.get(name)
        if dataclasses.is_dataclass(kind):
            if getattr(record, name) is None:
                setattr(record, name, _fill(kind(), cells))
            elif name == "irrigation":
                # More lines of automatic irrigation: one per growth stage (IPSIM).
                record.irrigation_stages.append(_fill(kind(), cells))
        elif not text and kind in (int, float) and name not in _OPTIONAL:
            setattr(record, name, kind(0))  # DSSAT reads zero from a blank number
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


# ---------------------------------------------------------------------------------------------
# Writer


class _Column(NamedTuple):
    """A column of a table: its header, with the blanks before it, and how its values go.

    ``width`` is the width of the ``FORMAT`` field that DSSAT reads, ``None`` for the text at
    the end of a line. ``flags``: ``L`` left-aligned text; ``W`` text right-aligned if it fits
    under its header and the blank before it, left-aligned under it if wider (``HARM``); ``B`` a
    missing value is left blank; ``O`` an optional column, written if a record of the table has
    a value in it or in an optional column after it (blank if missing); ``P`` a number always
    has a decimal point (``F5.2``); ``7`` a date of seven digits; ``+`` the value may end one
    character after its header (``SLDP``, ``FORMAT`` 60 of ``IPFLD``).
    """

    header: str
    name: str
    width: int | None
    flags: str = ""


def _table(*specs: tuple) -> tuple[_Column, ...]:
    return tuple(_Column(*spec) for spec in specs)


_MISSING = "-99"

_TREATMENT_TITLE = "*TREATMENTS" + " " * 24 + "-------------FACTOR LEVELS------------"
_TREATMENT_HEADER = "@N R O C TNAME.................... CU FL SA IC MP MI MF MR MC MT ME MH SM"
_TREATMENT_LEVELS = ("cu", "fl", "sa", "ic", "mp", "mi", "mf", "mr", "mc", "mt", "me", "mh", "sm")
# IPCUL: FORMAT 55
_CULTIVAR = _table((" CR", "cr", 2, "L"), (" INGENO", "ingeno", 6), (" CNAME", "cname", None, "L"))
# IPFLD: FORMAT 60, 80 and 90
_FIELD_1 = _table(
    (" ID_FIELD", "id_field", 8, "L"), (" WSTA....", "wsta", 8, "L"), ("  FLSA", "flsa", 5),
    ("  FLOB", "flob", 5), ("  FLDT", "fldt", 5), ("  FLDD", "fldd", 5), ("  FLDS", "flds", 5),
    ("  FLST", "flst", 5), (" SLTX", "sltx", 5, "L"), ("  SLDP", "sldp", 5, "+"),
    ("  ID_SOIL", "id_soil", 10, "L"), ("    FLNAME", "flname", None, "L"),
)  # fmt: skip
_FIELD_2 = _table(
    (" ...........XCRD", "xcrd", 15), (" ...........YCRD", "ycrd", 15), (" .....ELEV", "elev", 9),
    (" .............AREA", "area", 17), (" .SLEN", "slen", 5), (" .FLWR", "flwr", 5),
    (" .SLAS", "slas", 5), (" FLHST", "flhst", 5), (" FHDUR", "fhdur", 6),
)  # fmt: skip
_FIELD_3 = _table(("  PMALB", "pmalb", 6), ("  PMWD", "pmwd", 6))
# IPSLAN: FORMAT 55 and 60, and the stable organic carbon and the electron acceptors
_SOIL_ANALYSIS = _table(
    (" SADAT", "sadat", 5), ("  SMHB", "smhb", 5), ("  SMPX", "smpx", 5), ("  SMKE", "smke", 5),
    ("  SANAME", "saname", None, "L"),
)  # fmt: skip
_SOIL_ANALYSIS_LAYER = _table(
    ("  SABL", "sabl", 5), ("  SADM", "sadm", 5), ("  SAOC", "saoc", 5), ("  SANI", "sani", 5),
    (" SAPHW", "saphw", 5), (" SAPHB", "saphb", 5), ("  SAPX", "sapx", 5), ("  SAKE", "sake", 5),
    ("  SASC", "sasc", 5), ("  SAEA", "saea", 5, "O"),
)  # fmt: skip
# IPSLIN: FORMAT 55 and 60
_INITIAL = _table(
    ("   PCR", "pcr", 2), (" ICDAT", "icdat", 5), ("  ICRT", "icrt", 5), ("  ICND", "icnd", 5),
    ("  ICRN", "icrn", 5), ("  ICRE", "icre", 5), ("  ICWD", "icwd", 5), (" ICRES", "icres", 5),
    (" ICREN", "icren", 5), (" ICREP", "icrep", 5), (" ICRIP", "icrip", 5),
    (" ICRID", "icrid", 5), (" ICNAME", "icname", None, "L"),
)  # fmt: skip
_INITIAL_LAYER = _table(
    ("  ICBL", "icbl", 5), ("  SH2O", "sh2o", 5), ("  SNH4", "snh4", 5), ("  SNO3", "sno3", 5)
)
# IPPLNT_Inp: FORMAT 60. Its last four fields, for pineapple (NFORC, PLTFOR, NDOF, PMTYPE), have
# no header in DSSAT's files, which leave them blank: so does the writer.
_PLANTING = _table(
    (" PDATE", "pdate", 5), (" EDATE", "edate", 5), ("  PPOP", "ppop", 6), ("  PPOE", "ppoe", 6),
    ("  PLME", "plme", 1), ("  PLDS", "plds", 1), ("  PLRS", "plrs", 5), ("  PLRD", "plrd", 5),
    ("  PLDP", "pldp", 5), ("  PLWT", "plwt", 5), ("  PAGE", "page", 5), ("  PENV", "penv", 5),
    ("  PLPH", "plph", 5), ("  SPRL", "sprl", 5),
    (" " * 24 + "PLNAME", "plname", None, "L"),
)  # fmt: skip
# IPIRR: FORMAT 55 and 60
_IRRIGATION = _table(
    ("  EFIR", "efir", 5), ("  IDEP", "idep", 5), ("  ITHR", "ithr", 5), ("  IEPT", "iept", 5),
    ("  IOFF", "ioff", 5), ("  IAME", "iame", 5), ("  IAMT", "iamt", 5),
    (" IRNAME", "irname", None, "L"),
)  # fmt: skip
_IRRIGATION_EVENT = _table((" IDATE", "idate", 5), ("  IROP", "irop", 5), (" IRVAL", "irval", 5))
# IPFERT: FORMAT 60
_FERTILIZER = _table(
    (" FDATE", "fdate", 5), ("  FMCD", "fmcd", 5), ("  FACD", "facd", 5), ("  FDEP", "fdep", 5),
    ("  FAMN", "famn", 5), ("  FAMP", "famp", 5), ("  FAMK", "famk", 5), ("  FAMC", "famc", 5),
    ("  FAMO", "famo", 5), ("  FOCD", "focd", 5), (" FERNAME", "fername", None, "L"),
)  # fmt: skip
# IPRES: FORMAT 60
_RESIDUE = _table(
    (" RDATE", "rdate", 5), ("  RCOD", "rcod", 5), ("  RAMT", "ramt", 5), ("  RESN", "resn", 5),
    ("  RESP", "resp", 5), ("  RESK", "resk", 5), ("  RINP", "rinp", 5), ("  RDEP", "rdep", 5),
    ("  RMET", "rmet", 5), (" RENAME", "rename", None, "L"),
)  # fmt: skip
# IPTILL: FORMAT 60
_TILLAGE = _table(
    (" TDATE", "tdate", 5), (" TIMPL", "timpl", 5), ("  TDEP", "tdep", 5),
    (" TNAME", "tname", None, "L"),
)  # fmt: skip
# IPHAR: FORMAT 60
_HARVEST = _table(
    (" HDATE", "hdate", 5), ("  HSTG", "hstg", 5), ("  HCOM", "hcom", 5), (" HSIZE", "hsize", 5),
    ("   HPC", "hpc", 5), ("  HBPC", "hbpc", 5), (" HNAME", "hname", None, "L"),
)  # fmt: skip
# IPCHEM: FORMAT 60, and IPENV: FORMAT 1000 (written in their fixed columns)
_CHEMICAL_HEADER = "@C CDATE CHCOD CHAMT  CHME CHDEP   CHT..CHNAME"
_ENVIRONMENT_HEADER = "@E ODATE EDAY  ERAD  EMAX  EMIN  ERAIN ECO2  EDEW  EWIND ENVNAME"
_ENVIRONMENT = ("eday", "erad", "emax", "emin", "erain", "eco2", "edew", "ewind")
# The line of the plots of *GENERAL, which DSSAT does not read
_PLOTS = _table(
    (" PAREA", "parea", 6), ("  PRNO", "prno", 5), ("  PLEN", "plen", 5), ("  PLDR", "pldr", 5),
    ("  PLSP", "plsp", 5), ("  PLAY", "play", 5), (" HAREA", "harea", 5), ("  HRNO", "hrno", 5),
    ("  HLEN", "hlen", 5), ("  HARM", "harm", 13, "W"),
)  # fmt: skip
# IPSIM: FORMAT 55, 60, 61, 60, 65, 66, 69, 67, 68 and 71, and the line read with (I3,25X,I8).
# Each group: its header code, the code of its lines, its field and its columns.
_SIMULATION = (
    ("GENERAL", "GE", "general", _table(
        (" NYERS", "nyers", 5), (" NREPS", "nreps", 5), (" START", "start", 1),
        (" SDATE", "sdate", 5), (" RSEED", "rseed", 5),
        (" SNAME....................", "sname", 25, "LB"), (" SMODEL", "smodel", 8, "LB"),
    )),
    ("OPTIONS", "OP", "options", _table(
        (" WATER", "water", 1), (" NITRO", "nitro", 1), (" SYMBI", "symbi", 1),
        (" PHOSP", "phosp", 1), (" POTAS", "potas", 1), (" DISES", "dises", 1),
        ("  CHEM", "chem", 1), ("  TILL", "till", 1), ("   CO2", "co2", 1, "B"),
    )),
    ("METHODS", "ME", "methods", _table(
        (" WTHER", "wther", 1), (" INCON", "incon", 1), (" LIGHT", "light", 1),
        (" EVAPO", "evapo", 1), (" INFIL", "infil", 1), (" PHOTO", "photo", 1),
        (" HYDRO", "hydro", 1), (" NSWIT", "nswit", 1), (" MESOM", "mesom", 1),
        (" MESEV", "mesev", 1, "B"), (" MESOL", "mesol", 1, "B"), (" METMP", "metmp", 1, "O"),
        (" MEGHG", "meghg", 1, "O"),
    )),
    ("MANAGEMENT", "MA", "management", _table(
        (" PLANT", "plant", 1), (" IRRIG", "irrig", 1), (" FERTI", "ferti", 1),
        (" RESID", "resid", 1), (" HARVS", "harvs", 1),
    )),
    ("OUTPUTS", "OU", "outputs", _table(
        (" FNAME", "fname", 1), (" OVVEW", "ovvew", 1), (" SUMRY", "sumry", 1),
        (" FROPT", "fropt", 2), (" GROUT", "grout", 1), (" CAOUT", "caout", 1),
        (" WAOUT", "waout", 1), (" NIOUT", "niout", 1), (" MIOUT", "miout", 1),
        (" DIOUT", "diout", 1), (" VBOSE", "vbose", 1), (" CHOUT", "chout", 1),
        (" OPOUT", "opout", 1), (" FMOPT", "fmopt", 1, "B"),
    )),
    ("PLANTING", "PL", "planting", _table(
        (" PFRST", "pfrst", 5), (" PLAST", "plast", 5), (" PH2OL", "ph2ol", 5),
        (" PH2OU", "ph2ou", 5), (" PH2OD", "ph2od", 5), (" PSTMX", "pstmx", 5),
        (" PSTMN", "pstmn", 5),
    )),
    ("IRRIGATION", "IR", "irrigation", _table(
        (" IMDEP", "imdep", 5), (" ITHRL", "ithrl", 5), (" ITHRU", "ithru", 5),
        (" IROFF", "iroff", 5), (" IMETH", "imeth", 5), (" IRAMT", "iramt", 5),
        (" IREFF", "ireff", 5), (" AVWAT", "avwat", 5, "O"), (" IFREQ", "ifreq", 5, "O"),
    )),
    ("NITROGEN", "NI", "nitrogen", _table(
        (" NMDEP", "nmdep", 5), (" NMTHR", "nmthr", 5), (" NAMNT", "namnt", 5),
        (" NCODE", "ncode", 5), (" NAOFF", "naoff", 5),
    )),
    ("RESIDUES", "RE", "residues", _table(
        (" RIPCN", "ripcn", 5), (" RTIME", "rtime", 5), (" RIDEP", "ridep", 5),
    )),
    ("HARVEST", "HA", "harvest", _table(
        (" HFRST", "hfrst", 5), (" HLAST", "hlast", 5), (" HPCNP", "hpcnp", 5),
        (" HPCNR", "hpcnr", 5), (" HMFRQ", "hmfrq", 5, "O"), (" HMGDD", "hmgdd", 5, "O"),
        (" HMCUT", "hmcut", 5, "OP"), (" HMMOW", "hmmow", 5, "O"), (" HRSPL", "hrspl", 5, "O"),
        (" HMVS", "hmvs", 4, "O"),  # as DSSAT's files have it: in columns 70-73 of its I5
    )),
    ("SIMDATES", "SI", "simdates", _table(
        (" ENDAT", "endat", 8, "7"), ("    SDUR", "sdur", 8), ("   FODAT", "fodat", 8, "7"),
        ("  FSTRYR", "fstryr", 8), ("  FENDYR", "fendyr", 8), (" FWFILE", "fwfile", 15, "L"),
        ("           FONAME", "foname", None, "L"),
    )),
)  # fmt: skip


def write_filex(experiment: Experiment, path: str | PathLike[str] | None = None) -> str:
    """Return an experiment as the text of a FileX, and write it to ``path`` if one is given.

    The layout is that of DSSAT's own files, which the module's docstring describes. Raises
    ``ValueError`` for a value that DSSAT could not read: a number too wide for its column, a
    treatment number or a level of more than three digits, a nitrogen switch of two digits.
    """
    lines = [_exp_details(experiment), ""]
    if experiment.general is not None:
        lines += [*_general(experiment.general), ""]
    if experiment.treatments:
        treatments = [_treatment(treatment) for treatment in experiment.treatments]
        lines += [_TREATMENT_TITLE, _TREATMENT_HEADER, *treatments, ""]
    if experiment.cultivars:
        rows = [(record.level, record) for record in experiment.cultivars]
        lines += ["*CULTIVARS", *_lines("@C", _CULTIVAR, rows), ""]
    if experiment.fields:
        rows = [(record.level, record) for record in experiment.fields]
        lines += ["*FIELDS", *_lines("@L", _FIELD_1, rows), *_lines("@L", _FIELD_2, rows)]
        if any(record.pmalb is not None or record.pmwd is not None for _, record in rows):
            lines += _lines("@L", _FIELD_3, rows)
        lines.append("")
    if experiment.soil_analyses:
        lines.append("*SOIL ANALYSIS")
        for record in experiment.soil_analyses:
            lines += _lines("@A", _SOIL_ANALYSIS, [(record.level, record)])
            if record.layers:
                rows = [(record.level, layer) for layer in record.layers]
                lines += _lines("@A", _SOIL_ANALYSIS_LAYER, rows)
        lines.append("")
    if experiment.initial_conditions:
        lines.append("*INITIAL CONDITIONS")
        for record in experiment.initial_conditions:
            lines += _lines("@C", _INITIAL, [(record.level, record)])
            if record.layers:
                rows = [(record.level, layer) for layer in record.layers]
                lines += _lines("@C", _INITIAL_LAYER, rows)
        lines.append("")
    if experiment.plantings:
        rows = [(record.level, record) for record in experiment.plantings]
        lines += ["*PLANTING DETAILS", *_lines("@P", _PLANTING, rows), ""]
    if experiment.irrigations:
        lines.append("*IRRIGATION AND WATER MANAGEMENT")
        for record in experiment.irrigations:
            lines += _lines("@I", _IRRIGATION, [(record.level, record)])
            if record.events:
                rows = [(record.level, event) for event in record.events]
                header, *events = _lines("@I", _IRRIGATION_EVENT, rows)
                lines.append(header)
                for line, event in zip(events, record.events):
                    lines.append(line + _iirv(event.iirv))
        lines.append("")
    if experiment.fertilizers:
        rows = [(rec.level, item) for rec in experiment.fertilizers for item in rec.applications]
        lines += ["*FERTILIZERS (INORGANIC)", *_lines("@F", _FERTILIZER, rows), ""]
    if experiment.residues:
        rows = [(rec.level, item) for rec in experiment.residues for item in rec.applications]
        lines += ["*RESIDUES AND ORGANIC FERTILIZER", *_lines("@R", _RESIDUE, rows), ""]
    if experiment.chemicals:
        lines += ["*CHEMICAL APPLICATIONS", _CHEMICAL_HEADER]
        for record in experiment.chemicals:
            lines += [_chemical(record.level, item) for item in record.applications]
        lines.append("")
    if experiment.tillages:
        rows = [(record.level, item) for record in experiment.tillages for item in record.events]
        lines += ["*TILLAGE AND ROTATIONS", *_lines("@T", _TILLAGE, rows), ""]
    if experiment.environments:
        lines += ["*ENVIRONMENT MODIFICATIONS", _ENVIRONMENT_HEADER]
        for record in experiment.environments:
            lines += [_environment(record.level, item) for item in record.modifications]
        lines.append("")
    if experiment.harvests:
        rows = [(record.level, item) for record in experiment.harvests for item in record.events]
        lines += ["*HARVEST DETAILS", *_lines("@H", _HARVEST, rows), ""]
    if experiment.simulation_controls:
        lines.append("*SIMULATION CONTROLS")
        for record in experiment.simulation_controls:
            lines += [*_simulation_controls(record), ""]
    text = "".join(line.rstrip() + "\n" for line in lines)
    if path is not None:
        Path(path).write_text(text, encoding="utf-8")
    return text


def _exp_details(experiment: Experiment) -> str:
    """The first line: ``IPEXP`` reads the description from column 26 (``FORMAT (25X,A60)``)."""
    name = experiment.name + " " * (10 - len(experiment.name.encode()))  # code and crop: A8,A2
    return f"*EXP.DETAILS: {name} {experiment.description}"


def _general(general: General) -> list[str]:
    """Write the section ``*GENERAL``, in the layout of DSSAT's files."""
    lines = ["*GENERAL"]
    for name in ("people", "address", "site"):
        text = getattr(general, name)
        if text is not None:
            lines += [f"@{name.upper()}", *(" " + line for line in text.split("\n"))]
    if any(getattr(general, column.name) is not None for column in _PLOTS):
        header, row = _lines("@", _PLOTS, [(None, general)])
        lines += [header + ".........", row]
    if general.notes is not None:
        lines.append("@NOTES")
        for line in general.notes.split("\n"):
            # A line that would start a section, a header or a comment is moved one column.
            lines.append(" " + line if line[:1] in ("*", "$", "@", "!", "\x1a") else line)
    return lines


def _treatment(treatment: Treatment) -> str:
    """Write a treatment line, which ``FORMAT`` 55 (``I3,I1``) and 56 (``2I2``) read."""
    n, r = treatment.n, treatment.r
    if not 0 <= n <= 999 or not 0 <= r <= (9 if n > 99 else 99):
        raise ValueError(f"treatment {n}, rotation {r}: a FileX cannot hold these numbers")
    for name in ("o", "c"):
        if not 0 <= getattr(treatment, name) <= 9:
            raise ValueError(f"treatment {n}: {name.upper()} must have one digit")
    levels = [_level(getattr(treatment, name), name) for name in _TREATMENT_LEVELS]
    number = f"{n:>3}{r}" if n > 99 else f"{n:>2}{r:>2}"
    name = _pad(treatment.tname, 25)
    return f"{number} {treatment.o} {treatment.c} {name}" + "".join(f"{x:>3}" for x in levels)


def _simulation_controls(controls: SimulationControls) -> list[str]:
    """Write the block of a level of simulation controls.

    ``IPSIM`` reads its lines by their position after the line ``GENERAL``: the first five
    always, and the five of automatic management if the sixth line is there. The groups are
    written up to the last that is not ``None``, those five lines at least, and all ten if one
    of automatic management is there, a group that is ``None`` as a line of missing values.
    """
    present = [
        index
        for index, (_, _, name, _) in enumerate(_SIMULATION[:10])
        if getattr(controls, name) is not None
        or (name == "irrigation" and controls.irrigation_stages)
    ]
    last = max(present, default=-1)
    if controls.simdates is not None or last >= 5:
        last = 9
    elif last >= 0:
        last = 4
    kinds = _kinds(SimulationControls)
    lines = []
    for index, (header, code, name, columns) in enumerate(_SIMULATION):
        record = getattr(controls, name)
        if index > last and record is None:
            continue
        if index == 5:
            lines += ["", "@  AUTOMATIC MANAGEMENT"]
        rows = [(controls.level, record if record is not None else kinds[name]())]
        if name == "irrigation":
            rows += [(controls.level, stage) for stage in controls.irrigation_stages]
        lines += _lines(f"@N {header:<11}", columns, rows, code)
    return lines


def _lines(head: str, columns: tuple[_Column, ...], rows: list, code: str = "") -> list[str]:
    """Write a header line and a data line for each ``(level, record)`` of ``rows``.

    ``head`` is the header of the level's column, and ``code`` the code that follows the level
    in the lines of the simulation controls. The optional columns after the last column that is
    written are left out: one before it is written, blank, to keep the others in their place.
    """
    last = max(
        index
        for index, column in enumerate(columns)
        if "O" not in column.flags or any(_has_value(record, column.name) for _, record in rows)
    )
    used = columns[: last + 1]
    header = head
    places = []  # each column, where its header word starts and where its header ends
    for column in used:
        start = len(header) + len(column.header) - len(column.header.lstrip())
        header += column.header
        places.append((column, start, len(header)))
    lines = [header]
    for level, record in rows:
        line = bytearray()
        if level is not None:
            line += f"{_level(level):>2}".encode()
            if code:
                line += f" {code}".encode()
        kinds = _kinds(type(record))
        for column, start, end in places:
            text = _cell(record, column, kinds[column.name])
            if text is None:
                continue
            raw = text.encode()
            if "L" in column.flags or ("W" in column.flags and len(raw) > end - start + 1):
                at = start
            elif "+" in column.flags and len(raw) > end - start:
                at = end + 1 - len(raw)
            else:
                at = end - len(raw)
            # A -99 wider than a text field, which DSSAT's files have (PLDS, PCR), takes the
            # blanks before the field, but keeps one after the previous value.
            wider = text == _MISSING and column.width is not None and len(raw) > column.width
            if at < len(line) + wider:
                if wider:
                    continue  # no room for it: the column is left blank
                raise ValueError(f"{column.name.upper()} = {text!r} does not fit in its column")
            line += b" " * (at - len(line)) + raw
        lines.append(line.decode())
    return lines


def _has_value(record: Any, name: str) -> bool:
    return getattr(record, name) is not None


def _cell(record: Any, column: _Column, kind: Any) -> str | None:
    """Return the text of a value in its column, or ``None`` to leave the column blank."""
    name, width, flags = column.name, column.width, column.flags
    value = getattr(record, name)
    if value is None and name in _DAYS:
        days = getattr(record, _DAYS[name])
        if days is not None:
            if days >= 1000 and (name != "hdate" or 0 < days % 1000 < 367):
                raise ValueError(f"{_DAYS[name].upper()} = {days}: days must have three digits")
            return _integer(days, name, width)
    if value is None:
        if "B" in flags or "O" in flags or (kind is not str and (width or 3) < 3):
            return None
        if kind is str and "L" in flags and (width or 3) < 3:
            return None
        return _MISSING
    if kind is date:
        return f"{to_yrdoy(value):07d}" if "7" in flags else f"{to_yrdoy(value) % 100000:05d}"
    if kind is int:
        return _integer(value, name, width)
    if kind is float:
        return _real(value, name, width, "P" in flags)
    return _cut(str(value), width)


def _integer(value: int, name: str, width: int | None) -> str:
    text = str(int(value))
    if width is not None and len(text) > width:
        raise ValueError(f"{name.upper()} = {value} does not fit in {width} characters")
    return text


def _real(value: float, name: str, width: int | None, point: bool = False) -> str:
    """Write a number in its shortest exact form, or rounded to the decimals that fit.

    ``point`` writes a decimal point in a whole number too, for a ``FORMAT`` with implied
    decimals (``F5.2`` would read ``10`` as 0.10); such a number has two decimals, as in DSSAT's
    files (``0.10``), when that is exact and fits.
    """
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name.upper()} is not a number: {value}")
    text = _decimal(number, point)
    decimals = len(text) - text.find(".") - 1 if "." in text else 0
    candidates = [f"{number:.2f}"] if point and float(f"{number:.2f}") == number else []
    candidates.append(text)
    candidates += [_decimal(round(number, places), point) for places in reversed(range(decimals))]
    for text in candidates:
        if width is None or len(text) <= width:
            return text
    raise ValueError(f"{name.upper()} = {value} does not fit in {width} characters")


def _decimal(number: float, point: bool = False) -> str:
    """Return a number in its shortest exact decimal form, without exponent or leading zero."""
    text = format(Decimal(repr(number)), "f") if number else "0"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text.startswith(("0.", "-0.")):
        text = text.replace("0.", ".", 1)  # DSSAT's files write .7 for 0.7
    if point and "." not in text:
        text += "."
    return text


def _iirv(iirv: int | None) -> str:
    """The fourth value of an irrigation event, under no header: ``I2`` in columns 25 and 26."""
    if iirv is None:
        return ""
    return " " * 4 + _integer(iirv, "iirv", 2).rjust(2)


def _chemical(level: int, application: ChemicalApplication) -> str:
    """Write a chemical application in the fixed columns of ``IPCHEM``'s ``FORMAT`` 60.

    The name, ``A42`` from column 39, follows two blanks, as in DSSAT's files.
    """
    a = application
    cells = [
        f"{_level(level):>2} "[:3] + _date5(a.cdate),
        " " + _code(a.chcod, 5),
        " " + _number(a.chamt, "chamt", 5),
        " " + _code(a.chme, 5),
        " " + _number(a.chdep, "chdep", 5),
        " " + _code(a.cht, 5),
        "  " + _cut(a.chname if a.chname is not None else _MISSING, 40),
    ]
    return "".join(cells)


def _environment(level: int, modification: EnvironmentModification) -> str:
    """Write an environmental modification in the fixed columns of ``IPENV``'s ``FORMAT``.

    The name follows the last amount after a blank, as in DSSAT's files.
    """
    if not 0 <= level <= 99:
        raise ValueError(f"environment level {level}: IPENV reads two digits")
    m = modification
    line = f"{level:>2} {_date5(m.odate)}"
    for name in _ENVIRONMENT:
        line += " " + _pad(getattr(m, name + "c"), 1) + _number(getattr(m, name), name, 4)
    if m.envname is not None:
        line += " " + m.envname
    return line


def _date5(day: date | None) -> str:
    """A date as ``YYDDD``, or a missing one, in five characters."""
    return f"{to_yrdoy(day) % 100000:05d}" if day is not None else f"{_MISSING:>5}"


def _number(value: float | None, name: str, width: int) -> str:
    """A number right-aligned in ``width`` characters, all of which it may take."""
    return (_MISSING if value is None else _real(value, name, width)).rjust(width)


def _code(text: str | None, width: int) -> str:
    """A code right-aligned in ``width`` characters."""
    return _cut(text if text is not None else _MISSING, width).rjust(width)


def _level(level: int, name: str = "level") -> int:
    if not 0 <= level <= 999:
        raise ValueError(f"{name.upper()} {level}: a level takes three digits at most")
    return level


def _cut(text: str, width: int | None) -> str:
    """Cut text to ``width`` bytes, the unit in which Fortran counts columns."""
    if width is None:
        return text
    return text.encode()[:width].decode(errors="ignore")


def _pad(text: str | None, width: int) -> str:
    """Cut and pad text to ``width`` bytes."""
    text = _cut(text or "", width)
    return text + " " * (width - len(text.encode()))
