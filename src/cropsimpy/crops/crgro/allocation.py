"""Partition carbon and nitrogen demand among vegetative and reproductive sinks.

Fortran sources: Plant/CROPGRO/DEMAND.for, Plant/CROPGRO/SDCOMP.for, Plant/CROPGRO/MOBIL.for, Plant/CROPGRO/RESPIR.for.
"""

from collections.abc import Callable

from cropsimpy.core.fortran import single
from cropsimpy.core.messages import error_code, warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv_real as curv
from cropsimpy.crops.utils import tabex_real as tabex

from ._power import exp_real as exp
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
            c.dumfac = single(c.slavar / c.slaref)
            s.f = single(c.dumfac * c.finref)
            c.fveg = single(c.dumfac * c.slamax)
            c.slamn = single(c.dumfac * c.slamin)
            c.slamx = single(c.dumfac * c.slamax)
            c.gromax = 0.0
            c.sizrat = single(c.sizelf / c.sizref)
            for i in range(1, 6 + 1):
                c.yvgrow[i] = single(c.sizrat * c.yvref[i])
            s.frlf = tabex(c.yleaf, c.xleaf, 0.0, 8)
            s.frstm = tabex(c.ystem, c.xleaf, 0.0, 8)
            s.frrt = single(single(1.0 - s.frlf) - s.frstm)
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
        s.fninsd = single(c.sdpro * single(0.16))
        s.fninl = single(c.prolfi * single(0.16))
        s.fnins = single(c.prosti * single(0.16))
        s.fninr = single(c.prorti * single(0.16))
    elif phase == Phase.INTEGR:
        s.nmobr = single(single(c.nvsmob * c.nmobmx) * s.tdumx)
        if s.das > s.nr5:
            s.nmobr = single(
                single(
                    single(
                        single(c.nmobmx * s.tdumx2)
                        * single(1.0 + single(0.5 * single(1.0 - s.swfac)))
                    )
                    * single(1.0 + single(single(0.3) * single(1.0 - s.nstres)))
                )
                * single(
                    c.nvsmob + single(single(1.0 - c.nvsmob) * max(s.xpod, single(s.dxr57**2.0)))
                )
            )
        s.nminep = single(s.nmobr * single(single(single(s.wnrlf + s.wnrst) + s.wnrrt) + s.wnrsh))
        if s.das >= s.nr1:
            if single(single(s.das - s.nr1) + 1) > NCOHORTS:
                warning(
                    "DEMAND",
                    [f"Number of flower cohorts exceeds maximum limit of{NCOHORTS:5d}"],
                )
                error_code(100, "DEMAND")
                s.yrend = s.yrdoy
                s.cropstatus = 100
                return
            if s.das == s.nr1:
                s.pntim[1] = 0.0
            else:
                s.pntim[s.das - s.nr1 + 1] = single(s.pntim[s.das - s.nr1] + s.tdumx)
            if s.das <= s.nr2:
                s.phtim[1] = 0.0
            else:
                s.phtim[s.das - s.nr2 + 1] = single(s.phtim[s.das - s.nr2] + s.tdumx)
            c.tmpfac = 0.0
            c.tmpfcs = 0.0
            for i in range(1, 24 + 1):
                c.tmpfac = curv(c.typsdt, c.fnsdt[1], c.fnsdt[2], c.fnsdt[3], c.fnsdt[4], s.tgro[i])
                c.tmpfcs = single(c.tmpfcs + c.tmpfac)
            c.tmpfac = single(c.tmpfcs / float(24))
            if s.puncsd > 0.0:
                c.redpun = single(1.0 - single(single(s.punctr / s.puncsd) * c.rprpun))
                c.redpun = max(0.0, c.redpun)
            else:
                c.redpun = 1.0
            s.turadd = tabex(c.ytrfac, c.xtrfac, s.turfac, 4)
            s.sdgr = single(
                single(
                    single(single(s.sdvar * c.tmpfac) * c.redpun)
                    * single(1.0 - single(single(1.0 - s.drpp) * c.srmax))
                )
                * single(1.0 + s.turadd)
            )
            s.gdmsd = 0.0
            c.cdmsd = 0.0
            c.ndmsd = 0.0
            c.gdmsdr = 0.0
            c.cdmsdr = 0.0
            s.ndmsdr = 0.0
            if s.das > s.nr2:
                for npp in range(1, s.das - s.nr2 + 1):
                    c.page = single(s.phtim[s.das - s.nr2 + 1] - s.phtim[npp])
                    if c.page >= s.lagsd:
                        c.redshl = 0
                        if s.sddes[npp] > 0:
                            c.redshl = single(
                                single(s.wtshe[npp] * s.sddes[npp])
                                / single(s.sddes[npp] + s.sdno[npp])
                            )
                        c.sdmax = single(
                            single(
                                single(single(s.wtshe[npp] - c.redshl) * c.thresh)
                                / single(100.0 - c.thresh)
                            )
                            - s.wtsd[npp]
                        )
                        c.sdmax = max(0.0, c.sdmax)
                        cohort = min(single(single(s.sdgr * s.sdno[npp]) * c.redpun), c.sdmax)
                        s.gdmsd = single(s.gdmsd + cohort)
                sdcomp(s)
                c.ndmsd = single(s.fninsd * s.gdmsd)
                if c.ndmsd > s.nminep:
                    s.ndmsdr = s.nminep
                else:
                    s.ndmsdr = c.ndmsd
                c.gdmsdr = single(s.ndmsdr / s.fninsd)
                c.cdmsdr = single(
                    c.gdmsdr * single(s.agrsd1 + single(single(s.fninsd * 6.25) * c.rpro))
                )
                c.cdmsd = single(single(max(0.0, single(s.gdmsd - c.gdmsdr)) * s.agrsd2) + c.cdmsdr)
        s.grrat1 = single(
            single(
                single(s.shvar * c.tmpfac) * single(1.0 - single(single(1.0 - s.drpp) * c.srmax))
            )
            * single(1.0 + s.turadd)
        )
        c.gdmsh = 0.0
        c.ndmsh = 0.0
        c.cdmsh = 0.0
        if s.das > s.nr2:
            for npp in range(1, s.das - s.nr2 + 1):
                c.nage = single(single(single(s.das - s.nr2) + 1) - npp)
                c.page = single(s.phtim[s.das - s.nr2 + 1] - s.phtim[npp])
                if c.page <= c.lngsh and s.sheln[npp] > 0.0 and s.grrat1 > 0.0:
                    if c.page >= s.lngpeg:
                        c.addshl = single(s.grrat1 * s.sheln[npp])
                    else:
                        c.addshl = single(single(s.grrat1 * s.sheln[npp]) * c.shlag)
                c.gdmsh = single(c.gdmsh + c.addshl)
            c.cdmsh = single(c.gdmsh * s.agrsh2)
        c.temxfr = 0.0
        for i in range(1, 24 + 1):
            c.temxfr = single(c.temxfr + tabex(c.yxftem, c.xxftem, s.tgro[i], 6))
        c.temxfr = single(c.temxfr / float(24))
        c.turxfr = single(c.xfrmax * single(1.0 - s.turfac))
        c.turxfr = min(c.turxfr, 1.0)
        c.turxfr = max(c.turxfr, 0.0)
        # The loop variable in DEMAND advances one past the last shell cohort.
        # Before the first seed it still has the value that the emergence loop left.
        npp = s.das - s.nr2 + 1 if s.das > s.nr2 else NCOHORTS + 1
        if c.xfpht > 0.0 and c.xfint >= 0.0 and npp <= NCOHORTS and s.phtim[npp] <= c.xfpht:
            c.xfint = min(c.xfint, 1.0)
            c.axfint = max(0.0, single(1.0 - c.xfint))
            c.xfruit = single(
                single(single(single(c.xfruit2 / c.xfpht) * s.phtim[npp]) * c.axfint)
                + single(c.xfint * c.xfruit2)
            )
        s.xfrt = single(single(c.xfruit * c.temxfr) + single(c.xfruit * c.turxfr))
        s.xfrt = min(s.xfrt, 1.0)
        s.xfrt = max(s.xfrt, 0.0)
        c.cavtot = single(s.pgavl * s.xfrt)
        s.cdmrep = single(c.cdmsh + c.cdmsd)
        c.gdmsdo = s.gdmsd
        if s.cdmrep > c.cavtot:
            if c.cdmsd > c.cavtot:
                c.cdmsh = 0.0
                c.gdmsh = 0.0
                c.cdmsd = c.cavtot
                c.cdmsdr = min(c.cdmsdr, c.cavtot)
                s.gdmsd = single(
                    single(max(0.0, single(c.cdmsd - c.cdmsdr)) / s.agrsd2)
                    + single(c.cdmsdr / single(s.agrsd1 + single(single(s.fninsd * 6.25) * c.rpro)))
                )
                s.ndmsdr = single(c.gdmsdr * s.fninsd)
            else:
                c.cdmsh = single(c.cavtot - c.cdmsd)
                c.gdmsh = single(c.cdmsh / s.agrsh2)
            s.cdmrep = single(c.cdmsd + c.cdmsh)
        c.ndmsd = single(s.gdmsd * s.fninsd)
        c.ndmsh = single(c.gdmsh * s.fninsh)
        s.ndmrep = single(c.ndmsd + c.ndmsh)
        c.cdmveg = max(0.0, single(single(1.0 - s.xfrt) * s.pgavl))
        s.ndmveg = 0.0
        # DEMAND uses the same REAL carbon pools in the sum of seed and
        # shell costs and in the subsequent subtraction. A double residual
        # between equal REAL pools must not produce a negative N demand or
        # finance a second N demand for old vegetative tissue.
        if single(c.cavtot) != single(s.cdmrep):
            c.cdmveg = single(c.cdmveg + single(c.cavtot - s.cdmrep))
        if s.das == s.nr1:
            c.frlfm = tabex(c.yleaf, c.xleaf, s.vstage, 8)
            c.frstmm = tabex(c.ystem, c.xleaf, s.vstage, 8)
            c.yy = single(c.frlfm - c.frlff)
            c.xx = single(c.frstmm - c.frstmf)
        if s.das < s.nr1:
            s.frlf = tabex(c.yleaf, c.xleaf, s.vstage, 8)
            s.frstm = tabex(c.ystem, c.xleaf, s.vstage, 8)
        else:
            s.frlf = single(c.frlfm - single(c.yy * s.fracdn))
            s.frstm = single(c.frstmm - single(c.xx * s.fracdn))
            if s.das >= s.ndleaf:
                s.frlf = c.frlff
                s.frstm = c.frstmf
        s.frrt = single(single(1.0 - s.frlf) - s.frstm)
        c.tphfac = 0.0
        for i in range(1, 24 + 1):
            c.tphfac = single(c.tphfac + tabex(c.yslatm, c.xslatm, s.tgro[i], 5))
        c.tphfac = single(c.tphfac / float(24))
        c.parsla = single(
            single(c.slamn + single(single(c.slamx - c.slamn) * exp(c.slapar * s.par))) / c.slamx
        )
        c.turfsl = max(single(0.1), single(1.0 - single(single(1.0 - s.turfac) * c.tursla)))
        c.nsla = min(c.nsla, single(1.2))
        c.nfsl = max(single(0.1), single(1.0 - single(single(1.0 - s.nstres) * c.nsla)))
        c.cumnsf = single(single(0.75 * c.cumnsf) + single(0.25 * c.nfsl))
        c.ffveg = single(single(single(single(c.fveg * c.tphfac) * c.parsla) * c.turfsl) * c.cumnsf)
        s.f = c.ffveg
        if single(s.xfrt * s.fracdn) >= single(0.05):
            s.f = single(c.ffveg * single(1.0 - single(s.xfrt * s.fracdn)))
        if c.xfruit > single(0.9999) and s.das >= s.ndleaf:
            s.f = 0.0
        if s.vstage < c.vssink:
            c.groyes = c.gromax
            c.gromax = single(single(tabex(c.yvgrow, c.xvgrow, s.vstage, 6) * c.sizelf) / c.sizref)
            c.gainnw = single(single(c.gromax - c.groyes) * s.pltpop)
            if s.f > single(1e-05):
                c.gainwt = single(c.gainnw / s.f)
            else:
                c.gainwt = 0.0
            s.frlf = single(single(s.agrlf * c.gainwt) / single(c.cdmveg + single(0.0001)))
            if s.frlf > c.frlfmx:
                c.gainwt = single(single(c.cdmveg / s.agrlf) * c.frlfmx)
                c.gainnw = single(c.gainwt * s.f)
                s.frlf = c.frlfmx
            s.frstm = single(single(single(1.0 - s.frlf) * s.frstm) / single(s.frstm + s.frrt))
            s.frrt = single(single(1.0 - s.frlf) - s.frstm)
        s.agrvg = single(
            single(single(s.agrlf * s.frlf) + single(s.agrrt * s.frrt)) + single(s.agrstm * s.frstm)
        )
        s.agrvg2 = single(
            s.agrvg
            + single(
                single(
                    single(single(s.frlf * c.prolfi) + single(s.frrt * c.prorti))
                    + single(s.frstm * c.prosti)
                )
                * s.rproav
            )
        )
        s.ndmveg = single(
            single(c.cdmveg / s.agrvg2)
            * single(
                single(single(s.frlf * s.fninl) + single(s.frstm * s.fnins))
                + single(s.frrt * s.fninr)
            )
        )
        s.ndmnew = single(s.ndmrep + s.ndmveg)
        c.cnold = single(s.pgavl - s.cdmrep) if single(s.pgavl) > single(s.cdmrep) else 0.0
        s.ndmold = 0.0
        if s.das > s.nveg0 and s.das < s.nr7 and c.cnold > 0.0:
            c.nvstl = s.fninl
            c.nvsts = s.fnins
            c.nvstr = s.fninr
            if s.dxr57 > 0.0:
                c.frnlft = single(
                    c.nrcvr + single(single(1.0 - c.nrcvr) * single(1.0 - single(s.dxr57**2)))
                )
                c.nvstl = single(
                    single(c.prolff * single(0.16))
                    + single(single(s.fninl - single(c.prolff * single(0.16))) * c.frnlft)
                )
                c.nvsts = single(
                    single(c.prostf * single(0.16))
                    + single(single(s.fnins - single(c.prostf * single(0.16))) * c.frnlft)
                )
                c.nvstr = single(
                    single(c.prortf * single(0.16))
                    + single(single(s.fninr - single(c.prortf * single(0.16))) * c.frnlft)
                )
            s.ndmold = single(
                single(
                    single(
                        single(s.wtlf - s.wcrlf)
                        * max(0.0, single(c.nvstl - single(s.pcnl / 100.0)))
                    )
                    + single(
                        single(s.stmwt - s.wcrst)
                        * max(0.0, single(c.nvsts - single(s.pcnst / 100.0)))
                    )
                )
                + single(
                    single(s.rtwt - s.wcrrt) * max(0.0, single(c.nvstr - single(s.pcnrt / 100.0)))
                )
            )
            s.ndmold = min(s.ndmold, single(single(c.cnold / c.rno3c) * single(0.16)))
        s.ndmtot = single(single(s.ndmrep + s.ndmveg) + s.ndmold)
        c.cdmtot = single(
            single(s.cdmrep + c.cdmveg) + single(single(s.ndmold * c.rno3c) / single(0.16))
        )
        s.gdmsd = c.gdmsdo
    return


def sdcomp(s: State) -> None:
    """Calculate potential seed oil, protein and carbohydrate fractions."""
    c = s.sdcomp
    if s.tavg >= s.demand.lipopt:
        c.liptem = 1.0
    elif (s.tavg < s.demand.lipopt) and (s.tavg > s.demand.liptb):
        c.liptem = single(
            1.0
            - single(
                single(single(s.demand.lipopt - s.tavg) / single(s.demand.lipopt - s.demand.liptb))
                ** 2
            )
        )
    else:
        c.liptem = 0.0
    s.potlip = single(s.demand.sdlip * c.liptem)
    c.gensum = single(
        single(s.demand.sdpro * 100.0)
        + single(
            single(s.demand.sdlip * 100.0)
            * single(
                1.0
                - single(
                    single(
                        single(s.demand.lipopt - 25.0) / single(s.demand.lipopt - s.demand.liptb)
                    )
                    ** 2
                )
            )
        )
    )
    c.sumtem = single(1.0 + single(s.demand.slosum * single(s.tavg - 25.0)))
    c.psumsd = single(single(c.gensum * c.sumtem) / 100.0)
    c.potpro = single(c.psumsd - s.potlip)
    s.potcar = single(single(1.0 - s.potlip) - c.potpro)
    s.potcar = max(s.potcar, s.demand.carmin)
    c.total = single(single(s.potlip + c.potpro) + s.potcar)
    if single(abs(c.total) - 1.0) > single(0.0005):
        c.potpro = single(c.potpro / c.total)
        s.potlip = single(s.potlip / c.total)
        s.potcar = single(s.potcar / c.total)
        c.total = single(single(s.potlip + c.potpro) + s.potcar)
    s.potcar = single(single(single(s.potcar - s.demand.pminsd) - s.demand.poasd) - s.demand.pligsd)
    s.agrsd1 = single(
        single(
            single(
                single(
                    single(s.demand.pminsd * s.demand.rmin)
                    + single(s.demand.pligsd * s.demand.rlig)
                )
                + single(s.demand.poasd * s.demand.roa)
            )
            + single(s.potlip * s.demand.rlip)
        )
        + single(s.potcar * s.demand.rch2o)
    )
    s.fninsd = single(c.potpro / 6.25)
    # SDCOMP hands these two REALs to PODCOMP. For small canola seeds,
    # rounding both inputs matters when the N and carbon limits coincide.
    if s.crop == "CN":
        s.agrsd1 = single(s.agrsd1)
        s.fninsd = single(s.fninsd)
    s.agrsd2 = single(s.agrsd1 + single(s.demand.rno3c * c.potpro))


def mobil(s: State, phase: Phase | int) -> None:
    """Mobilize nitrogen from labile reserves."""
    if phase == Phase.SEASINIT:
        _clear_mobilization(s)
    elif phase == Phase.INTEGR:
        _mobilization(s, single)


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
    their difference can change whether mobilization occurs.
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
