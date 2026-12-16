"""Allocate root growth and senescence over the penetrated soil layers.

Fortran sources: Plant/CROPGRO/ROOTS.for, Plant/CROPGRO/NUPTAK.for, Plant/CROPGRO/NFIX.for.
"""

from collections.abc import Callable
from math import sqrt

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv_real
from cropsimpy.crops.utils import tabex_real as tabex

from ._power import exp_real as exp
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
            c.rfac2 = single(tabex(c.yrtfac, c.xrtfac, 0.0, 4))
        c.cumrootmass = 0.0
    elif phase == EMERG:
        inroot(s)
        c.rfac3 = c.rfac1
        s.trlv = 0.0
        for l in range(1, s.nlayr + 1):
            s.trlv = single(s.trlv + single(s.rlv[l] * s.dlayr[l]))
        c.cumrootmass = single(single(single(s.wtnew * s.frrt) * s.pltpop) * 10.0)
    elif phase == Phase.INTEGR:
        c.rfac2 = single(tabex(c.yrtfac, c.xrtfac, s.vstage, 4))
        # ROOTS converts the REAL dry mass increment to length before
        # distributing it. The resulting layer densities also drive methane flux.
        length = single(single(s.wrdotn) * c.rfac1)
        c.rlnew = single(length / 10000.0)
        c.cgrrt = single(s.agrrt * s.wrdotn)
        for l in range(1, s.nlayr + 1):
            c.rrlf[l] = 0.0
            c.rlsen[l] = 0.0
            c.rlgrw[l] = 0.0
            c.mrespr[l] = 0.0
            c.grespr[l] = 0.0
            c.resps[l] = 0.0
        if single(s.rtwt - s.wrdotn) >= single(0.0001) and s.trlv >= single(1e-05):
            c.rfac3 = single(single(s.trlv * 10000.0) / s.rtwt)
        else:
            c.rfac3 = c.rfac1
        if c.rtwtmin > 0.0:
            c.trlv_min = single(single(c.rtwtmin * c.rfac3) / 10000.0)
        else:
            c.trlv_min = 0.0
        # ROOTS makes these branch decisions on REAL values. A double-precision
        # residue must not move the root front into an impenetrable layer or
        # turn on senescence at the minimum retained root length.
        front = single(s.rtdep)
        boundary = 0.0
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
            c.cumdep = single(c.cumdep + s.dlayr[l])
            c.swdf = 1.0
            c.swexf = 1.0
            if s.iswwat == "Y":
                if single(s.sat[l] - s.sw[l]) < c.pormin:
                    c.swexf = single(single(s.sat[l] - s.sw[l]) / c.pormin)
                    c.swexf = min(c.swexf, 1.0)
                c.sumex = single(
                    c.sumex + single(single(s.dlayr[l] * s.rlv[l]) * single(1.0 - c.swexf))
                )
                c.sumrl = single(c.sumrl + single(s.dlayr[l] * s.rlv[l]))
                c.esw[l] = single(s.dul[l] - s.ll[l])
                if single(s.sw[l] - s.ll[l]) < single(0.25 * c.esw[l]):
                    c.swdf = single(single(s.sw[l] - s.ll[l]) / single(0.25 * c.esw[l]))
                    c.swdf = max(c.swdf, 0.0)
            c.rtsurv = min(
                1.0,
                single(1.0 - single(c.rtsdf * single(1.0 - c.swdf))),
                single(1.0 - single(c.rtexf * single(1.0 - c.swexf))),
            )
            if can_senesce and single(s.rlv[l]) > density_limit:
                c.rlv_ws[l] = single(s.rlv[l] * single(1.0 - c.rtsurv))
            else:
                c.rlv_ws[l] = 0.0
            c.rldf[l] = single(single(s.wr[l] * s.dlayr[l]) * min(c.swdf, c.swexf))
            # CUMDEP accumulates the layer widths in REAL before each comparison.
            boundary = single(boundary + single(s.dlayr[l]))
            if boundary < front:
                c.trldf = single(c.trldf + c.rldf[l])
            else:
                if boundary == front:
                    s.rtdep = c.cumdep = boundary
                _advance_front(s, l, single)
                c.rldf[l] = single(
                    c.rldf[l] * single(1.0 - single(single(c.cumdep - s.rtdep) / s.dlayr[l]))
                )
                c.trldf = single(c.trldf + c.rldf[l])
                break
        if c.sumrl > 0.0:
            s.satfac = single(c.sumex / c.sumrl)
        else:
            s.satfac = 0.0
        s.srdot = 0.0
        c.rlsentot = 0.0
        for l in range(1, c.l1 + 1):
            if c.trldf < single(1e-05):
                c.rrlf[l] = 1.0
            else:
                c.rrlf[l] = single(c.rldf[l] / c.trldf)
            c.mrespr[l] = single(
                single(
                    single(
                        single(
                            single(single(single(s.rlv[l] / c.rfac1) * s.ro) * s.dlayr[l]) * 100.0
                        )
                        + single(single(single(c.rrlf[l] * s.frrt) * s.pg) * s.rp)
                    )
                    * 44.0
                )
                / 30.0
            )
            c.grespr[l] = single(
                single(single(c.rrlf[l] * single(c.cgrrt - s.wrdotn)) * 44.0) / 30.0
            )
            c.resps[l] = single(c.mrespr[l] + c.grespr[l])
            c.rlgrw[l] = single(single(c.rrlf[l] * c.rlnew) / s.dlayr[l])
            if can_senesce:
                c.rlsen[l] = single(single(s.rlv[l] * c.rtsen) * s.dtx)
            else:
                c.rlsen[l] = 0.0
            if single(single(single(s.rlv[l] - c.rlsen[l]) - c.rlv_ws[l]) + c.rlgrw[l]) < 0.0:
                c.rlsen[l] = single(single(s.rlv[l] + c.rlgrw[l]) - c.rlv_ws[l])
            c.rlsentot = single(c.rlsentot + single(single(c.rlsen[l] + c.rlv_ws[l]) * s.dlayr[l]))
        if (
            c.rlsentot > single(1e-06)
            and single(single(s.trlv + c.rlnew) - c.rlsentot) < c.trlv_min
        ):
            c.factor = single(single(single(s.trlv + c.rlnew) - c.trlv_min) / c.rlsentot)
            c.factor = max(0.0, min(1.0, c.factor))
            c.rlsen = [single(value * c.factor) for value in c.rlsen]
            c.rlv_ws = [single(value * c.factor) for value in c.rlv_ws]
        s.trlv = 0.0
        for l in range(1, s.nlayr + 1):
            s.rlv[l] = single(single(single(s.rlv[l] + c.rlgrw[l]) - c.rlsen[l]) - c.rlv_ws[l])
            s.trlv = single(s.trlv + single(s.rlv[l] * s.dlayr[l]))
            s.senrt[l] = single(
                single(single(single(c.rlsen[l] + c.rlv_ws[l]) * s.dlayr[l]) / c.rfac3) * 100000.0
            )
            s.senrt[l] = max(s.senrt[l], 0.0)
            s.srdot = single(s.srdot + single(s.senrt[l] / 10.0))
        s.srdot = max(s.srdot, 0.0)
        c.totrootmass = single(single(s.trlv / c.rfac3) * 100000.0)
        c.cumrootmass = single(
            single(c.cumrootmass + single(s.wrdotn * 10.0)) - single(s.srdot * 10.0)
        )


def inroot(s: State) -> None:
    """Distribute seedling root length down to the initial rooting depth."""
    c = s.inroot
    s.rtdep = s.roots.rtdepi
    c.cumdep = 0.0
    for l in range(1, s.nlayr + 1):
        s.rlv[l] = 0.0
    for l in range(1, s.nlayr + 1):
        c.dep = min(single(s.rtdep - c.cumdep), s.dlayr[l])
        c.rlinit = single(
            single(single(single(single(s.wtnew * s.frrt) * s.pltpop) * s.roots.rfac1) * c.dep)
            / single(s.rtdep * 10000)
        )
        c.cumdep = single(c.cumdep + c.dep)
        s.rlv[l] = single(c.rlinit / s.dlayr[l])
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
            c.sno3[l] = single(s.no3[l] / s.kg2ppm[l])
            c.snh4[l] = single(s.nh4[l] / s.kg2ppm[l])
        c.andem = single(single(s.ndmtot - s.ndmsdr) * 10.0)
        if c.andem > single(1e-09):
            for l in range(1, s.nlayr + 1):
                if s.rlv[l] > single(1e-06):
                    c.fnh4 = single(1.0 - single(exp(single(-single(0.08) * s.nh4[l]))))
                    c.fno3 = single(1.0 - single(exp(single(-single(0.08) * s.no3[l]))))
                    if not _mineral_available(s.no3[l]):
                        c.fno3 = 0.0
                    c.fno3 = min(c.fno3, 1.0)
                    if not _mineral_available(s.nh4[l]):
                        c.fnh4 = 0.0
                    c.fnh4 = min(c.fnh4, 1.0)
                    c.smdfr = single(single(s.sw[l] - s.ll[l]) / single(s.dul[l] - s.ll[l]))
                    if s.sw[l] > s.dul[l]:
                        c.smdfr = single(
                            1.0 - single(single(s.sw[l] - s.dul[l]) / single(s.sat[l] - s.dul[l]))
                        )
                    c.smdfr = max(c.smdfr, single(0.1))
                    c.rfac = single(
                        single(single(s.rlv[l] * single(sqrt(c.smdfr))) * s.dlayr[l]) * 100.0
                    )
                    c.rno3u[l] = single(single(c.rfac * c.fno3) * c.rtno3)
                    c.rnh4u[l] = single(single(c.rfac * c.fnh4) * c.rtnh4)
                    c.rno3u[l] = max(0.0, c.rno3u[l])
                    c.rnh4u[l] = max(0.0, c.rnh4u[l])
                    s.trnu = single(single(s.trnu + c.rno3u[l]) + c.rnh4u[l])
            c.andem = min(c.andem, s.trnu)
            if s.trnu > 0.0:
                c.nuf = single(c.andem / s.trnu)
                for l in range(1, s.nlayr + 1):
                    if s.rlv[l] > 0.0:
                        s.uno3[l] = single(c.rno3u[l] * c.nuf)
                        s.unh4[l] = single(c.rnh4u[l] * c.nuf)
                        c.xmin = single(0.25 / s.kg2ppm[l])
                        c.mxno3u = max(0.0, single(c.sno3[l] - c.xmin))
                        s.uno3[l] = min(s.uno3[l], c.mxno3u)
                        c.xmin = single(0.5 / s.kg2ppm[l])
                        c.mxnh4u = max(0.0, single(c.snh4[l] - c.xmin))
                        s.unh4[l] = min(s.unh4[l], c.mxnh4u)
                        s.trno3u = single(s.trno3u + s.uno3[l])
                        s.trnh4u = single(s.trnh4u + s.unh4[l])
                s.trno3u = single(s.trno3u / 10.0)
                s.trnh4u = single(s.trnh4u / 10.0)
                s.trnu = single(s.trno3u + s.trnh4u)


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
        _fixation(s, single)


def _fixation(s: State, real: Callable[[float], float]) -> None:
    """NFIX.for daily budget in source order.

    Round intermediate products before testing nodule mass and carbon stress.
    """
    c = s.nfix
    response = curv_real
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
