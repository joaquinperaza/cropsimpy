"""Inputs of SUBSTOR-Potato and the state at the start of a season.

DSSAT-CSM passes the planting details and the cultivar to the crop model through a temporary
file, so that the model works with the values as that file has them: `cultivar_as_read` and
`population_as_read`.

Fortran sources: ``InputModule/ipexp.for`` (``IPPLNT_Inp``), ``InputModule/optempy2k.for``
(formats 70 to 73 and 1400) and the readers ``PT_IPPHEN``, ``PT_IPGRO``, ``PT_IPROOT`` and
``PT_IPSPE`` of ``Plant/SUBSTOR-Potato``.
"""

from dataclasses import dataclass

from cropsimpy.core.dates import to_yrdoy, yr_doy
from cropsimpy.core.fortran import as_written, f_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.lignin import SenLig
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.ptsub.phenol import sprout_factor
from cropsimpy.crops.ptsub.state import State
from cropsimpy.management import Planting
from cropsimpy.management.planting import check_planting

# FORMAT 1400: (A6,1X,A16,1X,A6,1X,F6.0,4(F6.1))
CULTIVAR_DECIMALS = {"G2": 0, "G3": 1, "PD": 1, "P2": 1, "TC": 1}


@dataclass
class Inputs:
    """The potato crop: its genotype, planting and switches. Dates are YYYYDDD integers."""

    cultivar: Cultivar
    ecotype: Ecotype
    species: Species
    planting: Planting
    yrsim: int
    yrplt: int
    iswwat: str = "N"
    iswnit: str = "N"
    slpf: float = 1.0  # Soil fertility factor
    # Phosphorus: only what a rotation keeps from its first crop. The input module does not let
    # a potato crop ask for it and SUBSTOR does not read it.
    iswpho: str = "N"
    senlig: SenLig | None = None
    harvfrac: tuple[float, float] = (1.0, 0.0)
    growth_report: bool = True


def cultivar_as_read(cultivar: Cultivar) -> dict[str, float]:
    """Return the coefficients of the cultivar as the crop model reads them.

    The temporary file has G2 without decimals and the other four with one: the PD of 0.536 of
    Russet Burbank is 0.5 for the model. Each has six columns, which ``OPTEMPY2K`` fills with
    asterisks when the number does not fit.
    """
    missing = [code for code in CULTIVAR_DECIMALS if code not in cultivar.coefficients]
    if missing:
        raise ValueError(f"PTSUB needs {', '.join(missing)} in the cultivar file")
    for code, decimals in CULTIVAR_DECIMALS.items():
        if "*" in f_fmt(f(cultivar.coefficients[code]), 6, decimals):
            reader = "PT_IPPHEN" if code in ("P2", "TC") else "PT_IPGRO"
            raise ValueError(
                f"the {code} of the cultivar, {cultivar.coefficients[code]:g}, does not fit in the "
                f"six columns that the input module writes it in: DSSAT-CSM stops when {reader} "
                "reads them"
            )
    return {
        code: f(as_written(cultivar.coefficients[code], decimals))
        for code, decimals in CULTIVAR_DECIMALS.items()
    }


def population_as_read(ppop: float, value: float) -> float:
    """Return a plant population as the crop model reads it from the temporary file.

    ``OPTEMPY2K`` writes ``value`` in six columns: with one decimal (``F6.1``), or without
    decimals (``I6``) for more than 9999 seeds per m2, ``ppop``. ``PT_IPPHEN`` and ``PT_IPGRO``
    read the last five with ``F5.1``: a population of 1000 plants/m2 or more loses its first
    digit (1234.5 is read as 234.5) and one without a decimal point has an implied decimal
    (12000 is read as 1200.0).
    """
    if ppop > 9999.0:
        field = f"{nint(value):6d}"
        scale = 10.0
    else:
        field = f"{as_written(value, 1):6.1f}"
        scale = 1.0
    if len(field) > 6:
        raise ValueError(
            f"a population of {value:g} plants/m2 does not fit in the columns that the input "
            "module writes it in: DSSAT-CSM stops when PT_GROSUB reads them"
        )
    return f(float(field[1:]) / scale)


def initialize(inputs: Inputs) -> State:
    """Return the state of the crop at the start of a season (SEASINIT)."""

    def value(x: float | None) -> float:
        return -99.0 if x is None else f(x)

    def coefficients(source: Species | Ecotype, codes: str, size: int = 1) -> list:
        kind = "species" if isinstance(source, Species) else "ecotype"
        result = []
        for code in codes.split():
            values = source.coefficients.get(code)
            values = values if isinstance(values, list) else [] if values is None else [values]
            if len(values) != size:
                raise ValueError(f"PTSUB needs {size} value(s) for {code} in the {kind} file")
            values = [f(x) for x in values]
            result.append(values if size > 1 else values[0])
        return result

    p = inputs.planting
    check_planting(p, "PT")
    ppop, ppoe = value(p.ppop), value(p.ppoe)
    if ppoe <= 0.0:
        ppoe = ppop
    sdwtpl = value(p.plwt)
    pltpop = population_as_read(ppop, ppoe)
    if pltpop == 0.0:
        raise ValueError(
            f"PTSUB reads a population of {ppoe:g} plants/m2 at emergence as zero: DSSAT-CSM "
            "stops with a division by zero"
        )
    if "*" in f_fmt(value(p.sprl), 5, 1):
        raise ValueError(
            f"a length of the sprout (SPRL) of {p.sprl:g} does not fit in the five columns that the "
            "input module writes it in: DSSAT-CSM stops when PT_IPPHEN reads them"
        )
    cultivar = cultivar_as_read(inputs.cultivar)
    rue1, rue2 = coefficients(inputs.ecotype, "RUE1 RUE2")
    co2x, co2y = coefficients(inputs.species, "CO2X CO2Y", 10)
    senst, sensf = coefficients(inputs.species, "SENST SENSF", 4)
    rwuep1, pormin, rwumx, rlwr = coefficients(inputs.species, "RWEP PORM RWMX RLWR")

    s = State(
        yrsim=inputs.yrsim,
        yrplt=inputs.yrplt,
        iswwat=inputs.iswwat,
        iswnit="N" if inputs.iswwat == "N" else inputs.iswnit,
        # PT_IPPHEN reads the last three digits of the date: the day of the year, or -99
        iemrg=-99 if p.edate is None else yr_doy(to_yrdoy(p.edate))[1],
        plants=population_as_read(ppop, ppop),
        pltpop=pltpop,
        plme=p.plme or "",
        sdepth=f(as_written(value(p.pldp), 1)),
        sdwtpl=f(as_written(sdwtpl, 0)),
        sprlap=f(as_written(value(p.sprl), 1)),
        **{code.lower(): x for code, x in cultivar.items()},
        rue1=rue1,
        rue2=rue2,
        co2x=[0.0, *co2x],
        co2y=[0.0, *co2y],
        senst=senst,
        sensf=sensf,
        rwuep1=rwuep1,
        pormin=pormin,
        rwumx=rwumx,
        rlwr=rlwr,
        slpf=f(inputs.slpf),
        harvfrac=[0.0, *map(f, inputs.harvfrac)],
        iswpho=inputs.iswpho,
    )
    s.stgdoy[14] = s.yrsim
    s.spgrof = sprout_factor(s.sprlap)
    if s.plme == "B":
        s.bwratio = 0.5
    # Only 80 % of the carbohydrate of the seed piece feeds the plant, in g/plant
    s.seedrv = f(f(s.sdwtpl / f(s.pltpop * 10.0)) * f(0.8))
    return s
