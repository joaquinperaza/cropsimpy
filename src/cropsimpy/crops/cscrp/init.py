"""Initial state, FileX inputs and coefficient precedence (CRP_RunInit and CRP_SeasInit)."""

import re
from types import SimpleNamespace

from cropsimpy.core.dates import expand_year
from cropsimpy.core.fortran import as_written, f_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.cscer.init import Inputs
from cropsimpy.io.genotype import MISSING, array, scalar
from cropsimpy.spam._optics import logf

# DSSAT-CSM does not hand the cultivar file to CROPSIM. Its input module reads twenty
# coefficients by their position in the line (IPVAR, format 810) and writes them to its
# temporary file with these decimals, by their position too (OPTEMPXY2K, format 164), under
# the header of the cultivar file. CRP_SeasInit reads that line by the names of the header.
_CULTIVAR_DECIMALS = (1,) * 10 + (2,) + (1,) * 4 + (2,) * 3 + (1,) * 2
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)")


def cultivar_cells(cultivar) -> dict[str, str]:
    """Return the cells of the cultivar line of the temporary file, by the code above each.

    The reader of CROPSIM (XREADR, with STANDC) does not take the cells by their columns: it
    takes the words of the line, cut at twelve characters, and gives the n-th word to the n-th
    code of the header. A number that fills its six characters (-99 with two decimals, or
    1000 with one) has no blank before it: it makes one word with the number before, which
    is then no number, and every code after it gets the cell of the next one.
    """
    codes = list(cultivar.coefficients)
    values = [*cultivar.coefficients.values()][: len(_CULTIVAR_DECIMALS)]
    values += [0.0] * (len(_CULTIVAR_DECIMALS) - len(values))
    line = f" {cultivar.eco or MISSING:<6}" + "".join(
        f_fmt(f(value), 6, decimals)
        for value, decimals in zip(values, _CULTIVAR_DECIMALS, strict=True)
    )
    words = [word[i : i + 12] for word in line.split() for i in range(0, len(word), 12)]
    return dict(zip(["ECO#", *codes], words, strict=False))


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


def planting_cell(value: float, decimals: int) -> float:
    """Return a number of the planting line of the temporary file as XREADR reads it.

    OPTEMPXY2K writes each of them in five characters (F5.1 or F5.0). A number that does not
    fit is written as asterisks, which XREADR returns as -99 with two warnings: a population
    of 1000 plants/m2 or more is then no population, and CRP_Integrate fails the crop on the
    day of planting.
    """
    text = f_fmt(f(value), 5, decimals)
    return cell_value(text) if "*" in text else f(as_written(value, decimals))


def harvest_date(yrdoy: int) -> int:
    """The year that ``XREADIA`` gives to a harvest date of five digits (``CSYEARDOY``)."""
    if not 0 < yrdoy <= 99365:
        return yrdoy
    return yrdoy + (2000000 if yrdoy // 1000 <= 10 else 1900000)


def init(inputs: Inputs, *, ppoe, plme, plph, sprl, photo, albedo, idetg="Y", hdates=()):
    """Read the active crop's inputs in DSSAT48.INP order.

    ``idetg`` is the switch of the growth reports. CRP_Growth works out the evaporation that
    it compares, and the temperature of the canopy, only for a run that writes them.
    """
    s = SimpleNamespace()
    reset(s)
    # The resource productivity, which CRP_Output works out at the end of a crop that
    # matured or was harvested and nothing clears (`output.resource_productivity`).
    for name in ("rain", "et", "ep", "irr", "napp", "nupt"):
        setattr(s, "dmp_" + name, 0.0)
        setattr(s, "grp_" + name, 0.0)
    # The text of three values of Plantsum.OUT, blank until a run makes it
    # (`output.maturity_values`).
    s.hwumchar = s.hnpcmchar = s.vnpcmchar = None
    s.dapwrite = ""  # The days after planting or sowing last written to Measured.OUT
    s.fileiot = "DS4"
    s.cflpdate = "P"
    s.iswwatcrop = "Y"
    s.mjpere = f(220.0 * f(1.0e-3))
    s.parmjfac = 0.5
    s.stday = 20.0
    s.yearsim = inputs.yeardoy
    # CRP_RunInit:414, and nowhere else: the end of a season has been written in this run
    s.seasendout = "N"
    s.year, s.doy = divmod(inputs.yeardoy, 1000)
    s.iswwat, s.iswnit = inputs.iswwat, inputs.iswnit
    s.iswdis = "N"
    s.rnmode = "A"
    s.idetg = idetg
    s.slpf, s.albedos = f(inputs.slpf), f(albedo)
    s.albedo = s.albedos
    s.hamt = [-99.0] * 41
    s.lsnum = [-99.0] * 41
    s.hanum = -99
    s.edatmx = inputs.edate
    s.mephs = photo
    if s.mephs not in ("I", "M", "R"):
        s.mephs = "R"
    s.crop = inputs.crop.upper()
    s.tn, s.sn, s.rn, s.on, s.cn, s.rep = inputs.tn, inputs.sn, 0, 1, 1, 1
    s.excode = inputs.excode.upper()[:10]
    s.ename = inputs.ename.lstrip()[:60]
    s.overview = []
    s.tname = inputs.tname.lstrip()[:25].rstrip()
    s.didoy = [0] * 4
    s.lapp = [0.0] * 501
    s.laia = 0.0
    s.lail = [0.0] * 31
    s.laila = [0.0] * 31
    # The only assignment in CRP_Growth:1637 is commented out in DSSAT-CSM 4.8.6.4.
    s.lapotxchange = 0.0
    s.iplti = inputs.iplti
    s.pltpopp = planting_cell(inputs.ppop, 1)
    s.pltpope = planting_cell(ppoe, 1)
    s.sdepth = planting_cell(inputs.pldp, 1)
    s.sdrate = planting_cell(inputs.plwt, 0)
    s.plph, s.plme, s.sprl = f(plph), plme, f(sprl)
    s.plmage = f(inputs.page) if inputs.page > -98.0 else 0.0
    s.ihari = inputs.ihari
    s.hlast = 0
    if s.iplti in ("A", "F"):
        # CRP_SeasInit reads the window and the limits of the automatic planting, and the
        # dates of the automatic harvest, only for an automatic planting: with any other
        # they are those of the CSCRP crop before (`saved.carry_over`), and zero in the first
        # run of a process. The dates come with the century of Y4K_DOY (`PlantSetup`).
        s.pwdinf, s.pwdinl = inputs.pfrst, inputs.plast
        s.swpltl, s.swplth, s.swpltd = f(inputs.ph2ol), f(inputs.ph2ou), f(inputs.ph2od)
        s.ptx, s.pttn = f(inputs.pstmx), f(inputs.pstmn)
        s.hfirst, s.hlast = inputs.hfrst, inputs.hlast
        if 0 < s.pwdinf < inputs.yeardoy:
            # A window before the start of the simulation moves by whole years, and the
            # dates of the harvest with it (CRP_SeasInit:360-365).
            years = (inputs.yeardoy - s.pwdinf) // 1000
            s.pwdinf += years * 1000
            s.pwdinl += years * 1000
            if s.hfirst > 0:
                s.hfirst += years * 1000
            if s.hlast > 0:
                s.hlast += (years + 1) * 1000
    # The harvests that the input module wrote for the model. Only a harvest with the code F
    # (HOP) is the final one, a code that the file does not have: CRP_SeasInit gives it to the
    # harvest of a level that has one. With more of them the crop has neither a final date nor
    # percentages, and is harvested at -99% of its yield.
    s.hnumber = len(hdates)
    for number, date in enumerate(hdates[:20], 1):
        s.hyeardoy[number] = harvest_date(date)
        s.hop[number] = "-" if number == 1 else "."
    if s.hnumber <= 1:
        s.hop[1] = "F"
    for number in range(1, 21):
        if s.hyeardoy[number] > 0:
            s.hnumber = number
    if s.hnumber <= 1:
        s.hpcf = f(inputs.hpc) if s.hnumber else 100.0
        s.hbpcf = f(inputs.hbpc) if s.hnumber else 0.0
    if s.hnumber == 0:
        s.ihari = "M"
    s.spnumhfac = f(0.1)
    if s.iplti in ("A", "F"):
        # CRP_SeasInit reads PDATE and EDATE only for a planting on the reported date. With
        # automatic planting they are those of the CSCRP crop before (`saved.carry_over`),
        # and zero in the first run of a process: the day of planting (PLDAY) is then zero.
        s.plyeardoyt = 9999999
        s.pdate = s.edatmx = 0
        dates_from_pdate(s)
    else:
        s.pdate = expand_year(inputs.pdate)
        dates_from_pdate(s)
        s.plyeardoyt = (s.plyear if s.plday >= s.doy else s.year + 1) * 1000 + s.plday
    s.cflphaseadj, s.cflphintadj = "Y", "N"
    s.diffacr = [-99.0] * 4
    s.digfac = [1.0] * 4
    coefficients(s, inputs)
    # CRP_SeasInit:2124-2158 tells of the method and of the harvest it changed after the
    # warnings about the coefficients. Of the two lines about the harvest it writes one.
    if photo not in ("I", "M", "R"):
        warning("CSCRP", [f"Photosynthesis method {photo[:1]} not an option  Changed to R (RUE)"])
    if inputs.ihari != "M" and s.hnumber <= 0:
        warning("CSCRP", [f"No harvest date set although plantingflag set to: {inputs.ihari[:1]}"])
    s.stgdoy = s.stgyeardoy
    s.senlgalg = s.senlalg
    return s


def dates_from_pdate(s) -> None:
    """The dates that CRP_SeasInit:289-349 takes from PDATE, also from one that it did not read.

    The year and the day of planting are those of the PDATE that the module holds, and the
    final harvest moves by the years between that PDATE and the start of the simulation. A
    harvest some days after planting (``HARVS`` = D) becomes a date: PDATE plus the days, which
    Y4K_DOY left as the day of the year 2000. ``CRP_Integrate`` compares that date with the
    days after planting, so the crop model never harvests on it, but it is the day on which
    it works out what is harvested, and on which ``CRP_Output`` writes a harvest.
    """
    plyearread = int(s.pdate / 1000)  # YR_DOY
    s.plday = s.pdate - plyearread * 1000
    s.plyear = max(s.year, plyearread)
    harvest = s.hyeardoy[1] if s.hnumber == 1 else -99
    hyear = int(harvest / 1000)
    hday = harvest - hyear * 1000
    if s.ihari == "D":
        last = 366 if s.plyear % 4 == 0 else 365  # CSENDYR
        if s.plday + hday > last:
            s.yeardoyharf = (s.year + 1) * 1000 + (s.plday + hday - last)
        else:
            s.yeardoyharf = s.pdate + hday
    else:
        s.yeardoyharf = (s.plyear + hyear - plyearread) * 1000 + hday


def coefficients(s, inputs):
    """Apply cultivar, ecotype then species values before deriving stage thresholds."""
    spe = inputs.species.coefficients
    selectors = inputs.species.selectors

    cells = cultivar_cells(inputs.cultivar)

    def cu(code):
        return cell_value(cells.get(code))

    def ec(code):
        return f(scalar(inputs.ecotype.coefficients, code))

    def sp(code):
        return f(scalar(spe, code))

    def spa(code, size):
        values = list(map(f, array(spe, code, size)))
        # LN%S etc. are declared with bounds 0:1. The other tables start at 1.
        return values if size == 2 else [0.0, *values]

    def spc(code):
        return selectors.get(code, [""])[0]

    def spca(code, size):
        return ["", *(selectors.get(code, []) + [""] * size)[:size]]

    s.gmpch = -99
    s.htstd = -99
    s.pps = [-99] * 11
    s.awns = -99
    s.rspca = -99
    s.ti1lf = -99
    s.tifac = -99
    s.tilpe = -99
    s.tdphs = -99
    s.tdphe = -99
    s.gnpcs = -99
    s.tkfh = -99
    s.lsphs = -99
    s.lsphe = -99
    s.ssphs = -99
    s.ssphe = -99
    s.lseni = -99
    s.phintl = [-99] * 6
    s.phintf = [-99] * 6
    s.gnorf = -99
    s.gnort = -99
    s.gwtaf = -99
    s.gwtat = -99
    s.parue = -99
    s.paru2 = -99
    s.la1s = -99
    s.laxs = -99
    s.laws = -99
    s.lafv = -99
    s.lafr = -99
    s.rdgs = -99
    s.tdfac = -99
    s.tdsf = -99
    s.nfgu = -99
    s.nfgl = -99
    s.nupcf = -99
    s.nupnf = -99
    s.nupwf = -99
    s.rtnup = -99
    s.lsphs = -99
    s.lsphe = -99
    s.pd = [-99] * 21
    s.lsphe = -99
    s.tdphe = -99
    s.tdphs = -99
    s.tilpe = -99
    s.llifa = -99
    s.phintl = [-99] * 6
    s.phintf = [-99] * 6
    s.tdfac = -99
    s.rdgs = -99
    s.laxs = -99
    s.rlwr = -99
    s.nfgl = -99
    s.nfgu = -99
    s.nfpu = -99
    s.nfpl = -99
    s.kcan = -99
    s.lafr = -99
    s.lafv = -99
    s.lawcf = -99
    s.pgerm = -99
    s.pemrg = -99
    s.ppfpe = -99
    s.ppexp = -99
    s.tdsf = -99
    s.gwtaf = -99
    s.gwtat = -99
    s.gnorf = -99
    s.gnort = -99
    s.nh4mn = -99
    s.no3mn = -99
    s.vreq = cu("VREQ")
    if s.vreq < 0.0:
        s.vreq = cu("VREQX")
    s.vbase = cu("VBASE")
    if s.vbase < 0.0:
        s.vbase = cu("VREQN")
    s.veff = cu("VEFF")
    if s.veff < 0.0:
        s.veff = cu("VEFFX")
    s.pps[1] = cu("PPS1")
    s.pps[2] = cu("PPS2")
    s.pps[3] = cu("PPS3")
    s.pps[4] = cu("PPS4")
    s.pps[5] = cu("PPS5")
    s.pps[6] = cu("PPS6")
    s.pps[7] = cu("PPS7")
    s.pps[8] = cu("PPS8")
    s.pps[9] = cu("PPS9")
    s.ppexp = cu("PPEXP")
    s.ppfpe = cu("PPFPE")
    s.gnowts = cu("G#WTS")
    s.gwts = cu("GWTS")
    s.g3 = cu("SHWTS")
    s.phints = cu("PHINT")
    s.pd[1] = cu("P1")
    s.pd[2] = cu("P2")
    s.pd[3] = cu("P3")
    s.pd[4] = cu("P4")
    s.pd[5] = cu("P5")
    s.pd[6] = cu("P6")
    s.pd[7] = cu("P7")
    s.pd[8] = cu("P8")
    s.pd[9] = cu("P9")
    s.pdl[1] = cu("P1L")
    s.pdl[2] = cu("P2L")
    s.pdl[3] = cu("P3L")
    s.pdl[4] = cu("P4L")
    s.pdl[5] = cu("P5L")
    s.pdl[6] = cu("P6L")
    s.pdl[7] = cu("P7L")
    s.pdl[8] = cu("P8L")
    s.pdl[9] = cu("P9L")
    s.llifa = cu("LLIFA")
    s.swfrs = cu("STFR")
    s.laxs = cu("LAXS")
    s.laws = cu("SLAS")
    s.nfpu = cu("NFPU")
    s.nfpl = cu("NFPL")
    s.nfgu = cu("NFGU")
    s.nfgl = cu("NFGL")
    s.rdgs = cu("RDGS")
    s.rlwr = cu("RLWR")
    s.parue = cu("PARUE")
    s.paru2 = cu("PARU2")
    s.tdfac = cu("TDFAC")
    s.tdsf = cu("TDSF")
    s.gwtat = cu("GWTAT")
    s.gwtaf = cu("GWTAF")
    s.gnorf = cu("G#RF")
    s.gnort = cu("G#RT")
    s.la1s = cu("LA1S")
    s.lafv = cu("LAFV")
    s.lafr = cu("LAFR")
    s.phintl[2] = cu("PHL2")
    s.phintf[3] = cu("PHF3")
    s.nupnf = cu("NUPNF")
    s.nupwf = cu("NUPWF")
    s.rtnup = cu("RTNUP")
    s.lsphs = cu("LSPHS")
    s.lsphe = cu("LSPHE")
    s.no3mn = cu("NO3MN")
    s.nh4mn = cu("NH4MN")
    s.pgerm = cu("PGERM")
    s.pemrg = cu("PEMRG")
    s.awns = ec("AWNS")
    s.rspca = ec("RS%A")
    s.htstd = ec("HTSTD")
    s.ti1lf = ec("TIL#S")
    if s.ti1lf < 0.0:
        s.ti1lf = ec("TIPHS")
    if s.pps[2] < 0.0:
        s.pps[2] = ec("PPS2")
    s.tifac = ec("TIFAC")
    s.tilpe = ec("TILPE")
    s.tdphs = ec("TDPHS")
    s.tdphe = ec("TDPHE")
    s.gnpcmn = ec("GN%MN")
    s.gnpcs = ec("GN%S")
    s.tkfh = ec("TKFH")
    if s.lsphs <= 0:
        s.lsphs = ec("LSPHS")
    if s.lsphe <= 0:
        s.lsphe = ec("LSPHE")
    s.ssphs = ec("SSPHS")
    s.ssphe = ec("SSPHE")
    s.lseni = ec("LSENI")
    if s.phintl[1] <= 0:
        s.phintl[1] = ec("PHL1")
    if s.phintl[2] <= 0:
        s.phintl[2] = ec("PHL2")
    if s.phintf[2] <= 0:
        s.phintf[2] = ec("PHF2")
    if s.phintf[3] <= 0:
        s.phintf[3] = ec("PHF3")
    s.swfrx = ec("SWFRX")
    s.swfrn = ec("SWFRN")
    s.swfrnl = ec("SWFNL")
    s.swfrxl = ec("SWFXL")
    s.lawcf = ec("SLACF")
    s.kcan = ec("KCAN")
    if s.gmpch < 0.0:
        s.gmpch = ec("GM%H")
    if s.gnorf < 0.0:
        s.gnorf = ec("G#RF")
    if s.gnort < 0.0:
        s.gnort = ec("G#RT")
    if s.gwtat < 0.0:
        s.gwtat = ec("GWTAT")
    if s.gwtaf < -10.0:
        s.gwtaf = ec("GWTAF")
    if s.parue <= 0.0:
        s.parue = ec("PARUE")
    if s.paru2 < -89.0:
        s.paru2 = ec("PARU2")
    if s.la1s <= 0.0:
        s.la1s = ec("LA1S")
    if s.laxs <= 0.0:
        s.laxs = ec("LAXS")
    if s.laws <= 0.0:
        s.laws = ec("SLAS")
    if s.lafv < 0.0:
        s.lafv = ec("LAFV")
    if s.lafr < -90.0:
        s.lafr = ec("LAFR")
    if s.rdgs <= 0.0:
        s.rdgs = ec("RDGS")
    if s.tdfac < 0.0:
        s.tdfac = ec("TDFAC")
    if s.tdsf < 0.0:
        s.tdsf = ec("TDSF")
    if s.nfgu < 0.0:
        s.nfgu = ec("NFGU")
    if s.nfgl < 0.0:
        s.nfgl = ec("NFGL")
    if s.nupnf < -90.0:
        s.nupnf = ec("NUPNF")
    if s.nupwf < -90.0:
        s.nupwf = ec("NUPWF")
    if s.nupcf < -90.0:
        s.nupcf = ec("NUPCF")
    if s.rtnup < 0.0:
        s.rtnup = ec("RTNUP")
    if s.no3mn < 0.0:
        s.no3mn = ec("NO3MN")
    if s.nh4mn < 0.0:
        s.nh4mn = ec("NH4MN")
    s.chfr = sp("CHFR")
    s.co2compc = sp("CO2CC")
    s.co2ex = sp("CO2EX")
    s.gligpc = sp("GLIG%")
    s.gnpcmx = sp("GN%MX")
    s.gwlagfr = sp("GWLAG")
    s.gwlinfr = sp("GWLIN")
    s.hdur = sp("HDUR")
    s.hlosf = sp("HLOSF")
    s.hlost = sp("HLOST")
    s.lafst = sp("LAFST")
    s.lawff = sp("SLAFF")
    s.lawtr = sp("SLATR")
    s.lawts = sp("SLATS")
    s.lawwr = sp("SLAWR")
    s.llifg = sp("LLIFG")
    s.llifs = sp("LLIFS")
    s.lligpc = sp("LLIG%")
    s.llosa = sp("LLOSA")
    s.lwlos = sp("LWLOS")
    s.nfsu = sp("NFSU")
    s.nfsf = sp("NFSF")
    s.nftl = sp("NFTL ")
    s.nftu = sp("NFTU ")
    s.lshar = sp("LSHAR")
    s.lshav = sp("LSHAV")
    s.lshfr = sp("LSHFR")
    s.ncrg = sp("NCRG")
    s.ntupf = sp("NTUPF")
    s.parix = sp("PARIX")
    s.laixx = sp("LAIXX")
    s.parfc = sp("PARFC")
    if s.pemrg <= 0.0:
        s.pemrg = sp("PEMRG")
    if s.pgerm <= 0.0:
        s.pgerm = sp("PGERM")
    s.pdmtohar = sp("PDMH")
    s.phsv = sp("PHSV")
    s.phtv = sp("PHTV")
    s.ppthr = sp("PPTHR")
    s.ptfxs = sp("PTFXS")
    s.ptfa = sp("PTFA")
    s.ptfmn = sp("PTFMN")
    s.ptfmx = sp("PTFMX")
    s.ratm = sp("RATM")
    s.rcrop = sp("RCROP")
    s.eoratio = sp("EORAT")
    s.rdgaf = sp("RDGAF")
    s.rligpc = sp("RLIG%")
    s.rresp = sp("RRESP")
    s.rspclx = sp("RS%LX")
    s.rspcx = sp("RS%X")
    s.rsen = sp("RSEN")
    if s.rsen < 0.0:
        s.rsen = sp("RSEN%")
    s.rsfpl = sp("RSFPL")
    s.rsfpu = sp("RSFPU")
    s.rsuse = sp("RSUSE")
    s.rtufr = sp("RTUFR")
    s.ruestg = sp("RUESG")
    s.rwumx = sp("RWUMX")
    s.rwupm = sp("RWUPM")
    s.saws = sp("SAWS")
    s.sddur = sp("SDDUR")
    s.sdnpci = sp("SDN%")
    s.sdrspc = sp("SDRS%")
    s.sdwt = sp("SDWT")
    s.sligpc = sp("SLIG%")
    s.tgr[2] = sp("TGR02")
    s.tgr[20] = sp("TGR20")
    s.tilip = sp("TILIP")
    s.tilnox = sp("TIL#X")
    s.tkdlf = sp("TKDLF")
    s.tkspn = sp("TKSPN")
    s.tkdti = sp("TKDTI")
    s.tkuh = sp("TKUH")
    s.tkgf = sp("TKGF")
    s.tpar = sp("TPAR")
    s.tsrad = sp("TSRAD")
    s.veend = sp("VEEND")
    s.vlosf = sp("VLOSF")
    s.vloss = sp("VLOSS")
    s.vlost = sp("VLOST")
    s.vpend = sp("VPEND")
    s.wfeu = sp("WFEU")
    s.wfgeu = sp("WFGEU")
    s.wfgu = sp("WFGU")
    s.wfgl = sp("WFGL")
    s.wfpu = sp("WFPU")
    s.wfpl = sp("WFPL")
    s.wfrgu = sp("WFRGU")
    s.wfsu = sp("WFSU")
    s.wfsf = sp("WFSF")
    s.wftl = sp("WFTL")
    s.wftu = sp("WFTU")
    s.nlabpc = sp("NLAB%")
    if s.swfrn <= 0.0:
        s.swfrn = sp("SWFRN")
    if s.swfrnl <= 0.0:
        s.swfrnl = sp("SWFRNL")
    if s.swfrxl <= 0.0:
        s.swfrxl = sp("SWFXL")
    if s.swfrx <= 0.0:
        s.swfrx = sp("SWFRX")
    if s.pd[9] <= 0.0:
        s.pd[9] = sp("P9")
    if s.lsphe <= 0.0:
        s.lsphe = sp("LSPHE")
    if s.tdphe <= 0.0:
        s.tdphe = sp("TDPHE")
    if s.tdphs <= 0.0:
        s.tdphs = sp("TDPHS")
    if s.tilpe <= 0.0:
        s.tilpe = sp("TILPE")
    if s.llifa <= 0.0:
        s.llifa = sp("LLIFA")
    if s.phintl[1] <= 0:
        s.phintl[1] = sp("PHL1")
    if s.phintf[1] <= 0:
        s.phintf[1] = sp("PHF1")
    if s.phintl[2] <= 0:
        s.phintl[2] = sp("PHL2")
    if s.phintf[2] <= 0:
        s.phintf[2] = sp("PHF2")
    if s.phintf[3] <= 0:
        s.phintf[3] = sp("PHF3")
    if s.tdfac <= 0.0:
        s.tdfac = sp("TDFAC")
    if s.rdgs <= 0.0:
        s.rdgs = sp("RDGS")
    if s.laxs <= 0.0:
        s.laxs = sp("LAXS")
    if s.rlwr <= 0.0:
        s.rlwr = sp("RLWR")
    if s.nfgl < 0.0:
        s.nfgl = sp("NFGL")
    if s.nfgu <= 0.0:
        s.nfgu = sp("NFGU")
    if s.nfpu <= 0.0:
        s.nfpu = sp("NFPU")
    if s.nfpl <= 0.0:
        s.nfpl = sp("NFPL")
    if s.kcan <= 0.0:
        s.kcan = sp("KCAN")
    if s.lafr <= -90.0:
        s.lafr = sp("LAFR")
    if s.lafv <= 0.0:
        s.lafv = sp("LAFV")
    if s.lawcf <= 0.0:
        s.lawcf = sp("SLACF")
    if s.ppfpe < 0.0:
        s.ppfpe = sp("PPFPE")
    if s.ppexp < 0.0:
        s.ppexp = sp("PPEXP")
    if s.tdsf < 0.0:
        s.tdsf = sp("TDSF")
    if s.gwtaf < -10.0:
        s.gwtaf = sp("GWTAF")
    if s.gwtat < 0.0:
        s.gwtat = sp("GWTAT")
    if s.gnorf < 0.0:
        s.gnorf = sp("G#RF")
    if s.gnort < 0.0:
        s.gnort = sp("G#RT")
    if s.nupnf < -90.0:
        s.nupnf = sp("NUPNF")
    if s.nupwf < -90.0:
        s.nupwf = sp("NUPWF")
    if s.rtnup < 0.0:
        s.rtnup = sp("RTNUP")
    if s.no3mn < 0.0:
        s.no3mn = sp("NO3MN")
    if s.nh4mn < 0.0:
        s.nh4mn = sp("NH4MN")
    s.ppsen = spc("PPSEN")
    s.lnpcs = spa("LN%S", 2)
    s.rnpcs = spa("RN%S", 2)
    s.snpcs = spa("SN%S", 2)
    s.lnpcmn = spa("LN%MN", 2)
    s.rnpcmn = spa("RN%MN", 2)
    s.snpcmn = spa("SN%MN", 2)
    s.chtpc = spa("CHT%", 10)
    s.clapc = spa("CLA%", 10)
    s.co2rf = spa("CO2RF", 10)
    s.co2f = spa("CO2F", 10)
    s.trdv1 = spa("TRDV1", 4)
    if s.trdv1[1] < -98.0:
        raise ValueError("Invalid CRP_SeasInit input at Fortran line 1017")
    s.trdv2 = spa("TRDV2", 4)
    if s.trdv2[1] < -98.0:
        s.trdv2 = s.trdv1.copy()
    s.trdv3 = spa("TRDV3", 4)
    if s.trdv3[1] < -98.0:
        s.trdv3 = s.trdv2.copy()
    s.trdv4 = spa("TRDV4", 4)
    if s.trdv4[1] < -98.0:
        s.trdv4 = s.trdv3.copy()
    s.trdv5 = spa("TRDV5", 4)
    if s.trdv5[1] < -98.0:
        s.trdv5 = s.trdv4.copy()
    s.trdv6 = spa("TRDV6", 4)
    if s.trdv6[1] < -98.0:
        s.trdv6 = s.trdv5.copy()
    s.trdv7 = spa("TRDV7", 4)
    if s.trdv7[1] < -98.0:
        s.trdv7 = s.trdv6.copy()
    s.trdv8 = spa("TRDV8", 4)
    if s.trdv8[1] < -98.0:
        s.trdv8 = s.trdv7.copy()
    s.trgem = spa("TRGEM", 4)
    s.trgfc = spa("TRGFW", 4)
    s.trgfn = spa("TRGFN", 4)
    s.trlfg = spa("TRLFG", 4)
    s.trcoh = spa("TRHAR", 4)
    s.trphs = spa("TRPHS", 4)
    s.trvrn = spa("TRVRN", 4)
    if s.diffacr[1] < 0.0:
        s.diffacr = spa("DIFFR", 3)
    s.psname = spca("PSNAME", 20)
    s.ssname = spca("SSNAME", 20)
    s.psabv = spca("PSABV", 20)
    s.ssabv = spca("SSABV", 20)
    # SSDAPM, the measured days of the secondary stages: CRP_Output sets them when it reads a
    # FileA and nothing else does (`saved`).
    s.ssdapm = [0] * len(s.ssabv)
    s.pstyp = spca("PSTYP", 20)
    s.sstyp = spca("SSTYP", 20)
    s.sstg = spa("SSTG", 20)
    s.keypsnum = 0
    s.keyssnum = 0
    s.ssnum = 0
    s.psnum = 0
    s.tsstg = -99
    s.llstg = -99
    for l_index in range(1, 20 + 1):
        s.l = l_index
        if len(s.pstyp[s.l]) > 0:
            if s.pstyp[s.l] == "K" or s.pstyp[s.l] == "k" or s.pstyp[s.l] == "M":
                s.keypsnum = s.keypsnum + 1
                s.keyps[s.keypsnum] = s.l
            if s.psabv[s.l] == "ADAT":
                s.astg = s.l
            if s.psabv[s.l] == "ECDAT":
                s.ecstg = s.l
            if s.psabv[s.l] == "HDAT":
                s.hstg = s.l
            if s.psabv[s.l] == "IEDAT":
                s.iestg = s.l
            if s.psabv[s.l] == "LLDAT":
                s.llstg = s.l
            if s.psabv[s.l] == "MDAT":
                s.mstg = s.l
            if s.psabv[s.l] == "TSAT":
                s.tsstg = s.l
            s.psnum = s.psnum + 1
    if s.mstg <= 0:
        s.mstg = s.keypsnum
    if s.hstg <= 0:
        s.hstg = s.mstg + 1
        s.pstart[s.hstg] = 5000
    s.keyss = [-99] * 10
    s.ssnum = 0
    for l_index in range(1, 20 + 1):
        s.l = l_index
        if len(s.sstyp[s.l]) > 0:
            s.ssnum = s.ssnum + 1
            if s.sstyp[s.l] == "K":
                s.keyssnum = s.keyssnum + 1
                s.keyss[s.keyssnum] = s.l
    s.lafst = -99.0
    s.lrets = -99.0
    s.ggphase = [-99.0] * 5
    s.lgphase = [-99.0] * 3
    s.ruestg = -99.0
    s.sgphase = [-99.0] * 3
    for l_index in range(1, s.ssnum + 1):
        s.l = l_index
        if s.ssabv[s.l] == "LAFST":
            s.lafst = s.sstg[s.l]
        if s.ssabv[s.l] == "LGPHE":
            s.lgphase[2] = s.sstg[s.l]
        if s.ssabv[s.l] == "LRPHS":
            s.lrets = s.sstg[s.l]
        if s.ssabv[s.l] == "GGPHS":
            s.ggphase[1] = s.sstg[s.l]
        if s.ssabv[s.l] == "GLPHS":
            s.ggphase[2] = s.sstg[s.l]
        if s.ssabv[s.l] == "GLPHE":
            s.ggphase[3] = s.sstg[s.l]
        if s.ssabv[s.l] == "GGPHE":
            s.ggphase[4] = s.sstg[s.l]
        if s.ssabv[s.l] == "RUESG":
            s.ruestg = s.sstg[s.l]
        if s.ssabv[s.l] == "SGPHS":
            s.sgphase[1] = s.sstg[s.l]
        if s.ssabv[s.l] == "SGPHE":
            s.sgphase[2] = s.sstg[s.l]
        if s.ssabv[s.l] == "SVPHS":
            s.stvstg = s.sstg[s.l]
        if s.ssabv[s.l] == "CHPHS":
            s.chphase[1] = s.sstg[s.l]
        if s.ssabv[s.l] == "CHPHE":
            s.chphase[2] = s.sstg[s.l]
    if s.crop == "WH" and s.pd[1] <= 0.0:
        s.pd[1] = f(f(400 * s.phints) / 95)
        s.tvr1 = f(3.0 * s.phints)
        s.pd[2] = f(0.25 * f(3.0 * s.phints))
        s.pd[3] = f(0.75 * f(3.0 * s.phints))
        s.pd[4] = f(f(2.4) * s.phints)
        s.pd[5] = f(0.25 * f(f(2.4) * s.phints))
        s.pd[6] = f(f(0.1) * f(f(2.4) * s.phints))
        s.pd[7] = f(f(0.65) * f(f(2.4) * s.phints))
    if s.crop == "BA" and s.pd[1] <= 0.0:
        s.pd[1] = f(f(300 * s.phints) / 70)
        s.tvr1 = 225.0
        s.pd[2] = f(0.25 * f(f(3.2) * s.phints))
        s.pd[3] = f(0.75 * f(f(3.2) * s.phints))
        s.pd[4] = f(f(2.15) * s.phints)
        s.pd[5] = f(0.25 * f(f(2.9) * s.phints))
        s.pd[6] = f(f(0.1) * f(f(2.9) * s.phints))
        s.pd[7] = f(f(0.65) * f(f(2.9) * s.phints))
    for l_index in range(1, 8 + 1):
        s.l = l_index
        if s.pdl[s.l] > 0.0:
            s.pd[s.l] = f(s.pdl[s.l] * s.phints)
    s.ctrnumpd = 0
    for l_index in range(2, s.mstg + 1):
        s.l = l_index
        if s.pd[s.l] < 0.0:
            s.pd[s.l] = s.pd[s.l - 1]
            s.ctrnumpd = s.ctrnumpd + 1
    if s.pd[s.mstg] < 0.0:
        s.pd[s.mstg] = s.pdmtohar
    if s.ctrnumpd > 0:
        warning(
            "CSCRP",
            [
                f"Duration of{s.ctrnumpd:2d} phases less than zero.Used value(s) for preceding phase."
            ],
        )
    s.ggphasedu = [0.0] * 5
    s.chphasedu = [0.0] * 3
    s.lafstdu = 0.0
    s.lgphasedu = [0.0] * 3
    s.lretsdu = 0.0
    s.lsphsdu = 0.0
    s.ssphsdu = 0.0
    s.ssphedu = 0.0
    s.ruestgdu = 0.0
    s.sgphasedu = [0.0] * 3
    s.stvstgdu = 0.0
    s.tdphedu = 0.0
    s.tdphsdu = 0.0
    s.tilpedu = 0.0
    s.veenddu = 0.0
    s.vpenddu = 0.0
    for l_index in range(s.mstg + 1):
        s.l = l_index
        s.pstart[s.l] = 0.0
    for l_index in range(1, s.mstg + 1):
        s.l = l_index
        s.pstart[s.l] = f(s.pstart[s.l - 1] + max(0.0, s.pd[s.l - 1]))
        for l1_index in range(1, s.ssnum + 1):
            s.l1 = l1_index
            if int(s.sstg[s.l1]) == s.l:
                s.ssth[s.l1] = f(
                    s.pstart[s.l] + f(f(s.sstg[s.l1] - float(int(s.sstg[s.l1]))) * s.pd[s.l])
                )
        if s.l == int(s.lafst):
            s.lafstdu = f(s.pstart[s.l] + f(f(s.lafst - float(int(s.lafst))) * s.pd[s.l]))
        if s.l == int(s.veend):
            s.veenddu = f(s.pstart[s.l] + f(f(s.veend - float(int(s.veend))) * s.pd[s.l]))
        if s.l == int(s.vpend):
            s.vpenddu = f(s.pstart[s.l] + f(f(s.vpend - float(int(s.vpend))) * s.pd[s.l]))
        if s.l == int(s.ruestg):
            s.ruestgdu = f(s.pstart[s.l] + f(f(s.ruestg - float(int(s.ruestg))) * s.pd[s.l]))
        if s.l == int(s.lsphs):
            s.lsphsdu = f(s.pstart[s.l] + f(f(s.lsphs - float(int(s.lsphs))) * s.pd[s.l]))
        if s.l == int(s.lsphe):
            s.lsphedu = f(s.pstart[s.l] + f(f(s.lsphe - float(int(s.lsphe))) * s.pd[s.l]))
        if s.l == int(s.ssphs):
            s.ssphsdu = f(s.pstart[s.l] + f(f(s.ssphs - float(int(s.ssphs))) * s.pd[s.l]))
        if s.l == int(s.ssphe):
            s.ssphedu = f(s.pstart[s.l] + f(f(s.ssphe - float(int(s.ssphe))) * s.pd[s.l]))
        if s.l == int(s.tilpe):
            s.tilpedu = f(s.pstart[s.l] + f(f(s.tilpe - float(int(s.tilpe))) * s.pd[s.l]))
        if s.l == int(s.tdphs):
            s.tdphsdu = f(s.pstart[s.l] + f(f(s.tdphs - float(int(s.tdphs))) * s.pd[s.l]))
        if s.l == int(s.tdphe):
            s.tdphedu = f(s.pstart[s.l] + f(f(s.tdphe - float(int(s.tdphe))) * s.pd[s.l]))
        if s.l == int(s.lrets):
            s.lretsdu = f(s.pstart[s.l] + f(f(s.lrets - float(int(s.lrets))) * s.pd[s.l]))
        if s.l == int(s.chphase[1]):
            s.chphasedu[1] = f(
                s.pstart[s.l] + f(f(s.chphase[1] - float(int(s.chphase[1]))) * s.pd[s.l])
            )
        if s.l == int(s.chphase[2]):
            s.chphasedu[2] = f(
                s.pstart[s.l] + f(f(s.chphase[2] - float(int(s.chphase[2]))) * s.pd[s.l])
            )
        if s.l == int(s.ggphase[1]):
            s.ggphasedu[1] = f(
                s.pstart[s.l] + f(f(s.ggphase[1] - float(int(s.ggphase[1]))) * s.pd[s.l])
            )
        if s.l == int(s.ggphase[2]):
            s.ggphasedu[2] = f(
                s.pstart[s.l] + f(f(s.ggphase[2] - float(int(s.ggphase[2]))) * s.pd[s.l])
            )
        if s.l == int(s.ggphase[3]):
            s.ggphasedu[3] = f(
                s.pstart[s.l] + f(f(s.ggphase[3] - float(int(s.ggphase[3]))) * s.pd[s.l])
            )
        if s.l == int(s.ggphase[4]):
            s.ggphasedu[4] = f(
                s.pstart[s.l] + f(f(s.ggphase[4] - float(int(s.ggphase[4]))) * s.pd[s.l])
            )
        if s.l == int(s.lgphase[1]):
            s.lgphasedu[1] = f(
                s.pstart[s.l] + f(f(s.lgphase[1] - float(int(s.lgphase[1]))) * s.pd[s.l])
            )
        if s.l == int(s.lgphase[2]):
            s.lgphasedu[2] = f(
                s.pstart[s.l] + f(f(s.lgphase[2] - float(int(s.lgphase[2]))) * s.pd[s.l])
            )
        if s.l == int(s.sgphase[1]):
            s.sgphasedu[1] = f(
                s.pstart[s.l] + f(f(s.sgphase[1] - float(int(s.sgphase[1]))) * s.pd[s.l])
            )
        if s.l == int(s.sgphase[2]):
            s.sgphasedu[2] = f(
                s.pstart[s.l] + f(f(s.sgphase[2] - float(int(s.sgphase[2]))) * s.pd[s.l])
            )
        if s.l == int(s.stvstg):
            s.stvstgdu = f(s.pstart[s.l] + f(f(s.stvstg - float(int(s.stvstg))) * s.pd[s.l]))
    s.dutomstg = 0.0
    for l_index in range(1, s.mstg - 1 + 1):
        s.l = l_index
        s.dutomstg = f(s.dutomstg + s.pd[s.l])
    if s.phints <= 0.0:
        raise ValueError("Invalid CRP_SeasInit input at Fortran line 1717")
    if s.plmage < 5.0 and s.plmage > -90.0:
        s.pegd = max(0.0, f(s.pgerm - f(s.plmage * s.stday)))
    else:
        s.pegd = s.pgerm
    if s.lgphase[1] < 0.0:
        s.lgphasedu[1] = 0.0
    if s.lgphase[2] <= 0.0:
        s.lgphasedu[2] = s.dutomstg
    s.sgphasedu[1] = max(s.sgphasedu[1], 0.0)
    if s.sgphasedu[2] <= 0.0:
        s.sgphasedu[2] = s.dutomstg
    if s.ggphase[1] <= 0.0:
        s.ggphasedu[1] = 99999
    if s.chphase[1] <= 0.0:
        s.chphasedu[1] = 99999
    if s.chphase[2] <= 0.0:
        s.chphasedu[2] = 99999
    if s.ppexp < 0.0:
        s.ppexp = 2.0
    if s.ppfpe < 0.0:
        s.ppfpe = 1.0
        warning("CSCRP", ["Pre-emergence development factor missing. Set to 1."])
    s.veend = max(0.0, s.veend)
    s.veff = max(s.veff, 0.0)
    s.veff = min(s.veff, 1.0)
    if s.vloss < 0.0:
        s.vloss = f(0.2)
    if s.vlosf < 0.0:
        s.vlosf = f(0.2)
    if s.vlost < 0.0:
        s.vlost = 30.0
    s.vreq = max(0.0, s.vreq)
    s.vbase = max(s.vbase, 0.0)
    s.vpend = max(0.0, s.vpend)
    if s.parue <= 0.0:
        s.parue = f(2.3)
    # CRP_SeasInit takes an SLPF above one as one, but only in the argument of that call: the
    # growth has that of the soil, which the interface gives it every day.
    if s.ptfmn <= 0.0:
        s.ptfmn = 0.75
    if s.ptfmx <= 0.0:
        s.ptfmx = f(0.09)
    if s.ptfa < 0.0:
        s.ptfa = f(0.1)
    if s.ptfxs <= 0.0:
        s.ptfxs = 6.0
    if s.la1s <= 0.0:
        s.la1s = 5.0
        warning("CSCRP", ["Initial leaf size (LA1S) missing. Set to 5 cm2."])
    if s.lafv < 0.0:
        s.lafv = f(0.1)
    if s.lafr < -90.0:
        s.lafr = f(0.1)
    if s.laxs < 0.0:
        s.laxs = 200.0
    if s.lafst <= 0.0:
        s.lafst = min(20, s.mstg + 1)
    if s.lwlos < 0.0:
        s.lwlos = f(0.3)
    if s.lrets >= 10 or s.lrets <= 0.0:
        s.lretsdu = 99999
    if s.lsphe <= 0.0:
        s.lsphedu = 99999
    if s.lseni < 0.0:
        s.lseni = 0.5
    if s.parix <= 0.0:
        s.parix = f(0.995)
    if s.lsphs >= 10 or s.lsphs <= 0.0:
        s.lsphsdu = 99999
    if s.g3 <= 0.0:
        s.g3 = 1.0
        warning("CSCRP", ["Standard shoot weight missing. Set to 1.0"])
    s.tdfac = max(s.tdfac, 0.0)
    if s.tdsf < 0.0:
        s.tdsf = 1.0
    if s.ti1lf < 0.0:
        s.ti1lf = 1000
    if s.tifac < 0.0:
        s.tifac = 1.0
    if s.tdphe < 0.0:
        s.tdphedu = 99999
    if s.tdphs < 0.0:
        s.tdphsdu = 99999
    if s.tilip < 0.0:
        s.tilip = 6.0
    if s.tilpe < 0.0:
        s.tilpedu = 99999
    if s.tilnox <= 0.0:
        s.tilnox = 30
    if s.tgr[20] < 0.0:
        for l_index in range(3, 22 + 1):
            s.l = l_index
            s.tgr[s.l] = 1.0
    if s.ssphsdu < 0.0:
        s.ssphsdu = 99999
    if s.ssphedu < 0.0:
        s.ssphedu = 99999
    if s.swfrs > 0.0:
        s.swfrx = s.swfrs
        s.swfrxl = 9999
        s.swfrn = s.swfrs
        s.swfrnl = 0
    if s.gmpch < 0.0:
        s.gmpch = 15.0
    if s.gwts <= 0.0:
        s.gwts = 30.0
        warning("CSCRP", ["Grain weight missing. Set to 30.0"])
    if s.gwtat < 0.0:
        s.gwtat = 20.0
    s.gwtaf = max(s.gwtaf, 0.0)
    if s.gnowts <= 0.0:
        s.gnowts = 20.0
        warning("CSCRP", ["Grain number per unit weight missing. Set to 20.0"])
    s.gnorf = max(s.gnorf, 0.0)
    if s.gnort < 0.0:
        s.gnort = 10.0
    if s.gnpcs <= 0.0:
        s.gnpcs = 2.0
    if s.gnpcmx <= 0.0:
        s.gnpcmx = 5.0
    s.gnpcmn = max(s.gnpcmn, 0.0)
    if s.gwlagfr <= 0.0:
        s.gwlagfr = f(0.05)
    if s.gwlinfr <= 0.0:
        s.gwlinfr = f(0.95)
    if s.trgfc[2] <= 0.0:
        for l_index in range(1, 4 + 1):
            s.l = l_index
            s.trgfc[s.l] = s.trphs[s.l]
            s.trgfn[s.l] = s.trphs[s.l]
    if s.rdgs < 0.0:
        s.rdgs = 3.0
    if s.rsen < 0.0:
        s.rsen = f(0.1)
    if s.rtufr < 0.0:
        s.rtufr = f(0.05)
    if s.rspca < 0.0:
        s.rspca = 15.0
    if s.rspcx < 0.0:
        s.rspcx = 80.0
    if s.rsuse < 0.0:
        s.rsuse = f(0.1)
    if s.rlfwu < 0.0:
        s.rlfwu = 0.5
    if s.rtnup <= 0.0:
        s.rtnup = f(0.006)
    if s.nupcf < -90.0:
        s.nupcf = 0.0
    if s.nupnf < -90.0:
        s.nupnf = 0.0
    if s.nupwf < -90.0:
        s.nupwf = 0.0
    if s.no3mn < 0.0:
        s.no3mn = 0.5
    if s.nh4mn < 0.0:
        s.nh4mn = 0.5
    if s.ntupf < 0.0:
        s.ntupf = f(0.2)
    for l_index in range(1 + 1):
        s.l = l_index
        s.lncxs[s.l] = f(s.lnpcs[s.l] / 100.0)
        s.sncxs[s.l] = f(s.snpcs[s.l] / 100.0)
        s.rncxs[s.l] = f(s.rnpcs[s.l] / 100.0)
        s.lncmn[s.l] = f(s.lnpcmn[s.l] / 100.0)
        s.sncmn[s.l] = f(s.snpcmn[s.l] / 100.0)
        s.rncmn[s.l] = f(s.rnpcmn[s.l] / 100.0)
    s.wfpl = max(s.wfpl, 0.0)
    if s.wfpu < 0.0:
        s.wfpu = 1.0
    s.wfgl = max(s.wfgl, 0.0)
    if s.wfgu < 0.0:
        s.wfgu = 1.0
    s.nftl = max(s.nftl, 0.0)
    if s.nftu < 0.0:
        s.nftu = 1.0
    s.nfpl = max(s.nfpl, 0.0)
    if s.nfpu < 0.0:
        s.nfpu = 1.0
    s.nfgl = max(s.nfgl, 0.0)
    if s.nfgu < 0.0:
        s.nfgu = 1.0
    if s.nfsu < 0.0:
        s.nfsu = f(0.2)
    if s.nfsf < 0.0:
        s.nfsf = f(0.1)
    if s.hlosf < 0.0:
        s.hlosf = f(0.2)
    if s.hlost < 0.0:
        s.hlost = 20.0
    if s.tkdlf < -90.0:
        s.tkdlf = 2.0
    if s.tkspn < 0.0:
        s.tkspn = 6.0
    if s.tkdti < 0.0:
        s.tkdti = 2.0
    if s.tkgf <= 0.0:
        s.tkgf = 45.0
    s.lapotx[1] = s.la1s
    if s.laixx <= 0.0:
        s.laixx = f(logf(f(1.0 - s.parix)) / -s.kcan)
    for l_index in range(1, 5 + 1):
        s.l = l_index
        if s.phintl[s.l] <= 0.0:
            s.phintl[s.l] = 1000.0
        if s.phintf[s.l] <= 0.0:
            s.phintf[s.l] = 1.0
    s.phintstg = 1
    if s.phintf[1] > 0.0:
        s.phint = f(s.phints * s.phintf[1])
    else:
        s.phint = s.phints
    s.phintstore = s.phint
    s.llifgtt = f(s.llifg * s.phint)
    s.llifatt = f(s.llifa * s.phint)
    s.llifstt = f(s.llifs * s.phint)
    s.kep = f(f(s.kcan / f(1.0 - s.tpar)) * f(1.0 - s.tsrad))
    for l_index in range(10 + 1):
        s.l = l_index
        s.pps[s.l] = max(0.0, s.pps[s.l])
    if s.pps[1] == 0.0 and s.ppfpe < 1.0:
        warning(
            "CSCRP",
            [
                "Cultivar insensitive to photoperiod but pre-emergence photoperiod factor < 1.",
                "May be worthwhile to change PPFPE to 1.0",
            ],
        )
    if s.tgr[20] >= 0.0:
        for l_index in range(3, 22 + 1):
            s.l = l_index
            if s.l < 20:
                s.tgr[s.l] = f(s.tgr[2] - f(f(f(s.tgr[2] - s.tgr[20]) / 18) * (s.l - 2)))
            elif s.l > 20:
                s.tgr[s.l] = s.tgr[20]
    s.lncx = s.lncxs[0]
    s.sncx = s.sncxs[0]
    s.rncx = s.rncxs[0]
    s.lncm = s.lncmn[0]
    s.sncm = s.sncmn[0]
    s.rncm = s.rncmn[0]
    s.serx = f(s.htstd / f(f(f(f(f(s.pd[1] + s.pd[2]) + s.pd[3]) + s.pd[4]) + s.pd[5]) + s.pd[6]))
    if s.iswwatcrop == "E":
        s.wftu = 0.0
        s.wfgu = 0.0
        s.wfpu = 0.0
        s.wfsu = 0.0
        s.wfsf = 0.0
        s.wfrgu = 0.0
    if s.sdrate <= 0.0:
        s.sdrate = f(f(s.sdwt * s.pltpopp) * 10.0)
    s.seedrsi = f(f(f(s.sdrate / f(s.pltpopp * 10.0)) * s.sdrspc) / 100.0)
    s.seedrs = s.seedrsi
    s.seedrsav = s.seedrs
    s.sdcoat = f(f(s.sdrate / f(s.pltpopp * 10.0)) * f(1.0 - f(s.sdrspc / 100.0)))
    s.sdnap = f(f(s.sdnpci / 100.0) * s.sdrate)
    s.seedni = f(f(s.sdnpci / 100.0) * f(s.sdrate / f(s.pltpopp * 10.0)))
    if s.iswnit != "N":
        s.seedn = s.seedni
    else:
        s.seedn = 0.0
        s.sdnap = 0.0
        s.seedni = 0.0
    s.tkill = s.tkuh
    s.vf = f(1.0 - s.veff)
    s.sprl = max(s.sprl, 0.0)
    s.sdepthu = -99.0
    if s.plme == "H":
        s.sdepthu = s.sdepth
    elif s.plme == "I":
        s.sdepthu = max(0.0, f(s.sdepth - f(f(0.707) * s.sprl)))
    elif s.plme == "V":
        s.sdepthu = max(0.0, f(s.sdepth - s.sprl))
    if s.sdepthu < 0.0:
        s.sdepthu = s.sdepth


def reset(s):
    """Initial values from clear_CRP_First_Trans_m and CRP_VarInit."""
    s.adap = -99
    s.adapfr = 0.0
    s.adat = -99
    s.adatend = -99
    s.adayefr = 0.0
    s.adayfr = -99
    s.adoy = -99
    s.aedapfr = 0.0
    s.aflf = [0.0] * 501
    s.ah2oprofile = 0.0
    s.ah2orootzone = 0.0
    s.albedo = 0.0
    s.albedos = 0.0
    s.amtnit = 0.0
    s.andem = 0.0
    s.astg = 0
    s.avgsw = 0.0
    s.awnai = 0.0
    s.awns = 0.0
    s.baselayer = 0.0
    s.bd = [0.0] * 21
    s.caid = 0.0
    s.canht = 0.0
    s.canhtg = 0.0
    s.carboadj = 0.0
    s.carbobeg = 0.0
    s.carbobegi = 0.0
    s.carbobegia = 0.0
    s.carbobegm = 0.0
    s.carbobegr = 0.0
    s.carboc = 0.0
    s.carboend = 0.0
    s.carbogf = 0.0
    s.carbolim = 0
    s.carbolsd = 0.0
    s.carbopm = 0.0
    s.carbor = 0.0
    s.carbot = 0.0
    s.carbotmp = 0.0
    s.carbotmpi = 0.0
    s.carbotmpm = 0.0
    s.carbotmpr = 0.0
    s.ccountv = 0
    s.cdays = 0
    s.cflfail = "n"
    s.cflhar = ""
    s.cflharmsg = "n"
    s.cflpdate = ""
    s.cflphaseadj = ""
    s.cflphintadj = ""
    s.cflsdrsmsg = "n"
    s.chfr = 0.0
    s.chphase = [0.0] * 3
    s.chphasedu = [0.0] * 3
    s.chrswad = 0.0
    s.chrswt = 0.0
    s.chtpc = [0.0] * 11
    s.chwad = 0.0
    s.chwt = 0.0
    s.clapc = [0.0] * 11
    s.cnaa = -99.0
    s.cnad = 0.0
    s.cnadprev = 0.0
    s.cnadstg = [0.0] * 21
    s.cnam = -99.0
    s.cnpca = 0.0
    s.co2 = 0.0
    s.co2air = 0.0
    s.co2cav = 0.0
    s.co2cc = 0.0
    s.co2compc = 0.0
    s.co2ex = 0.0
    s.co2f = [0.0] * 11
    s.co2fp = 1.0
    s.co2fpi = 0.0
    s.co2int = 0.0
    s.co2intppm = 0.0
    s.co2intppmp = 0.0
    s.co2max = -99.0
    s.co2pav = [-99.0] * 13
    s.co2pc = 0.0
    s.co2rf = [0.0] * 11
    s.crop = ""
    s.ctrnumpd = 0
    s.cumdep = 0.0
    s.cumdu = 0.0
    s.cumdus = 0.0
    s.cumsw = 0.0
    s.cumtt = 0.0
    s.cumvd = 0.0
    s.cwaa = -99.0
    s.cwad = 0.0
    s.cwadgs = 0.0
    s.cwadprev = 0.0
    s.cwadstg = [0.0] * 21
    s.cwahc = 0.0
    s.cwam = -99.0
    s.cwan = [-99.0] * 41
    s.dae = -99
    s.dap = -99
    s.daylcav = 0.0
    s.daylcc = 0.0
    s.daylpav = [-99.0] * 13
    s.daylpc = 0.0
    s.daylprev = 0.0
    s.daylst = [0.0] * 13
    s.daylt = 0.0
    s.daysum = 0.0
    s.deadn = 0.0
    s.deadnad = 0.0
    s.deadwam = 0.0
    s.deadwtm = 0.0
    s.deadwtsge = 0.0
    s.depmax = 0.0
    s.df = 1.0
    s.dfnext = 0.0
    s.dfout = 1.0
    s.dglf = [0] * 501
    s.diffacr = [0.0] * 4
    s.dlayr = [0.0] * 21
    s.dlayrtmp = [0.0] * 21
    s.dom = 0
    s.doy = 0
    s.drain = 0.0
    s.drainc = 0.0
    s.drdap = 0
    s.drdat = -99
    s.drf1 = 0.0
    s.drf2 = 0.0
    s.drf3 = 0.0
    s.drstage = 0.0
    s.dstage = 0.0
    s.dtry = 0.0
    s.du = 0.0
    s.dul = [0.0] * 21
    s.dulf = 0.0
    s.dulfnext = 0.0
    s.duneed = 0.0
    s.duphase = 0.0
    s.dupnext = 0.0
    s.dutomstg = 0.0
    s.dwrph = 0.0
    s.dwrphc = 0.0
    s.earlyn = 0.0
    s.earlyw = 0.0
    s.ecstg = 0
    s.edap = -99
    s.edapfr = 0.0
    s.edatmx = 0
    s.edayfr = 0.0
    s.emrgfr = 0.0
    s.emrgfrprev = 0.0
    s.eo = 0.0
    s.eoc = 0.0
    s.eoebud = 0.0
    s.eoebudc = 0.0
    s.eoebudcrp = 0.0
    s.eoebudcrpc = 0.0
    s.eoebudcrpco2 = 0.0
    s.eoebudcrpco2c = 0.0
    s.eoebudcrpco2h2o = 0.0
    s.eoebudcrpco2h2oc = 0.0
    s.eompcrp = 0.0
    s.eompcrpc = 0.0
    s.eompcrpco2 = 0.0
    s.eompcrpco2c = 0.0
    s.eompcrpco2h2o = 0.0
    s.eompcrpco2h2oc = 0.0
    s.eompen = 0.0
    s.eompenc = 0.0
    s.eop = 0.0
    s.eopen = 0.0
    s.eopenc = 0.0
    s.eopt = 0.0
    s.eoptc = 0.0
    s.eoratio = 0.0
    s.ep = 0.0
    s.epcc = 0.0
    s.eppc = [0.0] * 13
    s.epsratio = 0.0
    s.es = 0.0
    s.established = "n"
    s.et = 0.0
    s.etcc = 0.0
    s.etpc = [0.0] * 13
    s.ewad = 0.0
    s.eyeardoy = -99
    s.fac = [0.0] * 21
    s.fappnum = 0
    s.fernit = 0.0
    s.fernitprev = 0.0
    s.fileiot = ""
    s.fldap = 0
    s.fln = 0.0
    s.flnaitken = 0.0
    s.fnh4 = 0.0
    s.fno3 = 0.0
    s.fsdu = -99.0
    s.fsoilh2o = 0.0
    s.g2a = [-99.0] * 4
    s.g3 = 0.0
    s.gdap = -99
    s.gdapfr = 0.0
    s.gdayfr = 0.0
    s.gedayse = 0.0
    s.gedaysg = 0.0
    s.germfr = -99.0
    s.gestage = 0.0
    s.gestageprev = 0.0
    s.geucum = 0.0
    s.gfdapfr = 0.0
    s.gfdur = -99
    s.ggphase = [0.0] * 5
    s.ggphasedu = [0.0] * 5
    s.gligpc = 0.0
    s.gmpch = 0.0
    s.gnad = 0.0
    s.gnam = 0.0
    s.gnoad = 0.0
    s.gnoam = 0.0
    s.gnogm = 0.0
    s.gnopas = 0.0
    s.gnopd = 0.0
    s.gnopm = 0.0
    s.gnorf = 0.0
    s.gnort = 0.0
    s.gnowtm = 0.0
    s.gnowts = 0.0
    s.gnpcm = 0.0
    s.gnpcmn = 0.0
    s.gnpcmx = 0.0
    s.gnpcs = 0.0
    s.gnph = 0.0
    s.gplasenf = 0.0
    s.grainanc = 0.0
    s.grainn = 0.0
    s.grainndem = 0.0
    s.grainndemlsr = 0.0
    s.grainngl = 0.0
    s.grainngr = 0.0
    s.grainngrs = 0.0
    s.grainngs = 0.0
    s.grainngu = 0.0
    s.grainntmp = 0.0
    s.groch = 0.0
    s.grochfr = 0.0
    s.grogr = 0.0
    s.grogra = 0.0
    s.grogrp = 0.0
    s.grogrpa = 0.0
    s.grogrrs = 0.0
    s.grolf = 0.0
    s.grolfp = 0.0
    s.grolfrs = 0.0
    s.grolfrt = 0.0
    s.grolfrtn = 0.0
    s.grols = 0.0
    s.grolsp = 0.0
    s.grors = 0.0
    s.grorsgr = 0.0
    s.grorspm = 0.0
    s.grorsprm = 0.0
    s.grost = 0.0
    s.grostp = 0.0
    s.grostpstore = 0.0
    s.grwt = 0.0
    s.grwtm = 0.0
    s.grwtsge = 0.0
    s.grwttmp = 0.0
    s.gstage = 0.0
    s.gwad = 0.0
    s.gwam = 0.0
    s.gwlagfr = 0.0
    s.gwlinfr = 0.0
    s.gwph = 0.0
    s.gwphc = 0.0
    s.gwta = 0.0
    s.gwtaf = 0.0
    s.gwtat = 0.0
    s.gwts = 0.0
    s.gwud = 0.0
    s.gwum = -99.0
    s.gyeardoy = -99
    s.h2oa = 0.0
    s.h2oprofile = 0.0
    s.h2orootzone = 0.0
    s.hadoy = 0
    s.hafr = 0.0
    s.hamt = [0.0] * 41
    s.hanum = 0
    s.hardays = 0.0
    s.hardilos = 0.0
    s.hawad = 0.0
    s.hayear = 0
    s.hbpcf = -99.0
    s.hdur = 0.0
    s.hfirst = 0
    s.hiad = 0.0
    s.hiam = -99.0
    s.hind = 0.0
    s.hinm = -99.0
    s.hlosf = 0.0
    s.hlost = 0.0
    s.hnad = 0.0
    s.hnam = -99.0
    s.hnc = 0.0
    s.hnpcm = -99.0
    s.hnumad = 0.0
    s.hnumam = -99.0
    s.hnumgm = -99.0
    s.hnumpm = 0.0
    s.hop = [" "] * 41
    s.hpcf = -99.0
    s.hstage = 0.0
    s.hstg = 0
    s.htstd = 0.0
    s.hwad = 0.0
    s.hwam = -99.0
    s.hwud = 0.0
    s.hwum = -99.0
    s.hyeardoy = [-99] * 41
    s.i = 0
    s.idetg = ""
    s.iestg = 0
    s.ihari = ""
    s.iplti = ""
    s.irramt = 0.0
    s.irramtc = 0.0
    s.isoilh2o = 0.0
    s.iswdis = ""
    s.iswnit = ""
    s.iswnitearly = ""
    s.iswwat = ""
    s.iswwatcrop = ""
    s.iswwatearly = ""
    s.kcan = 0.0
    s.kep = 0.0
    s.keyps = [0] * 10
    s.keypsnum = 0
    s.keyss = [0] * 10
    s.keyssnum = 0
    s.l = 0
    s.l1 = 0
    s.la1s = 0.0
    s.lafr = 0.0
    s.lafst = 0.0
    s.lafstdu = 0.0
    s.lafswitch = -99.0
    s.lafv = 0.0
    s.lagedu = [0.0] * 501
    s.lageg = [0.0] * 501
    s.lagep = [0.0] * 501
    s.lai = 0.0
    s.laiprev = 0.0
    s.laistg = [0.0] * 21
    s.laix = 0.0
    s.laixx = 0.0
    s.lanc = 0.0
    s.lap = [0.0] * 501
    s.lapd = 0.0
    s.laph = 0.0
    s.laphc = 0.0
    s.lapotx = [0.0] * 501
    s.laps = [0.0] * 501
    s.lapstmp = 0.0
    s.latl = [[0.0] * 501 for _ in range(2)]
    s.lawcf = 0.0
    s.lawff = 0.0
    s.lawl = [0.0] * 3
    s.laws = 0.0
    s.lawtr = 0.0
    s.lawts = 0.0
    s.lawwr = 0.0
    s.laxs = 0.0
    s.lcnum = 0
    s.lcoa = [0.0] * 501
    s.lcoas = [0.0] * 501
    s.leafn = 0.0
    s.leafnexcess = 0.0
    s.lfendfr = 0.0
    s.lfgscumdu = 0.0
    s.lfgsdu = 0.0
    s.lfwaa = -99.0
    s.lfwt = 0.0
    s.lfwta = 0.0
    s.lfwtae = 0.0
    s.lfwtm = 0.0
    s.lfwtsge = 0.0
    s.lgphase = [0.0] * 3
    s.lgphasedu = [0.0] * 3
    s.ll = [0.0] * 21
    s.llifa = 0.0
    s.llifatt = 0.0
    s.llifeg = [0.0] * 501
    s.llifg = 0.0
    s.llifgtt = 0.0
    s.llifs = 0.0
    s.llifstt = 0.0
    s.lligpc = 0.0
    s.llnad = 0.0
    s.llosa = 0.0
    s.llrswad = 0.0
    s.llrswt = 0.0
    s.llstg = 0
    s.llwad = 0.0
    s.lncgl = 0.0
    s.lncgu = 0.0
    s.lncm = 0.0
    s.lncmn = [0.0] * 2
    s.lncpl = 0.0
    s.lncpu = 0.0
    s.lncr = 0.0
    s.lncsen = 0.0
    s.lncsenf = 0.0
    s.lnctl = 0.0
    s.lnctu = 0.0
    s.lncx = 0.0
    s.lncxs = [0.0] * 2
    s.lndem = 0.0
    s.lnpcmn = [0.0] * 2
    s.lnpcs = [0.0] * 2
    s.lnph = 0.0
    s.lnphc = 0.0
    s.lnum = 0.0
    s.lnumend = 0.0
    s.lnumg = 0.0
    s.lnumneed = 0.0
    s.lnumprev = 0.0
    s.lnumsg = 0
    s.lnumsm = -99.0
    s.lnumstg = [0.0] * 21
    s.lnumts = 0.0
    s.lnuse = [0.0] * 3
    s.lrets = 0.0
    s.lretsdu = 0.0
    s.lrtip = 0
    s.lseed = -99
    s.lseni = 0.0
    s.lshai = 0.0
    s.lshar = 0.0
    s.lshav = 0.0
    s.lshaw = 0.0
    s.lshfr = 0.0
    s.lshrswad = 0.0
    s.lshrswt = 0.0
    s.lshwad = 0.0
    s.lsnum = [0.0] * 41
    s.lsphe = -99
    s.lsphedu = 0.0
    s.lsphs = -99
    s.lsphsdu = 0.0
    s.lstage = 0.0
    s.lwlos = 0.0
    s.lwph = 0.0
    s.lwphc = 0.0
    s.mdap = -99
    s.mdapfr = 0.0
    s.mdat = -99
    s.mdayfr = -99
    s.mdoy = -99
    s.mephs = ""
    s.mjpere = 0.0
    s.mstg = 0
    s.ncrg = 0.0
    s.nfg = 1.0
    s.nfgcav = 0.0
    s.nfgcc = 0.0
    s.nfgl = 0.0
    s.nfgpav = [1.0] * 13
    s.nfgpc = 0.0
    s.nfgu = 0.0
    s.nflf = [0.0] * 501
    s.nflfp = [0.0] * 501
    s.nfp = 1.0
    s.nfpcav = 1.0
    s.nfpcc = 0.0
    s.nfpl = 0.0
    s.nfppav = [1.0] * 13
    s.nfppc = 0.0
    s.nfpu = 0.0
    s.nfrg = 0.0
    s.nfsf = 0.0
    s.nfsu = 0.0
    s.nft = 1.0
    s.nftl = 0.0
    s.nftu = 0.0
    s.nh4left = [0.0] * 21
    s.nh4mn = -99.0
    s.nlabpc = 0.0
    s.nlayr = 0
    s.nlayrroot = 0
    s.nlimit = 0
    s.no3left = [0.0] * 21
    s.no3mn = -99.0
    s.npooll = 0.0
    s.npoolr = 0.0
    s.npools = 0.0
    s.nsdays = 0
    s.ntupf = 0.0
    s.nuf = 1.0
    s.nuleft = 0.0
    s.nupac = 0.0
    s.nupad = 0.0
    s.nupap = 0.0
    s.nupc = 0.0
    s.nupcf = -99.0
    s.nupd = 0.0
    s.nupnf = -99.0
    s.nupratio = 0.0
    s.nupwf = -99.0
    s.nusefac = 0.0
    s.parfc = 0.0
    s.pari = 0.0
    s.pari1 = 0.0
    s.parip = -99.0
    s.paripa = -99.0
    s.pariprev = 0.0
    s.pariue = 0.0
    s.pariued = 0.0
    s.parix = 0.0
    s.parmjc = 0.0
    s.parmjfac = 0.0
    s.parmjiadj = 0.0
    s.parmjic = 0.0
    s.paru = 0.0
    s.paru2 = 0.0
    s.parue = 0.0
    s.paruec = 0.0
    s.parurfr = 0.0
    s.pd = [0.0] * 21
    s.pd3aitken = 0.0
    s.pd3new = 0.0
    s.pdadj = -99.0
    s.pdays = [0] * 13
    s.pdfs = 0.0
    s.pdl = [0.0] * 11
    s.pdmtohar = 0.0
    s.pegd = 0.0
    s.pemrg = 0.0
    s.pgerm = 0.0
    s.phint = 0.0
    s.phintf = [0.0] * 6
    s.phintl = [0.0] * 6
    s.phintout = 0.0
    s.phints = 0.0
    s.phintstg = 0
    s.phintstore = 0.0
    s.photqr = 0.0
    s.phsv = 0.0
    s.phtv = 0.0
    s.pla = 0.0
    s.plag = [0.0] * 3
    s.plaglf = [0.0] * 501
    s.plagt = [0.0] * 3
    s.plagtp = [0.0] * 3
    s.plagttemp = 0.0
    s.plas = 0.0
    s.plasc = 0.0
    s.plascsum = 0.0
    s.plasfs = 0.0
    s.plasi = 0.0
    s.plasl = 0.0
    s.plasn = 0.0
    s.plasp = 0.0
    s.plaspm = 0.0
    s.plass = 0.0
    s.plast = 0.0
    s.plast1 = 0.0
    s.plast2 = 0.0
    s.plastmp = 0.0
    s.plastmp2 = 0.0
    s.plasw = 0.0
    s.plax = 0.0
    s.plmage = 0.0
    s.plme = ""
    s.plph = 0.0
    s.pltloss = 0.0
    s.pltpop = 0.0
    s.pltpope = 0.0
    s.pltpopp = 0.0
    s.plyear = -99
    s.plyeardoy = 9999999
    s.plyeardoyt = 0
    s.ppexp = 0.0
    s.ppfpe = 0.0
    s.pps = [0.0] * 11
    s.ppsen = ""
    s.ppthr = 0.0
    s.psabv = [""] * 21
    s.psdap = [-99] * 21
    s.psdapfr = [0.0] * 21
    s.psdat = [-99] * 21
    s.psname = [""] * 21
    s.psnum = 0
    s.pstart = [0.0] * 21
    s.pstyp = [""] * 21
    s.ptf = 0.0
    s.ptfa = 0.0
    s.ptfmn = 0.0
    s.ptfmx = 0.0
    s.ptfxs = 0.0
    s.pttn = 0.0
    s.ptx = 0.0
    s.pwdinf = 0
    s.pwdinl = 0
    s.rain = 0.0
    s.rainc = 0.0
    s.rainca = 0.0
    s.raincc = 0.0
    s.rainpav = [-99.0] * 13
    s.rainpc = [0.0] * 13
    s.ranc = 0.0
    s.ratm = 0.0
    s.rb = 0.0
    s.rcrop = 0.0
    s.rdgaf = 0.0
    s.rdgs = 0.0
    s.rescal = [0.0] * 21
    s.rescalg = [0.0] * 21
    s.reslgal = [0.0] * 21
    s.reslgalg = [0.0] * 21
    s.resnal = [0.0] * 21
    s.resnalg = [0.0] * 21
    s.respc = 0.0
    s.respgf = 0.0
    s.resprc = 0.0
    s.resptc = 0.0
    s.reswal = [0.0] * 21
    s.reswalg = [0.0] * 21
    s.rfac = 0.0
    s.rldf = [0.0] * 21
    s.rlf = 0.0
    s.rlfc = 0.0
    s.rlfwu = 0.0
    s.rligpc = 0.0
    s.rlv = [0.0] * 21
    s.rlwr = 0.0
    s.rm = 0.0
    s.rnad = 0.0
    s.rnam = -99.0
    s.rncm = 0.0
    s.rncmn = [0.0] * 2
    s.rncr = 0.0
    s.rncx = 0.0
    s.rncxs = [0.0] * 2
    s.rndem = 0.0
    s.rnh4u = [0.0] * 21
    s.rnmode = ""
    s.rno3u = [0.0] * 21
    s.rnpcmn = [0.0] * 2
    s.rnpcs = [0.0] * 2
    s.rnuse = [0.0] * 3
    s.rootn = 0.0
    s.rootnexcess = 0.0
    s.rootns = 0.0
    s.rresp = 0.0
    s.rscd = 0.0
    s.rscm = 0.0
    s.rscx = 0.0
    s.rsen = 0.0
    s.rsfp = 1.0
    s.rsfpl = 0.0
    s.rsfpu = 0.0
    s.rsn = 0.0
    s.rsnad = 0.0
    s.rsnph = 0.0
    s.rsnphc = 0.0
    s.rsnused = 0.0
    s.rspca = 0.0
    s.rspclx = 0.0
    s.rspcx = 0.0
    s.rstage = 0.0
    s.rstagefs = -99.0
    s.rstagep = 0.0
    s.rstagetmp = 0.0
    s.rsuse = 0.0
    s.rswaa = -99.0
    s.rswad = 0.0
    s.rswadpm = 0.0
    s.rswam = -99.0
    s.rswph = 0.0
    s.rswphc = 0.0
    s.rswt = 0.0
    s.rswta = 0.0
    s.rswtae = 0.0
    s.rswtm = 0.0
    s.rswtpm = 0.0
    s.rswtsge = 0.0
    s.rswttmp = 0.0
    s.rswtx = 0.0
    s.rtdep = 0.0
    s.rtdepg = 0.0
    s.rtdeptmp = 0.0
    s.rtnsl = [0.0] * 21
    s.rtnup = -99.0
    s.rtresp = 0.0
    s.rtslxdate = -99
    s.rtufr = 0.0
    s.rtwt = 0.0
    s.rtwtal = [0.0] * 21
    s.rtwtg = 0.0
    s.rtwtgl = [0.0] * 21
    s.rtwtgrs = 0.0
    s.rtwtl = [0.0] * 21
    s.rtwtm = 0.0
    s.rtwtsge = 0.0
    s.rtwtsl = [0.0] * 21
    s.rtwtul = [0.0] * 21
    s.ruestg = 0.0
    s.ruestgdu = 0.0
    s.runoff = 0.0
    s.runoffc = 0.0
    s.rwad = 0.0
    s.rwam = -99.0
    s.rwumx = 0.0
    s.rwupm = 0.0
    s.said = 0.0
    s.sanc = 0.0
    s.sancout = 0.0
    s.sat = [0.0] * 21
    s.saws = 0.0
    s.sdcoat = 0.0
    s.sddur = 0.0
    s.sdepth = 0.0
    s.sdepthu = 0.0
    s.sdnad = 0.0
    s.sdnap = 0.0
    s.sdnc = 0.0
    s.sdnpci = 0.0
    s.sdrate = 0.0
    s.sdrspc = 0.0
    s.sdwad = 0.0
    s.sdwam = -99.0
    s.sdwt = 0.0
    s.seedn = 0.0
    s.seedni = 0.0
    s.seednuse = 0.0
    s.seednuse2 = 0.0
    s.seedrs = -99.0
    s.seedrsav = 0.0
    s.seedrsavr = 0.0
    s.seedrsi = 0.0
    s.seeduse = 0.0
    s.seeduser = 0.0
    s.seeduset = 0.0
    s.sencags = 0.0
    s.sencalg = [0.0] * 21
    s.sencas = 0.0
    s.sencl = [0.0] * 21
    s.sencs = 0.0
    s.senfr = 0.0
    s.sengf = 0.0
    s.senla = 0.0
    s.senlags = 0.0
    s.senlalg = [0.0] * 21
    s.senlalitter = 0.0
    s.senlaretained = 0.0
    s.senlas = 0.0
    s.senlfg = 0.0
    s.senlfgrs = 0.0
    s.senll = [0.0] * 21
    s.senls = 0.0
    s.sennags = 0.0
    s.sennal = [0.0] * 21
    s.sennalg = [0.0] * 21
    s.sennas = 0.0
    s.sennatc = -99.0
    s.senngs = 0.0
    s.sennl = [0.0] * 21
    s.sennlfg = 0.0
    s.sennlfgrs = 0.0
    s.sennrs = 0.0
    s.senns = 0.0
    s.sennstg = 0.0
    s.sennstgrs = 0.0
    s.senroot = 0.0
    s.senroota = 0.0
    s.senrs = 0.0
    s.senrtg = 0.0
    s.senrtggf = 0.0
    s.senstfr = 0.0
    s.senstg = 0.0
    s.senstgrs = 0.0
    s.sentoplitter = 0.0
    s.sentoplittera = 0.0
    s.sentoplitterg = 0.0
    s.sentoplitterggf = 0.0
    s.sentopretained = 0.0
    s.sentopretaineda = 0.0
    s.senwacm = -99.0
    s.senwags = 0.0
    s.senwal = [0.0] * 21
    s.senwalg = [0.0] * 21
    s.senwl = [0.0] * 21
    s.serx = 0.0
    s.sgedapfr = 0.0
    s.sgphase = [0.0] * 3
    s.sgphasedu = [0.0] * 3
    s.shf = [0.0] * 21
    s.shrtd = 0.0
    s.shrtm = 0.0
    s.sla = -99.0
    s.sligpc = 0.0
    s.slpf = 0.0
    s.snad = 0.0
    s.sncm = 0.0
    s.sncmn = [0.0] * 2
    s.sncr = 0.0
    s.sncx = 0.0
    s.sncxs = [0.0] * 2
    s.sndem = 0.0
    s.snh4 = [0.0] * 21
    s.snh4profile = 0.0
    s.snh4rootzone = 0.0
    s.sno3 = [0.0] * 21
    s.sno3profile = 0.0
    s.sno3rootzone = 0.0
    s.snow = 0.0
    s.snpcmn = [0.0] * 2
    s.snpcs = [0.0] * 2
    s.snph = 0.0
    s.snphc = 0.0
    s.snuse = [0.0] * 3
    s.soilnf = 0.0
    s.soilni = 0.0
    s.spanpos = 0.0
    s.spnumh = 0.0
    s.spnumhc = 0.0
    s.spnumhfac = 0.0
    s.sprl = 0.0
    s.srad = 0.0
    s.srad20 = 0.0
    s.srad20anth = -99.0
    s.srad20s = 0.0
    s.sradc = 0.0
    s.sradcav = -99.0
    s.sradcc = 0.0
    s.sradd = [0.0] * 21
    s.sradpav = [-99.0] * 13
    s.sradpc = 0.0
    s.sradprev = 0.0
    s.ssabv = [""] * 21
    s.ssdap = [-99] * 21
    s.ssdapfr = [0.0] * 21
    s.ssdat = [-99] * 21
    s.ssdayfr = [0.0] * 21
    s.ssenf = 0.0
    s.ssname = [""] * 21
    s.ssnum = 0
    s.ssphe = 0.0
    s.ssphedu = 0.0
    s.ssphs = 0.0
    s.ssphsdu = 0.0
    s.sstg = [0.0] * 21
    s.ssth = [0.0] * 21
    s.sstyp = [""] * 21
    s.st = [0.0] * 21
    s.stai = 0.0
    s.staig = 0.0
    s.stais = 0.0
    s.staiss = 0.0
    s.stday = 0.0
    s.stemn = 0.0
    s.stemnexcess = 0.0
    s.stemngl = 0.0
    s.stgedat = 0
    s.stgefr = 0.0
    s.stgyeardoy = [9999999] * 21
    s.stress = [0.0] * 21
    s.stress20 = 0.0
    s.stress20gs = 0.0
    s.stress20n = 0.0
    s.stress20ns = 0.0
    s.stress20s = 0.0
    s.stress20w = 0.0
    s.stress20ws = 0.0
    s.stressn = [0.0] * 21
    s.stressw = [1.0] * 21
    s.strswad = 0.0
    s.strswt = 0.0
    s.ststage = 0.0
    s.stvstg = 0.0
    s.stvstgdu = 0.0
    s.stvwt = 0.0
    s.stvwtg = 0.0
    s.stwaa = -99.0
    s.stwad = 0.0
    s.stwt = 0.0
    s.stwta = 0.0
    s.stwtae = 0.0
    s.stwtm = 0.0
    s.stwtsge = 0.0
    s.sw = [0.0] * 21
    s.swfr = 0.0
    s.swfrn = 0.0
    s.swfrnl = 0.0
    s.swfrprev = 0.0
    s.swfrs = 0.0
    s.swfrx = 0.0
    s.swfrxl = 0.0
    s.swp = [0.0] * 21
    s.swph = 0.0
    s.swphc = 0.0
    s.swpltd = 0.0
    s.swplth = 0.0
    s.swpltl = 0.0
    s.swprtip = 0.0
    s.swpsd = 0.0
    s.tcan = 0.0
    s.tdew = 0.0
    s.tdfac = 0.0
    s.tdifav = -99.0
    s.tdifnum = 0
    s.tdifsum = 0.0
    s.tdphe = 0.0
    s.tdphedu = 0.0
    s.tdphs = 0.0
    s.tdphsdu = 0.0
    s.tdsf = 0.0
    s.tfd = 0.0
    s.tfdf = 0.0
    s.tfdnext = 0.0
    s.tfg = 1.0
    s.tfgem = 0.0
    s.tfgf = 0.0
    s.tfgn = 0.0
    s.tfh = 0.0
    s.tflaw = 0.0
    s.tflf = [0.0] * 501
    s.tflflife = 0.0
    s.tfp = 1.0
    s.tfv = 0.0
    s.tgr = [0.0] * 23
    s.ti1lf = 0.0
    s.tifac = 0.0
    s.tilbirthl = [0.0] * 26
    s.tildap = 0
    s.tildat = 0
    s.tilifac = 0.0
    s.tilip = 0.0
    s.tilnox = 0.0
    s.tilpe = 0.0
    s.tilpedu = 0.0
    s.tilsw = 0.0
    s.tilwt = 0.0
    s.tilwtgs = 0.0
    s.tilwtr = 0.0
    s.timeneed = 0.0
    s.tkdlf = 0.0
    s.tkdti = 0.0
    s.tkfh = 0.0
    s.tkgf = 0.0
    s.tkill = -99.0
    s.tkspn = 0.0
    s.tkuh = 0.0
    s.tla = [0.0] * 26
    s.tlag = [0.0] * 26
    s.tlagp = [0.0] * 26
    s.tlas = [0.0] * 26
    s.tlchc = 0.0
    s.tlchd = 0.0
    s.tlimit = 0
    s.tmax = 0.0
    s.tmaxcav = -99.0
    s.tmaxcc = 0.0
    s.tmaxgfill = 0.0
    s.tmaxm = -99.0
    s.tmaxpav = [-99.0] * 13
    s.tmaxpc = 0.0
    s.tmaxsum = 0.0
    s.tmaxx = -99.0
    s.tmean = -99.0
    s.tmean20 = 0.0
    s.tmean20anth = -99.0
    s.tmean20p = 0.0
    s.tmean20s = 0.0
    s.tmeancav = 0.0
    s.tmeancc = 0.0
    s.tmeand = [0.0] * 21
    s.tmeane = 0.0
    s.tmeanec = 0.0
    s.tmeang = 0.0
    s.tmeangc = 0.0
    s.tmeannum = 0.0
    s.tmeanpav = [-99.0] * 13
    s.tmeanpc = 0.0
    s.tmeansum = 0.0
    s.tmeansurf = 0.0
    s.tmin = 0.0
    s.tmincav = -99.0
    s.tmincc = 0.0
    s.tminm = 999.0
    s.tminn = 99.0
    s.tminpav = [-99.0] * 13
    s.tminpc = 0.0
    s.tminsum = 0.0
    s.tnad = 0.0
    s.tnimbsom = 0.0
    s.tnoxc = 0.0
    s.tnoxd = 0.0
    s.tnum = 0.0
    s.tnumad = 0.0
    s.tnumam = -99.0
    s.tnumd = 0.0
    s.tnumg = 0.0
    s.tnumiff = 0.0
    s.tnuml = [1.0] * 501
    s.tnumloss = 0.0
    s.tnumpm = 0.0
    s.tnumprev = 0.0
    s.tnumx = 0.0
    s.tofixc = 0.0
    s.tomin = 0.0
    s.tominc = 0.0
    s.tominfom = 0.0
    s.tominfomc = 0.0
    s.tominsom = 0.0
    s.tominsom1 = 0.0
    s.tominsom1c = 0.0
    s.tominsom2 = 0.0
    s.tominsom2c = 0.0
    s.tominsom3 = 0.0
    s.tominsom3c = 0.0
    s.tominsomc = 0.0
    s.tpar = 0.0
    s.tratio = 0.0
    s.trcoh = [0.0] * 5
    s.trdv1 = [0.0] * 5
    s.trdv2 = [0.0] * 5
    s.trdv3 = [0.0] * 5
    s.trdv4 = [0.0] * 5
    s.trdv5 = [0.0] * 5
    s.trdv6 = [0.0] * 5
    s.trdv7 = [0.0] * 5
    s.trdv8 = [0.0] * 5
    s.trgem = [0.0] * 5
    s.trgfc = [0.0] * 5
    s.trgfn = [0.0] * 5
    s.trldf = 0.0
    s.trlfg = [0.0] * 5
    s.trlv = 0.0
    s.trphs = [0.0] * 5
    s.trvrn = [0.0] * 5
    s.trwu = 0.0
    s.trwup = 0.0
    s.tsdep = 0.0
    s.tsrad = 0.0
    s.tsstg = 0
    s.tt = 0.0
    s.tt20 = -99.0
    s.tt20s = 0.0
    s.ttcum = 0.0
    s.ttd = [0.0] * 21
    s.ttgem = 0.0
    s.ttlflife = 0.0
    s.ttnext = 0.0
    s.ttout = 0.0
    s.tvr1 = 0.0
    s.tvr2 = 0.0
    s.tvr3 = 0.0
    s.tvr4 = 0.0
    s.tvr5 = 0.0
    s.twad = 0.0
    s.unh4 = [0.0] * 21
    s.uno3 = [0.0] * 21
    s.vanc = 0.0
    s.vbase = 0.0
    s.vcnc = 0.0
    s.vdlos = 0.0
    s.veend = 0.0
    s.veenddu = 0.0
    s.veff = 0.0
    s.vf = -99.0
    s.vfnext = 0.0
    s.vlosf = 0.0
    s.vloss = 0.0
    s.vlost = 0.0
    s.vmnc = 0.0
    s.vnad = 0.0
    s.vnam = -99.0
    s.vnpcm = -99.0
    s.vpd = 0.0
    s.vpdfp = 1.0
    s.vpend = 0.0
    s.vpenddu = 0.0
    s.vpendfr = 0.0
    s.vreq = 0.0
    s.vrnstage = 0.0
    s.vwad = 0.0
    s.vwam = -99.0
    s.wavr = 0.0
    s.wfeu = 0.0
    s.wfg = 1.0
    s.wfgcav = 0.0
    s.wfgcc = 0.0
    s.wfge = 0.0
    s.wfgeu = 0.0
    s.wfgl = 0.0
    s.wfgpav = [1.0] * 13
    s.wfgpc = 0.0
    s.wfgu = 0.0
    s.wflaw = 0.0
    s.wflf = [0.0] * 501
    s.wflfp = [0.0] * 501
    s.wfnu = 0.0
    s.wfp = 1.0
    s.wfpcav = 1.0
    s.wfpcc = 0.0
    s.wfpl = 0.0
    s.wfppav = [1.0] * 13
    s.wfppc = 0.0
    s.wfpu = 0.0
    s.wfrg = 0.0
    s.wfrgu = 0.0
    s.wfsf = 0.0
    s.wfsu = 0.0
    s.wft = 1.0
    s.wftl = 0.0
    s.wftu = 0.0
    s.wsdays = 0
    s.wupr = 1.0
    s.wuprd = [0.0] * 21
    s.xdep = 0.0
    s.xdepl = 0.0
    s.xmin = 0.0
    s.year = 0
    s.yeardoy = 0
    s.yeardoyharf = 0
    s.yearpltcsm = 0
    s.zstage = 0.0
