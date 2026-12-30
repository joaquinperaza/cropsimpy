"""Assimilate partitioning, growth, stress and harvest of IXIM maize.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_GROSUB.for.
"""

from cropsimpy.core import overview
from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import exp, power
from cropsimpy.crops.mzcer.grosub import _FAILURE, _slow_filling
from cropsimpy.crops.mzcer.nitrogen import nfacto, nfacto_seasinit
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.utils import curv_real as curv
from cropsimpy.crops.utils import tabex_real as tabex

from .knumber import knumber, knumber_seasinit
from .leafarea import leafarea, leafarea_seasinit
from .nuptak import nuptak, nuptak_seasinit
from .photsynt import photsynt, photsynt_seasinit


def grosub_seasinit(s: State) -> None:
    s.lfwtg = 0.0
    for i in range(1, 50 + 1):
        s.leaftt[i] = 0.0
        s.leafwt[i] = 0.0
        s.leafwtg[i] = 0.0
        s.lfcn[i] = 0.0
        s.ssla[i] = 0.0
    s.aptnup = 0.0
    s.arealf = 0.0
    s.asmdot = 0.0
    s.biomas = 0.0
    s.canht = 0
    s.cannaa = 0.0
    s.canwaa = 0.0
    s.canwh = 0
    s.carbo = 0.0
    s.cmat = 0
    s.cumdtteg = 0.0
    s.cumleafsenes = 0.0
    s.cumleafsenesy = 0.0
    s.cumlfnsenes = 0.0
    s.cumph = 0.0
    s.earowt = 0.0
    s.earwt = 0.0
    s.ecnp = 0.0
    s.emat = 0
    s.ep1 = 0.0
    s.fstress = 1.0
    s.gddae = 0.0
    s.grainn = 0.0
    s.grear = 0.0
    s.grf = 1.0
    s.grgrn = 0.0
    s.grlf = 0.0
    s.gnp = 0.0
    s.gnup = 0.0
    s.grnwt = 0.0
    s.groear = 0.0
    s.grogrn = 0.0
    s.grolf = 0.0
    s.grort = 0.0
    s.grostm = 0.0
    s.grrt = 0.0
    s.grstm = 0.0
    s.hi = 0.0
    s.hip = 0.0
    s.icold = 0
    s.icsdur = 0
    s.ipar = 0.0
    s.k1 = 0.0
    s.lai = 0.0
    s.laidot = 0.0
    s.lcnp = 0.0
    s.leafno = 0
    s.lfwt = 0.0
    s.lfwtsum = 0.0
    s.lifac = 0.0
    s.llcnp = 0.0
    s.maxlai = 0.0
    s.npool = 0.0
    s.npool1 = 0.0
    s.npool2 = 0.0
    s.nred = 0.0
    s.nsdr = 0.0
    s.nsink = 0.0
    s.nx = f(0.06)
    s.pco2 = 0.0
    s.pcnea = 0.0
    s.pcngrn = 0.0
    s.pcnl = 0.0
    s.pcnrt = 0.0
    s.pcnsd = 0.0
    s.pcnst = 0.0
    s.pcnveg = 0.0
    s.pdwi = 0.0
    s.pgroea = 0.0
    s.pgrort = 0.0
    s.pgrost = 0.0
    s.pla = 0.0
    s.plas = 0.0
    s.podno = 0.0
    s.podwt = 0.0
    s.prft = 0.0
    s.ppltd = 0.0
    s.ptf = 0.0
    s.ranc = 0.0
    s.rmnc = 0.0
    s.rnlab = 0.0
    s.rstage = 0
    s.rtwto = 0.0
    s.rtwt = 0.0
    s.satfac = 0.0
    s.scnp = 0.0
    s.sdwt = 0.0
    s.seedno = 0.0
    s.seedrv = 0.0
    s.senla = 0.0
    s.senesce_reswt = [0.0] * (NL + 1)
    s.senesce_reslig = [0.0] * (NL + 1)
    s.senesce_rese = [0.0] * (NL + 1)
    s.shcarb = 0.0
    s.shelpc = 0.0
    s.si1 = [0.0] * 7
    s.si2 = [0.0] * 7
    s.si3 = [0.0] * 7
    s.si4 = [0.0] * 7
    s.si5 = [0.0] * 7
    s.si6 = [0.0] * 7
    s.skerwt = 0.0
    s.sla = 0.0
    s.slfc = 0.0
    s.slfn = 0.0
    s.slfp = 0.0
    s.slft = 0.0
    s.slfw = 0.0
    s.smnc = 0.0
    s.stem2ear = 0.0
    s.stmwt = 0.0
    s.stmwto = 0.0
    s.stover = 0.0
    s.stovwt = 0.0
    s.sump = 0.0
    s.sumrl = 0.0
    s.sumex = 0.0
    s.swexf = 0.0
    s.swfac = 1.0
    s.swidot = 0.0
    s.swmax = 0.0
    s.swmin = 0.0
    s.tanc = s.tance
    s.tavgd = 0.0
    s.tcnp = 0.0
    s.tempm = 0.0
    s.tfac = 0.0
    s.ti = 0.0
    s.tlno = 0.0
    s.tmnc = s.tmnco
    s.tnlab = 0.0
    s.topwt = 0.0
    s.totnup = 0.0
    s.trnu = 0.0
    for l in range(1, s.nlayr + 1):
        s.tss[l] = 0.0
    s.turfac = 1.0
    s.vanc = 0.0
    s.vmnc = 0.0
    s.vstage = 0.0
    s.wlidot = 0.0
    s.wridot = 0.0
    s.wsidot = 0.0
    s.wtlf = 0.0
    s.wtmain = 0.0
    s.wtncan = 0.0
    s.wtnea = 0.0
    s.wtnlf = 0.0
    s.wtnsd = 0.0
    s.wtnst = 0.0
    s.wtnup = 0.0
    s.wtnveg = 0.0
    s.xanc = 0.0
    s.xgnp = 0.0
    s.xhlai = 0.0
    s.xlai = 0.0
    s.xlfwt = 0.0
    s.xn = 0.0
    s.xnf = 0.0
    s.xnti = 0.0
    s.yield_ = 0.0
    s.yieldb = 0.0
    if s.iswnit != "N":
        nfacto_seasinit(s)
    else:
        s.agefac = 1.0
        s.nstres = 1.0
        s.ndef3 = 1.0
        s.nfac = 1.0
    leafarea_seasinit(s)
    photsynt_seasinit(s)
    knumber_seasinit(s)
    nuptak_seasinit(s)
    s.pceres.seasinit(s)
    s.pstres1 = s.pceres.pp.pstres1
    s.pstres2 = s.pceres.pp.pstres2
    s.puptake = list(s.pceres.pp.puptake)


def grosub(s: State) -> None:
    s.senesce_reswt = [0.0] * (NL + 1)
    s.senesce_reslig = [0.0] * (NL + 1)
    s.senesce_rese = [0.0] * (NL + 1)
    s.cumleafsenesy = s.cumleafsenes
    if (
        s.yrdoy == s.stgdoy[1]
        or s.yrdoy == s.stgdoy[2]
        or s.yrdoy == s.stgdoy[3]
        or s.yrdoy == s.stgdoy[4]
        or s.yrdoy == s.stgdoy[5]
        or s.yrdoy == s.stgdoy[6]
        or s.yrdoy == s.stgdoy[7]
        or s.yrdoy == s.stgdoy[8]
    ):
        s.icsdur = 1
    if s.yrdoy == s.stgdoy[2]:
        s.ears = s.pltpop
    if s.yrdoy == s.stgdoy[3]:
        s.swmin = f(s.stmwt * f(0.8))
        s.sump = 0.0
        s.cannaa = f(s.stovn * s.pltpop)
        s.canwaa = s.biomas
    if s.yrdoy == s.stgdoy[4]:
        s.swmax = s.stmwt
        s.vanc = s.tanc
        s.vmnc = s.tmnc
        s.emat = 0
        s.groear = 0.0
    if s.yrdoy == s.stgdoy[9]:
        s.rtwt = s.rtwte
        s.lfwt = s.lfwte
        s.stmwt = s.stmwte
        s.stovwt = f(s.lfwt + s.stmwt)
        s.seedrv = s.seedrve
        s.leafno = int(s.leafnoe)
        s.pla = s.plae
        s.senla = 0.0
        s.lai = f(f(s.pltpop * s.pla) * f(0.0001))
        s.cumph = f(0.514)
        if s.iswnit != "N":
            s.grainn = 0.0
            s.tanc = s.tance
            s.rootn = f(s.ranc * s.rtwt)
            s.stovn = f(s.stovwt * s.tanc)
            s.stemn = f(s.stovn / 2.0)
            s.leafn = f(s.stovn / 2.0)
        s.wtlf = f(s.lfwt * s.pltpop)
        s.stmwto = f(s.stmwt * s.pltpop)
        s.rtwto = f(s.rtwt * s.pltpop)
        s.biomas = f(s.wtlf + s.stmwto)
        s.pceres.emerg(s)
    s.tcnp = f(exp(f(f(1.52) - f(f(0.2) * s.xstage))) / 100.0)
    s.tcnp = max(s.tcnp, f(0.0109))
    s.tmnc = s.tmnco
    if s.xstage < 4.0:
        s.tmnc = f(f(1.25 - f(f(0.2) * s.xstage)) / 100.0)
    s.lcnp = f(f(f(5.06) * exp(f(-f(0.11) * s.xstage))) / 100.0)
    if s.xstage < 1.0:
        s.scnp = f(4.0 / 100.0)
    elif s.xstage < 1.5:
        s.scnp = f(f(6.0 - f(2.0 * s.xstage)) / 100.0)
    elif s.xstage < 4.5:
        s.scnp = f(f(f(4.8) * power(s.xstage, -f(1.15))) / 100.0)
    else:
        s.scnp = f(f(f(4.8) * power(s.xstage, -f(1.15))) / 100.0)
    if s.cumdtteg > 0.0:
        if s.cumdtteg < 350.0:
            s.ecnp = f(f(4.0 - f(f(0.0086) * s.cumdtteg)) / 100.0)
        else:
            s.ecnp = f(0.01)
    if s.iswnit != "N" and s.istage < 7:
        nfacto(s)
    else:
        s.agefac = 1.0
        s.nstres = 1.0
        s.ndef3 = 1.0
        s.nfac = 1.0
    s.swfac = 1.0
    s.turfac = 1.0
    if s.iswwat != "N" and s.eop > 0.0:
        s.ep1 = f(s.eop * f(0.1))
        if f(s.trwup / s.ep1) < s.rwuep1:
            s.turfac = f(f(f(1.0 / s.rwuep1) * s.trwup) / s.ep1)
        if s.ep1 >= s.trwup:
            s.swfac = f(s.trwup / s.ep1)
    s.turfac = f(f(int(f(s.turfac * 1000))) / 1000)
    s.satfac = 0.0
    s.sumex = 0.0
    s.sumrl = 0.0
    for l in range(1, s.nlayr + 1):
        if f(s.sat[l] - s.sw[l]) >= s.pormin:
            s.tss[l] = 0.0
        else:
            s.tss[l] = f(s.tss[l] + 1.0)
        if s.tss[l] > 2.0:
            s.swexf = f(f(s.sat[l] - s.sw[l]) / s.pormin)
            s.swexf = max(s.swexf, 0.0)
        else:
            s.swexf = 1.0
        s.swexf = min(s.swexf, 1.0)
        s.sumex = f(s.sumex + f(f(s.dlayr[l] * s.rlv[l]) * f(1.0 - s.swexf)))
        s.sumrl = f(s.sumrl + f(s.dlayr[l] * s.rlv[l]))
    if s.sumrl > 0.0:
        s.satfac = f(s.sumex / s.sumrl)
    else:
        s.satfac = 0.0
    s.satfac = max(s.satfac, 0.0)
    s.satfac = min(s.satfac, 1.0)
    s.tempm = f(f(s.tmax + s.tmin) * 0.5)
    s.tavgd = f(f(0.25 * s.tmin) + f(0.75 * s.tmax))
    s.prft = curv("LIN", s.prftc[1], s.prftc[2], s.prftc[3], s.prftc[4], s.tavgd)
    s.prft = max(s.prft, 0.0)
    s.prft = min(s.prft, 1.0)
    s.parsr = f(f(0.43) + f(f(0.12) * exp(f(-s.srad / f(2.8)))))
    s.par = f(s.srad * s.parsr)
    if (
        s.istage == 1
        or s.istage == 2
        or s.istage == 3
        or s.istage == 4
        or s.istage == 5
        or s.istage == 6
    ):
        leafarea(s)
    s.pla = f(s.pla + s.plag)
    if s.istage == 1 or s.istage == 2 or s.istage == 3:
        s.pc = 1.0
        if s.cumph < 2.0:
            s.pc = f(f(0.66) + f(f(0.17) * s.cumph))
        s.ti = f(s.dtt / f(s.phint * s.pc))
        s.cumph = f(s.cumph + s.ti)
        if s.istage == 3 and s.sumdtt > f(s.p3 - f(2 * s.phint)):
            s.cumph = f(s.cumph - s.ti)
        s.xn = s.cumph
        s.leafno = nint(s.xn)
    s.k1 = f(
        f(0.425)
        + f(f(0.245) * exp(f(-f(f(s.z2stage - f(1.03)) * f(s.z2stage - f(1.03))) / f(0.0467))))
    )
    if s.pltpop > 0.0:
        s.ipar = f(f(s.par / s.pltpop) * f(1.0 - exp(f(-s.k1 * s.lai))))
    else:
        s.ipar = 0.0
    s.pcarb = f(s.ipar * s.rue)
    s.wtmain = f(
        f(f(f(f(s.rtwt + s.lfwtg) + f(s.stmwt * f(0.8))) + s.earwt) - f(s.grnwt * f(0.84)))
        * s.pltpop
    )
    s.grrt = max(0.0, f(s.grort * s.pltpop))
    s.grlf = max(0.0, f(s.grolf * s.pltpop))
    s.grstm = max(0.0, f(s.grostm * s.pltpop))
    s.grear = max(0.0, f(s.groear * s.pltpop))
    s.grgrn = max(0.0, f(s.grogrn * s.pltpop))
    photsynt(s)
    if s.cvf == 0.0:
        s.pscarb = f(s.pg - s.mainr)
    else:
        if s.pltpop > 0.0:
            s.pscarb = f(f(s.pg - s.mainr) / f(s.cvf * s.pltpop))
        else:
            s.pscarb = 0.0
    s.pcarb = s.pscarb
    s.pco2 = tabex(s.co2y, s.co2x, s.co2, 10)
    s.pcarb = f(s.pcarb * s.pco2)
    s.carbo = f(f(s.pcarb * min(s.swfac, s.nstres, s.pstres1)) * s.slpf)
    s.carbo = f(s.carbo - s.asmdot)
    s.carbo = max(s.carbo, 0.0)
    if s.istage == 1 or s.istage == 2 or s.istage == 3 or s.istage == 4:
        s.fstress = f(
            f(0.46) + f(f(f(1.18) - f(0.46)) * exp(f(-f(2.83) * f(1.0 - min(s.swfac, s.nstres)))))
        )
        s.fstress = max(min(1.0, s.fstress), 0.0)
    elif s.istage == 5 or s.istage == 6:
        s.fstress = 1.0
    if s.istage == 1:
        s.grort = f(s.carbo * f(1.0 - f(s.fstress * f(1.0 - f(0.33)))))
        s.grostm = f(f(f(0.184) * s.carbo) * s.fstress)
        s.grolf = 0.0
        for i in range(1, s.lfn + 1):
            s.grolf = f(s.grolf + s.lfwtd[i])
        if s.grolf > 0.0:
            s.grf = f(f(f(f(0.486) * s.carbo) * s.fstress) / s.grolf)
            s.grf = min(s.grf, 1.25)
            if s.grf < 1.0 and s.seedrv > 0.0:
                s.grf = f(f(s.seedrv + f(f(f(0.486) * s.carbo) * s.fstress)) / s.grolf)
                if s.grf > 1.0:
                    s.seedrv = f(f(s.seedrv + f(f(f(0.486) * s.carbo) * s.fstress)) - s.grolf)
                    s.grf = 1.0
                else:
                    s.seedrv = 0.0
        for i in range(1, s.lfn + 1):
            s.leafwt[i] = f(s.leafwt[i] + f(s.lfwtd[i] * s.grf))
            if s.leafwt[i] > 0.0:
                s.ssla[i] = f(s.la[i] / s.leafwt[i])
        s.grolf = f(s.grolf * s.grf)
        if s.carbo > f(f(s.grort + s.grostm) + s.grolf):
            s.grostm = f(f(s.carbo - s.grort) - s.grolf)
        if s.carbo > 0.0:
            s.froot = f(s.grort / s.carbo)
            s.fstem = f(s.grostm / s.carbo)
            s.fear = f(s.groear / s.carbo)
            s.fleaf = f(s.grolf / s.carbo)
            s.fgrain = f(s.grogrn / s.carbo)
        s.lfwt = f(s.lfwt + s.grolf)
        s.stmwt = f(s.stmwt + s.grostm)
        s.cumleafsenes = f(f(f(s.senla / 600.0) * s.pltpop) * 10.0)
    elif s.istage == 2:
        s.grort = f(s.carbo * f(1.0 - f(s.fstress * f(1.0 - f(0.33)))))
        s.grostm = f(f(f(0.184) * s.carbo) * s.fstress)
        s.grolf = 0.0
        for i in range(1, s.lfn + 1):
            s.grolf = f(s.grolf + s.lfwtd[i])
        s.grf = f(f(f(f(0.486) * s.carbo) * s.fstress) / s.grolf)
        s.grf = min(s.grf, 1.25)
        for i in range(1, s.lfn + 1):
            s.leafwt[i] = f(s.leafwt[i] + f(s.lfwtd[i] * s.grf))
            if s.leafwt[i] > 0.0:
                s.ssla[i] = f(s.la[i] / s.leafwt[i])
        s.grolf = f(s.grolf * s.grf)
        if s.carbo > f(f(s.grort + s.grostm) + s.grolf):
            s.grostm = f(f(s.carbo - s.grort) - s.grolf)
        if s.carbo > 0.0:
            s.froot = f(s.grort / s.carbo)
            s.fstem = f(s.grostm / s.carbo)
            s.fear = f(s.groear / s.carbo)
            s.fleaf = f(s.grolf / s.carbo)
            s.fgrain = f(s.grogrn / s.carbo)
        s.lfwt = f(s.lfwt + s.grolf)
        s.stmwt = f(s.stmwt + s.grostm)
        if s.pltpop > 0.0:
            s.cumleafsenes = f(f(f(s.senla / 600.0) * s.pltpop) * 10.0)
        else:
            s.cumleafsenes = 0.0
        s.stg2cls = s.cumleafsenes
    elif s.istage == 3:
        s.grort = f(
            s.carbo * f(1.0 - f(s.fstress * f(1.0 - f(f(0.465) - f(f(0.385) * s.z2stage)))))
        )
        s.shcarb = f(s.carbo - s.grort)
        knumber(s)
        if s.sumdtt > f(s.p3 - s.bsgdd):
            s.cumdtteg = f(s.sumdtt - f(s.p3 - s.bsgdd))
            s.groear = f(
                f(
                    f(f(s.pear * s.carbo) / f(1.0 + exp(f(-f(0.02) * f(s.cumdtteg - 225.0)))))
                    * s.carbo
                )
                * s.fstress
            )
        else:
            s.cumdtteg = 0.0
            s.groear = 0.0
        s.grostm = f(
            f(f(f(0.185) + f(f(f(s.z2stage - f(0.35)) * f(1.65)) * s.pstm)) * s.carbo) * s.fstress
        )
        s.grostm = min(s.grostm, f(f(0.88) * s.carbo))
        s.grolf = 0.0
        for i in range(1, s.lfn + 1):
            s.grolf = f(s.grolf + s.lfwtd[i])
        s.grf = f(f(f(s.carbo - s.grort) - s.groear) / f(s.grolf + s.grostm))
        s.grf = min(s.grf, 1.25)
        for i in range(1, s.lfn + 1):
            s.leafwt[i] = f(s.leafwt[i] + f(s.lfwtd[i] * s.grf))
            if s.leafwt[i] > 0.0:
                s.ssla[i] = f(s.la[i] / s.leafwt[i])
        s.grolf = f(s.grolf * s.grf)
        s.grostm = f(f(f(s.carbo - s.grort) - s.grolf) - s.groear)
        if s.carbo > 0.0:
            s.froot = f(s.grort / s.carbo)
            s.fstem = f(s.grostm / s.carbo)
            s.fear = f(s.groear / s.carbo)
            s.fleaf = f(s.grolf / s.carbo)
            s.fgrain = f(s.grogrn / s.carbo)
        s.lfwt = f(s.lfwt + s.grolf)
        s.stmwt = f(s.stmwt + s.grostm)
        s.earwt = f(s.earwt + s.groear)
        s.grnwt = 0.0
        s.cumleafsenes = f(f(f(f(s.senla / 600.0) * s.pltpop) * 10.0) + s.stg2cls)
    elif s.istage == 4:
        s.grort = f(s.carbo * f(1.0 - f(s.fstress * f(1.0 - f(f(0.43) - f(f(0.35) * s.z2stage))))))
        s.shcarb = f(s.carbo - s.grort)
        knumber(s)
        s.cumdtteg = f(s.cumdtteg + s.dtt)
        s.groear = f(
            f(f(f(s.pear * s.carbo) / f(1.0 + exp(f(-f(0.02) * f(s.cumdtteg - 225.0))))) * s.carbo)
            * s.fstress
        )
        s.grolf = 0.0
        s.grostm = f(f(s.carbo - s.grort) - s.groear)
        if s.grostm > 0.0 and s.pstm < 0.75:
            s.grolf = f(s.grostm * min(f(f(2.1) - f(f(2.8) * s.pstm)), f(0.8)))
            s.grostm = f(s.grostm - s.grolf)
        if s.carbo > 0.0:
            s.froot = f(s.grort / s.carbo)
            s.fstem = f(s.grostm / s.carbo)
            s.fear = f(s.groear / s.carbo)
            s.fleaf = f(s.grolf / s.carbo)
            s.fgrain = f(s.grogrn / s.carbo)
        s.earwt = f(s.earwt + s.groear)
        s.grnwt = 0.0
        s.stmwt = f(s.stmwt + s.grostm)
        s.lfwt = f(s.lfwt + s.grolf)
        s.nx = f(0.03)
        s.cumleafsenes = f(f(f(f(s.senla / 600.0) * s.pltpop) * 10.0) + s.stg2cls)
    elif s.istage == 5 or s.istage == 6:
        if s.pltpop <= f(0.01):
            return
        s.shcarb = f(s.carbo - s.grort)
        knumber(s)
        if abs(s.carbo) > f(0.0001):
            s.cmat = 0
            s.rgfill = curv("LIN", s.rgfil[1], s.rgfil[2], s.rgfil[3], s.rgfil[4], s.tempm)
            s.rgfill = min(1.0, s.rgfill)
            s.rgfill = max(0.0, s.rgfill)
            s.grogrn = f(f(f(s.rgfill * s.gpp) * s.g3) * f(0.001))
            if s.rgfill > s.rsgr:
                s.emat = 0
                s.grort = 0.0
            else:
                s.emat = s.emat + 1
                if f(s.emat) <= s.rsgrt:
                    s.grort = 0.0
                else:
                    s.sumdtt = s.p5
                    s.istage = 6
                    s.mdate = s.yrdoy
                    s.cropstatus = 21
                    _slow_filling(s.yrdoy)
                    s.emat = 0
                    s.grort = 0.0
        else:
            s.cmat = s.cmat + 1
            if s.cmat >= s.carbot:
                s.sumdtt = s.p5
                s.istage = 6
                s.mdate = s.yrdoy
                s.cropstatus = 21
                _slow_filling(s.yrdoy)
                s.emat = 0
                s.grort = 0.0
        s.groear = 0.0
        s.grolf = 0.0
        s.grostm = f(s.carbo - s.grogrn)
        if s.grostm < 0.0 and s.stmwt > s.swmin:
            if f(f(f(s.stmwt * f(0.02)) + s.carbo) - s.grogrn) > 0.0:
                s.grostm = f(s.carbo - s.grogrn)
            elif f(f(f(f(s.stmwt * f(0.02)) + f(s.lfwt * f(0.01))) + s.carbo) - s.grogrn) > 0.0:
                s.grolf = f(f(f(s.stmwt * f(0.02)) + s.carbo) - s.grogrn)
                s.grostm = f(-s.stmwt * f(0.02))
            else:
                s.grogrn = f(f(s.carbo + f(s.stmwt * f(0.02))) + f(s.lfwt * f(0.01)))
                s.grolf = f(-s.lfwt * f(0.01))
                s.grostm = f(-s.stmwt * f(0.02))
        elif s.stmwt <= s.swmin:
            s.stmwt = s.swmin
            s.grostm = 0.0
            s.grogrn = s.carbo
        if s.iswnit != "N":
            s.sfac = f(1.125 - f(0.125 * s.turfac))
            s.tfac = f(f(0.69) + f(f(0.0125) * s.tempm))
            s.gnp = f(f(f(0.004) + f(f(0.013) * s.nfac)) * max(s.sfac, s.tfac))
            s.nsink = f(s.grogrn * s.gnp)
            if s.nsink != 0.0:
                s.rmnc = f(0.75 * s.rcnp)
                s.ranc = max(s.ranc, s.rmnc)
                s.vanc = f(s.stovn / s.stovwt)
                s.vanc = max(s.vanc, s.vmnc)
                s.npool1 = f(s.stovwt * f(s.vanc - s.vmnc))
                s.npool2 = f(s.rtwt * f(s.ranc - s.rmnc))
                s.xnf = f(f(0.15) + f(0.25 * s.nfac))
                s.tnlab = f(s.xnf * s.npool1)
                s.rnlab = f(s.xnf * s.npool2)
                s.npool = f(s.tnlab + s.rnlab)
                if s.istage == 5 and s.icsdur == 1:
                    s.gpp = min(s.gpp, f(s.npool / f(f(0.062) * f(0.0095))))
                s.nsdr = f(s.npool / s.nsink)
                if s.nsdr < 1.0:
                    s.nsink = f(s.nsink * s.nsdr)
                if s.nsink > s.tnlab:
                    s.stovn = f(s.stovn - s.tnlab)
                    s.rnout = f(s.nsink - s.tnlab)
                    s.rootn = f(s.rootn - s.rnout)
                    s.ranc = f(s.rootn / s.rtwt)
                else:
                    s.stovn = f(s.stovn - s.nsink)
                    s.vanc = f(s.stovn / s.stovwt)
            s.grainn = f(s.grainn + s.nsink)
        if s.stovn < f(f(s.leafn + s.stemn) + s.earn):
            s.nred = f(s.stovn / f(f(s.leafn + s.stemn) + s.earn))
            s.leafn = f(s.leafn * s.nred)
            s.stemn = f(s.stemn * s.nred)
            s.earn = f(s.earn * s.nred)
        if s.carbo > 0.0:
            s.froot = f(s.grort / s.carbo)
            s.fstem = f(s.grostm / s.carbo)
            s.fear = f(s.groear / s.carbo)
            s.fleaf = f(s.grolf / s.carbo)
            s.fgrain = f(s.grogrn / s.carbo)
        s.lfwt = f(s.lfwt + s.grolf)
        s.stmwt = f(s.stmwt + s.grostm)
        s.grnwt = f(s.grnwt + s.grogrn)
        s.earwt = f(s.earwt + s.grogrn)
        s.nx = f(0.06)
    s.slft = 1.0
    if s.tmin <= 6.0:
        s.slft = max(0.0, f(1.0 - f(f(0.01) * f(f(s.tmin - 6.0) * f(s.tmin - 6.0)))))
    s.slft = max(s.slft, 0.0)
    s.senla = min(s.senla, s.pla)
    s.lai = f(f(f(s.pla - s.senla) * s.pltpop) * f(0.0001))
    if s.tmin <= s.tsen:
        s.icold = s.icold + 1
    else:
        s.icold = 0
    if s.leafno > 4 and s.lai <= 0.0 and s.istage <= 4 and s.icold > 6:
        warning("MZ_GRO", [_FAILURE])
        overview.write(_FAILURE)
        s.istage = 6
        s.mdate = s.yrdoy
        s.cropstatus = 32
    else:
        if s.icold >= s.cday:
            message = f"Crop experienced {s.cday:3d} days below{s.tsen:6.1f}C"
            warning("MZ_GRO", [message, "Growth program terminated."])
            overview.write(f"{message:78s}")  # MESSAGE(1), of 78 characters
            s.istage = 6
            s.mdate = s.yrdoy
            s.cropstatus = 32
    if s.swfac > f(0.1):
        s.nwsd = 0
    else:
        s.nwsd = s.nwsd + 1
    if s.lai <= f(0.1) and s.istage < 4 and s.nwsd > 10:
        warning("MZ_GRO", [_FAILURE])
        overview.write(_FAILURE)
        s.istage = 6
        s.mdate = s.yrdoy
        s.cropstatus = 33
    if f(s.lfwt + s.stmwt) > 0.0:
        s.stovn = f(s.stovn - f(f(s.stovn * f(s.wlidot / s.pltpop)) / f(s.lfwt + s.stmwt)))
    if s.pltpop > 0.0 and s.lfwt > 0.0:
        s.laidot = f(f(s.wlidot * f(s.pla - s.senla)) / f(s.lfwt * s.pltpop))
    if s.pltpop > 0.0:
        s.lfwt = f(s.lfwt - f(s.wlidot / s.pltpop))
    s.pla = f(s.pla - s.laidot)
    s.lai = f(s.lai - f(f(s.laidot * s.pltpop) / 10000))
    if s.pltpop > 0.0:
        s.stmwt = f(s.stmwt - f(s.wsidot / s.pltpop))
    if s.pltpop > 0.0 and f(s.lfwt + s.stmwt) > 0.0:
        s.stovn = f(s.stovn - f(f(s.stovn * f(s.wsidot / s.pltpop)) / f(s.lfwt + s.stmwt)))
    if s.pltpop > 0.0 and s.rtwt > 0.0:
        s.rootn = f(s.rootn - f(f(s.rootn * f(s.wridot / s.pltpop)) / s.rtwt))
        s.rtwt = f(s.rtwt - f(s.wridot / s.pltpop))
    if s.grnwt > 0 and s.pltpop > 0:
        s.grainn = f(s.grainn - f(f(s.grainn * f(s.swidot / s.pltpop)) / s.grnwt))
        s.gpp = f(s.gpp - f(f(s.gpp * f(s.swidot / s.pltpop)) / s.grnwt))
    if s.pltpop > 0.0:
        s.grnwt = f(s.grnwt - f(s.swidot / s.pltpop))
        s.earwt = f(s.earwt - f(s.swidot / s.pltpop))
    if s.ppltd > 0:
        s.pltpop = f(s.pltpop - f(f(s.pltpop * s.ppltd) / 100))
        s.ears = f(s.ears - f(f(s.ears * s.ppltd) / 100))
        s.lai = f(s.lai - f(s.lai * f(s.ppltd / 100)))
    s.lfwtg = 0.0
    s.lfwtsum = 0.0
    for i in range(1, s.lfn + 1):
        if s.ssla[i] > 0.0:
            s.leafwtg[i] = f(s.gla[i] / s.ssla[i])
        s.lfwtg = f(s.lfwtg + s.leafwtg[i])
        s.lfwtsum = f(s.lfwtsum + s.leafwt[i])
    s.rtwt = f(f(s.rtwt + s.grort) - f(f(0.005) * s.rtwt))
    s.lfwt = max(0.0, s.lfwt)
    s.pla = max(0.0, s.pla)
    s.lai = max(0.0, s.lai)
    s.stmwt = max(0.0, s.stmwt)
    s.gpp = max(0.0, s.gpp)
    s.grnwt = max(0.0, s.grnwt)
    s.earwt = max(0.0, s.earwt)
    s.pltpop = max(0.0, s.pltpop)
    s.ears = max(0.0, s.ears)
    s.rtwt = max(0.0, s.rtwt)
    s.earowt = f(s.earwt - s.grnwt)
    s.stovwt = f(f(s.lfwt + s.stmwt) + s.earowt)
    if f(f(f(s.rtwt + s.lfwt) + s.stmwt) + s.earwt) > 0.0:
        s.ptf = f(f(f(s.lfwt + s.stmwt) + s.earwt) / f(f(f(s.rtwt + s.lfwt) + s.stmwt) + s.earwt))
    else:
        s.ptf = 0.0
    s.vstage = f(s.leafno)
    if s.leafno > 0.0:
        s.rstage = s.istage
    else:
        s.rstage = 0
    s.wtlf = f(s.lfwt * s.pltpop)
    s.xlai = s.lai
    s.xhlai = s.lai
    s.maxlai = max(s.maxlai, s.xlai)
    if s.wtlf > 0:
        s.sla = f(f(s.lai * 10000) / s.wtlf)
    else:
        s.sla = 0
    s.stmwto = f(s.stmwt * s.pltpop)
    s.rtwto = f(s.rtwt * s.pltpop)
    if s.pltpop >= s.ears:
        s.podwt = f(f(s.earwt * s.pltpop) - f(s.grnwt * f(s.pltpop - s.ears)))
    else:
        s.podwt = f(s.earwt * s.ears)
    s.biomas = f(f(s.wtlf + s.stmwto) + s.podwt)
    s.topwt = s.biomas
    s.sdwt = f(s.grnwt * s.ears)
    s.seedno = s.gpsm
    if s.gpp > 0:
        s.podno = s.ears
    else:
        s.podno = 0
    if s.podwt > f(0.1):
        s.shelpc = f(f(s.sdwt * 100.0) / s.podwt)
    else:
        s.shelpc = 0.0
    s.shelpc = min(s.shelpc, f(99.99))
    if s.topwt > 0.0 and s.sdwt >= 0.0:
        s.hi = f(s.sdwt / s.topwt)
    else:
        s.hi = 0.0
    if s.topwt > 0.0 and s.podwt >= 0.0:
        s.hip = f(s.podwt / s.topwt)
    else:
        s.hip = 0.0
    if s.carbo <= 0.0:
        s.carbo = f(0.001)
    if s.iswnit != "N":
        if s.carbo > 0.0:
            s.pdwi = f(s.pcarb * f(1.0 - f(s.grort / s.carbo)))
            s.pgrort = f(f(s.pcarb * s.grort) / s.carbo)
            s.pgrost = f(f(s.pcarb * s.grostm) / s.carbo)
            s.pgroea = f(f(s.pcarb * s.groear) / s.carbo)
        nuptak(s)
    s.rootn = max(0.0, s.rootn)
    s.stovn = max(0.0, s.stovn)
    s.wtnup = f(s.wtnup + f(s.trnu * s.pltpop))
    s.wtncan = f(f(s.stovn + s.grainn) * s.pltpop)
    s.wtnsd = f(s.grainn * s.pltpop)
    if s.earwt > 0.0:
        s.wtnea = f(s.earn * s.pltpop)
    if s.stmwt > 0.0:
        s.wtnst = f(s.stemn * s.pltpop)
    if s.lfwt > 0.0:
        s.wtnlf = f(s.leafn * s.pltpop)
    s.wtnveg = f(s.wtnlf + s.wtnst)
    if s.lfwt > 0 and s.pltpop > 0:
        s.pcnl = f(f(s.wtnlf / f(s.lfwt * s.pltpop)) * 100)
    else:
        s.pcnl = 0
    if s.grnwt > 0.0 and s.pltpop > 0:
        s.pcngrn = f(f(s.wtnsd / f(s.grnwt * s.pltpop)) * 100)
    else:
        s.pcngrn = 0.0
    s.pcnsd = s.pcngrn
    if f(s.lfwt + s.stmwt) > 0.0 and s.pltpop > 0.0:
        s.pcnveg = f(f(f(s.wtnlf + s.wtnst) / f(f(s.lfwt + s.stmwt) * s.pltpop)) * 100)
    else:
        s.pcnveg = 0.0
    if s.stmwt > 0.0 and s.pltpop > 0.0:
        s.pcnst = f(f(s.wtnst / f(s.stmwt * s.pltpop)) * 100)
    else:
        s.pcnst = 0.0
    if s.rtwt > 0.0:
        s.pcnrt = f(f(s.rootn / s.rtwt) * 100)
    else:
        s.pcnrt = 0.0
    if s.iswpho != "N":
        s.pceres.integr(s, s)
    s.csd1 = f(f(s.csd1 + 1.0) - s.swfac)
    s.csd2 = f(f(s.csd2 + 1.0) - s.turfac)
    s.cnsd1 = f(f(s.cnsd1 + 1.0) - s.nstres)
    s.cnsd2 = f(f(s.cnsd2 + 1.0) - s.agefac)
    s.cpsd1 = f(f(s.cpsd1 + 1.0) - s.pstres1)
    s.cpsd2 = f(f(s.cpsd2 + 1.0) - s.pstres2)
    s.icsdur = s.icsdur + 1
    if s.iswwat != "N" and s.istage > 0 and s.icsdur > 0:
        s.si1[s.istage] = f(s.csd1 / s.icsdur)
        s.si2[s.istage] = f(s.csd2 / s.icsdur)
        s.si3[s.istage] = f(s.cnsd1 / s.icsdur)
        s.si4[s.istage] = f(s.cnsd2 / s.icsdur)
        s.si5[s.istage] = f(s.cpsd1 / s.icsdur)
        s.si6[s.istage] = f(s.cpsd2 / s.icsdur)
    s.arealf = f(s.lai * 10000)
    for i in range(1, 50 + 1):
        if s.leafwt[i] > 0.0:
            s.ssla[i] = f(s.la[i] / s.leafwt[i])
    s.cumlfnsenes = f(
        s.cumlfnsenes + f(f(f(s.cumleafsenes - s.cumleafsenesy) * s.stovn) / s.stovwt)
    )


def grosub_output(s: State) -> None:
    s.yield_ = f(f(s.grnwt * 10.0) * s.ears)
    if s.gpp > 0:
        s.skerwt = f(s.grnwt / s.gpp)
    else:
        s.skerwt = 0.0
    s.gpsm = f(s.gpp * s.ears)
    s.aptnup = f(f(s.stovn * 10.0) * s.pltpop)
    s.totnup = s.aptnup
    if s.iswnit == "N":
        s.xgnp = 0.0
        s.gnup = 0.0
    else:
        if s.grnwt > 0.0:
            s.xgnp = f(f(s.grainn / s.grnwt) * 100.0)
            s.gnup = f(f(s.grainn * s.ears) * 10.0)
    if s.istage == 6:
        s.totnup = f(s.gnup + s.aptnup)


def grosub_seasend(s: State) -> None:
    s.stover = f(f(s.biomas * 10.0) - s.yield_)
    s.yieldb = f(s.yield_ / f(62.8))
    s.xanc = f(s.tanc * 100.0)
    if s.iswnit == "N":
        s.xgnp = 0.0
        s.gnup = 0.0
    else:
        if s.grnwt > 0.0:
            s.xgnp = f(f(s.grainn / s.grnwt) * 100.0)
            s.gnup = f(f(s.grainn * s.ears) * 10.0)
    s.pceres.seasend(s)
    s.senesce_reswt[0] = s.cumleafsenes
    s.senesce_reslig[0] = f(f(s.cumleafsenes * f(0.4)) * s.pliglf)
    s.senesce_rese[0] = s.cumlfnsenes
