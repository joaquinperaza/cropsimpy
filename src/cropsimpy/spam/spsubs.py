"""Extraction of water from the soil layers by the roots.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/SPSUBS.for`` (``XTRACT``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL


def xtract(
    nlayr: int,
    dlayr: Sequence[float],
    ll: Sequence[float],
    sw: Sequence[float],
    sw_avail: Sequence[float],
    trwup: float,
    uh2o: Sequence[float],
    ep: float,
    rwu: list[float],
) -> tuple[float, list[float], float]:
    """Take today's transpiration ``ep`` (mm) out of the layers.

    ``rwu`` holds the potential uptake of each layer (cm/d) and is changed to the actual
    uptake. ``uh2o`` is the uptake computed by the crop model itself, if it computes one.
    Returns the actual transpiration (mm), the change of water content of each layer and the
    total uptake (cm).
    """
    swdeltx = [0.0] * (NL + 1)
    swtemp = list(sw)
    sw_avail = list(sw_avail)
    for layer in range(1, nlayr + 1):
        sw_avail[layer] = max(0.0, sw_avail[layer] - ll[layer])

    tot_plant_rwu = sum(uh2o)
    if tot_plant_rwu > 1.0e-6:
        # The uptake comes from the plant routine.
        trwu = 0.0
        for layer in range(1, nlayr + 1):
            rwu[layer] = uh2o[layer] / 10.0
            swtemp[layer] = swtemp[layer] - rwu[layer] / dlayr[layer]
            trwu = trwu + rwu[layer]
    elif ep > 0.0:
        # The potential uptake of each layer is reduced to meet the transpiration.
        wuf = 0.1 * ep / trwup if 0.1 * ep <= trwup else 1.0
        trwu = 0.0
        for layer in range(1, nlayr + 1):
            if swtemp[layer] > ll[layer]:
                rwu[layer] = rwu[layer] * wuf
                if rwu[layer] / dlayr[layer] > sw_avail[layer]:
                    rwu[layer] = sw_avail[layer] * dlayr[layer]
                swtemp[layer] = swtemp[layer] - rwu[layer] / dlayr[layer]
                trwu = trwu + rwu[layer]
    else:
        # No extraction of soil water by the roots
        trwu = 0.0
        for layer in range(len(rwu)):
            rwu[layer] = 0.0

    ep = trwu * 10.0
    for layer in range(1, nlayr + 1):
        swdeltx[layer] = swtemp[layer] - sw[layer]
    return ep, swdeltx, trwu
