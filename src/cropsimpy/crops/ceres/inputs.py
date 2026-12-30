"""Run inputs shared by CERES-Maize and CERES-Sorghum.

Fortran sources: Plant/CERES-Maize/MZ_CERES.for and Plant/CERES-Sorghum/SG_CERES.for.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cropsimpy.crops.ceres.lignin import SenLig
from cropsimpy.crops.ceres.output import OpGrow
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species


@dataclass
class Inputs:
    """What the model needs to know about the run, besides the genotype."""

    crop: str  # "MZ" or "SG"
    cultivar: Cultivar
    ecotype: Ecotype
    species: Species
    yrsim: int  # First day of the simulation
    yrplt: int  # Planting date
    ppop: float  # Plants per m2 at seeding
    ppoe: float  # Plants per m2 at emergence; if it is not positive, those at seeding count
    plrs: float  # Row spacing, cm; if it is not positive, that of a square arrangement
    pldp: float  # Planting depth, cm
    # What else IPPLNT checks before a run: the planting method, the weight of the
    # transplants and the direction of the rows (-99 if missing).
    plme: str = "S"
    plwt: float = -99.0
    plrd: float = -99.0  # Degrees; IXIM uses it too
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
    first_weather_date: int = -99  # First date of the weather file (FirstWeatherDate)
    # The pest codes that the session has from the pest file read before (PID of IPPARM)
    pest_pid: list[str] | None = None
    experiment_dir: Path | None = None  # Run directory for local pest coefficients (IPEXP)
    model: str = "MZCER"  # Crop model of the run, which names its pest coefficient file
    # What SenLig_Ceres keeps between the runs of a session
    # (cropsimpy.crops.ceres.lignin.SenLig): a new one if not given
    senlig: SenLig | None = None
    # What MZ_OPGROW keeps between the runs of a session
    # (cropsimpy.crops.ceres.output.OpGrow): a new one if not given
    opgrow: OpGrow | None = None
