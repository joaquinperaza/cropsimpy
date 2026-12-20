"""Growth, grain filling and senescence of CERES-Rice.

Fortran source: Plant/CERES-Rice/RI_Grosub.for. Weights are per plant until
they are converted for the output and nutrient routines. The stepwise REAL
arithmetic also matters when the leaf count is truncated to an integer.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.ricer.nitrogen import nfacto, nuptak, nuptak_seasinit
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.ricer.tillsub import tillsub
from cropsimpy.crops.ricer.transplant import calcshk, plant_init, transplant
from cropsimpy.crops.utils import tabex_real


def grosub_seasinit(s: State) -> None:
    """Initialize the temperature curve and nutrient uptake for a new season."""
    grosub_output(s)
    for i in range(1, 9):
        s.tmfac1[i] = r(
            r(r(r(0.931) + r(r(0.114) * i)) - r(r(0.0703) * i**2)) + r(r(0.0053) * i**3)
        )
    nuptak_seasinit(s)


def grosub_output(s: State) -> None:
    """Convert plant weights to g/m² during OUTPUT and SEASEND."""
    s.wtlf = r(s.lfwt * s.pltpop)
    s.stmwto = r(s.stmwt * s.pltpop)
    s.rtwto = r(s.rtwt * s.pltpop)
    s.podwt = r(s.panwt * s.pltpop)
    s.sdwt = r(s.grnwt * s.pltpop)


def grosub_seasend(s: State) -> None:
    """Complete RI_GROSUB for the final day."""
    grosub_output(s)


def _start_phase(s: State) -> None:
    """Initialize roots at emergence, grains at heading and grain mass at maturity."""
    if s.istage == 1:
        s.leafno = 1
        if s.iswwat == "Y":
            for layer in range(1, s.nlayr + 1):
                s.rlv[layer] = 0.0
            cumdep = 0.0
            for layer in range(1, s.nlayr + 1):
                cumdep = r(cumdep + s.dlayr[layer])
                s.rlv[layer] = min(r(r(r(0.2) * s.plants) / s.dlayr[layer]), 0.5)
                if cumdep > s.rtdep:
                    break
                s.rlv[layer] = r(s.rlv[layer] * r(1.0 - r(r(cumdep - s.rtdep) / s.dlayr[layer])))
                if layer == s.nlayr and cumdep <= s.rtdep:
                    s.rtdep = cumdep
                    break
    elif s.istage == 4:
        antstm = s.stmwt
        abioms = r(s.biomas * s.plants)
        s.canwaa = abioms
        s.cannaa = r(abioms * s.tanc)
        s.spike = r(s.g1 * antstm)
        s.gpp = r(s.spike * min(s.strcold, s.strheat))
        s.mgpp = r(r(s.g1 * s.mstmwt) * min(s.strcold, s.strheat))
        s.ptf = 1.0
        s.tilno = min(s.tilno, s.space)
        if s.mgpp > 0.0 and r(s.gpp / s.mgpp) < 2.0:
            s.gpp = r(s.mgpp * 2.0)
            s.tgpp = r(s.gpp - s.mgpp)
    elif s.istage == 5:
        # Set panicle, stem reserves and initial grain nitrogen before grain filling.
        s.gpp = r(r(s.gpp * s.fertile) * s.wstres)
        s.mgpp = r(r(s.mgpp * s.fertile) * s.wstres)
        s.tgpp = r(s.gpp - s.mgpp)
        s.gpp = max(s.gpp, 0.0)
        s.rgfill = r(s.g2 / r(s.p5 * r(0.95)))
        if s.g1 < 50.0:
            s.rgfill = r(r(s.g2 / s.p5) * r(s.g1 / 50.0))
        s.mfill = 0.0
        s.tfill = 0.0
        s.vanc = s.tanc
        s.vmnc = s.tmnc
        if s.mstmwt > 0.0:
            tilrat = r(s.stmwt / r(r(0.75 * s.g3) * s.mstmwt))
        else:
            tilrat = 1.0
        s.tilno = min(s.tilno, tilrat)
        s.swmin = r(35.0 * s.g2)
        s.swmin = min(s.swmin, s.stmwt)
        s.paniwt = 0.0
        g1fac = min(1.0, r(s.g1 / 50.0))
        panfac = r(r(0.65) * g1fac)
        if s.strheat < 1.0:
            panfac = r(panfac * s.strheat)
        s.paniwt = r(
            r(r(r(s.mstmwt * r(0.4)) + r(s.mlfwt * r(0.2))) * g1fac) * r(1.0 - r(0.5 * s.stressw))
        )
        if r(s.mstmwt - s.paniwt) < r(r(1.0 - panfac) * s.mstmwt):
            s.paniwt = r(panfac * s.mstmwt)
        tpaniwt = r(s.paniwt * r(s.tstmwt / r(s.mstmwt * s.g3)))
        tpaniwt = max(tpaniwt, 0.0)
        if r(s.stmwt - r(s.paniwt + tpaniwt)) < s.swmin:
            s.mstmwt = min(r(s.swmin * r(s.paniwt / tpaniwt)), s.swmin)
            s.tstmwt = r(s.swmin - s.mstmwt)
            ppaniwt = r(s.stmwt - s.swmin)
            s.paniwt = min(ppaniwt, r(ppaniwt * r(s.paniwt / tpaniwt)))
            tpaniwt = r(ppaniwt - s.paniwt)
            s.stmwt = r(s.mstmwt + s.tstmwt)
        else:
            s.mstmwt = r(s.mstmwt - s.paniwt)
            s.tstmwt = r(s.tstmwt - tpaniwt)
            s.stmwt = r(s.mstmwt + s.tstmwt)
        s.paniwt = r(s.paniwt + tpaniwt)
        s.reserve = r(panfac * s.paniwt)
        s.reserve = min(s.reserve, s.stmwt)
        if s.gpp > 0.0:
            s.grnwt = r(panfac * s.paniwt)
            s.grainn = r(r(r(r(panfac * s.paniwt) * s.tcnp) * r(1.15)) * r(1.0 - s.si3[4]))
            stovnmin = r(s.tmnc * r(s.stovwt - s.grnwt))
            if r(s.stovn - s.grainn) < stovnmin:
                s.grainn = max(0.0, r(s.stovn - stovnmin))
                s.stovn = stovnmin
            else:
                s.stovn = r(s.stovn - s.grainn)
            if s.iswnit == "Y" and s.grnwt > 0.0:
                gnc = r(s.grainn / s.grnwt)
                if gnc < r(0.011):
                    s.grnwt = r(s.grainn / r(0.011))
                if s.grnwt > 0.0:
                    s.gnp = r(r(s.grainn / s.grnwt) * 100.0)
            s.paniwt = r(s.paniwt - s.grnwt)
            s.stovwt = r(s.stovwt - s.grnwt)
            s.tanc = r(s.stovn / s.stovwt)
        else:
            s.grnwt = 0.0
            s.grainn = 0.0
        s.tgrolf = 0.0
    elif s.istage == 6:
        if s.tsgrwt >= 35.0:
            s.gsize = r(1.0 - r(r(0.05) * r(s.tsgrwt - 35.0)))
        elif s.tsgrwt <= 15.0:
            s.gsize = r(1.0 + r(r(0.05) * r(15.0 - s.tsgrwt)))
        s.gsize = min(s.gsize, r(1.15))
        s.gsize = max(s.gsize, r(0.85))
        s.skerwt = r(s.g2 * s.gsize)
        grain = r(s.grnwt / r(s.g2 * s.gsize))
        if grain > s.gpp and s.gpp > 0.0:
            s.skerwt = min(r(s.grnwt / s.gpp), r(s.g2 * r(1.05)))
        s.gpsm = r(r(s.grnwt / s.skerwt) * s.plants)
    elif s.istage == 8:
        s.rtdep = s.sdepth
    elif s.istage == 20:
        # Recalculate harvest, including the final adjustment of individual grain size.
        s.dyield = r(r(s.grnwt * 10.0) * s.plants)
        s.skerwt = r(s.g2 * s.gsize)
        s.stover = r(r(r(s.biomas * s.plants) * 10.0) - s.dyield)
        grain = r(s.grnwt / r(s.g2 * s.gsize))
        if grain > s.gpp and s.gpp > 0.0:
            s.skerwt = min(r(s.grnwt / s.gpp), r(s.g2 * r(1.05)))
        s.spike = max(s.spike, s.gpp)
        s.unfill = r(s.spike - r(s.grnwt / s.skerwt))
        s.gpsm = r(r(s.grnwt / s.skerwt) * s.plants)
        if s.iswnit == "Y" and s.grnwt > 0.0:
            s.xgnp = r(r(s.grainn / s.grnwt) * 100.0)
            s.gnup = r(r(s.grainn * 10.0) * s.plants)
            s.totnup = r(s.gnup + s.aptnup)
        s.totnup = r(r(r(s.grainn + s.stovn) * 10.0) * s.plants)


def _photosynthesis(s: State) -> None:
    """Radiation interception, CO₂, transplant shock and other stress factors."""
    par = r(0.5 * s.srad)
    plsc = min(r(0.5 + r(r(0.001) * s.plants)), 1.0)
    tl = exp_real(r(r(-r(0.85) * s.rowspc) * plsc))
    y1 = exp_real(r(-0.625 * s.lai))
    y2 = exp_real(r(-tl * s.lai))
    eplants = pow_real(s.plants, r(0.975))
    ruea = r(5.85)
    ruex = r(0.65)
    s.pcarb = r(r(r(ruea * pow_real(par, ruex)) / eplants) * r(1.0 - min(y1, y2)))
    pco2 = tabex_real(s.co2y, s.co2x, s.co2, 10)
    s.pcarb = r(s.pcarb * pco2)
    delta = r(r(r(0.25 * s.tmin) + r(0.75 * s.tmax)) - 26.0)
    prft = r(1.0 - r(r(0.0025) * r(delta * delta)))
    prft = min(1.0, max(0.0, prft))
    calcshk(s, s.yrdoy, tmax=s.tmax, tmin=s.tmin)
    if s.ozon7 > s.obase and s.iswdis == "O":
        fo3 = r(r(-r(s.foz1 / 100) * s.ozon7) + r(1.0 + r(r(s.foz1 / 100) * s.obase)))
        fo3 = max(fo3, 0.0)
    else:
        fo3 = 1.0
    if s.swfac < r(0.0001):
        prfo3 = 1.0
    else:
        prfo3 = min(1.0, r(r(fo3 * pco2) / s.swfac))
    s.carbo = r(
        r(s.pcarb * min(prft, s.swfac, s.nstres, s.tshock, s.pstres1, s.kstres, prfo3)) * s.slpf
    )


def _leaf_appearance(s: State) -> None:
    """Daily thermal response and leaf appearance on the main stem."""
    s.temf = 1.0
    s.tempm = r(r(s.tmax + s.tmin) * 0.5)
    if s.tmin < 14.0 or s.tmax > 32.0:
        if s.tmax < s.tbase:
            s.temf = 0.0
        if s.temf != 0.0:
            s.temf = 0.0
            for i in range(1, 9):
                ttmp = r(s.tmin + r(s.tmfac1[i] * r(s.tmax - s.tmin)))
                if ttmp > 14.0 and ttmp <= 32.0:
                    s.temf = r(s.temf + r(1.0 / 8.0))
                if ttmp >= s.tbase and ttmp < 14.0:
                    s.temf = r(s.temf + r(r(0.021) * r(ttmp - s.tbase)))
                if ttmp > 32.0 and ttmp < 42.0:
                    s.temf = r(s.temf + r(r(0.0125) * r(42.0 - ttmp)))
    if s.dtt > 0:
        s.rtr = r(s.srad / s.dtt)
    else:
        s.rtr = s.srad
    pc = 1.0
    if s.cumph < 5.0:
        pc = r(r(0.48) + r(r(0.068) * s.cumph))
    elif s.cumph > 9.0:
        pc = r(r(0.1) + r(r(0.1) * s.cumph))
    # Late in stage 3, beyond the threshold, RI_GROSUB retains yesterday's TI.
    threshold = r(r(s.p3 - 20.0) - s.phint)
    if s.istage < 3 or (s.istage == 3 and s.sumdtt < threshold):
        s.ti = r(s.dtt / r(r(s.phint / s.phefac) * pc))
    elif (s.istage == 3 and s.sumdtt <= threshold) or s.istage >= 4:
        s.ti = r(s.dtt / r(s.phint * pc))
    s.cumph = r(s.cumph + r(s.dtt / r(s.phint * pc)))
    s.xn = s.cumph
    if s.istage < 4:
        s.leafno = int(max(s.cumph, 1.0))


def _vegetative_growth(s: State) -> None:
    """Allocate assimilate between main stem, tillers and roots in phases 1–4."""
    bf = r(0.12)
    xtn = r(-r(9.678) * exp_real(r(-bf * s.cumph)))
    a = 3800.0
    if s.istage == 1:
        # Juvenile stage. Seed reserves can still contribute to new leaves.
        s.mplag = r(
            r(r(r(r(r(r(a / s.cumph) * -bf) * xtn) * exp_real(xtn)) * s.ti) * s.tshock)
            * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
        )
        s.mgrolf = r(s.mplag * r(0.0055))
        s.grort = r(s.carbo - s.mgrolf)
        s.grort = max(s.grort, r(s.carbo * r(0.35)))
        if s.seedrv > 0.0:
            s.seedrv = r(r(r(s.seedrv + s.carbo) - s.mgrolf) - s.grort)
        if s.seedrv < 0.0:
            s.seedrv = 0.0
            s.mgrolf = r(s.carbo * r(0.65))
            s.grort = r(s.carbo - s.mgrolf)
            s.mplag = r(
                r(r(s.mgrolf / r(0.0055)) * s.tshock)
                * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
        if s.cumph <= r(5.0 / s.g3) or s.tshock < 1.0:
            s.mpla = r(s.mpla + s.mplag)
            s.pla = s.mpla
            s.mlfwt = r(s.mlfwt + s.mgrolf)
            s.lfwt = s.mlfwt
            s.stmwt = s.mstmwt
        if s.cumph > r(5.0 / s.g3) and s.tshock >= 1.0:
            if s.mgrolf > r(r(0.6) * s.carbo):
                s.mgrolf = r(r(0.6) * s.carbo)
                s.mplag = r(
                    r(s.mgrolf / r(0.006)) * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
                )
            s.grort = r(0.25 * s.carbo)
            if s.mgrolf < r(r(r(0.3) * s.carbo) * s.tshock):
                s.mgrolf = r(r(r(0.35) * s.tshock) * s.carbo)
                s.mplag = r(
                    r(s.mgrolf / r(0.006)) * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
                )
            s.mgrostm = r(s.mgrolf * r(0.85))
            s.tcarbo = r(r(r(s.carbo - s.mgrolf) - s.grort) - s.mgrostm)
            if s.tcarbo > 0.0:
                s.grort = r(s.grort + r(s.tcarbo * r(1.0 - s.tshock)))
                s.tcarbo = r(s.tcarbo * s.tshock)
                tillsub(s)
            else:
                s.tcarbo = 0.0
                s.tgrolf = 0.0
                s.tplag = 0.0
            s.mpla = r(s.mpla + s.mplag)
            s.mlfwt = r(s.mlfwt + s.mgrolf)
            s.pla = r(s.mpla + s.tpla)
            s.lfwt = r(s.mlfwt + s.tlfwt)
            s.stmwt = s.mstmwt
    elif s.istage == 2:
        # Vegetative growth up to panicle initiation.
        s.mplag = r(
            r(
                r(r(r(r(r(a / s.cumph) * -bf) * xtn) * exp_real(xtn)) * s.ti)
                * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
            * s.tshock
        )
        s.mgrolf = r(s.mplag * r(0.006))
        if s.cumph <= 6.0:
            if s.mgrolf > r(s.carbo * r(0.6)):
                s.mgrolf = r(s.carbo * r(0.6))
                s.mplag = r(
                    r(r(s.mgrolf / r(0.006)) * s.tshock)
                    * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
                )
            s.mgrostm = r(s.mgrolf * r(0.15))
            s.grort = r(r(s.carbo - s.mgrolf) - s.mgrostm)
            s.mpla = r(s.mpla + s.mplag)
            s.mlfwt = r(s.mlfwt + s.mgrolf)
            s.mstmwt = r(s.mstmwt + s.mgrostm)
            s.pla = s.mpla
            s.lfwt = s.mlfwt
            s.stmwt = s.mstmwt
        else:
            s.grort = r(s.carbo * r(0.2))
            if s.mgrolf > r(r(0.45) * s.carbo):
                s.mgrolf = r(r(0.45) * s.carbo)
                s.mplag = r(
                    r(r(s.mgrolf / r(0.006)) * s.tshock)
                    * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
                )
            s.mgrostm = r(s.mgrolf * r(0.85))
            s.tcarbo = r(r(r(s.carbo - s.mgrolf) - s.mgrostm) - s.grort)
            grf = r(r(r(0.25 * s.carbo) * s.g3) * s.agefac)
            if s.tcarbo < grf:
                s.tcarbo = r(s.tcarbo + grf)
                s.mgrolf = r(s.mgrolf - r(0.5 * grf))
                s.mgrostm = r(s.mgrostm - r(0.5 * grf))
                s.mplag = r(
                    r(r(s.mgrolf / r(0.0055)) * s.tshock)
                    * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
                )
            if s.tcarbo > 0.0:
                s.grort = r(s.grort + r(s.tcarbo * r(1.0 - s.tshock)))
                s.tcarbo = r(s.tcarbo * s.tshock)
                tillsub(s)
            else:
                s.tcarbo = 0.0
                s.tgrolf = 0.0
                s.tplag = 0.0
            s.mpla = r(s.mpla + s.mplag)
            s.mlfwt = r(s.mlfwt + s.mgrolf)
            s.mstmwt = r(s.mstmwt + s.mgrostm)
            s.pla = r(s.mpla + s.tpla)
            s.lfwt = r(s.mlfwt + s.tlfwt)
            s.stmwt = r(s.mstmwt + s.tstmwt)
        s.tcarb1 = 0.0
    elif s.istage == 3:
        # Toward heading, leaf expansion slows and stem growth takes priority.
        s.mplag = r(
            r(
                r(r(r(r(r(a / s.cumph) * -bf) * xtn) * exp_real(xtn)) * s.ti)
                * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
            + r(r(r(0.65) * s.tcarb1) / r(0.0055))
        )
        s.grort = r(s.carbo * r(0.15))
        s.mgrolf = r(s.mplag * r(0.006))
        s.mgrostm = r(r(r(r(0.0015) * s.dtt) * min(s.turfac, s.temf)) + r(r(0.35) * s.tcarb1))
        s.mgrostm = min(s.mgrostm, r(r(0.65) * s.carbo))
        if s.mgrolf > r(r(0.35) * s.carbo) and s.sumdtt > 249.0:
            s.mgrolf = r(r(0.35) * s.carbo)
            s.mplag = r(
                r(s.mgrolf / r(0.006)) * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
        tilcar = r(r(r(s.carbo - s.mgrolf) - s.mgrostm) - s.grort)
        if tilcar <= 0.0:
            tilcar = r(r(r(s.mgrostm * 0.5) + r(s.mgrolf * r(0.3))) * s.g3)
            s.mgrolf = r(r(s.mgrolf * r(0.7)) / s.g3)
            s.mgrostm = r(r(r(s.carbo - s.grort) - s.mgrolf) - tilcar)
            s.mplag = r(
                r(s.mgrolf / r(0.006)) * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
        s.tcarbo = tilcar
        grf = tilcar
        if grf > r(s.carbo - s.grort):
            grf = r(s.carbo - s.grort)
            s.mgrolf = 0.0
            s.mgrostm = 0.0
            s.mplag = 0.0
            s.tcarbo = grf
        if s.tcarbo != grf:
            addtil = r(grf - s.tcarbo)
            shorat = r(s.mgrolf / r(s.mgrolf + s.mgrostm))
            tpart = r(shorat * addtil)
            s.mgrolf = r(s.mgrolf - tpart)
            s.mgrostm = r(s.mgrostm - r(addtil - tpart))
            s.tcarbo = grf
            s.mplag = r(
                r(s.mgrolf / r(0.006)) * min(s.turfac, s.temf, s.agefac, s.pstres2, s.kstres)
            )
        s.mlfwt = r(s.mlfwt + s.mgrolf)
        s.mstmwt = r(s.mstmwt + s.mgrostm)
        s.mpla = r(s.mpla + s.mplag)
        if s.tcarbo > 0.0:
            tillsub(s)
        else:
            s.tcarbo = 0.0
            s.tgrolf = 0.0
            s.tgrostm = 0.0
            s.tplag = 0.0
        s.tcarb1 = r(tilcar - s.tcarbo)
        s.tcarb1 = max(s.tcarb1, 0.0)
        s.lfwt = r(s.mlfwt + s.tlfwt)
        s.stmwt = r(s.mstmwt + s.tstmwt)
        s.pla = r(s.mpla + s.tpla)
        fraction = r(s.sumdtt / s.p3)
        s.slan = r(r(s.pla - s.senla) * r(r(0.005) * r(fraction * fraction)))
    elif s.istage == 4:
        # Main-stem leaf growth stops. Tillers can still produce leaves.
        s.carbo = r(s.carbo * r(1.0 - r(0.25 * r(s.sumdtt / r(s.p4 + s.p5)))))
        s.mgrostm = r(r(r(0.001) * s.dtt) * min(s.swfac, s.temf))
        s.mgrolf = 0.0
        s.grort = r(s.carbo * r(0.15))
        s.tcarbo = r(r(s.carbo - s.mgrostm) - s.grort)
        if s.tcarbo < 0.0:
            s.tcarbo = 0.0
            s.mgrostm = r(s.carbo - s.grort)
        grf = r(r(r(r(0.1) * s.carbo) * s.g3) * min(s.agefac, s.pstres2, s.kstres))
        if s.tcarbo < grf:
            s.tcarbo = r(s.tcarbo + grf)
            s.mgrostm = r(s.mgrostm - grf)
        if s.tcarbo > 0.0:
            tillsub(s)
        else:
            s.tcarbo = 0.0
            s.tgrolf = 0.0
            s.tgrostm = 0.0
            s.tplag = 0.0
        s.pla = r(s.pla + s.tplag)
        s.lfwt = r(s.mlfwt + s.tlfwt)
        s.mstmwt = r(s.mstmwt + s.mgrostm)
        s.stmwt = r(s.mstmwt + s.tstmwt)
        fraction = r(s.sumdtt / r(s.p4 + s.p5))
        s.slan = r(r(s.pla - s.senla) * r(r(0.005) + r(r(0.01) * r(fraction * fraction))))


def _nitrogen_to_grain(s: State, grogrn: float) -> None:
    """Move labile N from the stover and root pools to the grain.

    Both early returns correspond to the jumps to label 1200 of RI_GROSUB.
    The caller then updates grain N from NSINK and NSINKT.
    """
    rgnfil = r(
        r(r(r(8.929666) - r(r(3.9) * s.dtt)) + r(0.75 * r(s.tmax - s.tmin)))
        + r(r(5.3067) * s.tempm)
    )
    s.nsink = r(r(rgnfil * r(s.mgpp + s.tgpp)) * r(1e-07))
    s.nsink = max(s.nsink, 0.0)
    if s.nsink <= 0.0:
        return
    s.nsink = min(s.nsink, r(r(0.015) * grogrn))
    s.nsinkt = r(r(s.tgrogrn / grogrn) * s.nsink)
    rmnc = r(s.rcnp * r(0.8))
    s.tanc = r(s.stovn / s.stovwt)
    s.tanc = max(s.tanc, s.tmnc)
    npool1 = r(s.stovwt * r(s.tanc - s.tmnc))
    npool2 = r(s.rtwt * r(s.ranc - rmnc))
    npool2 = max(npool2, 0.0)
    xnf = r(r(0.15) + r(0.25 * s.nfac))
    tnlab = r(xnf * npool1)
    rnlab = r(xnf * npool2)
    npool = r(tnlab + rnlab)
    if s.sumdtt >= r(r(0.9) * s.p5) and s.tgrogrn > 0.0:
        nsdr = 0.0
        if s.nsinkt > 0.0:
            nsdr = r(npool / s.nsinkt)
        if nsdr < 1.0:
            s.nsinkt = r(s.nsinkt * nsdr)
            s.tgrnwt = r(s.tgrnwt - r(s.tgrogrn * r(1.0 - nsdr)))
            s.grnwt = r(s.grnwt - r(s.tgrogrn * r(1.0 - nsdr)))
            s.tfill = r(s.mfill + r(r(s.tgrnwt / s.g2) * 0.75))
        if s.nsinkt > tnlab:
            s.stovn = r(s.stovn - tnlab)
            rnout = r(s.nsinkt - tnlab)
            rnlab = r(rnlab - rnout)
            tnlab = 0.0
            s.rootn = r(s.rootn - rnout)
            s.ranc = r(s.rootn / s.rtwt)
        else:
            s.stovn = r(s.stovn - s.nsinkt)
            s.tanc = r(s.stovn / s.stovwt)
        if s.nfac < r(0.001):
            s.emat = s.emat + 1
        s.nsink = 0.0
        return
    nsdr = r(npool / s.nsink)
    s.nsinkt = 0.0
    if nsdr < 1.0:
        s.nsink = r(s.nsink * nsdr)
        if nsdr < 0.5:
            s.grnwt = r(s.grnwt - r(grogrn * r(1.0 - nsdr)))
            s.mfill = r(r(s.grnwt / s.g2) * 0.75)
    if s.nsink > tnlab:
        s.stovn = r(s.stovn - tnlab)
        rnout = r(s.nsink - tnlab)
        rnlab = r(rnlab - rnout)
        tnlab = 0.0
        s.rootn = r(s.rootn - rnout)
        s.ranc = r(s.rootn / s.rtwt)
    else:
        tnlab = r(tnlab - s.nsink)
        s.stovn = r(s.stovn - s.nsink)
        s.tanc = r(s.stovn / s.stovwt)


def _grain_filling(s: State) -> None:
    """Fill the main stem grains, followed by the tiller grains."""
    s.tcarb1 = s.carbo
    s.carbo = r(s.carbo * r(1.0 - r(r(0.45) * r(s.sumdtt / s.p5))))
    fraction = r(r(s.sumdtt + s.p4) / r(s.p4 + s.p5))
    s.slan = r(r(s.pla - s.senla) * r(r(0.005) + r(r(0.01) * r(fraction * fraction))))
    s.tmpfil = 1.0
    if s.tempm < 20.0:
        s.tmpfil = r(r(s.tempm - 7.0) / 13.0)
    elif s.tempm > 32.0:
        s.tmpfil = r(1.0 - r(r(s.tempm - 32.0) / 40.0))
    s.tmpfil = max(s.tmpfil, 0.0)
    if s.sumdtt < r(s.p5 * r(0.9)):
        if s.sumdtt < 75 and s.mgpp > s.mfill:
            grogrn = r(r(r(r(r(s.mgpp - s.mfill) * s.rgfill) * s.dtt) * s.tmpfil) * s.swfac)
        else:
            grogrn = r(
                r(r(r(r(r(s.mgpp + s.tgpp) - s.mfill) * s.rgfill) * s.dtt) * s.tmpfil) * s.swfac
            )
        gno = r(s.grnwt / r(s.g2 * r(1.05)))
        if gno > s.gpp:
            grogrn = 0.0
        s.grort = r(s.carbo * r(r(0.2) - r(r(0.1) * s.swfac)))
        grostm = r(r(s.carbo - grogrn) - s.grort)
        s.tgrogrn = 0.0
        grolf = 0.0
        if grostm < 0.0:
            if s.reserve > 0.0:
                s.reserve = r(s.reserve + grostm)
                grolf = r(r(0.15) * grostm)
                grostm = r(r(0.85) * grostm)
                if s.reserve < 0.0:
                    grogrn = r(grogrn + s.reserve)
                    s.reserve = 0.0
            else:
                grogrn = r(s.carbo - s.grort)
                grostm = 0.0
        else:
            stmgf = min(1.0, r(0.5 + r(r(0.0025) * s.sumdtt)))
            s.reserve = r(s.reserve + r(grostm * stmgf))
        s.mlfwt = r(s.mlfwt + grolf)
        s.lfwt = r(s.mlfwt + s.tlfwt)
        s.stmwt = r(s.stmwt + grostm)
        s.grnwt = r(s.grnwt + grogrn)
        s.mfill = r(r(s.grnwt / s.g2) * r(0.65))
        s.tfill = 0.0
    else:
        s.tcarbo = r(s.carbo * r(0.9))
        s.tgrogrn = 0.0
        s.tgrostm = 0.0
        s.tgrolf = 0.0
        if s.tcarbo > 0.0:
            tillsub(s)
        s.stmwt = r(s.stmwt + s.tgrostm)
        s.tgrnwt = r(s.tgrnwt + s.tgrogrn)
        grogrn = s.tgrogrn
        s.grnwt = r(s.grnwt + grogrn)
        s.tfill = r(s.mfill + r(r(s.tgrnwt / s.g2) * r(0.55)))

    if grogrn != 0.0 and s.iswnit == "Y":
        _nitrogen_to_grain(s, grogrn)
        s.grainn = r(s.grainn + r(s.nsink + s.nsinkt))
        if s.grnwt > 0.0:
            s.gnp = r(r(s.grainn / s.grnwt) * 100.0)


def _biomass(s: State, biomax: float, ylfwt: float) -> None:
    """RI_GROSUB applies this increment twice, before and after nutrient uptake."""
    s.rtwt = r(r(s.rtwt + r(0.5 * s.grort)) - r(r(0.005) * s.rtwt))
    s.panwt = r(s.paniwt + s.grnwt)
    s.biomas = r(r(s.lfwt + s.stmwt) + s.panwt)
    if biomax > s.biomas:
        s.biomas = biomax
        s.lfwt = ylfwt
        s.snlfwt = 0.0


def _senescence(s: State) -> None:
    """Senescence from water, N, shade, temperature, P, K and ozone responses."""
    s.slfw = r(r(0.95) + r(r(0.05) * s.swfac))
    s.slfn = r(r(0.85) + r(r(0.15) * s.agefac))
    if s.istage >= 4:
        s.slfn = r(r(0.975) + r(r(0.025) * s.agefac))
    slfc = 1.0
    if s.lai > 5.0 and s.rtr < 1.5:
        slfc = max(r(0.995), r(1.0 - r(r(0.015) * r(s.lai - 5.0))))
    if s.istage >= 4 and s.lai > 2.0:
        slfc = max(r(0.825), r(1.0 - r(r(0.02) * s.lai)))
    s.slft = 1.0
    if s.tempm <= 6.0:
        s.slft = r(1.0 - r(r(6.0 - s.tempm) / 6.0))
    if s.tmin <= 0.0:
        s.slft = 0.0
    s.slft = max(s.slft, 0.0)
    slfp = r(r(1 - s.fslfp) + r(s.fslfp * s.pstres1))
    slfk = r(r(1 - s.fslfp) + r(s.fslfk * s.kstres))
    if s.ozon7 > s.obase and s.iswdis == "O":
        slfo3 = r(r(-r(s.sfoz1 / 1000) * s.ozon7) + r(1.0 + r(r(s.sfoz1 / 1000) * s.obase)))
        slfo3 = max(slfo3, 0.0)
    else:
        slfo3 = 1.0
    plas = r(r(s.pla - s.senla) * r(1.0 - min(s.slfw, slfc, s.slft, s.slfn, slfp, slfk, slfo3)))
    if plas > r(r(0.025) * s.pla):
        plas = r(s.pla * r(0.015))
    s.senla = r(s.senla + max(plas, s.slan))
    s.senla = min(s.senla, s.pla)
    s.lai = r(r(r(s.pla - s.senla) * s.plants) * r(0.0001))
    s.snlfwt = r(s.senla * r(0.00025))
    s.cumleafsenes = r(r(r(s.senla * r(0.00025)) * s.pltpop) * 10.0)
    ylfwt = s.lfwt
    biomax = s.biomas
    if s.lfwt > s.snlfwt:
        s.lfwt = r(s.lfwt - s.snlfwt)

    _biomass(s, biomax, ylfwt)
    grosub_output(s)
    if s.xstage < 10.0 and s.field and s.iswnit == "Y":
        nuptak(s)
    _biomass(s, biomax, ylfwt)
    s.stovwt = r(r(s.lfwt + s.stmwt) + s.panwt)
    s.tanc = r(s.stovn / s.stovwt)
    s.ranc = r(s.rootn / s.rtwt)
    s.cumlfnsenes = r(
        s.cumlfnsenes + r(r(r(s.cumleafsenes - s.cumleafsenesy) * s.stovn) / s.stovwt)
    )

    # Dead leaves remain on the plant until the harvest residue calculation.
    s.senesce_reswt[0] = s.cumleafsenes
    s.senesce_reslig[0] = r(r(s.cumleafsenes * r(0.4)) * s.pliglf)
    s.senesce_rese[0] = s.cumlfnsenes
    s.maxlai = max(s.lai, s.maxlai)
    s.pbioms = r(r(s.biomas * s.plants) * 10.0)


def grosub(s: State) -> None:
    """Integrate one day after RI_PHENOL, including the nursery when present."""
    s.senesce_reswt = [0.0] * (NL + 1)
    s.senesce_reslig = [0.0] * (NL + 1)
    s.senesce_rese = [0.0] * (NL + 1)
    s.cumleafsenesy = s.cumleafsenes
    plant_init(s)
    if s.yrdoy == s.yrplt and s.itrans in (2, 3):
        transplant(s, tmax=s.tmax)
        grosub_output(s)
        if s.iswnit == "Y":
            s.aptnup = r(r(s.stovn * 10.0) * s.plants)
            s.xanc = r(r(s.stovn / s.stovwt) * 100.0)

    if s.new_phase:
        _start_phase(s)
    if s.iswnit == "Y":
        s.xanc = r(s.tanc * 100.0)
        s.aptnup = r(r(s.stovn * 10.0) * s.plants)
    if s.plants <= 0.0 or s.istage >= 6 or (not s.tf_gro):
        s.agefac = 1.0
        s.nstres = 1.0
        s.uno3 = [0.0] * (NL + 1)
        s.unh4 = [0.0] * (NL + 1)
        return
    if s.iswnit == "Y" and s.istage < 7:
        nfacto(s, s.xstage)

    _photosynthesis(s)
    _leaf_appearance(s)
    if s.istage == 5:
        if s.plants <= r(0.01):
            return
        _grain_filling(s)
    else:
        _vegetative_growth(s)
    s.dyield = r(r(s.grnwt * 10.0) * s.plants)
    s.skerwt = r(s.g2 * s.gsize)
    s.gpsm = r(r(s.grnwt / s.skerwt) * s.plants)
    s.stover = r(r(r(s.biomas * s.plants) * 10.0) - s.dyield)
    s.carbo = max(s.carbo, r(0.0001))
    s.pdwi = r(s.pcarb * r(1.0 - r(s.grort / s.carbo)))
    s.pgrort = r(s.pcarb - s.pdwi)
    top = r(r(r(s.lfwt + s.stmwt) + s.paniwt) + s.grnwt)
    root = r(r(s.rtwt + r(0.5 * s.grort)) - r(r(0.005) * s.rtwt))
    s.ptf = r(top / r(top + root))

    _senescence(s)
