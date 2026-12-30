"""Arm scalar REAL functions as used by the Linux DSSAT-CSM reference.

The scalar sine and cosine use the Arm optimized-routines coefficients
and range reduction, MIT license. HTEMP and HRAD round each operation
to REAL.
https://github.com/ARM-software/optimized-routines/blob/master/math/sincosf_data.c
https://github.com/ARM-software/optimized-routines/blob/master/math/sincosf.h
DSSAT sources: Weather/SOLAR.for and Weather/HMET.for.
"""

# Copyright (c) 2017-2019, Arm Limited.
# SPDX-License-Identifier: MIT
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from functools import lru_cache
from math import copysign, isnan, pi, sqrt
from struct import Struct

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.spam._optics import atanf, logf

_S1 = float.fromhex("-0x1.555545995a603p-3")
_S2 = float.fromhex("0x1.1107605230bc4p-7")
_S3 = float.fromhex("-0x1.994eb3774cf24p-13")
_C1 = float.fromhex("-0x1.ffffffd0c621cp-2")
_C2 = float.fromhex("0x1.55553e1068f19p-5")
_C3 = float.fromhex("-0x1.6c087e89a359dp-10")
_C4 = float.fromhex("0x1.99343027bf8c3p-16")
_INV_HALF_PI = 2.0 / pi
_HALF_PI = pi / 2.0


def _trig(x: float, offset: int) -> float:
    if abs(x) >= 120.0:
        raise ValueError("angle outside the range of the fast scalar sincosf kernel")
    n = round(x * _INV_HALF_PI)
    reduced = x - n * _HALF_PI
    n += offset
    square = reduced * reduced
    if n & 1:
        fourth = square * square
        val = (1.0 + _C1 * square) + _C2 * fourth
        val += (fourth * square) * (_C3 + _C4 * square)
    else:
        cube = reduced * square
        val = (reduced + cube * _S1) + (cube * square) * (_S2 + _S3 * square)
    return single(-val if n & 2 else val)


def sinf(x: float) -> float:
    """Single-precision sine of an HTEMP angle."""
    return _trig(single(x), 0)


def cosf(x: float) -> float:
    """Single-precision cosine of the solar angle in DAYLEN."""
    return _trig(single(x), 1)


# fdlibm k_tanf, from SunPro, float conversion by Ian Lance Taylor.
# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunPro, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this software is freely
# granted, provided that this notice is preserved.
_U32 = Struct("<I")
_F32 = Struct("<f")


def _real(bits: int) -> float:
    return _F32.unpack(_U32.pack(bits))[0]


def _hi(v: float) -> float:
    return _real(_U32.unpack(_F32.pack(v))[0] & 0xFFFFF000)


_TAN = tuple(
    map(
        _real,
        (
            0x3EAAAAAB,
            0x3E088889,
            0x3D5D0DD1,
            0x3CB327A4,
            0x3C11371F,
            0x3B6B6916,
            0x3ABEDE48,
            0x3A1A26C8,
            0x398137B9,
            0x38A3F445,
            0x3895C07A,
            0xB79BAE5F,
            0x37D95384,
        ),
    )
)
_PI4_HI = _real(0x3F490FDA)
_PI4_REST = _real(0x33222168)


def _horner(x: float, coeffs: tuple[float, ...]) -> float:
    value = coeffs[-1]
    for a in reversed(coeffs[:-1]):
        value = single(a + single(x * value))
    return value


def tanf(angle: float) -> float:
    """Tangent of declination or latitude, including IPWTH's missing value.

    A malformed latitude is reported as -99 by IPWTH. DAYLEN still evaluates
    its tangent in the quadrant just beyond 90 degrees until the season ends.
    """
    x = abs(single(angle))
    if x > 3 * pi / 4:
        raise ValueError("outside DAYLEN range")
    # Reduce latitudes outside the central quadrant before evaluating the kernel.
    inv = x > _PI4_HI
    sign = 1.0
    if inv:
        y = x - pi / 2
        x = single(y)
        tail = single(y - x)
        sign = -1.0
    else:
        tail = 0.0
    complement = abs(x) >= _real(0x3F2CA140)
    neg = x < 0.0
    if complement:
        x = single(single(_PI4_HI - abs(x)) + single(_PI4_REST + (tail if neg else -tail)))
        tail = 0.0
    if abs(x) < 2.0**-13:
        if complement:
            result = single(sign - 2 * x)
        elif inv:
            result = single(-1.0 / x)
        else:
            result = x
    else:
        xx = single(x * x)
        x4 = single(xx * xx)
        x3 = single(xx * x)
        # The odd and even powers are each evaluated as a polynomial in x**4.
        a = _horner(x4, _TAN[1::2])
        b = single(xx * _horner(x4, _TAN[2::2]))
        e = single(tail + single(xx * single(single(x3 * single(a + b)) + tail)))
        e = single(e + single(_TAN[0] * x3))
        total = single(x + e)
        if complement:
            correction = single(single(total * total) / single(total + sign))
            result = single(sign - 2.0 * single(x - single(correction - e)))
        elif inv:
            # Keep both parts of the reciprocal for the outer quadrant.
            a = single(-1.0 / total)
            h = _hi(a)
            z = _hi(total)
            residue = single(e - single(z - x))
            err = single(1.0 + single(h * z))
            result = single(h + single(a * single(err + single(h * residue))))
        else:
            result = total
    return copysign(result, -angle if abs(angle) > pi / 2 else angle)


# Stephen L. Moshier, Cephes asinf, single precision polynomial coefficients.
_ASIN = tuple(
    map(single, (1.666675248e-1, 7.495297643e-2, 4.547037598e-2, 2.417951451e-2, 4.216630880e-2))
)


def asinf(soc: float) -> float:
    """Recover the solar angle from the bounded DAYLEN argument."""
    s = abs(single(soc))
    if s > 1.0:
        raise ValueError("outside DAYLEN range")
    if s == 1.0:
        return copysign(single(pi / 2), soc)
    if s < 0.5:
        z = single(s * s)
        return copysign(single(s + single(s * single(z * _horner(z, _ASIN)))), soc)
    # Recover asin(s) near the poles from the half-angle identity.
    z = single((1.0 - s) / 2.0)
    root = single(sqrt(z))
    lo = single(pi / 2 - single(pi / 2))
    corr = single(z * _horner(z, _ASIN))
    if s >= single(0.975):
        angle = single(single(pi / 2) - single(2.0 * single(root + single(root * corr)) - lo))
    else:
        part = _hi(root)
        tail = single(single(z - single(part * part)) / single(root + part))
        err = single(single(2.0 * root * corr) - single(lo - 2.0 * tail))
        coarse = single(single(pi / 4) - 2.0 * part)
        angle = single(single(pi / 4) - single(err - coarse))
    return copysign(angle, soc)


# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunPro, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this
# software is freely granted, provided that this notice
# is preserved.
# Argument reduction and coefficients for ACOS in the reference build:
# glibc 2.36, sysdeps/ieee754/flt-32/e_acosf.c.
_ACOS_P = tuple(
    map(_real, (0x3E2AAAAB, 0xBEA6B090, 0x3E4E0AA8, 0xBD241146, 0x3A4F7F04, 0x3811EF08))
)
_ACOS_Q = tuple(map(_real, (0x3F800000, 0xC019D139, 0x4001572D, 0xBF303361, 0x3D9DC62E)))
_HALF_PI_HI = _real(0x3FC90FDA)
_HALF_PI_LO = _real(0x33A22168)
_INFINITY = float("inf")


# The quadrants of ATAN2 in the reference build: glibc 2.36,
# sysdeps/ieee754/flt-32/e_atan2f.c (the notice of SunPro above).
_ATAN2_PI = _real(0x40490FDB)
_ATAN2_PI_LO = _real(0xB3BBBD2E)
_ATAN2_HALF_PI = _real(0x3FC90FDB)
_ATAN2_QUARTER_PI = _real(0x3F490FDB)


def atan2f(y: float, x: float) -> float:
    """REAL angle of the point ``(x, y)``, the phase of the Fourier series of WGEN (FOURCF)."""
    y, x = single(y), single(x)
    if isnan(x) or isnan(y):
        return x + y
    if x == 1.0:
        return atanf(y)
    below, left = copysign(1.0, y) < 0.0, copysign(1.0, x) < 0.0
    if y == 0.0:
        return copysign(_ATAN2_PI, y) if left else y
    if x == 0.0:
        return copysign(_ATAN2_HALF_PI, y)
    if abs(x) == _INFINITY:
        if abs(y) == _INFINITY:
            return copysign(single(3.0 * _ATAN2_QUARTER_PI) if left else _ATAN2_QUARTER_PI, y)
        return copysign(_ATAN2_PI if left else 0.0, y)
    if abs(y) == _INFINITY:
        return copysign(_ATAN2_HALF_PI, y)
    # The difference of the exponents: beyond 2**60 the quotient is not computed
    k = (_U32.unpack(_F32.pack(abs(y)))[0] - _U32.unpack(_F32.pack(abs(x)))[0]) >> 23
    if k > 60:
        z = single(_ATAN2_HALF_PI + single(0.5 * _ATAN2_PI_LO))
    elif left and k < -60:
        z = 0.0
    else:
        z = atanf(abs(single(y / x)))
    if not left:
        return -z if below else z
    if below:
        return single(single(z - _ATAN2_PI_LO) - _ATAN2_PI)
    return single(_ATAN2_PI - single(z - _ATAN2_PI_LO))


def _acosf(x: float) -> float:
    """REAL arccosine of the bounded twilight argument."""
    a = abs(x)
    if a == 1.0:
        return 0.0 if x > 0 else single(pi)
    if a <= 2.0**-26:
        return single(pi / 2)
    z = single(x * x if a < 0.5 else (1.0 - a) / 2)
    ratio = single(single(z * _horner(z, _ACOS_P)) / _horner(z, _ACOS_Q))
    if a < 0.5:
        return single(_HALF_PI_HI - single(x - single(_HALF_PI_LO - single(x * ratio))))
    root = single(sqrt(z))
    correction = single(root * ratio)
    if x < 0:
        return single(2 * _HALF_PI_HI - 2 * single(root + single(correction - _HALF_PI_LO)))
    part = _hi(root)
    tail = single(single(z - single(part * part)) / single(root + part))
    return 2 * single(part + single(correction + tail))


# Treatments often share the same daily weather. Cache only immutable
# results, copied by WEATHR into each simulation's own arrays.
@lru_cache(maxsize=1024)
def twilight_real(doy: int, lat: float) -> float:
    """Civil day length in hours, following TWILIGHT in SOLAR.for."""
    angle = single(single(lat) * single(0.01745))
    dec = single(single(0.4093) * sinf(single(single(0.0172) * single(doy - single(82.2)))))
    numerator = single(single(-sinf(angle) * sinf(dec)) - single(0.1047))
    dlv = single(numerator / single(cosf(angle) * cosf(dec)))
    return single(single(7.639) * _acosf(min(max(dlv, single(-0.87)), 1.0)))


@lru_cache(maxsize=1024)
def daylen_real(doy: int, lat: float) -> tuple[float, float, float, float]:
    """Compute solar declination, day length, sunset and sunrise with REAL operations."""
    pi = single(3.14159)
    rad = single(pi / 180.0)
    dec = single(single(-23.45) * cosf(single(single(single(2 * pi) * (doy + 10.0)) / 365.0)))
    soc = single(tanf(single(rad * dec)) * tanf(single(rad * single(lat))))
    dayl = single(12 + single(single(24 * asinf(max(-1.0, min(1.0, soc)))) / pi))
    dayl = max(0.0, min(24.0, dayl))
    return dayl, dec, single(12.0 + dayl / 2), single(12.0 - dayl / 2)


_PI = single(3.14159)
_B = single(2.2)


@lru_cache(maxsize=1024)
def hourly_real(
    dayl: float, sndn: float, snup: float, tmax: float, tmin: float
) -> tuple[tuple[float, ...], float, float]:
    """Return (TAIRHR, TAVG, TDAY) from one day's WeatherVars."""

    exp_b = exp_real(-_B)
    dayl, sndn, snup, tmax, tmin = map(single, (dayl, sndn, snup, tmax, tmin))
    low = single(snup + 1.0)
    high = single(single(low + dayl / 2.0) + 2.0)
    cycle = single(high - low)
    decay_time = single(25.0 - dayl)
    amplitude = single(tmax - tmin)

    def sun(h: float) -> float:
        angle = single(single(0.5 * _PI * single(h - low)) / cycle)
        return single(tmin + single(amplitude * sinf(angle)))

    sunset = sun(sndn)
    origin = single(single(tmin - single(sunset * exp_b)) / single(1.0 - exp_b))
    span = single(sunset - origin)
    tavg = tday = 0.0
    count = 0
    values = [0.0] * 25
    for h in range(1, 25):
        if low <= h <= sndn:
            t = sun(h)
        else:
            dt = single(24.0 + h - sndn) if h < low else single(h - sndn)
            t = single(origin + single(span * exp_real(single(single(-_B * dt) / decay_time))))
        values[h] = t
        tavg = single(tavg + t)
        if snup <= h <= sndn:
            tday = single(tday + t)
            count += 1
    return tuple(values), single(tavg / 24), single(tday / count)


RAD = single(_PI / 180.0)
S0N = single(1368.0)
ANG = [single(single((h - 12.0) * _PI) / 12.0) for h in range(25)]
SINH = tuple(sinf(a) for a in ANG)
COSH = tuple(cosf(a) for a in ANG)
A4 = single(0.4)


def decl_real(dayl: float, lat: float) -> float:
    """Recompute declination after a change in photoperiod (WTHMOD)."""
    if 0 <= lat < single(0.1):
        lat = single(0.1)
        dayl = single(12.00573)
    elif -single(0.1) < lat < 0:
        lat = -single(0.1)
        dayl = single(11.99427)
    sc = sinf(single(single(single(dayl - 12.0) / 24.0) * _PI))
    return single(atanf(single(sc / tanf(single(RAD * single(lat))))) / RAD)


@lru_cache(maxsize=4096)
def _angles(dec: float, lat: float) -> tuple[float, float, tuple[float, ...], tuple[float, ...]]:
    """HANG, cached for treatments sharing latitude and declination."""
    a = single(RAD * dec)
    b = single(RAD * lat)
    cosd = cosf(a)
    ssin = single(sinf(a) * sinf(b))
    ccos = single(cosd * cosf(b))
    azzons = [0.0]
    betas = [0.0]
    for h in range(1, 25):
        solar_sine = single(ssin + single(ccos * COSH[h]))
        elev = asinf(max(-1.0, min(1.0, solar_sine)))
        azi = single(single(cosd * SINH[h]) / cosf(elev))
        azzon = single(asinf(max(-1.0, min(1.0, azi))) / RAD)
        beta = single(elev / RAD)
        if beta > single(1e-4):
            beta = max(beta, 1.0)
        azzons.append(azzon)
        betas.append(beta)
    return ssin, ccos, tuple(azzons), tuple(betas)


def _solar(dayl: float, ssin: float, ccos: float, srad: float) -> tuple[float, float]:
    """SOLAR gives cloud cover and the integrated effective solar height."""
    soc = max(-1.0, min(1.0, single(ssin / ccos)))
    factor = single(sqrt(single(1.0 - single(soc * soc))))
    scale = single(single(24.0 / _PI) * ccos)
    dsinb = single(3600.0 * single(single(dayl * ssin) + single(scale * factor)))
    s0d = single(S0N * dsinb)
    sclear = single(single(single(0.77) * s0d) * single(1.0e-6))
    clouds = min(1.0, max(0.0, single(1.0 - single(srad / sclear)))) if sclear > 0 else 0.0
    term = single(single(ssin * ssin) + single(0.5 * single(ccos * ccos)))
    a = single(dayl * single(ssin + single(A4 * term)))
    b = single(single(scale * single(1.0 + single(single(1.5 * A4) * ssin))) * factor)
    isinb = single(3600.0 * single(a + b))
    return clouds, isinb


@lru_cache(maxsize=1024)
def radiation_real(
    dayl: float, dec: float, lat: float, srad: float, par: float, sndn: float, snup: float
) -> tuple[
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
    float,
    float,
]:
    """Compute hourly light before substituting a missing daily PAR (HRAD, FRACD and HPAR)."""
    dayl, dec, lat, srad, par, sndn, snup = map(single, (dayl, dec, lat, srad, par, sndn, snup))
    ssin, ccos, az, be = _angles(dec, lat)
    clouds, isinb = _solar(dayl, ssin, ccos, srad)
    q = single(1.0 - clouds)
    p_adjust = single(1.0 + single(single(0.3) * q))
    p_factor = single(
        single(single(0.43) + single(single(0.12) * exp_real(single(-srad / single(2.8)))))
        * single(4.6)
    )
    transmission = [0.0] * 25
    radhr = [0.0] * 25
    parhr = [0.0] * 25
    frdifp = [0.0] + [1.0] * 24
    frdifr = [0.0] + [1.0] * 24
    for h in range(1, 25):
        if not snup < h < sndn:
            continue
        beta = be[h]
        y = single(RAD * beta)
        sinb = sinf(y)
        cosb = cosf(y)
        cos90b = cosf(single(RAD * single(90.0 - beta)))
        rad = single(
            single(single(single(sinb * single(1.0 + single(A4 * sinb))) * srad) * 1.0e6) / isinb
        )
        radhr[h] = rad
        amtrh = single(rad / single(S0N * sinb))
        transmission[h] = amtrh
        if amtrh < 5.0:
            e = exp_real(single(single(11.1) * single(amtrh - single(0.53))))
            frdfh = min(1.0, single(single(0.156) + single(single(0.86) / single(1.0 + e))))
        else:
            frdfh = single(0.156)
        corr = single(single(q * single(cos90b * cos90b)) * single(single(cosb * cosb) * cosb))
        sdf = single(single(rad * frdfh) / single(1.0 + corr))
        fr = single(sdf / rad) if rad > 0.0 else 0.0
        frdifp[h] = max(0.0, min(1.0, single(p_adjust * fr)))
        frdifr[h] = max(0.0, min(1.0, fr))
        parhr[h] = (
            single(single(rad * par) / srad) if par > single(1.0e-4) else single(rad * p_factor)
        )
    return (
        az,
        be,
        tuple(parhr),
        tuple(frdifp),
        tuple(radhr),
        tuple(frdifr),
        tuple(transmission),
        clouds,
        isinb,
    )


def vpsat_real(t: float) -> float:
    """Saturated vapor pressure of air (Pa) in VPSAT."""
    t = single(t)
    argument = single(single(single(17.269) * t) / single(t + single(237.30)))
    return single(single(610.78) * exp_real(argument))


def vpslop_real(t: float) -> float:
    """Slope of the saturation vapor pressure curve (Pa/K) in VPSLOP."""
    t = single(t)
    heat = single(2501.0 - single(single(2.373) * t))
    absolute = single(t + 273.0)
    return single(
        single(single(18.0 * heat) * vpsat_real(t))
        / single(single(8.314) * single(absolute * absolute))
    )


def calc_tdew_real(tmin: float, rhum: float) -> float:
    """Dew point in degrees Celsius (CALC_TDEW)."""
    a, b, c = map(single, (0.61078, 17.269, 237.3))
    tmin = single(tmin)
    es = single(a * exp_real(single(single(b * tmin) / single(tmin + c))))
    ea = single(single(single(rhum) / 100.0) * es)
    # HMET.for, CALC_TDEW: round ea/a before LOG, as in DSSAT 4.8.6.4.
    ratio = logf(single(ea / a))
    return single(single(c * ratio) / single(b - ratio))


def wind_real(windrun: float, windht: float) -> float:
    """Standardize wind run to 2 m, using 1 m/s when the station reports no wind."""
    if windrun <= 0:
        return single(86.4)
    return single(single(windrun) * pow_real(single(2.0 / single(windht)), single(0.2)))


_RAD_MODULE = single(single(3.14159265) / 180.0)  # RAD of ModuleDefs


def ta_real(tav: float, tamp: float, xlat: float, doy: int) -> float:
    """Normal temperature of the day, deg C (``TA`` of WEATHR), from the mean of the year and
    its amplitude: the hourly energy balance starts the soil with it."""
    sign = copysign(1.0, xlat)  # SIGN(1.0, XLAT): -1 for a latitude of -0.0 too
    angle = single(single(doy - 20.0) * _RAD_MODULE)
    swing = single(single(sign * single(single(tamp) / 2.0)) * cosf(angle))
    return single(single(tav) - swing)


_TWO_PI = single(2.0 * _PI)
_PI_AND_HALF = single(1.5 * _PI)
_WNIGHT = single(0.3)
_WDAY = single(1.0 - _WNIGHT)


def humidity_real(tdew: float, tairhr: tuple[float, ...] | list[float]) -> list[float]:
    """Hourly relative humidity, % (``RHUMHR`` of HMET), from the dew point of the day."""
    vapor = vpsat_real(tdew)
    values = [0.0] * 25
    for h in range(1, 25):
        values[h] = min(single(single(vapor / vpsat_real(tairhr[h])) * 100.0), 100.0)
    return values


def hwind_real(
    dayl: float, sndn: float, snup: float, windsp: float, refht: float, windht: float
) -> list[float]:
    """Hourly wind speed, m/s (``WINDHR`` of HMET and HWIND).

    ``windsp`` is the wind run at 2 m (km/d), which HMET takes to the height of the temperature
    measurements (``REFHT``) with the height of the wind measurements (``WINDHT``). The wind of
    the night is 30 % of the maximum of the day, and that of the day follows a sine.
    """
    dayl, sndn, snup = single(dayl), single(sndn), single(snup)
    height = pow_real(single(single(refht) / single(windht)), single(0.2))
    windav = single(single(single(windsp) / single(86.4)) * height)
    wmax = single(windav / single(_WNIGHT + single(single(_WDAY * dayl) / 48.0)))
    night = single(wmax * _WNIGHT)
    half = single(single(_WDAY * wmax) / 2.0)
    span = single(sndn - snup)
    values = [0.0] * 25
    for h in range(1, 25):
        hs = float(h)
        if snup < hs < sndn:
            t = single(single(single(_TWO_PI * single(hs - snup)) / span) + _PI_AND_HALF)
            values[h] = single(night + single(half * single(1.0 + sinf(t))))
        else:
            values[h] = night
    return values
