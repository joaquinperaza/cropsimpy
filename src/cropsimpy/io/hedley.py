"""Reader of the Hedley fractionation of the soil phosphorus (the ``*HEDLEY`` section).

With the simulation option ``PHOSP = H`` DSSAT-CSM reads the Hedley fractions of the soil P
from a file named after the experiment, with the last letter of the extension changed to ``H``
(``GHWA0401.MZH`` for ``GHWA0401.MZX``). Both readers of DSSAT-CSM, ``IPHedley_inorg`` (the
inorganic P) and ``IPHedley_C`` (the organic P of the CENTURY model), read it in the same way:

* The section starts at the line that begins with ``*HEDLE``. Blank lines and lines that begin
  with ``!`` are skipped (``IGNORE2``).
* A line that begins with ``@`` names the columns (``PARSE_HEADERS``); the value of a column is
  read, list-directed, from the characters under its header. The first column is the depth of
  the base of the layer, cm.
* The rows that follow are the layers, from the top. The table ends at the first line that is
  not a row.

A value that DSSAT cannot read makes the whole file unusable to the routine that reads that
column: those codes are kept in `HedleyFractions.unreadable`, and the routine then warns and
initializes the soil P by its other methods.

Fortran source: ``Soil/Inorganic_P/IPHedley_inorg.for`` (``IPHedley_inorg``),
``Soil/CENTURY_OrganicMatter/IPHedley_C.for`` (``IPHedley_C``) and ``Utilities/READS.for``
(``IGNORE2``, ``PARSE_HEADERS``).
"""

from os import PathLike
from pathlib import Path

from cropsimpy.io.sol import _columns, _first
from cropsimpy.soil.soilpi_init import HedleyFractions, HedleyLayer

# The codes of the columns that the two routines read, and the fields of HedleyLayer
_CODES = (
    "pires", "pibic", "pinao", "pinas", "pihcl", "pihch", "presi", "ptotl",
    "pfumi", "pobic", "ponao", "ponas", "pohch",
)  # fmt: skip


def read_hedley(path: str | PathLike[str]) -> HedleyFractions:
    """Read the Hedley fractions of the soil P of a ``.??H`` file.

    Returns no layers when the file has no ``*HEDLEY`` section, or no table in it. A depth that
    cannot be read stops DSSAT-CSM: `ValueError`.
    """
    lines = Path(path).read_text(encoding="latin-1").splitlines()
    start = next((k for k, line in enumerate(lines) if line.startswith("*HEDLE")), None)
    fractions = HedleyFractions()
    if start is None:
        return fractions
    columns: list[tuple[str, int, int]] = []
    rows = iter(lines[start + 1 :])
    for line in rows:
        if line.startswith("@"):
            columns = _columns(line)
            continue
        if line.startswith(("*", "!")) or not line.strip():
            continue
        # A row: the layers, until the first line that is not one (which ends the reading)
        layers: list[HedleyLayer] = []
        while True:
            values = {}
            for number, (code, first, last) in enumerate(columns):
                token = _first(line[first:last])
                try:
                    value = float(token)
                except ValueError:
                    if number == 0:
                        raise ValueError(f"{path}: layer without a depth: {line!r}") from None
                    if code in _CODES and code not in fractions.unreadable:
                        fractions.unreadable.append(code)
                    continue
                if number == 0:
                    values["depth"] = value
                elif code in _CODES:
                    values[code] = None if value == -99 else value
            layers.append(HedleyLayer(**values))
            following = next(rows, None)  # None: the end of the file
            while following is not None and (following.startswith("!") or not following.strip()):
                following = next(rows, None)
            if following is None or following[0] in "*@":
                break
            line = following
        fractions.layers = layers
        break
    return fractions
