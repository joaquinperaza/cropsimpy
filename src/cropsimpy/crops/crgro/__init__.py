"""CROPGRO soybean and canola (DSSAT-CSM CRGRO048).

The plant driver constructs `model.Crgro` for a complete crop season. The
standalone `Phenology` class also supports callers supplying their own daily
soil, canopy temperature and stress inputs. See tests/test_crgro_seasons.py
and tests/test_crgro_phenology.py for the two paths. With PHOSP enabled, soybean
uses `phosphorus.PCgro` for P uptake, demand, allocation and feedback on growth.
The standard soybean and canola experiments keep this switch off.
"""

from cropsimpy.crops.crgro.parameters import PhenologyParameters, ipphenol
from cropsimpy.crops.crgro.phenol import Phenology, SeedbedLayer

__all__ = ["Phenology", "PhenologyParameters", "SeedbedLayer", "ipphenol"]
