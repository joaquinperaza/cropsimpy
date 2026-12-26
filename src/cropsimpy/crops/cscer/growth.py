"""Daily rates of the CERES wheat and barley model (the ``RATE`` phase).

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices, so the code can be read side by side with the original.
``f`` converts to a Fortran REAL after each operation, including intermediate
products and sums. Reassociating terms can change a later stress or phenology threshold.

Fortran source: ``Plant/CERES-Wheat_Barley/CER_Growth.for``, and the ``RATE`` branch of
``Plant/CERES-Wheat_Barley/CSCER.for``.
"""

from math import sqrt

from cropsimpy.core.dates import csincdat, cstimdif
from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as exp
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
    s.parad = f(s.paradfac * s.srad)

    # Mean temperature
    s.tmean = f(f(s.tmax + s.tmin) / 2.0)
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
        s.ttmax = f(s.trdv1[2] - s.trdv1[1])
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
            tt20s = f(tt20s + s.ttd[i])
        s.ttd[1] = s.tt
        tt20s = f(tt20s + s.ttd[1])
        s.tt20 = f(tt20s / 20.0) if s.ttnum >= 20 else -99.0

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
        s.pari = f(s.parip / 100.0)

    # Water status factors
    s.wfg = 1.0
    s.wfp = 1.0
    s.wft = 1.0
    if s.iswwat == "Y" and s.istage < 7 and s.eop > 0.0:
        s.wupr = f(s.trwup / f(s.eop * f(0.1)))
        s.wfg = max(0.0, min(1.0, f(s.wupr / s.wfgu)))
        s.wfp = max(0.0, min(1.0, f(s.wupr / s.wfpu)))
        if s.xstage >= 4.0:
            s.wfp = f(1.0 - f(f(1.0 - s.wfp) * s.wfpgf))  # Grain fill
        s.wft = max(0.0, min(1.0, f(f(s.wupr - s.wftl) / f(s.wftu - s.wftl))))

    # Nitrogen status factors
    s.nfg = 1.0
    s.nfp = 1.0
    s.nft = 1.0
    if s.iswnit == "Y" and s.istage < 7:
        lmncg = f(s.lmnc + f(s.nfgl * f(s.lcnc - s.lmnc)))
        lcncg = f(s.lmnc + f(s.nfgu * f(s.lcnc - s.lmnc)))
        lmncp = f(s.lmnc + f(s.nfpl * f(s.lcnc - s.lmnc)))
        lcncp = f(s.lmnc + f(s.nfpu * f(s.lcnc - s.lmnc)))
        s.lcncsen = f(s.lmnc + f(s.nfsu * f(s.lcnc - s.lmnc)))
        lmnct = f(s.lmnc + f(s.nftl * f(s.lcnc - s.lmnc)))
        lcnct = f(s.lmnc + f(s.nftu * f(s.lcnc - s.lmnc)))
        if s.lfwt > 0.0:
            s.nfg = min(1.0, max(0.0, f(f(s.lanc - lmncg) / f(lcncg - lmncg))))
            s.nfp = min(1.0, max(0.0, f(f(s.lanc - lmncp) / f(lcncp - lmncp))))
            s.nft = min(1.0, max(0.0, f(f(s.lanc - lmnct) / f(lcnct - lmnct))))

    # Daylength factor
    if s.istage >= 7:
        s.df = s.ppfpe
    elif s.istage >= 1:
        if s.p1d >= 0.0:  # Long day plants
            s.df = max(0.0, min(1.0, f(1.0 - f(f(s.p1d / 10000) * f(f(s.p1dt - s.daylt) ** 2)))))
        else:  # Short day plants
            s.df = max(0.0, min(1.0, f(1.0 - f(f(abs(s.p1d) / 1000) * f(s.daylt - s.p1dt)))))
    if s.rstage > s.ppend and s.istage < 7:
        s.df = 1.0

    # Light intensity factor
    s.lif2 = 1.0
    if s.crop == "BA" and s.srad <= 10.0:
        s.lif2 = f(1.0 - f(f(f(10.0 - s.srad) ** 2) / s.pltpop))

    # Developmental units
    s.du = max(0.0, f(f(f(s.tt * s.vf) * s.df) * s.lif2))

    # Water factor for germination
    if s.iswwat == "Y" and s.istage > 7:
        l0 = nlayr + 1
        for layer in range(1, nlayr + 1):
            s.cumdep = f(
                s.cumdep + s.dlayr[layer]
            )  # Not reset: carries yesterday's value, as in CSCER.
            if s.sdepth < s.cumdep:
                l0 = layer
                break
        for layer in range(1, nlayr + 1):
            s.swp[layer] = min(
                1.0, max(0.0, f(f(s.sw[layer] - s.ll[layer]) / f(s.dul[layer] - s.ll[layer])))
            )
        # swp[0] is a value at the soil surface.
        s.swp[0] = min(1.0, max(0.0, f(s.swp[1] - f(0.5 * f(s.swp[2] - s.swp[1])))))
        if l0 > 1:
            swpsd = s.swp[l0]
        else:
            swpsd = f(s.swp[0] + f(f(s.sdepth / s.dlayr[1]) * f(s.swp[2] - s.swp[0])))
        s.wfge = max(0.0, min(1.0, f(swpsd / s.wfgeu)))
    else:
        s.wfge = 1.0

    # Germination units
    s.geu = f(s.ttgem * s.wfge)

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
        s.lif1 = f(1.0 - f(f(f(f(10.0 - s.srad) ** 2) * s.pltpop) * f(2.5e-05)))

    # CO2 factor
    s.co2fp = yvalxy(s.co2rf, s.co2f, s.co2)

    # Tops partition fraction: standard first, then adjustment
    istage = s.istage
    if s.ptfs[istage + 1] > 0:
        s.ptfss = f(s.ptfs[istage] + f(f(s.ptfs[istage + 1] - s.ptfs[istage]) * s.sstage))
    if s.ptfa[istage] > 0:
        s.ptf = min(s.ptfx, f(s.ptfss + f(s.ptfa[istage] * min(s.wfp, s.nfg, s.lif1))))
    else:
        s.ptf = min(s.ptfx, s.ptfss)

    # Within tops distribution fractions
    s.stfrstg = f(s.stfr[istage] + f(f(s.stfr[istage + 1] - s.stfr[istage]) * f(s.xstage - istage)))
    if 3 <= istage < 7:
        s.stfrstg = 1.0
    if istage > 6:
        s.stfrstg = 0.0
    s.lffr = f(1.0 - s.stfrstg)
    s.rsfr = 1.0 if s.xstage > s.p4sge else f(s.rspcs / 100.0)

    # CO2 assimilation
    s.pcarb = f(f(f(s.paruv * s.parad) / s.pltpop) * s.pari)
    if s.xstage >= 3.0 and s.parur > 0.0:
        s.pcarb = f(f(f(s.parur * s.parad) / s.pltpop) * s.pari)
    s.carbo = max(
        0.0, f(f(f(f(f(f(s.pcarb * s.co2fp) * s.tfp) * s.wfp) * s.nfp) * s.rsfp) * s.slpf)
    )
    # Following is to stop assimilation once mature
    if s.xstage > 6.0:
        s.carbo = max(0.0, f(f(s.carbo * f(f(6.3) - s.xstage)) / f(0.3)))

    # Available carbohydrate for growth
    if istage == 6:
        s.carboat = 0.0
        s.carbor = 0.0
        s.carboasd = 0.0
        s.carboapm = s.carbo
    else:
        # Can mobilize more than required: CH2O reserves may increase.
        if s.seedrsav > f(1e-09):
            s.carboasd = f(f(s.sdafr * f(s.tt / s.stday)) * s.seedrsav)
        else:
            s.carboasd = 0.0
        s.seedrsav = f(s.seedrsav - s.carboasd)
        s.carboat = f(s.carboasd + f(s.carbo * s.ptf))
        s.carbor = f(s.carbo * f(1.0 - s.ptf))
        s.carboapm = 0.0

    lnumsg = s.lnumsg
    if s.lafst <= s.xstage < 7.0 and lnumsg > 0 and s.lnswitch <= 0.0:
        s.lnswitch = s.lnumsd
        s.laswitch = s.lapot[lnumsg]

    if 0 < lnumsg < s.lnumx:
        if s.lnswitch <= 0.0:
            s.lapot[lnumsg + 1] = f(max(s.lapot[1], s.lapot[lnumsg]) * f(1.0 + s.lafv))
        else:
            s.lapot[lnumsg + 1] = f(s.lapot[lnumsg] * f(1.0 + s.lafr))
        s.lapot[lnumsg + 1] = min(s.lapot[lnumsg + 1], s.laxs)

    # Growth potentials
    if istage <= 2:
        # Specific leaf area changes with leaf number.
        s.law = max(f(s.laws * s.lawfrmn), f(s.laws - f(f(s.laws * s.lawcf) * (lnumsg - 1))))
        if lnumsg > 0:
            stress = min(s.wfg, s.nfg)
            # The current leaf expands over one phyllochron at the current interval.
            s.plag[1] = f(
                f(f(s.lapot[lnumsg] * stress) * s.tfg)
                * min(f(s.tt / s.phint), f(lnumsg - s.lnumsd))
            )
            if (f(s.tt / s.phint)) > (f(lnumsg - s.lnumsd)):
                # A new leaf appears today.
                tttmp = f(s.tt - f(s.phint * f(lnumsg - s.lnumsd)))
                third_phase = f(s.phintl[1] + s.phintl[2])
                if s.lnumsd <= third_phase and f(s.lnumsd + f(s.tt / s.phint)) > third_phase:
                    # It is the first leaf of the third phyllochron phase.
                    s.plag[2] = f(
                        f(f(f(s.lapot[lnumsg + 1] * stress) * s.tfg) * tttmp)
                        / f(s.phints * s.phintf[3])
                    )
                elif s.lnumsd <= s.phintl[1] and f(s.lnumsd + f(s.tt / s.phint)) > s.phintl[1]:
                    # It is the first leaf of the second phyllochron phase.
                    s.plag[2] = f(f(f(f(s.lapot[lnumsg + 1] * stress) * s.tfg) * tttmp) / s.phints)
                else:
                    s.plag[2] = f(
                        f(f(s.lapot[lnumsg + 1] * stress) * s.tfg)
                        * f(f(s.tt / s.phint) - f(lnumsg - s.lnumsd))
                    )
            else:
                s.plag[2] = 0.0
            if s.tt > 0.0:
                s.wflfnum[lnumsg] += 1.0
                s.wflfsum[lnumsg] = f(s.wflfsum[lnumsg] + s.wfg)
                s.nflfsum[lnumsg] = f(s.nflfsum[lnumsg] + s.nfg)
                s.tflfsum[lnumsg] = f(s.tflfsum[lnumsg] + s.tfg)
                s.wflf[lnumsg] = f(s.wflfsum[lnumsg] / s.wflfnum[lnumsg])
                s.nflf[lnumsg] = f(s.nflfsum[lnumsg] / s.wflfnum[lnumsg])
                s.tflf[lnumsg] = f(s.tflfsum[lnumsg] / s.wflfnum[lnumsg])
            s.plagtp[1] = s.plag[1]
            s.plagtp[2] = s.plag[2]
            tiller_factor = max(0.0, min(1.0, f(s.tnum - 1.0)))
            for tiller in range(1, int(s.tnum) + 1):
                if tiller < 20:
                    s.plagtp[1] = f(
                        s.plagtp[1] + f(f(s.plag[1] * s.latfr[tiller + 1]) * tiller_factor)
                    )
                    s.plagtp[2] = f(
                        s.plagtp[2] + f(f(s.plag[2] * s.latfr[tiller + 1]) * tiller_factor)
                    )
                else:
                    s.tnumout += 1

    if s.law > 0.0:
        s.grolfp = f(f(f(s.plagtp[1] + s.plagtp[2]) / s.law) / f(1.0 - s.lshfr))
    if s.lffr > 0.0:
        s.grostp = f(s.grolfp * f(s.stfrstg / s.lffr))
    else:
        s.grostp = f(s.carboat * f(1.0 - s.rsfr))
    s.grorsp = f(s.carboat * s.rsfr)
    if istage in (4, 5):
        s.grogrp = max(0.0, f(f(f(f(f(s.lagstage * s.tfgf) * s.grnum) * s.g2) * s.du) * f(0.001)))
        if s.lagstage > 0.0 and s.tfgf < 1.0:
            s.tlimit += 1

    # Actual growth
    s.grolf = min(s.grolfp, f(s.carboat * s.lffr))
    # Leaf weight increase from plant reserves
    s.grolfrs = 0.0
    if s.grolf < s.grolfp:
        s.grolfrs = min(f(s.rswt * s.rsuse), f(s.grolfp - s.grolf))
        s.grolf = f(s.grolf + s.grolfrs)
    if lnumsg > 0 and s.grolfp > 0.0:
        s.aflfsum[lnumsg] = f(s.aflfsum[lnumsg] + min(1.0, f(f(s.carboat * s.lffr) / s.grolfp)))
    if lnumsg > 0 and s.wflfnum[lnumsg] > 0.0:
        s.aflf[lnumsg] = f(s.aflfsum[lnumsg] / s.wflfnum[lnumsg])

    s.grost = min(s.grostp, f(f(s.carboat * s.stfrstg) * f(1.0 - s.rsfr)))

    if s.grogrp > f(s.grorsp + s.rswt):
        s.grogrst = 0.0
        if s.grost > 0.0:
            # CH2O destined for the stem is used for grain.
            s.grogrst = min(s.grost, f(s.grogrp - f(s.grorsp + s.rswt)))
        if s.grogrp > f(f(s.grorsp + s.rswt) + s.grogrst):
            s.ch2olim += 1  # CH2O limit on grain growth
    s.grogrpa = min(s.grogrp, f(f(s.grorsp + s.rswt) + s.grogrst))

    s.grorssd = -(f(s.carboasd - max(0.0, f(f(f(s.carboasd - s.grolf) - s.grost) - s.grogrpa))))
    s.grors = max(
        -s.rswt, f(f(f(f(f(s.carboat - s.carboasd) - s.grorssd) - s.grolf) - s.grost) - s.grogrpa)
    )

    # Reserves go to the roots if their concentration is too great (overflow).
    # Chaff is part of the stem, hence not separate here.
    s.rtwtgrs = 0.0
    leaf = f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
    living = f(leaf + f(s.stwt + s.grost))
    if f(living + f(s.rswt + s.grors)) > 0.0:
        tvr1 = f(f(f(s.rswt + s.grors) - s.senrs) / f(living + f(s.rswt + s.grors)))
    else:
        tvr1 = 0.0
    if -f(1e-07) < tvr1 < 0.0:
        tvr1 = 0.0
    if tvr1 > f(s.rspcx / 100.0):
        could_be = f(f(s.rswt + s.grors) - s.senrs)
        # CER_Growth.for 737–755 groups (STWT + GROST) in TVR1. TVR3 adds
        # them separately. The difference goes to roots and then to CENTURY.
        shoot = f(f(leaf + s.stwt) + s.grost)
        should_be = f(f(f(s.rspcx / 100.0) * shoot) / f(1.0 - f(s.rspcx / 100.0)))
        s.rtwtgrs = f(could_be - should_be)

    s.grorspm = s.carboapm

    plagtp = f(s.plagtp[1] + s.plagtp[2])
    if plagtp > 0.0:
        s.plagt[1] = f(f(f(s.grolf * f(1.0 - s.lshfr)) * s.law) * f(s.plagtp[1] / plagtp))
        s.plagt[2] = f(f(f(s.grolf * f(1.0 - s.lshfr)) * s.law) * f(s.plagtp[2] / plagtp))
        for i in (1, 2):
            s.plag[i] = f(f(s.plag[i] * f(s.plagt[1] + s.plagt[2])) / plagtp)

    # Growth adjusted for respiration
    s.rtwtg = max(0.0, f(f(s.carbor + s.rtwtgrs) * f(1.0 - s.rresp)))

    _leaf_senescence(s)
    _tillering(s)

    # Root respiration
    s.rtresp = f(f(s.carbor + s.rtwtgrs) * s.rresp)

    s.xstagep = s.xstage

    # Canopy height
    if s.xstage < 7:
        if s.xstage > 1.0:
            s.canhtg = max(0.0, f(f(s.canhts * min(1.0, f(f(s.xstage - 1.0) / 4.0))) - s.canht))
        elif s.xstage == 1.0 and s.plagt[1] > 0.0:
            # Height growth on the day of emergence or if there is no development
            s.canhtg = 0.5

    _root_growth(s)

    # Devernalization
    s.vdlost = 0.0
    if s.cumvd < 10.0 and s.tmax > 30.0:
        s.vdlost = f(0.5 * f(s.tmax - 30.0))

    # Loss of cold hardiness
    if istage >= 9 or istage < 7:
        if istage >= 2:
            s.hardilos = max(0.0, f(f(s.tmax - 10.0) * f(0.1)))
        else:
            s.hardilos = max(0.0, f(f(s.tmax - 10.0) * f(0.01)))

    _cold_damage(s)
    _senescence_weights(s)

    if s.iswnit == "Y":
        _nitrogen_uptake(s)

    # Minimum grain N control
    s.grorsgr = 0.0
    if s.iswnit != "N" and s.grnmn > 0.0:
        grain_n = f(f(f(f(s.grainng + s.grainngr) + s.grainngl) + s.grainngs) + s.rsnuseg)
        grogrpn = f(grain_n * f(100.0 / s.grnmn))
        if grogrpn < s.grogrpa and f(s.grainanc * 100.0) <= s.grnmn:
            s.grorsgr = f(s.grogrpa - grogrpn)
            s.grogr = grogrpn
        else:
            s.grogr = s.grogrpa
            grwttmp = f(s.grwt + s.grogrpa)
            if grwttmp > 0.0:
                grainntmp = f(s.grainn + grain_n)
                if f(f(grainntmp / grwttmp) * 100.0) < s.grnmn:
                    grwttmp = f(grainntmp * f(100.0 / s.grnmn))
                    s.grogr = f(grwttmp - s.grwt)
                    if s.grogr < s.grogrpa:
                        s.grorsgr = f(s.grogrpa - s.grogr)
        if s.grogr < s.grogrpa:
            s.nlimit += 1  # N limit on grain growth
    else:
        s.grogr = s.grogrpa

    # Maximum grain weight control
    s.grogradj = 0.0
    if s.grnum > 0.0 and f(f(f(s.grwt + s.grogr) / s.grnum) - f(s.g2kwt / 1000.0)) > f(1e-05):
        s.grogradj = f(s.grogr - f(f(f(s.g2kwt / 1000.0) - f(s.grwt / s.grnum)) * s.grnum))

    # C assimilation expressed on an area basis
    s.carboa = f(f(s.carbo * s.pltpop) * 10.0)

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
            xdep = f(xdep + s.dlayr[i])
            s.tsdep = s.st[i]
            i += 1
        i = 1
        xdep = 0.0
        s.cumsw = 0.0
        while xdep < s.swpltd:  # Average soil moisture, as a percentage
            xdepl = xdep
            xdep = f(xdep + s.dlayr[i])
            if s.dlayr[i] <= 0.0:
                xdep = s.swpltd  # The soil is shallower than swpltd.
                continue
            dtry = min(s.dlayr[i], f(s.swpltd - xdepl))
            s.cumsw = f(
                s.cumsw + f(f(dtry * max(f(s.sw[i] - s.ll[i]), 0.0)) / f(s.dul[i] - s.ll[i]))
            )
            i += 1
        s.avgsw = f(f(s.cumsw / s.swpltd) * 100.0)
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
        s.fac[layer] = f(10.0 / f(s.bd[layer] * s.dlayr[layer]))
        s.sno3profilei = f(s.sno3profilei + f(s.no3left[layer] / s.fac[layer]))
        s.snh4profilei = f(s.snh4profilei + f(s.nh4left[layer] / s.fac[layer]))
        s.ah2oprofilei = f(
            s.ah2oprofilei + f(f(f(s.sw[layer] - s.ll[layer]) * s.dlayr[layer]) * 10.0)
        )
        s.h2oprofilei = f(s.h2oprofilei + f(f(s.sw[layer] * s.dlayr[layer]) * 10.0))
        if s.rlv[layer] > 0.0:
            s.ah2orootzonei = f(
                s.ah2orootzonei + f(f(f(s.sw[layer] - s.ll[layer]) * s.dlayr[layer]) * 10.0)
            )
            s.h2orootzonei = f(s.h2orootzonei + f(f(s.sw[layer] * s.dlayr[layer]) * 10.0))
            s.sno3rootzonei = f(s.sno3rootzonei + f(s.no3left[layer] / s.fac[layer]))
            s.snh4rootzonei = f(s.snh4rootzonei + f(s.nh4left[layer] / s.fac[layer]))


def _twenty_day_means(s: State) -> None:
    """Keep the running means of temperature, radiation and stress over the last 20 days."""
    tmean20s = 0.0
    srad20s = 0.0
    stress20s = 0.0
    s.tmeannum = f(s.tmeannum + 1.0)
    for i in range(20, 1, -1):
        s.tmeand[i] = s.tmeand[i - 1]
        tmean20s = f(tmean20s + s.tmeand[i])
        s.sradd[i] = s.sradd[i - 1]
        srad20s = f(srad20s + s.sradd[i])
        s.stress[i] = s.stress[i - 1]
        stress20s = f(stress20s + s.stress[i])
    s.tmeand[1] = s.tmean
    tmean20s = f(tmean20s + s.tmeand[1])
    s.sradd[1] = s.srad
    srad20s = f(srad20s + s.srad)
    s.stress[1] = min(s.wfg, s.nfg)
    stress20s = f(stress20s + s.stress[1])
    if s.tmeannum >= 20.0:
        if s.tmeannum == 20.0:
            s.tmean20p = f(tmean20s / 20.0)
        s.tmean20 = f(tmean20s / 20.0)
        s.srad20 = f(srad20s / 20.0)
        s.stress20 = f(stress20s / 20.0)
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
    green = f(s.pla - s.senla)
    if lnumsg > 0 and lnumsg > s.llife:
        # A leaf senesces over one phyllochron, but not more than what is left of it
        # (it may have been killed by cold already).
        old = lnumsg - s.llife
        plastmp = max(0.0, f(f(s.lap[old] * s.tt) / s.phint))
        plastmp = min(max(0.0, f(s.lap[old] - s.laps[old])), plastmp)
    else:
        plastmp = 0.0

    s.plas = 0.0
    if istage == 1:
        s.plas = plastmp  # Dependent on leaf longevity
    elif istage == 2:
        s.plas = min(plastmp, f(f(f(s.plasf[istage] * s.gpla[istage - 1]) * s.du) / s.pd[istage]))
    elif istage in (3, 4, 5):
        # Determine if N shortage triggers final senescence
        if s.iswnit != "N" and s.xstage > 5.0 and s.lcnf < s.nfsf:
            s.xstagefs = s.xstage
            s.gplasenf = max(0.0, green)
        if s.xstage > 5.0 and s.xstagefs > 0.0 and s.xstage < s.lsens:
            s.plas = f(f(s.gplasenf * f(s.xstage - s.xstagefs)) / f(s.lsene - s.xstagefs))
        elif s.xstage > s.lsens:
            if s.gplasens < 0.0:
                s.gplasens = max(0.0, green)
            # Leaf senescence ends at stage lsene.
            s.plas = f(f(s.gplasens * f(s.xstage - s.xstagep)) / f(s.lsene - s.lsens))
        else:
            s.plas = f(f(f(s.plasf[istage] * s.gpla[istage - 1]) * s.du) / s.pd[istage])
    elif istage == 6:
        s.plas = f(f(s.gplasens * f(s.xstage - s.xstagep)) / f(s.lsene - s.lsens))

    # Increased senescence if reserves fall too low: 3% of green leaf area per day
    if s.rscd < f(0.1) and istage >= 4 and s.pla > 0.0:
        s.plas = f(s.plas + max(0.0, f(f(0.03) * f(f(s.pla - s.plas) - s.senla))))

    # Overall check to restrict senescence to what is available
    s.plas = max(0.0, min(s.plas, green))


def _tillering(s: State) -> None:
    """Tiller production and tiller death."""
    if f(s.grolfp + s.grostp) > 0.0:
        s.tnumafac = min(1.0, f(f(s.grolf + s.grost) / f(s.grolfp + s.grostp)))
    else:
        s.tnumafac = 0.0
    if s.lnumsd >= s.ti1lf:
        if s.xstage < s.tilpe:
            # Fibonacci factors, flattened to 1.5 to match CSCRP
            if s.lnumsd < f(s.ti1lf + 3):
                s.tnumiff = 1.0
            elif s.lnumsd < f(s.ti1lf + 7):
                s.tnumiff = 1.5
            s.tnumg = f(f(f(s.tt / s.phint) * s.tnumiff) * min(s.wft, s.nft, s.lif1))
    else:
        s.tnumg = 0.0

    # tifac = tillering rate factor (multiplier)
    s.tnumg = f(s.tnumg * s.tifac)

    # Tiller death
    s.rtsw = 1.0
    s.tilwt = 0.0
    s.tilsw = f(f(s.g3 * s.cumdu) / s.pth[5])
    if s.tnum > 0.0:
        s.tilwt = f(f(f(f(s.lfwt + s.stwt) + s.rswt) + s.grwt) / s.tnum)
    if s.tilsw > 0.0:
        s.rtsw = f(s.tilwt / s.tilsw)
    if s.tilds <= s.xstage < s.tilde:
        # 20.0 changes thermal time to standard days.
        s.tnumd = max(
            0.0, f(f(f(f(s.tnum - 1.0) * f(1.0 - s.rtsw)) * f(s.tt / 20.0)) * f(s.tildf / 100.0))
        )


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
        s.cumdep = f(s.cumdep + s.dlayr[tip])

    # Water factor for root depth growth
    if s.iswwat != "N":
        s.wfrg = max(f(0.1), min(1.0, f(_relative_water(s, tip) / s.wfrgu)))
        if tip == 1:
            # Layer 2 is used if it is less stressed, because elongation is most likely at
            # the base of the layer.
            s.wfrg = max(s.wfrg, max(f(0.1), min(1.0, f(_relative_water(s, 2) / s.wfrgu))))
    else:
        s.wfrg = 1.0

    # Root depth growth
    s.rtdepg = 0.0
    if s.istage < 7:
        if s.rtwtg > 0.0:
            if s.cumtt < s.rdgth:
                s.rtdepg = f(f(s.tt / s.stday) * s.rdgs1)
            else:
                s.rtdepg = f(f(s.tt / s.stday) * s.rdgs2)
            # Add water content and hospitality factors
            if s.iswwat != "N":
                s.rtdepg = f(f(s.rtdepg * f(sqrt(max(f(0.3), s.shf[tip])))) * s.wfrg)
        elif s.dae < 20:
            # Handles planting on the surface, and allows root depth growth immediately
            # after emergence.
            s.rtdepg = f(f(s.tt / s.stday) * s.rdgs1)
    elif s.istage >= 9:  # Germination to emergence
        s.rtdepg = f(f(s.tt / s.stday) * s.rdgs1)

    # Root dry matter from seed if there is not enough assimilate
    needed = f(f(s.rldgr * s.rtdepg) / f(f(s.rlwr * 10000.0) * s.pltpop))
    if s.rtwtg < needed:
        s.rtwtgs = max(0.0, min(f(s.sdafr * s.seedrsav), f(needed - s.rtwtg)))
        if s.rtwtgs < f(1e-10):
            s.rtwtgs = 0.0
        s.seedrsav = f(s.seedrsav - s.rtwtgs)

    # Root dry matter distribution with depth
    layer = 0
    s.cumdep = 0.0
    rtdeptmp = f(s.rtdep + s.rtdepg)
    while s.cumdep <= rtdeptmp and layer < nlayr:
        layer += 1
        s.cumdep = f(s.cumdep + s.dlayr[layer])
        if s.iswnit != "N" and s.ncrg > 0.0:
            s.nfrg = min(1.0, max(f(0.1), f(f(s.no3left[layer] + s.nh4left[layer]) / s.ncrg)))
        else:
            s.nfrg = 1.0
        s.rldf[layer] = f(f(min(s.wfrg, s.nfrg) * s.shf[layer]) * s.dlayr[layer])

    # Distribution factor adjusted for root tip layer
    if layer > 0:
        s.rldf[layer] = f(s.rldf[layer] * f(1.0 - f(f(s.cumdep - rtdeptmp) / s.dlayr[layer])))
    s.l1 = layer

    # Added one by one, as in the Fortran: sum() compensates the rounding of the additions
    # from Python 3.12 on, and the result would depend on the version of Python.
    trldf = 0.0
    for i in range(1, s.l1 + 1):
        trldf = f(trldf + s.rldf[i])
    if trldf > f(1e-08) and (f(s.rtwtg + s.rtwtgs)) > f(1e-10):
        for i in range(1, s.l1 + 1):
            s.rtwtgl[i] = f(f(s.rldf[i] / trldf) * f(s.rtwtg + s.rtwtgs))

    # Root senescence (with a temperature effect)
    s.rtwts = 0.0
    for i in range(1, s.l1 + 1):
        s.rtwtsl[i] = f(f(f(f(s.rtwtl[i] * s.rsen) / 100.0) * s.tt) / s.stday)
        s.rtwts = f(s.rtwts + s.rtwtsl[i])
        s.rtnsl[i] = min(f(s.rtwtsl[i] * s.rmnc), f(s.rtwtsl[i] * s.ranc))


def _relative_water(s: State, layer: int) -> float:
    return f(f(s.sw[layer] - s.ll[layer]) / f(s.dul[layer] - s.ll[layer]))


def _cold_damage(s: State) -> None:
    """Leaf area, tillers and plants lost to cold."""
    if s.istage > 7:
        return
    tmean = f(f(s.tmin + s.tmax) / 2.0)
    green = f(s.pla - s.senla)
    s.tnumloss = 0.0
    s.pltloss = 0.0
    ckcold = 0.0
    if tmean < s.tklf:
        ckcold = f(f(s.tklf - tmean) * f(0.2))  # 20% loss for every degree below tklf
    s.plasc = max(0.0, min(f(ckcold * green), f(green - f(s.tnum * f(0.035)))))

    # Tiller and plant death
    if s.tkill > tmean:
        if s.tnum >= 1.0:
            s.tnumloss = f(
                s.tnum * f(1.0 - f(f(0.9) - f(f(0.02) * f(abs(f(tmean - s.tkill)) ** 2))))
            )
        if f(s.tnum - s.tnumloss) < 1.0:
            s.pltloss = f(s.pltpop * f(1.0 - f(f(0.95) - f(f(0.02) * f(f(tmean - s.tkill) ** 2)))))
            if s.istage >= 4:
                s.pltloss = 0.0
            if f(s.pltpop - s.pltloss) < f(f(0.05) * s.pltpopp):
                # At least 95% killed by cold
                s.cflfail = "Y"
                s.pltloss = min(s.pltpop, s.pltloss)
                if s.istage >= 4:
                    s.pltloss = 0.0


def _senescence_weights(s: State) -> None:
    """Dry matter and N that leave the leaves and the stem through senescence."""
    green = f(s.pla - s.senla)

    # Senescent leaf. N loss has a big effect if N is low.
    s.lsennf = 0.0
    if s.lanc > 0.0:
        s.lsennf = f(1.0 - f(f(s.lanc - s.lmnc) / s.lanc))
    s.plass = 0.0
    s.plast = 0.0
    s.senlfg = 0.0
    s.senlfgrs = 0.0
    s.senrs = 0.0
    s.sennlfg = 0.0
    s.sennlfgrs = 0.0
    # Some leaf area is lost when tillers die.
    if s.tnumd > 0.0:
        s.plast = f(f(s.tnumd * f(green / s.tnum)) * s.lalossf)
    if s.iswwat != "N" and green > 0.0 and s.wupr < s.wfsu:
        s.plass = max(0.0, min(f(green - s.plas), f(green * s.llosw)))
    if s.iswnit != "N" and green > 0.0 and s.lanc < s.lcncsen:
        # Low N accelerated senescence
        s.plass = f(s.plass + max(0.0, min(f(green - s.plas), f(green * s.llosn))))
    if green > 0.0:
        if s.plasc > 0.0:
            # Cold kill
            s.senlfg = min(s.lfwt, f(f(s.lfwt * s.plasc) / green))
            s.senrs = min(s.rswt, f(f(s.rswt * s.plasc) / green))
        else:
            # Normal senescence
            fraction = f(f(s.plas + s.plass) / green)
            s.senlfg = min(f(s.lfwt * s.lwlos), max(0.0, f(f(s.lfwt * fraction) * s.lwlos)))
            s.senlfgrs = min(
                f(s.lfwt * f(1.0 - s.lwlos)), max(0.0, f(f(s.lfwt * fraction) * f(1.0 - s.lwlos)))
            )
        lost = f(f(s.senlfg + s.senlfgrs) * s.lanc)
        s.sennlfg = min(f(f(s.leafn - s.grainngl) * s.lsennf), f(lost * s.lsennf))
        s.sennlfgrs = min(
            f(f(s.leafn - s.grainngl) * f(1.0 - s.lsennf)), f(lost * f(1.0 - s.lsennf))
        )
        if f(f(s.sennlfg + s.sennlfgrs) - s.leafn) > f(1e-08):
            # Adjusted N removal from leaves
            s.sennlfgrs = f(s.leafn - s.sennlfg)
            if s.sennlfgrs < 0.0:
                s.sennlfg = f(s.sennlfg - abs(s.sennlfgrs))
                s.sennlfgrs = 0.0
                s.sennlfg = max(s.sennlfg, 0.0)

    # Senescent stem
    s.senstg = 0.0
    s.sennstg = 0.0
    s.sennstgrs = 0.0
    s.ssenf = 0.0
    if s.ssstg < s.xstage < 6.0:
        s.senstg = max(0.0, f(f(s.stwt * f(s.ssen / 100.0)) * f(s.tt / s.stday)))
        if s.sanc > 0.0:
            s.ssenf = f(1.0 - f(f(s.sanc - s.smnc) / s.sanc))
        s.sennstg = f(f(s.senstg * s.sanc) * s.ssenf)
        s.sennstgrs = f(f(s.senstg * s.sanc) * f(1.0 - s.ssenf))
        if f(s.sennstg + s.sennstgrs) > s.stemn:
            s.sennstg = f(s.stemn - s.sennstgrs)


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
        s.trlv = f(s.trlv + s.rlv[layer])
        s.fac[layer] = f(10.0 / f(s.bd[layer] * s.dlayr[layer]))
        s.sno3[layer] = f(s.no3left[layer] / s.fac[layer])
        s.snh4[layer] = f(s.nh4left[layer] / s.fac[layer])
        s.sno3profile = f(s.sno3profile + s.sno3[layer])
        s.snh4profile = f(s.snh4profile + s.snh4[layer])
        if s.rlv[layer] > 0.0:
            s.sno3rootzone = f(s.sno3rootzone + s.sno3[layer])
            s.snh4rootzone = f(s.snh4rootzone + s.snh4[layer])

    # Grain N uptake
    nsink = 0.0
    if s.grnum > 0.0 and s.xstage < 6.0:
        nsink = min(
            f(s.grogrpa * f(s.grnmx / 100.0)),
            f(
                f(f(f(f(f(s.lagstage * s.tfgn) * s.grnum) * s.g2) * s.du) * f(0.001))
                * f(s.grns / 100.0)
            ),
        )

    # N uptake factor after maturity
    if 6.0 < s.xstage < 7.0:
        nufacm = max(0.0, f(1.0 - f(f(s.xstage - 6.0) / f(6.5 - 6.0))))
    else:
        nufacm = 1.0

    lndem = f(
        nufacm
        * f(
            f(f(f(s.lfwt - s.senlfg) - s.senlfgrs) * max(0.0, f(s.ntupf * f(s.lcnc - s.lanc))))
            + f(s.grolf * s.lcnc)
        )
    )
    sndem = f(
        nufacm
        * f(
            f(f(s.stwt - s.senstg) * max(0.0, f(s.ntupf * f(s.scnc - s.sanc))))
            + f(max(0.0, s.grost) * s.scnc)
        )
    )
    rndem = f(
        nufacm
        * f(
            f(f(s.rtwt - s.rtwts) * max(0.0, f(s.ntupf * f(s.rcnc - s.ranc))))
            + f(f(s.rtwtg + s.rtwtgs) * s.rcnc)
        )
    )

    # Reserve N use
    s.rsnuseg = 0.0
    if nsink > 0.0:
        s.rsnuseg = max(0.0, min(nsink, s.rsn))
    rsnv = f(s.rsn - s.rsnuseg)
    if f(f(lndem + sndem) + rndem) > 0.0 and rsnv > 0.0:
        if f(f(lndem + sndem) + rndem) < rsnv:
            s.rsnuset = f(lndem + sndem)
            s.rsnuser = rndem
            s.tndem = 0.0
            rndem = 0.0
        else:
            s.rsnuset = f(f(rsnv * f(lndem + sndem)) / f(f(lndem + sndem) + rndem))
            s.rsnuser = f(f(rsnv * rndem) / f(f(lndem + sndem) + rndem))
            s.tndem = f(f(lndem + sndem) - s.rsnuset)
            rndem = f(rndem - s.rsnuser)
        if s.rsnuset < f(1e-20):
            s.rsnuset = 0.0
        if s.rsnuser < f(1e-20):
            s.rsnuser = 0.0
    else:
        s.tndem = f(lndem + sndem)

    # Seed N use (basic): a little seed use regardless of the deficit after uptake
    seedntb = 0.0
    seednrb = 0.0
    if s.xstage < 4 or s.xstage > 6:
        if s.rtwt <= 0.0:
            seedntb = min(s.tndem, f(s.seedn * f(0.2)))
            seednrb = min(rndem, f(s.seedn * f(0.2)))
        else:
            # Some use of seed (0.2 of the need) even if it may not be needed
            seedntb = max(0.0, min(f(f(0.2) * s.tndem), f(s.seedn * f(0.2))))
            seednrb = max(0.0, min(f(f(0.2) * rndem), f(s.seedn * f(0.2))))
    grain_from_soil = f(nsink - s.rsnuseg)
    if grain_from_soil > 0.0:
        tndemsoil = f(f(s.tndem - seedntb) + grain_from_soil)
    else:
        tndemsoil = f(s.tndem - seedntb)
    rndemsoil = f(rndem - seednrb)

    s.ndemsoil = f(tndemsoil + rndemsoil)
    s.andem = f(f(s.ndemsoil * s.pltpop) * 10.0)
    s.trnu = 0.0
    if nlayr >= NL:
        # CER_Growth:1298 sets RNO3U(L) to zero with the L that the loop over the layers left.
        raise ValueError(
            f"a soil of {nlayr} layers: DSSAT-CSM stops (RNO3U({nlayr + 1}) exceeds the upper "
            f"bound {NL} in CER_Growth.for:1298)"
        )
    # Potential N uptake in the soil layers with roots
    for layer in range(1, nlayr + 1):
        if s.rlv[layer] > f(1e-06):
            fnh4 = f(1.0 - exp(f(-f(0.08) * s.nh4left[layer])))
            fno3 = f(1.0 - exp(f(-f(0.08) * s.no3left[layer])))
            # The following limits are those in NUPTAK.
            if fno3 < f(0.04):
                fno3 = 0.0
            fno3 = min(fno3, 1.0)
            if fnh4 < f(0.04):
                fnh4 = 0.0
            fnh4 = min(fnh4, 1.0)
            smdfr = max(0.0, _relative_water(s, layer))
            if s.sw[layer] > s.dul[layer]:
                smdfr = 1.0  # The wet soil effect is not implemented.
            # rlv = root length density (cm/cm3); smdfr = relative drought factor;
            # rtno3, rtnh4 = N uptake per root length (mg N/cm); rno3u, rnh4u in kg N/ha.
            rfac = f(f(f(f(s.rlv[layer] * smdfr) * smdfr) * s.dlayr[layer]) * 100.0)
            s.rno3u[layer] = max(0.0, f(f(rfac * fno3) * s.rtno3))
            s.rnh4u[layer] = max(0.0, f(f(rfac * fnh4) * s.rtnh4))
            s.trnu = f(f(s.trnu + s.rno3u[layer]) + s.rnh4u[layer])

    # Ratio to indicate N supply, for output
    if s.andem > 0:
        s.nupr = f(s.trnu / s.andem)
    else:
        s.nupr = 0.0 if s.trnu <= 0 else 10.0
    # Factor to reduce N uptake to the level of demand
    if s.trnu > 0.0:
        s.nuf = min(1.0, f(s.andem / s.trnu))
    # Actual N uptake by the roots of each layer, based on demand (kg/ha)
    for layer in range(1, min(s.l1, nlayr) + 1):
        xmin = f(s.no3mn / s.fac[layer])
        s.uno3alg[layer] = max(0.0, min(f(s.rno3u[layer] * s.nuf), f(s.sno3[layer] - xmin)))
        xmin = f(s.nh4mn / s.fac[layer]) if s.fac[layer] > 0.0 else 0.0
        s.unh4alg[layer] = max(0.0, min(f(s.rnh4u[layer] * s.nuf), f(s.snh4[layer] - xmin)))
        s.nuag = f(f(s.nuag + s.uno3alg[layer]) + s.unh4alg[layer])

    s.nupd = f(s.nuag / f(s.pltpop * 10.0))

    # Change in above and below ground N
    if s.ndemsoil <= 0.0 or s.nupd <= 0.0:
        s.dtopn = f(0.0 + s.rsnuset)
        s.drootn = f(0.0 + s.rsnuser)
    else:
        s.dtopn = f(f(f(tndemsoil / s.ndemsoil) * s.nupd) + s.rsnuset)
        s.drootn = f(f(f(rndemsoil / s.ndemsoil) * s.nupd) + s.rsnuser)

    # Make sure that roots do not fall below the minimum
    if f(f(s.rtwtg + s.rtwtgs) * s.rmnc) > s.drootn:
        drootna = min(s.dtopn, f(f(f(s.rtwtg + s.rtwtgs) * s.rmnc) - s.drootn))
        s.drootn = f(s.drootn + drootna)
        s.dtopn = f(s.dtopn - drootna)

    # Use N allotted to tops and roots for grain if filling
    if grain_from_soil > 0.0:
        if grain_from_soil >= f(s.dtopn + s.drootn):
            s.grainng = f(s.dtopn + s.drootn)
            s.dstovn = 0.0
            s.drootn = 0.0
        else:
            s.grainng = grain_from_soil
            left = f(f(s.dtopn + s.drootn) - grain_from_soil)
            if f(s.tndem + rndem) > f(1e-06):
                s.dstovn = f(f(s.tndem / f(s.tndem + rndem)) * left)
                s.drootn = f(f(rndem / f(s.tndem + rndem)) * left)
            else:
                s.dstovn = 0.0
                s.drootn = 0.0
    else:
        s.dstovn = s.dtopn

    # Use additional seed N if not sufficient so far
    if s.xstage < 4 or s.xstage > 6:
        seednta = max(0.0, min(f(f(s.seedn - seedntb) - seednrb), f(tndemsoil - s.dstovn)))
        seednra = max(
            0.0, min(f(f(f(s.seedn - seedntb) - seednta) - seednrb), f(rndemsoil - s.drootn))
        )
        s.seednt = f(seedntb + seednta)
        s.seednr = f(seednrb + seednra)

    # Move N to grain from roots and tops if necessary
    if grain_from_soil > 0.0 and grain_from_soil > s.grainng:
        npoolr = max(0.0, f(f(s.xnfs / 100.0) * f(s.rtwt * f(s.ranc - s.rmnc))))
        s.grainngr = min(npoolr, f(grain_from_soil - s.grainng))
        if grain_from_soil > f(s.grainng + s.grainngr):
            # N use limit
            if 5.0 <= s.xstage <= 6.0:
                s.nuselim = min(1.0, f(s.du / f(f(6.0 - s.xstage) * s.pd[5])))
            elif 4.0 <= s.xstage <= 5.0:
                s.nuselim = f(s.du / f(f(f(5.0 - s.xstage) * s.pd[4]) + s.pd[5]))
            nusefac = max(s.nuselim, f(s.xnfs / 100.0))
            npooll = max(
                0.0, f(nusefac * f(f(f(s.lfwt - s.senlfg) - s.senlfgrs) * f(s.lanc - s.lmnc)))
            )
            npoolst = max(0.0, f(nusefac * f(f(s.stwt - s.senstg) * f(s.sanc - s.smnc))))
            s.grainngv = min(f(npooll + npoolst), f(f(grain_from_soil - s.grainng) - s.grainngr))

    # Split tops aspects into leaf and stem aspects
    if f(lndem + sndem) > 0.0:
        s.dleafn = f(f(s.dstovn * lndem) / f(lndem + sndem))
        s.dstemn = f(f(s.dstovn * sndem) / f(lndem + sndem))
    else:
        s.dleafn = 0.0
        s.dstemn = 0.0
    if f(npooll + npoolst) > 0.0:
        s.grainngl = f(f(s.grainngv * npooll) / f(npooll + npoolst))
        s.grainngs = f(f(s.grainngv * npoolst) / f(npooll + npoolst))
    else:
        s.grainngl = 0.0
        s.grainngs = 0.0


def _senescence_to_soil(s: State) -> None:
    """Senesced material added today to the soil surface (index 0) and to each layer, kg/ha.

    This is what the soil organic matter module receives from the crop.
    """
    # CER_Growth sets the surface senescence to zero at its end, and CSCER computes it again
    # before the end of the green leaf area (LRETS). Its lignin is not zeroed: CER_Growth sets
    # a local array of the same name, and CSCER's (CSCERES_Interface's SENLIG, kept with SAVE)
    # keeps the value of the last day before LRETS, which goes to the harvest residue.
    s.senwalg[0] = 0.0
    s.sennalg[0] = 0.0
    s.sencalg[0] = 0.0
    if s.xstage < s.lrets:
        s.senwalg[0] = f(f(f(s.senlfg + s.senstg) * s.pltpop) * 10.0)
        s.sennalg[0] = f(f(f(s.sennlfg + s.sennstg) * s.pltpop) * 10.0)
        s.sencalg[0] = f(f(f(f(s.senlfg + s.senstg) * f(0.4)) * s.pltpop) * 10.0)
        s.senlgalg[0] = f(
            f(f(f(f(s.senlfg * s.lligp) / 100) + f(f(s.senstg * s.sligp) / 100)) * s.pltpop) * 10.0
        )
    # Root senescence
    for layer in range(1, s.nlayr + 1):
        s.senwalg[layer] = f(f(s.rtwtsl[layer] * s.pltpop) * 10.0)
        s.sennalg[layer] = f(f(s.rtnsl[layer] * s.pltpop) * 10.0)
        s.sencalg[layer] = f(s.senwalg[layer] * f(0.4))
        s.senlgalg[layer] = f(f(s.senwalg[layer] * s.rligp) / 100.0)
