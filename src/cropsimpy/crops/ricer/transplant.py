"""Establishment of rice plants, transplant biomass and shock.

Fortran sources: Plant/CERES-Rice/RI_Grosub.for (PlantInit), RI_Phenol.for,
RI_Transpl_p.for, RI_Transpl_g.for, RI_Nfacto.for and RI_Calcshk.for.
"""

from calendar import isleap

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import single as r
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.ricer.state import State


def plant_init(s: State) -> None:
    """Set plant population and spacing on the first RI_GROSUB integration."""
    if not s.first:
        return
    s.first = False
    s.tplants = s.pltpop
    s.npph = s.plph if s.plph >= r(0.001) else 3.0
    if s.itrans in (2, 3) or s.plants <= 0.0:
        s.plants = r(s.tplants * s.npph)
    if s.itrans == 2:
        s.seedni = r(r(r(r(6.6e-6) * 10.0) * s.tplants) * s.npph)
    else:
        plantn = r(r(r(s.rootn + s.stovn) + s.grainn) / 10.0)
        s.seedni = r(r(plantn * s.plants) * 10.0)
    s.space = r(1000.0 / s.plants) if s.plants > 0 else 0.0
    product = r(s.rowspc * s.plants)
    winrow = r(1.0 / product) if product > 0 else 0.0
    if winrow < s.rowspc:
        pdist = winrow
    else:
        pdist = s.rowspc
        s.rowspc = winrow
    if pdist < r(r(0.1) * s.rowspc):
        s.space = r(r(s.space * pdist) / r(r(0.1) * s.rowspc))
    s.pltpop = s.plants


def transplant_phenol(s: State) -> None:
    """Apply TRNSPL_PHENOL and the following date adjustment on transplant day."""
    if s.itrans not in (2, 3):
        return
    s.field = True
    tagefac = False
    if s.itrans == 3:
        s.cumdtt = r(r(s.atemp - s.tbase) * r(s.tage - 1.0))
        p_age = r(s.tage * r(s.atemp - s.tbase))
        if p_age < 260.0 or s.tage <= 14.0:
            warning("RIPHEN", ["Transplanted using seedling tray or daPog seedlings."])
            tagefac = True
        s.p8 = max(28.0, min(80.0, r(150.0 * exp_real(r(r(-0.055) * s.atemp)))))
        s.p9 = r(r(10.0 * s.sdepth) + 20.0)
        s.sumdtt = r(r(s.cumdtt - s.p8) - s.p9)
        s.xstage = r(s.sumdtt / s.p1t)
        s.istage = 1
    s.p1 = min(r(r(s.p1t + 25.0) + r(r(0.4) * s.sumdtt)), r(1.75 * s.p1t))
    if tagefac:
        s.p1 = r(s.p1t + r(25.0 * r(p_age / 185.0)))
    s.cdtt_tp, s.sdtt_tp, s.xst_tp = s.cumdtt, s.sumdtt, s.xstage
    s.stgdoy[11] = s.yrplt
    itdate = s.yrplt % 1000
    if itdate > 200:
        s.tage = r(s.tage + (itdate - 200))
    s.ltrans = s.tf_gro = True
    s.ndat = 0
    if s.itrans == 3 and s.sumdtt > s.p1:
        s.phase_init()
        s.istage = 2
        s.sind = 0.0
        s.pi_tf = False


_XST = tuple(map(r, (0, 0.80, 0.82, 0.85, 0.90, 1, 1.5, 2, 2.5, 3, 4, 5, 5.2, 5.5, 6, 7.5, 9)))
_NPER = tuple(
    map(
        r,
        (
            0,
            4.40,
            4.20,
            4.10,
            3.90,
            3.41,
            3,
            2.90,
            2.50,
            2.30,
            1.85,
            1.45,
            1.05,
            0.80,
            0.65,
            0.50,
            0.45,
        ),
    )
)


def nfacto(s: State, xstage: float) -> None:
    """RI_NFACTO and the interpolation order of Utilities/UTILS.for (ALIN)."""
    x = r(xstage)
    nper = _NPER[1]
    if x >= _XST[16]:
        nper = _NPER[16]
    elif x > _XST[1]:
        for i in range(2, 17):
            if x <= _XST[i]:
                diff = r(r(x - _XST[i - 1]) * r(_NPER[i] - _NPER[i - 1]))
                nper = r(r(diff / r(_XST[i] - _XST[i - 1])) + _NPER[i - 1])
                break
    s.tcnp = r(nper * r(0.01))
    if x >= 6.0:
        s.tmnc = r(r(0.0035) - r(r(x - 6.0) * r(0.0006)))
    else:
        s.tmnc = r(r(r(1.275) - r(r(0.1) * x)) / 100.0)
    if not s.field:
        s.nstres = s.agefac = s.ndef3 = 1.0
        s.tanc = s.tcnp
        return
    s.nfac = min(1.0, max(0.0, r(1.0 - r(r(s.tcnp - s.tanc) / r(s.tcnp - s.tmnc)))))
    s.agefac = pow_real(s.nfac, r(1.65))
    if s.agefac < r(0.1):
        s.agefac = r(0.5 * s.nfac)
    s.nstres = s.nfac if s.nfac < r(0.8) else 1.0
    s.ndef3 = min(1.0, r(s.nstres * 1.25))


def transplant(s: State, *, tmax: float) -> None:
    """Apply TRNSPL_GROSUB to the plant state after today's RI_PHENOL.

    For a simulated nursery, the caller supplies its actual biomass in the state.
    """
    plant_init(s)
    if s.itrans not in (2, 3):
        return
    if not s.ltrans:
        raise ValueError("transplant_phenol must run before TRNSPL_GROSUB")
    tmax = r(tmax)
    tagefac = False
    if s.itrans == 3:
        # RI_Transpl_p uses 260 and the original TAGE. Here it is 240 and the
        # age has already been adjusted if the transplant was later than day 200.
        tagefac = r(s.tage * r(s.atemp - s.tbase)) < 240.0 or s.tage <= 14.0
        s.cumph = r(s.sdtt_tp / s.phint)
        sd2 = r(r(s.sdtt_tp * s.sdtt_tp) * r(0.001))
        s.mpla = r(150.0 * r(r(r(0.039867) - r(r(0.0002482) * s.sdtt_tp)) + r(r(0.00241) * sd2)))
        s.rtwt = r(r(r(r(1.290) - r(r(0.008) * s.sdtt_tp)) + r(r(0.1095) * sd2)) / s.plants)
        if s.sdwtpl <= 0:
            tbioms = r(s.rtwt * 1.25)
        else:
            tbioms = r(s.sdwtpl / 1000.0)
            s.rtwt = tbioms
            s.mpla = r(tbioms / r(0.0045))
        s.mstmwt = r(r(0.1) * tbioms)
        s.mlfwt = r(r(0.9) * tbioms)
        s.biomas = s.stovwt = tbioms
        s.mpla = min(s.mpla, r(s.mlfwt / r(0.0045)))
        if s.iswnit == "Y":
            nfacto(s, s.xst_tp)
            yplantn = r(s.rootn + s.stovn)
            s.stovn = r(r(s.tcnp * s.biomas) * 0.5)
            s.rootn = r(s.rcnp * s.rtwt)
    s.plants = r(s.tplants * s.npph)
    treduce, rreduce = (r(0.90), 0.75) if 15.0 <= tmax < 28.0 else (r(0.80), r(0.55))
    if s.p1t < s.cdtt_tp:
        treduce = max(r(0.4), r(r(treduce * s.p1t) / s.cdtt_tp))
    if tagefac:
        treduce, rreduce = r(0.90), 1.0
    s.seedrv = 0.0
    s.biomas = r(s.biomas * treduce)
    s.mpla = r(s.mpla * treduce)
    s.rtwt = r(r(s.rtwt * treduce) * rreduce)
    s.mlfwt = r(s.mlfwt * treduce)
    s.mstmwt = r(s.mstmwt * treduce)
    if s.istage > 1:
        s.tpla = r(s.tpla * treduce)
        s.tlfwt = r(s.tlfwt * treduce)
    s.lai = r(r(r(s.mpla + s.tpla) * s.plants) * r(0.0001))
    s.lfwt = r(s.mlfwt + s.tlfwt)
    s.stmwt = s.mstmwt
    s.stovwt = r(r(s.lfwt + s.stmwt) + s.panwt)
    s.trlos = 0.0
    if s.iswnit == "Y":
        if s.itrans == 2:
            yplantn = r(s.rootn + s.stovn)
        s.stovn = r(r(s.tcnp * s.stovwt) * r(0.9))
        s.rootn = r(r(s.rcnp * s.rtwt) * 0.25)
        s.trlos = r(r(s.plants * 10.0) * r(r(yplantn - s.rootn) - s.stovn))


def _incdat(yrdoy: int, delta: int) -> int:
    """Advance even the negative YRSOW placeholder (Utilities/DATES.for, INCDAT).

    With automatic transplanting, AUTPLT has not chosen a date at SEASINIT.
    RICE keeps that placeholder in YRSOW when YRPLT is set later. CALCSHK
    compares the resulting date as a Fortran integer, outside datetime's range.
    """
    year = int(yrdoy / 1000)
    doy = yrdoy - year * 1000 + delta
    days = 366 if isleap(year) else 365
    while doy > days:
        year += 1
        doy -= days
    while doy <= 0:
        year -= 1
        doy += 366 if isleap(year) else 365
    return year * 1000 + doy


def calcshk(s: State, yrdoy: int, *, tmax: float, tmin: float) -> None:
    """Advance CALCSHK. RI_GROSUB recalculates CARBO after this returns."""
    tmax, tmin = r(tmax), r(tmin)
    if s.iswwat != "Y":
        s.tshock = 1.0
        return
    if s.modelver == 1:
        if s.istage != 5:
            s.tshock = 1.0
            if s.ltrans:
                dshock = r(7.0 * r(s.p1 / s.p1t))
                s.lyrdoy = _incdat(s.yrsow, int(dshock))
                if s.yrsow <= yrdoy <= s.lyrdoy:
                    _shock_factor(s, yrdoy, dshock, tmax, tmin)
        if s.tage <= 10.0:
            s.tshock = 1.0
    elif s.modelver == 2:
        if s.shkinit:
            squared = r(s.cumdtt * s.cumdtt)
            shockage = r(
                r(r(r(-0.62695) + r(r(0.105389) * s.cumdtt)) + r(r(0.000263) * squared))
                - r(r(0.00000015) * r(squared * s.cumdtt))
            )
            s.shock = r(r(shockage * s.shockfac) - s.dtt)
            s.shkinit = False
            s.shockd = r(s.shock / r(r(r(tmax + tmin) / 2.0) - 8.0))
            s.lyrdoy = _incdat(s.yrsow, int(r(s.shockd + 0.5)))
            s.shocklai = r(0.25 * shockage)
            s.cumdtt = r(s.cumdtt - s.shock)
        else:
            s.shock = max(r(s.shock - s.dtt), 0.0)
            s.shocklai = max(r(s.shocklai - s.dtt), 0.0)
        s.tshock = 1.0
        if s.shock > 0:
            _shock_factor(s, yrdoy, s.shockd, tmax, tmin)
        if s.shocklai > 0:
            s.carbo = 0.0


def _shock_factor(s: State, yrdoy: int, duration: float, tmax: float, tmin: float) -> None:
    tshock1 = 1.0
    s.tshock = r(1.0 - r(timdif(yrdoy, s.lyrdoy) / duration))
    if tmax >= 32.0:
        s.tshock = r(r(s.tshock * r(0.05)) * r(45.0 - tmax))
    if tmin >= 28.0:
        tshock1 = r(r(s.tshock * r(0.05)) * r(40.0 - tmin))
    s.tshock = max(min(s.tshock, tshock1), 0.0)
