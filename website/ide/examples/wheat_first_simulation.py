"""Your first simulation: winter wheat in Kansas, 1981-82.

Runs one treatment of KSAS8101, a nitrogen by irrigation experiment distributed with DSSAT,
prints the main end-of-season results and plots how the crop grew. The input files are in the
data/ folder of your workspace: the experiment (KSAS8101.WHX), the weather of the two years of
the season (.WTH), the soil (SOIL.SOL) and the genotype (WHCER048.CUL, .ECO and .SPE).

Change TREATMENT to run another one, then press Run again.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 6  # 1 to 3 rainfed, 4 to 6 irrigated; 0, 60 or 180 kg N/ha

experiment = Experiment.from_filex("data/KSAS8101.WHX")
cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")  # Newton
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=Soil.from_sol("data/SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCER048.SPE"),
)

# The end-of-season results use the codes of DSSAT's Summary.OUT.
summary = result.summary
print(f"Treatment {TREATMENT}: {experiment.treatment(TREATMENT).tname}")
print(f"Anthesis         {summary['ADAP']:6.0f} days after planting")
print(f"Maturity         {summary['MDAP']:6.0f} days after planting")
print(f"Grain yield      {summary['HWAM']:6.0f} kg/ha")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha")
print(f"Harvest index    {summary['HIAM']:6.2f}")
print(f"N uptake         {summary['NUCM']:6.0f} kg N/ha")
print(f"ET               {summary['ETCM']:6.0f} mm")

# The daily records use the codes of DSSAT's PlantGro.OUT: one record per day from planting.
days = [day["DAP"] for day in result.daily]
figure, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
left.plot(days, [day["LAID"] for day in result.daily], color="#008a17")
left.set(xlabel="Days after planting", ylabel="Leaf area index (m²/m²)", title="Leaf area")
right.plot(
    days, [day["CWAD"] for day in result.daily], color="#257de0", label="Above-ground biomass"
)
right.plot(days, [day["HWAD"] for day in result.daily], color="#f2a600", label="Grain")
right.set(xlabel="Days after planting", ylabel="Dry weight (kg/ha)", title="Biomass and grain")
right.legend()
for axis in (left, right):
    axis.axvline(summary["ADAP"], color="gray", linestyle=":", linewidth=1)
    axis.axvline(summary["MDAP"], color="gray", linestyle="--", linewidth=1)
figure.suptitle(
    f"Wheat, Kansas 1981-82, treatment {TREATMENT} (dotted: anthesis, dashed: maturity)"
)
plt.show()
