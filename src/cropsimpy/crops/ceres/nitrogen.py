"""Nitrogen uptake of the CERES crops: ``MZ_NUPTAK`` and ``SG_NUPTAK``.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices.

``SG_NUPTAK`` is ``MZ_NUPTAK`` statement by statement, but for the nitrogen that the crop
loses with its senesced roots (``TRNLOS``, kg N/ha times 0.1). Maize takes it off what tops
and roots gain divided by the plant population, sorghum divided by ten times the
population:

```fortran
DSTOVN = TNDEM / NDEM*TRNU-      PTF*TRNLOS/(PLTPOP)        ! MZ_NUPTAK
DSTOVN = TNDEM / NDEM*TRNU-      PTF*TRNLOS/(PLTPOP*10.0)   ! SG_NUPTAK
```

and the same for ``DROOTN``. `nuptak` takes that factor of the population as an argument.

Fortran source: ``Plant/CERES-Maize/MZ_NUPTAK.for`` and ``Plant/CERES-Sorghum/SG_NUPTAK.for``.
"""

from typing import Any

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as exp


def nuptak(s: Any, trnlos_factor: float = 1.0) -> None:
    """Take up nitrogen from the soil and give it to tops and roots (``MZ_NUPTAK``).

    It also computes the roots that senesce today, and their nitrogen and lignin, layer by
    layer.

    ``trnlos_factor`` multiplies the plant population that divides the nitrogen lost with the
    senesced roots: 1.0 in ``MZ_NUPTAK`` (``TRNLOS/(PLTPOP)``, the default) and 10.0 in
    ``SG_NUPTAK`` (``TRNLOS/(PLTPOP*10.0)``). Nothing else differs between the two routines.
    """
    nlayr = s.nlayr
    rlv = s.rlv
    dlayr = s.dlayr
    kg2ppm = s.kg2ppm
    no3 = s.no3
    nh4 = s.nh4

    trnlos = 0.0
    if s.rtwt > 0.0:
        s.ranc = f(s.rootn / s.rtwt)
    if s.stovwt > 0.0:
        s.tanc = f(s.stovn / s.stovwt)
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
        trlv = f(trlv + f(rlv[layer] * dlayr[layer]))
        sno3[layer] = f(no3[layer] / kg2ppm[layer])
        snh4[layer] = f(nh4[layer] / kg2ppm[layer])

    # N demand of the new growth of tops (g N/plant)
    if s.pdwi == 0.0:
        s.pdwi = 1.0
    dng = f(s.pdwi * s.tcnp)
    if s.xstage <= f(1.2):
        dng = 0.0

    # N demand of tops and roots (g N/plant), and of the crop (kg N/ha)
    tndem = f(f(s.stovwt * f(s.tcnp - s.tanc)) + dng)
    rndem = f(f(s.rtwt * f(s.rcnp - s.ranc)) + f(s.pgrort * s.rcnp))
    ndem = f(tndem + rndem)
    andem = f(f(ndem * s.pltpop) * 10.0)

    # Potential N supply of the layers with roots
    for layer in range(1, nlayr + 1):
        if rlv[layer] != 0.0:
            l1 = layer
            # Factor for the water content of the layer
            smdfr = f(
                1.5
                - f(
                    6.0
                    * f(
                        f(f(f(s.sw[layer] - s.ll[layer]) / f(s.sat[layer] - s.ll[layer])) - 0.5)
                        ** 2
                    )
                )
            )
            smdfr = max(smdfr, 0.0)
            smdfr = min(smdfr, 1.0)
            rfac = f(1.0 - exp(f(-8.0 * rlv[layer])))
            fnh4 = f(s.shf[layer] * f(0.075))
            fno3 = f(s.shf[layer] * f(0.075))
            rnh4u[layer] = f(f(f(f(rfac * smdfr) * fnh4) * f(nh4[layer] - 0.5)) * dlayr[layer])
            rno3u[layer] = f(f(f(f(rfac * smdfr) * fno3) * no3[layer]) * dlayr[layer])
            rnh4u[layer] = max(rnh4u[layer], 0.0)
            rno3u[layer] = max(rno3u[layer], 0.0)
            s.trnu = f(f(s.trnu + rno3u[layer]) + rnh4u[layer])

    # Factor that reduces the uptake to the level of the demand
    if andem <= 0.0:
        s.trnu = 0.0
        nuf = 0.0
    else:
        andem = min(andem, s.trnu)
        if s.trnu == 0.0:
            # Nothing to take up: tops and roots keep their nitrogen and no root senesces.
            return
        nuf = f(andem / s.trnu)
        s.trnu = 0.0

    # N uptake of the layers with roots (kg N/ha)
    for layer in range(1, l1 + 1):
        s.uno3[layer] = f(rno3u[layer] * nuf)
        s.unh4[layer] = f(rnh4u[layer] * nuf)
        xmin = f(0.25 / kg2ppm[layer])
        s.uno3[layer] = min(s.uno3[layer], f(sno3[layer] - xmin))
        s.uno3[layer] = max(s.uno3[layer], 0.0)
        xmin = f(0.5 / kg2ppm[layer])
        s.unh4[layer] = min(s.unh4[layer], f(snh4[layer] - xmin))
        s.unh4[layer] = max(s.unh4[layer], 0.0)
        s.trnu = f(f(s.trnu + s.uno3[layer]) + s.unh4[layer])  # kg N/ha

    if s.pltpop > 0.0:
        s.trnu = f(s.trnu / f(s.pltpop * 10.0))  # g N/plant
    else:
        s.trnu = 0.0

    # Stover and root N
    if ndem > s.trnu:
        xndem = s.trnu
        factor = f(xndem / ndem)
        ndem = xndem
        tndem = f(tndem * factor)
        rndem = f(rndem * factor)

    if ndem <= 0.0 or s.trnu <= 0.0:
        dstovn = 0.0
        drootn = 0.0
    else:
        # Roots senesce at 0.5% a day.
        for layer in range(1, l1 + 1):
            rnloss = f(
                f(f(f(f(f(s.ranc * s.rtwt) * f(0.005)) * s.pltpop) * rlv[layer]) * dlayr[layer])
                / trlv
            )
            # N in the senesced roots (kg/ha), and their mass from that N
            s.senesce_rese[layer] = f(rnloss * 10.0)
            if s.ranc > 0.0:
                s.senesce_reswt[layer] = f(s.senesce_rese[layer] / s.ranc)
            else:
                s.senesce_reswt[layer] = f(f(s.senesce_rese[layer] * 10.0) / f(0.40))
            s.senesce_reslig[layer] = f(s.senesce_reswt[layer] * s.pligrt)
            trnlos = f(trnlos + rnloss)
        # Take the N lost with the roots off what tops and roots gain.
        if ndem > 0.0 and s.pltpop > 0.0:
            # (PLTPOP) in MZ_NUPTAK, (PLTPOP*10.0) in SG_NUPTAK
            plants = s.pltpop if trnlos_factor == 1.0 else f(s.pltpop * trnlos_factor)
            dstovn = f(f(f(tndem / ndem) * s.trnu) - f(f(s.ptf * trnlos) / plants))
            drootn = f(f(f(rndem / ndem) * s.trnu) - f(f(f(1.0 - s.ptf) * trnlos) / plants))

    s.stovn = f(s.stovn + dstovn)
    if s.stovwt > 0.0:
        s.tanc = f(s.stovn / s.stovwt)
    s.rootn = f(s.rootn + drootn)
    if s.rtwt > f(f(0.1) * s.rtwt) and s.rtwt > 0.0:
        s.ranc = f(s.rootn / f(s.rtwt - f(f(0.01) * s.rtwt)))
