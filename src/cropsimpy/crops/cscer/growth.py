"""Daily rates of the CERES wheat and barley model (the ``RATE`` phase).

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices, so the code can be read side by side with the original.

Fortran source: ``Plant/CERES-Wheat_Barley/CER_Growth.for``, and the ``RATE`` branch of
``Plant/CERES-Wheat_Barley/CSCER.for``.
"""

from math import exp, sqrt

from cropsimpy.core.dates import csincdat, cstimdif
from cropsimpy.core.fortran import single
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.csuts import tfac4, yvalxy


def growth(s: State) -> None:
    """Compute today's rates of development, growth, senescence and N uptake."""
    nlayr = s.nlayr

    # Update so that outputs written during the rate phase have the correct day counts.
    s.dae = max(0, cstimdif(s.stgdoy[9], s.yeardoy))
    s.dap = max(0, cstimdif(s.stgdoy[7], s.yeardoy))
    s.das = max(0, cstimdif(s.yearsim, s.yeardoy))
    if s.istage == 6:
        s.dapm += 1

    # With automatic planting, and in seasonal, sequence and forecast runs, the date is decided
    # by the management module.
    if s.iplti in ("A", "F") or s.rnmode in ("F", "Q", "N", "Y"):
        s.yearpltp = s.yearpltcsm

    s.cflinit = "N"

    if s.yearplt > 9000000:  # Before planting
        _plant(s)

    if s.yeardoy < s.yearplt:
        return

    # Photosynthetically active radiation
    s.parad = s.paradfac * s.srad

    # Mean temperature
    s.tmean = (s.tmax + s.tmin) / 2.0
    s.tmeans = 0.0 if s.snow > 0.0 else s.tmean

    # Day and night temperatures are both set to the daily mean.
    s.tday = s.tmean
    s.tnight = s.tmean

    _twenty_day_means(s)

    # Thermal time
    if s.istage > 4 and s.adat > 0 and s.istage <= 6:
        s.tfout, s.tt = tfac4(s.trdv2, s.tmean)
    else:
        s.tfout, s.tt = tfac4(s.trdv1, s.tmeans)
        s.ttmax = s.trdv1[2] - s.trdv1[1]
        if s.trgem[3] > 0.0:
            s.tfgem, s.ttgem = tfac4(s.trgem, s.tmeans)
        else:
            s.ttgem = s.tt

    # Thermal time averages for various periods
    if 4 <= s.istage < 7:
        tt20s = 0.0
        s.ttnum += 1
        for i in range(20, 1, -1):
            s.ttd[i] = s.ttd[i - 1]
            tt20s += s.ttd[i]
        s.ttd[1] = s.tt
        tt20s += s.ttd[1]
        s.tt20 = tt20s / 20.0 if s.ttnum >= 20 else -99.0

    # Temperature factors
    if s.istage >= 9 or s.istage <= 2:
        s.tfv, _ = tfac4(s.trvrn, s.tmeans)
        s.tfh, _ = tfac4(s.trlth, s.tmeans)
    else:
        s.tfv = 0.0
        s.tfh = 0.0
    s.tfg, _ = tfac4(s.trlfg, s.tmean)
    if s.istage <= 6:
        s.tfp, _ = tfac4(s.trphs, s.tmean)
    if s.istage in (4, 5):
        s.tfgf, _ = tfac4(s.trgfw, s.tmean)
        s.tfgn, _ = tfac4(s.trgfn, s.tmean)

    # Radiation interception (if given by a competition model)
    if s.parip >= 0.0:
        s.pari = s.parip / 100.0

    # Water status factors
    s.wfg = 1.0
    s.wfp = 1.0
    s.wft = 1.0
    if s.iswwat == "Y" and s.istage < 7 and s.eop > 0.0:
        s.wupr = s.trwup / (s.eop * 0.1)
        s.wfg = max(0.0, min(1.0, s.wupr / s.wfgu))
        s.wfp = max(0.0, min(1.0, s.wupr / s.wfpu))
        if s.xstage >= 4.0:
            s.wfp = 1.0 - (1.0 - s.wfp) * s.wfpgf  # Grain fill
        s.wft = max(0.0, min(1.0, (s.wupr - s.wftl) / (s.wftu - s.wftl)))

    # Nitrogen status factors
    s.nfg = 1.0
    s.nfp = 1.0
    s.nft = 1.0
    if s.iswnit == "Y" and s.istage < 7:
        lmncg = s.lmnc + s.nfgl * (s.lcnc - s.lmnc)
        lcncg = s.lmnc + s.nfgu * (s.lcnc - s.lmnc)
        lmncp = s.lmnc + s.nfpl * (s.lcnc - s.lmnc)
        lcncp = s.lmnc + s.nfpu * (s.lcnc - s.lmnc)
        s.lcncsen = s.lmnc + s.nfsu * (s.lcnc - s.lmnc)
        lmnct = s.lmnc + s.nftl * (s.lcnc - s.lmnc)
        lcnct = s.lmnc + s.nftu * (s.lcnc - s.lmnc)
        if s.lfwt > 0.0:
            s.nfg = min(1.0, max(0.0, (s.lanc - lmncg) / (lcncg - lmncg)))
            s.nfp = min(1.0, max(0.0, (s.lanc - lmncp) / (lcncp - lmncp)))
            s.nft = min(1.0, max(0.0, (s.lanc - lmnct) / (lcnct - lmnct)))

    # Daylength factor
    if s.istage >= 7:
        s.df = s.ppfpe
    elif s.istage >= 1:
        if s.p1d >= 0.0:  # Long day plants
            s.df = max(0.0, min(1.0, 1.0 - (s.p1d / 10000) * (s.p1dt - s.daylt) ** 2))
        else:  # Short day plants
            s.df = max(0.0, min(1.0, 1.0 - (abs(s.p1d) / 1000) * (s.daylt - s.p1dt)))
    if s.rstage > s.ppend and s.istage < 7:
        s.df = 1.0

    # Light intensity factor
    s.lif2 = 1.0
    if s.crop == "BA" and s.srad <= 10.0:
        s.lif2 = 1.0 - (10.0 - s.srad) ** 2 / s.pltpop

    # Developmental units
    s.du = max(0.0, s.tt * s.vf * s.df * s.lif2)

    # Water factor for germination
    if s.iswwat == "Y" and s.istage > 7:
        l0 = nlayr + 1
        for layer in range(1, nlayr + 1):
            s.cumdep += s.dlayr[layer]  # Not reset: carries yesterday's value, as in CSCER.
            if s.sdepth < s.cumdep:
                l0 = layer
                break
        for layer in range(1, nlayr + 1):
            s.swp[layer] = min(
                1.0,
                max(0.0, (s.sw[layer] - s.ll[layer]) / (s.dul[layer] - s.ll[layer])),
            )
        # swp[0] is a value at the soil surface.
        s.swp[0] = min(1.0, max(0.0, s.swp[1] - 0.5 * (s.swp[2] - s.swp[1])))
        if l0 > 1:
            swpsd = s.swp[l0]
        else:
            swpsd = s.swp[0] + (s.sdepth / s.dlayr[1]) * (s.swp[2] - s.swp[0])
        s.wfge = max(0.0, min(1.0, swpsd / s.wfgeu))
    else:
        s.wfge = 1.0

    # Germination units
    s.geu = s.ttgem * s.wfge

    # Initializations for growth calculations
    s.carbo = 0.0
    s.grost = 0.0
    s.grolf = 0.0
    s.grolfp = 0.0
    s.grogrp = 0.0
    s.grogrpa = 0.0
    s.grogrst = 0.0
    s.grors = 0.0
    s.grorssd = 0.0
    s.grorspm = 0.0
    s.grorsp = 0.0
    s.grostp = 0.0
    s.pcarb = 0.0
    s.plas = 0.0
    s.plass = 0.0
    s.pltloss = 0.0
    s.rsfr = 0.0
    s.rtresp = 0.0
    s.rtwtg = 0.0
    s.rtwtgrs = 0.0
    s.tnumd = 0.0
    s.tnumg = 0.0
    s.tnumloss = 0.0
    for i in (1, 2):
        s.plag[i] = 0.0
        s.plagt[i] = 0.0
        s.plagtp[i] = 0.0
    s.xstagefs = 0.0

    # 'Light intensity' factor
    s.lif1 = 1.0
    if s.crop == "BA" and s.srad <= 10.0:
        s.lif1 = 1.0 - ((10.0 - s.srad) ** 2 * s.pltpop * 0.000025)

    # CO2 factor
    s.co2fp = yvalxy(s.co2rf, s.co2f, s.co2)

    # Tops partition fraction: standard first, then adjustment
    istage = s.istage
    if s.ptfs[istage + 1] > 0:
        s.ptfss = s.ptfs[istage] + (s.ptfs[istage + 1] - s.ptfs[istage]) * s.sstage
    if s.ptfa[istage] > 0:
        s.ptf = min(s.ptfx, s.ptfss + s.ptfa[istage] * min(s.wfp, s.nfg, s.lif1))
    else:
        s.ptf = min(s.ptfx, s.ptfss)

    # Within tops distribution fractions
    s.stfrstg = s.stfr[istage] + (s.stfr[istage + 1] - s.stfr[istage]) * (s.xstage - istage)
    if 3 <= istage < 7:
        s.stfrstg = 1.0
    if istage > 6:
        s.stfrstg = 0.0
    s.lffr = 1.0 - s.stfrstg
    s.rsfr = 1.0 if s.xstage > s.p4sge else s.rspcs / 100.0

    # CO2 assimilation
    s.pcarb = s.paruv * s.parad / s.pltpop * s.pari
    if s.xstage >= 3.0 and s.parur > 0.0:
        s.pcarb = s.parur * s.parad / s.pltpop * s.pari
    s.carbo = max(0.0, s.pcarb * s.co2fp * s.tfp * s.wfp * s.nfp * s.rsfp * s.slpf)
    # Following is to stop assimilation once mature
    if s.xstage > 6.0:
        s.carbo = max(0.0, s.carbo * (6.3 - s.xstage) / 0.3)

    # Available carbohydrate for growth
    if istage == 6:
        s.carboat = 0.0
        s.carbor = 0.0
        s.carboasd = 0.0
        s.carboapm = s.carbo
    else:
        # Can mobilize more than required: CH2O reserves may increase.
        if s.seedrsav > 1.0e-9:
            s.carboasd = s.sdafr * (s.tt / s.stday) * s.seedrsav
        else:
            s.carboasd = 0.0
        s.seedrsav -= s.carboasd
        s.carboat = s.carboasd + s.carbo * s.ptf
        s.carbor = s.carbo * (1.0 - s.ptf)
        s.carboapm = 0.0

    lnumsg = s.lnumsg
    if s.lafst <= s.xstage < 7.0 and lnumsg > 0 and s.lnswitch <= 0.0:
        s.lnswitch = s.lnumsd
        s.laswitch = s.lapot[lnumsg]

    if 0 < lnumsg < s.lnumx:
        if s.lnswitch <= 0.0:
            s.lapot[lnumsg + 1] = max(s.lapot[1], s.lapot[lnumsg]) * (1.0 + s.lafv)
        else:
            s.lapot[lnumsg + 1] = s.lapot[lnumsg] * (1.0 + s.lafr)
        s.lapot[lnumsg + 1] = min(s.lapot[lnumsg + 1], s.laxs)

    # Growth potentials
    if istage <= 2:
        # Specific leaf area changes with leaf number.
        s.law = max(s.laws * s.lawfrmn, s.laws - (s.laws * s.lawcf) * (lnumsg - 1))
        if lnumsg > 0:
            stress = min(s.wfg, s.nfg)
            # The current leaf expands over one phyllochron at the current interval.
            s.plag[1] = s.lapot[lnumsg] * stress * s.tfg * min(s.tt / s.phint, lnumsg - s.lnumsd)
            if (s.tt / s.phint) > (lnumsg - s.lnumsd):
                # A new leaf appears today.
                tttmp = s.tt - s.phint * (lnumsg - s.lnumsd)
                third_phase = s.phintl[1] + s.phintl[2]
                if s.lnumsd <= third_phase and s.lnumsd + (s.tt / s.phint) > third_phase:
                    # It is the first leaf of the third phyllochron phase.
                    s.plag[2] = (
                        s.lapot[lnumsg + 1] * stress * s.tfg * tttmp / (s.phints * s.phintf[3])
                    )
                elif s.lnumsd <= s.phintl[1] and s.lnumsd + (s.tt / s.phint) > s.phintl[1]:
                    # It is the first leaf of the second phyllochron phase.
                    s.plag[2] = s.lapot[lnumsg + 1] * stress * s.tfg * tttmp / s.phints
                else:
                    s.plag[2] = (
                        s.lapot[lnumsg + 1]
                        * stress
                        * s.tfg
                        * (s.tt / s.phint - (lnumsg - s.lnumsd))
                    )
            else:
                s.plag[2] = 0.0
            if s.tt > 0.0:
                s.wflfnum[lnumsg] += 1.0
                s.wflfsum[lnumsg] += s.wfg
                s.nflfsum[lnumsg] += s.nfg
                s.tflfsum[lnumsg] += s.tfg
                s.wflf[lnumsg] = s.wflfsum[lnumsg] / s.wflfnum[lnumsg]
                s.nflf[lnumsg] = s.nflfsum[lnumsg] / s.wflfnum[lnumsg]
                s.tflf[lnumsg] = s.tflfsum[lnumsg] / s.wflfnum[lnumsg]
            s.plagtp[1] = s.plag[1]
            s.plagtp[2] = s.plag[2]
            tiller_factor = max(0.0, min(1.0, s.tnum - 1.0))
            # INT(TNUM) of a single-precision number: a tiller number that is whole in DSSAT
            # (4.625 + 0.375) can be a hair below it in double precision, and truncate lower.
            for tiller in range(1, int(single(s.tnum)) + 1):
                if tiller < 20:
                    s.plagtp[1] += s.plag[1] * s.latfr[tiller + 1] * tiller_factor
                    s.plagtp[2] += s.plag[2] * s.latfr[tiller + 1] * tiller_factor
                else:
                    s.tnumout += 1

    if s.law > 0.0:
        s.grolfp = ((s.plagtp[1] + s.plagtp[2]) / s.law) / (1.0 - s.lshfr)
    if s.lffr > 0.0:
        s.grostp = s.grolfp * (s.stfrstg / s.lffr)
    else:
        s.grostp = s.carboat * (1.0 - s.rsfr)
    s.grorsp = s.carboat * s.rsfr
    if istage in (4, 5):
        s.grogrp = max(0.0, s.lagstage * s.tfgf * s.grnum * s.g2 * s.du * 0.001)
        if s.lagstage > 0.0 and s.tfgf < 1.0:
            s.tlimit += 1

    # Actual growth
    s.grolf = min(s.grolfp, s.carboat * s.lffr)
    # Leaf weight increase from plant reserves
    s.grolfrs = 0.0
    if s.grolf < s.grolfp:
        s.grolfrs = min(s.rswt * s.rsuse, s.grolfp - s.grolf)
        s.grolf += s.grolfrs
    if lnumsg > 0 and s.grolfp > 0.0:
        s.aflfsum[lnumsg] += min(1.0, (s.carboat * s.lffr) / s.grolfp)
    if lnumsg > 0 and s.wflfnum[lnumsg] > 0.0:
        s.aflf[lnumsg] = s.aflfsum[lnumsg] / s.wflfnum[lnumsg]

    s.grost = min(s.grostp, s.carboat * s.stfrstg * (1.0 - s.rsfr))

    if s.grogrp > s.grorsp + s.rswt:
        s.grogrst = 0.0
        if s.grost > 0.0:
            # CH2O destined for the stem is used for grain.
            s.grogrst = min(s.grost, s.grogrp - (s.grorsp + s.rswt))
        if s.grogrp > s.grorsp + s.rswt + s.grogrst:
            s.ch2olim += 1  # CH2O limit on grain growth
    s.grogrpa = min(s.grogrp, s.grorsp + s.rswt + s.grogrst)

    s.grorssd = -(s.carboasd - max(0.0, s.carboasd - s.grolf - s.grost - s.grogrpa))
    s.grors = max(-s.rswt, (s.carboat - s.carboasd - s.grorssd) - s.grolf - s.grost - s.grogrpa)

    # Reserves go to the roots if their concentration is too great (overflow).
    # Chaff is part of the stem, hence not separate here.
    s.rtwtgrs = 0.0
    living = (s.lfwt + s.grolf - s.senlfg - s.senlfgrs) + (s.stwt + s.grost)
    if living + (s.rswt + s.grors) > 0.0:
        tvr1 = (s.rswt + s.grors - s.senrs) / (living + (s.rswt + s.grors))
    else:
        tvr1 = 0.0
    if -1.0e-07 < tvr1 < 0.0:
        tvr1 = 0.0
    if tvr1 > s.rspcx / 100.0:
        could_be = s.rswt + s.grors - s.senrs
        should_be = ((s.rspcx / 100.0) * living) / (1.0 - (s.rspcx / 100.0))
        s.rtwtgrs = could_be - should_be

    s.grorspm = s.carboapm

    plagtp = s.plagtp[1] + s.plagtp[2]
    if plagtp > 0.0:
        s.plagt[1] = s.grolf * (1.0 - s.lshfr) * s.law * (s.plagtp[1] / plagtp)
        s.plagt[2] = s.grolf * (1.0 - s.lshfr) * s.law * (s.plagtp[2] / plagtp)
        for i in (1, 2):
            s.plag[i] = s.plag[i] * (s.plagt[1] + s.plagt[2]) / plagtp

    # Growth adjusted for respiration
    s.rtwtg = max(0.0, (s.carbor + s.rtwtgrs) * (1.0 - s.rresp))

    _leaf_senescence(s)
    _tillering(s)

    # Root respiration
    s.rtresp = (s.carbor + s.rtwtgrs) * s.rresp

    s.xstagep = s.xstage

    # Canopy height
    if s.xstage < 7:
        if s.xstage > 1.0:
            s.canhtg = max(0.0, s.canhts * min(1.0, (s.xstage - 1.0) / 4.0) - s.canht)
        elif s.xstage == 1.0 and s.plagt[1] > 0.0:
            # Height growth on the day of emergence or if there is no development
            s.canhtg = 0.5

    _root_growth(s)

    # Devernalization
    s.vdlost = 0.0
    if s.cumvd < 10.0 and s.tmax > 30.0:
        s.vdlost = 0.5 * (s.tmax - 30.0)

    # Loss of cold hardiness
    if istage >= 9 or istage < 7:
        if istage >= 2:
            s.hardilos = max(0.0, (s.tmax - 10.0) * 0.1)
        else:
            s.hardilos = max(0.0, (s.tmax - 10.0) * 0.01)

    _cold_damage(s)
    _senescence_weights(s)

    if s.iswnit == "Y":
        _nitrogen_uptake(s)

    # Minimum grain N control
    s.grorsgr = 0.0
    if s.iswnit != "N" and s.grnmn > 0.0:
        grain_n = s.grainng + s.grainngr + s.grainngl + s.grainngs + s.rsnuseg
        grogrpn = grain_n * (100.0 / s.grnmn)
        if grogrpn < s.grogrpa and s.grainanc * 100.0 <= s.grnmn:
            s.grorsgr = s.grogrpa - grogrpn
            s.grogr = grogrpn
        else:
            s.grogr = s.grogrpa
            grwttmp = s.grwt + s.grogrpa
            if grwttmp > 0.0:
                grainntmp = s.grainn + grain_n
                if grainntmp / grwttmp * 100.0 < s.grnmn:
                    grwttmp = grainntmp * (100.0 / s.grnmn)
                    s.grogr = grwttmp - s.grwt
                    if s.grogr < s.grogrpa:
                        s.grorsgr = s.grogrpa - s.grogr
        if s.grogr < s.grogrpa:
            s.nlimit += 1  # N limit on grain growth
    else:
        s.grogr = s.grogrpa

    # Maximum grain weight control
    s.grogradj = 0.0
    if s.grnum > 0.0 and (s.grwt + s.grogr) / s.grnum - s.g2kwt / 1000.0 > 1.0e-5:
        s.grogradj = s.grogr - (s.g2kwt / 1000.0 - (s.grwt / s.grnum)) * s.grnum

    # C assimilation expressed on an area basis
    s.carboa = s.carbo * s.pltpop * 10.0

    _senescence_to_soil(s)


def _plant(s: State) -> None:
    """Decide whether the crop is planted today and set up the seed (before planting)."""
    nlayr = s.nlayr
    s.tsdep = 0.0
    s.cumsw = 0.0
    s.avgsw = 0.0
    if 0 < s.yearpltp < 9000000:
        if s.yeardoy == s.yearpltp:
            s.yearplt = s.yearpltp
            s.pltpop = s.pltpopp
            s.tnum = 1.0
    elif s.pwdinf <= s.yeardoy <= s.pwdinl:
        # Automatic planting, inside the window: are soil temperature and moisture right?
        i = 1
        xdep = 0.0
        while xdep < 10.0:  # Soil temperature at 10 cm depth
            xdep += s.dlayr[i]
            s.tsdep = s.st[i]
            i += 1
        i = 1
        xdep = 0.0
        s.cumsw = 0.0
        while xdep < s.swpltd:  # Average soil moisture, as a percentage
            xdepl = xdep
            xdep += s.dlayr[i]
            if s.dlayr[i] <= 0.0:
                xdep = s.swpltd  # The soil is shallower than swpltd.
                continue
            dtry = min(s.dlayr[i], s.swpltd - xdepl)
            s.cumsw += dtry * max(s.sw[i] - s.ll[i], 0.0) / (s.dul[i] - s.ll[i])
            i += 1
        s.avgsw = (s.cumsw / s.swpltd) * 100.0
        if s.pttn <= s.tsdep <= s.ptx and s.swpltl <= s.avgsw <= s.swplth:
            s.yearplt = s.yeardoy
            s.pltpop = s.pltpopp
            s.cflfail = "N"
    elif s.yeardoy > s.pwdinl:
        # Automatic planting failed.
        s.cflfail = "Y"
        for stage in range(1, 10):
            s.stgdoy[stage] = -99
        s.stgdoy[10] = s.yeardoy
        s.stgdoy[11] = s.yeardoy
        s.istage = 7
        s.xstage = 7.0

    s.stgdoy[7] = s.yearplt
    s.seedn = s.seedni
    s.seedrs = s.seedrsi
    s.seedrsav = s.seedrs

    # Soil water and mineral N in the profile and in the root zone at the start
    s.h2oprofilei = 0.0
    s.h2orootzonei = 0.0
    s.ah2oprofilei = 0.0
    s.ah2orootzonei = 0.0
    s.sno3profilei = 0.0
    s.snh4profilei = 0.0
    s.sno3rootzonei = 0.0
    s.snh4rootzonei = 0.0
    for layer in range(1, nlayr + 1):
        s.fac[layer] = 10.0 / (s.bd[layer] * s.dlayr[layer])
        s.sno3profilei += s.no3left[layer] / s.fac[layer]
        s.snh4profilei += s.nh4left[layer] / s.fac[layer]
        s.ah2oprofilei += (s.sw[layer] - s.ll[layer]) * s.dlayr[layer] * 10.0
        s.h2oprofilei += s.sw[layer] * s.dlayr[layer] * 10.0
        if s.rlv[layer] > 0.0:
            s.ah2orootzonei += (s.sw[layer] - s.ll[layer]) * s.dlayr[layer] * 10.0
            s.h2orootzonei += s.sw[layer] * s.dlayr[layer] * 10.0
            s.sno3rootzonei += s.no3left[layer] / s.fac[layer]
            s.snh4rootzonei += s.nh4left[layer] / s.fac[layer]


def _twenty_day_means(s: State) -> None:
    """Keep the running means of temperature, radiation and stress over the last 20 days."""
    tmean20s = 0.0
    srad20s = 0.0
    stress20s = 0.0
    s.tmeannum += 1.0
    for i in range(20, 1, -1):
        s.tmeand[i] = s.tmeand[i - 1]
        tmean20s += s.tmeand[i]
        s.sradd[i] = s.sradd[i - 1]
        srad20s += s.sradd[i]
        s.stress[i] = s.stress[i - 1]
        stress20s += s.stress[i]
    s.tmeand[1] = s.tmean
    tmean20s += s.tmeand[1]
    s.sradd[1] = s.srad
    srad20s += s.srad
    s.stress[1] = min(s.wfg, s.nfg)
    stress20s += s.stress[1]
    if s.tmeannum >= 20.0:
        if s.tmeannum == 20.0:
            s.tmean20p = tmean20s / 20.0
        s.tmean20 = tmean20s / 20.0
        s.srad20 = srad20s / 20.0
        s.stress20 = stress20s / 20.0
    else:
        s.tmean20 = 0.0
        s.srad20 = 0.0
        s.stress20 = 0.0
    if s.adat > 0:
        s.adat10 = csincdat(s.adat, 10)
        if s.xstage >= s.astagend and s.tmean20a <= 0.0:
            s.tmean20a = s.tmean20
            s.srad20a = s.srad20
            s.stress20a = s.stress20


def _leaf_senescence(s: State) -> None:
    """Leaf area that senesces today for reasons of age and stage."""
    lnumsg = s.lnumsg
    istage = s.istage
    green = s.pla - s.senla
    if lnumsg > 0 and lnumsg > s.llife:
        # A leaf senesces over one phyllochron, but not more than what is left of it
        # (it may have been killed by cold already).
        old = lnumsg - s.llife
        plastmp = max(0.0, s.lap[old] * s.tt / s.phint)
        plastmp = min(max(0.0, s.lap[old] - s.laps[old]), plastmp)
    else:
        plastmp = 0.0

    s.plas = 0.0
    if istage == 1:
        s.plas = plastmp  # Dependent on leaf longevity
    elif istage == 2:
        s.plas = min(plastmp, s.plasf[istage] * s.gpla[istage - 1] * s.du / s.pd[istage])
    elif istage in (3, 4, 5):
        # Determine if N shortage triggers final senescence
        if s.iswnit != "N" and s.xstage > 5.0 and s.lcnf < s.nfsf:
            s.xstagefs = s.xstage
            s.gplasenf = max(0.0, green)
        if s.xstage > 5.0 and s.xstagefs > 0.0 and s.xstage < s.lsens:
            s.plas = s.gplasenf * (s.xstage - s.xstagefs) / (s.lsene - s.xstagefs)
        elif s.xstage > s.lsens:
            if s.gplasens < 0.0:
                s.gplasens = max(0.0, green)
            # Leaf senescence ends at stage lsene.
            s.plas = s.gplasens * (s.xstage - s.xstagep) / (s.lsene - s.lsens)
        else:
            s.plas = s.plasf[istage] * s.gpla[istage - 1] * s.du / s.pd[istage]
    elif istage == 6:
        s.plas = s.gplasens * (s.xstage - s.xstagep) / (s.lsene - s.lsens)

    # Increased senescence if reserves fall too low: 3% of green leaf area per day
    if s.rscd < 0.10 and istage >= 4 and s.pla > 0.0:
        s.plas += max(0.0, 0.03 * (s.pla - s.plas - s.senla))

    # Overall check to restrict senescence to what is available
    s.plas = max(0.0, min(s.plas, green))


def _tillering(s: State) -> None:
    """Tiller production and tiller death."""
    if s.grolfp + s.grostp > 0.0:
        s.tnumafac = min(1.0, (s.grolf + s.grost) / (s.grolfp + s.grostp))
    else:
        s.tnumafac = 0.0
    if s.lnumsd >= s.ti1lf:
        if s.xstage < s.tilpe:
            # Fibonacci factors, flattened to 1.5 to match CSCRP
            if s.lnumsd < s.ti1lf + 3:
                s.tnumiff = 1.0
            elif s.lnumsd < s.ti1lf + 7:
                s.tnumiff = 1.5
            s.tnumg = s.tt / s.phint * s.tnumiff * min(s.wft, s.nft, s.lif1)
    else:
        s.tnumg = 0.0

    # tifac = tillering rate factor (multiplier)
    s.tnumg *= s.tifac

    # Tiller death
    s.rtsw = 1.0
    s.tilwt = 0.0
    s.tilsw = s.g3 * s.cumdu / s.pth[5]
    if s.tnum > 0.0:
        s.tilwt = (s.lfwt + s.stwt + s.rswt + s.grwt) / s.tnum
    if s.tilsw > 0.0:
        s.rtsw = s.tilwt / s.tilsw
    if s.tilds <= s.xstage < s.tilde:
        # 20.0 changes thermal time to standard days.
        s.tnumd = max(0.0, (s.tnum - 1.0) * (1.0 - s.rtsw) * (s.tt / 20.0) * (s.tildf / 100.0))


def _root_growth(s: State) -> None:
    """Root depth growth, distribution of new root mass by layer and root senescence."""
    nlayr = s.nlayr
    s.rtwtgs = 0.0
    for layer in range(1, nlayr + 1):
        s.rtwtgl[layer] = 0.0
        s.rtwtsl[layer] = 0.0
        s.rtnsl[layer] = 0.0

    if not (s.istage < 6 or s.istage >= 8):
        return

    # Establish root tip layer
    s.cumdep = 0.0
    tip = 0
    while s.rtdep >= s.cumdep and tip < nlayr:
        tip += 1
        s.cumdep += s.dlayr[tip]

    # Water factor for root depth growth
    if s.iswwat != "N":
        s.wfrg = max(0.1, min(1.0, _relative_water(s, tip) / s.wfrgu))
        if tip == 1:
            # Layer 2 is used if it is less stressed, because elongation is most likely at
            # the base of the layer.
            s.wfrg = max(s.wfrg, max(0.1, min(1.0, _relative_water(s, 2) / s.wfrgu)))
    else:
        s.wfrg = 1.0

    # Root depth growth
    s.rtdepg = 0.0
    if s.istage < 7:
        if s.rtwtg > 0.0:
            if s.cumtt < s.rdgth:
                s.rtdepg = (s.tt / s.stday) * s.rdgs1
            else:
                s.rtdepg = (s.tt / s.stday) * s.rdgs2
            # Add water content and hospitality factors
            if s.iswwat != "N":
                s.rtdepg *= sqrt(max(0.3, s.shf[tip])) * s.wfrg
        elif s.dae < 20:
            # Handles planting on the surface, and allows root depth growth immediately
            # after emergence.
            s.rtdepg = (s.tt / s.stday) * s.rdgs1
    elif s.istage >= 9:  # Germination to emergence
        s.rtdepg = (s.tt / s.stday) * s.rdgs1

    # Root dry matter from seed if there is not enough assimilate
    needed = s.rldgr * s.rtdepg / ((s.rlwr * 1.0e4) * s.pltpop)
    if s.rtwtg < needed:
        s.rtwtgs = max(0.0, min(s.sdafr * s.seedrsav, needed - s.rtwtg))
        if s.rtwtgs < 1.0e-10:
            s.rtwtgs = 0.0
        s.seedrsav -= s.rtwtgs

    # Root dry matter distribution with depth
    layer = 0
    s.cumdep = 0.0
    rtdeptmp = s.rtdep + s.rtdepg
    while s.cumdep <= rtdeptmp and layer < nlayr:
        layer += 1
        s.cumdep += s.dlayr[layer]
        if s.iswnit != "N" and s.ncrg > 0.0:
            s.nfrg = min(1.0, max(0.1, (s.no3left[layer] + s.nh4left[layer]) / s.ncrg))
        else:
            s.nfrg = 1.0
        s.rldf[layer] = min(s.wfrg, s.nfrg) * s.shf[layer] * s.dlayr[layer]

    # Distribution factor adjusted for root tip layer
    if layer > 0:
        s.rldf[layer] *= 1.0 - (s.cumdep - rtdeptmp) / s.dlayr[layer]
    s.l1 = layer

    # Added one by one, as in the Fortran: sum() compensates the rounding of the additions
    # from Python 3.12 on, and the result would depend on the version of Python.
    trldf = 0.0
    for i in range(1, s.l1 + 1):
        trldf += s.rldf[i]
    if trldf > 1.0e-8 and (s.rtwtg + s.rtwtgs) > 1.0e-10:
        for i in range(1, s.l1 + 1):
            s.rtwtgl[i] = (s.rldf[i] / trldf) * (s.rtwtg + s.rtwtgs)

    # Root senescence (with a temperature effect)
    s.rtwts = 0.0
    for i in range(1, s.l1 + 1):
        s.rtwtsl[i] = s.rtwtl[i] * s.rsen / 100.0 * s.tt / s.stday
        s.rtwts += s.rtwtsl[i]
        s.rtnsl[i] = min(s.rtwtsl[i] * s.rmnc, s.rtwtsl[i] * s.ranc)


def _relative_water(s: State, layer: int) -> float:
    return (s.sw[layer] - s.ll[layer]) / (s.dul[layer] - s.ll[layer])


def _cold_damage(s: State) -> None:
    """Leaf area, tillers and plants lost to cold."""
    if s.istage > 7:
        return
    tmean = (s.tmin + s.tmax) / 2.0
    green = s.pla - s.senla
    s.tnumloss = 0.0
    s.pltloss = 0.0
    ckcold = 0.0
    if tmean < s.tklf:
        ckcold = (s.tklf - tmean) * 0.20  # 20% loss for every degree below tklf
    s.plasc = max(0.0, min(ckcold * green, green - s.tnum * 0.035))

    # Tiller and plant death
    if s.tkill > tmean:
        if s.tnum >= 1.0:
            s.tnumloss = s.tnum * (1.0 - (0.9 - 0.02 * abs(tmean - s.tkill) ** 2))
        if s.tnum - s.tnumloss < 1.0:
            s.pltloss = s.pltpop * (1.0 - (0.95 - 0.02 * (tmean - s.tkill) ** 2))
            if s.istage >= 4:
                s.pltloss = 0.0
            if s.pltpop - s.pltloss < 0.05 * s.pltpopp:
                # At least 95% killed by cold
                s.cflfail = "Y"
                s.pltloss = min(s.pltpop, s.pltloss)
                if s.istage >= 4:
                    s.pltloss = 0.0


def _senescence_weights(s: State) -> None:
    """Dry matter and N that leave the leaves and the stem through senescence."""
    green = s.pla - s.senla

    # Senescent leaf. N loss has a big effect if N is low.
    s.lsennf = 0.0
    if s.lanc > 0.0:
        s.lsennf = 1.0 - ((s.lanc - s.lmnc) / s.lanc)
    s.plass = 0.0
    s.plast = 0.0
    s.senlfg = 0.0
    s.senlfgrs = 0.0
    s.senrs = 0.0
    s.sennlfg = 0.0
    s.sennlfgrs = 0.0
    # Some leaf area is lost when tillers die.
    if s.tnumd > 0.0:
        s.plast = s.tnumd * (green / s.tnum) * s.lalossf
    if s.iswwat != "N" and green > 0.0 and s.wupr < s.wfsu:
        s.plass = max(0.0, min(green - s.plas, green * s.llosw))
    if s.iswnit != "N" and green > 0.0 and s.lanc < s.lcncsen:
        # Low N accelerated senescence
        s.plass += max(0.0, min(green - s.plas, green * s.llosn))
    if green > 0.0:
        if s.plasc > 0.0:
            # Cold kill
            s.senlfg = min(s.lfwt, s.lfwt * s.plasc / green)
            s.senrs = min(s.rswt, s.rswt * s.plasc / green)
        else:
            # Normal senescence
            fraction = (s.plas + s.plass) / green
            s.senlfg = min(s.lfwt * s.lwlos, max(0.0, s.lfwt * fraction * s.lwlos))
            s.senlfgrs = min(
                s.lfwt * (1.0 - s.lwlos), max(0.0, s.lfwt * fraction * (1.0 - s.lwlos))
            )
        lost = (s.senlfg + s.senlfgrs) * s.lanc
        s.sennlfg = min((s.leafn - s.grainngl) * s.lsennf, lost * s.lsennf)
        s.sennlfgrs = min((s.leafn - s.grainngl) * (1.0 - s.lsennf), lost * (1.0 - s.lsennf))
        if (s.sennlfg + s.sennlfgrs) - s.leafn > 1.0e-8:
            # Adjusted N removal from leaves
            s.sennlfgrs = s.leafn - s.sennlfg
            if s.sennlfgrs < 0.0:
                s.sennlfg -= abs(s.sennlfgrs)
                s.sennlfgrs = 0.0
                s.sennlfg = max(s.sennlfg, 0.0)

    # Senescent stem
    s.senstg = 0.0
    s.sennstg = 0.0
    s.sennstgrs = 0.0
    s.ssenf = 0.0
    if s.ssstg < s.xstage < 6.0:
        s.senstg = max(0.0, s.stwt * (s.ssen / 100.0) * (s.tt / s.stday))
        if s.sanc > 0.0:
            s.ssenf = 1.0 - ((s.sanc - s.smnc) / s.sanc)
        s.sennstg = s.senstg * s.sanc * s.ssenf
        s.sennstgrs = s.senstg * s.sanc * (1.0 - s.ssenf)
        if s.sennstg + s.sennstgrs > s.stemn:
            s.sennstg = s.stemn - s.sennstgrs


def _nitrogen_uptake(s: State) -> None:
    """N demand of the plant parts, uptake from the soil and N moved to the grain."""
    nlayr = s.nlayr

    # N uptake initializations
    s.dtopn = 0.0
    s.drootn = 0.0
    s.dstemn = 0.0
    s.dleafn = 0.0
    s.dstovn = 0.0
    s.grainng = 0.0
    s.nupd = 0.0
    s.nuag = 0.0
    s.nuf = 0.0
    s.seednr = 0.0
    s.seednt = 0.0
    seednra = 0.0
    seednta = 0.0
    s.rsnuset = 0.0
    s.rsnuser = 0.0
    s.andem = 0.0
    s.ndemsoil = 0.0
    s.tndem = 0.0
    s.trlv = 0.0
    s.grainngr = 0.0
    s.grainngv = 0.0
    npooll = 0.0
    npoolst = 0.0

    s.sno3profile = 0.0
    s.snh4profile = 0.0
    s.sno3rootzone = 0.0
    s.snh4rootzone = 0.0
    for layer in range(1, nlayr + 1):
        s.uno3alg[layer] = 0.0
        s.unh4alg[layer] = 0.0
        s.rno3u[layer] = 0.0
        s.rnh4u[layer] = 0.0
        s.trlv += s.rlv[layer]
        s.fac[layer] = 10.0 / (s.bd[layer] * s.dlayr[layer])
        s.sno3[layer] = s.no3left[layer] / s.fac[layer]
        s.snh4[layer] = s.nh4left[layer] / s.fac[layer]
        s.sno3profile += s.sno3[layer]
        s.snh4profile += s.snh4[layer]
        if s.rlv[layer] > 0.0:
            s.sno3rootzone += s.sno3[layer]
            s.snh4rootzone += s.snh4[layer]

    # Grain N uptake
    nsink = 0.0
    if s.grnum > 0.0 and s.xstage < 6.0:
        nsink = min(
            s.grogrpa * (s.grnmx / 100.0),
            s.lagstage * s.tfgn * s.grnum * s.g2 * s.du * 0.001 * (s.grns / 100.0),
        )

    # N uptake factor after maturity
    if 6.0 < s.xstage < 7.0:
        nufacm = max(0.0, 1.0 - (s.xstage - 6.0) / (6.5 - 6.0))
    else:
        nufacm = 1.0

    lndem = nufacm * (
        (s.lfwt - s.senlfg - s.senlfgrs) * max(0.0, s.ntupf * (s.lcnc - s.lanc)) + s.grolf * s.lcnc
    )
    sndem = nufacm * (
        (s.stwt - s.senstg) * max(0.0, s.ntupf * (s.scnc - s.sanc)) + max(0.0, s.grost) * s.scnc
    )
    rndem = nufacm * (
        (s.rtwt - s.rtwts) * max(0.0, s.ntupf * (s.rcnc - s.ranc)) + (s.rtwtg + s.rtwtgs) * s.rcnc
    )

    # Reserve N use
    s.rsnuseg = 0.0
    if nsink > 0.0:
        s.rsnuseg = max(0.0, min(nsink, s.rsn))
    rsnv = s.rsn - s.rsnuseg
    if lndem + sndem + rndem > 0.0 and rsnv > 0.0:
        if lndem + sndem + rndem < rsnv:
            s.rsnuset = lndem + sndem
            s.rsnuser = rndem
            s.tndem = 0.0
            rndem = 0.0
        else:
            s.rsnuset = rsnv * (lndem + sndem) / (lndem + sndem + rndem)
            s.rsnuser = rsnv * rndem / (lndem + sndem + rndem)
            s.tndem = (lndem + sndem) - s.rsnuset
            rndem -= s.rsnuser
        if s.rsnuset < 1e-20:
            s.rsnuset = 0.0
        if s.rsnuser < 1e-20:
            s.rsnuser = 0.0
    else:
        s.tndem = lndem + sndem

    # Seed N use (basic): a little seed use regardless of the deficit after uptake
    seedntb = 0.0
    seednrb = 0.0
    if s.xstage < 4 or s.xstage > 6:
        if s.rtwt <= 0.0:
            seedntb = min(s.tndem, s.seedn * 0.2)
            seednrb = min(rndem, s.seedn * 0.2)
        else:
            # Some use of seed (0.2 of the need) even if it may not be needed
            seedntb = max(0.0, min(0.2 * s.tndem, s.seedn * 0.2))
            seednrb = max(0.0, min(0.2 * rndem, s.seedn * 0.2))
    grain_from_soil = nsink - s.rsnuseg
    if grain_from_soil > 0.0:
        tndemsoil = s.tndem - seedntb + grain_from_soil
    else:
        tndemsoil = s.tndem - seedntb
    rndemsoil = rndem - seednrb

    s.ndemsoil = tndemsoil + rndemsoil
    s.andem = s.ndemsoil * s.pltpop * 10.0
    s.trnu = 0.0
    # Potential N uptake in the soil layers with roots
    for layer in range(1, nlayr + 1):
        if s.rlv[layer] > 1.0e-6:
            fnh4 = 1.0 - exp(-0.08 * s.nh4left[layer])
            fno3 = 1.0 - exp(-0.08 * s.no3left[layer])
            # The following limits are those in NUPTAK.
            if fno3 < 0.04:
                fno3 = 0.0
            fno3 = min(fno3, 1.0)
            if fnh4 < 0.04:
                fnh4 = 0.0
            fnh4 = min(fnh4, 1.0)
            smdfr = max(0.0, _relative_water(s, layer))
            if s.sw[layer] > s.dul[layer]:
                smdfr = 1.0  # The wet soil effect is not implemented.
            # rlv = root length density (cm/cm3); smdfr = relative drought factor;
            # rtno3, rtnh4 = N uptake per root length (mg N/cm); rno3u, rnh4u in kg N/ha.
            rfac = s.rlv[layer] * smdfr * smdfr * s.dlayr[layer] * 100.0
            s.rno3u[layer] = max(0.0, rfac * fno3 * s.rtno3)
            s.rnh4u[layer] = max(0.0, rfac * fnh4 * s.rtnh4)
            s.trnu += s.rno3u[layer] + s.rnh4u[layer]

    # Ratio to indicate N supply, for output
    if s.andem > 0:
        s.nupr = s.trnu / s.andem
    else:
        s.nupr = 0.0 if s.trnu <= 0 else 10.0
    # Factor to reduce N uptake to the level of demand
    if s.trnu > 0.0:
        s.nuf = min(1.0, s.andem / s.trnu)
    # Actual N uptake by the roots of each layer, based on demand (kg/ha)
    for layer in range(1, min(s.l1, nlayr) + 1):
        xmin = s.no3mn / s.fac[layer]
        s.uno3alg[layer] = max(0.0, min(s.rno3u[layer] * s.nuf, s.sno3[layer] - xmin))
        xmin = s.nh4mn / s.fac[layer] if s.fac[layer] > 0.0 else 0.0
        s.unh4alg[layer] = max(0.0, min(s.rnh4u[layer] * s.nuf, s.snh4[layer] - xmin))
        s.nuag += s.uno3alg[layer] + s.unh4alg[layer]

    s.nupd = s.nuag / (s.pltpop * 10.0)

    # Change in above and below ground N
    if s.ndemsoil <= 0.0 or s.nupd <= 0.0:
        s.dtopn = 0.0 + s.rsnuset
        s.drootn = 0.0 + s.rsnuser
    else:
        s.dtopn = (tndemsoil / s.ndemsoil) * s.nupd + s.rsnuset
        s.drootn = (rndemsoil / s.ndemsoil) * s.nupd + s.rsnuser

    # Make sure that roots do not fall below the minimum
    if (s.rtwtg + s.rtwtgs) * s.rmnc > s.drootn:
        drootna = min(s.dtopn, ((s.rtwtg + s.rtwtgs) * s.rmnc) - s.drootn)
        s.drootn += drootna
        s.dtopn -= drootna

    # Use N allotted to tops and roots for grain if filling
    if grain_from_soil > 0.0:
        if grain_from_soil >= s.dtopn + s.drootn:
            s.grainng = s.dtopn + s.drootn
            s.dstovn = 0.0
            s.drootn = 0.0
        else:
            s.grainng = grain_from_soil
            left = s.dtopn + s.drootn - grain_from_soil
            if s.tndem + rndem > 1.0e-6:
                s.dstovn = s.tndem / (s.tndem + rndem) * left
                s.drootn = rndem / (s.tndem + rndem) * left
            else:
                s.dstovn = 0.0
                s.drootn = 0.0
    else:
        s.dstovn = s.dtopn

    # Use additional seed N if not sufficient so far
    if s.xstage < 4 or s.xstage > 6:
        seednta = max(0.0, min(s.seedn - seedntb - seednrb, tndemsoil - s.dstovn))
        seednra = max(0.0, min(s.seedn - seedntb - seednta - seednrb, rndemsoil - s.drootn))
        s.seednt = seedntb + seednta
        s.seednr = seednrb + seednra

    # Move N to grain from roots and tops if necessary
    if grain_from_soil > 0.0 and grain_from_soil > s.grainng:
        npoolr = max(0.0, (s.xnfs / 100.0) * (s.rtwt * (s.ranc - s.rmnc)))
        s.grainngr = min(npoolr, grain_from_soil - s.grainng)
        if grain_from_soil > s.grainng + s.grainngr:
            # N use limit
            if 5.0 <= s.xstage <= 6.0:
                s.nuselim = min(1.0, s.du / ((6.0 - s.xstage) * s.pd[5]))
            elif 4.0 <= s.xstage <= 5.0:
                s.nuselim = s.du / (((5.0 - s.xstage) * s.pd[4]) + s.pd[5])
            nusefac = max(s.nuselim, s.xnfs / 100.0)
            npooll = max(0.0, nusefac * ((s.lfwt - s.senlfg - s.senlfgrs) * (s.lanc - s.lmnc)))
            npoolst = max(0.0, nusefac * ((s.stwt - s.senstg) * (s.sanc - s.smnc)))
            s.grainngv = min(npooll + npoolst, grain_from_soil - s.grainng - s.grainngr)

    # Split tops aspects into leaf and stem aspects
    if lndem + sndem > 0.0:
        s.dleafn = s.dstovn * lndem / (lndem + sndem)
        s.dstemn = s.dstovn * sndem / (lndem + sndem)
    else:
        s.dleafn = 0.0
        s.dstemn = 0.0
    if npooll + npoolst > 0.0:
        s.grainngl = s.grainngv * npooll / (npooll + npoolst)
        s.grainngs = s.grainngv * npoolst / (npooll + npoolst)
    else:
        s.grainngl = 0.0
        s.grainngs = 0.0


def _senescence_to_soil(s: State) -> None:
    """Senesced material added today to the soil surface (index 0) and to each layer, kg/ha.

    This is what the soil organic matter module receives from the crop.
    """
    per_area = s.pltpop * 10.0
    # CER_Growth sets the surface senescence to zero at its end, and CSCER computes it again
    # before the end of the green leaf area (LRETS). Its lignin is not zeroed: CER_Growth sets
    # a local array of the same name, and CSCER's (CSCERES_Interface's SENLIG, kept with SAVE)
    # keeps the value of the last day before LRETS, which goes to the harvest residue.
    s.senwalg[0] = 0.0
    s.sennalg[0] = 0.0
    s.sencalg[0] = 0.0
    if s.xstage < s.lrets:
        s.senwalg[0] = (s.senlfg + s.senstg) * per_area
        s.sennalg[0] = (s.sennlfg + s.sennstg) * per_area
        s.sencalg[0] = (s.senlfg + s.senstg) * 0.4 * per_area
        s.senlgalg[0] = (s.senlfg * s.lligp / 100 + s.senstg * s.sligp / 100) * per_area
    # Root senescence
    for layer in range(1, s.nlayr + 1):
        s.senwalg[layer] = s.rtwtsl[layer] * per_area
        s.sennalg[layer] = s.rtnsl[layer] * per_area
        s.sencalg[layer] = s.senwalg[layer] * 0.4
        s.senlgalg[layer] = s.senwalg[layer] * s.rligp / 100.0
