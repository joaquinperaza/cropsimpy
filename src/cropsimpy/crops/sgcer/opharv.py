"""What CERES-Sorghum reports to ``OVERVIEW.OUT`` and ``Evaluate.OUT`` (``SG_OPHARV``).

Every day CERES-Sorghum tells ``OPSTRESS`` which of its phases is active and its stresses
(`plant_stres`); at the end of the season it compares its main results with the measurements
of the experiment (the FileA): `evaluate` gives the simulated and measured values, as the text
``SG_OPHARV`` writes for them, that ``OPVIEW`` sets in ``OVERVIEW.OUT`` and ``OPSUM`` in
``Evaluate.OUT``.

Fortran source: ``Plant/CERES-Sorghum/SG_OPHARV.for``, and ``READA_Dates`` and ``GETDESC`` of
``Utilities/READS.for`` (the descriptions come from ``DATA.CDE``).
"""

from collections.abc import Mapping, Sequence
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.mzcer.opharv import DESCRIPTIONS as CERES_DESCRIPTIONS
from cropsimpy.crops.mzcer.opharv import Evaluation, reada_dates
from cropsimpy.crops.opstress import PlantStres
from cropsimpy.crops.sgcer.state import State
from cropsimpy.io.observed import reada

# The headings of the FileA that CERES-Sorghum reads (OLAB), from index 1
OLAB = (
    "",
    "IDAT",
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
    **CERES_DESCRIPTIONS,
    "IDAT": "Panicle Initiation date (YrDoy)",
    "IDAP": "Panicle Initiation day (dap)",
}

# The phases of the environmental and stress summary (SG_OPHARV, SEASINIT)
STAGE_NAMES = [
    "Planting to Harvest ...",
    "Emergence-End Juvenile ",
    "End Juvenil-Panicle Ini",
    "Panicle Ini-End Lf Grow",
    "End Lf Grth-Beg Grn Fil",
    "Grain Filling Phase ...",
]


def new_plant_stres() -> PlantStres:
    """Return the phases of CERES-Sorghum for ``OPSTRESS`` (``SG_OPHARV``, ``SEASINIT``)."""
    return PlantStres(nstages=5, stage_name=list(STAGE_NAMES))


def plant_stres(s: State, plantstres: PlantStres) -> PlantStres:
    """Set today's stresses and active phases of the crop (``SG_OPHARV``, ``OUTPUT``)."""
    plantstres.w_grow = s.turfac
    plantstres.w_phot = s.swfac
    plantstres.n_grow = s.agefac
    plantstres.n_phot = s.nstres
    # SG_OPHARV has local P factors fixed at 1, even when the plant experiences P stress.
    plantstres.p_grow = plantstres.p_phot = 1.0
    active = [False] * 6
    if 0 < s.istage < 6:
        active[s.istage] = True
    if s.yrdoy >= s.yrplt:
        active[0] = s.mdate < 0 or (s.mdate > 0 and s.yrdoy <= s.mdate)
    plantstres.active = active
    return plantstres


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
    """Return the simulated and measured values of the season (``SG_OPHARV``, ``SEASEND``).

    ``observed`` holds the rows of the FileA (`cropsimpy.io.observed.read_observed`),
    ``trtnum`` the treatment (the rotation component in a sequence), ``pbioms`` the dry matter
    of the tops and ``bwam`` the by-product produced (kg/ha). The model state holds the rest,
    after the end of the season.
    """
    acount = 23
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

    dpin = measured_day(1, "IDAP")
    dflr = measured_day(2, "ADAP")
    dmat = measured_day(5, "MDAP")
    demrg = measured_day(23, "EDAP")

    dnr2 = timdif(yrplt, s.stgdoy[2]) if yrplt > 0 and s.stgdoy[2] > 0 else -99
    if dnr2 <= 0:
        dnr2 = -99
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
    simulated[1], measured[1] = i_fmt(dnr2, 8), i_fmt(dpin, 8)
    simulated[2], measured[2] = i_fmt(dnr1, 8), i_fmt(dflr, 8)
    simulated[3], measured[3] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[4], measured[4] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[5], measured[5] = i_fmt(dnr7, 8), i_fmt(dmat, 8)
    simulated[6], measured[6] = i_fmt(nint(s.yield_), 8), text(6)
    simulated[7], measured[7] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[8], measured[8] = i_fmt(nint(s.gpsm), 8), text(8)
    simulated[9], measured[9] = f_fmt(s.skerwt, 8, 4), text(9)
    simulated[10], measured[10] = f_fmt(s.gpp, 8, 1), text(10)
    simulated[11], measured[11] = i_fmt(nint(pbioms), 8), text(11)
    simulated[12], measured[12] = i_fmt(nint(bwam), 8), text(12)
    simulated[13], measured[13] = f_fmt(s.maxlai, 8, 2), text(13)
    simulated[14], measured[14] = f_fmt(s.hi, 8, 3), text(14)
    simulated[15], measured[15] = i_fmt(-99, 8), i_fmt(-99, 8)
    simulated[16], measured[16] = i_fmt(nint(s.gnup), 8), text(16)
    simulated[17], measured[17] = i_fmt(nint(f(s.wtncan * 10.0)), 8), text(17)
    simulated[18], measured[18] = i_fmt(nint(s.aptnup), 8), text(18)
    simulated[19], measured[19] = f_fmt(s.xgnp, 8, 1), text(19)
    simulated[20], measured[20] = i_fmt(nint(f(s.canwaa * 10)), 8), text(20)
    simulated[21], measured[21] = i_fmt(nint(f(s.cannaa * 10)), 8), text(21)
    simulated[22], measured[22] = f_fmt(s.xn, 8, 2), text(22)
    simulated[23], measured[23] = i_fmt(dnr0, 8), i_fmt(demrg, 8)
    return Evaluation(olap=olap, descrip=descrip, simulated=simulated, measured=measured)
