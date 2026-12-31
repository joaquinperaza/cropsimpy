"""SUBSTOR-Potato crop simulation, DSSAT-CSM model PTSUB.

In the summary of a season HWAM is the dry weight of the tubers and CWAM that of tubers, leaves
and stems, both in kg/ha. The model reports no maturity date (MDAP is -99): the season ends with
the harvest of the experiment or with the simulation.

Run the first treatment of the potato experiment WAPA9202.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

cultivar = Cultivar.from_cul("PTSUB048.CUL", "IB0003")
result = simulate(
    Experiment.from_filex("WAPA9202.PTX"), 1,
    weather=Weather.from_wth("WAPA9201.WTH"),
    soil=Soil.from_sol("WA.SOL", "WAPA920016"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("PTSUB048.ECO", cultivar.eco),
    species=Species.from_spe("PTSUB048.SPE"),
)
print(result.summary["HWAM"], "kg/ha of tubers, dry")
```
"""

from cropsimpy.crops.ceres.environment import SoilLayers
from cropsimpy.crops.ptsub.grosub import grosub
from cropsimpy.crops.ptsub.init import Inputs, cultivar_as_read, initialize, population_as_read
from cropsimpy.crops.ptsub.model import Environment, Ptsub
from cropsimpy.crops.ptsub.phenol import phenol, sprout_factor, thermal_time
from cropsimpy.crops.ptsub.roots import rootgr
from cropsimpy.crops.ptsub.state import State
from cropsimpy.crops.ptsub.treatment import inputs_from_experiment

__all__ = [
    "Environment",
    "Inputs",
    "Ptsub",
    "SoilLayers",
    "State",
    "cultivar_as_read",
    "grosub",
    "initialize",
    "inputs_from_experiment",
    "phenol",
    "population_as_read",
    "rootgr",
    "sprout_factor",
    "thermal_time",
]
