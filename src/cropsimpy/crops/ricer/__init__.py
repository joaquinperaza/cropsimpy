"""CERES-Rice crop simulation, DSSAT-CSM model RICER.

Run the first treatment of the transplanted rice experiment DTSP8502.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

cultivar = Cultivar.from_cul("RICER048.CUL", "IB0020")
result = simulate(
    Experiment.from_filex("DTSP8502.RIX"), 1,
    weather=Weather.from_wth("DTSP8501.WTH"),
    soil=Soil.from_sol("CERES-RI.SOL", "IBRI910024"),
    cultivar=cultivar,
    ecotype=None,
    species=Species.from_spe("RICER048.SPE"),
)
print(result.summary["HWAM"], "kg/ha of grain")
```
"""

from cropsimpy.crops.ceres.environment import SoilLayers
from cropsimpy.crops.ricer.development import DevelopmentDay, develop, water_stress
from cropsimpy.crops.ricer.init import Inputs, cultivar_as_read, initialize
from cropsimpy.crops.ricer.model import Environment, Ricer
from cropsimpy.crops.ricer.phenol import rice_init, seedling, thermal_time
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.ricer.transplant import calcshk, plant_init, transplant, transplant_phenol
from cropsimpy.crops.ricer.treatment import inputs_from_experiment

__all__ = [
    "DevelopmentDay",
    "Environment",
    "Inputs",
    "Ricer",
    "SoilLayers",
    "State",
    "calcshk",
    "cultivar_as_read",
    "develop",
    "initialize",
    "inputs_from_experiment",
    "plant_init",
    "rice_init",
    "seedling",
    "thermal_time",
    "transplant",
    "transplant_phenol",
    "water_stress",
]
