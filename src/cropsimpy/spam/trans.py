"""Potential transpiration of the crop.

Fortran source: ``SPAM/TRANS.for`` (``TRANS``, ``TRATIO``).
"""

from math import exp

from cropsimpy.weather.weathr import vpslop

# Crops with the C4 response of stomatal resistance to CO2. TRATIO looks the crop code up in
# this text, commas included.
_C4_CROPS = "MZ,ML,SG,SC,SW,BM,BH,BR,NP,SI"


def trans(
    co2: float,
    crop: str,
    eo: float,
    evap: float,
    ktrans: float,
    tavg: float,
    windsp: float,
    xhlai: float,
    meevp: str = "R",
    kcb: float = -99.0,
    refet: float = -99.0,
) -> float:
    """Return the potential transpiration (mm/d).

    ``eo`` is the potential evapotranspiration and ``evap`` the evaporation from the soil and
    the mulch (mm/d); ``ktrans`` is the extinction coefficient that partitions the energy.
    With the ASCE methods of evapotranspiration (``meevp`` S or T) the potential transpiration
    is the reference evapotranspiration ``refet`` times the basal crop coefficient ``kcb``
    (both -99 with the other methods), without the effect of CO2.
    """
    trat = tratio(crop, co2, tavg, windsp, xhlai)

    if kcb >= 0.0:
        eop = kcb * refet
    else:
        fdint = 1.0 - exp(-ktrans * xhlai)
        if meevp != "H":
            eop = eo * fdint
        else:
            # The hourly method reduces the transpiration of each hour with the vapor
            # pressure deficit, with two parameters, PHSV and PHTV, that only the cassava
            # model (CSYCA) gives to SPAM. With any other crop DSSAT-CSM stops here.
            raise ValueError(
                "EVAPO = H (hourly Priestley-Taylor): the VPD sensitivity parameter PHSV is "
                f"not defined for crop {crop}; only the cassava model gives it, and DSSAT-CSM "
                "stops when the crop has leaves"
            )
        eop_reduc = eop * (1.0 - trat)
        eop = eop * trat

        # Transpiration plus evaporation cannot exceed the potential evapotranspiration,
        # lowered by what a higher CO2 concentration takes off the transpiration.
        eop_max = eo - eop_reduc - evap
        eop = min(eop, eop_max)
    return max(eop, 0.0)


def tratio(crop: str, co2: float, tavg: float, windsp: float, xhlai: float) -> float:
    """Return the transpiration at the current CO2 concentration relative to that at 330 vpm."""
    if xhlai < 0.01:
        return 1.0

    # Wind speed, km/d to m/s
    uavg = windsp / 86.4
    rb = 10.0

    if crop in _C4_CROPS:
        # Stomatal resistance of C4 crops
        rlf = (1.0 / (0.0328 - 5.49e-5 * 330.0 + 2.96e-8 * 330.0**2)) + rb
        rlfc = (1.0 / (0.0328 - 5.49e-5 * co2 + 2.96e-8 * co2**2)) + rb
    else:
        rlf = 9.72 + 0.0757 * 330.0 + 10.0
        rlfc = 9.72 + 0.0757 * co2 + 10.0

    # Canopy resistances, for the leaf area index of the reference crop of FAO-56
    rl = rlf / (0.5 * 2.88)
    rlc = rlfc / (0.5 * 2.88)

    # Aerodynamic resistance (FAO-56)
    ra = 208.0 / uavg

    delta = vpslop(tavg) / 100.0
    lhv = 2500.9 - 2.345 * tavg
    gamma = 1013.0 * 1.005 / (lhv * 0.622)

    xnum = delta + gamma * (1.0 + rl / ra)
    xden = delta + gamma * (1.0 + rlc / ra)
    return xnum / xden
