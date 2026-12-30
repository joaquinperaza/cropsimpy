"""Routines of the soil water balance: upward flow and the depth of the water table.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/WBSUBS.for`` (``UP_FLOW``, ``WTDEPT``). ``SNOWFALL``, of the
same file, is in `cropsimpy.soil.snow`.
"""

from collections.abc import Sequence

from cropsimpy.core import precision
from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel


@soil_kernel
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
        sw_avail[layer] = r32(max(0.0, r32(r32(sw_inf[layer]) - r32(ll[layer]))))
        esw[layer] = r32(r32(dul[layer]) - r32(ll[layer]))

    ist = 1 if r32(dlayr[1]) >= 5.0 else 2

    for layer in range(ist, nlayr):
        m = r32(r32(layer) + 1)
        swold = swtemp[layer]

        thet1 = r32(min(r32(r32(swtemp[layer]) - r32(ll[layer])), r32(esw[layer])))
        thet1 = r32(max(0.0, r32(thet1)))
        thet2 = r32(min(r32(r32(swtemp[m]) - r32(ll[m])), r32(esw[m])))
        thet2 = r32(max(0.0, r32(thet2)))

        # Diffusivity
        dbar = r32(
            r32(0.88)
            * precision.exp(
                r32(
                    r32(
                        r32(35.4)
                        * r32(
                            r32(
                                r32(r32(thet1) * r32(dlayr[layer]))
                                + r32(r32(thet2) * r32(dlayr[m]))
                            )
                            / r32(r32(dlayr[layer]) + r32(dlayr[m]))
                        )
                    )
                    * 0.5
                )
            )
        )
        dbar = r32(min(r32(dbar), 100.0))

        # Gradient of the relative water content between the two layers
        grad = r32(
            r32(
                r32(r32(r32(thet2) / r32(esw[m])) - r32(r32(thet1) / r32(esw[layer])))
                * r32(r32(r32(esw[m]) * r32(dlayr[m])) + r32(r32(esw[layer]) * r32(dlayr[layer])))
            )
            / r32(r32(dlayr[m]) + r32(dlayr[layer]))
        )

        upflow[layer] = r32(
            r32(r32(dbar) * r32(grad)) / r32(r32(r32(dlayr[layer]) + r32(dlayr[m])) * 0.5)
        )

        if r32(upflow[layer]) > 0.0:
            # Upward flow, from layer m to the layer above it.
            if r32(swtemp[layer]) <= r32(dul[layer]):
                swtemp[layer] = r32(
                    r32(swtemp[layer]) + r32(r32(upflow[layer]) / r32(dlayr[layer]))
                )
                sw_inf[layer] = r32(
                    r32(sw_inf[layer]) + r32(r32(upflow[layer]) / r32(dlayr[layer]))
                )
                if r32(swtemp[layer]) > r32(dul[layer]) or r32(sw_inf[layer]) > r32(sat[layer]):
                    flowfix = r32(
                        max(
                            0.0,
                            r32(r32(r32(swtemp[layer]) - r32(dul[layer])) * r32(dlayr[layer])),
                            r32(r32(r32(sw_inf[layer]) - r32(sat[layer])) * r32(dlayr[layer])),
                        )
                    )
                    flowfix = r32(min(r32(upflow[layer]), r32(flowfix)))
                    upflow[layer] = r32(r32(upflow[layer]) - r32(flowfix))
                    swtemp[layer] = r32(r32(swold) + r32(r32(upflow[layer]) / r32(dlayr[layer])))
            else:  # No upward flow into a layer above its drained upper limit
                upflow[layer] = 0.0

            # The flow cannot take more water than the lower layer has available.
            if r32(r32(upflow[layer]) / r32(dlayr[m])) > r32(sw_avail[m]):
                upflow[layer] = r32(r32(sw_avail[m]) * r32(dlayr[m]))
                swtemp[layer] = r32(r32(swold) + r32(r32(upflow[layer]) / r32(dlayr[layer])))
            swtemp[m] = r32(r32(swtemp[m]) - r32(r32(upflow[layer]) / r32(dlayr[m])))

        elif r32(upflow[layer]) < 0.0:
            # Downward flow, from the layer to layer m below it.
            if r32(swtemp[layer]) >= r32(ll[layer]):
                if r32(abs(r32(r32(upflow[layer]) / r32(dlayr[layer])))) > r32(sw_avail[layer]):
                    upflow[layer] = r32(r32(-sw_avail[layer]) * r32(dlayr[layer]))
                swtemp[layer] = r32(
                    r32(swtemp[layer]) + r32(r32(upflow[layer]) / r32(dlayr[layer]))
                )
                swtemp[m] = r32(r32(swtemp[m]) - r32(r32(upflow[layer]) / r32(dlayr[m])))
                sw_inf[m] = r32(r32(sw_inf[m]) - r32(r32(upflow[layer]) / r32(dlayr[m])))
                if r32(sw_inf[m]) > r32(sat[m]):
                    flowfix = r32(
                        min(
                            r32(abs(r32(upflow[layer]))),
                            r32(r32(r32(sw_inf[m]) - r32(sat[m])) * r32(dlayr[m])),
                        )
                    )
                    upflow[layer] = r32(r32(upflow[layer]) + r32(flowfix))
                    swtemp[layer] = r32(r32(swold) + r32(r32(upflow[layer]) / r32(dlayr[layer])))
                    swtemp[m] = r32(r32(swtemp[m]) - r32(r32(flowfix) / r32(dlayr[m])))
            else:  # No downward flow out of a layer below its lower limit
                upflow[layer] = 0.0

    for layer in range(1, nlayr + 1):
        swdeltu[layer] = r32(r32(swtemp[layer]) - r32(sw[layer]))
    return upflow, swdeltu


@soil_kernel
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
    # WTDEPT interpolates in REAL before OPWBAL applies NINT. A fraction
    # computed in double can put an exact half centimetre on the wrong side.
    tol = r32(0.95)
    below = 0.0
    for layer in range(nlayr, 0, -1):
        lower = r32(dul[layer])
        water = r32(r32(sw[layer]) - lower)
        span = r32(r32(sat[layer]) - lower)
        if span == 0.0:
            raise ZeroDivisionError(
                f"the saturation of soil layer {layer} is its drained upper limit ({lower:.3f}): "
                "DSSAT-CSM stops with a floating point exception (WTDEPT)"
            )
        fraction = min(max(0.0, r32(water / span)), 1.0)
        if fraction > tol:
            # Only the next saturated layer is needed for interpolation.
            below = fraction
            continue
        thickness = r32(r32(dlayr[layer]) * fraction)
        if layer < nlayr:
            factor = r32(r32(below - tol) / r32(1.0 - tol))
            thickness = r32(thickness * min(max(0.0, factor), 1.0))
        return r32(r32(ds[layer]) - thickness)
    return wtdep
