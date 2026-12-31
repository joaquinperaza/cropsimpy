"""The overview of a run (``OVERVIEW.OUT``), the header of the output files and ``OUTPUT.LST``.

DSSAT-CSM writes ``OVERVIEW.OUT`` from many places: the input module composes the header of the
run (``OPHEAD``: the experiment, the treatment, the crop and the options; ``OPSOIL``: the soil
and the genetic coefficients), the crop model writes it on the planting day with its table of
the development stages and its main variables at the end (``OPVIEW``, see
`cropsimpy.crops.opview`), ``OPSTRESS`` the environment of each phase and the resource
productivity, and some modules a line when something happens (a crop that could not be
planted, a crop that failed). This module is the file those writers share: `opened` opens it
for a simulation, `write` adds lines to it while it is open.

`header_lines` composes the header of the run as ``OPHEAD`` and ``OPSOIL`` do; its first eight
lines are the short header that the daily output files carry (``HEADER``, `short_header`).
`output_list` writes ``OUTPUT.LST``, the list of the output files of the run (``OPNAMES``).

Two parts of these texts cannot be those of DSSAT: the first line of every header carries the
version of DSSAT-CSM and the date and time of the run (cropsimpy writes the version it
reproduces, `VERSION` and `VBRANCH`, and the date and time at which it ran the simulation), and
the data path of the experiment (``DATA PATH``), which cropsimpy writes empty, as DSSAT does
for an experiment in its working folder.

Fortran source: ``InputModule/OPHEAD.for`` (``OPHEAD``, ``OPSOIL``, ``HEADER``,
``CO2Header``), ``InputModule/INSOIL.for`` (the totals of the soil), ``InputModule/IPSLIN.for``,
``InputModule/IPMAN.for`` (the totals of the applications), ``InputModule/WTHSET.for`` and
``InputModule/WEATHR_Inp.for`` (the environmental modifications), ``Utilities/UTILS.for``
(``OPNAMES``, ``OUTFILES``, ``GET_CROPD``) and ``Utilities/DATES.for`` (``NAILUJ``).
"""

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import datetime

from cropsimpy.core.dates import from_yrdoy, yr_doy
from cropsimpy.core.fortran import a_fmt, f_fmt, fit, i_fmt, nint, single
from cropsimpy.core.precision import crop_real
from cropsimpy.crops.codes import CROP_NAMES
from cropsimpy.io.sol import texture_field

VERSION = (4, 8, 6, 4)  # The version of DSSAT-CSM that cropsimpy reproduces
VBRANCH = (
    "-HEAD"  # The branch that DSSAT-CSM writes after its version (that of the reference build)
)
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# Crop names, from DETAIL.CDE (GET_CROPD)
CROPD = CROP_NAMES


# ----------------------------------------------------------------------------------------------
# The file


@dataclass
class OverviewFile:
    """The lines of ``OVERVIEW.OUT``, as they are written during a run.

    ``open`` says whether the file is open: DSSAT-CSM opens it when the crop model starts its
    season through ``OPVIEW``; a line written while it is closed is lost (gfortran writes it
    to a file of another name).
    """

    lines: list[str] = field(default_factory=list)
    open: bool = False


_FILE: ContextVar[OverviewFile | None] = ContextVar("cropsimpy_overview", default=None)


@contextmanager
def opened(file: OverviewFile | None = None) -> Iterator[OverviewFile]:
    """Make ``file`` (a new one by default) the ``OVERVIEW.OUT`` of the block."""
    file = file if file is not None else OverviewFile()
    token = _FILE.set(file)
    try:
        yield file
    finally:
        _FILE.reset(token)


def open_file(file: OverviewFile) -> Token:
    """Make ``file`` the ``OVERVIEW.OUT`` of the simulation; `close_file` ends it."""
    return _FILE.set(file)


def close_file(token: Token) -> None:
    """End the ``OVERVIEW.OUT`` that `open_file` gave ``token`` for."""
    _FILE.reset(token)


def current() -> OverviewFile | None:
    """Return the ``OVERVIEW.OUT`` of the simulation that is running, if there is one."""
    return _FILE.get()


def write(*lines: str) -> None:
    """Write lines to ``OVERVIEW.OUT``, as ``WRITE (NOUTDO, ...)`` does, if it is open."""
    file = _FILE.get()
    if file is not None and file.open:
        file.lines.extend(lines)


# ----------------------------------------------------------------------------------------------
# Dates and the version


def multirun(header: list[str], run: int, yrsim: int, yrplt: int, wstat: str) -> None:
    """Update the header of a run as ``MULTIRUN`` does, in place.

    In the seasons of a seasonal run after the first, and in the runs of the seasonal,
    sequence, farm and forecast modes, DSSAT-CSM rewrites lines of the header that the input
    module wrote (``Headers``): the number of the run, the start of the simulation, the
    planting date (when ``yrplt`` is positive; columns 19 to 36, which blanks the first letter of
    ``PLANTS/m2``) and the weather station (``wstat``, the name of the weather file read last
    without its extension, when there is one).

    Fortran source: ``InputModule/OPHEAD.for`` (``HeaderMod``, ``MULTIRUN``).
    """
    for i, line in enumerate(header[1:], 1):
        if line[:4] == "*RUN":
            header[i] = f"{line[:5]:5s}{i_fmt(run % 1000, 3)}{line[8:80]}"
            break
    for i, line in enumerate(header[1:], 1):
        if line[:6] == " START":
            idys, rms = nailuj(yrsim)
            header[i] = f" STARTING DATE  : {rms} {i_fmt(idys, 2)} {i_fmt(yr_doy(yrsim)[0], 4)}"
            break
    if yrplt > 0:
        for i, line in enumerate(header[1:], 1):
            if line[:6] == " PLANT":
                idys, rms = nailuj(yrplt)
                text = f"{rms} {i_fmt(idys, 2)} {i_fmt(yr_doy(yrplt)[0], 4)}"
                header[i] = f"{line:36s}"[:18] + text + " " * 7 + line[36:]
                break
    for i, line in enumerate(header[1:], 1):
        if line[:6] == " WEATH":
            if wstat.strip():
                header[i] = f" WEATHER        : {fit(wstat, 8)}"
            break


def nailuj(yrdoy: int) -> tuple[int, str]:
    """Return the day of the month and the month (``JAN``...) of a date (``NAILUJ``)."""
    if yrdoy <= 99366:  # none of the calendar (`Undated`): the day of a month as it comes
        doy = yrdoy - int(yrdoy / 1000) * 1000
        for month, days in zip(MONTHS, (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)):
            if doy <= days:
                return doy, month
            doy -= days
    day = from_yrdoy(yrdoy)
    return day.day, MONTHS[day.month - 1]


def version_text() -> str:
    """Return the version as DSSAT-CSM writes it: ``4.8.6.004``."""
    major, minor, model, build = VERSION
    return f"{major}.{minor}.{model}.{build:03d}"


def stamp_line(now: datetime) -> str:
    """Return the first line of the header of a run (format 100 of ``OPHEAD``)."""
    return (
        f"*DSSAT Cropping System Model Ver. {version_text()} {VBRANCH}  "
        f"{MONTHS[now.month - 1]} {now.day:02d}, {now.year:4d} {now.hour:02d}:{now.minute:02d}"
        f":{now.second:02d}"
    )


def file_stamp(now: datetime) -> str:
    """Return the version and the date as ``OPSUM`` writes them at the top of its files."""
    return (
        f"DSSAT Cropping System Model Ver. {version_text()} {a_fmt(VBRANCH, 10)}    "
        f"{MONTHS[now.month - 1]} {now.day:02d}, {now.year:4d}; {now.hour:02d}:{now.minute:02d}"
        f":{now.second:02d}"
    )


# ----------------------------------------------------------------------------------------------
# The header of the run


@dataclass
class InputSoil:
    """The soil of the run as the input module reports it (``IPSOIL_Inp``, ``IPSLIN``, ``INSOIL``).

    Lists have one item per layer of the model, top first.
    """

    ds: list[float]  # Depth of the base of each layer, cm
    dlayr: list[float]  # Thickness, cm
    ll: list[float]
    dul: list[float]
    sat: list[float]
    esw: list[float]  # Extractable water, DUL - LL
    swinit: list[float]  # Initial water
    shf: list[float]  # Root growth factor
    bd: list[float]
    ph: list[float]
    ino3: list[float]  # Initial nitrate, mg N/kg
    inh4: list[float]  # Initial ammonium, mg N/kg
    oc: list[float]
    tll: float = 0.0
    tdul: float = 0.0
    tsat: float = 0.0
    tpesw: float = 0.0
    tswini: float = 0.0
    cumdep: float = 0.0
    aino3: float = 0.0  # Initial nitrate of the profile, kg N/ha
    ainh4: float = 0.0
    tsoc: float = 0.0  # Organic carbon of the profile, kg/ha
    sltx: str = "-99"  # Texture, as the header shows it


def _number(value: float | None) -> float:
    return -99.0 if value is None else value


def input_soil(soil, mesol: str, iswwat: str, iswnit: str, initial, analysis, sltx) -> InputSoil:
    """Return the soil and its initial conditions as the input module reports them.

    ``soil`` is the `cropsimpy.soil.soil.Soil` of the run, ``initial`` and ``analysis`` its
    initial conditions and soil analysis (or ``None``) and ``sltx`` the texture that the
    field of the experiment gives. The values are those of the input module, on the layers of
    the model, before the temporary file rounds them.
    """
    from cropsimpy.soil.layers import MISSING, lmatch, model_depths

    profile = [layer.slb for layer in soil.layers]

    def column(name: str) -> list[float]:
        return [_number(getattr(layer, name)) for layer in soil.layers]

    ll = column("slll")
    dul = column("sdul")
    sat = column("ssat")
    if iswwat != "N":
        for j in range(len(profile)):
            if abs(sat[j] - dul[j]) <= 0.0:
                sat[j] = single(single(dul[j]) + single(0.01))
            if abs(dul[j] - ll[j]) <= 0.0:
                ll[j] = single(single(dul[j]) - single(0.01))
    depths = model_depths(profile, mesol)
    nlayr = len(depths)

    def match_profile(values: list[float]) -> list[float]:
        # As in SOILDYN, the weighted sums go through REAL before the report rounds them.
        return lmatch(profile, values, depths, real=crop_real())

    ll = match_profile(ll)
    dul = match_profile(dul)
    sat = match_profile(sat)
    shf = match_profile(column("srgf"))
    bd = match_profile(column("sbdm"))
    oc = match_profile(column("sloc"))
    ph = match_profile(column("slhw"))

    # IPSLIN
    swinit = [MISSING] * nlayr
    ino3 = [MISSING] * nlayr
    inh4 = [MISSING] * nlayr
    if initial is not None and initial.layers:
        dlayri = [_number(layer.icbl) for layer in initial.layers]
        swinit = lmatch(dlayri, [_number(layer.sh2o) for layer in initial.layers], depths)
        inh4 = lmatch(dlayri, [_number(layer.snh4) for layer in initial.layers], depths)
        ino3 = lmatch(dlayri, [_number(layer.sno3) for layer in initial.layers], depths)
        for layer in range(nlayr):
            if iswwat != "N" and swinit[layer] < 0.0:
                swinit[layer] = dul[layer]
            if iswnit == "Y":
                if inh4[layer] < 0.0:
                    inh4[layer] = 0.01
                if ino3[layer] < 0.0:
                    ino3[layer] = 0.01

    # IPSLAN: with the nitrogen balance the soil analysis replaces the bulk density, the
    # organic carbon and the pH of the layers it covers.
    if iswnit == "Y" and analysis is not None and analysis.layers:
        sabl = [_number(layer.sabl) for layer in analysis.layers]
        for name, values, lowest in (
            ("sadm", bd, 0.0),
            ("saoc", oc, -1.0e-6),
            ("saphw", ph, 0.0),
        ):
            given = [_number(getattr(layer, name)) for layer in analysis.layers]
            if given[0] > lowest:
                matched = lmatch(sabl, given, depths)
                for layer in range(nlayr):
                    if matched[layer] > lowest:
                        values[layer] = matched[layer]

    dlayr = [depths[0]] + [depths[k] - depths[k - 1] for k in range(1, nlayr)]
    s = InputSoil(
        ds=list(depths),
        dlayr=dlayr,
        ll=ll,
        dul=dul,
        sat=sat,
        esw=[0.0] * nlayr,
        swinit=swinit,
        shf=shf,
        bd=bd,
        ph=ph,
        ino3=ino3,
        inh4=inh4,
        oc=oc,
    )
    # INSOIL
    if iswwat != "Y":
        s.swinit = list(dul)
        s.inh4 = [0.0] * nlayr
        s.ino3 = [0.0] * nlayr
    else:
        # The totals are summed in single precision, as INSOIL sums them: the extractable water
        # of a profile can fall on a tie of the decimal that the header prints.
        for layer in range(nlayr):
            if s.swinit[layer] <= 0:
                s.swinit[layer] = dul[layer]
            ll[layer], dul[layer], sat[layer] = (
                single(ll[layer]),
                single(dul[layer]),
                single(sat[layer]),
            )
            s.swinit[layer] = single(s.swinit[layer])
            s.esw[layer] = single(dul[layer] - ll[layer])
            s.cumdep = single(s.cumdep + dlayr[layer])
            s.tswini = single(s.tswini + single(s.swinit[layer] * dlayr[layer]))
            s.tpesw = single(s.tpesw + single(s.esw[layer] * dlayr[layer]))
            s.tll = single(s.tll + single(ll[layer] * dlayr[layer]))
            s.tdul = single(s.tdul + single(dul[layer] * dlayr[layer]))
            s.tsat = single(s.tsat + single(sat[layer] * dlayr[layer]))
            bd[layer] = max(0.0, bd[layer])
            ph[layer] = max(0.0, ph[layer])
            if oc[layer] <= 0.0:
                oc[layer] = -99.0
            s.ino3[layer] = max(0.0, s.ino3[layer])
            s.inh4[layer] = max(0.0, s.inh4[layer])
            if iswnit == "Y":
                if bd[layer] <= 0.0:
                    bd[layer] = 1.2
                if ph[layer] <= 0.0:
                    ph[layer] = 7.0
                # INSOIL accumulates initial mineral N in REAL before OPHEAD rounds it.
                density = single(single(bd[layer]) * single(0.1))
                kg2ppm = single(1.0 / single(density * dlayr[layer]))
                s.aino3 = single(s.aino3 + single(single(s.ino3[layer]) / kg2ppm))
                s.ainh4 = single(s.ainh4 + single(single(s.inh4[layer]) / kg2ppm))
                if oc[layer] > 1.0e-6:
                    # HUM(L) = OC(L)*1000.0 * BD(L)*DLAYR(L), added in REAL
                    hum = single(
                        single(single(single(oc[layer]) * 1000.0) * single(bd[layer]))
                        * single(dlayr[layer])
                    )
                    s.tsoc = single(s.tsoc + hum)
    # INSOIL returns before filling missing field texture when water is disabled.
    texture = f"{sltx or '-99':5.5s}"
    textures = f"{texture_field(soil) or '-99':5.5s}"
    if iswwat == "Y":
        # INSOIL moves each text to the left from its first two characters without a blank.
        # A texture of one letter that is not in the first column of its field stays where
        # it is ("   L " in TX.SOL): the test below then takes the field for a blank.
        for start in range(4):
            if " " not in texture[start : start + 2]:
                texture = f"{texture[start:]:5s}"
                break
        for start in range(4):
            if " " not in textures[start : start + 2]:
                textures = f"{textures[start:]:5s}"
                break
        if (texture[:2] == "-9" or texture[:1] == " ") and textures[:1] != " ":
            texture = textures
    s.sltx = texture
    return s


def environment_text(modification) -> str:
    """Return the environmental modifications as the header shows them (``WTHSTR``).

    ``modification`` is the first `cropsimpy.management.experiment.EnvironmentModification`
    of the level of the treatment, or ``None``.
    """
    if modification is None:
        # WTHSUM, with no modification: blank codes and zero amounts
        return "".join(f"{name} {f_fmt(0.0, 6, 2)}  " for name in _ENV_NAMES)
    m = modification
    pairs = [
        (m.edayc, m.eday),
        (m.eradc, m.erad),
        (m.emaxc, m.emax),
        (m.eminc, m.emin),
        (m.erainc, m.erain),
        (m.eco2c, m.eco2),
        (m.edewc, m.edew),
        (m.ewindc, m.ewind),
    ]
    text = ""
    for k, (name, (code, amount)) in enumerate(zip(_ENV_NAMES, pairs, strict=True)):
        decimals = 1 if k == 5 else 2  # format 80 of WEATHR_Inp: the CO2 with one decimal
        if k >= 6:
            name = name[:5]  # Format 80 uses A5 for dew point and wind speed.
        text = (
            text
            + f"{name}{fit(code or ' ', 1)}{f_fmt(0.0 if amount is None else amount, 6, decimals)}  "
        )
    return text


_ENV_NAMES = ("DAYL= ", "SRAD= ", "TMAX= ", "TMIN= ", "RAIN= ", "CO2 = ", "DEW = ", "WIND= ")


@dataclass
class HeaderInputs:
    """What ``OPHEAD`` and ``OPSOIL`` report of a run."""

    run: int
    exper: str  # Experiment code, e.g. "UFGA8201"
    cg: str  # Crop group of the experiment, e.g. "MZ"
    ename: str  # Description of the experiment
    trtno: int
    titlet: str  # Name of the treatment
    model: str  # Crop model and version, e.g. "MZCER048"
    crop: str
    vrname: str  # Cultivar name
    varty: str  # Cultivar code
    econo: str  # Ecotype code
    yrsim: int
    yrplt: int
    pltpop: float
    rowspc: float
    hdate: int  # First harvest date of the level, YRDOY (-99)
    wsta: str
    pedon: str  # Soil id
    sldesc: str
    soil: InputSoil
    salb: float
    u: float
    slnf: float
    cn2: float
    swcon: float
    slpf: float
    switches: dict[str, str]  # Options of the simulation controls (ISWITCH)
    nswitch: int
    totapw: float = 0.0  # Irrigation reported, mm
    napw: int = 0  # Irrigations reported
    dsoil: float = -99.0  # Management depth of the automatic irrigation, cm
    thetac: float = -99.0  # Threshold of the automatic irrigation, %
    totnap: float = 0.0  # N of the fertilizer applications reported, kg/ha
    nfert: int = 0
    soilnx: float = -99.0  # Automatic fertilization: amount, depth, threshold
    dsoiln: float = -99.0
    soilnc: float = -99.0
    icres: float = 0.0  # Initial surface residue, kg/ha
    resamt: float = 0.0  # Residue applications reported, kg/ha
    nares: int = 0
    wthstr: str = ""  # Environmental modifications
    co2: float | None = None  # CO2 at the start of the season (CO2Header), vpm, if it had one
    rnmode: str = "C"
    rotnum: int = 0  # Component of a sequence, which names the treatment in its header
    coefficients: dict[str, float] = field(default_factory=dict)  # Of the cultivar
    # Of a cultivar file of CERES wheat or CROPSIM: the codes in the order of its cells, the line
    # of its header and what follows the cells that IPVAR reads
    cultivar_row: tuple[tuple[str, ...], str, str] | None = None


def short_header(inputs: HeaderInputs, now: datetime) -> list[str]:
    """Return the first eight lines of the header of a run (``OPHEAD``, ``RUNINIT``)."""
    model = inputs.model
    trt = f"{fit(inputs.titlet, 25)} {fit(model, 8)}"
    if " " not in model:
        model_line = f" MODEL          : {fit(model, 8)} - {fit(CROPD.get(inputs.crop, ''), 16)}"
    else:
        model_line = "  "  # WRITE(HEADER(4),*) " "
    # OPHEAD: the header names the component of a sequence as its treatment.
    number = inputs.rotnum if inputs.rnmode in ("F", "Q") else inputs.trtno
    return [
        stamp_line(now),
        " ",
        (
            f"*RUN {i_fmt(inputs.run % 1000, 3)}        : {trt} {fit(inputs.exper, 8)}"
            f"{i_fmt(inputs.trtno, 5)}"
        ),
        model_line,
        f" EXPERIMENT     : {fit(inputs.exper, 8)} {fit(inputs.cg, 2)} {fit(inputs.ename, 50)}",
        " DATA PATH      : ",
        f" TREATMENT{i_fmt(number % 1000, 3)}   : {trt}",
        " ",
    ]


def header_lines(inputs: HeaderInputs, now: datetime) -> list[str]:
    """Return the lines of the header of a run in ``OVERVIEW.OUT`` (``OPHEAD``, ``OPSOIL``).

    They are the lines that ``HEADER`` writes, with their trailing blanks removed.
    """
    s = inputs.switches
    lines = short_header(inputs, now)
    lines.append(" ")
    lines.append(
        f" CROP           : {fit(CROPD.get(inputs.crop, ''), 16)} CULTIVAR :"
        f"{fit(inputs.vrname, 16).rjust(17)} ECOTYPE :{fit(inputs.econo, 6)}"
    )
    ipyrs = yr_doy(inputs.yrsim)[0]
    idys, rms = nailuj(inputs.yrsim)
    lines.append(f" STARTING DATE  : {rms} {i_fmt(idys, 2)} {i_fmt(ipyrs, 4)}")
    ipyrp, iplt = yr_doy(inputs.yrplt) if inputs.yrplt > 0 else (0, -99)
    if iplt <= 366 and s["iplti"] == "R" and inputs.yrplt > 0:
        idyp, rmp = nailuj(inputs.yrplt)
        lines.append(
            f" PLANTING DATE  : {rmp} {i_fmt(idyp, 2)} {i_fmt(ipyrp, 4)}      PLANTS/m2 :"
            f"{f_fmt(single(inputs.pltpop), 8, 1)}    ROW SPACING :"
            f"{f_fmt(single(inputs.rowspc), 5, 0)}cm "
        )
    else:
        lines.append(
            f" PLANTING DATE  : AUTOMATIC PLANTING PLANTS/m2 :"
            f"{f_fmt(single(inputs.pltpop), 5, 1)}     ROW SPACING :"
            f"{f_fmt(single(inputs.rowspc), 5, 0)}cm "
        )
    if s["ihari"] == "R" and inputs.rnmode not in "FQNY":
        hyr = yr_doy(inputs.hdate)[0]
        hday, hmon = nailuj(inputs.hdate) if inputs.hdate > 0 else (0, "   ")
        lines.append(f" HARVEST DATE   : {hmon} {i_fmt(hday, 2)} {i_fmt(hyr, 4)}")
    lines.append(f" WEATHER        : {fit(inputs.wsta, 4)}   {i_fmt(ipyrs, 4)}")
    soil = inputs.soil
    lines.append(
        f" SOIL           : {fit(inputs.pedon, 10)}     TEXTURE : {fit(soil.sltx, 5)} - "
        f"{fit(inputs.sldesc, 25)}"
    )
    iswwat = s["iswwat"]
    iirri = s["iirri"]
    if iswwat != "N":
        if inputs.rnmode not in "FQ" or inputs.run == 1:
            lines.append(
                f" SOIL INIT COND : DEPTH:{i_fmt(nint(soil.cumdep), 3)}cm EXTR. H2O:"
                f"{f_fmt(single(soil.tpesw * 10), 5, 1)}mm  NO3:{f_fmt(soil.aino3, 5, 1)}kg/ha  NH4:"
                f"{f_fmt(soil.ainh4, 5, 1)}kg/ha"
            )
        if iirri in ("R", "D"):
            if iirri == "R":
                lines.append(" WATER BALANCE  : IRRIGATE ON REPORTED DATE(S)")
            else:
                lines.append(" WATER BALANCE  : IRRIGATE ON REPORTED DAP")
            lines.append(
                f" IRRIGATION     : {i_fmt(nint(inputs.totapw), 8)} mm IN "
                f"{i_fmt(inputs.napw, 5)} APPLICATIONS"
            )
        elif iirri in ("A", "F"):
            if iirri == "A":
                lines.append(" WATER BALANCE  : AUTOMATIC IRRIGATION - REFILL PROFILE")
            else:
                lines.append(" WATER BALANCE  : AUTOMATIC IRRIGATION - FIXED AMOUNT")
            lines.append(
                f" IRRIGATION     : AUTOMATIC [SOIL DEPTH:{f_fmt(single(inputs.dsoil / 100.0), 5, 2)} m "
                f"{f_fmt(inputs.thetac, 3, 0)}%]"
            )
        elif iirri in ("E", "T"):
            if iirri == "E":
                lines.append(" WATER BALANCE  : ET AUTO IRRIGATION - REFILL PROFILE")
            else:
                lines.append(" WATER BALANCE  : ET AUTOMATIC IRRIGATION - FIXED AMOUNT")
            lines.append(f" IRRIGATION     : AUTOMATIC [ET ACCUM:{f_fmt(inputs.dsoil, 5, 2)} mm ]")
        elif iirri == "N":
            lines.append(" WATER BALANCE  : RAINFED")
            lines.append(" IRRIGATION     : NOT IRRIGATED")
    else:
        lines.append(" WATER BALANCE  : NOT SIMULATED ; NO H2O-STRESS")
        lines.append(" IRRIGATION     :")

    iswnit = s["iswnit"]
    if iswnit == "Y":
        if s["iswsym"] == "Y":
            lines.append(" NITROGEN BAL.  : SOIL-N, N-UPTAKE & DYNAMIC N-FIXATION SIMULATION")
        elif s["iswsym"] == "U":
            lines.append(" NITROGEN BAL.  : SOIL-N, N-UPTAKE & UNLIMITED N-FIXATION SIMULATION")
        elif s["iswsym"] == "N":
            lines.append(" NITROGEN BAL.  : SOIL-N & N-UPTAKE SIMULATION; NO N-FIXATION")
    else:
        lines.append(" NITROGEN BAL.  : NOT SIMULATED ; NO N-STRESS")
        lines.append(" N-FERTILIZER   :")
        lines.append(" RESIDUE/MANURE :")
    if iswnit == "Y":
        iferi = s["iferi"]
        if iferi in ("R", "D"):
            nnfert = 0 if inputs.totnap == 0 and inputs.nfert >= 1 else inputs.nfert
            lines.append(
                f" N-FERTILIZER   : {i_fmt(nint(inputs.totnap), 8)} kg/ha IN "
                f"{i_fmt(nnfert, 5)} APPLICATIONS"
            )
        elif iferi in ("A", "F"):
            lines.append(
                f" N-FERTILIZER   : AUTO APPLICATIONS {f_fmt(inputs.soilnx, 5, 0)} kg/ha AT "
                f"{f_fmt(inputs.dsoiln, 6, 2)} cm AND{f_fmt(inputs.soilnc, 5, 2)} % STRESS"
            )
        elif iferi == "N":
            lines.append(" N-FERTILIZER   : NO N-FERTILIZER APPLIED")
        lines.append(
            f" RESIDUE/MANURE : INITIAL : {i_fmt(nint(inputs.icres), 5)} kg/ha ;"
            f"{i_fmt(nint(inputs.resamt), 8)} kg/ha IN {i_fmt(inputs.nares, 5)} APPLICATIONS"
        )
    wthstr = fit(inputs.wthstr, 120)
    if wthstr.rstrip():
        lines.append(f" ENVIRONM. OPT. : {wthstr[:60]}")
        lines.append(f"{'':18s}{wthstr[60:120]}")
    lines.append(
        f" SIMULATION OPT : WATER   :{iswwat}  NITROGEN:{iswnit}  N-FIX:{s['iswsym']}  PHOSPH :"
        f"{s['iswpho']}  PESTS  :{s['iswdis']}"
    )
    lines.append(
        f"{'':18s}PHOTO   :{s['mepho']}  ET      :{s['meevp']}  INFIL:{s['meinf']}  HYDROL :"
        f"{s['mehyd']}  SOM    :{s['mesom']}"
    )
    co2_line = (
        f"{'':18s}CO2     :{s['ico2']}  NSWIT   :{i_fmt(inputs.nswitch, 1)}  EVAP :"
        f"{s['mesev']}  SOIL   :{s['mesol']}  STEMP  :{s['metmp']}"
    )
    # CO2VAL calls CO2Header only after reading the monthly concentrations, and WEATHR does not
    # call CO2VAL in a season that has no weather to start with.
    if s["ico2"] == "M" and inputs.co2 is not None:
        co2_line = f"{co2_line[:21]}{i_fmt(nint(inputs.co2), 4)}ppm{fit(co2_line, 80)[28:80]}"
    lines.append(co2_line)
    lines.append(
        f" MANAGEMENT OPT : PLANTING:{s['iplti']}  IRRIG   :{iirri}  FERT :{s['iferi']}  RESIDUE:"
        f"{s['iresi']}  HARVEST:{s['ihari']}  "
    )
    lines.append(f"{'':18s}WEATHER :{s['mewth']}  TILLAGE :{s['iswtil']}")
    lines.extend(_opsoil(inputs))
    return [line.rstrip() for line in lines]


def _opsoil(inputs: HeaderInputs) -> list[str]:
    """Return the soil and the genetic coefficients of the header (``OPSOIL``)."""
    lines: list[str] = []
    soil = inputs.soil
    if inputs.rnmode not in "FQ" or inputs.run == 1:
        lines += [" ", "*SUMMARY OF SOIL AND GENETIC INPUT PARAMETERS", " "]
        if inputs.switches["iswwat"] != "N":
            lines += [
                "   SOIL LOWER UPPER   SAT  EXTR  INIT   ROOT   BULK     pH    NO3    NH4    ORG",
                "  DEPTH LIMIT LIMIT    SW    SW    SW   DIST   DENS                          C",
                "   cm   cm3/cm3    cm3/cm3    cm3/cm3         g/cm3         ugN/g  ugN/g     %",
                "-" * 79,
            ]
            for k in range(len(soil.ds)):
                text = f"{i_fmt(nint(soil.ds[k] - soil.dlayr[k]), 3)}-{i_fmt(nint(soil.ds[k]), 3)}"
                for value in (soil.ll, soil.dul, soil.sat, soil.esw, soil.swinit):
                    text = text + " " + f_fmt(single(value[k]), 5, 3)
                for value in (soil.shf, soil.bd, soil.ph, soil.ino3, soil.inh4, soil.oc):
                    text = text + " " + f_fmt(single(value[k]), 6, 2)
                lines.append(text)
            lines.append(" ")
            totals = "".join(
                f_fmt(value, 6, 1)
                for value in (soil.tll, soil.tdul, soil.tsat, soil.tpesw, soil.tswini)
            )
            lines.append(
                f"TOT-{i_fmt(nint(soil.ds[-1]), 3)}{totals}  <--cm   -  kg/ha-->"
                f"{f_fmt(soil.aino3, 7, 1)}{f_fmt(soil.ainh4, 7, 1)}{i_fmt(nint(soil.tsoc), 7)}"
            )
            lines.append(
                f"SOIL ALBEDO    :{f_fmt(inputs.salb, 5, 2)}      EVAPORATION LIMIT :"
                f"{f_fmt(inputs.u, 5, 2)}         MIN. FACTOR  :{f_fmt(inputs.slnf, 5, 2)}"
            )
            lines.append(
                f"RUNOFF CURVE # :{f_fmt(inputs.cn2, 5, 2)}      DRAINAGE RATE     :"
                f"{f_fmt(inputs.swcon, 5, 2)}         FERT. FACTOR :{f_fmt(inputs.slpf, 5, 2)}"
            )
            lines.append(" ")
    else:
        lines += ["*SUMMARY OF GENETIC INPUT PARAMETERS", " "]
    lines.append(
        f" {fit(CROPD.get(inputs.crop, ''), 16)} CULTIVAR: {fit(inputs.varty, 6)}-"
        f"{fit(inputs.vrname, 16)}   ECOTYPE: {fit(inputs.econo, 6)}"
    )
    c = {code: single(value) for code, value in inputs.coefficients.items()}
    model = inputs.model[:5]

    def by_place(names: str) -> None:
        """Give the names of IPVAR to the cells, whose codes the header may have in another order."""
        if inputs.cultivar_row is not None:
            places = [c.get(code, -99.0) for code in inputs.cultivar_row[0]]
            c.update(zip(names.split(), places))

    if model in ("MZCER", "MZIXM"):
        extra1 = extra2 = ""
        if model == "MZIXM":
            from cropsimpy.crops.mzixm import leaf_parameters

            _, ax, lx = leaf_parameters(c)
            extra1 = f"  AX     :{f_fmt(ax, 6, 1)}"
            extra2 = f"  LX     :{f_fmt(lx, 6, 1)}"
        lines.append(
            f" P1     :{f_fmt(c['P1'], 7, 2)}  P2     :{f_fmt(c['P2'], 7, 4)}"
            f"  P5     :{f_fmt(c['P5'], 7, 2)}{extra1}"
        )
        lines.append(
            f" G2     :{f_fmt(c['G2'], 7, 2)}  G3     :{f_fmt(c['G3'], 7, 3)}"
            f"  PHINT  :{f_fmt(c['PHINT'], 7, 3)}{extra2}"
        )
    elif model == "SGCER":
        # OPHEAD formats 902, 1002 and 1010 use the original cultivar, before
        # OPTEMPY2K rounds G2 and the other values passed to SG_CERES.
        lines.append(
            f" P1     :{f_fmt(c['P1'], 5, 1)}  P2O    :{f_fmt(c['P2O'], 5, 2)}"
            f"  P2R    :{f_fmt(c['P2R'], 6, 1)}  P5     :{f_fmt(c['P5'], 6, 2)}"
        )
        lines.append(
            f" G1     :{f_fmt(c['G1'], 5, 1)}  G2     :{f_fmt(c['G2'], 5, 2)}"
            f"  PHINT  :{f_fmt(c['PHINT'], 6, 2)}  P3     :{f_fmt(c['P3'], 6, 1)}"
            f"  P4    :{f_fmt(c['P4'], 6, 1)}"
        )
        if c.get("PBASE", 0.0) > single(0.01) and c.get("PSAT", 0.0) > single(0.01):
            lines.append(f" PBASE  :{f_fmt(c['PBASE'], 6, 2)}  PSAT   :{f_fmt(c['PSAT'], 6, 2)}")
    elif model == "RICER":
        # OPHEAD formats 906 and 1006
        lines.append(
            f" P1     :{f_fmt(c['P1'], 6, 1)}  P2R    :{f_fmt(c['P2R'], 6, 1)}"
            f"  P5     :{f_fmt(c['P5'], 6, 1)}  P2O    :{f_fmt(c['P2O'], 6, 1)}"
        )
        lines.append(
            f" G1     :{f_fmt(c['G1'], 6, 1)}  G2     :{f_fmt(c['G2'], 6, 4)}"
            f"  G3     :{f_fmt(c['G3'], 6, 2)}  THOT   :{f_fmt(c['THOT'], 6, 1)}"
            f"  TCLDP  :{f_fmt(c['TCLDP'], 6, 1)}  TCLDF  :{f_fmt(c['TCLDF'], 6, 1)}"
        )
    elif model == "PTSUB":
        # OPHEAD formats 905 and 1005
        lines.append(f" G2     :{f_fmt(c['G2'], 7, 2)}  G3     :{f_fmt(c['G3'], 7, 4)}")
        lines.append(
            f" PD     :{f_fmt(c['PD'], 7, 2)}  P2     :{f_fmt(c['P2'], 7, 3)}"
            f"  TC     :{f_fmt(c['TC'], 7, 3)}"
        )
    elif model == "CRGRO" and inputs.crop != "FA":
        # OPHEAD: format 851 (SDPDVR with two decimals) for the grain legumes, 852 (one
        # decimal) for the other crops of CROPGRO; a crop in neither list has only the last
        # line. The lists are searched as text (INDEX), as OPHEAD does.
        if inputs.crop in "BG,BN,CH,CP,FB,GB,LT,PE,PN,PP,SB,VB":
            seed_digits = 2
        elif inputs.crop in "AM,BC,BH,BM,BR,CB,CI,CN,CO,CU,FX,GY,NP,PR,QU,SF,SR,SU,TM,CV,HM,CM":
            seed_digits = 1
        else:
            seed_digits = None
        if seed_digits is not None:
            lines.append(
                f" CSDVAR :{f_fmt(c['CSDL'], 5, 2)}  PPSEN  :{f_fmt(c['PPSEN'], 5, 2)}"
                f"  EMG-FLW :{f_fmt(c['EM-FL'], 5, 2)}  FLW-FSD:{f_fmt(c['FL-SD'], 5, 2)}"
                f"  FSD-PHM :{f_fmt(c['SD-PM'], 6, 2)}"
            )
            lines.append(
                f" WTPSD  :{f_fmt(c['WTPSD'], 5, 3)}"
                f"  SDPDVR :{f_fmt(c['SDPDV'], 5, seed_digits)}"
                f"  SDFDUR  :{f_fmt(c['SFDUR'], 5, 2)}  PODDUR :{f_fmt(c['PODUR'], 5, 2)}"
                f"  XFRUIT  :{f_fmt(c['XFRT'], 6, 2)}"
            )
        lines.append(
            f" THRESH :{f_fmt(c['THRSH'], 5, 1)}  SDPRO  :{f_fmt(c['SDPRO'], 5, 3)}"
            f"  SDLIP   :{f_fmt(c['SDLIP'], 5, 3)}"
        )
    elif model == "CSCRP" and inputs.crop in ("WH", "BA"):
        # OPHEAD.for:669-687, with GNOWT read from the G#WTS column of the cultivar.
        by_place(
            "P1 P2 P3 P4 P5 P6 P7 P8 VREQ VBASE VEFF PPS1 PPS2 PHINT LA1S LAFV LAFR SHWTS G#WTS GWTS"
        )
        for heading, precisions in [
            (
                "  VREQ VBASE  VEFF  PPS1  PPS2    P1    P2    P3    P4    P5    P6    P7    P8",
                (1, 1, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1),
            ),
            (" GNOWT  GWTS SHWTS PHINT  LA1S  LAFV  LAFR", (1, 1, 2, 1, 2, 2, 2)),
        ]:
            lines.append(heading)
            codes = heading.replace("GNOWT", "G#WTS").split()
            lines.append(
                "".join(
                    f_fmt(c.get(code, -99.0), 6, digits)
                    for code, digits in zip(codes, precisions, strict=True)
                )
            )
    elif model == "CSCER":
        by_place("P1V P1D P5 G1 G2 G3 PHINT")
        lines.append("   P1V   P1D    P5    G1    G2    G3 PHINT")
        text = "".join(" " + f_fmt(c[code], 5, 1) for code in ("P1V", "P1D", "P5", "G1", "G2"))
        lines.append(f"{text} {f_fmt(c['G3'], 5, 2)} {f_fmt(c['PHINT'], 5, 1)}")
    if inputs.cultivar_row is not None and model in ("CSCER", "CSCRP"):
        start, pairs = (29, 5) if model == "CSCER" else (149, 3)
        lines += rest_of_the_cultivar(inputs.cultivar_row, start, pairs)
    return lines


def rest_of_the_cultivar(row: tuple, start: int, pairs: int) -> list[str]:
    """What follows the cells of a cultivar of CERES wheat or CROPSIM, below its header.

    OPHEAD takes the header from the column of the first cell in CERES (``start``), not from that
    of the text, whose codes are then others.
    """
    _, heading, text = row
    heading = heading[:23].ljust(23) + heading[30:]  # Without the column of the experiment
    length = max((n for n, x in enumerate(text, 1) if "!" <= x <= "~"), default=0)  # LenString
    lines = []
    if length:
        for k in range(0, 78 * pairs, 78):
            lines.append(heading[k + start : k + start + 78].rstrip(" "))
            lines.append(text[k : k + 78].rstrip(" "))
            if k + 78 > length:
                break
    return lines


# ----------------------------------------------------------------------------------------------
# OUTPUT.LST


# The output files that DSSAT-CSM knows, in the order of OUTPUT.CDE: name, code of the
# alternative name (FNAME), description.
OUTPUT_CDE: tuple[tuple[str, str, str], ...] = (
    ("Chemical.OUT", "CH", "Daily chemical applications output file"),
    ("ET.OUT", "EB", "Daily soil-plant-atmosphere output file"),
    ("ETPhot.OUT", "PH", "Daily evapotranspiration output file"),
    ("FloodN.OUT", "FN", "Daily flood water nitrogen output file"),
    ("FloodW.OUT", "FL", "Daily flood management output file"),
    ("MgmtOps.OUT", "MO", "Daily management operations output file"),
    ("Pest.OUT", "PS", "Daily pest and disease damage output file"),
    ("PlantC.OUT", "PC", "Daily plant carbon output file"),
    ("PlantGro.OUT", "PG", "Daily plant growth output file"),
    ("PlantN.OUT", "PN", "Daily plant nitrogen output file"),
    ("PlantP.OUT", "PP", "Daily plant phosphorus output"),
    ("SoilDyn.OUT", "", "Daily soil dynamics output file (temp)"),
    ("SoilNi.OUT", "SN", "Daily inorganic soil N output file"),
    ("SoilOrg.OUT", "SC", "Daily soil carbon output file"),
    ("SoilPi.OUT", "SP", "Daily inorganic soil phosphorus output file"),
    ("SoilKi.OUT", "SK", "Daily inorganic soil potassium output file"),
    ("SoilTemp.OUT", "TS", "Daily soil temperature output file"),
    ("SoilWat.OUT", "SW", "Daily soil water output file"),
    ("SOMLITC.OUT", "LC", "Daily soil organic matter carbon output file"),
    ("SOMLITN.OUT", "LN", "Daily soil organic matter nitrogen output file"),
    ("SOMLITP.OUT", "LP", "Daily soil organic matter phosphorus output file"),
    ("Weather.OUT", "WE", "Daily weather output file"),
    ("FreshWt.OUT", "", "Daily fresh fruit weight"),
    ("Mulch.OUT", "", "Daily surface mulch output file"),
    ("PrimaryStalk.OUT", "", "Casupro sugarcane output"),
    ("CSP_SENES.OUT", "", "Casupro sugarcane output"),
    ("CSP_PHOTO.OUT", "", "Casupro sugarcane output"),
    ("CSP_GrowCane.OUT", "", "Casupro sugarcane output"),
    ("CSP_PHEN.OUT", "", "Casupro sugarcane output"),
    ("PlantKg.OUT", "", "Casupro sugarcane output"),
    ("Generic.OUT", "", "Generic (temporary) output file"),
    ("GHG.OUT", "", "Greenhouse gas emissions report"),
    ("N2O.OUT", "NO", "Soil N2O and N2 daily emissions output"),
    ("Methane.OUT", "MT", "Methane emissions daily output file"),
    ("Potential.OUT", "", "Water potential - daily"),
    ("PlantGr2.OUT", "G2", "Wheat and barley specific output file"),
    ("PlantGrf.OUT", "GF", "Wheat and barley specific output file"),
    ("Potential.OUT", "", "Water potential - daily"),
    ("Dormancy.OUT", "", "Forage daylength signal for stolon daily output"),
    ("PlantMob.OUT", "", "Forage plant mobilization and refill of storage"),
    ("Storage.OUT", "", "Forage storage organ characteristics daily output"),
    ("SoilWater.OUT", "", "Daily soil water output file by layer"),
    ("plantgro.csv", "", "Daily plant growth output file in CSV format"),
    ("plantn.csv", "", "Daily plant nitrogen output file in CSV format"),
    ("evaluate.csv", "", "Evaluation output file (simulated vs. measured)"),
    ("plantc.csv", "", "Daily plant carbon output file in CSV format"),
    ("plantgr2.csv", "", "Daily plant growth output file in CSV format"),
    ("plantgrf.csv", "", "Daily plant growth output file in CSV format"),
    ("soilwat.csv", "", "Daily soil water output file in CSV format"),
    ("soiltemp.csv", "", "Daily soil temperature output file in CSV format"),
    ("et.csv", "", "Daily soil-plant-atmosphere output file in CSV"),
    ("soilni.csv", "", "Daily inorganic soil N output file in CSV format"),
    ("weather.csv", "", "Daily weather output file in CSV format"),
    ("soilorg.csv", "", "Daily soil carbon output file in CSV format"),
    ("etphot.csv", "", "Daily evapotranspiration output file in CSV"),
    ("mulch.csv", "", "Daily surface mulch output file in CSV format"),
    ("plantp.csv", "", "Daily plant phosphorus output in CSV format"),
    ("soilpi.csv", "", "Daily inorganic soil phosphorus output file, CSV"),
    ("n2o.csv", "", "Daily N2O output file, CSV"),
    ("Evaluate.OUT", "EV", "Evaluation output file (simulated vs. measured)"),
    ("MgmtEvent.OUT", "ME", "Management event output file"),
    ("MulWatBal.OUT", "", "Mulch water balance file"),
    ("OVERVIEW.OUT", "OV", "Seasonal overview output file"),
    ("PlantCBal.OUT", "", "Not currently operational"),
    ("PlantNBal.OUT", "", "Plant nitrogen balance"),
    ("PlantPBal.OUT", "", "Plant phosphorus balance"),
    ("Plantsum.OUT", "", "Not currently operational"),
    ("SoilCBal.OUT", "", "Seasonal soil carbon balance"),
    ("SoilCBalSum.OUT", "", "Soil C balance summary"),
    ("SoilKBal.OUT", "", "Seasonal soil potassium balance"),
    ("SoilNBalSum.OUT", "", "Soil N balance summary"),
    ("SoilNiBal.OUT", "", "Seasonal inorganic soil N balance"),
    ("SoilNoBal.OUT", "", "Seasonal organic soil N balance"),
    ("SoilPBalSum.OUT", "", "Soil P balance summary"),
    ("SoilPiBal.OUT", "", "Seasonal inorganic soil P balance"),
    ("SoilPoBal.OUT", "", "Seasonal organic soil P balance"),
    ("SoilWatBal.OUT", "", "Seasonal & daily soil water balance"),
    ("SWBalSum.OUT", "", "Seasonal summary soil water balance"),
    ("Summary.OUT", "SU", "Seasonal summary output file"),
    ("EnvSum.OUT", "ES", "Environmental seasonal summary"),
    ("FORAGE.OUT", "FH", "Forage harvest output file"),
    ("summary.csv", "", "Summary output file in CSV format"),
    ("Version.OUT", "", "Version number for simulation"),
    ("ERROR.OUT", "", "Error messages"),
    ("INFO.OUT", "", "Information output file"),
    ("SOMLIT1.OUT", "", "Detailed Century SOM output"),
    ("TEMP.bat", "", ""),
    ("WARNING.OUT", "", "Warning messages"),
    ("WORK.OUT", "", "CSCER, CSP information output file"),
    ("LUN.LST", "", "List of output files generated"),
    ("CCSUMMRY.OUT", "CC", "Climate change summary output file"),
    ("ETSUMMRY.OUT", "ET", "extended summary output file"),
    ("PlantGr_Det.OUT", "", "Detailed phytomeric outputs"),
    ("Canopy_Phot.OUT", "", "Layered canopy photosynthesis outputs"),
    ("Crop_Stress.OUT", "", "Crop abiotic stress factors"),
)


def output_list(written: Collection[str], fname: str = "OVERVIEW") -> str:
    """Return ``OUTPUT.LST``: the output files that a run wrote, with their descriptions.

    ``written`` holds the names of the files (``OVERVIEW.OUT``...). ``fname`` is the base of
    the alternative names of the files, the experiment code when the simulation controls ask
    for them (``FNAME = Y``), ``OVERVIEW`` otherwise (``OPNAMES``).
    """
    lines = ["*Output file list", "", "@FILENAME          DESCRIPTION"]
    for name, opcode, description in OUTPUT_CDE:
        if name not in written:
            continue
        if fname != "OVERVIEW" and opcode:
            lines.append(f"{fit(f'{fname}.O{opcode}', 12)}     {fit(description, 50)}")
        else:
            lines.append(f"{fit(name, 16)}   {fit(description, 50)}")
    return "\n".join(lines) + "\n"
