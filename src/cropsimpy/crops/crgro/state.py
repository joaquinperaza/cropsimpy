"""State retained between calls in Plant/CROPGRO/CROPGRO.for and its subroutines.

The variables exchanged by the subroutines are fields of State. Each routine has a
private record for its SAVE variables. This keeps runs independent even when they
are interleaved and preserves distinct local variables that share a Fortran name.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .pest import Pest

NCOHORTS = 300
EMERG = 3  # ModuleDefs.for uses the RATE code for within-day emergence.


@dataclass
class DemandState:
    """Variables local to DEMAND."""

    addshl: float = 0.0
    axfint: float = 0.0
    carmin: float = 0.0
    cavtot: float = 0.0
    cdmsd: float = 0.0
    cdmsdr: float = 0.0
    cdmsh: float = 0.0
    cdmtot: float = 0.0
    cdmveg: float = 0.0
    cnold: float = 0.0
    cumnsf: float = 0.0
    dumfac: float = 0.0
    ffveg: float = 0.0
    finref: float = 0.0
    fnsdt: list[float] = field(default_factory=lambda: [0.0] * 5)
    frlff: float = 0.0
    frlfm: float = 0.0
    frlfmx: float = 0.0
    frnlft: float = 0.0
    frstmf: float = 0.0
    frstmm: float = 0.0
    fveg: float = 0.0
    gainnw: float = 0.0
    gainwt: float = 0.0
    gdmsdo: float = 0.0
    gdmsdr: float = 0.0
    gdmsh: float = 0.0
    gromax: float = 0.0
    groyes: float = 0.0
    lipopt: float = 0.0
    liptb: float = 0.0
    lngsh: float = 0.0
    nage: int = 0
    ndmsd: float = 0.0
    ndmsh: float = 0.0
    nfsl: float = 0.0
    nmobmx: float = 0.0
    nrcvr: float = 0.0
    nsla: float = 0.0
    nvsmob: float = 0.0
    nvstl: float = 0.0
    nvstr: float = 0.0
    nvsts: float = 0.0
    page: float = 0.0
    parsla: float = 0.0
    pligsd: float = 0.0
    pminsd: float = 0.0
    poasd: float = 0.0
    prolff: float = 0.0
    prolfi: float = 0.0
    prortf: float = 0.0
    prorti: float = 0.0
    prostf: float = 0.0
    prosti: float = 0.0
    rch2o: float = 0.0
    redpun: float = 0.0
    redshl: float = 0.0
    rlig: float = 0.0
    rlip: float = 0.0
    rmin: float = 0.0
    rno3c: float = 0.0
    roa: float = 0.0
    rpro: float = 0.0
    rprpun: float = 0.0
    sdlip: float = 0.0
    sdmax: float = 0.0
    sdpro: float = 0.0
    shlag: float = 0.0
    sizelf: float = 0.0
    sizrat: float = 0.0
    sizref: float = 0.0
    slamax: float = 0.0
    slamin: float = 0.0
    slamn: float = 0.0
    slamx: float = 0.0
    slapar: float = 0.0
    slaref: float = 0.0
    slavar: float = 0.0
    slosum: float = 0.0
    srmax: float = 0.0
    temxfr: float = 0.0
    thresh: float = 0.0
    tmpfac: float = 0.0
    tmpfcs: float = 0.0
    tphfac: float = 0.0
    turfsl: float = 0.0
    tursla: float = 0.0
    turxfr: float = 0.0
    typsdt: str = ""
    vssink: float = 0.0
    xfint: float = 0.0
    xfpht: float = 0.0
    xfrmax: float = 0.0
    xfruit: float = 0.0
    xfruit2: float = 0.0
    xleaf: list[float] = field(default_factory=lambda: [0.0] * 26)
    xslatm: list[float] = field(default_factory=lambda: [0.0] * 11)
    xtrfac: list[float] = field(default_factory=lambda: [0.0] * 11)
    xvgrow: list[float] = field(default_factory=lambda: [0.0] * 7)
    xx: float = 0.0
    xxftem: list[float] = field(default_factory=lambda: [0.0] * 11)
    yleaf: list[float] = field(default_factory=lambda: [0.0] * 26)
    yslatm: list[float] = field(default_factory=lambda: [0.0] * 11)
    ystem: list[float] = field(default_factory=lambda: [0.0] * 26)
    ytrfac: list[float] = field(default_factory=lambda: [0.0] * 11)
    yvgrow: list[float] = field(default_factory=lambda: [0.0] * 7)
    yvref: list[float] = field(default_factory=lambda: [0.0] * 7)
    yxftem: list[float] = field(default_factory=lambda: [0.0] * 11)
    yy: float = 0.0


@dataclass
class SdcompState:
    """Variables local to SDCOMP."""

    gensum: float = 0.0
    liptem: float = 0.0
    potpro: float = 0.0
    psumsd: float = 0.0
    sumtem: float = 0.0
    total: float = 0.0


@dataclass
class MobilState:
    """Variables local to MOBIL."""

    cnmine: float = 0.0
    nminer: float = 0.0


@dataclass
class RespirState:
    """Variables local to RESPIR."""

    sclts: float = 0.0
    trsfac: float = 0.0


@dataclass
class GrowState:
    """Variables local to GROW."""

    add: float = 0.0
    alfdot: float = 0.0
    alphl: float = 0.0
    alphr: float = 0.0
    alphs: float = 0.0
    alphsh: float = 0.0
    areah: float = 0.0
    cpflf: float = 0.0
    cpfnod: float = 0.0
    cpfrt: float = 0.0
    cpfsd1: float = 0.0
    cpfsh1: float = 0.0
    cpfstm: float = 0.0
    crop: str = ""
    ltdot: float = 0.0
    nhsdwt: float = 0.0
    nhshwt: float = 0.0
    nlall: float = 0.0
    nldot: float = 0.0
    nloff: float = 0.0
    nlpest: float = 0.0
    nnoff: float = 0.0
    nrall: float = 0.0
    nrdot: float = 0.0
    nroff: float = 0.0
    nsall: float = 0.0
    nsdall: float = 0.0
    nsddot: float = 0.0
    nsdoff: float = 0.0
    nsdot: float = 0.0
    nshall: float = 0.0
    nshdot: float = 0.0
    nshoff: float = 0.0
    nsoff: float = 0.0
    ntovr: float = 0.0
    pcarlf: float = 0.0
    pcarno: float = 0.0
    pcarrt: float = 0.0
    pcarsd: float = 0.0
    pcarsh: float = 0.0
    pcarst: float = 0.0
    pcnmin: float = 0.0
    pliplf: float = 0.0
    plipno: float = 0.0
    pliprt: float = 0.0
    plipsh: float = 0.0
    plipst: float = 0.0
    plme: str = ""
    pminlf: float = 0.0
    pminno: float = 0.0
    pminrt: float = 0.0
    pminsd: float = 0.0
    pminsh: float = 0.0
    pminst: float = 0.0
    poalf: float = 0.0
    poano: float = 0.0
    poart: float = 0.0
    poasd: float = 0.0
    poash: float = 0.0
    poast: float = 0.0
    prolff: float = 0.0
    prolfi: float = 0.0
    pronod: float = 0.0
    prortf: float = 0.0
    prorti: float = 0.0
    proshf: float = 0.0
    prostf: float = 0.0
    prosti: float = 0.0
    pundot: float = 0.0
    rhor: float = 0.0
    rhosh: float = 0.0
    rmin: float = 0.0
    sdlip: float = 0.0
    sdpdot: float = 0.0
    sdpro: float = 0.0
    sdwtam: float = 0.0
    sdwtpl: float = 0.0
    sene: list[float] = field(default_factory=lambda: [0.0] * 21)
    senlig: list[float] = field(default_factory=lambda: [0.0] * 21)
    senwt: list[float] = field(default_factory=lambda: [0.0] * 21)
    tgrow: float = 0.0
    wdot: float = 0.0
    wldot: float = 0.0
    wlfi: float = 0.0
    wndot: float = 0.0
    wpdot: float = 0.0
    wrcldt: float = 0.0
    wrcrdt: float = 0.0
    wrcsdt: float = 0.0
    wrcshd: float = 0.0
    wrdot: float = 0.0
    wrti: float = 0.0
    wsddot: float = 0.0
    wsdman: float = 0.0
    wsdot: float = 0.0
    wshdot: float = 0.0
    wsti: float = 0.0
    wtcsd: float = 0.0
    wtfsd: float = 0.0
    wtlsd: float = 0.0
    wtnmob: float = 0.0
    wtntot: float = 0.0
    wtpsd: float = 0.0
    xpodf: str = ""


@dataclass
class SenesState:
    """Variables local to SENES."""

    icmp: float = 0.0
    lcmp: float = 0.0
    lfsen: float = 0.0
    ltsen: float = 0.0
    porlft: float = 0.0
    porpt: float = 0.0
    rattp: float = 0.0
    senday: float = 0.0
    senmax: list[float] = field(default_factory=lambda: [0.0] * 5)
    senpor: list[float] = field(default_factory=lambda: [0.0] * 5)
    senrt2: float = 0.0
    senrte: float = 0.0
    slfo3: float = 0.0
    swfcab: list[float] = field(default_factory=lambda: [0.0] * 6)
    tcmp: float = 0.0
    wsloss: float = 0.0
    xsenmx: list[float] = field(default_factory=lambda: [0.0] * 5)
    xstage: list[float] = field(default_factory=lambda: [0.0] * 5)


@dataclass
class RootsState:
    """Variables local to ROOTS."""

    cgrrt: float = 0.0
    cumdep: float = 0.0
    cumrootmass: float = 0.0
    depmax: float = 0.0
    esw: list[float] = field(default_factory=lambda: [0.0] * 21)
    factor: float = 0.0
    grespr: list[float] = field(default_factory=lambda: [0.0] * 21)
    l1: int = 0
    mrespr: list[float] = field(default_factory=lambda: [0.0] * 21)
    pormin: float = 0.0
    resps: list[float] = field(default_factory=lambda: [0.0] * 21)
    rfac1: float = 0.0
    rfac2: float = 0.0
    rfac3: float = 0.0
    rldf: list[float] = field(default_factory=lambda: [0.0] * 21)
    rldsm: float = 0.0
    rlgrw: list[float] = field(default_factory=lambda: [0.0] * 21)
    rlnew: float = 0.0
    rlsen: list[float] = field(default_factory=lambda: [0.0] * 21)
    rlsentot: float = 0.0
    rlv_ws: list[float] = field(default_factory=lambda: [0.0] * 21)
    rrlf: list[float] = field(default_factory=lambda: [0.0] * 21)
    rtdepi: float = 0.0
    rtexf: float = 0.0
    rtsdf: float = 0.0
    rtsen: float = 0.0
    rtsurv: float = 0.0
    rtwtmin: float = 0.0
    sumex: float = 0.0
    sumrl: float = 0.0
    swdf: float = 0.0
    swexf: float = 0.0
    totrootmass: float = 0.0
    trldf: float = 0.0
    trlv_min: float = 0.0
    xrtfac: list[float] = field(default_factory=lambda: [0.0] * 5)
    yrtfac: list[float] = field(default_factory=lambda: [0.0] * 5)


@dataclass
class InrootState:
    """Variables local to INROOT."""

    cumdep: float = 0.0
    dep: float = 0.0
    rlinit: float = 0.0


@dataclass
class NuptakState:
    """Variables local to NUPTAK."""

    andem: float = 0.0
    fnh4: float = 0.0
    fno3: float = 0.0
    mxnh4u: float = 0.0
    mxno3u: float = 0.0
    nuf: float = 0.0
    rfac: float = 0.0
    rnh4u: list[float] = field(default_factory=lambda: [0.0] * 21)
    rno3u: list[float] = field(default_factory=lambda: [0.0] * 21)
    rtnh4: float = 0.0
    rtno3: float = 0.0
    smdfr: float = 0.0
    snh4: list[float] = field(default_factory=lambda: [0.0] * 21)
    sno3: list[float] = field(default_factory=lambda: [0.0] * 21)
    xmin: float = 0.0


@dataclass
class NfixState:
    """Variables local to NFIX."""

    acstf: float = 0.0
    acstg: float = 0.0
    cleft: float = 0.0
    cnfact: float = 0.0
    cnodcr: float = 0.0
    cnodgr: float = 0.0
    cnofix: float = 0.0
    cusfix: float = 0.0
    dnod: float = 0.0
    dsw: float = 0.0
    dswp: float = 0.0
    dwnodi: float = 0.0
    efinoc: float = 0.0
    efnfix: float = 0.0
    epors: float = 0.0
    flayr: float = 0.0
    fldact: float = 0.0
    fldsum: float = 0.0
    fnfxa: list[float] = field(default_factory=lambda: [0.0] * 5)
    fnfxd: list[float] = field(default_factory=lambda: [0.0] * 5)
    fnfxt: list[float] = field(default_factory=lambda: [0.0] * 5)
    fnfxw: list[float] = field(default_factory=lambda: [0.0] * 5)
    fnngt: list[float] = field(default_factory=lambda: [0.0] * 5)
    frcnm: float = 0.0
    layerfrac: list[float] = field(default_factory=lambda: [0.0] * 21)
    ndthmx: float = 0.0
    nfxage: float = 0.0
    nodrgm: float = 0.0
    nodrgr: float = 0.0
    pcsfix: float = 0.0
    pnfixn: float = 0.0
    pronod: float = 0.0
    rfixn: float = 0.0
    rndth: float = 0.0
    sdwnod: int = 0
    snact: float = 0.0
    snactm: float = 0.0
    swfact: float = 0.0
    swmem: list[float] = field(default_factory=lambda: [0.0] * 10)
    swmem8: float = 0.0
    tnfix: float = 0.0
    tngro: float = 0.0
    typfxa: str = ""
    typfxd: str = ""
    typfxt: str = ""
    typfxw: str = ""
    typngt: str = ""


@dataclass
class PodsState:
    """Variables local to PODS."""

    accage: float = 0.0
    actsw: float = 0.0
    addshl: float = 0.0
    aflw: float = 0.0
    aninsd: float = 0.0
    avtem: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    chmine: float = 0.0
    cnstres: float = 0.0
    cpstres: float = 0.0
    crsd: float = 0.0
    cumsig: float = 0.0
    dsw: float = 0.0
    dswbar: float = 0.0
    fladd: float = 0.0
    flayr: float = 0.0
    flwadd: float = 0.0
    flwfrc: float = 0.0
    flwrdy: float = 0.0
    fnpdt: list[float] = field(default_factory=lambda: [0.0] * 5)
    lngsh: float = 0.0
    mnespm: float = 0.0
    nage: int = 0
    navpod: float = 0.0
    nleft: float = 0.0
    nr1tim: int = 0
    nr2tim: int = 0
    nreq: float = 0.0
    nrsd: float = 0.0
    page: float = 0.0
    pgavlr: float = 0.0
    pgleft: float = 0.0
    pgnpod: float = 0.0
    pmax: float = 0.0
    pnage: float = 0.0
    podadd: float = 0.0
    podmat: float = 0.0
    podur: float = 0.0
    potsw: float = 0.0
    prolff: float = 0.0
    proshf: float = 0.0
    proshi: float = 0.0
    redpun: float = 0.0
    redshl: float = 0.0
    rflwab: float = 0.0
    rnitpd: float = 0.0
    rprpun: float = 0.0
    rsd: float = 0.0
    sdmax: float = 0.0
    sdmaxx: float = 0.0
    sdpdvr: float = 0.0
    setmax: float = 0.0
    sfdur: float = 0.0
    shlag: float = 0.0
    shmaxg: float = 0.0
    shmine: float = 0.0
    shrat: float = 0.0
    start: float = 0.0
    supday: float = 0.0
    supde: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    swadd1: float = 0.0
    swadd2: float = 0.0
    swbar: float = 0.0
    tempod: float = 0.0
    thresh: float = 0.0
    triggr: int = 0
    typpdt: str = ""
    wtabr: float = 0.0
    wtpsd: float = 0.0
    wtshm: float = 0.0
    wtshmy: float = 0.0
    xmpage: float = 0.0
    xswbar: list[float] = field(default_factory=lambda: [0.0] * 11)
    xswfac: list[float] = field(default_factory=lambda: [0.0] * 11)
    yswbar: list[float] = field(default_factory=lambda: [0.0] * 11)
    yswfac: list[float] = field(default_factory=lambda: [0.0] * 11)


@dataclass
class PodcompState:
    """Variables local to PODCOMP."""

    crsd: float = 0.0
    crsd2: float = 0.0
    dmsdc: float = 0.0
    dmsdn: float = 0.0
    dtcar: float = 0.0
    dtlip: float = 0.0
    nreq: float = 0.0
    nrsd: float = 0.0
    pligsd: float = 0.0
    pminsd: float = 0.0
    pninsd: float = 0.0
    poasd: float = 0.0
    promax: float = 0.0
    promin: float = 0.0
    ratioc: float = 0.0
    ration: float = 0.0
    rch2o: float = 0.0
    rlig: float = 0.0
    rlip: float = 0.0
    rmin: float = 0.0
    roa: float = 0.0
    theta: float = 0.0
    total: float = 0.0
    xrsd: float = 0.0


@dataclass
class VeggrState:
    """Variables local to VEGGR."""

    atop: float = 0.0
    cadstf: float = 0.0
    cmobmx: float = 0.0
    cumtur: float = 0.0
    fninlg: float = 0.0
    fninrg: float = 0.0
    fninsg: float = 0.0
    lstr: float = 0.0
    nadrat: float = 0.0
    ngrlfg: float = 0.0
    ngrrtg: float = 0.0
    ngrstg: float = 0.0
    ngrveg: float = 0.0
    ngrvgg: float = 0.0
    nleak: float = 0.0
    nleft: float = 0.0
    nratio: float = 0.0
    nstfac: float = 0.0
    pgleft: float = 0.0
    pnstres: float = 0.0
    prolfg: float = 0.0
    prolfi: float = 0.0
    prolft: float = 0.0
    prortg: float = 0.0
    prorti: float = 0.0
    prortt: float = 0.0
    prostg: float = 0.0
    prosti: float = 0.0
    prostt: float = 0.0
    suppn: float = 0.0
    vgrdem: float = 0.0
    xnstres: float = 0.0


@dataclass
class CanopyState:
    """Variables local to CANOPY."""

    cumnht: float = 0.0
    hnhgt: float = 0.0
    hpar: float = 0.0
    hwtem: float = 0.0
    nhgt: float = 0.0
    parnod: float = 0.0
    rcanht: float = 0.0
    rcanwh: float = 0.0
    rhght: float = 0.0
    rwidth: float = 0.0
    wpar: float = 0.0
    xhwpar: list[float] = field(default_factory=lambda: [0.0] * 11)
    xhwtem: list[float] = field(default_factory=lambda: [0.0] * 11)
    xvsht: list[float] = field(default_factory=lambda: [0.0] * 16)
    yhwpar: list[float] = field(default_factory=lambda: [0.0] * 11)
    yhwtem: list[float] = field(default_factory=lambda: [0.0] * 11)
    yvsht: list[float] = field(default_factory=lambda: [0.0] * 16)
    yvswh: list[float] = field(default_factory=lambda: [0.0] * 16)


@dataclass
class FreshFile:
    """What FRESHWT keeps of ``FreshWt.OUT`` from one run of the session to the next.

    ``idetl`` is the verbosity that it took when the last season started (none before the first)
    and ``unit`` says whether the file has a unit number.
    """

    idetl: str = ""
    unit: bool = False


@dataclass
class FreshWtState:
    """The variables that FRESHWT saves from one call to the next."""

    avgdmc: float = 0.0
    avgdpw: float = 0.0
    avgfpw: float = 0.0
    podage: float = 0.0
    tdpw: float = 0.0
    tfpw: float = 0.0
    twtsh: float = 0.0
    rtfpw: float = 0.0
    hfpow: float = 0.0
    chpdt: float = 0.0
    chfpw: float = 0.0
    cmfnm: int = 0
    chnum: int = 0
    cpodn: int = 0
    hrvd: float = 0.0
    hrvf: float = 0.0
    hrsn: float = 0.0
    hrpn: float = 0.0
    hrdsd: float = 0.0
    hrdsh: float = 0.0
    tosdn: float = 0.0
    towsd: float = 0.0
    toshn: float = 0.0
    towsh: float = 0.0
    topow: float = 0.0
    tofpw: float = 0.0
    mtfpw: float = 0.0
    mtdpw: float = 0.0
    mtdsd: float = 0.0
    mtdsh: float = 0.0
    mfnum: float = 0.0
    page: float = 0.0
    ish_wt: float = -99.0
    # MHARVEST % ISH_date and ISH_wt, which MgmtOps reports as an in-season harvest
    ish_date: int | None = None  # Until a season with fresh weight starts
    ish_weight: float = -99.0
    clas: list[float] = field(default_factory=lambda: [0.0] * 8)  # CLASS(7)
    dmc: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    drypodwt: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    freshpodwt: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    xpage: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))


@dataclass
class State:
    """Daily state and coefficients of CROPGRO soybean and canola."""

    agefac: float = 0.0
    agrlf: float = 0.0
    agrnod: float = 0.0
    agrrt: float = 0.0
    agrsd1: float = 0.0
    agrsd2: float = 0.0
    agrsd3: float = 0.0
    agrsh1: float = 0.0
    agrsh2: float = 0.0
    agrstm: float = 0.0
    agrvg: float = 0.0
    agrvg2: float = 0.0
    arealf: float = 0.0
    asmdot: float = 0.0
    betals: float = 0.0
    betn: float = 0.0
    cadlf: float = 0.0
    cadpr1: float = 0.0
    cadst: float = 0.0
    canht: float = 0.0
    cannaa: float = 0.0
    canwaa: float = 0.0
    canwh: float = 0.0
    cavveg: float = 0.0
    cdmrep: float = 0.0
    cgrsd: float = 0.0
    cgrsh: float = 0.0
    clw: float = 0.0
    cminea: float = 0.0
    cminep: float = 0.0
    cmobmx: float = 0.0
    cndfx: float = 0.0
    cnod: float = 0.0
    cnodmn: float = 0.0
    co2: float = 0.0
    crop: str = ""
    cropstatus: int = 0
    cruslf: float = 0.0
    crusrt: float = 0.0
    crussh: float = 0.0
    crusst: float = 0.0
    csavev: float = 0.0
    csw: float = 0.0
    ctonod: float = 0.0
    ctonodr: float = 0.0
    das: int = 0
    dayl: float = 0.0
    disla: float = 0.0
    dlayr: list[float] = field(default_factory=lambda: [0.0] * 21)
    drpp: float = 0.0
    ds: list[float] = field(default_factory=lambda: [0.0] * 21)
    dtx: float = 0.0
    dul: list[float] = field(default_factory=lambda: [0.0] * 21)
    dwnod: float = 0.0
    dwnoda: float = 0.0
    dxr57: float = 0.0
    eop: float = 0.0
    eoratio: float = 0.0
    excess: float = 0.0
    f: float = 0.0
    flwn: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    fninl: float = 0.0
    fninr: float = 0.0
    fnins: float = 0.0
    fninsd: float = 0.0
    fninsh: float = 0.0
    foz1: float = 0.0
    fresh: FreshWtState = field(default_factory=FreshWtState)
    fracdn: float = 0.0
    frcnod: float = 0.0
    freez1: float = 0.0
    freez2: float = 0.0
    frlf: float = 0.0
    frrt: float = 0.0
    frstm: float = 0.0
    gdmsd: float = 0.0
    growth: float = 0.0
    grrat1: float = 0.0
    grwres: float = 0.0
    hpodwt: float = 0.0
    hsdwt: float = 0.0
    hshelwt: float = 0.0
    idetl: str = "Y"
    frop: int = 1
    harvf: int = 0
    ihari: str = ""
    iswdis: str = ""
    iswnit: str = ""
    iswsym: str = ""
    iswwat: str = ""
    kcan: float = 0.0
    kc_slope: float = 0.0
    kep: float = 0.0
    kg2ppm: list[float] = field(default_factory=lambda: [0.0] * 21)
    ksevap: float = 0.0
    kstres: float = 0.0
    ktrans: float = 0.0
    lagsd: float = 0.0
    laimx: float = 0.0
    lintp: float = 0.0
    lintw: float = 0.0
    ll: list[float] = field(default_factory=lambda: [0.0] * 21)
    lngpeg: float = 0.0
    mainr: float = 0.0
    mdate: int = 0
    nadlf: float = 0.0
    nadrt: float = 0.0
    nadst: float = 0.0
    navl: float = 0.0
    navlv: float = 0.0
    ndleaf: int = 0
    ndmnew: float = 0.0
    ndmold: float = 0.0
    ndmrep: float = 0.0
    ndmsdr: float = 0.0
    ndmtot: float = 0.0
    ndmveg: float = 0.0
    ndset: int = 0
    ndth: float = 0.0
    nfixn: float = 0.0
    ngrlf: float = 0.0
    ngrrt: float = 0.0
    ngrsd: float = 0.0
    ngrsh: float = 0.0
    ngrst: float = 0.0
    nh4: list[float] = field(default_factory=lambda: [0.0] * 21)
    nlayr: int = 0
    nminea: float = 0.0
    nminep: float = 0.0
    nmobr: float = 0.0
    no3: list[float] = field(default_factory=lambda: [0.0] * 21)
    nodgr: float = 0.0
    npltd: float = 0.0
    nr1: int = 0
    nr2: int = 0
    nr5: int = 0
    nr7: int = 0
    nruslf: float = 0.0
    nrusrt: float = 0.0
    nrussh: float = 0.0
    nrusst: float = 0.0
    nstres: float = 0.0
    nveg0: int = 0
    obase: float = 0.0
    ozon7: float = 0.0
    par: float = 0.0
    pcarsh: float = 0.0
    pccsd: float = 0.0
    pch2o: float = 0.0
    pclsd: float = 0.0
    pcnl: float = 0.0
    pcnrt: float = 0.0
    pcnsd: float = 0.0
    pcnsh: float = 0.0
    pcnst: float = 0.0
    pcnveg: float = 0.0
    pctmat: float = 0.0
    pdla: float = 0.0
    pg: float = 0.0
    pgavl: float = 0.0
    phthrs: list[float] = field(default_factory=lambda: [0.0] * 21)
    phtim: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    pliglf: float = 0.0
    pligno: float = 0.0
    pligrt: float = 0.0
    pligsd: float = 0.0
    pligsh: float = 0.0
    pligst: float = 0.0
    plipsh: float = 0.0
    pltpop: float = 0.0
    pminsd: float = 0.0
    pminsh: float = 0.0
    pntim: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    poasd: float = 0.0
    poash: float = 0.0
    podno: float = 0.0
    poddet: Any = None  # PoddetState, with pod detachment (DETACH = Y)
    podwt: float = 0.0
    podwtd: float = 0.0
    pormin: float = 0.0
    potcar: float = 0.0
    potlip: float = 0.0
    ppltd: float = 0.0
    prolfi: float = 0.0
    prorti: float = 0.0
    proshi: float = 0.0
    prosti: float = 0.0
    proveg: float = 0.0
    pstres1: float = 0.0
    pstres2: float = 0.0
    puncsd: float = 0.0
    punctr: float = 0.0
    r30c2: float = 0.0
    rch2o: float = 0.0
    res30c: float = 0.0
    rfixn: float = 0.0
    rhol: float = 0.0
    rhos: float = 0.0
    rlig: float = 0.0
    rlip: float = 0.0
    rlv: list[float] = field(default_factory=lambda: [0.0] * 21)
    rmin: float = 0.0
    rnh4c: float = 0.0
    rnitp: float = 0.0
    rno3c: float = 0.0
    ro: float = 0.0
    roa: float = 0.0
    rootmob: float = 0.0
    rowspc: float = 0.0
    rp: float = 0.0
    rpro: float = 0.0
    rproav: float = 0.0
    rspnh4: float = 0.0
    rspno3: float = 0.0
    rstage: int = 0
    rtdep: float = 0.0
    rtwt: float = 0.0
    rvstge: float = 0.0
    rwuep1: float = 0.0
    rwumx: float = 0.0
    sat: list[float] = field(default_factory=lambda: [0.0] * 21)
    satfac: float = 0.0
    sddes: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    sdgr: float = 0.0
    sdidot: float = 0.0
    sdno: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    sdnpl: float = 0.0
    sdpror: float = 0.0
    sdrate: float = 0.0
    sdvar: float = 0.0
    sdwt: float = 0.0
    seedfrac: float = 0.0
    seedni: float = 0.0
    seedno: float = 0.0
    senesce_rese: list[float] = field(default_factory=lambda: [0.0] * 21)
    senesce_reslig: list[float] = field(default_factory=lambda: [0.0] * 21)
    senesce_reswt: list[float] = field(default_factory=lambda: [0.0] * 21)
    sennod: list[float] = field(default_factory=lambda: [0.0] * 21)
    senrt: list[float] = field(default_factory=lambda: [0.0] * 21)
    sfoz1: float = 0.0
    shelmob: float = 0.0
    sheln: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    shelwt: float = 0.0
    shutmob: float = 0.0
    shvar: float = 0.0
    sla: float = 0.0
    slaad: float = 0.0
    sldot: float = 0.0
    slndot: float = 0.0
    srdot: float = 0.0
    ssdot: float = 0.0
    ssndot: float = 0.0
    st: list[float] = field(default_factory=lambda: [0.0] * 21)
    stgdoy: list[int] = field(default_factory=lambda: [0] * 21)
    stmwt: float = 0.0
    sw: list[float] = field(default_factory=lambda: [0.0] * 21)
    swfac: float = 0.0
    swidot: float = 0.0
    tavg: float = 0.0
    tday: float = 0.0
    tdumx: float = 0.0
    tdumx2: float = 0.0
    tgro: list[float] = field(default_factory=lambda: [0.0] * 25)
    tgroav: float = 0.0
    tmin: float = 0.0
    tnleak: float = 0.0
    tochmine: float = 0.0
    topwt: float = 0.0
    toshmine: float = 0.0
    totwt: float = 0.0
    trlv: float = 0.0
    trnh4u: float = 0.0
    trno3u: float = 0.0
    trnu: float = 0.0
    trwup: float = 0.0
    ttfix: float = 0.0
    turadd: float = 0.0
    turfac: float = 0.0
    unh4: list[float] = field(default_factory=lambda: [0.0] * 21)
    uno3: list[float] = field(default_factory=lambda: [0.0] * 21)
    vegfrac: float = 0.0
    vstage: float = 0.0
    wcrlf: float = 0.0
    wcrrt: float = 0.0
    wcrsh: float = 0.0
    wcrst: float = 0.0
    wldotn: float = 0.0
    wlfdot: float = 0.0
    wlidot: float = 0.0
    wnrlf: float = 0.0
    wnrrt: float = 0.0
    wnrsh: float = 0.0
    wnrst: float = 0.0
    wr: list[float] = field(default_factory=lambda: [0.0] * 21)
    wrdotn: float = 0.0
    wridot: float = 0.0
    wsddtn: float = 0.0
    wsdotn: float = 0.0
    wshdtn: float = 0.0
    wshidt: float = 0.0
    wsidot: float = 0.0
    wtabrt: float = 0.0
    wtco: float = 0.0
    wtlf: float = 0.0
    wtlo: float = 0.0
    wtmain: float = 0.0
    wtncan: float = 0.0
    wtnew: float = 0.0
    wtnfx: float = 0.0
    wtnla: float = 0.0
    wtnlf: float = 0.0
    wtnlo: float = 0.0
    wtnna: float = 0.0
    wtnnag: float = 0.0
    wtnno: float = 0.0
    wtnnod: float = 0.0
    wtnoo: float = 0.0
    wtnra: float = 0.0
    wtnro: float = 0.0
    wtnrt: float = 0.0
    wtnsa: float = 0.0
    wtnsd: float = 0.0
    wtnsda: float = 0.0
    wtnsdo: float = 0.0
    wtnsh: float = 0.0
    wtnsha: float = 0.0
    wtnsho: float = 0.0
    wtnso: float = 0.0
    wtnst: float = 0.0
    wtnup: float = 0.0
    wtro: float = 0.0
    wtsd: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    wtsdo: float = 0.0
    wtshe: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    wtshmt: float = 0.0
    wtsho: float = 0.0
    wtso: float = 0.0
    xfrt: float = 0.0
    xhlai: float = 0.0
    xlai: float = 0.0
    xpod: float = 0.0
    yrdoy: int = 0
    yremrg: int = 0
    yrend: int = 0
    yrnr1: int = 0
    yrnr2: int = 0
    yrnr3: int = 0
    yrnr5: int = 0
    yrnr7: int = 0
    yrplt: int = 0
    yrsim: int = 0
    canopy: CanopyState = field(default_factory=CanopyState)
    demand: DemandState = field(default_factory=DemandState)
    grow: GrowState = field(default_factory=GrowState)
    inroot: InrootState = field(default_factory=InrootState)
    mobil: MobilState = field(default_factory=MobilState)
    nfix: NfixState = field(default_factory=NfixState)
    nuptak: NuptakState = field(default_factory=NuptakState)
    podcomp: PodcompState = field(default_factory=PodcompState)
    pods: PodsState = field(default_factory=PodsState)
    respir: RespirState = field(default_factory=RespirState)
    roots: RootsState = field(default_factory=RootsState)
    sdcomp: SdcompState = field(default_factory=SdcompState)
    senes: SenesState = field(default_factory=SenesState)
    veggr: VeggrState = field(default_factory=VeggrState)
    pest: "Pest | None" = None
    harvres_reswt: list[float] = field(default_factory=lambda: [0.0] * 21)
    harvres_reslig: list[float] = field(default_factory=lambda: [0.0] * 21)
    harvres_rese: list[float] = field(default_factory=lambda: [0.0] * 21)
    harvres_resp: list[float] = field(default_factory=lambda: [0.0] * 21)
