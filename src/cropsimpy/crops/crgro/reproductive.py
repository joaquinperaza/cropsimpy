"""Grow each cohort of flowers, pods, shells and seeds.

Fortran sources: Plant/CROPGRO/PODS.for.
"""

from collections.abc import Callable

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv, tabex

from ._power import pow_half_real
from .state import EMERG, NCOHORTS, State


def _next_load(
    previous: float, carbon_ratio: float, real: Callable[[float], float] = float
) -> float:
    """PODCOMP's moving average of the carbon supply relative to demand."""
    return real(real(real(0.8) * previous) + real(real(0.2) * carbon_ratio))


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


def _seed_ceiling(s: State, i: int, real: Callable[[float], float]) -> float:
    """Available seed capacity before TURADD, including damaged seeds."""
    shell, seed = real(s.wtshe[i]), real(s.wtsd[i])
    number, lost = real(s.sdno[i]), real(s.sddes[i])
    c = s.pods
    c.redshl = real(real(shell * lost) / real(lost + number)) if lost > 0.0 else 0.0
    threshold = real(c.thresh)
    limit = real(real(shell - c.redshl) * threshold)
    return max(0.0, real(real(limit / real(100.0 - threshold)) - seed))


def _seed_growth(
    s: State, i: int, real: Callable[[float], float], sdgr_for_n: float | None = None
) -> float:
    """Allocate one cohort and accumulate both seed sinks in PODS order.

    As in NFIX, the same operations can be checked at the storage precision
    of a Fortran call. The coupled crop retains continuous masses in double
    precision and accumulates the daily seed debits in REAL.
    """
    c = s.pods
    c.sdmax = real(_seed_ceiling(s, i, real) * real(1.0 + real(s.turadd)))
    rate = real(real(s.sdgr) * real(s.sdno[i]))
    demand = min(real(rate * real(c.redpun)), c.sdmax)
    growth = real(real(c.rsd) * demand)
    s.wtsd[i] = real(real(s.wtsd[i]) + growth)
    s.wsddtn = single(s.wsddtn + single(growth))
    n_sink = demand
    if sdgr_for_n is not None:
        rate = single(sdgr_for_n * single(s.sdno[i]))
        n_sink = min(single(rate * single(c.redpun)), c.sdmax)
    n_growth = single(single(real(c.aninsd) * real(c.rsd)) * n_sink)
    s.ngrsd = single(s.ngrsd + n_growth)
    return demand


_MIN_SHELL_GROWTH = single(1.0e-6)
_MIN_LAG = single(0.001)


def _shell_growth(s: State, i: int, real: Callable[[float], float]) -> None:
    """Calculate ADDSHL and SUPDAY, then charge both resources for this cohort."""
    c = s.pods
    stress = real(real(c.cnstres) ** 0.5)
    n_cost = real(real(s.fninsh) * stress)
    c.addshl, c.supday = 0.0, 1.0
    if s.sheln[i] > 0.0 and s.grrat1 > 0.0:
        potential = real(real(s.grrat1) * real(s.sheln[i]))
        if c.page < s.lngpeg:
            if single(c.shlag) < _MIN_LAG:
                c.shlag = real(0.001)
            potential = real(potential * real(c.shlag))
        carbon = real(c.pgleft / real(s.agrsh1))
        nitrogen = real(c.nleft / n_cost)
        c.addshl = min(carbon, potential, nitrogen)
        c.supday = min(real(carbon / potential), real(nitrogen / potential), c.swadd1, 1.0)

    # PODS accumulates before the two minimum checks. NGRSH uses PROSHI
    # and 0.16 in sequence, while NLEFT uses the stored product FNINSH.
    # The two are not interchangeable at a nearly exhausted N budget.
    s.wshdtn = real(s.wshdtn + c.addshl)
    protein = real(c.addshl * real(c.proshi))
    s.ngrsh = real(s.ngrsh + real(real(protein * real(0.16)) * stress))
    if single(c.pgleft) < _MIN_SHELL_GROWTH:
        c.pgleft = 0.0
    if single(c.addshl) < _MIN_SHELL_GROWTH:
        c.addshl = 0.0
    c.pgleft = max(0.0, single(c.pgleft - single(c.addshl * real(s.agrsh1))))
    c.nleft = max(0.0, single(c.nleft - single(c.addshl * n_cost)))


def _after_seed_growth(s: State, real: Callable[[float], float]) -> None:
    """Supply for both shell growth and pod set before any shell costs."""
    c = s.pods
    c.pgleft = max(0.0, real(single(c.pgavlr) - single(s.wsddtn * s.agrsd3)))
    c.nleft = max(0.0, real(single(s.navl) - single(s.ngrsd)))
    c.pgnpod, c.navpod = c.pgleft, c.nleft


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
                        c.sdmax = _seed_ceiling(s, npp, float)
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
                        seed_growth = _seed_growth(s, npp, float, sdgr_for_n)
                        if pod_rsd is not None:
                            seed_mass = single(seed_mass + single(pod_rsd * seed_growth))
            _after_seed_growth(s, float)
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
                        _shell_growth(s, npp, float)
                        if c.nage <= 1:
                            c.supde[npp] = c.supday
                            c.avtem[npp] = c.tempod
                        else:
                            c.supde[npp] = (c.supde[npp] * (c.nage - 1) + c.supday) / c.nage
                            c.avtem[npp] = (c.avtem[npp] * (c.nage - 1) + c.tempod) / c.nage
                            if limit_by_n:
                                c.avtem[npp] = single(c.avtem[npp])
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


def _seed_n_response(
    concentration: float, minimum: float, theta: float, real: Callable[[float], float]
) -> float:
    """PODCOMP's hyperbolic response to seed N concentration, in Fortran REAL."""
    # Keep both terms in the order used by PODS.for. The final subtraction
    # controls whether there is any nitrogen left to set a new pod.
    first = single(single(concentration / minimum) + 1.0)
    term = single(single(4.0 * theta * concentration) / minimum)
    discriminant = single(single(first * first) - term)
    # The Linux reference uses powf for REAL ** REAL. The coupled
    # calculation takes the power in binary64 before storing its result.
    root = pow_half_real(discriminant) if real is single else single(discriminant**0.5)
    return single(single(first - root) / (2.0 * theta))


def podcomp(s: State, phase: Phase | int) -> None:
    """Adjust seed composition to the available carbon and nitrogen."""
    c = s.podcomp
    if phase == EMERG:
        s.pods.cumsig = 1.0
        c.ration = 1.0
        c.ratioc = 1.0
    elif phase == Phase.INTEGR:
        _compose_seeds(s, float)


def _compose_seeds(s: State, real: Callable[[float], float]) -> None:
    """PODCOMP in source order, with shared quotients for both budgets."""
    c = s.podcomp
    f = real
    p = s.pods
    carbon, nitrogen = f(p.pgavlr), f(s.navl)
    demand, cost, fraction = f(s.gdmsd), f(s.agrsd1), f(s.fninsd)
    c.pninsd = p.aninsd = fraction
    c.dtlip = c.dtcar = 0.0
    s.agrsd3 = cost
    p.rsd = c.crsd = c.nrsd = c.xrsd = 1.0
    if single(carbon) <= single(0.00001):
        p.rsd = 0.0
        return
    if single(demand) <= single(0.0001):
        return

    c.crsd2 = f(carbon / f(demand * cost))
    c.crsd = min(c.crsd2, 1.0)
    carbon_limit = f(carbon / cost)
    potential = min(single(carbon_limit), demand)
    c.nreq = single(fraction * potential)
    c.nrsd = f(nitrogen / c.nreq)
    p.cumsig = _next_load(p.cumsig, c.crsd, real)
    c.pninsd = single(nitrogen / potential)
    if c.nrsd <= 1.0:
        theta, minimum = single(c.theta), single(c.promin)
        c.xrsd = single(
            _seed_n_response(c.pninsd, minimum, theta, real)
            / _seed_n_response(single(fraction), minimum, theta, real)
        )
        available = single(c.xrsd * single(potential))
        if available > single(1.0e-5):
            p.aninsd = min(single(nitrogen / available), fraction)
    elif c.crsd2 <= 1.0:
        p.aninsd = min(c.pninsd, f(c.promax))
    elif p.cumsig < f(0.98):
        if nitrogen > 0.0:
            c.ration = f(f(nitrogen / carbon_limit) / fraction)
            c.ratioc = f(1.0 / c.ration)
            if c.ration >= 1.0:
                scale = f(1.0 + f(f(c.ration - 1.0) / 3.0))
                p.aninsd = min(f(fraction * scale), f(c.promax))
            else:
                scale = f(1.0 - f(f(c.ratioc - 1.0) / 3.0))
                p.aninsd = max(f(fraction * scale), f(c.promin))
    else:
        return

    delta = f(fraction - p.aninsd)
    c.dtlip = f(f(f(0.33) * delta) * 6.25)
    c.dtcar = f(f(delta * 6.25) - c.dtlip)
    s.potlip = f(f(s.potlip) + c.dtlip)
    s.potcar = f(f(s.potcar) + c.dtcar)
    total = f(f(s.potlip + f(p.aninsd * 6.25)) + s.potcar)
    c.total = f(f(f(total + f(c.pminsd)) + f(c.poasd)) + f(c.pligsd))
    # The construction cost is a left-to-right sum of five products.
    price = f(f(c.pminsd) * f(c.rmin))
    price = f(price + f(f(c.pligsd) * f(c.rlig)))
    price = f(price + f(f(c.poasd) * f(c.roa)))
    price = f(price + f(s.potlip * f(c.rlip)))
    s.agrsd3 = single(price + f(s.potcar * f(c.rch2o)))
    p.aninsd = single(p.aninsd)
    c.dmsdn = single(nitrogen / p.aninsd)
    c.dmsdc = single(carbon / s.agrsd3)
    # DEMAND accumulates in REAL at the transition to full pod load.
    if c.nrsd > 1.0 and s.das < s.ndset and _reaches_full_load(s):
        demand = s.demand.gdmsd_real
    p.rsd = max(0.0, min(single(min(c.dmsdn, c.dmsdc) / single(demand)), 1.0))
