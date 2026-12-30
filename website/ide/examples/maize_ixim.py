"""IXIM maize in Gainesville, Florida, 1982.

IXIM computes expansion and senescence for each leaf and photosynthesis for
sunlit and shaded leaves every hour. Change TREATMENT to explore water and
nitrogen limitations in the same experiment. The bundled MZIXM048.ECO stores
PEAR as the integer 15, read as 0.15 by DSSAT's F5.2 and as 15 by CDAY.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 1  # 1–2 rainfed, 3–4 irrigated, 5–6 vegetative stress. Odd = low N.

experiment = Experiment.from_filex("data/UFGA8201.MZX")
cultivar = Cultivar.from_cul("data/MZIXM048.CUL", experiment.cultivar(1).ingeno)
result = simulate(
    experiment,
    TREATMENT,
    model="MZIXM",
    weather=Weather.from_wth("data/UFGA8201.WTH"),
    soil=Soil.from_sol("data/MZ.SOL", "IBMZ910014"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/MZIXM048.ECO", cultivar.eco),
    species=Species.from_spe("data/MZIXM048.SPE"),
)
print(f"IXIM grain yield {result.summary['HWAM']:.0f} kg/ha")
days = [row["DAP"] for row in result.daily]
fig, (leaf, mass) = plt.subplots(2, 1, sharex=True, figsize=(8, 5), layout="constrained")
leaf.plot(days, [row["LAID"] for row in result.daily], color="#157c53")
leaf.set_ylabel("Leaf area index")
leaf.set_title(f"Gainesville · IXIM maize · Treatment {TREATMENT}")
for code, label, color in (("CWAD", "Aboveground", "#265a91"), ("GWAD", "Grain", "#be7812")):
    mass.plot(days, [row[code] for row in result.daily], label=label, color=color)
mass.set_ylabel("Dry matter (kg/ha)")
mass.set_xlabel("Days after planting")
mass.legend(frameon=False)
plt.show()
