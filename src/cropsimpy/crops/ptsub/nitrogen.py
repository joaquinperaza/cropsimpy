"""Nitrogen of SUBSTOR-Potato: the stress factors, the demand and the uptake.

Fortran sources: ``Plant/SUBSTOR-Potato/PT_NFACTO.for`` and ``PT_NUPTAK.for``. Every operation
is rounded to ``REAL``. The demands and the supply are in g/plant, the uptake of each layer in
kg/ha.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.ptsub.state import State


def nfacto(s: State) -> None:
    """Compute the critical and minimum concentrations and the stress factors (PT_NFACTO)."""
    age = f(s.xstage - 1.0)
    if s.istage == 1:
        s.tcnp = f(f(4.5 - f(0.5 * age)) / 100.0)
    else:
        s.tcnp = f(f(4.0 - f(s.xstage - 2.0)) / 100.0)
    s.tmnc = f(s.tcnp - f(0.02))
    s.rcnp = f(f(f(2.15) - f(0.5 * age)) / 100.0)

    if s.tanc >= f(f(1.1) * s.tcnp):
        s.nfac = f(s.tanc / s.tcnp)
    else:
        s.nfac = min(f(1.0 - f(f(s.tcnp - s.tanc) / f(s.tcnp - s.tmnc))), 1.0)

    s.nstres = min(s.nfac, 1.0)
    s.agefac = min(f(f(0.95) * s.nfac), 1.0)
    if s.xstage < f(1.1):
        s.nstres = 1.0
        s.agefac = 1.0
    s.nstres = max(s.nstres, f(0.1))
    s.agefac = max(s.agefac, f(0.1))


def _supply(s: State) -> tuple[float, list[float], list[float]]:
    """Return what the roots could take up, in all and of nitrate and ammonium by layer."""
    trnu = 0.0
    rno3u = [0.0] * (NL + 1)
    rnh4u = [0.0] * (NL + 1)
    for layer in range(1, s.nlayr + 1):
        rlv = s.rlv[layer]
        if rlv == 0.0:
            continue
        sw, ll, dul, sat = s.sw[layer], s.ll[layer], s.dul[layer], s.sat[layer]
        fno3 = f(1.0 - exp_real(f(f(-0.0275) * s.no3[layer])))
        fnh4 = f(1.0 - exp_real(f(f(-0.0250) * s.nh4[layer])))
        if fno3 < f(0.03):
            fno3 = 0.0
        if fnh4 < f(0.03):
            fnh4 = 0.0
        fno3 = min(fno3, 1.0)
        fnh4 = min(fnh4, 1.0)
        smdfr = max(f(f(sw - ll) / f(dul - ll)), 0.0)
        if smdfr > 1.0:
            smdfr = f(f(sat - sw) / f(sat - dul))
        rfac = f(f(f(f(rlv * smdfr) * smdfr) * s.dlayr[layer]) * 100.0)
        rno3u[layer] = f(f(rfac * fno3) * f(0.006))
        rnh4u[layer] = f(f(rfac * fnh4) * f(0.006))
        trnu = f(f(trnu + rno3u[layer]) + rnh4u[layer])
    return trnu, rno3u, rnh4u


def _part_demand(weight: float, actual: float, critical: float, growth: float) -> float:
    """Return the demand of an organ: the new growth and what the old one lacks."""
    demand = f(growth * critical)
    if not actual >= critical:
        demand = f(f(weight * f(critical - actual)) + demand)
    return max(demand, 0.0)


def _vegetative(s: State, availn: float, tndem: float, rndem: float) -> tuple[float, float, float]:
    """Share the nitrogen between the tops and the roots (stage 1).

    Returns the demand of the plant, of the tops and of the roots.
    """
    ndem = f(tndem + rndem)
    if availn >= ndem:
        # More nitrogen than the demand: the tops take up to 30 % more than theirs
        ratio = min(f(availn / ndem), f(1.3)) if ndem != 0.0 else 0.0
        tndem = f(tndem * ratio)
        return f(tndem + rndem), tndem, rndem
    # Less: only the new growth has a demand
    tndem = f(s.grotop * s.tcnp)
    rndem = f(s.grort * s.rcnp)
    ndem = f(tndem + rndem)
    if availn >= ndem:
        if ndem > 0.0:
            tndem = f(f(availn * tndem) / ndem)
            rndem = f(availn - tndem)
        else:
            tndem = rndem = 0.0
        return f(tndem + rndem), tndem, rndem
    # The nitrogen of the tops can be diluted
    stopsn = min(f(f(f(0.05) * s.topwt) * f(s.tanc - s.tmnc)), f(ndem - availn))
    if f(availn + stopsn) >= ndem:
        tndem = f(f(availn * tndem) / ndem)
        rndem = f(availn - tndem)
    else:
        grfn = f(f(availn + stopsn) / ndem) if ndem != 0.0 else 0.0
        growth = f(s.grotop + s.grort)
        s.arvcho = f(growth - f(growth * grfn))
        s.grotop = f(s.grotop * grfn)
        s.grort = f(s.grort * grfn)
        grfn = f(availn / ndem)
        tndem = f(tndem * grfn)
        rndem = f(rndem * grfn)
    return f(tndem + rndem), tndem, rndem


def _luxury(
    availn: float, ndem: float, tndem: float, rndem: float, tubdem: float
) -> tuple[float, float, float]:
    """Return the demands of tops, roots and tubers when there is more nitrogen than demand."""
    if ndem > 0.0:
        ratio = min(f(availn / ndem), 1.25)
        return f(tndem * ratio), rndem, f(tubdem * f(1.0 + f(f(ratio - 1.0) * 0.5)))
    return 0.0, 0.0, 0.0


def _tubers(
    s: State, availn: float, tndem: float, rndem: float, tubdem: float
) -> tuple[float, float, float, float]:
    """Share the nitrogen, the tubers first (stage 2).

    Returns the demand of the plant, of the tops, of the roots and of the tubers.
    """
    ndem = f(f(tubdem + tndem) + rndem)
    tubsink = f(s.tubwt / f(s.topwt + s.rtwt))
    topnusd = 0.0  # Nitrogen that the tubers take from the tops
    if availn >= ndem:
        tndem, rndem, tubdem = _luxury(availn, ndem, tndem, rndem, tubdem)
        return f(f(f(tubdem + tndem) + rndem) - topnusd), tndem, rndem, tubdem

    npart = min(f(0.5 + f(0.5 * tubsink)), 1.0)
    s.arvcho = f(s.grotub - f(s.grotub * npart))
    s.grotub = f(s.grotub * npart)
    tubdem = f(s.grotub * s.tubcnp)
    tndem = f(s.grotop * s.tcnp)
    rndem = f(s.grort * s.rcnp)
    ndem = f(f(tubdem + tndem) + rndem)
    if availn >= ndem:
        tndem, rndem, tubdem = _luxury(availn, ndem, tndem, rndem, tubdem)
    elif availn >= tubdem:
        # The tubers have theirs; the rest and the reserve of the tops grow tops and roots
        extran = f(availn - tubdem)
        needed = f(tndem + rndem)
        stopsn = min(f(f(f(0.05) * s.topwt) * f(s.tanc - s.tmnc)), f(needed - extran))
        if f(extran + stopsn) >= needed:
            tndem = f(f(extran * tndem) / needed)
            rndem = f(extran - tndem)
        else:
            grfn = f(f(extran + stopsn) / needed) if needed > 0.0 else 0.0
            growth = f(s.grotop + s.grort)
            s.arvcho = f(f(s.arvcho + growth) - f(growth * grfn))
            s.grotop = f(s.grotop * grfn)
            s.grort = f(s.grort * grfn)
            grfn = f(extran / needed)
            tndem = f(tndem * grfn)
            rndem = f(rndem * grfn)
    else:
        # Only the tubers grow, with nitrogen of the tops
        s.arvcho = f(f(s.arvcho + s.grotop) + s.grort)
        tndem = rndem = 0.0
        s.grotop = s.grort = 0.0
        stopsn = f(f(s.topwt * f(0.05)) * f(s.tanc - s.tmnc))
        if f(availn + stopsn) < tubdem:
            topnusd = stopsn
            s.topsn = f(s.topsn - stopsn)
            availn = f(availn + stopsn)
            tubsn = f(f(s.tubwt * f(0.10)) * f(s.tubanc - f(0.007)))
            if f(availn + tubsn) < tubdem:
                grfn = f(f(availn + tubsn) / tubdem)
                s.arvcho = f(f(s.arvcho + s.grotub) - f(s.grotub * grfn))
                s.grotub = f(s.grotub * grfn)
            tubdem = availn
        else:
            topnusd = f(tubdem - availn)
            s.topsn = f(s.topsn - f(tubdem - availn))
    return f(f(f(tubdem + tndem) + rndem) - topnusd), tndem, rndem, tubdem


def nuptak(s: State) -> None:
    """Take up the nitrogen and share it, and reduce the growth that lacks it (PT_NUPTAK)."""
    s.arvcho = 0.0
    s.uno3 = [0.0] * (NL + 1)
    s.unh4 = [0.0] * (NL + 1)
    trnu, rno3u, rnh4u = _supply(s)
    gm2kg = f(s.pltpop * 10.0)
    availn = f(trnu / gm2kg)

    s.tanc = f(s.topsn / s.topwt)
    tndem = _part_demand(s.topwt, s.tanc, s.tcnp, s.grotop)
    s.ranc = f(s.rootn / s.rtwt) if s.rtwt > 0.0 else 0.0
    rndem = _part_demand(s.rtwt, s.ranc, s.rcnp, s.grort)
    tubdem = 0.0
    if s.tubwt > 0.0:
        s.tubanc = f(s.tubn / s.tubwt)
        tubdem = _part_demand(s.tubwt, s.tubanc, s.tubcnp, s.grotub)

    if s.istage == 1:
        ndem, tndem, rndem = _vegetative(s, availn, tndem, rndem)
    else:
        ndem, tndem, rndem, tubdem = _tubers(s, availn, tndem, rndem, tubdem)

    andem = f(f(ndem * s.pltpop) * 10.0)
    nuf = 0.0
    if andem > 0.0:
        if trnu == 0.0:
            # PT_NUPTAK returns here: the plant keeps the nitrogen that it had
            return
        nuf = f(min(andem, trnu) / trnu)
    trnu = 0.0
    for layer in range(1, s.nlayr + 1):
        if s.rlv[layer] == 0.0:
            continue
        kg2ppm = s.kg2ppm[layer]
        # The soil keeps 0.25 ppm of nitrate and 0.5 ppm of ammonium
        no3 = f(f(s.no3[layer] / kg2ppm) - f(0.25 / kg2ppm))
        nh4 = f(f(s.nh4[layer] / kg2ppm) - f(0.5 / kg2ppm))
        s.uno3[layer] = max(0.0, min(f(rno3u[layer] * nuf), no3))
        s.unh4[layer] = max(0.0, min(f(rnh4u[layer] * nuf), nh4))
        trnu = f(f(trnu + s.uno3[layer]) + s.unh4[layer])
    trnu = f(trnu / gm2kg)

    if ndem > trnu:
        factor = f(trnu / ndem)
        tndem = f(tndem * factor)
        rndem = f(rndem * factor)
        tubdem = f(tubdem * factor)
    s.topsn = f(s.topsn + tndem)
    s.rootn = f(s.rootn + rndem)
    s.tubn = f(s.tubn + tubdem)
    s.wtnup = f(s.wtnup + f(f(trnu * s.pltpop) * 10.0))
