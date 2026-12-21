"""Radiation interception by sunlit and shaded foliage.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_RADABS.for.
"""

from math import sqrt

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import atan, exp, log, power, total
from cropsimpy.crops.mzcer.state import State
from cropsimpy.weather._real import cosf, sinf, tanf

PI = f(3.14159)
RAD = f(PI / 180.0)
ZERO = f(1.0e-6)
EXPMIN = -40.0


def radabs(s: State, h: int) -> None:
    if h == 1:
        s.frshv = 0.0
        s.laishv = 0.0
        s.laislv = 0.0
    s.pcabsp = 0.0
    s.pcintp = 0.0
    s.pcrefp = 0.0
    s.parsl = 0.0
    s.parss = 0.0
    s.pcabsr = 0.0
    s.pcintr = 0.0
    s.pcrefr = 0.0
    for i in range(1, 50 + 1):
        s.parsun[i] = 0.0
        s.parsh[i] = 0.0
    if s.hlai > 0.0:
        if h == 1:
            s.frshv = shadow(s, h, 90.0)
            s.kdrblv, s.laishv, s.laislv = lfextn(s, h, 90.0, s.frshv)
        if s.daytim:
            s.fracsh = shadow(s, h, s.beta[h])
            s.kdirbl, s.laish, s.laisl = lfextn(s, h, s.beta[h], s.fracsh)
            canabs(s, h)
        else:
            s.fracsh = s.frshv
            s.kdirbl = s.kdrblv
            s.laish = s.laishv
            s.laisl = s.laislv
    else:
        s.pcabsp = f(f(1.0 - s.palb) * 100.0)
        s.pcrefp = f(s.palb * 100.0)
        s.parss = f(f(1.0 - s.palb) * s.parhr[h])


def shadow(s: State, h: int, beta: float) -> float:
    s.a = 0.0
    s.b = 0.0
    s.c1 = 0.0
    s.c2 = 0.0
    s.c3 = 0.0
    s.c4 = 0.0
    s.azimd = 0.0
    s.eta = 0.0
    fracsh = 0.0
    s.gamma = 0.0
    s.rbeta = 0.0
    s.shade = 0.0
    s.shlen = 0.0
    s.shperp = 0.0
    s.stouch = 0.0
    if s.canwh_photo <= ZERO or s.canht_photo <= ZERO:
        fracsh = 0.0
    elif s.canwh_photo >= s.rspc:
        fracsh = 1.0
    else:
        s.rbeta = min(max(f(beta * RAD), f(1e-06)), f(f(PI / 2.0) - f(1e-06)))
        s.azimd = f(abs(f(s.azzon[h] - s.azir)) * RAD)
        if s.azimd > f(PI / 2.0):
            s.azimd = f(PI - s.azimd)
        s.a = f(f(s.canwh_photo / s.canht_photo) * f(s.canwh_photo / s.canht_photo))
        s.gamma = atan(f(s.a * tanf(s.rbeta)))
        s.c1 = f(s.a * f(tanf(s.rbeta) * tanf(s.rbeta)))
        s.c2 = f(f(s.a * tanf(s.rbeta)) * f(s.a * tanf(s.rbeta)))
        s.shlen = f(
            f(f(s.canht_photo * cosf(f(s.rbeta - s.gamma))) / sinf(s.rbeta))
            * f(sqrt(f(f(1.0 + s.c2) / f(1.0 + s.c1))))
        )
        s.b = f(f(s.shlen / s.canwh_photo) * f(s.shlen / s.canwh_photo))
        s.c3 = f(s.b * f(tanf(s.azimd) * tanf(s.azimd)))
        s.c4 = f(f(s.b * tanf(s.azimd)) * f(s.b * tanf(s.azimd)))
        s.stouch = f(s.shlen / f(cosf(s.azimd) * f(sqrt(f(1.0 + s.c3)))))
        if s.azimd <= ZERO:
            s.shlen = min(s.shlen, s.betn)
            s.shade = f(f(f(0.25 * PI) * s.shlen) * s.canwh_photo)
        else:
            s.azimd = max(s.azimd, f(1e-06))
            s.eta = atan(f(1.0 / f(s.b * tanf(s.azimd))))
            s.shperp = f(
                f(s.canwh_photo * sinf(f(s.azimd + s.eta)))
                * f(sqrt(f(f(1.0 + s.c4) / f(1.0 + s.c3))))
            )
            if s.stouch >= s.betn:
                s.shlen = min(s.shperp, s.rspc)
                s.shade = f(s.shlen * s.betn)
            else:
                if s.shperp > s.rspc:
                    s.shlen = f(f(s.shlen * s.rspc) / s.shperp)
                s.shade = f(f(f(0.25 * PI) * s.shlen) * s.canwh_photo)
        fracsh = min(f(s.shade / f(s.rspc * s.betn)), 1.0)
    fracsh = min(max(fracsh, f(1e-06)), 1.0)
    return fracsh


def lfextn(s: State, h: int, beta: float, fracsh: float) -> tuple[float, float, float]:
    if h == 1:
        s.bt = 0.0
        s.kdifbl = 0.0
        s.kdir = 0.0
        s.taudiff = 0.0
        s.taudir = 0.0
    i = 1
    s.kdirbl = 0.0
    s.laish = 0.0
    s.laisl = 0.0
    if h == 1:
        s.taudiff = 0.0
        for i in range(1, 89 + 1, 2):
            s.bt = f(i)
            s.kdir = f(
                power(
                    f(f(s.xc * s.xc) + f(1.0 / f(tanf(f(s.bt * RAD)) * tanf(f(s.bt * RAD))))),
                    0.5,
                )
                / f(s.xc + f(f(1.744) * power(f(s.xc + f(1.182)), -f(0.733))))
            )
            s.exponent = f(f(-s.kdir * s.hlai) * s.froll)
            if s.exponent > EXPMIN:
                s.taudir = exp(f(f(-s.kdir * s.hlai) * s.froll))
            else:
                s.taudir = 0.0
            s.taudiff = f(s.taudiff + f(f(s.taudir * sinf(f(s.bt * RAD))) * cosf(f(s.bt * RAD))))
        s.taudiff = f(f(f(2.0 * s.taudiff) * 2.0) * RAD)
        s.kdifbl = f(-log(s.taudiff) / f(s.hlai * s.froll))
    s.kdirbl = f(
        power(
            f(f(s.xc * s.xc) + f(1.0 / f(tanf(f(beta * RAD)) * tanf(f(beta * RAD))))),
            0.5,
        )
        / f(s.xc + f(f(1.744) * power(f(s.xc + f(1.182)), -f(0.733))))
    )
    s.exponent = f(f(f(-s.kdirbl * s.hlai) * s.froll) / fracsh)
    if s.exponent > -40:
        s.laisl = f(
            f(fracsh / s.kdirbl) * f(1.0 - exp(f(f(f(-s.kdirbl * s.hlai) * s.froll) / fracsh)))
        )
    else:
        s.laisl = f(fracsh / s.kdirbl)
    if f(s.hlai * s.froll) > f(0.02):
        s.laisl = max(s.laisl, f(0.02))
    else:
        s.laisl = f(s.hlai * s.froll)
    s.laish = f(f(s.hlai * s.froll) - s.laisl)
    return s.kdirbl, s.laish, s.laisl


def canabs(s: State, h: int) -> None:
    s.addf = 0.0
    s.addfsh = 0.0
    s.addfsl = 0.0
    s.addr = 0.0
    s.addrsl = 0.0
    s.adif = 0.0
    s.adifcan = 0.0
    s.adifsh = 0.0
    s.adifsl = 0.0
    s.adir = 0.0
    s.adircan = 0.0
    s.adirsl = 0.0
    s.aref = 0.0
    s.arefsh = 0.0
    s.arefsl = 0.0
    s.atot = 0.0
    s.cumash = 0.0
    s.cumasun = 0.0
    s.delwp = 0.0
    s.delwr = 0.0
    s.difp = 0.0
    s.difpr = 0.0
    s.difr = 0.0
    s.incsoi = 0.0
    s.intcan = 0.0
    l = 1
    s.pathp = 0.0
    s.pathr = 0.0
    s.pcabsp = 0.0
    s.pcintp = 0.0
    s.pcrefp = 0.0
    s.raddif = 0.0
    s.raddir = 0.0
    s.radss = 0.0
    s.radtot = 0.0
    s.rdifsl = 0.0
    s.refdf = 0.0
    s.refdif = 0.0
    s.refdir = 0.0
    s.refdr = 0.0
    s.refh = 0.0
    s.refsoi = 0.0
    s.reftot = 0.0
    s.ucumash = 0.0
    s.ucumasun = 0.0
    s.uylaish = 0.0
    s.uylaisl = 0.0
    s.yhlai = 0.0
    s.yhlaican = 0.0
    s.ylaicansh = 0.0
    s.ylaicansl = 0.0
    s.ylaish = 0.0
    s.ylaisl = 0.0
    for l in range(1, 50 + 1):
        s.plaish[l] = 0.0
        s.plaisl[l] = 0.0
        s.parsh[l] = 0.0
        s.parsun[l] = 0.0
    s.sqv = f(sqrt(f(1.0 - s.scvp)))
    s.sinb = sinf(f(s.beta[h] * RAD))
    s.refh = f(f(1.0 - s.sqv) / f(1.0 + s.sqv))
    s.refdr = f(f(f(2.0 * s.kdirbl) / f(1.0 + s.kdirbl)) * s.refh)
    s.refdf = s.refh
    s.raddif = f(s.frdifp[h] * s.parhr[h])
    s.raddir = f(s.parhr[h] - s.raddif)
    if s.canwh_photo < s.betn:
        s.pathp = f(s.betn - s.canwh_photo)
        s.delwp = f(
            f(s.pathp + s.canht_photo)
            - f(sqrt(f(f(s.pathp * s.pathp) + f(s.canht_photo * s.canht_photo))))
        )
        s.difp = min(f(f(s.canwh_photo + s.delwp) / s.betn), 1.0)
    else:
        s.difp = 1.0
    if s.canwh_photo < s.rspc:
        s.pathr = f(s.rspc - s.canwh_photo)
        s.delwr = f(
            f(s.pathr + s.canht_photo)
            - f(sqrt(f(f(s.pathr * s.pathr) + f(s.canht_photo * s.canht_photo))))
        )
        s.difr = min(f(f(s.canwh_photo + s.delwr) / s.rspc), 1.0)
    else:
        s.difr = 1.0
    s.difpr = min(max(f(s.difp * s.difr), f(1e-06)), 1.0)
    s.yhlaican = f(f(f(total(s.gla[1 : s.lfn + 1]) * s.froll) * s.pltpop) * f(0.0001))
    s.exponent = f(f(-s.kdirbl * s.yhlaican) / s.fracsh)
    if s.exponent > EXPMIN:
        s.ylaicansl = f(
            f(s.fracsh / s.kdirbl) * f(1.0 - exp(f(f(-s.kdirbl * s.yhlaican) / s.fracsh)))
        )
    else:
        s.ylaicansl = f(s.fracsh / s.kdirbl)
    s.ylaicansh = f(s.yhlaican - s.ylaicansl)
    s.exponent = f(f(f(-s.kdirbl * s.sqv) * s.yhlaican) / s.fracsh)
    if s.exponent > EXPMIN:
        s.adircan = f(
            f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
            * f(1.0 - exp(f(f(f(-s.kdirbl * s.sqv) * s.yhlaican) / s.fracsh)))
        )
    else:
        s.adircan = f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
    s.exponent = f(f(f(-s.kdifbl * s.sqv) * s.yhlaican) / s.difpr)
    if s.exponent > EXPMIN:
        s.adifcan = f(
            f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
            * f(1.0 - exp(f(f(f(-s.kdifbl * s.sqv) * s.yhlaican) / s.difpr)))
        )
    else:
        s.adifcan = f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
    for l in range(s.lfn, 1 - 1, -1):
        if s.gla[l] > 0.0:
            s.yhlai = f(s.yhlai + f(f(f(s.gla[l] * s.froll) * s.pltpop) * f(0.0001)))
            s.exponent = f(f(-s.kdirbl * s.yhlai) / s.fracsh)
            if s.exponent > EXPMIN:
                s.ylaisl = f(
                    f(s.fracsh / s.kdirbl) * f(1.0 - exp(f(f(-s.kdirbl * s.yhlai) / s.fracsh)))
                )
            else:
                s.ylaisl = f(s.fracsh / s.kdirbl)
            s.ylaish = f(s.yhlai - s.ylaisl)
            s.exponent = f(f(f(-s.kdirbl * s.sqv) * s.yhlai) / s.fracsh)
            if s.exponent > EXPMIN:
                s.adir = f(
                    f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
                    * f(1.0 - exp(f(f(f(-s.kdirbl * s.sqv) * s.yhlai) / s.fracsh)))
                )
            else:
                s.adir = f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
            s.exponent = f(f(-s.kdirbl * s.yhlai) / s.fracsh)
            if s.exponent > EXPMIN:
                s.addr = f(
                    f(f(s.fracsh * f(1.0 - s.scvp)) * s.raddir)
                    * f(1.0 - exp(f(f(-s.kdirbl * s.yhlai) / s.fracsh)))
                )
            else:
                s.addr = f(f(s.fracsh * f(1.0 - s.scvp)) * s.raddir)
            s.addf = f(s.adir - s.addr)
            s.exponent = f(f(f(-s.kdirbl * s.sqv) * s.ylaisl) / s.fracsh)
            if s.exponent > EXPMIN:
                s.adirsl = f(
                    f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
                    * f(1.0 - exp(f(f(f(-s.kdirbl * s.sqv) * s.ylaisl) / s.fracsh)))
                )
            else:
                s.adirsl = f(f(s.fracsh * f(1.0 - s.refdr)) * s.raddir)
            s.exponent = f(f(-s.kdirbl * s.ylaisl) / s.fracsh)
            if s.exponent > EXPMIN:
                s.addrsl = f(
                    f(f(s.fracsh * f(1.0 - s.scvp)) * s.raddir)
                    * f(1.0 - exp(f(f(-s.kdirbl * s.ylaisl) / s.fracsh)))
                )
            else:
                s.addrsl = f(f(s.fracsh * f(1.0 - s.scvp)) * s.raddir)
            s.addfsl = f(s.adirsl - s.addrsl)
            s.addfsh = f(s.addf - s.addfsl)
            s.exponent = f(f(f(-s.kdifbl * s.sqv) * s.yhlai) / s.difpr)
            if s.exponent > EXPMIN:
                s.adif = f(
                    f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
                    * f(1.0 - exp(f(f(f(-s.kdifbl * s.sqv) * s.yhlai) / s.difpr)))
                )
            else:
                s.adif = f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
            s.exponent = f(f(f(-s.kdifbl * s.sqv) * s.ylaisl) / s.difpr)
            if s.exponent > EXPMIN:
                s.adifsl = f(
                    f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
                    * f(1.0 - exp(f(f(f(-s.kdifbl * s.sqv) * s.ylaisl) / s.difpr)))
                )
            else:
                s.adifsl = f(f(s.difpr * f(1.0 - s.refdf)) * s.raddif)
            s.adifsh = f(s.adif - s.adifsl)
            s.refdir = f(f(s.fracsh * s.refdr) * s.raddir)
            s.refdif = f(f(s.difpr * s.refdf) * s.raddif)
            s.intcan = f(f(f(s.refdir + s.refdif) + s.adir) + s.adif)
            s.incsoi = f(s.parhr[h] - s.intcan)
            s.refsoi = f(s.palb * s.incsoi)
            s.exponent = f(f(f(-s.kdifbl * s.sqv) * s.yhlai) / s.difpr)
            if s.exponent > EXPMIN:
                s.aref = f(
                    f(f(s.difpr * f(1.0 - s.refdf)) * s.refsoi)
                    * f(1.0 - exp(f(f(f(-s.kdifbl * s.sqv) * s.yhlai) / s.difpr)))
                )
            else:
                s.aref = f(f(s.difpr * f(1.0 - s.refdf)) * s.refsoi)
            s.exponent = f(f(f(-s.kdifbl * s.sqv) * s.ylaish) / s.difpr)
            if s.exponent > EXPMIN:
                s.arefsh = f(
                    f(f(s.difpr * f(1.0 - s.refdf)) * s.refsoi)
                    * f(1.0 - exp(f(f(f(-s.kdifbl * s.sqv) * s.ylaish) / s.difpr)))
                )
            else:
                s.arefsh = f(f(s.difpr * f(1.0 - s.refdf)) * s.refsoi)
            s.arefsl = f(s.aref - s.arefsh)
            s.atot = f(f(s.adir + s.adif) + s.aref)
            s.reftot = f(f(f(s.refdir + s.refdif) + s.refsoi) - s.aref)
            s.radss = f(s.incsoi * f(1.0 - s.palb))
            s.rdifsl = f(f(s.addfsl + s.adifsl) + s.arefsl)
            s.cumasun = f(s.rdifsl + f(f(f(f(1.0 - s.scvp) * s.raddir) * s.kdirbl) * s.ylaisl))
            s.cumash = f(f(s.addfsh + s.adifsh) + s.arefsh)
            s.plaisl[l] = f(s.ylaisl - s.uylaisl)
            s.plaish[l] = f(s.ylaish - s.uylaish)
            if s.plaisl[l] == 0.0:
                s.parsun[l] = 0.0
            else:
                s.parsun[l] = f(f(s.cumasun - s.ucumasun) / s.plaisl[l])
            if s.plaish[l] == 0.0:
                s.parsh[l] = 0.0
            else:
                s.parsh[l] = f(f(s.cumash - s.ucumash) / s.plaish[l])
            s.uylaish = s.ylaish
            s.uylaisl = s.ylaisl
            s.ucumasun = s.cumasun
            s.ucumash = s.cumash
    if s.parhr[h] > 0.0:
        s.pcintp = f(f(100.0 * s.intcan) / s.parhr[h])
        s.pcabsp = f(f(100.0 * s.atot) / s.parhr[h])
        s.pcrefp = f(f(100.0 * s.reftot) / s.parhr[h])
    else:
        s.pcintp = 0.0
        s.pcabsp = 0.0
        s.pcrefp = 0.0
    s.radtot = f(f(s.atot + s.reftot) + s.radss)
