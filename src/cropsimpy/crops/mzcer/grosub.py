"""Growth of CERES-Maize: photosynthesis, partitioning, leaf area, grain and plant nitrogen.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices, so the code can be read side by side with the original. The phosphorus
of the plant (``P_Ceres``, `cropsimpy.crops.plantp.PCeres`) is called where ``MZ_GROSUB``
calls it: its stresses reduce photosynthesis, the expansion of the leaves and the growth of
the stems, and hasten the senescence of the leaves.

Fortran source: ``Plant/CERES-Maize/MZ_GROSUB.for``.
"""

from math import exp

from cropsimpy.core import overview
from cropsimpy.core.fortran import NL, single
from cropsimpy.core.messages import warning
from cropsimpy.crops.mzcer.nitrogen import kuptak, nfacto, nfacto_seasinit, nuptak
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.utils import curv, tabex

# Format 2800: the message of a crop that failed, for WARNING.OUT and OVERVIEW.OUT
_FAILURE = "  Crop failure growth program terminated "


def _slow_filling(yrdoy: int) -> None:
    """Report a crop that matures early because its grain stopped filling (format 2700)."""
    message = f"  Crop mature on JD{yrdoy % 1000:4d} due to slowed grain filling"
    warning("MZ_GRO", [message])
    overview.write(message)


def grosub_seasinit(s: State) -> None:
    """Reset the growth variables when the season starts (the ``SEASINIT`` phase)."""
    s.asgdd = 100.0  # End of ear growth (degree days)
    s.bsgdd = 250.0  # Beginning of ear growth (degree days)

    s.aptnup = 0.0
    s.arealf = 0.0
    s.asmdot = 0.0
    s.biomas = 0.0
    s.canht = 0.0
    s.canht_pot = 1.6  # Potential canopy height, m
    s.cannaa = 0.0
    s.canwaa = 0.0
    s.canwh = 0.0
    s.carbo = 0.0
    s.cmat = 0
    s.cumdtteg = 0.0
    s.cumleafsenes = 0.0
    s.cumleafsenesy = 0.0
    s.cumlfnsenes = 0.0
    s.cumph = 0.0
    s.dummy_grosub = 0.0
    s.ears = 0.0
    s.earwt = 0.0
    s.emat = 0
    s.ep1 = 0.0
    s.grainn = 0.0
    s.grf = 0.0
    s.gnp = 0.0
    s.gnup = 0.0
    s.grnwt = 0.0
    s.groear = 0.0
    s.grogrn = 0.0
    s.gpsm = 0.0
    s.grolf = 0.0
    s.grort = 0.0
    s.grostm = 0.0
    s.hi = 0.0
    s.hip = 0.0
    s.icold = 0
    s.icsdur = 0
    s.ipar = 0.0
    s.lai = 0.0
    s.laidot = 0.0
    s.leafno = 0
    s.lfwt = 0.0
    s.lifac = 0.0
    s.maxlai = 0.0
    s.npool = 0.0
    s.npool1 = 0.0
    s.npool2 = 0.0
    s.nsdr = 0.0
    s.nsink = 0.0
    s.pcnveg = 0.0
    s.pco2 = 0.0
    s.pcngrn = 0.0
    s.pcnl = 0.0
    s.pcnrt = 0.0
    s.pcnsd = 0.0
    s.pcnst = 0.0
    s.pdwi = 0.0
    s.pla = 0.0
    s.plag = 0.0
    s.plas = 0.0
    s.podno = 0.0
    s.podwt = 0.0
    s.prft = 0.0
    s.ppltd = 0.0
    s.ptf = 0.0
    s.ranc = 0.0
    s.rlv = [0.0] * (NL + 1)
    s.rmnc = 0.0
    s.rnlab = 0.0
    s.rootn = 0.0
    s.rstage = 0
    s.rtwto = 0.0
    s.rtwt = 0.0
    s.satfac = 0.0
    s.sdwt = 0.0
    s.seedno = 0.0
    s.seedrv = 0.0
    s.senla = 0.0
    s.senesce_reswt = [0.0] * (NL + 1)
    s.senesce_reslig = [0.0] * (NL + 1)
    s.senesce_rese = [0.0] * (NL + 1)
    s.shelpc = 0.0
    s.sla = 0.0
    s.skerwt = 0.0
    s.slan = 0.0
    s.slfc = 0.0
    s.slfn = 0.0
    s.slfp = 0.0
    s.slft = 0.0
    s.slfw = 0.0
    for i in range(1, 7):
        s.si1[i] = 0.0
        s.si2[i] = 0.0
        s.si3[i] = 0.0
        s.si4[i] = 0.0
        s.si5[i] = 0.0
        s.si6[i] = 0.0
    s.stem2ear = 0.0
    s.stmwt = 0.0
    s.stmwto = 0.0
    s.stover = 0.0
    s.stovn = 0.0
    s.stovwt = 0.0
    s.sump = 0.0
    s.sumrl = 0.0
    s.sumex = 0.0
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
    s.tnlab = 0.0
    s.topwt = 0.0
    s.totnup = 0.0
    s.trnu = 0.0
    for layer in range(1, s.nlayr + 1):
        s.tss[layer] = 0.0
    s.turfac = 1.0
    s.uno3 = [0.0] * (NL + 1)
    s.unh4 = [0.0] * (NL + 1)
    s.vanc = 0.0
    s.vmnc = 0.0
    s.vstage = 0.0
    s.wlidot = 0.0
    s.wridot = 0.0
    s.wsidot = 0.0
    s.wtlf = 0.0
    s.wtncan = 0.0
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

    nuptak(s)
    kuptak(s)

    # The plant phosphorus model (P_Ceres), called whether phosphorus is simulated or not
    s.pceres.seasinit(s)
    s.pstres1 = s.pceres.pp.pstres1
    s.pstres2 = s.pceres.pp.pstres2
    s.puptake = list(s.pceres.pp.puptake)


def grosub(s: State) -> None:
    """Grow the crop for a day (the ``INTEGR`` phase, called from emergence to maturity)."""
    nlayr = s.nlayr
    yrdoy = s.yrdoy
    stgdoy = s.stgdoy
    istage = s.istage

    s.senesce_reswt = [0.0] * (NL + 1)
    s.senesce_reslig = [0.0] * (NL + 1)
    s.senesce_rese = [0.0] * (NL + 1)
    s.senesce_resp = [0.0] * (NL + 1)
    s.kuptake = [0.0] * (NL + 1)

    # Keep yesterday's cumulative senescence.
    s.cumleafsenesy = s.cumleafsenes

    # Initialize variables at the beginning of a new phenological stage.
    if yrdoy in (stgdoy[1], stgdoy[2], stgdoy[5], stgdoy[6], stgdoy[7], stgdoy[8]):
        s.icsdur = 1

    if yrdoy == stgdoy[2]:
        # Initially one ear per plant; it is calculated later.
        s.ears = s.pltpop

    if yrdoy == stgdoy[3]:
        s.swmin = s.stmwt * 0.85
        s.sump = 0.0
        s.icsdur = 1
        s.cannaa = s.stovn * s.pltpop
        s.canwaa = s.biomas

    if yrdoy == stgdoy[4]:
        s.swmax = s.stmwt
        s.vanc = s.tanc
        s.vmnc = s.tmnc
        s.emat = 0
        s.icsdur = 1

    if yrdoy == stgdoy[9]:
        # Emergence
        s.stmwt = s.stmwte
        s.rtwt = s.rtwte
        s.lfwt = s.lfwte
        s.stovwt = s.lfwt + s.stmwt
        s.seedrv = s.seedrve
        s.biomas = s.stovwt
        s.leafno = int(s.leafnoe)
        s.pla = s.plae
        s.senla = 0.0
        s.lai = s.pltpop * s.pla * 0.0001
        s.cumph = 0.514
        if s.iswnit != "N":
            s.grainn = 0.000
            s.tanc = s.tance
            s.ranc = s.rance
            s.rootn = s.ranc * s.rtwt
            s.stovn = s.stovwt * s.tanc

        s.wtlf = s.lfwt * s.pltpop  # Leaf weight, g/m2
        s.stmwto = s.stmwt * s.pltpop  # Stem weight, g/m2
        s.rtwto = s.rtwt * s.pltpop  # Root weight, g/m2
        s.pceres.emerg(s)

    if s.mdate == yrdoy:
        return

    # ----------------------------------------------------------------------------------------
    # Rate and integration calculations

    s.tempm = (s.tmax + s.tmin) * 0.5  # Mean air temperature, C

    # Critical nitrogen concentrations
    s.tcnp = exp(s.ctcnp1 - s.ctcnp2 * s.xstage) / 100.0
    if s.xstage < 4.0:
        s.tmnc = (1.25 - 0.200 * s.xstage) / 100.0

    # Nitrogen stress factors
    if s.iswnit != "N" and istage < 7:
        nfacto(s)
    else:
        s.agefac = 1.0
        s.nstres = 1.0
        s.ndef3 = 1.0
        s.nfac = 1.0

    # Water stress factors
    s.swfac = 1.0
    s.turfac = 1.0
    if s.iswwat != "N" and s.eop > 0.0:
        s.ep1 = s.eop * 0.1
        if s.trwup / s.ep1 < s.rwuep1:
            s.turfac = (1.0 / s.rwuep1) * s.trwup / s.ep1
        if s.ep1 >= s.trwup:
            s.swfac = s.trwup / s.ep1
    # Truncated to three decimals, in single precision as DSSAT does.
    s.turfac = int(single(single(s.turfac) * 1000)) / 1000

    # Water saturation factor: the roots lack air in layers that have been saturated for more
    # than two days.
    s.satfac = 0.0
    s.sumex = 0.0
    s.sumrl = 0.0

    for layer in range(1, nlayr + 1):
        if (s.sat[layer] - s.sw[layer]) >= s.pormin:
            s.tss[layer] = 0.0
        else:
            s.tss[layer] = s.tss[layer] + 1.0
        if s.tss[layer] > 2.0:
            swexf = (s.sat[layer] - s.sw[layer]) / s.pormin
            swexf = max(swexf, 0.0)
        else:
            swexf = 1.0

        swexf = min(swexf, 1.0)
        s.sumex = s.sumex + s.dlayr[layer] * s.rlv[layer] * (1.0 - swexf)
        s.sumrl = s.sumrl + s.dlayr[layer] * s.rlv[layer]

    if s.sumrl > 0.0:
        s.satfac = s.sumex / s.sumrl
    else:
        s.satfac = 0.0
    s.satfac = max(s.satfac, 0.0)
    s.satfac = min(s.satfac, 1.0)

    # Daily photosynthesis
    s.par = s.srad * s.parsr

    s.lifac = 1.5 - 0.768 * ((s.rowspc * 0.01) ** 2 * s.pltpop) ** 0.1
    s.pco2 = tabex(s.co2y, s.co2x, s.co2, 10)

    # Intercepted PAR (MJ/plant d)
    if s.pltpop > 0.0:
        s.ipar = s.par / s.pltpop * (1.0 - exp(-s.lifac * s.lai))
    else:
        s.ipar = 0.0
    s.pcarb = s.ipar * s.rue * s.pco2

    s.tavgd = 0.25 * s.tmin + 0.75 * s.tmax

    s.prft = curv("LIN", s.prftc[1], s.prftc[2], s.prftc[3], s.prftc[4], s.tavgd)
    s.prft = max(s.prft, 0.0)
    s.prft = min(s.prft, 1.0)

    # Effect of ozone on photosynthesis
    if s.ozon7 > s.obase and s.iswdis == "O":
        fo3 = (-(s.foz1 / 100) * s.ozon7) + (1.0 + (s.foz1 / 100 * s.obase))
        fo3 = max(fo3, 0.0)
    else:
        fo3 = 1.0
    # Ozone, CO2 and water stress interaction
    if s.swfac < 0.0001:
        prfo3 = 1.0
    else:
        prfo3 = min(1.0, (fo3 * s.pco2) / s.swfac)

    s.carbo = s.pcarb * min(s.prft, s.swfac, s.nstres, s.pstres1, s.kstres, prfo3) * s.slpf
    # Reduce CARBO for assimilate pest damage.
    s.carbo = s.carbo - s.asmdot
    s.carbo = max(s.carbo, 0.0)

    if istage == 1 or istage == 2 or istage == 3:
        # The first 5 leaves expand faster than the phyllochron interval PHINT.
        s.pc = 1.0
        if s.cumph < 5.0:
            s.pc = 0.66 + 0.068 * s.cumph

        s.ti = s.dtt / (s.phint * s.pc)
        s.cumph = s.cumph + s.ti
        s.xn = s.cumph + 1.0
        s.leafno = int(s.xn)

    if istage == 1:
        # Emergence to end of juvenile stage
        s.plag = 3.0 * s.xn * s.xn * s.ti * min(s.turfac, (1.0 - s.satfac), s.pstres2, s.kstres)

        if s.xn < 4.0:
            # The first 4 leaves expand 30% faster.
            s.plag = 4.0 * s.xn * s.ti * min(s.turfac, (1.0 - s.satfac), s.pstres2, s.kstres)

        s.pla = s.pla + s.plag
        s.xlfwt = (s.pla / 250.0) ** 1.25
        s.xlfwt = max(s.xlfwt, s.lfwt)
        s.grolf = s.xlfwt - s.lfwt
        s.grort = s.carbo - s.grolf

        if s.grort <= 0.25 * s.carbo:
            s.grort = s.carbo * 0.25
            # Reserve carbohydrate of the seed, used by the seedling
            s.seedrv = s.seedrv + s.carbo - s.grolf - s.grort
            if s.seedrv <= 0.0:
                s.seedrv = 0.0
                s.grolf = s.carbo * 0.75
                s.pla = (s.lfwt + s.grolf) ** 0.8 * 267.0

        s.lfwt = s.lfwt + s.grolf
        if s.grolf > 0.0:
            s.slan = s.sumdtt * s.pla / 10000.0
        s.lfwt = s.lfwt - s.slan / 600.0

        # Cumulative leaf senescence, kg/ha
        s.cumleafsenes = s.slan / 600.0 * s.pltpop * 10.0

    elif istage == 2:
        # End of juvenile stage to tassel initiation
        s.plag = (
            3.5 * s.xn * s.xn * s.ti
            * min(s.agefac, s.turfac, (1.0 - s.satfac), s.pstres2, s.kstres)
        )  # fmt: skip
        s.pla = s.pla + s.plag
        s.xlfwt = (s.pla / 267.0) ** 1.25
        s.grolf = s.xlfwt - s.lfwt

        if s.grolf >= s.carbo * 0.75:
            s.grolf = s.carbo * 0.75
            s.pla = (s.lfwt + s.grolf) ** 0.8 * 267.0

        s.grort = s.carbo - s.grolf
        s.lfwt = s.lfwt + s.grolf
        s.slan = s.sumdtt * s.pla / 10000.0
        s.lfwt = s.lfwt - s.slan / 600.0

        s.cumleafsenes = s.slan / 600.0 * s.pltpop * 10.0

        # Stage 3 accumulates leaf senescence from 0: keep the value of stage 2.
        s.stg2cls = s.cumleafsenes

    elif istage == 3:
        # Tassel initiation to end of leaf growth and silking
        # No increase in leaf number during the expansion of the final leaf.
        if s.sumdtt > s.p3 - (2.0 * s.phint):
            s.cumph = s.cumph - s.ti

        s.xn = s.cumph + 1.0
        s.leafno = int(s.xn)

        # The ear grows from thermal time BSGDD before silking.
        if s.sumdtt >= s.p3 - s.bsgdd:
            s.cumdtteg = s.sumdtt - (s.p3 - s.bsgdd)
            s.groear = (0.81 / (1.0 + exp(-0.02 * (s.cumdtteg - 210.0)))) * s.carbo
        else:
            s.cumdtteg = 0.0
            s.groear = 0.0

        stress = min(s.agefac, s.turfac, (1.0 - s.satfac), s.pstres2, s.kstres)
        if s.xn < 12.0:
            s.plag = 3.5 * s.xn * s.xn * s.ti * stress
            s.grolf = 0.00116 * s.plag * s.pla**0.25
            s.grostm = s.grolf * 0.0182 * (s.xn - s.xnti) ** 2
        elif s.xn < s.tlno - 2.9999:
            s.plag = 3.5 * 170.0 * s.ti * stress
            s.grolf = 0.00116 * s.plag * s.pla**0.25
            s.grostm = s.grolf * 0.0182 * (s.xn - s.xnti) ** 2
        else:
            s.plag = 170.0 * 3.5 / ((s.xn + 3.0 - s.tlno) ** 0.5) * s.ti * stress
            s.grolf = 0.00116 * s.plag * s.pla**0.25
            s.grostm = 3.000 * 3.1 * s.ti * stress

        # Take the growth of the ear off that of the stem.
        if s.grostm > s.groear:
            s.grostm = s.grostm - s.groear
        else:
            s.groear = s.grostm * 0.5
            s.grostm = s.grostm * 0.5

        s.grort = s.carbo - s.grolf - s.grostm - s.groear

        if s.grort <= 0.10 * s.carbo and s.turfac > 0.0:
            if s.grolf > 0.0 or s.grostm > 0.0:
                s.grf = s.carbo * 0.90 / (s.grostm + s.grolf + s.groear)
                s.grort = s.carbo * 0.10
            else:
                s.grf = 1.0
            s.grolf = s.grolf * s.grf
            s.grostm = s.grostm * s.grf
            s.groear = s.groear * s.grf

        s.pla = (s.lfwt + s.grolf) ** 0.8 * 267.0
        s.lfwt = s.lfwt + s.grolf
        s.slan = s.pla / 1000.0
        s.lfwt = s.lfwt - s.slan / 600.0  # g/plant
        s.stmwt = s.stmwt + s.grostm
        s.earwt = s.earwt + s.groear

        # With the leaf senescence of stage 2
        s.cumleafsenes = s.slan / 600.0 * s.pltpop * 10.0 + s.stg2cls

    elif istage == 4:
        # Silking to beginning of effective grain filling
        s.cumdtteg = s.cumdtteg + s.dtt
        s.groear = 0.22 * s.dtt
        s.groear = (
            (0.81 / (1.0 + exp(-0.02 * (s.cumdtteg - 210.0)))) * s.carbo
            * min(s.agefac, s.turfac, (1.0 - s.satfac), s.pstres2, s.kstres)
        )  # fmt: skip

        s.grort = s.carbo * 0.08
        if s.carbo > s.groear + s.grort:
            s.grostm = s.carbo - s.groear - s.grort
        else:
            s.grort = (s.carbo - s.groear) * 0.5
            s.grostm = (s.carbo - s.groear) * 0.5

        s.grolf = 0.0

        s.slan = s.pla * (0.05 + s.sumdtt / 200.0 * 0.05)
        s.lfwt = s.lfwt - s.slan / 600.0
        s.earwt = s.earwt + s.groear
        s.stmwt = s.stmwt + s.grostm
        s.sump = s.sump + s.carbo

        s.cumleafsenes = s.slan / 600.0 * s.pltpop * 10.0 + s.stg2cls

    elif istage == 5:
        # Effective grain filling
        if s.pltpop <= 0.01:
            return

        if abs(s.carbo) > 0.0001:
            s.cmat = 0
            s.slan = s.pla * (0.1 + 0.60 * (s.sumdtt / s.p5) ** 3)

            s.rgfill = curv("LIN", s.rgfil[1], s.rgfil[2], s.rgfil[3], s.rgfil[4], s.tempm)
            s.rgfill = min(1.0, s.rgfill)
            s.rgfill = max(0.0, s.rgfill)

            s.grogrn = s.rgfill * s.gpp * s.g3 * 0.001 * (0.45 + 0.55 * s.swfac)

            if s.rgfill > s.rsgr:
                s.emat = 0
                s.grort = 0.0
            else:
                s.emat = s.emat + 1
                if float(s.emat) <= s.rsgrt:
                    s.grort = 0.0
                else:
                    # The crop matures early because grain filling slowed down.
                    s.sumdtt = s.p5
                    _slow_filling(yrdoy)
                    s.emat = 0
                    s.grort = 0.0
        else:
            s.cmat = s.cmat + 1
            if s.cmat >= s.carbot:
                # The crop matures early because it has not grown for CARBOT days.
                s.sumdtt = s.p5
                _slow_filling(yrdoy)
                s.emat = 0
                s.grort = 0.0

        s.grostm = s.carbo - s.grogrn

        if s.grostm >= 0.0:
            s.stmwt = s.stmwt + s.grostm * 0.50
            s.grort = s.grostm * 0.50
        else:
            s.stmwt = s.stmwt + s.carbo - s.grogrn
            if s.stmwt <= s.swmin * 1.07:
                s.stmwt = s.stmwt + s.lfwt * 0.0050
                if s.stmwt < s.swmin:
                    s.stmwt = s.swmin
                    s.grogrn = s.carbo

        if s.iswnit != "N":
            # Grain N concentration varies between 1 and 1.8%: high temperature, low soil
            # water and high N increase it.
            s.sfac = 1.125 - 0.1250 * s.turfac
            s.tfac = 0.690 + 0.0125 * s.tempm
            s.gnp = (0.004 + 0.0130 * s.nfac) * max(s.sfac, s.tfac)
            s.nsink = s.grogrn * s.gnp

            if s.nsink != 0.0:
                s.rmnc = 0.75 * s.rcnp

                s.ranc = max(s.ranc, s.rmnc)

                s.vanc = s.stovn / s.stovwt
                s.vanc = max(s.vanc, s.vmnc)

                s.npool1 = s.stovwt * (s.vanc - s.vmnc)
                s.npool2 = s.rtwt * (s.ranc - s.rmnc)
                s.xnf = 0.15 + 0.25 * s.nfac
                s.tnlab = s.xnf * s.npool1
                s.rnlab = s.xnf * s.npool2
                s.npool = s.tnlab + s.rnlab

                if s.icsdur == 1:
                    # A maximum to the grains per plant from the N supply
                    s.gpp = min(s.gpp * s.ndef3, (s.npool / (0.062 * 0.0095)))

                s.nsdr = s.npool / s.nsink

                if s.nsdr < 1.0:
                    s.nsink = s.nsink * s.nsdr

                if s.nsink > s.tnlab:
                    s.stovn = s.stovn - s.tnlab
                    s.rnout = s.nsink - s.tnlab
                    s.rootn = s.rootn - s.rnout
                    s.ranc = s.rootn / s.rtwt
                else:
                    s.stovn = s.stovn - s.nsink
                    s.vanc = s.stovn / s.stovwt

            s.grainn = s.grainn + s.nsink

        s.grnwt = s.grnwt + s.grogrn  # g/plant
        s.earwt = s.earwt + s.grogrn
        s.stmwt = min(s.stmwt, s.swmax)

    elif istage == 6:
        # End of effective grain filling to physiological maturity
        s.uno3 = [0.0] * (NL + 1)
        s.unh4 = [0.0] * (NL + 1)
        s.kuptake = [0.0] * (NL + 1)
        return

    # ----------------------------------------------------------------------------------------
    # The following is executed each day regardless of the stage.

    # Leaf senescence factors: water stress, nitrogen stress, phosphorus stress, competition
    # for light and low temperature
    s.slfw = (1 - s.fslfw) + s.fslfw * s.swfac
    s.slfn = (1 - s.fslfn) + s.fslfn * s.agefac
    s.slfp = (1 - s.fslfp) + s.fslfp * s.pstres1

    s.slfc = 1.00
    if s.lai > 4.0:
        s.slfc = 1.0 - 0.008 * (s.lai - 4.0)

    s.slft = 1.0
    if s.tmin <= 6.0:
        s.slft = max(0.0, 1.0 - 0.01 * (s.tmin - 6.0) ** 2)
    s.slft = max(s.slft, 0.0)

    # Senescence due to ozone stress
    if s.ozon7 > s.obase and s.iswdis == "O":
        slfo3 = (-(s.sfoz1 / 1000) * s.ozon7) + (1.0 + (s.sfoz1 / 1000 * s.obase))
        slfo3 = max(slfo3, 0.0)
    else:
        slfo3 = 1.0

    # Daily rate of leaf senescence
    s.plas = (s.pla - s.senla) * (1.0 - min(s.slfw, s.slfc, s.slft, s.slfn, s.slfp, slfo3))
    s.senla = s.senla + s.plas
    s.senla = max(s.senla, s.slan)
    s.senla = min(s.senla, s.pla)
    s.lai = (s.pla - s.senla) * s.pltpop * 0.0001

    # Crop failure due to cold temperatures
    if s.tmin <= s.tsen:
        s.icold = s.icold + 1
    else:
        s.icold = 0

    if s.leafno > 4 and s.lai <= 0.0 and s.istage <= 4 and s.icold > 6:
        warning("MZ_GRO", [_FAILURE])
        overview.write(_FAILURE)
        s.istage = 6
        s.mdate = yrdoy
        s.cropstatus = 32  # Cold stress
    else:
        if s.icold >= s.cday:
            # The crop experienced CDAY days below TSEN.
            message = f"Crop experienced {int(s.cday):3d} days below{s.tsen:6.1f}C"
            warning("MZ_GRO", [message, "Growth program terminated."])
            overview.write(message)
            s.istage = 6
            s.mdate = yrdoy
            s.cropstatus = 32

    # Crop failure due to severe water stress: more than 10 days of it before effective
    # grain filling without leaf area
    if s.swfac > 0.1:
        s.nwsd = 0
    else:
        s.nwsd = s.nwsd + 1

    if s.lai <= 0.1 and s.istage < 4 and s.nwsd > 10:
        warning("MZ_GRO", [_FAILURE])
        overview.write(_FAILURE)
        s.istage = 6
        s.mdate = yrdoy
        s.cropstatus = 33  # Water stress

    # Pest damage. MZ_CERES passes rates per square metre from PEST to MZ_GROSUB.
    # Leaf damage
    s.laidot = 0.0
    if (s.lfwt + s.stmwt) > 0.0:
        s.stovn = s.stovn - s.stovn * (s.wlidot / s.pltpop) / (s.lfwt + s.stmwt)
    if s.pltpop > 0.0 and s.lfwt > 0.0:
        s.laidot = s.wlidot * (s.pla - s.senla) / s.lfwt  # cm2/m2/day
    if s.pltpop > 0.0:
        s.lfwt = s.lfwt - s.wlidot / s.pltpop

    s.pla = s.pla - (s.laidot / s.pltpop)
    s.lai = s.lai - s.laidot / 10000

    # Stem damage
    if s.pltpop > 0.0:
        s.stmwt = s.stmwt - s.wsidot / s.pltpop
    if s.pltpop > 0.0 and (s.lfwt + s.stmwt) > 0.0:
        s.stovn = s.stovn - s.stovn * (s.wsidot / s.pltpop) / (s.lfwt + s.stmwt)

    # Root weight
    if s.pltpop > 0.0 and s.rtwt > 0.0:
        s.rootn = s.rootn - s.rootn * (s.wridot / s.pltpop) / s.rtwt
        s.rtwt = s.rtwt - s.wridot / s.pltpop

    # Grain weight and number
    if s.grnwt > 0 and s.pltpop > 0:
        s.grainn = s.grainn - s.grainn * (s.swidot / s.pltpop) / s.grnwt
        s.gpp = s.gpp - s.gpp * (s.swidot / s.pltpop) / s.grnwt

    if s.pltpop > 0.0:
        s.grnwt = s.grnwt - s.swidot / s.pltpop
        s.earwt = s.earwt - s.swidot / s.pltpop

    # Population
    if s.ppltd > 0:
        s.pltpop = s.pltpop - s.pltpop * s.ppltd / 100
        s.ears = s.ears - s.ears * s.ppltd / 100
        s.lai = s.lai - s.lai * (s.ppltd / 100)

    # Nitrogen uptake
    if s.carbo <= 0.0:
        s.carbo = 0.001

    if s.iswnit != "N":
        if s.carbo > 0.0:
            s.pdwi = s.pcarb * (1.0 - s.grort / s.carbo)
            s.pgrort = s.pcarb * s.grort / s.carbo

        nuptak(s)
        kuptak(s)

    # State variables
    s.rtwt = s.rtwt + 0.5 * s.grort - 0.005 * s.rtwt
    s.lfwt = max(0.0, s.lfwt)
    s.pla = max(0.0, s.pla)
    s.lai = max(0.0, s.lai)
    s.stmwt = max(0.0, s.stmwt)
    s.stovn = max(0.0, s.stovn)
    s.gpp = max(0.0, s.gpp)
    s.grnwt = max(0.0, s.grnwt)
    s.earwt = max(0.0, s.earwt)
    s.pltpop = max(0.0, s.pltpop)
    s.ears = max(0.0, s.ears)

    s.rtwt = max(0.0, s.rtwt)
    s.biomas = (s.lfwt + s.stmwt + s.earwt) * s.pltpop
    s.stovwt = s.lfwt + s.stmwt
    if s.rtwt + s.lfwt + s.stmwt + s.earwt > 0.0:
        s.ptf = (s.lfwt + s.stmwt + s.earwt) / (s.rtwt + s.lfwt + s.stmwt + s.earwt)
    else:
        s.ptf = 0.0

    s.vstage = float(s.leafno)  # V-stage
    if s.leafno > 0.0:
        s.rstage = s.istage  # R-stage
    else:
        s.rstage = 0

    s.topwt = s.biomas  # Total above ground biomass, g/m2
    s.wtlf = s.lfwt * s.pltpop  # Leaf weight, g/m2
    s.xlai = s.lai  # Leaf area index, m2/m2
    s.xhlai = s.lai

    # Canopy height, from the leaf area index relative to the maximum that the plant
    # population allows; it stays at its maximum.
    if s.xlai >= s.maxlai:
        s.canht = s.xlai / (0.4238 * s.pltpop + 0.3424) * s.canht_pot
        s.canht = min(s.canht, s.canht_pot)
    s.maxlai = max(s.maxlai, s.xlai)  # Maximum XLAI of the season

    if s.wtlf > 0:
        s.sla = s.lai * 10000 / s.wtlf  # Specific leaf area, cm2/g
        s.dummy_grosub = s.pla / s.lfwt
    else:
        s.sla = 0

    s.stmwto = s.stmwt * s.pltpop  # Stem weight, g/m2
    s.rtwto = s.rtwt * s.pltpop  # Root weight, g/m2

    # Ear and seed weights account for barren plants.
    s.podwt = s.earwt * s.ears  # Ear weight, g/m2
    s.sdwt = s.grnwt * s.ears  # Seed weight, g/m2
    s.gpsm = s.gpp * s.ears  # Seeds per m2
    s.seedno = s.gpsm

    if s.gpp > 0:
        s.podno = s.ears
    else:
        s.podno = 0

    if s.podwt > 0.1:
        s.shelpc = s.sdwt * 100.0 / s.podwt
    else:
        s.shelpc = 0.0

    s.shelpc = min(s.shelpc, 99.99)

    if s.topwt > 0.0 and s.sdwt >= 0.0:
        s.hi = s.sdwt / s.topwt
    else:
        s.hi = 0.0

    if s.topwt > 0.0 and s.podwt >= 0.0:
        s.hip = s.podwt / s.topwt
    else:
        s.hip = 0.0

    # Plant nitrogen variables for output
    s.wtnup = s.wtnup + s.trnu * s.pltpop  # Total N uptake (g N/m2)
    s.wtncan = (s.stovn + s.grainn) * s.pltpop  # Nitrogen in canopy (g N/m2)
    s.wtnsd = s.grainn * s.pltpop  # Nitrogen in grain (g N/m2)
    if (s.lfwt + s.stmwt) > 0.0:
        s.wtnlf = s.stovn * (s.lfwt / s.stovwt) * s.pltpop  # Nitrogen in leaf, g/m2
        s.wtnst = s.stovn * (s.stmwt / (s.lfwt + s.stmwt)) * s.pltpop  # In stem, g/m2
    else:
        s.wtnlf = 0.0
        s.wtnst = 0.0

    s.wtnveg = s.wtnlf + s.wtnst  # Nitrogen in vegetative tissue (g/m2)

    # Plant nitrogen concentrations, %
    if s.lfwt > 0 and s.pltpop > 0:
        s.pcnl = s.wtnlf / (s.lfwt * s.pltpop) * 100
    else:
        s.pcnl = 0

    if s.sdwt > 0 and s.pltpop > 0:
        s.pcnsd = s.wtnsd / (s.grnwt * s.pltpop) * 100
    else:
        s.pcnsd = 0.0

    if s.grnwt > 0.0 and s.pltpop > 0:
        s.pcngrn = s.wtnsd / (s.grnwt * s.pltpop) * 100
    else:
        s.pcngrn = 0.0

    if (s.wtlf + s.stmwt) > 0 and s.pltpop > 0:
        s.pcnveg = (s.wtnlf + s.wtnst) / ((s.lfwt + s.stmwt) * s.pltpop) * 100
    else:
        s.pcnveg = 0.0

    if s.stmwt > 0.0 and s.pltpop > 0.0:
        s.pcnst = s.wtnst / (s.stmwt * s.pltpop) * 100
    else:
        s.pcnst = 0.0

    if s.rtwt > 0.0:
        s.pcnrt = s.rootn / s.rtwt * 100
    else:
        s.pcnrt = 0.0

    if s.iswpho != "N":
        # The plant phosphorus model: P uptake, P of the plant parts and P stress. The soil
        # layers it reads are those of the crop.
        s.pceres.integr(s, s)

    # Average stress factors of each growth stage. The sums are never set back to zero.
    s.csd1 = s.csd1 + 1.0 - s.swfac
    s.csd2 = s.csd2 + 1.0 - s.turfac
    s.cnsd1 = s.cnsd1 + 1.0 - s.nstres
    s.cnsd2 = s.cnsd2 + 1.0 - s.agefac
    s.cpsd1 = s.cpsd1 + 1.0 - s.pstres1
    s.cpsd2 = s.cpsd2 + 1.0 - s.pstres2
    s.icsdur = s.icsdur + 1

    if s.iswwat != "N" and s.istage > 0 and s.icsdur > 0:
        s.si1[s.istage] = s.csd1 / s.icsdur
        s.si2[s.istage] = s.csd2 / s.icsdur
        s.si3[s.istage] = s.cnsd1 / s.icsdur
        s.si4[s.istage] = s.cnsd2 / s.icsdur
        s.si5[s.istage] = s.cpsd1 / s.icsdur
        s.si6[s.istage] = s.cpsd2 / s.icsdur

    s.arealf = s.lai * 10000  # cm2/m2

    # N lost in the leaves that senesced today, with today's N concentration
    s.cumlfnsenes = s.cumlfnsenes + (s.cumleafsenes - s.cumleafsenesy) * s.stovn / s.stovwt


def grosub_output(s: State) -> None:
    """Compute the yield and the nitrogen of the crop as they are today (``OUTPUT`` phase)."""
    s.yield_ = s.grnwt * 10.0 * s.ears
    if s.gpp > 0:
        s.skerwt = s.grnwt / s.gpp
    else:
        s.skerwt = 0.0
    s.gpsm = s.gpp * s.ears
    s.aptnup = s.stovn * 10.0 * s.pltpop
    s.totnup = s.aptnup

    if s.iswnit == "N":
        s.xgnp = 0.0
        s.gnup = 0.0
    else:
        if s.grnwt > 0.0:
            s.xgnp = (s.grainn / s.grnwt) * 100.0
            s.gnup = s.grainn * s.ears * 10.0

    if s.istage == 6:
        s.totnup = s.gnup + s.aptnup


def grosub_seasend(s: State) -> None:
    """Compute the stover and what the crop leaves on the ground (the ``SEASEND`` phase)."""
    s.stover = s.biomas * 10.0 - s.yield_
    s.yieldb = s.yield_ / 62.8  # Yield in bu/ac at 0% moisture content
    s.xanc = s.tanc * 100.0

    if s.iswnit == "N":
        s.xgnp = 0.0
        s.gnup = 0.0
    else:
        if s.grnwt > 0.0:
            s.xgnp = (s.grainn / s.grnwt) * 100.0
            s.gnup = s.grainn * s.ears * 10.0

    # The seasonal plant P balance, and the P of the senesced leaves (P_Ceres)
    s.pceres.seasend(s)

    # Senesced leaves do not fall to the ground: they are added to the surface litter only
    # at harvest.
    s.senesce_reswt[0] = s.cumleafsenes
    s.senesce_reslig[0] = s.cumleafsenes * 0.4 * s.pliglf
    # N in senesced leaves
    s.senesce_rese[0] = s.cumlfnsenes
