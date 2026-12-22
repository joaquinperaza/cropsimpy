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

Fortran source: ``Utilities/READS.for`` (``READA``, ``READA_Dates``).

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

from datetime import date
from os import PathLike
from pathlib import Path
from typing import Self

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


def reada(rows: list[dict] | tuple, olab: tuple[str, ...] | list[str], trtnum: int) -> list[str]:
    """Return the measured values of a treatment for the headings of a crop model (``READA``).

    ``rows`` are the rows of the FileA (`read_observed`), ``olab`` the headings that the crop
    model reads, from index 1, and ``trtnum`` the treatment. The values are the text of the
    file (``CHARACTER*12``), ``-99`` for a heading the file lacks; some headings are read for
    others (``HWAH`` as ``HWAM``, ``BWAH`` as ``BWAM``...). A FileA without the treatment
    writes a note to ``INFO.OUT``; without a FileA (no rows) the values are missing.

    Fortran source: ``Utilities/READS.for`` (``READA_Y4K``).
    """
    x = ["-99"] * len(olab)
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


def read_observed(path: str | PathLike[str]) -> list[dict]:
    """Read a FileA or a FileT: one dictionary per line, keyed by DSSAT's column codes.

    Numbers are floats, except the treatment number ``TRNO``; dates (``DATE`` and the columns
    whose code ends in ``DAT``: ``ADAT``, ``MDAT``...) are `datetime.date`; a missing value
    (-99) is `None`. When the file holds several tables, their lines are returned one after the
    other, each with its own columns.
    """
    rows = ObservedRows()
    columns: list[str] = []
    lines = Path(path).read_text(encoding="latin-1").splitlines()
    rows.lines = len(lines)
    for line in lines:
        if line.startswith("@"):
            columns = line[1:].split()
        elif columns and line.strip() and line[0] not in "!*$":
            tokens = line.split()
            if len(tokens) != len(columns):
                continue  # Not a line of the table above.
            rows.append({code: _value(code, text) for code, text in zip(columns, tokens)})
    return rows
