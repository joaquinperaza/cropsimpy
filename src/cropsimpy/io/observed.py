"""Reader for DSSAT's files of observed data: FileA and FileT.

An experiment's measurements are kept beside its FileX, in files named after it with an ``A`` or
a ``T`` as the last letter of the extension (``KSAS8101.WHA``, ``KSAS8101.WHT``):

- **FileA** holds the end-of-season measurements: one line per treatment (yield ``HWAM``,
  biomass ``CWAM``, anthesis date ``ADAT``...).
- **FileT** holds measurements made during the season: one line per treatment and date (leaf
  area index ``LAID``, biomass ``CWAD``...).

Both are tables with a header line that starts with ``@``. A file may hold several tables. The
column codes are those of DSSAT's output files, so a measured value can be set beside the value
cropsimpy simulated under the same code.

DSSAT does not read a FileA that way to compare the crop with its measurements. Most crop models
know only the first header line of the file and cut every line in its columns, those of the other
tables too (``READA_Y4K``); CROPSIM takes each value from the first table that has the treatment
and the column (``AREADR``). `read_observed` keeps the lines of the file for `reada` and
`areadr`, which read them as DSSAT does.

Fortran sources: ``Utilities/READS.for`` (``READA_Y4K``, ``READA_Dates``, ``PARSE_HEADERS``) and
``Utilities/CSREADS.for`` (``AREADR``, ``AREADI``, ``AMAKE5``).

Examples:
    Compare the measured yield of each treatment with the simulated one. Press **Run**: the
    code runs in your browser.

    ```pyrun
    from cropsimpy.io.observed import read_observed

    for row in read_observed("KSAS8101.WHA"):
        print(f"Treatment {row['TRNO']}: yield {row['HWAM']} kg/ha, anthesis {row['ADAT']}")

    growth = read_observed("KSAS8101.WHT")
    print(len(growth), "measurements during the season; the first one:")
    print(growth[0])
    ```
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from os import PathLike
from pathlib import Path
from typing import Any, Self

from cropsimpy.core.dates import from_yrdoy

MISSING = -99.0


def _is_date_column(code: str) -> bool:
    return code == "DATE" or (code.endswith("DAT") and len(code) == 4)


def _value(code: str, text: str) -> float | int | date | str | None:
    try:
        number = float(text)
    except ValueError:
        return text
    if MISSING - 0.5 <= number <= MISSING + 0.5:
        return None
    if _is_date_column(code):
        if number <= 0:
            return None
        day = from_yrdoy(int(number))
        # READA_Dates resolves a bare day of year using the simulation start.
        # Retain the token until the crop knows which season it belongs to.
        return ObservedDate.of(day, text) if number < 1000 else day
    if code == "TRNO":
        return int(number)
    return number


class ObservedNumber(float):
    """A measured number that remembers the text of the file it was read from.

    It is a ``float`` in every way; ``text`` is how the FileA or FileT wrote it (``3847.``),
    which DSSAT copies as it is to ``OVERVIEW.OUT`` and ``Evaluate.OUT``.
    """

    text: str

    def __new__(cls, text: str) -> Self:
        number = super().__new__(cls, float(text))
        number.text = text
        return number


class ObservedDate(date):
    """A measured date that remembers the text of the file it was read from.

    A FileA may give a date as a day of the year alone (``156``), whose year DSSAT takes from
    the start of the simulation: the text keeps what the file said.
    """

    text: str

    @classmethod
    def of(cls, day: date, text: str) -> "ObservedDate":
        """Return ``day`` with the text it was read from."""
        observed = cls(day.year, day.month, day.day)
        observed.text = text
        return observed


def read_observed_text(path: str | PathLike[str]) -> list[dict]:
    """Read a FileA or a FileT as `read_observed` does, numbers keeping their text.

    The numbers are `ObservedNumber`, floats that remember how the file wrote them, so that
    the measured values of ``OVERVIEW.OUT`` and ``Evaluate.OUT`` are the text DSSAT copies
    from the file. Dates, missing values and the treatment number are as `read_observed`
    gives them.
    """
    rows = read_observed(path)
    columns: list[str] = []
    texts: list[dict[str, str]] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@"):
            columns = line[1:].split()
        elif columns and line.strip() and line[0] not in "!*$":
            tokens = line.split()
            if len(tokens) == len(columns):
                texts.append(dict(zip(columns, tokens)))
    for row, text in zip(rows, texts, strict=True):
        for code, value in row.items():
            if isinstance(value, float):
                row[code] = ObservedNumber(text[code])
            elif isinstance(value, date):
                row[code] = ObservedDate.of(value, text[code])
    return rows


def _as_text(value: object) -> str:
    """Return a value of a row of observed data as the text of a FileA."""
    if value is None:
        return "-99"
    text = getattr(value, "text", None)
    if isinstance(text, str):
        return text
    if isinstance(value, date):
        return str(value.year * 1000 + value.timetuple().tm_yday)
    if isinstance(value, float):
        text = repr(value)
        return text.removesuffix(".0")
    return str(value)


# The headings of a FileA that DSSAT reads as another (READA_Y4K)
_ALIASES = {"R5AT": "PDFT", "PDFD": "PDFT", "BWAH": "BWAM", "HWAH": "HWAM", "CWAH": "CWAM"}
_ALIASES |= {"HDAT": "R8AT"}


def _parse_headers(line: str) -> list[tuple[str, int, int]]:
    """Return the headers of a line with their first and last columns (``PARSE_HEADERS``).

    Columns count from 1. A header starts two columns after the end of the one before it,
    whatever the blanks between them; the first one starts at the ``@``.
    """
    length = len(line.rstrip())
    if length <= 1:
        return []
    headers = []
    start = 1
    spaces = True
    for i in range(2, length + 1):
        char = line[i - 1]
        if char == "!":
            length = i - 1
            break
        if char == " ":
            if spaces:
                continue
            headers.append((line[start - 1 : i - 1], start, i - 1))
            start = i + 1
            spaces = True
        else:
            spaces = False
    headers.append((line[start - 1 : length], start, length))
    headers[0] = (line[1 : headers[0][2]], headers[0][1], headers[0][2])
    return [(text.strip().rstrip(". ").upper(), first, last) for text, first, last in headers]


def filea_table(lines: Iterable[str]) -> list[dict[str, Any]]:
    """Return the lines of a FileA as ``READA_Y4K`` cuts them: the text of each value.

    The values are taken in the columns of the headers of the first header line, from the column
    after the end of the header before to the column after the end of their own, twelve
    characters at most. The header lines of other tables are skipped, not their lines: these are
    cut in the columns of the first one too. A record may hold more values than the line has
    headers (UFMA8301.PNA): they are not read.
    """
    rows = []
    headers: list[tuple[str, int, int]] = []
    for line in lines:
        if line.startswith("@"):
            if not headers:
                headers = _parse_headers(line)
        elif headers and line.strip() and line[0] not in "!*$":
            row: dict[str, Any] = {}
            count = len(headers)
            for j, (name, first, last) in enumerate(headers, 1):
                if j == 1:
                    c1, c2 = first, headers[1][1] if count > 1 else last + 1
                elif j == count:
                    c1, c2 = headers[j - 2][2], last + 1
                else:
                    c1, c2 = headers[j - 2][2], headers[j][1]
                # The column before was TRNO: its value takes one more column.
                skip = 2 if j > 1 and headers[j - 2][0] == "TRNO" else 1
                row[name] = line[c1 + skip - 1 : c2 - 1][:12].rstrip()
                if name == "TRNO":
                    # '(2X,I4)' from the first column of the header
                    try:
                        row[name] = int(line[first + 1 : first + 5])
                    except ValueError:
                        row[name] = None
            if row.get("TRNO") is not None:
                rows.append(row)
    return rows


_REAL = re.compile(r"([+-]?)(\d*\.?\d*)(?:(?:[EDQ]([+-]?)|([+-]))(0*\d{1,4}))?", re.IGNORECASE)
_NOT_FINITE = re.compile(r"[+-]?(INF|INFINITY|NAN|NAN\(.*\))", re.IGNORECASE)


def real_of(text: str) -> float:
    """Return a value of a FileA as ``READ (X, '(F12.0)')`` does.

    Blanks count for nothing, and a sign after the digits begins an exponent: the first
    characters of the next value may be in the field, and `` 212   -9`` is 212E-9. The digits
    may be missing too, before an exponent as well: ``.E-9``, a sign or a point alone are zero.
    """
    text = text.replace(" ", "")
    match = _REAL.fullmatch(text)
    if match is None:
        if _NOT_FINITE.fullmatch(text):
            return float(text.split("(")[0])
        raise ValueError(f"{text!r} is not a number")
    sign, digits, *exponent_sign, exponent = match.groups()
    if text == "-":
        return 0.0  # A sign alone, which gives no sign to its zero
    if not digits.strip("."):
        digits = "0"
    return float(f"{sign}{digits}E{''.join(filter(None, exponent_sign))}{exponent or 0}")


def reada(
    rows: Sequence[Mapping[str, Any]], olab: tuple[str, ...] | list[str], trtnum: int
) -> list[str]:
    """Return the measured values of a treatment for the headings of a crop model (``READA``).

    ``rows`` are the rows of the FileA (`read_observed`), ``olab`` the headings that the crop
    model reads, from index 1, and ``trtnum`` the treatment. The values are the text of the
    file (``CHARACTER*12``, with the blanks before them), ``   -99`` for a heading the file
    lacks; some headings are read for others (``HWAH`` as ``HWAM``, ``BWAH`` as ``BWAM``...). A
    FileA without the treatment writes a note to ``INFO.OUT``; without a FileA (no rows) the
    values are missing.

    The rows of `read_observed` know the lines of their file, which are read as DSSAT does
    (`filea_table`). Rows made or changed by hand are taken as they are.

    Fortran source: ``Utilities/READS.for`` (``READA_Y4K``).
    """
    x = ["   -99"] * len(olab)
    lines = file_lines(rows)
    if lines is not None:
        rows = filea_table(lines)
        if not rows:
            rows = [{}]
    if not rows:
        return x
    row = next((r for r in rows if r.get("TRNO") == trtnum), None)
    if row is None:
        from cropsimpy.core.messages import info  # not at the top: core imports io

        info("READA ", [" Error in FILEA-Measured data not used"])
        return x
    for ecn in range(1, len(olab)):
        for code, value in row.items():
            if _ALIASES.get(code.upper(), code.upper()) == olab[ecn].strip():
                x[ecn] = _as_text(value)[:12]
    return x


class ObservedRows(list):
    """The lines of a FileA or of a FileT, with the number of lines of the file.

    It is a ``list`` of dictionaries in every way; ``lines`` counts every line of the file,
    with its headings, comments and blank lines: CROPSIM takes a FileT of fewer than four as
    empty.
    """

    lines: int = 0
    source: tuple[str, ...] = ()  # The lines, as the file has them


def file_lines(rows: Sequence[Mapping[str, Any]]) -> tuple[str, ...] | None:
    """Return the lines of the file that some rows were read from.

    None when they are not those of `read_observed`, or when they are no longer as it returned
    them: the measurements are then the rows, not the file.
    """
    source = getattr(rows, "source", ())
    return source if source and list(rows) == _rows(source) else None


def _rows(lines: Iterable[str]) -> list[dict]:
    """Return the rows of the tables of a file, each with its own columns."""
    rows: list[dict] = []
    columns: list[str] = []
    for line in lines:
        if line.startswith("@"):
            columns = line[1:].split()
        elif columns and line.strip() and line[0] not in "!*$":
            tokens = line.split()
            if len(tokens) != len(columns):
                continue  # Not a line of the table above.
            rows.append({code: _value(code, text) for code, text in zip(columns, tokens)})
    return rows


def read_observed(path: str | PathLike[str]) -> list[dict]:
    """Read a FileA or a FileT: one dictionary per line, keyed by DSSAT's column codes.

    Numbers are floats, except the treatment number ``TRNO``; dates (``DATE`` and the columns
    whose code ends in ``DAT``: ``ADAT``, ``MDAT``...) are `datetime.date`; a missing value
    (-99) is `None`. When the file holds several tables, their lines are returned one after the
    other, each with its own columns.
    """
    lines = Path(path).read_text(encoding="latin-1").splitlines()
    rows = ObservedRows(_rows(lines))
    rows.lines = len(lines)
    rows.source = tuple(lines)
    return rows


# The other names of a heading that AREADT looks for when the file lacks it: those of DATA.CDE
# from column 81 on (ARAYREAD). It gives them to no other heading that CROPSIM reads.
_SYNONYMS = {"ADAT": ("Z60D", "ANTH", "FL1D", "ADAY", "ADOY")}
_CODE = 12  # Characters of a value and of its heading in the arrays of AMAKE5


def _standard(line: str) -> list[str]:
    """Return the values of a line in fields of twelve characters, eleven used (``STANDC``).

    What a longer value has from its thirteenth character on is taken for another value.
    """
    values = []
    for token in line.split():
        while token:
            values.append(token[: _CODE - 1])
            token = token[_CODE:]
    return values


def _with_text(headings: str, line: str) -> tuple[list[str], str]:
    """Return the values of a line, the last one as ``TEXT``, and that text (``STANDC``).

    The last heading may be that of a description with blanks: all that the line has from
    where the heading starts is one text. A value that begins before its heading is followed up
    to two columns to the left: the first digits of a longer one stay as a value of their own.
    """
    line = line.split("!", 1)[0].rstrip()
    if len(headings) <= 10:
        headings = headings[:1] + " " + headings[1:]
    start = len(headings) - len(headings.rsplit(" ", 1)[-1])  # From zero
    kept = line[:start].ljust(start)
    for _ in range(2):
        if start and kept[start - 1] != " ":
            start -= 1
    return [*_standard(line[:start]), "TEXT"], line[start : start + 52].strip()


def _int_of(text: str) -> int:
    try:
        return int(real_of(text))
    except ValueError:
        return -99


def areadr(
    rows: Sequence[Mapping[str, Any]], trtnum: int, levels: Mapping[str, int]
) -> dict[str, str] | None:
    """Return the measured values of a treatment that ``AREADR`` and ``AREADI`` find.

    ``rows`` are the rows of the FileA (`read_observed`), ``trtnum`` the treatment and
    ``levels`` its rotation, sequence, option and component numbers (``RN``, ``SN``, ``ON``,
    ``CN``), which a line has to agree with if the file has those columns. The values are the
    text of the file by heading. Each is that of the first table with the heading and a line of
    the treatment, and there that of its first line. A table whose heading line begins as the
    one before (its first thirty characters) is read with the headings of that one.

    None when the rows do not know their file (`file_lines`).

    Fortran source: ``Utilities/CSREADS.for`` (``AMAKE5``, ``ARAYREAD``).
    """
    lines = file_lines(rows)
    if lines is None:
        return None
    values: dict[str, str] = {}
    headings = ""
    codes: list[str] = []
    for line in lines:
        line = line[:254].rstrip()
        if len(line) < 3 or line[0] in "!$*":
            continue
        if line[0] == "@":
            line = (" " + line[1:]).split("!", 1)[0].replace(" .", "  ").rstrip()
            if line[1:30].ljust(29) != headings[1:30].ljust(29):
                headings = line
                codes = [code[: _CODE - 1].rstrip(".") for code in line.split()][:40]
                first = True  # No line of the treatment in this table yet
                continue
        if len(line) < 5 or len(codes) < 2:
            continue
        found, text = _with_text(headings, line)
        found += ["-99"] * (len(codes) - len(found))
        if found[0] != str(trtnum) or not first:
            continue
        columns = dict(zip(reversed(codes), reversed(found[: len(codes)])))
        rotation = "RN" if "RN" in columns else "RP"
        if any(
            code in columns and _int_of(columns[code]) != levels[level]
            for code, level in ((rotation, "RN"), ("SN", "SN"), ("ON", "ON"), ("CN", "CN"))
        ):
            continue
        first = False
        for code, value in zip(codes, found):
            values.setdefault(code, ((text or "-99") if value == "TEXT" else value).split()[0])
    for code, others in _SYNONYMS.items():
        value = next((values[name] for name in (code, *others) if name in values), None)
        if value is not None:
            values[code] = value
    return values
