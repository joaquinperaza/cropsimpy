"""Seasonal results of SUBSTOR-Potato and the FileA comparison.

Fortran source: ``Plant/SUBSTOR-Potato/PT_OPHARV.for``.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.mzcer.opharv import DESCRIPTIONS, Evaluation, reada_dates
from cropsimpy.crops.opstress import PlantStres
from cropsimpy.crops.ptsub.state import State
from cropsimpy.io.observed import reada

OLAB = (
    "", "TDAT", "PD1T", "PDFT", "HDAT", "UWAH", "PWAM", "H#AM", "UYAH", "H#UM", "TWAH", "BWAM",
    "LAIX", "HIAM", "THAM", "UNAM", "TNAH", "CNAM", "UN%H", "CWAA", "CNAA", "L#SM", "EDAT",
)  # fmt: skip
# Their descriptions in DATA.CDE (GETDESC)
_DESCRIPTIONS = DESCRIPTIONS | {
    "TDAP": "Tuber initiation day (dap)",
    "UWAH": "Tuber dry weight (kg [dm]/ha) harvest",
    "UYAH": "Tuber fresh weight (Mg [fm]/ha) harvest",
    "TWAH": "Total wt, harvest (kg [dm]/ha)",
    "UNAM": "Tuber N at harvest (kg/ha)",
    "TNAH": "Tuber+stem+leaf N at harvest (kg/ha)",
    "UN%H": "Tuber N at harvest (%)",
}
# The three dates, which the overview and Evaluate.OUT give in days after planting
_DATES = {1: "TDAP", 4: "MDAP", 22: "EDAP"}
# The rows whose measured value is written; that of the others is -99
_MEASURED = (5, 8, 10, 11, 12, 15, 16, 17, 18)


def new_plant_stres() -> PlantStres:
    """Set the development phases of the stress table of OVERVIEW.OUT."""
    return PlantStres(
        nstages=2,
        stage_name=[
            "Planting to Harvest ...",
            "Emergence-Begin Tuber .",
            "Begin Tuber-Maturity ..",
            *["." * 23] * 3,  # EnvSum.csv has the names of the phases that potato does not use
        ],
    )


def plant_stres(s: State, stress: PlantStres) -> PlantStres:
    """Pass the stress factors of the day and the phases that it belongs to."""
    stress.w_grow, stress.w_phot = s.turfac, s.swfac
    stress.n_grow, stress.n_phot = s.agefac, s.nstres
    stress.p_grow = stress.p_phot = 1.0
    stress.active = [False] * 6
    if 0 < s.istage < 3:
        stress.active[s.istage] = True
    if s.yrdoy >= s.yrplt:
        stress.active[0] = s.mdate < 0 or 0 < s.yrdoy < s.mdate
    return stress


def _positive(days: int) -> int:
    return days if days > 0 else -99


def evaluate(
    s: State,
    observed: Sequence[Mapping[str, Any]],
    trtnum: int,
    iplti: str,
    isens: int = 0,
    first_weather_date: int = -99,
) -> Evaluation:
    """Compare the simulated values with the 22 that PT_OPHARV looks for in FileA."""
    olap = list(OLAB)
    x = reada(observed, OLAB, trtnum)
    measured = [""] + [
        a_fmt(text.rstrip(), 8) if row in _MEASURED else i_fmt(-99, 8)
        for row, text in enumerate(x[1:], 1)
    ]
    for row, code in _DATES.items():
        olap[row] = code
        date = reada_dates(x[row], s.yrsim, first_weather_date)
        days = timdif(s.yrplt, date) if date > 0 and iplti == "R" and isens == 0 else -99
        measured[row] = i_fmt(days, 8)

    dnr1 = _positive(timdif(s.yrplt, s.isdate))
    dnr7 = _positive(timdif(s.yrplt, s.mdate)) if s.yrplt >= 0 else -99
    dnr0 = _positive(timdif(s.yrplt, s.yremrg)) if s.yrplt > 0 else -99
    # PT_OPHARV takes the by-product at maturity as BIOMAS*10.*PLTPOP: a mass per m2 times the
    # plants per m2, and with the tubers in it.
    pbioms = f(s.biomas * 10.0)
    ptubnp = f(f(s.tubn * 100.0) / s.tubwt) if s.tubwt > 0.0 else 0.0
    simulated = [""] + [i_fmt(-99, 8)] * 22
    simulated[1] = i_fmt(dnr1, 8)
    simulated[4] = i_fmt(dnr7, 8)
    simulated[5] = i_fmt(nint(s.yield_), 8)
    simulated[8] = f_fmt(f(f(s.yield_ / 1000.0) / f(0.2)), 8, 2)  # Fresh yield, Mg/ha
    simulated[10] = i_fmt(nint(pbioms), 8)
    simulated[11] = i_fmt(nint(f(pbioms * s.pltpop)), 8)
    simulated[12] = f_fmt(s.maxlai, 8, 2)
    simulated[15] = f_fmt(f(f(s.tubn * 10.0) * s.pltpop), 8, 2)
    simulated[16] = f_fmt(s.totnup, 8, 2)
    simulated[17] = f_fmt(s.aptnup, 8, 2)
    simulated[18] = f_fmt(ptubnp, 8, 3)
    simulated[22] = i_fmt(dnr0, 8)
    descrip = [""] + [_DESCRIPTIONS[code] for code in olap[1:]]
    return Evaluation(olap=olap, descrip=descrip, simulated=simulated, measured=measured)


def harvest(
    s: State,
    hdate: int,
    observed: Sequence[Mapping[str, Any]],
    trtnum: int,
    iplti: str,
    compares_measured: bool = True,
    first_weather_date: int = -99,
) -> tuple[dict[str, float], Evaluation]:
    """Return the values of Summary.OUT and the comparison with FileA (SEASEND).

    ``compares_measured`` says whether PT_OPHARV reads the measurements, which the overview, the
    summary and the run mode decide: it takes the emergence date only there, and otherwise
    reports that of the last crop that did.
    """
    if compares_measured:
        s.yremrg = s.stgdoy[7]
    evaluation = evaluate(s, observed, trtnum, iplti, first_weather_date=first_weather_date)
    s.wtnsd = f(s.gnup / 10.0)
    pbioms = f(s.biomas * 10.0)
    hi = f(s.yield_ / pbioms) if s.biomas > 0.0 and s.yield_ >= 0.0 else 0.0
    planted = s.yrplt > 0
    # The haulm of a plant times 100, whatever the population, and in kg/ha: OPSUM takes tenths
    # of what it writes, so Summary.OUT has a thousand times the haulm of a plant.
    s.bwah = f(f(s.stovwt * 100.0) * s.harvfrac[2])
    values = {
        "PDAT": s.yrplt,
        "EDAT": s.yremrg,
        "ADAT": s.isdate,
        "MDAT": s.mdate if planted else -99,
        "HDAT": hdate,
        "EDAP": _positive(timdif(s.yrplt, s.yremrg)) if planted else -99,
        "ADAP": _positive(timdif(s.yrplt, s.isdate)) if planted else -99,
        "MDAP": _positive(timdif(s.yrplt, s.mdate)) if planted else -99,
        "DWAP": s.sdwtpl,
        "CWAM": pbioms,
        "HWAM": s.yield_,
        "HWAH": f(f(f(s.yield_ / 10.0) * s.harvfrac[1]) * 10.0),
        "BWAH": f(s.bwah * 10.0),
        "HWUM": 0.0,
        "H#AM": 0.0,
        "H#UM": 0.0,
        "NFXM": 0.0,
        "NUCM": s.wtnup,
        "CNAM": f(s.wtncan * 10.0),
        "GNAM": f(s.wtnsd * 10.0),
        "PWAM": 0.0,
        "LAIX": s.maxlai,
        "HIAM": hi,
        "CRST": s.cropstatus,
    }
    return values, evaluation
