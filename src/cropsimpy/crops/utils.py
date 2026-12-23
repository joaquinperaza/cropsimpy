"""Small numerical functions shared by the CERES and CROPGRO crop models.

Fortran source: ``Utilities/UTILS.for`` (``TABEX``, ``CURV``).
"""

from collections.abc import Sequence
from math import cos, exp

from cropsimpy.core.acceleration import native
from cropsimpy.core.fortran import single


def layer_water(
    sw: Sequence[float], ll: Sequence[float], layer: int, nlayr: int
) -> tuple[float, float]:
    """Return ``SW`` and ``LL`` of a layer (from 1), as a crop reads them to germinate its seed.

    The crop looks at the layer of its seed and at the next one, and the seed may be in the
    last layer or below the profile (``L0 = NLAYR + 1``). A layer that the profile does not
    have holds no water, and its lower limit is the -99 that ``SOILDYN`` gives to every
    property before it reads the layers: there the water is never short.
    """
    if layer > nlayr:
        return 0.0, -99.0
    return sw[layer], ll[layer]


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


_tabex_python = tabex_real
if native is not None:
    tabex_real = native.tabex_real


def _curv_power(base: float, exponent: float) -> float:
    """Real exponent in VOP, Q10 and PWR, including zero and integral powers."""
    from cropsimpy.crops.crgro._power import pow_real

    if exponent == 0.0:
        return 1.0
    if base == 0.0 and exponent < 0.0:
        raise ZeroDivisionError("CURV raises zero to a negative power")
    if base < 0.0:
        if not exponent.is_integer():
            raise ValueError("CURV raises a negative base to a non-integral power")
        magnitude = pow_real(-base, exponent)
        return -magnitude if int(exponent) % 2 else magnitude
    return pow_real(base, exponent)


def _curv_sine(distance: float, width: float) -> float:
    """The two SIN shoulders use 22/7 for pi, including the REAL division."""
    from cropsimpy.weather._real import cosf

    angle = single(single(single(44.0 / 7.0) * distance) / single(2.0 * width))
    return single(0.5 * single(1.0 + cosf(angle)))


def curv_real(ctype: str, xb: float, x1: float, x2: float, xm: float, x: float) -> float:
    """Evaluate all 15 DSSAT CURV responses with REAL intermediate values."""
    # CURV only recognizes all-capital and all-lowercase codes. Any other
    # code leaves its initial value of 1 unchanged.
    if ctype.islower():
        ctype = ctype.upper()
    if ctype == "NON":
        return 1.0
    xb, x1, x2, xm, x = single(xb), single(x1), single(x2), single(xm), single(x)
    if ctype in ("LIN", "QDR", "SIN"):
        value = 0.0
        if xb < x < x1:
            if ctype == "LIN":
                value = single(single(x - xb) / single(x1 - xb))
            elif ctype == "QDR":
                fraction = single(single(x1 - x) / single(x1 - xb))
                value = single(1.0 - single(fraction * fraction))
            else:
                value = _curv_sine(single(x - x1), single(x1 - xb))
        if x1 <= x <= x2:
            value = 1.0
        if x2 < x < xm:
            if ctype == "SIN":
                value = _curv_sine(single(x2 - x), single(xm - x2))
            else:
                fraction = single(single(x - x2) / single(xm - x2))
                if ctype == "QDR":
                    fraction = single(fraction * fraction)
                value = single(1.0 - fraction)
        return min(max(value, 0.0), 1.0)
    if ctype in ("INL", "SHO"):
        value = 1.0
        if x1 < x < x2:
            fraction = single(single(x - x1) / single(x2 - x1))
            value = single(1.0 - single(single(1.0 - xm) * fraction))
        # Unlike INL, SHO tests X <= X1 first when both limits coincide.
        if x >= x2 and (ctype == "INL" or x > x1):
            value = xm
        return min(max(value, xm), 1.0)
    if ctype == "LON":
        if x < x2:
            value = xm
        elif x < x1:
            fraction = single(single(x1 - x) / single(x1 - x2))
            value = single(1.0 - single(single(1.0 - xm) * fraction))
        else:
            value = 1.0
        return min(max(value, xm), 1.0)
    if ctype == "REV":
        # Strict tests in UTILS.for retain 1 at both X1 and X2.
        value = 1.0
        if xb < x < x1:
            value = single(1.0 - single(single(x - xb) / single(x1 - xb)))
        if x1 < x < x2:
            value = -single(single(x - x1) / single(x2 - x1))
        if x > x2:
            value = -1.0
        return single(min(max(value, -1.0), 1.0) * xm)
    if ctype == "DHD":
        value = 0.0
        if xb < x < x1:
            value = single(single(x - xb) / single(x1 - xb))
        if x1 <= x <= x2 or x > x2:
            value = 1.0
        return single(min(max(value, 0.0), 1.0) * xm)
    if ctype in ("DRD", "CDD"):
        value = x2
        if xb < x < x1:
            span = single(xm - x2)
            width = single(x1 - xb)
            if ctype == "DRD":
                value = single(x2 + single(single(span * single(x - xb)) / width))
            else:
                fraction = single(single(x1 - x) / width)
                value = single(xm - single(span * single(fraction * fraction)))
        if x >= x1:
            value = xm
        return min(max(value, x2), xm)
    if ctype == "EXK":
        from cropsimpy.crops.crgro._power import exp_real

        return single(xb - exp_real(single(single(x1 * single(x - x2)) / xm)))
    if ctype == "VOP":
        if xb < x < xm:
            num = single(_curv_power(single(x - xb), x2) * single(xm - x))
            den = single(_curv_power(single(x1 - xb), x2) * single(xm - x1))
            return max(single(num / den), 0.0)
        return 0.0
    if ctype == "Q10":
        return single(x1 * _curv_power(x2, single(single(x - xb) / 10.0)))
    if ctype == "PWR":
        return single(single(x2 * xb) * _curv_power(max(0.0, x), x1))
    return 1.0
