"""CERES-Maize (DSSAT-CSM model ``MZCER``).

The model is run through [`simulate`][cropsimpy.core.simulation.simulate], like the others: the
crop code of the experiment (``MZ``) selects it. Press **Run**: the code runs in your browser;
change the treatment number (1 to 6) to compare rainfed with irrigated and low with high
nitrogen.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("UFGA8201.MZX")  # an experiment distributed with DSSAT
cultivar = Cultivar.from_cul("MZCER048.CUL", "IB0035")

result = simulate(
    experiment,
    4,  # treatment 4: irrigated, 401 kg N/ha
    weather=Weather.from_wth("UFGA8201.WTH"),
    soil=Soil.from_sol("MZ.SOL", "IBMZ910014"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("MZCER048.ECO", cultivar.eco),
    species=Species.from_spe("MZCER048.SPE"),
)

summary = result.summary
print(experiment.treatment(4).tname)
print(f"Silking          {summary['ADAP']:6.0f} days after planting")
print(f"Maturity         {summary['MDAP']:6.0f} days after planting")
print(f"Grain yield      {summary['HWAM']:6.0f} kg/ha")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha")
print(f"Nitrogen uptake  {summary['NUCM']:6.0f} kg/ha")
print(f"Irrigation       {summary['IRCM']:6.0f} mm")
```

The daily records have the variables that CERES-Maize writes to ``PlantGro.OUT`` and
``PlantN.OUT``, which are not those of the wheat and barley model: ``GWAD`` is the grain,
``L#SD`` the number of leaves, ``WSPD`` and ``WSGD`` the water stress of photosynthesis and
of expansion, ``RL1D`` the root length density of the first layer.

The damage of ozone (pest and disease option ``DISES = O``, with an ozone column ``OZON7`` in
the weather file) reduces photosynthesis and speeds up the senescence of the leaves, by the
ozone parameters of the ecotype (``FOZ1``, ``SFOZ1``, ``OBASE``).

With ``DISES = Y``, the model reads the damage observations in the experiment's ``.MZT``
file. The coupling points of ``MZCER048.PST`` cover leaf area and mass, stems, roots, grain,
assimilation and the plant population. The daily losses and cumulative damage are available
in ``result.pest`` (``Pest.OUT``).

The plant phosphorus model (``PHOSP = Y``) uses the soil phosphorus balance. DSSAT-CSM
4.8.6.4 stops runs requesting the potassium model (``POTAS = Y``), as does cropsimpy.

Fortran source: ``Plant/CERES-Maize/`` and ``Plant/CERES-SharedFiles/``.
"""

from cropsimpy.crops.mzcer.init import Inputs
from cropsimpy.crops.mzcer.model import Environment, Mzcer, SoilLayers

__all__ = ["Environment", "Inputs", "Mzcer", "SoilLayers"]
