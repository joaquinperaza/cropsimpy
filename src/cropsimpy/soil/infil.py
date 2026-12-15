"""Infiltration: the water that enters the soil moves down, layer by layer.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/INFIL.for`` (``INFIL``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL


def infil(
    dlayr: Sequence[float],
    ds: Sequence[float],
    dul: Sequence[float],
    nlayr: int,
    pinf: float,
    sat: Sequence[float],
    sw: Sequence[float],
    swcn: Sequence[float],
    swcon: float,
    actwtd: float,
) -> tuple[float, list[float], float, list[float]]:
    """Distribute the infiltration ``pinf`` (cm) through the profile.

    Returns the drainage out of the profile (mm), the drainage out of each layer (cm), the water
    that the profile could not take (cm) and the change of water content of each layer.
    """
    drn = [0.0] * (NL + 1)
    swdelts = [0.0] * (NL + 1)
    swtemp = list(sw)
    excs = 0.0
    tmpexcs = 0.0

    for layer in range(1, nlayr + 1):
        hold = (sat[layer] - swtemp[layer]) * dlayr[layer]
        if pinf > 1.0e-4 and pinf > hold:
            # The layer cannot hold all the water that comes in: it drains at the rate of the
            # saturated layer.
            if ds[layer] > actwtd > 0.0:
                # No drainage out of a layer that lies below the water table.
                drn[layer] = 0.0
                drcm = 0.0
            else:
                if layer == 1:
                    drcm = 0.9 * swcon * (sat[layer] - dul[layer]) * dlayr[layer]
                else:
                    drcm = swcon * (sat[layer] - dul[layer]) * dlayr[layer]
                drn[layer] = pinf - hold + drcm
                if swcn[layer] > 0.0 and drn[layer] > swcn[layer] * 24.0:
                    drn[layer] = swcn[layer] * 24.0
                    drcm = drn[layer] + hold - pinf

            swtemp[layer] = swtemp[layer] + (pinf - drn[layer]) / dlayr[layer]
            if swtemp[layer] > sat[layer]:
                tmpexcs = (swtemp[layer] - sat[layer]) * dlayr[layer]
                swtemp[layer] = sat[layer]
                if layer == 1 and tmpexcs > 0.0:
                    excs = excs + tmpexcs
                if layer > 1:
                    # The excess is put back in the layers above, and what does not fit in
                    # them returns to the surface.
                    for lk in range(layer - 1, 0, -1):
                        if tmpexcs < 0.0001:
                            break
                        hold = min((sat[lk] - swtemp[lk]) * dlayr[lk], tmpexcs)
                        swtemp[lk] = swtemp[lk] + hold / dlayr[lk]
                        drn[lk] = max(drn[lk] - tmpexcs, 0.0)
                        tmpexcs = tmpexcs - hold
                        if lk == 1 and tmpexcs > 0.0:
                            excs = excs + tmpexcs
            pinf = drn[layer]
        else:
            swtemp[layer] = swtemp[layer] + pinf / dlayr[layer]
            if swtemp[layer] >= dul[layer] + 0.003 and ds[layer] < actwtd and actwtd > 0.0:
                # The layer is wetter than its drained upper limit: part of the excess drains.
                if layer == 1:
                    drcm = 0.9 * (swtemp[layer] - dul[layer]) * swcon * dlayr[layer]
                else:
                    drcm = (swtemp[layer] - dul[layer]) * swcon * dlayr[layer]
                drn[layer] = drcm
                if swcn[layer] > 0.0 and drn[layer] > swcn[layer] * 24.0:
                    drn[layer] = swcn[layer] * 24.0
                    drcm = drn[layer]
                swtemp[layer] = swtemp[layer] - drcm / dlayr[layer]
                pinf = drcm
            else:
                pinf = 0.0
                drn[layer] = 0.0

    drain = pinf * 10.0
    for layer in range(1, nlayr + 1):
        swdelts[layer] = swtemp[layer] - sw[layer]
    return drain, drn, excs, swdelts
