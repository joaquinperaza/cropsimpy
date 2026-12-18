"""CERES-Rice establishment and phenology from DSSAT-CSM Plant/CERES-Rice/.

Use `inputs_from_experiment` and `initialize` to prepare the crop. Each call to
`develop` takes the day's weather, soil water and crop growth inputs. The
phenology routines track stages through harvest. A complete growth and yield
simulation is still pending.
"""

from cropsimpy.crops.ricer.development import DevelopmentDay, develop, water_stress
from cropsimpy.crops.ricer.init import Inputs, cultivar_as_read, initialize
from cropsimpy.crops.ricer.phenol import rice_init, seedling, thermal_time
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.ricer.transplant import calcshk, plant_init, transplant, transplant_phenol
from cropsimpy.crops.ricer.treatment import inputs_from_experiment

__all__ = [
    "DevelopmentDay",
    "Inputs",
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
