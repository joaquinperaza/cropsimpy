"""Allocate assimilates and nitrogen to vegetative growth.

Fortran sources: Plant/CROPGRO/VEGGR.for, Plant/CROPGRO/CANOPY.for.
"""

from collections.abc import Callable
from math import exp

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import tabex

from .state import EMERG, State


def _partition_growth(s: State, real: Callable[[float], float]) -> None:
    """Partition the post-PODS budget among leaves, stems and roots.

    Keep the order of VEGGR.for. In particular, the second allocation cap
    uses the *updated* leaf fraction, and N scales all three dry weights
    only when the minimum N requirement exceeds the remaining supply.
    """
    c = s.veggr
    c.suppn = real(real(s.nfixn + s.trnu) + s.nminea)
    c.nstfac = max(min(c.nstfac, 1.0), real(0.1))
    c.pnstres = c.xnstres
    required = real(c.nstfac * s.ndmnew)
    if c.suppn < required and s.ndmnew > 0.0 and s.yrdoy != s.yremrg:
        c.xnstres = min(1.0, real(c.suppn / required))
    else:
        c.xnstres = 1.0
    s.nstres = real(real(c.xnstres * 0.5) + real(c.pnstres * 0.5))
    stress = real(1.0 - min(s.turfac, s.nstres, s.pstres2))
    shift = real(real(c.atop * stress) * real(1.0 - s.frrt))
    s.frrt = real(shift + s.frrt)
    c.cumtur = real(real(real(0.95) * c.cumtur) + real(real(0.05) * s.turfac))
    if single(c.cumtur) < single(1.0e-7):
        c.cumtur = 0.0
    adjustment = real(1.0 + real(real(0.6) * real(1.0 - c.cumtur)))
    shoot = real(1.0 - s.frrt)
    leaf = real(real(adjustment * shoot) * s.frlf)
    s.frlf = min(real(leaf / real(s.frlf + s.frstm)), real(real(0.90) * shoot))
    s.frstm = real(shoot - s.frlf)
    total = max(real(0.001), real(s.frlf + s.frstm))
    s.frlf = min(s.frlf, real(real(s.frlf * real(0.98)) / total))
    total = max(real(0.001), real(s.frlf + s.frstm))
    s.frstm = min(s.frstm, real(real(s.frstm * real(0.98)) / total))
    s.frrt = real(real(1.0 - s.frlf) - s.frstm)
    s.agrvg = real(real(real(s.agrlf * s.frlf) + real(s.agrrt * s.frrt)) + real(s.agrstm * s.frstm))
    c.vgrdem = real(s.pgavl / s.agrvg)
    s.wldotn = real(s.frlf * c.vgrdem)
    s.wsdotn = real(s.frstm * c.vgrdem)
    s.wrdotn = real(s.frrt * c.vgrdem)
    s.ngrlf = real(s.wldotn * s.fninl)
    s.ngrst = real(s.wsdotn * s.fnins)
    s.ngrrt = real(s.wrdotn * s.fninr)
    c.ngrveg = real(real(s.ngrlf + s.ngrst) + s.ngrrt)
    c.ngrlfg = real(s.wldotn * c.fninlg)
    c.ngrstg = real(s.wsdotn * c.fninsg)
    c.ngrrtg = real(s.wrdotn * c.fninrg)
    c.ngrvgg = real(real(c.ngrlfg + c.ngrstg) + c.ngrrtg)
    c.nratio = 1.0
    if s.navl < c.ngrvgg:
        if c.ngrvgg > 0.0:
            c.nratio = real(s.navl / c.ngrvgg)
            s.wldotn = real(s.wldotn * c.nratio)
            s.wsdotn = real(s.wsdotn * c.nratio)
            s.wrdotn = real(s.wrdotn * c.nratio)
            s.ngrlf = real(c.ngrlfg * c.nratio)
            s.ngrst = real(c.ngrstg * c.nratio)
            s.ngrrt = real(c.ngrrtg * c.nratio)
    elif c.ngrveg > 0.0 and s.navl < c.ngrveg:
        s.ngrlf = min(real(real(s.navl * s.ngrlf) / c.ngrveg), s.ngrlf)
        s.ngrst = min(real(real(s.navl * s.ngrst) / c.ngrveg), s.ngrst)
        s.ngrrt = min(real(real(s.navl * s.ngrrt) / c.ngrveg), s.ngrrt)


def veggr(s: State, phase: Phase | int) -> None:
    """Allocate assimilates and nitrogen to vegetative growth."""
    c = s.veggr
    if phase == Phase.SEASINIT:
        s.cadlf = 0.0
        s.cadst = 0.0
        s.cminea = 0.0
        s.cruslf = 0.0
        s.crusrt = 0.0
        s.crusst = 0.0
        c.cumtur = 1.0
        s.excess = 1.0
        c.fninlg = 0.0
        c.fninrg = 0.0
        c.fninsg = 0.0
        s.nadlf = 0.0
        s.nadrt = 0.0
        s.nadst = 0.0
        s.ngrlf = 0.0
        s.ngrrt = 0.0
        s.ngrst = 0.0
        s.nstres = 1.0
        c.pgleft = 0.0
        c.suppn = 0.0
        s.tnleak = 0.0
        c.vgrdem = 0.0
        s.wldotn = 0.0
        s.wrdotn = 0.0
        s.wsdotn = 0.0
        c.pnstres = 1.0
        c.xnstres = 1.0
        canopy(s, phase)
    elif phase == EMERG:
        c.fninlg = c.prolfg * 0.16
        c.fninrg = c.prortg * 0.16
        c.fninsg = c.prostg * 0.16
        c.cumtur = 1.0
        canopy(s, phase)
    elif phase == Phase.INTEGR:
        _partition_growth(s, float)
        if s.navl < c.ngrvgg:
            if c.ngrvgg > 0.0:
                s.agrvg = (
                    s.agrlf * s.frlf * (1.0 - (c.prolfg - c.prolfi) / (1.0 - c.prolfi))
                    + s.agrrt * s.frrt * (1.0 - (c.prortg - c.prorti) / (1.0 - c.prorti))
                    + s.agrstm * s.frstm * (1.0 - (c.prostg - c.prosti) / (1.0 - c.prosti))
                )
        else:
            if s.wldotn > 0.0:
                c.prolft = s.ngrlf * (100.0 / 16.0) / s.wldotn
            else:
                c.prolft = 0.0
            if s.wsdotn > 0.0:
                c.prostt = s.ngrst * (100.0 / 16.0) / s.wsdotn
            else:
                c.prostt = 0.0
            if s.wrdotn > 0.0:
                c.prortt = s.ngrrt * (100.0 / 16.0) / s.wrdotn
            else:
                c.prortt = 0.0
            s.agrvg = (
                s.agrlf * s.frlf * (1.0 - (c.prolft - c.prolfi) / (1.0 - c.prolfi))
                + s.agrrt * s.frrt * (1.0 - (c.prortt - c.prorti) / (1.0 - c.prorti))
                + s.agrstm * s.frstm * (1.0 - (c.prostt - c.prosti) / (1.0 - c.prosti))
            )
        c.pgleft = max(0.0, s.pgavl - ((s.wldotn + s.wsdotn + s.wrdotn) * s.agrvg))
        if c.pgleft < 1.0e-5:
            c.pgleft = 0.0
        if s.pg > 0.0001 and c.pgleft > 0.00001:
            s.excess = (1.20 - min(1.0, max(c.pgleft / s.pg, 0.20))) ** 0.5
        else:
            s.excess = 1.00
        s.cadst = 0.0
        s.cadlf = 0.0
        s.cminea = 0.0
        s.cruslf = 0.0
        s.crusst = 0.0
        s.crusrt = 0.0
        s.crussh = 0.0
        if s.das < s.nr1:
            c.lstr = (1.0 - 0.6 * c.cadstf) / (0.6 * c.cadstf)
        else:
            c.lstr = (1.0 - c.cadstf) / c.cadstf
        if s.stmwt + s.wtlf > 0.0:
            c.lstr = c.lstr * s.wtlf / (s.stmwt + s.wtlf * c.lstr)
        if c.pgleft >= s.cminep:
            s.cadlf = (c.pgleft - s.cminep) / s.pch2o * c.lstr
            s.cadst = (c.pgleft - s.cminep) * (1.0 - c.lstr) / s.pch2o
        else:
            if s.cminep > 0:
                s.cminea = s.cminep - c.pgleft
                s.cruslf = s.cminea / s.cminep * c.cmobmx * s.wcrlf * (s.dtx + s.dxr57)
                s.crusst = s.cminea / s.cminep * c.cmobmx * s.wcrst * (s.dtx + s.dxr57)
                s.crusrt = s.cminea / s.cminep * c.cmobmx * s.wcrrt * (s.dtx + s.dxr57)
                s.crussh = s.cminea / s.cminep * c.cmobmx * s.wcrsh * (s.dtx + s.dxr57)
        s.cadlf = s.cadlf + s.csavev / s.pch2o * c.lstr
        s.cadst = s.cadst + s.csavev * (1.0 - c.lstr) / s.pch2o
        c.nleft = max(0.0, s.navl - (s.ngrlf + s.ngrst + s.ngrrt))
        if c.nleft > 0.0:
            if c.nleft > s.ndmold:
                c.nleak = c.nleft - s.ndmold
                s.tnleak = s.tnleak + c.nleak
                c.nleft = c.nleft - c.nleak
            else:
                c.nleak = 0.0
            c.nadrat = c.nleft / (s.frlf * s.fninl + s.frstm * s.fnins + s.frrt * s.fninr)
            s.nadlf = c.nadrat * s.frlf * s.fninl
            s.nadst = c.nadrat * s.frstm * s.fnins
            s.nadrt = c.nadrat * s.frrt * s.fninr
        else:
            c.nadrat = 0.0
            s.nadst = 0.0
            s.nadlf = 0.0
            s.nadrt = 0.0
        canopy(s, phase)


def canopy(s: State, phase: Phase | int) -> None:
    """Extend canopy height and width as nodes appear."""
    c = s.canopy
    if phase == Phase.SEASINIT:
        s.canht = 0.0
        s.canwh = 0.0
        c.hnhgt = 1.0
        c.cumnht = 1.0
    elif phase == EMERG:
        s.canht = tabex(c.yvsht, c.xvsht, s.vstage, 10)
        s.canwh = tabex(c.yvswh, c.xvsht, s.vstage, 10)
    elif phase == Phase.INTEGR:
        c.hwtem = 0.0
        for i in range(1, 24 + 1):
            c.hwtem = c.hwtem + tabex(c.yhwtem, c.xhwtem, s.tgro[i], 5)
        c.hwtem = c.hwtem / 24
        c.parnod = s.par * exp(-s.kcan * (0.3 * s.xlai))
        c.hpar = tabex(c.yhwpar, c.xhwpar, c.parnod, 8)
        c.wpar = tabex(c.yhwpar, c.xhwpar, s.par, 8)
        c.nhgt = min(c.nhgt, 1.4)
        c.hnhgt = max(0.1, (1.0 - (1.0 - s.nstres) * c.nhgt))
        c.cumnht = 0.75 * c.cumnht + 0.25 * c.hnhgt
        c.rcanht = (
            s.rvstge
            * tabex(c.yvsht, c.xvsht, s.vstage, 10)
            * c.hwtem
            * s.turfac
            * c.hpar
            * c.rhght
            * c.cumnht
        )
        s.canht = s.canht + c.rcanht
        s.canht = max(s.canht, tabex(c.yvsht, c.xvsht, 0.0, 10))
        c.rcanwh = (
            max(0.0, s.rvstge)
            * tabex(c.yvswh, c.xvsht, s.vstage, 10)
            * c.hwtem
            * s.turfac
            * c.wpar
            * c.rwidth
            * c.cumnht
        )
        s.canwh = s.canwh + c.rcanwh
        s.canwh = max(s.canwh, tabex(c.yvswh, c.xvsht, 0.0, 10))
        s.canwh = min(s.canwh, s.rowspc)
