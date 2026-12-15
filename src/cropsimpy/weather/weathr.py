"""The weather of a day as the other modules receive it (DSSAT-CSM ``WEATHR``).

A weather file gives a few values per day. From them, and from the latitude, DSSAT-CSM derives
the variables its modules ask for: the day length, the mean temperature of the 24 hours and of
the daylight hours (from an hourly temperature curve), the cloudiness, and defaults for what
the station did not measure (wind, dew point, photosynthetically active radiation).

The routines are translated literally. Variable names are the Fortran names in lowercase, and
the constants, including the truncated value of pi, are those of the Fortran code.

Fortran source: ``Weather/weathr.for`` (``WEATHR``), ``Weather/HMET.for`` (``HMET``, ``HANG``,
``HTEMP``, ``HRAD``, ``FRACD``, ``HPAR``, ``VPSAT``, ``VPSLOP``, ``CALC_TDEW``), ``Weather/SOLAR.for`` (``DAYLEN``,
``SOLAR``) and ``Weather/IPWTH_alt.for`` (the defaults of the station header,
``DailyWeatherCheck`` and the choice of the record used to initialize a season).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from math import asin, cos, exp, log, sin, sqrt, tan

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.fortran import nint
from cropsimpy.weather.solar import twilight
from cropsimpy.weather.weather import Weather, WeatherDay
from cropsimpy.weather.wthmod import WthMod

PI = 3.14159
RAD = PI / 180.0
TS = 24  # Time steps per day of the hourly curves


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
    return (c * log(ea) - log(a) * c) / (log(a) + b - log(ea))


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


class Weathr:
    """The weather module: one call per phase, as the driver of DSSAT-CSM makes them."""

    def __init__(self, weather: Weather, wthmod: WthMod | None = None) -> None:
        """Set up the module. ``wthmod`` holds the environmental modifications of the run."""
        self.weather = weather
        self.wthmod = wthmod
        self.vars = v = WeatherVars()
        # Station header, with the defaults of IPWTH.
        v.xlat = weather.lat
        v.xlong = weather.long
        v.xelev = _or_missing(weather.elev)
        v.tav = _or_missing(weather.tav)
        v.tamp = _or_missing(weather.amp)
        v.refht = _or_missing(weather.refht)
        v.windht = _or_missing(weather.wndht)
        if v.refht <= 0.0:
            v.refht = 1.5
        if v.windht <= 0.0:
            v.windht = 2.0
        # Defaults of the annual temperature cycle, used by the soil temperature routine.
        if v.tav <= 0.0:
            v.tav = 20.0
        if v.tamp <= 0.0:
            v.tamp = 5.0

    def seasinit(self, start: date, co2: float) -> WeatherVars:
        """Set the weather that initializes the season (the ``SEASINIT`` phase).

        The day of the year is that of the start of the simulation, but the record is that of
        the day before, unless the series begins on the start date.
        """
        v = self.vars
        v.cpred = 0.0
        days = self.weather.days
        if days and days[0].date == start:
            record = days[0]
        else:
            try:
                record = self.weather.day(start - timedelta(days=1))
            except KeyError:
                # IPWTH would take the last record it has read from the file of the year.
                raise NotImplementedError(
                    "the weather series must begin on the start date of the simulation or "
                    "include the day before it"
                ) from None
        try:
            self._read(record)
        except ValueError:
            # A record with errors on the day before the start is replaced with the next one.
            self._read(self.weather.day(record.date + timedelta(days=1)))
        doy = to_yrdoy(start) % 1000
        v.yrdoy = to_yrdoy(start)
        v.dayl, v.dec, v.sndn, v.snup = daylen(doy, v.xlat)
        v.co2 = co2
        self._derive(doy)
        return v

    def rate(self, day: date, co2: float) -> WeatherVars:
        """Set the weather of a day (the ``RATE`` phase)."""
        v = self.vars
        self._read(self.weather.day(day))
        v.yrdoy = to_yrdoy(day)
        doy = v.yrdoy % 1000
        v.dayl, v.dec, v.sndn, v.snup = daylen(doy, v.xlat)
        v.twilen = twilight(doy, v.xlat)
        v.co2 = co2
        # Adjust the daily weather data, if weather modification is requested.
        if self.wthmod is not None:
            self.wthmod.rate(v.yrdoy, v)
        v.cpred += v.rain
        self._derive(doy)
        return v

    def _read(self, record: WeatherDay) -> None:
        """Take the values of a record and check them (``DailyWeatherCheck``)."""
        v = self.vars
        srad = _or_missing(record.srad)
        tmax = _or_missing(record.tmax)
        tmin = _or_missing(record.tmin)
        rain = _or_missing(record.rain)
        if (
            srad < 0.0
            or srad > 100.0
            or rain < 0.0
            or (nint(tmax * 100.0) == 0 and nint(tmin * 100.0) == 0)
            or tmax < tmin
        ):
            raise ValueError(
                f"error in the weather data of {record.date}: "
                f"SRAD {srad}, TMAX {tmax}, TMIN {tmin}, RAIN {rain}"
            )
        srad = max(srad, 0.1)
        v.srad = srad
        v.tmax = tmax
        v.tmin = tmin
        v.rain = rain
        v.tdew = _or_missing(record.dewp)
        v.windsp = _or_missing(record.wind)
        v.par = _or_missing(record.par)
        v.rhum = _or_missing(record.rhum)
        v.vapr = _or_missing(record.vapr)

    def _derive(self, doy: int) -> None:
        """Compute the variables derived from the daily record (the end of ``WEATHR``)."""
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

        # HMET: means of the hourly temperatures.
        tavg = 0.0
        tday = 0.0
        nday = 0
        for h in range(1, TS + 1):
            hs = float(h) * (24.0 / TS)
            v.azzon[h], v.beta[h] = hang(v.dec, hs, v.xlat)
            tairhr = htemp(v.dayl, hs, v.sndn, v.snup, v.tmax, v.tmin)
            v.tairhr[h] = tairhr
            v.radhr[h] = hrad(v.beta[h], hs, v.isinb, v.sndn, v.snup, v.srad)
            v.frdifp[h], v.frdifr[h] = fracd(
                v.beta[h], v.clouds, hs, v.radhr[h], v.s0n, v.sndn, v.snup
            )
            v.parhr[h] = hpar(hs, v.par, v.radhr[h], v.sndn, v.snup, v.srad)
            tavg += tairhr
            if h >= v.snup and h <= v.sndn:
                tday += tairhr
                nday += 1
        v.tavg = tavg / float(TS)
        # HMET divides by nday without checking it: a day without a daylight hour stops DSSAT.
        v.tday = tday / float(nday)
        v.tgrody = v.tday
        v.tgroav = v.tavg
        if v.par <= 0.0:
            v.par = 2.0 * v.srad

        sign = 1.0 if v.xlat >= 0.0 else -1.0
        v.ta = v.tav - sign * (v.tamp / 2) * cos((doy - 20.0) * RAD)

    def daily_output(self, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``Weather.OUT``."""
        v = self.vars
        year, doy = divmod(v.yrdoy, 1000)
        return {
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
        }
