"""Grow each cohort of flowers, pods, shells and seeds.

Fortran sources: Plant/CROPGRO/PODS.for.
"""

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv, tabex

from .state import EMERG, NCOHORTS, State


def _next_load(previous: float, carbon_ratio: float) -> float:
    """PODCOMP's moving average of the carbon supply relative to demand."""
    return 0.8 * previous + 0.2 * carbon_ratio


def _reaches_full_load(s: State) -> bool:
    """PODS latches TRIGGR when the carbon supply first falls below full load."""
    return s.pods.triggr == 0 and s.pods.cumsig < 0.98


def _seed_growth_rate_real(s: State) -> float:
    """Apply DEMAND's hourly REAL accumulation at the seed-set boundary."""
    d = s.demand
    total = 0.0
    for hour in range(1, 25):
        temperature = curv(d.typsdt, d.fnsdt[1], d.fnsdt[2], d.fnsdt[3], d.fnsdt[4], s.tgro[hour])
        total = single(total + single(temperature))
    rate = single(single(s.sdvar) * single(total / 24))
    rate = single(rate * single(d.redpun))
    response = single(1.0 - single(single(1.0 - s.drpp) * single(d.srmax)))
    return single(single(rate * response) * single(1.0 + s.turadd))


def pods(
    s: State, phase: Phase | int, *, navl_real: float | None = None, pgavl_real: float | None = None
) -> None:
    """Grow each cohort of flowers, pods, shells and seeds."""
    c = s.pods
    if phase == Phase.RUNINIT:
        c.mnespm = s.phthrs[10] - s.phthrs[9]
        s.lngpeg = s.phthrs[7] - s.phthrs[6]
        s.lagsd = s.phthrs[8] - s.phthrs[6]
        s.sdvar = c.wtpsd / c.sfdur
        s.shvar = (
            c.wtpsd
            * c.sdpdvr
            * ((100.0 - c.thresh) / c.thresh)
            / ((c.lngsh - 0.85 * s.lngpeg) * ((1.0 - c.proshi) / (1.0 - c.proshf)))
        )
    elif phase == Phase.SEASINIT:
        s.fninsh = 0.0
        c.navpod = 0.0
        s.ngrsd = 0.0
        s.ngrsh = 0.0
        c.nr2tim = 0
        s.pctmat = 0.0
        c.pgnpod = 0.0
        s.podno = 0.0
        s.wsddtn = 0.0
        s.wshdtn = 0.0
        s.wtabrt = 0.0
        c.wtshm = 0.0
        s.wtshmt = 0.0
        s.wtsd = [0.0] * 301
        s.wtshe = [0.0] * 301
        c.rprpun = 1.0
        c.pgavlr = 0.0
        s.sdno = [0.0] * 301
        s.agrsd3 = s.agrsd1
        s.sheln = [0.0] * 301
        s.flwn = [0.0] * 301
        s.hsdwt = 0.0
        s.hpodwt = 0.0
        s.hshelwt = 0.0
    elif phase == EMERG:
        c.accage = 0.0
        c.aflw = 0.0
        c.cnstres = 1.0
        c.cpstres = 1.0
        s.fninsh = c.proshi * 0.16
        c.flwrdy = 0.0
        s.pctmat = 0.0
        c.podadd = 0.0
        c.shmine = 0.0
        c.tempod = 0.0
        c.triggr = 0
        c.wtshm = 0.0
        s.toshmine = 0.0
        s.tochmine = 0.0
        for npp in range(1, NCOHORTS + 1):
            s.sheln[npp] = 0.0
            s.wtshe[npp] = 0.0
            s.wtsd[npp] = 0.0
            s.sdno[npp] = 0.0
            s.flwn[npp] = 0.0
            c.supde[npp] = 0.0
            c.avtem[npp] = 0.0
        podcomp(s, phase)
    elif phase == Phase.INTEGR:
        c.podmat = 0.0
        s.wsddtn = 0.0
        s.wshdtn = 0.0
        s.ngrsd = 0.0
        s.ngrsh = 0.0
        c.nleft = 0.0
        c.pgleft = 0.0
        s.toshmine = 0.0
        s.tochmine = 0.0
        if s.yrdoy >= s.yrnr1 and s.yrnr1 > 0:
            c.nr1tim = max(timdif(s.yrnr1, s.yrdoy), 0)
            c.pgavlr = single(s.pgavl * s.xfrt)
            c.cnstres = 0.875 * c.cnstres + 0.125 * s.nstres
            c.cpstres = 0.875 * c.cpstres + 0.125 * s.pstres2
            pod_rsd = None
            c.redpun = 1.0
            if s.puncsd > 0.0:
                c.redpun = c.redpun - (s.punctr / s.puncsd) * c.rprpun
                c.redpun = max(0.0, c.redpun)
            else:
                c.redpun = 1.0
            if s.yrdoy > s.yrnr2 and s.yrnr2 > 0:
                c.nr2tim = max(timdif(s.yrnr2, s.yrdoy), 0)
                # A cohort reaching LAGSD without any past supply will
                # abort altogether if SUPDAY is zero today.
                seed_set_at_risk = False
                c.wtshmy = c.wtshm
                c.wtshm = 0.0
                for npp in range(1, c.nr2tim + 1):
                    if npp > NCOHORTS:
                        raise ValueError("too many CROPGRO pod cohorts")
                    c.page = s.phtim[c.nr2tim + 1] - s.phtim[npp]
                    if c.page >= s.lagsd:
                        if s.sddes[npp] > 0.0:
                            c.redshl = s.wtshe[npp] * s.sddes[npp] / (s.sddes[npp] + s.sdno[npp])
                        else:
                            c.redshl = 0.0
                        c.sdmax = (s.wtshe[npp] - c.redshl) * c.thresh / (
                            100.0 - c.thresh
                        ) - s.wtsd[npp]
                        c.sdmax = max(0.0, c.sdmax)
                        if (
                            c.page < s.lagsd + s.tdumx
                            and s.sdno[npp] <= 0.0
                            and s.sheln[npp] > 0.0
                            and c.supde[npp] == 0.0
                        ):
                            seed_set_at_risk = True
                        if c.sdmax <= 0.0:
                            c.wtshm = c.wtshm + s.wtshe[npp]
                s.wtshmt = c.wtshm - c.wtshmy
                c.rsd = 1.0
                if s.gdmsd > 0.0:
                    c.crsd = min(c.pgavlr / (s.gdmsd * s.agrsd1), 1.0)
                    c.nreq = s.fninsd * min(c.pgavlr / s.agrsd1, s.gdmsd)
                    if c.nreq > 0.0:
                        c.nrsd = s.navl / c.nreq
                    else:
                        c.nrsd = 1.0
                    c.rsd = min(c.crsd, c.nrsd, 1.0)
                s.agrsd3 = s.agrsd1
                c.aninsd = s.fninsd
                # On the first day that seed filling consumes the shell
                # budget, a small carbon shortfall need not trigger full
                # load. A REAL remainder can still set the next pod.
                first_shortfall = (
                    navl_real is not None
                    and navl_real != s.navl
                    and s.gdmsd > 0.0001
                    and s.demand.gdmsh == 0.0
                    and s.das < s.ndset
                    and c.cumsig == 1.0
                    and c.crsd < 1.0
                    and _next_load(c.cumsig, c.crsd) >= 0.98
                    and c.nrsd > 1.0
                )
                if first_shortfall:
                    s.navl = navl_real
                podcomp(s, phase)
                # PODCOMP can turn a carbon shortage into an N shortage
                # by increasing the protein fraction. When seed set depends
                # on the N remainder, preserve DEMAND and PODS rounding for
                # the N sink. Keep the continuous mass increments in double.
                comp = s.podcomp
                switch_to_n_limit = (
                    seed_set_at_risk
                    and comp.nrsd > 1.0
                    and comp.crsd2 <= 1.0
                    and comp.dmsdn < s.gdmsd <= comp.dmsdc
                )
                sdgr_for_n = (
                    _seed_growth_rate_real(s) if first_shortfall or switch_to_n_limit else None
                )
                # Conversely, the lower protein concentration under N
                # stress can make carbon limiting. In that case PODCOMP's
                # initial potential is GDMSD, so only the final carbon
                # ratio and the running seed mass depend on PGAVLR.
                if (
                    pgavl_real is not None
                    and pgavl_real != s.pgavl
                    and s.gdmsd > 0.0001
                    and c.pgavlr > 0.00001
                    and comp.crsd2 > 1.0
                    and comp.nrsd <= 1.0
                    and comp.dmsdc < comp.dmsdn
                    and (c.triggr == 0 or s.das < s.ndset)
                ):
                    pod_carbon = single(pgavl_real * s.xfrt)
                    growth = min(single(pod_carbon / s.agrsd3), comp.dmsdn)
                    pod_rsd = min(single(growth / single(s.gdmsd)), 1.0)
                    seed_mass = 0.0
                for npp in range(1, c.nr2tim + 1):
                    c.page = s.phtim[c.nr2tim + 1] - s.phtim[npp]
                    if c.page >= s.lagsd:
                        if s.sddes[npp] > 0.0:
                            c.redshl = s.wtshe[npp] * s.sddes[npp] / (s.sddes[npp] + s.sdno[npp])
                        else:
                            c.redshl = 0.0
                        c.sdmax = (s.wtshe[npp] - c.redshl) * c.thresh / (
                            100.0 - c.thresh
                        ) - s.wtsd[npp]
                        c.sdmax = max(0.0, c.sdmax) * (1.0 + s.turadd)
                        seed_growth = min(s.sdgr * s.sdno[npp] * c.redpun, c.sdmax)
                        s.wtsd[npp] += c.rsd * seed_growth
                        # PODS accumulates REAL sinks cohort by cohort. A tiny
                        # positive remainder can set another pod or extend a root.
                        s.wsddtn = single(s.wsddtn + single(c.rsd * seed_growth))
                        if pod_rsd is not None:
                            seed_mass = single(seed_mass + single(pod_rsd * seed_growth))
                        n_sink = seed_growth
                        if sdgr_for_n is not None:
                            rate = single(sdgr_for_n * single(s.sdno[npp]))
                            n_sink = min(single(rate * single(c.redpun)), c.sdmax)
                        n_growth = single(single(c.aninsd * c.rsd) * n_sink)
                        s.ngrsd = single(s.ngrsd + n_growth)
            c.pgleft = max(0.0, single(c.pgavlr) - single(s.wsddtn * s.agrsd3))
            c.nleft = max(0.0, single(s.navl) - single(s.ngrsd))
            c.pgnpod = c.pgleft
            c.navpod = c.nleft
            if pod_rsd is not None:
                c.pgnpod = max(0.0, pod_carbon - single(seed_mass * s.agrsd3))
            # With a soil N budget, canola can exhaust its entire supply
            # in a single cohort. Keep TEMPOD and AVTEM at Fortran REAL
            # precision here. A positive N remainder sets a new shell and
            # changes the following day's demand in DEMAND.
            limit_by_n = s.crop == "CN" and s.iswnit == "Y"
            c.tempod = 0.0
            for i in range(1, 25):
                response = curv(c.typpdt, c.fnpdt[1], c.fnpdt[2], c.fnpdt[3], c.fnpdt[4], s.tgro[i])
                c.tempod += response
                if limit_by_n:
                    c.tempod = single(c.tempod)
            c.tempod /= 24
            if limit_by_n:
                c.tempod = single(c.tempod)
            if s.iswwat == "Y":
                c.actsw = 0.0
                c.potsw = 0.0
                c.dsw = 0.0
                for i in range(1, s.nlayr + 1):
                    c.dsw = c.dsw + s.dlayr[i]
                    c.flayr = 1.0
                    if c.dsw > c.dswbar:
                        c.flayr = (c.dswbar - (c.dsw - s.dlayr[i])) / s.dlayr[i]
                    c.actsw = c.actsw + (s.sw[i] - s.ll[i]) * s.dlayr[i] * c.flayr
                    c.potsw = c.potsw + (s.dul[i] - s.ll[i]) * s.dlayr[i] * c.flayr
                    if c.flayr < 1.0:
                        break
                c.swbar = c.actsw / c.potsw
                c.swbar = min(c.swbar, 1.0)
                c.swbar = max(c.swbar, 0.0)
            else:
                c.swbar = 1.0
            c.swadd1 = tabex(c.yswbar, c.xswbar, c.swbar, 5)
            c.swadd2 = tabex(c.yswfac, c.xswfac, s.swfac, 4)
            c.shmaxg = s.shvar
            if s.yrdoy > s.yrnr2 and s.yrnr2 > 0:
                for npp in range(1, c.nr2tim + 1):
                    c.nage = c.nr2tim + 1 - npp
                    c.page = s.phtim[c.nr2tim + 1] - s.phtim[npp]
                    c.addshl = 0.0
                    c.supday = 1.0
                    if c.page <= c.lngsh:
                        if s.sheln[npp] > 0.0 and s.grrat1 > 0.0:
                            if c.page >= s.lngpeg:
                                c.addshl = min(
                                    c.pgleft / s.agrsh1,
                                    s.grrat1 * s.sheln[npp],
                                    c.nleft / (s.fninsh * c.cnstres**0.5),
                                )
                                c.supday = min(
                                    (c.pgleft / s.agrsh1) / (s.grrat1 * s.sheln[npp]),
                                    (c.nleft / (s.fninsh * c.cnstres**0.5))
                                    / (s.grrat1 * s.sheln[npp]),
                                    c.swadd1,
                                )
                                c.supday = min(1.0, c.supday)
                            else:
                                c.shlag = max(c.shlag, 0.001)
                                c.addshl = min(
                                    c.pgleft / s.agrsh1,
                                    s.grrat1 * s.sheln[npp] * c.shlag,
                                    c.nleft / (s.fninsh * c.cnstres**0.5),
                                )
                                c.supday = min(
                                    (c.pgleft / s.agrsh1) / (s.grrat1 * s.sheln[npp] * c.shlag),
                                    (c.nleft / (s.fninsh * c.cnstres**0.5))
                                    / (s.grrat1 * s.sheln[npp] * c.shlag),
                                    c.swadd1,
                                )
                                c.supday = min(1.0, c.supday)
                        if c.nage <= 1:
                            c.supde[npp] = c.supday
                            c.avtem[npp] = c.tempod
                        else:
                            c.supde[npp] = (c.supde[npp] * (c.nage - 1) + c.supday) / c.nage
                            c.avtem[npp] = (c.avtem[npp] * (c.nage - 1) + c.tempod) / c.nage
                            if limit_by_n:
                                c.avtem[npp] = single(c.avtem[npp])
                        s.wshdtn = s.wshdtn + c.addshl
                        s.ngrsh = s.ngrsh + c.addshl * c.proshi * 0.16 * c.cnstres**0.5
                        if c.pgleft < 1.0e-6:
                            c.pgleft = 0.0
                        if c.addshl < 1.0e-6:
                            c.addshl = 0.0
                        c.pgleft = max(0.0, single(c.pgleft - single(c.addshl * s.agrsh1)))
                        c.nleft = max(
                            0.0, single(c.nleft - single(c.addshl * (s.fninsh * c.cnstres**0.5)))
                        )
                    c.shmine = 0.0
                    c.chmine = 0.0
                    if s.sddes[npp] > 0.0:
                        c.redshl = s.wtshe[npp] * s.sddes[npp] / (s.sddes[npp] + s.sdno[npp])
                    else:
                        c.redshl = 0.0
                    c.sdmaxx = (s.wtshe[npp] - c.redshl) * c.thresh / (100.0 - c.thresh)
                    if s.shelwt - c.wtshm > 0.0 and c.sdmaxx >= s.wtsd[npp]:
                        c.shmine = s.nrussh / 0.16 * s.wtshe[npp] / (s.shelwt - c.wtshm)
                        c.shmine = max(c.shmine, 0.0)
                        c.chmine = s.crussh * s.wtshe[npp] / (s.shelwt - c.wtshm)
                        c.chmine = max(c.chmine, 0.0)
                    s.toshmine = s.toshmine + c.shmine
                    s.tochmine = s.tochmine + c.chmine
                    s.wtshe[npp] = s.wtshe[npp] + c.addshl - c.shmine - c.chmine
                    s.wtshe[npp] = max(0.0, s.wtshe[npp])
                s.wtabrt = 0.0
                for npp in range(1, c.nr2tim + 1):
                    c.page = s.phtim[c.nr2tim + 1] - s.phtim[npp]
                    if c.page >= s.lagsd and c.page < s.lagsd + s.tdumx and s.sdno[npp] <= 0.0:
                        if c.supde[npp] >= c.setmax:
                            c.shrat = 1.0
                        else:
                            c.shrat = c.supde[npp] / c.setmax
                        s.sdno[npp] = (
                            min(c.shrat, c.avtem[npp] * (s.drpp**1.0)) * s.sheln[npp] * c.sdpdvr
                            + s.sdno[npp]
                        )
                        c.wtabr = 0.0
                        c.start = s.sheln[npp]
                        s.sheln[npp] = s.sheln[npp] * min(c.shrat, c.avtem[npp] * (s.drpp**1.0))
                        if c.start > 0.0:
                            c.wtabr = (c.start - s.sheln[npp]) * s.wtshe[npp] / c.start
                        s.wtshe[npp] = s.wtshe[npp] - c.wtabr
                        s.wtshe[npp] = max(0.0, s.wtshe[npp])
                        s.wtabrt = s.wtabrt + c.wtabr
            c.aflw = c.rflwab * (1.0 - s.tdumx) * (1.0 - c.swadd2)
            c.flwrdy = 0.0
            for npp in range(1, c.nr1tim + 1):
                if s.flwn[npp] > 0.0001:
                    c.pnage = s.pntim[c.nr1tim + 1] - s.pntim[npp]
                    s.flwn[npp] = s.flwn[npp] * (1.0 - c.aflw)
                    if c.pnage >= s.phthrs[6]:
                        c.flwfrc = 0.0
                        if s.tdumx > 0.0001:
                            c.flwfrc = (c.pnage - s.phthrs[6]) / s.tdumx
                        c.flwfrc = min(c.flwfrc, 1.0)
                        c.flwfrc = max(c.flwfrc, 0.0)
                        c.flwrdy = c.flwfrc * s.flwn[npp] + c.flwrdy
                        s.flwn[npp] = (1.0 - c.flwfrc) * s.flwn[npp]
            c.pmax = c.pgavlr / (s.sdvar * s.agrsd1 * c.sdpdvr) * (1.0 / c.podur)
            if s.yrdoy >= s.yrnr2 and s.yrnr2 > 0:
                c.fladd = c.flwrdy * c.tempod * (s.drpp**1.3) * min(c.swadd1, c.swadd2) * s.xfrt
                if s.das > s.ndset and c.mnespm > 0.0:
                    c.accage = c.accage + c.tempod * s.drpp * s.swfac / c.mnespm
                    c.accage = min(1.0, c.accage)
                c.rnitpd = (s.rnitp * 0.01 - c.prolff * 0.16) / (s.fninl - c.prolff * 0.16)
                c.rnitpd = min(1.1, c.rnitpd)
                c.rnitpd = max(0.1, c.rnitpd)
                c.podadd = (
                    c.pmax
                    * c.tempod
                    * (s.drpp**1.3)
                    * min(c.swadd1, c.swadd2, c.rnitpd)
                    * max((1.0 - c.accage), 0.0)
                )
                s.sheln[c.nr2tim + 1] = min(
                    c.podadd,
                    c.pgnpod / (c.shmaxg * s.agrsh1),
                    c.fladd,
                    c.navpod / (c.shmaxg * (s.fninsh * c.cnstres**0.5)),
                )
                if _reaches_full_load(s):
                    c.triggr = 1
                if s.das >= s.ndset and c.triggr == 1:
                    s.sheln[c.nr2tim + 1] = 0.0
            c.flwadd = (
                2.0 * c.pmax * c.tempod * (s.drpp**1.3) * min(c.swadd1, c.swadd2, c.cnstres**0.5)
            )
            s.flwn[c.nr1tim + 1] = min(
                c.flwadd,
                c.pgnpod / (c.shmaxg * 0.1 * s.agrsh1),
                c.navpod / (c.shmaxg * 0.1 * (s.fninsh * c.cnstres**0.5)),
            )
            if s.das >= s.ndset and c.triggr == 1:
                s.flwn[c.nr1tim + 1] = 0.0
            s.seedno = 0.0
            s.podno = 0.0
            if s.yrdoy >= s.yrnr2 and s.yrnr2 > 0:
                for npp in range(1, c.nr2tim + 1 + 1):
                    c.page = s.phtim[c.nr2tim + 1] - s.phtim[npp]
                    if c.page > s.lngpeg:
                        s.podno = s.podno + s.sheln[npp]
                        s.seedno = s.seedno + s.sdno[npp]
                        if c.page >= s.lagsd:
                            if s.sddes[npp] > 0.0:
                                c.redshl = (
                                    s.wtshe[npp] * s.sddes[npp] / (s.sddes[npp] + s.sdno[npp])
                                )
                            else:
                                c.redshl = 0.0
                            c.sdmaxx = (s.wtshe[npp] - c.redshl) * c.thresh / (100.0 - c.thresh)
                            if (
                                (s.wtsd[npp] >= 0.95 * c.sdmaxx)
                                and (s.wtshe[npp] > 0.001)
                                or (c.page > c.xmpage)
                            ):
                                c.podmat = c.podmat + s.sheln[npp]
            if c.podmat > 0.0 and s.podno > 0.0:
                s.pctmat = c.podmat * 100.0 / s.podno


def _seed_n_response(concentration: float, minimum: float, theta: float) -> float:
    """PODCOMP's hyperbolic response to seed N concentration, in Fortran REAL."""
    # Keep both terms in the order used by PODS.for. The final subtraction
    # controls whether there is any nitrogen left to set a new pod.
    first = single(single(concentration / minimum) + 1.0)
    term = single(single(4.0 * theta * concentration) / minimum)
    discriminant = single(single(first * first) - term)
    return single(single(first - single(discriminant**0.5)) / (2.0 * theta))


def podcomp(s: State, phase: Phase | int) -> None:
    """Adjust seed composition to the available carbon and nitrogen."""
    c = s.podcomp
    if phase == EMERG:
        s.pods.cumsig = 1.0
        c.ration = 1.0
        c.ratioc = 1.0
    elif phase == Phase.INTEGR:
        c.pninsd = s.fninsd
        s.pods.aninsd = s.fninsd
        c.dtlip = 0.0
        c.dtcar = 0.0
        s.agrsd3 = s.agrsd1
        s.pods.rsd = 1.0
        c.crsd = 1.0
        c.nrsd = 1.0
        c.xrsd = 1.0
        if s.pods.pgavlr <= 0.00001:
            s.pods.rsd = 0.0
        elif s.gdmsd <= 0.0001:
            s.pods.rsd = 1.0
        else:
            c.crsd2 = s.pods.pgavlr / (s.gdmsd * s.agrsd1)
            c.crsd = min(c.crsd2, 1.0)
            # Reuse the same REAL denominator for the N requirement and
            # concentration. Its rounding determines how much N reaches pods.
            potential = min(single(s.pods.pgavlr / s.agrsd1), s.gdmsd)
            c.nreq = single(s.fninsd * potential)
            c.nrsd = s.navl / c.nreq
            s.pods.cumsig = _next_load(s.pods.cumsig, c.crsd)
            c.pninsd = single(s.navl / potential)
            if c.nrsd <= 1.0:
                theta, promin = single(c.theta), single(c.promin)
                c.xrsd = single(
                    _seed_n_response(c.pninsd, promin, theta)
                    / _seed_n_response(single(s.fninsd), promin, theta)
                )
                available = single(c.xrsd * single(potential))
                if available > 1.0e-5:
                    s.pods.aninsd = single(s.navl / available)
                else:
                    s.pods.aninsd = s.fninsd
                s.pods.aninsd = min(s.pods.aninsd, s.fninsd)
            else:
                if c.crsd2 <= 1.0:
                    s.pods.aninsd = min(c.pninsd, c.promax)
                elif c.crsd2 > 1.0 and s.pods.cumsig < 0.98:
                    s.pods.aninsd = s.fninsd
                    if s.navl > 0.0:
                        c.ration = (s.navl / (s.pods.pgavlr / s.agrsd1)) / s.fninsd
                        c.ratioc = 1.0 / c.ration
                        if c.ration >= 1.0:
                            s.pods.aninsd = min(s.fninsd * (1.0 + (c.ration - 1.0) / 3.0), c.promax)
                        else:
                            s.pods.aninsd = max(s.fninsd * (1.0 - (c.ratioc - 1.0) / 3.0), c.promin)
                elif c.crsd2 > 1.0 and s.pods.cumsig >= 0.98:
                    s.pods.aninsd = s.fninsd
            if c.nrsd <= 1.0 or c.crsd2 <= 1.0 or s.pods.cumsig < 0.98:
                c.dtlip = 0.33 * (s.fninsd - s.pods.aninsd) * 6.25
                c.dtcar = (s.fninsd - s.pods.aninsd) * 6.25 - c.dtlip
                s.potlip = s.potlip + c.dtlip
                s.potcar = s.potcar + c.dtcar
                c.total = s.potlip + s.pods.aninsd * 6.25 + s.potcar + c.pminsd + c.poasd + c.pligsd
                s.agrsd3 = single(
                    c.pminsd * c.rmin
                    + c.pligsd * c.rlig
                    + c.poasd * c.roa
                    + s.potlip * c.rlip
                    + s.potcar * c.rch2o
                )
                # The same rounded costs are reused for seed growth and
                # for the remaining resources in PODS and CROPGRO.
                s.pods.aninsd = single(s.pods.aninsd)
                c.dmsdn = single(s.navl / s.pods.aninsd)
                c.dmsdc = single(s.pods.pgavlr / s.agrsd3)
                demand = single(s.gdmsd)
                # With N in excess, the transition to full pod load can still
                # set a cohort before NDSET. Rounding GDMSD only at the end can
                # exhaust NAVPOD and change which cohort supplies ADDSHL to
                # DEMAND on the following days.
                if c.nrsd > 1.0 and s.das < s.ndset and _reaches_full_load(s):
                    demand = s.demand.gdmsd_real
                s.pods.rsd = min(single(min(c.dmsdn, c.dmsdc) / demand), 1.0)
                s.pods.rsd = max(0.0, s.pods.rsd)
