"""Inputs of the CERES-Maize model (the file reading of the ``RUNINIT`` phase).

Takes the coefficients of the cultivar, the ecotype and the species and the planting details
as the routines of the model read them. The cultivar and the planting details reach the model
through the temporary file of DSSAT-CSM's input module, rounded to the decimals it writes them
with; the ecotype and the species are read from their own files.

Fortran source: the ``RUNINIT`` sections of ``Plant/CERES-Maize/MZ_PHENOL.for`` and
``MZ_GROSUB.for``, and for the rounding ``InputModule/optempy2k.for`` and ``IPPLNT_Inp`` of
``InputModule/ipexp.for``. The lignin fractions come from ``SenLig_Ceres``
(`cropsimpy.crops.ceres.lignin`), as ``MZ_GROSUB`` asks for them.
"""

from dataclasses import dataclass
from functools import partial
from math import sqrt
from pathlib import Path
from typing import Any

from cropsimpy.core.fortran import as_written, single
from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.mzcer.state import _COEFFICIENTS, State

# Decimals with which the input module writes the cultivar coefficients for the model:
# G3 = 8.168 reaches the model as 8.17.
_CULTIVAR_DECIMALS = {"P1": 1, "P2": 3, "P5": 1, "G2": 1, "G3": 2, "PHINT": 2}


@dataclass
class Inputs:
    """What the model needs to know about the run, besides the genotype."""

    crop: str  # "MZ"
    cultivar: Cultivar
    ecotype: Ecotype
    species: Species
    yrsim: int  # First day of the simulation
    yrplt: int  # Planting date
    ppop: float  # Plants per m2 at seeding
    ppoe: float  # Plants per m2 at emergence; if it is not positive, those at seeding count
    plrs: float  # Row spacing, cm; if it is not positive, that of a square arrangement
    pldp: float  # Planting depth, cm
    iswwat: str = "N"  # Water balance simulated: Y or N
    iswnit: str = "N"  # Nitrogen balance simulated: Y or N
    iswpho: str = "N"  # Phosphorus simulated
    iswpot: str = "N"  # Potassium simulated
    iswdis: str = "N"  # Pests and diseases simulated
    slpf: float = 1.0  # Soil fertility factor
    harvfrac: tuple[float, float] = (1.0, 0.0)  # Fractions of product and by-product harvested
    # The volume of soil in contact with roots, which the plant and the soil P models share
    # (cropsimpy.crops.plantp.RootSoilVol): a new one if not given
    rootsoilvol: Any = None
    # The outputs of the plant P model (cropsimpy.crops.plantp.OpPlantP), if they are asked for
    plantp_outputs: Any = None
    path_t: Path | None = None  # FileT observations of pest damage
    treatment_number: int = 1
    # The run, for the dates of the pest observations (IPPROG)
    multi: int = 1  # Season of a seasonal run, from 1 (MULTI)
    rnmode: str = "B"  # Run mode (RNMODE)
    yrdif: int = 0  # Years between the experiment and a run of a sequence (YRDIF)
    experiment_dir: Path | None = None  # Run directory for local pest coefficients (IPEXP)
    model: str = "MZCER"  # Crop model of the run, which names its pest coefficient file
    # What SenLig_Ceres keeps between the runs of a session
    # (cropsimpy.crops.ceres.lignin.SenLig): a new one if not given
    senlig: SenLig | None = None
    plrd: float = -99.0  # Row direction for IXIM (degrees)


def cultivar_as_read(cultivar: Cultivar) -> dict[str, float]:
    """Return the cultivar coefficients as the crop module receives them in DSSAT-CSM."""
    values = dict(cultivar.coefficients)
    for code, decimals in _CULTIVAR_DECIMALS.items():
        if code in values:
            values[code] = as_written(values[code], decimals)
    return values


def init(s: State, inputs: Inputs) -> None:
    """Fill a fresh `State` with the coefficients and the options of a run."""
    s.crop = inputs.crop.upper()
    s.iswwat = inputs.iswwat
    s.iswnit = inputs.iswnit
    s.iswpho = inputs.iswpho
    s.iswpot = inputs.iswpot
    s.iswdis = inputs.iswdis
    s.yrsim = inputs.yrsim
    s.yrplt = inputs.yrplt
    s.slpf = inputs.slpf
    s.harvfrac = [0.0, *inputs.harvfrac]

    # Planting details, as the input module passes them. The population is that at emergence.
    pltpop = inputs.ppoe
    if pltpop <= 0.0 and inputs.ppop > 0.0:
        pltpop = inputs.ppop
    if pltpop <= 0.0:
        raise ValueError("the plant population of the planting details is missing")
    rowspc = inputs.plrs
    if rowspc <= 0.0:
        rowspc = single(single(1.0 / single(sqrt(single(pltpop)))) * 100.0)
    if inputs.pldp <= 0.0 or inputs.pldp > 100.0:
        raise ValueError("the planting depth of the planting details is missing")
    s.pltpop = as_written(pltpop, 1)
    s.rowspc = as_written(rowspc, 0)
    s.sdepth = as_written(inputs.pldp, 1)

    # Cultivar
    cul = cultivar_as_read(inputs.cultivar)
    try:
        s.p1 = cul["P1"]
        s.p2 = cul["P2"]
        s.p5 = cul["P5"]
        s.g2 = cul["G2"]
        s.g3 = cul["G3"]
        s.phint = cul["PHINT"]
    except KeyError as error:
        raise ValueError(f"the cultivar lacks the coefficient {error}") from None

    # Ecotype
    eco = inputs.ecotype.coefficients

    def ec(code: str, *other: str) -> float:
        for name in (code, *other):
            if name in eco:
                return eco[name]
        raise ValueError(f"the ecotype lacks the coefficient {code}")

    s.tbase = ec("TBASE")
    s.topt = ec("TOPT")
    s.ropt = ec("ROPT")
    s.p2o = ec("P2O", "P20")  # The header of MZCER048.ECO says P20.
    s.djti = ec("DJTI")
    s.gdde = ec("GDDE")
    s.dsgft = ec("DSGFT")
    s.rue = ec("RUE")
    s.kcan = ec("KCAN")
    # The cold sensitivity and the number of cold days are optional.
    s.tsen = eco.get("TSEN", 6.0)
    if s.tsen < 1.0e-6:
        s.tsen = 6.0
    s.cday = int(eco.get("CDAY", 15))
    if s.cday < 0:
        s.cday = 15
    s.foz1 = eco.get("FOZ1", 0.0)
    s.sfoz1 = eco.get("SFOZ1", 0.0)
    s.obase = eco.get("OBASE", 0.0)

    # Species. DSSAT-CSM reads these by their position in each section of the file.
    spe = inputs.species.coefficients

    def sp(code: str, size: int = 1) -> list[float]:
        values = spe.get(code)
        if values is None or len(values) < size:
            raise ValueError(f"the species lacks the coefficient {code}")
        return values

    s.prftc = [0.0, *sp("PRFTC", 4)[:4]]
    s.rgfil = [0.0, *sp("RGFIL", 4)[:4]]
    s.parsr = sp("PARSR")[0]
    s.co2x = [0.0, *sp("CO2X", 10)[:10]]
    s.co2y = [0.0, *sp("CO2Y", 10)[:10]]
    s.fslfw = sp("FSLFW")[0]
    s.fslfn = sp("FSLFN")[0]
    # The response to phosphorus stress is read only when phosphorus is simulated: without
    # it the coefficient keeps the zero of a variable that was never set (or the value of a
    # run before, which does not matter: without phosphorus there is no phosphorus stress).
    s.fslfp = sp("FSLFP")[0] if s.iswpho != "N" else 0.0
    s.sdsz = sp("SDSZ")[0]
    s.rsgr = sp("RSGR")[0]
    s.rsgrt = sp("RSGRT")[0]
    s.carbot = sp("CARBOT")[0]
    s.dsgt = sp("DSGT")[0]
    s.dget = sp("DGET")[0]
    s.swcg = sp("SWCG")[0]
    s.stmwte = sp("STMWTE")[0]
    s.rtwte = sp("RTWTE")[0]
    s.lfwte = sp("LFWTE")[0]
    s.seedrve = sp("SEEDRVE")[0]
    s.leafnoe = sp("LEAFNOE")[0]
    s.plae = sp("PLAE")[0]
    s.tmnc = sp("TMNC")[0]
    s.tance = sp("TANCE")[0]
    s.rcnp = sp("RCNP")[0]
    s.rance = sp("RANCE")[0]
    # The coefficients of the critical N concentration are optional.
    s.ctcnp1 = spe.get("CTCNP1", [0.0])[0] if spe.get("CTCNP1") else 0.0
    s.ctcnp2 = spe.get("CTCNP2", [0.0])[0] if spe.get("CTCNP2") else 0.0
    if s.ctcnp1 < 1.0e-6 or s.ctcnp2 < 1.0e-6:
        s.ctcnp1 = 1.52
        s.ctcnp2 = 0.160
    s.pormin = sp("PORM")[0]
    s.rwumx = sp("RWMX")[0]
    s.rlwr = sp("RLWR")[0]
    s.rwuep1 = sp("RWUEP1")[0]

    # Lignin fractions of leaves and roots (SenLig_Ceres). HRes_Ceres asks for those of every
    # part at the end of a season of a sequence, through `s.senlig`.
    memory = inputs.senlig if inputs.senlig is not None else SenLig()
    s.senlig = partial(senlig_ceres, memory, s.crop, spe)
    # MZ_IX_GROSUB does not call SenLig_Ceres here. MZ_IX_PHOTSYNT
    # supplies the in-season values, and only a sequence requests SenLig
    # for the harvested residues at season end.
    if inputs.model != "MZIXM":
        lignin = s.senlig("PLIGLF", "PLIGRT")
        s.pliglf = lignin["PLIGLF"]
        s.pligrt = lignin["PLIGRT"]

    # OPEN and READ in MZ_CERES store the decimal values as REAL. Convert
    # once here, including the tabulated response curves.
    for key in _COEFFICIENTS:
        setattr(s, key, single(getattr(s, key)))
    for key in ("harvfrac", "prftc", "rgfil", "co2x", "co2y"):
        setattr(s, key, [single(x) for x in getattr(s, key)])
