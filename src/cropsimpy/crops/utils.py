"""Small numerical functions shared by the CERES and CROPGRO crop models.

Fortran source: ``Utilities/UTILS.for`` (``TABEX``, ``CURV``).
"""

from collections.abc import Sequence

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
    """Return a response (0 to 1) to ``x`` between four cardinal values.

    ``ctype`` is the shape of the curve. ``LIN`` (linear between the base ``xb`` and the
    first optimum ``x1``, 1 up to the second optimum ``x2`` and linear down to the maximum
    ``xm``), ``QDR`` (quadratic shoulders), ``INL`` (inverse linear with minimum ``xm``),
    and ``NON`` (no response) are supported.
    """
    ctype = ctype.upper()
    if ctype == "NON":
        return 1.0
    if ctype == "INL":
        if x >= x2:
            return xm
        if x <= x1:
            return 1.0
        return 1.0 - (1.0 - xm) * ((x - x1) / (x2 - x1))
    if ctype == "QDR":
        if xb < x < x1:
            return 1.0 - ((x1 - x) / (x1 - xb)) ** 2
        if x2 < x < xm:
            return 1.0 - ((x - x2) / (xm - x2)) ** 2
        return float(x1 <= x <= x2)
    if ctype != "LIN":
        raise NotImplementedError(f"curve type {ctype!r} of CURV is not ported")
    value = 0.0
    if x > xb and x < x1:
        value = (x - xb) / (x1 - xb)
    if x >= x1 and x <= x2:
        value = 1.0
    if x > x2 and x < xm:
        value = 1.0 - (x - x2) / (xm - x2)
    value = max(value, 0.0)
    return min(value, 1.0)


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
