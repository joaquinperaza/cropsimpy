"""Small numerical functions shared by the CERES and CROPGRO crop models.

Fortran source: ``Utilities/UTILS.for`` (``TABEX``, ``CURV``).
"""

from collections.abc import Sequence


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

    ``ctype`` is the shape of the curve. Only ``LIN`` (linear between the base ``xb`` and the
    first optimum ``x1``, 1 up to the second optimum ``x2`` and linear down to the maximum
    ``xm``) and ``NON`` (no response) are ported.
    """
    ctype = ctype.upper()
    if ctype == "NON":
        return 1.0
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
