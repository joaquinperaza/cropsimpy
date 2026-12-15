"""Nitrogen of the maize plant: stress factors and uptake.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices.

Fortran source: ``Plant/CERES-Maize/MZ_NFACTO.for``, ``MZ_NUPTAK.for`` and ``MZ_KUPTAK.for``.
"""

from math import exp

from cropsimpy.core.fortran import NL
from cropsimpy.crops.mzcer.state import State


def nfacto_seasinit(s: State) -> None:
    """Start the season without nitrogen stress (``MZ_NFACTO``, ``SEASINIT``)."""
    s.nstres = 1.0
    s.agefac = 1.0
    s.ndef3 = 1.0
    s.nfac = 1.0


def nfacto(s: State) -> None:
    """Compute the nitrogen stress factors from the N concentration of the tops (``MZ_NFACTO``).

    The stress grows as the concentration ``tanc`` falls from the critical one ``tcnp`` towards
    the minimum ``tmnc``.
    """
    s.nfac = 1.0 - (s.tcnp - s.tanc) / (s.tcnp - s.tmnc)
    s.nfac = min(s.nfac, 1.0)
    s.nfac = max(s.nfac, 0.001)

    # Factor that reduces leaf expansion
    s.agefac = 1.0
    s.agefac = s.nfac
    s.agefac = min(s.agefac, 1.0)

    # The number of grains per plant is less sensitive to N stress.
    s.ndef3 = 1.0
    if s.nfac < 0.8:
        s.ndef3 = 0.2 + s.nfac
    s.ndef3 = min(s.ndef3, 1.0)

    # Factor that reduces photosynthesis
    s.nstres = 1.0
    s.nstres = s.nfac * 1.2 + 0.2
    if s.nfac > 0.5:
        s.nstres = s.nfac * 0.4 + 0.6


def nuptak(s: State) -> None:
    """Take up nitrogen from the soil and give it to tops and roots (``MZ_NUPTAK``).

    It also computes the roots that senesce today, and their nitrogen and lignin, layer by
    layer.
    """
    nlayr = s.nlayr
    rlv = s.rlv
    dlayr = s.dlayr
    kg2ppm = s.kg2ppm
    no3 = s.no3
    nh4 = s.nh4

    trnlos = 0.0
    if s.rtwt > 0.0:
        s.ranc = s.rootn / s.rtwt
    if s.stovwt > 0.0:
        s.tanc = s.stovn / s.stovwt
    trlv = 0.0
    drootn = 0.0
    dstovn = 0.0
    s.trnu = 0.0
    l1 = 0
    s.unh4 = [0.0] * (NL + 1)
    s.uno3 = [0.0] * (NL + 1)
    rno3u = [0.0] * (NL + 1)
    rnh4u = [0.0] * (NL + 1)
    sno3 = [0.0] * (NL + 1)
    snh4 = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        trlv = trlv + rlv[layer] * dlayr[layer]
        sno3[layer] = no3[layer] / kg2ppm[layer]
        snh4[layer] = nh4[layer] / kg2ppm[layer]

    # N demand of the new growth of tops (g N/plant)
    if s.pdwi == 0.0:
        s.pdwi = 1.0
    dng = s.pdwi * s.tcnp
    if s.xstage <= 1.2:
        dng = 0.0

    # N demand of tops and roots (g N/plant), and of the crop (kg N/ha)
    tndem = s.stovwt * (s.tcnp - s.tanc) + dng
    rndem = s.rtwt * (s.rcnp - s.ranc) + s.pgrort * s.rcnp
    ndem = tndem + rndem
    andem = ndem * s.pltpop * 10.0

    # Potential N supply of the layers with roots
    for layer in range(1, nlayr + 1):
        if rlv[layer] != 0.0:
            l1 = layer
            # Factor for the water content of the layer
            smdfr = (
                1.5 - 6.0 * ((s.sw[layer] - s.ll[layer]) / (s.sat[layer] - s.ll[layer]) - 0.5) ** 2
            )
            smdfr = max(smdfr, 0.0)
            smdfr = min(smdfr, 1.0)
            rfac = 1.0 - exp(-8.0 * rlv[layer])
            fnh4 = s.shf[layer] * 0.075
            fno3 = s.shf[layer] * 0.075
            rnh4u[layer] = rfac * smdfr * fnh4 * (nh4[layer] - 0.5) * dlayr[layer]
            rno3u[layer] = rfac * smdfr * fno3 * no3[layer] * dlayr[layer]
            rnh4u[layer] = max(rnh4u[layer], 0.0)
            rno3u[layer] = max(rno3u[layer], 0.0)
            s.trnu = s.trnu + rno3u[layer] + rnh4u[layer]

    # Factor that reduces the uptake to the level of the demand
    if andem <= 0.0:
        s.trnu = 0.0
        nuf = 0.0
    else:
        andem = min(andem, s.trnu)
        if s.trnu == 0.0:
            # Nothing to take up: tops and roots keep their nitrogen and no root senesces.
            return
        nuf = andem / s.trnu
        s.trnu = 0.0

    # N uptake of the layers with roots (kg N/ha)
    for layer in range(1, l1 + 1):
        s.uno3[layer] = rno3u[layer] * nuf
        s.unh4[layer] = rnh4u[layer] * nuf
        xmin = 0.25 / kg2ppm[layer]
        s.uno3[layer] = min(s.uno3[layer], sno3[layer] - xmin)
        s.uno3[layer] = max(s.uno3[layer], 0.0)
        xmin = 0.5 / kg2ppm[layer]
        s.unh4[layer] = min(s.unh4[layer], snh4[layer] - xmin)
        s.unh4[layer] = max(s.unh4[layer], 0.0)
        s.trnu = s.trnu + s.uno3[layer] + s.unh4[layer]  # kg N/ha

    if s.pltpop > 0.0:
        s.trnu = s.trnu / (s.pltpop * 10.0)  # g N/plant
    else:
        s.trnu = 0.0

    # Stover and root N
    if ndem > s.trnu:
        xndem = s.trnu
        factor = xndem / ndem
        ndem = xndem
        tndem = tndem * factor
        rndem = rndem * factor

    if ndem <= 0.0 or s.trnu <= 0.0:
        dstovn = 0.0
        drootn = 0.0
    else:
        # Roots senesce at 0.5% a day.
        for layer in range(1, l1 + 1):
            rnloss = s.ranc * s.rtwt * 0.005 * s.pltpop * rlv[layer] * dlayr[layer] / trlv
            # N in the senesced roots (kg/ha), and their mass from that N
            s.senesce_rese[layer] = rnloss * 10.0
            if s.ranc > 0.0:
                s.senesce_reswt[layer] = s.senesce_rese[layer] / s.ranc
            else:
                s.senesce_reswt[layer] = s.senesce_rese[layer] * 10.0 / 0.40
            s.senesce_reslig[layer] = s.senesce_reswt[layer] * s.pligrt
            trnlos = trnlos + rnloss
        # Take the N lost with the roots off what tops and roots gain.
        if ndem > 0.0 and s.pltpop > 0.0:
            dstovn = tndem / ndem * s.trnu - s.ptf * trnlos / s.pltpop
            drootn = rndem / ndem * s.trnu - (1.0 - s.ptf) * trnlos / s.pltpop

    s.stovn = s.stovn + dstovn
    if s.stovwt > 0.0:
        s.tanc = s.stovn / s.stovwt
    s.rootn = s.rootn + drootn
    if s.rtwt > 0.1 * s.rtwt and s.rtwt > 0.0:
        s.ranc = s.rootn / (s.rtwt - 0.01 * s.rtwt)


def kuptak(s: State) -> None:
    """The potassium uptake and stress of the crop (``MZ_KUPTAK``).

    The crop takes up as much K from each layer as N, if the soil has it; the stress is the
    K taken up over the N taken up. Without the potassium model (``ISWPOT`` not Y) there is
    no uptake and no stress. DSSAT-CSM v4.8.6.4 stops every run that asks for potassium
    (`cropsimpy.core.simulation`), so the uptake is never computed in a run of DSSAT.
    """
    s.kuptake = [0.0] * (NL + 1)
    if s.iswpot != "Y":
        s.kstres = 1.0
        return
    for layer in range(1, s.nlayr + 1):
        s.kuptake[layer] = min(s.unh4[layer] + s.uno3[layer], s.ski_avail[layer])
        s.kuptake[layer] = max(s.kuptake[layer], 0.0)
    # SUM of the arrays, over all of their elements
    kuptake_tot = 0.0
    nh4_tot = 0.0
    no3_tot = 0.0
    for layer in range(1, NL + 1):
        kuptake_tot = kuptake_tot + s.kuptake[layer]
        nh4_tot = nh4_tot + s.unh4[layer]
        no3_tot = no3_tot + s.uno3[layer]
    nuptake_tot = nh4_tot + no3_tot
    if nuptake_tot > 1.0e-6:
        s.kstres = kuptake_tot / nuptake_tot
    else:
        s.kstres = 1.0
