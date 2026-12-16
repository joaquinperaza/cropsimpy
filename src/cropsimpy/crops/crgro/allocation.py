"""Partition carbon and nitrogen demand among vegetative and reproductive sinks.

Fortran sources: Plant/CROPGRO/DEMAND.for, Plant/CROPGRO/SDCOMP.for, Plant/CROPGRO/MOBIL.for, Plant/CROPGRO/RESPIR.for.
"""

from collections.abc import Callable
from math import exp

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv, tabex

from .state import EMERG, NCOHORTS, State


def demand(s: State, phase: Phase | int) -> None:
    """Partition carbon and nitrogen demand among vegetative and reproductive sinks."""
    c = s.demand
    if phase == Phase.SEASINIT:
        c.cdmsdr = 0.0
        c.gdmsdr = 0.0
        s.fninsd = 0.0
        s.ndmnew = 0.0
        s.ndmrep = 0.0
        c.ndmsd = 0.0
        c.ndmsh = 0.0
        s.ndmsdr = 0.0
        s.ndmveg = 0.0
        s.nmobr = 0.0
        s.sdgr = 0.0
        s.fninl = 0.0
        s.fnins = 0.0
        s.fninr = 0.0
        s.nminep = 0.0
        c.rprpun = 1.0
        c.tmpfac = 1.0
        c.cumnsf = 1.0
        c.nfsl = 1.0
        if s.crop != "FA":
            c.dumfac = c.slavar / c.slaref
            s.f = c.dumfac * c.finref
            c.fveg = c.dumfac * c.slamax
            c.slamn = c.dumfac * c.slamin
            c.slamx = c.dumfac * c.slamax
            c.gromax = 0.0
            c.sizrat = c.sizelf / c.sizref
            for i in range(1, 6 + 1):
                c.yvgrow[i] = c.sizrat * c.yvref[i]
            s.frlf = tabex(c.yleaf, c.xleaf, 0.0, 8)
            s.frstm = tabex(c.ystem, c.xleaf, 0.0, 8)
            s.frrt = 1.0 - s.frlf - s.frstm
    elif phase == EMERG:
        s.xfrt = c.xfruit
        c.xfruit2 = c.xfruit
        c.addshl = 0.0
        c.turxfr = 0.0
        s.gdmsd = 0.0
        c.cdmsd = 0.0
        c.ndmsd = 0.0
        c.gdmsdr = 0.0
        c.cdmsdr = 0.0
        s.ndmsdr = 0.0
        s.cdmrep = 0.0
        c.nage = 0
        for npp in range(1, NCOHORTS + 1):
            s.phtim[npp] = 0.0
            s.pntim[npp] = 0.0
        s.fninsd = c.sdpro * 0.16
        s.fninl = c.prolfi * 0.16
        s.fnins = c.prosti * 0.16
        s.fninr = c.prorti * 0.16
    elif phase == Phase.INTEGR:
        s.nmobr = c.nvsmob * c.nmobmx * s.tdumx
        if s.das > s.nr5:
            s.nmobr = (
                c.nmobmx
                * s.tdumx2
                * (1.0 + 0.5 * (1.0 - s.swfac))
                * (1.0 + 0.3 * (1.0 - s.nstres))
                * (c.nvsmob + (1.0 - c.nvsmob) * max(s.xpod, s.dxr57**2.0))
            )
        s.nminep = s.nmobr * (s.wnrlf + s.wnrst + s.wnrrt + s.wnrsh)
        if s.das >= s.nr1:
            if s.das - s.nr1 + 1 > NCOHORTS:
                s.yrend = s.yrdoy
                s.cropstatus = 100
                return
            if s.das == s.nr1:
                s.pntim[1] = 0.0
            else:
                s.pntim[s.das - s.nr1 + 1] = s.pntim[s.das - s.nr1] + s.tdumx
            if s.das <= s.nr2:
                s.phtim[1] = 0.0
            else:
                s.phtim[s.das - s.nr2 + 1] = s.phtim[s.das - s.nr2] + s.tdumx
            c.tmpfac = 0.0
            c.tmpfcs = 0.0
            for i in range(1, 24 + 1):
                c.tmpfac = curv(c.typsdt, c.fnsdt[1], c.fnsdt[2], c.fnsdt[3], c.fnsdt[4], s.tgro[i])
                c.tmpfcs = c.tmpfcs + c.tmpfac
            c.tmpfac = c.tmpfcs / float(24)
            if s.puncsd > 0.0:
                c.redpun = 1.0 - (s.punctr / s.puncsd) * c.rprpun
                c.redpun = max(0.0, c.redpun)
            else:
                c.redpun = 1.0
            s.turadd = tabex(c.ytrfac, c.xtrfac, s.turfac, 4)
            s.sdgr = (
                s.sdvar * c.tmpfac * c.redpun * (1.0 - (1.0 - s.drpp) * c.srmax) * (1.0 + s.turadd)
            )
            s.gdmsd = 0.0
            c.gdmsd_real = 0.0
            setting_pods = s.das < s.ndset and s.pods.triggr == 0
            c.cdmsd = 0.0
            c.ndmsd = 0.0
            c.gdmsdr = 0.0
            c.cdmsdr = 0.0
            s.ndmsdr = 0.0
            if s.das > s.nr2:
                for npp in range(1, s.das - s.nr2 + 1):
                    c.page = s.phtim[s.das - s.nr2 + 1] - s.phtim[npp]
                    if c.page >= s.lagsd:
                        c.redshl = 0
                        if s.sddes[npp] > 0:
                            c.redshl = s.wtshe[npp] * s.sddes[npp] / (s.sddes[npp] + s.sdno[npp])
                        c.sdmax = (s.wtshe[npp] - c.redshl) * c.thresh / (
                            100.0 - c.thresh
                        ) - s.wtsd[npp]
                        c.sdmax = max(0.0, c.sdmax)
                        cohort = min(s.sdgr * s.sdno[npp] * c.redpun, c.sdmax)
                        s.gdmsd += cohort
                        # PODCOMP also needs DEMAND's REAL running sum when
                        # the crop first reaches full pod load.
                        if setting_pods:
                            c.gdmsd_real = single(c.gdmsd_real + cohort)
                sdcomp(s)
                c.ndmsd = s.fninsd * s.gdmsd
                if c.ndmsd > s.nminep:
                    s.ndmsdr = s.nminep
                else:
                    s.ndmsdr = c.ndmsd
                c.gdmsdr = s.ndmsdr / s.fninsd
                c.cdmsdr = c.gdmsdr * (s.agrsd1 + s.fninsd * 6.25 * c.rpro)
                c.cdmsd = (max(0.0, (s.gdmsd - c.gdmsdr))) * s.agrsd2 + c.cdmsdr
        s.grrat1 = s.shvar * c.tmpfac * (1.0 - (1.0 - s.drpp) * c.srmax) * (1.0 + s.turadd)
        c.gdmsh = 0.0
        c.ndmsh = 0.0
        c.cdmsh = 0.0
        if s.das > s.nr2:
            for npp in range(1, s.das - s.nr2 + 1):
                c.nage = s.das - s.nr2 + 1 - npp
                c.page = s.phtim[s.das - s.nr2 + 1] - s.phtim[npp]
                if c.page <= c.lngsh and s.sheln[npp] > 0.0 and s.grrat1 > 0.0:
                    if c.page >= s.lngpeg:
                        c.addshl = s.grrat1 * s.sheln[npp]
                    else:
                        c.addshl = s.grrat1 * s.sheln[npp] * c.shlag
                c.gdmsh = c.gdmsh + c.addshl
            c.cdmsh = c.gdmsh * s.agrsh2
        c.temxfr = 0.0
        for i in range(1, 24 + 1):
            c.temxfr = c.temxfr + tabex(c.yxftem, c.xxftem, s.tgro[i], 6)
        c.temxfr = c.temxfr / float(24)
        c.turxfr = c.xfrmax * (1.0 - s.turfac)
        c.turxfr = min(c.turxfr, 1.0)
        c.turxfr = max(c.turxfr, 0.0)
        # The loop variable in DEMAND advances one past the last shell cohort.
        npp = s.das - s.nr2 + 1 if s.das > s.nr2 else NCOHORTS + 1
        if c.xfpht > 0.0 and c.xfint >= 0.0 and npp <= NCOHORTS and s.phtim[npp] <= c.xfpht:
            c.xfint = min(c.xfint, 1.0)
            c.axfint = max(0.0, 1.0 - c.xfint)
            c.xfruit = (c.xfruit2 / c.xfpht * s.phtim[npp] * c.axfint) + (c.xfint * c.xfruit2)
        s.xfrt = c.xfruit * c.temxfr + c.xfruit * c.turxfr
        s.xfrt = min(s.xfrt, 1.0)
        s.xfrt = max(s.xfrt, 0.0)
        c.cavtot = s.pgavl * s.xfrt
        s.cdmrep = c.cdmsh + c.cdmsd
        c.gdmsdo = s.gdmsd
        if s.cdmrep > c.cavtot:
            if c.cdmsd > c.cavtot:
                c.cdmsh = 0.0
                c.gdmsh = 0.0
                c.cdmsd = c.cavtot
                c.cdmsdr = min(c.cdmsdr, c.cavtot)
                s.gdmsd = (max(0.0, (c.cdmsd - c.cdmsdr))) / s.agrsd2 + c.cdmsdr / (
                    s.agrsd1 + s.fninsd * 6.25 * c.rpro
                )
                s.ndmsdr = c.gdmsdr * s.fninsd
            else:
                c.cdmsh = c.cavtot - c.cdmsd
                c.gdmsh = c.cdmsh / s.agrsh2
            s.cdmrep = c.cdmsd + c.cdmsh
        c.ndmsd = s.gdmsd * s.fninsd
        c.ndmsh = c.gdmsh * s.fninsh
        s.ndmrep = c.ndmsd + c.ndmsh
        c.cdmveg = max(0.0, (1.0 - s.xfrt) * s.pgavl)
        s.ndmveg = 0.0
        # DEMAND uses the same REAL carbon pools in the sum of seed and
        # shell costs and in the subsequent subtraction. A double residual
        # between equal REAL pools must not produce a negative N demand or
        # finance a second N demand for old vegetative tissue.
        if single(c.cavtot) != single(s.cdmrep):
            c.cdmveg += c.cavtot - s.cdmrep
        if s.das == s.nr1:
            c.frlfm = tabex(c.yleaf, c.xleaf, s.vstage, 8)
            c.frstmm = tabex(c.ystem, c.xleaf, s.vstage, 8)
            c.yy = c.frlfm - c.frlff
            c.xx = c.frstmm - c.frstmf
        if s.das < s.nr1:
            s.frlf = tabex(c.yleaf, c.xleaf, s.vstage, 8)
            s.frstm = tabex(c.ystem, c.xleaf, s.vstage, 8)
        else:
            s.frlf = c.frlfm - c.yy * s.fracdn
            s.frstm = c.frstmm - c.xx * s.fracdn
            if s.das >= s.ndleaf:
                s.frlf = c.frlff
                s.frstm = c.frstmf
        s.frrt = 1.0 - s.frlf - s.frstm
        c.tphfac = 0.0
        for i in range(1, 24 + 1):
            c.tphfac = c.tphfac + tabex(c.yslatm, c.xslatm, s.tgro[i], 5)
        c.tphfac = c.tphfac / float(24)
        c.parsla = (c.slamn + (c.slamx - c.slamn) * exp(c.slapar * s.par)) / c.slamx
        c.turfsl = max(0.1, (1.0 - (1.0 - s.turfac) * c.tursla))
        c.nsla = min(c.nsla, 1.2)
        c.nfsl = max(0.1, (1.0 - (1.0 - s.nstres) * c.nsla))
        c.cumnsf = 0.75 * c.cumnsf + 0.25 * c.nfsl
        c.ffveg = c.fveg * c.tphfac * c.parsla * c.turfsl * c.cumnsf
        s.f = c.ffveg
        if s.xfrt * s.fracdn >= 0.05:
            s.f = c.ffveg * (1.0 - s.xfrt * s.fracdn)
        if c.xfruit > 0.9999 and s.das >= s.ndleaf:
            s.f = 0.0
        if s.vstage < c.vssink:
            c.groyes = c.gromax
            c.gromax = tabex(c.yvgrow, c.xvgrow, s.vstage, 6) * c.sizelf / c.sizref
            c.gainnw = (c.gromax - c.groyes) * s.pltpop
            if s.f > 1.0e-5:
                c.gainwt = c.gainnw / s.f
            else:
                c.gainwt = 0.0
            s.frlf = (s.agrlf * c.gainwt) / (c.cdmveg + 0.0001)
            if s.frlf > c.frlfmx:
                c.gainwt = (c.cdmveg / s.agrlf) * c.frlfmx
                c.gainnw = c.gainwt * s.f
                s.frlf = c.frlfmx
            s.frstm = (1.0 - s.frlf) * s.frstm / (s.frstm + s.frrt)
            s.frrt = 1.0 - s.frlf - s.frstm
        s.agrvg = s.agrlf * s.frlf + s.agrrt * s.frrt + s.agrstm * s.frstm
        s.agrvg2 = s.agrvg + (s.frlf * c.prolfi + s.frrt * c.prorti + s.frstm * c.prosti) * s.rproav
        s.ndmveg = (c.cdmveg / s.agrvg2) * (s.frlf * s.fninl + s.frstm * s.fnins + s.frrt * s.fninr)
        s.ndmnew = s.ndmrep + s.ndmveg
        c.cnold = s.pgavl - s.cdmrep if single(s.pgavl) > single(s.cdmrep) else 0.0
        s.ndmold = 0.0
        if s.das > s.nveg0 and s.das < s.nr7 and c.cnold > 0.0:
            c.nvstl = s.fninl
            c.nvsts = s.fnins
            c.nvstr = s.fninr
            if s.dxr57 > 0.0:
                c.frnlft = c.nrcvr + (1.0 - c.nrcvr) * (1.0 - s.dxr57**2)
                c.nvstl = c.prolff * 0.16 + (s.fninl - c.prolff * 0.16) * c.frnlft
                c.nvsts = c.prostf * 0.16 + (s.fnins - c.prostf * 0.16) * c.frnlft
                c.nvstr = c.prortf * 0.16 + (s.fninr - c.prortf * 0.16) * c.frnlft
            s.ndmold = (
                (s.wtlf - s.wcrlf) * max(0.0, (c.nvstl - s.pcnl / 100.0))
                + (s.stmwt - s.wcrst) * max(0.0, (c.nvsts - s.pcnst / 100.0))
                + (s.rtwt - s.wcrrt) * max(0.0, (c.nvstr - s.pcnrt / 100.0))
            )
            s.ndmold = min(s.ndmold, c.cnold / c.rno3c * 0.16)
        s.ndmtot = s.ndmrep + s.ndmveg + s.ndmold
        c.cdmtot = s.cdmrep + c.cdmveg + s.ndmold * c.rno3c / 0.16
        s.gdmsd = c.gdmsdo
    return


def sdcomp(s: State) -> None:
    """Calculate potential seed oil, protein and carbohydrate fractions."""
    c = s.sdcomp
    if s.tavg >= s.demand.lipopt:
        c.liptem = 1.0
    elif (s.tavg < s.demand.lipopt) and (s.tavg > s.demand.liptb):
        c.liptem = 1.0 - ((s.demand.lipopt - s.tavg) / (s.demand.lipopt - s.demand.liptb)) ** 2
    else:
        c.liptem = 0.0
    s.potlip = s.demand.sdlip * c.liptem
    c.gensum = (s.demand.sdpro * 100.0) + (s.demand.sdlip * 100.0) * (
        1.0 - (((s.demand.lipopt - 25.0) / (s.demand.lipopt - s.demand.liptb)) ** 2)
    )
    c.sumtem = 1.0 + s.demand.slosum * (s.tavg - 25.0)
    c.psumsd = c.gensum * c.sumtem / 100.0
    c.potpro = c.psumsd - s.potlip
    s.potcar = 1.0 - s.potlip - c.potpro
    s.potcar = max(s.potcar, s.demand.carmin)
    c.total = s.potlip + c.potpro + s.potcar
    if abs(c.total) - 1.0 > 0.0005:
        c.potpro = c.potpro / c.total
        s.potlip = s.potlip / c.total
        s.potcar = s.potcar / c.total
        c.total = s.potlip + c.potpro + s.potcar
    s.potcar = s.potcar - s.demand.pminsd - s.demand.poasd - s.demand.pligsd
    s.agrsd1 = (
        s.demand.pminsd * s.demand.rmin
        + s.demand.pligsd * s.demand.rlig
        + s.demand.poasd * s.demand.roa
        + s.potlip * s.demand.rlip
        + s.potcar * s.demand.rch2o
    )
    s.fninsd = c.potpro / 6.25
    # SDCOMP hands these two REALs to PODCOMP. For small canola seeds,
    # rounding both inputs matters when the N and carbon limits coincide.
    if s.crop == "CN":
        s.agrsd1 = single(s.agrsd1)
        s.fninsd = single(s.fninsd)
    s.agrsd2 = s.agrsd1 + s.demand.rno3c * c.potpro


def mobil(s: State, phase: Phase | int) -> None:
    """Mobilize nitrogen from labile reserves."""
    if phase == Phase.SEASINIT:
        _clear_mobilization(s)
    elif phase == Phase.INTEGR:
        _mobilization(s, float)


def _clear_mobilization(s: State) -> None:
    s.mobil.cnmine = 0.0
    s.nminea = 0.0
    s.nruslf = 0.0
    s.nrusst = 0.0
    s.nrusrt = 0.0
    s.nrussh = 0.0


def _mobilization(s: State, real: Callable[[float], float]) -> None:
    """Use MOBIL.for's order for demand, storage depletion and protein cost.

    The uptake comparison is between two Fortran REAL operands. Rounding just
    their difference can change whether mobilization occurs. The coupled
    model retains doubles for continuous flows. Passing `single` reproduces
    individual calls from a DSSAT trace, including all intermediate products.
    """
    _clear_mobilization(s)
    deficit = single(single(s.ndmnew) - single(s.trnu))
    if deficit <= single(1.0e-5) or single(s.nminep) <= single(1.0e-4):
        return
    available = real(s.nminep)
    s.nminea = min(real(real(s.ndmnew) - real(s.trnu)), available)
    rate = real(real(s.nminea / available) * real(s.nmobr))
    s.mobil.nminer = rate
    s.nruslf = real(rate * real(s.wnrlf))
    s.nrusst = real(rate * real(s.wnrst))
    s.nrusrt = real(rate * real(s.wnrrt))
    s.nrussh = real(rate * real(s.wnrsh))
    s.mobil.cnmine = real(real(s.nminea / real(0.16)) * real(s.rpro))


def respir(s: State, real: Callable[[float], float] = float) -> None:
    """Calculate the two maintenance costs in the storage precision of the balance."""
    c = s.respir
    c.trsfac = 0.0
    c.sclts = 24.0 / 24
    # RESPIR.for accumulates the three-term response one hour at a time.
    # The power precedes the multiplication by the quadratic coefficient.
    base, linear, quadratic = real(0.044), real(0.0019), real(0.001)
    for h in range(1, 25):
        t = real(s.tgro[h])
        hourly = real(base + real(linear * t))
        hourly = real(hourly + real(quadratic * real(t * t)))
        c.trsfac = real(c.trsfac + real(hourly * c.sclts))
    s.ro = real(real(s.res30c) * c.trsfac)
    s.rp = real(real(s.r30c2) * c.trsfac)
    s.mainr = real(real(s.ro * real(s.wtmain)) + real(s.rp * real(s.pg)))
