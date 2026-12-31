"""Initialization of the CERES wheat and barley model (``RUNINIT`` and ``SEASINIT``).

Takes the coefficients of the cultivar, the ecotype and the species, fills in the defaults and
works out the coefficients that derive from them.

A coefficient is looked for in the cultivar first, then in the ecotype and then in the species,
in the order and under the conditions of the Fortran code. -99 means "not given".

Fortran source: ``Plant/CERES-Wheat_Barley/CER_Init.for`` and ``CER_Init_VarInit.for``.
"""

import re
from dataclasses import dataclass, field

from cropsimpy.core.dates import expand_year, yr_doy
from cropsimpy.core.fortran import as_written, f_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.genotype import MISSING, array, scalar

# DSSAT-CSM does not hand the cultivar file to the crop module. Its input module copies the
# cultivar line into a temporary file with these numbers of decimals, and the module reads
# that. The rounding is part of the model's behaviour: P1V = 48.45 reaches the model as 48.5.
# The numbers are those of the first seven cells of the line, whatever the header calls them.
_CULTIVAR_DECIMALS = (1, 1, 1, 1, 1, 2, 1)
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)")

# Names of the growth stages (BASTGNAM and WHSTGNAM of CER_First_Trans_m), by stage number;
# index 0 is not used. Stage 11 of wheat is "End crop", of barley "End Crop".
_BLANK10 = " " * 10
BASTGNAM = [
    _BLANK10,
    *("Max Prim  ", "End Veg   ", "End Ear Gr", "Bg Gr Fill", "End Gr Fil", "Harvest   "),
    *("Sowing    ", "Germinate ", "Emergence ", "Failure   ", "End Crop  "),
    *[_BLANK10] * 9,
]
WHSTGNAM = [
    _BLANK10,
    *("Term Spklt", "End Veg   ", "End Ear Gr", "Beg Gr Fil", "End Gr Fil", "Harvest   "),
    *("Sowing    ", "Germinate ", "Emergence ", "Failure   ", "End crop  "),
    *[_BLANK10] * 9,
]


@dataclass
class Inputs:
    """What the model needs to know about the run, besides the genotype."""

    crop: str  # "WH" (wheat), "BA" (barley) or "RY" (rye)
    cultivar: Cultivar
    ecotype: Ecotype
    species: Species
    yeardoy: int  # First day of the simulation
    ppop: float  # Plants per m2 at seeding
    pldp: float  # Planting depth, cm
    pdate: int = -99  # Planting date, when it is not automatic
    plrs: float = -99.0  # Row spacing, cm
    plwt: float = -99.0  # Seed rate, kg/ha
    page: float = -99.0  # Age of the planting material
    iplti: str = "R"  # Planting: R on the reported date, A automatic
    ihari: str = "M"  # Harvest: M at maturity, R on the reported date, A automatic...
    hdate: int = -99
    hpc: float = -99.0  # Product harvested, %
    hbpc: float = -99.0  # By-product harvested, %
    iferi: str = "N"
    fertilizer: list[tuple[int, float]] = field(default_factory=list)  # (date, kg N/ha)
    pfrst: int = -99  # Automatic planting window and conditions
    plast: int = -99
    ph2ol: float = -99.0
    ph2ou: float = -99.0
    ph2od: float = -99.0
    pstmx: float = -99.0
    pstmn: float = -99.0
    hfrst: int = -99
    hlast: int = -99
    iswwat: str = "N"  # Water balance simulated: Y or N
    iswnit: str = "N"  # Nitrogen balance simulated: Y or N
    slpf: float = 1.0  # Soil fertility factor
    harvfrac: tuple[float, float] = (1.0, 0.0)  # Fractions of product and by-product harvested
    # The run, which the outputs name and the evaluation needs
    excode: str = ""  # Experiment code and crop (EXPER), e.g. "KSAS8101WH"
    ename: str = ""  # Experiment description (ENAME)
    tn: int = 1  # Treatment number
    sn: int = 1  # Rotation number of the treatment (its R column)
    tname: str = ""  # Treatment name (TNAME)
    runname: str = ""  # Title of the simulation controls (SNAME)
    varno: str = ""  # Cultivar identifier (INGENO)
    vrname: str = ""  # Cultivar name (CNAME)
    edate: int = -99  # Emergence date reported in the experiment (EDATE), YRDOY


def cell_value(cell: str | None) -> float:
    """Return the number of a cell as XREADR does: -99, with two warnings, if it is none."""
    if cell is None:
        return f(MISSING)
    text = (cell[:-1] if cell[-1] in "Rr" else cell)[:10]
    if _NUMBER.fullmatch(text):
        return f(float(text))
    for function in ("Tvrfromccde", "Tvrfromc"):
        warning(
            "CSUTS",
            [
                f"Problem in {function} (real<-character)!",
                f"Trying to convert: {text}",
                "Returned -99. This may affect results",
            ],
        )
    return f(MISSING)


def coefficient(genotype: Cultivar | Ecotype, code: str) -> float:
    """Return a coefficient as CUREADR and ECREADR do: -99 if its cell is empty or no number.

    A cell that is no number gives two warnings, each time that it is read.
    """
    if code in genotype.coefficients:
        return f(scalar(genotype.coefficients, code))
    return cell_value(getattr(genotype, "_text", {}).get(code))


def temporary_cell(value: float, decimals: int) -> float:
    """Return a number of the temporary file, written in five characters, as XREADR reads it.

    A number that does not fit is written as asterisks, which XREADR returns as -99 with two
    warnings: a coefficient of 1000 or more is then not given.
    """
    text = f_fmt(f(value), 5, decimals)
    return cell_value(text) if "*" in text else as_written(value, decimals)


def cultivar_as_read(cultivar: Cultivar) -> dict[str, float]:
    """Return the cultivar coefficients as the crop module receives them in DSSAT-CSM.

    The first seven are those that IPVAR reads, in the order of the file.
    """
    values = dict(cultivar.coefficients)
    for code, decimals in zip(cultivar.coefficients, _CULTIVAR_DECIMALS):
        values[code] = temporary_cell(values[code], decimals)
    return values


def _reset_coefficients(s: State) -> None:
    """Mark as "not given" the coefficients that are looked for in more than one file."""
    for name in """
        paruv parur laws lafv lafr veff grnmn grns nfpu nfpl nfgu nfgl rdgs1 rtno3 rtnh4 ppfpe
        p4sge canhts awns kcan rspcs ti1lf wfpu wfgu wfpgf lt50h rdgs2 tifac tilpe tilds tilde
        tildf lsens lsene lwlos lt50s tklf hdur nftu nftl wfsu nfsu xnfs
    """.split():
        setattr(s, name, MISSING)


def harvest_date(s: State) -> int:
    """The harvest date of the file moved to the year of the planting (``YEARHARF``).

    ``CER_Init`` adds to the planting year (``PLYEAR``) the years from the planting date as
    read (``PLYEARREAD``) to the harvest date. It sets both years from the planting date of
    the file, which it reads only for a planting on a given date: with an automatic planting
    they are those that the crop before left (see `cropsimpy.crops.cscer.saved`), the year of
    its planting (``CER_Output``) and the year it read, and zero in the first run of a
    session.
    """
    hyear = int(s.yrharf / 1000)  # Truncates towards zero, so -99 gives year 0, day -99.
    hday = s.yrharf - hyear * 1000
    return (s.plyear + hyear - s.plyearread) * 1000 + hday


def init(s: State, inputs: Inputs) -> None:
    """Fill a fresh `State` with the coefficients and the starting values of a run."""
    cul = cultivar_as_read(inputs.cultivar)
    spe = inputs.species.coefficients

    # The FileX decimal formatting precedes conversion to REAL in the crop.
    def x(code: str) -> float:
        return f(cul[code]) if code in cul else coefficient(inputs.cultivar, code)

    def ec(code: str) -> float:
        return coefficient(inputs.ecotype, code)

    def sp(code: str) -> float:
        return f(scalar(spe, code))

    def spa(code: str, size: int) -> list[float]:
        return [0.0] + list(map(f, array(spe, code, size)))  # Fortran index 1 is Python index 1.

    _reset_coefficients(s)

    # Parameters
    s.stday = 20.0  # Thermal time in a standard day
    s.paradfac = 0.5  # PAR as a fraction of solar radiation
    s.yeardoy = inputs.yeardoy
    s.yearsim = inputs.yeardoy
    year, doy = yr_doy(inputs.yeardoy)

    s.crop = inputs.crop.upper()
    s.iswwat = inputs.iswwat
    s.iswnit = inputs.iswnit
    s.slpf = f(inputs.slpf)
    s.harvfrac = [0.0, *inputs.harvfrac]

    # Planting information
    s.iplti = inputs.iplti
    plyear = plyearread = 0
    if s.iplti in ("A", "F"):
        s.pwdinf = expand_year(inputs.pfrst)
        s.pwdinl = expand_year(inputs.plast)
        s.swpltl = inputs.ph2ol
        s.swplth = inputs.ph2ou
        s.swpltd = inputs.ph2od
        s.ptx = inputs.pstmx
        s.pttn = inputs.pstmn
        s.hfirst = expand_year(inputs.hfrst)
    else:
        plyear, plday = divmod(expand_year(inputs.pdate), 1000)
        plyearread = plyear
        # The planting year follows the simulation year, unless planting is later.
        if year > plyear:
            plyear = max(year, plyearread)
        if plday >= doy:
            s.yearpltp = plyear * 1000 + plday
        else:
            s.yearpltp = (year + 1) * 1000 + plday

    # The run: the outputs of CER_Output name it. CER_Init reads the treatment from the
    # temporary file of the input module, which has the treatment number and its rotation
    # column; the replicate is 0 and the option and crop component 1.
    # CER_Init reads EDATE with PDATE, for a planting on a given date (see `saved`).
    s.emdatm = inputs.edate if s.iplti not in ("A", "F") else 0
    s.tn = inputs.tn
    s.rn = 0
    s.sn = inputs.sn
    s.on = 1
    s.cn = 1
    s.varno = inputs.varno[:6]
    s.vrname = inputs.vrname[:16]
    s.tname = inputs.tname.lstrip()[:25]
    s.runname = inputs.runname.lstrip()[:25]
    s.ename = inputs.ename.lstrip()[:60]  # LTRIM
    s.excode = inputs.excode.upper()[:10]  # UCASE

    # Planting details reach the module rounded, like the cultivar coefficients.
    s.pltpopp = f(temporary_cell(inputs.ppop, 1))
    s.sdepth = f(temporary_cell(inputs.pldp, 1))
    sdrate = f(temporary_cell(inputs.plwt, 0))
    plmage = inputs.page if inputs.page > -99.0 else 0.0

    # Harvest
    s.yrharf = expand_year(inputs.hdate)
    s.plyear, s.plyearread = plyear, plyearread
    s.yearharf = harvest_date(s)
    s.ihari = inputs.ihari
    s.hpc = inputs.hpc if inputs.hpc >= 0.0 else 100.0
    s.hbpc = max(inputs.hbpc, 0.0)

    # Fertilizer (to work out the N applied during the cycle)
    s.iferi = inputs.iferi
    s.nfert = 0
    for date, amount in inputs.fertilizer[:200]:
        if amount <= 0.0:
            break
        s.nfert += 1
        s.fday[s.nfert] = expand_year(date)
        s.anfer[s.nfert] = amount

    # Cultivar
    s.p1v = x("P1V")
    s.p1d = x("P1D")
    s.pd[5] = x("P5")
    s.g1cwt = x("G1")
    s.g2kwt = x("G2")
    s.g3 = x("G3")
    s.phints = x("PHINT")
    # Ecotype characteristics that may have been added to the cultivar file
    s.pd[1] = x("P1")
    s.pd[2] = x("P2")
    s.pd2fr[1] = x("P2FR1")
    s.pd[3] = x("P3")
    s.pd[4] = x("P4")
    s.pd4fr[1] = x("P4FR1")
    s.pd4fr[2] = x("P4FR2")
    s.veff = x("VEFF")
    s.paruv = x("PARUE")
    s.parur = x("PARU2")
    s.lapot[1] = x("LA1S")
    s.laws = x("SLAS")
    s.lafv = x("LAFV")
    s.lafr = x("LAFR")
    tbam = x("TBAM")
    s.grns = x("GN%S")
    s.nfpu = x("NFPU")
    s.nfgu = x("NFGU")
    s.nftu = x("NFTU")
    s.nfpl = x("NFPL")
    s.nfgl = x("NFGL")
    s.nftl = x("NFTL")
    s.rtno3 = x("RTNO3")
    s.rtnh4 = x("RTNH4")
    nsfac = x("NSFAC")
    nmnfc = x("NMNFC")
    s.xnfs = x("NLAB%")
    s.rdgs1 = x("RDGS")
    s.grnmn = x("GN%MN")

    # Ecotype
    if s.pd[1] <= 0.0:
        s.pd[1] = ec("P1")
    if s.pd2fr[1] <= 0:
        s.pd2fr[1] = ec("P2FR1")
    if s.pd[2] <= 0.0:
        s.pd[2] = ec("P2")
    if s.pd[3] <= 0.0:
        s.pd[3] = ec("P3")
    if s.pd[4] <= 0.0:
        s.pd[4] = ec("P4")
    if s.pd4fr[1] <= 0:
        s.pd4fr[1] = ec("P4FR1")
    if s.pd4fr[2] <= 0:
        s.pd4fr[2] = ec("P4FR2")
    if s.paruv <= 0.0:
        s.paruv = ec("PARUE")
    if s.parur < -92.0:
        s.parur = ec("PARU2")
    if s.lapot[1] <= 0.0:
        s.lapot[1] = ec("LA1S")
    if s.laws <= 0.0:
        s.laws = ec("SLAS")
    if s.lafv <= 0.0:
        s.lafv = ec("LAFV")
    if s.lafr <= 0.0:
        s.lafr = ec("LAFR")
    if s.veff < 0.0:
        s.veff = ec("VEFF")
    if s.grnmn < 0.0:
        s.grnmn = ec("GN%MN")
    if s.grns < 0.0:
        s.grns = ec("GN%S")
    if s.nfpu < 0.0:
        s.nfpu = ec("NFPU")
    if s.nfpl < 0.0:
        s.nfpl = ec("NFPL")
    if s.nfgu < 0.0:
        s.nfgu = ec("NFGU")
    if s.nfgl < 0.0:
        s.nfgl = ec("NFGL")
    if s.rdgs1 < 0.0:
        s.rdgs1 = ec("RDGS")
    if s.rtno3 < 0.0:
        s.rtno3 = ec("RTNO3")
    if s.rtnh4 < 0.0:
        s.rtnh4 = ec("RTNH4")
    s.ppfpe = ec("PPFPE")
    s.p4sge = ec("SGPHE")
    s.canhts = ec("HTSTD")
    s.awns = ec("AWNS")
    s.kcan = ec("KCAN")
    tvr1 = ec("LLIFE")
    s.llife = int(tvr1)
    s.rspcs = ec("RS%S")
    s.ti1lf = ec("TIL#S")
    s.wfpu = ec("WFPU")
    s.wfpgf = ec("WFPGF")
    s.wfgu = ec("WFGU")
    s.lt50h = ec("TKFH")
    s.rdgs2 = ec("RDG2")
    s.tifac = ec("TIFAC")
    s.tilpe = ec("TIPHE")
    s.tilds = ec("TDPHS")
    s.tilde = ec("TDPHE")
    s.tildf = ec("TDFAC")
    s.lsens = ec("LSPHS")
    s.lsene = ec("LSPHE")
    s.phintf[3] = ec("PHF3")
    s.phintl[2] = ec("PHL2")

    # Species
    if s.pd4fr[1] <= 0.0:
        s.pd4fr[1] = sp("P4FR1")
    if s.pd4fr[2] <= 0.0:
        s.pd4fr[2] = sp("P4FR2")
    if s.ppfpe < 0.0:
        s.ppfpe = sp("PPFPE")
    if s.lsens <= 0.0:
        s.lsens = sp("LSPHS")
    if s.lsene <= 0.0:
        s.lsene = sp("LSPHE")
    if s.lwlos <= 0.0:
        s.lwlos = sp("LWLOS")
    if s.tildf < 0.0:
        s.tildf = sp("TDFAC")
    if s.pd2fr[1] <= 0.0:
        s.pd2fr[1] = sp("P2FR1")
    if s.p4sge <= 0.0:
        s.p4sge = sp("SGPHE")
    if s.nfgu <= 0.0:
        s.nfgu = sp("NFGU")
    if s.nfgl < 0.0:
        s.nfgl = sp("NFGL")
    if s.nfpu <= 0.0:
        s.nfpu = sp("NFPU")
    if s.nfpl < 0.0:
        s.nfpl = sp("NFPL")
    if s.wfpu <= 0.0:
        s.wfpu = sp("WFPU")
    if s.wfpgf <= 0.0:
        s.wfpgf = sp("WFPGF")
    if s.wfgu < 0.0:
        s.wfgu = sp("WFGU")
    if s.llife <= 0:
        tvr1 = sp("LLIFE")
    s.llife = int(tvr1)
    if s.nftu < 0.0:
        s.nftu = sp("NFTU")
    if s.nftl < 0.0:
        s.nftl = sp("NFTL")
    if s.wfsu < 0.0:
        s.wfsu = sp("WFS")
    if s.nfsu < 0.0:
        s.nfsu = sp("NFS")
    if s.xnfs < 0.0:
        s.xnfs = sp("NLAB%")
    if s.rtno3 < 0.0:
        s.rtno3 = sp("RTNO3")
    if s.rtnh4 < 0.0:
        s.rtnh4 = sp("RTNH4")
    s.pgerm = sp("PGERM")
    s.pemrg = sp("PEMRG")
    s.pd[0] = sp("P0")
    s.p1dt = sp("PPTHR")
    s.ppend = sp("PPEND")
    # In the species file the main stem is tiller 1; here tiller 1 is the first branch.
    tgr02 = sp("TGR02")
    for tiller, fraction in enumerate(
        [1.0] * 4 + [f(0.8)] * 2 + [f(0.6)] * 3 + [f(0.4)] * 4 + [f(0.2)] * 3 + [f(0.1)] * 4,
        start=1,
    ):
        s.latfr[tiller] = f(fraction * tgr02)
    s.lrets = sp("LRPHS")

    s.ptfs = spa("PTFS", 10)
    s.ptfa = spa("PTFA", 10)
    s.stfr = spa("STFR", 10)
    s.chtpc = spa("CHT%", 10)
    s.clapc = spa("CLA%", 10)

    s.lligp = sp("LLIG%")
    s.sligp = sp("SLIG%")
    s.rligp = sp("RLIG%")
    s.gligp = sp("GLIG%")
    s.rlwr = sp("RLWR")
    s.rwumx = sp("RWUMX")
    s.rsuse = sp("RSUSE")
    s.wfrgu = sp("WFRGU")
    s.ncrg = sp("NCRG")
    s.rwupm = sp("RWUPM")
    sdsz = sp("SDWT")
    sdnpci = sp("SDN%")
    s.wfgeu = sp("WFGEU")
    s.lt50s = sp("TKUH")
    s.tklf = sp("TKLF")
    s.wftu = sp("WFTU")
    s.wftl = sp("WFTL")
    s.wfsu = sp("WFSU")
    s.llosw = sp("LLOSW")
    s.nfsu = sp("NFSU")
    s.nfsf = sp("NFSF")
    s.llosn = sp("LLOSN")
    s.no3mn = sp("NO3MN")
    s.nh4mn = sp("NH4MN")
    s.pd[6] = sp("P6")
    s.lshfr = sp("LSHFR")
    s.laxs = sp("LAXS")
    s.phintf[1] = sp("PHF1")
    s.phintl[1] = sp("PHL1")
    if s.phintf[3] <= 0:
        s.phintf[3] = sp("PHF3")
    if s.phintl[2] <= 0:
        s.phintl[2] = sp("PHL2")
    s.grnmx = sp("GN%MX")
    s.rsen = sp("RSEN")
    if s.rsen < 0.0:
        s.rsen = sp("RSEN%")
    s.rspcx = sp("RS%X")
    s.ssen = sp("SSEN")
    if s.ssen < 0.0:
        s.ssen = sp("SSEN%")
    s.ssstg = sp("SSPHS")
    s.saws = sp("SAWS")
    s.lshaws = sp("LSHAW")
    s.sdafr = sp("SDAFR")
    s.rldgr = sp("RLDGR")
    s.ptfx = sp("PTFMX")
    s.rresp = sp("RRESP")
    s.lawfrmn = sp("SLAMN")
    s.hdur = sp("HDUR")
    s.chfr = sp("CHFR")
    s.chstg = sp("CHSTG")
    s.ntupf = sp("NTUPF")
    s.rdgth = sp("RDGTH")
    part = sp("TPAR")
    sradt = sp("TSRAD")
    s.kep = f(f(s.kcan / f(1.0 - part)) * f(1.0 - sradt))
    if s.lawcf <= 0.0:
        s.lawcf = sp("SLACF")

    s.plasf = spa("LASF", 10)
    lnpcs = list(map(f, array(spe, "LN%S", 10)))
    snpcs = list(map(f, array(spe, "SN%S", 10)))
    rnpcs = list(map(f, array(spe, "RN%S", 10)))
    lnpcmn = list(map(f, array(spe, "LN%MN", 10)))
    snpcmn = list(map(f, array(spe, "SN%MN", 10)))
    rnpcmn = list(map(f, array(spe, "RN%MN", 10)))
    s.trgem = spa("TRGEM", 4)
    s.trdv1 = spa("TRDV1", 4)
    s.trdv2 = spa("TRDV2", 4)
    if tbam > -90.0:
        s.trdv2[1] = tbam  # Base temperature after anthesis. Experimental.
    s.trlfg = spa("TRLFG", 4)
    s.trphs = spa("TRPHS", 4)
    s.trvrn = spa("TRVRN", 4)
    s.trlth = spa("TRHAR", 4)
    s.trgfw = spa("TRGFW", 4)
    s.trgfn = spa("TRGFN", 4)
    s.co2rf = spa("CO2RF", 10)
    s.co2f = spa("CO2F", 10)

    # Coefficients that are fixed in the code
    s.lalossf = f(0.2)  # Leaf area lost when tillers die
    s.lafst = f(1.6)  # Stage at which the increment in leaf size changes
    s.rsclx = f(0.2)  # Reserves concentration in leaves, maximum

    # Defaults
    if s.laxs <= 0.0:
        s.laxs = 900.0
    if s.lawcf <= 0.0:
        s.lawcf = f(0.01)
    if s.trgem[3] <= 0.0:
        s.trgem = list(s.trdv1)
    if s.ppend <= 0.0:
        s.ppend = 2.0
    if s.veff <= 0.0:
        s.veff = 0.5
    s.veff = min(s.veff, 1.0)

    for index, default in ((1, 2.0), (2, 20.0), (3, 200.0)):
        if s.phintl[index] <= 0.0:
            s.phintl[index] = default
    for index, default in ((1, f(0.8)), (2, 1.0), (3, 1.0)):
        if s.phintf[index] <= 0.0:
            s.phintf[index] = default

    if s.rdgs2 <= 0.0:
        s.rdgs2 = s.rdgs1
    if s.rdgth <= 0.0:
        s.rdgth = 275
    if s.rsen < 0.0:
        s.rsen = f(0.1)
    if s.rspcx < 0.0:
        s.rspcx = 80.0
    if s.rsuse < 0.0:
        s.rsuse = f(0.1)
    if s.tklf < -98.0:
        s.tklf = -10.0

    if s.rtno3 <= 0.0:
        s.rtno3 = f(0.006)  # N uptake per root length, mg N/cm
    if s.rtnh4 <= 0.0:
        s.rtnh4 = s.rtno3

    # Phase durations based on the original CERES, when they are not given. Rye has none: its
    # phases without a duration (-99) stay so, and add nothing to the thresholds below.
    if s.pd[1] <= 0.0:
        if s.crop == "WH":
            s.pd[1] = f(f(400 * s.phints) / 95)
            s.pd[2] = f(3.0 * s.phints)
            s.pd[3] = f(2.0 * s.phints)
            s.pd[4] = 200.0
        elif s.crop == "BA":
            s.pd[1] = f(f(300 * s.phints) / 70)
            s.pd[2] = f(f(3.2) * s.phints)
            s.pd[3] = f(f(2.15) * s.phints)
            s.pd[4] = 200.0

    # Derived coefficients
    if nsfac <= 0.0:
        nsfac = 1.0
    if nmnfc <= 0.0:
        nmnfc = 1.0
    for stage in range(10):
        s.lcncs[stage] = f(f(lnpcs[stage] / 100.0) * nsfac)
        s.scncs[stage] = f(f(snpcs[stage] / 100.0) * nsfac)
        s.rcncs[stage] = f(f(rnpcs[stage] / 100.0) * nsfac)
        s.lmncs[stage] = f(f(lnpcmn[stage] / 100.0) * nmnfc)
        s.smncs[stage] = f(f(snpcmn[stage] / 100.0) * nmnfc)
        s.rmncs[stage] = f(f(rnpcmn[stage] / 100.0) * nmnfc)

    s.pd2[1] = f(s.pd2fr[1] * s.pd[2])
    s.pd4[1] = f(s.pd4fr[1] * s.pd[4])
    s.pd4[2] = f(s.pd4fr[2] * s.pd[4])
    s.pd4[3] = f(f(s.pd[4] - s.pd4[1]) - s.pd4[2])
    if s.pd4[3] <= 0.0:
        raise ValueError("the lag phase of grain growth has no duration (P4, P4FR1, P4FR2)")
    # The kernel grows at half rate during the lag period.
    s.g2 = f(s.g2kwt / f(s.pd[5] + f(f(f(s.pd[4] - s.pd4[1]) - s.pd4[2]) * 0.5)))

    # Critical stages
    s.astage = f(4.0 + f(s.pd4[1] / s.pd[4]))
    s.astagend = f(4.0 + f(f(s.pd4[1] + s.pd4[2]) / s.pd[4]))

    # Phase thresholds
    s.pth[0] = s.pd[0]
    for stage in range(1, 11):
        s.pth[stage] = f(s.pth[stage - 1] + max(0.0, s.pd[stage]))

    # Seed rate and seed reserves. The reserves are 80% of the seed.
    if sdrate <= 0.0:
        sdrate = f(f(sdsz * s.pltpopp) * 10.0)
    s.sdrate = sdrate  # Sent to Summary.OUT as DWAP
    # Divided, not multiplied by a reciprocal: the last digit of the reserves is of the season
    seed = f(sdrate / f(s.pltpopp * 10.0))  # g/plant
    s.seedrsi = f(seed * f(0.8))
    s.sdcoat = f(seed * f(0.2))  # Material that cannot be used
    s.sdnap = f(f(sdnpci / 100.0) * sdrate)  # Seed N at planting, kg/ha (Plantsum.OUT)
    s.seedni = f(f(sdnpci / 100.0) * seed)

    # Dormancy
    s.pegd = f(s.pgerm - f(plmage * s.stday)) if plmage < 0.0 else s.pgerm

    s.tkill = s.lt50s
    s.df = s.ppfpe
    # Names of the growth stages
    if s.crop == "BA":
        s.stname = list(BASTGNAM)
    elif s.crop == "WH":
        s.stname = list(WHSTGNAM)
    else:
        s.stname = [" " * 10] * 21
    # CER_Init takes an SLPF above one as one, but only in the argument of that call: the growth
    # has that of the soil, which the interface gives it every day.

    s.cflinit = "Y"
