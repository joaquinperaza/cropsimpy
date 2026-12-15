"""Apply mass and nitrogen flows and update leaf area and litter.

Fortran sources: Plant/CROPGRO/GROW.for, Plant/CROPGRO/SENES.for, Plant/CROPGRO/FREEZE.for.
"""

from math import log

from cropsimpy.core import overview
from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import f_fmt, i_fmt
from cropsimpy.core.messages import warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import tabex

from .state import EMERG, State


def seed_cost(s: State, sdpror: float) -> float:
    """GROW, RUNINIT. INCOMP updates SDPROR later, at SEASINIT."""
    c = s.grow
    return (
        30.0
        / 44.0
        * (
            c.pminsd * 0.073
            + s.pligsd * 0.659
            + c.poasd * (-0.011)
            + (c.sdlip * 1.720 + c.pcarsd * 0.170) * (1.0 - sdpror)
        )
    )


def grow(s: State, phase: Phase | int) -> None:
    """Apply mass and nitrogen flows and update leaf area and litter."""
    c = s.grow
    if phase == Phase.RUNINIT:
        if c.crop != "FA":
            s.rowspc = s.rowspc / 100.0
            if s.rowspc * s.pltpop > 1.0e-4:
                s.betn = 1.0 / (s.rowspc * s.pltpop)
            else:
                s.betn = 0.0
            c.cpflf = (
                30.0
                / 44.0
                * (
                    c.pliplf * 1.720
                    + s.pliglf * 0.659
                    + c.poalf * (-0.011)
                    + c.pminlf * c.rmin
                    + c.pcarlf * 0.170
                )
            )
            c.cpfstm = (
                30.0
                / 44.0
                * (
                    c.plipst * 1.720
                    + s.pligst * 0.659
                    + c.poast * (-0.011)
                    + c.pminst * c.rmin
                    + c.pcarst * 0.170
                )
            )
            c.cpfrt = (
                30.0
                / 44.0
                * (
                    c.pliprt * 1.720
                    + s.pligrt * 0.659
                    + c.poart * (-0.011)
                    + c.pminrt * c.rmin
                    + c.pcarrt * 0.170
                )
            )
            c.cpfnod = (
                30.0
                / 44.0
                * (
                    c.plipno * 1.720
                    + s.pligno * 0.659
                    + c.poano * (-0.011)
                    + c.pminno * c.rmin
                    + c.pcarno * 0.170
                )
            )
            c.cpfsh1 = (
                30.0
                / 44.0
                * (
                    c.plipsh * 1.720
                    + s.pligsh * 0.659
                    + c.poash * (-0.011)
                    + c.pminsh * 0.073
                    + c.pcarsh * 0.170
                )
            )
            c.cpfsd1 = seed_cost(s, s.sdpror)
            c.pcnmin = c.prolff * 16.0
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
        s.sdrate = c.wtpsd * s.pltpop / 0.8 * 10
        if c.plme != "T":
            s.wtnew = c.wtfsd * c.wtpsd
            s.totwt = s.wtnew * s.pltpop
        else:
            s.totwt = c.sdwtpl / 10.0
            s.wtnew = s.totwt / s.pltpop
        s.wtlf = s.frlf * s.totwt
        s.stmwt = s.frstm * s.totwt
        s.topwt = s.wtlf + s.stmwt
        s.rtwt = s.totwt - s.topwt
        c.wlfi = s.wtlf
        c.wsti = s.stmwt
        c.wrti = s.rtwt
        s.clw = s.wtlf
        s.csw = s.stmwt
        s.wcrlf = c.alphl * s.wtlf
        s.wcrst = c.alphs * s.stmwt
        s.wcrrt = c.alphr * s.rtwt
        s.rhol = c.alphl
        c.rhor = c.alphr
        s.rhos = c.alphs
        c.rhosh = c.alphsh
        c.wrcldt = 0.0
        c.wrcsdt = 0.0
        c.wrcrdt = 0.0
        c.wrcshd = 0.0
        s.wtnlf = c.wlfi * c.prolfi * 0.16
        s.wtnst = c.wsti * c.prosti * 0.16
        s.wtnrt = c.wrti * c.prorti * 0.16
        s.wtnsh = 0.0
        s.wtnsd = 0.0
        c.wtntot = s.wtnlf + s.wtnst + s.wtnrt + s.wtnsh + s.wtnsd
        s.sdnpl = c.wtpsd * c.sdpro * 0.16 * 0.75 * s.pltpop - (s.wtnlf + s.wtnst + s.wtnrt)
        s.sdnpl = max(s.sdnpl, 0.0)
        s.seedni = s.wtnlf + s.wtnst + s.wtnrt + s.sdnpl
        s.wtnla = s.wtnlf
        s.wtnsa = s.wtnst
        s.wtnra = s.wtnrt
        s.pcnl = s.wtnlf / c.wlfi * 100.0
        s.rnitp = s.pcnl
        s.pcnst = s.wtnst / c.wsti * 100.0
        s.pcnrt = s.wtnrt / c.wrti * 100.0
        s.arealf = s.wtlf * s.f
        c.areah = s.arealf
        s.sla = s.arealf / s.wtlf
        s.slaad = s.arealf / (s.wtlf - s.wcrlf)
        s.xlai = s.arealf / 10000.0
        s.xhlai = s.xlai
    elif phase == Phase.INTEGR:
        c.nlpest = 0.0
        s.growth = s.wldotn + s.wsdotn + s.wrdotn + s.wshdtn + s.wsddtn + s.nodgr
        s.grwres = (
            s.wldotn * c.cpflf
            + s.wsdotn * c.cpfstm
            + s.wrdotn * c.cpfrt
            + s.nodgr * c.cpfnod
            + s.wshdtn * c.cpfsh1
            + s.wsddtn * c.cpfsd1
            + 30.0
            / 44
            * (s.trno3u / 0.16 * 1.798 + s.trnh4u / 0.16 * 0.462 + s.nfixn / 0.16 * 1.798)
        )
        c.wldot = s.wldotn - s.sldot - s.wlidot - s.wlfdot - s.nruslf / 0.16 - s.cruslf
        s.shutmob = (s.nruslf / 0.16 + s.cruslf) * 10.0
        if s.wtlf > 1.0e-4:
            c.wldot = c.wldot + (s.cadlf + s.nadlf / 0.16) * (
                1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf)
            )
            c.add = (s.cadlf + s.nadlf / 0.16) * (
                1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf)
            )
            s.shutmob = s.shutmob - c.add * 10.0
        else:
            c.add = 0.0
        if c.wldot < 0.0:
            c.wldot = max(c.wldot, -s.wtlf)
        c.wsdot = s.wsdotn - s.ssdot - s.wsidot - s.nrusst / 0.16 - s.crusst
        s.shutmob = s.shutmob + (s.nrusst / 0.16 + s.crusst) * 10.0
        if s.stmwt > 1.0e-4:
            c.wsdot = c.wsdot + (s.cadst + s.nadst / 0.16) * (
                1.0 - min(1.0, (s.ssdot + s.wsidot) / s.stmwt)
            )
            c.add = (s.cadst + s.nadst / 0.16) * (1.0 - min(1.0, (s.ssdot + s.wsidot) / s.stmwt))
            s.shutmob = s.shutmob - c.add * 10.0
        else:
            c.add = 0.0
        if c.wsdot < 0.0:
            c.wsdot = max(c.wsdot, -s.stmwt)
        c.wrdot = s.wrdotn - s.srdot - s.nrusrt / 0.16 - s.crusrt - s.wridot
        s.rootmob = (s.nrusrt / 0.16 + s.crusrt) * 10.0
        if s.rtwt > 1.0e-4:
            c.wrdot = c.wrdot + (s.nadrt / 0.16) * (1.0 - min(1.0, (s.srdot + s.wridot) / s.rtwt))
            c.add = (s.nadrt / 0.16) * (1.0 - min(1.0, (s.srdot + s.wridot) / s.rtwt))
            s.rootmob = s.rootmob - c.add * 10.0
        else:
            c.add = 0.0
        if c.wrdot < 0.0:
            c.wrdot = max(c.wrdot, -s.rtwt)
        s.wshidt = min(s.wshidt, s.shelwt)
        c.wshdot = s.wshdtn - s.wshidt - s.wtabrt - s.toshmine - s.tochmine - s.hshelwt
        if c.wshdot < 0.0:
            c.wshdot = max(c.wshdot, -s.shelwt)
        s.shelmob = (s.toshmine + s.tochmine) * 10.0
        s.swidot = min(s.swidot, s.sdwt)
        c.wsddot = s.wsddtn - s.swidot - s.hsdwt
        if c.wsddot < 0.0:
            c.wsddot = max(c.wsddot, -s.sdwt)
        c.wtlsd = c.wtlsd + c.wsddot * s.potlip
        c.wtcsd = c.wtcsd + c.wsddot * s.potcar
        c.wndot = s.nodgr - s.ndth
        c.wpdot = c.wshdot + c.wsddot - s.hpodwt
        if c.wpdot < 0.0:
            c.wpdot = max(c.wpdot, -s.podwt)
        c.wdot = c.wldot + c.wsdot + c.wrdot + c.wpdot + c.wndot
        if s.growth > 1.0e-4:
            if c.xpodf == "PD":
                s.xpod = 0.17 * (s.wsddtn + s.wshdtn) / s.growth + 0.83 * s.xpod
            elif c.xpodf == "SD":
                s.xpod = 0.17 * (s.wsddtn) / s.growth + 0.83 * s.xpod
            else:
                raise ValueError("unknown XPODF")
        s.totwt = s.totwt + c.wdot
        s.topwt = s.topwt + c.wsdot + c.wldot + c.wpdot
        s.wtlf = s.wtlf + c.wldot
        s.stmwt = s.stmwt + c.wsdot
        s.sdwt = s.sdwt + c.wsddot
        s.shelwt = s.shelwt + c.wshdot
        s.rtwt = s.rtwt + c.wrdot
        s.podwt = s.podwt + c.wpdot
        s.dwnod = s.dwnod + c.wndot
        c.tgrow = c.tgrow + s.growth
        s.lintw = s.lintw + c.ltdot
        s.clw = s.clw + s.wldotn
        s.csw = s.csw + s.wsdotn
        if s.yrdoy == s.yrnr1:
            s.canwaa = s.topwt
        elif s.yrdoy == s.mdate:
            c.sdwtam = s.sdwt
        c.wsdman = min(s.sdwt, s.shelwt)
        s.wtmain = s.totwt - s.sdwt + c.wsdman
        c.wrcldt = c.alphl * s.wldotn - s.cruslf - s.rhol * (s.slndot + s.wlidot + s.wlfdot)
        if s.wtlf > 1.0e-4:
            c.wrcldt = c.wrcldt + s.cadlf * (
                1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf)
            )
        c.wrcsdt = c.alphs * c.wsdot - s.crusst - s.rhos * s.ssndot
        if s.stmwt > 1.0e-4:
            c.wrcsdt = c.wrcsdt + s.cadst * (1.0 - min(1.0, (s.ssdot + s.wsidot) / s.stmwt))
        c.wrcrdt = c.alphr * c.wrdot - s.crusrt - c.rhor * s.srdot
        c.wrcshd = c.alphsh * c.wshdot - s.crussh - c.rhosh * (s.wtabrt + s.wtshmt + s.wshidt)
        s.wcrlf = s.wcrlf + c.wrcldt
        s.wcrst = s.wcrst + c.wrcsdt
        s.wcrrt = s.wcrrt + c.wrcrdt
        s.wcrsh = s.wcrsh + c.wrcshd
        if s.wcrlf <= 1.0e-30:
            s.wcrlf = 0.0
        if s.wcrst <= 1.0e-30:
            s.wcrst = 0.0
        if s.wcrrt <= 1.0e-30:
            s.wcrrt = 0.0
        if s.wcrsh <= 1.0e-30:
            s.wcrsh = 0.0
        s.wtlo = s.wtlo + s.sldot + s.wlidot + s.wlfdot
        s.wtso = s.wtso + s.ssdot + s.wsidot
        s.wtro = s.wtro + s.srdot + s.wridot
        s.wtsho = s.wtsho + s.wtabrt + s.wshidt
        s.wtsdo = s.wtsdo + s.swidot
        s.wtnoo = s.wtnoo + s.ndth
        s.wtco = s.wtlo + s.wtso + s.wtsho + s.wtsdo
        if s.wtlf > 0.0001:
            s.rhol = s.wcrlf / s.wtlf
        else:
            s.rhol = 0.0
        if s.stmwt > 0.0001:
            s.rhos = s.wcrst / s.stmwt
        else:
            s.rhos = 0.0
        if s.rtwt > 0.0001:
            c.rhor = s.wcrrt / s.rtwt
        else:
            c.rhor = 0.0
        if s.shelwt > 0.0001:
            c.rhosh = s.wcrsh / s.shelwt
        else:
            c.rhosh = 0.0
        c.nloff = (s.slndot + s.wlidot + s.wlfdot) * (s.pcnl / 100.0) + (
            s.sldot - s.slndot
        ) * c.prolff * 0.16
        c.nlpest = c.nlpest + s.wlidot * s.pcnl / 100.0
        c.nloff = max(c.nloff, 0.0)
        c.nldot = s.ngrlf - c.nloff - s.nruslf
        if s.wtlf > 1.0e-4:
            c.nldot = c.nldot + s.nadlf * (1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf))
        c.nsoff = (s.ssndot + s.wsidot) * (s.pcnst / 100.0) + (s.ssdot - s.ssndot) * c.prostf * 0.16
        c.nlpest = c.nlpest + s.wsidot * s.pcnst / 100.0
        c.nsoff = max(c.nsoff, 0.0)
        c.nsdot = s.ngrst - c.nsoff - s.nrusst
        if s.stmwt > 1.0e-4:
            c.nsdot = c.nsdot + s.nadst * (1.0 - min(1.0, (s.ssdot + s.wsidot) / s.stmwt))
        c.nroff = (s.srdot + s.wridot) * (s.pcnrt / 100.0)
        c.nroff = max(c.nroff, 0.0)
        c.nrdot = s.ngrrt - c.nroff - s.nrusrt
        if s.rtwt > 1.0e-4:
            c.nrdot = c.nrdot + s.nadrt * (1.0 - min(1.0, (s.srdot + s.wridot) / s.rtwt))
        c.nshoff = (s.wtabrt + s.wshidt + s.hshelwt) * (s.pcnsh / 100.0)
        c.nhshwt = c.nhshwt + s.hshelwt * s.pcnsh / 100.0
        c.nlpest = c.nlpest + s.wshidt * s.pcnsh / 100.0
        c.nshoff = max(c.nshoff, 0.0)
        c.nshdot = s.ngrsh - c.nshoff - s.nrussh
        c.nsdoff = (s.swidot + s.hsdwt) * (s.pcnsd / 100.0)
        c.nhsdwt = c.nhsdwt + s.hsdwt * s.pcnsh / 100.0
        c.nsdoff = max(c.nsdoff, 0.0)
        c.nsddot = s.ngrsd - c.nsdoff
        if (c.nldot < 0.0) and (abs(c.nldot) > s.wtnlf):
            c.nldot = -s.wtnlf
        s.wtnlf = s.wtnlf + c.nldot
        if (c.nsdot < 0.0) and (abs(c.nsdot) > s.wtnst):
            c.nsdot = -s.wtnst
        s.wtnst = s.wtnst + c.nsdot
        if (c.nrdot < 0.0) and (abs(c.nrdot) > s.wtnrt):
            c.nrdot = -s.wtnrt
        s.wtnrt = s.wtnrt + c.nrdot
        s.wtnnod = s.dwnod * 0.16 * c.pronod
        if (c.nshdot < 0.0) and (abs(c.nshdot) > s.wtnsh):
            c.nshdot = -s.wtnsh
        s.wtnsh = s.wtnsh + c.nshdot
        if (c.nsddot < 0.0) and (abs(c.nsddot) > s.wtnsd):
            c.nsddot = -s.wtnsd
        s.wtnsd = s.wtnsd + c.nsddot
        c.wtntot = s.wtnlf + s.wtnst + s.wtnrt + s.wtnsh + s.wtnsd + s.wtnnod
        s.wtncan = s.wtnlf + s.wtnst + s.wtnsh + s.wtnsd
        if s.yrdoy == s.yrnr1:
            s.cannaa = s.wtncan
        c.nlall = s.ngrlf - s.nruslf
        if s.wtlf > 1.0e-4:
            c.nlall = c.nlall + s.nadlf * (1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf))
        c.nsall = s.ngrst - s.nrusst
        if s.stmwt > 1.0e-4:
            c.nsall = c.nsall + s.nadst * (1.0 - min(1.0, (s.ssdot + s.wsidot) / s.stmwt))
        c.nrall = s.ngrrt - s.nrusrt
        if s.rtwt > 1.0e-4:
            c.nrall = c.nrall + s.nadrt * (1.0 - min(1.0, (s.srdot + s.wridot) / s.rtwt))
        c.nshall = s.ngrsh - s.nrussh
        c.nsdall = s.ngrsd
        s.wtnla = s.wtnla + c.nlall
        s.wtnsa = s.wtnsa + c.nsall
        s.wtnra = s.wtnra + c.nrall
        s.wtnsha = s.wtnsha + c.nshall
        s.wtnsda = s.wtnsda + c.nsdall
        if s.iswnit == "Y" and s.iswsym == "Y":
            s.dwnoda = s.dwnoda + s.nodgr
            s.wtnfx = s.wtnfx + s.nfixn + (s.nodgr * 0.16 * c.pronod) - c.ntovr
            s.wtnnag = s.dwnoda * 0.16 * c.pronod
        s.wtnlo = s.wtnlo + c.nloff
        s.wtnso = s.wtnso + c.nsoff
        s.wtnro = s.wtnro + c.nroff
        s.wtnsho = s.wtnsho + c.nshoff
        s.wtnsdo = s.wtnsdo + c.nsdoff
        if s.iswnit == "Y" and s.iswsym == "Y":
            c.nnoff = s.ndth * 0.16 * c.pronod
            s.wtnno = s.wtnno + c.nnoff
        c.wtnmob = c.wtnmob + s.nminea
        s.wtnup = s.wtnup + s.trnu
        s.wtnna = s.wtnnod + s.wtnno
        if (s.wtlf > 1.0e-4) and (s.wtlf > s.wtnlf) and (s.wtnlf > 1.0e-5):
            s.pcnl = s.wtnlf / s.wtlf * 100.0
        else:
            s.pcnl = 0.0
        if (s.stmwt > 1.0e-4) and (s.wtnst > 1.0e-5):
            s.pcnst = s.wtnst / s.stmwt * 100.0
        else:
            s.pcnst = 0.0
        if (s.rtwt > 1.0e-4) and (s.wtnrt > 1.0e-5):
            s.pcnrt = s.wtnrt / s.rtwt * 100.0
        else:
            s.pcnrt = 0.0
        if (s.shelwt > 1.0e-4) and (s.wtnsh > 1.0e-5):
            s.pcnsh = s.wtnsh / s.shelwt * 100.0
        else:
            s.pcnsh = 0.0
        if s.sdwt > 0.01:
            s.pcnsd = s.wtnsd / s.sdwt * 100.0
            s.pclsd = c.wtlsd / s.sdwt * 100.0
            s.pccsd = c.wtcsd / s.sdwt * 100.0
        else:
            s.pcnsd = 0.0
            s.pclsd = 0.0
            s.pccsd = 0.0
        if (s.wtlf - s.wcrlf) > 1.0e-4:
            s.rnitp = 100.0 * s.wtnlf / (s.wtlf - s.wcrlf)
        else:
            s.rnitp = c.pcnmin
        if (s.wtlf - s.wcrlf) > 1.0e-4:
            s.wnrlf = max(s.wtnlf - c.prolff * 0.16 * (s.wtlf - s.wcrlf), 0.0)
        else:
            s.wnrlf = 0.0
        if (s.stmwt - s.wcrst) > 1.0e-4:
            s.wnrst = max(s.wtnst - c.prostf * 0.16 * (s.stmwt - s.wcrst), 0.0)
        else:
            s.wnrst = 0.0
        if s.rtwt > 1.0e-4:
            s.wnrrt = max(s.wtnrt - c.prortf * 0.16 * s.rtwt, 0.0)
        else:
            s.wnrrt = 0.0
        if s.shelwt > 1.0e-4:
            s.wnrsh = max(s.wtnsh - c.proshf * 0.16 * s.shelwt, 0.0)
        else:
            s.wnrsh = 0.0
        c.senwt[0] = s.sldot + s.wlfdot + s.ssdot + s.wtabrt
        c.senwt[0] = max(c.senwt[0], 0.0) * 10.0
        c.sene[0] = c.nloff + c.nsoff + c.nshoff - c.nlpest
        c.sene[0] = max(c.sene[0], 0.0) * 10.0
        c.senlig[0] = (s.sldot + s.wlfdot) * s.pliglf + s.ssdot * s.pligst + s.wtabrt * s.pligsh
        c.senlig[0] = max(c.senlig[0], 0.0) * 10.0
        for l in range(1, s.nlayr + 1):
            c.senwt[l] = s.senrt[l] + s.sennod[l]
            c.senlig[l] = s.senrt[l] * s.pligrt + s.sennod[l] * s.pligno
            c.sene[l] = s.senrt[l] * s.pcnrt / 100.0 + s.sennod[l] * c.pronod * 0.16
        c.alfdot = s.wldotn * s.f - (s.sldot + s.wlidot + s.wlfdot + s.nruslf / 0.16) * s.sla
        if s.wtlf > 1.0e-4:
            c.alfdot = c.alfdot + s.sla * (s.nadlf / 0.16) * (
                1.0 - min(1.0, (s.sldot + s.wlidot + s.wlfdot) / s.wtlf)
            )
        s.arealf = s.arealf + c.alfdot
        s.xlai = s.arealf / 10000.0
        if s.arealf > 0.00001 and s.wtlf > 1.0e-4:
            s.sla = s.arealf / s.wtlf
            s.slaad = s.arealf / (s.wtlf - s.wcrlf)
            if s.sla > 999.0:
                s.sla = 0.0
            if s.slaad > 999.0:
                s.slaad = -99.0
        s.laimx = max(s.xlai, s.laimx)
        c.areah = s.arealf - s.disla
        c.areah = max(0.0, c.areah)
        s.xhlai = c.areah / 10000.0
        s.puncsd = s.puncsd + c.sdpdot
        s.seedno = s.seedno - s.sdidot
        s.punctr = s.punctr + c.pundot
        if s.npltd > 1.0e-5:
            s.pltpop = s.pltpop - s.npltd
            s.pltpop = max(0.0, s.pltpop)
            if s.pltpop * s.rowspc > 1.0e-4:
                s.betn = 1.0 / (s.rowspc * s.pltpop)
        if s.ppltd > 1.0e-4:
            s.pltpop = s.pltpop - s.ppltd * s.pltpop / 100.0
            s.pltpop = max(0.0, s.pltpop)
            if s.pltpop * s.rowspc > 1.0e-4:
                s.betn = 1.0 / (s.rowspc * s.pltpop)
        if s.topwt < 0.00001 or s.stmwt < 0.00001:
            stress(s)
            return
        if s.ihari != "R" and s.ihari != "D" and (s.rtwt < 0.00001 or s.wtlf < 0.00001):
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
        year, doy = divmod(s.yrdoy, 1000)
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
                c.porlft = 1.0 - tabex(c.senpor, c.xstage, s.vstage, 4)
                if (s.wtlf * (1.0 - s.rhol)) > s.clw * c.porlft:
                    s.sldot = s.wtlf * (1.0 - s.rhol) - s.clw * c.porlft
            c.lfsen = c.senrte * s.nruslf / 0.16
            c.lfsen = min(s.wtlf, c.lfsen)
            s.sldot = s.sldot + c.lfsen
            s.sldot = min(s.wtlf, s.sldot)
            c.ltsen = 0.0
            if s.par > 0.0:
                c.lcmp = -(1.0 / s.kcan) * log(c.icmp / s.par)
                c.ltsen = s.dtx * (s.xlai - c.lcmp) / c.tcmp
                c.ltsen = max(0.0, c.ltsen)
            s.sldot = s.sldot + c.ltsen * 10000.0 / s.slaad
            c.wsloss = c.senday * (1.0 - c.rattp) * s.wtlf
            if c.wsloss > 0.0:
                c.porlft = 1.0 - tabex(c.senmax, c.xsenmx, s.vstage, 4)
                c.wsloss = min(c.wsloss, s.wtlf - s.clw * c.porlft)
                c.wsloss = max(c.wsloss, 0.0)
                s.slndot = c.wsloss
            if s.ozon7 > s.obase and s.iswdis == "O":
                c.slfo3 = (s.sfoz1 / 1000 * s.ozon7 - (s.sfoz1 / 1000 * s.obase)) * s.wtlf
                c.slfo3 = min(c.slfo3, s.wtlf)
                c.slfo3 = max(c.slfo3, 0.0)
            else:
                c.slfo3 = 0.0
            s.slndot = max(s.slndot, c.slfo3)
            s.sldot = s.sldot + s.slndot
            s.ssdot = s.sldot * c.porpt
            s.ssdot = min(s.ssdot, 0.1 * s.stmwt)
            s.ssndot = s.slndot * c.porpt
            s.ssndot = min(s.ssdot, s.ssndot)
        elif s.das > s.nr7:
            if s.wtlf > 0.0001:
                s.sldot = s.wtlf * c.senrt2
                s.slndot = s.sldot
                s.ssdot = s.sldot * c.porpt
                s.ssndot = s.ssdot
            else:
                s.sldot = 0.0
                s.ssdot = 0.0
                s.slndot = 0.0
                s.ssndot = 0.0
            if s.stmwt < 0.0001:
                s.slndot = 0.0
                s.ssndot = 0.0


def freeze(s: State) -> None:
    """Apply frost injury and set a lethal frost harvest date."""
    s.wlfdot = s.wtlf - s.sldot - s.nruslf / 0.16
    if s.tmin < s.freez2 and s.mdate < 0:
        s.mdate = s.yrdoy
        s.cropstatus = 32
    dap = max(0, timdif(s.yrplt, s.yrdoy))
    message = f"Freeze occurred at {i_fmt(dap, 4)} days after planting."
    # FREEZE writes the second line to OVERVIEW only.
    day = f"  (DAY : {s.yrdoy:7d} )"
    warning("FREEZE", [message])
    overview.write("", f"     {message:78s}", f"     {day:78s}")
