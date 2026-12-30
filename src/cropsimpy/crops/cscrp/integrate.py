"""State updates and balances of Plant/CROPSIM/CRP_Integrate.for."""

from cropsimpy.core.dates import cstimdif, from_yrdoy
from cropsimpy.core.fortran import f_fmt, i_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import exp


def integrate(s):
    """Integrate growth and recompute stress factors after soil integration."""
    if s.yeardoy >= s.plyeardoy:
        for l_index in range(1, s.lnumsg + 1):
            s.l = l_index
            s.lagedu[s.l] = f(s.lagedu[s.l] + s.dulf)
            s.lagep[s.l] = f(s.lagep[s.l] + s.lnumg)
        if s.lnumg > 0.0 and s.lnumsg < 500:
            s.lagep[s.lnumsg + 1] = f(s.lagep[s.lnumsg + 1] + max(0.0, f(s.lnumg - s.lnumneed)))
            s.lagedu[s.lnumsg + 1] = f(
                s.lagedu[s.lnumsg + 1] + f(f(s.dulf * max(0.0, f(s.lnumg - s.lnumneed))) / s.lnumg)
            )
        if s.yeardoy >= s.plyeardoy:
            s.carboc = f(s.carboc + max(0.0, f(s.carbobeg + s.carboadj)))
            s.resprc = f(s.resprc + s.rtresp)
            s.resptc = 0.0
            s.respc = f(s.resprc + s.resptc)
            if s.cumdu >= s.sgphasedu[2] and s.cumdu < s.pstart[s.mstg]:
                s.respgf = f(s.respgf + s.rtresp)
                s.carbogf = f(s.carbogf + max(0.0, f(s.carbobeg + s.carboadj)))
            s.lfwt = f(f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs) - s.lwph)
            s.lwphc = f(s.lwphc + s.lwph)
            if s.lfwt < -f(1e-08):
                warning(
                    "CSCRP",
                    [f"Leaf weight less than 0! Weight of {f_fmt(s.lfwt, 4, 1)} reset to zero"],
                )
                s.lfwt = 0.0
            s.rswt = f(f(f(f(f(s.rswt + s.grors) + s.grorsgr) - s.senrs) - s.rswph) - s.rtwtgrs)
            s.rswphc = f(s.rswphc + s.rswph)
            if s.pstart[s.mstg] > 0.0:
                s.llrswt = min(
                    s.rswt,
                    f(
                        f(f(f(s.lfwt * f(1.0 - s.lshfr)) * f(s.rspclx / 100.0)) * s.cumdu)
                        / s.pstart[s.mstg]
                    ),
                )
            if s.pstart[s.mstg] > 0.0:
                s.lshrswt = min(
                    f(s.rswt - s.llrswt),
                    f(f(f(f(s.lfwt * s.lshfr) * f(s.rspclx / 100.0)) * s.cumdu) / s.pstart[s.mstg]),
                )
            if f(s.stwt + s.chwt) > 0.0:
                s.strswt = f(f(f(f(s.rswt - s.llrswt) - s.lshrswt) * s.stwt) / f(s.stwt + s.chwt))
                s.chrswt = f(f(f(f(s.rswt - s.llrswt) - s.lshrswt) * s.chwt) / f(s.stwt + s.chwt))
            else:
                s.strswt = f(f(s.rswt - s.llrswt) - s.lshrswt)
                s.chrswt = 0.0
            if s.rswt < 0.0 and abs(s.rswt) > f(1e-06):
                warning(
                    "CSCRP", [f"Reserves weight reset to zero.Weight was {f_fmt(s.rswt, 12, 9)}"]
                )
                s.rswt = 0.0
            s.rswtx = max(s.rswtx, s.rswt)
            s.stwt = f(f(f(f(s.stwt + s.grost) - s.senstg) - s.senstgrs) - s.swph)
            if s.stwt < f(1e-06):
                s.stwt = 0.0
            s.swphc = f(s.swphc + s.swph)
            s.stvwt = f(s.stvwt + s.stvwtg)
            s.grwt = f(f(s.grwt + s.grogr) - s.gwph)
            s.gwphc = f(s.gwphc + s.gwph)
            s.chwt = f(s.chwt + s.groch)
            s.sentoplitter = f(s.sentoplitter + s.sentoplitterg)
            s.sentopretained = f(
                f(s.sentopretained + f(f(f(s.senlfg + s.senstg) + s.senrs) * f(1.0 - s.senfr)))
                - s.dwrph
            )
            s.dwrphc = f(s.dwrphc + s.dwrph)
            s.sencl[0] = f(s.sencl[0] + f(s.sentoplitterg * f(0.4)))
            s.senll[0] = f(
                s.senll[0]
                + f(f(f(f(s.senlfg * s.lligpc) / 100) + f(f(s.senstg * s.sligpc) / 100)) * s.senfr)
            )
            s.rtwt = 0.0
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.rtwtl[s.l] = f(f(f(s.rtwtl[s.l] + s.rtwtgl[s.l]) - s.rtwtsl[s.l]) - s.rtwtul[s.l])
                s.senwl[s.l] = f(s.senwl[s.l] + s.rtwtsl[s.l])
                s.sencl[s.l] = f(s.sencl[s.l] + f(s.rtwtsl[s.l] * f(0.4)))
                s.senll[s.l] = f(s.senll[s.l] + f(f(s.rtwtsl[s.l] * s.rligpc) / 100.0))
                s.rtwt = f(s.rtwt + s.rtwtl[s.l])
                s.senroot = f(s.senroot + s.rtwtsl[s.l])
                s.sencs = f(s.sencs + f(s.rtwtsl[s.l] * f(0.4)))
                s.senls = f(s.senls + f(f(s.rtwtsl[s.l] * s.rligpc) / 100.0))
        s.seedrs = max(0.0, f(f(s.seedrs - s.carbolsd) - s.seedrsavr))
        if s.cflsdrsmsg != "Y" and s.seedrs <= 0.0 and (s.lnum < 4.0):
            s.cflsdrsmsg = "Y"
            if s.lai <= 0.0:
                warning(
                    "CSCRP",
                    [
                        "No seed reserves to initiate leaf growth",
                        f"  Initial seed reserves,seedrate {f_fmt(s.seedrsi, 8, 3)}{f_fmt(s.sdrate, 6, 1)}",
                        f"  Reserves %,plant population    {f_fmt(s.sdrspc, 8, 3)}{f_fmt(s.pltpop, 6, 1)}",
                    ],
                )
                s.seedrs = f(s.seedrs + s.seedrsi)
            else:
                warning(
                    "CSCRP",
                    [
                        f"Seed reserves all used but leaf number only {f_fmt(s.lnum, 3, 1)}",
                        "For good establishment seed reserves should last to lf 4",
                        "Maybe seeds too small or specific leaf area set too low",
                    ],
                )
        s.seeduse = f(f(s.seeduse + s.carbolsd) + s.seedrsavr)
        s.seeduser = f(s.seeduser + s.seedrsavr)
        s.seeduset = f(s.seeduset + s.carbolsd)
        s.seedrsav = s.seedrs
        s.rswtpm = f(s.rswtpm + s.grorspm)
        s.sengf = f(f(s.sengf + s.senrtggf) + s.sentoplitterggf)
        if s.gnopd > 0.0:
            s.gwud = f(s.grwt / s.gnopd)
        if f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) > 0.0:
            s.hiad = f(
                f(s.grwt / f(1.0 - f(s.gmpch / 100.0)))
                / f(f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) + s.sentopretained)
            )
        if s.rtwt > 0.0:
            s.shrtd = f(f(f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) + s.sentopretained) / s.rtwt)
        if f(f(s.lfwt + s.stwt) + s.chwt) > 0.0:
            s.rscd = f(s.rswt / f(f(f(s.lfwt + s.stwt) + s.chwt) + s.rswt))
        if s.rscd < 0.0 and s.rscd > -f(1e-07):
            s.rscd = 0.0
        s.rscx = max(s.rscx, s.rscd)
        for l_index in range(1, int(f(s.tnum + 1)) + 1):
            s.l = l_index
            if f(s.tnum - float(s.l - 1)) > 0.0 and f(s.pla - s.senla) > 0.0:
                s.tlas[s.l] = f(
                    s.tlas[s.l] + f(f(s.plas * f(s.tla[s.l] - s.tlas[s.l])) / f(s.pla - s.senla))
                )
        if s.dulf > 0.0:
            for l_index in range(1, s.lnumsg + 1 + 1):
                s.l = l_index
                if s.lnumsg < 500 and f(s.plagtp[1] + s.plagtp[2]) > 0.0:
                    s.latl[1][s.l] = f(
                        s.latl[1][s.l]
                        + f(
                            s.plaglf[s.l]
                            * f(f(s.plagt[1] + s.plagt[2]) / f(s.plagtp[1] + s.plagtp[2]))
                        )
                    )
            s.pla = f(f(s.pla + s.plagt[1]) + s.plagt[2])
            s.plax = max(s.plax, s.pla)
            s.lap[s.lnumsg] = f(s.lap[s.lnumsg] + s.plagt[1])
            if s.lnumsg < 500:
                s.lap[s.lnumsg + 1] = f(s.lap[s.lnumsg + 1] + s.plagt[2])
            for l_index in range(1, int(f(s.tnum + 1)) + 1):
                s.l = l_index
                if s.tnum >= 1.0 or f(s.tnum - float(s.l - 1)) > 0.0:
                    s.tla[s.l] = f(s.tla[s.l] + s.tlag[s.l])
            if s.lcnum < 500:
                if s.plagt[1] > 0.0:
                    s.lcnum = s.lcnum + 1
                    s.lcoa[s.lcnum] = s.plagt[1]
                if s.lcnum < 500 and s.plagt[2] > f(0.0001):
                    s.lcnum = s.lcnum + 1
                    s.lcoa[s.lcnum] = s.plagt[2]
                else:
                    if s.lcnum > 0:
                        s.lcoa[s.lcnum] = f(s.lcoa[s.lcnum] + s.plagt[2])
            else:
                s.lcoa[s.lcnum] = f(f(s.lcoa[s.lcnum] + s.plagt[1]) + s.plagt[2])
        s.senla = f(s.senla + s.plas)
        s.senlalitter = f(s.senlalitter + f(s.plas * s.senfr))
        s.senlaretained = f(s.senlaretained + f(s.plas * f(1.0 - s.senfr)))
        s.laphc = f(s.laphc + s.laph)
        s.plastmp = f(s.plas - s.plasp)
        if s.lnumsg > 0 and s.plastmp > 0:
            for l_index in range(1, s.lnumsg + 1):
                s.l = l_index
                if f(s.lap[s.l] - s.laps[s.l]) > s.plastmp:
                    s.laps[s.l] = f(s.laps[s.l] + s.plastmp)
                    s.plastmp = 0.0
                else:
                    s.plastmp = f(s.plastmp - f(s.lap[s.l] - s.laps[s.l]))
                    s.laps[s.l] = s.lap[s.l]
                if s.plastmp <= 0.0:
                    break
            s.plastmp2 = max(0.0, s.plas)
            for l_index in range(1, s.lcnum + 1):
                s.l = l_index
                if f(s.lcoa[s.l] - s.lcoas[s.l]) > s.plastmp2:
                    s.lcoas[s.l] = f(s.lcoas[s.l] + s.plastmp2)
                    s.plastmp2 = 0.0
                else:
                    s.plastmp2 = f(s.plastmp2 - f(s.lcoa[s.l] - s.lcoas[s.l]))
                    s.lcoas[s.l] = s.lcoa[s.l]
                if s.plastmp2 <= 0.0:
                    break
        if s.lnumsg > 0 and s.laph > 0:
            for l_index in range(1, s.lnumsg + 1):
                s.l = l_index
                if f(s.lap[s.l] - s.laps[s.l]) > 0.0:
                    s.laps[s.l] = f(s.laps[s.l] + f(f(s.lap[s.l] - s.laps[s.l]) * s.hafr))
            for l_index in range(1, s.lcnum + 1):
                s.l = l_index
                if f(s.lcoa[s.l] - s.lcoas[s.l]) > 0.0:
                    s.lcoas[s.l] = f(s.lcoas[s.l] + f(f(s.lcoa[s.l] - s.lcoas[s.l]) * s.hafr))
        s.lapd = max(0.0, f(f(s.pla - s.senla) - s.laphc))
        # The compiled AMAX1 of these two statements gives its second argument when both are
        # zero, as `max` gives its first: with a population of -99 (one that did not fit the
        # temporary file, see `init.planting_cell`) the area index is a negative zero, and so
        # is its maximum. The order of the arguments is what keeps the sign.
        area = f(f(f(f(s.pla - s.senla) - s.laphc) * s.pltpop) * f(0.0001))
        s.lai = max(area, 0.0)
        s.laix = max(s.lai, s.laix)
        s.sla = -99.0
        if s.lfwt > f(1e-06):
            s.sla = f(f(f(s.pla - s.senla) - s.laphc) / f(s.lfwt * f(1.0 - s.lshfr)))
        if s.tsstg <= 0 or s.llstg <= 0:
            s.lshai = f(f(f(f(s.lfwt * s.lshfr) * s.lshav) * s.pltpop) * f(0.0001))
        else:
            if s.rstage <= s.tsstg:
                s.lshai = f(f(f(f(s.lfwt * s.lshfr) * s.lshav) * s.pltpop) * f(0.0001))
            elif s.rstage > s.tsstg and s.rstage < s.llstg:
                s.lshaw = f(s.lshav + f(f(s.lshar - s.lshav) * f(s.rstage - s.tsstg)))
                s.lshai = f(f(f(f(s.lfwt * s.lshfr) * s.lshaw) * s.pltpop) * f(0.0001))
            else:
                s.lshai = f(s.lshai * f(1.0 - f(f(f(s.rsen / 100.0) * s.tt) / s.stday)))
        s.stai = f(f(s.stai + s.staig) - s.stais)
        if s.cumdu > s.pstart[s.iestg] and s.awns > 0.0:
            s.awnai = f(s.awnai + f(f(s.staig * s.awns) / 10.0))
        s.said = f(f(s.stai + s.awnai) + s.lshai)
        s.caid = f(s.lai + s.said)
        s.canht = f(s.canht + s.canhtg)
        s.tnum = min(s.tilnox, max(1.0, f(f(f(s.tnum + s.tnumg) - s.tnumd) - s.tnumloss)))
        s.spnumhc = f(s.spnumhc + s.spnumh)
        if s.lnumsg > 0:
            s.tnuml[s.lnumsg] = s.tnum
        if f(s.tnum - float(int(s.tnum))) > 0.0 and s.tilbirthl[int(f(s.tnum + 1))] <= 0.0:
            if abs(f(s.tnum - s.tnumprev)) > f(1e-06):
                s.tilbirthl[int(s.tnum) + 1] = f(
                    s.lnumprev
                    + f(
                        f(f(float(int(s.tnum)) - s.tnumprev) / f(s.tnum - s.tnumprev))
                        * f(s.lnum - s.lnumprev)
                    )
                )
            else:
                s.tilbirthl[int(s.tnum) + 1] = s.lnumprev
        s.tnumx = max(s.tnumx, s.tnum)
        s.pltpop = f(s.pltpop - s.pltloss)
        if s.pltpop <= 0.0:
            s.cflfail = "Y"
            warning(
                "CSCRP",
                [
                    "Plant population < 0.0 ",
                    f"Plant loss: {f_fmt(s.pltloss, 4, 1)}",
                    "Crop failure assumed",
                ],
            )
        if s.sdepth > 0.0 and s.rtdep <= 0.0:
            s.rtdep = s.sdepth
        s.rtdep = min(f(s.rtdep + s.rtdepg), s.depmax)
        for l_index in range(1, s.nlayr + 1):
            s.l = l_index
            s.rlv[s.l] = f(f(f(s.rtwtl[s.l] * s.rlwr) * s.pltpop) / s.dlayr[s.l])
            if s.l == s.nlayr and s.rlv[s.l] > 0.0 and s.rtslxdate <= 0.0:
                s.rtslxdate = s.yeardoy
        s.nupc = f(s.nupc + s.nupd)
        s.leafnexcess = 0.0
        if s.lanc > s.lncx:
            s.leafnexcess = f(f(f(s.lfwt - s.senlfg) - s.senlfgrs) * f(s.lanc - s.lncx))
        s.leafn = f(
            f(
                f(
                    f(
                        f(f(f(f(s.leafn + s.grolfrtn) + s.lnuse[0]) - s.stemngl) - s.grainngl)
                        - s.sennlfg
                    )
                    - s.sennlfgrs
                )
                - s.lnph
            )
            - s.leafnexcess
        )
        s.lnphc = f(s.lnphc + s.lnph)
        if s.leafn < f(1e-10):
            s.leafn = 0.0
        s.stemnexcess = 0.0
        if s.sanc > s.sncx:
            s.stemnexcess = f(f(f(s.stwt - s.senstg) - s.senstgrs) * f(s.sanc - s.sncx))
        s.stemn = f(
            f(
                f(
                    f(f(f(f(s.stemn + s.stemngl) + s.snuse[0]) - s.grainngs) - s.sennstg)
                    - s.sennstgrs
                )
                - s.snph
            )
            - s.stemnexcess
        )
        s.snphc = f(s.snphc + s.snph)
        if s.stemn < f(1e-10):
            s.stemn = 0.0
        s.rootns = 0.0
        s.senngs = 0.0
        for l_index in range(1, s.nlayr + 1):
            s.l = l_index
            s.sennl[s.l] = f(s.sennl[s.l] + s.rtnsl[s.l])
            s.rootns = f(s.rootns + s.rtnsl[s.l])
            s.senns = f(s.senns + s.rtnsl[s.l])
            s.senngs = f(s.senngs + s.rtnsl[s.l])
        s.rootnexcess = 0.0
        if s.ranc > s.rncx and s.pltpop > 0.0:
            # CRP_Integrate:456-465 reads SENWALG(L) after DO L=1,NLAYR.
            # This is the next (normally zero) slot. The checked DSSAT binary
            # stops if a 20-layer run actually reaches this access.
            layer = s.nlayr + 1
            if layer >= len(s.senwalg):
                raise IndexError(
                    f"CSCRP {s.yeardoy}: SENWALG({layer}) exceeds the upper bound "
                    f"{len(s.senwalg) - 1} in CRP_Integrate.for:465"
                )
            s.rootnexcess = f(
                f(s.rtwt - f(s.senwalg[layer] / f(s.pltpop * 10.0))) * f(s.ranc - s.rncx)
            )
        s.rootn = f(
            f(s.rootn + f(f(f(s.rnuse[0] - s.grainngr) - s.rootns) - s.grolfrtn)) - s.rootnexcess
        )
        s.seedn = f(s.seedn - s.seednuse)
        if s.seedn < f(1e-06):
            s.seedn = 0.0
        s.grainn = f(
            f(
                f(f(f(f(s.grainn + s.grainngu) + s.grainngl) + s.grainngs) + s.grainngr)
                + s.grainngrs
            )
            - s.gnph
        )
        s.rsn = f(
            f(
                f(
                    f(
                        f(
                            f(f(f(f(s.rsn - s.grainngrs) - s.rsnused) - s.sennrs) - s.rsnph)
                            + s.sennlfgrs
                        )
                        + s.sennstgrs
                    )
                    + s.leafnexcess
                )
                + s.stemnexcess
            )
            + s.rootnexcess
        )
        s.rsnphc = f(s.rsnphc + s.rsnph)
        if s.lretsdu > 0.0 and s.lretsdu < s.cumdu:
            s.deadn = f(f(s.deadn + s.sennlfg) + s.sennstg)
        else:
            s.sennl[0] = f(f(f(s.sennl[0] + s.sennlfg) + s.sennstg) + s.sennrs)
        s.hind = 0.0
        if f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn) > 0.0:
            s.hind = f(s.grainn / f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn))
        s.geucum = f(s.geucum + f(s.ttgem * s.wfge))
        if s.geucum < s.pegd:
            s.gestage = min(1.0, f(f(s.geucum / s.pegd) * 0.5))
        else:
            if f(s.pemrg * s.sdepthu) > f(1e-06):
                s.gestage = min(
                    1.0, f(0.5 + f(f(0.5 * f(s.geucum - s.pegd)) / f(s.pemrg * s.sdepthu)))
                )
            else:
                s.gestage = 1.0
        if s.gestageprev < 0.5:
            s.tmeangc = f(s.tmeangc + s.tmean)
            s.gedaysg = f(s.gedaysg + 1)
            s.tmeang = f(s.tmeangc / s.gedaysg)
        if s.gestage >= 0.5:
            if s.gestageprev < 1.0:
                s.tmeanec = f(s.tmeanec + s.tmean)
                s.gedayse = f(s.gedayse + 1)
                s.tmeane = f(s.tmeanec / s.gedayse)
            s.cumdu = f(s.cumdu + s.du)
            s.cumtt = f(s.cumtt + s.tt)
            if s.pstart[s.mstg] > 0.0:
                s.dstage = f(s.cumdu / s.pstart[s.mstg])
            s.rstagep = s.rstage
            if s.gestage >= 0.5:
                for l_index in range(s.hstg, 1 - 1, -1):
                    s.l = l_index
                    if s.cumdu >= s.pstart[s.l] and s.pd[s.l] > 0.0:
                        s.rstage = f(float(s.l) + f(f(s.cumdu - s.pstart[s.l]) / s.pd[s.l]))
                        s.rstage = min(float(s.hstg), s.rstage)
                        break
            if s.gestage >= 1.0:
                if s.eyeardoy <= 0:
                    s.lfgsdu = f(
                        f(s.cumdu - s.du) + f(f(f(s.tt * s.vf) * s.ppfpe) * f(s.germfr - s.emrgfr))
                    )
                    s.lfgscumdu = f(f(f(s.tt * s.vf) * s.df) * s.emrgfr)
                else:
                    s.lfgscumdu = max(0.0, min(f(s.lgphasedu[2] - s.lfgsdu), f(s.lfgscumdu + s.du)))
                if s.lgphasedu[2] > 0.0:
                    s.lstage = max(0.0, min(1.0, f(s.lfgscumdu / s.lgphasedu[2])))
            s.lnum = max(0.0, min(float(500 - 1), f(s.lnum + s.lnumg)))
            s.lnumsg = int(s.lnum) + 1
            if s.lnum >= f(float(500 - 1) + f(0.9)) and s.rstage < 4.0:
                if s.ccountv == 0:
                    warning("CSCRP", ["Maximum leaf number reached on day "])
                s.ccountv = s.ccountv + 1
                if s.ccountv == 50 and s.vreq > 0.0:
                    s.cflfail = "Y"
                    warning(
                        "CSCRP",
                        [
                            "50 days after maximum leaf number ",
                            "Presumably vernalization requirement could not be met ",
                            "Will assume crop failure.",
                        ],
                    )
            s.drf1 = f(1.9)
            s.drf2 = f(0.058)
            s.drf3 = f(3.3)
            s.drstage = max(f(1.1), f(s.drf1 - f(s.drf2 * f(s.lnum - s.drf3))))
            if s.drdat == -99 and s.rstage >= s.drstage:
                s.drdat = s.yeardoy
                s.drdap = max(0, cstimdif(s.plyeardoy, s.yeardoy))
            if s.cumdu > s.sgphasedu[1] and f(s.sgphasedu[2] - s.sgphasedu[1]) > 0.0:
                s.cumdus = max(0.0, min(f(s.sgphasedu[2] - s.sgphasedu[1]), f(s.cumdus + s.du)))
                s.ststage = f(s.cumdus / f(s.sgphasedu[2] - s.sgphasedu[1]))
            if s.gestage < 1.0:
                s.zstage = f(s.gestage * 10.0)
            elif s.gestage >= 1.0 and s.rstage <= 3.0:
                if s.tnum < 2.0:
                    s.zstage = min(20.0, f(10.0 + s.lnum))
                else:
                    s.zstage = min(30.0, f(20.0 + f(s.tnum - 1.0)))
            elif s.rstage > 3.0 and s.rstage <= 7.0:
                s.zstage = f(30.0 + f(10.0 * f(s.rstage - 3.0)))
            elif s.rstage > 7.0 and s.rstage <= 9.0:
                s.zstage = f(10.0 * s.rstage)
            s.gstage = s.zstage
            if int(s.rstage) > 10 or (int(s.rstage) < 0 and s.gestage > 0.5):
                raise ValueError("Invalid CRP_Integrate input at Fortran line 721")
            if f(s.cumdu - s.du) < s.pstart[int(s.rstage)]:
                s.stgyeardoy[int(s.rstage)] = s.yeardoy
                if s.du > 0.0:
                    s.cwadstg[int(s.rstage)] = f(
                        s.cwadprev + f(f(s.duneed / s.du) * f(s.cwad - s.cwadprev))
                    )
                    s.laistg[int(s.rstage)] = f(
                        s.laiprev + f(f(s.duneed / s.du) * f(s.lai - s.laiprev))
                    )
                    s.lnumstg[int(s.rstage)] = f(
                        s.lnumprev + f(f(s.duneed / s.du) * f(s.lnum - s.lnumprev))
                    )
                    s.cnadstg[int(s.rstage)] = f(
                        s.cnadprev + f(f(s.duneed / s.du) * f(s.cnad - s.cnadprev))
                    )
            s.rstagep = max(s.rstagep, 0.0)
            s.l = int(s.rstagep) + 1
            if s.psdat[s.l] <= 0 and s.cumdu >= s.pstart[s.l]:
                s.psdat[s.l] = s.yeardoy
                if s.du > 0.0:
                    s.psdapfr[s.l] = f(f(s.pstart[s.l] - f(s.cumdu - s.du)) / s.du)
                s.psdapfr[s.l] = f(float(s.dap) + s.psdapfr[s.l])
                s.psdap[s.l] = s.dap
                if s.psabv[s.l] == "ADAT" or s.psabv[s.l] == " ADAT":
                    s.adat = s.yeardoy
                    s.adoy = s.doy
                    s.adap = s.dap
                    s.adayfr = s.timeneed
                    s.adapfr = f(float(s.adap) + s.adayfr)
                    s.rswta = f(s.rswt - f(f(1.0 - s.adayfr) * f(s.grors + s.grorsgr)))
                    s.stwta = f(s.stwt - f(f(1.0 - s.adayfr) * f(s.grost - s.senstg)))
                    s.lfwta = f(
                        s.lfwt - f(f(1.0 - s.adayfr) * f(f(s.grolf - s.senlfg) - s.senlfgrs))
                    )
                    s.cwaa = f(f(f(f(s.lfwta + s.stwta) + s.rswta) * s.pltpop) * 10.0)
                    s.lfwaa = f(f(s.lfwta * s.pltpop) * 10.0)
                    s.stwaa = f(f(s.stwta * s.pltpop) * 10.0)
                    s.rswaa = f(f(s.rswta * s.pltpop) * 10.0)
                    s.cnaa = s.cnad
                    if s.cwaa > 0.0:
                        s.cnpca = f(f(s.cnaa / s.cwaa) * 100.0)
                if s.psabv[s.l] == "AEDAT":
                    s.adatend = s.yeardoy
                    s.aedapfr = f(float(s.dap) + s.adayefr)
                    s.rswtae = f(s.rswt - f(f(1.0 - s.adayefr) * f(s.grors + s.grorsgr)))
                    s.lfwtae = f(
                        s.lfwt - f(f(1.0 - s.adayefr) * f(f(s.grolf - s.senlfg) - s.senlfgrs))
                    )
                    s.stwtae = f(s.stwt - f(f(1.0 - s.adayefr) * f(s.grost - s.senstg)))
                    s.tmean20anth = s.tmean20
                    s.srad20anth = s.srad20
                    if f(s.gnopd * s.pltpop) < 100.0:
                        weight = f(f(f(f(s.lfwt + s.stwt) + s.rswt) * s.pltpop) * 10.0)
                        warning(
                            "CSCRP",
                            [
                                "Very few grains set! Failure as a grain crop",
                                f"  Plant population      = {f_fmt(s.pltpop, 6, 1)}",
                                f"  Above ground  (kg/ha) = {f_fmt(weight, 6, 1)}",
                                f"  Grain number coeff    = {f_fmt(s.gnowts, 6, 1)}",
                                f"  Leaf area index       = {f_fmt(s.lai, 6, 1)}",
                            ],
                        )
                if s.psabv[s.l] == "MDAT" or s.l == s.mstg:
                    s.mdat = s.yeardoy
                    s.mdoy = s.doy
                    s.mdap = s.dap
                    s.mdayfr = s.timeneed
                    s.mdapfr = f(float(s.mdap) + s.mdayfr)
                    s.gfdur = f(s.mdapfr - s.gfdapfr)
                if s.psabv[s.l] == "GFDAT":
                    s.gfdapfr = f(float(s.dap) + s.timeneed)
            for l_index in range(1, s.ssnum + 1):
                s.l = l_index
                if s.ssdat[s.l] <= 0 and s.cumdu >= s.ssth[s.l]:
                    s.ssdat[s.l] = s.yeardoy
                    if s.du > 0.0:
                        s.ssdayfr[s.l] = f(f(s.ssth[s.l] - f(s.cumdu - s.du)) / s.du)
                    s.ssdapfr[s.l] = f(float(s.dap) + s.ssdayfr[s.l])
                    s.ssdap[s.l] = s.dap
            if s.stgedat <= 0 and s.cumdu >= s.sgphasedu[2]:
                s.stgedat = s.yeardoy
                if s.du > 0.0:
                    s.stgefr = f(f(s.sgphasedu[2] - f(s.cumdu - s.du)) / s.du)
                s.sgedapfr = f(float(s.dap) + s.stgefr)
                s.stwtsge = s.stwt
                s.lfwtsge = s.lfwt
                s.deadwtsge = s.sentopretained
                s.rtwtsge = s.rtwt
                s.grwtsge = s.grwt
                s.rswtsge = s.rswt
            if s.gyeardoy <= 0.0 and s.germfr > 0.0:
                s.gyeardoy = s.plyeardoy
                s.gdap = s.dap
                s.gdayfr = f(1.0 - s.germfr)
                s.gdapfr = f(float(s.dap) + s.gdayfr)
            if s.eyeardoy <= 0.0 and s.emrgfr > 0.0:
                s.eyeardoy = s.yeardoy
                s.edap = s.dap
                s.edayfr = f(1.0 - s.emrgfr)
                s.edapfr = f(float(s.dap) + s.edayfr)
                s.dae = 0
            if s.tildat <= 0 and s.tnum > 1.0:
                s.tildat = s.yeardoy
                s.tildap = s.dap
            if s.du > 0.0:
                s.vpendfr = max(0.0, min(1.0, f(f(s.vpenddu - s.cumdu) / s.du)))
            else:
                s.vpendfr = 1.0
            s.cumvd = f(f(s.cumvd + f(f(s.tfv * s.germfr) * s.vpendfr)) - s.vdlos)
            if s.vreq > 0.0 and f(s.vreq - s.vbase) > 0.0:
                s.vrnstage = max(0.0, min(1.0, f(f(s.cumvd - s.vbase) / f(s.vreq - s.vbase))))
            else:
                s.vrnstage = 1.0
            if s.cumdu <= s.veenddu:
                s.vf = max(0.0, f(f(1.0 - s.veff) + f(s.veff * s.vrnstage)))
                if f(s.cumdu + s.du) < s.veenddu:
                    s.vfnext = s.vf
                else:
                    s.vfnext = 1.0
            else:
                s.vf = 1.0
                s.vfnext = 1.0
            s.hardays = f(f(s.hardays + f(s.tfh * s.germfr)) - s.hardilos)
            if s.hdur > 1.0:
                s.hstage = min(1.0, f(s.hardays / s.hdur))
            else:
                s.hstage = 1.0
            s.tkill = f(s.tkuh + f(f(s.tkfh - s.tkuh) * s.hstage))
            if s.wfg < f(0.99999):
                s.wsdays = s.wsdays + 1
            if s.nfg < f(0.99999):
                s.nsdays = s.nsdays + 1
            if s.gestage > f(0.1):
                if f(s.cumdu - s.du) < s.pstart[int(s.rstage)]:
                    if int(s.rstage) == 8:
                        s.tmaxgfill = max(s.tmax, s.tmaxgfill)
                    s.tmaxpc = 0.0
                    s.tminpc = 0.0
                    s.tmeanpc = 0.0
                    s.sradpc = 0.0
                    s.daylpc = 0.0
                    s.nfppc = 0.0
                    s.nfgpc = 0.0
                    s.wfppc = 0.0
                    s.wfgpc = 0.0
                    s.co2pc = 0.0
                s.tmaxpc = f(s.tmaxpc + s.tmax)
                s.tminpc = f(s.tminpc + s.tmin)
                s.tmeanpc = f(s.tmeanpc + s.tmean)
                s.sradpc = f(s.sradpc + s.srad)
                s.daylpc = f(s.daylpc + s.daylt)
                s.tmaxcc = f(s.tmaxcc + s.tmax)
                s.tmincc = f(s.tmincc + s.tmin)
                s.tmeancc = f(s.tmeancc + s.tmean)
                s.sradcc = f(s.sradcc + s.srad)
                s.co2cc = f(s.co2cc + s.co2)
                s.daylcc = f(s.daylcc + s.daylt)
                s.raincc = f(s.raincc + s.rain)
                s.rainpc[int(s.rstage)] = f(s.rainpc[int(s.rstage)] + s.rain)
                s.etpc[int(s.rstage)] = f(s.etpc[int(s.rstage)] + s.et)
                s.eppc[int(s.rstage)] = f(s.eppc[int(s.rstage)] + s.ep)
                s.co2pc = f(s.co2pc + s.co2)
                s.nfppc = f(s.nfppc + s.nfp)
                s.nfgpc = f(s.nfgpc + s.nfg)
                s.wfppc = f(s.wfppc + s.wfp)
                s.wfgpc = f(s.wfgpc + s.wfg)
                s.nfpcc = f(s.nfpcc + s.nfp)
                s.nfgcc = f(s.nfgcc + s.nfg)
                s.wfpcc = f(s.wfpcc + s.wfp)
                s.wfgcc = f(s.wfgcc + s.wfg)
                s.etcc = f(s.etcc + s.et)
                s.epcc = f(s.epcc + s.ep)
                s.pdays[int(s.rstage)] = s.pdays[int(s.rstage)] + 1
                s.cdays = s.cdays + 1
                if s.pdays[int(s.rstage)] > 0:
                    s.tmaxpav[int(s.rstage)] = f(s.tmaxpc / s.pdays[int(s.rstage)])
                    s.tminpav[int(s.rstage)] = f(s.tminpc / s.pdays[int(s.rstage)])
                    s.tmeanpav[int(s.rstage)] = f(s.tmeanpc / s.pdays[int(s.rstage)])
                    s.sradpav[int(s.rstage)] = f(s.sradpc / s.pdays[int(s.rstage)])
                    s.daylpav[int(s.rstage)] = f(s.daylpc / s.pdays[int(s.rstage)])
                    s.daylst[int(s.rstage)] = s.daylt
                    s.co2pav[int(s.rstage)] = f(s.co2pc / s.pdays[int(s.rstage)])
                    s.rainpav[int(s.rstage)] = f(s.rainpc[int(s.rstage)] / s.pdays[int(s.rstage)])
                    s.nfppav[int(s.rstage)] = f(s.nfppc / s.pdays[int(s.rstage)])
                    s.nfgpav[int(s.rstage)] = f(s.nfgpc / s.pdays[int(s.rstage)])
                    s.wfppav[int(s.rstage)] = f(s.wfppc / s.pdays[int(s.rstage)])
                    s.wfgpav[int(s.rstage)] = f(s.wfgpc / s.pdays[int(s.rstage)])
                if s.cdays > 0:
                    s.tmaxcav = f(s.tmaxcc / s.cdays)
                    s.tmincav = f(s.tmincc / s.cdays)
                    s.tmeancav = f(s.tmeancc / s.cdays)
                    s.sradcav = f(s.sradcc / s.cdays)
                    s.daylcav = f(s.daylcc / s.cdays)
                    s.co2cav = f(s.co2cc / s.cdays)
                    s.nfpcav = f(s.nfpcc / s.cdays)
                    s.nfgcav = f(s.nfgcc / s.cdays)
                    s.wfpcav = f(s.wfpcc / s.cdays)
                    s.wfgcav = f(s.wfgcc / s.cdays)
            if s.iswnit != "N":
                s.lncx = f(s.lncxs[0] + f(s.dstage * f(s.lncxs[1] - s.lncxs[0])))
                s.sncx = f(s.sncxs[0] + f(s.dstage * f(s.sncxs[1] - s.sncxs[0])))
                s.rncx = f(s.rncxs[0] + f(s.dstage * f(s.rncxs[1] - s.rncxs[0])))
                s.lncm = f(s.lncmn[0] + f(s.dstage * f(s.lncmn[1] - s.lncmn[0])))
                s.sncm = f(s.sncmn[0] + f(s.dstage * f(s.sncmn[1] - s.sncmn[0])))
                s.rncm = f(s.rncmn[0] + f(s.dstage * f(s.rncmn[1] - s.rncmn[0])))
                s.ranc = 0.0
                s.lanc = 0.0
                s.sanc = 0.0
                s.vanc = 0.0
                s.vcnc = 0.0
                s.vmnc = 0.0
                if s.rtwt > f(1e-05):
                    s.ranc = f(s.rootn / s.rtwt)
                if s.lfwt > f(1e-05):
                    s.lanc = f(s.leafn / s.lfwt)
                if s.stwt > f(1e-05):
                    s.sanc = f(s.stemn / s.stwt)
                if f(f(f(s.lfwt + s.stwt) * s.pltpop) * 10.0) > 0.0:
                    s.vanc = f(s.vnad / f(f(f(s.lfwt + s.stwt) * s.pltpop) * 10.0))
                if s.lanc < 0.0:
                    warning(
                        "CSCRP",
                        [
                            f"LANC below 0 with value of {f_fmt(s.lanc, 4, 1)}",
                            f"LEAFN,LFWT had values of   {f_fmt(s.leafn, 5, 1)}{f_fmt(s.lfwt, 5, 1)}",
                        ],
                    )
                    s.lanc = max(0.0, s.lanc)
                if f(s.lfwt + s.stwt) > 0.0:
                    s.vcnc = f(
                        f(f(s.lncx * max(0.0, s.lfwt)) + f(s.sncx * max(0.0, s.stwt)))
                        / f(max(0.0, s.lfwt) + max(0.0, s.stwt))
                    )
                if f(s.lfwt + s.stwt) > 0.0:
                    s.vmnc = f(
                        f(f(s.lncm * max(0.0, s.lfwt)) + f(s.sncm * max(0.0, s.stwt)))
                        / f(max(0.0, s.lfwt) + max(0.0, s.stwt))
                    )
                s.sdnc = 0.0
                s.grainanc = 0.0
                if s.seedrs > 0.0:
                    s.sdnc = f(s.seedn / f(s.seedrs + s.sdcoat))
                if s.grwt > 0.0:
                    s.grainanc = f(s.grainn / s.grwt)
                s.lncr = 0.0
                s.sncr = 0.0
                s.rncr = 0.0
                if s.lncx > 0.0:
                    s.lncr = max(0.0, min(1.0, f(s.lanc / s.lncx)))
                if s.sncx > 0.0:
                    s.sncr = max(0.0, min(1.0, f(s.sanc / s.sncx)))
                if s.rncx > 0.0:
                    s.rncr = max(0.0, min(1.0, f(s.ranc / s.rncx)))
            else:
                s.lncr = 1.0
                s.sncr = 1.0
                s.rncr = 1.0
        if (s.ihari == "A" and s.cumdu >= s.pstart[s.mstg] and (s.yeardoy >= s.hfirst)) and (
            s.sw[1] >= s.swpltl and s.sw[1] <= s.swplth
        ):
            s.yeardoyharf = s.yeardoy
        if s.dap >= 150 and s.gestage < 1.0:
            s.cflfail = "Y"
            warning("CSCRP", [" No germination within 150 days of sowing"])
        if s.ihari != "A" and s.mdat >= 0 and (s.dap - s.mdap >= 90):
            s.cflfail = "Y"
            warning("CSCRP", ["90 days after end of grain fill ", "Harvesting triggered."])
        if (s.ihari != "A" and s.cumdu >= s.pstart[s.mstg - 1]) and (
            s.tt20 <= -98.0 and s.tt20 <= 0.0
        ):
            s.cflfail = "Y"
            warning("CSCRP", ["20day thermal time mean = 0 "])
        s.cflhar = "N"
        if (
            s.ihari == "R"
            and s.yeardoyharf == s.yeardoy
            or (s.ihari == "D" and s.yeardoyharf == s.dap)
            or (s.ihari == "G" and s.yeardoyharf <= s.rstage)
            or (s.ihari == "A" and s.yeardoyharf == s.yeardoy)
            or (s.ihari == "M" and s.cumdu >= s.pstart[s.mstg])
        ):
            s.cflhar = "Y"
        if (s.ihari == "R" and s.cflhar == "N") and (
            s.cumdu > s.pstart[s.mstg] and s.cflharmsg != "Y"
        ):
            s.cflharmsg = "Y"
            harvest = i_fmt(s.yeardoyharf, 7)
            warning("CSCRP", [f"Maturity reached but waiting for reported harvest on: {harvest}"])
        if s.cflfail == "Y" or s.cflhar == "Y":
            if s.cflfail == "Y" and s.rstage <= 12 and (s.rstage > 0):
                s.stgyeardoy[12] = s.yeardoy
                s.tmaxpav[12] = s.tmaxpav[int(s.rstage)]
                s.tminpav[12] = s.tminpav[int(s.rstage)]
                s.sradpav[12] = s.sradpav[int(s.rstage)]
                s.daylpav[12] = s.daylpav[int(s.rstage)]
                s.rainpav[12] = s.rainpav[int(s.rstage)]
                s.co2pav[12] = s.co2pav[int(s.rstage)]
                s.nfppav[12] = s.nfppav[int(s.rstage)]
                s.wfppav[12] = s.wfppav[int(s.rstage)]
                s.wfgpav[12] = s.wfgpav[int(s.rstage)]
                s.nfgpav[12] = s.nfgpav[int(s.rstage)]
            s.stgyeardoy[10] = s.yeardoy
            s.stgyeardoy[11] = s.yeardoy
            if s.hstg > 0:
                s.psdapfr[s.hstg] = float(s.dap)
            if s.ecstg > 0:
                s.psdapfr[s.ecstg] = float(s.dap)
            if s.mstg > 0 and s.psdapfr[s.mstg] <= 0.0:
                s.psdapfr[s.mstg] = -99.0
            s.hadoy = s.doy
            s.hayear = s.year
            s.cwadstg[10] = s.cwad
            s.laistg[10] = s.lai
            s.lnumstg[10] = s.lnum
            s.cnadstg[10] = s.cnad
            if s.mdayfr < 0.0 and s.cflfail == "Y":
                warning("CSCRP", ["Harvest/failure triggered "])
        s.soilnf = 0.0
        s.fsoilh2o = 0.0
        for i_index in range(1, s.nlayr + 1):
            s.i = i_index
            s.soilnf = f(
                f(s.soilnf + f(s.no3left[s.i] / f(10.0 / f(s.bd[s.i] * s.dlayr[s.i]))))
                + f(s.nh4left[s.i] / f(10.0 / f(s.bd[s.i] * s.dlayr[s.i])))
            )
            s.fsoilh2o = f(s.fsoilh2o + f(s.sw[s.i] * s.dlayr[s.i]))
        s.cwad = f(
            f(
                f(f(f(f(f(s.lfwt + s.stwt) + s.chwt) + s.grwt) + s.rswt) + s.sentopretained)
                * s.pltpop
            )
            * 10.0
        )
        if s.lrets > 0 and s.lrets < 99999 and (s.sentopretained > 0.0):
            s.sentopretaineda = f(f(s.sentopretained * s.pltpop) * 10.0)
        elif s.lrets <= 0 or s.lrets >= 99999:
            s.sentopretaineda = 0.0
        s.gwad = f(f(s.grwt * s.pltpop) * 10.0)
        s.llwad = f(f(f(s.lfwt * f(1.0 - s.lshfr)) * 10.0) * s.pltpop)
        s.lshwad = f(f(f(s.lfwt * s.lshfr) * 10.0) * s.pltpop)
        s.rwad = f(f(s.rtwt * s.pltpop) * 10.0)
        s.sdwad = f(f(f(s.seedrs + s.sdcoat) * 10.0) * s.pltpop)
        s.stwad = f(f(s.stwt * 10.0) * s.pltpop)
        s.chwad = f(f(s.chwt * s.pltpop) * 10.0)
        s.rswad = f(f(s.rswt * s.pltpop) * 10.0)
        s.rswadpm = f(f(s.rswtpm * s.pltpop) * 10.0)
        s.llrswad = f(f(s.llrswt * s.pltpop) * 10.0)
        s.lshrswad = f(f(s.lshrswt * s.pltpop) * 10.0)
        s.strswad = f(f(s.strswt * s.pltpop) * 10.0)
        s.chrswad = f(f(s.chrswt * s.pltpop) * 10.0)
        s.senroota = f(f(s.senroot * 10.0) * s.pltpop)
        s.sencas = f(f(s.sencs * 10.0) * s.pltpop)
        s.senlas = f(f(s.senls * 10.0) * s.pltpop)
        s.sentoplittera = f(f(s.sentoplitter * s.pltpop) * 10.0)
        for l_index in range(1, s.nlayr + 1):
            s.l = l_index
            s.rtwtal[s.l] = f(f(s.rtwtl[s.l] * s.pltpop) * 10.0)
            s.senwal[s.l] = f(f(s.senwl[s.l] * s.pltpop) * 10.0)
        s.twad = f(
            f(
                f(
                    f(
                        f(f(f(f(f(s.seedrs + s.sdcoat) + s.rtwt) + s.lfwt) + s.stwt) + s.grwt)
                        + s.rswt
                    )
                    + s.sentopretained
                )
                * s.pltpop
            )
            * 10.0
        )
        s.vwad = f(f(f(f(f(s.lfwt + s.stwt) + s.rswt) + s.sentopretained) * s.pltpop) * 10.0)
        s.ewad = f(f(f(s.grwt + s.chwt) * s.pltpop) * 10.0)
        s.gnoad = f(s.gnopd * s.pltpop)
        s.tnumad = f(s.tnum * s.pltpop)
        if s.nupac < 0.0:
            s.nupac = s.nupad
        else:
            s.nupac = f(s.nupac + s.nupad)
        s.cnad = f(f(f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn) * s.pltpop) * 10.0)
        s.deadnad = f(f(s.deadn * s.pltpop) * 10.0)
        s.gnad = f(f(s.grainn * s.pltpop) * 10.0)
        s.llnad = f(f(f(s.leafn * f(1.0 - s.lshfr)) * s.pltpop) * 10.0)
        s.rnad = f(f(s.rootn * s.pltpop) * 10.0)
        s.rsnad = f(f(s.rsn * s.pltpop) * 10.0)
        s.sdnad = f(f(s.seedn * s.pltpop) * 10.0)
        s.snad = f(f(s.stemn * s.pltpop) * 10.0)
        s.tnad = f(
            f(
                f(f(f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn) + s.seedn) + s.rootn)
                * s.pltpop
            )
            * 10.0
        )
        s.vnad = f(f(f(f(f(s.leafn + s.stemn) + s.rsn) + s.deadn) * s.pltpop) * 10.0)
        if s.stwad > f(1e-05):
            s.sancout = f(s.snad / s.stwad)
        s.hwad = s.gwad
        s.hwud = s.gwud
        s.hnumad = s.gnoad
        s.hnad = s.gnad
        s.hnc = s.grainanc
        s.sennas = f(f(s.senns * 10.0) * s.pltpop)
        s.sennal[0] = f(f(s.sennl[0] * s.pltpop) * 10.0)
        s.sennatc = f(s.sennal[0] + s.sennas)
        for l_index in range(1, s.nlayr + 1):
            s.l = l_index
            s.sennal[s.l] = f(f(s.sennl[s.l] * s.pltpop) * 10.0)
        if s.stgyeardoy[11] == s.yeardoy:
            s.reswalg[0] = f(
                f(s.vwad * f(1.0 - f(s.hbpcf / 100.0))) + f(s.gwad * f(1.0 - f(s.hpcf / 100.0)))
            )
            s.resnalg[0] = f(
                f(
                    f(f(f(f(s.leafn + s.stemn) + s.deadn) * s.pltpop) * 10.0)
                    * f(1.0 - f(s.hbpcf / 100.0))
                )
                + f(s.gnad * f(1.0 - f(s.hpcf / 100.0)))
            )
            s.rescalg[0] = f(s.reswalg[0] * f(0.4))
            s.reslgalg[0] = f(
                f(
                    f(
                        f(f(f(s.llwad * s.lligpc) / 100.0) * f(1.0 - f(s.hbpcf / 100.0)))
                        + f(f(f(s.lshwad * s.sligpc) / 100.0) * f(1.0 - f(s.hbpcf / 100.0)))
                    )
                    + f(f(f(s.stwad * s.sligpc) / 100.0) * f(1.0 - f(s.hbpcf / 100.0)))
                )
                + f(f(f(s.gwad * s.gligpc) / 100.0) * f(1.0 - f(s.hpcf / 100.0)))
            )
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.reswalg[s.l] = f(f(s.rtwtl[s.l] * s.pltpop) * 10.0)
                s.resnalg[s.l] = f(f(f(s.rtwtl[s.l] * s.pltpop) * 10.0) * s.ranc)
                s.rescalg[s.l] = f(f(f(s.rtwtl[s.l] * s.pltpop) * 10.0) * f(0.4))
                s.reslgalg[s.l] = f(f(f(f(s.rtwtl[s.l] * s.pltpop) * 10.0) * s.rligpc) / 100.0)
            s.reswal[0] = f(s.reswal[0] + s.reswalg[0])
            s.resnal[0] = f(s.resnal[0] + s.resnalg[0])
            s.rescal[0] = f(s.rescal[0] + s.rescalg[0])
            s.reslgal[0] = f(s.reslgal[0] + s.reslgalg[0])
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.reswal[s.l] = f(s.reswal[s.l] + s.reswalg[s.l])
                s.resnal[s.l] = f(s.resnal[s.l] + s.resnalg[s.l])
                s.rescal[s.l] = f(s.rescal[s.l] + s.rescalg[s.l])
                s.reslgal[s.l] = f(s.reslgal[s.l] + s.reslgalg[s.l])
        s.ttcum = f(s.ttcum + s.tt)
        s.rainc = f(s.rainc + s.rain)
        s.drainc = f(s.drainc + s.drain)
        s.runoffc = f(s.runoffc + s.runoff)
        s.irramtc = f(s.irramtc + s.irramt)
        if s.adat < 0:
            s.rainca = f(s.rainca + s.rain)
        s.sradc = f(s.sradc + s.srad)
        s.parmjc = f(s.parmjc + f(s.parmjfac * s.srad))
        s.parmjic = f(f(s.parmjic + f(f(s.parmjfac * s.srad) * s.pari)) + s.parmjiadj)
        s.tominc = f(s.tominc + s.tomin)
        s.tofixc = f(s.tofixc + s.tnimbsom)
        s.tominfomc = f(s.tominfomc + s.tominfom)
        s.tominsomc = f(s.tominsomc + s.tominsom)
        if s.tominsom1 >= 0.0:
            s.tominsom1c = f(s.tominsom1c + s.tominsom1)
            s.tominsom2c = f(s.tominsom2c + s.tominsom2)
            s.tominsom3c = f(s.tominsom3c + s.tominsom3)
        else:
            s.tominsom1c = -99.0
            s.tominsom2c = -99.0
            s.tominsom3c = -99.0
        s.tlchc = f(s.tlchc + s.tlchd)
        s.tnoxc = f(s.tnoxc + s.tnoxd)
        s.tmaxx = max(s.tmaxx, s.tmax)
        s.tminn = min(s.tminn, s.tmin)
        s.co2max = max(s.co2max, s.co2)
        s.tmeannum = f(s.tmeannum + 1)
        s.tmeansum = f(s.tmeansum + s.tmean)
        s.srad20s = 0.0
        s.tmean20s = 0.0
        s.stress20s = 0.0
        s.stress20ns = 0.0
        s.stress20ws = 0.0
        s.tt20s = 0.0
        for l_index in range(20, 2 - 1, -1):
            s.l = l_index
            s.sradd[s.l] = s.sradd[s.l - 1]
            s.srad20s = f(s.srad20s + s.sradd[s.l])
            s.tmeand[s.l] = s.tmeand[s.l - 1]
            s.tmean20s = f(s.tmean20s + s.tmeand[s.l])
            s.stress[s.l] = s.stress[s.l - 1]
            s.stressn[s.l] = s.stressn[s.l - 1]
            s.stressw[s.l] = s.stressw[s.l - 1]
            s.stress20s = f(s.stress20s + s.stress[s.l])
            s.stress20ns = f(s.stress20ns + s.stressn[s.l])
            s.stress20ws = f(s.stress20ws + s.stressw[s.l])
            s.ttd[s.l] = s.ttd[s.l - 1]
            s.tt20s = f(s.tt20s + s.ttd[s.l])
            s.wuprd[s.l] = s.wuprd[s.l - 1]
        s.sradd[1] = s.srad
        s.srad20s = f(s.srad20s + s.srad)
        s.tmeand[1] = s.tmean
        s.tmean20s = f(s.tmean20s + s.tmeand[1])
        s.stress[1] = min(s.wfg, s.nfg)
        s.stressn[1] = s.nfg
        s.stressw[1] = s.wfg
        s.stress20s = f(s.stress20s + s.stress[1])
        s.stress20ns = f(s.stress20ns + s.stressn[1])
        s.stress20ws = f(s.stress20ws + s.stressw[1])
        s.ttd[1] = s.tt
        s.tt20s = f(s.tt20s + s.ttd[1])
        s.wuprd[1] = max(0.0, min(10.0, s.wupr))
        if s.tmeannum >= 20:
            if s.tmeannum <= 20:
                s.tmean20p = f(s.tmean20s / 20.0)
            s.srad20 = f(s.srad20s / 20.0)
            s.tmean20 = f(s.tmean20s / 20.0)
            s.tt20 = f(s.tt20s / 20.0)
            s.stress20 = f(s.stress20s / 20.0)
            s.stress20n = f(s.stress20ns / 20.0)
            s.stress20w = f(s.stress20ws / 20.0)
        else:
            s.srad20 = 0.0
            s.tt20 = 0.0
            s.tmean20 = 0.0
            s.stress20 = 0.0
            s.stress20n = 0.0
            s.stress20n = 0.0
        s.dom = from_yrdoy(s.yeardoy).day
        if s.dom > 1:
            s.tmaxsum = f(s.tmaxsum + s.tmax)
            s.tminsum = f(s.tminsum + s.tmin)
            s.daysum = f(s.daysum + 1.0)
        else:
            if s.daysum > 0:
                s.tmaxm = max(s.tmaxm, f(s.tmaxsum / s.daysum))
                s.tminm = min(s.tminm, f(s.tminsum / s.daysum))
            s.tmaxsum = s.tmax
            s.tminsum = s.tmin
            s.daysum = 1
        if s.parmjc > 0.0:
            s.paruec = max(
                0.0,
                f(
                    f(
                        f(
                            f(
                                f(
                                    f(
                                        f(f(f(f(s.rtwt + s.lfwt) + s.stwt) + s.grwt) + s.rswt)
                                        + s.sentopretained
                                    )
                                    + s.sentoplitter
                                )
                                + s.senroot
                            )
                            - s.seeduse
                        )
                        * s.pltpop
                    )
                    / s.parmjc
                ),
            )
        if s.parmjic > 0.0:
            s.pariued = max(
                0.0,
                f(
                    f(
                        f(
                            f(
                                f(
                                    f(
                                        f(f(f(f(s.rtwt + s.lfwt) + s.stwt) + s.grwt) + s.rswt)
                                        + s.sentopretained
                                    )
                                    + s.sentoplitter
                                )
                                + s.senroot
                            )
                            - s.seeduse
                        )
                        * s.pltpop
                    )
                    / s.parmjic
                ),
            )
        if s.carbobeg > 0.0:
            s.pariue = f(f(s.carbobeg * s.pltpop) / f(f(s.parmjfac * s.srad) * s.pari))
        else:
            s.pariue = 0.0
        if s.fernit > s.fernitprev:
            s.fappnum = s.fappnum + 1
            s.amtnit = s.fernit
            s.fernitprev = s.fernit
        s.baselayer = 0.0
        s.h2oa = 0.0
        if s.iswwat != "N":
            for l_index in range(1, s.nlayr + 1):
                s.l = l_index
                s.dlayrtmp[s.l] = s.dlayr[s.l]
                s.baselayer = f(s.baselayer + s.dlayr[s.l])
                if s.rtdep > 0.0 and s.rtdep < s.baselayer:
                    s.dlayrtmp[s.l] = f(s.rtdep - f(s.baselayer - s.dlayr[s.l]))
                    if s.dlayrtmp[s.l] <= 0.0:
                        break
                s.h2oa = f(
                    s.h2oa + f(10.0 * max(0.0, f(f(s.sw[s.l] - s.ll[s.l]) * s.dlayrtmp[s.l])))
                )
            if s.eop > 0.0:
                s.wavr = f(s.h2oa / s.eop)
            else:
                s.wavr = f(99.9)
        if s.fileiot == "DS4":
            if s.lai <= 0.0:
                s.albedo = s.albedos
            else:
                s.albedo = f(f(0.23) - f(f(f(0.23) - s.albedos) * f(exp(f(-0.75 * s.lai)))))
        else:
            s.albedo = s.albedos
        if s.stgyeardoy[11] == s.yeardoy or s.yeardoy == s.yeardoyharf:
            s.grwtm = s.grwt
            s.rswtm = s.rswt
            s.rtwtm = s.rtwt
            s.lfwtm = s.lfwt
            s.deadwtm = s.sentopretained
            s.stwtm = s.stwt
            s.rswtm = s.rswt
            s.lnumsm = s.lnum
            s.tnumam = s.tnumad
            s.gnoam = s.gnoad
            if s.gnopd > 0.0:
                s.gwum = f(s.grwtm / s.gnopd)
            else:
                s.gwum = 0.0
            if s.tnumam > 0.0:
                s.gnogm = f(s.gnoam / s.tnumam)
            else:
                s.gnogm = 0.0
            if s.pltpop > 0.0:
                s.gnopm = f(s.gnoam / s.pltpop)
                s.tnumpm = f(s.tnumam / s.pltpop)
            else:
                s.gnopm = 0.0
                s.tnumpm = 0.0
            if f(s.lfwtm + s.stwtm) > 0.0:
                s.rscm = f(s.rswtm / f(s.lfwtm + s.stwtm))
            if s.rtwtm > 0.0:
                s.shrtm = f(f(f(f(f(s.lfwtm + s.stwtm) + s.rswtm) + s.grwtm) + s.deadwtm) / s.rtwtm)
            s.cwam = f(
                f(f(f(f(f(s.lfwtm + s.stwtm) + s.grwtm) + s.rswtm) + s.deadwtm) * s.pltpop) * 10.0
            )
            s.vwam = f(f(f(f(f(s.lfwtm + s.stwtm) + s.rswtm) + s.deadwtm) * s.pltpop) * 10.0)
            s.deadwam = f(f(s.deadwtm * s.pltpop) * 10.0)
            s.gwam = f(f(s.grwtm * s.pltpop) * 10.0)
            s.cwahc = f(
                f(f(f(f(f(s.lwphc + s.swphc) + s.rswphc) + s.gwphc) + s.dwrphc) * s.pltpop) * 10.0
            )
            if s.tnum > 0.0:
                s.gwam = f(f(s.gwam * f(s.tnum - s.spnumhc)) / s.tnum)
                s.gnoam = f(f(s.gnoam * f(s.tnum - s.spnumhc)) / s.tnum)
            s.rwam = f(f(s.rtwtm * s.pltpop) * 10.0)
            s.sdwam = f(f(f(s.seedrs + s.sdcoat) * s.pltpop) * 10.0)
            if s.cwam > 0.0:
                s.hiam = s.hiad
                s.gnowtm = f(s.gnoam / f(s.cwam * f(0.1)))
            s.senwacm = f(s.sentoplittera + s.senroota)
            s.rswam = s.rswad
            s.cnam = s.cnad
            s.gnam = s.gnad
            s.gnpcm = f(s.grainanc * 100.0)
            s.vnam = s.vnad
            s.vnpcm = f(s.vanc * 100.0)
            s.rnam = s.rnad
            s.hinm = s.hind
            s.hwam = f(s.gwam / f(1.0 - f(s.gmpch / 100.0)))
            s.hnam = s.gnam
            s.hwum = s.gwum
            s.hnumam = s.gnoam
            s.hnumgm = s.gnogm
            s.hnumpm = s.gnopm
            s.hnpcm = s.gnpcm
        if s.edatmx > 0 and s.cflpdate == "E":
            if s.geucum < s.pegd:
                s.geucum = 0.0
            if s.edatmx == s.yeardoy:
                s.geucum = s.pegd
                s.germfr = 1.0
                s.emrgfr = 1.0
                s.rtwtl[1] = f(s.seedrsi * f(0.03))
                s.rtwtl[2] = f(s.seedrsi * f(0.025))
                s.rtwtl[3] = f(s.seedrsi * 0.0)
                s.rootn = f(s.seedni * f(0.04))
                s.rtdep = 7.5
                s.cumdu = 20.0
                s.dap = 10
                s.gdap = 4
                s.stgyeardoy[1] = s.yeardoy - 6
                s.dae = 0
                s.eyeardoy = s.yeardoy
                s.edap = s.dap
                s.edayfr = 0.0
                s.edapfr = f(float(s.dap) + s.edayfr)
                s.lnumsg = 1
