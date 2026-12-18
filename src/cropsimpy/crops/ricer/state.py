"""Seasonal variables of CERES-Rice.

Fortran sources: Plant/CERES-Rice/RICE.for, RI_Phenol.for, RI_Grosub.for,
RI_Nfacto.for and RI_Calcshk.for. Arrays keep their Fortran subscripts.
"""

from dataclasses import dataclass
from dataclasses import field as array

from cropsimpy.core.fortran import single as r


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
    isdate: int = -99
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
