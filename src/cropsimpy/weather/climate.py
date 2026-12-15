"""The climate of a weather station: what DSSAT-CSM generates daily weather from.

A climate file (``.CLI``) holds the monthly means of a station and the parameters of the WGEN
weather generator. DSSAT-CSM reads it when the simulation controls ask for generated weather
(``WTHER = W``: the WGEN parameters; ``WTHER = S``: the monthly means, from which SIMMETEO
derives the parameters). A `Climate` holds what the file holds: the station, its monthly means
(`ClimateMonth`) and its WGEN parameters (`WgenMonth`). Field names are the DSSAT header codes
in lowercase and a value that is missing in the file (``-99``) is ``None``.

The file format is handled by `cropsimpy.io.cli`; the generator is
`cropsimpy.weather.wgen`.
"""

from dataclasses import dataclass, field
from os import PathLike

from cropsimpy.io.serialization import JsonMixin


@dataclass
class ClimateMonth(JsonMixin):
    """The means of one month (section ``*MONTHLY AVERAGES``), read by SIMMETEO."""

    mth: int  # month, 1 to 12
    samn: float | None = None  # mean daily solar radiation, MJ m-2 d-1
    xamn: float | None = None  # mean daily maximum temperature, deg C
    namn: float | None = None  # mean daily minimum temperature, deg C
    rtot: float | None = None  # mean rain of the month, mm
    rnum: float | None = None  # mean number of days with rain
    shmn: float | None = None  # mean daily sunshine, h
    amth: float | None = None  # Angstrom coefficient a of the month
    bmth: float | None = None  # Angstrom coefficient b of the month


@dataclass
class WgenMonth(JsonMixin):
    """The WGEN parameters of one month (section ``*WGEN PARAMETERS``)."""

    mth: int  # month, 1 to 12
    sdmn: float | None = None  # mean solar radiation of dry days, MJ m-2 d-1
    sdsd: float | None = None  # its standard deviation, MJ m-2 d-1
    swmn: float | None = None  # mean solar radiation of wet days, MJ m-2 d-1
    swsd: float | None = None  # its standard deviation, MJ m-2 d-1
    xdmn: float | None = None  # mean maximum temperature of dry days, deg C
    xdsd: float | None = None  # its standard deviation, deg C
    xwmn: float | None = None  # mean maximum temperature of wet days, deg C
    xwsd: float | None = None  # its standard deviation, deg C
    namn: float | None = None  # mean minimum temperature, deg C
    nasd: float | None = None  # its standard deviation, deg C
    alpha: float | None = None  # shape of the gamma distribution of the daily rain
    rtot: float | None = None  # mean rain of the month, mm
    pdw: float | None = None  # probability of a wet day after a dry day
    rnum: float | None = None  # mean number of days with rain


@dataclass
class Climate(JsonMixin):
    """The climate of a weather station, as a DSSAT climate file (``.CLI``) holds it.

    DSSAT-CSM generates the weather of a season from it when the simulation option ``WTHER``
    is ``W`` (the WGEN parameters) or ``S`` (the monthly means). Pass it to
    `cropsimpy.core.simulation.simulate` as ``climate``.

    Examples:
        Read the climate of Gainesville, Florida, and look at its months.

        ```python
        from cropsimpy.weather import Climate

        climate = Climate.from_cli("UFGA.CLI")
        print(climate.insi, climate.lat, climate.long, climate.tav, climate.amp)
        for month in climate.monthly:
            print(month.mth, month.samn, month.xamn, month.namn, month.rtot, month.rnum)
        ```
    """

    insi: str  # station code
    lat: float  # latitude, degrees (north is positive)
    long: float  # longitude, degrees (east is positive)
    elev: float | None = None  # elevation, m
    tav: float | None = None  # average annual temperature, deg C
    amp: float | None = None  # amplitude of the annual temperature cycle, deg C
    sray: float | None = None  # mean daily solar radiation of the year, MJ m-2 d-1
    tmxy: float | None = None  # mean daily maximum temperature of the year, deg C
    tmny: float | None = None  # mean daily minimum temperature of the year, deg C
    raiy: float | None = None  # mean rain of the year, mm
    start: int | None = None  # first year of the daily data summarized
    durn: int | None = None  # years of daily data summarized
    anga: float | None = None  # Angstrom coefficient a
    angb: float | None = None  # Angstrom coefficient b
    refht: float | None = None  # height of the temperature measurements, m
    wndht: float | None = None  # height of the wind measurements, m
    source: str = ""  # where the values come from (header SOURCE)
    gsst: int | None = None  # first day of the growing season
    gsdu: int | None = None  # length of the growing season, days
    title: str = ""  # text of the title line, after "*CLIMATE :"
    monthly: list[ClimateMonth] = field(default_factory=list)  # *MONTHLY AVERAGES
    wgen: list[WgenMonth] = field(default_factory=list)  # *WGEN PARAMETERS
    other: str = ""  # sections that DSSAT-CSM does not read (range checks, counts), as text

    @classmethod
    def from_cli(cls, path: str | PathLike[str]) -> "Climate":
        """Read a climate file (``.CLI``)."""
        from cropsimpy.io.cli import read_cli  # not at the top: that module imports this one

        return read_cli(path)

    def to_cli(self, path: str | PathLike[str] | None = None) -> str:
        """Return the climate as the text of a ``.CLI`` file, and write it to ``path`` if given."""
        from cropsimpy.io.cli import write_cli

        return write_cli(self, path)
