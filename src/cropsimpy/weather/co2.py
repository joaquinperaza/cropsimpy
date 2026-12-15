"""Atmospheric CO2 concentration by date.

DSSAT-CSM ships a table of the monthly mean CO2 measured at Mauna Loa (``CO2048.WDA``), which
cropsimpy includes as package data. The concentration on a given day is that of the latest
record on or before that day. `Co2Val` gives the concentration of each day by the CO2 option
of the simulation: the table, the weather file or the default.

When it reads the table, in the first season, CO2VAL notes how many records it read and the
path of the file (``INFO.OUT``): DSSAT-CSM gives the path where it found its file
(``///opt/dssat/StandardData/CO2048.WDA``), cropsimpy the path of the table it read, that of
the package data unless another table is given.

Fortran source: ``Weather/CO2VAL.for``.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from os import PathLike
from pathlib import Path
from typing import Self

from cropsimpy.core.messages import info, message_path, warning

DEFAULT_CO2 = 380.0
MAXNVALS = 5000  # Records of the table that CO2VAL reads (MaxNVals)


@dataclass
class Co2Table:
    """CO2 records in date order: ``dates`` are ``YRDOY`` integers, ``values`` are in vpm."""

    base: float = DEFAULT_CO2  # Used when a fixed, default concentration is asked for.
    dates: list[int] = field(default_factory=list)
    values: list[float] = field(default_factory=list)
    path: str = field(default="", compare=False)  # The file it was read from, for the messages

    @classmethod
    def from_wda(cls, path: str | PathLike[str]) -> Self:
        """Read a DSSAT CO2 file."""
        table = cls(path=str(path))
        section = ""
        for line in Path(path).read_text(encoding="latin-1").splitlines():
            if line.startswith("@"):
                section = line[1:].split()[0]
            elif line.strip() and line[0] not in "!*$":
                tokens = line.split()
                if section == "CO2BAS":
                    base = float(tokens[0])
                    table.base = base if base > 1.0 else DEFAULT_CO2
                    section = ""
                elif section == "YEAR" and len(tokens) >= 3:
                    year, doy, co2 = int(tokens[0]), int(tokens[1]), float(tokens[2])
                    if co2 >= 1.0 and doy <= 366:
                        table.dates.append(year * 1000 + doy)
                        table.values.append(co2)
        return table

    def on(self, yrdoy: int) -> float:
        """Return the CO2 concentration on a date (the monthly record in force that day)."""
        if not self.values:
            return self.base
        index = bisect_right(self.dates, yrdoy)
        return self.values[max(index - 1, 0)]


@cache
def standard_co2() -> Co2Table:
    """Return the CO2 table distributed with DSSAT-CSM."""
    with resources.as_file(resources.files("cropsimpy") / "data" / "CO2048.WDA") as path:
        return Co2Table.from_wda(path)


class Co2Val:
    """The CO2 concentration of each day, by the CO2 option of the simulation (``CO2VAL``).

    ``M`` takes the table of measurements (Mauna Loa), ``W`` the weather file: the
    concentration of its station header for the whole season, or that of each day when the
    daily records have one (a day without it keeps the concentration of the day before). Any
    other option (``D``) takes the base concentration of the table, 380 vpm.
    """

    def __init__(self, ico2: str | None, table: Co2Table | None = None) -> None:
        self.ico2 = (ico2 or " ").upper()
        self.table = table if table is not None else standard_co2()
        self.co2bas = DEFAULT_CO2
        self.nvals = 0  # Records of the table in use (none until the season reads them)

    def seasinit(self, yrsim: int, cco2: float) -> float:
        """Return the concentration that starts the season. ``cco2`` is the station's."""
        if self.ico2 == "W" and cco2 > 1.0:
            self.co2bas = cco2
            return cco2
        # The base concentration of the table
        self.co2bas = self.table.base
        co2 = self.co2bas if self.co2bas > 1.0 else DEFAULT_CO2
        if self.ico2 != "M":
            return co2  # The default concentration
        if self.nvals == 0:
            # No need to read the data again if they have already been read: the first season.
            self.nvals = min(len(self.table.values), MAXNVALS)
            msg = [
                f"{self.nvals:4d} CO2 data points read from file.",
                message_path(self.table.path),
            ]
            if self.nvals < MAXNVALS:
                info("CO2VAL", msg)
            else:
                warning("CO2VAL", [*msg, "Remaining data will be ignored."])
        co2 = self.table.values[0] if self.nvals else 0.0
        index = bisect_right(self.table.dates, yrsim, 0, self.nvals)
        if index > 0:
            co2 = self.table.values[index - 1]
        if co2 < 1.0:
            co2 = self.co2bas
        self.co2bas = co2
        return co2

    def rate(self, yrdoy: int, dco2: float) -> float:
        """Return the concentration of a day. ``dco2`` is that of the day's weather record."""
        co2 = self.co2bas
        if self.ico2 == "M" and self.nvals > 0:
            # The table changes the concentration on the dates of its records.
            index = bisect_right(self.table.dates, yrdoy, 0, self.nvals)
            if index > 0 and self.table.dates[index - 1] == yrdoy:
                co2 = self.table.values[index - 1]
                if co2 < 1.0:
                    co2 = self.co2bas
        elif self.ico2 == "W" and dco2 > 1.0:
            co2 = dco2
        self.co2bas = co2
        return co2
