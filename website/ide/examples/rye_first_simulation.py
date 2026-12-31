"""Your first rye simulation: winter rye in northern Germany, 2010-11.

Runs one treatment of JKBG1101, a drought experiment of the Julius Kühn Institute at
Braunschweig distributed with DSSAT: the cultivar Palazzo under severe drought or well
watered. The script takes the cultivar from the treatment, prints the end-of-season results
and plots the growth of the crop and the water and nitrogen stresses that limited it. Rye runs
on the CERES model of wheat and barley, with its own genotype files (RYCER048).

Change TREATMENT to run the other one, then press Run again.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 2  # 1: severe drought; 2: well watered

experiment = Experiment.from_filex("data/JKBG1101.RYX")
treatment = experiment.treatment(TREATMENT)

# The treatment says which cultivar level it uses; the level gives the id in the .CUL file.
cultivar_id = experiment.cultivar(treatment.cu).ingeno
cultivar = Cultivar.from_cul("data/RYCER048.CUL", cultivar_id)
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/BSJK1001.WTH", "data/BSJK1101.WTH"),
    soil=Soil.from_sol("data/JK.SOL", "JKSTBG0001"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/RYCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/RYCER048.SPE"),
)

summary = result.summary
# Treatment 1 is harvested on its date before the simulated maturity: MDAP is then -99.
mature = summary["MDAP"] > 0
print(f"Treatment {TREATMENT}: {treatment.tname} (cultivar {cultivar_id}, {cultivar.name})")
print(f"Anthesis         {summary['ADAP']:6.0f} days after planting")
if mature:
    print(f"Maturity         {summary['MDAP']:6.0f} days after planting")
else:
    print("Maturity         not reached before harvest")
print(f"Grain yield      {summary['HWAM']:6.0f} kg/ha")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha")
print(f"Rain             {summary['PRCM']:6.0f} mm")
print(
    f"ET               {summary['ETCM']:6.0f} mm, of which transpiration {summary['EPCM']:.0f} mm"
)

days = [day["DAP"] for day in result.daily]
figure, (top, middle, bottom) = plt.subplots(
    3, 1, figsize=(8, 8), sharex=True, layout="constrained"
)
top.plot(days, [day["LAID"] for day in result.daily], color="#008a17")
top.set(ylabel="Leaf area index (m²/m²)", title="Leaf area")
middle.plot(days, [day["CWAD"] for day in result.daily], color="#257de0", label="Above-ground")
middle.plot(days, [day["HWAD"] for day in result.daily], color="#f2a600", label="Grain")
middle.set(ylabel="Dry weight (kg/ha)", title="Biomass and grain")
middle.legend()
# As in DSSAT's PlantGro.OUT, a stress goes from 0 (none) to 1 (growth stops). WFGD and NFGD
# are the water and nitrogen stresses of growth.
bottom.plot(days, [day["WFGD"] for day in result.daily], color="#257de0", label="Water")
bottom.plot(days, [day["NFGD"] for day in result.daily], color="#f47230", label="Nitrogen")
bottom.set(
    xlabel="Days after planting",
    ylabel="Stress of growth (0 = none)",
    ylim=(0, 1.05),
    title="Water and nitrogen stress",
)
bottom.legend(loc="upper left")
for axis in (top, middle, bottom):
    axis.axvline(summary["ADAP"], color="gray", linestyle=":", linewidth=1)
    if mature:
        axis.axvline(summary["MDAP"], color="gray", linestyle="--", linewidth=1)
figure.suptitle(
    f"Rye, Braunschweig (Germany) 2010-11, treatment {TREATMENT}: {treatment.tname.strip()}"
)
plt.show()
