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
        return from_yrdoy(int(number)) if number > 0 else None
    if code == "TRNO":
        return int(number)
    return number


def read_observed(path: str | PathLike[str]) -> list[dict]:
    """Read a FileA or a FileT: one dictionary per line, keyed by DSSAT's column codes.

    Numbers are floats, except the treatment number ``TRNO``; dates (``DATE`` and the columns
    whose code ends in ``DAT``: ``ADAT``, ``MDAT``...) are `datetime.date`; a missing value
    (-99) is `None`. When the file holds several tables, their lines are returned one after the
    other, each with its own columns.
    """
    rows: list[dict] = []
    columns: list[str] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@"):
            columns = line[1:].split()
        elif columns and line.strip() and line[0] not in "!*$":
            tokens = line.split()
            if len(tokens) != len(columns):
                continue  # Not a line of the table above.
            rows.append({code: _value(code, text) for code, text in zip(columns, tokens)})
    return rows
