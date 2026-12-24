"""Seasonal variables of CERES-Rice.

Fortran sources: Plant/CERES-Rice/RICE.for, RI_Phenol.for, RI_Grosub.for,
RI_Tillsub.for, RI_Rootgr.for, RI_Nuptak.for, RI_Nfacto.for and RI_Calcshk.for.
Arrays keep their Fortran subscripts.
"""

from dataclasses import dataclass
from dataclasses import field as array
from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as r
from cropsimpy.soil.floodn import FloodN

if TYPE_CHECKING:
    from cropsimpy.crops.plantp import PCeres


def _layers() -> list[float]:
    """The surface (index 0) and up to NL soil layers."""
    return [0.0] * (NL + 1)


@dataclass
class State:
    """Values shared by the planting, phenology, growth and transplant routines."""

    yrsim: int
    yrplt: int
    yrsow: int
    yrnurse: int
    iswwat: str
    iswnit: str
    plme: str
    plants: float
    pltpop: float
    rowspc: float
    sdepth: float
    sdwtpl: float
    tage: float
    atemp: float
    plph: float

    # RI_IPPHEN, RI_IPGROSUB and RI_IPCROP
    p1: float
    p2r: float
    p5: float
    p2o: float
    g1: float
    g2: float
    g3: float
    phint: float
    thot: float
    tcldp: float
    tcldf: float
    foz1: float
    sfoz1: float
    obase: float
    modelver: int
    shockfac: float
    co2x: list[float]
    co2y: list[float]
    rwuep1: float
    pormin: float
    rwumx: float
    rlwr: float

    # RI_PHENOL, SEASINIT
    stgdoy: list[int] = array(default_factory=lambda: [0] + [9999999] * 20)
    stname: list[str] = array(
        default_factory=lambda: (
            [""]
            + [
                name.ljust(10)
                for name in (
                    "End Juveni",
                    "Pan Init",
                    "Heading",
                    "Beg Gr Fil",
                    "End Mn Fil",
                    "Maturity",
                    "Sowing",
                    "Germinate",
                    "Emergence",
                    "Prgerm Sow",
                    "Transplant",
                    "End Ti Fil",
                    "",
                    "Start Sim",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "Harvest",
                )
            ]
        )
    )
    mdate: int = -99
    itrans: int = 0
    istage: int = 7
    field: bool = False
    tf_gro: bool = False
    presow: bool = True
    ltrans: bool = False
    new_phase: bool = False
    ndat: int = 0
    ndas: int = 0
    l0: int = 1
    p1t: float = 0.0
    p8: float = 0.0
    p9: float = 0.0
    tbase: float = 9.0
    xstage: float = r(0.1)
    cumdtt: float = 0.0
    sumdtt: float = 0.0
    dtt: float = 0.0
    cdtt_tp: float = 0.0
    sdtt_tp: float = 0.0
    xst_tp: float = 0.0
    rtdep: float = 0.0
    harvmat: float = 0.0

    # RI_Stress and PhaseInit. Stress indices run from stage 1 to stage 6.
    si1: list[float] = array(default_factory=lambda: [0.0] * 7)
    si2: list[float] = array(default_factory=lambda: [0.0] * 7)
    si3: list[float] = array(default_factory=lambda: [0.0] * 7)
    si4: list[float] = array(default_factory=lambda: [0.0] * 7)
    icsdur: int = 0
    idur1: int = 0
    cnsd1: float = 0.0
    cnsd2: float = 0.0
    csd1: float = 0.0
    csd2: float = 0.0
    cumtmp: float = 0.0
    laix: float = 0.0
    swfac: float = 1.0
    turfac: float = 1.0
    phefac: float = 1.0
    seedfrac: float = 0.0
    vegfrac: float = 0.0
    tnsoil: float = 0.0
    sind: float = 0.0
    pi_tf: bool = False
    ratein: float = 0.0
    cumheat: float = 0.0
    strcold: float = 0.0
    strheat: float = 0.0
    p3: float = 0.0
    p4: float = 0.0
    sumdtt_2: float = 0.0
    sumdtt_3: float = 0.0
    sumdtt_4: float = 0.0
    isdate: int = 0  # Set only at heading. A failed first planting retains zero.
    yremrg: int = 0  # The emergence date of RI_OPHARV, set where it reads the measurements
    fertile: float = 0.0
    wstres: float = 1.0
    stressw: float = 0.0
    emat: int = 0
    ism: int = 0
    tsgrwt: float = 0.0
    crop_status: int = 0

    def phase_init(self) -> None:
        """Reset stage counters on a transition (RI_Phenol.for, PhaseInit)."""
        self.cnsd1 = self.cnsd2 = self.csd1 = self.csd2 = self.cumtmp = 0.0
        self.icsdur = self.idur1 = 0
        self.new_phase = True

    # RI_GROSUB, PlantInit and TRNSPL_GROSUB
    first: bool = True
    npph: float = 0.0
    tplants: float = 0.0
    space: float = 0.0
    seedni: float = 0.0
    seedrv: float = 0.0
    grainn: float = 0.0
    rtwt: float = r(0.001)
    lfwt: float = r(0.001)
    mlfwt: float = r(0.001)
    tlfwt: float = 0.0
    stmwt: float = r(0.001)
    mstmwt: float = r(0.001)
    panwt: float = 0.0
    mpla: float = 0.5
    tpla: float = 0.5  # RI_Tillsub.for, SEASINIT
    lai: float = 0.0
    stovwt: float = r(0.002)
    biomas: float = r(0.002)
    cumph: float = r(0.514)
    trlos: float = 0.0
    rootn: float = 0.0
    stovn: float = 0.0
    tanc: float = 0.0
    tcnp: float = r(0.044)
    rcnp: float = r(0.01)
    tmnc: float = 0.0
    nfac: float = 1.0
    nstres: float = 1.0
    agefac: float = 1.0
    ndef3: float = 1.0

    # CALCSHK, SAVE variables
    shkinit: bool = False
    tshock: float = 1.0
    shock: float = 0.0
    shockd: float = 0.0
    shocklai: float = 0.0
    lyrdoy: int = 0
    carbo: float = 0.0

    # RICE, weather and soil state
    crop: str = "RI"
    iswdis: str = "N"
    pceres: "PCeres | None" = None
    iswpho: str = "N"
    iswpot: str = "N"
    slpf: float = 1.0
    harvfrac: list[float] = array(default_factory=lambda: [0.0, 1.0, 0.0])
    yrdoy: int = 0
    yrend: int = -99
    das: int = 0
    srad: float = 0.0
    tmax: float = 0.0
    tmin: float = 0.0
    co2: float = 0.0
    ozon7: float = -99.0
    nlayr: int = 0
    flood: float = 0.0
    floodn: FloodN = array(default_factory=FloodN)
    depmax: float = 0.0
    root_l1: int = 0
    dlayr: list[float] = array(default_factory=_layers)
    root_dlayr: list[float] = array(default_factory=_layers)
    ds: list[float] = array(default_factory=_layers)
    dul: list[float] = array(default_factory=_layers)
    ll: list[float] = array(default_factory=_layers)
    sat: list[float] = array(default_factory=_layers)
    shf: list[float] = array(default_factory=_layers)
    kg2ppm: list[float] = array(default_factory=_layers)
    sw: list[float] = array(default_factory=_layers)
    st: list[float] = array(default_factory=_layers)
    no3: list[float] = array(default_factory=_layers)
    nh4: list[float] = array(default_factory=_layers)
    rlv: list[float] = array(default_factory=_layers)
    rnloss: list[float] = array(default_factory=_layers)
    unh4: list[float] = array(default_factory=_layers)
    uno3: list[float] = array(default_factory=_layers)
    senesce_reswt: list[float] = array(default_factory=_layers)
    senesce_reslig: list[float] = array(default_factory=_layers)
    senesce_rese: list[float] = array(default_factory=_layers)
    senesce_resp: list[float] = array(default_factory=_layers)
    puptake: list[float] = array(default_factory=_layers)
    kuptake: list[float] = array(default_factory=_layers)
    fracrts: list[float] = array(default_factory=_layers)
    harvres_reswt: list[float] = array(default_factory=_layers)
    harvres_reslig: list[float] = array(default_factory=_layers)
    harvres_rese: list[float] = array(default_factory=_layers)
    harvres_resp: list[float] = array(default_factory=_layers)

    # RI_GROSUB, RI_NUPTAK and RI_TILLSUB. Some daily rates are used
    # again before the new rates are computed, as in the saved Fortran locals.
    leafno: int = 0
    itdur: int = 0
    tmfac1: list[float] = array(default_factory=lambda: [0.0] * 9)
    gsize: float = 1.0
    gpp: float = 1.0
    pla: float = 0.5
    tstmwt: float = r(0.001)
    ranc: float = r(0.022)
    pstres1: float = 1.0
    pstres2: float = 1.0
    kstres: float = 1.0
    fslfp: float = r(0.05)
    fslfk: float = r(0.05)
    grort: float = 0.0
    pdwi: float = 0.0
    pgrort: float = 0.0
    ptf: float = 0.0
    pliglf: float = 0.0
    pligrt: float = 0.0
    pligsd: float = 0.0
    pligsh: float = 0.0
    pligst: float = 0.0
    trnlos: float = 0.0
    cumnuptake: float = 0.0
    cumfnu: float = 0.0
    grnwt: float = 0.0
    maxlai: float = 0.0
    mplag: float = 0.0
    tplag: float = 0.0
    slan: float = 0.0
    snlfwt: float = 0.0
    paniwt: float = 0.0
    tgrnwt: float = 0.0
    mgrostm: float = 0.0
    tgrostm: float = 0.0
    tgrolf: float = 0.0
    mgrolf: float = 0.0
    senla: float = 0.0
    tgrogrn: float = 0.0
    tcarbo: float = 0.0
    dyield: float = 0.0
    stover: float = 0.0
    cannaa: float = 0.0
    canwaa: float = 0.0
    totnup: float = 0.0
    gnup: float = 0.0
    aptnup: float = 0.0
    xgnp: float = 0.0
    gpsm: float = 0.0
    nsinkt: float = 0.0
    wtlf: float = 0.0
    stmwto: float = 0.0
    rtwto: float = 0.0
    cumleafsenes: float = 0.0
    cumleafsenesy: float = 0.0
    cumlfnsenes: float = 0.0
    podwt: float = 0.0
    sdwt: float = 0.0
    xanc: float = 0.0
    mgpp: float = 0.0
    tgpp: float = 0.0
    rgfill: float = 0.0
    mfill: float = 0.0
    tfill: float = 0.0
    vanc: float = 0.0
    vmnc: float = 0.0
    swmin: float = 0.0
    reserve: float = 0.0
    gnp: float = 0.0
    skerwt: float = 0.0
    spike: float = 0.0
    unfill: float = 0.0
    rtr: float = 0.0
    temf: float = 0.0
    ti: float = 0.0
    xn: float = 0.0
    tcarb1: float = 0.0
    pcnl: float = 0.0  # N concentration of the leaves in the last line of PlantGro.OUT, %
    slfn: float = 0.0
    slft: float = 0.0
    slfw: float = 0.0
    tilno: float = 0.0
    ptilno: float = 0.0
    tstage: float = 0.0
    till_b: float = 0.0
    tmpfil: float = 0.0
    pbioms: float = 0.0
    xlai: float = 0.0
    wtnsd: float = 0.0
    yield_: float = 0.0
    pcarb: float = 0.0
    tempm: float = 0.0
    nsink: float = 0.0
    topwt: float = 0.0
    canht: float = 0.0
