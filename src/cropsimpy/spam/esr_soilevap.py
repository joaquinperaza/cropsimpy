"""Evaporation from the soil by the Suleiman-Ritchie method (``MESEV = S``).

The soil evaporates from every layer, at a rate that falls with depth and that depends on how
wet the profile is; the evaporation of each layer leaves it as an upward flow.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/ESR_SoilEvap.for`` (``ESR_SoilEvap``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL
from cropsimpy.soil.soildyn import SoilProp


def esr_soilevap(
    eos: float, soilprop: SoilProp, sw: Sequence[float], swdelts: Sequence[float]
) -> tuple[float, list[float], list[float], list[float]]:
    """Return the soil evaporation of the day.

    ``eos`` is the potential soil evaporation (mm/d), ``sw`` the water content of the layers
    and ``swdelts`` its change with today's infiltration and drainage. Returns the actual
    evaporation (mm/d), that of each layer (mm/d), the change of water content of each layer
    and the upward flow from each layer (cm/d).
    """
    dlayr = soilprop.dlayr
    ds = soilprop.ds
    dul = soilprop.dul
    ll = soilprop.ll
    nlayr = soilprop.nlayr
    pmfraction = soilprop.pmfraction  # Fraction of the surface under a plastic mulch
    swad = [0.0] * (NL + 1)
    meandep = [0.0] * (NL + 1)
    swtemp = [0.0] * (NL + 1)
    es_lyr = [0.0] * (NL + 1)
    swdeltu = [0.0] * (NL + 1)

    es = 0.0

    # The profile is taken as dry (3) until it is proven wet (1): a layer of the top 100 cm
    # above the drained upper limit.
    profiletype = 3
    for layer in range(1, nlayr + 1):
        swad[layer] = 0.30 * ll[layer]  # Air-dry water content
        meandep[layer] = ds[layer] - dlayr[layer] / 2.0  # cm
        if swdelts[layer] > 0.0:
            swtemp[layer] = sw[layer] + 0.5 * swdelts[layer]
        else:
            swtemp[layer] = sw[layer] + swdelts[layer]

        if meandep[layer] < 100.0 and swtemp[layer] > dul[layer]:
            profiletype = 1

    if profiletype == 1:
        # A wet profile whose top layer has dried below a threshold is in transition (2).
        sw_threshold = (
            0.275 * dul[1] + 1.165 * dul[1] * dul[1] + (1.2 * dul[1] ** 3.75) * meandep[1]
        )
        if swtemp[1] < sw_threshold:
            profiletype = 2

    for layer in range(1, nlayr + 1):
        if profiletype == 3:
            a = 0.5 + 0.24 * dul[layer]
            b = -2.04 + 0.20 * dul[layer]
            es_coef = a * meandep[layer] ** b
        elif profiletype == 2:
            es_coef = 0.011  # For all depths
        else:
            a = 0.26
            b = -0.70
            es_coef = a * meandep[layer] ** b

        swdeltu[layer] = -(swtemp[layer] - swad[layer]) * es_coef  # mm3/mm3

        # Apply the fraction of plastic mulch coverage.
        if pmfraction > 1.0e-6:
            swdeltu[layer] = swdeltu[layer] * (1.0 - pmfraction)

        # Limit to the available water content.
        sw_avail = sw[layer] + swdelts[layer] - swad[layer]
        if -swdeltu[layer] > sw_avail:
            swdeltu[layer] = -sw_avail
        swdeltu[layer] = min(0.0, swdeltu[layer])

        es_lyr[layer] = -swdeltu[layer] * dlayr[layer] * 10.0  # mm
        es = es + es_lyr[layer]  # Sum of the profile, mm

    if es > eos:
        redfac = eos / es
        for layer in range(1, NL + 1):
            es_lyr[layer] = es_lyr[layer] * redfac
            swdeltu[layer] = swdeltu[layer] * redfac
        es = eos

    upflow = [0.0] * (NL + 1)
    upflow[nlayr] = es_lyr[nlayr] / 10.0
    for layer in range(nlayr - 1, 0, -1):
        upflow[layer] = upflow[layer + 1] + es_lyr[layer] / 10.0  # cm/d
    return es, es_lyr, swdeltu, upflow
