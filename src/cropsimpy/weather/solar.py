"""Day length from latitude and day of year.

Fortran source: ``Weather/SOLAR.for`` (``DAYLEN``, ``TWILIGHT``). The constants, including the
truncated value of pi, are those of the Fortran code.
"""

from math import acos, asin, cos, sin, tan

PI = 3.14159
RAD = PI / 180.0


def daylen(doy: int, xlat: float) -> float:
    """Return the day length in hours, from sunrise to sunset."""
    dec = -23.45 * cos(2.0 * PI * (doy + 10.0) / 365.0)
    soc = tan(RAD * dec) * tan(RAD * xlat)
    soc = min(max(soc, -1.0), 1.0)
    dayl = 12.0 + 24.0 * asin(soc) / PI
    return min(max(dayl, 0.0), 24.0)


def twilight(doy: int, xlat: float) -> float:
    """Return the day length in hours including civil twilight (sun 6 degrees below horizon)."""
    s1 = sin(xlat * 0.01745)
    c1 = cos(xlat * 0.01745)
    dec = 0.4093 * sin(0.0172 * (doy - 82.2))
    dlv = (-s1 * sin(dec) - 0.1047) / (c1 * cos(dec))
    dlv = min(max(dlv, -0.87), 1.0)
    return 7.639 * acos(dlv)
