"""Run inputs of CERES-Sorghum.

Fortran sources: InputModule/IPVAR.for, ipexp.for and optempy2k.for,
Plant/CERES-Sorghum/SG_CERES.for and Plant/CERES-SharedFiles/SLigCeres.for.
"""

from functools import partial
from math import sqrt

from cropsimpy.core.fortran import as_written, nint, single
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.genotype import Cultivar
from cropsimpy.crops.sgcer.state import State

# OPTEMPY2K, FORMAT 1900. The intermediate file drops digits before SG_CERES
# reads the cultivar. The original Cultivar must retain them for OPHEAD.
_DECIMALS = {
    "P1": 1,
    "P2": 2,
    "P2O": 1,
    "P2R": 1,
    "PANTH": 1,
    "P3": 1,
    "P4": 2,
    "P5": 1,
    "PHINT": 1,
    "G1": 1,
    "G2": 1,
}


def cultivar_as_read(cultivar: Cultivar) -> dict[str, float]:
    """Return the cultivar values as written to DSSAT48.INP, including the optional pair."""
    source = cultivar.coefficients
    try:
        values = {code: as_written(source[code], places) for code, places in _DECIMALS.items()}
    except KeyError as error:
        raise ValueError(f"the cultivar lacks the coefficient {error}") from None

    # IPVAR turns values < 0.01 into -99. FORMAT 1901 is written only if
    # BOTH values are strictly greater than 0.01 before decimal rounding.
    pbase = single(source.get("PBASE", 0.0))
    psat = single(source.get("PSAT", 0.0))
    if pbase > single(0.01) and psat > single(0.01):
        values["PBASE"] = as_written(pbase, 2)
        values["PSAT"] = as_written(psat, 2)
    else:
        values["PBASE"] = values["PSAT"] = -99.0
    return values


def _planting(s: State, inputs: Inputs) -> None:
    # IPPLNT_Inp uses the unrounded population for the square arrangement.
    plants, pltpop = single(inputs.ppop), single(inputs.ppoe)
    if pltpop <= 0.0:
        pltpop = plants
    if pltpop <= 0.0:
        raise ValueError("the plant population of the planting details is missing")
    rowspc = single(inputs.plrs)
    if rowspc <= 0.0:
        rowspc = single(single(1.0 / single(sqrt(pltpop))) * 100.0)
    azir = single(inputs.plrd)
    if -90.0 < azir < 0.0 or azir > 99999.0:
        raise ValueError("invalid row direction (PLRD)")
    sdepth = single(inputs.pldp)
    if not 0.0 < sdepth <= 100.0:
        raise ValueError("the planting depth must be positive and at most 100 cm")
    method = (inputs.plme or "").upper()
    if len(method) != 1 or method not in "TSPNRCBHIV":
        raise ValueError(f"invalid planting method {method!r} (PLME)")
    if method == "T" and single(inputs.plwt) < 0.0:
        raise ValueError("transplant weight (PLWT) must be nonnegative")

    # OPTEMPY2K formats 70-73, read back as REAL by SG_CERES format 60.
    s.pltpop = single(nint(pltpop) if plants > 9999.0 else as_written(pltpop, 1))
    s.rowspc = single(as_written(rowspc, 0))
    s.sdepth = single(as_written(sdepth, 1))


def _species(s: State, inputs: Inputs) -> None:
    spe = inputs.species.coefficients

    def read(code: str, count: int = 1) -> list[float]:
        values = spe.get(code)
        if not values or len(values) < count:
            raise ValueError(f"the species lacks the coefficient {code}")
        return [single(value) for value in values[:count]]

    s.prftc = [0.0, *read("PRFTC", 4)]
    s.rgfil = [0.0, *read("RGFIL", 4)]
    s.parsr = read("PARSR")[0]
    s.co2x = [0.0, *read("CO2X", 10)]
    s.co2y = [0.0, *read("CO2Y", 10)]
    s.fslfw = read("FSLFW")[0]
    s.fslfn = read("FSLFN")[0]
    if s.iswpho != "N":
        s.fslfp = read("FSLFP")[0]
    s.dsgt = read("DSGT")[0]
    s.dget = read("DGET")[0]
    s.swcg = read("SWCG")[0]
    s.pormin = read("PORM")[0]
    s.rwumx = read("RWMX")[0]
    s.rlwr = read("RLWR")[0]
    s.rwuep1 = read("RWUEP1")[0]
    s.sla1 = read("SLA1")[0]
    s.sla2 = read("SLA2")[0]
    s.sla3 = read("SLA3")[0]

    # SG_GROSUB asks SenLig_Ceres for leaf and root only. The remaining
    # fractions are used by HRes_Ceres when a sequence is harvested.
    memory = inputs.senlig if inputs.senlig is not None else SenLig()
    s.senlig = partial(senlig_ceres, memory, s.crop, spe)
    lignin = s.senlig("PLIGLF", "PLIGRT")
    s.pliglf = lignin["PLIGLF"]
    s.pligrt = lignin["PLIGRT"]


def init(s: State, inputs: Inputs) -> None:
    """Read the planting details and genotype once for this run (RUNINIT)."""
    if inputs.crop.upper() != "SG":
        raise ValueError("SGCER requires the crop code SG")
    if inputs.cultivar.eco and inputs.ecotype.id != inputs.cultivar.eco:
        raise ValueError(f"SGCER cannot find ecotype {inputs.cultivar.eco} (error 38)")
    s.crop = "SG"
    s.yrsim, s.yrplt = inputs.yrsim, inputs.yrplt
    s.iswwat, s.iswnit = inputs.iswwat, inputs.iswnit
    s.iswpho, s.iswpot, s.iswdis = inputs.iswpho, inputs.iswpot, inputs.iswdis
    s.slpf = single(inputs.slpf)
    s.harvfrac = [0.0, *map(single, inputs.harvfrac)]
    _planting(s, inputs)
    for code, value in cultivar_as_read(inputs.cultivar).items():
        setattr(s, code.lower(), single(value))
    _species(s, inputs)
    # STPC and RTPC in the species file are ignored by SG_CERES.
    eco = inputs.ecotype.coefficients
    for code in ("TBASE", "TOPT", "ROPT", "GDDE", "RUE", "KCAN", "STPC", "RTPC", "TILFC", "PLAM"):
        if code not in eco:
            raise ValueError(f"the ecotype lacks the coefficient {code}")
        setattr(s, "tilfac" if code == "TILFC" else code.lower(), single(eco[code]))
    if s.plam <= 0.0:
        raise ValueError("SGCER requires a positive ecotype PLAM (error 37)")
