"""Daily weather generated from the climate of a station: WGEN and SIMMETEO.

When the simulation controls ask for generated weather (``WTHER = W`` or ``S``), DSSAT-CSM
generates the solar radiation, the maximum and minimum temperatures and the rain of each day
with the WGEN generator of Richardson and Wright (1984), as modified for DSSAT v3: a Markov
chain decides whether a day is wet, a gamma distribution gives its rain, and the radiation and
the temperatures follow a multivariate normal process whose means and standard deviations
depend on whether the day is wet. Its monthly parameters come from the climate file
(`cropsimpy.weather.Climate`): with ``W`` its WGEN parameters (`WGENIN`), with ``S`` its
monthly means, from which the regressions of SIMMETEO (Geng et al., 1986) derive them
(`SIMMIN`). Each day interpolates the monthly values linearly, with correction factors that
keep the monthly means (`CFACT`). The photosynthetically active radiation is twice the solar
radiation.

The random numbers come from the generator of WGEN (`randn`), from four seeds that DSSAT-CSM
sets at the start of a run, from the seed of the simulation controls (``RSEED``). They are not
set again in the next season of a seasonal run, nor in the next run of a sequence: the weather
of those seasons goes on from the state of the generator.

Everything is computed as DSSAT-CSM computes it, in single precision, operation by operation:
the random numbers decide which days are wet and which values are drawn, and a difference in
the last bit of one of them would change the weather of every day after it. The logarithms,
the exponentials, the powers and the trigonometric functions are those of the mathematical
library of the reference executable for a ``REAL`` argument (`cropsimpy.weather._real`,
`cropsimpy.spam._optics`, `cropsimpy.crops.crgro._power`): the function of Python rounded to
single precision is another number for about one argument in a hundred, a difference in the
last bit of the weather of that day. The routines are translated literally; variable names
are the Fortran names in lowercase and the arrays keep their Fortran indices (index 0 is not
used).

Fortran sources: ``Weather/WGEN.for`` (``WGEN``, ``WGENIN``, ``SIMMIN``, ``WGENPM``,
``WGENGN``, ``RANDN``, ``LININT``, ``CFACT``, ``CIRC``, ``AVG``, ``FOURCF``, ``FOURIN``,
``RADA``) and ``Utilities/DATES.for`` (``YDOY``, ``MTHMID``, ``MTHEND``, ``INCMTH``,
``ENDYR``, ``LEAP``).
"""

from math import sqrt
from typing import TYPE_CHECKING

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.spam._optics import logf
from cropsimpy.weather._real import asinf, atan2f, cosf, sinf
from cropsimpy.weather.ipwth import daily_weather_check

if TYPE_CHECKING:
    from cropsimpy.core.control import Control
    from cropsimpy.weather.climate import Climate

NM = 12  # Months
M = 14  # Monthly parameters of the generator (see `Wgen.y`)
ERRKEY = "WGEN  "
NUMDAY = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)  # INTEGER: February has 28

# The constants of the Fortran, as the REAL values it holds.
PI = single(3.14159)
TWOPI = single(2.0 * PI)  # 2.*PI, folded by the compiler
RAD_RADA = single(PI / 180.0)  # RADA: PARAMETER (RAD = PI/180.)
RAD_FOUR = single(TWOPI / 12.0)  # FOURCF and FOURIN: PARAMETER (RAD = 2.*PI/12.)
C24PI = single(24.0 / PI)  # RADA: 24./PI, folded by the compiler
PARFAC = 2.0
F001 = single(0.001)
F01 = single(0.01)
F0001 = single(0.0001)
F01T = single(0.1)
F08 = single(0.8)
F02 = single(0.2)
F2345 = single(23.45)
F0033 = single(0.033)
F1842 = single(18.42)
F0998 = single(0.998)
F001A = single(0.01)
F044 = single(0.44)
F11 = single(1.1)
F025 = single(0.25)
F075 = single(0.75)
F216 = single(2.16)
F183 = single(1.83)
F2387 = single(23.87)
F321 = single(3.21)
F0350 = single(0.350)
F04189 = single(0.04189)
F024 = single(0.24)
F008 = single(0.08)
F048 = single(0.48)
F013 = single(0.13)
F967 = single(9.67)
F274 = single(27.4)
F006 = single(0.06)
F58 = single(5.8)
F009 = single(0.09)
F05 = single(0.5)
F52 = single(5.2)
F0013 = single(0.13)

# WGENGN: DATA A/.../ and B/.../, in column order; A[i][j] is A(I,J).
_A = (0.567, 0.253, -0.006, 0.086, 0.504, -0.039, -0.002, -0.050, 0.244)
_B = (0.781, 0.328, 0.238, 0.0, 0.637, -0.341, 0.0, 0.0, 0.873)
A = [[0.0] * 4] + [[0.0] + [single(_A[i - 1 + 3 * (j - 1)]) for j in (1, 2, 3)] for i in (1, 2, 3)]
B = [[0.0] * 4] + [[0.0] + [single(_B[i - 1 + 3 * (j - 1)]) for j in (1, 2, 3)] for i in (1, 2, 3)]


# ----------------------------------------------------------------------------------------------
# Dates (Utilities/DATES.for)


def leap(yr: int) -> bool:
    """Return whether a year is a leap year (``LEAP``)."""
    if yr % 400 == 0:
        return True
    if yr % 100 == 0:
        return False
    return yr % 4 == 0


def endyr(yr: int) -> int:
    """Return the last day of a year, 365 or 366 (``ENDYR``)."""
    return 366 if leap(yr) else 365


def ydoy(yr: int, doy: int) -> int:
    """Return the date YRDOY of a year and a day of the year (``YDOY``)."""
    return yr * 1000 + doy


_MEND = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365)
_MIDPT = (0, 16, 46, 75, 106, 136, 167, 197, 228, 259, 289, 320, 350)


def mthend(yr: int, mth: int) -> int:
    """Return the day of the year that ends a month (``MTHEND``)."""
    return _MEND[mth] + 1 if leap(yr) and mth >= 2 else _MEND[mth]


def mthmid(yr: int, mth: int) -> int:
    """Return the day of the year in the middle of a month (``MTHMID``)."""
    return _MIDPT[mth] + 1 if leap(yr) and mth >= 2 else _MIDPT[mth]


def incmth(yr: int, mth: int, inc: int) -> tuple[int, int]:
    """Return the year and the month ``inc`` months (at most 12) after a month (``INCMTH``)."""
    mth = mth + inc
    if mth > 12:
        yr = yr + 1
        mth = mth - 12
    elif mth < 1:
        yr = yr - 1
        mth = mth + 12
    return yr, mth


# ----------------------------------------------------------------------------------------------
# Numerical routines of WGEN.for


def randn(rseed: list[int]) -> float:
    """Return a uniform random number between 0 and 1 and advance the seeds (``RANDN``).

    ``rseed`` holds the four seeds, ``rseed[1]`` to ``rseed[4]``; they change in place.
    """
    rseed[4] = 3 * rseed[4] + rseed[2]
    rseed[3] = 3 * rseed[3] + rseed[1]
    rseed[2] = 3 * rseed[2]
    rseed[1] = 3 * rseed[1]
    i = _idiv(rseed[1], 1000)
    rseed[1] = rseed[1] - i * 1000
    rseed[2] = rseed[2] + i
    i = _idiv(rseed[2], 100)
    rseed[2] = rseed[2] - 100 * i
    rseed[3] = rseed[3] + i
    i = _idiv(rseed[3], 1000)
    rseed[3] = rseed[3] - i * 1000
    rseed[4] = rseed[4] + i
    i = _idiv(rseed[4], 100)
    rseed[4] = rseed[4] - 100 * i
    # RN = (((RSEED(1)*.001+RSEED(2))*.01+RSEED(3))*.001+RSEED(4))*.01, in single precision
    rn = single(rseed[1] * F001)
    rn = single(rn + rseed[2])
    rn = single(rn * F01)
    rn = single(rn + rseed[3])
    rn = single(rn * F001)
    rn = single(rn + rseed[4])
    return single(rn * F01)


def _idiv(a: int, b: int) -> int:
    """Integer division as Fortran's: the quotient truncated toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def circ(i: int, low: int, up: int) -> int:
    """Return ``i`` brought into the circular sequence ``low`` to ``up`` (``CIRC``)."""
    if i < low:
        i = i + (up - low + 1)
    elif i > up:
        i = i - (up - low + 1)
    return i


def linint(mth: int, y: list[list[float]], xp: float) -> list[float]:
    """Interpolate the monthly values linearly to the point ``xp`` of the year (``LININT``)."""
    prv = circ(mth - 1, 1, NM)
    x = single(mth - 1.5)
    difx = single(xp - x)
    if difx > float(NM):
        difx = single(difx - float(NM))
    yp = [0.0] * (M + 1)
    for j in range(1, M + 1):
        yp[j] = single(y[prv][j] + single(single(y[mth][j] - y[prv][j]) * difx))
    return yp


def cfact(y: list[list[float]]) -> list[list[float]]:
    """Return the correction factors that keep the monthly means of interpolated values.

    Each month's value is corrected by the difference between it and the mean that a linear
    interpolation between the middles of the months gives it (``CFACT``).
    """
    cf = [[0.0] * (M + 1) for _ in range(NM + 1)]
    for j in range(1, M + 1):
        for i in range(1, NM + 1):
            prv = circ(i - 1, 1, NM)
            nxt = circ(i + 1, 1, NM)
            # CF(I,J) = Y(I,J) - (0.25*(Y(PRV,J)+2.*Y(I,J)+Y(NXT,J)))
            hold = single(single(y[prv][j] + single(2.0 * y[i][j])) + y[nxt][j])
            cf[i][j] = single(y[i][j] - single(F025 * hold))
    return cf


def avg(x: list[float], n: int) -> float:
    """Return the mean of ``x[1]`` to ``x[n]`` (``AVG``)."""
    total = 0.0
    for i in range(1, n + 1):
        total = single(total + x[i])
    return single(total / n)


def fourcf(ydata: list[float]) -> list[float]:
    """Return the coefficients of a first-order Fourier series of monthly data (``FOURCF``).

    ``coeff[1]`` is the mean, ``coeff[2]`` the amplitude and ``coeff[3]`` the phase.
    """
    sum0 = 0.0
    sum1 = 0.0
    sum2 = 0.0
    for m in range(1, 13):
        x = single(RAD_FOUR * single(m - 0.5))
        sum0 = single(sum0 + ydata[m])
        sum1 = single(sum1 + single(ydata[m] * cosf(x)))
        sum2 = single(sum2 + single(ydata[m] * sinf(x)))
    a1 = single(sum1 / 6.0)
    a2 = single(sum2 / 6.0)
    t = atan2f(a2, a1)
    if t < 0.0:
        t = single(t + TWOPI)
    return [0.0, single(sum0 / 12.0), single(a1 / cosf(t)), t]


def fourin(coeff: list[float], m: int) -> float:
    """Return the value of a month from a first-order Fourier series (``FOURIN``)."""
    x = single(RAD_FOUR * single(m - 0.5))
    return single(coeff[1] + single(coeff[2] * cosf(single(x - coeff[3]))))


def rada(doy: int, xlat: float) -> float:
    """Return the extraterrestrial radiation of a day, MJ m-2 d-1 (``RADA``, Spitters, 1986)."""
    t = single(single(TWOPI * single(doy + 10.0)) / 365.0)
    c1 = cosf(t)
    # Declination of the sun (Eqn. 16) and sun angles; SOC limited for the polar circles.
    dec = -single(F2345 * c1)
    ssin = single(sinf(single(RAD_RADA * dec)) * sinf(single(RAD_RADA * xlat)))
    ccos = single(cosf(single(RAD_RADA * dec)) * cosf(single(RAD_RADA * xlat)))
    soc = single(ssin / ccos)
    soc = min(max(soc, -1.0), 1.0)
    # Day length (Eqn. 17), integral of SINB (s) (Eqn. 18), solar constant (Eqn. 1).
    dayl = single(12.0 + single(single(24.0 * asinf(soc)) / PI))
    root = single(sqrt(single(1.0 - single(soc * soc))))
    dsinb = single(3600.0 * single(single(dayl * ssin) + single(single(C24PI * ccos) * root)))
    sc = single(TWOPI * doy)
    sc = single(1368.0 * single(1.0 + single(F0033 * cosf(single(sc / 365.0)))))
    # Extraterrestrial radiation
    s0d = single(sc * dsinb)
    return single(s0d / 1.0e6)


def _value(value: float | None) -> float:
    """A value of the climate file as the ``REAL`` that DSSAT-CSM reads; -99 if missing."""
    return -99.0 if value is None else single(value)


def wgenin(climate: "Climate", filew: str = "") -> tuple:
    """Read the WGEN parameters of a climate and build the monthly matrices (``WGENIN``).

    Returns ``(cf, tamp, tav, xlat, xlong, y)``. ``y[mth][1..14]`` holds, for each month, the
    mean and the standard deviation of the radiation of dry days and of wet days, of the
    maximum temperature of dry days and of wet days and of the minimum temperature, the shape
    (``ALPHA``) and the scale (``BETA``) of the gamma distribution of the rain and the
    probabilities of a wet day after a dry day and after a wet day; ``cf`` their correction
    factors (`cfact`). A missing value, or a climate without its WGEN parameters, stops
    DSSAT-CSM: ``ValueError``.
    """
    xlat = single(climate.lat)
    xlong = single(climate.long)
    tav = _value(climate.tav)
    tamp = _value(climate.amp)
    # The coordinates and the elevation also go to Summary.OUT (SUMVALS).
    if len(climate.wgen) < NM:
        # CALL ERROR(FINDCH, 42, FILEW, LNUM), or ERROR(ERRKEY,-1) for a short section
        raise ValueError(f"climate {filew or climate.insi}: no WGEN parameters for 12 months")
    y = [[0.0] * (M + 1) for _ in range(NM + 1)]
    for mth in range(1, NM + 1):
        month = climate.wgen[mth - 1]
        values = (month.sdmn, month.sdsd, month.swmn, month.swsd, month.xdmn, month.xdsd,
                  month.xwmn, month.xwsd, month.namn, month.nasd)  # fmt: skip
        for j in range(1, 11):
            y[mth][j] = _value(values[j - 1])
        alpha = _value(month.alpha)
        rtot = _value(month.rtot)
        pdw = _value(month.pdw)
        rnum = _value(month.rnum)

        # Check for missing data
        for i in range(1, 11):
            if y[mth][i] < -90.0:
                raise ValueError(f"climate {filew}: a WGEN parameter of month {mth} is missing")

        # Check for RNUM or RTOT missing
        if rnum < -90.0 or rtot < -90.0:
            raise ValueError(f"climate {filew}: RTOT or RNUM of month {mth} is missing")

        # Compute PWW from PW and PDW and BETA from RTOT and ALPHA. (ALPHA = 0.44 ==>
        # skewness = 3.0)
        elif abs(rnum) < 1.0e-4 or abs(rtot) < 1.0e-4:
            pw = 0.0
            pdw = 0.0
            pww = 0.0
            alpha = F044
            beta = 0.0
        else:
            pw = single(rnum / NUMDAY[mth])
            pww = single(1.0 - single(single(pdw * single(1.0 - pw)) / pw))
            pww = min(max(pww, 0.0), 1.0)
            alpha = min(max(alpha, F001A), F0998)
            rwet = single(rtot / rnum)
            beta = max(single(rwet / alpha), 0.0)

        y[mth][11] = alpha
        y[mth][12] = beta
        y[mth][13] = pdw
        y[mth][14] = pww
    cf = cfact(y)
    return cf, tamp, tav, xlat, xlong, y


def simmin(climate: "Climate", filew: str = "") -> tuple:
    """Derive the WGEN parameters from the monthly means of a climate (``SIMMIN``).

    The regressions of SIMMETEO give the probabilities of wet days and the parameters of the
    rain from the number of days with rain and the rain of each month, and the means and the
    standard deviations of the radiation and of the temperatures of dry and wet days from
    first-order Fourier series of the monthly means. Returns ``(cf, tamp, tav, xlat, xlong,
    y)`` as `wgenin`. A missing value, or a climate without monthly means, stops DSSAT-CSM:
    ``ValueError``.
    """
    xlat = single(climate.lat)
    xlong = single(climate.long)
    tav = _value(climate.tav)
    tamp = _value(climate.amp)
    if len(climate.monthly) < NM:
        raise ValueError(f"climate {filew or climate.insi}: no monthly averages for 12 months")
    y = [[0.0] * (M + 1) for _ in range(NM + 1)]
    pw = [0.0] * (NM + 1)
    pdw = [0.0] * (NM + 1)
    sramn = [0.0] * (NM + 1)
    txamn = [0.0] * (NM + 1)
    tnamn = [0.0] * (NM + 1)
    for mth in range(1, NM + 1):
        month = climate.monthly[mth - 1]
        sramn[mth] = _value(month.samn)
        txamn[mth] = _value(month.xamn)
        tnamn[mth] = _value(month.namn)
        rtot = _value(month.rtot)
        rnum = _value(month.rnum)

        # Check for missing data (For SRAD - check for negative data)
        if sramn[mth] < 0.0 or txamn[mth] < -90.0 or tnamn[mth] < -90.0:
            raise ValueError(f"climate {filew}: a monthly average of month {mth} is missing")
        if rtot < -90.0 or rnum < -90.0:
            raise ValueError(f"climate {filew}: RTOT or RNUM of month {mth} is missing")

        # Compute PDW from PW (0.82*PW in Hershfield, 1970?), PWW from PW and PDW, and BETA
        # from RTOT and ALPHA. (ALPHA = 0.44 ==> skewness = 3.0)
        if abs(rnum) < 1.0e-4 or abs(rtot) < 1.0e-4:
            pw[mth] = 0.0
            pdw[mth] = 0.0
            pww = 0.0
            alpha = F044
            beta = 0.0
        else:
            pw[mth] = single(rnum / NUMDAY[mth])
            pdw[mth] = single(F075 * pw[mth])
            pww = single(1.0 - single(single(pdw[mth] * single(1.0 - pw[mth])) / pw[mth]))
            pww = min(max(pww, 0.0), 1.0)
            rwet = single(rtot / rnum)
            # BETA  = MAX (-2.16+1.83*RWET, 0.0) before
            beta = max(single(-F216 + single(F183 * rwet)), F001A)
            alpha = min(max(single(rwet / beta), F001A), F0998)
        y[mth][11] = alpha
        y[mth][12] = beta
        y[mth][13] = pdw[mth]
        y[mth][14] = pww

    pwmn = avg(pw, 12)
    pdwmn = avg(pdw, 12)

    # Solar radiation parameters (wet and dry days). Coefficient calculations in Langleys then
    # converted to MJ/m2/d.
    sramnf = fourcf(sramn)
    savg = single(F2387 * sramnf[1])
    sdiff = abs(single(single(410.0 - single(F321 * xlat)) - single(F0350 * savg)))
    srdmnf = [0.0, single(single(savg + single(pwmn * sdiff)) * F04189), sramnf[2], sramnf[3]]
    srwmnf = [
        0.0,
        single(single(savg - single(single(1.0 - pwmn) * sdiff)) * F04189),
        sramnf[2],
        sramnf[3],
    ]
    srdcvf = [0.0, F024, -F008, sramnf[3]]
    srwcvf = [0.0, F048, -F013, sramnf[3]]

    # Mean maximum temperature parameters (wet and dry days).
    txamnf = fourcf(txamn)
    tdiff = single(single(abs(single(F967 - single(F274 * pdwmn))) * 5.0) / 9.0)
    txdmnf = [0.0, single(txamnf[1] + single(pwmn * tdiff)), txamnf[2], txamnf[3]]
    txwmnf = [0.0, single(txamnf[1] - single(single(1.0 - pwmn) * tdiff)), txamnf[2], txamnf[3]]

    # Monthly standard deviations from the means and the coefficients of variation.
    for mth in range(1, NM + 1):
        srdmn = fourin(srdmnf, mth)
        srwmn = fourin(srwmnf, mth)
        srdcv = max(fourin(srdcvf, mth), F006)
        srwcv = max(fourin(srwcvf, mth), F006)
        srdsd = single(srdmn * srdcv)
        srwsd = single(srwmn * srwcv)

        txdmn = fourin(txdmnf, mth)
        txwmn = fourin(txwmnf, mth)
        txdsd = max(single(F58 - single(F009 * txdmn)), F05)
        txwsd = max(single(F58 - single(F009 * txwmn)), F05)
        tnasd = max(single(F52 - single(F0013 * tnamn[mth])), F05)
        y[mth][1] = srdmn
        y[mth][2] = srdsd
        y[mth][3] = srwmn
        y[mth][4] = srwsd
        y[mth][5] = txdmn
        y[mth][6] = txdsd
        y[mth][7] = txwmn
        y[mth][8] = txwsd
        y[mth][9] = tnamn[mth]
        y[mth][10] = tnasd

    cf = cfact(y)
    return cf, tamp, tav, xlat, xlong, y


def wgenpm(cf, doy: int, mm: int, mth: int, y, yr: int) -> tuple:
    """Return the parameters of the generator for a day (``WGENPM``).

    They are the monthly values interpolated to the day, with the correction factors of the
    month: ``(alpha, beta, pdw, pww, srdmn, srdsd, srwmn, srwsd, tnamn, tnasd, txdmn, txdsd,
    txwmn, txwsd)``.
    """
    xp = single(single(doy / float(endyr(yr))) * 12.0)
    yp = linint(mth, y, xp)
    i = circ(mth + mm - 1, 1, NM)
    srdmn = single(yp[1] + cf[i][1])
    srdsd = single(yp[2] + cf[i][2])
    srwmn = single(yp[3] + cf[i][3])
    srwsd = single(yp[4] + cf[i][4])
    txdmn = single(yp[5] + cf[i][5])
    txdsd = single(yp[6] + cf[i][6])
    txwmn = single(yp[7] + cf[i][7])
    txwsd = single(yp[8] + cf[i][8])
    tnamn = single(yp[9] + cf[i][9])
    tnasd = single(yp[10] + cf[i][10])
    alpha = min(single(yp[11] + cf[i][11]), F0998)
    beta = max(single(yp[12] + cf[i][12]), F11)
    pdw = min(max(single(yp[13] + cf[i][13]), 0.0), 1.0)
    pww = min(max(single(yp[14] + cf[i][14]), 0.0), 1.0)
    return (alpha, beta, pdw, pww, srdmn, srdsd, srwmn, srwsd, tnamn, tnasd,
            txdmn, txdsd, txwmn, txwsd)  # fmt: skip


class Wgen:
    """The weather generator and the state it keeps from one day to the next (``WGEN``).

    The state is what the Fortran saves: the monthly parameters and their correction factors
    (``Y``, ``CF``), the month and the dates of the interpolation (``MTH``, ``MM``, ``YMID``,
    ``YMEND``), whether yesterday was wet and yesterday's normalized residuals (``WETPRV``,
    ``XPRV``), and the residuals that ``WGENGN`` keeps (``X``). The four seeds belong to the
    weather module (`cropsimpy.weather.weathr.Weathr`), which passes them.
    """

    def __init__(self) -> None:
        self.y = [[0.0] * (M + 1) for _ in range(NM + 1)]
        self.cf = [[0.0] * (M + 1) for _ in range(NM + 1)]
        self.mth = 0
        self.mm = 0
        self.ymid = 0
        self.ymend = 0
        self.wetprv = 0
        self.xprv = [0.0] * 4
        self.x = [0.0] * 4  # WGENGN's X (SAVE)
        self.e = [0.0] * 4  # WGENGN's E (SAVE)

    def seasinit(
        self,
        control: "Control",
        climate: "Climate",
        filew: str,
        mewth: str,
        multi: int,
        run: int,
        repno: int,
        rnmode: str,
        rseed1: int,
        rseed: list[int],
    ) -> tuple[float, float, float, float]:
        """Set the seeds when a run starts and read the climate (the ``SEASINIT`` phase).

        The seeds are set from ``RSEED1`` in the first season of a run, in the first run of a
        sequence and in the first year of a forecast; in the other seasons the generator goes
        on from where it is. The climate is read again every season. Returns ``(tamp, tav,
        xlat, xlong)`` of the climate.
        """
        # Input and initialize if first day.
        if (
            (rnmode in "IABDNGSEC" and rnmode.strip() and multi == 1)
            or (rnmode in "QF" and rnmode.strip() and run == 1 and repno == 1)
            or (rnmode == "Y" and control.endyrs == 1)
        ):
            if rseed1 > 0:
                rseed[1] = rseed1
            else:
                rseed[1] = 2510
            rseed[2] = 7692
            rseed[3] = 2456
            rseed[4] = 3765

        # Two methods of calculating Y, monthly input factors, and CF, monthly correction
        # factors for the weather generator.
        if mewth == "W":
            self.cf, tamp, tav, xlat, xlong, self.y = wgenin(climate, filew)
        elif mewth == "S":
            self.cf, tamp, tav, xlat, xlong, self.y = simmin(climate, filew)
        else:
            raise ValueError(f"weather generator: method {mewth!r} is not W or S")  # ERROR
        self.wetprv = 0
        for i in range(1, 4):
            self.xprv[i] = 0.0
        return tamp, tav, xlat, xlong

    def generate(
        self,
        control: "Control",
        filew: str,
        rseed: list[int],
        yrdoy: int,
        yrsim: int,
        xlat: float,
        par: float,
        rain: float,
        srad: float,
        tmax: float,
        tmin: float,
    ) -> tuple[float, float, float, float, float, int]:
        """Generate the weather of a day (the ``SEASINIT`` and ``RATE`` phases of ``WGEN``).

        A value given as -99 is generated; one given is kept, and the others are generated
        consistently with it. Returns ``(par, rain, srad, tmax, tmin, yrend)``: ``yrend`` is
        the day if the generated weather has an error, which ends the season, and -99
        otherwise.
        """
        yr, doy = yr_doy(yrdoy)
        yy = yr

        # Reset month if mid-month boundary is crossed.
        if yrdoy == yrsim or yrdoy > self.ymid:
            if yrdoy == yrsim:
                self.mth = 1
                while yrdoy > ydoy(yy, mthmid(yy, self.mth)):
                    yy, self.mth = incmth(yy, self.mth, +1)
            else:
                yy, self.mth = incmth(yy, self.mth, +1)

            self.mm = 0
            self.ymid = ydoy(yy, mthmid(yy, self.mth))
            yy, self.mth = incmth(yy, self.mth, -1)
            self.ymend = ydoy(yy, mthend(yy, self.mth))
            yy, self.mth = incmth(yy, self.mth, +1)

        if yrdoy > self.ymend:
            self.mm = 1
            self.ymend = ydoy(yy, mthend(yy, self.mth))

        # Calculate generator parameters for day.
        params = wgenpm(self.cf, doy, self.mm, self.mth, self.y, yr)

        # Generate daily weather data.
        par, rain, srad, tmax, tmin = self.wgengn(*params, doy, rseed, xlat, par, rain, srad,
                                                  tmax, tmin)  # fmt: skip

        srad, yrend = daily_weather_check(control, ERRKEY, filew, rain, 0, srad, tmax, tmin, yrdoy)
        return par, rain, srad, tmax, tmin, yrend

    def wgengn(
        self,
        alpha: float,
        beta: float,
        pdw: float,
        pww: float,
        srdmn: float,
        srdsd: float,
        srwmn: float,
        srwsd: float,
        tnamn: float,
        tnasd: float,
        txdmn: float,
        txdsd: float,
        txwmn: float,
        txwsd: float,
        doy: int,
        rseed: list[int],
        xlat: float,
        par: float,
        rain: float,
        srad: float,
        tmax: float,
        tmin: float,
    ) -> tuple[float, float, float, float, float]:
        """Generate the weather of a day from its parameters (``WGENGN``).

        Returns ``(par, rain, srad, tmax, tmin)``.
        """
        x = self.x
        e = self.e
        # Maximum solar radiation for each day (langleys).
        rc = single(rada(doy, xlat) * F08)
        srmin = single(F02 * rc)

        # Determine wet or dry day using Markov chain model.
        if rain < 0.0:
            rn = randn(rseed)
            if (self.wetprv == 0 and rn < pdw) or (self.wetprv == 1 and rn < pww):
                # Rainfall amount for wet days, from a gamma distribution
                aa = single(1.0 / alpha)
                ab = single(1.0 / single(1.0 - alpha))
                tr1 = exp_real(-single(F1842 / aa))
                tr2 = exp_real(-single(F1842 / ab))
                s1 = 1.0
                s2 = 1.0
                while single(s1 + s2) > 1.0:
                    rn1 = randn(rseed)
                    rn2 = randn(rseed)
                    if rn1 <= tr1:
                        s1 = 0.0
                    else:
                        s1 = pow_real(rn1, aa)
                    if rn2 <= tr2:
                        s2 = 0.0
                    else:
                        s2 = pow_real(rn2, ab)
                z = single(s1 / single(s1 + s2))
                rn3 = randn(rseed)
                rain = max(-single(single(z * logf(rn3)) * beta), F01T)
            else:
                rain = 0.0

        if rain < F0001:
            wet = 0
        else:
            wet = 1

        # Generate TMAX, TMIN, and SRAD.
        if wet == 0:
            srmn = srdmn
            srsd = srdsd
            txxmn = txdmn
            txxsd = txdsd
        else:
            srmn = srwmn
            srsd = srwsd
            txxmn = txwmn
            txxsd = txwsd

        if tmax < -90.0 or tmin < -90.0 or srad < -90.0:
            k = 1
            while k <= 3:
                rn1 = randn(rseed)
                rn2 = randn(rseed)
                v = single(sqrt(-single(2.0 * logf(rn1))))
                v = single(v * cosf(single(TWOPI * rn2)))
                if abs(v) <= 2.5:
                    e[k] = v
                    k = k + 1

            r = [0.0] * 4
            rr = [0.0] * 4
            for i in range(1, 4):
                for j in range(1, 4):
                    r[i] = single(r[i] + single(B[i][j] * e[j]))
                    rr[i] = single(rr[i] + single(A[i][j] * self.xprv[j]))

            for k in range(1, 4):
                x[k] = single(r[k] + rr[k])

        if tmax < -90.0:
            tmax = single(single(x[1] * txxsd) + txxmn)
        else:
            x[1] = single(single(tmax - txxmn) / txxsd)

        if tmin < -90.0:
            tmin = single(single(x[2] * tnasd) + tnamn)
        else:
            x[2] = single(single(tmin - tnamn) / tnasd)

        if srad < -90.0:
            srad = single(single(x[3] * srsd) + srmn)
            srad = min(max(srad, srmin), rc)
        else:
            x[3] = single(single(srad - srmn) / srsd)

        if par < -90.0:
            par = single(srad * PARFAC)

        # Note: the weather generator can produce TMAX > TMIN.
        if tmin > tmax:
            hold = tmax
            tmax = tmin
            tmin = hold

        # TMAX and TMIN need to be at least 0.1C different
        if single(tmax - tmin) <= F01T:
            tmax = single(tmax + F01T)

        # Update values to be remembered.
        self.wetprv = wet
        for k in range(1, 4):
            self.xprv[k] = x[k]
        return par, rain, srad, tmax, tmin
