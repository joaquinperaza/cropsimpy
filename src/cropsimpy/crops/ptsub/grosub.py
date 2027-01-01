"""Growth of SUBSTOR-Potato: senescence, photosynthesis and partitioning.

Fortran source: ``Plant/SUBSTOR-Potato/PT_GROSUB.for``. Every operation is rounded to
``REAL``.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real, pow_half_real
from cropsimpy.crops.ptsub.nitrogen import nfacto, nuptak
from cropsimpy.crops.ptsub.state import State
from cropsimpy.crops.utils import tabex_real
from cropsimpy.crops.whaps.phenology import alin

LALWR = 270.0  # Leaf area per unit of leaf weight, cm2/g


def leaf_area_index(s: State) -> float:
    """Return the leaf area index of the present leaf area per plant.

    Half of the ground of a crop planted in beds (PLME = B) is path (BWRATIO).
    """
    xlai = f(f(s.pla * s.pltpop) * f(0.0001))
    if s.plme == "B":
        xlai = f(xlai * s.bwratio)
    return xlai


def _emerged(s: State) -> None:
    """Set the plant that has emerged today."""
    s.first_growth = False
    s.xlai = leaf_area_index(s)
    s.lfwt = f(0.093)
    s.pla = 25.0
    s.stmwt = s.lfwt
    s.topwt = f(0.186)
    if s.iswnit == "Y":
        s.ranc = f(0.015)
        s.tanc = f(0.045)
        s.rootn = f(s.ranc * s.rtwt)
        s.topsn = f(s.topwt * s.tanc)
        s.tubanc = f(0.014)
        s.tubwt = f(0.010)
        s.tubn = f(s.tubanc * s.tubwt)


def photosynthesis_temperature(tempm: float) -> float:
    """Return PRFT, the effect of the mean temperature on the photosynthesis."""
    if tempm <= 14.0:
        gap = f(tempm - 22.5)
        return min(max(f(f(1.2) - f(f(0.0035) * f(gap * gap))), 0.0), 1.0)
    if tempm <= 24.0:
        return 1.0
    if tempm <= 35.0:
        return f(f(f(-0.0909) * tempm) + f(3.1818))
    return 0.0


def tuber_temperature(tempm: float) -> float:
    """Return ETGT, the effect of the mean temperature on the growth of the tubers."""
    if 2.0 < tempm < 15.0:
        return f(f(0.0769) * f(tempm - 2.0))
    if 15.0 <= tempm <= 23.0:
        return 1.0
    if 23.0 < tempm < 33.0:
        return f(1.0 - f(f(0.1) * f(tempm - 23.0)))
    return 0.0


def _senescence(s: State, tempm: float) -> float:
    """Remove the leaves that die today and return their weight (DDEADLF)."""
    natural = f(f(s.cumdtt * s.pla) / 10000.0)
    if s.istage == 1:
        s.slan = natural
    elif s.istage == 2:
        aged = f(natural * exp_real(f(f(-1.60) + s.xstage)))
        s.slan = f(f(aged * pow_half_real(s.pd)) * f(1.0 / s.nfac))

    plas = 0.0
    if s.istage == 2:
        slfw = f(f(0.95) + f(f(0.05) * s.turfac))
        slfc = f(1.0 - f(f(0.008) * f(s.xlai - 4.0))) if s.xlai > 4.0 else 1.0
        cold = f(1.0 - f(f(6.0 - tempm) / 6.0))
        hot = alin(s.senst, s.sensf, s.tmax)
        slft = max(min(cold, hot), 0.0)
        plas = f(s.pla * f(1.0 - min(slfw, slfc, slft, 1.0)))
    ddeadlf = min(f(max(s.slan, plas) / LALWR), s.lfwt)

    s.senesce_reswt[0] = f(f(ddeadlf * s.pltpop) * 10.0)
    s.senesce_rese[0] = f(s.senesce_reswt[0] * s.tmnc)

    s.lfwt = f(s.lfwt - ddeadlf)
    s.pla = f(s.lfwt * LALWR)
    s.xlai = leaf_area_index(s)
    s.topwt = f(s.lfwt + s.stmwt)
    s.deadlf = f(s.deadlf + ddeadlf)
    if s.iswnit != "N":
        s.topsn = f(s.topsn - f(ddeadlf * s.tmnc))
    return ddeadlf


def _reduce_haulm(s: State, carbo: float) -> None:
    """Reduce the growth of leaves, stems and roots to the assimilate that there is."""
    if s.groplnt == 0.0:
        # Only a plant without leaves gets here: before a date of emergence of the file, the sprout
        # can use more than the reserve of the seed piece, and the first leaves have a weight
        # below zero, that dies the day after
        raise ValueError(
            "the sprout of the potato used up the seed piece before the crop emerged, and the "
            "growth of the plant is zero: DSSAT-CSM stops with a floating-point exception"
        )
    grf = f(carbo / s.groplnt)
    s.grolf = f(s.grolf * grf)
    s.grostm = f(s.grostm * grf)
    s.grort = f(s.grort * grf)


def _reserve_limit(s: State) -> float:
    """Return RVCMAX, the most that the haulm keeps in reserve: 10 % of its weight."""
    return f(f(0.1) * f(f(f(s.lfwt + s.grolf) + s.stmwt) + s.grostm))


def _haulm(s: State, plag: float, rtpar: float) -> None:
    """Set the potential growth of the haulm and the roots for a leaf growth of ``plag`` cm2."""
    s.grolf = f(plag / LALWR)
    s.grostm = f(s.grolf * 0.75)
    s.grort = f(f(s.grolf + s.grostm) * rtpar)
    s.groplnt = f(f(s.grolf + s.grostm) + s.grort)


def _vegetative(s: State, carbo: float) -> float:
    """Grow the haulm and the roots before the tubers (stage 1).

    Returns the reserve used (RVCUSD).
    """
    s.grotub = 0.0
    plag = f(f(exp_real(f(0.50 * s.dtt)) * s.pla) - s.pla)
    plag = f(plag * min(s.turfac, s.agefac, 1.0))
    rtpar = f(0.5 - f(0.5 * f(s.xstage - 1.0))) if s.xstage < 1.5 else 0.25
    _haulm(s, plag, rtpar)

    # The seed piece feeds the plant until it has 400 cm2 of leaf
    if s.pla < 100.0:
        seedav = f(1.5 * s.stt)
        s.rvcho = 0.0
    elif s.pla <= 400.0:
        seedav = f(f(1.5 - f(f(0.005) * f(s.pla - 100.0))) * s.stt)
        s.rvcho = 0.0
    else:
        seedav = 0.0
        s.seedrv = 0.0
    seedav = min(seedav, s.seedrv)
    rvcav = f(seedav + s.rvcho)

    rvcusd = 0.0
    if carbo < s.groplnt:
        carbo = f(carbo + rvcav)
        if carbo < s.groplnt:
            _reduce_haulm(s, carbo)
            rvcusd = rvcav
            s.rvcho = 0.0
        else:
            s.rvcho = f(carbo - s.groplnt)
            rvcusd = f(rvcav - s.rvcho)
        if s.pla <= 400.0:
            s.seedrv = max(f(s.seedrv - rvcusd), 0.0)
            s.rvcho = 0.0
    elif s.pla > 400.0:
        rvcmax = _reserve_limit(s)
        s.rvcho = min(f(f(s.rvcho + carbo) - s.groplnt), rvcmax)
    else:
        s.rvcho = 0.0
    return rvcusd


def _tubers(s: State, carbo: float, tempm: float, pco2: float) -> float:
    """Grow the tubers and, with the assimilate that they leave, the haulm (stage 2).

    Returns the reserve used (RVCUSD).
    """
    s.dtii[1] = s.dtii[2]
    s.dtii[2] = s.dtii[3]
    stress = f(0.5 * f(1.0 - min(s.swfac, s.nstres, 1.0)))
    s.dtii[3] = min(f(s.rtf + stress), 1.0)
    deveff = min(f(f(f(s.xstage - 2.0) * 10.0) * s.pd), 1.0)
    tind = f(f(s.dtii[1] + s.dtii[2]) + f(s.dtii[3] / 3.0))
    if s.nfac > 1.0:
        tind = f(tind * f(1.0 / s.nfac))
    tind = min(max(f(tind * deveff), 0.0), 1.0)

    ptubgr = f(f(f(s.g3 * pco2) * tuber_temperature(tempm)) / s.pltpop)
    plag = f(f(s.g2 * s.dtt) / s.pltpop)
    if s.plme == "B":
        ptubgr = f(ptubgr / s.bwratio)
        plag = f(plag / s.bwratio)
    expansion = min(s.turfac, s.agefac, 1.0)
    s.grotub = f(f(ptubgr * expansion) * tind)
    _haulm(s, f(plag * expansion), f(0.2))
    rvcav = s.rvcho
    carbo = f(carbo + rvcav)

    rvcusd = 0.0
    if carbo >= s.grotub:
        carbo = f(carbo - s.grotub)
        if carbo < s.groplnt:
            _reduce_haulm(s, carbo)
            rvcusd = rvcav
            s.rvcho = f(s.rvcho - rvcusd)
        else:
            s.rvcho = f(carbo - s.groplnt)
            if s.rvcho > rvcav:
                s.rvcho = min(s.rvcho, _reserve_limit(s))
            else:
                rvcusd = f(rvcav - s.rvcho)
    else:
        s.grotub = carbo
        s.grolf = 0.0
        s.grostm = 0.0
        s.grort = 0.0
        rvcusd = rvcav
        s.rvcho = f(s.rvcho - rvcusd)
    return rvcusd


def _nitrogen(s: State, rvcusd: float) -> None:
    """Reduce the growth to the nitrogen that there is and keep the assimilate left over."""
    nuptak(s)
    # The haulm is divided again: 1/1.75 of it are leaves and the rest is stem
    s.grolf = f(s.grotop * f(1.0 / 1.75))
    s.grostm = f(s.grolf * 0.75)
    s.groplnt = f(f(s.grolf + s.grostm) + s.grort)
    if s.arvcho > 0.0:
        if s.pla <= 400.0:
            s.seedrv = f(s.seedrv + min(s.arvcho, rvcusd))
        else:
            rvcmax = _reserve_limit(s)
            s.rvcho = min(f(s.rvcho + s.arvcho), rvcmax)


def grosub(s: State) -> None:
    """Grow the crop for one day, from the emergence to the end of the growth (PT_GROSUB)."""
    if s.first_growth:
        _emerged(s)
    if s.iswnit != "N":
        nfacto(s)
        s.tubcnp = f(0.014)
    else:
        s.nstres = 1.0
        s.agefac = 1.0
        s.nfac = 1.0

    tempm = f(f(s.tmax + s.tmin) / 2.0)
    prft = photosynthesis_temperature(tempm)
    ddeadlf = _senescence(s, tempm)

    par = f(s.srad * 0.5)
    rue = s.rue1 if s.istage < 2 else s.rue2
    cover = f(1.0 - exp_real(f(f(-0.55) * s.xlai)))
    pcarb = f(f(f(rue * par) / s.pltpop) * cover)
    if s.plme == "B":
        pcarb = f(pcarb / s.bwratio)
    pco2 = tabex_real(s.co2y, s.co2x, s.co2, 10)
    pcarb = f(f(pcarb * pco2) * prft)
    carbo = f(f(f(pcarb * min(s.swfac, s.nstres)) * s.slpf) + f(0.5 * ddeadlf))

    # From here on, and in the outputs of the day, the stress factors are 0.1 at the least
    s.swfac = max(s.swfac, f(0.1))
    s.turfac = max(s.turfac, f(0.1))
    if s.istage == 1:
        rvcusd = _vegetative(s, carbo)
    else:
        rvcusd = _tubers(s, carbo, tempm, pco2)
    s.grotop = f(s.grolf + s.grostm)
    if s.iswnit != "N":
        _nitrogen(s, rvcusd)
    else:
        s.nfac = 1.0

    s.lfwt = f(s.lfwt + s.grolf)
    s.stmwt = f(s.stmwt + s.grostm)
    s.rtwt = f(s.rtwt + f(f(0.8) * s.grort))
    s.topwt = f(s.lfwt + s.stmwt)
    s.tubwt = f(s.tubwt + s.grotub)
    s.stovwt = f(s.lfwt + s.stmwt)
    s.grainn = s.tubn
    s.stovn = s.topsn
    if s.grotop < 0.0:
        s.deadlf = f(s.deadlf - f(s.grotop * 0.5))
    s.pla = f(s.pla + f(s.grolf * LALWR))
    s.xlai = leaf_area_index(s)
    if s.topwt <= 0.0:
        s.topwt = 0.0
        s.xlai = 0.0
        s.tanc = 0.0
    else:
        s.tanc = f(s.topsn / s.topwt)
    s.biomas = f(f(f(s.lfwt + s.stmwt) + s.tubwt) * s.pltpop)
    s.wtncan = f(f(s.stovn + s.grainn) * s.pltpop)
