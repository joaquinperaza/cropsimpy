"""CERES-Sorghum crop simulation (SGCER).

Sgcer follows a season from planting to harvest. The daily simulation couples
root and shoot growth, grain filling, water and nutrient stress, senescence
and pest damage to the soil and management modules. The crop code SG in a
FileX selects this model in [`simulate`][cropsimpy.core.simulation.simulate].
For stage dates from weather alone, use `potential_phenology`.

Daily crop records follow the columns of PlantGro.OUT and PlantN.OUT.
At maturity, HWAM gives grain yield and CWAM gives aboveground biomass,
both in kg/ha. The phosphorus model requires PHOSP = Y and a soil with
phosphorus data. With DISES = Y, the model uses the damage observations
in the experiment's .SGT file and the coefficients in SGCER048.PST.

Run the first treatment of the Patancheru sorghum experiment ITHY8001.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

cultivar = Cultivar.from_cul("SGCER048.CUL", "IB0026")
result = simulate(
    Experiment.from_filex("ITHY8001.SGX"), 1,
    weather=Weather.from_wth("ITHY8001.WTH"),
    soil=Soil.from_sol("CERES-SG.SOL", "IBSG910085"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("SGCER048.ECO", cultivar.eco),
    species=Species.from_spe("SGCER048.SPE"),
)
print(result.summary["HWAM"], "kg/ha of grain")
```

Fortran sources: Plant/CERES-Sorghum, Plant/CERES-SharedFiles and the daily
reporting routines MZ_OPGROW and MZ_OPNIT in Plant/CERES-Maize.
"""

from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.sgcer.development import (
    PhenologyDay,
    PhenologyResult,
    initialize,
    potential_phenology,
)
from cropsimpy.crops.sgcer.init import cultivar_as_read
from cropsimpy.crops.sgcer.model import STNAME, Sgcer
from cropsimpy.crops.sgcer.phenol import phenol, phenol_seasinit
from cropsimpy.crops.sgcer.state import State
from cropsimpy.crops.sgcer.treatment import inputs_from_experiment

__all__ = [
    "STNAME",
    "Environment",
    "Inputs",
    "PhenologyDay",
    "PhenologyResult",
    "Sgcer",
    "SoilLayers",
    "State",
    "cultivar_as_read",
    "initialize",
    "inputs_from_experiment",
    "phenol",
    "phenol_seasinit",
    "potential_phenology",
]
