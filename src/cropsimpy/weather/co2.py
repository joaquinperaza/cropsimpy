"""Atmospheric CO2 concentration by date.

DSSAT-CSM ships a table of the monthly mean CO2 measured at Mauna Loa (``CO2048.WDA``), which
cropsimpy includes as package data. The concentration on a given day is that of the latest
record on or before that day.

Fortran source: ``Weather/CO2VAL.for``.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from os import PathLike
from pathlib import Path
from typing import Self

DEFAULT_CO2 = 380.0


@dataclass
class Co2Table:
    """CO2 records in date order: ``dates`` are ``YRDOY`` integers, ``values`` are in vpm."""

    base: float = DEFAULT_CO2  # Used when a fixed, default concentration is asked for.
    dates: list[int] = field(default_factory=list)
    values: list[float] = field(default_factory=list)

    @classmethod
    def from_wda(cls, path: str | PathLike[str]) -> Self:
        """Read a DSSAT CO2 file."""
        table = cls()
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
