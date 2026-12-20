"""Growth and partitioning in CERES-Sorghum.

Fortran source: Plant/CERES-Sorghum/SG_GROSUB.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.ceres.nitrogen import nuptak
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.sgcer.nitrogen import nfact, nfact_seasinit
from cropsimpy.crops.sgcer.state import State
from cropsimpy.crops.utils import curv_real, tabex_real


def leaf_development(s: State) -> None:
    """Update leaf number after SG_PHENOL, for use in the next day's thermal time."""
    if s.istage >= 6:
        return
    s.dtt = max(s.dtt, 0.0)
    if s.istage > 3:
        return

    pc = 1.0
    if s.cumph < 5.0:
        pc = f(f(0.66) + f(f(0.068) * s.cumph))
    s.ti = f(s.dtt / f(s.phint * pc))
    s.cumph = f(s.cumph + s.ti)
    s.xn = s.cumph
    s.leafno = int(s.xn)
    if s.istage == 3:
        s.slw = f(f(0.0055) + f(f(0.003) * f(s.sumdtt / f(s.panth - s.p3))))
    s.gcs = f(0.33)
    s.xtn = f(f(-10.34) * exp_real(f(-s.play * s.cumph)))

    if s.sumdtt >= 120.0 and s.istage <= 2:
        if s.dtt <= 0.0:
            s.dtt = 1.0
        s.sumrtr = f(s.sumrtr + f(f(s.srad * f(23.9)) / s.dtt))
        s.tdur = f(s.tdur + 1.0)
        s.rtr = f(s.sumrtr / s.tdur)
        tc1 = f(f(1.0 / 25.0) * f(s.rtr - 27.0))
        diff = f(40.0 - f(s.pltpop * s.tiln))
        tc2 = f(f(6.25e-5) * f(f(diff * diff) * diff))
        s.tiln = f(s.tiln + f(f(s.ti * min(tc1, tc2)) * s.turfac))
        if f(s.tiln * s.pltpop) > 40.0:
            s.tiln = f(40.0 / s.pltpop)
        s.tiln = max(s.tiln, 1.0)
        if s.tilfac < 0.5:
            s.tiln = 1.0


def grosub_seasinit(s: State) -> None:
    """Start the crop's nitrogen and phosphorus routines on the fresh seasonal state."""
    nfact_seasinit(s)
    nuptak(s, trnlos_factor=10.0)
    s.pceres.seasinit(s)
    s.pstres1 = s.pceres.pp.pstres1
    s.pstres2 = s.pceres.pp.pstres2
    s.puptake = list(s.pceres.pp.puptake)


def _assimilate(s: State) -> None:
    """Compute water stress and the photosynthate available for growth."""
    nlayr = s.nlayr
    # Water stress factors
    s.swfac = 1.0
    s.turfac = 1.0
    if s.iswwat != "N" and s.eop > 0.0:
        s.ep1 = f(s.eop * f(0.1))
        if f(s.trwup / s.ep1) < s.rwuep1:
            s.turfac = f(f(f(1.0 / s.rwuep1) * s.trwup) / s.ep1)
        if s.ep1 >= s.trwup:
            s.swfac = f(s.trwup / s.ep1)
    # Truncated to three decimals, in single precision as DSSAT does.
    s.turfac = f(int(f(s.turfac * 1000.0)) / 1000)

    # Water saturation factor: the roots lack air in layers that have been saturated for more
    # than two days.
    s.satfac = 0.0
    s.sumex = 0.0
    s.sumrl = 0.0

    for layer in range(1, nlayr + 1):
        if f(s.sat[layer] - s.sw[layer]) >= s.pormin:
            s.tss[layer] = 0.0
        else:
            s.tss[layer] = f(s.tss[layer] + 1.0)
        if s.tss[layer] > 2.0:
            swexf = f(f(s.sat[layer] - s.sw[layer]) / s.pormin)
            swexf = max(swexf, 0.0)
        else:
            swexf = 1.0

        swexf = min(swexf, 1.0)
        s.sumex = f(s.sumex + f(f(s.dlayr[layer] * s.rlv[layer]) * f(1.0 - swexf)))
        s.sumrl = f(s.sumrl + f(s.dlayr[layer] * s.rlv[layer]))

    if s.sumrl > 0.0:
        s.satfac = f(s.sumex / s.sumrl)
    else:
        s.satfac = 0.0
    s.satfac = max(s.satfac, 0.0)
    s.satfac = min(s.satfac, 1.0)

    # Daily photosynthesis
    s.par = f(s.srad * s.parsr)

    s.lifac = f(1.5 - f(f(0.768) * pow_real(f(f(f(s.rowspc * f(0.01)) ** 2) * s.pltpop), f(0.1))))
    s.pco2 = tabex_real(s.co2y, s.co2x, s.co2, 10)

    # The sorghum model multiplies by RUE before dividing by population.
    s.pcarb = f(f(f(s.rue * s.par) / s.pltpop) * f(1.0 - exp_real(f(-s.lifac * s.lai))))
    s.pcarb = f(s.pcarb * s.pco2)
    s.tempm = f(f(s.tmax + s.tmin) * 0.5)
    tt = f(f(0.25 * s.tmin) + f(0.75 * s.tmax))
    s.prft = curv_real("LIN", s.prftc[1], s.prftc[2], s.prftc[3], s.prftc[4], tt)
    s.prft = min(max(s.prft, 0.0), 1.0)
    s.carbo = f(f(s.pcarb * min(s.prft, s.swfac, s.nstres, s.pstres1)) * s.slpf)
    s.carbo = max(f(s.carbo - s.asmdot), 0.0)


# SG_GROSUB's eight relative temperatures, with REAL rounding in the cubic.
_TMFAC1 = [0.0] + [
    f(f(f(f(0.931) + f(f(0.114) * i)) - f(f(0.0703) * i**2)) + f(f(0.0053) * i**3))
    for i in range(1, 9)
]


def _temperature(s: State) -> None:
    """Temperature effect on leaf expansion from eight periods of the day."""
    s.temf = 1.0
    if s.tmin < 14.0 or s.tmax > 32.0:
        s.temf = 0.0
        if s.tmax < s.tbase:
            return
        for i in range(1, 9):
            ttmp = f(s.tmin + f(_TMFAC1[i] * f(s.tmax - s.tmin)))
            if 14.0 < ttmp <= 32.0:
                s.temf = f(s.temf + 0.125)
            if 8.0 <= ttmp < 14.0:
                s.temf = f(s.temf + f(f(0.021) * f(ttmp - 8.0)))
            if 32.0 < ttmp < 42.0:
                s.temf = f(s.temf + f(f(0.0125) * f(42.0 - ttmp)))


def _leaf_area(s: State) -> None:
    """Leaf expansion on the main stem and its tillers, stages 1 to 3."""
    s.plan = f(s.plam * exp_real(s.xtn))
    stress = min(s.turfac, s.temf, s.pstres2, s.agefac)
    s.plag = f(f(s.plan - s.plao) * stress)
    s.plao = s.plan
    if s.istage == 3:
        tlg = f(s.phint * 5.0)
        if s.sumdtt >= f(f(s.panth - s.p3) - tlg):
            fraction = f(f(f(s.panth - s.p3) - s.sumdtt) / tlg)
            s.plag = f(s.plag * f(f(0.7) + f(f(0.2) * f(fraction**2))))
    if s.tiln > 1.0 and (s.istage != 1 or s.cumph > 5.0):
        diff = f(s.cumph - 5.0)
        platn = f(
            f(f(f(0.79) - f(f(0.049) * f(f(5.0 - s.tiln) ** 2))) * f(f(diff * diff) * diff)) * 0.5
        )
        plagt = f(f(platn - s.plato) * stress)
        s.plato = platn
        s.plag = f(s.plag + plagt)
        if s.istage == 3:
            s.plag = max(s.plag, 0.0)


def _vegetative(s: State) -> None:
    """Allocate photosynthate to leaves, stem and roots through the end of leaf growth."""
    _leaf_area(s)
    if s.istage == 1:
        s.grolf = f(s.plag * f(1.0 / s.sla1))
        s.grort = f(s.carbo - s.grolf)
        if s.grort <= f(s.rtpc * s.carbo):
            s.grort = f(s.carbo * s.rtpc)
            s.seedrv = f(f(f(s.seedrv + s.carbo) - s.grolf) - s.grort)
            if s.seedrv <= 0.0:
                s.seedrv = 0.0
                s.grolf = f(s.carbo * f(1.0 - s.rtpc))
                s.plag = f(s.grolf / f(1.0 / s.sla1))
        s.pla = f(s.pla + s.plag)
        s.lfwt = f(s.lfwt + s.grolf)
        return

    if s.istage == 2:
        s.carbo = f(s.carbo + s.seedrv)
        s.seedrv = 0.0
        s.grolf = f(s.plag * f(1.0 / s.sla2))
        s.grostm = f(s.grolf * s.stpc)
    else:
        s.grolf = f(s.plag * f(1.0 / s.sla3))
        if s.sumdtt <= f(s.panth - s.p3):
            fraction = f(s.sumdtt / f(s.panth - s.p3))
            s.grostm = f(s.grolf * f(s.stpc + f(f(0.8) * f(fraction**2))))
        else:
            factor = min(s.turfac, s.pstres2, s.temf)
            s.grostm = f(f(f(f(f(f(0.048) * s.dtt) * s.tiln) * factor) * 49.0) / s.phint)
        s.tdur = f(s.tdur + 1.0)

    # SG_GROSUB rescales both organs in both branches. Only SUMRTR differs.
    s.grort = f(f(s.carbo - s.grolf) - s.grostm)
    limited = s.grort < f(s.carbo * s.rtpc)
    s.grort = f(s.carbo * s.rtpc)
    if f(s.grolf + s.grostm) > 0.0:
        s.grf = f(f(s.carbo * f(1.0 - s.rtpc)) / f(s.grolf + s.grostm))
        s.grolf = f(s.grolf * s.grf)
        s.grostm = f(s.grostm * s.grf)
    else:
        s.grolf = f(f(s.carbo - s.grort) / f(1.0 + s.stpc))
        s.grostm = f(s.grolf * s.stpc)

    if s.istage == 2:
        s.plag = f(s.grolf / f(1.0 / s.sla2))
    else:
        s.plag = f(s.grolf / f(1.0 / s.sla3))
        s.sumrtr = f(s.sumrtr + (s.grf if limited else 1.0))
        tcon = f(s.sumrtr / s.tdur)
        if s.tilfac > 0.5:
            s.tiln = f(s.tiln * f(f(0.4) + f(f(0.6) * tcon)))
            s.tiln = max(s.tiln, 1.0)
        s.slan = f(1.0 + f(200.0 * f(f(s.sumdtt / f(s.panth - s.p3)) ** 2)))
    s.pla = f(s.pla + s.plag)
    s.lfwt = f(s.lfwt + s.grolf)
    s.stmwt = f(s.stmwt + s.grostm)


def _panicle_growth(s: State) -> None:
    """Stem elongation and root growth during stage 4."""
    size = f(1.0 + f(f(s.tiln - 1.0) * s.tsize))
    stress = min(s.turfac, s.pstres2, s.temf)
    s.grostm = f(f(f(f(f(f(0.07) * s.dtt) * size) * stress) * 49.0) / s.phint)
    if s.carbo > s.grostm:
        s.grort = f(s.carbo - s.grostm)
    else:
        s.grort = 0.0
        s.grostm = s.carbo
    s.grolf = 0.0
    if s.grort > f(f(0.08) * s.carbo):
        s.grort = f(s.carbo * f(0.08))
        s.grostm = f(s.carbo * f(0.92))
    ggg = f(s.cump4 / f(s.pflowr + s.p5))
    s.slan = f(s.pla * f(f(0.07) + f(s.gcs * ggg)))
    s.stmwt = f(s.stmwt + s.grostm)


def _grain_nitrogen(s: State) -> None:
    """Transfer labile N from the tops and roots to grain during filling."""
    rgnfil = f(
        f(f(f(4.82966) - f(f(3.2488) * s.dtt)) + f(f(0.2503) * f(s.tmax - s.tmin)))
        + f(f(4.3067) * s.tempm)
    )
    rgnfil = f(rgnfil * f(0.28))
    s.nsink = f(f(rgnfil * s.gpp) * f(1.0e-6))
    s.nsink = f(s.nsink * s.ndef3)
    if s.nsink != 0.0:
        s.rmnc = f(s.rcnp * 0.75)
        s.tanc = f(s.stovn / s.stovwt)
        npool1 = f(s.stovwt * f(s.tanc - s.tmnc))
        npool2 = f(s.rtwt * f(s.ranc - s.rmnc))
        npool2 = max(npool2, 0.0)
        npool1 = max(npool1, 0.0)
        xnf = min(f(f(0.18) + f(f(0.2) * s.nfac)), f(0.30))
        tnlab = f(xnf * npool1)
        rnlab = f(xnf * npool2)
        npool = f(tnlab + rnlab)
        nsdr = f(npool / s.nsink)
        if nsdr < 1.0:
            s.nsink = f(s.nsink * nsdr)
            s.gropan = f(s.gropan * nsdr)
        if s.nsink > tnlab:
            tnlab = min(tnlab, f(s.stovwt * s.tmnc))
            s.stovn = f(s.stovn - tnlab)
            rnout = f(s.nsink - tnlab)
            rnout = min(rnout, f(s.rtwt * s.rmnc))
            s.rootn = f(s.rootn - rnout)
            s.ranc = f(s.rootn / s.rtwt)
        else:
            s.stovn = f(s.stovn - s.nsink)
    s.grainn = f(s.grainn + s.nsink)
    s.tanc = f(s.stovn / s.stovwt)


def _grain_fill(s: State) -> None:
    """Supply stage 5 panicle growth from assimilate and stored reserves."""
    if s.carbo == 0.0 and s.sumdtt < s.p5:
        s.sumdtt = s.p5
        warning("SG_GRO", ["Crop matured early due to extreme stress"])
    s.carbo = f(s.carbo * f(1.0 - f(f(0.35) * f(s.sumdtt / s.p5))))
    ggg = f(s.cump4 / f(s.pflowr + s.p5))
    s.slan = f(s.pla * f(f(0.07) + f(s.gcs * ggg)))
    s.rgfill = curv_real("LIN", s.rgfil[1], s.rgfil[2], s.rgfil[3], s.rgfil[4], s.tempm)
    s.rgfill = min(max(s.rgfill, 0.0), 1.0)
    s.paf = f(1.0 - f(f(s.sumdtt / s.p5) * f(0.85)))
    wstr = f(1.0 - f(s.csd2 / s.icsdur)) if s.iswwat == "Y" else 1.0
    fstr = f(1.0 - f(s.cnsd2 / s.icsdur)) if s.iswnit == "Y" else 1.0
    size = f(1.0 + f(f(s.tiln - 1.0) * s.tsize))
    s.gropan = f(f(f(f(s.rgfill * s.pgc) * s.paf) * size) * min(fstr, wstr))
    s.grort = 0.0
    s.grostm = f(s.carbo - s.gropan)
    if f(s.stmwt + s.grostm) >= s.swmin:
        if s.grostm > 0.0:
            s.grort = f(s.grostm * 0.5)
            s.stmwt = f(s.stmwt + f(s.grostm * 0.5))
        else:
            s.stmwt = f(s.stmwt + s.grostm)
    elif s.lfwt > s.lwmin:
        s.stmwt = f(s.stmwt + f(s.lfwt * f(0.005)))
        s.lfwt = f(s.lfwt * f(0.995))
        if f(s.stmwt + s.grostm) < s.swmin:
            s.gropan = f(s.carbo + f(s.stmwt - s.swmin))
            s.stmwt = s.swmin
    else:
        s.gropan = f(s.carbo + f(s.stmwt - s.swmin))
        s.stmwt = s.swmin
    if s.iswnit != "N":
        _grain_nitrogen(s)
    if s.stmwt > s.swmax:
        s.gropan = f(s.gropan + f(f(s.stmwt - s.swmax) * f(0.8)))
        s.grort = f(s.grort + f(f(s.stmwt - s.swmax) * f(0.2)))
        s.stmwt = s.swmax
    s.grostm = max(s.grostm, 0.0)
    s.panwt = f(s.panwt + s.gropan)


def _pest_damage(s: State) -> None:
    """Apply the loss of assimilate, organs and plants computed by PEST."""
    if f(s.lfwt + s.stmwt) > 0.0:
        loss = f(f(s.stovn * f(s.wlidot / s.pltpop)) / f(s.lfwt + s.stmwt))
        s.stovn = f(s.stovn - loss)
    if s.pltpop > 0.0 and s.lfwt > 0.0:
        s.laidot = f(f(s.wlidot * f(s.pla - s.senla)) / f(s.lfwt * s.pltpop))
    if s.pltpop > 0.0:
        s.lfwt = f(s.lfwt - f(s.wlidot / s.pltpop))
    s.pla = f(s.pla - s.laidot)
    s.lai = f(s.lai - f(f(s.laidot * s.pltpop) / 10000.0))
    if s.pltpop > 0.0:
        s.stmwt = f(s.stmwt - f(s.wsidot / s.pltpop))
        if f(s.lfwt + s.stmwt) > 0.0:
            loss = f(f(s.stovn * f(s.wsidot / s.pltpop)) / f(s.lfwt + s.stmwt))
            s.stovn = f(s.stovn - loss)
        s.rootn = f(s.rootn - f(f(s.rootn * f(s.wridot / s.pltpop)) / s.rtwt))
        s.rtwt = f(s.rtwt - f(s.wridot / s.pltpop))
        if s.panwt > 0.0:
            s.gpp = f(s.gpp - f(f(s.gpp * f(s.swidot / s.pltpop)) / s.panwt))
            s.grainn = f(s.grainn - f(f(s.grainn * f(s.swidot / s.pltpop)) / s.panwt))
        s.panwt = f(s.panwt - f(s.swidot / s.pltpop))
    if s.ppltd > 0.0:
        s.pltpop = f(s.pltpop - f(f(s.pltpop * s.ppltd) / 100.0))
        s.lai = f(s.lai - f(s.lai * f(s.ppltd / 100.0)))


def _senescence(s: State) -> None:
    """Compute stress and age senescence and update shoot and root mass."""
    slfw = f(f(1.0 - s.fslfw) + f(s.fslfw * s.swfac))
    slfn = f(f(1.0 - s.fslfn) + f(s.fslfn * s.nstres))
    slfp = f(f(1.0 - s.fslfp) + f(s.fslfp * s.pstres1))
    slfc = 1.0
    if s.lai > 4.0:
        slfc = f(1.0 - f(f(0.008) * f(s.lai - 4.0)))
    slft = 1.0
    if s.tempm <= 6.0:
        slft = f(1.0 - f(f(6.0 - s.tempm) / 6.0))
    if s.tmin <= 0.0:
        slft = 0.0
    slft = max(slft, 0.0)
    if s.iswdis == "Y":
        _pest_damage(s)
    plas = f(f(s.pla - s.senla) * f(1.0 - min(slfw, slfc, slft, slfn, slfp)))
    s.senla = min(max(f(s.senla + plas), s.slan), s.pla)
    s.lai = f(f(f(s.pla - s.senla) * s.pltpop) * f(0.0001))
    # SG_GROSUB's local SLA is replaced with a per-area value by SG_CERES at OUTPUT.
    s.sla = f(f(s.lai * 10000.0) / s.lfwt) if s.lfwt > 0.0 else 0.0
    s.rtwt = f(f(s.rtwt + f(0.5 * s.grort)) - f(f(0.005) * s.rtwt))
    s.biomas = f(f(f(s.lfwt + s.stmwt) + s.panwt) * s.pltpop)
    s.dm = f(s.biomas * 10.0)
    s.stovwt = f(s.lfwt + s.stmwt)
    s.ptf = f(f(s.stovwt + s.panwt) / f(f(f(s.rtwt + s.lfwt) + s.stmwt) + s.panwt))


def grosub(s: State) -> None:
    """Grow the plant after SG_PHENOL and before SG_ROOTGR (INTEGR)."""
    if s.yrdoy == s.stgdoy[9]:
        s.wtlf = f(s.lfwt * s.pltpop)
        s.stmwto = f(s.stmwt * s.pltpop)
        s.rtwto = f(s.rtwt * s.pltpop)
        s.pceres.emerg(s)
    nfact(s)
    _assimilate(s)
    _temperature(s)
    leaf_development(s)
    if 1 <= s.istage <= 3:
        _vegetative(s)
    elif s.istage == 4:
        _panicle_growth(s)
    elif s.istage == 5:
        if s.pltpop == f(0.01):
            return
        _grain_fill(s)
    elif s.istage == 6:
        return
    if s.carbo == 0.0:
        s.carbo = f(0.001)
    s.pdwi = f(s.pcarb * f(1.0 - f(s.grort / s.carbo)))
    s.pgrort = f(f(s.pcarb * s.grort) / s.carbo)
    _senescence(s)
    if s.iswnit != "N":
        nuptak(s, trnlos_factor=10.0)
    # P_Ceres receives the preceding OUTPUT masses, except at emergence.
    if s.iswpho != "N":
        s.pceres.integr(s, s)
