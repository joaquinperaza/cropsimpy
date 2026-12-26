"""What CSCRP keeps from one run of a session to the next.

The variables of the CROPSIM wheat and barley module are kept by the Fortran module
(``CRP_First_Trans_m``) for the whole session. At the start of a run ``CRP_SeasInit`` calls
``CRP_VarInit``, which clears a list of them (``clear_CRP_First_Trans_m``), and reads the
coefficients. The others keep the value they had at the end of the run before, and the crop of
a run after the first starts with them, whether that crop was wheat or barley and whatever
other model ran in between.

The visible case is the potential area of the leaves, ``LAPOTX``: the initialization sets
that of the first leaf only, and ``CRP_Growth`` sets each day that of the leaf after the
youngest one. When more than one leaf appears in a day (warm days after a late emergence) a
leaf is skipped: its potential area is the one that the crop of the run before left there, or
zero in the first run of a session, in which that leaf and those after it do not grow.

`SAVED` lists the variables of the state that no part of the initialization sets;
`carry_over` copies them from the crop of the run before. The list was made from the Fortran:
the variables declared in ``CRP_First_Trans_m``, less those that ``clear_CRP_First_Trans_m``,
``CRP_VarInit``, ``CRP_RunInit`` and ``CRP_SeasInit`` assign, read or pass to a routine.

Fortran source: ``Plant/CROPSIM/CRP_First_Trans_m.for``, ``CRP_VarInit.for``,
``CRP_RunInit.for``, ``CRP_SeasInit.for`` and ``CRP_Growth.for``.
"""

import copy

from .init import dates_from_pdate

SAVED = tuple(
    """
    adapfr adayefr aedapfr ah2oprofile ah2orootzone avgsw baselayer carbobegia carbolsd
    carbopm carbotmp carbotmpi carbotmpm carbotmpr cflhar chrswad co2air co2cav co2fpi
    co2int cumdep cumsw cwadgs dapwrite das daylcav daylprev dfnext didoy dlayrtmp dmp_ep dmp_et
    dmp_irr dmp_napp dmp_nupt dmp_rain dom drdap drf1
    drf2 drf3 drstage dtry duphase dupnext dwrph earlyn earlyw eppc etpc fac flnaitken fnh4
    fno3 fsoilh2o gdapfr gfdapfr gnam gnogm gnopas gnopm gnowtm grainndemlsr grochfr grogra
    grp_ep grp_et grp_irr grp_napp grp_nupt grp_rain
    grogrrs grolfp grolfrs grolfrt grolfrtn grols grolsp grorsprm grostp grostpstore gwta
    h2oa h2oprofile h2orootzone hadoy hafr hanum hardilos hawad hayear hnc hnumad hnumpm
    hnpcmchar hwad hwud hwumchar isoilh2o iswnitearly iswwatearly lageg laia lapd laph lapotxchange lapstmp
    lawl leafnexcess lfendfr lfgsdu lfwta lfwtae llifeg lncgl lncgu lncpl lncpu lncsen
    lncsenf lnctl lnctu lnph lnumneed lrtip lshaw lwph mdapfr nfgcav nfrg npooll npoolr
    npools nuleft nusefac pariprev pariued parmjiadj paruec parurfr pd3aitken pd3new pdfs
    plag plaglf plagtp plagttemp plasn plast1 plast2 plastmp plastmp2 plasw plyeardoyprev
    psdapfr rb rfac rldf rm rnh4u rno3u rootnexcess rstagetmp rswta rswtae rswttmp rtdeptmp
    rtwtul seednuse seednuse2 seedrsavr senfr senngs sennrs senrs senstfr sentoplittera
    sgedapfr sndem snh4 snh4profile sno3 soilnf soilni spanpos spnumh srad20 srad20s ssdapfr
    ssdayfr ssenf staiss stemnexcess stgefr stress stress20 stress20gs stress20n stress20ns
    stress20s stress20w stress20ws stressn strswad stvwtg stwta stwtae swfr swfrprev swp
    swph swprtip swpsd tfdf tfdnext tfgem tfgf tfgn tfh tflaw tflflife tfv tildap tilifac
    tilsw tilwt tilwtgs tilwtr timeneed tlag tlagp tmean20 tmean20p tmean20s tmeancav
    tmeansurf tnumiff tnumpm tomin trldf trlv trwu tsdep tt20s ttlflife ttout tvr2 tvr3 tvr4
    tvr5 vdlos vfnext vnpcmchar vpd wavr wfgcav wfge wflaw wfnu wfrg wuprd xdep xdepl xmin yeardoy
    """.split()  # noqa: SIM905
)


# CRP_SeasInit reads these with PLANT = A or F only.
AUTOMATIC_ONLY = (
    "pwdinf", "pwdinl", "swpltl", "swplth", "swpltd", "ptx", "pttn", "hfirst", "hlast"
)  # fmt: skip


def carry_over(old, new, season: bool = False) -> None:
    """Give the state of a new run what CSCRP keeps from the run before.

    ``season`` is a season of a seasonal run after the first, which no ``RUNINIT`` precedes:
    the start of the simulation is then that of the first season, and the flag of the end of
    a season (``SEASENDOUT``) the one that the season before left.
    """
    missing = object()
    for name in SAVED:
        value = getattr(old, name, missing)
        if value is not missing:
            setattr(new, name, copy.deepcopy(value) if isinstance(value, list) else value)
    # CRP_RunInit takes the frequency of the outputs in the first run of the session with CSCRP.
    new.fropadj = old.fropadj
    # CRP_SeasInit sets LAPOTX(1), the first leaf of the new cultivar, and no other.
    new.lapotx[2:] = old.lapotx[2:]
    # ... and the thresholds of a stage only when the crop has it: the end of the senescence of
    # the leaves (LSPHE, 10 and over is after the last stage) and the secondary stages.
    if new.lsphe > 0.0 and not 1 <= int(new.lsphe) <= new.mstg:
        new.lsphedu = old.lsphedu
    for number in range(1, new.ssnum + 1):
        if not 1 <= int(new.sstg[number]) <= new.mstg:
            new.ssth[number] = old.ssth[number]
    # The measured days of the secondary stages are those of the last FileA that was read.
    new.ssdapm = list(old.ssdapm)
    if new.iplti in ("A", "F"):
        # ... and reads PDATE and EDATE only for a planting on the reported date.
        new.pdate, new.edatmx = old.pdate, old.edatmx
        dates_from_pdate(new)
    else:
        # ... and the window and the limits of the automatic planting, which the automatic
        # harvest also uses, only for an automatic planting.
        for name in AUTOMATIC_ONLY:
            setattr(new, name, getattr(old, name))
    if season:
        new.yearsim = old.yearsim
        # ... and the end of a season has been written already (SEASENDOUT, see
        # `Cscrp.writes_season_end`)
        new.seasendout = old.seasendout
