"""Allocate root growth and senescence over the penetrated soil layers.

Fortran sources: Plant/CROPGRO/ROOTS.for, Plant/CROPGRO/NUPTAK.for, Plant/CROPGRO/NFIX.for.
"""

from collections.abc import Callable
from math import exp, sqrt

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv, curv_real, tabex

from .state import EMERG, State


def _advance_front(s: State, layer: int, real: Callable[[float], float]) -> None:
    """Apply ROOTS.for at the first layer containing the root tip.

    Any positive new length permits extension. Its magnitude never scales
    the depth increment. The surface layer bypasses both stress factors.
    """
    c = s.roots
    if s.wr[layer] <= 0.0 or c.rlnew <= 0.0:
        return
    advance = real(s.dtx * c.rfac2)
    if layer > 1:
        stress = real(1.0 - max(s.swfac, real(0.40)))
        factor = real(1.0 + real(0.25 * stress))
        advance = real(real(advance * min(c.swdf, c.swexf)) * factor)
    s.rtdep = min(real(s.rtdep + advance), c.depmax)


def roots(s: State, phase: Phase | int) -> None:
    """Allocate root growth and senescence over the penetrated soil layers."""
    c = s.roots
    if phase == Phase.RUNINIT:
        c.depmax = s.ds[s.nlayr]
    elif phase == Phase.SEASINIT:
        s.srdot = 0.0
        s.rlv = [0.0] * 21
        s.rtdep = 0.0
        s.senrt = [0.0] * 21
        c.sumex = 0.0
        c.sumrl = 0.0
        s.satfac = 0.0
        s.trlv = 0.0
        if s.crop != "FA":
            c.rfac2 = tabex(c.yrtfac, c.xrtfac, 0.0, 4)
        c.cumrootmass = 0.0
    elif phase == EMERG:
        inroot(s)
        c.rfac3 = c.rfac1
        s.trlv = 0.0
        for l in range(1, s.nlayr + 1):
            s.trlv = s.trlv + s.rlv[l] * s.dlayr[l]
        c.cumrootmass = s.wtnew * s.frrt * s.pltpop * 10.0
    elif phase == Phase.INTEGR:
        c.rfac2 = tabex(c.yrtfac, c.xrtfac, s.vstage, 4)
        # ROOTS converts the REAL dry mass increment to length before
        # distributing it. The resulting layer densities also drive methane flux.
        length = single(single(s.wrdotn) * c.rfac1)
        c.rlnew = single(length / 10000.0)
        c.cgrrt = s.agrrt * s.wrdotn
        for l in range(1, s.nlayr + 1):
            c.rrlf[l] = 0.0
            c.rlsen[l] = 0.0
            c.rlgrw[l] = 0.0
            c.mrespr[l] = 0.0
            c.grespr[l] = 0.0
            c.resps[l] = 0.0
        if s.rtwt - s.wrdotn >= 0.0001 and s.trlv >= 0.00001:
            c.rfac3 = s.trlv * 10000.0 / s.rtwt
        else:
            c.rfac3 = c.rfac1
        if c.rtwtmin > 0.0:
            c.trlv_min = c.rtwtmin * c.rfac3 / 1.0e4
        else:
            c.trlv_min = 0.0
        # ROOTS makes these branch decisions on REAL values. A double-precision
        # residue must not move the root front into an impenetrable layer or
        # turn on senescence at the minimum retained root length.
        front = single(s.rtdep)
        boundary = 0.0
        front_delta = 0.0
        can_senesce = single(single(s.trlv) + c.rlnew) > single(c.trlv_min)
        density_limit = single(c.rldsm)
        c.trldf = 0.0
        c.cumdep = 0.0
        c.sumex = 0.0
        c.sumrl = 0.0
        c.rlv_ws = [0.0] * 21
        c.rlsen = [0.0] * 21
        for l in range(1, s.nlayr + 1):
            c.l1 = l
            c.cumdep = c.cumdep + s.dlayr[l]
            c.swdf = 1.0
            c.swexf = 1.0
            if s.iswwat == "Y":
                if s.sat[l] - s.sw[l] < c.pormin:
                    c.swexf = (s.sat[l] - s.sw[l]) / c.pormin
                    c.swexf = min(c.swexf, 1.0)
                c.sumex = c.sumex + s.dlayr[l] * s.rlv[l] * (1.0 - c.swexf)
                c.sumrl = c.sumrl + s.dlayr[l] * s.rlv[l]
                c.esw[l] = s.dul[l] - s.ll[l]
                if s.sw[l] - s.ll[l] < 0.25 * c.esw[l]:
                    c.swdf = (s.sw[l] - s.ll[l]) / (0.25 * c.esw[l])
                    c.swdf = max(c.swdf, 0.0)
            c.rtsurv = min(1.0, (1.0 - c.rtsdf * (1.0 - c.swdf)), (1.0 - c.rtexf * (1.0 - c.swexf)))
            if can_senesce and single(s.rlv[l]) > density_limit:
                c.rlv_ws[l] = s.rlv[l] * (1.0 - c.rtsurv)
            else:
                c.rlv_ws[l] = 0.0
            c.rldf[l] = s.wr[l] * s.dlayr[l] * min(c.swdf, c.swexf)
            # CUMDEP accumulates the layer widths in REAL before each comparison.
            boundary = single(boundary + single(s.dlayr[l]))
            if boundary < front:
                c.trldf = c.trldf + c.rldf[l]
            else:
                if boundary == front:
                    s.rtdep = c.cumdep = boundary
                _advance_front(s, l, float)
                # SOILDYN updates DS between RATE and INTEGR, but RATE's
                # thicknesses still define the continuous water and root fluxes.
                # Track the change of penetrated length at the moving boundary
                # for the discrete mineral-availability decision in NUPTAK.
                if s.ds[l] > 0.0 and s.iswnit == "Y":
                    front_delta = c.rldf[l] * (c.cumdep - s.ds[l]) / s.dlayr[l]
                c.rldf[l] = c.rldf[l] * (1.0 - (c.cumdep - s.rtdep) / s.dlayr[l])
                c.trldf = c.trldf + c.rldf[l]
                break
        if c.sumrl > 0.0:
            s.satfac = c.sumex / c.sumrl
        else:
            s.satfac = 0.0
        s.srdot = 0.0
        c.rlsentot = 0.0
        for l in range(1, c.l1 + 1):
            if c.trldf < 0.00001:
                c.rrlf[l] = 1.0
            else:
                c.rrlf[l] = c.rldf[l] / c.trldf
            c.mrespr[l] = (
                (s.rlv[l] / c.rfac1 * s.ro * s.dlayr[l] * 100.0 + c.rrlf[l] * s.frrt * s.pg * s.rp)
                * 44.0
                / 30.0
            )
            c.grespr[l] = c.rrlf[l] * (c.cgrrt - s.wrdotn) * 44.0 / 30.0
            c.resps[l] = c.mrespr[l] + c.grespr[l]
            c.rlgrw[l] = c.rrlf[l] * c.rlnew / s.dlayr[l]
            if can_senesce:
                c.rlsen[l] = s.rlv[l] * c.rtsen * s.dtx
            else:
                c.rlsen[l] = 0.0
            if s.rlv[l] - c.rlsen[l] - c.rlv_ws[l] + c.rlgrw[l] < 0.0:
                c.rlsen[l] = s.rlv[l] + c.rlgrw[l] - c.rlv_ws[l]
            c.rlsentot = c.rlsentot + (c.rlsen[l] + c.rlv_ws[l]) * s.dlayr[l]
        if c.rlsentot > 1.0e-6 and s.trlv + c.rlnew - c.rlsentot < c.trlv_min:
            c.factor = (s.trlv + c.rlnew - c.trlv_min) / c.rlsentot
            c.factor = max(0.0, min(1.0, c.factor))
            c.rlsen = [value * c.factor for value in c.rlsen]
            c.rlv_ws = [value * c.factor for value in c.rlv_ws]
        s.trlv = 0.0
        for l in range(1, s.nlayr + 1):
            if s.iswnit == "Y":
                _front_density(s, l, front_delta)
            s.rlv[l] = s.rlv[l] + c.rlgrw[l] - c.rlsen[l] - c.rlv_ws[l]
            s.trlv = s.trlv + s.rlv[l] * s.dlayr[l]
            s.senrt[l] = (c.rlsen[l] + c.rlv_ws[l]) * s.dlayr[l] / c.rfac3 * 1.0e5
            s.senrt[l] = max(s.senrt[l], 0.0)
            s.srdot = s.srdot + s.senrt[l] / 10.0
        s.srdot = max(s.srdot, 0.0)
        c.totrootmass = s.trlv / c.rfac3 * 1.0e5
        c.cumrootmass = c.cumrootmass + s.wrdotn * 10.0 - s.srdot * 10.0


def _front_density(s: State, layer: int, delta: float) -> None:
    """Change in root density from using today's depth of the last layer.

    The two distributions allocate the same new length. Carry only their
    difference, applying the realized fractional root loss after ROOTS has
    enforced the minimum length. This estimate is used for the NUPTAK switch
    only. No extra roots enter the biomass or water balance.
    """
    c = s.roots
    density = s.nuptak.front_density
    previous = s.rlv[layer]
    loss = c.rlsen[layer] + c.rlv_ws[layer]
    if previous > 0.0:
        density[layer] *= max(0.0, 1.0 - loss / previous)
    else:
        density[layer] = 0.0
    if delta and min(c.trldf, c.trldf + delta) >= 0.00001:
        weight = c.rldf[layer] + (delta if layer == c.l1 else 0.0)
        difference = weight / (c.trldf + delta) - c.rrlf[layer]
        density[layer] += difference * c.rlnew / s.dlayr[layer]


def inroot(s: State) -> None:
    """Distribute seedling root length down to the initial rooting depth."""
    c = s.inroot
    s.rtdep = s.roots.rtdepi
    c.cumdep = 0.0
    for l in range(1, s.nlayr + 1):
        s.rlv[l] = 0.0
    for l in range(1, s.nlayr + 1):
        c.dep = min(s.rtdep - c.cumdep, s.dlayr[l])
        c.rlinit = s.wtnew * s.frrt * s.pltpop * s.roots.rfac1 * c.dep / (s.rtdep * 10000)
        c.cumdep = c.cumdep + c.dep
        s.rlv[l] = c.rlinit / s.dlayr[l]
        if c.cumdep >= s.rtdep:
            break


_MINERAL_EXPONENT = single(-0.08)
_MINERAL_THRESHOLD = single(0.04)


def _mineral_available(ppm: float) -> bool:
    """Evaluate the NUPTAK availability switch in Fortran REAL precision."""
    argument = single(_MINERAL_EXPONENT * single(ppm))
    return single(1.0 - single(exp(argument))) >= _MINERAL_THRESHOLD


def nuptak(s: State, phase: Phase | int) -> None:
    """Calculate uptake of nitrate and ammonium by soil layer."""
    c = s.nuptak
    if phase == Phase.SEASINIT:
        c.front_density = [0.0] * 21
        c.front_no3 = [0.0] * 21
        s.trno3u = 0.0
        s.trnh4u = 0.0
        s.trnu = 0.0
        s.unh4 = [0.0] * 21
        s.uno3 = [0.0] * 21
    elif phase == Phase.INTEGR:
        s.trnu = 0.0
        s.trno3u = 0.0
        s.trnh4u = 0.0
        c.nuf = 0.0
        c.xmin = 0.0
        for l in range(1, s.nlayr + 1):
            c.rno3u[l] = 0.0
            c.rnh4u[l] = 0.0
            s.unh4[l] = 0.0
            s.uno3[l] = 0.0
            c.sno3[l] = s.no3[l] / s.kg2ppm[l]
            c.snh4[l] = s.nh4[l] / s.kg2ppm[l]
        c.andem = (s.ndmtot - s.ndmsdr) * 10.0
        if c.andem > 1.0e-9:
            for l in range(1, s.nlayr + 1):
                if s.rlv[l] > 1.0e-6:
                    c.fnh4 = 1.0 - exp(-0.08 * s.nh4[l])
                    c.fno3 = 1.0 - exp(-0.08 * s.no3[l])
                    # A small difference in cumulative extraction can decide
                    # whether the layer contributes at all. Use the moving
                    # front for that decision, retaining the actual mineral
                    # stocks for the flux and for both availability limits.
                    concentration = max(0.0, s.no3[l] + c.front_no3[l] * s.kg2ppm[l])
                    if not _mineral_available(concentration):
                        c.fno3 = 0.0
                    elif concentration != s.no3[l] and not _mineral_available(s.no3[l]):
                        c.fno3 = 1.0 - exp(-0.08 * concentration)
                    c.fno3 = min(c.fno3, 1.0)
                    if not _mineral_available(s.nh4[l]):
                        c.fnh4 = 0.0
                    c.fnh4 = min(c.fnh4, 1.0)
                    c.smdfr = (s.sw[l] - s.ll[l]) / (s.dul[l] - s.ll[l])
                    if s.sw[l] > s.dul[l]:
                        c.smdfr = 1.0 - (s.sw[l] - s.dul[l]) / (s.sat[l] - s.dul[l])
                    c.smdfr = max(c.smdfr, 0.1)
                    c.rfac = s.rlv[l] * sqrt(c.smdfr) * s.dlayr[l] * 100.0
                    c.rno3u[l] = c.rfac * c.fno3 * c.rtno3
                    c.rnh4u[l] = c.rfac * c.fnh4 * c.rtnh4
                    c.rno3u[l] = max(0.0, c.rno3u[l])
                    c.rnh4u[l] = max(0.0, c.rnh4u[l])
                    s.trnu = s.trnu + c.rno3u[l] + c.rnh4u[l]
            c.andem = min(c.andem, s.trnu)
            if s.trnu > 0.0:
                c.nuf = c.andem / s.trnu
                for l in range(1, s.nlayr + 1):
                    if s.rlv[l] > 0.0:
                        s.uno3[l] = c.rno3u[l] * c.nuf
                        s.unh4[l] = c.rnh4u[l] * c.nuf
                        c.xmin = 0.25 / s.kg2ppm[l]
                        c.mxno3u = max(0.0, (c.sno3[l] - c.xmin))
                        s.uno3[l] = min(s.uno3[l], c.mxno3u)
                        if s.uno3[l] > 0.0:
                            _front_extraction(s, l)
                        c.xmin = 0.5 / s.kg2ppm[l]
                        c.mxnh4u = max(0.0, (c.snh4[l] - c.xmin))
                        s.unh4[l] = min(s.unh4[l], c.mxnh4u)
                        s.trno3u = s.trno3u + s.uno3[l]
                        s.trnh4u = s.trnh4u + s.unh4[l]
                s.trno3u = s.trno3u / 10.0
                s.trnh4u = s.trnh4u / 10.0
                s.trnu = s.trno3u + s.trnh4u


def _front_extraction(s: State, layer: int) -> None:
    """Accumulate the effect of the moving front on available nitrate (kg N/ha).

    Reuse today's demand fraction and water limitation. Adjust only the
    density and the concentration terms of the uptake equation. The soil
    receives UNO3 exactly once, irrespective of this diagnostic.
    """
    c = s.nuptak
    delta = c.front_no3[layer]
    if not delta and not c.front_density[layer]:
        return
    available = max(0.0, c.mxno3u + delta)
    concentration = max(0.0, s.no3[layer] + delta * s.kg2ppm[layer])
    density = max(0.0, s.rlv[layer] + c.front_density[layer])
    response = 1.0 - exp(-0.08 * concentration)
    nominal = 1.0 - exp(-0.08 * s.no3[layer])
    if nominal > 0.0:
        uptake = c.rno3u[layer] * c.nuf * density / s.rlv[layer] * response / nominal
        c.front_no3[layer] += s.uno3[layer] - min(available, uptake)


def nfix(s: State, phase: Phase | int) -> None:
    """Compute nodule growth, loss and symbiotic nitrogen fixation."""
    c = s.nfix
    if phase == Phase.SEASINIT:
        s.cnod = 0.0
        s.dwnod = 0.0
        s.dwnoda = 0.0
        s.ndth = 0.0
        s.nfixn = 0.0
        s.nodgr = 0.0
        s.wtnfx = 0.0
        c.sdwnod = 0
        s.sennod = [0.0] * 21
        c.dnod = 30.0
    elif phase == Phase.INTEGR:
        _fixation(s, float)


def _fixation(s: State, real: Callable[[float], float]) -> None:
    """NFIX.for daily budget in source order.

    The coupled model carries continuous pools in double precision. Passing
    `single` replays one call at the precision of a DSSAT REAL trace, including
    intermediate products. Both use REAL at the nodule mass and carbon
    stress thresholds.
    """
    c = s.nfix
    response = curv_real if real is single else curv
    n_fraction = real(0.16)
    ctonod, cnodmn, agrnod = real(s.ctonod), real(s.cnodmn), real(s.agrnod)
    if c.sdwnod < 1:
        s.dwnod = real(real(c.dwnodi) * real(s.pltpop))
        c.sdwnod = 1
        s.dwnoda = s.dwnod
        s.wtnfx = real(real(s.dwnoda * n_fraction) * real(c.pronod))
        for j in range(1, 9):
            c.swmem[j] = 1.0
    dwnod = real(s.dwnod)
    c.acstf = c.acstg = c.dsw = c.fldsum = 0.0
    c.cnfact = 1.0
    if single(dwnod) > single(1.0e-4):
        c.frcnm = real(ctonod / dwnod)
        if single(single(ctonod) / single(dwnod)) < single(c.cnodcr):
            c.cnfact = real(c.frcnm / real(c.cnodcr))
    c.layerfrac = [0.0] * 21
    c.dswp = 0.0
    c.dnod = 50.0
    for i in range(1, s.nlayr + 1):
        thickness = real(s.dlayr[i])
        c.flayr = 1.0
        c.dsw = real(c.dsw + thickness)
        if c.dsw > c.dnod:
            c.flayr = real(real(c.dnod - real(c.dsw - thickness)) / thickness)
        depth = real(thickness * c.flayr)
        fix = response(c.typfxt, *c.fnfxt[1:5], s.st[i])
        grow = response(c.typngt, *c.fnngt[1:5], s.st[i])
        c.acstf = real(c.acstf + real(depth * fix))
        c.acstg = real(c.acstg + real(depth * grow))
        c.epors = max(real(real(s.sat[i]) - real(s.sw[i])), 0.0)
        flood = response(c.typfxw, *c.fnfxw[1:5], c.epors)
        c.fldsum = real(c.fldsum + real(depth * flood))
        if i == 1:
            c.layerfrac[1] = real(c.dsw / c.dnod)
        else:
            c.layerfrac[i] = real(real(real(c.dsw - c.dswp) * c.flayr) / c.dnod)
        c.dswp = c.dsw
        if c.flayr < 1.0:
            break
    c.tnfix = real(c.acstf / c.dnod)
    c.tngro = real(c.acstg / c.dnod)
    c.fldact = real(c.fldsum / c.dnod)
    c.swfact = response(c.typfxd, *c.fnfxd[1:5], s.turfac)
    c.nfxage = response(c.typfxa, *c.fnfxa[1:5], s.dxr57)
    for j in range(8, 1, -1):
        c.swmem[j] = c.swmem[j - 1]
    c.swmem[1] = c.swfact
    c.swmem8 = 0.0
    for j in range(1, 9):
        c.swmem8 = real(c.swmem8 + c.swmem[j])
    c.swmem8 = real(c.swmem8 / 8)
    c.cleft = real(ctonod - cnodmn)
    c.snact = real(real(c.snactm) * real(c.efnfix))
    stress = real(max(1.0 - c.fldact, 1.0 - c.swfact, 1.0 - c.cnfact))
    c.rndth = real(real(c.ndthmx) * stress)
    s.ndth = real(min(1.0, c.rndth) * dwnod)
    for i in range(1, s.nlayr + 1):
        s.sennod[i] = real(real(s.ndth * c.layerfrac[i]) * 10.0)

    rfixn = real(c.rfixn)
    if s.das < s.nr7:
        carbon_limit = real(real(c.cleft * n_fraction) / rfixn)
        c.pnfixn = real(min(carbon_limit, real(dwnod * c.snact)) * c.tnfix)
        s.nfixn = real(c.pnfixn * min(c.swfact, c.swmem8, c.fldact))
    else:
        c.pnfixn = 0.0
        s.nfixn = 0.0
    c.pcsfix = real(real(c.pnfixn / n_fraction) * rfixn)
    c.cusfix = real(real(s.nfixn / n_fraction) * rfixn)
    c.cnofix = real(c.pcsfix - c.cusfix)
    leftover = real(real(c.cleft - c.cusfix) - real(real(0.9) * c.cnofix))
    c.cleft = real(max(0.0, leftover) + cnodmn)
    if s.das < s.nr7:
        c.nodrgr = real(real(real(c.nodrgm) * real(c.efnfix)) * real(c.efinoc))
    else:
        c.nodrgr = 0.0
    growth = min(real(c.cleft / agrnod), real(dwnod * c.nodrgr))
    growth = real(real(growth * c.tngro) * min(c.swfact, c.fldact))
    s.nodgr = real(growth * c.nfxage)
    c.cnodgr = real(s.nodgr * agrnod)
    s.cnod = real(c.cusfix + c.cnodgr)
