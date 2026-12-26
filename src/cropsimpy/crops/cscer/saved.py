"""What CSCER keeps from one run of a session to the next.

The variables of the CERES wheat and barley module are kept by the Fortran module
(``CER_First_Trans_m``) for the whole session. At the start of a run ``CER_Init`` sets those
of the run: it calls ``CER_Init_VarInit``, which clears a list of them
(``clear_CER_First_Trans_m``), and reads the coefficients. The others keep the value they had
at the end of the run before, and the crop of a run after the first starts with them: for
example the cold hardening (``HARDAYS``) and its loss (``HARDILOS``), which change the
killing temperature of the first days, and the share of the assimilates for the tops that its
first days print (``PTFSS``). `SAVED` lists the variables of `State` that no part of the
initialization sets; `carry_over` copies them from the crop of the run before.

The list was made from the Fortran: the variables declared in ``CER_First_Trans_m``, less those
that ``clear_CER_First_Trans_m``, ``CER_Init_VarInit`` and ``CER_Init`` assign, and less
``YEARDOY``, which ``CSCER`` sets before it calls ``CER_Init``.

Fortran source: ``Plant/CERES-Wheat_Barley/CER_First_Trans_m.for``, ``CER_Init_VarInit.for``,
``CER_Init.for`` and ``CSCERES_Interface.for``. The interface keeps SENC, SENN and SENLIG with
SAVE: the carbon, the nitrogen and the lignin that the crop sheds in a day (the arguments
SENCALG, SENNALG and SENLGALG of CSCER), which no initialization clears. CSCER computes them from
planting on, and the interface gives them to the soil every day: a crop that is never planted
sheds again every day what the crop before it shed on its last day. CER_Growth clears the surface
lignin in a separate local array.
"""

import copy

from cropsimpy.crops.cscer.init import harvest_date
from cropsimpy.crops.cscer.state import NOT_REACHED, State

SAVED = tuple(
    """
    ah2oprofile ah2oprofilei ah2orootzone ah2orootzonei andem avgsw cananc carbo carboa
    carboac carboapm carboasd carboat carbor chwad cnad co2av co2max cumdep cumsw cwad dae
    dap das daylav daysum dnad drstage dstovn dtopn dwad epc etc ewad fac fln flnmodel geu
    gnad grainng grainngv grogrp grogrpa grogrst grolfp grolfrs grorsp grorssd grostp gwad
    gwgd h2oa h2oprofile h2oprofilei h2orootzone h2orootzonei hardays hardilos l1 law
    lcncsen lcnum lffr lif1 lif2 llnad llwad lmnc lnumts lnumx lsennf lshai lshwad ndemsoil
    nfrg nuad nuag nuf nuselim parad pariuem pcarb pd2adj plag plagtp plas plasc plass
    pltloss pltpop ptfss raincp respac rldf rnad rnh4u rno3u rsfr rsnad rswaa rswad rswadpm
    rtnsl rtresp rtsw rtwtal rtwtg rtwtgl rtwtgrs rtwtgs rtwtsl rwad sdnad sdwad seedn
    seedrs seedrsav sencalg sencas senlgas senlgalg sennalg sennas senwalg senwas shrtd sla slaout smnc snad snh4
    snh4profile snh4profilei snh4rootzone snh4rootzonei sno3 sno3profile sno3profilei
    sno3rootzone sno3rootzonei srad20 sradav ssenf sstage stfrstg stlsrwad stress20
    stress20a stwad swp tday tfgem tfgf tfgn tfh tfout tfv tilsw tilwt tmaxav tmaxsum tmaxx
    tmean tmean20 tmean20p tmeans tminav tminn tminsum tnad tndem tnight tnumad tnumafac
    tnumd tnumg tnumiff tnuml tnumloss trlv trnu tsdep ttgem ttmax twad vdlost wavr wfge
    wfrg xstagep yrharff
    """.split()  # noqa: SIM905
)


# CER_Init reads these with PLANT = A or F only, and these with any other option.
AUTOMATIC_ONLY = ("pwdinf", "pwdinl", "swpltl", "swplth", "swpltd", "ptx", "pttn", "hfirst")
GIVEN_DATE_ONLY = ("plyear", "plyearread", "emdatm")


# What CSCER gets as arguments from its interface, and not from its module, and `State` keeps
# from the start of the run; and the crop (CROP), which the interface sets in the module every
# day: the light intensity factors are of barley only.
ARGUMENTS = tuple(
    """
    crop iswwat iswnit rnmode nlayr dlayr depmax ll dul sat bd shf slpf harvfrac
    """.split()  # noqa: SIM905
)


def carry_over(old: State, new: State, season: bool = False) -> State:
    """Give the state of a new run what CSCER keeps from the run before, and return it.

    Usually the variables of `SAVED`, and, for a season of a seasonal run after the first
    (``season``), when no ``RUNINIT`` comes before the initialization, the start of the
    simulation too: ``CER_Init`` sets it in ``RUNINIT`` only, so that the days after the start
    (``DAS``) of the later seasons count from the start of the first. But ``CER_Init`` returns
    at once, without initializing
    anything, while its flag of initialization (``CFLINIT``) is set: it sets it at the end of
    an initialization, and ``CER_Growth`` clears it on the first day the crop model is called,
    which is the planting day. A season that ends before planting (the weather of the season
    runs out on its first day, say) leaves it set, and the season or the run after it starts
    with the whole state of the crop before, its inputs too (the fertilizer that CSCER reads,
    the cultivar), but for the dates of its stages and the root water uptake of the species.
    The returned state is then a copy of ``old``, with what CSCER takes as arguments every
    day (`ARGUMENTS`), the soil and the switches of the balances among them, from the new run:
    a barley after a wheat that was never sown grows as a barley with the coefficients of the
    wheat.
    """
    if old.cflinit == "Y":
        state = copy.deepcopy(old)
        state.stgdoy = [NOT_REACHED] * len(state.stgdoy)  # STGDOY = 9999999
        state.rwumx = new.rwumx  # RWUMX = RWUMXI
        for name in ARGUMENTS:
            value = getattr(new, name)
            setattr(state, name, list(value) if isinstance(value, list) else value)
        return state
    # CER_Init reads the change of the leaf area with the position (SLACF) when it has none: the
    # one of the first species file of the session is that of all its crops.
    new.lawcf = old.lawcf
    for name in SAVED:
        value = getattr(old, name)
        setattr(new, name, list(value) if isinstance(value, list) else value)
    # What CER_Init reads for one planting option only is that of the crop before with the
    # other: the planting and emergence dates with an automatic planting, and the window
    # and the limits of the automatic planting, which the automatic harvest also uses, with a
    # planting on a given date.
    for name in AUTOMATIC_ONLY if new.iplti not in ("A", "F") else GIVEN_DATE_ONLY:
        setattr(new, name, getattr(old, name))
    if new.iplti in ("A", "F"):
        new.yearharf = harvest_date(new)
    if season:
        new.yearsim = old.yearsim  # YEARSIM = YEARDOY, in RUNINIT only
    return new
