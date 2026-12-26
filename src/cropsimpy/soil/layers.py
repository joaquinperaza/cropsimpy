"""The layers the model works with.

DSSAT-CSM does not simulate on the layers of the soil profile as surveyed. It first builds its
own layers, thin near the surface, and then gives each one the depth-weighted mean of the
properties of the profile layers it overlaps.

Fortran source: ``Soil/SoilUtilities/LMATCH.for`` (``LYRSET``, ``LYRSET2``, ``LYRSET3``,
``LMATCH``) and the part of ``InputModule/IPSOIL_Inp.for`` that calls them.
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL, nint, single
from cropsimpy.core.precision import crop_real

MISSING = -99.0


def model_depths(profile: Sequence[float], method: str = "2") -> list[float]:
    """Return the depths (cm) of the bases of the model's layers.

    ``profile`` holds the depths of the bases of the layers of the soil profile. ``method`` is
    the soil layer distribution option of the experiment (``MESOL``): "1" the fixed layers of
    older versions, "2" layers that follow the profile (the default), "3" the profile as it is.
    A profile that makes more than twenty layers stops DSSAT-CSM: `ValueError`.
    """
    if method == "3":
        depths = list(profile)
    elif method == "1":
        depths = _fixed_depths(profile)
    else:
        depths = _matched_depths(profile)
    if len(depths) > NL:
        raise ValueError(
            f"the profile makes {len(depths)} layers of the model: DSSAT-CSM has room for {NL}"
        )
    return depths


def _matched_depths(profile: Sequence[float]) -> list[float]:
    """``LYRSET2``: two thin top layers, and profile layers split when they are thick."""
    depths = [5.0, 15.0]
    for base in profile:
        thickness = base - depths[-1]
        if base <= 15.0 or thickness < 2.0:
            continue
        for pieces, shallow, deep, deepest in ((1, 15, 30, 90), (2, 30, 60, 180), (3, 45, 90, 270)):
            if (
                (base < 90.0 and thickness <= shallow)
                or (base >= 90.0 and thickness <= deep)
                or (base >= 200.0 and thickness <= deepest)
            ):
                break
        else:
            pieces = 4
        fractions = {1: (), 2: (0.50,), 3: (0.66667, 0.33333), 4: (0.75, 0.50, 0.25)}[pieces]
        depths.extend(base - nint(thickness * fraction) for fraction in fractions)
        depths.append(base)
    depths[-1] = max(depths[-1], profile[-1])
    return depths


def _fixed_depths(profile: Sequence[float]) -> list[float]:
    """``LYRSET``: 5, 15, 30, 45, 60 cm, then every 30 cm, cut at the depth of the profile."""
    standard = [5.0, 15.0, 30.0, 45.0, 60.0]
    while len(standard) < NL:
        standard.append(standard[-1] + (30.0 if len(standard) < 17 else 60.0))
    k = 0
    count = NL
    for index, depth in enumerate(standard):
        finished = False
        while depth >= profile[k]:
            if k == len(profile) - 1:
                finished = True
                break
            k += 1
        if finished:
            count = index + 1
            break
    depths = standard[:count]
    depths[-1] = profile[k]
    if count > 2:
        last = depths[-1] - depths[-2]
        previous = depths[-2] - depths[-3]
        if last < previous and last < 15.0:
            # A thin last layer is evened out with the one above it.
            depths[-2] = depths[-3] + (last + previous) / 2
    return depths


def lmatch(
    source: Sequence[float],
    values: Sequence[float],
    target: Sequence[float],
    *,
    real: bool | None = None,
) -> list[float]:
    """Move a property from one set of layers to another (``LMATCH``).

    ``source`` and ``target`` are the depths of the bases of the layers. Each target layer gets
    the depth-weighted mean of the source layers it overlaps, or -99 if one of them has no value.
    """
    # LMATCH works in REAL. Keep its weighted sums in the same precision, including the
    # division for layers with a single contributor: the input module then writes the result
    # with three decimals, and a mean such as 0.3725 falls on either side. ``real`` forces
    # the arithmetic; by default it is that of the crop being simulated.
    if real is None:
        real = crop_real()
    f = single if real else float
    result = [MISSING] * len(target)
    last = len(source) - 1
    k = 0
    zil = 0.0  # Top of the current source layer
    zol = 0.0  # Top of the current target layer
    for index, base in enumerate(target):
        sumz = 0.0
        sumv = 0.0
        missing = False
        exhausted = False
        while True:
            top = max(zol, zil)
            bottom = min(base, source[k])
            thickness = f(bottom - top)
            sumz = f(sumz + thickness)
            sumv = f(sumv + f(f(values[k]) * thickness))
            if abs(values[k] - MISSING) < 0.001 and bottom > top:
                missing = True
            if base < source[k]:
                break
            if k == last:
                exhausted = True
                break
            zil = source[k]
            k += 1
        if exhausted:
            # The source profile ends here: deeper target layers keep -99.
            if abs(sumv - MISSING) > 0.001:
                result[index] = f(sumv / sumz) if sumz > 0.0 else f(values[k])
            return result
        result[index] = MISSING if missing else (f(sumv / sumz) if sumz > 0.0 else f(values[k]))
        zol = base
    return result
