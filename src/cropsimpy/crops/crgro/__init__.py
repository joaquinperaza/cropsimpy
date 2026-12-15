"""CROPGRO soybean development (DSSAT-CSM CRGRO048).

`Phenology.from_experiment` selects the cultivar, ecotype, planting and simulation controls
of a soybean treatment. Call `rate` then `integrate` on each day from planting. The caller
provides the soil, canopy temperature and stress inputs from the surrounding crop model.
See tests/test_crgro_phenology.py for a replay of the DSSAT experiments.
"""

from cropsimpy.crops.crgro.parameters import PhenologyParameters, ipphenol
from cropsimpy.crops.crgro.phenol import Phenology, SeedbedLayer

__all__ = ["Phenology", "PhenologyParameters", "SeedbedLayer", "ipphenol"]
