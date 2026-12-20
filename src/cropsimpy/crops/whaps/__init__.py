"""APSIM-NWheat (DSSAT-CSM model ``WHAPS``).

Wheat uses CERES by default. Choose ``model="WHAPS"`` and the matching
cultivar, ecotype and species files to run NWheat. The code below runs
the first rainfed treatment of the Kansas nitrogen experiment.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("KSAS8101.WHX")
cultivar = Cultivar.from_cul("WHAPS048.CUL", "IB0488")
result = simulate(
    experiment, 1, model="WHAPS",
    weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
    soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("WHAPS048.ECO", cultivar.eco),
    species=Species.from_spe("WHAPS048.SPE"),
)
print(f"Yield {result.summary['HWAM']:.0f} kg/ha")
print(f"Maximum leaf area index {result.summary['LAIX']:.2f}")
```

The driver follows ``Plant/NWHEAT/WH_APSIM.for``. The roots compute today's
water demand and supply after SPAM's extraction phase. SPAM uses that
profile on the following day. ``PlantGro.OUT`` reports grain mass as
``GWAD``, kernel weight in mg as ``GWGD`` and depth in metres as ``RDPD``.
"""
