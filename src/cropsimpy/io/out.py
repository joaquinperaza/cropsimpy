"""Reader for the daily output files of DSSAT-CSM (``PlantGro.OUT``, ``Weather.OUT``...).

These files hold one table per simulated run. Each table starts with a ``*RUN`` line, has a
header line that begins with ``@`` and then one line per day, with values separated by blanks.

``MgmtEvent.OUT``, the report of the management events, has a layout of its own:
`read_mgmtevent` reads it. `read_messages` reads the warnings and notes of ``WARNING.OUT`` and
``INFO.OUT``. `read_run_table` reads the files of one line per run of the wheat and barley model
(``Plantsum.OUT``, CSCER's ``Evaluate.OUT``...). `read_balance_report` reads the reports of
the soil balances (``SoilWatBal.OUT``, ``SoilNiBal.OUT``, ``SoilNoBal.OUT``, ``SoilCBal.OUT``):
their daily table and their seasonal report. `read_summary_text` reads the lines of
``Summary.OUT``. ``OVERVIEW.OUT`` has another layout and is not read by this module.
"""

import re
from dataclasses import dataclass, field
from os import PathLike
from pathlib import Path

from cropsimpy.io.serialization import JsonMixin


@dataclass
class OutputTable(JsonMixin):
    """The table of one run in a daily output file."""

    run: int | None = None  # Run number, from the "*RUN" line
    title: str = ""  # The rest of the "*RUN" line
    columns: list[str] = field(default_factory=list)  # DSSAT output codes, in file order
    rows: list[dict[str, float | str]] = field(default_factory=list)

    def column(self, code: str) -> list[float | str]:
        """Return the values of one column, top to bottom."""
        return [row[code] for row in self.rows]


def read_out(path: str | PathLike[str]) -> list[OutputTable]:
    """Read a daily output file and return one table per run.

    Values are numbers when they can be read as such, and text otherwise.
    """
    return [
        OutputTable(run=run, title=title, columns=columns, rows=[_numbers(row) for row in rows])
        for run, title, columns, rows in read_out_text(path)
    ]


def read_out_text(
    path: str | PathLike[str],
) -> list[tuple[int | None, str, list[str], list[dict[str, str]]]]:
    """Read a daily output file keeping every value as the text that is in the file.

    Returns ``(run, title, columns, rows)`` for each run. Useful when the number of decimals
    that DSSAT printed matters, as when comparing results at the printed precision.
    """
    tables: list[tuple[int | None, str, list[str], list[dict[str, str]]]] = []
    run: int | None = None
    title = ""
    columns: list[str] | None = None
    ends: list[int] = []  # Where the header of each column ends
    rows: list[dict[str, str]] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("*RUN"):
            if columns:
                tables.append((run, title, columns, rows))
            number, _, title = line[4:].partition(":")
            run = int(number) if number.strip().isdigit() else None
            title = title.strip()
            columns, rows = None, []
        elif line.startswith("@"):
            columns = line[1:].split()
            ends = [match.end() for match in re.finditer(r"\S+", line)]
        elif columns and line.strip() and line[0] not in "*!$":
            values = line.split()
            if len(values) != len(columns):
                # A value as wide as its field touches the one before it: cut the line at the
                # ends of the headers, under which the values are right-aligned.
                values = [line[start:end].strip() for start, end in zip([0, *ends], ends)]
            rows.append(dict(zip(columns, values)))
    if columns:
        tables.append((run, title, columns, rows))
    return tables


def read_mgmtevent(path: str | PathLike[str]) -> list[list[dict]]:
    """Read ``MgmtEvent.OUT``, the report of the management events, and return its runs.

    Each run is a list of events, in the order of the file, with the keys of
    `cropsimpy.management.opmgmt.OpMgmt.events`: ``RUN``, ``DATE``, ``DOY``, ``DAS``, ``DAP``,
    ``CR``, ``STAGE`` and ``STNAME`` (a growth stage), ``OPERATION``, ``QUANTITY`` and ``UNIT``
    (an operation and its amount; a fertilizer application gives its P and K under
    ``QUANTITY_P`` and ``QUANTITY_K`` when those elements are simulated). The end of a season
    has the yield and by-product harvested under ``HARVESTED`` (``PERCENT``, ``TEXT``, ``AMOUNT``).
    Sequence residue lines are under ``CARRYOVER`` (``TEXT``, ``AMOUNT``). Every value is
    the text of the file, so that the decimals that DSSAT printed are known; the events are
    read in the fixed columns of the ``FORMAT`` statements of ``OpMgmt``.
    """
    runs: list[list[dict]] = []
    events: list[dict] | None = None
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@RUN"):
            events = []
            runs.append(events)
            continue
        if line.startswith("*"):
            events = None  # The header of the next run, until its line of headings
            continue
        if events is None or not line.strip() or line[0] in "!@":
            continue
        if not line[:4].strip():
            label = line[45:71].strip()
            if label in ("Surface residue carryover", "Root residue carryover"):
                events[-1].setdefault("CARRYOVER", []).append(
                    {"TEXT": label, "AMOUNT": line[71:78].strip()}
                )
                continue
            # The share of the yield or of the by-product harvested, at the end of the season
            harvested = {"PERCENT": line[44:50].strip(), "TEXT": line[50:68], "AMOUNT": ""}
            harvested["AMOUNT"] = line[71:78].strip()
            events[-1].setdefault("HARVESTED", []).append(harvested)
            continue
        event = {
            "RUN": line[0:4].strip(),
            "DATE": line[5:17],
            "DOY": line[19:22],
            "DAS": line[23:29].strip(),
            "DAP": line[30:36].strip(),
            "CR": line[38:40],
            "STAGE": None,
            "STNAME": "",
            "OPERATION": "",
        }
        if line[40:56].strip():
            event["STAGE"] = line[42:44]
            event["STNAME"] = line[45:55]
        else:
            event["OPERATION"] = line[56:71].strip()
            for number, part in enumerate(line[71:].split(";")):
                quantity, _, unit = part.strip().partition(" ")
                if not quantity:
                    continue
                if unit.strip() == "kg[P]/ha" and number:
                    event["QUANTITY_P"] = quantity  # The P of a fertilizer application
                elif unit.strip() == "kg[K]/ha" and number:
                    event["QUANTITY_K"] = quantity  # Its K
                else:
                    event["QUANTITY"] = quantity
                    event["UNIT"] = unit.strip()
        events.append(event)
    return runs


_MESSAGE = re.compile(r" ([A-Za-z0-9_]+)(?: +YEAR DOY = +(-?\d+) +(-?\d+))?$")
# A routine whose name has a blank in it, dated (STEMP_EPIC's "EPIC S", the six characters of
# "EPIC STEMP")
_DATED_MESSAGE = re.compile(r" ([A-Za-z0-9_]+(?: [A-Za-z0-9_]+)+)  +YEAR DOY = +(-?\d+) +(-?\d+)$")


def read_messages(path: str | PathLike[str]) -> list:
    """Read ``WARNING.OUT`` or ``INFO.OUT`` and return their messages, in the order of the file.

    Each message is a `cropsimpy.core.messages.Message`, as a simulation gives them in
    `SimulationResult.messages`: its kind ("WARNING" or "INFO", from the title of the file),
    the routine that wrote it (``ERRKEY``), its date (``YEAR*1000 + DOY``; 0 when DSSAT wrote
    no date or a date of zero), the run (the number of the last ``*RUN`` header, 0 before the
    first) and its lines, without the blank that DSSAT writes before each one and without
    trailing blanks.

    A message begins with a line holding only the routine and, but for the warnings written
    before the run is dated, its date (``" IPWTH   YEAR DOY = 1982  98"``), after a blank line.
    A routine may have a blank in its name when the date follows it (``" EPIC S  YEAR DOY =
    1981 279"``).
    The blank line before a message, or before the header of a run, is not part of the message
    above it. The headers of the runs (from ``*RUN`` to the first blank line) are skipped.
    """
    from cropsimpy.core.messages import Message  # not at the top: core imports io

    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    lines = text.splitlines()
    title = lines[0].strip().upper() if lines else ""
    if title.startswith("*WARNING"):
        kind = "WARNING"
    elif title.startswith("*INFO"):
        kind = "INFO"
    else:
        raise ValueError(f"{path}: not a WARNING.OUT or INFO.OUT file")
    messages: list = []
    current = None
    run = 0
    header = False  # in the header of a run
    blank = True  # the line before was blank
    for line in lines[1:]:
        line = line.rstrip()
        if line.startswith("*"):
            if current is not None and current.lines and not current.lines[-1]:
                current.lines.pop()
            current = None
            if match := re.match(r"\*RUN\s+(\d+)", line):
                run = int(match[1])
                header = True
            blank = False
            continue
        if header:
            # The header of a run ends at its first blank line, after the treatment.
            if not line and not blank:
                header = False
            blank = not line
            continue
        match = (_MESSAGE.match(line) or _DATED_MESSAGE.match(line)) if blank else None
        if match:
            if current is not None and current.lines and not current.lines[-1]:
                current.lines.pop()
            yrdoy = int(match[2]) * 1000 + int(match[3]) if match[2] is not None else 0
            current = Message(kind, match[1], yrdoy, run, [])
            messages.append(current)
        elif current is not None:
            current.lines.append(line[1:])
        blank = not line
    return messages


@dataclass
class BalanceReport(JsonMixin):
    """The part of one run in a report of a soil balance (``SoilWatBal.OUT``...)."""

    run: int | None = None  # Run number, from the "*RUN" line
    columns: list[str] = field(default_factory=list)  # Codes of the daily table, if any
    rows: list[dict[str, str]] = field(default_factory=list)  # Its lines, values as text
    season: list[str] = field(default_factory=list)  # The lines of the seasonal report


def read_balance_report(path: str | PathLike[str]) -> list[BalanceReport]:
    """Read a report of a soil balance and return its runs, with their values as text.

    The reports of DSSAT-CSM's soil balances (``SoilWatBal.OUT``, ``SoilNiBal.OUT``,
    ``SoilNoBal.OUT``, ``SoilCBal.OUT``) have for each run a header, a daily table when the
    verbosity of the outputs is ``A`` or ``D`` (a line of codes that begins with ``@`` and one
    line per day) and a seasonal report, whose lines begin with ``!``. The seasonal report is
    returned from its first line to its last line that is not blank, without trailing blanks;
    lines that begin with ``!`` before the table (the titles of its columns) are not part of
    it. The organic and plant phosphorus reports also have unprefixed seasonal headings.
    In SoilPoBal the two TOTAL columns are identified by their roles (TOTADD and TOTSUB).
    """
    blocks: list[tuple[str, list[str]]] = []  # The "*RUN" line and the lines after its header
    header = False  # in the header of a run, which ends at its first blank line
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        line = line.rstrip()
        if line.startswith("*RUN"):
            blocks.append((line, []))
            header = True
        elif not blocks or line.startswith("*"):
            continue
        elif header:
            header = bool(line.strip())
        else:
            blocks[-1][1].append(line)
    runs: list[BalanceReport] = []
    for title, lines in blocks:
        number = title[4:].partition(":")[0].strip()
        report = BalanceReport(run=int(number) if number.isdigit() else None)
        runs.append(report)
        # The seasonal report starts at the first line that begins with "!" after the codes
        # of the daily table, or after the header if there is no table.
        start = next((k for k, line in enumerate(lines) if line.startswith("@")), -1)
        # Where the header of each column ends: a value as wide as its field touches the one
        # before it, and the line is cut at those ends, under which the values are aligned.
        ends = [m.end() for m in re.finditer(r"\S+", lines[start])] if start >= 0 else []
        if start >= 0:
            report.columns = lines[start][1:].split()
            if "TSOMP" in report.columns and report.columns.count("TOTAL") == 2:
                for code in ("TOTADD", "TOTSUB"):
                    report.columns[report.columns.index("TOTAL")] = code
        for line in lines[start + 1 :]:
            if (
                line.startswith("!")
                or report.season
                or line.lstrip().startswith(("INITIAL Year/Doy", "Seasonal Plant P balance"))
            ):
                report.season.append(line)
            elif start >= 0 and line.strip():
                values = line.split()
                if len(values) != len(report.columns):
                    values = [line[a:b].strip() for a, b in zip([0, *ends], ends, strict=False)]
                report.rows.append(dict(zip(report.columns, values, strict=False)))
        # In mode A the next inorganic or organic N report opens with a rule
        # before its *DSSAT banner. It is not part of this run's balance.
        while report.season and (
            not report.season[-1].strip() or report.season[-1] == "!" + "=" * 79
        ):
            report.season.pop()
    return runs


_LEFT_ALIGNED = ("EXCODE", "TNAME")  # Text columns written from the start of their header


def read_run_table(path: str | PathLike[str]) -> list[dict[str, str]]:
    """Read a file of one line per run of the wheat and barley model, values as text.

    ``Plantsum.OUT``, ``Plantres.OUT``, ``Plantrem.OUT``, ``Plantera.OUT`` and CSCER's
    ``Evaluate.OUT`` have a header line that begins with ``@`` and one line per run under it;
    a file may hold several of them. Numbers are right-aligned under the code of their column
    and may touch the value before them (``14.11174.6``): each value is read from the end of
    the column before it to the end of its code. The experiment (``EXCODE``) and the treatment
    name (``TNAME``) are left-aligned under their codes: they are read up to the code that
    follows. Values are stripped of blanks; the trailing periods of a code (``TNAME....``) are
    not part of it.
    """
    rows: list[dict[str, str]] = []
    fields: list[tuple[str, int, int]] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@"):
            tokens = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", line)]
            fields = []
            end = 0
            for k, (start, stop, text) in enumerate(tokens):
                code = text.lstrip("@").rstrip(".")
                if not code:
                    continue
                if code in _LEFT_ALIGNED:
                    stop = tokens[k + 1][0] if k + 1 < len(tokens) else len(line)
                    fields.append((code, start, stop))
                else:
                    fields.append((code, end, stop))
                end = stop
        elif fields and line.strip() and line[0] not in "*!$":
            rows.append({code: line[start:stop].strip() for code, start, stop in fields})
    return rows


# The identifiers and the site that start a line of Summary.OUT: their slices of the line
# (format 500 of OPSUM: I9,1X,I6,3I3,1X,A2,1X,A8,1X,A8,1X,A25,1X,A8,1X,A8,1X,I5,1X,A10,
# 1X,2(1X,A15),1X,A9)
_SUMMARY_SITE = (
    ("RUNNO", 0, 9),
    ("TRNO", 10, 16),
    ("R#", 16, 19),
    ("O#", 19, 22),
    ("P#", 22, 25),
    ("CR", 26, 28),
    ("MODEL", 29, 37),
    ("EXNAME", 38, 46),
    ("TNAM", 47, 72),
    ("FNAM", 73, 81),
    ("WSTA", 82, 90),
    ("WYEAR", 91, 96),
    ("SOIL_ID", 97, 107),
    ("XLAT", 109, 124),
    ("LONG", 125, 140),
    ("ELEV", 141, 150),
)


def read_summary_text(path: str | PathLike[str]) -> list[dict[str, str]]:
    """Read the lines of a ``Summary.OUT`` file, values as text, by column code.

    The identifiers and the site of a run (``RUNNO`` to ``ELEV``) are read by the fixed widths
    of their fields, as ``OPSUM`` writes them: the treatment name (``TNAM``) may hold blanks,
    and a text field may be blank. The values from the dates (``SDAT``) on hold one word each.
    Values are stripped of blanks, the treatment name of those on its right only.
    """
    header: list[str] = []
    rows: list[dict[str, str]] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@"):
            header = line[1:].split()
            header = header[header.index("SDAT") :] if "SDAT" in header else []
        elif header and line.strip() and line[0] not in "*!$":
            row = {}
            for code, start, stop in _SUMMARY_SITE:
                text = line[start:stop]
                row[code] = text.rstrip() if code == "TNAM" else text.strip()
            row |= dict(zip(header, line[150:].split()))
            rows.append(row)
    return rows


def _numbers(row: dict[str, str]) -> dict[str, float | str]:
    converted: dict[str, float | str] = {}
    for code, text in row.items():
        try:
            converted[code] = float(text)
        except ValueError:
            converted[code] = text
    return converted
