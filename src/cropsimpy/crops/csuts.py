"""Small numerical functions shared by the CROPSIM family of crop models.

Fortran source: ``Utilities/CSUTS.for`` (``TFAC4``, ``YVALXY``, ``YVAL1``).
"""

from collections.abc import Sequence

MISSING_BELOW = -98.0  # Array entries below this value are "not given".


def tfac4(tcard: Sequence[float], temp: float) -> tuple[float, float]:
    """Return the temperature factor (0-1) and the thermal units for a temperature.

    ``tcard`` holds the four cardinal temperatures at indices 1 to 4: base, lower optimum, upper
    optimum and maximum. The thermal units are the factor times (lower optimum - base).
    """
    if temp <= tcard[1]:
        factor = 0.0
    elif temp <= tcard[2]:
        factor = (temp - tcard[1]) / (tcard[2] - tcard[1])
    elif temp <= tcard[3]:
        factor = 1.0
    elif temp <= tcard[4]:
        factor = 1.0 - (temp - tcard[3]) / (tcard[4] - tcard[3])
    else:
        factor = 0.0
    factor = max(0.0, min(1.0, factor))
    return factor, factor * (tcard[2] - tcard[1])


def yvalxy(xarray: Sequence[float], yarray: Sequence[float], xval: float) -> float:
    """Interpolate linearly in a table given as two arrays (indices 1 to 10).

    The table ends at the first x that is missing. Outside the table the nearest y is returned.
    """
    n = 0
    for index in range(1, 11):
        if xarray[index] < MISSING_BELOW:
            break
        n = index
    if n == 0:
        raise ValueError("yvalxy needs at least one x value")
    if xval <= xarray[1]:
        return yarray[1]
    if xval >= xarray[n]:
        return yarray[n]
    i = next(index for index in range(2, n + 1) if xval <= xarray[index])
    slope = (yarray[i] - yarray[i - 1]) / (xarray[i] - xarray[i - 1])
    return (xval - xarray[i - 1]) * slope + yarray[i - 1]


def yval1(yvals: Sequence[float], lower: int, upper: int, xval: float) -> float:
    """Interpolate in an array whose indices (``lower`` to ``upper``) are the x values.

    Used for coefficients given by growth stage: ``yval1(values, 0, 9, 2.5)`` is halfway between
    the values for stages 2 and 3.
    """
    valid = [index for index in range(lower, upper + 1) if yvals[index] > MISSING_BELOW]
    if not valid:
        raise ValueError("yval1 needs at least one value")
    first = valid[0]
    last = upper
    for index in range(first + 1, upper + 1):
        if yvals[index] <= MISSING_BELOW:
            last = index - 1
            break
    whole = int(xval)
    if whole < first:
        return yvals[first]
    if whole < last:
        return yvals[whole] + (xval - whole) * (yvals[whole + 1] - yvals[whole])
    return yvals[last]
