"""CERES wheat, barley and rye (DSSAT-CSM module ``CSCER``, "CROPSIM-CERES").

One model simulates the three crops: what differs is the cultivar, ecotype and species
coefficients. The model has lines of its own for wheat and for barley only (the default phase
durations, the names of the growth stages, the light factor of barley, the yield line of the
overview): rye, which DSSAT-CSM assigns to this model too (``RYCER048``), runs without them.

Fortran source: ``Plant/CERES-Wheat_Barley/``.
"""

from cropsimpy.crops.cscer.init import Inputs
from cropsimpy.crops.cscer.model import Cscer, Environment, SoilLayers, Summary

__all__ = ["Cscer", "Environment", "Inputs", "SoilLayers", "Summary"]
