"""State of the CERES wheat and barley model.

The Fortran module keeps some 600 saved variables that its routines share: coefficients,
state variables, today's rates and work variables alike. `State` is that module. The
attribute names are the Fortran names in lowercase, and arrays keep their Fortran indices
(a Fortran array declared ``X(20)`` is a list of 21 values whose index 0 is not used).

Fortran source: ``Plant/CERES-Wheat_Barley/CER_First_Trans_m.for`` (declarations and
``clear_CER_First_Trans_m``) and ``CER_Init_VarInit.for``.
"""

from typing import TYPE_CHECKING, Any

NL = 20  # Maximum number of soil layers
LNUMX = 100  # Maximum number of leaves
NOT_REACHED = 9999999  # Placeholder date of a stage that has not been reached.

_REALS = """
    ah2oprofile ah2oprofilei ah2orootzone ah2orootzonei amtnit andem astage astagend avgsw awnai
    awns canht canhtg canhts cananc carbo carboa carboac carboapm carboasd carboat carboc carbor
    chfr chstg chwad chwt cnaa cnad co2 co2max co2sum co2sum0 cumdep cumdu cumgeu cumsw cumtt
    cumtu cumvd cwaa cwad daylsum daylsum0 daylt dayltp daysum deadn deadwt depmax df dleafn dnad
    drootn drstage dstemn dstovn dtopn du dwad eo eop ep epsum epsum0 et etsum etsum0 ewad fln
    flnmodel g1cwt g2 g2kwt g3 gestage getmean getsum geu gftsum gligp gmtsum gnad gplasenf
    grainanc grainn grainng grainngl grainngr grainngs grainngv grnmn grnmx grns grnum grnumad
    grogr grogradj grogrp grogrpa grogrst grolf grolfp grolfrs grors grorsgr grorsp grorspm
    grorssd grost grostp grwt gwad gwgd gwud h2oa h2oprofile h2oprofilei h2orootzone
    h2orootzonei hardays hardi hardilos hbpc hdur hiad hind hpc kcan kep lafr lafst lafv lai laix
    lalossf lanc law lawcf lawfrmn laws laxs lcnc lcncsen lcnf leafn lffr lfwt lif1 lif2 lligp
    llnad llosn llosw llwad lmnc lnpca lnumsd lnumts lrets lsene lsens lsennf lshai lshaws lshfr
    lshwad lt50h lt50s lwlos ncrg ndemsoil nfgc nfgc0 nfgl nfgu nfp nfpc nfpc0 nfpl nfpu nfrg
    nfsf nfsu nftl nftu nh4mn no3mn ntupf nuad nuag nuf nupc nupd nupr nuselim p1d p1dt p1v p4sge
    parad paradcum paradfac paradicum pari pariuem parued parur paruv pcarb pd2adj pegd pemrg
    pgerm phint phints pla plas plasc plass plast pltloss pltpop pltpopp ppend ppfpe ptf ptfss
    ptfx pttn ptx rain rainc rainca rainsum rainsum0 ranc rcnc rcnf rdgs1 rdgs2 rdgth respac
    respc rldgr rligp rlwr rmnc rnad rootn rresp rsca rscd rsclx rsen rsfr rsn rsnad rsnuseg
    rsnuser rsnuset rspcs rspcx rstage rstagep rsuse rswaa rswad rswadpm rswt rswtpm rtdep rtdepg
    rtnh4 rtno3 rtresp rtsw rtwt rtwtg rtwtgrs rtwtgs rtwts rwad rwumx rwupm said sanc saws scnc
    scnf sdafr sdcoat sdepth sdnad sdnap sdnc sdwad seedn seedni seednr seednt seedrs seedrsav seedrsi
    sencas sencs senla senlalitter senlaretained senlfg senlfgrs senlgas senlgs sennas sennlfg
    sennlfgrs senns sennstg sennstgrs senrs senrsc senstg senwas senws shrtd sla slaout sligp slpf smnc
    snad snh4profile snh4profilei snh4rootzone snh4rootzonei sno3profile sno3profilei
    sno3rootzone sno3rootzonei snow srad srad20 sradc sradsum sradsum0 ssen ssenf ssstg sstage
    stday stemn stfrstg stlsrwad stress20 stress20a stwad stwt swpltd swplth swpltl tday tfgem
    tfgf tfgn tfh tfout tfv ti1lf tifac tilde tildf tilds tilpe tilsw tilwt tkill tklf tmax
    tmaxsum tmaxsump tmaxsump0 tmaxx tmean tmean20 tmean20p tmeannum tmeans tmin tminn tminsum
    tminsump tminsump0 tnad tndem tnight tnum tnumad tnumafac tnumd tnumg tnumiff tnumloss trlv
    trnu trwup tsdep tt ttgem ttmax twad vanc vcnc vdlost veff vmnc vnad vrnstage vwad wavr
    wfge wfgc wfgc0 wfgeu wfgu wfpc wfpc0 wfpgf wfpu wfrg wfrgu wfsu wftl wftu xnfs xstagefs
    xstagep zstage zstagep
""".split()

_INTEGERS = """
    adat10 ccountv ch2olim dae dap dapm das gedsum gfdsum gmdsum hfirst icsdur icsdur0 istagep
    l1 lcnum llife nfert nlayr nlimit pwdinf pwdinl tlimit tnumout ttnum yeardoy yearharf
    yearpltcsm yearsim yrharf plyear plyearread
""".split()

# Values that are neither zero nor blank when the season starts.
_INITIAL: dict[str, Any] = {
    "istage": 7,  # Pre-planting
    "xstage": 7.0,
    "yearplt": NOT_REACHED,
    "yearpltp": NOT_REACHED,
    "adat": -99,
    "adatend": -99,
    "drdat": -99,
    "iedat": -99,
    "jdat": -99,
    "lldat": -99,
    "tsdat": -99,
    "rtslxdate": -99,
    "cflfail": "n",
    "cflinit": "n",
    "rnmode": "C",  # Run mode of the session (CONTROL % RNMODE)
    "yrharff": " ",
    "crop": "  ",
    "iplti": " ",
    "ihari": " ",
    "iferi": " ",
    "iswwat": "N",
    "iswnit": "N",
    "chrswad": -99.0,
    "chrswt": -99.0,
    "llrswad": -99.0,
    "llrswt": -99.0,
    "lshrswad": -99.0,
    "lshrswt": -99.0,
    "strswad": -99.0,
    "strswt": -99.0,
    "co2fp": 1.0,
    "gftmean": -99.0,
    "gmtmean": -99.0,
    "lagstage": -99.0,
    "gplasens": -99.0,
    "lnumsg": 1,
    "lnumx": LNUMX,
    "nfg": 1.0,
    "nft": 1.0,
    "parip": -99.0,
    "rsfp": 1.0,
    "srad20a": -99.0,
    "tmean20a": -99.0,
    "tfg": 1.0,
    "tfp": 1.0,
    "tmaxm": -99.0,
    "tminm": 999.0,
    "tt20": -99.0,
    "vf": 1.0,
    "wfg": 1.0,
    "wfp": 1.0,
    "wft": 1.0,
    "wupr": 1.0,
    "laswitch": -99.0,
    "lnswitch": -99.0,
    # The run, as CER_Init reads it from the experiment, for the outputs of CER_Output
    "excode": "",  # Experiment code and crop (EXPER), e.g. "KSAS8101WH"
    "ename": "",  # Experiment description (ENAME)
    "tname": "",  # Treatment name (TNAME)
    "runname": "",  # Title of the simulation controls (SNAME)
    "varno": "",  # Cultivar identifier (INGENO)
    "vrname": "",  # Cultivar name (CNAME)
    "emdatm": -99,  # Emergence date reported in the experiment (EDATE)
    "tn": 1,  # Treatment number
    "rn": 0,  # Replicate number: 0 in DSSAT-CSM runs
    "sn": 1,  # Sequence number: the rotation column (R) of the treatment
    "on": 1,  # Option number
    "cn": 1,  # Crop component number
    "rep": 1,  # Replicate
    "runi": 1,  # Run within the run
}

# Arrays: name -> (last Fortran index, initial value).
_ARRAYS: dict[str, tuple[int, float]] = {
    **{
        name: (NL, 0.0)
        for name in """
            st sw ll dul sat bd shf dlayr rlv no3left nh4left uno3alg unh4alg uh2o rno3u rnh4u
            sno3 snh4 fac rldf rtwtl rtwtgl rtwtsl rtnsl rtwtal swp senwl sencl senlgl sennl
            senwal sencal senlgal sennal senwalg sencalg sennalg senlgalg reswal resnal rescal
            reslgal reswalg resnalg rescalg reslgalg latfr tmeand sradd stress ttd cwadstg laistg
            lnumstg cnadstg
        """.split()
    },
    **{
        name: (LNUMX, 0.0)
        for name in """
            lap laps latl tnuml aflf aflfsum wflf wflfnum wflfsum nflf nflfsum tflf tflfsum
        """.split()
    },
    "lapot": (LNUMX, -99.0),
    **{
        name: (9, 0.0)
        for name in """
            daysc tmaxav tminav sradav daylav co2av raincp etc epc lcncs scncs rcncs lmncs smncs
            rmncs
        """.split()
    },
    **{name: (9, 1.0) for name in "nfpav nfgav wfpav wfgav".split()},
    **{name: (10, 0.0) for name in "ptfs ptfa stfr plasf gpla co2rf co2f chtpc clapc".split()},
    "pd": (10, -99.0),
    "pth": (10, 0.0),
    **{name: (3, 0.0) for name in "pd2 pd4".split()},
    **{name: (3, -99.0) for name in "pd2fr pd4fr".split()},
    **{name: (5, -99.0) for name in "phintf phintl".split()},
    **{name: (4, 0.0) for name in "trdv1 trdv2 trgem trlfg trphs trvrn trlth trgfw trgfn".split()},
    **{name: (2, 0.0) for name in "plag plagt plagtp harvfrac".split()},
    **{name: (200, 0.0) for name in "anfer".split()},
}


class State:
    """All the variables of the model: coefficients, state, rates and work variables."""

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...

    def __init__(self) -> None:
        for name in _REALS:
            setattr(self, name, 0.0)
        for name in _INTEGERS:
            setattr(self, name, 0)
        for name, value in _INITIAL.items():
            setattr(self, name, value)
        for name, (last, value) in _ARRAYS.items():
            setattr(self, name, [value] * (last + 1))
        self.stgdoy: list[int] = [NOT_REACHED] * 21
        self.fday: list[int] = [0] * 201
        self.stname: list[str] = [" " * 10] * 21  # Names of the growth stages (STNAME)
