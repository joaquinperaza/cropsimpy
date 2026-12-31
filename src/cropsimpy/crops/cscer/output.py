"""The outputs of the CERES wheat and barley model (``CER_Output``).

``CER_Output`` writes, besides ``PlantGro.OUT`` and ``PlantN.OUT`` (`Cscer.daily_output` and
`Cscer.daily_output_n`), these files:

| File            | What it holds                                                   | Written with      |
| --------------- | --------------------------------------------------------------- | ----------------- |
| `PlantGr2.OUT`  | Daily: stage, leaf area produced and senesced, height, roots by layer | `GROUT`, not `VBOSE = 0` |
| `PlantGrf.OUT`  | Daily: the factors that limit development and growth           | `GROUT`, not `VBOSE = 0` |
| `Plantsum.OUT`  | One line a run: dates, yield, N                                 | `SUMRY`, or `VBOSE = A` |
| `Leaves.OUT`    | The size of each leaf of the main stem, and its stresses       | `VBOSE = Y` or `A` |
| `Measured.OUT`  | The FileT of the treatment, with days after planting and sowing | `GROUT`, or `VBOSE = D`, `A` |
| `Evaluate.OUT`  | One line a run: simulated and measured values                  | `OVVEW`, or `VBOSE = A` |
| `OVERVIEW.OUT`  | The stages, the main variables against the measured ones, the environment and stresses of each phase, the productivity of the resources, the yield | `OVVEW = Y`, or `VBOSE = A` |
| `Plantres.OUT`  | One line a run: simulated responses                             | `VBOSE = D` or `A` |
| `Plantrem.OUT`  | One line a run: the same, measured                             | `VBOSE = D` or `A` |
| `Plantera.OUT`  | One line a run: errors of the simulated values, % of them      | `VBOSE = A`        |
| `Plantert.OUT`  | Errors of the daily values against the FileT                   | `VBOSE = A`        |

The daily files are written from the day of sowing; the others on the day the crop is
harvested or fails, or, when the management module ends the season, at its end, with a note in
``OVERVIEW.OUT`` that the run ended early. A crop that is never sown writes none of them.

The measured values come from the FileA of the experiment, "either directly or by calculation
from other variables" (``OVERVIEW.OUT``): the yield from the harvested product and the
harvest percentage, the canopy from the grain and the vegetative weights and back, the harvest
index, the unit weight of the grain from the yield and the grain number, and the like, as
`harvest_outputs` translates them. DSSAT-CSM reads the FileA itself (``READA_Y4K``); here the
measurements come as the rows of the FileA and the FileT that
`cropsimpy.io.observed.read_observed` returns.

Quirks of DSSAT-CSM that are reproduced:

- The days after planting of the measured dates are computed twice in some files: ``Dapcalc``
  takes the day after planting that ``CSTIMDIF`` gave as a date (``Plantrem.OUT``,
  ``Plantera.OUT``). ``Dapcalc`` also changes the sowing date of the crop to its day of the
  year when ``OVERVIEW.OUT`` is written, so that its days after planting print as 365.
- The measured anthesis keeps its value from the run before when there is no FileA: 0 in the
  first run.
- The leaf number at maturity of the FileA (``L#SM``) is always overwritten by ``LNOSM``, the
  vegetative N concentration (``VN%M``) by ``VNCD``, and the grain N concentration (``GN%M``)
  by ``HN%M``: they are missing unless those columns are given (the grain N concentration is
  then computed from the grain N and the yield).
- ``Plantert.OUT`` reads ``Measured.out``, which on a system whose file names are case
  sensitive is not ``Measured.OUT``: an empty file, so the file has its header and no line.

Two things of ``Measured.OUT`` come from the text of the FileT, which the rows do not keep: the
title of each table (``*DATA(T):``, from the title of the FileT), and the lines that DSSAT
writes for the blank lines of the FileT that follow the lines of the treatment (a blank line
keeps the treatment of the line before it). `CerHarvest.measured` holds the rows of the
treatment, with their days after planting (``DAP``) and after the start of the simulation
(``DAS``).

Fortran source: ``Plant/CERES-Wheat_Barley/CER_Output.for``; ``Utilities/CSUTS.for``
(``Csopline``, ``Calendar``, ``Dapcalc``, ``CSTIMDIF``) and ``Utilities/READS.for``
(``READA_Y4K``, ``READA_Dates``).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from cropsimpy.core.dates import to_yrdoy, y4k_doy, yr_doy
from cropsimpy.core.fortran import f_fmt, fit, i_fmt, nint, nint4, single, tab
from cropsimpy.core.messages import info
from cropsimpy.crops.cscer.state import State
from cropsimpy.io.observed import file_lines, filea_table, real_of

NOT_REACHED = 9999999  # Placeholder date of a stage that has not been reached.

# Headings of the FileA for the measured data (OLAB of CSCER.for), index 1 to 40.
OLAB = [
    "",
    *("ADAT", "MDAT", "HWAM", "H#AM", "HWUM", "H#UM", "CWAM", "LAIX", "HIAM", "GNAM"),
    *("CNAM", "GN%M", "CWAA", "CNAA", "L#SM", "EDAT", "HWAH", "GWUM", "BWAH", "T#AM"),
    *("VNAM", "LNCA", "HN%M", "VN%M", "VN%D", "VNCD", "LNOSM", "DRDAT", "TSDAT", "A1DAT"),
    *("LLDAT", "SPDAT", "JDAT", "GS059", "BWAM"),
    *[""] * 5,
]
# READA_Y4K reads some columns of the FileA under another name.
_FILEA_ALIASES = {
    "R5AT": "PDFT",
    "PDFD": "PDFT",
    "BWAH": "BWAM",
    "HWAH": "HWAM",
    "CWAH": "CWAM",
    "HDAT": "R8AT",
}

_MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass
class CerOutputMemory:
    """Variables of ``CER_Output`` that outlive a run (``SAVE``), for the runs of a session.

    A simulation gets a new one; the runs of a session share one. (The variables of the state
    of the crop that outlive a run are those of `cropsimpy.crops.cscer.saved`.)
    """

    excodep: str = " "  # Experiment of the run before
    evalout: int = 0  # Lines written to Evaluate.OUT for the experiment
    evheadnm: int = 0  # Headings written to Evaluate.OUT
    pldayp: int = 0  # Planting day of the run before (Plantres.OUT)
    adapm: int = 0  # Measured anthesis, days after planting: kept when there is no FileA
    hnumgm: float = 0.0  # Grains per shoot: kept when there are no shoots
    dapwrite: str = ""  # The days after planting or sowing last written (Measured.OUT)
    cflhead: str = "N"  # Plantert.OUT still has to get its heading
    # DMP_Rain, GrP_Rain, DMP_ET... GrP_NUpt: the productivity of the resources last worked out
    productivity: tuple[float, ...] = (0.0,) * 12


@dataclass
class CerHarvest:
    """The end-of-season files of ``CER_Output``, as one run gives them.

    Each file is in the form of `cropsimpy.core.simulation.SimulationResult`: a dictionary
    for a file of one line a run, keyed by the codes of the file's header; a list of
    dictionaries for a table; the lines of text of ``OVERVIEW.OUT``.
    """

    plant_sum: dict[str, Any] = field(default_factory=dict)  # Plantsum.OUT
    leaves: dict[str, Any] = field(default_factory=dict)  # Leaves.OUT
    measured: list[dict[str, Any]] = field(default_factory=list)  # Measured.OUT
    evaluate: dict[str, Any] = field(default_factory=dict)  # Evaluate.OUT
    overview: list[str] = field(default_factory=list)  # CSCER's lines of OVERVIEW.OUT
    plant_res: dict[str, Any] = field(default_factory=dict)  # Plantres.OUT
    plant_rem: dict[str, Any] = field(default_factory=dict)  # Plantrem.OUT
    plant_errors_a: dict[str, Any] = field(default_factory=dict)  # Plantera.OUT
    plant_errors_t: list[dict[str, Any]] = field(default_factory=list)  # Plantert.OUT
    measured_t: bool = False  # The FileT has a table (CFLTFILE): Plantert.OUT is written


# --- Utilities (CSUTS.for, DATES.for) ---------------------------------------------------------


def _fw(value: float, width: int, decimals: int) -> str:
    """Write a ``REAL`` as gfortran's ``Fw.d`` does (`f_fmt`), rounded to single precision first.

    DSSAT holds the value as a ``REAL``: rounding it to single precision before it is written
    puts it on the side of a print tie where DSSAT's value is.
    """
    return f_fmt(single(value), width, decimals)


def _nint(value: float) -> int:
    """``NINT`` of a ``REAL``: the value is rounded to single precision first.

    DSSAT holds the value in single precision: a yield of 4847.49998 kg/ha in double precision
    is 4847.5 in DSSAT, which ``NINT`` writes as 4848.
    """
    return nint(single(value))


_iw = i_fmt  # Iw
_aw = fit  # a CHARACTER variable written with Aw: cut, or padded with blanks on the right
_tab = tab  # Tn


def csopline(opreal: float) -> str:
    """Return the six characters that ``Csopline`` writes for a value."""
    x = single(opreal)
    if 0.00 < x <= single(0.099):
        return " " + f_fmt(x, 5, 4)
    if single(0.099) < x <= single(0.99):
        return " " + f_fmt(x, 5, 3)
    if single(0.999) < x <= single(9.999):
        return " " + f_fmt(x, 5, 3)
    if single(9.99) < x <= single(99.99):
        return " " + f_fmt(x, 5, 2)
    if single(99.99) < x < single(999.9):
        return " " + f_fmt(x, 5, 1)
    if x > 99999:
        return " " + _iw(-99, 5)
    return " " + _iw(nint(x), 5)


# The columns of the daily files that ``Csopline`` writes
GRO_TEXT = ("SNWLD", "SNWSD", "HWUD")
GR2_TEXT = ("GSTD", "LAIPD", "LAID", "CHTD", *GRO_TEXT)
N_TEXT = ("SNN0D", "SNN1D")


def beyond_csopline(row: dict[str, float], codes: tuple[str, ...]) -> dict[str, float]:
    """Return a line of a daily file with -99 for the values that ``Csopline`` cannot write.

    Its five characters do not hold a number over 99999: the kg/ha of dead leaves that a crop
    with the coefficients of no real cultivar leaves on the soil in two years.
    """
    for code in codes:
        if row[code] > 99999.0:
            row[code] = -99.0
    return row


def calendar(iyr: int, doy: int) -> tuple[int, str]:
    """Return the day of the month and the month of a day of the year (``Calendar``)."""
    if doy > 366 or iyr > 3000:
        return 0, "-99"
    idim = [0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if iyr % 4 == 0:  # MOD(IYR,4): zero for the same years as Python's remainder
        idim[2] = 29
    mo = 1
    dom = 31
    while dom < doy:
        mo += 1
        if mo > 12:
            return 0, "-99"
        dom += idim[mo]
    dom = doy - dom + idim[mo]
    return dom, _MONTHS[mo]


def _yr_doy(yrdoy: int) -> tuple[int, int]:
    """``YR_DOY``: the year and the day of a date, divided as Fortran divides integers."""
    yr = int(yrdoy / 1000)
    return yr, yrdoy - yr * 1000


def _ftrunc(numerator: int, denominator: int) -> int:
    """Fortran's integer division: truncated toward zero."""
    return int(numerator / denominator)


def cstimdif(yrdoy1in: int, yrdoy2in: int) -> int:
    """Return the days from one date to another as ``CSTIMDIF`` computes them.

    A literal translation, with Fortran's integer division, which truncates toward zero: the
    outputs give it missing dates (-99) too.
    """
    yrdoy1 = yrdoy1in
    yrdoy2 = yrdoy2in
    result = yrdoy2 - yrdoy1
    if result > 365 or result < -365:
        if yrdoy1 > 2000000:
            yrdoy1 -= 2000000
        if yrdoy1 > 1900000:
            yrdoy1 -= 1900000
        yr1 = _ftrunc(yrdoy1, 1000)
        doy1 = yrdoy1 - yr1 * 1000
        nleap = _ftrunc(yr1 - 1, 4)
        doc1 = nleap * 366 + (yr1 - nleap - 1) * 365 + doy1
        if yrdoy2 > 2000000:
            yrdoy2 -= 2000000
        if yrdoy2 > 1900000:
            yrdoy2 -= 1900000
        yr2 = _ftrunc(yrdoy2, 1000)
        doy2 = yrdoy2 - yr2 * 1000
        nleap = _ftrunc(yr2 - 1, 4)
        doc2 = nleap * 366 + (yr2 - nleap - 1) * 365 + doy2
        if yr2 < yr1:
            doc2 += 36524
        result = doc2 - doc1
    return result


def dapcalc(datein: int, pyrin: int, pdoyin: int) -> tuple[int, int]:
    """Return the days after planting of a date, and the date as ``Dapcalc`` leaves it.

    ``Dapcalc`` changes its argument: a date in ``YYYYDDD`` form that is not after planting
    becomes its day of the year. The callers that pass a variable see it changed.
    """
    if datein < -90 or pyrin < -90 or pdoyin < -90:
        return -99, datein
    pyeardoyin = pyrin * 1000 + pdoyin
    # TF - check if fileA inputs are in YYYYDDD format 04-16-2024
    if 999999 <= datein <= pyeardoyin:
        datein = datein - pyrin * 1000
    if datein < 1000:
        if datein > pdoyin:
            dateinadj = pyrin * 1000 + datein
        else:
            dateinadj = (pyrin + 1) * 1000 + datein  # Simply add 1 year
    else:
        dateinadj = datein
    dap = max(0, cstimdif(pyeardoyin, dateinadj))
    if dap < 0:
        dap = -99
    return dap, datein


def _dapcalc(datein: int, pyrin: int, pdoyin: int) -> int:
    """``Dapcalc`` of an expression: what it does to its argument is lost."""
    return dapcalc(datein, pyrin, pdoyin)[0]


# --- The daily files ---------------------------------------------------------------------------


def prints_today(s: State, frop: int) -> bool:
    """Whether ``CER_Output`` writes its daily files today.

    It writes them every ``FROPADJ`` days after the start of the simulation, as CSCER counts
    them (``DAS``, which in the seasons after the first of a seasonal run counts from the start
    of the first), on the sowing day and on the harvest day. ``FROPADJ`` is the frequency of
    the outputs ``frop`` (``FROPT``, which ``VBOSE`` = D or A makes 1), or 1 in run mode T
    (``CER_Init``). It is asked in the ``OUTPUT`` phase, and in the ``SEASEND`` phase of a
    season that the crop did not end, when ``CER_Output`` is called once more: a last day that
    it writes then is written twice.
    """
    fropadj = 1 if s.rnmode == "T" else frop
    return s.das % fropadj == 0 or s.yeardoy == s.stgdoy[7] or s.yeardoy == s.stgdoy[11]


def daily_gr2(s: State) -> dict[str, float]:
    """Return today's values of ``PlantGr2.OUT``, keyed by its codes.

    ``Csopline`` writes some of them with as many decimals as fit in six characters: the
    values are given unrounded, but for one that does not fit in them (`beyond_csopline`).
    """
    year, doy = yr_doy(s.yeardoy)
    laiprod = single(single(s.pla * s.pltpop) * single(0.0001))
    row = {
        "YEAR": year,
        "DOY": doy,
        "DAS": s.das,
        "DAP": s.dap,
        "TMEAN": s.tmean,
        "GSTD": s.zstage,  # Csopline
        "RSTD": s.rstage,
        "LAIPD": laiprod,  # Csopline
        "LAISD": single(single(s.senla * s.pltpop) * single(0.0001)),
        "LAID": s.lai,  # Csopline
        "CHTD": s.canht,  # Csopline
        "SDWAD": s.sdwad,
        "SNWLD": s.senwal[0],  # Csopline
        "SNWSD": s.senwas,  # Csopline
        "H#AD": s.grnumad,
        "HWUD": s.gwud,  # Csopline
        "SHRTD": s.shrtd,
        "PTFD": s.ptf,
        "RDPD": single(s.rtdep / 100.0),
    }
    for layer in range(1, 11):
        row[f"RL{layer}D"] = s.rlv[layer]
    return beyond_csopline(row, GR2_TEXT)


def daily_grf(s: State) -> dict[str, float]:
    """Return today's values of ``PlantGrf.OUT``, the growth factors, keyed by its codes."""
    year, doy = yr_doy(s.yeardoy)
    return {
        "YEAR": year,
        "DOY": doy,
        "DAS": s.das,
        "DAP": s.dap,
        "TMEAN": s.tmean,
        "GSTD": s.zstage,
        "DU": s.du,
        "VRNFD": single(1.0 - s.vf),
        "DYLFD": single(1.0 - s.df),
        "TFGEM": single(1.0 - s.tfgem),
        "WFGE": single(1.0 - s.wfge),
        "TFPD": single(1.0 - s.tfp),
        "WFPD": single(1.0 - s.wfp),
        "NFPD": single(1.0 - s.nfp),
        "CO2FD": single(1.0 - s.co2fp),
        "RSFPD": single(1.0 - s.rsfp),
        "TFGD": single(1.0 - s.tfg),
        "WFGD": single(1.0 - s.wfg),
        "NFGD": single(1.0 - s.nfg),
        "WFTD": single(1.0 - s.wft),
        "NFTD": single(1.0 - s.nft),
        "WAVRD": min(99.9, s.wavr),
        "WUPRD": min(15.0, s.wupr),
        "SWXD": s.h2oa,
        "EOPD": s.eop,
        "SNXD": single(s.snh4profile + s.sno3profile),
        "LN%RD": s.lcnf,
        "SN%RD": s.scnf,
        "RN%RD": s.rcnf,
    }


# --- The FileA and the FileT (READS.for) ------------------------------------------------------


def _number(value: Any) -> float | None:
    """The number of a value of a FileA row as ``READ (X, '(F12.0)')`` takes it; None if -99."""
    if value is None:
        return None
    if isinstance(value, date):
        return float(to_yrdoy(value))
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except ValueError:
        return None


def _filea_number(text: str) -> float | None:
    """The number of the text of a value of the FileA, as `_number` of one of its rows."""
    return None if text == "   -99" else real_of(text)


def reada_y4k(
    observed: Sequence[Mapping[str, Any]], trtnum: int
) -> tuple[list[float | None], bool]:
    """Return the measured values of a treatment under the headings of `OLAB` (``READA_Y4K``).

    ``observed`` holds the rows of the FileA. The value of a heading is that of the last column
    of the row whose name, in capitals and after the renaming of ``READA_Y4K`` (``HWAH`` is
    read as ``HWAM``, ``BWAH`` as ``BWAM``, ``CWAH`` as ``CWAM``...), is the heading; None
    when it is missing. The second value is false when the treatment is not in the file
    (``READA_Y4K`` then notes "Error in FILEA-Measured data not used"). The lines of a file are
    read as it does (`cropsimpy.io.observed.filea_table`): only a value written as ``   -99``,
    at the fourth column of its field, is missing to ``CER_Output``.
    """
    x: list[float | None] = [None] * len(OLAB)
    lines = file_lines(observed)
    if lines is not None:
        observed = [
            {k: v if k == "TRNO" else _filea_number(v) for k, v in item.items()}
            for item in filea_table(lines)
            if item["TRNO"] == trtnum
        ]
    row = next((r for r in observed if _number(r.get("TRNO")) == trtnum), None)
    if row is None:
        return x, False
    columns: dict[str, Any] = {}
    for code, value in row.items():
        name = code.upper()
        name = _FILEA_ALIASES.get(name, name)
        columns[name] = value  # The last column of a name wins.
    for ecn in range(1, len(OLAB)):
        if OLAB[ecn] and OLAB[ecn] in columns:
            x[ecn] = _number(columns[OLAB[ecn]])
    return x, True


def reada_dates(xdat: float | None, yrsim: int, first_weather_date: int = -99) -> int:
    """Return a measured date as ``READA_Dates`` turns it into ``YYYYDDD`` (-99 if missing).

    A day of the year alone is taken in the year of the start of the simulation, or in the next
    one if it is not after the start day; a year of two digits has the century of the weather
    file (`cropsimpy.core.dates.y4k_doy`).
    """
    rdat = -99.0 if xdat is None else xdat
    isim = yrsim - _ftrunc(yrsim, 1000) * 1000
    yr = _ftrunc(yrsim, 1000)
    idat = int(single(rdat))
    if 0 < idat < 1000:
        if idat > isim:
            idat = yr * 1000 + idat
        else:
            idat = (yr + 1) * 1000 + idat
    elif idat > 0:
        idat = y4k_doy(idat, first_weather_date)
    return idat


def _filet_date(row: Mapping[str, Any]) -> int | None:
    """The date of a row of the FileT as ``CER_Output`` builds it, or None without one.

    With a ``DATE`` column it is the date (``YYDDD``: `read_observed` gives it as a date);
    otherwise ``YEAR*1000 + DOY`` (or ``DAY``), with the year cut to two digits.
    """
    if "DATE" in row:
        value = row["DATE"]
        if isinstance(value, date):
            return to_yrdoy(value) % 100000
        number = _number(value)
        return -99 if number is None else int(number)
    doy_code = "DOY" if "DOY" in row else ("DAY" if "DAY" in row else None)
    if doy_code is None:
        return None
    doy = _number(row[doy_code])
    year = _number(row.get("YEAR"))
    doy = -99 if doy is None else int(doy)
    year = -99 if year is None else int(year)
    if year > 2000:
        year -= 2000
    if year > 1900:
        year -= 1900
    return year * 1000 + doy


def dapwrite_text(number: int, previous: str) -> str:
    """The text of a day after planting or sowing in ``Measured.OUT`` (``DAPWRITE``).

    Only numbers of one to three digits are written: a larger one leaves the text of the last
    number written, whatever it counted, for the two columns share the variable. A date before
    the planting of another year gives such a number (``CSTIMDIF`` takes it for one of the next
    century): its days after planting are the days after sowing of the line before.
    """
    text = str(number)
    if len(text) <= 3:
        return text.rjust(6)
    return previous


# --- The harvest-day outputs ------------------------------------------------------------------


def _xval(x: list[float | None], i: int) -> float:
    """``READ (X(i), '(F12.0)')`` into a REAL when ``X(i) .NE. '   -99'``, else -99."""
    value = x[i]
    return -99.0 if value is None else single(value)


def harvest_outputs(
    s: State,
    *,
    seasend: bool,
    totir: float,
    run: int,
    rnmode: str,
    idetg: str,
    idetl: str,
    ideto: str,
    observed: Sequence[Mapping[str, Any]] | None,
    observed_daily: Sequence[Mapping[str, Any]] | None,
    first_weather_date: int = -99,
    memory: CerOutputMemory,
    wants: Callable[[str], bool],
) -> CerHarvest:
    """Compute the outputs of the harvest day, or of the end of the season (``CER_Output``).

    ``seasend`` is true when ``CER_Output`` is called at the end of the season, without the
    crop having been harvested: the management module ended it. ``totir`` is the irrigation
    applied, as the crop knows it. ``idetg``, ``idetl`` and ``ideto`` are the output switches
    (``GROUT``, ``VBOSE``, ``OVVEW``), which decide what DSSAT writes and so what it remembers
    for the next run (``memory``) and how it changes the state; ``wants`` tells whether a file
    is asked for. The state is changed as ``CER_Output`` changes it: the dates of stages not
    reached become -99, the sowing date its day of the year when ``OVERVIEW.OUT`` is written,
    the seed N -99 without the N balance, and the stress factors 1.
    """
    out = CerHarvest()
    m = memory
    excode = s.excode
    tn = s.tn
    rn = s.rn
    runi = s.runi
    iplti = (s.iplti or " ").upper()
    isens = 0  # A local variable never set: zero (SAVE)

    # BEGIN MAIN OUTPUTS
    cr = s.crop
    gwam = s.gwad
    gwum = s.gwud
    nuam = s.nuad
    hnumam = s.grnumad
    hiam = s.hiad
    lnumsm = s.lnumsd
    tnumam = s.tnumad
    senwatc = single(s.senwal[0] + s.senwas)
    cwam = s.cwad
    vwam = s.vwad
    cnam = s.cnad
    vnam = s.vnad
    sennatc = single(s.sennal[0] + s.sennas)
    gnam = s.gnad
    rwam = s.rwad
    rnam = s.rnad
    rswam = s.rswad
    hinm = s.hind
    gnpcm = single(s.grainanc * 100.0)
    vnpcm = single(s.vanc * 100.0)
    vnaa = s.cnaa
    laix = s.laix
    carboac = s.carboac
    cwaa = s.cwaa
    lnpca = s.lnpca

    hnumgm = m.hnumgm
    if tnumam > 0.0:
        hnumgm = single(hnumam / tnumam)
    gwgm = single(gwum * 1000.0)  # mg

    # Check that -99 not multiplied or divided. (The measured values checked here are those of
    # the run before; they are set again below.)
    if hnumgm < 0.0:
        hnumgm = -99.0
    if hnumam < 0.0:
        hnumam = -99.0

    # Put N variables to -99 if N switched off
    if s.iswnit == "N":
        gnpcm = -99.0
        vnpcm = -99.0
        cnam = -99.0
        gnam = -99.0
        hinm = -99.0
        s.sdnap = -99.0
        rnam = -99.0
        nuam = -99.0

    if seasend and s.ihari == "M":
        # The end of a season in which the crop was neither harvested nor failed
        laix = gwam = gwum = hnumam = hnumgm = hiam = lnumsm = tnumam = -99.0
        cwam = vwam = rwam = carboac = senwatc = rswam = sennatc = cnam = -99.0
        rnam = vnam = gnam = hinm = gnpcm = cwaa = vnaa = lnpca = -99.0
        s.laix = s.carboac = s.cwaa = s.lnpca = s.stress20a = -99.0

    plyear, plday = _yr_doy(s.stgdoy[7])
    s.plyear = plyear  # PLYEAR, which CER_Init uses again if the next planting is automatic
    hayear, haday = _yr_doy(s.stgdoy[11])

    # PLANT SUMMARY. Dapcalc changes the dates that it is given (`dapcalc`)
    tsdap, s.tsdat = dapcalc(s.tsdat, plyear, plday) if s.tsdat > 0 else (-99, s.tsdat)
    lldap, s.lldat = dapcalc(s.lldat, plyear, plday) if s.lldat > 0 else (-99, s.lldat)
    adap, s.adat = dapcalc(s.adat, plyear, plday) if s.adat < NOT_REACHED else (-99, s.adat)
    if s.stgdoy[5] < NOT_REACHED:
        mdap, s.stgdoy[5] = dapcalc(s.stgdoy[5], plyear, plday)
    else:
        mdap = -99
        s.stgdoy[5] = -99
    if wants("Plantsum.OUT"):
        out.plant_sum = {
            "RUN": run,
            "EXCODE": excode,
            "TRNO": tn,
            "RN": rn,
            "TNAME": s.tname[:25],
            "REP": s.rep,
            "RUNI": runi,
            "S": s.sn,
            "O": s.on,
            "C": s.cn,
            "CR": cr,
            "PYEAR": plyear,
            "PDOY": plday,
            "TSAP": tsdap,
            "ADAP": adap,
            "MDAP": mdap,
            "FLN": s.flnmodel,
            "FLDAP": lldap,
            "HYEAR": hayear,
            "HDAY": haday,
            "SDWAP": s.sdrate,
            "CWAHC": 0,
            "CWAM": cwam,
            "PARUE": s.pariuem,
            "HWAM": gwam,
            "HWAH": single(single(gwam * s.hpc) / 100.0),
            "BWAH": single(cwam - gwam),
            "HWUM": single(gwgm / 1000.0),
            "H#AM": hnumam,
            "H#UM": hnumgm,
            "SDNAP": s.sdnap,
            "CNAM": cnam,
            "HNAM": gnam,
            "RNAM": rnam,
            "TNAM": max(-99.0, single(cnam + rnam)),
            "NUAM": s.nuad,
            "HN%M": gnpcm,
            "VN%M": vnpcm,
            "D1INI": -99,
            "D2INI": -99,
            "D3INI": -99,
        }

    # LEAVES
    if wants("Leaves.OUT") and s.cn == 1:
        leaves = []
        if s.lnumsg > 0:
            for i in range(1, s.lnumsg + 1):
                leaves.append(
                    {
                        "LNUM": i,
                        "AREAP": s.lapot[i],
                        "AREA1": s.latl[i],
                        "AREAT": s.lap[i],
                        "AREAS": s.laps[i],
                        "T#PL": s.tnuml[i],
                        "T#AL": single(s.tnuml[i] * s.pltpop),
                        "WFLF": single(1.0 - s.wflf[i]),
                        "NFLF": single(1.0 - s.nflf[i]),
                        "AFLF": single(1.0 - s.aflf[i]),
                        "TFLF": single(1.0 - s.tflf[i]),
                        "DAYSG": s.wflfnum[i],
                    }
                )
        switched = s.lnswitch > 0.0
        out.leaves = {
            "L#SD": s.lnumsd,  # Leaf number
            "LNSWITCH": s.lnswitch if switched else None,  # When the increase factor changed
            "LASWITCH": s.laswitch if switched else None,  # Area of that leaf, cm2
            "LEAVES": leaves,
        }

    # A-FILE READS
    adatm = -99
    cnaam = -99.0
    cnamm = -99.0
    cwamm = -99.0
    drdatm = -99
    edatm = -99
    gnamm = -99.0
    gnpcmm = -99.0
    hiamm = -99.0
    hinmm = -99.0
    hnumamm = -99.0
    hnumgmm = -99.0
    hwahm = -99.0
    gwamm = -99.0
    gwumm = -99.0
    laixm = -99.0
    lnaam = -99.0
    lnpcam = -99.0
    lnumsmm = -99.0
    lwaam = -99.0
    mdatm = -99
    nuamm = -99.0
    rnamm = -99.0
    rswamm = -99.0
    rwamm = -99.0
    sennatcm = -99.0
    senwatcm = -99.0
    tnumamm = -99.0
    tsdatm = -99
    vnamm = -99.0
    vnpcmm = -99.0
    vwamm = -99.0
    cwaam = -99.0
    carboacm = -99.0
    adapm = m.adapm

    if observed:
        # In a sequence and in a farm CER_Output looks for the rotation number of a CONTROL of its
        # own, which nothing fills: it is zero (SAVE), and no FileA has a treatment 0.
        trt_rot = 0 if rnmode in ("F", "Q") else tn
        x, found = reada_y4k(observed, trt_rot)
        if not found:
            info("READA ", [" Error in FILEA-Measured data not used"])
        yearsim = s.yearsim
        measured_date = iplti == "R" and isens == 0

        iflr = reada_dates(x[1], yearsim, first_weather_date)
        adapm = cstimdif(s.yearplt, iflr) if iflr > 0 and measured_date else -99
        imat = reada_dates(x[2], yearsim, first_weather_date)
        mdatm = cstimdif(s.yearplt, imat) if imat > 0 and measured_date else -99
        gwamm = _xval(x, 3)
        hnumamm = _xval(x, 4)
        gwumm = _xval(x, 5)
        hnumgmm = _xval(x, 6)
        cwamm = _xval(x, 7)
        laixm = _xval(x, 8)
        hiamm = _xval(x, 9)
        gnamm = _xval(x, 10)
        cnamm = _xval(x, 11)
        gnpcmm = _xval(x, 12)
        cwaam = _xval(x, 13)
        if x[14] is not None and adapm <= 0.0:
            cnamm = _xval(x, 14)  # The canopy N at anthesis, as that at maturity
        lnumsmm = _xval(x, 15)
        iedt = reada_dates(x[16], yearsim, first_weather_date)
        edatm = cstimdif(s.yearplt, iedt) if iedt > 0 and measured_date else -99
        hwahm = _xval(x, 17)
        if x[18] is not None and gwumm <= 0.0:
            gwumm = _xval(x, 18)
        vwamm = _xval(x, 19)
        tnumamm = _xval(x, 20)
        vnamm = _xval(x, 21)
        lnpcam = _xval(x, 22)
        gnpcmm = _xval(x, 23)
        vnpcmm = _xval(x, 24)
        vnpcmm = _xval(x, 25)
        vnpcmm = _xval(x, 26)
        lnumsmm = _xval(x, 27)
        iddat = reada_dates(x[28], yearsim, first_weather_date)
        drdatm = cstimdif(s.yearplt, iddat) if iddat > 0 and measured_date else -99
        itdat = reada_dates(x[29], yearsim, first_weather_date)
        tsdatm = cstimdif(s.yearplt, itdat) if itdat > 0 and measured_date else -99
        # A1DAT, LLDAT, SPDAT and JDAT are read into variables that no output uses.
        igs059 = reada_dates(x[34], yearsim, first_weather_date)
        if igs059 > 0 and measured_date and adapm <= 0.0:
            adatm = cstimdif(s.yearplt, igs059 + 2)  # 2 days after GS59
        else:
            adatm = -99
        if hiamm >= 1.0:
            hiamm = single(hiamm / 100.0)

    # If nothing in A-file,use X-file
    if edatm <= 0 and s.emdatm > 0:
        edatm = cstimdif(s.yearplt, s.emdatm)

    # CHECK DATA AND USE EQUIVALENTS IF NECESSARY
    # The measurements are REAL variables in CER_Output and so are their equivalents: a kernel
    # weight of 19.5 mg is 0.0195000004 g, which Evaluate.OUT shows as 0.020 (SWSW7501).
    hpc = s.hpc
    if hwahm > 0 and gwamm <= 0:
        gwamm = single(hwahm / single(hpc / 100.0))  # Product wt at maturity
    if gwamm > 0 and hwahm <= 0:
        hwahm = single(gwamm * single(hpc / 100.0))  # Product wt at harvest
    if vwamm > 0 and gwamm > 0:
        cwamm = single(vwamm + gwamm)  # Canopy wt at maturity
    if gwamm > 0 and cwamm > 0:
        vwamm = single(cwamm - gwamm)  # Vegetative wt at maturity
    # Harvest index at maturity (a reported one is only checked against the yield and the
    # canopy weight, in a message that is commented out)
    if hiamm <= 0.0 and cwamm > 0 and gwamm > 0:
        hiamm = single(gwamm / cwamm)
    if gwumm > 1.0:
        gwumm = single(gwumm / 1000.0)  # mg->g
    if gwumm <= 0 and hnumamm > 0 and gwamm > 0.0:
        gwumm = single(single(gwamm * single(0.1)) / hnumamm)  # kg->g
    if hnumamm <= 0.0 and hnumgmm > 0.0 and tnumamm > 0.0:
        hnumamm = single(hnumgmm * tnumamm)
    if hnumgmm <= 0.0 and tnumamm > 0 and hnumamm > 0:
        hnumgmm = single(hnumamm / tnumamm)
    if tnumamm <= 0 and hnumamm > 0.0 and hnumgmm > 0:
        tnumamm = single(hnumamm / hnumgmm)
    if hnumgmm < 0.0:
        hnumgmm = -99.0
    if hnumamm < 0.0:
        hnumamm = -99.0
    if vnamm > 0 and gnamm > 0 and cnamm <= 0:
        cnamm = single(vnamm + gnamm)
    if vnamm <= 0 and gnamm >= 0 and cnamm > 0:
        vnamm = single(cnamm - gnamm)
    if cnamm > 0 and gnamm > 0:
        hinmm = single(gnamm / cnamm)
    if vnpcmm <= 0 and vwamm > 0 and vnamm > 0:
        vnpcmm = single(single(vnamm / vwamm) * 100)
    if gnpcmm <= 0 and gwamm > 0 and gnamm > 0:
        gnpcmm = single(single(gnamm / gwamm) * 100)
    if lnpcam <= 0 and lnaam > 0 and lwaam > 0.0:
        lnpcam = single(lnaam / lwaam)

    # T-FILE READS AND MEASURED.OUT WRITES
    reads_t = (idetg != "N" and idetl != "0") or idetl in ("D", "A")
    if reads_t or wants("Measured.OUT"):
        cfltfile = "N"
        dapwrite = m.dapwrite
        if observed_daily:
            cfltfile = "Y"  # The FileT has a table
            for row in observed_daily:
                first = next(iter(row.values()), None)
                valuei = _number(first)
                if valuei is None or int(valuei) != tn:
                    continue
                record = dict(row)
                when = _filet_date(row)
                if when is not None:
                    dap = max(0, cstimdif(s.yearplt, when))
                    das = max(0, cstimdif(s.yearsim, when))
                    dapwrite = dapwrite_text(dap, dapwrite)
                    record["DAP"] = int(dapwrite) if dapwrite.strip() else None
                    dapwrite = dapwrite_text(das, dapwrite)
                    record["DAS"] = int(dapwrite) if dapwrite.strip() else None
                out.measured.append(record)
        if reads_t:
            m.dapwrite = dapwrite
            out.measured_t = cfltfile == "Y"
        if not wants("Measured.OUT"):
            out.measured = []

    # Character equivalents for outputting
    gwummc = gwumm if gwumm > 0 else -99.0
    gwumc = gwum if gwum > 0 else -99.0
    hiammc = hiamm if hiamm > 0 else -99.0
    hiamc = hiam if hiam > 0 else -99.0
    hinmmc = hinmm if hinmm > 0 else -99.0
    hinmc = hinm if hinm > 0 else -99.0
    vnpcmmc = vnpcmm if vnpcmm > 0 else -99.0
    vnpcmc = vnpcm if vnpcm > 0 else -99.0
    gnpcmc = gnpcm if gnpcm > 0 else -99.0
    gnpcmmc = gnpcmm if gnpcmm > 0 else -99.0

    # Calculate DAP data
    if s.stgdoy[9] < NOT_REACHED:
        edap, s.stgdoy[9] = dapcalc(s.stgdoy[9], plyear, plday)
    else:
        edap = -99
        s.stgdoy[9] = -99
    edapm = edatm if edatm > 0 else -99
    drdap, s.drdat = dapcalc(s.drdat, plyear, plday) if s.drdat > 0 else (-99, s.drdat)
    drdapm = drdatm if drdatm > 0 else -99
    tsdap = _dapcalc(s.tsdat, plyear, plday) if s.tsdat > 0 else -99  # Changed already
    tsdapm = tsdatm if tsdatm > 0 else -99
    # The jointing dates (JDAP, JDAPM) are computed here too, and written nowhere.
    adap = _dapcalc(s.adat, plyear, plday) if s.adat < NOT_REACHED else -99
    if adatm > 0:
        adapm = adatm
    if s.stgdoy[5] < NOT_REACHED:
        mdap, s.stgdoy[5] = dapcalc(s.stgdoy[5], plyear, plday)
    else:
        mdap = -99
        s.stgdoy[5] = -99
    mdapm = mdatm if mdatm > 0 else -99

    # PLANT EVALUATION (MEASURED - SIMULATED COMPARISONS)
    writes_evaluate = ideto != "N" or idetl == "A"
    if writes_evaluate or wants("Evaluate.OUT"):
        evalout, evheadnm = m.evalout, m.evheadnm
        if run == 1 and runi == 1:
            evalout = 0
            evheadnm = 0
        heading = None
        if evheadnm == 0 and ((excode != m.excodep and evalout > 1) or (run == 1 and runi == 1)):
            evheadnm += 1
            if evheadnm == 1:
                heading = f"*EVALUATION : {_aw(excode, 10)}  {_aw(s.ename, 25)}  CSCER048"
            else:
                heading = "*EVALUATION : MANY??????  REMAINING EXPERIMENTS  CSCER048"
        if excode != m.excodep:
            evalout = 0
        evalout += 1
        if writes_evaluate:
            m.evalout, m.evheadnm = evalout, evheadnm
        if wants("Evaluate.OUT"):
            evaluate: dict[str, Any] = {}
            if heading is not None:
                evaluate["HEADER"] = heading
            evaluate |= {
                "RUN": run,
                "EXCODE": excode,
                "TRNO": tn,
                "RN": rn,
                "CR": cr,
                "EDAPS": edap,
                "EDAPM": edapm,
                "DRAPS": drdap,
                "DRAPM": drdapm,
                "TSAPS": tsdap,
                "TSAPM": tsdapm,
                "ADAPS": adap,
                "ADAPM": adapm,
                "MDAPS": mdap,
                "MDAPM": mdapm,
                "HWAMS": gwam,
                "HWAMM": gwamm,
                "HWUMS": gwumc,
                "HWUMM": gwummc,
                "H#AMS": hnumam,
                "H#AMM": hnumamm,
                "H#GMS": hnumgm,
                "H#GMM": hnumgmm,
                "LAIXS": laix,
                "LAIXM": laixm,
                "L#SMS": lnumsm,
                "L#SMM": lnumsmm,
                "T#AMS": tnumam,
                "T#AMM": tnumamm,
                "CWAMS": cwam,
                "CWAMM": cwamm,
                "VWAMS": vwam,
                "VWAMM": vwamm,
                "HIAMS": hiamc,
                "HIAMM": hiammc,
                "HN%MS": gnpcm,
                "HN%MM": gnpcmm,
                "VN%MS": vnpcmc,
                "VN%MM": vnpcmmc,
                "CNAMS": cnam,
                "CNAMM": cnamm,
                "HNAMS": gnam,
                "HNAMM": gnamm,
                "HINMS": hinmc,
                "HINMM": hinmmc,
            }
            out.evaluate = evaluate

    # OVERVIEW
    if ideto == "Y" or idetl == "A" or wants("OVERVIEW.OUT"):
        values_305 = [
            (max(-99, edap), max(-99, edapm)),
            (adap, adapm),
            (mdap, mdapm),
            (_nint(gwam), _nint(gwamm)),
            (gwumc, gwummc),
            (_nint(hnumam), _nint(hnumamm)),
            (hnumgm, hnumgmm),
            (hiam, hiamm),
            (laix, laixm),
            (lnumsm, lnumsmm),
            (_nint(tnumam), _nint(tnumamm)),
            (_nint(cwam), _nint(cwamm)),
            (_nint(vwam), _nint(vwamm)),
            (_nint(rwam), _nint(rwamm)),
            (_nint(carboac), _nint(carboacm)),
            (_nint(senwatc), _nint(senwatcm)),
            (_nint(rswam), _nint(rswamm)),
            (nuam, nuamm),
            (sennatc, sennatcm),
            (cnam, cnamm),
            (rnam, rnamm),
            (vnam, vnamm),
            (gnam, gnamm),
            (hinm, hinmm),
            (gnpcm, gnpcmm),
            (vnpcm, vnpcmm),
            (_nint(cwaa), _nint(cwaam)),
            (vnaa, cnaam),
            (lnpca, lnpcam),
        ]
        lines = _overview(
            s,
            seasend,
            run,
            runi,
            plyear,
            plday,
            values_305,
            cwam,
            gwam,
            totir,
            written=ideto == "Y" or idetl == "A",
        )
        if wants("OVERVIEW.OUT"):
            out.overview = lines

    # PLANT RESPONSES (SIMULATED)
    writes_responses = idetl in ("D", "A")
    pldayp = m.pldayp
    if writes_responses or wants("Plantres.OUT") or wants("Plantrem.OUT"):
        if excode != m.excodep or s.tname[:1] == "*":
            pldayp = 0
        # CER_Output asks for the cultivar of the run before too (VARNO.EQ.VARNOP), which is always
        # that of the run: CER_Init has set VARNOP to it.
        pldayp = plday + 365 if plday < pldayp else plday
        if writes_responses:
            m.pldayp = pldayp
    if wants("Plantres.OUT"):
        out.plant_res = {
            "RUN": run,
            "EXCODE": excode,
            "TRNO": tn,
            "RN": rn,
            "CR": cr,
            "PDOY": pldayp,
            "EDAP": edap,
            "TSDAP": tsdap,
            "ADAP": adap,
            "MDAP": mdap,
            "HWAM": gwam,
            "HWUM": gwumc,
            "H#AM": hnumam,
            "H#GM": hnumgm,
            "LAIX": laix,
            "L#SM": lnumsm,
            "T#AM": tnumam,
            "CWAM": cwam,
            "VWAM": vwam,
            "HIAM": hiamc,
            "RWAM": rwam,
            "HN%M": gnpcmc,
            "TNAM": max(-99.0, single(cnam + rnam)),
            "CNAM": cnam,
            "HNAM": gnam,
            "HINM": hinmc,
            "PLPOP": s.pltpop,
            "NICM": s.amtnit,
            "SRADA": s.sradav[0],
            "TMAXA": s.tmaxav[0],
            "TMINA": s.tminav[0],
            "PRCP": s.raincp[0],
        }

    # PLANT RESPONSES (MEASURED)
    if wants("Plantrem.OUT"):
        if cnamm > 0.0 and rnamm > 0.0:
            tnamm = single(cnamm + rnamm)
        else:
            tnamm = -99.0
        out.plant_rem = {
            "RUN": run,
            "EXCODE": excode,
            "TRNO": tn,
            "RN": rn,
            "CR": cr,
            "PDOY": pldayp,
            "EDAP": max(-99, edapm),
            "TSDAP": tsdapm,
            "ADAP": _dapcalc(adatm, plyear, plday),  # A day after planting taken as a date
            "MDAP": _dapcalc(mdatm, plyear, plday),
            "HWAM": gwamm,
            "HWUM": gwummc,
            "H#AM": hnumamm,
            "H#GM": hnumgmm,
            "LAIX": laixm,
            "L#SM": lnumsmm,
            "T#AM": tnumamm,
            "CWAM": cwamm,
            "VWAM": vwamm,
            "HIAM": hiammc,
            "RWAM": rwamm,
            "HN%M": gnpcmmc,
            "TNAM": tnamm,
            "CNAM": cnamm,
            "HNAM": gnamm,
            "HINM": hinmmc,
            "PLPOP": s.pltpop,
            "NICM": s.amtnit,
            "SRADA": s.sradav[0],
            "TMAXA": s.tmaxav[0],
            "TMINA": s.tminav[0],
            "PRCP": s.raincp[0],
        }

    # PLANT ERRORS (A-file data)
    if wants("Plantera.OUT"):
        out.plant_errors_a = _errors_a(
            s,
            run,
            plyear,
            plday,
            edap,
            edatm,
            adap,
            adatm,
            mdap,
            mdatm,
            {
                "gwam": gwam,
                "hwahm": hwahm,
                "gwum": gwum,
                "gwumm": gwumm,
                "gwumc": gwumc,
                "hnumam": hnumam,
                "hnumamm": hnumamm,
                "hnumgm": hnumgm,
                "hnumgmm": hnumgmm,
                "laix": laix,
                "laixm": laixm,
                "lnumsm": lnumsm,
                "lnumsmm": lnumsmm,
                "tnumam": tnumam,
                "tnumamm": tnumamm,
                "cwam": cwam,
                "cwamm": cwamm,
                "vwam": vwam,
                "vwamm": vwamm,
                "hiam": hiam,
                "hiamm": hiamm,
                "hiamc": hiamc,
                "gnpcm": gnpcm,
                "gnpcmm": gnpcmm,
                "cnam": cnam,
                "cnamm": cnamm,
                "gnam": gnam,
                "gnamm": gnamm,
            },
        )

    # PLANT ERRORS (TIME-COURSE). Plantert.OUT is written when the FileT has a table and the
    # outputs are daily; its lines would come from Measured.out, which is not the
    # Measured.OUT just written on a system whose file names are case sensitive: an empty
    # file, so no line is written.
    if idetl == "A" and out.measured_t:
        m.cflhead = "N"
    elif idetl == "A" and run == 1 and runi == 1:
        m.cflhead = "Y"
    out.plant_errors_t = []

    m.excodep = excode
    m.adapm = adapm
    m.hnumgm = hnumgm

    # Need to re-initialize here because of automatic fertilization routines in DSSAT
    s.nfg = 1.0
    s.nfp = 1.0
    s.nft = 1.0
    s.wfg = 1.0
    s.wfp = 1.0
    s.wft = 1.0
    return out


def _errors_a(
    s: State,
    run: int,
    plyear: int,
    plday: int,
    edap: int,
    edatm: int,
    adap: int,
    adatm: int,
    mdap: int,
    mdatm: int,
    v: dict[str, float],
) -> dict[str, Any]:
    """Return the line of ``Plantera.OUT``: the errors of the simulated values (``CER_Output``).

    The errors of the dates are days; the others are percentages of the simulated value.
    """
    if edatm > 0:
        emdaterr = _dapcalc(s.stgdoy[9], plyear, plday) - _dapcalc(edatm, plyear, plday)
    else:
        emdaterr = -99
    if adatm > 0:
        adaterr = _dapcalc(s.adat, plyear, plday) - _dapcalc(adatm, plyear, plday)
    else:
        adaterr = -99
    if mdatm > 0:
        mdaterr = _dapcalc(s.stgdoy[5], plyear, plday) - _dapcalc(mdatm, plyear, plday)
    else:
        mdaterr = -99
    gwam = v["gwam"]
    hpc = s.hpc
    if v["hwahm"] > 0 and gwam > 0 and hpc > 0:
        hwah = single(single(gwam * hpc) / 100.0)
        hwaherr = single(single(100.0 * single(hwah - v["hwahm"])) / hwah)
        hwaherr = min(hwaherr, 99999.0)
        hwaherr = max(hwaherr, -9999.0)
    else:
        hwaherr = -99.0

    def stored(percent: float) -> float:
        # A crop left with next to nothing has errors that NINT does not keep whole
        return percent if abs(percent) < 2147483648.0 else float(nint4(percent))

    def error(simulated: str, measured: str) -> float:
        sim = v[simulated]
        meas = v[measured]
        if meas > 0 and sim > 0:
            return stored(single(single(100.0 * single(sim - meas)) / sim))
        return -99.0

    def ratio_error(simulated: str, measured: str) -> float:
        """The error that ``CER_Output`` divides before it takes the percentage."""
        sim = v[simulated]
        meas = v[measured]
        if meas > 0 and sim > 0:
            return stored(single(100.0 * single(single(sim - meas) / sim)))
        return -99.0

    return {
        "RUN": run,
        "EXCODE": s.excode,
        "TRNO": s.tn,
        "RN": s.rn,
        "CR": s.crop,
        "EDAP": edap,
        "EDAPE": emdaterr,
        "ADAP": adap,
        "ADAPE": adaterr,
        "MDAP": mdap,
        "MDAPE": mdaterr,
        "HWAH": gwam,
        "HWAHE": hwaherr,
        "HWUM": v["gwumc"],
        "HWUME": error("gwum", "gwumm"),
        "H#AM": v["hnumam"],
        "H#AME": error("hnumam", "hnumamm"),
        "H#GM": v["hnumgm"],
        "H#GME": ratio_error("hnumgm", "hnumgmm"),
        "LAIX": v["laix"],
        "LAIXE": ratio_error("laix", "laixm"),
        "L#SM": v["lnumsm"],
        "L#SME": ratio_error("lnumsm", "lnumsmm"),
        "S#AM": v["tnumam"],
        "S#AME": ratio_error("tnumam", "tnumamm"),
        "CWAM": v["cwam"],
        "CWAME": error("cwam", "cwamm"),
        "VWAM": v["vwam"],
        "VWAME": error("vwam", "vwamm"),
        "HIAM": v["hiamc"],
        "HIAME": error("hiam", "hiamm"),
        "HN%M": v["gnpcm"],
        "HN%ME": error("gnpcm", "gnpcmm"),
        "CNAM": v["cnam"],
        "CNAME": error("cnam", "cnamm"),
        "HNAM": v["gnam"],
        "HNAME": error("gnam", "gnamm"),
    }


# --- OVERVIEW.OUT -----------------------------------------------------------------------------

_LABELS_305 = [
    ("Emergence (DAP)                  ", "i"),
    ("Anthesis (DAP)                   ", "i"),
    ("Maturity (DAP)                   ", "i"),
    ("Product wt (kg dm/ha;no loss)    ", "i"),
    ("Product unit weight (g dm)       ", "a"),
    ("Product number (no/m2)           ", "i"),
    ("Product number (no/group)        ", 1),
    ("Product harvest index (ratio)    ", 2),
    ("Maximum leaf area index          ", 1),
    ("Final leaf number (one axis)     ", 1),
    ("Final shoot number (#/m2)        ", "i"),
    ("Canopy (tops) wt (kg dm/ha)      ", "i"),
    ("Vegetative wt (kg dm/ha)         ", "i"),
    ("Root wt (kg dm/ha)               ", "i"),
    ("Assimilate wt (kg dm/ha)         ", "i"),
    ("Senesced wt (kg dm/ha)           ", "i"),
    ("Reserves wt (kg dm/ha)           ", "i"),
    ("N uptake (kg/ha)                 ", 1),
    ("N senesced (kg/ha)               ", 1),
    ("Above-ground N (kg/ha)           ", 1),
    ("Root N (kg/ha)                   ", 1),
    ("Vegetative N (kg/ha)             ", 1),
    ("Product N (kg/ha)                ", 1),
    ("Product N harvest index (ratio)  ", 2),
    ("Product N (%)                    ", 1),
    ("Vegetative N (%)                 ", 1),
    ("Leaf+stem wt,anthesis (kg dm/ha) ", "i"),
    ("Leaf+stem N,anthesis (kg/ha)     ", 1),
    ("Leaf N,anthesis (%)              ", 1),
]

_LEGEND = [
    " BIOMASS = Above-ground dry wt (kg/ha)",
    " LEAF AREA  = Leaf area index (m2/m2)",
    " LEAF NUMBER  = Leaf number produced on main axis",
    " CROP N  = Above-ground N (kg/ha)",
    " CROP N% = Above-ground N conc (%)",
    " H2O STRESS = Photosynthesis stress,average (0-1,0=none)",
    " N STRESS = Photosynthesis stress,average (0-1,0=none)",
]

_MEASURED_NOTE = [
    "  Measured data are obtained from the A file,either    ",
    "  directly or by calculation from other other variables",
    "  using the expressions given below:                   ",
    "                                                       ",
    "  Product wt       Harvest wt (HWAH) /                 ",
    "                               (Harvest%/100) (HPC)    ",
    "  Canopy wt        Grain wt (HWAM)+Vegetative wt (VWAm)",
    "  Vegetative wt    Canopy wt (CWAM) - grain wt (HWAM)  ",
    "    = leaf+stem+retained dead material                 ",
    "  Product unit wt  Grain yield (HWAM)/Grain # (G#AM)   ",
    "  Product #/area   Product#/tiller (H#SM) *            ",
    "                                   tiller number (T#AM)",
    "  Product #/group  Product#/area (H#AM) /              ",
    "                                tiller number (T#AM)   ",
    "  Harvest index    Product wt (HWAM)/Canopy wt.(CWAM)  ",
    "                                                       ",
    "  The same procedure is followed for nitrogen aspects  ",
]

_DASHES = "-" * 110

_STRESS_HEADER = [
    "",
    "*ENVIRONMENTAL AND STRESS FACTORS",
    "",
    (
        " |-----Development Phase------|-------------Environment--------------|"
        "----------------Stress-----------------|"
    ),
    " " * 30 + "|--------Average-------|---Cumulative--|         (0=Min, 1=Max Stress)         |",
    " " * 25 + "Time  Temp  Temp Solar Photop         Evapo |----Water---|--Nitrogen--|"
    "--Phosphorus-|",
    " " * 25 + "Span   Max   Min   Rad  [day]   Rain  Trans  Photo" + " " * 9 + "Photo"
    "         Photo",
    " " * 25 + "days    °C    °C MJ/m2     hr     mm     mm  synth Growth  synth Growth"
    "  synth Growth",
    _DASHES,
]


def _stage_line(s: State, stage: int, plyear: int, plday: int, written: bool) -> str:
    """A line of the table of the stages (``FORMAT (I8,I4,1X,A3,I4,1X,I1,...)``).

    ``Dapcalc`` changes the date of the stage when it is not after planting (the sowing date):
    the state is changed so when DSSAT writes the line (``written``).
    """
    year, doy = _yr_doy(s.stgdoy[stage])
    dom, month = calendar(year, doy)
    cnctmp = 0.0
    if s.cwadstg[stage] > 0.0:
        cnctmp = single(single(s.cnadstg[stage] / s.cwadstg[stage]) * 100.0)
    yrdoy = s.stgdoy[stage]
    dap, changed = dapcalc(s.stgdoy[stage], plyear, plday)
    if written:
        s.stgdoy[stage] = changed
    return (
        _iw(yrdoy, 8)
        + _iw(dom, 4)
        + " "
        + _aw(month, 3)
        + _iw(dap, 4)
        + " "
        + _iw(stage, 1)
        + " "
        + _aw(s.stname[stage], 10)
        + _iw(_nint(s.cwadstg[stage]), 6)
        + _fw(s.laistg[stage], 6, 2)
        + _fw(s.lnumstg[stage], 6, 1)
        + _iw(_nint(s.cnadstg[stage]), 6)
        + _fw(cnctmp, 6, 1)
        + _fw(1.0 - s.wfpav[stage], 6, 2)
        + _fw(1.0 - s.nfpav[stage], 6, 2)
    )


def _phase_line(s: State, first: int, last: int, index: int) -> str:
    """A line of the environment and stresses of a phase (``FORMAT 600``)."""
    pfpav = -99.0
    pfgav = -99.0
    return (
        " "
        + _aw(s.stname[first], 10)
        + " - "
        + _aw(s.stname[last], 10)
        + _iw(int(s.daysc[index]), 5)
        + _fw(s.tmaxav[index], 6, 1)
        + _fw(s.tminav[index], 6, 1)
        + _fw(s.sradav[index], 6, 1)
        + _fw(s.daylav[index], 7, 2)
        + _fw(s.raincp[index], 7, 1)
        + _fw(s.etc[index], 7, 1)
        + _fw(1.0 - s.wfpav[index], 7, 3)
        + _fw(1.0 - s.wfgav[index], 7, 3)
        + _fw(1.0 - s.nfpav[index], 7, 3)
        + _fw(1.0 - s.nfgav[index], 7, 3)
        + _fw(pfpav, 7, 2)
        + _fw(pfgav, 7, 2)
    )


def _productivity_line(label: str, value: float, unit: str) -> str:
    return _tab(label, 42) + _fw(value, 7, 1) + unit


def _per_unit_line(label: str, value: float, unit1: str, unit2: str) -> str:
    """``label, T42, F7.2, unit1, T75, '=', F7.1, unit2`` for a value per mm."""
    line = _tab(label, 42) + _fw(single(value * single(0.1)), 7, 2) + unit1
    return _tab(line, 75) + "=" + _fw(value, 7, 1) + unit2


def _overview(
    s: State,
    seasend: bool,
    run: int,
    runi: int,
    plyear: int,
    plday: int,
    values_305: list[tuple[Any, Any]],
    cwam: float,
    gwam: float,
    totir: float,
    written: bool,
) -> list[str]:
    """Return the lines that ``CER_Output`` writes to ``OVERVIEW.OUT`` after the header.

    ``written`` says whether DSSAT writes them, and so changes the sowing date (`_stage_line`).
    """
    lines = ["", "", "*SIMULATED CROP AND SOIL STATUS AT MAIN DEVELOPMENT STAGES", "  "]
    lines.append(" RUN NO.   " + _iw(run, 4) + "   " + _aw(s.ename, 60))
    if seasend:
        lines.append("  ")
        lines.append(" NB. RUN TERMINATED PREMATURELY (PROBABLY BECAUSE OF MISSING WEATHER DATA) ")
    lines.append("")
    lines.append(" ...... DATE ......  GROWTH STAGE BIOMASS   LEAF       CROP N      STRESS")
    lines.append(" YEARDOY DOM MON DAP ............. kg/ha AREA NUMBER  kg/ha   %   H2O    N")
    for stage in (7, 8, 9):
        lines.append(_stage_line(s, stage, plyear, plday, written))
    for stage in range(1, 7):
        if 0 < s.stgdoy[stage] < NOT_REACHED:
            lines.append(_stage_line(s, stage, plyear, plday, written))
    if run == 1 and runi == 1:
        lines.append("  ")
        lines.extend(_LEGEND)
    lines.append("  ")

    # 206: the main growth and development variables, simulated and measured
    lines.extend(["", "*MAIN GROWTH AND DEVELOPMENT VARIABLES", ""])
    lines.append(_tab("@     VARIABLE", 44) + "SIMULATED     MEASURED")
    lines.append(_tab("      --------", 44) + "---------     --------")
    for (label, kind), (simulated, measured) in zip(_LABELS_305, values_305, strict=True):
        if kind == "i":
            lines.append(" " * 6 + label + " " * 4 + _iw(simulated, 7) + " " * 6 + _iw(measured, 7))
        elif kind == "a":
            sim = _fw(simulated, 6, 3) if simulated > 0 else " -99.0"
            meas = _fw(measured, 6, 3) if measured > 0 else " -99.0"
            lines.append(" " * 6 + label + " " * 5 + sim + " " * 7 + meas)
        else:
            lines.append(
                " " * 6 + label + " " * 4 + _fw(simulated, 7, kind) + " " * 6
                + _fw(measured, 7, kind)
            )  # fmt: skip

    if run == 1 and runi == 1:
        lines.append("")
        lines.append("  Seed N must be added to N uptake to obtain a         ")
        lines.append("  balance with N in above-ground plus root material    ")
        lines.append("")
        lines.extend(_MEASURED_NOTE)
        lines.append("")

    lines.extend(_STRESS_HEADER)
    for tvi1 in range(1, 6):
        if tvi1 == 1:
            lines.append(_phase_line(s, 8, tvi1, tvi1))
        elif s.daysc[tvi1] > 0:
            lines.append(_phase_line(s, tvi1 - 1, tvi1, tvi1))
    if s.daysc[5] > 0:
        lines.append("  ")
        lines.append(_phase_line(s, 8, 5, 0))

    # Resource productivity calculations
    dmp_rain = grp_rain = dmp_et = grp_et = dmp_ep = grp_ep = dmp_irr = grp_irr = -99.0
    dmp_napp = grp_napp = dmp_nupt = grp_nupt = -99.0
    if s.raincp[0] > 1.0e-3:
        dmp_rain = single(cwam / s.raincp[0])
        grp_rain = single(gwam / s.raincp[0])
    if s.etc[0] > 1.0e-3:
        dmp_et = single(cwam / s.etc[0])
        grp_et = single(gwam / s.etc[0])
    if s.epc[0] > 1.0e-3:
        dmp_ep = single(cwam / s.epc[0])
        grp_ep = single(gwam / s.epc[0])
    if totir > 1.0e-3:
        dmp_irr = single(cwam / totir)
        grp_irr = single(gwam / totir)
    if s.iswnit != "N":
        if s.amtnit > 1.0e-3:
            dmp_napp = single(cwam / s.amtnit)
            grp_napp = single(gwam / s.amtnit)
        if s.nuad > 1.0e-3:
            dmp_nupt = single(cwam / s.nuad)
            grp_nupt = single(gwam / s.nuad)

    # Productivity outputs not written if run aborted
    if not seasend:
        lines.extend([_DASHES, "", "", "*RESOURCE PRODUCTIVITY", ""])
        lines.append(" Growing season length:" + _iw(int(s.daysc[0]), 4) + " days ")
        for resource, total, dmp, grp, name in (
            ("Precipitation", s.raincp[0], dmp_rain, grp_rain, "rain"),
            ("Evapotranspiration", s.etc[0], dmp_et, grp_et, "ET"),
            ("Transpiration", s.epc[0], dmp_ep, grp_ep, "EP"),
        ):
            lines.append("")
            lines.append(
                _productivity_line(f" {resource} during growth season", total, f" mm[{name}]")
            )
            lines.append(
                _per_unit_line(
                    "   Dry Matter Productivity", dmp, f" kg[DM]/m3[{name}]",
                    f" kg[DM]/ha per mm[{name}]",
                )
            )  # fmt: skip
            lines.append(
                _per_unit_line(
                    "   Yield Productivity", grp, f" kg[grain yield]/m3[{name}]",
                    f" kg[yield]/ha per mm[{name}]",
                )
            )  # fmt: skip
        if totir > 1.0e-3:
            lines.append("")
            lines.append(
                _productivity_line(" Irrigation during growing season", totir, " mm[irrig]")
            )
            lines.append(
                _per_unit_line(
                    "   Dry Matter Productivity", dmp_irr, " kg[DM]/m3[irrig]",
                    " kg[DM]/ha per mm[irrig]",
                )
            )  # fmt: skip
            lines.append(
                _per_unit_line(
                    "   Yield Productivity", grp_irr, " kg[grain yield]/m3[irrig]",
                    " kg[yield]/ha per mm[irrig]",
                )
            )  # fmt: skip
        if s.iswnit != "N":
            if s.amtnit > 1.0e-3:
                lines.append("")
                lines.append(
                    _productivity_line(
                        " N applied during growing season", s.amtnit, " kg[N applied]/ha"
                    )
                )
                lines.append(
                    _productivity_line(
                        "   Dry Matter Productivity", dmp_napp, " kg[DM]/kg[N applied]"
                    )
                )
                lines.append(
                    _productivity_line(
                        "   Yield Productivity", grp_napp, " kg[yield]/kg[N applied]"
                    )
                )
            if s.nuad > 1.0e-3:
                lines.append("")
                lines.append(
                    _productivity_line(
                        " N uptake during growing season", s.nuad, " kg[N uptake]/ha"
                    )
                )
                lines.append(
                    _productivity_line(
                        "   Dry Matter Productivity", dmp_nupt, " kg[DM]/kg[N uptake]"
                    )
                )
                lines.append(
                    _productivity_line("   Yield Productivity", grp_nupt, " kg[yield]/kg[N uptake]")
                )

    lines.extend(["", _DASHES])
    crop_name = {"WH": "WHEAT", "BA": "BARLEY"}.get(s.crop)  # Rye has no yield line
    if crop_name is not None:
        lines.extend(
            [
                "",
                " " * 10
                + crop_name
                + " YIELD : "
                + _iw(_nint(gwam), 8)
                + " kg/ha    [Dry weight] ",
                "",
            ]
        )
    lines.append("*" * 110)
    return lines
