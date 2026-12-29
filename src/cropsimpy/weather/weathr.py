"""The weather of a day as the other modules receive it (DSSAT-CSM ``WEATHR``).

The weather of each day comes from a weather file or from a weather generator, as the
simulation option ``WTHER`` asks:

- ``M`` (measured) and ``G`` (generated beforehand, a ``.WTG`` file) read the daily records of a
  weather file: a `Weather`. DSSAT-CSM reads both kinds of file the same way (``IPWTH``); only
  the names of the files and the folders it looks in differ.
- ``W`` and ``S`` generate the weather of each day as the season goes, from the climate of the
  station (a `Climate`, read from a ``.CLI`` file): with the WGEN parameters of the climate
  (``W``) or with the parameters that SIMMETEO derives from its monthly means (``S``). See
  `cropsimpy.weather.wgen`.

Any other value stops DSSAT-CSM (``CALL ERROR(ERRKEY,1,...)``): cropsimpy raises ``ValueError``.

In the yield forecast mode (run mode ``Y``) every method also reads the observed weather of the
forecast year, from a weather file, up to the forecast date; after it the weather of each
member comes from the year of the ensemble, by the method of the simulation controls: the same
weather file or the file of that year (``M``), the weather generated beforehand for that year
(``G``, a series of its own), or the generator (``W``, ``S``). See
`cropsimpy.weather.forecast`.

From the daily values, and from the latitude, DSSAT-CSM derives the variables its modules ask
for: the day length, the mean temperature of the 24 hours and of the daylight hours (from an
hourly temperature curve), the cloudiness, and defaults for what the station did not measure
(wind, dew point, photosynthetically active radiation).

The module writes DSSAT-CSM's warnings and notes about the weather (`cropsimpy.core.messages`),
with the file and the line of a record (see `cropsimpy.weather.ipwth`).

The routines are translated literally. Variable names are the Fortran names in lowercase, and
the constants, including the truncated value of pi, are those of the Fortran code.

Fortran source: ``Weather/weathr.for`` (``WEATHR``), ``Weather/HMET.for`` (``HMET``, ``HANG``,
``HTEMP``, ``HRAD``, ``VPSAT``, ``VPSLOP``, ``CALC_TDEW``), ``Weather/SOLAR.for`` (``DAYLEN``,
``SOLAR``) and ``Weather/IPWTH_alt.for`` (``IPWTH``: the station header and its defaults, the
choice of the record used to initialize a season, the daily records and their checks, and
their branches of the forecast mode).
"""

import os
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from math import asin, cos, exp, log, sin, sqrt, tan

from cropsimpy.core.control import Control
from cropsimpy.core.dates import from_yrdoy, incyd_run, start_date, to_yrdoy, yr_doy
from cropsimpy.core.fortran import single
from cropsimpy.core.messages import warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops.codes import CRGRO_CROPS
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.co2 import Co2Val
from cropsimpy.weather.forecast import Forecast, incdat, last_date
from cropsimpy.weather.ipwth import (
    ERRKEY,
    check_weather_headers,
    daily_weather_check,
    station_defaults,
    weather_error,
    weathr_defaults,
)
from cropsimpy.weather.ipwth import makefilew as _makefilew_note
from cropsimpy.weather.solar import twilight
from cropsimpy.weather.weather import Weather, WeatherDay, WeatherSource
from cropsimpy.weather.wgen import Wgen
from cropsimpy.weather.wthmod import WthMod

PI = 3.14159
MAXRECORDS = 10000  # Records that IPWTH reads from a weather file at a time (``MaxRecords``)
RAD = PI / 180.0
RAD_WEATHR = 3.14159265 / 180.0  # WEATHR takes RAD from ModuleDefs, where PI = 3.14159265
TS = 24  # Time steps per day of the hourly curves
# HANG uses the same hour angles on every simulated day.
_HOURS = tuple(
    (h, hs, cos(angle))
    for h in range(1, TS + 1)
    for hs in (float(h) * (24.0 / TS),)
    for angle in ((hs - 12.0) * PI / 12.0,)
)


@dataclass
class WeatherVars:
    """The weather of one day (DSSAT-CSM's ``WeatherType``). -99 means "not measured"."""

    yrdoy: int = 0
    rain: float = 0.0  # Precipitation, mm
    srad: float = 0.0  # Solar radiation, MJ m-2 d-1
    tmax: float = 0.0  # deg C
    tmin: float = 0.0  # deg C
    par: float = -99.0  # Photosynthetically active radiation, mol m-2 d-1
    tdew: float = -99.0  # Dew point, deg C
    windsp: float = -99.0  # Wind run at 2 m, km/d
    windrun: float = -99.0  # Wind run at the height of the measurements, km/d
    rhum: float = -99.0  # Relative humidity, %
    vapr: float = -99.0  # Vapor pressure, kPa
    co2: float = 0.0  # vpm
    dco2: float = -99.0  # CO2 of the day in the weather file, vpm
    ozon7: float = -99.0  # Mean ozone concentration from 9:00 to 16:00, ppb
    # What NWheat reports (WH_GROSUB): they keep the values of its last day of growth through
    # the runs that follow, of any crop model, until an NWheat crop grows again.
    vpdf: float = 0.0  # Vapor pressure deficit factor
    vpd_transp: float = 0.0  # Vapor pressure deficit of transpiration, kPa
    dayl: float = 0.0  # Day length from sunrise to sunset, h
    twilen: float = 0.0  # Day length including civil twilight, h
    dec: float = 0.0  # Solar declination, degrees
    snup: float = 0.0  # Time of sunrise, h
    sndn: float = 0.0  # Time of sunset, h
    clouds: float = 0.0  # Relative cloudiness, 0-1
    isinb: float = 0.0  # Integral of sin(beta) over the day, s
    s0n: float = 0.0  # Normal extraterrestrial radiation, J m-2 s-1
    tavg: float = 0.0  # Mean temperature of the 24 hours, deg C
    tday: float = 0.0  # Mean temperature of the daylight hours, deg C
    tgroav: float = 0.0
    tgrody: float = 0.0
    ta: float = 0.0  # Daily normal temperature, deg C
    tav: float = 0.0  # Mean annual temperature, deg C
    tamp: float = 0.0  # Amplitude of the annual temperature cycle, deg C
    xlat: float = 0.0
    xlong: float = 0.0
    xelev: float = -99.0
    refht: float = 1.5  # Height of the temperature measurements, m
    windht: float = 2.0  # Height of the wind measurements, m
    notdew: bool = True  # True if the dew point was not measured
    nowind: bool = True  # True if the wind was not measured
    cpred: float = 0.0  # Precipitation since the start of the season, mm
    # Hourly values. Index 0 is not used: hour 1 ends at 1 h and hour 24 at midnight.
    azzon: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Solar azimuth, deg
    beta: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Solar elevation, deg
    amtrh: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Transmissivity
    parhr: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # PAR, umol m-2 s-1
    frdifp: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Diffuse fraction of PAR
    frdifr: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Diffuse solar fraction
    tairhr: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Temperature, deg C
    radhr: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))  # Radiation, J m-2 s-1


def daylen(doy: int, xlat: float) -> tuple[float, float, float, float]:
    """Return day length (h), declination (degrees) and the times of sunset and sunrise (h)."""
    dec = -23.45 * cos(2.0 * PI * (doy + 10.0) / 365.0)
    soc = tan(RAD * dec) * tan(RAD * xlat)
    soc = min(max(soc, -1.0), 1.0)
    dayl = 12.0 + 24.0 * asin(soc) / PI
    dayl = min(max(dayl, 0.0), 24.0)
    snup = 12.0 - dayl / 2.0
    sndn = 12.0 + dayl / 2.0
    return dayl, dec, sndn, snup


def solar(dayl: float, dec: float, srad: float, xlat: float) -> tuple[float, float, float]:
    """Return the cloudiness, the integral of sin(beta) and the solar constant."""
    amtrcs = 0.77
    sc = 1368.0
    ssin = sin(RAD * dec) * sin(RAD * xlat)
    ccos = cos(RAD * dec) * cos(RAD * xlat)
    soc = ssin / ccos
    soc = min(max(soc, -1.0), 1.0)
    dsinb = 3600.0 * (dayl * ssin + 24.0 / PI * ccos * sqrt(1.0 - soc**2))
    s0n = sc
    s0d = s0n * dsinb
    sclear = amtrcs * s0d * 1.0e-6
    clouds = min(max(1.0 - srad / sclear, 0.0), 1.0) if sclear > 0 else 0.0
    isinb = 3600.0 * (
        dayl * (ssin + 0.4 * (ssin**2 + 0.5 * ccos**2))
        + 24.0 / PI * ccos * (1.0 + 1.5 * 0.4 * ssin) * sqrt(1.0 - soc**2)
    )
    return clouds, isinb, s0n


def hang(dec: float, hs: float, xlat: float) -> tuple[float, float]:
    """Return the azimuth and the elevation of the sun (degrees) at hour ``hs``."""
    # Sines and cosines and their products.
    ssin = sin(RAD * dec) * sin(RAD * xlat)
    ccos = cos(RAD * dec) * cos(RAD * xlat)
    hangl = (hs - 12.0) * PI / 12.0

    # Solar elevation and azimuth.
    betas = min(max(ssin + ccos * cos(hangl), -1.0), 1.0)
    beta = asin(betas)
    sinas = cos(RAD * dec) * sin(hangl) / cos(beta)
    sinas = min(max(sinas, -1.0), 1.0)
    azzon = asin(sinas)
    azzon = azzon / RAD
    beta = beta / RAD

    if beta > 1.0e-4:
        beta = max(beta, 1.0)
    return azzon, beta


def hrad(beta: float, hs: float, isinb: float, sndn: float, snup: float, srad: float) -> float:
    """Return the solar radiation (J m-2 s-1) at hour ``hs``, from the elevation of the sun."""
    if hs > snup and hs < sndn:
        sinb = sin(RAD * beta)
        return sinb * (1.0 + 0.4 * sinb) * srad * 1.0e6 / isinb
    return 0.0


def fracd(
    beta: float, clouds: float, hs: float, radhr: float, s0n: float, sndn: float, snup: float
) -> tuple[float, float]:
    """Diffuse fractions of photon flux and solar radiation (``FRACD``, Spitters 1986)."""
    if not snup < hs < sndn:
        return 1.0, 1.0
    sinb = sin(RAD * beta)
    cosb = cos(RAD * beta)
    cos90b = cos(RAD * (90.0 - beta))
    s0 = s0n * sinb
    amtrh = radhr / s0
    if amtrh < 5.0:
        frdfh = min(0.156 + 0.86 / (1.0 + exp(11.1 * (amtrh - 0.53))), 1.0)
    else:
        frdfh = 0.156
    sdf = radhr * frdfh
    # Circumsolar diffuse radiation acts as direct radiation.
    corr = (1.0 - clouds) * cos90b**2 * cosb**3
    sdf = sdf / (1.0 + corr)
    frdifr = sdf / radhr if radhr > 0.0 else 0.0
    frdifp = (1.0 + 0.3 * (1.0 - clouds)) * frdifr
    return min(max(frdifp, 0.0), 1.0), min(max(frdifr, 0.0), 1.0)


def hpar(hs: float, par: float, radhr: float, sndn: float, snup: float, srad: float) -> float:
    """Hourly PAR, umol per square metre per second (``HPAR``)."""
    if not snup < hs < sndn:
        return 0.0
    if par > 1.0e-4:
        return radhr * par / srad
    # HPAR estimates PAR from radiation before HMET assigns a missing daily PAR.
    parfac = (0.43 + 0.12 * exp(-srad / 2.8)) * 4.6
    return radhr * parfac


def htemp(dayl: float, hs: float, sndn: float, snup: float, tmax: float, tmin: float) -> float:
    """Return the air temperature at hour ``hs`` (Parton and Logan's curve)."""
    a = 2.0
    b = 2.2
    c = 1.0
    # Minimum at sunrise + c, maximum a hours after solar noon.
    min_ = snup + c
    max_ = min_ + dayl / 2.0 + a
    t = 0.5 * PI * (sndn - min_) / (max_ - min_)
    tsndn = tmin + (tmax - tmin) * sin(t)
    tmini = (tmin - tsndn * exp(-b)) / (1.0 - exp(-b))
    hdecay = 24.0 + c - dayl
    if hs >= snup + c and hs <= sndn:
        # Daytime: a sine curve.
        t = 0.5 * PI * (hs - min_) / (max_ - min_)
        return tmin + (tmax - tmin) * sin(t)
    # Nighttime: an exponential decay from the temperature at sunset.
    if hs < snup + c:
        t = 24.0 + hs - sndn
    elif hs > sndn:
        t = hs - sndn
    arg = -b * t / hdecay
    return tmini + (tsndn - tmini) * exp(arg)


@lru_cache(maxsize=512)
def _hourly_weather(
    dayl: float,
    dec: float,
    xlat: float,
    sndn: float,
    snup: float,
    tmax: float,
    tmin: float,
    isinb: float,
    srad: float,
) -> tuple[tuple[float, ...], tuple[float, ...], float, float]:
    """HMET, HTEMP and HRAD for one day in the default arithmetic.

    Treatments often share weather. Cache only immutable hourly curves, keyed
    by every input after weather adjustments. Keep the cache bounded even for
    long sequences and large parameter sweeps.
    """
    ssin = sin(RAD * dec) * sin(RAD * xlat)  # HANG
    ccos = cos(RAD * dec) * cos(RAD * xlat)
    a, b, c = 2.0, 2.2, 1.0  # HTEMP
    min_ = snup + c
    max_ = min_ + dayl / 2.0 + a
    t = 0.5 * PI * (sndn - min_) / (max_ - min_)
    tsndn = tmin + (tmax - tmin) * sin(t)
    tmini = (tmin - tsndn * exp(-b)) / (1.0 - exp(-b))
    hdecay = 24.0 + c - dayl
    tairhrs = [0.0] * (TS + 1)
    radhrs = [0.0] * (TS + 1)
    tavg = 0.0
    tday = 0.0
    nday = 0
    for h, hs, cos_hour in _HOURS:
        # HANG supplies HRAD during daylight.
        daylight = snup < hs < sndn
        if daylight:
            betas = min(max(ssin + ccos * cos_hour, -1.0), 1.0)
            elevation = asin(betas)
            beta = elevation / RAD
            if beta > 1.0e-4:
                beta = max(beta, 1.0)
        # HTEMP: the air temperature
        if hs >= snup + c and hs <= sndn:
            tairhr = tmin + (tmax - tmin) * sin(0.5 * PI * (hs - min_) / (max_ - min_))
        else:
            if hs < snup + c:
                t = 24.0 + hs - sndn
            elif hs > sndn:
                t = hs - sndn
            tairhr = tmini + (tsndn - tmini) * exp(-b * t / hdecay)
        tairhrs[h] = tairhr
        # HRAD: the solar radiation
        if daylight:
            sinb = sin(RAD * beta)
            radhrs[h] = sinb * (1.0 + 0.4 * sinb) * srad * 1.0e6 / isinb
        else:
            radhrs[h] = 0.0
        tavg += tairhr
        if h >= snup and h <= sndn:
            tday += tairhr
            nday += 1
    # HMET divides by nday without checking it: a day without a daylight hour stops DSSAT.
    return tuple(tairhrs), tuple(radhrs), tavg / float(TS), tday / float(nday)


def vpsat(t: float) -> float:
    """Return the saturated vapor pressure of air (Pa) at a temperature (deg C)."""
    return 610.78 * exp(17.269 * t / (t + 237.30))


def vpslop(t: float) -> float:
    """Return the slope of the saturated vapor pressure curve (Pa/K) at a temperature."""
    return 18.0 * (2501.0 - 2.373 * t) * vpsat(t) / (8.314 * (t + 273.0) ** 2)


def calc_tdew(tmin: float, rhum: float) -> float:
    """Return the dew point (deg C) from the minimum temperature and the relative humidity."""
    a = 0.61078
    b = 17.269
    c = 237.3
    es = a * exp(b * tmin / (tmin + c))
    ea = rhum / 100.0 * es
    ratio = log(ea / a)
    return c * ratio / (b - ratio)


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


def _station_values(weather: Weather, source: WeatherSource | None) -> dict[str, float | None]:
    """Return the station header of one of the files of a series.

    The series has the header of its first file (`Weather.from_wth`). A file read after it has
    its own, except for the values that were changed in the series after it was read, which hold
    for all the files.
    """
    names = ("lat", "long", "elev", "tav", "amp", "refht", "wndht", "cco2")
    values = {name: getattr(weather, name) for name in names}
    own = source.__dict__.get("_station") if source is not None else None
    first = weather.sources[0].__dict__.get("_station") if weather.sources else None
    if own is not None and first is not None and own is not first:
        for name, value in values.items():
            if value == first.get(name):
                values[name] = own.get(name)
    return values


class _File:
    """A weather file of a series, as ``IpWRec`` reads it: its records in the order of its lines.

    ``source`` is ``None`` for records that were not read from a file: a series built in Python,
    or the records added to one (one file up to each date of ``Weather.ends``).
    """

    __slots__ = ("dates", "records", "source")

    def __init__(self, source: WeatherSource | None) -> None:
        self.source = source
        self.records: list[WeatherDay] = []
        self.dates: list[int] = []  # YRDOY of each record

    @property
    def name(self) -> str:
        """The name of the file as IPWTH compares it (``WFile``), or nothing."""
        return os.path.basename(self.source.path).upper() if self.source is not None else ""


METHODS = ("M", "G", "S", "W")  # WTHER: daily weather read (M, G) or generated (S, W)


def check_method(mewth: str) -> None:
    """Stop with a method that the input module does not know, in capitals (``MAKEFILEW``)."""
    if mewth not in METHODS:  # CALL ERROR (ERRKEY,16,FILEX,LINEXP)
        raise ValueError(
            f"simulation option WTHER must be M, G, S or W, not {mewth!r}: DSSAT-CSM stops"
        )


def unnamed_file(weather: Weather | None, station: str, mewth: str) -> str | None:
    """Return the weather file that a run without a date of start looks for in vain, if it does.

    The input module names the file after the year of the start (``IPEXP``). That of -99 is zero,
    from which it takes 1900: the number does not fit in the two columns, and the name gets two
    asterisks (``TXBD**01.WTH``). A station of eight characters names its file alone, and one of
    four may have a file of several years (``TXBD.WTH``). A series that was not read from files
    is taken for files of a year. None for a climate.
    """
    sources = [x for x in (weather.sources if weather is not None else ()) if x is not None]
    station = station.strip().upper()
    if mewth not in ("M", "G") or len(station) > 4:
        return None
    if f"{station}.WTH" in {os.path.basename(x.path).upper() for x in sources}:
        return None
    suffix = ".WTG" if mewth == "G" else ".WTH"
    folder = os.path.dirname(sources[0].path) if sources else ""
    return os.path.join(folder, f"{station:4}**01{suffix}")


def makefilew(
    weather: Weather | None,
    climate: Climate | None,
    mewth: str | None,
    start: date,
    lastfilew: str | None = None,
    station: str | None = None,
) -> str:
    """Write the note of the input module on the dates of the weather file (``MAKEFILEW``).

    The input module looks at the weather file of the start of the simulation (a climate file
    with ``S`` and ``W``) before the run starts: unless it has a ``$WEATHER`` title and dates
    of seven digits, it notes that the dates have five digits (`cropsimpy.weather.ipwth`). A
    series that was not read from a file is taken as one with dates of five digits.
    Return the file name that MAKEFILEW saves between runs, independently of IPWTH.
    """
    filew, y4k, _ = _input_file(weather, climate, mewth, start, station)
    if (mewth or " ").upper() in METHODS and filew != lastfilew:
        _makefilew_note(y4k)
    return filew


def first_weather_date(
    weather: Weather | None,
    climate: Climate | None,
    mewth: str | None,
    start: date,
    station: str | None = None,
) -> int:
    """Return the first date that the input module finds in the weather file of the run.

    ``MAKEFILEW`` reads it (``FirstWeatherDate``) from the file that `makefilew` looks at, when
    that file has a ``$WEATHER`` title and dates of seven digits; otherwise, and with a climate
    file or a series that was not read from a file, there is none (-99). ``Y4K_DOY`` takes the
    century of the dates of the experiment from it (`cropsimpy.core.dates.y4k_doy`).
    """
    return _input_file(weather, climate, mewth, start, station)[2]


def _input_file(
    weather: Weather | None,
    climate: Climate | None,
    mewth: str | None,
    start: date,
    station: str | None,
) -> tuple[str, bool, int]:
    """Return the weather file that MAKEFILEW names, whether its dates have seven digits and
    the first of them (-99 if they have five)."""
    mewth = (mewth or " ").upper()
    y4k = False
    first_date = -99
    filew = ""
    if mewth in ("M", "G") and weather is not None:
        filew = weather.insi + (".WTH" if mewth == "M" else ".WTG")
        if weather.sources:
            first = next((day for day in weather.days if day.date >= start), None)
            source = Weather.source_of(first)[0] if first else weather.sources[-1]
            # MAKEFILEW checks an explicit eight-character WSTA in FileX.
            # IPWTH can subsequently read the following year's measured data.
            if station and len(station.strip()) == 8:
                requested = station.strip().upper() + (".WTH" if mewth == "M" else ".WTG")
                source = next(
                    (
                        item
                        for item in weather.sources
                        if os.path.basename(item.path).upper() == requested
                    ),
                    source,
                )
            if source is not None:
                filew = os.path.basename(source.path)
                y4k = source.y4k
                first_date = source.first_date if y4k else -99
    elif mewth in ("S", "W") and climate is not None:
        filew = os.path.basename(getattr(climate, "_path", "")) or climate.insi + ".CLI"
    return filew, y4k, first_date


class Weathr:
    """The weather module: one call per phase, as the driver of DSSAT-CSM makes them.

    Creating it is the ``RUNINIT`` phase; `seasinit` and `rate` are the ``SEASINIT`` and
    ``RATE`` phases, and `daily_output` gives the line of ``Weather.OUT`` of a day (``OUTPUT``).

    The module keeps its state from one season to the next, as the Fortran does: the seeds and
    the state of the weather generator, the weather file read last, and the variables that a
    method does not set. A seasonal run calls `seasinit` on the same object at the start of
    each season; a run of a sequence after the first calls `runinit` on it, which keeps the
    method of the first run. The run, the season and the run mode are those of ``control``
    (`cropsimpy.core.control.Control`), which the driver keeps up to date.

    Examples:
        Generate the weather of a maize season at Gainesville, Florida, from the climate of the
        station (`UFGA.CLI`, in the climate folder of DSSAT's data), and compare it with the
        weather measured in 1982.

        ```python
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Climate, Weather

        method = "W"  # W: the WGEN parameters of the climate; S: SIMMETEO, from its means

        cultivar = Cultivar.from_cul("MZCER048.CUL", "IB0035")
        inputs = dict(
            soil=Soil.from_sol("MZ.SOL", "IBMZ910014"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("MZCER048.ECO", cultivar.eco),
            species=Species.from_spe("MZCER048.SPE"),
        )
        measured = simulate(
            Experiment.from_filex("UFGA8201.MZX"), 1,
            weather=Weather.from_wth("UFGA8201.WTH"), **inputs,
        )
        experiment = Experiment.from_filex("UFGA8201.MZX")
        experiment.simulation_control(1).methods.wther = method
        generated = simulate(
            experiment, 1, climate=Climate.from_cli("UFGA.CLI"), **inputs,
        )
        for name, result in (("measured", measured), ("generated", generated)):
            rain = result.weather[-1]["CPRED"]
            print(f"{name:10} rain {rain:6.1f} mm, grain yield {result.summary['HWAM']:6.0f} kg/ha")
        ```
    """

    def __init__(
        self,
        weather: Weather | None,
        wthmod: WthMod | None = None,
        co2val: Co2Val | None = None,
        *,
        climate: Climate | None = None,
        mewth: str | None = "M",
        rseed1: int = 2150,
        control: Control | None = None,
        generated: Weather | None = None,
        real: bool = False,
    ) -> None:
        """Set up the module (the ``RUNINIT`` phase of the first run).

        ``weather`` is the daily weather of methods ``M`` and ``G``, ``climate`` the climate of
        methods ``S`` and ``W``; ``mewth`` is the method (``WTHER`` of the simulation controls)
        and ``rseed1`` the seed of the generator (``RSEED``). ``wthmod`` holds the
        environmental modifications of the run and ``co2val`` its source of the CO2
        concentration (the table of measurements by default).

        In the forecast mode (run mode ``Y`` of ``control``) ``weather`` is the observed weather
        of the forecast year with every method, which with ``M`` also holds the years of the
        ensemble; ``generated`` holds the weather generated beforehand (``.WTG``) of the years
        of the ensemble, for ``G``.
        """
        self.control = control if control is not None else Control()
        self._real = real
        # The variables of WEATHR that a method does not set keep the value of a program that
        # starts: zero, as the static memory of the Fortran. With generated weather the dew
        # point, the wind, the vapor pressure, the ozone and the elevation are never set.
        self.vars = v = WeatherVars()
        v.par = v.tdew = v.windsp = v.rhum = v.vapr = v.dco2 = v.ozon7 = v.xelev = 0.0
        self.rseed = [0, 0, 0, 0, 0]  # RSEED(4): the seeds of the generator (index 0 unused)
        self.wgen = Wgen()
        self.yrend = -99  # A day whose weather has errors or no record: it ends the season
        self.lastfilew: object = None  # The file read last (LastFileW)
        self.current: WeatherSource | None = None  # The file of the records being read
        self.fileww = ""  # Its path, as the messages give it (FILEWW)
        self.initial_station = ""  # The station of the field, which names the file (WSTA)
        # The year of SDATE, in a run that starts on an earlier date of the initial conditions
        self.renamed: int | None = None
        # The run starts on a date that the experiment does not give, and the file that the input
        # module then looks for in vain (`unnamed_file`)
        self.undated = False
        self.unnamed: str | None = None
        self.unread = False  # IPWTH returned without a file for the season
        # Whether WEATHR set the weather of the start of the season, or it returned before
        # (`seasinit`). A season that has not begun is one that will, for its list of files.
        self.started = True
        self.co2_header: float | None = None  # The CO2 that CO2VAL writes in the header of the run
        self._first_file: _File | None = None  # The file of the first season (FILEW)
        self.nyear = 1  # The years of the file of the season (NYEAR)
        self.wsta = ""  # The name of the weather file read last, without its extension (WSTA)
        self.recnum = 0  # Line of the last record looked at (RecNum)
        self.lastrec = -1  # Position of the last record used (LastRec): -1 if none
        self.yrdoywy = 0  # The day before (YRDOYWY)
        self._printed: dict[str, float] | None = None  # WEATHR's own values, when they differ
        self.cco2 = 0.0  # CO2 of the station header, vpm
        self.xlat_wgen = 0.0  # The latitude of the climate, as WGEN's REAL
        self._saved = (v.srad, v.tmax, v.tmin, v.rain, v.tdew, v.windsp, v.par, v.rhum, v.vapr,
                       v.dco2, v.ozon7)  # fmt: skip
        # The weather that OPSTRESS keeps, of the last day before this season, and whether a day
        # of this one has given it another (`last_weather`)
        self._stress = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        self._rated = False
        # WEATHR's own mean growth temperature (TGROAV), when a crop gives another (`output`)
        self._tgroav = 0.0
        self._tgrody = 0.0
        self.mewth = "M"
        self.rseed1 = 2150
        self.weather: Weather | None = None
        self.climate: Climate | None = None
        # The forecast mode (run mode Y)
        self.generated: Weather | None = None  # The weather generated beforehand (FILEWG)
        self.series: Weather | None = None  # The series that IPWTH reads (weather, generated)
        self.forecast: Forecast | None = None  # The module Forecast, in the run mode Y
        self.fyrdoy = 0  # The day of the ensemble year whose weather the day takes (FYRDOY)
        self.fyrsim = 0  # The start of the simulation in the ensemble year (FYRSIM)
        self.wyear = 0  # The year of the weather of the season (WYEAR)
        # The first and last dates that IPWTH read last (FirstWeatherDay, LastWeatherDay)
        self._span = (0, 0)
        self._filew = ""  # The name of the observed weather file of the forecast (FILEW)
        self.observed: WeatherSource | None = None  # That file
        # Whether the input module found a first date of seven digits (FirstWeatherDate): IpWRec
        # reads the dates of every weather file with seven digits then, and with five otherwise.
        # None: as many as each file has.
        self.y4k: bool | None = None
        # The headers of the daily records of the file whose header IPWTH read last (COL)
        self._headers: list[tuple[str, int, int]] | None = None
        self._wfpass = 0  # The batches read since the scan of the forecast (WFPASS)
        self._century = -99  # The century of the first record of the forecast (CenturyWRecord)
        self._long = False  # The file has more than MaxRecords records (LongFile)
        # What IpWRec has read of the file that IPWTH opened last: up to MaxRecords records with
        # their dates (YRDOY_A), and the positions in the file of the first of them and of the
        # record that follows them.
        self._file: _File | None = None
        self._records: list[WeatherDay] = []
        self._dates: list[int] = []
        self._start = self._next = 0
        # The lines read from that file (LINWTH), and those read before it was rewound.
        self._linwth = self._rewound = 0
        self.runinit(weather, climate, mewth, rseed1, wthmod, co2val, generated)

    def runinit(
        self,
        weather: Weather | None,
        climate: Climate | None,
        mewth: str | None,
        rseed1: int,
        wthmod: WthMod | None = None,
        co2val: Co2Val | None = None,
        generated: Weather | None = None,
    ) -> None:
        """Start a run (the ``RUNINIT`` phase).

        The method, the seed and the weather or the climate are those of the run, except in the
        runs of a sequence after the first, which keep those of the first run (``IPWTH``).
        A method other than ``M``, ``G``, ``S`` or ``W``, or a method without its input, stops
        DSSAT-CSM: ``ValueError``. ``wthmod`` is read every run; ``co2val`` replaces the source of
        the CO2 concentration only if it is given. In the forecast mode every method needs the
        observed weather (``weather``), and ``G`` the weather generated beforehand for the years
        of the ensemble (``generated``).
        """
        control = self.control
        self.co2_header = None
        if control.rnmode not in ("F", "Q") or control.run == 1:
            # MAKEFILEW reads WTHER before IPSIM changes it to capitals, and stops with any other
            self.mewth = mewth or " "
            self.rseed1 = rseed1
            self.weather = weather
            self.climate = climate
            self.generated = generated
        self.series = self.weather
        mewth = self.mewth
        check_method(mewth)
        if control.rnmode == "Y":
            if self.forecast is None:
                self.forecast = Forecast()
            if self.weather is None:
                # IPEXP: the forecast reads the observed weather with every method (FILEW).
                raise ValueError(
                    "the forecast mode reads the observed weather of the forecast year from a "
                    "file with every weather method: give it as `weather`"
                )
            if mewth == "G" and self.generated is None:
                raise ValueError(
                    "the simulation controls take the weather of the ensemble from weather "
                    "generated beforehand (WTHER = G): give it as `generated`"
                )
        if mewth in ("M", "G") and self.weather is None:
            kind = "measured" if mewth == "M" else "generated (.WTG)"
            raise ValueError(
                f"the simulation controls read the daily weather from a file (WTHER = {mewth}, "
                f"{kind}): give it as `weather`"
            )
        if mewth in ("S", "W") and self.climate is None:
            kind = "WGEN" if mewth == "W" else "SIMMETEO"
            raise ValueError(
                f"the simulation controls generate the daily weather ({kind}, WTHER = {mewth}): "
                "give the climate of the station (.CLI) as `climate`"
            )
        self.wthmod = wthmod
        if co2val is not None or "co2val" not in self.__dict__:
            # CO2VAL keeps the table it has read for the program: a run that gives no source
            # of the CO2 keeps the one of the run before.
            previous = self.__dict__.get("co2val")
            self.co2val = co2val if co2val is not None else Co2Val("M")
            if (
                previous is not None
                and previous.nvals > 0
                and previous.table.path == self.co2val.table.path
            ):
                # It reads the table once in a program (NVals is SAVEd): no note again.
                self.co2val.nvals = previous.nvals

    # ------------------------------------------------------------------------------------------
    # SEASINIT

    def seasinit(self, start: date) -> WeatherVars:
        """Set the weather that initializes the season (the ``SEASINIT`` phase).

        With daily weather read from a file, the day of the year is that of the start of the
        simulation, but the record is that of the day before, unless the series begins on the
        start date (see `_ipwth_seasinit`). With generated weather it is the weather that the
        generator gives for the start date: the generator then gives that date again on the
        first day.
        """
        control = self.control
        v = self.vars
        self._stress, self._rated = self.last_weather(), False
        v.cpred = 0.0
        self.yrend = -99
        self.started = False
        self._printed = None
        yrsim = to_yrdoy(start)
        yrdoy = control.yrdoy if control.yrdoy > 0 else yrsim
        self.wyear = yr_doy(yrsim)[0]
        mewth = self.mewth
        forecast = self.forecast if control.rnmode == "Y" else None
        if forecast is not None:
            if self.renamed is not None and (misnamed := self._misnamed_file(control)):
                # FCAST_ScanWeathData looks for the file with every weather method: it aborts.
                weather_error(control, 30, misnamed[0], 0, self.yrdoywy)
            # Forecast mode - read in-season weather and store in memory; the weather of the
            # member is that of the year of the ensemble (CONTROL2).
            self.fyrdoy, self.fyrsim = forecast.store(self, control)
            self.wyear = yr_doy(self.fyrsim)[0]
        if mewth in ("M", "G"):
            if forecast is not None:
                control2 = replace(control, yrdoy=self.fyrdoy, yrsim=self.fyrsim)
                self.ipwth_forecast(control2, "WEATHR", Phase.SEASINIT)
                if self.yrend == control2.yrdoy:
                    return v
            else:
                self._ipwth_seasinit(start)
                if self.yrend == yrdoy:
                    return v  # WEATHR returns before it computes the weather of the day.
        # CONTROL2 = CONTROL: at the start of a season WEATHR gives IPWTH and WGEN a copy of the
        # control variable. A weather error sets its error code in that copy (WeatherError), not
        # in the control variable of the main program, which the reports of the end read.
        control2 = replace(control)
        if mewth in ("S", "W"):
            # Set default values for REFHT and WINDHT
            v.refht = 1.5
            v.windht = 2.0
            self.cco2 = -99.0
            v.srad = -99.0
            v.tmax = -99.0
            v.tmin = -99.0
            v.rain = -99.0
            v.par = -99.0
            v.rhum = -99.0
            climate = self.climate
            filew = self._climate_name()
            self.wsta = filew[:8]  # WGEN: WSTAT = FILEW(1:8)
            v.tamp, v.tav, self.xlat_wgen, _xlong = self.wgen.seasinit(
                control2, climate, filew, mewth, control.multi, control.run, control.repno,
                control.rnmode, self.rseed1, self.rseed,
            )  # fmt: skip
            # The latitude as the other routines use it; WGEN computes with its REAL value.
            v.xlat = climate.lat
            v.xlong = climate.long
            self._generate(control2, yrdoy, yrsim, filew)

        if control.rnmode not in ("Q", "F", "N", "Y") or (control.run == 1 and control.repno == 1):
            # Substitute default values if TAV or TAMP are missing (LE, as STEMP did).
            v.tav, v.tamp = weathr_defaults(v.tav, v.tamp)

        if forecast is not None:
            # For forecast mode, retrieve initial weather data
            self.fyrdoy = forecast.retrieve(incdat(yrsim, -1), control, v)

        doy = yr_doy(yrsim)[1]
        v.yrdoy = yrsim
        v.dayl, v.dec, v.sndn, v.snup = self._daylen(doy, v.xlat)
        v.co2 = self.co2_header = self.co2val.seasinit(yrsim, self.cco2)
        if self.wthmod is not None:
            # Read again, with the dates of a seasonal run moved to the season; no change today.
            self.wthmod.seasinit(control)
        self._derive(doy)
        self.started = True
        return v

    def _climate_name(self) -> str:
        """The name of the climate file, as WGEN gives it in its messages (FILEW, no path)."""
        path = self.climate.__dict__.get("_path", "") if self.climate is not None else ""
        return os.path.basename(path)

    def _ipwth_seasinit(self, start: date) -> None:
        """Read the weather that initializes the season from the series (``IPWTH``, SEASINIT).

        The records are those of the weather file of the season (`_season_file`). If a season
        after the first needs a file of its own that the series lacks, it ends before its first
        day (``WeatherError`` 29), and what the module had read stays as it was. IPWTH keeps
        the records it has read (`_ipwrec`) from a season to the next, and from a run to the
        next. When the file of the season is not the one it opened last, it reads its station
        header (the defaults of the annual temperature, its amplitude and the heights of the
        measurements, with their warnings, and the headers of the daily records, ``INFO``) and
        its records; it goes back or forward in a file of ``MaxRecords`` records or more. The
        records of any other file stay in memory as they were read, with the dates that they
        got then.

        The weather is that of the day before the start, unless the records begin on the start
        date. When there is no such day IPWTH takes the last record it has read. A record with
        errors is replaced with the one that follows it; if that one has errors too, or there
        is none, the season ends before its first day (`yrend`).
        """
        # CONTROL2 = CONTROL: IPWTH works on a copy of the control variable (see `seasinit`).
        control = replace(self.control)
        # Don't re-initialize for sequence runs.
        if control.rnmode in ("F", "Q") and control.run > 1:
            return
        yrsim = to_yrdoy(start)
        yrdoy = control.yrdoy if control.yrdoy > 0 else yrsim
        self.unread = False
        misnamed = self._misnamed_file(control) if self.renamed is not None else None
        if self.unnamed is not None:
            misnamed = self.unnamed, 29 if control.multi > 1 else 30
        if misnamed is not None:
            self.unread = True
            path, errcode = misnamed
            if errcode == 30:
                self.wsta = os.path.basename(path)[:8]
                self._span, self._long = (self._span[0], 0), False
            self.yrend = weather_error(control, errcode, path, 0, self.yrdoywy)
            return
        file, missing = self._season_file(start, control)
        if file is None:
            self.unread = True
            self.yrend = weather_error(control, 29, missing, 0, self.yrdoywy)
            return
        if control.multi <= 1:
            self._first_file = file
        # WSTAT = WFile(1:8): the name of the file of the season
        self.wsta = _station(file.source)
        self._open_season_file(file, control, yrdoy)
        self._initial_weather(control, yrdoy, yrsim)

    def _initial_weather(self, control: Control, yrdoy: int, yrsim: int) -> None:
        """Take the record that initializes a season (the end of ``IPWTH``, ``SEASINIT``)."""
        v = self.vars
        start = start_date(yrdoy)
        # YRDOY_WY: zero, or the day before in the seasons after the first of a seasonal run
        yrdoy_wy = incyd_run(yrsim, -1) if control.multi > 1 else 0
        self.yrdoywy = incyd_run(yrsim, -1)
        if not self._records and not self._ipwrec(control, yrdoy, yrdoy_wy):
            return
        records, dates = self._records, self._dates
        if not records:
            # IPWTH takes the weather of the record 0 (SRAD_A(I) with I = NRecords)
            raise ValueError(
                f"{self.fileww or 'the weather series'}: no records are left to read at the start "
                "of the season: DSSAT-CSM stops"
            )
        # Set weather values for initialization to the day before start of simulation unless
        # first weather day == start of simulation day
        last: WeatherDay | None = None
        if dates[0] == yrdoy:
            i = 0
            self.lastrec = -1
        elif self.yrdoywy in dates:
            i = self.lastrec = dates.index(self.yrdoywy)
        else:
            # The loop of IPWTH leaves its index past the last record, which it then takes, and
            # LastRec as it was.
            i = len(records) - 1
            last = self._overrun(len(records))
        self._take(last or records[i])
        # Error checking
        v.srad, error = daily_weather_check(
            control, "WTHINIT", self.fileww, v.rain, self.recnum, v.srad, v.tmax, v.tmin, yrdoy
        )
        if error > 0:
            # Try again with next weather day (only for initialization). Past the last record
            # are the zeros of IpWRec's arrays; it does not clear the ozone, zero in its first
            # batch.
            if i + 1 < len(records):
                self._take(records[i + 1])
            else:
                zeros = dict.fromkeys(("srad", "tmax", "tmin", "rain", "dewp", "wind"), 0.0)
                zeros |= dict.fromkeys(("par", "rhum", "vapr", "dco2", "ozon7"), 0.0)
                self._take(WeatherDay(start, **zeros))
            v.srad, self.yrend = daily_weather_check(
                control, ERRKEY, self.fileww, v.rain, self.recnum, v.srad, v.tmax, v.tmin, yrdoy
            )

    def _overrun(self, number: int) -> WeatherDay | None:
        """The record of the day 366 of a year of 365 that ends the file, if it has been read."""
        file = self._file
        if file is None or file.source is None or self._start + number < len(file.records):
            return None
        return file.source.__dict__.get("_overrun")

    def _open_season_file(self, file: _File, control: Control, yrdoy: int) -> None:
        """Open the weather file of a season, unless it is the one opened last (``IPWTH``).

        IPWTH compares the names of the files (``WFile /= LastFileW``): the same yearly file can
        belong to two series that were read independently. The records still to be read are then
        left without reading (``NRecords = 0``).
        """
        source, previous = file.source, self._file
        if source is not None:
            same = previous is not None and previous.name == file.name
            if same:
                self.current = self.lastfilew = source
                self.fileww = source.path
                if file is not previous:
                    # The records of this series take the place of the same ones of the other.
                    if file.dates == previous.dates:
                        self._records = self._read(file, self._start, len(self._dates))
                    else:
                        self._records, self._dates, self._next = [], [], 0
        else:
            # Records that were not read from a file have the station header of the series.
            same = self.lastfilew is self.series
            if same and file is not previous:
                self._records, self._dates, self._next = [], [], 0
                self._span, self._long = (0, 0), False
        self._file = file
        if not same:
            self._station_header(self.series, source, source or self.series)
            self._records, self._dates, self._next = [], [], 0
            self._span, self._long = (0, 0), False
            self._rewound = 0
        elif self._long and yrdoy < self._span[0]:
            # Start date prior to the records in memory: a long file is read from its start.
            # REWIND leaves the count of the lines (LINWTH) as it was.
            self._records, self._dates, self._next = [], [], 0
            self._rewound = self._linwth
        elif self._long and yrdoy > self._span[1]:
            # After them: IPWTH goes on with the file, from its start in the first season (MULTI
            # is zero in the members of a forecast).
            self._records, self._dates = [], []
            if control.multi <= 1 and control.rnmode != "Y":
                self._next = 0
                self._rewound = self._linwth

    def _ipwrec(self, control: Control, yrdoy: int, yrdoywy: int = 0) -> bool:
        """Read records of the weather file, ``MaxRecords`` at most (``IpWRec``).

        It goes on from the last record read. Records that end before the day are dropped, and
        the ones after them read. When the reading starts with a record after the start of the
        simulation, on its first day, and the dates of the file have five digits, IpWRec takes
        them for those of the century before: no day of the simulation finds its record. False
        if the season ends: a record is dated before the one above it (``WeatherError`` 8),
        which also leaves the last date of the file (``LastWeatherDay``) as it was, or a file of
        ``MaxRecords`` records or more ends before the day (``WeatherError`` 10; not in the
        forecast mode). ``yrdoywy`` is the date before the first record, for a file whose dates
        are read with the digits of another (`_misread`).
        """
        file = self._file
        assert file is not None
        source = file.source
        yrsim = control.yrsim if control.yrsim > 0 else yrdoy
        while True:
            start = self._start = self._next
            records = self._read(file, start, MAXRECORDS)
            dates = file.dates[start : start + MAXRECORDS]
            self._next = start + len(records)
            self._records, self._dates = records, dates
            line = Weather.source_of(records[-1])[1] if records else 0
            if source is not None and len(records) < MAXRECORDS:
                line = max(line, source.lines)  # It has read the file to its end.
            self._linwth = self._rewound + line
            self._wfpass += 1
            y4k = source is not None and bool(records) and _seven_digits(records[0])
            misread = source is not None and self.y4k is not None and self.y4k != y4k
            # A run that starts on -99 gives no century to the dates of five digits
            misread = misread or (source is not None and not y4k and self.undated)
            if dates:
                if misread:
                    dates = self._misread(control, records, yrdoy, yrsim, yrdoywy)
                    if len(dates) < len(records):
                        # Columns that are not a date
                        self._records, self._dates = records[: len(dates)], dates
                        self.yrend = weather_error(control, 59, self.fileww, line, yrdoywy)
                        return False
                    self._dates = dates
                elif source is not None and not y4k and yrdoy == yrsim and dates[0] > yrsim:
                    # & century set by program: CENTURY = CENTURY - 1
                    dates = self._dates = [yrdoyw - 100000 for yrdoyw in dates]
                if misread or (source is not None and source.nonsequential is not None):
                    n = next((n for n in range(1, len(dates)) if dates[n] < dates[n - 1]), 0)
                    if n > 0:
                        self._records, self._dates = records[: n + 1], dates[: n + 1]
                        self._span = (dates[0], self._span[1])
                        warning(
                            ERRKEY,
                            [
                                f"Record{n:7d}{dates[n - 1]:8d}",
                                f"Record{n + 1:7d}{dates[n]:8d}",
                            ],
                        )
                        self.yrend = weather_error(control, 8, self.fileww, 0, dates[n])
                        return False
                self._span = (dates[0], dates[-1])
                if len(dates) == MAXRECORDS:
                    self._long = True
                    self._century = dates[-1] // 100000 + (dates[-1] % 100000 == 99365)
                    if dates[-1] < yrdoy:
                        continue
                    return True
            if self._long and yrdoy > self._span[1] and control.rnmode != "Y":
                self.yrend = weather_error(control, 10, self.fileww, 0, self._span[1])
                return False
            return True

    def _read(self, file: _File, start: int, number: int) -> list[WeatherDay]:
        """Return records of a file, read in the columns of the last header that IPWTH read.

        IPWTH reads the header of the daily records (``PARSE_HEADERS``) of the file that starts
        a season, and not that of the file of the next year, in which the season goes on. If
        their columns are not the same, the values are not those of their headers, and a column
        that only the second file has is not read. These records stay in memory for a season
        that starts in that file.
        """
        records = file.records[start : start + number]
        source = file.source
        if source is None or self._headers is None or self._headers == source.headers:
            return records
        from cropsimpy.io.wth import reread  # not at the top: that module imports this package

        return [reread(record, self._headers) for record in records]

    def _misread(
        self, control: Control, records: list[WeatherDay], yrdoy: int, yrsim: int, yrdoywy: int
    ) -> list[int]:
        """Return the dates that IpWRec reads from a file with other digits than it expects.

        ``FirstWeatherDate`` says how many digits the dates have, for every file. The input
        module takes it from one file (``MAKEFILEW``): that of the start of the simulation, the
        generated weather with ``WTHER = G``, and the climate file with ``S`` and ``W``, which
        has no dates, so that the dates have five digits. In a forecast the observed weather is
        another file, and the files of a station may not be alike. If the dates have seven
        digits, IpWRec reads the first five, ``20022`` in ``2002274``, which `Y2K_DOYW` takes for
        the day 22 of a year of two digits; and it reads seven columns of a date of five, with a
        digit of the radiation if it begins there. The dates end before a record whose columns
        are not an integer (``92115-99.0``).
        """
        dates: list[int] = []
        century = int(yrsim / 100000)
        for record in records:
            source, number = Weather.source_of(record)
            assert source is not None
            try:  # READ (LINE,'(I7)'), or '(I5)'
                raw = int(source.text[number - 1][: 7 if self.y4k else 5].replace(" ", ""))
            except ValueError:
                break
            if self.y4k:
                dates.append(raw)
                continue
            # Y2K_DOYW
            yr, doy = divmod(raw, 1000)
            yeary = yr_doy(yrdoywy)[0]
            if raw <= 99365:
                year = century * 100 + yr
            else:
                year, century = yr, yr // 100
            if yeary // 100 > century:
                century = yeary // 100
                year = century * 100 + yr
            elif yeary // 100 == century and year < yeary and yeary % 100 == 99:
                century += 1
                year = century * 100 + yr
            if not dates:
                if yrdoy == yrsim and year * 1000 + doy > yrsim and raw < 99366:
                    century -= 1
                    year -= 100
                if control.rnmode == "Y" and self._wfpass == 1 and year * 1000 + doy > yrsim:
                    if self._century <= 0:
                        self._century = century
                    century = self._century
                    year = century * 100 + year % 100
            yrdoywy = year * 1000 + doy
            dates.append(yrdoywy)
        return dates

    def _station_header(
        self, weather: Weather, source: WeatherSource | None, filew: object
    ) -> None:
        """Read the station header of a new weather file (``IPWTH``), with IPWTH's defaults.

        The header is that of the file itself (`_station_values`): the annual temperature of a
        station, for one, changes from a yearly file to the next. Writes the warnings of the
        defaults of the annual temperature and its amplitude, and the headers of the daily
        records (``INFO``).
        """
        v = self.vars
        self.current = source
        self.fileww = source.path if source is not None else ""
        header = _station_values(weather, source)
        v.xlat = header["lat"]
        v.xlong = header["long"]
        v.xelev = _or_missing(header["elev"])
        tav = _or_missing(header["tav"])
        tamp = _or_missing(header["amp"])
        v.refht = _or_missing(header["refht"])
        v.windht = _or_missing(header["wndht"])
        self.cco2 = _or_missing(header["cco2"])
        # Substitute default values if REFHT or WINDHT are missing.
        if v.refht <= 0.0:
            v.refht = 1.5
        if v.windht <= 0.0:
            v.windht = 2.0
        self.lastfilew = filew
        lat_error = source.lat_error if source is not None else False
        v.tav, v.tamp = station_defaults(tav, tamp, lat_error)
        if source is not None:
            check_weather_headers(source.headers, self.fileww)
            self._headers = source.headers

    def _misnamed_file(self, control: Control) -> tuple[str, int] | None:
        """Return the file that DSSAT-CSM looks for in vain, and the error, if it does.

        When the simulation starts on the date of the initial conditions, before ``SDATE``
        (``START = I``), the input module writes the year of that date into the name of the
        weather file: ``WRITE (FILEW(5:6),'(I2)') YEAR`` (``INPUT_SUB``). The year has four
        digits since DSSAT-CSM 4.8, so the name gets two asterisks (``UFGA**01.WTH``), there is
        no such file (``WeatherError`` 30), and the season ends on its first day. IPWTH moves on
        the year in the name for the seasons that follow, which end the same way (29): from the
        asterisks it gets a negative year, which does not fit either. None for a series that was
        not read from files.
        """
        named = {f.name: f for f in self._weather_files()[::-1] if f.source is not None}
        if not named:
            return None
        station = self.initial_station.upper()
        suffix = ".WTG" if self.mewth == "G" and control.rnmode != "Y" else ".WTH"
        name = f"{station:4}{self.renamed % 100:02d}01" if len(station) <= 4 else station[:8]
        if name + suffix not in named and station[:4] + ".WTH" in named:
            name = f"{station[:4]}.WTH".ljust(12)
        else:
            name += suffix
        file = named.get(name.rstrip()) or next(iter(named.values()))
        folder = os.path.dirname(file.source.path)
        name = name[:4] + "**" + name[6:]
        errcode = 29 if control.multi > 1 and self._nyear(name) == 1 else 30
        return os.path.join(folder, name.rstrip()), errcode

    def _season_file(
        self, start: date, control: Control, suffix: str = ""
    ) -> tuple[_File | None, str]:
        """Return the weather file of a season (``WFile``), or its path if the series lacks it.

        The input module names the file of the first season after the station of the field and,
        with a station of four characters, the year of the start (``MAKEFILEW``); without it,
        the file is the one named after the station alone. In the seasons after the first of a
        seasonal run IPWTH moves on the year in that name, when the file is of one year
        (`_nyear`), and the season ends if there is no such file; it goes on with the file of
        several years.

        The dates decide (`_file_of_date`) in the first season of a series without a file of
        those names, and with records that were not read from a file. ``suffix`` is that of the
        file, if it is not the one of the weather method.
        """
        files = self._weather_files()
        named = {file.name: file for file in files[::-1] if file.source is not None}
        if control.multi > 1:
            first = self._first_file
            if first is None or first.source is None:
                return self._file_of_date(files, start), ""
            self.nyear = self._nyear(os.path.basename(first.source.path))
            if self.nyear != 1:
                return named.get(first.name, first), ""
            path = _next_file(first.source.path, _file_year(first.name) + control.multi - 1)
            return named.get(os.path.basename(path).upper()), path
        station = self.initial_station.upper()
        suffix = suffix or (".WTG" if self.mewth == "G" else ".WTH")
        if len(station) <= 4:
            file = None
            if not self.undated:
                file = named.get(f"{station}{start.year % 100:02d}01{suffix}")
        else:
            file = named.get(station[:8] + suffix)
        file = file or named.get(station[:4] + ".WTH") or self._file_of_date(files, start)
        # RUNINIT forgets the last date of a file with another name (FILEW /= LastFileW), not the
        # first, which is negative after a run without a date of start (`_nyear`).
        if file.name != os.path.basename(self.fileww).upper():
            self._span = (self._span[0], 0)
        self.nyear = self._nyear(file.name)
        return file, ""

    def _weather_files(self) -> list[_File]:
        """Return the weather files of the series, in the order of their first dates.

        A record that was not read from a file belongs to the file of the record before it, or
        to a file of its own after the last date of that one (``Weather.ends``).
        """
        series = self.series
        assert series is not None
        # (a forecast reads two series in turn, with the generated weather)
        caches = self.__dict__.setdefault("_weather_files_cache", {})
        cached = caches.get(series is self.generated)
        if (
            cached is not None
            and cached[0] is series
            and cached[1] == (len(series.days), series.ends)
        ):
            return cached[2]
        files: list[_File] = []
        by_source: dict[int, _File] = {}
        ends = sorted(series.ends)
        k = 0
        file: _File | None = None
        previous: date | None = None
        for record in series.days:
            source = record.__dict__.get("_source")
            if source is None:
                apart = file is None
                while k < len(ends) and ends[k] < record.date:
                    apart = apart or ends[k] >= previous
                    k += 1
                if apart:
                    file = _File(None)
                    files.append(file)
            elif file is None or file.source is not source:
                file = by_source.get(id(source))
                if file is None:
                    file = by_source[id(source)] = _File(source)
                    files.append(file)
            file.records.append(record)
            previous = record.date
        if by_source:
            # A file without daily records
            files += [_File(source) for source in series.sources if id(source) not in by_source]
        for file in files:
            if file.source is not None and file.source.nonsequential is not None:
                # The series is in date order; the file, in the order of its lines.
                file.records.sort(key=lambda record: Weather.source_of(record)[1])
            file.dates = [to_yrdoy(record.date) for record in file.records]
        caches[series is self.generated] = (series, (len(series.days), list(series.ends)), files)
        return files

    def _file_of_date(self, files: list[_File], start: date) -> _File:
        """Return the file whose records span the year of the start of a season.

        They may end before the start. Without one, the first file that does not end before the
        start, or the last file.
        """
        yrsim, year = to_yrdoy(start), start.year
        dated = [file for file in files if file.dates]
        for file in dated:
            if file.dates[0] // 1000 <= year <= file.dates[-1] // 1000:
                return file
        for file in dated:
            if file.dates[-1] >= yrsim:
                return file
        return dated[-1] if dated else _File(None)

    def _take(self, record: WeatherDay) -> None:
        """Take the values of a record (missing values are -99, as IpWRec reads them)."""
        v = self.vars
        v.srad = _or_missing(record.srad)
        v.tmax = _or_missing(record.tmax)
        v.tmin = _or_missing(record.tmin)
        v.rain = _or_missing(record.rain)
        v.tdew = _or_missing(record.dewp)
        v.windsp = _or_missing(record.wind)
        v.par = _or_missing(record.par)
        v.rhum = _or_missing(record.rhum)
        v.vapr = _or_missing(record.vapr)
        v.dco2 = _or_missing(record.dco2)
        v.ozon7 = _or_missing(record.ozon7)

    # ------------------------------------------------------------------------------------------
    # RATE

    def rate(self, day: date) -> WeatherVars:
        """Set the weather of a day (the ``RATE`` phase).

        With weather read from a file, a day without a record, or whose record has errors, ends
        the season (`yrend` is set to it): WEATHR returns before it changes the weather, and the
        modules see that of the day before. ``Weather.OUT`` gets the values of the record with
        errors (`daily_output`). Errors after the environmental modifications, or in generated
        weather, end the season too, but the day goes on with the weather.
        """
        v = self.vars
        self._printed = None
        yrdoy = to_yrdoy(day)
        control = self.control
        yrsim = control.yrsim if control.yrsim > 0 else yrdoy
        if self.forecast is not None and control.rnmode == "Y":
            # Yield forecast mode: the observed weather before the forecast date, then that of
            # the day of the ensemble year (FYRDOY), read or generated by normal means.
            self.fyrdoy = fyrdoy = self.forecast.retrieve(yrdoy, control, v)
            if fyrdoy > 0:
                if self.mewth in ("M", "G"):
                    control2 = replace(control, yrdoy=fyrdoy, yrsim=self.fyrsim)
                    self.ipwth_forecast(control2, "WEATHR", Phase.RATE)
                    if self.yrend == yrdoy:
                        return v
                else:
                    v.srad = -99.0
                    v.tmax = -99.0
                    v.tmin = -99.0
                    v.rain = -99.0
                    v.par = -99.0
                    # WGEN names the observed weather file (FILEW) in its messages.
                    self._generate(control, yrdoy, yrsim, self._filew)
        elif self.mewth in ("M", "G"):
            # IPWTH works on a copy of the control variable (CONTROL2 = CONTROL).
            self._ipwth_rate(replace(control, yrdoy=yrdoy, yrsim=yrsim))
            if self.yrend == yrdoy:
                return v
        else:
            v.srad = -99.0
            v.tmax = -99.0
            v.tmin = -99.0
            v.rain = -99.0
            v.par = -99.0
            # CALL WGEN (CONTROL, ...): on a day of the season WGEN gets the control variable
            # itself, and an error in the generated weather leaves its code in it.
            self._generate(control, yrdoy, yrsim, self._climate_name())
        v.yrdoy = yrdoy
        doy = yr_doy(v.yrdoy)[1]
        v.dayl, v.dec, v.sndn, v.snup = self._daylen(doy, v.xlat)
        if self._real:
            from cropsimpy.weather._real import twilight_real

            v.twilen = twilight_real(doy, v.xlat)
        else:
            v.twilen = twilight(doy, v.xlat)
        v.co2 = self.co2val.rate(v.yrdoy, v.dco2)
        # Adjust the daily weather data, if weather modification is requested.
        if self.wthmod is not None:
            yrend = self.wthmod.rate(v.yrdoy, v, self.fileww, control, real=self._real)
            if yrend > 0:
                self.yrend = yrend
        if self._real:
            # RAIN is a REAL from the moment IPWTH reads it: 41.15 mm is 41.1500015 and OPWEATH
            # writes 41.2. WEATHER % CPRED = WEATHER % CPRED + RAIN is a REAL sum (weather.csv
            # shows its digits).
            v.rain = single(v.rain)
            v.cpred = single(v.cpred + v.rain)
        else:
            v.cpred += v.rain
        self._derive(doy)
        self._rated = True
        return v

    def last_weather(self) -> tuple[float, float, float, float, float, float]:
        """Return the weather that WEATHR gave last to OPSTRESS (TMAX, TMIN, RAIN, DAYL, SRAD, CO2).

        It gives it at the end of the ``RATE`` phase of a day. A season that ends for its weather
        on its first day has not given any: OPSTRESS, which takes that day into the means of a
        crop sown on it, has the weather of the last day of the season or the run before.
        """
        v = self.vars
        return (v.tmax, v.tmin, v.rain, v.dayl, v.srad, v.co2) if self._rated else self._stress

    def _generate(self, control: Control, yrdoy: int, yrsim: int, filew: str) -> None:
        """Generate the weather of a day (``WGEN``).

        ``control`` is the control variable that WEATHR gives WGEN: a copy at the start of a
        season (``CONTROL2``) and its own on the days of the season.
        """
        v = self.vars
        v.par, v.rain, v.srad, v.tmax, v.tmin, yrend = self.wgen.generate(
            control, filew, self.rseed, yrdoy, yrsim, self.xlat_wgen,
            v.par, v.rain, v.srad, v.tmax, v.tmin,
        )  # fmt: skip
        if yrend > 0:
            self.yrend = yrend

    def _ipwth_rate(self, control: Control) -> None:
        """Read the record of a day (the ``RATE`` phase of ``IPWTH``).

        After the last date read, IPWTH looks for more records first (`_more_records`). The
        records in memory are looked at from the one after the last one used: a record before
        the start of the simulation is skipped, one of a date already used is skipped with a
        warning (a repeated record), and one after the day means that the day has no record,
        which ends the season (``WeatherError`` 10). When none is left the day keeps the weather
        of the day before. The weather of the day is checked (`daily_weather_check`).

        In the forecast mode IPWTH skips every record until it finds the date of the day, without
        checking those in between: a day without a record keeps the weather of the day before.
        It looks from the record after the last one used, which a season that does not find the
        day before its start leaves as it was, in a file read before: past the last record of a
        shorter file, no day of the season finds its record.

        IPWTH works on a copy of the control variable (``CONTROL2 = CONTROL`` in WEATHR): the
        error code of a weather error (``WeatherError``) stays in the copy. The control
        variable of the main program keeps its own, so the season ends as any other for the
        reports of its end (``Evaluate.OUT``, the overview, the end of the run).
        """
        v = self.vars
        yrdoy, yrsim = control.yrdoy, control.yrsim
        if yrdoy > self._span[1] and not self._more_records(control, yrdoy, yrsim):
            return
        records, dates = self._records, self._dates
        self.yrdoywy = yrdoywy = incyd_run(yrdoy, -1)
        if 0 <= self.lastrec < len(dates) and yrdoywy < dates[self.lastrec]:
            self.lastrec = -1
        # Retrieve daily weather data from stored arrays
        for i in range(self.lastrec + 1, len(dates)):
            yrdoyw = dates[i]
            # Line number in weather file
            self.recnum = self._rewound + Weather.source_of(records[i])[1]
            if yrdoyw != yrdoy:
                if yrdoyw < yrsim or control.rnmode == "Y":
                    continue
                if yrdoyw <= yrdoywy:
                    # Repeated date - ignore with warning
                    year, doyw = yr_doy(yrdoyw)
                    warning(
                        ERRKEY,
                        [
                            "Duplicate record found in weather file.",
                            f"Year {year:4d} DOY {doyw:3d}",
                            f"File: {self.fileww}",
                            "Record will be ignored.",
                        ],
                    )
                    self.lastrec = i
                    continue
                # A record after the day (of today, the date is the day itself)
                self.yrend = weather_error(control, 10, self.fileww, self.recnum, yrdoy)
                return
            self.yrdoywy = yrdoy
            self._take(records[i])
            self.lastrec = i
            break
        # Error checking
        srad, yrend = daily_weather_check(
            control, ERRKEY, self.fileww, v.rain, self.recnum, v.srad, v.tmax, v.tmin, yrdoy
        )
        if yrend > 0:
            # WEATHR returns: its own variables hold the record, which Weather.OUT prints, and
            # the modules keep the weather of the day before.
            self._printed = {
                "PRED": v.rain, "SRAD": srad, "PARD": v.par, "TMXD": v.tmax, "TMND": v.tmin,
                "TDWD": v.tdew, "WDSD": v.windsp, "OZON7": v.ozon7,
            }  # fmt: skip
            self.yrend = yrend
            self._restore()
            return
        v.srad = srad

    def _more_records(self, control: Control, yrdoy: int, yrsim: int) -> bool:
        """Look for the records of a day after the last date read (``IPWTH``, ``RATE``).

        After a file of one year IPWTH opens the file of the year of the day, without its
        station header; it is now the file opened last (``LastFileW``), which the next season
        does not read again if it is the file of its start. A file of ``MaxRecords`` records or
        more is read on. False if the season ends: the file is missing (``WeatherError`` 30), it
        is the one opened last, or the file is of several years, and has no more records
        (``WeatherError`` 10).
        """
        if self._long:
            self.yrdoywy = self._span[1]
        else:
            files = self._weather_files()
            if self.unnamed is not None:
                # No file yet: IPWTH writes the year of the day in the name it looked for
                path = _next_file(self.unnamed, yr_doy(yrdoy)[0])
                self.yrend = weather_error(control, 30, path, 0, self.yrdoywy)
                return False
            opened = self._file
            assert opened is not None
            # The records of the series that follow and were not read from a file
            file = next((f for f in files if f.source is None and yrdoy <= f.dates[-1]), None)
            if file is None and opened.source is None:
                if yr_doy(yrdoy)[0] != self._span[1] // 1000:
                    self.yrend = weather_error(control, 30, "", 0, self.yrdoywy)
                else:
                    self.yrend = weather_error(control, 10, "", 0, yrdoy)
                return False
            if file is None:
                if self.nyear > 1:
                    self.yrend = weather_error(control, 10, self.fileww, self.recnum, yrdoy)
                    return False
                path = _next_file(self.fileww, yrdoy // 1000)
                name = os.path.basename(path).upper()
                file = next((f for f in files if f.source is not None and f.name == name), None)
                if file is None:
                    self.yrend = weather_error(control, 30, path, 0, self.yrdoywy)
                    return False
                self.fileww = file.source.path
                self.wsta = _station(file.source)
                if name == opened.name and self._dates and yrdoy > self._dates[-1]:
                    self.yrend = weather_error(control, 10, self.fileww, self.recnum, yrdoy)
                    return False
                self.current = self.lastfilew = file.source
            self._file = file
            self._next = self._rewound = 0
        self.lastrec = -1
        if yrdoy == yrsim:
            self.yrdoywy = incyd_run(yrsim, -1)
        return self._ipwrec(control, yrdoy, self.yrdoywy)

    def _restore(self) -> None:
        """Give the modules back the weather of the day before (WEATHR returns early)."""
        v = self.vars
        saved = self._saved
        v.srad, v.tmax, v.tmin, v.rain, v.tdew, v.windsp, v.par = saved[:7]
        v.rhum, v.vapr, v.dco2, v.ozon7 = saved[7:]

    # ------------------------------------------------------------------------------------------
    # IPWTH in the yield forecast mode

    def ipwth_forecast(self, control2: Control, source: str, phase: Phase) -> None:
        """Read the weather of a day as IPWTH does in the yield forecast mode (``RNMODE = Y``).

        ``source`` is the routine that calls IPWTH (its argument ``SOURCE``): ``"FORCST"``
        reads the observed weather of the forecast year (`Forecast.store`), ``"WEATHR"`` the
        weather of the year of a member of the ensemble. ``control2`` is the control variable
        with the day and the start of the simulation of that weather (``CONTROL2``): the day
        before the start and the days up to the forecast date, or their dates in the year of
        the member. The phase is `Phase.SEASINIT` (`_ipwth_seasinit_y`) or `Phase.RATE`
        (`_ipwth_rate`). The values go to the variables of the module (`vars`).
        """
        if phase == Phase.SEASINIT:
            self._ipwth_seasinit_y(control2, source)
        else:
            self._ipwth_rate(control2)

    def _nyear(self, name: str = "") -> int:
        """The years of the weather file as IPWTH counts them when a season starts (``NYEAR``).

        From the dates of the records it read last (``FirstWeatherDay``, ``LastWeatherDay``):
        at least 2 for a file of more than ``MaxRecords`` records (``LongFile``). Without them,
        the seventh and eighth characters of the name of the file, whatever they are.
        """
        first, last = self._span
        if last <= first and name:
            tens, units = (ord(char) - 48 for char in name.ljust(8)[6:8])
            return tens * 10 + units
        nyear = yr_doy(last)[0] - yr_doy(first)[0] + 1
        if self._long:
            return max(2, nyear)
        return max(1, nyear)

    def _ipwth_seasinit_y(self, control2: Control, source: str) -> None:
        """Start reading the weather of the forecast (``IPWTH``, ``SEASINIT``, mode ``Y``).

        The file (``WFile``) is the observed weather file of the forecast year (``FILEW``)
        for the observed weather and for measured weather, and the file of the weather
        generated beforehand (``FILEWG``) for ``G``; for the members of the ensemble a file of
        one season is the file of the year of the member (IPWTH writes its year in the name),
        whose absence stops DSSAT-CSM. When it opens the observed weather of the first member
        it scans it for the forecast date (`Forecast.scan_weath_data`). The first member reads
        the file again, with its station header, warnings and notes, so that WEATHR has it. The
        record is that of the day before ``control2.yrsim``, unless the records begin on
        ``control2.yrdoy`` (the day before the start, for the observed weather), or the last
        record read when the day before is missing (`_initial_weather`).
        """
        control = self.control
        yrsim, yrdoy = control2.yrsim, control2.yrdoy
        forcst = source == "FORCST"
        self.series = self.weather if forcst or self.mewth == "M" else self.generated
        first = control.endyrs == 1
        # The input module names the file after the year of the start (FILEW, FILEWG).
        suffix = ".WTH" if forcst or self.mewth == "M" else ".WTG"
        start = from_yrdoy(control.yrsim)
        if forcst:
            file, _ = self._season_file(start, replace(control, multi=0), suffix)
            assert file is not None
            self.observed = file.source
            self._filew = os.path.basename(file.source.path) if file.source is not None else ""
            # Forecast mode - check bounds of weather file (FCAST_ScanWeathData)
            assert self.forecast is not None
            self.forecast.scan_weath_data(control, last_date(file.records))
            self._wfpass = 0
            self._century = file.dates[0] // 100000 if file.dates else -99
        else:
            file, missing = self._member_file(yrdoy, start, suffix)
            if file is None:
                self.yrend = weather_error(control2, 29, missing, 0, self.yrdoywy)
                return
        self.wsta = _station(file.source)
        if first:
            # The first of the simulations re-reads the weather data (LastFileW = '').
            self._file = self.lastfilew = None
        self._open_season_file(file, control2, yrdoy)
        self._initial_weather(control2, yrdoy, yrsim)

    def _member_file(self, yrdoy: int, start: date, suffix: str) -> tuple[_File | None, str]:
        """Return the weather file of a member of the forecast, or its path if there is none.

        IPWTH writes the year of the member in the name of the file (``FILEW``, ``FILEWG``) if
        the records it read last are of one year (`_nyear`), and otherwise reads the file of
        that name, of several years, again. The dates decide with records that were not read
        from a file, and in a series without a file of the name.
        """
        files = self._weather_files()
        named = {file.name: file for file in files[::-1] if file.source is not None}
        self.nyear = self._nyear(self._filew)
        year = yrdoy // 1000
        station = self.initial_station.upper()
        if len(station) <= 4:
            name = f"{station}{start.year % 100:02d}01{suffix}"
        else:
            name = station[:8] + suffix
        if name not in named and station[:4] + ".WTH" in named:
            name = station[:4] + ".WTH"
        spanned = any(f.dates and f.dates[0] // 1000 <= year <= f.dates[-1] // 1000 for f in files)
        if self.nyear == 1:
            path = next((_next_file(f.source.path, year) for f in named.values()), "")
            member = os.path.basename(_next_file(name, year)).upper()
            if member in named or name in named or not spanned:
                return named.get(member), path and os.path.join(os.path.dirname(path), member)
        elif name in named:
            return named[name], ""
        return self._file_of_date(files, from_yrdoy(yrdoy)), ""

    # ------------------------------------------------------------------------------------------
    # The variables derived from the daily values

    def _daylen(self, doy: int, xlat: float) -> tuple[float, float, float, float]:
        """Use the active crop's arithmetic when a sequence reuses the weather module."""
        if self._real:
            from cropsimpy.weather._real import daylen_real

            return daylen_real(doy, xlat)
        return daylen(doy, xlat)

    def _derive(self, doy: int) -> None:
        """Compute the variables derived from the daily record (the end of ``WEATHR``)."""
        v = self.vars
        if self._real:
            self._derive_real()
        else:
            self._derive_standard()
        if v.par <= 0.0:
            v.par = 2.0 * v.srad

        if self._real:
            from cropsimpy.core.fortran import single

            v.srad = single(v.srad)
        sign = 1.0 if v.xlat >= 0.0 else -1.0
        v.ta = v.tav - sign * (v.tamp / 2) * cos((doy - 20.0) * RAD_WEATHR)
        if self._real:
            from cropsimpy.weather._real import ta_real

            v.ta = ta_real(v.tav, v.tamp, v.xlat, doy)
        self._tgroav, self._tgrody = v.tgroav, v.tgrody
        # What the modules see if a later day has no weather (WEATHR returns before it sets
        # WEATHER).
        self._saved = (v.srad, v.tmax, v.tmin, v.rain, v.tdew, v.windsp, v.par, v.rhum, v.vapr,
                       v.dco2, v.ozon7)  # fmt: skip

    def _derive_real(self) -> None:
        """Use DSSAT REAL in the hourly inputs of the CROPGRO energy balance."""
        from cropsimpy.core.fortran import single
        from cropsimpy.weather._real import (
            S0N,
            calc_tdew_real,
            hourly_real,
            radiation_real,
            wind_real,
        )

        v = self.vars
        v.windrun = v.windsp
        v.nowind = v.windrun <= 0.0
        v.windsp = wind_real(v.windrun, v.windht)
        v.notdew = v.tdew <= -90.0
        if v.notdew:
            v.tdew = calc_tdew_real(v.tmin, v.rhum) if v.rhum > 0.01 else v.tmin
        v.tairhr[:], v.tavg, v.tday = hourly_real(v.dayl, v.sndn, v.snup, v.tmax, v.tmin)
        v.tgroav, v.tgrody = v.tavg, v.tday
        v.s0n = S0N
        (
            v.azzon[:],
            v.beta[:],
            v.parhr[:],
            v.frdifp[:],
            v.radhr[:],
            v.frdifr[:],
            v.amtrh[:],
            v.clouds,
            v.isinb,
        ) = radiation_real(v.dayl, v.dec, v.xlat, v.srad, v.par, v.sndn, v.snup)
        v.co2 = single(v.co2)
        v.tmax = single(v.tmax)
        v.tmin = single(v.tmin)
        v.tdew = single(v.tdew)
        v.windht = single(v.windht)
        v.vapr = single(v.vapr)
        v.rhum = single(v.rhum)
        v.ozon7 = single(v.ozon7)

    def _derive_standard(self) -> None:
        """Daily variables and hourly light in the default arithmetic."""
        v = self.vars
        v.clouds, v.isinb, v.s0n = solar(v.dayl, v.dec, v.srad, v.xlat)

        # Wind run at a standard height of 2 m.
        v.windrun = v.windsp
        if v.windsp > 0.0:
            v.nowind = False
            v.windsp = v.windsp * (2.0 / v.windht) ** 0.2
        else:
            v.nowind = True
            v.windsp = 86.4  # Equivalent to an average of 1.0 m/s

        if v.tdew <= -90.0:
            v.notdew = True
            v.tdew = calc_tdew(v.tmin, v.rhum) if v.rhum > 0.01 else v.tmin
        else:
            v.notdew = False

        tairhr, radhr, v.tavg, v.tday = _hourly_weather(
            v.dayl, v.dec, v.xlat, v.sndn, v.snup, v.tmax, v.tmin, v.isinb, v.srad
        )
        v.tairhr[1:] = tairhr[1:]
        v.radhr[1:] = radhr[1:]
        # Standalone weather runs also use hourly light quality. Keep these
        # independent of the cached temperatures and total solar radiation.
        if (
            self.control.crop == ""
            or self.control.crop in CRGRO_CROPS
            or self.control.model.startswith("MZIXM")
        ):
            for h, hs, _ in _HOURS:
                v.azzon[h], v.beta[h] = hang(v.dec, hs, v.xlat)
                if v.snup < hs < v.sndn:
                    v.amtrh[h] = radhr[h] / (v.s0n * sin(RAD * v.beta[h]))
                else:
                    v.amtrh[h] = 0.0
                v.frdifp[h], v.frdifr[h] = fracd(
                    v.beta[h], v.clouds, hs, radhr[h], v.s0n, v.sndn, v.snup
                )
                v.parhr[h] = hpar(hs, v.par, radhr[h], v.sndn, v.snup, v.srad)
        v.tgrody = v.tday
        v.tgroav = v.tavg

    def output(self, printed: bool) -> None:
        """Settle the mean growth temperature of the day (the end of the ``OUTPUT`` phase).

        WEATHR has a copy of its own (``TGROAV``) of the one that the modules share, where
        NWheat leaves the temperature of the canopy. OPWEATH takes the shared one into it when it
        prints the day (``printed``); then WEATHR puts its own back in the shared one. So a day
        that is not printed loses the temperature of the canopy, and the line that the end of
        the season writes for the last day has that of the air. A day without a record, which
        has no temperature of its own, has the one that the last day left. The same holds for
        the mean of the daylight hours (``TGRODY``), where the hourly energy balance of ETPHOT
        leaves that of the canopy.
        """
        v = self.vars
        if printed:
            self._tgroav, self._tgrody = v.tgroav, v.tgrody
        else:
            v.tgroav, v.tgrody = self._tgroav, self._tgrody

    @property
    def rain_written(self) -> float:
        """The rain that the modules see in the ``OUTPUT`` phase of the day, mm.

        WEATHR gives its variables to them in every phase but the one that finds errors in the
        record of the day: the soil works that last day out with the rain of the day before, and
        FloodW.OUT and the balance of SoilWatBal.OUT have the rain of the record.
        """
        return self.vars.rain if self._printed is None else self._printed["PRED"]

    def daily_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return the values of the variables DSSAT writes to ``Weather.OUT`` for a day.

        ``yrdoy`` is the day (``CONTROL % YRDOY``): the weather is that of the day before when
        a day without a record ends the season. When the record of the day has errors, the
        values of the record are written (OPWEATH writes the variables of WEATHR, which hold
        them) and the others are those of the day before.
        """
        v = self.vars
        year, doy = yr_doy(yrdoy)
        values = {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "PRED": v.rain,
            "CPRED": v.cpred,
            "DAYLD": v.dayl,
            "TWLD": v.twilen,
            "SRAD": v.srad,
            "PARD": v.par,
            "CLDD": v.clouds,
            "TMXD": v.tmax,
            "TMND": v.tmin,
            "TAVD": v.tavg,
            "TDYD": v.tday,
            "TDWD": v.tdew,
            "TGAD": v.tgroav,
            "TGRD": v.tgrody,
            "WDSD": v.windsp,
            "CO2D": v.co2,
            # Only the CROPSIM cassava, NWheat and teff models set the vapor pressure deficit
            # and its factor: zero with the others.
            "VPDF": v.vpdf,
            "VPD": v.vpd_transp,
            "OZON7": v.ozon7,
            # The day whose weather it is: in a forecast, the day of the ensemble year (FYRDOY)
            "WDATE": self.fyrdoy if self.fyrdoy > 0 else yrdoy,
        }
        if self._printed is not None:
            values.update(self._printed)
        return values


def _seven_digits(record: WeatherDay) -> bool:
    """Whether the date of a record of a file has seven digits."""
    source, number = Weather.source_of(record)
    return source is not None and source.text[number - 1][:7].isdigit()


def _station(source: WeatherSource | None) -> str:
    """The first eight characters of the name of a weather file (``WSTAT``), or nothing."""
    return os.path.basename(source.path)[:8] if source is not None else ""


def _file_year(name: str) -> int:
    """The year in the name of a weather file: its fifth and sixth characters (``WYEAR``)."""
    tens, units = (ord(char) - 48 for char in name.ljust(8)[4:6])
    return tens * 10 + units


def _next_file(path: str, year: int) -> str:
    """The file that IPWTH opens for a year: the name with the two digits of the year."""
    folder, name = os.path.split(path)
    if not name:
        return path
    return os.path.join(folder, f"{name[:4]:4}{year % 100:02d}{name[6:]}")
