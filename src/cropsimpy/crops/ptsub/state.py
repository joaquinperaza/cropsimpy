"""Seasonal variables of SUBSTOR-Potato.

Fortran sources: the ``SEASINIT`` sections of ``Plant/SUBSTOR-Potato/PT_SUBSTOR.for``,
``PT_PHENOL.for``, ``PT_GROSUB.for``, ``PT_NUPTAK.for``, ``PT_ROOTGR.for`` and
``PT_OPHARV.for``. Arrays keep their Fortran subscripts: index 0 of a layer array is the
surface or is not used.
"""

from dataclasses import dataclass, field

from cropsimpy.core.fortran import NL

# STNAME of PT_OPHARV, from stage 1 to stage 20
STAGE_NAMES = {
    1: "Beg Tuber",
    2: "Maturity",
    5: "Sowing",
    6: "Germinat.",
    7: "Emergence",
    14: "Start Sim",
    20: "Harvest",
}


def _layers() -> list[float]:
    """The surface (index 0) and up to NL soil layers."""
    return [0.0] * (NL + 1)


def stage_names() -> list[str]:
    """The names of the 20 stages in ten characters, from index 1."""
    return ["", *(STAGE_NAMES.get(stage, "").ljust(10) for stage in range(1, 21))]


@dataclass
class State:
    """Values shared by the phenology, the growth, the roots, the nitrogen and the outputs.

    The masses are in g/plant and the leaf area in cm2/plant unless a comment says otherwise.
    """

    yrsim: int
    yrplt: int
    iswwat: str
    iswnit: str

    # PT_IPPHEN and PT_IPGRO: the planting details and the cultivar
    iemrg: int  # Day of the year of the reported emergence, or -99
    plants: float  # Plants/m2 at planting (PPOP), of which only the nitrogen uptake is told
    pltpop: float  # Plants/m2 at emergence (PPOE)
    plme: str
    sdepth: float
    sdwtpl: float  # Weight of the seed, kg/ha
    sprlap: float  # Length of the sprouts at planting (SPRL), the number of the file
    g2: float
    g3: float
    pd: float
    p2: float
    tc: float

    # PT_IPGRO: the ecotype and the species
    rue1: float
    rue2: float
    co2x: list[float]
    co2y: list[float]
    senst: list[float]
    sensf: list[float]

    # PT_IPSPE and PT_IPROOT
    rwuep1: float
    pormin: float
    rwumx: float
    rlwr: float

    crop: str = "PT"
    slpf: float = 1.0
    harvfrac: list[float] = field(default_factory=lambda: [0.0, 1.0, 0.0])
    iswpho: str = "N"

    # The day: weather, water and the soil
    yrdoy: int = 0
    yrend: int = -99
    das: int = 0
    srad: float = 0.0
    tmax: float = 0.0
    tmin: float = 0.0
    twilen: float = 0.0
    co2: float = 0.0
    eop: float = 0.0
    trwup: float = 0.0
    nlayr: int = 0
    dlayr: list[float] = field(default_factory=_layers)
    ds: list[float] = field(default_factory=_layers)
    dul: list[float] = field(default_factory=_layers)
    ll: list[float] = field(default_factory=_layers)
    sat: list[float] = field(default_factory=_layers)
    shf: list[float] = field(default_factory=_layers)
    kg2ppm: list[float] = field(default_factory=_layers)
    sw: list[float] = field(default_factory=_layers)
    st: list[float] = field(default_factory=_layers)
    no3: list[float] = field(default_factory=_layers)
    nh4: list[float] = field(default_factory=_layers)

    # PT_SUBSTOR. MDATE is an argument that no routine sets: it stays -99 as PLANT gives it.
    swfac: float = 1.0
    turfac: float = 1.0
    mdate: int = -99
    canht: float = 0.0
    cropstatus: int = -99

    # PT_PHENOL
    istage: int = 5
    xstage: float = 0.0
    stgdoy: list[int] = field(default_factory=lambda: [0] + [9999999] * 20)
    stname: list[str] = field(default_factory=stage_names)
    isdate: int = 0
    ndas: int = 0
    l0: int = 0  # Layer of the seed, whose temperature the sprout follows
    spgrof: float = 0.0
    aptnup: float = 0.0
    totnup: float = 0.0
    gnup: float = 0.0
    ctii: float = 0.0
    cumdtt: float = 0.0
    cumstt: float = 0.0
    dtt: float = 0.0
    stt: float = 0.0
    xdtt: float = 0.0
    rtf: float = 0.0
    maxlai: float = 0.0
    sprlth: float = 0.0

    # PT_GROSUB
    bwratio: float = 1.0
    first_growth: bool = True
    agefac: float = 1.0
    nfac: float = 1.0
    nstres: float = 1.0
    seedrv: float = 0.0
    biomas: float = 0.0  # g/m2
    lfwt: float = 0.0
    stmwt: float = 0.0
    topwt: float = 0.0
    stovwt: float = 0.0
    bwah: float = 0.0  # The by-product harvested as PT_OPHARV sends it to OPSUM
    rtwt: float = 0.0
    tubwt: float = 0.0
    deadlf: float = 0.0
    pla: float = 0.0
    xlai: float = 0.0
    dtii: list[float] = field(default_factory=lambda: [0.0] * 4)
    slan: float = 0.0
    rvcho: float = 0.0
    grolf: float = 0.0
    grostm: float = 0.0
    grotop: float = 0.0
    grotub: float = 0.0
    grort: float = 0.0
    groplnt: float = 0.0
    wtncan: float = 0.0  # g/m2

    # PT_NFACTO and PT_NUPTAK
    tcnp: float = 0.0
    tmnc: float = 0.0
    rcnp: float = 0.0
    tubcnp: float = 0.0
    tanc: float = 0.0
    ranc: float = 0.0
    tubanc: float = 0.0
    topsn: float = 0.0
    rootn: float = 0.0
    tubn: float = 0.0
    grainn: float = 0.0
    stovn: float = 0.0
    arvcho: float = 0.0
    wtnup: float = 0.0  # Nitrogen taken up in the season, kg/ha
    uno3: list[float] = field(default_factory=_layers)
    unh4: list[float] = field(default_factory=_layers)

    # PT_ROOTGR
    first_roots: bool = True
    depmax: float = 0.0
    rtdep: float = 0.0
    rlv: list[float] = field(default_factory=_layers)
    trlv: float = 0.0  # Root length, cm/cm2

    # PT_OPHARV
    yremrg: int = 0
    yield_: float = 0.0  # kg/ha

    # What HRes_Ceres takes from the crop and what the crop gives to the soil
    grnwt: float = 0.0
    podwt: float = 0.0
    wtnsd: float = 0.0
    puptake: list[float] = field(default_factory=_layers)
    kuptake: list[float] = field(default_factory=_layers)
    senesce_reswt: list[float] = field(default_factory=_layers)
    senesce_reslig: list[float] = field(default_factory=_layers)
    senesce_rese: list[float] = field(default_factory=_layers)
    senesce_resp: list[float] = field(default_factory=_layers)
    harvres_reswt: list[float] = field(default_factory=_layers)
    harvres_reslig: list[float] = field(default_factory=_layers)
    harvres_rese: list[float] = field(default_factory=_layers)
    harvres_resp: list[float] = field(default_factory=_layers)
