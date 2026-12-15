"""cropsimpy: a pure-Python implementation of the DSSAT Cropping System Model (DSSAT-CSM).

Where to start:

- [`simulate`][cropsimpy.core.simulation.simulate] runs one treatment of an experiment and
  returns a [`SimulationResult`][cropsimpy.core.simulation.SimulationResult].
- [`Experiment`][cropsimpy.management.experiment.Experiment],
  [`Weather`][cropsimpy.weather.weather.Weather] and [`Soil`][cropsimpy.soil.soil.Soil] hold
  the inputs. Each is read from its DSSAT file and can be saved as JSON.
- [`Cultivar`][cropsimpy.crops.genotype.Cultivar],
  [`Ecotype`][cropsimpy.crops.genotype.Ecotype] and
  [`Species`][cropsimpy.crops.genotype.Species] hold the coefficients of the genotype.

The packages follow the structure of DSSAT-CSM: `core` (the simulation driver), `weather`,
`soil`, `spam` (evapotranspiration), `crops`, `management` and `io` (file formats).
"""

from cropsimpy.core.phases import Phase

__version__ = "0.0.3"

__all__ = ["Phase", "__version__"]
