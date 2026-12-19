"""Grow each cohort of flowers, pods, shells and seeds.

PODS and PODCOMP use the same REAL values for seed growth, C and N costs,
and the supply for setting the next cohort. Keep their operation order
even where two expressions would be equivalent in exact arithmetic.

Fortran source: Plant/CROPGRO/PODS.for.
"""

from collections.abc import Callable

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import single as f
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv_real, tabex_real

from ._power import pow_half_real, pow_real
from .freshwt import freshwt
from .state import EMERG, NCOHORTS, State

_MIN_SHELL_GROWTH = f(1.0e-6)
_MIN_LAG = f(0.001)


def _shell_weight(s: State, i: int) -> float:
    """Seed mass capacity of the surviving shells, before subtracting existing seeds."""
    c = s.pods
    shell, lost = f(s.wtshe[i]), f(s.sddes[i])
    c.redshl = f(f(shell * lost) / f(lost + f(s.sdno[i]))) if lost > 0.0 else 0.0
    threshold = f(c.thresh)
    return f(f(f(shell - c.redshl) * threshold) / f(100.0 - threshold))


def _seed_ceiling(s: State, i: int) -> float:
    """Available seed capacity before TURADD, including damaged seeds."""
    return max(0.0, f(_shell_weight(s, i) - f(s.wtsd[i])))


def _seed_growth(s: State, i: int, real: Callable[[float], float] = f) -> float:
    """Accumulate seed mass and both resource sinks from the same SDGR."""
    c = s.pods
    c.sdmax = real(_seed_ceiling(s, i) * real(1.0 + real(s.turadd)))
    rate = real(real(s.sdgr) * real(s.sdno[i]))
    demand = min(real(rate * real(c.redpun)), c.sdmax)
    growth = real(real(c.rsd) * demand)
    s.wtsd[i] = real(real(s.wtsd[i]) + growth)
    s.wsddtn = real(s.wsddtn + growth)
    # PODS multiplies ANINSD by RSD first. Multiplying the rounded seed
    # growth by ANINSD instead can change the N available for the next pod.
    n_growth = real(real(real(c.aninsd) * real(c.rsd)) * demand)
    s.ngrsd = real(s.ngrsd + n_growth)
    return demand


def _shell_growth(s: State, i: int, real: Callable[[float], float] = f) -> None:
    """Calculate ADDSHL and SUPDAY, then charge both resources for this cohort."""
    c = s.pods
    stress = pow_half_real(c.cnstres)
    n_cost = real(real(s.fninsh) * stress)
    c.addshl, c.supday = 0.0, 1.0
    if s.sheln[i] > 0.0 and s.grrat1 > 0.0:
        potential = real(real(s.grrat1) * real(s.sheln[i]))
        if c.page < s.lngpeg:
            if f(c.shlag) < _MIN_LAG:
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
    if f(c.pgleft) < _MIN_SHELL_GROWTH:
        c.pgleft = 0.0
    if f(c.addshl) < _MIN_SHELL_GROWTH:
        c.addshl = 0.0
    c.pgleft = max(0.0, f(c.pgleft - f(c.addshl * real(s.agrsh1))))
    c.nleft = max(0.0, f(c.nleft - f(c.addshl * n_cost)))


def _after_seed_growth(s: State, real: Callable[[float], float] = f) -> None:
    """Supply for both shell growth and pod set before any shell costs."""
    c = s.pods
    c.pgleft = max(0.0, real(real(c.pgavlr) - real(s.wsddtn * s.agrsd3)))
    c.nleft = max(0.0, real(real(s.navl) - real(s.ngrsd)))
    # These two values are retained while PGLEFT and NLEFT pay for the shells.
    c.pgnpod, c.navpod = c.pgleft, c.nleft


def _get_temperatures(s: State) -> None:
    """Mean of the 24 hourly temperature responses for pod growth."""
    c = s.pods
    c.tempod = 0.0
    for h in range(1, 25):
        factor = curv_real(c.typpdt, c.fnpdt[1], c.fnpdt[2], c.fnpdt[3], c.fnpdt[4], s.tgro[h])
        c.tempod = f(c.tempod + factor)
    c.tempod = f(c.tempod / 24.0)


def _get_water(s: State) -> None:
    """Water available down to DSWBAR, including the partial layer at the limit."""
    c = s.pods
    c.swbar = 1.0
    if s.iswwat == "Y":
        c.actsw = c.potsw = c.dsw = 0.0
        for i in range(1, s.nlayr + 1):
            depth = f(s.dlayr[i])
            c.dsw = f(c.dsw + depth)
            c.flayr = 1.0
            if c.dsw > c.dswbar:
                c.flayr = f(f(c.dswbar - f(c.dsw - depth)) / depth)
            actual = f(f(f(s.sw[i]) - f(s.ll[i])) * depth)
            potential = f(f(f(s.dul[i]) - f(s.ll[i])) * depth)
            c.actsw = f(c.actsw + f(actual * c.flayr))
            c.potsw = f(c.potsw + f(potential * c.flayr))
            if c.flayr < 1.0:
                break
        c.swbar = max(0.0, min(f(c.actsw / c.potsw), 1.0))
    c.swadd1 = tabex_real(c.yswbar, c.xswbar, c.swbar, 5)
    c.swadd2 = tabex_real(c.yswfac, c.xswfac, s.swfac, 4)


def _grow_shells(s: State) -> None:
    """Grow shells and remobilize reserves from the cohorts still filling."""
    c = s.pods
    for i in range(1, c.nr2tim + 1):
        c.nage = c.nr2tim + 1 - i
        c.page = f(s.phtim[c.nr2tim + 1] - s.phtim[i])
        c.addshl = 0.0
        c.supday = 1.0
        if c.page <= c.lngsh:
            _shell_growth(s, i)
            # SUPDE and AVTEM average only the days within the shell growth period.
            if c.nage <= 1:
                c.supde[i] = c.supday
                c.avtem[i] = c.tempod
            else:
                supply = f(c.supde[i] * (c.nage - 1))
                temperature = f(c.avtem[i] * (c.nage - 1))
                c.supde[i] = f(f(supply + c.supday) / c.nage)
                c.avtem[i] = f(f(temperature + c.tempod) / c.nage)
        c.shmine = c.chmine = 0.0
        c.sdmaxx = _shell_weight(s, i)
        available = f(s.shelwt - c.wtshm)
        if available > 0.0 and c.sdmaxx >= s.wtsd[i]:
            c.shmine = max(0.0, f(f(f(s.nrussh / f(0.16)) * s.wtshe[i]) / available))
            c.chmine = max(0.0, f(f(s.crussh * s.wtshe[i]) / available))
        s.toshmine = f(s.toshmine + c.shmine)
        s.tochmine = f(s.tochmine + c.chmine)
        s.wtshe[i] = max(0.0, f(f(f(s.wtshe[i] + c.addshl) - c.shmine) - c.chmine))


def _set_seeds(s: State) -> None:
    """Set seeds once as a cohort crosses LAGSD and account for aborted shell mass."""
    c = s.pods
    s.wtabrt = 0.0
    for i in range(1, c.nr2tim + 1):
        c.page = f(s.phtim[c.nr2tim + 1] - s.phtim[i])
        if s.lagsd <= c.page < f(s.lagsd + s.tdumx) and s.sdno[i] <= 0.0:
            c.shrat = 1.0 if c.supde[i] >= c.setmax else f(c.supde[i] / c.setmax)
            survival = min(c.shrat, f(c.avtem[i] * s.drpp))
            c.start = s.sheln[i]
            survivors = f(c.start * survival)
            s.sdno[i] = f(f(survivors * c.sdpdvr) + s.sdno[i])
            s.sheln[i] = survivors
            c.wtabr = 0.0
            if c.start > 0.0:
                c.wtabr = f(f(f(c.start - s.sheln[i]) * s.wtshe[i]) / c.start)
            s.wtshe[i] = max(0.0, f(s.wtshe[i] - c.wtabr))
            s.wtabrt = f(s.wtabrt + c.wtabr)


def _add_pods(s: State) -> None:
    """Advance flowers into pods and limit new cohorts by the post-seed supply."""
    c = s.pods
    c.aflw = f(f(c.rflwab * f(1.0 - s.tdumx)) * f(1.0 - c.swadd2))
    c.flwrdy = 0.0
    for i in range(1, c.nr1tim + 1):
        if s.flwn[i] > f(0.0001):
            c.pnage = f(s.pntim[c.nr1tim + 1] - s.pntim[i])
            s.flwn[i] = f(s.flwn[i] * f(1.0 - c.aflw))
            if c.pnage >= s.phthrs[6]:
                c.flwfrc = 0.0
                if s.tdumx > f(0.0001):
                    c.flwfrc = f(f(c.pnage - s.phthrs[6]) / s.tdumx)
                c.flwfrc = min(1.0, max(c.flwfrc, 0.0))
                c.flwrdy = f(f(c.flwfrc * s.flwn[i]) + c.flwrdy)
                s.flwn[i] = f(f(1.0 - c.flwfrc) * s.flwn[i])
    cost = f(f(s.sdvar * s.agrsd1) * c.sdpdvr)
    c.pmax = f(f(c.pgavlr / cost) * f(1.0 / c.podur))
    daylength = pow_real(s.drpp, 1.3)
    nstress = pow_half_real(c.cnstres)
    shell_n = f(s.fninsh * nstress)
    if s.yrdoy >= s.yrnr2 > 0:
        c.fladd = f(f(f(f(c.flwrdy * c.tempod) * daylength) * min(c.swadd1, c.swadd2)) * s.xfrt)
        if s.das > s.ndset and c.mnespm > 0.0:
            rate = f(f(f(c.tempod * s.drpp) * s.swfac) / c.mnespm)
            c.accage = min(f(c.accage + rate), 1.0)
        residual = f(c.prolff * f(0.16))
        c.rnitpd = f(f(f(s.rnitp * f(0.01)) - residual) / f(s.fninl - residual))
        c.rnitpd = max(f(0.1), min(c.rnitpd, f(1.1)))
        next_pods = f(f(c.pmax * c.tempod) * daylength)
        next_pods = f(next_pods * min(c.swadd1, c.swadd2, c.rnitpd))
        c.podadd = f(next_pods * max(f(1.0 - c.accage), 0.0))
        s.sheln[c.nr2tim + 1] = min(
            c.podadd,
            f(c.pgnpod / f(c.shmaxg * s.agrsh1)),
            c.fladd,
            f(c.navpod / f(c.shmaxg * shell_n)),
        )
        # Once full load is reached, TRIGGR stays set for the rest of the season.
        if c.triggr == 0 and c.cumsig < f(0.98):
            c.triggr = 1
        if s.das >= s.ndset and c.triggr == 1:
            s.sheln[c.nr2tim + 1] = 0.0
    flowers = f(f(f(2.0 * c.pmax) * c.tempod) * daylength)
    c.flwadd = f(flowers * min(c.swadd1, c.swadd2, nstress))
    weight = f(c.shmaxg * f(0.1))
    s.flwn[c.nr1tim + 1] = min(
        c.flwadd, f(c.pgnpod / f(weight * s.agrsh1)), f(c.navpod / f(weight * shell_n))
    )
    if s.das >= s.ndset and c.triggr == 1:
        s.flwn[c.nr1tim + 1] = 0.0


def _count_pods(s: State) -> None:
    """Count pods beyond the peg stage, including today’s cohort in the age test."""
    c = s.pods
    s.seedno = s.podno = 0.0
    if s.yrdoy >= s.yrnr2 > 0:
        for i in range(1, c.nr2tim + 2):
            c.page = f(s.phtim[c.nr2tim + 1] - s.phtim[i])
            if c.page > s.lngpeg:
                s.podno = f(s.podno + s.sheln[i])
                s.seedno = f(s.seedno + s.sdno[i])
                if c.page >= s.lagsd:
                    c.sdmaxx = _shell_weight(s, i)
                    if (
                        s.wtsd[i] >= f(f(0.95) * c.sdmaxx) and s.wtshe[i] > f(0.001)
                    ) or c.page > c.xmpage:
                        c.podmat = f(c.podmat + s.sheln[i])
        freshwt(s, Phase.INTEGR, harvf=s.harvf)
    if c.podmat > 0.0 and s.podno > 0.0:
        s.pctmat = f(f(c.podmat * 100.0) / s.podno)


def pods(s: State, phase: Phase | int) -> None:
    """Grow each cohort of flowers, pods, shells and seeds in PODS order."""
    c = s.pods
    if phase == Phase.RUNINIT:
        c.mnespm = f(f(s.phthrs[10]) - f(s.phthrs[9]))
        s.lngpeg = f(f(s.phthrs[7]) - f(s.phthrs[6]))
        s.lagsd = f(f(s.phthrs[8]) - f(s.phthrs[6]))
        s.sdvar = f(f(c.wtpsd) / f(c.sfdur))
        fraction = f(f(100.0 - f(c.thresh)) / f(c.thresh))
        protein = f(f(1.0 - f(c.proshi)) / f(1.0 - f(c.proshf)))
        duration = f(f(c.lngsh) - f(f(0.85) * s.lngpeg))
        s.shvar = f(f(f(f(c.wtpsd) * f(c.sdpdvr)) * fraction) / f(duration * protein))
        return
    if phase == Phase.SEASINIT:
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
        s.wtsd = [0.0] * (NCOHORTS + 1)
        s.wtshe = [0.0] * (NCOHORTS + 1)
        c.rprpun = 1.0
        c.pgavlr = 0.0
        s.sdno = [0.0] * (NCOHORTS + 1)
        s.agrsd3 = s.agrsd1
        s.sheln = [0.0] * (NCOHORTS + 1)
        s.flwn = [0.0] * (NCOHORTS + 1)
        freshwt(s, phase, idetl=s.idetl)
        return
    if phase == EMERG:
        c.accage = 0.0
        c.aflw = 0.0
        c.cnstres = 1.0
        c.cpstres = 1.0
        s.fninsh = f(f(c.proshi) * f(0.16))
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
        return
    if phase != Phase.INTEGR:
        return
    c.podmat = s.wsddtn = s.wshdtn = s.ngrsd = s.ngrsh = 0.0
    c.nleft = c.pgleft = s.toshmine = s.tochmine = 0.0
    if s.yrnr1 <= 0 or s.yrdoy < s.yrnr1:
        return
    c.nr1tim = max(timdif(s.yrnr1, s.yrdoy), 0)
    c.pgavlr = f(s.pgavl * s.xfrt)
    # Eight-day moving averages of N and P stress.
    c.cnstres = f(f(0.875 * c.cnstres) + f(0.125 * s.nstres))
    c.cpstres = f(f(0.875 * c.cpstres) + f(0.125 * s.pstres2))
    c.redpun = 1.0
    if s.puncsd > 0.0:
        c.redpun = max(0.0, f(1.0 - f(f(s.punctr / s.puncsd) * c.rprpun)))
    if s.yrdoy > s.yrnr2 > 0:
        c.nr2tim = max(timdif(s.yrnr2, s.yrdoy), 0)
        # First find the mature shells that cannot contribute to remobilization.
        c.wtshmy = c.wtshm
        c.wtshm = 0.0
        for i in range(1, c.nr2tim + 1):
            if i > NCOHORTS:
                raise ValueError("too many CROPGRO pod cohorts")
            c.page = f(s.phtim[c.nr2tim + 1] - s.phtim[i])
            if c.page >= s.lagsd:
                c.sdmax = _seed_ceiling(s, i)
                if c.sdmax <= 0.0:
                    c.wtshm = f(c.wtshm + s.wtshe[i])
        s.wtshmt = f(c.wtshm - c.wtshmy)
        # PODS computes its own ratios before PODCOMP resets RSD and
        # adjusts seed composition. The local CRSD and NRSD are distinct.
        c.rsd = 1.0
        if s.gdmsd > 0.0:
            c.crsd = min(f(c.pgavlr / f(s.gdmsd * s.agrsd1)), 1.0)
            c.nreq = f(s.fninsd * min(f(c.pgavlr / s.agrsd1), s.gdmsd))
            c.nrsd = f(s.navl / c.nreq) if c.nreq > 0.0 else 1.0
            c.rsd = min(c.crsd, c.nrsd, 1.0)
        s.agrsd3, c.aninsd = s.agrsd1, s.fninsd
        podcomp(s, phase)
        for i in range(1, c.nr2tim + 1):
            c.page = f(s.phtim[c.nr2tim + 1] - s.phtim[i])
            if c.page >= s.lagsd:
                _seed_growth(s, i)
    _after_seed_growth(s)
    _get_temperatures(s)
    _get_water(s)
    c.shmaxg = s.shvar
    if s.yrdoy > s.yrnr2 > 0:
        _grow_shells(s)
        _set_seeds(s)
    _add_pods(s)
    _count_pods(s)


def _seed_n_response(concentration: float, minimum: float, theta: float) -> float:
    """PODCOMP's hyperbolic response to seed N concentration, in Fortran REAL."""
    # The final subtraction determines how much N remains to set the next pod.
    first = f(f(concentration / minimum) + 1.0)
    term = f(f(f(4.0 * theta) * concentration) / minimum)
    discriminant = f(f(first * first) - term)
    return f(f(first - pow_half_real(discriminant)) / f(2.0 * theta))


def podcomp(s: State, phase: Phase | int) -> None:
    """Adjust seed composition to the available carbon and nitrogen."""
    c = s.podcomp
    if phase == EMERG:
        s.pods.cumsig = 1.0
        c.ration = 1.0
        c.ratioc = 1.0
    elif phase == Phase.INTEGR:
        _compose_seeds(s)


def _compose_seeds(s: State, real: Callable[[float], float] = f) -> None:
    """PODCOMP in source order, with shared quotients for both budgets."""
    c = s.podcomp
    p = s.pods
    carbon, nitrogen = real(p.pgavlr), real(s.navl)
    demand, cost, fraction = real(s.gdmsd), real(s.agrsd1), real(s.fninsd)
    c.pninsd = p.aninsd = fraction
    c.dtlip = c.dtcar = 0.0
    s.agrsd3 = cost
    p.rsd = c.crsd = c.nrsd = c.xrsd = 1.0
    if carbon <= f(0.00001):
        p.rsd = 0.0
        return
    if demand <= f(0.0001):
        return

    c.crsd2 = f(carbon / f(demand * cost))
    c.crsd = min(c.crsd2, 1.0)
    carbon_limit = f(carbon / cost)
    potential = min(carbon_limit, demand)
    c.nreq = f(fraction * potential)
    c.nrsd = f(nitrogen / c.nreq)
    p.cumsig = f(f(f(0.8) * p.cumsig) + f(f(0.2) * c.crsd))
    c.pninsd = f(nitrogen / potential)
    if c.nrsd <= 1.0:
        theta, minimum = f(c.theta), f(c.promin)
        c.xrsd = f(
            _seed_n_response(c.pninsd, minimum, theta) / _seed_n_response(fraction, minimum, theta)
        )
        available = f(c.xrsd * potential)
        if available > f(1.0e-5):
            p.aninsd = min(f(nitrogen / available), fraction)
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
    s.agrsd3 = f(price + f(s.potcar * f(c.rch2o)))
    c.dmsdn = f(nitrogen / p.aninsd)
    c.dmsdc = f(carbon / s.agrsd3)
    p.rsd = max(0.0, min(f(min(c.dmsdn, c.dmsdc) / demand), 1.0))
