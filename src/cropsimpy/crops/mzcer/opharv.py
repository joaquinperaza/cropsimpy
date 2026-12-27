"""What CERES-Maize reports to ``OVERVIEW.OUT`` and ``Evaluate.OUT`` (``MZ_OPHARV``).

Every day CERES-Maize tells ``OPSTRESS`` which of its phases is active and its stresses
(`plant_stres`); at the end of the season it compares its main results with the measurements
of the experiment (the FileA): `evaluate` gives the simulated and measured values, as the text
``MZ_OPHARV`` writes for them, that ``OPVIEW`` sets in ``OVERVIEW.OUT`` and ``OPSUM`` in
``Evaluate.OUT``.

Fortran source: ``Plant/CERES-Maize/MZ_OPHARV.for``, and ``READA_Dates`` and ``GETDESC`` of
``Utilities/READS.for`` (the descriptions come from ``DATA.CDE``).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cropsimpy.core.dates import timdif, to_yrdoy, y4k_doy, yr_doy
from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt, nint, single
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.opstress import PlantStres
from cropsimpy.io.observed import reada, real_of

# The headings of the FileA that CERES-Maize reads (OLAB), from index 1
OLAB = (
    "",
    "ADAT",
    "PD1T",
    "PDFT",
    "MDAT",
    "HWAM",
    "PWAM",
    "H#AM",
    "HWUM",
    "H#UM",
    "CWAM",
    "BWAM",
    "LAIX",
    "HIAM",
    "THAM",
    "GNAM",
    "CNAM",
    "SNAM",
    "GN%M",
    "CWAA",
    "CNAA",
    "L#SM",
    "EDAT",
)

# The descriptions of the variables in DATA.CDE (GETDESC), by heading
DESCRIPTIONS = {
    "ADAT": "Anthesis date (YrDoy)",
    "ADAP": "Anthesis day (dap)",
    "PD1T": "First pod date (YrDoy)",
    "PD1P": "First pod day (dap)",
    "PDFT": "First seed date (YrDoy)",
    "PDFP": "First seed day (dap)",
    "MDAT": "Physiological maturity date (YrDoy)",
    "MDAP": "Physiological maturity day (dap)",
    "HWAM": "Yield at harvest maturity (kg [dm]/ha)",
    "PWAM": "Pod/Ear/Panicle weight at maturity (kg [dm]/ha)",
    "H#AM": "Number at maturity (no/m2)",
    "HWUM": "Unit wt at maturity (g [dm]/unit)",
    "H#UM": "Number at maturity (no/unit)",
    "CWAM": "Biomass at maturity (total crop minus roots) (kg[d",
    "BWAM": "By-product produced (stalk) at maturity (kg[dm]/ha",
    "LAIX": "Leaf area index, maximum",
    "HIAM": "Harvest index at maturity",
    "THAM": "Threshing % at maturity",
    "GNAM": "Grain N at maturity (kg/ha)",
    "CNAM": "Tops N at maturity (kg/ha)",
    "SNAM": "Stem N at maturity (kg/ha)",
    "GN%M": "Grain N at maturity (%)",
    "CWAA": "Tops weight at anthesis (kg [dm]/ha)",
    "CNAA": "Tops N at anthesis (kg/ha)",
    "L#SM": "Leaf number per stem at maturity",
    "EDAT": "Emergence date (YrDoy)",
    "EDAP": "Emergence day (dap)",
}

# The phases of the environmental and stress summary (MZ_OPHARV, SEASINIT)
STAGE_NAMES = [
    "Planting to Harvest ...",
    "Emergence-End Juvenile ",
    "End Juvenil-Floral Init",
    "Floral Init-End Lf Grow",
    "End Lf Grth-Beg Grn Fil",
    "Grain Filling Phase ...",
]


def new_plant_stres() -> PlantStres:
    """Return the phases of CERES-Maize for ``OPSTRESS`` (``MZ_OPHARV``, ``SEASINIT``)."""
    return PlantStres(nstages=5, stage_name=list(STAGE_NAMES))


def plant_stres(s: State, plantstres: PlantStres) -> PlantStres:
    """Set today's stresses and active phases of the crop (``MZ_OPHARV``, ``OUTPUT``)."""
    plantstres.w_grow = s.turfac
    plantstres.w_phot = s.swfac
    plantstres.n_grow = s.agefac
    plantstres.n_phot = s.nstres
    plantstres.p_grow = s.pstres2
    plantstres.p_phot = s.pstres1
    active = [False] * 6
    if 0 < s.istage < 6:
        active[s.istage] = True
    if s.yrdoy >= s.yrplt:
        stg16 = s.stgdoy[16]
        active[0] = stg16 < 0 or (stg16 > 0 and s.yrdoy < stg16)
    plantstres.active = active
    return plantstres


@dataclass
class Evaluation:
    """The simulated and measured values of a run, as ``MZ_OPHARV`` writes them."""

    olap: list[str] = field(default_factory=list)  # Headings, from index 1 (dates as days)
    descrip: list[str] = field(default_factory=list)  # Descriptions, from index 1
    simulated: list[str] = field(default_factory=list)  # Values as text (CHARACTER*8)
    measured: list[str] = field(default_factory=list)


def reada_dates(xdat: str, yrsim: int, first_weather_date: int = -99) -> int:
    """Return a date of the FileA as YRDOY (``READA_Dates``).

    A day of the year is that of the start of the simulation or, if it is not after the start,
    of the next year; a year of two digits has the century of the weather file
    (`cropsimpy.core.dates.y4k_doy`).
    """
    try:
        idat = int(single(real_of(xdat)))
    except ValueError:
        raise ValueError(f"FileA: {xdat!r} is not a date") from None
    yr, isim = yr_doy(yrsim)
    if 0 < idat < 1000:
        idat = yr * 1000 + idat if idat > isim else (yr + 1) * 1000 + idat
    elif idat >= 1000:
        idat = y4k_doy(idat, first_weather_date)
    return idat


def evaluate(
    s: State,
    observed: Sequence[Mapping[str, Any]],
    trtnum: int,
    iplti: str,
    pbioms: float,
    bwam: float,
    isens: int = 0,
    first_weather_date: int = -99,
) -> Evaluation:
    """Return the simulated and measured values of the season (``MZ_OPHARV``, ``SEASEND``).

    ``observed`` holds the rows of the FileA (`cropsimpy.io.observed.read_observed`),
    ``trtnum`` the treatment (the rotation component in a sequence), ``pbioms`` the dry matter
    of the tops and ``bwam`` the by-product produced (kg/ha). The model state holds the rest,
    after the end of the season.
    """
    acount = 22
    descrip = [""] + [DESCRIPTIONS[code] for code in OLAB[1:]]
    olap = list(OLAB)
    x = reada(observed, OLAB, trtnum)
    yrsim = s.yrsim
    yrplt = s.yrplt

    def measured_day(index: int, code: str) -> int:
        idat = reada_dates(x[index], yrsim, first_weather_date)
        olap[index] = code
        descrip[index] = DESCRIPTIONS[code]
        if idat > 0 and iplti == "R" and isens == 0:
            return timdif(yrplt, idat)
        return -99

    dflr = measured_day(1, "ADAP")
    measured_day(2, "PD1P")
    measured_day(3, "PDFP")
    dmat = measured_day(4, "MDAP")
    demrg = measured_day(22, "EDAP")

    dnr1 = timdif(yrplt, s.isdate) if yrplt > 0 else -99
    if dnr1 <= 0:
        dnr1 = -99
    dnr7 = timdif(yrplt, s.mdate) if yrplt > 0 else -99
    if dnr7 <= 0:
        dnr7 = -99
    dnr0 = timdif(yrplt, s.yremrg)
    if dnr0 <= 0 or yrplt <= 0:
        dnr0 = -99

    def text(index: int) -> str:
        return a_fmt(x[index].rstrip(), 8)

    simulated = [""] * (acount + 1)
    measured = [""] * (acount + 1)
    simulated[1], measured[1] = i_fmt(dnr1, 8), i_fmt(dflr, 8)
    simulated[2], measured[2] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[3], measured[3] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[4], measured[4] = i_fmt(dnr7, 8), i_fmt(dmat, 8)
    simulated[5], measured[5] = i_fmt(nint(s.yield_), 8), text(5)
    simulated[6], measured[6] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[7], measured[7] = i_fmt(nint(s.gpsm), 8), text(7)
    simulated[8], measured[8] = f_fmt(s.skerwt, 8, 4), text(8)
    simulated[9], measured[9] = f_fmt(s.gpp, 8, 1), text(9)
    simulated[10], measured[10] = i_fmt(nint(pbioms), 8), text(10)
    simulated[11], measured[11] = i_fmt(nint(bwam), 8), text(11)
    simulated[12], measured[12] = f_fmt(s.maxlai_opharv, 8, 2), text(12)
    simulated[13], measured[13] = f_fmt(s.hi, 8, 3), text(13)
    simulated[14], measured[14] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[15], measured[15] = i_fmt(nint(s.gnup), 8), text(15)
    # NINT(WTNCAN*10.), NINT(CANWAA*10) and NINT(CANNAA*10): the product is a REAL, which
    # may be the half that NINT rounds up when the exact product is just below it.
    simulated[16], measured[16] = i_fmt(nint(single(s.wtncan * 10.0)), 8), text(16)
    simulated[17], measured[17] = i_fmt(nint(s.aptnup), 8), text(17)
    simulated[18], measured[18] = f_fmt(s.xgnp, 8, 1), text(18)
    simulated[19], measured[19] = i_fmt(nint(single(s.canwaa * 10.0)), 8), text(19)
    simulated[20], measured[20] = i_fmt(nint(single(s.cannaa * 10.0)), 8), text(20)
    simulated[21], measured[21] = f_fmt(s.xn, 8, 2), text(21)
    simulated[22], measured[22] = i_fmt(dnr0, 8), i_fmt(demrg, 8)
    return Evaluation(olap=olap, descrip=descrip, simulated=simulated, measured=measured)


def yrdoy_of(value: Any) -> int:
    """Return a date of a row of observed data as YRDOY (-99 when missing)."""
    if value is None:
        return -99
    if isinstance(value, int | float):
        return int(value)
    return to_yrdoy(value)
