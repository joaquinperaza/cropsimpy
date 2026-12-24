"""Rate calculations in the statement order of Plant/CROPSIM/CRP_Growth.for."""

from math import sqrt

from cropsimpy.core.fortran import f_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import exp, powf
from cropsimpy.crops.csuts import tfac4, yvalxy

from .physics import csidlayr, csvpsat, csyval, evapo, root_water


def daylength_power(hours, exponent):
    """Return ``(PPTHR-DAYLT)**PPEXP``, the hours below the threshold to the exponent of the species.

    PPEXP is a variable (2.0 in the species files): the program calls ``powf``, whose square
    is not always the rounded product. A day longer than the threshold gives a negative
    number, which ``powf`` raises to a whole exponent as its absolute value, with its sign
    if the exponent is odd; with any other exponent the result is not a number, and
    DSSAT-CSM stops (floating-point exception).
    """
    if hours >= 0.0:
        return powf(hours, exponent)
    if exponent != int(exponent):
        raise FloatingPointError(
            "CSCRP: a day longer than the photoperiod threshold (PPTHR) with an exponent "
            "(PPEXP) that is not a whole number. DSSAT-CSM stops here with a floating-point "
            "exception"
        )
    value = powf(-hours, exponent)
    return -value if int(exponent) % 2 else value


def growth(s):
    """Update development, growth, senescence and nutrient demand for one day."""
    if s.yeardoy >= s.plyeardoy:
        s.dap = s.dap + 1
        if s.eyeardoy > 0:
            s.dae = s.dae + 1
    else:
        s.dap = 0
    s.earlyn = -1.0
    s.earlyw = -1.0
    if s.lnum <= s.earlyn:
        s.iswnitearly = "N"
    else:
        s.iswnitearly = "Y"
    if s.lnum <= s.earlyw:
        s.iswwatearly = "N"
    else:
        s.iswwatearly = "Y"
    s.yeardoy = s.year * 1000 + s.doy
    s.tmean = f(f(s.tmax + s.tmin) / 2.0)
    if s.snow <= 0.0:
        s.tmeansurf = s.tmean
    else:
        s.tmeansurf = 0.0
    s.co2air = f(
        f(f(f(f(1000000000000.0) * s.co2) * f(1e-06)) * 44.0)
        / f(f(f(8.314) * 10000000.0) * f(f(f(s.tmax + s.tmin) * 0.5) + 273.0))
    )
    if s.fileiot == "DS4" and (s.iplti == "A" or s.iplti == "F" or s.rnmode in "FQNY"):
        s.plyeardoyt = s.yearpltcsm
    if s.plyeardoy > 9000000:
        if s.plyeardoyt > 0 and s.plyeardoyt < 9000000:
            if s.yeardoy == s.plyeardoyt:
                s.plyeardoy = s.yeardoy
                s.plyear = s.year
        else:
            if s.fileiot != "DS4":
                if s.yeardoy >= s.pwdinf and s.yeardoy <= s.pwdinl:
                    s.i = 1
                    s.tsdep = 0.0
                    s.xdep = 0.0
                    while s.xdep < 10.0:
                        s.xdep = f(s.xdep + s.dlayr[s.i])
                        s.tsdep = s.st[s.i]
                        s.i = s.i + 1
                    s.i = 1
                    s.avgsw = 0.0
                    s.cumsw = 0.0
                    s.xdep = 0.0
                    while s.xdep < s.swpltd:
                        s.xdepl = s.xdep
                        s.xdep = f(s.xdep + s.dlayr[s.i])
                        if s.dlayr[s.i] <= 0.0:
                            s.xdep = s.swpltd
                            continue
                        s.dtry = min(s.dlayr[s.i], f(s.swpltd - s.xdepl))
                        s.cumsw = f(
                            s.cumsw
                            + f(
                                f(s.dtry * max(f(s.sw[s.i] - s.ll[s.i]), 0.0))
                                / f(s.dul[s.i] - s.ll[s.i])
                            )
                        )
                        s.i = s.i + 1
                    s.avgsw = f(f(s.cumsw / s.swpltd) * 100.0)
                    if (s.tsdep >= s.pttn and s.tsdep <= s.ptx) and (
                        s.avgsw >= s.swpltl and s.avgsw <= s.swplth
                    ):
                        s.plyeardoy = s.yeardoy
                        s.plyear = s.year
                else:
                    if s.yeardoy > s.pwdinl:
                        s.cflfail = "Y"
                        s.stgyeardoy[12] = s.yeardoy
                        s.stgyeardoy[11] = s.yeardoy
                        warning("CSCRP", ["Automatic planting failure "])
    if s.yeardoy == s.plyeardoy:
        s.soilni = 0.0
        s.isoilh2o = 0.0
        for i_index in range(1, s.nlayr + 1):
            s.i = i_index
            s.soilni = f(
                f(s.soilni + f(s.no3left[s.i] / f(10.0 / f(s.bd[s.i] * s.dlayr[s.i]))))
                + f(s.nh4left[s.i] / f(10.0 / f(s.bd[s.i] * s.dlayr[s.i])))
            )
            s.isoilh2o = f(s.isoilh2o + f(s.sw[s.i] * s.dlayr[s.i]))
        if s.pltpope > 0:
            s.pltpop = s.pltpope
        else:
            s.pltpop = s.pltpopp
        if s.plph > 0.0:
            s.tnum = s.plph
            s.tnuml[1] = s.tnum
        else:
            s.tnum = 1.0
    if s.yeardoy > s.plyeardoy:
        if s.plyear <= 0:
            s.plyear = s.year
        if s.crop == "MZ" or s.crop == "ML" or s.crop == "SG":
            s.rb = 10.0
            s.rlf = f(
                f(
                    1.0
                    / f(f(f(0.0328) - f(f(5.49e-05) * 330.0)) + f(f(2.96e-08) * f(330.0 * 330.0)))
                )
                + s.rb
            )
            s.rlfc = f(
                f(
                    1.0
                    / f(f(f(0.0328) - f(f(5.49e-05) * s.co2)) + f(f(2.96e-08) * f(s.co2 * s.co2)))
                )
                + s.rb
            )
        else:
            s.rlf = f(f(f(9.72) + f(f(0.0757) * 330.0)) + 10.0)
            s.rlfc = f(f(f(9.72) + f(f(0.0757) * s.co2)) + 10.0)
        if s.fileiot == "DS4" and s.idetg != "N" or s.fileiot != "DS4":
            if s.iswwat != "N":
                s.eopen, s.eompen, s.eopt, s.eoebud, s.tcan = evapo(s, f(s.rcrop * 0.0), "M")
                s.eopenc = f(s.eopenc + s.eopen)
                s.eoptc = f(s.eoptc + s.eopt)
                s.eompenc = f(s.eompenc + s.eompen)
                s.eoebudc = f(s.eoebudc + s.eoebud)
                s.eopen, s.eompcrp, s.eopt, s.eoebudcrp, s.tcan = evapo(s, s.rcrop, "M")
                s.eompcrpc = f(s.eompcrpc + s.eompcrp)
                s.eoebudcrpc = f(s.eoebudcrpc + s.eoebudcrp)
                if s.rlf > 0.0:
                    s.eopen, s.eompcrpco2, s.eopt, s.eoebudcrpco2, s.tcan = evapo(
                        s, f(f(s.rcrop * s.rlfc) / s.rlf), "M"
                    )
                s.eompcrpco2c = f(s.eompcrpco2c + s.eompcrpco2)
                s.eoebudcrpco2c = f(s.eoebudcrpco2c + s.eoebudcrpco2)
                s.epsratio = 1.0
                if s.eompen > 0.0:
                    s.epsratio = f(s.eompcrpco2 / s.eompen)
                s.tratio = 1.0
                if s.eompcrp > 0.0:
                    s.tratio = f(s.eompcrpco2 / s.eompcrp)
            if s.fileiot[:2] != "DS":
                s.eop = max(
                    0.0,
                    f(f(f(s.eo / s.eompen) * s.eompcrpco2) * f(1.0 - f(exp(f(-s.lai * s.kep))))),
                )
                root_water(s)
            if s.rlf > 0.0 and s.wfp <= 1.0 and (s.wfp > 0.0):
                s.eopen, s.eompcrpco2h2o, s.eopt, s.eoebudcrpco2h2o, s.tcan = evapo(
                    s, f(f(f(s.rcrop * s.rlfc) / s.rlf) * f(1.0 + f(1.0 - s.wfp))), "M"
                )
            s.eompcrpco2h2oc = f(s.eompcrpco2h2oc + s.eompcrpco2h2o)
            s.eoebudcrpco2h2oc = f(s.eoebudcrpco2h2oc + s.eoebudcrpco2h2o)
            s.tvr1 = f(f(s.trwu * 10.0) + s.es)
            # With the task 'C' EVAPO works out the energy budget and the canopy temperature
            # only: EOPEN, EOMP and EOPT, which are TVR1 to TVR3 in this call, keep their
            # values. TVR1 is then the evapotranspiration of the day, which the overflow of
            # the reserves to the roots reads as a concentration when the crop has no tops
            *_, s.tvr4, s.tcan = evapo(
                s, f(f(f(s.rcrop * s.rlfc) / s.rlf) * f(1.0 + f(1.0 - s.wfp))), "C"
            )
        if s.eo > 0.0:
            s.eoc = f(s.eoc + s.eo)
        s.tdifsum = f(s.tdifsum + f(s.tcan - s.tmean))
        s.tdifnum = f(s.tdifnum + 1)
        s.tdifav = f(s.tdifsum / s.tdifnum)
        s.tfd, s.tt = tfac4(s.trdv1, s.tmean)
        s.tfdnext, s.ttnext = tfac4(s.trdv2, s.tmean)
        if s.rstage >= 2.0 and s.rstage < 3.0:
            s.tfd, s.tt = tfac4(s.trdv2, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv3, s.tmean)
        elif s.rstage >= 3.0 and s.rstage < 4.0:
            s.tfd, s.tt = tfac4(s.trdv3, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv4, s.tmean)
        elif s.rstage >= 4.0 and s.rstage < 5.0:
            s.tfd, s.tt = tfac4(s.trdv4, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv5, s.tmean)
        elif s.rstage >= 5.0 and s.rstage < 6.0:
            s.tfd, s.tt = tfac4(s.trdv5, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv6, s.tmean)
        elif s.rstage >= 6.0 and s.rstage < 7.0:
            s.tfd, s.tt = tfac4(s.trdv6, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv7, s.tmean)
        elif s.rstage >= 7.0 and s.rstage < 8.0:
            s.tfd, s.tt = tfac4(s.trdv7, s.tmean)
            s.tfdnext, s.ttnext = tfac4(s.trdv8, s.tmean)
        elif s.rstage >= 8.0:
            s.tfd, s.tt = tfac4(s.trdv8, s.tmean)
        if s.trgem[3] > 0.0:
            s.tfgem, s.ttgem = tfac4(s.trgem, s.tmean)
        else:
            s.ttgem = s.tt
        s.tflflife, s.ttlflife = tfac4(s.trdv1, s.tmean)
        for l_index in range(1, s.nlayr + 1):
            s.l = l_index
            s.swp[s.l] = min(1.0, max(0.0, f(f(s.sw[s.l] - s.ll[s.l]) / f(s.dul[s.l] - s.ll[s.l]))))
        s.wfge = 1.0
        if s.iswwat != "N" and s.gestage < 1.0:
            if s.lseed < 0:
                s.lseed = csidlayr(s.nlayr, s.dlayr, s.sdepth)
            if s.lseed > 1:
                s.swpsd = s.swp[s.lseed]
            else:
                s.swp[0] = min(1.0, max(0.0, f(s.swp[1] - f(0.5 * f(s.swp[2] - s.swp[1])))))
                s.swpsd = f(s.swp[0] + f(f(s.sdepth / s.dlayr[1]) * f(s.swp[2] - s.swp[0])))
            if s.wfgeu > 0.0:
                s.wfge = max(0.0, min(1.0, f(s.swpsd / s.wfgeu)))
        if s.iswwatcrop == "E":
            s.wfge = 1.0
        if f(s.geucum + f(s.ttgem * s.wfge)) >= s.pegd:
            if s.geucum < s.pegd and f(s.geucum + f(s.ttgem * s.wfge)) < s.pegd:
                s.germfr = 0.0
            elif s.geucum <= s.pegd and f(s.geucum + f(s.ttgem * s.wfge)) >= s.pegd:
                s.germfr = f(1.0 - f(f(s.pegd - s.geucum) / f(s.ttgem * s.wfge)))
                s.stgyeardoy[1] = s.yeardoy
            elif s.geucum > s.pegd:
                s.germfr = 1.0
            if s.geucum < f(s.pegd + f(s.pemrg * s.sdepthu)) and f(
                s.geucum + f(s.ttgem * s.wfge)
            ) <= f(s.pegd + f(s.pemrg * s.sdepthu)):
                s.emrgfr = 0.0
            elif s.geucum <= f(s.pegd + f(s.pemrg * s.sdepthu)) and f(
                s.geucum + f(s.ttgem * s.wfge)
            ) > f(s.pegd + f(s.pemrg * s.sdepthu)):
                s.emrgfr = f(
                    1.0 - f(f(f(s.pegd + f(s.pemrg * s.sdepthu)) - s.geucum) / f(s.ttgem * s.wfge))
                )
            elif s.geucum > f(s.pegd + f(s.pemrg * s.sdepthu)):
                s.emrgfr = 1.0
            s.tfv, s.ttout = tfac4(s.trvrn, s.tmeansurf)
            s.vdlos = 0.0
            if s.rstage < 2.0 and s.cumvd < f(s.vreq * s.vloss) and s.tmean >= s.vlost:
                s.vdlos = f(s.vlosf * s.cumvd)
            s.tfh, s.ttout = tfac4(s.trcoh, s.tmeansurf)
            s.hardilos = 0.0
            if s.tmean >= s.hlost:
                s.hardilos = f(s.hlosf * s.hardays)
            s.df = 1.0
            s.dfnext = 1.0
            if s.rstage <= 0.0:
                s.rstagetmp = 1.0
            else:
                s.rstagetmp = s.rstage
            if s.ppsen == "SL":
                s.df = f(1.0 - f(f(s.pps[int(s.rstagetmp)] / 1000.0) * f(s.ppthr - s.daylt)))
                if s.rstagetmp < float(s.mstg):
                    s.dfnext = f(
                        1.0 - f(f(s.pps[int(f(s.rstagetmp + 1))] / 1000.0) * f(s.ppthr - s.daylt))
                    )
                else:
                    s.dfnext = s.df
            elif s.ppsen == "LQ":
                s.df = max(
                    0.0,
                    min(
                        1.0,
                        f(
                            1.0
                            - f(
                                f(s.pps[int(s.rstagetmp)] / 10000.0)
                                * daylength_power(f(s.ppthr - s.daylt), s.ppexp)
                            )
                        ),
                    ),
                )
                if s.rstagetmp < 10:
                    s.dfnext = max(
                        0.0,
                        min(
                            1.0,
                            f(
                                1.0
                                - f(
                                    f(s.pps[int(f(s.rstagetmp + 1))] / 10000.0)
                                    * daylength_power(f(s.ppthr - s.daylt), s.ppexp)
                                )
                            ),
                        ),
                    )
                s.tfdf = max(0.0, f(1.0 - max(0.0, f(f(s.tmean - 10.0) / 10.0))))
                s.tfdf = 1.0
                s.df = f(s.df + f(f(1.0 - s.df) * f(1.0 - s.tfdf)))
                s.dfnext = f(s.dfnext + f(f(1.0 - s.dfnext) * f(1.0 - s.tfdf)))
            if s.emrgfr >= 1.0:
                s.dfout = s.df
            else:
                s.dfout = s.ppfpe
            s.du = 0.0
            s.duphase = 0.0
            s.dupnext = 0.0
            if s.rstagetmp < 10:
                s.duneed = f(s.pstart[int(f(s.rstagetmp + 1))] - s.cumdu)
                if s.duneed >= f(
                    f(s.tt * s.vf) * f(f(s.ppfpe * f(s.germfr - s.emrgfr)) + f(s.df * s.emrgfr))
                ):
                    s.duphase = f(
                        f(s.tt * s.vf) * f(f(s.ppfpe * f(s.germfr - s.emrgfr)) + f(s.df * s.emrgfr))
                    )
                    s.timeneed = 1.0
                    s.dupnext = 0.0
                else:
                    s.duphase = s.duneed
                    s.timeneed = f(
                        s.duneed
                        / f(
                            f(s.tt * s.vf)
                            * f(f(s.ppfpe * f(s.germfr - s.emrgfr)) + f(s.df * s.emrgfr))
                        )
                    )
                    s.dupnext = f(f(f(s.ttnext * f(1.0 - s.timeneed)) * s.vfnext) * s.dfnext)
            s.du = f(s.duphase + s.dupnext)
            if s.cumdu < s.lgphasedu[2]:
                if s.du > 0.0:
                    s.lfendfr = max(0.0, min(1.0, f(f(s.lgphasedu[2] - s.cumdu) / s.du)))
                else:
                    s.lfendfr = 1.0
                if f(s.cumdu + s.du) < s.pstart[s.tsstg]:
                    s.dulf = f(f(s.tt * s.emrgfr) * s.lfendfr)
                else:
                    if s.cumdu < s.pstart[s.tsstg]:
                        s.dulf = f(f(f(f(s.tt * s.timeneed) + s.dupnext) * s.emrgfr) * s.lfendfr)
                        s.lnumts = f(
                            s.lnum + f(f(f(f(s.tt * s.timeneed) * s.emrgfr) * s.lfendfr) / s.phint)
                        )
                        s.fln = f(s.lnumts + f(f(s.pd[2] + s.pd[3]) / s.phint))
                        s.flnaitken = f(s.lnumts + f(f(2.8) + f(f(0.1) * s.lnumts)))
                        if s.cflphaseadj == "Y":
                            s.fln = s.flnaitken
                            if s.phintl[2] > 0.0 and f(s.fln + 1.0) <= s.phintl[2]:
                                s.pdadj = f(f(f(s.fln - s.lnumts) * s.phints) * s.phintf[2])
                            elif s.phintl[2] > 0.0 and f(s.fln + 1.0) > s.phintl[2]:
                                if s.lnum >= s.phintl[2]:
                                    s.pdadj = f(f(f(s.fln - s.lnumts) * s.phints) * s.phintf[3])
                                else:
                                    s.pdadj = f(
                                        f(f(f(s.fln - s.phintl[2]) * s.phints) * s.phintf[3])
                                        + f(f(f(s.phintl[2] - s.lnumts) * s.phints) * s.phintf[2])
                                    )
                            s.pd3aitken = f(s.pdadj - s.pd[2])
                            if f(s.pd3aitken - s.pd[3]) > f(s.pd[4] - 10.0):
                                s.pd3new = f(s.pd[3] + f(s.pd[4] - 10.0))
                            else:
                                s.pd3new = s.pd3aitken
                            s.pstart[4] = f(f(s.pstart[4] + s.pd3new) - s.pd[3])
                            s.lgphasedu[2] = f(f(s.lgphasedu[2] + s.pd3new) - s.pd[3])
                            s.pd[4] = f(s.pd[4] + f(s.pd[3] - s.pd3new))
                            s.pd[3] = s.pd3new
                    else:
                        s.dulf = f(f(s.du * s.emrgfr) * s.lfendfr)
            if s.germfr > 0.0 or s.gestage >= 0.5:
                s.seedrsavr = min(
                    s.seedrs, f(f(f(s.seedrsi / s.sddur) * f(s.tt / s.stday)) * s.germfr)
                )
            else:
                s.seedrsavr = 0.0
            s.seedrsav = f(s.seedrsav - s.seedrsavr)
            if f(s.geucum + f(s.ttgem * s.wfge)) > f(s.pgerm + f(s.pemrg * s.sdepthu)):
                s.hanum = -99
                s.hafr = 0.0
                for i_index in range(1, 20 + 1):
                    s.i = i_index
                    if s.hyeardoy[s.i] == s.yeardoy:
                        s.hanum = s.i
                        s.hop[s.i] = s.hop[s.i].upper()
                        if s.hop[s.i] == "F":
                            s.yeardoyharf = s.yeardoy
                if s.hanum > 0:
                    if s.hop[s.hanum] == "G" and s.cwad > 0.0 and (s.cwad > s.cwan[s.hanum]):
                        # CRP_Growth:681 leaves the livestock branch empty.
                        if s.lsnum[s.hanum] <= 0:
                            s.hawad = min(f(s.cwad - s.cwan[s.hanum]), s.hamt[s.hanum])
                        s.hawad = max(0.0, s.hawad)
                        s.hafr = max(0.0, f(s.hawad / s.cwad))
                    else:
                        s.hawad = 0.0
                        s.hafr = 0.0
                s.lwph = f(s.lfwt * s.hafr)
                s.laph = f(s.lapd * s.hafr)
                s.swph = f(s.stwt * s.hafr)
                s.rswph = f(s.rswt * s.hafr)
                s.gwph = f(s.grwt * s.hafr)
                s.dwrph = f(s.sentopretained * s.hafr)
                s.lnph = f(s.leafn * s.hafr)
                s.snph = f(s.stemn * s.hafr)
                s.rsnph = f(s.rsn * s.hafr)
                s.gnph = f(s.grainn * s.hafr)
                if s.rstage > 3.0:
                    s.spnumh = f(f(s.tnum * s.hafr) * s.spnumhfac)
                if s.dae < 0:
                    if s.crop == "BA":
                        s.phints = f(s.phints - f(f(232.6) * f(s.daylt - s.daylprev)))
                    s.lnumsg = 1
                s.pari = 0.0
                s.pari1 = f(1.0 - f(exp(f(-s.kcan * s.lai))))
                if s.parip > 0.0:
                    if s.iswdis != "N":
                        s.pari = f(s.paripa / 100.0)
                    else:
                        s.pari = f(s.parip / 100.0)
                else:
                    s.pari = s.pari1
                if s.mephs == "M":
                    s.carboend = f(f(s.carbotmpm * s.pari) / s.pltpop)
                if s.mephs == "I":
                    s.carboend = f(f(s.carbotmpi * s.pari) / s.pltpop)
                if s.mephs == "R":
                    s.carboend = f(f(s.carbotmpr * s.pari) / s.pltpop)
                s.carboadj = f(f(f(s.carboend - s.carbobeg) / 2.0) * s.emrgfrprev)
                s.parmjiadj = f(
                    f(f(f(s.parmjfac * s.sradprev) * f(s.pari - s.pariprev)) / 2.0) * s.emrgfr
                )
                s.wfg = 1.0
                s.wfp = 1.0
                s.wft = 1.0
                if s.iswwat != "N":
                    if s.eop > 0.0:
                        s.wupr = f(s.trwup / f(s.eop * f(0.1)))
                        if f(s.wfgu - s.wfgl) > 0.0:
                            s.wfg = max(0.0, min(1.0, f(f(s.wupr - s.wfgl) / f(s.wfgu - s.wfgl))))
                        if f(s.wfpu - s.wfpl) > 0.0:
                            s.wfp = max(0.0, min(1.0, f(f(s.wupr - s.wfpl) / f(s.wfpu - s.wfpl))))
                        if f(s.wftu - s.wftl) > f(1e-06):
                            s.wft = max(0.0, min(1.0, f(f(s.wupr - s.wftl) / f(s.wftu - s.wftl))))
                    if s.iswwatearly == "N":
                        s.wfg = 1.0
                        s.wfp = 1.0
                        s.wft = 1.0
                if s.iswnit != "N":
                    if s.lfwt > f(1e-05):
                        s.lncgl = f(s.lncm + f(s.nfgl * f(s.lncx - s.lncm)))
                        s.lncgu = f(s.lncm + f(s.nfgu * f(s.lncx - s.lncm)))
                        if f(s.lncgu - s.lncgl) > f(1e-06):
                            s.nfg = min(
                                1.0, max(0.0, f(f(s.lanc - s.lncgl) / f(s.lncgu - s.lncgl)))
                            )
                        else:
                            s.nfg = 1.0
                        s.lnctl = f(s.lncm + f(s.nftl * f(s.lncx - s.lncm)))
                        s.lnctu = f(s.lncm + f(s.nftu * f(s.lncx - s.lncm)))
                        if f(s.lnctu - s.lnctl) > f(1e-06):
                            s.nft = min(
                                1.0, max(0.0, f(f(s.lanc - s.lnctl) / f(s.lnctu - s.lnctl)))
                            )
                        else:
                            s.nft = 1.0
                        s.lncpl = f(s.lncm + f(s.nfpl * f(s.lncx - s.lncm)))
                        s.lncpu = f(s.lncm + f(s.nfpu * f(s.lncx - s.lncm)))
                        if f(s.lncpu - s.lncpl) > f(1e-06):
                            s.nfp = min(
                                1.0, max(0.0, f(f(s.lanc - s.lncpl) / f(s.lncpu - s.lncpl)))
                            )
                        else:
                            s.nfp = 1.0
                    else:
                        s.nfg = 1.0
                        s.nfp = 1.0
                        s.nft = 1.0
                if s.iswnitearly == "N":
                    s.nfg = 1.0
                    s.nfp = 1.0
                    s.nft = 1.0
                if s.rsfpu > 0.0 and s.rsfpl > 0.0:
                    s.rsfp = f(
                        1.0 - min(1.0, max(0.0, f(f(s.rscd - s.rsfpl) / f(s.rsfpu - s.rsfpl))))
                    )
                else:
                    s.rsfp = 1.0
                s.tfp, s.ttout = tfac4(s.trphs, s.tmean)
                s.tfg, s.ttout = tfac4(s.trlfg, s.tmean)
                s.tfgf, s.ttout = tfac4(s.trgfc, s.tmean)
                s.tfgn, s.ttout = tfac4(s.trgfn, s.tmean)
                s.vpdfp = 1.0
                if s.phtv > 0.0:
                    if s.tdew <= -98.0:
                        s.tdew = s.tmin
                    s.vpd = f(csvpsat(s.tmax) - csvpsat(s.tdew))
                    if f(s.vpd / 1000.0) > s.phtv:
                        s.vpdfp = max(0.0, f(1.0 + f(s.phsv * f(f(s.vpd / 1000.0) - s.phtv))))
                s.co2fp = yvalxy(s.co2rf, s.co2f, s.co2)
                s.dulfnext = 0.0
                s.lageg = [0.0] * 501
                s.lnumg = 0.0
                if s.cumdu >= s.lgphasedu[1] and s.cumdu < s.lgphasedu[2]:
                    if (
                        s.phintl[s.phintstg] <= 0.0
                        or f(s.lnum + f(s.dulf / s.phint)) <= s.phintl[s.phintstg]
                    ):
                        s.lnumend = f(s.lnum + f(s.dulf / s.phint))
                        if int(s.lnumend) > int(s.lnum):
                            s.dulfnext = f(f(s.lnumend - float(int(s.lnumend))) * s.phint)
                    elif (
                        s.phintl[s.phintstg] > 0.0
                        and f(s.lnum + f(s.dulf / s.phint)) > s.phintl[s.phintstg]
                    ):
                        s.tvr1 = max(0.0, f(s.dulf - f(f(s.phintl[s.phintstg] - s.lnum) * s.phint)))
                        s.lnumend = f(
                            s.phintl[s.phintstg] + f(s.tvr1 / f(s.phint * s.phintf[s.phintstg + 1]))
                        )
                        if int(s.lnumend) > int(s.lnum):
                            s.dulfnext = f(
                                s.lnumend
                                - f(float(int(s.lnumend)) * f(s.phint * s.phintf[s.phintstg + 1]))
                            )
                        s.phint = f(s.phints * s.phintf[s.phintstg + 1])
                        s.phintstore = s.phint
                        s.phintstg = s.phintstg + 1
                        s.llifgtt = f(s.llifg * s.phint)
                        s.llifatt = f(s.llifa * s.phint)
                        s.llifstt = f(s.llifs * s.phint)
                    if s.cflphintadj == "Y":
                        s.tvr2 = f(
                            1.0
                            / f(
                                f(1.0 / s.phintstore)
                                + f(f(0.000988) * f(f(s.daylt - s.daylprev) * 60.0))
                            )
                        )
                        s.phint = f(
                            s.phintstore
                            - f(f(s.phintstore * f(0.1)) * f(f(s.daylt - s.daylprev) * 60.0))
                        )
                s.lnumend = min(float(500), s.lnumend)
                if s.fln > 0.0:
                    s.lnumend = min(s.fln, s.lnumend)
                s.lnumg = f(s.lnumend - s.lnum)
                if s.lnumg > 0.0:
                    s.phintout = f(s.dulf / s.lnumg)
                s.tnumloss = 0.0
                s.pltloss = 0.0
                s.plasc = 0.0
                s.plasp = 0.0
                s.plasi = 0.0
                s.plasl = 0.0
                s.plasfs = 0.0
                s.plaspm = 0.0
                s.plass = 0.0
                s.plast = 0.0
                s.plast1 = 0.0
                s.plast2 = 0.0
                s.senrs = 0.0
                s.sennrs = 0.0
                s.senstg = 0.0
                s.senstgrs = 0.0
                s.sennstg = 0.0
                s.sennstgrs = 0.0
                s.ssenf = 0.0
                if f(s.pla - s.senla) > 0.0 and s.tmean < f(s.tkill + s.tkdlf):
                    s.spanpos = min(1.0, f(f(f(s.tkill + s.tkdlf) - s.tmean) / s.tkspn))
                    s.plasc = f(f(s.pla - s.senla) * s.spanpos)
                    s.plascsum = f(s.plascsum + s.plasc)
                    before = f(f(f(s.pla - s.senla) * s.pltpop) * f(0.0001))
                    warning(
                        "CSCRP",
                        [
                            (
                                f" TKLF ={f_fmt(f(s.tkill + s.tkdlf), 5, 1)} TMEAN ={f_fmt(s.tmean, 5, 1)} "
                                f"HSTAGE ={f_fmt(s.hstage, 5, 1)} LAI ={f_fmt(before, 5, 3)} LOSS ={f_fmt(f(before * s.spanpos), 6, 3)}"
                            )
                        ],
                    )
                s.tnumloss = 0.0
                if s.tnum > 1.0 and s.tmean < f(s.tkill + s.tkdti):
                    s.spanpos = min(1.0, f(f(f(s.tkill + s.tkdti) - s.tmean) / s.tkspn))
                    s.tnumloss = f(f(s.tnum - 1.0) * s.spanpos)
                    if s.tnumloss > 0.0:
                        message = (
                            f" Tiller kill TKTI ={f_fmt(f(s.tkill + s.tkdti), 5, 1)} TMEAN ={f_fmt(s.tmean, 5, 1)} "
                            f"HSTAGE ={f_fmt(s.hstage, 5, 1)} TNO ={f_fmt(s.tnum, 5, 2)} LOSS ={f_fmt(s.tnumloss, 5, 2)}"
                        )
                        # CRP_Growth:982 and 986 both call WARNING on the same message.
                        warning("CSCRP", [message])
                        warning("CSCRP", [message])
                if s.tmean < s.tkill:
                    s.spanpos = min(1.0, f(f(s.tkill - s.tmean) / s.tkspn))
                    s.pltloss = f(s.pltpop * s.spanpos)
                    if f(s.pltpop - s.pltloss) >= f(f(0.05) * s.pltpopp):
                        action, density = " Plant kill", "PLNO"
                    else:
                        s.cflfail = "Y"
                        action, density = " Kill>95% ", "P#"
                    warning(
                        "CSCRP",
                        [
                            (
                                f"{action} TKILL ={f_fmt(s.tkill, 5, 1)} TMEAN ={f_fmt(s.tmean, 5, 1)} "
                                f"HSTAGE ={f_fmt(s.hstage, 5, 1)} {density} ={f_fmt(s.pltpop, 5, 1)} LOSS ={f_fmt(s.pltloss, 5, 1)}"
                            )
                        ],
                    )
                if s.plasc <= 0.0:
                    s.lapstmp = 0.0
                    if f(s.cumdu + s.du) <= s.lgphasedu[2]:
                        for l_index in range(1, s.lnumsg + 1):
                            s.l = l_index
                            if f(s.lagedu[s.l] + s.dulf) <= f(s.llifatt + s.llifgtt):
                                break
                            if f(s.lap[s.l] - s.laps[s.l]) > 0.0:
                                s.lapstmp = min(
                                    f(s.lap[s.l] - s.laps[s.l]),
                                    f(
                                        f(s.lap[s.l] / s.llifstt)
                                        * min(
                                            f(f(s.lagedu[s.l] + s.dulf) - f(s.llifatt + s.llifgtt)),
                                            s.dulf,
                                        )
                                    ),
                                )
                                s.laps[s.l] = f(s.laps[s.l] + s.lapstmp)
                                s.plasp = f(s.plasp + s.lapstmp)
                    if s.rstagefs <= 0.0:
                        if f(s.cumdu + s.du) >= s.lsphsdu:
                            s.rstagefs = s.lsphs
                            s.fsdu = s.lsphsdu
                        if s.iswnit != "N":
                            s.lncsenf = f(s.lncm + f(s.nfsf * f(s.lncx - s.lncm)))
                            if s.cumdu >= s.pstart[s.mstg - 1] and s.lanc <= s.lncsenf:
                                s.rstagefs = s.rstage
                                s.fsdu = s.cumdu
                                warning("CSCRP", ["Final senescence trigger(Nitrogen)"])
                        if (s.iswwat != "N") and (
                            s.cumdu >= s.pstart[s.mstg - 1] and s.wupr <= s.wfsf
                        ):
                            s.rstagefs = s.rstage
                            s.fsdu = s.cumdu
                            warning("CSCRP", ["Final senescence trigger(Water) "])
                        if s.fsdu > 0.0:
                            s.pdfs = f(s.lsphedu - s.fsdu)
                        else:
                            s.pdfs = s.lsphedu
                    if f(s.cumdu + s.du) > s.lgphasedu[2]:
                        if s.cumdu < s.lgphasedu[2]:
                            s.plasi = f(
                                f(f(s.pla * f(s.lseni / 100.0)) * f(s.du - s.duneed)) / s.stday
                            )
                        else:
                            if s.rstagefs > 0.0 and s.du > 0.0:
                                s.plasi = max(
                                    0.0,
                                    f(
                                        f(
                                            f(f(f(s.pla * f(s.lseni / 100.0)) * s.du) / s.stday)
                                            * f(s.fsdu - s.cumdu)
                                        )
                                        / s.du
                                    ),
                                )
                                if s.gplasenf <= 0.0:
                                    s.gplasenf = max(0.0, f(f(s.pla - s.senla) - s.plasi))
                            else:
                                s.plasi = f(f(f(s.pla * f(s.lseni / 100.0)) * s.du) / s.stday)
                    if s.rstagefs > 0.0 and s.pdfs > 0.0:
                        if s.cumdu < s.fsdu and f(s.cumdu + s.du) > s.fsdu:
                            s.plasfs = max(
                                0.0, f(f(s.gplasenf * f(f(s.cumdu + s.du) - s.fsdu)) / s.pdfs)
                            )
                        elif s.cumdu >= s.fsdu and f(s.cumdu + s.du) <= s.pstart[s.mstg]:
                            s.plasfs = min(
                                f(s.pla - s.senla), max(0.0, f(f(s.gplasenf * s.du) / s.pdfs))
                            )
                        elif s.cumdu >= s.fsdu and f(s.cumdu + s.du) < s.pstart[s.mstg]:
                            s.plasfs = min(
                                f(s.pla - s.senla), max(0.0, f(f(s.gplasenf * s.duneed) / s.pdfs))
                            )
                    if f(s.cumdu + s.du) > s.pstart[s.mstg] and s.pdfs > f(1e-06):
                        if s.cumdu < s.pstart[s.mstg]:
                            s.plaspm = min(
                                f(f(s.pla - s.senla) - s.plasfs),
                                max(0.0, f(f(s.gplasenf * f(s.du - s.duneed)) / s.pdfs)),
                            )
                        else:
                            s.plaspm = min(
                                f(f(s.pla - s.senla) - s.plasfs),
                                max(0.0, f(f(s.gplasenf * s.du) / s.pdfs)),
                            )
                    else:
                        s.plaspm = 0.0
                    s.plasw = 0.0
                    s.plasn = 0.0
                    if (s.iswwat != "N") and (f(s.pla - s.senla) > 0.0 and s.wupr < s.wfsu):
                        s.plasw = max(
                            0.0,
                            min(f(f(s.pla - s.senla) - s.plas), f(f(s.pla - s.senla) * s.llosa)),
                        )
                    if s.iswnit != "N":
                        s.lncsen = f(s.lncm + f(s.nfsu * f(s.lncx - s.lncm)))
                        if f(s.pla - s.senla) > 0.0 and s.lanc < s.lncsen:
                            s.plasn = max(
                                0.0,
                                min(
                                    f(f(s.pla - s.senla) - s.plas), f(f(s.pla - s.senla) * s.llosa)
                                ),
                            )
                    s.plass = f(s.plasw + s.plasn)
                    s.tilwtr = 1.0
                    s.tilwt = 0.0
                    s.tnumd = 0.0
                    s.tilsw = f(
                        f(f(s.g3 * f(s.cumdu + f(s.du / 2.0))) / s.pstart[s.mstg])
                        * f(1.0 + f(f(1.0 - min(s.wft, s.nft)) * s.tdsf))
                    )
                    if s.tnum > 0.0:
                        s.tilwt = f(
                            f(f(f(f(s.lfwt + s.stwt) + s.rswt) + s.grwt) + f(s.carbot / 2.0))
                            / s.tnum
                        )
                    if s.tilsw > 0.0:
                        s.tilwtr = f(s.tilwt / s.tilsw)
                    if f(s.cumdu + s.du) > s.tdphsdu and s.cumdu < s.tdphedu:
                        s.tnumd = max(
                            0.0,
                            f(
                                f(f(f(f(s.tnum - 1.0) * f(1.0 - s.tilwtr)) * s.tt) / s.stday)
                                * f(s.tdfac / 100.0)
                            ),
                        )
                    if s.tnum > 0.0:
                        if int(s.tnum) == int(f(s.tnum - f(s.tnumd + s.tnumloss))):
                            s.plast1 = f(
                                f(s.tnumd + s.tnumloss)
                                * f(s.tla[int(f(s.tnum + 1.0))] - s.tlas[int(f(s.tnum + 1.0))])
                            )
                        else:
                            s.plast1 = f(f(s.tnum - int(s.tnum)) * s.tla[int(f(s.tnum + 1.0))])
                            s.plast2 = f(
                                f(f(s.tnumd + s.tnumloss) - f(s.tnum - int(s.tnum)))
                                * f(s.tla[int(f(s.tnum + 1.0))] - s.tlas[int(f(s.tnum + 1.0))])
                            )
                        s.plast = f(s.plast1 + s.plast2)
                    s.plasl = 0.0
                    if s.lai > s.laixx:
                        s.plasl = f(f(s.lai - s.laixx) / f(s.pltpop * f(0.0001)))
                s.plas = f(
                    f(
                        f(f(f(f(f(s.plasp + s.plasi) + s.plasfs) + s.plaspm) + s.plass) + s.plasc)
                        + s.plast
                    )
                    + s.plasl
                )
                s.plas = max(0.0, min(s.plas, f(s.pla - s.senla)))
                s.senlfg = 0.0
                s.senlfgrs = 0.0
                s.sennlfg = 0.0
                s.sennlfgrs = 0.0
                s.senrs = 0.0
                if f(s.pla - s.senla) > 0.0:
                    if s.plasc > 0.0:
                        s.senlfg = min(s.lfwt, f(f(s.lfwt * s.plasc) / f(s.pla - s.senla)))
                        s.senrs = min(s.rswt, f(f(s.rswt * s.plasc) / f(s.pla - s.senla)))
                    else:
                        s.senlfg = min(
                            f(s.lfwt * s.lwlos),
                            max(0.0, f(f(s.lfwt * f(s.plas / f(s.pla - s.senla))) * s.lwlos)),
                        )
                        s.senlfgrs = min(
                            f(s.lfwt * f(1.0 - s.lwlos)),
                            max(
                                0.0,
                                f(f(s.lfwt * f(s.plas / f(s.pla - s.senla))) * f(1.0 - s.lwlos)),
                            ),
                        )
                s.senstfr = 0.0
                s.senstg = 0.0
                s.senstgrs = 0.0
                if (s.ssphsdu > 0.0 and s.ssphedu > 0.0) and (
                    f(s.cumdu + s.du) > f(s.ssphsdu + f(s.fsdu - s.lsphsdu))
                ):
                    if s.cumdu > f(s.ssphs + f(s.fsdu - s.lsphsdu)):
                        if f(s.ssphedu - s.ssphsdu) > 0.0:
                            s.senstfr = max(0.0, min(1.0, f(s.du / f(s.ssphedu - s.ssphsdu))))
                    else:
                        if f(s.ssphsdu - s.ssphedu) > 0.0:
                            s.senstfr = max(
                                0.0,
                                min(
                                    1.0,
                                    f(f(f(s.cumdu + s.du) - s.ssphsdu) / f(s.ssphedu - s.ssphsdu)),
                                ),
                            )
                if s.iswnit != "N":
                    if s.plasc > 0.0:
                        s.sennlfg = min(s.leafn, f(s.senlfg * s.lanc))
                        s.sennrs = min(s.rsn, f(f(s.rsn * s.plasc) / f(s.pla - s.senla)))
                    else:
                        s.sennlfg = max(0.0, min(s.leafn, f(f(s.senlfg + s.senlfgrs) * s.lncm)))
                        s.sennlfgrs = max(
                            0.0,
                            min(
                                f(s.leafn - s.sennlfg),
                                f(f(s.senlfg + s.senlfgrs) * f(s.lanc - s.lncm)),
                            ),
                        )
                    if s.sanc > 0.0:
                        s.ssenf = f(1.0 - f(f(s.sanc - s.sncm) / s.sanc))
                    s.sennstg = f(f(s.senstg * s.sanc) * s.ssenf)
                    s.sennstgrs = f(f(s.senstg * s.sanc) * f(1.0 - s.ssenf))
                    if f(s.sennstg + s.sennstgrs) > s.stemn:
                        warning("CSCRP", ["N removal from stem > stem N"])
                        s.sennstg = f(s.stemn - s.sennstgrs)
                s.senfr = 1.0
                s.sentoplitterg = 0.0
                s.sentoplitterggf = 0.0
                if s.du > 0.0:
                    s.senfr = f(
                        1.0 - max(0.0, min(1.0, f(f(f(s.cumdu + s.du) - s.lretsdu) / s.du)))
                    )
                s.sentoplitterg = f(f(f(s.senlfg + s.senstg) + s.senrs) * s.senfr)
                if s.cumdu >= s.sgphasedu[2] and s.cumdu < s.pstart[s.mstg]:
                    s.sentoplitterggf = f(f(f(s.senlfg + s.senstg) + s.senrs) * s.senfr)
                if s.ruestgdu > 0.0:
                    if f(s.cumdu + f(s.du / 2.0)) < s.ruestgdu:
                        s.paru = s.parue
                    else:
                        if s.paru2 < 0.0:
                            s.paru = s.parue
                        else:
                            s.parurfr = min(
                                1.0, f(f(f(s.cumdu + f(s.du / 2)) - s.ruestgdu) / 150.0)
                            )
                            s.paru = f(s.parue + f(f(s.paru2 - s.parue) * s.parurfr))
                else:
                    s.paru = s.parue
                s.carbotmpr = max(
                    0.0,
                    f(
                        f(f(f(f(s.parmjfac * s.srad) * s.paru) * s.co2fp) * s.tfp)
                        * min(s.wfp, s.nfp, s.rsfp, s.vpdfp, s.slpf)
                    ),
                )
                s.carbobegr = f(f(s.carbotmpr * s.pari) / s.pltpop)
                s.carbotmp = max(
                    0.0, f(f(f(f(f(s.parmjfac * s.srad) * s.paru) * s.tfp) * s.nfp) * s.rsfp)
                )
                s.carbotmpi = s.carbotmp
                s.co2intppmp = s.co2
                for l_index in range(1, 20 + 1):
                    s.l = l_index
                    s.co2int = f(
                        s.co2air
                        - f(
                            f(
                                s.carbotmpi
                                * f(
                                    s.ratm
                                    + f(
                                        f(f(f(s.rcrop * s.rlfc) / s.rlf) * s.wfp)
                                        * f(1.0 * f(1.0 - s.wfp))
                                    )
                                )
                            )
                            * f(1.157407e-05)
                        )
                    )
                    s.co2intppm = max(
                        f(s.co2compc + 20.0),
                        f(
                            f(
                                s.co2int
                                * f(
                                    f(f(8.314) * 10000000.0)
                                    * f(f(f(s.tmax + s.tmin) * 0.5) + 273.0)
                                )
                            )
                            / f(f(f(1000000000000.0) * f(1e-06)) * 44.0)
                        ),
                    )
                    s.co2fpi = f(
                        s.parfc
                        * f(
                            f(1.0 - f(exp(f(-s.co2ex * s.co2intppm))))
                            - f(1.0 - f(exp(f(-s.co2ex * s.co2compc))))
                        )
                    )
                    s.carbotmpi = f(s.carbotmp * s.co2fpi)
                    if abs(f(s.co2intppm - s.co2intppmp)) < 1.0:
                        break
                    s.co2intppmp = s.co2intppm
                s.carbobegia = 0.0
                if s.carbotmpi > 0:
                    s.carbobegia = f(f(s.carbotmp * s.co2fp) / s.carbotmpi)
                s.carbotmpi = s.carbotmp
                s.co2intppmp = s.co2
                for l_index in range(1, 20 + 1):
                    s.l = l_index
                    s.co2int = f(
                        s.co2air
                        - f(
                            f(
                                s.carbotmpi
                                * f(
                                    s.ratm
                                    + f(
                                        f(f(f(s.rcrop * s.rlfc) / s.rlf) * s.wfp)
                                        * f(1.0 * f(1.0 - s.wfp))
                                    )
                                )
                            )
                            * f(1.157407e-05)
                        )
                    )
                    s.co2intppm = max(
                        s.co2compc,
                        f(
                            f(
                                s.co2int
                                * f(
                                    f(f(8.314) * 10000000.0)
                                    * f(f(f(s.tmax + s.tmin) * 0.5) + 273.0)
                                )
                            )
                            / f(f(f(1000000000000.0) * f(1e-06)) * 44.0)
                        ),
                    )
                    s.co2fpi = f(
                        s.parfc
                        * f(
                            f(1.0 - f(exp(f(-s.co2ex * s.co2intppm))))
                            - f(1.0 - f(exp(f(-s.co2ex * s.co2compc))))
                        )
                    )
                    s.carbotmpi = f(s.carbotmp * s.co2fpi)
                    if abs(f(s.co2intppm - s.co2intppmp)) < 1.0:
                        break
                    if abs(f(s.co2intppm - s.co2compc)) < 1.0:
                        break
                    s.co2intppmp = s.co2intppm
                s.carbobegi = f(f(f(f(s.carbotmpi * s.slpf) * s.pari) / s.pltpop) * s.carbobegia)
                s.photqr = f(
                    f(
                        f(f(s.co2air / f(10.0 * s.paru)) - f(f(s.ratm + s.rcrop) * f(1.157407e-05)))
                        * f(10.0 * 30.0)
                    )
                    / f(s.co2air * s.mjpere)
                )
                s.rm = f(s.co2air / f(f(f(f(s.srad * s.parmjfac) / s.mjpere) / s.photqr) * 30.0))
                s.carbotmpm = max(
                    0.0,
                    f(
                        f(
                            f(
                                f(
                                    s.co2air
                                    / f(
                                        f(
                                            f(
                                                s.ratm
                                                + f(
                                                    f(f(f(s.rcrop * s.rlfc) / s.rlf) * s.wfp)
                                                    * f(1.0 * f(1.0 - s.wfp))
                                                )
                                            )
                                            * f(1.157407e-05)
                                        )
                                        + s.rm
                                    )
                                )
                                * s.tfp
                            )
                            * s.nfp
                        )
                        * s.rsfp
                    ),
                )
                s.carbobegm = f(f(f(s.carbotmpm * s.slpf) * s.pari) / s.pltpop)
                if s.mephs == "R":
                    s.carbobeg = s.carbobegr
                if s.mephs == "M":
                    s.carbobeg = s.carbobegm
                if s.mephs == "I":
                    s.carbobeg = s.carbobegi
                if s.pstart[s.mstg] > 0:
                    s.ptf = min(
                        s.ptfmx,
                        f(
                            s.ptfmn
                            + f(
                                f(f(s.ptfmx - s.ptfmn) * f(s.cumdu + f(s.du / 2.0)))
                                / s.pstart[int(s.ptfxs)]
                            )
                        ),
                    )
                else:
                    s.ptf = f(f(s.ptfmx + s.ptfmn) / 2.0)
                s.ptf = min(s.ptfmx, f(s.ptf - f(s.ptfa * f(1.0 - min(s.wfg, s.nfg)))))
                s.carbor = f(max(0.0, f(s.carbobeg + s.carboadj)) * f(1.0 - s.ptf))
                s.carbot = f(max(0.0, f(s.carbobeg + s.carboadj)) - s.carbor)
                if s.swfrx > 0.0 and s.swfrn > 0.0:
                    s.swfr = csyval(s.lnum, s.swfrnl, s.swfrn, s.swfrxl, s.swfrx)
                else:
                    if f(s.cumdu + s.du) > s.sgphasedu[1]:
                        if s.cumdu < s.lgphasedu[2] and abs(f(s.lgphasedu[2] - s.sgphasedu[1])) > f(
                            1e-06
                        ):
                            if f(s.cumdu + s.du) < s.lgphasedu[2]:
                                s.swfr = max(
                                    0.0,
                                    min(
                                        1.0,
                                        f(
                                            f(f(s.cumdu + f(s.du / 2.0)) - s.sgphasedu[1])
                                            / f(s.lgphasedu[2] - s.sgphasedu[1])
                                        ),
                                    ),
                                )
                            else:
                                s.swfr = f(
                                    f(
                                        f(s.swfrprev + f(f(1.0 - s.swfrprev) / 2.0))
                                        * f(s.lgphasedu[2] - s.cumdu)
                                    )
                                    / s.du
                                )
                        else:
                            s.swfr = 1.0
                    else:
                        s.swfr = 0.0
                s.grochfr = 0.0
                s.groch = 0.0
                if (s.chphase[1] > 0.0 and s.chphase[1] < 9000) and (
                    f(s.cumdu + f(s.du / 2)) > s.chphasedu[1]
                ):
                    s.grochfr = f(
                        s.chfr
                        * max(
                            0.0,
                            min(
                                1.0,
                                f(
                                    f(f(s.cumdu + f(s.du / 2)) - s.chphase[1])
                                    / f(s.chphase[2] - s.chphase[1])
                                ),
                            ),
                        )
                    )
                s.grogrp = 0.0
                s.grogrpa = 0.0
                if f(s.cumdu + s.du) > s.ggphasedu[1]:
                    if s.cumdu <= s.ggphasedu[1] and f(s.cumdu + s.du) >= s.ggphasedu[1]:
                        if s.du >= 0.0:
                            s.adayefr = f(f(s.ggphasedu[1] - s.cumdu) / s.du)
                        else:
                            s.adayefr = 0.0
                        s.gnopd = f(
                            s.gnowts * f(f(f(s.lfwt + s.stwt) + s.rswt) + f(s.adayefr * s.carbot))
                        )
                        if s.gnowts < 5.0:
                            s.gnopd = f(s.gnowts * s.sradpav[5])
                        s.tilwtgs = s.tilwt
                        s.cwadgs = s.cwad
                        s.stress20gs = f(s.stress20n * s.stress20w)
                        if s.sradpav[5] > s.gnort:
                            s.gnopas = f(
                                s.gnopd + f(s.gnopd * f(f(s.sradpav[5] - s.gnort) * s.gnorf))
                            )
                        else:
                            s.gnopas = s.gnopd
                        s.gnopd = s.gnopas
                        if s.tmeanpav[5] > s.gwtat:
                            s.gwta = f(s.gwts - f(s.gwts * f(f(s.tmeanpav[5] - s.gwtat) * s.gwtaf)))
                        else:
                            s.gwta = s.gwts
                        s.g2a[1] = f(f(s.gwta * s.gwlagfr) / f(s.ggphasedu[2] - s.ggphasedu[1]))
                        s.g2a[2] = f(
                            f(s.gwta * f(s.gwlinfr - s.gwlagfr))
                            / f(s.ggphasedu[3] - s.ggphasedu[2])
                        )
                        s.g2a[3] = f(
                            f(s.gwta * f(1.0 - s.gwlinfr)) / f(s.ggphasedu[4] - s.ggphasedu[3])
                        )
                        s.g2a[0] = f(f(s.g2a[1] * f(f(s.cumdu + s.du) - s.ggphasedu[1])) / s.du)
                    elif s.cumdu > s.ggphasedu[1] and f(s.cumdu + s.du) <= s.ggphasedu[2]:
                        s.g2a[0] = s.g2a[1]
                    elif s.cumdu <= s.ggphasedu[2] and f(s.cumdu + s.du) > s.ggphasedu[2]:
                        s.g2a[0] = f(
                            f(s.g2a[1] * f(1.0 - f(f(f(s.cumdu + s.du) - s.ggphasedu[2]) / s.du)))
                            + f(f(s.g2a[2] * f(f(s.cumdu + s.du) - s.ggphasedu[2])) / s.du)
                        )
                    elif s.cumdu > s.ggphasedu[2] and f(s.cumdu + s.du) <= s.ggphasedu[3]:
                        s.g2a[0] = s.g2a[2]
                    elif s.cumdu <= s.ggphasedu[3] and f(s.cumdu + s.du) > s.ggphasedu[3]:
                        s.g2a[0] = f(
                            f(s.g2a[2] * f(1.0 - f(f(f(s.cumdu + s.du) - s.ggphasedu[3]) / s.du)))
                            + f(f(s.g2a[3] * f(f(s.cumdu + s.du) - s.ggphasedu[3])) / s.du)
                        )
                    elif s.cumdu > s.ggphasedu[3] and f(s.cumdu + s.du) <= s.ggphasedu[4]:
                        s.g2a[0] = s.g2a[3]
                    elif s.cumdu <= s.ggphasedu[4] and f(s.cumdu + s.du) > s.ggphasedu[4]:
                        s.g2a[0] = f(
                            s.g2a[3] * f(1.0 - f(f(f(s.cumdu + s.du) - s.ggphasedu[4]) / s.du))
                        )
                    s.grogrp = f(f(f(f(s.gnopd * s.g2a[0]) * f(0.001)) * s.tfgf) * s.du)
                    s.grogra = min(s.grogrp, max(0.0, s.carbot))
                    s.grogrrs = min(f(s.grogrp - s.grogra), s.rswt)
                    s.grogrpa = f(s.grogra + s.grogrrs)
                    if (
                        f(s.cumdu + s.du) <= s.pstart[s.mstg]
                        and f(s.cumdu + s.du) > s.pstart[s.mstg - 1]
                    ):
                        if s.grogrpa < s.grogrp:
                            s.carbolim = s.carbolim + 1
                        if s.tfgf < 1.0:
                            s.tlimit = s.tlimit + 1
                        if s.tmax >= s.tkgf:
                            s.cflfail = "Y"
                if s.lawtr > 0.0 and s.lawts > 0.0:
                    s.tflaw = f(1.0 + f(s.lawtr * f(s.tmean - s.lawts)))
                else:
                    s.tflaw = 1.0
                if s.lawwr > 0.0:
                    s.wflaw = f(f(1.0 - s.lawwr) + f(s.lawwr * s.wfg))
                else:
                    s.wflaw = 1.0
                s.lawl[1] = max(
                    f(s.laws * s.lawff), f(s.laws - f(f(s.laws * s.lawcf) * (s.lnumsg - 1)))
                )
                s.lawl[2] = max(f(s.laws * s.lawff), f(s.laws - f(f(s.laws * s.lawcf) * s.lnumsg)))
                s.lawl[1] = f(f(s.lawl[1] * s.tflaw) * s.wflaw)
                s.lawl[2] = f(f(s.lawl[2] * s.tflaw) * s.wflaw)
                s.carbolsd = 0.0
                s.grolf = 0.0
                s.grolfp = 0.0
                s.grols = 0.0
                s.grolsp = 0.0
                s.grolfrt = 0.0
                s.grolfrtn = 0.0
                s.plag = [0.0] * 3
                s.plaglf = [0.0] * 501
                s.plagt = [0.0] * 3
                s.plagtp = [0.0] * 3
                s.plagttemp = 0.0
                s.tlag = [0.0] * 26
                s.tlagp = [0.0] * 26
                s.lageg = [0.0] * 501
                if s.cumdu > s.lgphasedu[2] and s.fldap <= 0:
                    s.fldap = s.dap - 1
                if s.cumdu >= s.lgphasedu[1] and s.cumdu < s.lgphasedu[2]:
                    if s.lnumsg < 500:
                        if s.lafswitch <= 0:
                            s.lapotx[s.lnumsg + 1] = f(s.lapotx[s.lnumsg] * f(1.0 + s.lafv))
                        else:
                            s.lapotx[s.lnumsg + 1] = f(s.lapotx[s.lnumsg] * f(1.0 + s.lafr))
                    if s.lnumsg < 500 and s.lapotx[s.lnumsg + 1] > s.laxs:
                        s.lapotx[s.lnumsg + 1] = s.laxs
                    if (s.rstage >= s.lafst) and (s.lnumsg > 0 and s.lafswitch <= 0.0):
                        s.lafswitch = s.lnumsg
                    if s.fln > 0.0 and s.lnumsg == int(f(s.fln + 1)):
                        s.lapotx[s.lnumsg + 1] = 0.0
                    s.lnumneed = f(float(int(f(s.lnum + 1))) - s.lnum)
                    if abs(s.lnumneed) <= f(1e-06):
                        s.lnumneed = 0.0
                    for l_index in range(max(1, s.lnumsg - int(s.llifg)), s.lnumsg + 1):
                        s.l = l_index
                        s.llifeg[s.l] = min(max(0.0, f(s.llifg - s.lagep[s.l])), s.lnumg)
                        s.plaglf[s.l] = f(
                            f(f(f(s.lapotx[s.l] * s.llifeg[s.l]) / s.llifg) * min(s.wfg, s.nfg))
                            * s.tfg
                        )
                        if f(s.lnumg * s.emrgfr) > 0.0:
                            s.dglf[s.l] = f(s.dglf[s.l] + f(f(s.llifeg[s.l] / s.lnumg) * s.emrgfr))
                        s.wflf[s.l] = f(s.wflf[s.l] + f(f(s.wfg * s.llifeg[s.l]) / s.llifg))
                        s.wflfp[s.l] = f(s.wflfp[s.l] + f(f(s.wfp * s.llifeg[s.l]) / s.llifg))
                        s.nflf[s.l] = f(s.nflf[s.l] + f(f(s.nfg * s.llifeg[s.l]) / s.llifg))
                        s.nflfp[s.l] = f(s.nflfp[s.l] + f(f(s.nfp * s.llifeg[s.l]) / s.llifg))
                        s.tflf[s.l] = f(s.tflf[s.l] + f(f(s.tfg * s.llifeg[s.l]) / s.llifg))
                        s.plag[1] = f(
                            s.plag[1]
                            + f(
                                f(
                                    f(f(s.lapotx[s.l] * min(s.llifeg[s.l], s.lnumneed)) / s.llifg)
                                    * min(s.wfg, s.nfg)
                                )
                                * s.tfg
                            )
                        )
                        s.plag[2] = max(0.0, f(s.plag[2] + f(s.plaglf[s.l] - s.plag[1])))
                    if s.lnumsg < 500:
                        s.l = s.lnumsg + 1
                        s.llifeg[s.l] = max(0.0, f(s.lnumg - s.lnumneed))
                        s.plaglf[s.l] = f(
                            f(f(f(s.lapotx[s.l] * s.llifeg[s.l]) / s.llifg) * min(s.wfg, s.nfg))
                            * s.tfg
                        )
                        if s.lnumg > 0.0:
                            s.dglf[s.l] = f(s.dglf[s.l] + f(s.llifeg[s.l] / s.lnumg))
                        s.wflf[s.l] = f(s.wflf[s.l] + f(f(s.wfg * s.llifeg[s.l]) / s.llifg))
                        s.wflfp[s.l] = f(s.wflfp[s.l] + f(f(s.wfp * s.llifeg[s.l]) / s.llifg))
                        s.nflf[s.l] = f(s.nflf[s.l] + f(f(s.nfg * s.llifeg[s.l]) / s.llifg))
                        s.nflfp[s.l] = f(s.nflfp[s.l] + f(f(s.nfp * s.llifeg[s.l]) / s.llifg))
                        s.tflf[s.l] = f(s.tflf[s.l] + f(f(s.tfg * s.llifeg[s.l]) / s.llifg))
                        s.plag[2] = f(s.plag[2] + s.plaglf[s.l])
                    s.tlagp[1] = f(s.plag[1] + s.plag[2])
                    s.plagtp[1] = s.plag[1]
                    s.plagtp[2] = s.plag[2]
                    for l_index in range(2, int(f(s.tnum + 2)) + 1):
                        s.l = l_index
                        if f(s.tnum - float(s.l - 1)) > 0.0:
                            s.tilifac = 1.0
                            if s.tilip > 0:
                                s.tilifac = min(1.0, f(f(s.lnum - s.tilbirthl[s.l]) / s.tilip))
                            s.plagtp[1] = f(
                                s.plagtp[1]
                                + f(
                                    f(f(s.plag[1] * s.tgr[s.l]) * s.tilifac)
                                    * max(0.0, f(min(float(s.l), s.tnum) - float(s.l - 1)))
                                )
                            )
                            s.plagtp[2] = f(
                                s.plagtp[2]
                                + f(
                                    f(f(s.plag[2] * s.tgr[s.l]) * s.tilifac)
                                    * max(0.0, f(min(float(s.l), s.tnum) - float(s.l - 1)))
                                )
                            )
                            s.tlagp[s.l] = f(
                                f(f(f(s.plag[1] + s.plag[2]) * s.tgr[s.l]) * s.tilifac)
                                * max(0.0, f(min(float(s.l), s.tnum) - float(s.l - 1)))
                            )
                    if s.lawl[1] > 0.0 and s.lawl[2] > 0.0:
                        s.grolfp = f(
                            f(f(s.plagtp[1] / s.lawl[1]) + f(s.plagtp[2] / s.lawl[2]))
                            / f(1.0 - s.lshfr)
                        )
                    if s.swfr > 0.0 and s.swfr < 1.0:
                        s.grolsp = f(s.grolfp * f(1.0 + f(s.swfr / f(1.0 - s.swfr))))
                    else:
                        s.grolsp = s.grolfp
                    if s.grolsp > 0.0:
                        s.grols = max(0.0, min(s.grolsp, f(s.carbot - s.grogrpa)))
                        if s.grolsp > 0.0 and s.grols < s.grolsp:
                            s.carbolsd = min(f(s.grolsp - s.grols), s.seedrsav)
                            s.seedrsav = f(s.seedrsav - s.carbolsd)
                            s.grols = f(s.grols + s.carbolsd)
                        s.grolfrs = 0.0
                        if s.grols < s.grolsp:
                            s.grolfrs = min(f(s.rswt * s.rsuse), f(s.grolsp - s.grols))
                            s.grols = f(s.grols + s.grolfrs)
                        s.grolfrt = 0.0
                        s.grolfrtn = 0.0
                        if (
                            s.grols < s.grolsp
                            and s.shrtd < 1.0
                            and (s.rtufr > 0.0)
                            and (s.established == "Y")
                        ):
                            s.grolfrt = min(f(s.rtwt * s.rtufr), f(s.grolsp - s.grols))
                            if s.iswnit != "N":
                                s.grolfrtn = f(s.grolfrt * s.ranc)
                            else:
                                s.grolfrtn = 0.0
                            warning(
                                "CSCRP",
                                [
                                    (
                                        f"Roots -> leaves  Shoot/root {f_fmt(s.shrtd, 3, 1)} Grolsp {f_fmt(s.grolsp, 7, 4)} "
                                        f"Grols {f_fmt(s.grols, 7, 4)} Grolfrt {f_fmt(s.grolfrt, 7, 4)}"
                                    )
                                ],
                            )
                            s.grols = f(s.grols + s.grolfrt)
                        if s.grolsp > 0.0:
                            s.grolf = f(f(s.grols * s.grolfp) / s.grolsp)
                        else:
                            s.grolf = 0.0
                        if s.grols < s.grolsp and s.grolsp > 0.0:
                            s.aflf[0] = f(s.grols / s.grolsp)
                        else:
                            s.aflf[0] = 1.0
                        for l_index in range(
                            max(1, s.lnumsg - (int(s.llifg) + 1)), s.lnumsg + 1 + 1
                        ):
                            s.l = l_index
                            if s.lnumsg < 500:
                                s.aflf[s.l] = f(
                                    s.aflf[s.l] + f(s.aflf[0] * f(s.llifeg[s.l] / s.llifg))
                                )
                                s.plaglf[s.l] = f(s.plaglf[s.l] * s.aflf[0])
                        s.plagt[1] = f(s.plagtp[1] * s.aflf[0])
                        s.plagt[2] = f(s.plagtp[2] * s.aflf[0])
                        for l_index in range(1, int(f(s.tnum + 1)) + 1):
                            s.l = l_index
                            s.tlag[s.l] = f(
                                f(s.tlagp[s.l] * f(s.plagt[1] + s.plagt[2]))
                                / f(s.plagtp[1] + s.plagtp[2])
                            )
                s.grostp = 0.0
                s.grost = 0.0
                s.staig = 0.0
                s.stais = 0.0
                if s.swfr < 1.0:
                    s.grostp = f(f(s.grolfp * s.swfr) / f(1.0 - s.swfr))
                    s.grostpstore = max(s.grolfp, s.grostpstore)
                else:
                    s.grostp = s.grostpstore
                if f(s.cumdu + s.du) <= s.lgphasedu[2]:
                    if f(s.grolfp + s.grostp) > 0.0:
                        s.grost = f(f(s.grols * s.grostp) / f(s.grolfp + s.grostp))
                else:
                    if f(s.cumdu + s.du) > s.lgphasedu[2] and f(s.cumdu + s.du) <= s.ggphasedu[1]:
                        s.grost = f(max(0.0, f(s.carbot - s.grogrpa)) * f(1.0 - f(s.rspca / 100)))
                s.groch = f(s.grost * s.grochfr)
                s.grost = f(s.grost * f(1.0 - s.grochfr))
                s.stvstg = 0.0
                s.stvstgdu = 0.0
                if s.cumdu <= s.stvstgdu and f(s.cumdu + s.du) > s.stvstgdu:
                    s.stvwtg = f(
                        s.grost * max(0.0, min(1.0, f(f(f(s.cumdu + s.du) - s.stvstg) / s.du)))
                    )
                elif s.cumdu > s.stvstgdu:
                    s.stvwtg = s.grost
                if s.fsdu <= 0.0:
                    s.staig = f(f(f(s.stvwtg * s.saws) * s.pltpop) * f(0.0001))
                else:
                    if s.cumdu <= s.fsdu:
                        s.staig = f(f(f(s.stvwtg * s.saws) * s.pltpop) * f(0.0001))
                        s.staiss = f(s.stai + s.staig)
                        if f(s.pstart[s.mstg] - s.fsdu) > 0.0:
                            s.stais = f(
                                f(s.staiss * f(f(s.cumdu + s.du) - s.fsdu))
                                / f(s.pstart[s.mstg] - s.fsdu)
                            )
                            if s.stais < f(1e-06):
                                s.stais = 0.0
                        else:
                            s.stais = 0.0
                    else:
                        s.staig = 0.0
                        if f(s.pstart[s.mstg] - s.fsdu) > 0.0:
                            s.stais = min(
                                s.stai, f(f(s.staiss * s.du) / f(s.pstart[s.mstg] - s.fsdu))
                            )
                        else:
                            s.stais = 0.0
                    s.stais = min(s.stai, f(s.staiss * s.senstfr))
                s.rtwtgrs = 0.0
                s.grors = f(
                    f(f(f(f(f(s.carbot + s.carbolsd) + s.grolfrt) - s.grolf) - s.grost) - s.groch)
                    - s.grogrpa
                )
                s.rswttmp = f(
                    f(f(f(f(s.rswt + s.grors) + s.grorsgr) - s.senrs) - s.rswph) - s.rtwtgrs
                )
                if s.rswttmp < -f(1e-06):
                    s.grost = max(0.0, f(s.grost - abs(s.rswttmp)))
                    s.grors = f(
                        f(
                            f(f(f(f(s.carbot + s.carbolsd) + s.grolfrt) - s.grolf) - s.grost)
                            - s.groch
                        )
                        - s.grogrpa
                    )
                    s.rswttmp = f(
                        f(f(f(f(s.rswt + s.grors) + s.grorsgr) - s.senrs) - s.rswph) - s.rtwtgrs
                    )
                    s.grolf = max(0.0, f(s.grolf - abs(s.rswttmp)))
                    s.grors = f(
                        f(
                            f(f(f(f(s.carbot + s.carbolsd) + s.grolfrt) - s.grolf) - s.grost)
                            - s.groch
                        )
                        - s.grogrpa
                    )
                    s.rswttmp = f(
                        f(f(f(f(s.rswt + s.grors) + s.grorsgr) - s.senrs) - s.rswph) - s.rtwtgrs
                    )
                    s.grogrpa = max(0.0, f(s.grogrpa - abs(s.rswttmp)))
                    s.grors = f(
                        f(
                            f(f(f(f(s.carbot + s.carbolsd) + s.grolfrt) - s.grolf) - s.grost)
                            - s.groch
                        )
                        - s.grogrpa
                    )
                    s.rswttmp = f(
                        f(f(f(f(s.rswt + s.grors) + s.grorsgr) - s.senrs) - s.rswph) - s.rtwtgrs
                    )
                s.grors = f(
                    f(
                        f(
                            f(f(f(f(s.carbot + s.carbolsd) + s.grolfrt) + s.senlfgrs) - s.grolf)
                            - s.grost
                        )
                        - s.groch
                    )
                    - s.grogrpa
                )
                s.rtwtgrs = 0.0
                if f(f(f(f(f(s.lfwt + s.grolf) + s.stwt) + s.chwt) + s.grost) + s.groch) > 0.0:
                    s.tvr1 = f(
                        f(f(s.rswt + s.grors) - s.senrs)
                        / f(
                            f(
                                f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
                                + f(f(f(s.stwt + s.grost) + s.chwt) + s.groch)
                            )
                            + f(s.rswt + s.grors)
                        )
                    )
                if s.tvr1 < 0.0 and s.tvr1 > -f(1e-07):
                    s.tvr1 = 0.0
                if s.tvr1 > f(s.rspcx / 100.0):
                    s.tvr2 = f(f(s.rswt + s.grors) - s.senrs)
                    s.tvr3 = f(
                        f(
                            f(s.rspcx / 100.0)
                            * f(
                                f(
                                    f(
                                        f(
                                            f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
                                            + s.stwt
                                        )
                                        + s.chwt
                                    )
                                    + s.grost
                                )
                                + s.groch
                            )
                        )
                        / f(1.0 - f(s.rspcx / 100.0))
                    )
                    s.rtwtgrs = f(s.tvr2 - s.tvr3)
                    if (
                        f(f(f(f(f(s.lfwt + s.grolf) + s.stwt) + s.chwt) + s.grost) + s.groch) > 0.0
                        and f(
                            f(
                                f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
                                + f(f(f(s.stwt + s.grost) + s.chwt) + s.groch)
                            )
                            + f(f(f(s.rswt + s.grors) - s.senrs) - s.rtwtgrs)
                        )
                        > 0.0
                    ):
                        s.tvr5 = f(
                            f(f(f(s.rswt + s.grors) - s.senrs) - s.rtwtgrs)
                            / f(
                                f(
                                    f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
                                    + f(f(f(s.stwt + s.grost) + s.chwt) + s.groch)
                                )
                                + f(f(f(s.rswt + s.grors) - s.senrs) - s.rtwtgrs)
                            )
                        )
                    else:
                        s.tvr5 = 0.0
                if s.rstage >= f(8.2):
                    s.rtwtgrs = 0.0
                s.grorsprm = 0.0
                s.grorspm = 0.0
                if (
                    s.lsphedu > s.pstart[s.mstg]
                    and f(s.cumdu + s.du) > s.pstart[s.mstg]
                    and (s.cumdu < s.pstart[s.mstg])
                ):
                    s.grorsprm = f(
                        f(f(f(f(s.carbot + s.carbolsd) - s.grolf) - s.grost) * s.timeneed)
                        - s.grogrpa
                    )
                    s.grorspm = f(s.grors - s.grorsprm)
                elif s.cumdu >= s.pstart[s.mstg]:
                    s.grorspm = s.carbopm
                s.tnumg = 0.0
                if s.lnum > s.ti1lf and s.lnum > 0.0:
                    if s.lnum < f(s.ti1lf + 3):
                        s.tnumiff = 1.0
                    elif (
                        s.lnum >= f(s.ti1lf + 3)
                        and s.lnum < f(s.ti1lf + 4)
                        or s.lnum >= f(s.ti1lf + 4)
                        and s.lnum < f(s.ti1lf + 5)
                        or s.lnum >= f(s.ti1lf + 5)
                        and s.lnum < f(s.ti1lf + 6)
                        or s.lnum >= f(s.ti1lf + 6)
                        and s.lnum < f(s.ti1lf + 7)
                    ):
                        s.tnumiff = 1.5
                    if f(s.cumdu + s.du) < s.tilpedu:
                        s.tnumg = f(f(f(s.dulf / s.phint) * s.tnumiff) * min(s.wft, s.nft))
                    else:
                        s.tnumg = 0.0
                s.tnumg = f(s.tnumg * s.tifac)
                s.canhtg = 0.0
                if s.rstage < 7.0:
                    s.canhtg = f(s.serx * s.du)
            s.rtwtg = 0.0
            s.rtresp = 0.0
            s.rtwtg = f(f(f(s.carbor + s.rtwtgrs) + s.seedrsavr) * f(1.0 - s.rresp))
            s.rtresp = f(f(f(s.carbor + s.rtwtgrs) + s.seedrsavr) * s.rresp)
            s.rtwtgl = [0.0] * 21
            s.rtwtsl = [0.0] * 21
            s.rtwtul = [0.0] * 21
            s.rtnsl = [0.0] * 21
            if s.germfr > 0.0 or s.gestage >= 0.5:
                if s.iswwat != "N":
                    s.lrtip = csidlayr(s.nlayr, s.dlayr, s.rtdep)
                    if s.lrtip > 1:
                        s.swprtip = s.swp[s.lrtip]
                    else:
                        s.swprtip = min(
                            s.swp[2],
                            f(
                                s.swp[2]
                                - f(
                                    f(f(s.dlayr[1] - s.rtdep) / s.dlayr[1]) * f(s.swp[2] - s.swp[1])
                                )
                            ),
                        )
                    s.wfrg = 1.0
                    if s.wfrgu > 0.0:
                        s.wfrg = max(0.0, min(1.0, f(s.swprtip / s.wfrgu)))
                else:
                    s.wfrg = 1.0
                s.rtdepg = 0.0
                if s.iswwat != "N":
                    s.rtdepg = f(
                        f(
                            f(f(f(s.tt * s.rdgs) / s.stday) * s.germfr)
                            * f(sqrt(max(f(0.3), s.shf[s.lrtip])))
                        )
                        * s.wfrg
                    )
                else:
                    s.rtdepg = f(f(f(s.tt * s.rdgs) / s.stday) * s.germfr)
                s.l = 0
                s.cumdep = 0.0
                s.rtdeptmp = f(s.rtdep + s.rtdepg)
                while s.cumdep <= s.rtdeptmp and s.l < s.nlayr:
                    s.l = s.l + 1
                    s.cumdep = f(s.cumdep + s.dlayr[s.l])
                    if s.iswwat != "N" and s.wfrgu > 0.0:
                        s.wfrg = min(1.0, max(f(0.1), f(s.swp[s.l] / s.wfrgu)))
                    else:
                        s.wfrg = 1.0
                    if s.iswnit != "N" and s.ncrg > 0.0:
                        s.nfrg = min(
                            1.0, max(f(0.1), f(f(s.no3left[s.l] + s.nh4left[s.l]) / s.ncrg))
                        )
                    else:
                        s.nfrg = 1.0
                    s.rldf[s.l] = f(f(min(s.wfrg, s.nfrg) * s.shf[s.l]) * s.dlayr[s.l])
                if s.l > 0 and s.cumdep > s.rtdeptmp:
                    s.rldf[s.l] = f(
                        s.rldf[s.l] * f(1.0 - f(f(s.cumdep - s.rtdeptmp) / s.dlayr[s.l]))
                    )
                s.nlayrroot = s.l
                s.senrtg = 0.0
                s.senrtggf = 0.0
                for l_index in range(1, s.nlayrroot + 1):
                    s.l = l_index
                    s.rtwtsl[s.l] = f(f(f(s.rtwtl[s.l] * f(s.rsen / 100.0)) * s.tt) / s.stday)
                    if s.rtwt > 0.0:
                        s.rtwtul[s.l] = f(f(s.rtwtl[s.l] * s.grolfrt) / s.rtwt)
                    s.senrtg = f(s.senrtg + s.rtwtsl[s.l])
                    if s.iswnit != "N":
                        s.rtnsl[s.l] = f(s.rtwtsl[s.l] * s.ranc)
                    else:
                        s.rtnsl[s.l] = 0.0
                if s.cumdu >= s.sgphasedu[2] and s.cumdu < s.pstart[s.mstg]:
                    s.senrtggf = s.senrtg
                s.trldf = 0.0
                for l_index in range(1, s.nlayrroot + 1):
                    s.l = l_index
                    s.trldf = f(s.trldf + s.rldf[s.l])
                if s.trldf > 0.0:
                    for l_index in range(1, s.nlayrroot + 1):
                        s.l = l_index
                        s.rtwtgl[s.l] = f(f(s.rldf[s.l] / s.trldf) * s.rtwtg)
            s.ah2oprofile = 0.0
            s.h2oprofile = 0.0
            s.ah2orootzone = 0.0
            s.h2orootzone = 0.0
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.ah2oprofile = f(
                    s.ah2oprofile + f(f(f(s.sw[s.l] - s.ll[s.l]) * s.dlayr[s.l]) * 10.0)
                )
                s.h2oprofile = f(s.h2oprofile + f(f(s.sw[s.l] * s.dlayr[s.l]) * 10.0))
                if s.rlv[s.l] > 0.0:
                    s.ah2orootzone = f(
                        s.ah2orootzone + f(f(f(s.sw[s.l] - s.ll[s.l]) * s.dlayr[s.l]) * 10.0)
                    )
                    s.h2orootzone = f(s.h2orootzone + f(f(s.sw[s.l] * s.dlayr[s.l]) * 10.0))
            s.grainngu = 0.0
            s.grainngl = 0.0
            s.grainngr = 0.0
            s.grainngs = 0.0
            if s.iswnit != "N":
                s.andem = 0.0
                s.rndem = 0.0
                s.lndem = 0.0
                s.sndem = 0.0
                s.seednuse = 0.0
                s.seednuse2 = 0.0
                s.rsnused = 0.0
                s.sno3profile = 0.0
                s.snh4profile = 0.0
                s.sno3rootzone = 0.0
                s.snh4rootzone = 0.0
                s.trlv = 0.0
                for l_index in range(1, s.nlayr + 1):
                    s.l = l_index
                    s.trlv = f(s.trlv + s.rlv[s.l])
                    s.fac[s.l] = f(10.0 / f(s.bd[s.l] * s.dlayr[s.l]))
                    s.sno3[s.l] = f(s.no3left[s.l] / s.fac[s.l])
                    s.snh4[s.l] = f(s.nh4left[s.l] / s.fac[s.l])
                    s.sno3profile = f(s.sno3profile + s.sno3[s.l])
                    s.snh4profile = f(s.snh4profile + s.snh4[s.l])
                    if s.rlv[s.l] > 0.0:
                        s.sno3rootzone = f(s.sno3rootzone + s.sno3[s.l])
                        s.snh4rootzone = f(s.snh4rootzone + s.snh4[s.l])
                s.grainndem = 0.0
                if s.gnopd > 0.0 and s.cumdu < s.pstart[s.mstg]:
                    s.grainndem = min(
                        f(s.grogrpa * f(s.gnpcmx / 100.0)),
                        f(f(s.tfgn * s.grogrp) * f(s.gnpcs / 100.0)),
                    )
                s.lndem = f(
                    f(
                        f(s.grolf * s.lncx)
                        + f(
                            f(f(s.lfwt - s.senlfg) - s.senlfgrs)
                            * max(0.0, f(s.ntupf * f(s.lncx - s.lanc)))
                        )
                    )
                    - s.grolfrtn
                )
                s.sndem = f(
                    f(max(0.0, s.grost) * s.sncx)
                    + f(f(s.stwt - s.senstg) * max(0.0, f(s.ntupf * f(s.sncx - s.sanc))))
                )
                s.rndem = f(
                    f(s.rtwtg * s.rncx)
                    + f(
                        f(f(s.rtwt - s.senrtg) - s.grolfrt)
                        * max(0.0, f(s.ntupf * f(s.rncx - s.ranc)))
                    )
                )
                if s.rtwt <= 0.0:
                    s.seednuse = max(
                        0.0,
                        min(
                            s.seedn,
                            f(f(s.lndem + s.sndem) + s.rndem),
                            f(f(s.seedni / s.sddur) * f(s.tt / s.stday)),
                        ),
                    )
                else:
                    s.seednuse = max(
                        0.0,
                        min(
                            s.seedn,
                            f(0.5 * f(f(s.lndem + s.sndem) + s.rndem)),
                            f(f(s.seedni / s.sddur) * f(s.tt / s.stday)),
                        ),
                    )
                s.rsnused = min(f(f(f(s.grainndem + s.lndem) + s.sndem) + s.rndem), s.rsn)
                s.andem = f(
                    f(s.pltpop * 10.0)
                    * f(
                        f(f(f(f(s.grainndem + s.lndem) + s.sndem) + s.rndem) - s.seednuse)
                        - s.rsnused
                    )
                )
                s.wfnu = 1.0
                s.nupap = 0.0
                s.rno3u = [0.0] * 21
                s.rnh4u = [0.0] * 21
                for l_index in range(1, s.nlayr + 1):
                    s.l = l_index
                    if s.rlv[s.l] > 0.0:
                        s.nlayrroot = s.l
                        s.fnh4 = f(1.0 - f(exp(f(f(-f(0.08) * f(1.0 + s.nupnf)) * s.nh4left[s.l]))))
                        s.fno3 = f(1.0 - f(exp(f(f(-f(0.08) * f(1.0 + s.nupnf)) * s.no3left[s.l]))))
                        if s.no3left[s.l] <= s.no3mn:
                            s.fno3 = 0.0
                        s.fno3 = min(s.fno3, 1.0)
                        if s.nh4left[s.l] <= s.nh4mn:
                            s.fnh4 = 0.0
                        s.fnh4 = min(s.fnh4, 1.0)
                        if s.sw[s.l] <= s.dul[s.l]:
                            s.wfnu = f(f(s.sw[s.l] - s.ll[s.l]) / f(s.dul[s.l] - s.ll[s.l]))
                        else:
                            s.wfnu = f(
                                1.0 - f(f(s.sw[s.l] - s.dul[s.l]) / f(s.sat[s.l] - s.dul[s.l]))
                            )
                            s.wfnu = 1.0
                        s.wfnu = max(s.wfnu, 0.0)
                        s.tvr2 = f(f(1.0 + s.nupwf) * f(s.wfnu * s.wfnu))
                        s.rfac = f(f(f(s.rlv[s.l] * s.tvr2) * s.dlayr[s.l]) * 100.0)
                        s.rno3u[s.l] = f(f(f(s.rfac * s.fno3) * s.rtnup) * f(1.0 + s.nupcf))
                        s.rnh4u[s.l] = f(f(f(s.rfac * s.fnh4) * s.rtnup) * f(1.0 + s.nupcf))
                        s.rno3u[s.l] = max(0.0, s.rno3u[s.l])
                        s.rnh4u[s.l] = max(0.0, s.rnh4u[s.l])
                        s.nupap = f(f(s.nupap + s.rno3u[s.l]) + s.rnh4u[s.l])
                if s.andem > 0:
                    s.nupratio = f(s.nupap / s.andem)
                else:
                    if s.nupap > 0.0:
                        s.nupratio = 10.0
                    else:
                        s.nupratio = 0.0
                s.nuf = 1.0
                if s.nupap > 0.0:
                    s.nuf = min(1.0, f(s.andem / s.nupap))
                s.uno3 = [0.0] * 21
                s.unh4 = [0.0] * 21
                s.nupd = 0.0
                s.nupad = 0.0
                for l_index in range(1, s.nlayrroot + 1):
                    s.l = l_index
                    s.uno3[s.l] = f(s.rno3u[s.l] * s.nuf)
                    s.unh4[s.l] = f(s.rnh4u[s.l] * s.nuf)
                    if s.fac[s.l] <= 0.0:
                        s.xmin = 0.0
                    else:
                        s.xmin = f(s.no3mn / s.fac[s.l])
                    s.uno3[s.l] = max(0.0, min(s.uno3[s.l], f(s.sno3[s.l] - s.xmin)))
                    if s.fac[s.l] <= 0.0:
                        s.xmin = 0.0
                    else:
                        s.xmin = f(s.nh4mn / s.fac[s.l])
                    s.xmin = f(s.nh4mn / s.fac[s.l])
                    s.unh4[s.l] = max(0.0, min(s.unh4[s.l], f(s.snh4[s.l] - s.xmin)))
                    s.nupad = f(f(s.nupad + s.uno3[s.l]) + s.unh4[s.l])
                if s.pltpop > f(1e-06):
                    s.nupd = f(s.nupad / f(s.pltpop * 10.0))
                else:
                    s.nupd = 0.0
                s.seednuse2 = 0.0
                if s.rtwt > 0.0 and s.iswnit != "N":
                    s.seednuse2 = max(
                        0.0,
                        min(
                            f(s.seedn - s.seednuse),
                            f(
                                f(
                                    f(
                                        f(f(f(s.grainndem + s.lndem) + s.sndem) + s.rndem)
                                        - s.rsnused
                                    )
                                    - s.seednuse
                                )
                                - s.nupd
                            ),
                            f(f(s.seedni / s.sddur) * f(s.tt / s.stday)),
                        ),
                    )
                else:
                    s.seednuse2 = 0.0
                s.seednuse = f(s.seednuse + s.seednuse2)
                s.nuleft = f(f(s.seednuse + s.rsnused) + s.nupd)
                s.lnuse = [0.0] * 3
                s.snuse = [0.0] * 3
                s.rnuse = [0.0] * 3
                s.grainngu = min(s.nuleft, s.grainndem)
                s.nuleft = f(s.nuleft - s.grainngu)
                s.lnuse[1] = min(s.nuleft, f(s.grolf * s.lncm))
                s.nuleft = f(s.nuleft - s.lnuse[1])
                s.rnuse[1] = min(s.nuleft, f(s.rtwtg * s.rncm))
                s.nuleft = f(s.nuleft - s.rnuse[1])
                s.snuse[1] = min(s.nuleft, f(s.grost * s.sncm))
                s.nuleft = f(s.nuleft - s.snuse[1])
                s.lnuse[2] = min(s.nuleft, f(s.lndem - s.lnuse[1]))
                s.nuleft = f(s.nuleft - s.lnuse[2])
                if s.nuleft > 0.0 and f(f(f(s.sndem - s.snuse[1]) + s.rndem) - s.rnuse[1]) > 0.0:
                    if s.nuleft >= f(f(s.sndem - s.snuse[1]) + f(s.rndem - s.rnuse[1])):
                        s.snuse[2] = f(s.sndem - s.snuse[1])
                        s.rnuse[2] = f(s.rndem - s.rnuse[1])
                        s.nuleft = f(f(s.nuleft - s.snuse[2]) - s.rnuse[2])
                    else:
                        s.snuse[2] = f(
                            f(s.nuleft * f(s.sndem - s.snuse[1]))
                            / f(f(s.sndem - s.snuse[1]) + f(s.rndem - s.rnuse[1]))
                        )
                        s.rnuse[2] = f(
                            f(s.nuleft * f(s.rndem - s.rnuse[1]))
                            / f(f(s.sndem - s.snuse[1]) + f(s.rndem - s.rnuse[1]))
                        )
                        s.nuleft = f(f(s.nuleft - s.snuse[2]) - s.rnuse[2])
                s.lnuse[0] = f(s.lnuse[1] + s.lnuse[2])
                s.snuse[0] = f(s.snuse[1] + s.snuse[2])
                s.rnuse[0] = f(s.rnuse[1] + s.rnuse[2])
                s.nusefac = f(s.nlabpc / 100.0)
                s.npoolr = max(0.0, f(f(f(s.rtwt - s.senrtg) * f(s.ranc - s.rncm)) * s.nusefac))
                s.npooll = max(
                    0.0, f(f(f(f(s.lfwt - s.senlfg) - s.senlfgrs) * f(s.lanc - s.lncm)) * s.nusefac)
                )
                s.npools = max(0.0, f(f(f(s.stwt - s.senstg) * f(s.sanc - s.sncm)) * s.nusefac))
                s.grainngr = 0.0
                s.grainngl = 0.0
                s.grainngs = 0.0
                s.grainndemlsr = max(0.0, f(f(s.grainndem - s.grainngrs) - s.grainngu))
                s.grainngs = min(s.npools, f(s.grainndemlsr - s.grainngr))
                s.grainngl = min(s.npooll, f(f(s.grainndemlsr - s.grainngr) - s.grainngs))
                s.stemngl = 0.0
                if s.cumdu < s.sgphasedu[2] and s.lanc > s.lncm and s.sanc < s.sncm:
                    s.stemngl = min(
                        f(f(f(0.01) * s.lfwt) * f(s.lanc - s.lncm)),
                        f(f(f(f(s.sncm - s.sanc) * f(s.stwt + s.grost)) - s.stemn) - s.snuse[0]),
                    )
            s.grorsgr = 0.0
            if s.iswnit == "N":
                s.grogr = s.grogrpa
            else:
                if s.gnpcmn <= 0.0:
                    s.grogr = s.grogrpa
                else:
                    s.grwttmp = f(s.grwt + s.grogrpa)
                    s.grainntmp = f(
                        s.grainn
                        + f(
                            f(f(f(s.grainngu + s.grainngr) + s.grainngl) + s.grainngs) + s.grainngrs
                        )
                    )
                    if s.grwttmp > f(1e-06):
                        if f(f(s.grainntmp / s.grwttmp) * 100.0) < s.gnpcmn:
                            s.grwttmp = f(s.grainntmp * f(100.0 / s.gnpcmn))
                        s.grogr = f(s.grwttmp - s.grwt)
                        s.grorsgr = f(s.grogrpa - s.grogr)
                        s.nlimit = s.nlimit + 1
                    else:
                        s.grogr = s.grogrpa
            s.senwalg = [0.0] * 21
            s.sennalg = [0.0] * 21
            s.sencalg = [0.0] * 21
            s.senlalg = [0.0] * 21
            s.senwags = 0.0
            s.sencags = 0.0
            s.senlags = 0.0
            s.sennags = 0.0
            s.senwalg[0] = f(f(s.sentoplitterg * s.pltpop) * 10.0)
            s.sencalg[0] = f(s.senwalg[0] * f(0.4))
            s.senlalg[0] = f(
                f(f(f(f(s.senlfg * s.lligpc) / 100) + f(f(s.senstg * s.sligpc) / 100)) * s.pltpop)
                * 10.0
            )
            s.sennalg[0] = f(f(f(f(s.sennlfg + s.sennstg) * s.senfr) * s.pltpop) * 10.0)
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.senwalg[s.l] = f(f(s.rtwtsl[s.l] * s.pltpop) * 10.0)
                s.sennalg[s.l] = f(f(s.rtnsl[s.l] * s.pltpop) * 10.0)
                s.sencalg[s.l] = f(s.senwalg[s.l] * f(0.4))
                s.senlalg[s.l] = f(f(s.senwalg[s.l] * s.rligpc) / 100.0)
                s.senwags = f(s.senwags + s.senwalg[s.l])
                s.sencags = f(s.sencags + s.sencalg[s.l])
                s.senlags = f(s.senlags + s.senlalg[s.l])
                s.sennags = f(s.sennags + s.sennalg[s.l])
            if s.established != "Y" and s.lai > 0.0:
                s.established = "Y"
