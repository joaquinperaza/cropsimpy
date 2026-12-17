"""Movement of nitrate and urea between soil layers with the water (DSSAT-CSM ``NFLUX``).

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/Inorganic_N/NFLUX.for`` (``NFLUX``).
"""

from collections.abc import Sequence
from math import inf

from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel

UREA = 1  # Sources of nitrogen that move with the water (``NSOURCE``)
NITRATE = 2


@soil_kernel
def nflux(
    adcoef: Sequence[float],
    bd: Sequence[float],
    dlayr: Sequence[float],
    drn: Sequence[float],
    dul: Sequence[float],
    upflow: Sequence[float],
    nlayr: int,
    norig: Sequence[float],
    nsource: int,
    sw: Sequence[float],
    dltn: list[float],
    tdfc: float = 0.0,
    tdlno: int = -99,
) -> tuple[float, float]:
    """Add to ``dltn`` the change of each layer with the flow of water, kg N/ha.

    ``norig`` is the nitrate or the urea of the layers before the flow, ``drn`` the drainage out
    of each layer and ``upflow`` the unsaturated flow out of its top (cm/d, positive upward).
    ``tdlno`` is the layer of the tile drains, if the field has them, and ``tdfc`` the flow
    through them: DSSAT-CSM passes the flow accumulated since the start of the season (cm),
    not today's, so the drains take N every day once they have flowed.
    Returns the N that leaves the profile at its bottom and through the tile drains, kg N/ha.
    """
    ndown = [0.0] * (NL + 1)
    ndown_sat = [0.0] * (NL + 1)
    ndown_unsat = [0.0] * (NL + 1)
    nup = [0.0] * (NL + 2)
    frac_soln = [0.0] * (NL + 1)
    ntiledr = 0.0

    for layer in range(1, nlayr + 1):
        # Fraction of the N of the layer that is in solution and moves with the water: the
        # anion adsorption coefficient retards nitrate.
        if r32(nsource) == r32(UREA):
            frac_soln[layer] = 1.0
        else:
            frac_soln[layer] = r32(
                1.0 / r32(1.0 + r32(r32(r32(bd[layer]) * r32(adcoef[layer])) / r32(dul[layer])))
            )

        # Flow with the saturated flow of water. What comes from above is added first, so
        # that N can cross several layers in a day after a big rain.
        if r32(layer) == 1:
            ntemp = norig[layer]
        else:
            ntemp = r32(r32(norig[layer]) + r32(ndown_sat[layer - 1]))

        if r32(r32(r32(sw[layer]) * r32(dlayr[layer])) + r32(drn[layer])) > r32(0.001):
            ndown_sat[layer] = r32(
                r32(r32(max(r32(r32(ntemp) * r32(frac_soln[layer])), 0.0)) * r32(drn[layer]))
                / r32(r32(r32(sw[layer]) * r32(dlayr[layer])) + r32(drn[layer]))
            )
        else:
            ndown_sat[layer] = 0.0

        # Flow with the unsaturated flow of water, downward or upward.
        if r32(upflow[layer]) < 0.0:
            ndown_unsat[layer] = r32(
                r32(
                    r32(max(r32(r32(norig[layer]) * r32(frac_soln[layer])), 0.0))
                    * r32(abs(r32(upflow[layer])))
                )
                / r32(r32(r32(sw[layer]) * r32(dlayr[layer])) + r32(abs(r32(upflow[layer]))))
            )
        elif r32(upflow[layer]) > 0 and r32(layer) > 1:
            nup[layer] = r32(
                r32(
                    r32(max(r32(r32(norig[layer]) * r32(frac_soln[layer])), 0.0))
                    * r32(upflow[layer])
                )
                / r32(r32(r32(sw[layer]) * r32(dlayr[layer])) + r32(upflow[layer]))
            )

        ndown[layer] = r32(r32(ndown_sat[layer]) + r32(ndown_unsat[layer]))

        # The flow out of the layer is limited to what is there, less what other processes
        # already removed.
        norig_avail = r32(r32(norig[layer]) + r32(min(r32(dltn[layer]), 0.0)))
        if r32(layer) == r32(tdlno):
            # The layer of the tile drains also loses N to them.
            ntiledr = r32(
                r32(r32(max(r32(r32(norig[layer]) * r32(frac_soln[layer])), 0.0)) * r32(tdfc))
                / r32(r32(r32(sw[layer]) * r32(dlayr[layer])) + r32(tdfc))
            )
            if r32(r32(r32(ndown[layer]) + r32(nup[layer])) + r32(ntiledr)) > r32(norig_avail):
                # Unlike for the other layers, DSSAT-CSM does not check that something flows
                # before it divides. If nothing does and the layer has less than no nitrogen
                # (rounding), Fortran divides by zero and goes on with numbers that are not
                # numbers: so does this.
                if r32(r32(r32(ndown[layer]) + r32(nup[layer])) + r32(ntiledr)) == 0.0:
                    redfact = -inf
                else:
                    redfact = r32(
                        r32(norig_avail)
                        / r32(r32(r32(ndown[layer]) + r32(nup[layer])) + r32(ntiledr))
                    )
                ndown[layer] = r32(r32(ndown[layer]) * r32(redfact))
                nup[layer] = r32(r32(nup[layer]) * r32(redfact))
                ntiledr = r32(r32(ntiledr) * r32(redfact))
        elif r32(r32(ndown[layer]) + r32(nup[layer])) > r32(norig_avail) and r32(
            r32(ndown[layer]) + r32(nup[layer])
        ) > r32(1e-06):
            redfact = r32(r32(norig_avail) / r32(r32(ndown[layer]) + r32(nup[layer])))
            ndown[layer] = r32(r32(ndown[layer]) * r32(redfact))
            nup[layer] = r32(r32(nup[layer]) * r32(redfact))

    for layer in range(1, nlayr + 1):
        if r32(layer) == 1:  # There is no flow up out of the top layer.
            dltn[layer] = r32(r32(r32(dltn[layer]) - r32(ndown[layer])) + r32(nup[layer + 1]))
        elif r32(layer) == r32(nlayr):
            dltn[layer] = r32(
                r32(r32(r32(dltn[layer]) - r32(ndown[layer])) - r32(nup[layer]))
                + r32(ndown[layer - 1])
            )
        else:
            dltn[layer] = r32(
                r32(
                    r32(r32(r32(dltn[layer]) - r32(ndown[layer])) - r32(nup[layer]))
                    + r32(ndown[layer - 1])
                )
                + r32(nup[layer + 1])
            )
        if r32(layer) == r32(tdlno):
            dltn[layer] = r32(r32(dltn[layer]) - r32(ntiledr))

    # N leached below the profile, and N lost to the tile drains
    return ndown[nlayr], ntiledr
