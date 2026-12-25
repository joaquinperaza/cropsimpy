"""CERES-Rice inputs and seasonal initialization.

Fortran sources: InputModule/ipexp.for (IPPLNT_Inp), optempy2k.for (formats 70
and 1985), Plant/CERES-Rice/RICE.for, RI_Phenol.for, RI_Rootgr.for,
RI_Grosub.for, RI_Ipcrop.for and RI_GNURSE.for.
"""

from dataclasses import dataclass
from math import sqrt

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import as_written, nint
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.ceres.lignin import SenLig
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.ricer.phenol import rice_init
from cropsimpy.crops.ricer.state import State
from cropsimpy.management import Planting

# FORMAT 1985. The cultivar's ECO# is not dereferenced by RICER.
_DECIMALS = dict(
    zip(
        [
            "P1",
            "P2R",
            "P5",
            "P2O",
            "G1",
            "G2",
            "G3",
            "PHINT",
            "THOT",
            "TCLDP",
            "TCLDF",
            "FOZ1",
            "SFOZ1",
            "OBASE",
        ],
        (1, 1, 1, 1, 1, 3, 2, 2, 1, 1, 1, 2, 2, 1),
        strict=True,
    )
)


@dataclass
class Inputs:
    """Rice planting and genotype data. Dates use DSSAT's YYYYDDD integers."""

    cultivar: Cultivar
    species: Species
    planting: Planting
    yrsim: int
    yrplt: int
    iswwat: str = "N"
    iswnit: str = "N"
    slpf: float = 1.0
    iswdis: str = "N"
    senlig: SenLig | None = None
    harvfrac: tuple[float, float] = (1.0, 0.0)
    growth_report: bool = True
    iswpho: str = "N"  # Phosphorus: only what a rotation keeps from its first crop


def cultivar_as_read(cultivar: Cultivar) -> dict[str, float]:
    """Return the coefficients written to DSSAT48.INP by OPTEMPY2K."""
    return {
        code: as_written(value, _DECIMALS[code]) if code in _DECIMALS else value
        for code, value in cultivar.coefficients.items()
    }


def _gnurse(s: State) -> None:
    """Determine the start of the nursery period (GNURSE)."""
    s.yrnurse = s.yrsim
    if s.itrans in (2, 4):
        if timdif(s.yrsow, s.yrplt) == int(s.tage):
            if s.yrsim <= s.yrplt:
                s.yrnurse = min(s.yrsim, s.yrsow)
        else:
            s.yrnurse = min(s.yrsim, s.yrsow)
            if s.yrsim < s.yrplt:
                s.yrnurse = s.yrsow


def initialize(inputs: Inputs) -> State:
    """Read the model inputs and initialize the season, before the first INTEGR call."""

    def value(x: float | None) -> float:
        return -99.0 if x is None else r(x)

    def written(x: float, decimals: int) -> float:
        return r(as_written(x, decimals))

    def sp(code: str, size: int = 1) -> list[float]:
        values = inputs.species.coefficients.get(code, [])
        if len(values) != size:
            raise ValueError(f"RICER needs {size} value(s) for {code} in the species file")
        return [r(x) for x in values]

    cul = cultivar_as_read(inputs.cultivar)
    for code in _DECIMALS:
        if code not in cul:
            raise ValueError(f"RICER needs {code} in the cultivar file")

    p = inputs.planting
    plants, pltpop = value(p.ppop), value(p.ppoe)
    if pltpop <= 0.0 and plants > 0.0:
        pltpop = plants
    if pltpop <= 0.0:
        raise ValueError("the plant population of the planting details is missing")
    rowspc = value(p.plrs)
    if rowspc <= 0.0:
        rowspc = r(r(1.0 / r(sqrt(pltpop))) * 100.0)
    sdepth = value(p.pldp)
    if not 0.0 < sdepth <= 100.0:
        raise ValueError("the planting depth must be positive and at most 100 cm")
    plme = (p.plme or "").upper()
    if len(plme) != 1 or plme not in "TSPNRCBHIV":
        raise ValueError(f"invalid planting method {plme!r} (PLME)")
    atemp = written(value(p.penv), 1)
    if plme == "T" and atemp < 0.0:
        raise ValueError("transplanted rice needs a nursery temperature (PENV)")
    if plants > 9999.0:
        plants, pltpop = r(nint(plants)), r(nint(pltpop))
    else:
        plants, pltpop = written(plants, 1), written(pltpop, 1)
    sdepth = written(sdepth, 1)
    # RI_IPROOTGR runs during SEASINIT even when WATER=N.
    if sdepth <= 0.0:
        sdepth = 2.0
    s = State(
        yrsim=inputs.yrsim,
        yrplt=inputs.yrplt,
        yrsow=inputs.yrplt,
        yrnurse=inputs.yrsim,
        iswwat=inputs.iswwat,
        iswdis=inputs.iswdis,
        slpf=r(inputs.slpf),
        harvfrac=[0.0, *map(r, inputs.harvfrac)],
        iswnit="N" if inputs.iswwat == "N" else inputs.iswnit,
        plants=plants,
        pltpop=pltpop,
        plme=plme,
        rowspc=r(written(rowspc, 0) / 100.0),
        sdepth=sdepth,
        sdwtpl=written(value(p.plwt), 0),
        tage=written(value(p.page), 0),
        atemp=atemp,
        plph=written(value(p.plph), 1),
        modelver=int(sp("SHME")[0]),
        shockfac=sp("SHFC")[0],
        co2x=[0.0, *sp("CO2X", 10)],
        co2y=[0.0, *sp("CO2Y", 10)],
        rwuep1=sp("RWEP")[0],
        pormin=sp("PORM")[0],
        rwumx=sp("RWMX")[0],
        rlwr=sp("RLWR")[0],
        **{code.lower(): r(cul[code]) for code in _DECIMALS},
    )
    s.stgdoy[14] = s.yrsim
    s.p1t = s.p1
    rice_init(s, s.yrsim)
    s.istage = 1 if s.itrans == 3 else 7
    s.seedrv = s.g2
    if s.iswnit == "Y":
        s.tanc = r(0.044)
        s.rootn = r(r(0.022) * s.rtwt)
        s.stovn = r(s.stovwt * s.tanc)
    s.shkinit = s.itrans in (2, 3)
    _gnurse(s)
    return s
