"""Small numerical functions shared by the CERES and CROPGRO crop models.

Fortran source: ``Utilities/UTILS.for`` (``TABEX``, ``CURV``).
"""

from collections.abc import Sequence
from math import cos, exp

from cropsimpy.core.fortran import single


def tabex(val: Sequence[float], arg: Sequence[float], dummy: float, k: int) -> float:
    """Interpolate linearly in a table of ``k`` points (indices 1 to ``k``).

    ``arg`` holds the x values and ``val`` the y values. Outside the table the first or the
    last segment is extended.
    """
    j = k
    for index in range(2, k + 1):
        if dummy > arg[index]:
            continue
        j = index
        break
    return (dummy - arg[j - 1]) * (val[j] - val[j - 1]) / (arg[j] - arg[j - 1]) + val[j - 1]


def curv(ctype: str, xb: float, x1: float, x2: float, xm: float, x: float) -> float:
    """Return the response to ``x`` of a curve between four cardinal values (``CURV``).

    ``ctype`` is the shape of the curve, in capitals or in lowercase as in DSSAT-CSM: a type
    that is neither gives 1.

    | Type  | Curve                                                                          |
    | ----- | ------------------------------------------------------------------------------ |
    | NON   | No response: 1.                                                                |
    | LIN   | Linear from the base ``xb`` to the first optimum ``x1``, 1 up to the second optimum ``x2``, linear down to the maximum ``xm``. |
    | QDR   | The same with quadratic segments.                                              |
    | INL   | Inverse linear with a minimum ``xm``, from ``x1`` to ``x2`` (photoperiod).     |
    | SHO   | The same, for short-day plants.                                                |
    | LON   | Inverse linear for long-day plants.                                            |
    | SIN   | Sinusoidal segments instead of linear ones.                                    |
    | REV   | Reversible process (cold hardening): ``xm`` at or below ``xb``, down to ``-xm`` above ``x2``. |
    | DHD   | Cold dehardening: 0 below ``xb``, up to ``xm`` at ``x1``.                      |
    | DRD   | Reduction of rates with dormancy: ``x2`` at ``xb``, ``xm`` from ``x1`` on.     |
    | CDD   | The curvilinear version of DRD.                                                |
    | EXK   | Exponential: ``xb - exp(x1 * (x - x2) / xm)``.                                 |
    | VOP   | Polynomial of variable order ``x2``, 0 at ``xb`` and ``xm``, 1 at ``x1``.      |
    | Q10   | ``x1 * x2 ** ((x - xb) / 10)``.                                                |
    | PWR   | ``x2 * xb * x ** x1``, with ``x`` taken as 0 when it is negative.             |
    """
    value = 1.0
    if ctype in ("NON", "non"):
        return value

    if ctype in ("LIN", "lin"):
        value = 0.0
        if x > xb and x < x1:
            value = (x - xb) / (x1 - xb)
        if x >= x1 and x <= x2:
            value = 1.0
        if x > x2 and x < xm:
            value = 1.0 - (x - x2) / (xm - x2)
        value = max(value, 0.0)
        value = min(value, 1.0)

    if ctype in ("QDR", "qdr"):
        value = 0.0
        if x > xb and x < x1:
            value = 1.0 - ((x1 - x) / (x1 - xb)) ** 2
        if x >= x1 and x <= x2:
            value = 1.0
        if x > x2 and x < xm:
            value = 1.0 - ((x - x2) / (xm - x2)) ** 2
        value = max(value, 0.0)
        value = min(value, 1.0)

    # Inverse linear with a minimum, for photoperiod: xm is the lowest relative rate, x1 and
    # x2 are critical day lengths.
    if ctype in ("INL", "inl"):
        value = 1.0
        if x > x1 and x < x2:
            value = 1.0 - (1.0 - xm) * ((x - x1) / (x2 - x1))
        if x >= x2:
            value = xm
        value = max(value, xm)
        value = min(value, 1.0)

    # Short-day plants
    if ctype in ("SHO", "sho"):
        if x <= x1:
            value = 1.0
        elif x > x1 and x < x2:
            value = 1.0 - (1.0 - xm) * ((x - x1) / (x2 - x1))
        elif x >= x2:
            value = xm
        value = max(value, xm)
        value = min(value, 1.0)

    # Long-day plants
    if ctype in ("LON", "lon"):
        if x < x2:
            value = xm
        elif x >= x2 and x < x1:
            value = 1.0 - (1.0 - xm) * ((x1 - x) / (x1 - x2))
        else:
            value = 1.0
        value = max(value, xm)
        value = min(value, 1.0)

    if ctype in ("SIN", "sin"):
        value = 0.0
        # DSSAT-CSM takes pi as 22/7.
        if x > xb and x < x1:
            value = 0.5 * (1.0 + cos(2.0 * 22.0 / 7.0 * (x - x1) / (2.0 * (x1 - xb))))
        if x >= x1 and x <= x2:
            value = 1.0
        if x > x2 and x < xm:
            value = 0.5 * (1.0 + cos(2.0 * 22.0 / 7.0 * (x2 - x) / (2.0 * (xm - x2))))
        value = max(value, 0.0)
        value = min(value, 1.0)

    # Reversible process (cold hardening): xm is the maximum absolute rate.
    if ctype in ("REV", "rev"):
        value = 1.0
        if x > xb and x < x1:
            value = 1.0 - ((x - xb) / (x1 - xb))
        if x > x1 and x < x2:
            value = 0.0 - ((x - x1) / (x2 - x1))
        if x > x2:
            value = -1.0
        value = max(value, -1.0)
        value = min(value, 1.0)
        value = value * xm

    # Cold dehardening in spring: xm is the maximum absolute rate; x2 is not used.
    if ctype in ("DHD", "dhd"):
        value = 0.0
        if x > xb and x < x1:
            value = (x - xb) / (x1 - xb)
        if x >= x1 and x <= x2:
            value = 1.0
        if x > x2:
            value = 1.0
        value = max(value, 0.0)
        value = min(value, 1.0)
        value = value * xm

    # Reduction of the rates as dormancy advances: xm at or above x1, x2 at full dormancy.
    if ctype in ("DRD", "drd"):
        value = x2
        if x > xb and x < x1:
            value = x2 + (xm - x2) * (x - xb) / (x1 - xb)
        if x >= x1:
            value = xm
        value = max(value, x2)
        value = min(value, xm)

    # The curvilinear version of DRD
    if ctype in ("CDD", "cdd"):
        value = x2
        if x > xb and x < x1:
            value = xm - ((xm - x2) * ((x1 - x) / (x1 - xb)) ** 2)
        if x >= x1:
            value = xm
        value = max(value, x2)
        value = min(value, xm)

    # Generic exponential function with "k"
    if ctype in ("EXK", "exk"):
        value = xb - exp(x1 * (x - x2) / xm)

    # Variable order polynomial: 0 below xb and above xm, 1 at x1, of order x2 + 1.
    if ctype in ("VOP", "vop"):
        value = 0.0
        if x > xb and x < xm:
            value = (((x - xb) ** x2) * (xm - x)) / (((x1 - xb) ** x2) * (xm - x1))
        if x >= xm:
            value = 0.0
        value = max(value, 0.0)

    # Basic Q10 function: xb is the reference temperature, x1 the response at it.
    if ctype in ("Q10", "q10"):
        value = x1 * (x2 ** ((x - xb) / 10))

    # A power of x, scaled: x below zero is taken as zero.
    if ctype in ("PWR", "pwr"):
        if x < 0.0:
            value = x2 * xb * (0.0**x1)
        else:
            value = x2 * xb * (x**x1)

    return value


def tabex_real(val: Sequence[float], arg: Sequence[float], dummy: float, k: int) -> float:
    """Interpolate as in ``tabex``, rounding the arguments and every operation to REAL."""
    dummy = single(dummy)
    j = k
    for index in range(2, k + 1):
        if dummy <= single(arg[index]):
            j = index
            break
    x0, y0 = single(arg[j - 1]), single(val[j - 1])
    dx = single(single(arg[j]) - x0)
    dy = single(single(val[j]) - y0)
    increment = single(single(single(dummy - x0) * dy) / dx)
    return single(increment + y0)


def curv_real(ctype: str, xb: float, x1: float, x2: float, xm: float, x: float) -> float:
    """Evaluate ``curv`` with Fortran REAL arithmetic, including the shoulder ratios."""
    ctype = ctype.upper()
    if ctype == "NON":
        return 1.0
    xb, x1, x2, xm, x = single(xb), single(x1), single(x2), single(xm), single(x)
    if ctype == "INL":
        value = 1.0
        if x1 < x < x2:
            fraction = single(single(x - x1) / single(x2 - x1))
            value = single(1.0 - single(single(1.0 - xm) * fraction))
        if x >= x2:
            value = xm
        return min(max(value, xm), 1.0)
    if ctype not in ("LIN", "QDR"):
        raise NotImplementedError(f"curve type {ctype!r} of CURV is not ported")
    value = 0.0
    if xb < x < x1:
        if ctype == "LIN":
            value = single(single(x - xb) / single(x1 - xb))
        else:
            fraction = single(single(x1 - x) / single(x1 - xb))
            value = single(1.0 - single(fraction**2))
    if x1 <= x <= x2:
        value = 1.0
    if x2 < x < xm:
        fraction = single(single(x - x2) / single(xm - x2))
        if ctype == "QDR":
            fraction = single(fraction**2)
        value = single(1.0 - fraction)
    return min(max(value, 0.0), 1.0)
