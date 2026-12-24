"""Seasonal CERES-Rice results and the FileA comparison.

Fortran sources: Plant/CERES-Rice/RI_Opharv.for and Utilities/READS.for.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt, nint
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.mzcer.opharv import DESCRIPTIONS, Evaluation, reada_dates
from cropsimpy.crops.opstress import PlantStres
from cropsimpy.crops.ricer.state import State
from cropsimpy.io.observed import reada

OLAB = (
    "",
    "IDAT",
    "ADAT",
    "MDAT",
    "HWAM",
    "HWUM",
    "H#AM",
    "P#AM",
    "LAIX",
    "CWAA",
    "CNAA",
    "CWAM",
    "BWAM",
    "HIAM",
    "L#SM",
    "GNAM",
    "CNAM",
    "SNAM",
    "GN%M",
    "EDAT",
)
_DESCRIPTIONS = DESCRIPTIONS | {
    "IDAP": "Panicle Initiation day (dap)",
    "P#AM": "Pod or panicle number (no/m2)",
}


def new_plant_stres() -> PlantStres:
    """Set the rice development phases used by OPSTRESS."""
    return PlantStres(
        nstages=5,
        stage_name=[
            "Planting to Harvest ...",
            "Emergence-End Juvenile ",
            "End Juvenil-Panicl Init",
            "Panicl Init-End Lf Grow",
            "End Lf Grth-Beg Grn Fil",
            "Grain Filling Phase ...",
        ],
    )


def plant_stres(s: State, stress: PlantStres) -> PlantStres:
    """Update the active phases, including phase zero until the day before maturity."""
    stress.w_grow, stress.w_phot = s.turfac, s.swfac
    stress.n_grow, stress.n_phot = s.agefac, s.nstres
    stress.p_grow, stress.p_phot = s.pstres2, s.pstres1
    stress.active = [False] * 6
    if 0 < s.istage < 6:
        stress.active[s.istage] = True
    if s.yrdoy >= s.yrplt:
        stress.active[0] = s.mdate < 0 or 0 < s.yrdoy < s.mdate
    return stress


def _dap(yrplt: int, date: int) -> int:
    days = timdif(yrplt, date) if yrplt > 0 else -99
    return days if days > 0 else -99


def evaluate(
    s: State,
    observed: Sequence[Mapping[str, Any]],
    trtnum: int,
    iplti: str,
    hi: float,
    yremrg: int,
    isens: int = 0,
    first_weather_date: int = -99,
) -> Evaluation:
    """Compare calculated values with the 19 observations read by RI_OPHARV."""
    olap = list(OLAB)
    x = reada(observed, OLAB, trtnum)
    measured = [""] + [a_fmt(text.rstrip(), 8) for text in x[1:]]
    for index, code in ((1, "IDAP"), (2, "ADAP"), (3, "MDAP"), (19, "EDAP")):
        olap[index] = code
        start = s.yrplt if index == 2 else s.yrsim
        date = reada_dates(x[index], start, first_weather_date)
        days = timdif(s.yrplt, date) if date > 0 and iplti == "R" and isens == 0 else -99
        measured[index] = i_fmt(days, 8)
    # RI_OPHARV:356-369 asks for a planting date only for the maturity: the days to the panicle
    # initiation and to the anthesis of a crop that was never planted are TIMDIF from a YRPLT
    # of -99 (3653232 to a stage that did not happen, 99 to an anthesis date of zero).
    dnr0 = timdif(s.yrplt, s.stgdoy[2])
    dnr1 = timdif(s.yrplt, s.isdate)
    dnr7 = timdif(s.yrplt, s.mdate)
    simulated = [
        "",
        i_fmt(dnr0 if dnr0 > 0 else -99, 8),
        i_fmt(dnr1 if dnr1 > 0 else -99, 8),
        i_fmt(dnr7 if dnr7 > 0 and s.yrplt >= 0 else -99, 8),
        i_fmt(nint(s.dyield), 8),
        f_fmt(s.skerwt, 8, 4),
        i_fmt(nint(s.gpsm), 8),
        f_fmt(r(r(s.tilno + 1.0) * s.pltpop), 8, 2),
        f_fmt(s.maxlai, 8, 2),
        i_fmt(nint(r(s.canwaa * 10.0)), 8),
        i_fmt(nint(r(s.cannaa * 10.0)), 8),
        i_fmt(nint(s.pbioms), 8),
        i_fmt(nint(s.stover), 8),
        f_fmt(hi, 8, 3),
        i_fmt(s.leafno, 8),
        i_fmt(nint(s.gnup), 8),
        i_fmt(nint(s.totnup), 8),
        i_fmt(nint(s.aptnup), 8),
        f_fmt(s.xgnp, 8, 2),
        i_fmt(_dap(s.yrplt, yremrg), 8),
    ]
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
    """Return the harvest and FileA records and prepare the weights for HRes_Ceres.

    ``compares_measured`` says whether RI_OPHARV reads the measurements, which the overview, the
    summary and the run mode decide. It sets the emergence date and the population there.
    """
    s.sdwt = r(s.dyield / 10.0)
    sdwtah = r(s.sdwt * s.harvfrac[1])
    s.topwt = r(s.biomas * s.plants)
    wtnup = r(r(s.grainn + s.stovn) * s.plants)
    s.wtnsd = r(s.grainn * s.plants)
    hi = r(s.grnwt / s.biomas) if s.biomas > 0.0 and s.grnwt >= 0.0 else 0.0
    bwah = r(s.stover * s.harvfrac[2])
    # Transplanted plants can have an emergence date equal to the planting
    # date. Summary keeps that date, whereas Evaluate reports a missing DAP.
    if compares_measured:
        s.yremrg = s.stgdoy[9] if s.stgdoy[9] < 9999999 else s.stgdoy[11]
        s.pltpop = s.plants
    yremrg = s.yremrg
    evaluation = evaluate(
        s, observed, trtnum, iplti, hi, yremrg, first_weather_date=first_weather_date
    )
    sdrate = r(r(r(s.skerwt * s.pltpop) / r(0.8)) * 10.0)
    s.podwt = r(s.panwt * s.pltpop)
    # RI_OPHARV sends BWAH in g/m², OPSUM writes it in kg/ha.
    bwah = r(bwah / 10.0)
    values = {
        "PDAT": s.yrplt,
        "EDAT": yremrg,
        "ADAT": s.isdate,
        "MDAT": s.mdate if s.yrplt > 0 else -99,
        "HDAT": hdate,
        "EDAP": _dap(s.yrplt, yremrg),
        "ADAP": _dap(s.yrplt, s.isdate),
        "MDAP": _dap(s.yrplt, s.mdate),
        "DWAP": sdrate,
        "CWAM": r(s.topwt * 10.0),
        "HWAM": r(s.sdwt * 10.0),
        "HWAH": r(sdwtah * 10.0),
        "BWAH": r(bwah * 10.0),
        "HWUM": s.skerwt,
        "H#AM": s.gpsm,
        "H#UM": s.gpp,
        "NFXM": 0.0,
        "NUCM": r(wtnup * 10.0),
        "CNAM": r(wtnup * 10.0),
        "GNAM": r(s.wtnsd * 10.0),
        "PWAM": r(s.podwt * 10.0),
        "LAIX": s.maxlai,
        "HIAM": hi,
        "CRST": s.crop_status,
    }
    return values, evaluation
