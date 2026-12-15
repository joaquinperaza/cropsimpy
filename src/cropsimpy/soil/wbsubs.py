"""Routines of the soil water balance: upward flow and the depth of the water table.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/WBSUBS.for`` (``UP_FLOW``, ``WTDEPT``). ``SNOWFALL``, of the
same file, is in `cropsimpy.soil.snow`.
"""

from collections.abc import Sequence
from math import exp

from cropsimpy.core.fortran import NL


def up_flow(
    nlayr: int,
    dlayr: Sequence[float],
    dul: Sequence[float],
    ll: Sequence[float],
    sat: Sequence[float],
    sw: Sequence[float],
    sw_avail: Sequence[float],
) -> tuple[list[float], list[float]]:
    """Unsaturated flow between adjacent layers, driven by the difference in their wetness.

    ``sw_avail`` is the water content after today's infiltration and drainage. Returns the
    flow out of the top of each layer (cm, positive upward) and the change of water content of
    each layer.
    """
    upflow = [0.0] * (NL + 1)
    swdeltu = [0.0] * (NL + 1)
    swtemp = list(sw)
    sw_inf = list(sw_avail)  # Includes saturated flow
    sw_avail = [0.0] * (NL + 1)
    esw = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        sw_avail[layer] = max(0.0, sw_inf[layer] - ll[layer])
        esw[layer] = dul[layer] - ll[layer]

    ist = 1 if dlayr[1] >= 5.0 else 2

    for layer in range(ist, nlayr):
        m = layer + 1
        swold = swtemp[layer]

        thet1 = min(swtemp[layer] - ll[layer], esw[layer])
        thet1 = max(0.0, thet1)
        thet2 = min(swtemp[m] - ll[m], esw[m])
        thet2 = max(0.0, thet2)

        # Diffusivity
        dbar = 0.88 * exp(
            35.4 * ((thet1 * dlayr[layer] + thet2 * dlayr[m]) / (dlayr[layer] + dlayr[m])) * 0.5
        )
        dbar = min(dbar, 100.0)

        # Gradient of the relative water content between the two layers
        grad = (
            (thet2 / esw[m] - thet1 / esw[layer])
            * (esw[m] * dlayr[m] + esw[layer] * dlayr[layer])
            / (dlayr[m] + dlayr[layer])
        )

        upflow[layer] = dbar * grad / ((dlayr[layer] + dlayr[m]) * 0.5)

        if upflow[layer] > 0.0:
            # Upward flow, from layer m to the layer above it.
            if swtemp[layer] <= dul[layer]:
                swtemp[layer] = swtemp[layer] + upflow[layer] / dlayr[layer]
                sw_inf[layer] = sw_inf[layer] + upflow[layer] / dlayr[layer]
                if swtemp[layer] > dul[layer] or sw_inf[layer] > sat[layer]:
                    flowfix = max(
                        0.0,
                        (swtemp[layer] - dul[layer]) * dlayr[layer],
                        (sw_inf[layer] - sat[layer]) * dlayr[layer],
                    )
                    flowfix = min(upflow[layer], flowfix)
                    upflow[layer] = upflow[layer] - flowfix
                    swtemp[layer] = swold + upflow[layer] / dlayr[layer]
            else:  # No upward flow into a layer above its drained upper limit
                upflow[layer] = 0.0

            # The flow cannot take more water than the lower layer has available.
            if upflow[layer] / dlayr[m] > sw_avail[m]:
                upflow[layer] = sw_avail[m] * dlayr[m]
                swtemp[layer] = swold + upflow[layer] / dlayr[layer]
            swtemp[m] = swtemp[m] - upflow[layer] / dlayr[m]

        elif upflow[layer] < 0.0:
            # Downward flow, from the layer to layer m below it.
            if swtemp[layer] >= ll[layer]:
                if abs(upflow[layer] / dlayr[layer]) > sw_avail[layer]:
                    upflow[layer] = -sw_avail[layer] * dlayr[layer]
                swtemp[layer] = swtemp[layer] + upflow[layer] / dlayr[layer]
                swtemp[m] = swtemp[m] - upflow[layer] / dlayr[m]
                sw_inf[m] = sw_inf[m] - upflow[layer] / dlayr[m]
                if sw_inf[m] > sat[m]:
                    flowfix = min(abs(upflow[layer]), (sw_inf[m] - sat[m]) * dlayr[m])
                    upflow[layer] = upflow[layer] + flowfix
                    swtemp[layer] = swold + upflow[layer] / dlayr[layer]
                    swtemp[m] = swtemp[m] - flowfix / dlayr[m]
            else:  # No downward flow out of a layer below its lower limit
                upflow[layer] = 0.0

    for layer in range(1, nlayr + 1):
        swdeltu[layer] = swtemp[layer] - sw[layer]
    return upflow, swdeltu


def wtdept(
    nlayr: int,
    dlayr: Sequence[float],
    ds: Sequence[float],
    dul: Sequence[float],
    sat: Sequence[float],
    sw: Sequence[float],
    wtdep: float,
) -> float:
    """Return the depth (cm) to the top of the saturated zone at the bottom of the profile.

    ``wtdep`` is yesterday's value, which is returned if every layer is saturated.
    """
    tol = 0.95
    satfrac = [0.0] * (NL + 2)
    for layer in range(nlayr, 0, -1):
        satfrac[layer] = (sw[layer] - dul[layer]) / (sat[layer] - dul[layer])
        satfrac[layer] = min(max(0.0, satfrac[layer]), 1.0)
        if satfrac[layer] > tol:
            # The layer is saturated: look at the one above it.
            continue
        if layer == nlayr:
            # The bottom layer is unsaturated.
            wtdep = ds[nlayr] - dlayr[nlayr] * satfrac[nlayr]
            break
        # The layer is unsaturated and the one below it is saturated.
        factor = min(max(0.0, (satfrac[layer + 1] - tol) / (1.0 - tol)), 1.0)
        wtdep = ds[layer] - dlayr[layer] * satfrac[layer] * factor
        break
    return wtdep
