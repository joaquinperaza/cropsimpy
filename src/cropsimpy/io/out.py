"""Reader for the daily output files of DSSAT-CSM (``PlantGro.OUT``, ``Weather.OUT``...).

These files hold one table per simulated run. Each table starts with a ``*RUN`` line, has a
header line that begins with ``@`` and then one line per day, with values separated by blanks.

``Summary.OUT`` and ``OVERVIEW.OUT`` have other layouts and are not read by this module.
"""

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
        elif columns and line.strip() and line[0] not in "*!$":
            rows.append(dict(zip(columns, line.split())))
    if columns:
        tables.append((run, title, columns, rows))
    return tables


def _numbers(row: dict[str, str]) -> dict[str, float | str]:
    converted: dict[str, float | str] = {}
    for code, text in row.items():
        try:
            converted[code] = float(text)
        except ValueError:
            converted[code] = text
    return converted
