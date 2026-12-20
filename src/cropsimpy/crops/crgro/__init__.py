"""CROPGRO (DSSAT-CSM CRGRO048): soybean, canola and the other crops of its species files.

The plant driver constructs `model.Crgro` for a complete crop season. The
standalone `Phenology` class also supports callers supplying their own daily
soil, canopy temperature and stress inputs. See tests/test_crgro_seasons.py
and tests/test_crgro_phenology.py for the two paths. With PHOSP enabled, soybean,
peanut, tomato and green bean use `phosphorus.PCgro` for P uptake, demand, allocation and
feedback on growth. `freshwt` is the fresh weight and the multiple harvests of the crops
sold fresh, `poddet` pod detachment and `growth.ltgrow` the lint of cotton.
"""

from cropsimpy.crops.crgro.parameters import PhenologyParameters, ipphenol
from cropsimpy.crops.crgro.phenol import Phenology, SeedbedLayer

__all__ = ["Phenology", "PhenologyParameters", "SeedbedLayer", "ipphenol"]
