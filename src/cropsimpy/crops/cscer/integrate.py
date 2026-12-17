"""Daily update of the state of the CERES wheat and barley model (the ``INTEGR`` phase).

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices, so the code can be read side by side with the original.
``f`` converts to a Fortran REAL after each operation, including intermediate
products and sums. Reassociating terms can change a later stress or phenology threshold.

Fortran source: ``Plant/CERES-Wheat_Barley/CER_Integrate.for``.
"""

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.csuts import yval1

NOT_REACHED = 9999999  # Placeholder date of a stage that has not been reached.
_R0_9 = f(0.9)  # A REAL constant


def integrate(s: State) -> None:
    """Add today's rates to the state variables and work out the growth stage."""
    if s.yeardoy < s.yearplt:
        return
    nlayr = s.nlayr

    # Dry weights. There is no growth or development on the planting day.
    if s.yeardoy > s.yearplt:
        s.senrsc = f(s.senrsc + s.senrs)
        s.carboc = f(s.carboc + s.carbo)
        s.respc = f(s.respc + s.rtresp)
        s.lfwt = f(f(f(s.lfwt + s.grolf) - s.senlfg) - s.senlfgrs)
        if s.lfwt < f(1e-12):
            s.lfwt = 0.0
        s.stwt = f(f(f(s.stwt + s.grost) - s.senstg) - s.grogrst)
        if s.stwt < f(1e-06):
            s.stwt = 0.0
        s.grwt = f(f(s.grwt + s.grogr) - s.grogradj)
        s.rswt = f(
            f(f(f(f(f(s.rswt + s.grors) + s.grorsgr) + s.grogradj) + s.senlfgrs) - s.senrs)
            - s.rtwtgrs
        )

        _distribute_reserves(s)
        if s.xstage >= s.lrets:
            s.deadwt = f(f(s.deadwt + s.senlfg) + s.senstg)
        else:
            s.senwl[0] = f(s.senwl[0] + f(s.senlfg + s.senstg))
            s.sencl[0] = f(s.sencl[0] + f(f(s.senlfg + s.senstg) * f(0.4)))
            s.senlgl[0] = f(
                s.senlgl[0] + f(f(f(s.senlfg * s.lligp) / 100) + f(f(s.senstg * s.sligp) / 100))
            )
        s.rtwt = 0.0
        for layer in range(1, nlayr + 1):
            s.rtwtl[layer] = f(f(s.rtwtl[layer] + s.rtwtgl[layer]) - s.rtwtsl[layer])
            s.senwl[layer] = f(s.senwl[layer] + s.rtwtsl[layer])
            s.sencl[layer] = f(s.sencl[layer] + f(s.rtwtsl[layer] * f(0.4)))
            s.senlgl[layer] = f(s.senlgl[layer] + f(f(s.rtwtsl[layer] * s.rligp) / 100.0))
            # Totals
            s.rtwt = f(s.rtwt + s.rtwtl[layer])
            s.senws = f(s.senws + s.rtwtsl[layer])
            s.sencs = f(s.sencs + f(s.rtwtsl[layer] * f(0.4)))
            s.senlgs = f(s.senlgs + f(f(s.rtwtsl[layer] * s.rligp) / 100.0))
    s.seedrs = max(0.0, f(f(s.seedrs + s.grorssd) - s.rtwtgs))
    s.seedrsav = s.seedrs

    if s.istage >= 6:
        s.rswtpm = f(s.rswtpm + s.grorspm)

    # Chaff. Calculated for output: stwt includes chaff, but stwad excludes it.
    if s.xstage > s.chstg and s.grost > 0.0:
        s.chwt = f(s.chwt + f(s.grost * s.chfr))

    s.gwud = f(s.grwt / s.grnum) if s.grnum > 0.0 else 0.0
    s.gwgd = f(s.gwud * 1000.0)

    tops = f(f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) + s.deadwt)
    s.hiad = 0.0
    s.shrtd = 0.0
    if tops > 0.0:
        s.hiad = f(s.grwt / tops)
    if s.rtwt > 0.0:
        s.shrtd = f(tops / s.rtwt)

    # Reserve concentration
    s.rscd = 0.0
    if f(s.lfwt + s.stwt) > 0.0:
        s.rscd = f(s.rswt / f(f(s.lfwt + s.stwt) + s.rswt))

    # Radiation use efficiency
    s.parued = 0.0
    s.paradcum = f(s.paradcum + s.parad)
    if f(s.parad * s.pari) > 0.0:
        s.parued = f(f(s.carbo * s.pltpop) / f(s.parad * s.pari))
        s.paradicum = f(s.paradicum + f(s.parad * s.pari))

    # Height
    s.canht = f(s.canht + s.canhtg)

    # Leaf areas
    lnumsg = s.lnumsg
    senesced = f(f(f(s.plas + s.plass) + s.plasc) + s.plast)
    s.pla = f(f(s.pla + s.plagt[1]) + s.plagt[2])
    # SENLA adds each loss in turn. Only the retained and litter pools use the subtotal.
    s.senla = f(f(f(f(s.senla + s.plas) + s.plass) + s.plasc) + s.plast)
    if s.xstage >= s.lrets:
        s.senlaretained = f(s.senlaretained + senesced)
    else:
        s.senlalitter = f(s.senlalitter + senesced)
    if lnumsg > 0:
        s.lap[lnumsg] = f(s.lap[lnumsg] + s.plagt[1])
        s.latl[lnumsg] = f(s.latl[lnumsg] + s.plag[1])
        if s.plag[2] > 0.0:
            target = lnumsg + 1 if lnumsg < s.lnumx else lnumsg
            s.lap[target] = f(s.lap[target] + s.plagt[2])
            s.latl[target] = f(s.latl[target] + s.plag[2])

    if s.istage > 0:
        s.gpla[s.istage] = max(0.0, f(s.pla - s.senla))
    s.lai = max(0.0, f(f(f(s.pla - s.senla) * s.pltpop) * f(0.0001)))
    s.laix = max(s.laix, s.lai)

    # Distribute senesced leaf area over leaf positions
    if lnumsg > 0 and senesced > 0:
        left = senesced
        for leaf in range(1, lnumsg + 1):
            if f(s.lap[leaf] - s.laps[leaf]) > left:
                s.laps[leaf] = f(s.laps[leaf] + left)
                left = 0.0
            else:
                left = f(left - f(s.lap[leaf] - s.laps[leaf]))
                s.laps[leaf] = s.lap[leaf]
            if left <= 0.0:
                break

    # PAR interception
    if s.parip < 0.0 and s.lai > 0.0:
        s.pari = f(1.0 - exp(f(-s.kcan * f(s.lai + s.awnai))))
    else:
        s.pari = 0.0

    # Specific leaf area
    s.sla = -99.0
    if s.lfwt > 0:
        s.sla = f(f(s.pla - s.senla) / f(s.lfwt * f(1.0 - s.lshfr)))
    if -90.0 < s.sla < 0.0:
        s.sla = -99.0

    # Leaf sheath area
    if s.rstage <= 4.0:
        s.lshai = f(f(f(f(s.lfwt * s.lshfr) * s.lshaws) * s.pltpop) * f(0.0001))
    else:
        s.lshai = f(
            s.lshai * f(1.0 - f(f(f(2.0 / 100.0) * s.tt) / 20.0))
        )  # 2% senesces per standard day

    # Stem area
    s.said = max(0.0, f(f(f(s.stwt * s.saws) * s.pltpop) * f(0.0001)))

    # Tillers (limited to a maximum of 20)
    s.tnum = min(20.0, max(1.0, f(f(f(s.tnum + s.tnumg) - s.tnumd) - s.tnumloss)))
    if lnumsg > 0:
        s.tnuml[lnumsg] = s.tnum

    # Plants
    s.pltpop = f(s.pltpop - s.pltloss)
    if s.pltpop < f(1e-05):
        s.pltpop = max(s.pltpop, f(1e-05))

    # Root depth and length
    if s.sdepth > 0.0 and s.rtdep <= 0.0:
        s.rtdep = s.sdepth
    s.rtdep = min(f(s.rtdep + s.rtdepg), s.depmax)
    for layer in range(1, nlayr + 1):
        s.rlv[layer] = f(f(f(s.rtwtl[layer] * s.rlwr) * s.pltpop) / s.dlayr[layer])
        if layer == nlayr and s.rlv[layer] > 0.0 and s.rtslxdate <= 0:
            s.rtslxdate = s.yeardoy

    # Vernalization. Starts at germination.
    s.cumvd = max(0.0, f(f(s.cumvd + s.tfv) - s.vdlost))
    if s.istage >= 7 or s.istage <= 1:
        if s.p1v > 0.0:
            s.vrnstage = max(0.0, min(1.0, f(s.cumvd / s.p1v)))
            s.vf = max(0.0, f(f(1.0 - s.veff) + f(s.veff * s.vrnstage)))
        else:
            s.vf = 1.0
    else:
        s.vf = 1.0

    # Cold hardiness
    s.hardays = max(f(f(s.hardays + s.tfh) - s.hardilos), 0.0)
    s.hardi = min(1.0, f(s.hardays / s.hdur))
    s.tkill = f(s.lt50s + f(f(s.lt50h - s.lt50s) * s.hardi))

    _nitrogen(s)
    _per_area(s)
    _stages(s)
    _stage_dates(s)
    _averages(s)

    # Phyllochron intervals
    if s.lnumsg > 0:
        if s.lnumsd < s.phintl[1]:
            s.phint = f(s.phints * s.phintf[1])
        elif s.lnumsd >= f(s.phintl[1] + s.phintl[2]):
            s.phint = f(s.phints * s.phintf[3])
        else:
            s.phint = s.phints

    _n_concentrations(s)
    _harvest(s)
    _weather_summary(s)

    # N fertilizer applied so far
    if s.nfert > 0 and s.iferi == "R":
        for i in range(1, s.nfert + 1):
            if s.fday[i] > s.yeardoy:
                break
            if s.yeardoy == s.yearplt:
                if s.fday[i] <= -99:
                    break
                s.amtnit = f(s.amtnit + s.anfer[i])  # Applied before or at planting
            elif s.fday[i] == s.yeardoy:
                s.amtnit = f(s.amtnit + s.anfer[i])

    # Adjustment of kernel growth rate at the start of linear kernel growth, because the
    # kernels grew at the lag rate for the overlap into the linear filling period.
    if s.istage == 5 and s.istagep == 4:
        if s.grnum > f(1e-06):
            s.g2 = f(f(s.g2kwt - f(f(s.grwt / s.grnum) * 1000.0)) / f(s.pd[5] * f(6.0 - s.xstage)))
        else:
            s.g2 = f(s.g2kwt / f(s.pd[5] * f(6.0 - s.xstage)))

    # Stored variables (for use the next day)
    s.istagep = s.istage
    s.zstagep = s.zstage
    s.rstagep = s.rstage
    s.dayltp = s.daylt

    _soil_water_summary(s)


def _distribute_reserves(s: State) -> None:
    """CER_Integrate assigns reserves to leaf blades, sheaths, stems and chaff."""
    # The maximum concentration in leaves increases through the life cycle.
    # Multiply by CUMDU before dividing. Rounding a development fraction
    # first can move SWAD across the half-kg/ha threshold in CER_Output.
    duration = f(f(f(s.pd[1] + s.pd[2]) + s.pd[3]) + s.pd[4])
    blade = f(f(s.lfwt * f(1.0 - s.lshfr)) * s.rsclx)
    sheath = f(f(s.lfwt * s.lshfr) * s.rsclx)
    s.llrswt = min(s.rswt, f(f(blade * s.cumdu) / duration))
    s.lshrswt = min(f(s.rswt - s.llrswt), f(f(sheath * s.cumdu) / duration))
    if s.stwt > 0.0:
        s.strswt = f(f(f(f(s.rswt - s.llrswt) - s.lshrswt) * f(s.stwt - s.chwt)) / s.stwt)
        s.chrswt = f(f(f(f(s.rswt - s.llrswt) - s.lshrswt) * s.chwt) / s.stwt)
    else:
        s.strswt = f(f(s.rswt - s.llrswt) - s.lshrswt)
        s.chrswt = 0.0


def _nitrogen(s: State) -> None:
    """Update the N contents of the plant parts."""
    s.nupc = f(s.nupc + s.nupd)
    s.leafn = f(f(f(f(f(s.leafn + s.dleafn) + s.seednt) - s.grainngl) - s.sennlfg) - s.sennlfgrs)
    if s.leafn < f(1e-10):
        s.leafn = 0.0
    s.stemn = f(f(f(f(s.stemn + s.dstemn) - s.grainngs) - s.sennstg) - s.sennstgrs)
    if s.stemn < f(1e-10):
        s.stemn = 0.0
    rootns = 0.0
    for layer in range(1, s.nlayr + 1):
        s.sennl[layer] = f(s.sennl[layer] + s.rtnsl[layer])
        rootns = f(rootns + s.rtnsl[layer])
        s.senns = f(s.senns + s.rtnsl[layer])
    s.rootn = f(f(f(f(s.rootn + s.drootn) + s.seednr) - s.grainngr) - rootns)
    s.seedn = f(f(s.seedn - s.seednr) - s.seednt)
    if s.seedn < f(1e-06):
        s.seedn = 0.0
    s.grainn = f(
        f(f(f(f(s.grainn + s.grainng) + s.grainngl) + s.grainngs) + s.grainngr) + s.rsnuseg
    )
    s.rsn = f(f(f(f(f(s.rsn - s.rsnuseg) - s.rsnuser) - s.rsnuset) + s.sennlfgrs) + s.sennstgrs)
    if s.xstage >= s.lrets:
        s.deadn = f(f(s.deadn + s.sennlfg) + s.sennstg)
    else:
        s.sennl[0] = f(s.sennl[0] + f(s.sennlfg + s.sennstg))

    # Harvest index for N
    tops_n = f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn)
    s.hind = f(s.grainn / tops_n) if tops_n > 0.0 else 0.0


def _per_area(s: State) -> None:
    """Express the state per unit ground area (kg/ha) for the living plants."""
    # CER_Integrate alternates between mass * PLTPOP * 10 and mass * 10 * PLTPOP.
    # Combining the last two factors loses a REAL rounding before the final product.
    s.carboac = f(f(s.carboc * s.pltpop) * 10.0)
    s.respac = f(f(s.respc * s.pltpop) * 10.0)

    s.cwad = max(
        0.0, f(f(f(f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) + s.deadwt) * s.pltpop) * 10.0)
    )
    s.dwad = max(0.0, f(f(s.deadwt * s.pltpop) * 10.0))
    s.gwad = max(0.0, f(f(s.grwt * s.pltpop) * 10.0))
    s.llwad = max(0.0, f(f(f(s.lfwt * f(1.0 - s.lshfr)) * 10.0) * s.pltpop))
    s.lshwad = max(0.0, f(f(f(s.lfwt * s.lshfr) * 10.0) * s.pltpop))
    s.chwad = max(0.0, f(f(s.chwt * s.pltpop) * 10.0))
    # There are no reserves in the chaff.
    s.rswad = max(0.0, f(f(s.rswt * s.pltpop) * 10.0))
    s.rswadpm = max(0.0, f(f(s.rswtpm * s.pltpop) * 10.0))
    s.rwad = max(0.0, f(f(s.rtwt * s.pltpop) * 10.0))
    s.sdwad = max(0.0, f(f(f(s.seedrs + s.sdcoat) * 10.0) * s.pltpop))
    s.stwad = max(
        0.0, f(f(f(s.stwt - s.chwt) * 10.0) * s.pltpop)
    )  # Stem weight here excludes chaff.
    s.stlsrwad = max(
        0.0, f(f(f(f(f(s.stwt - s.chwt) + f(s.lfwt * s.lshfr)) + s.rswt) * 10.0) * s.pltpop)
    )
    s.llrswad = max(0.0, f(f(s.llrswt * s.pltpop) * 10.0))
    s.lshrswad = max(0.0, f(f(s.lshrswt * s.pltpop) * 10.0))
    s.strswad = max(0.0, f(f(s.strswt * s.pltpop) * 10.0))
    s.chrswad = max(0.0, f(f(s.chrswt * s.pltpop) * 10.0))

    s.senwas = f(f(s.senws * 10.0) * s.pltpop)
    s.sencas = f(f(s.sencs * 10.0) * s.pltpop)
    s.senlgas = f(f(s.senlgs * 10.0) * s.pltpop)
    s.senwal[0] = f(f(s.senwl[0] * s.pltpop) * 10.0)
    s.sencal[0] = f(f(s.sencl[0] * s.pltpop) * 10.0)
    s.senlgal[0] = f(f(s.senlgl[0] * s.pltpop) * 10.0)
    for layer in range(1, s.nlayr + 1):
        s.rtwtal[layer] = f(f(s.rtwtl[layer] * s.pltpop) * 10.0)
        s.senwal[layer] = f(f(s.senwl[layer] * s.pltpop) * 10.0)
        s.sencal[layer] = f(f(s.sencl[layer] * s.pltpop) * 10.0)
        s.senlgal[layer] = f(f(s.senlgl[layer] * s.pltpop) * 10.0)

    s.twad = f(
        f(
            f(
                f(f(f(f(f(f(s.seedrs + s.sdcoat) + s.rtwt) + s.lfwt) + s.stwt) + s.grwt) + s.rswt)
                + s.deadwt
            )
            * s.pltpop
        )
        * 10.0
    )
    s.vwad = f(f(f(f(f(s.lfwt + s.stwt) + s.rswt) + s.deadwt) * s.pltpop) * 10.0)
    s.ewad = f(f(f(s.grwt + s.chwt) * s.pltpop) * 10.0)

    s.grnumad = f(s.grnum * s.pltpop) if s.grnum > 0.0 else 0.0
    s.tnumad = f(s.tnum * s.pltpop)

    s.nuad = f(f(s.nupc * s.pltpop) * 10.0)
    s.cnad = f(f(f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn) * s.pltpop) * 10.0)
    s.dnad = f(f(s.deadn * s.pltpop) * 10.0)
    s.gnad = f(f(s.grainn * s.pltpop) * 10.0)
    s.llnad = f(f(f(s.leafn * f(1.0 - s.lshfr)) * s.pltpop) * 10.0)
    s.rnad = f(f(s.rootn * s.pltpop) * 10.0)
    s.rsnad = f(f(s.rsn * s.pltpop) * 10.0)
    s.sdnad = f(f(s.seedn * s.pltpop) * 10.0)
    s.snad = f(f(s.stemn * s.pltpop) * 10.0)
    s.tnad = f(
        f(
            f(f(f(f(f(f(s.rootn + s.leafn) + s.stemn) + s.rsn) + s.grainn) + s.seedn) + s.deadn)
            * s.pltpop
        )
        * 10.0
    )
    s.vnad = f(f(f(f(f(s.leafn + s.stemn) + s.rsn) + s.deadn) * s.pltpop) * 10.0)

    s.sennas = f(f(s.senns * 10.0) * s.pltpop)
    s.sennal[0] = f(f(s.sennl[0] * s.pltpop) * 10.0)
    for layer in range(1, s.nlayr + 1):
        s.sennal[layer] = f(f(s.sennl[layer] * s.pltpop) * 10.0)


def _stages(s: State) -> None:
    """Work out the reproductive stage, the leaf number and the overall growth stage.

    Overall stages (``istage``) and the reproductive stage they correspond to:
    8 sowing, 9 germination, 1 emergence, 2 terminal spikelet, 3 end of leaf growth, 4 end of
    spike growth, 5 end of the lag phase of grain growth, 6 physiological maturity, 7 harvest.
    """
    # Reproductive development
    s.cumdu = f(s.cumdu + s.du)
    if s.gestage >= 1.0:
        s.cumtu = f(s.cumtu + s.tt)

    if s.cumdu < s.pth[0] and s.pd[0] > 0.0:
        s.rstage = f(s.cumdu / s.pd[0])
    else:
        for stage in range(6, 0, -1):
            if s.cumdu >= s.pth[stage - 1]:
                # The limit is necessary because the stages are not sequential.
                s.rstage = min(f(6.9), f(stage + f(f(s.cumdu - s.pth[stage - 1]) / s.pd[stage])))
                break

    # Germination and emergence (the 0.5 factor equates to Zadoks)
    if s.istage > 7:
        s.cumgeu = f(s.cumgeu + s.geu)
    if s.cumgeu < s.pegd:
        s.gestage = min(1.0, f(f(s.cumgeu / s.pegd) * 0.5))
    else:
        s.gestage = min(1.0, f(0.5 + f(f(0.5 * f(s.cumgeu - s.pegd)) / f(s.pemrg * s.sdepth))))

    # Leaf numbers. In single precision, operation by operation: the leaf number reaches a
    # whole number (a new leaf, whose potential area and weight per area differ) a hair below
    # it in DSSAT's REALs, where double precision gives it exactly (three days of 14.2, 13.5
    # and 12.95 degree-days on a phyllochron of 45 make 0.99999994 leaves in DSSAT).
    tt = f(s.tt)
    phint = f(s.phint)
    max_leaf_number = f((s.lnumx - 1) + _R0_9)
    lnumsg = s.lnumsg
    lnumsd = f(s.lnumsd)
    if lnumsg > 0 and s.istage <= 2:
        leaves = f(tt / phint)
        if leaves > f(lnumsg - lnumsd):
            # A new leaf is produced.
            tttmp = f(tt - f(phint * f(lnumsg - lnumsd)))
            third_phase = f(s.phintl[1] + s.phintl[2])
            if lnumsd <= third_phase and f(lnumsd + leaves) > third_phase:
                # It is in the third phyllochron phase.
                part = f(f(tt - tttmp) / phint)
                lnumsd = f(f(lnumsd + part) + f(tttmp / f(s.phints * s.phintf[3])))
            elif lnumsd <= s.phintl[1] and f(lnumsd + leaves) > s.phintl[1]:
                # It is in the second phyllochron phase.
                part = f(f(tt - tttmp) / phint)
                lnumsd = f(f(lnumsd + part) + f(tttmp / s.phints))
            else:
                lnumsd = min(max_leaf_number, f(lnumsd + leaves))
            lnumsd = min(max_leaf_number, lnumsd)
        else:
            lnumsd = min(max_leaf_number, f(lnumsd + leaves))
        s.lnumsd = lnumsd
    if s.lnumsd >= max_leaf_number:
        # Maximum leaf number reached. After 50 days, presumably the vernalization
        # requirement could not be met: assume crop failure.
        s.ccountv += 1
        if s.ccountv == 50:
            s.cflfail = "Y"
    s.lnumsg = int(s.lnumsd) + 1
    if s.lnumsg == 100:
        s.cflfail = "Y"
    s.lcnum = int(s.lnumsd) + 1

    # Overall development
    if s.istage == 7:  # Pre-planting
        s.istage = 8
        s.xstage = 8.0
    elif s.istage == 8:  # Planted
        s.xstage = f(s.istage + f(s.gestage * 2.0))
        if s.gestage >= 0.5:
            s.istage = 9
            s.xstage = f(s.istage + f(f(s.gestage - 0.5) * 2.0))
    elif s.istage == 9:  # Germinated
        s.xstage = f(s.istage + f(f(s.gestage - 0.5) * 2.0))
        if s.gestage >= 1.0:
            s.istage = 1
            s.xstage = 1.0
    else:  # Emergence on
        s.istage = int(s.rstage)
        s.xstage = min(f(6.9), s.rstage)  # Below 7, which is pre-planting
    # Secondary stages
    s.sstage = max(0.0, min(1.0, f(s.xstage - int(s.xstage))))

    _zadoks(s)


def _zadoks(s: State) -> None:
    """Zadoks stage: 0x germination, 1x leaves, 2x tillers, 3x-9x from the growth stage."""
    xstage = s.xstage
    jointing = f(2.0 + s.pd2fr[1])
    if 8.0 <= xstage <= 9.0:
        s.zstage = f(f(f(xstage - 8.0) / 2.0) * 10.0)
    elif xstage > 9.0:
        s.zstage = f(f(0.5 + f(f(xstage - 9.0) / 2.0)) * 10.0)
    elif 0.0 <= xstage <= jointing:
        if s.tnum < 2.0:
            s.zstage = min(20.0, f(10.0 + s.lnumsd))
        else:
            s.zstage = min(30.0, f(20.0 + f(s.tnum - 1.0)))
        s.zstage = max(s.zstage, s.zstagep)
        s.zstagep = s.zstage
    elif jointing < xstage <= 3.0:
        s.zstage = f(30.0 + f(f(10.0 * f(xstage - jointing)) / f(1.0 - s.pd2fr[1])))
    elif 3.0 < xstage <= 4.0:
        s.zstage = f(40.0 + f(10.0 * f(xstage - 3.0)))
    elif 4.0 < xstage <= 5.0:
        if xstage < s.astage:
            s.zstage = f(50.0 + f(10.0 * f(f(xstage - 4.0) / f(s.astage - 4.0))))
        elif xstage < s.astagend:
            s.zstage = f(60.0 + f(10.0 * f(f(xstage - s.astage) / f(s.astagend - s.astage))))
        else:
            s.zstage = f(70.0 + f(10.0 * f(f(xstage - s.astagend) / f(5.0 - s.astagend))))
    elif 5.0 < xstage <= 6.0:
        s.zstage = f(80.0 + f(10.0 * f(xstage - 5.0)))
    elif 6.0 < xstage <= 7.0:
        s.zstage = f(90.0 + f(10.0 * f(xstage - 6.0)))


def _stage_dates(s: State) -> None:
    """Record the dates on which stages are reached, and what the crop is like then."""
    # The characteristics are those at the end of the phase.
    if s.istage != s.istagep and s.istagep > 0:
        s.stgdoy[s.istagep] = s.yeardoy
        s.cwadstg[s.istagep] = s.cwad
        s.laistg[s.istagep] = s.lai
        s.lnumstg[s.istagep] = s.lnumsd
        s.cnadstg[s.istagep] = s.cnad

    # Double ridges
    s.drstage = f(1.6)
    if s.drdat == -99 and s.rstage >= s.drstage:
        s.drdat = s.yeardoy
    # Terminal spikelet
    if s.tsdat == -99 and s.rstage >= 2.00:
        s.tsdat = s.yeardoy
        s.lnumts = s.lnumsd
        # Final leaf number (Aitken formula)
        s.fln = f(s.lnumsd + f(f(2.8) + f(f(0.1) * s.lnumts)))
        if s.fln % float(int(s.fln)) < 0.5:
            s.fln = f(int(s.fln) - f(0.001))
        else:
            s.fln = f(int(s.fln) + f(0.999))
        s.pd2adj = f(f(s.fln - s.lnumts) * s.phints)
        if s.pd[2] <= 0.0:
            s.pd[2] = s.pd2adj
            for stage in range(2, 11):
                s.pth[stage] = f(s.pth[stage - 1] + s.pd[stage])
    # Jointing
    if s.jdat == -99 and s.rstage >= f(2.0 + f(s.pd2[1] / s.pd[2])):
        s.jdat = s.yeardoy
    # Last leaf emergence
    if s.lldat == -99 and s.rstage >= 3.0:
        s.lldat = s.yeardoy
        s.flnmodel = s.lnumsd
    # Inflorescence emergence
    if s.iedat == -99 and s.rstage >= 4.0:
        s.iedat = s.yeardoy
    # Anthesis
    if s.adat <= 0.0 and s.rstage >= f(4.0 + f(s.pd4[1] / s.pd[4])):
        s.adat = s.yeardoy
        s.rswaa = s.rswad
        s.rsca = s.rscd
        s.cwaa = s.cwad
        s.cnaa = s.cnad
        s.lnpca = f(s.lanc * 100.0)
        s.adatend = -99
    # End of anthesis: the number of grains is set.
    if s.adatend <= 0.0 and s.rstage >= f(4.0 + f(f(s.pd4[1] + s.pd4[2]) / s.pd[4])):
        s.adatend = s.yeardoy
        s.tmean20a = s.tmean20
        s.srad20a = s.srad20
        s.stress20a = s.stress20
        s.grnum = f(f(f(s.lfwt + s.stwt) + s.rswt) * s.g1cwt)
    if s.rstage > s.astagend:
        s.lagstage = max(0.0, min(1.0, f(f(s.rstage - s.astagend) / f(5.0 - s.astagend))))


def _averages(s: State) -> None:
    """Average the stress factors and the weather over each phase and over the whole cycle."""
    previous = s.istagep
    if not 0 < previous <= 7:
        return
    s.nfpc = f(s.nfpc + s.nfp)
    s.nfgc = f(s.nfgc + s.nfg)
    s.wfpc = f(s.wfpc + s.wfp)
    s.wfgc = f(s.wfgc + s.wfg)
    s.icsdur += 1
    s.tmaxsump = f(s.tmaxsump + s.tmax)
    s.tminsump = f(s.tminsump + s.tmin)
    s.sradsum = f(s.sradsum + s.srad)
    s.daylsum = f(s.daylsum + s.daylt)
    s.co2sum = f(s.co2sum + s.co2)
    s.rainsum = f(s.rainsum + s.rain)
    s.etsum = f(s.etsum + s.et)
    s.epsum = f(s.epsum + s.ep)
    s.icsdur0 += 1
    s.nfpc0 = f(s.nfpc0 + s.nfp)
    s.nfgc0 = f(s.nfgc0 + s.nfg)
    s.wfpc0 = f(s.wfpc0 + s.wfp)
    s.wfgc0 = f(s.wfgc0 + s.wfg)
    s.tmaxsump0 = f(s.tmaxsump0 + s.tmax)
    s.tminsump0 = f(s.tminsump0 + s.tmin)
    s.sradsum0 = f(s.sradsum0 + s.srad)
    s.daylsum0 = f(s.daylsum0 + s.daylt)
    s.co2sum0 = f(s.co2sum0 + s.co2)
    s.rainsum0 = f(s.rainsum0 + s.rain)
    s.etsum0 = f(s.etsum0 + s.et)
    s.epsum0 = f(s.epsum0 + s.ep)
    if s.icsdur > 0:
        s.nfpav[previous] = f(s.nfpc / s.icsdur)
        s.nfgav[previous] = f(s.nfgc / s.icsdur)
        s.wfpav[previous] = f(s.wfpc / s.icsdur)
        s.wfgav[previous] = f(s.wfgc / s.icsdur)
        s.daysc[previous] = s.icsdur
        s.tmaxav[previous] = f(s.tmaxsump / s.icsdur)
        s.tminav[previous] = f(s.tminsump / s.icsdur)
        s.sradav[previous] = f(s.sradsum / s.icsdur)
        s.daylav[previous] = f(s.daylsum / s.icsdur)
        s.co2av[previous] = f(s.co2sum / s.icsdur)
        s.raincp[previous] = s.rainsum
        s.etc[previous] = s.etsum
        s.epc[previous] = s.epsum
        s.daysc[0] = s.icsdur0
        s.nfpav[0] = f(s.nfpc0 / s.icsdur0)
        s.nfgav[0] = f(s.nfgc0 / s.icsdur0)
        s.wfpav[0] = f(s.wfpc0 / s.icsdur0)
        s.wfgav[0] = f(s.wfgc0 / s.icsdur0)
        s.tmaxav[0] = f(s.tmaxsump0 / s.icsdur0)
        s.tminav[0] = f(s.tminsump0 / s.icsdur0)
        s.sradav[0] = f(s.sradsum0 / s.icsdur0)
        s.daylav[0] = f(s.daylsum0 / s.icsdur0)
        s.co2av[0] = f(s.co2sum0 / s.icsdur0)
        s.raincp[0] = s.rainsum0
        s.etc[0] = s.etsum0
        s.epc[0] = s.epsum0
    if s.istage != previous:
        current = s.istage
        s.nfpav[current] = 1.0
        s.nfgav[current] = 1.0
        s.wfpav[current] = 1.0
        s.wfgav[current] = 1.0
        s.tmaxav[current] = -99.0
        s.tminav[current] = -99.0
        s.sradav[current] = -99.0
        s.daylav[current] = -99.0
        s.co2av[current] = -99.0
        s.etc[current] = 0.0
        s.epc[current] = 0.0
        s.raincp[current] = -99.0
        s.nfpc = 0.0
        s.nfgc = 0.0
        s.wfpc = 0.0
        s.wfgc = 0.0
        s.icsdur = 0
        s.tmaxsump = 0.0
        s.tminsump = 0.0
        s.sradsum = 0.0
        s.daylsum = 0.0
        s.co2sum = 0.0
        s.rainsum = 0.0
        s.etsum = 0.0
        s.epsum = 0.0
        if current == 6:
            s.nfpav[current] = s.nfp
            s.nfgav[current] = s.nfg
            s.wfpav[current] = s.wfp
            s.wfgav[current] = s.wfg
            s.tmaxav[current] = s.tmax
            s.tminav[current] = s.tmin
            s.sradav[current] = s.srad
            s.daylav[current] = s.daylt
            s.co2av[current] = s.co2
            s.etc[current] = 0.0
            s.epc[current] = 0.0
            s.raincp[current] = 0.0


def _n_concentrations(s: State) -> None:
    """Critical, minimum and actual N concentrations of the plant parts."""
    # Critical and minimum N concentrations
    if s.istage < 7:
        s.lcnc = yval1(s.lcncs, 0, 9, s.xstage)
        s.scnc = yval1(s.scncs, 0, 9, s.xstage)
        s.rcnc = yval1(s.rcncs, 0, 9, s.xstage)
        s.lmnc = yval1(s.lmncs, 0, 9, s.xstage)
        s.smnc = yval1(s.smncs, 0, 9, s.xstage)
        s.rmnc = yval1(s.rmncs, 0, 9, s.xstage)
    else:
        s.rcnc = f(s.rcncs[0] + f(f(s.rcncs[1] - s.rcncs[0]) * f(f(s.xstage - 8.0) / 2.0)))
        s.rmnc = f(s.rmncs[0] + f(f(s.rcncs[1] - s.rcncs[0]) * f(f(s.xstage - 8.0) / 2.0)))

    # N concentrations. N above the critical concentration moves to the reserves, to account
    # for the changes in the critical values.
    s.ranc = f(s.rootn / s.rtwt) if s.rtwt > 0.0 else 0.0
    s.lanc = f(s.leafn / s.lfwt) if s.lfwt > 0.0 else 0.0
    s.sanc = f(s.stemn / s.stwt) if s.stwt > 0.0 else 0.0
    s.vanc = f(s.vnad / s.vwad) if s.vwad > 0.0 else 0.0
    rsngr = max(0.0, f(s.rtwt * f(s.ranc - s.rcnc)))
    rsngl = max(0.0, f(s.lfwt * f(s.lanc - s.lcnc)))
    rsngs = max(0.0, f(s.stwt * f(s.sanc - s.scnc)))
    s.rsn = f(f(f(s.rsn + rsngr) + rsngl) + rsngs)
    s.rootn = f(s.rootn - rsngr)
    s.leafn = f(s.leafn - rsngl)
    s.stemn = f(s.stemn - rsngs)
    if s.rtwt > 0.0:
        s.ranc = f(s.rootn / s.rtwt)
    if s.lfwt > 0:
        s.lanc = f(s.leafn / s.lfwt)
    if s.stwt > 0.0:
        s.sanc = f(s.stemn / s.stwt)
    if s.vwad > 0.0:
        s.vanc = f(s.vnad / s.vwad)
    s.lanc = max(0.0, s.lanc)
    if f(s.lfwt + s.stwt) > 0.0:
        leaf = max(0.0, s.lfwt)
        stem = max(0.0, s.stwt)
        s.vcnc = f(f(f(s.lcnc * leaf) + f(s.scnc * stem)) / f(leaf + stem))
        s.vmnc = f(f(f(s.lmnc * leaf) + f(s.smnc * stem)) / f(leaf + stem))

    tops = f(f(f(f(s.lfwt + s.stwt) + s.grwt) + s.rswt) + s.deadwt)
    s.cananc = 0.0
    s.sdnc = 0.0
    s.grainanc = 0.0
    if tops > 0.0:
        s.cananc = f(f(f(f(f(s.leafn + s.stemn) + s.grainn) + s.rsn) + s.deadn) / tops)
    if s.seedrs > 0.0:
        s.sdnc = f(s.seedn / f(s.seedrs + s.sdcoat))
    if s.grwt > 0:
        s.grainanc = f(s.grainn / s.grwt)

    s.lcnf = 0.0
    s.scnf = 0.0
    s.rcnf = 0.0
    if s.lcnc > 0.0:
        s.lcnf = f(s.lanc / s.lcnc)
    if s.lcnf > f(1.0001) or s.lcnf < 0.0:
        s.lcnf = max(0.0, min(1.0, s.lcnf))
    if s.scnc > 0.0 and s.stwt > f(1e-10):
        s.scnf = f(s.sanc / s.scnc)
    if s.rcnc > 0.0 and s.rtwt > 0.0:
        s.rcnf = f(s.ranc / s.rcnc)


def _harvest(s: State) -> None:
    """Decide whether the crop is harvested, or has failed, today."""
    ihari = s.ihari
    # Automatic harvest: is the soil dry enough to get on the field?
    if ihari == "A" and s.istage == 6 and s.yeardoy >= s.hfirst and s.swpltl <= s.sw[1] <= s.swplth:
        s.yearharf = s.yeardoy

    # Failures
    if s.dap >= 90 and s.istage == 8:
        s.cflfail = "Y"  # No germination within 90 days of sowing
    if ihari != "A" and s.dapm >= 90:
        s.cflfail = "Y"  # 90 days after physiological maturity
    if ihari != "A" and 4 <= s.istage < 7 and s.tt20 != -99.0 and s.tt20 <= 0.0:
        s.cflfail = "Y"  # The 20-day mean of thermal time is zero.

    given = s.yearharf > -99
    if (
        s.cflfail == "Y"
        or (ihari == "R" and given and s.yearharf == s.yeardoy)
        or (ihari == "D" and given and s.yearharf == s.dap)
        or (ihari == "G" and given and s.yearharf <= s.xstage)
        or (ihari == "A" and given and s.yearharf == s.yeardoy)
        or (ihari == "M" and 6.0 <= s.xstage < 7.0)
        or (s.yearharf <= -99 and f(6.9) <= s.xstage < 7.0)
    ):
        if s.cflfail == "Y":
            s.stgdoy[10] = s.yeardoy
            for stage in (9, 8, 5, 4, 3, 2, 1):
                if s.stgdoy[stage] == NOT_REACHED:
                    s.stgdoy[stage] = -99
            s.wfpav[6] = s.wfpav[s.istage]
            s.nfpav[6] = s.nfpav[s.istage]
        if s.stgdoy[10] == NOT_REACHED:
            s.stgdoy[10] = -99
        s.stgdoy[6] = s.yeardoy
        s.stgdoy[11] = s.yeardoy
        s.cwadstg[6] = s.cwad
        s.laistg[6] = s.lai
        s.lnumstg[6] = s.lnumsd
        s.cnadstg[6] = s.cnad

        # The harvested fractions come from the management module.
        s.hpc = f(s.harvfrac[1] * 100.0)
        s.hbpc = f(s.harvfrac[2] * 100.0)

        # Overall PAR use efficiency, on intercepted radiation
        s.pariuem = -99.0
        if s.paradcum > 0.0 and s.paradicum > 0.0:
            s.pariuem = f(f(s.cwad / s.paradicum) / 10.0)

        # Reset crop stage
        s.istage = 7
        s.xstage = 7.0

    waiting = ihari == "R" and s.yrharf > -99 and s.yeardoy < s.yearharf
    if waiting and f(6.9) < s.xstage < 7.0 and s.yrharff != "Y":
        s.yrharff = "Y"  # Waiting for harvest

    # After harvest residues
    if s.stgdoy[11] == s.yeardoy:
        left_product = f(1.0 - f(s.hpc / 100.0))
        left_byproduct = f(1.0 - f(s.hbpc / 100.0))
        # Surface
        s.reswalg[0] = f(f(s.vwad * left_byproduct) + f(s.gwad * left_product))
        above_n = f(f(s.leafn + s.stemn) + s.deadn)
        s.resnalg[0] = f(
            f(f(f(above_n * s.pltpop) * 10.0) * left_byproduct) + f(s.gnad * left_product)
        )
        s.rescalg[0] = f(s.reswalg[0] * f(0.4))
        s.reslgalg[0] = f(
            f(
                f(
                    f(f(f(s.llwad * s.lligp) / 100.0) * left_byproduct)
                    + f(f(f(s.lshwad * s.sligp) / 100.0) * left_byproduct)
                )
                + f(f(f(s.stwad * s.sligp) / 100.0) * left_byproduct)
            )
            + f(f(f(s.gwad * s.gligp) / 100.0) * left_product)
        )
        # Keep the two factors separate as in CER_Integrate. A change in
        # harvest litter can shift layer thickness in subsequent seasons.
        for layer in range(1, s.nlayr + 1):
            roots = f(f(s.rtwtl[layer] * s.pltpop) * 10.0)
            s.reswalg[layer] = roots
            s.resnalg[layer] = f(roots * s.ranc)
            s.rescalg[layer] = f(roots * f(0.4))
            s.reslgalg[layer] = f(f(roots * s.rligp) / 100.0)
        for layer in range(s.nlayr + 1):
            s.reswal[layer] = f(s.reswal[layer] + s.reswalg[layer])
            s.resnal[layer] = f(s.resnal[layer] + s.resnalg[layer])
            s.rescal[layer] = f(s.rescal[layer] + s.rescalg[layer])
            s.reslgal[layer] = f(s.reslgal[layer] + s.reslgalg[layer])


def _weather_summary(s: State) -> None:
    """Accumulate the weather of the season."""
    s.cumtt = f(s.cumtt + s.tt)
    s.tmaxx = max(s.tmaxx, s.tmax)
    s.tminn = min(s.tminn, s.tmin)
    s.co2max = max(s.co2max, s.co2)
    s.rainc = f(s.rainc + s.rain)
    if s.adat < 0:
        s.rainca = f(s.rainca + s.rain)
    s.sradc = f(s.sradc + s.srad)
    if 5.0 <= s.xstage < 6.0:
        s.gftsum = f(s.gftsum + s.tmean)
        s.gfdsum += 1
        s.gftmean = f(s.gftsum / s.gfdsum)
    if f(5.7) <= s.xstage < 6.0:
        s.gmtsum = f(s.gmtsum + s.tmean)
        s.gmdsum += 1
        s.gmtmean = f(s.gmtsum / s.gmdsum)
    if 8.0 <= s.xstage < 10.0:
        s.getsum = f(s.getsum + s.tmean)
        s.gedsum += 1
        s.getmean = f(s.getsum / s.gedsum)
    # Highest monthly mean of tmax and lowest monthly mean of tmin
    if from_yrdoy(s.yeardoy).day > 1:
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


def _soil_water_summary(s: State) -> None:
    """Water in the profile and in the root zone, and the ratio of supply to demand."""
    blayer = 0.0
    s.h2oa = 0.0
    if s.iswwat == "Y":
        for layer in range(1, s.nlayr + 1):
            thickness = s.dlayr[layer]
            blayer = f(blayer + s.dlayr[layer])
            if 0.0 < s.rtdep < blayer:
                thickness = f(s.rtdep - f(blayer - s.dlayr[layer]))
                if thickness <= 0.0:
                    break
            s.h2oa = f(s.h2oa + f(10.0 * max(0.0, f(f(s.sw[layer] - s.ll[layer]) * thickness))))
        s.wavr = f(s.h2oa / s.eop) if s.eop > 0.0 else f(99.9)

    s.h2oprofile = 0.0
    s.h2orootzone = 0.0
    s.ah2oprofile = 0.0
    s.ah2orootzone = 0.0
    for layer in range(1, s.nlayr + 1):
        s.ah2oprofile = f(
            s.ah2oprofile + f(f(f(s.sw[layer] - s.ll[layer]) * s.dlayr[layer]) * 10.0)
        )
        s.h2oprofile = f(s.h2oprofile + f(f(s.sw[layer] * s.dlayr[layer]) * 10.0))
        if s.rlv[layer] > 0.0:
            s.ah2orootzone = f(
                s.ah2orootzone + f(f(f(s.sw[layer] - s.ll[layer]) * s.dlayr[layer]) * 10.0)
            )
            s.h2orootzone = f(s.h2orootzone + f(f(s.sw[layer] * s.dlayr[layer]) * 10.0))
