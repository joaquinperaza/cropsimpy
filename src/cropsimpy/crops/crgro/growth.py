"""Apply mass and nitrogen flows and update leaf area and litter.

Fortran sources: Plant/CROPGRO/GROW.for, Plant/CROPGRO/SENES.for, Plant/CROPGRO/FREEZE.for.
"""

from cropsimpy.core import overview
from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import f_fmt, i_fmt, single
from cropsimpy.core.messages import warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import tabex_real as tabex
from cropsimpy.spam._optics import logf

from .state import EMERG, State


def ltgrow(s: State) -> None:
    """Net lint growth rate of cotton, from Plant/CROPGRO/LTGROW.for (daily integration).

    The seed growth of the day gives lint in the proportion of the ecotype (PCTLT), changed
    by the mean temperature and by the water and nitrogen stress.
    """
    c = s.grow
    temlt = tabex(c.ylttm, c.xlttm, s.tavg, 5)
    swflt = tabex(c.ylswfac, c.xlswfac, s.turfac, 4)
    nsflt = tabex(c.ylnfac, c.xlnfac, s.nstres, 4)
    c.ltdot = single(
        single(single(single(c.wsddot * single(c.pctlt * single(0.01))) * temlt) * swflt) * nsflt
    )


def seed_cost(s: State, sdpror: float) -> float:
    """GROW, RUNINIT. INCOMP updates SDPROR later, at SEASINIT."""
    c = s.grow
    return single(
        single(30.0 / 44.0)
        * single(
            single(
                single(single(c.pminsd * single(0.073)) + single(s.pligsd * single(0.659)))
                + single(c.poasd * -single(0.011))
            )
            + single(
                single(single(c.sdlip * single(1.72)) + single(c.pcarsd * single(0.17)))
                * single(1.0 - sdpror)
            )
        )
    )


def grow(s: State, phase: Phase | int) -> None:
    """Apply mass and nitrogen flows and update leaf area and litter."""
    c = s.grow
    if phase == Phase.RUNINIT:
        if c.crop != "FA":
            s.rowspc = single(s.rowspc / 100.0)
            if single(s.rowspc * s.pltpop) > single(0.0001):
                s.betn = single(1.0 / single(s.rowspc * s.pltpop))
            else:
                s.betn = 0.0
            c.cpflf = single(
                single(30.0 / 44.0)
                * single(
                    single(
                        single(
                            single(
                                single(c.pliplf * single(1.72)) + single(s.pliglf * single(0.659))
                            )
                            + single(c.poalf * -single(0.011))
                        )
                        + single(c.pminlf * c.rmin)
                    )
                    + single(c.pcarlf * single(0.17))
                )
            )
            c.cpfstm = single(
                single(30.0 / 44.0)
                * single(
                    single(
                        single(
                            single(
                                single(c.plipst * single(1.72)) + single(s.pligst * single(0.659))
                            )
                            + single(c.poast * -single(0.011))
                        )
                        + single(c.pminst * c.rmin)
                    )
                    + single(c.pcarst * single(0.17))
                )
            )
            c.cpfrt = single(
                single(30.0 / 44.0)
                * single(
                    single(
                        single(
                            single(
                                single(c.pliprt * single(1.72)) + single(s.pligrt * single(0.659))
                            )
                            + single(c.poart * -single(0.011))
                        )
                        + single(c.pminrt * c.rmin)
                    )
                    + single(c.pcarrt * single(0.17))
                )
            )
            c.cpfnod = single(
                single(30.0 / 44.0)
                * single(
                    single(
                        single(
                            single(
                                single(c.plipno * single(1.72)) + single(s.pligno * single(0.659))
                            )
                            + single(c.poano * -single(0.011))
                        )
                        + single(c.pminno * c.rmin)
                    )
                    + single(c.pcarno * single(0.17))
                )
            )
            c.cpfsh1 = single(
                single(30.0 / 44.0)
                * single(
                    single(
                        single(
                            single(
                                single(c.plipsh * single(1.72)) + single(s.pligsh * single(0.659))
                            )
                            + single(c.poash * -single(0.011))
                        )
                        + single(c.pminsh * single(0.073))
                    )
                    + single(c.pcarsh * single(0.17))
                )
            )
            c.cpfsd1 = seed_cost(s, s.sdpror)
            c.pcnmin = single(c.prolff * 16.0)
    elif phase == Phase.SEASINIT:
        c.alfdot = 0.0
        s.arealf = 0.0
        c.areah = 0.0
        s.canwaa = 0.0
        s.cannaa = 0.0
        s.growth = 0.0
        s.grwres = 0.0
        s.laimx = 0.0
        s.lintw = 0.0
        c.ltdot = 0.0
        c.nldot = 0.0
        c.nsdot = 0.0
        c.nrdot = 0.0
        c.nsddot = 0.0
        c.nshdot = 0.0
        c.ntovr = 0.0
        s.pccsd = 0.0
        s.pclsd = 0.0
        s.pcnl = 0.0
        s.pcnrt = 0.0
        s.pcnsd = 0.0
        s.pcnsh = 0.0
        s.pcnst = 0.0
        s.podwt = 0.0
        s.rhol = 0.0
        c.rhor = 0.0
        s.rhos = 0.0
        c.rhosh = 0.0
        s.rtwt = 0.0
        s.sdrate = 0.0
        s.sdwt = 0.0
        c.sdwtam = 0.0
        s.seedni = 0.0
        s.seedno = 0.0
        c.senwt = [0.0] * 21
        c.senlig = [0.0] * 21
        c.sene = [0.0] * 21
        s.senesce_reswt = [0.0] * 21
        s.senesce_reslig = [0.0] * 21
        s.senesce_rese = [0.0] * 21
        s.shelwt = 0.0
        s.slaad = 0.0
        s.stmwt = 0.0
        c.tgrow = 0.0
        s.topwt = 0.0
        s.totwt = 0.0
        s.wcrlf = 0.0
        s.wcrrt = 0.0
        s.wcrsh = 0.0
        s.wcrst = 0.0
        s.wnrlf = 0.0
        s.wnrrt = 0.0
        s.wnrsh = 0.0
        s.wnrst = 0.0
        c.wsddot = 0.0
        c.wshdot = 0.0
        s.wtco = 0.0
        c.wtcsd = 0.0
        s.wtlf = 0.0
        s.wtlo = 0.0
        c.wtlsd = 0.0
        s.wtmain = 0.0
        s.wtncan = 0.0
        s.wtnla = 0.0
        s.wtnlf = 0.0
        s.wtnlo = 0.0
        c.wtnmob = 0.0
        s.wtnna = 0.0
        s.wtnnag = 0.0
        s.wtnno = 0.0
        s.wtnnod = 0.0
        s.wtnoo = 0.0
        s.wtnra = 0.0
        s.wtnro = 0.0
        s.wtnrt = 0.0
        s.wtnsa = 0.0
        s.wtnsd = 0.0
        s.wtnsda = 0.0
        s.wtnsdo = 0.0
        s.wtnsh = 0.0
        s.wtnsha = 0.0
        s.wtnsho = 0.0
        s.wtnso = 0.0
        s.wtnst = 0.0
        c.wtntot = 0.0
        s.wtnup = 0.0
        s.wtro = 0.0
        s.wtsdo = 0.0
        s.wtsho = 0.0
        s.wtso = 0.0
        s.xlai = 0.0
        s.xhlai = 0.0
        s.xpod = 0.0
        s.clw = 0.0
        s.csw = 0.0
        s.shutmob = 0.0
        s.rootmob = 0.0
        s.shelmob = 0.0
        c.sdpdot = 0.0
        c.pundot = 0.0
        c.nhshwt = 0.0
        c.nhsdwt = 0.0
        c.nlpest = 0.0
        s.sla = 0.0
    elif phase == EMERG:
        c.wldot = 0.0
        c.wsdot = 0.0
        c.wrdot = 0.0
        c.wndot = 0.0
        c.wpdot = 0.0
        s.wlfdot = 0.0
        s.sdrate = single(single(single(c.wtpsd * s.pltpop) / single(0.8)) * 10)
        if c.plme != "T":
            s.wtnew = single(c.wtfsd * c.wtpsd)
            s.totwt = single(s.wtnew * s.pltpop)
        else:
            s.totwt = single(c.sdwtpl / 10.0)
            s.wtnew = single(s.totwt / s.pltpop)
        s.wtlf = single(s.frlf * s.totwt)
        s.stmwt = single(s.frstm * s.totwt)
        s.topwt = single(s.wtlf + s.stmwt)
        s.rtwt = single(s.totwt - s.topwt)
        c.wlfi = s.wtlf
        c.wsti = s.stmwt
        c.wrti = s.rtwt
        s.clw = s.wtlf
        s.csw = s.stmwt
        s.wcrlf = single(c.alphl * s.wtlf)
        s.wcrst = single(c.alphs * s.stmwt)
        s.wcrrt = single(c.alphr * s.rtwt)
        s.rhol = c.alphl
        c.rhor = c.alphr
        s.rhos = c.alphs
        c.rhosh = c.alphsh
        c.wrcldt = 0.0
        c.wrcsdt = 0.0
        c.wrcrdt = 0.0
        c.wrcshd = 0.0
        s.wtnlf = single(single(c.wlfi * c.prolfi) * single(0.16))
        s.wtnst = single(single(c.wsti * c.prosti) * single(0.16))
        s.wtnrt = single(single(c.wrti * c.prorti) * single(0.16))
        s.wtnsh = 0.0
        s.wtnsd = 0.0
        c.wtntot = single(single(single(single(s.wtnlf + s.wtnst) + s.wtnrt) + s.wtnsh) + s.wtnsd)
        s.sdnpl = single(
            single(single(single(single(c.wtpsd * c.sdpro) * single(0.16)) * 0.75) * s.pltpop)
            - single(single(s.wtnlf + s.wtnst) + s.wtnrt)
        )
        s.sdnpl = max(s.sdnpl, 0.0)
        s.seedni = single(single(single(s.wtnlf + s.wtnst) + s.wtnrt) + s.sdnpl)
        s.wtnla = s.wtnlf
        s.wtnsa = s.wtnst
        s.wtnra = s.wtnrt
        s.pcnl = single(single(s.wtnlf / c.wlfi) * 100.0)
        s.rnitp = s.pcnl
        s.pcnst = single(single(s.wtnst / c.wsti) * 100.0)
        s.pcnrt = single(single(s.wtnrt / c.wrti) * 100.0)
        s.arealf = single(s.wtlf * s.f)
        c.areah = s.arealf
        s.sla = single(s.arealf / s.wtlf)
        s.slaad = single(s.arealf / single(s.wtlf - s.wcrlf))
        s.xlai = single(s.arealf / 10000.0)
        s.xhlai = s.xlai
    elif phase == Phase.INTEGR:
        c.nlpest = 0.0
        s.growth = single(
            single(single(single(single(s.wldotn + s.wsdotn) + s.wrdotn) + s.wshdtn) + s.wsddtn)
            + s.nodgr
        )
        s.grwres = single(
            single(
                single(
                    single(
                        single(
                            single(single(s.wldotn * c.cpflf) + single(s.wsdotn * c.cpfstm))
                            + single(s.wrdotn * c.cpfrt)
                        )
                        + single(s.nodgr * c.cpfnod)
                    )
                    + single(s.wshdtn * c.cpfsh1)
                )
                + single(s.wsddtn * c.cpfsd1)
            )
            + single(
                single(30.0 / 44)
                * single(
                    single(
                        single(single(s.trno3u / single(0.16)) * single(1.798))
                        + single(single(s.trnh4u / single(0.16)) * single(0.462))
                    )
                    + single(single(s.nfixn / single(0.16)) * single(1.798))
                )
            )
        )
        c.wldot = single(
            single(
                single(single(single(s.wldotn - s.sldot) - s.wlidot) - s.wlfdot)
                - single(s.nruslf / single(0.16))
            )
            - s.cruslf
        )
        s.shutmob = single(single(single(s.nruslf / single(0.16)) + s.cruslf) * 10.0)
        if s.wtlf > single(0.0001):
            c.wldot = single(
                c.wldot
                + single(
                    single(s.cadlf + single(s.nadlf / single(0.16)))
                    * single(
                        1.0
                        - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                    )
                )
            )
            c.add = single(
                single(s.cadlf + single(s.nadlf / single(0.16)))
                * single(
                    1.0 - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                )
            )
            s.shutmob = single(s.shutmob - single(c.add * 10.0))
        else:
            c.add = 0.0
        if c.wldot < 0.0:
            c.wldot = max(c.wldot, -s.wtlf)
        c.wsdot = single(
            single(single(single(s.wsdotn - s.ssdot) - s.wsidot) - single(s.nrusst / single(0.16)))
            - s.crusst
        )
        s.shutmob = single(
            s.shutmob + single(single(single(s.nrusst / single(0.16)) + s.crusst) * 10.0)
        )
        if s.stmwt > single(0.0001):
            c.wsdot = single(
                c.wsdot
                + single(
                    single(s.cadst + single(s.nadst / single(0.16)))
                    * single(1.0 - min(1.0, single(single(s.ssdot + s.wsidot) / s.stmwt)))
                )
            )
            c.add = single(
                single(s.cadst + single(s.nadst / single(0.16)))
                * single(1.0 - min(1.0, single(single(s.ssdot + s.wsidot) / s.stmwt)))
            )
            s.shutmob = single(s.shutmob - single(c.add * 10.0))
        else:
            c.add = 0.0
        if c.wsdot < 0.0:
            c.wsdot = max(c.wsdot, -s.stmwt)
        c.wrdot = single(
            single(single(single(s.wrdotn - s.srdot) - single(s.nrusrt / single(0.16))) - s.crusrt)
            - s.wridot
        )
        s.rootmob = single(single(single(s.nrusrt / single(0.16)) + s.crusrt) * 10.0)
        if s.rtwt > single(0.0001):
            c.wrdot = single(
                c.wrdot
                + single(
                    single(s.nadrt / single(0.16))
                    * single(1.0 - min(1.0, single(single(s.srdot + s.wridot) / s.rtwt)))
                )
            )
            c.add = single(
                single(s.nadrt / single(0.16))
                * single(1.0 - min(1.0, single(single(s.srdot + s.wridot) / s.rtwt)))
            )
            s.rootmob = single(s.rootmob - single(c.add * 10.0))
        else:
            c.add = 0.0
        if c.wrdot < 0.0:
            c.wrdot = max(c.wrdot, -s.rtwt)
        s.wshidt = min(s.wshidt, s.shelwt)
        c.wshdot = single(
            single(single(single(single(s.wshdtn - s.wshidt) - s.wtabrt) - s.toshmine) - s.tochmine)
            - s.hshelwt
        )
        if c.wshdot < 0.0:
            c.wshdot = max(c.wshdot, -s.shelwt)
        s.shelmob = single(single(s.toshmine + s.tochmine) * 10.0)
        s.swidot = min(s.swidot, s.sdwt)
        c.wsddot = single(single(s.wsddtn - s.swidot) - s.hsdwt)
        if c.wsddot < 0.0:
            c.wsddot = max(c.wsddot, -s.sdwt)
        c.wtlsd = single(c.wtlsd + single(c.wsddot * s.potlip))
        c.wtcsd = single(c.wtcsd + single(c.wsddot * s.potcar))
        # Net lint growth rate
        if s.crop == "CO":
            ltgrow(s)
            if c.ltdot < 0.0:
                c.ltdot = max(c.ltdot, -s.lintw)
        c.wndot = single(s.nodgr - s.ndth)
        c.wpdot = single(single(c.wshdot + c.wsddot) - s.hpodwt)
        if c.wpdot < 0.0:
            c.wpdot = max(c.wpdot, -s.podwt)
        c.wdot = single(single(single(single(c.wldot + c.wsdot) + c.wrdot) + c.wpdot) + c.wndot)
        if s.growth > single(0.0001):
            if c.xpodf == "PD":
                s.xpod = single(
                    single(single(single(0.17) * single(s.wsddtn + s.wshdtn)) / s.growth)
                    + single(single(0.83) * s.xpod)
                )
            elif c.xpodf == "SD":
                s.xpod = single(
                    single(single(single(0.17) * s.wsddtn) / s.growth)
                    + single(single(0.83) * s.xpod)
                )
            else:
                raise ValueError("unknown XPODF")
        s.totwt = single(s.totwt + c.wdot)
        s.topwt = single(single(single(s.topwt + c.wsdot) + c.wldot) + c.wpdot)
        s.wtlf = single(s.wtlf + c.wldot)
        s.stmwt = single(s.stmwt + c.wsdot)
        s.sdwt = single(s.sdwt + c.wsddot)
        s.shelwt = single(s.shelwt + c.wshdot)
        s.rtwt = single(s.rtwt + c.wrdot)
        s.podwt = single(s.podwt + c.wpdot)
        s.dwnod = single(s.dwnod + c.wndot)
        c.tgrow = single(c.tgrow + s.growth)
        s.lintw = single(s.lintw + c.ltdot)
        s.clw = single(s.clw + s.wldotn)
        s.csw = single(s.csw + s.wsdotn)
        if s.yrdoy == s.yrnr1:
            s.canwaa = s.topwt
        elif s.yrdoy == s.mdate:
            c.sdwtam = s.sdwt
        c.wsdman = min(s.sdwt, s.shelwt)
        s.wtmain = single(single(s.totwt - s.sdwt) + c.wsdman)
        c.wrcldt = single(
            single(single(c.alphl * s.wldotn) - s.cruslf)
            - single(s.rhol * single(single(s.slndot + s.wlidot) + s.wlfdot))
        )
        if s.wtlf > single(0.0001):
            c.wrcldt = single(
                c.wrcldt
                + single(
                    s.cadlf
                    * single(
                        1.0
                        - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                    )
                )
            )
        c.wrcsdt = single(single(single(c.alphs * c.wsdot) - s.crusst) - single(s.rhos * s.ssndot))
        if s.stmwt > single(0.0001):
            c.wrcsdt = single(
                c.wrcsdt
                + single(
                    s.cadst * single(1.0 - min(1.0, single(single(s.ssdot + s.wsidot) / s.stmwt)))
                )
            )
        c.wrcrdt = single(single(single(c.alphr * c.wrdot) - s.crusrt) - single(c.rhor * s.srdot))
        c.wrcshd = single(
            single(single(c.alphsh * c.wshdot) - s.crussh)
            - single(c.rhosh * single(single(s.wtabrt + s.wtshmt) + s.wshidt))
        )
        s.wcrlf = single(s.wcrlf + c.wrcldt)
        s.wcrst = single(s.wcrst + c.wrcsdt)
        s.wcrrt = single(s.wcrrt + c.wrcrdt)
        s.wcrsh = single(s.wcrsh + c.wrcshd)
        if s.wcrlf <= single(1e-30):
            s.wcrlf = 0.0
        if s.wcrst <= single(1e-30):
            s.wcrst = 0.0
        if s.wcrrt <= single(1e-30):
            s.wcrrt = 0.0
        if s.wcrsh <= single(1e-30):
            s.wcrsh = 0.0
        s.wtlo = single(single(single(s.wtlo + s.sldot) + s.wlidot) + s.wlfdot)
        s.wtso = single(single(s.wtso + s.ssdot) + s.wsidot)
        s.wtro = single(single(s.wtro + s.srdot) + s.wridot)
        s.wtsho = single(single(s.wtsho + s.wtabrt) + s.wshidt)
        s.wtsdo = single(s.wtsdo + s.swidot)
        s.wtnoo = single(s.wtnoo + s.ndth)
        s.wtco = single(single(single(s.wtlo + s.wtso) + s.wtsho) + s.wtsdo)
        if s.wtlf > single(0.0001):
            s.rhol = single(s.wcrlf / s.wtlf)
        else:
            s.rhol = 0.0
        if s.stmwt > single(0.0001):
            s.rhos = single(s.wcrst / s.stmwt)
        else:
            s.rhos = 0.0
        if s.rtwt > single(0.0001):
            c.rhor = single(s.wcrrt / s.rtwt)
        else:
            c.rhor = 0.0
        if s.shelwt > single(0.0001):
            c.rhosh = single(s.wcrsh / s.shelwt)
        else:
            c.rhosh = 0.0
        c.nloff = single(
            single(single(single(s.slndot + s.wlidot) + s.wlfdot) * single(s.pcnl / 100.0))
            + single(single(single(s.sldot - s.slndot) * c.prolff) * single(0.16))
        )
        c.nlpest = single(c.nlpest + single(single(s.wlidot * s.pcnl) / 100.0))
        c.nloff = max(c.nloff, 0.0)
        c.nldot = single(single(s.ngrlf - c.nloff) - s.nruslf)
        if s.wtlf > single(0.0001):
            c.nldot = single(
                c.nldot
                + single(
                    s.nadlf
                    * single(
                        1.0
                        - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                    )
                )
            )
        c.nsoff = single(
            single(single(s.ssndot + s.wsidot) * single(s.pcnst / 100.0))
            + single(single(single(s.ssdot - s.ssndot) * c.prostf) * single(0.16))
        )
        c.nlpest = single(c.nlpest + single(single(s.wsidot * s.pcnst) / 100.0))
        c.nsoff = max(c.nsoff, 0.0)
        c.nsdot = single(single(s.ngrst - c.nsoff) - s.nrusst)
        if s.stmwt > single(0.0001):
            c.nsdot = single(
                c.nsdot
                + single(
                    s.nadst * single(1.0 - min(1.0, single(single(s.ssdot + s.wsidot) / s.stmwt)))
                )
            )
        c.nroff = single(single(s.srdot + s.wridot) * single(s.pcnrt / 100.0))
        c.nroff = max(c.nroff, 0.0)
        c.nrdot = single(single(s.ngrrt - c.nroff) - s.nrusrt)
        if s.rtwt > single(0.0001):
            c.nrdot = single(
                c.nrdot
                + single(
                    s.nadrt * single(1.0 - min(1.0, single(single(s.srdot + s.wridot) / s.rtwt)))
                )
            )
        c.nshoff = single(single(single(s.wtabrt + s.wshidt) + s.hshelwt) * single(s.pcnsh / 100.0))
        c.nhshwt = single(c.nhshwt + single(single(s.hshelwt * s.pcnsh) / 100.0))
        c.nlpest = single(c.nlpest + single(single(s.wshidt * s.pcnsh) / 100.0))
        c.nshoff = max(c.nshoff, 0.0)
        c.nshdot = single(single(s.ngrsh - c.nshoff) - s.nrussh)
        c.nsdoff = single(single(s.swidot + s.hsdwt) * single(s.pcnsd / 100.0))
        c.nhsdwt = single(c.nhsdwt + single(single(s.hsdwt * s.pcnsh) / 100.0))
        c.nsdoff = max(c.nsdoff, 0.0)
        c.nsddot = single(s.ngrsd - c.nsdoff)
        if (c.nldot < 0.0) and (abs(c.nldot) > s.wtnlf):
            c.nldot = -s.wtnlf
        s.wtnlf = single(s.wtnlf + c.nldot)
        if (c.nsdot < 0.0) and (abs(c.nsdot) > s.wtnst):
            c.nsdot = -s.wtnst
        s.wtnst = single(s.wtnst + c.nsdot)
        if (c.nrdot < 0.0) and (abs(c.nrdot) > s.wtnrt):
            c.nrdot = -s.wtnrt
        s.wtnrt = single(s.wtnrt + c.nrdot)
        s.wtnnod = single(single(s.dwnod * single(0.16)) * c.pronod)
        if (c.nshdot < 0.0) and (abs(c.nshdot) > s.wtnsh):
            c.nshdot = -s.wtnsh
        s.wtnsh = single(s.wtnsh + c.nshdot)
        if (c.nsddot < 0.0) and (abs(c.nsddot) > s.wtnsd):
            c.nsddot = -s.wtnsd
        s.wtnsd = single(s.wtnsd + c.nsddot)
        c.wtntot = single(
            single(single(single(single(s.wtnlf + s.wtnst) + s.wtnrt) + s.wtnsh) + s.wtnsd)
            + s.wtnnod
        )
        s.wtncan = single(single(single(s.wtnlf + s.wtnst) + s.wtnsh) + s.wtnsd)
        if s.yrdoy == s.yrnr1:
            s.cannaa = s.wtncan
        c.nlall = single(s.ngrlf - s.nruslf)
        if s.wtlf > single(0.0001):
            c.nlall = single(
                c.nlall
                + single(
                    s.nadlf
                    * single(
                        1.0
                        - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                    )
                )
            )
        c.nsall = single(s.ngrst - s.nrusst)
        if s.stmwt > single(0.0001):
            c.nsall = single(
                c.nsall
                + single(
                    s.nadst * single(1.0 - min(1.0, single(single(s.ssdot + s.wsidot) / s.stmwt)))
                )
            )
        c.nrall = single(s.ngrrt - s.nrusrt)
        if s.rtwt > single(0.0001):
            c.nrall = single(
                c.nrall
                + single(
                    s.nadrt * single(1.0 - min(1.0, single(single(s.srdot + s.wridot) / s.rtwt)))
                )
            )
        c.nshall = single(s.ngrsh - s.nrussh)
        c.nsdall = s.ngrsd
        s.wtnla = single(s.wtnla + c.nlall)
        s.wtnsa = single(s.wtnsa + c.nsall)
        s.wtnra = single(s.wtnra + c.nrall)
        s.wtnsha = single(s.wtnsha + c.nshall)
        s.wtnsda = single(s.wtnsda + c.nsdall)
        if s.iswnit == "Y" and s.iswsym == "Y":
            s.dwnoda = single(s.dwnoda + s.nodgr)
            s.wtnfx = single(
                single(
                    single(s.wtnfx + s.nfixn) + single(single(s.nodgr * single(0.16)) * c.pronod)
                )
                - c.ntovr
            )
            s.wtnnag = single(single(s.dwnoda * single(0.16)) * c.pronod)
        s.wtnlo = single(s.wtnlo + c.nloff)
        s.wtnso = single(s.wtnso + c.nsoff)
        s.wtnro = single(s.wtnro + c.nroff)
        s.wtnsho = single(s.wtnsho + c.nshoff)
        s.wtnsdo = single(s.wtnsdo + c.nsdoff)
        if s.iswnit == "Y" and s.iswsym == "Y":
            c.nnoff = single(single(s.ndth * single(0.16)) * c.pronod)
            s.wtnno = single(s.wtnno + c.nnoff)
        c.wtnmob = single(c.wtnmob + s.nminea)
        s.wtnup = single(s.wtnup + s.trnu)
        s.wtnna = single(s.wtnnod + s.wtnno)
        if s.wtlf > single(0.0001) and s.wtlf > s.wtnlf and (s.wtnlf > single(1e-05)):
            s.pcnl = single(single(s.wtnlf / s.wtlf) * 100.0)
        else:
            s.pcnl = 0.0
        if s.stmwt > single(0.0001) and s.wtnst > single(1e-05):
            s.pcnst = single(single(s.wtnst / s.stmwt) * 100.0)
        else:
            s.pcnst = 0.0
        if s.rtwt > single(0.0001) and s.wtnrt > single(1e-05):
            s.pcnrt = single(single(s.wtnrt / s.rtwt) * 100.0)
        else:
            s.pcnrt = 0.0
        if s.shelwt > single(0.0001) and s.wtnsh > single(1e-05):
            s.pcnsh = single(single(s.wtnsh / s.shelwt) * 100.0)
        else:
            s.pcnsh = 0.0
        if s.sdwt > single(0.01):
            s.pcnsd = single(single(s.wtnsd / s.sdwt) * 100.0)
            s.pclsd = single(single(c.wtlsd / s.sdwt) * 100.0)
            s.pccsd = single(single(c.wtcsd / s.sdwt) * 100.0)
        else:
            s.pcnsd = 0.0
            s.pclsd = 0.0
            s.pccsd = 0.0
        if single(s.wtlf - s.wcrlf) > single(0.0001):
            s.rnitp = single(single(100.0 * s.wtnlf) / single(s.wtlf - s.wcrlf))
        else:
            s.rnitp = c.pcnmin
        if single(s.wtlf - s.wcrlf) > single(0.0001):
            s.wnrlf = max(
                single(
                    s.wtnlf - single(single(c.prolff * single(0.16)) * single(s.wtlf - s.wcrlf))
                ),
                0.0,
            )
        else:
            s.wnrlf = 0.0
        if single(s.stmwt - s.wcrst) > single(0.0001):
            s.wnrst = max(
                single(
                    s.wtnst - single(single(c.prostf * single(0.16)) * single(s.stmwt - s.wcrst))
                ),
                0.0,
            )
        else:
            s.wnrst = 0.0
        if s.rtwt > single(0.0001):
            s.wnrrt = max(single(s.wtnrt - single(single(c.prortf * single(0.16)) * s.rtwt)), 0.0)
        else:
            s.wnrrt = 0.0
        if s.shelwt > single(0.0001):
            s.wnrsh = max(single(s.wtnsh - single(single(c.proshf * single(0.16)) * s.shelwt)), 0.0)
        else:
            s.wnrsh = 0.0
        c.senwt[0] = single(single(single(s.sldot + s.wlfdot) + s.ssdot) + s.wtabrt)
        c.senwt[0] = single(max(c.senwt[0], 0.0) * 10.0)
        c.sene[0] = single(single(single(c.nloff + c.nsoff) + c.nshoff) - c.nlpest)
        c.sene[0] = single(max(c.sene[0], 0.0) * 10.0)
        c.senlig[0] = single(
            single(single(single(s.sldot + s.wlfdot) * s.pliglf) + single(s.ssdot * s.pligst))
            + single(s.wtabrt * s.pligsh)
        )
        c.senlig[0] = single(max(c.senlig[0], 0.0) * 10.0)
        for l in range(1, s.nlayr + 1):
            c.senwt[l] = single(s.senrt[l] + s.sennod[l])
            c.senlig[l] = single(single(s.senrt[l] * s.pligrt) + single(s.sennod[l] * s.pligno))
            c.sene[l] = single(
                single(single(s.senrt[l] * s.pcnrt) / 100.0)
                + single(single(s.sennod[l] * c.pronod) * single(0.16))
            )
        c.alfdot = single(
            single(s.wldotn * s.f)
            - single(
                single(
                    single(single(s.sldot + s.wlidot) + s.wlfdot) + single(s.nruslf / single(0.16))
                )
                * s.sla
            )
        )
        if s.wtlf > single(0.0001):
            c.alfdot = single(
                c.alfdot
                + single(
                    single(s.sla * single(s.nadlf / single(0.16)))
                    * single(
                        1.0
                        - min(1.0, single(single(single(s.sldot + s.wlidot) + s.wlfdot) / s.wtlf))
                    )
                )
            )
        s.arealf = single(s.arealf + c.alfdot)
        s.xlai = single(s.arealf / 10000.0)
        if s.arealf > single(1e-05) and s.wtlf > single(0.0001):
            s.sla = single(s.arealf / s.wtlf)
            s.slaad = single(s.arealf / single(s.wtlf - s.wcrlf))
            if s.sla > 999.0:
                s.sla = 0.0
            if s.slaad > 999.0:
                s.slaad = -99.0
        s.laimx = max(s.xlai, s.laimx)
        c.areah = single(s.arealf - s.disla)
        c.areah = max(0.0, c.areah)
        s.xhlai = single(c.areah / 10000.0)
        s.puncsd = single(s.puncsd + c.sdpdot)
        s.seedno = single(s.seedno - s.sdidot)
        s.punctr = single(s.punctr + c.pundot)
        if s.npltd > single(1e-05):
            s.pltpop = single(s.pltpop - s.npltd)
            s.pltpop = max(0.0, s.pltpop)
            if single(s.pltpop * s.rowspc) > single(0.0001):
                s.betn = single(1.0 / single(s.rowspc * s.pltpop))
        if s.ppltd > single(0.0001):
            s.pltpop = single(s.pltpop - single(single(s.ppltd * s.pltpop) / 100.0))
            s.pltpop = max(0.0, s.pltpop)
            if single(s.pltpop * s.rowspc) > single(0.0001):
                s.betn = single(1.0 / single(s.rowspc * s.pltpop))
        if s.topwt < single(1e-05) or s.stmwt < single(1e-05):
            stress(s)
            return
        if s.ihari != "R" and s.ihari != "D" and (s.rtwt < single(1e-05) or s.wtlf < single(1e-05)):
            stress(s)
            return
        s.senesce_reswt = c.senwt.copy()
        s.senesce_reslig = c.senlig.copy()
        for l in range(s.nlayr + 1):
            s.senesce_rese[l] = c.sene[l]


def stress(s: State) -> None:
    """Record crop failure due to depleted biomass."""
    s.totwt = max(0.0, s.totwt)
    s.topwt = max(0.0, s.topwt)
    s.wtlf = max(0.0, s.wtlf)
    s.stmwt = max(0.0, s.stmwt)
    s.sdwt = max(0.0, s.sdwt)
    s.shelwt = max(0.0, s.shelwt)
    s.rtwt = max(0.0, s.rtwt)
    s.podwt = max(0.0, s.podwt)
    s.dwnod = max(0.0, s.dwnod)
    if s.mdate < 0:
        s.mdate = s.yrdoy
        s.cropstatus = 39
    if s.ihari == "M":
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        year, doy = yr_doy(s.yrdoy)
        message = [
            f"Plant died due to extreme stress at {i_fmt(dap, 3)} days after planting.",
            (
                f"(DAY : {year:4d} {doy:3d}; TURFAC : {f_fmt(s.turfac, 5, 2)}; "
                f"AGEFAC : {f_fmt(s.agefac, 5, 2)}  )"
            ),
        ]
        warning("CRPGRO", message)
        overview.write("", f"  {message[0]:78s}", f"  {message[1]:78s}")


def senes(s: State, phase: Phase | int) -> None:
    """Calculate leaf and stem senescence and their nitrogen losses."""
    c = s.senes
    if phase == Phase.SEASINIT:
        s.ssdot = 0.0
        s.sldot = 0.0
        s.slndot = 0.0
        s.ssndot = 0.0
        c.rattp = 1.0
        for i in range(1, 5 + 1):
            c.swfcab[i] = 1.0
    elif phase == Phase.INTEGR:
        for i in range(5, 2 - 1, -1):
            c.swfcab[i] = c.swfcab[i - 1]
        c.swfcab[1] = s.swfac
        c.rattp = c.swfcab[5]
        s.ssdot = 0.0
        s.sldot = 0.0
        s.slndot = 0.0
        s.ssndot = 0.0
        if s.das <= s.nr7 and s.vstage >= 1.0:
            if s.vstage >= 5.0:
                c.porlft = single(1.0 - tabex(c.senpor, c.xstage, s.vstage, 4))
                if single(s.wtlf * single(1.0 - s.rhol)) > single(s.clw * c.porlft):
                    s.sldot = single(
                        single(s.wtlf * single(1.0 - s.rhol)) - single(s.clw * c.porlft)
                    )
            c.lfsen = single(single(c.senrte * s.nruslf) / single(0.16))
            c.lfsen = min(s.wtlf, c.lfsen)
            s.sldot = single(s.sldot + c.lfsen)
            s.sldot = min(s.wtlf, s.sldot)
            c.ltsen = 0.0
            if s.par > 0.0:
                c.lcmp = single(-single(1.0 / s.kcan) * logf(single(c.icmp / s.par)))
                c.ltsen = single(single(s.dtx * single(s.xlai - c.lcmp)) / c.tcmp)
                c.ltsen = max(0.0, c.ltsen)
            s.sldot = single(s.sldot + single(single(c.ltsen * 10000.0) / s.slaad))
            c.wsloss = single(single(c.senday * single(1.0 - c.rattp)) * s.wtlf)
            if c.wsloss > 0.0:
                c.porlft = single(1.0 - tabex(c.senmax, c.xsenmx, s.vstage, 4))
                c.wsloss = min(c.wsloss, single(s.wtlf - single(s.clw * c.porlft)))
                c.wsloss = max(c.wsloss, 0.0)
                s.slndot = c.wsloss
            if s.ozon7 > s.obase and s.iswdis == "O":
                c.slfo3 = single(
                    single(
                        single(single(s.sfoz1 / 1000) * s.ozon7)
                        - single(single(s.sfoz1 / 1000) * s.obase)
                    )
                    * s.wtlf
                )
                c.slfo3 = min(c.slfo3, s.wtlf)
                c.slfo3 = max(c.slfo3, 0.0)
            else:
                c.slfo3 = 0.0
            s.slndot = max(s.slndot, c.slfo3)
            s.sldot = single(s.sldot + s.slndot)
            s.ssdot = single(s.sldot * c.porpt)
            s.ssdot = min(s.ssdot, single(single(0.1) * s.stmwt))
            s.ssndot = single(s.slndot * c.porpt)
            s.ssndot = min(s.ssdot, s.ssndot)
        elif s.das > s.nr7:
            if s.wtlf > single(0.0001):
                s.sldot = single(s.wtlf * c.senrt2)
                s.slndot = s.sldot
                s.ssdot = single(s.sldot * c.porpt)
                s.ssndot = s.ssdot
            else:
                s.sldot = 0.0
                s.ssdot = 0.0
                s.slndot = 0.0
                s.ssndot = 0.0
            if s.stmwt < single(0.0001):
                s.slndot = 0.0
                s.ssndot = 0.0


def freeze(s: State) -> None:
    """Apply frost injury and set a lethal frost harvest date."""
    s.wlfdot = single(single(s.wtlf - s.sldot) - single(s.nruslf / single(0.16)))
    if s.tmin < s.freez2 and s.mdate < 0:
        s.mdate = s.yrdoy
        s.cropstatus = 32
    dap = max(0, timdif(s.yrplt, s.yrdoy))
    message = f"Freeze occurred at {i_fmt(dap, 4)} days after planting."
    # FREEZE writes the second line to OVERVIEW only.
    day = f"  (DAY : {s.yrdoy:7d} )"
    warning("FREEZE", [message])
    overview.write("", f"     {message:78s}", f"     {day:78s}")
