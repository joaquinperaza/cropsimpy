"""Your first maize simulation: Gainesville, Florida, 1982.

Runs one treatment of UFGA8201, a nitrogen by irrigation experiment on a sandy soil
distributed with DSSAT, prints the end-of-season results and plots the growth of the crop:
leaf area, biomass and grain, and the yield components.

The maize model (CERES-Maize) writes some daily variables under other codes than the wheat and
barley model: the grain is GWAD here (HWAD in wheat). Print `result.daily[0].keys()` to see
them all.

Change TREATMENT to run another one, then press Run again.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 4  # 1-2 rainfed, 3-4 irrigated, 5-6 stress in the vegetative phase; low or high N

experiment = Experiment.from_filex("data/UFGA8201.MZX")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", "IB0035")  # McCurdy 84aa
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/UFGA8201.WTH"),
    soil=Soil.from_sol("data/MZ.SOL", "IBMZ910014"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/MZCER048.SPE"),
)

summary = result.summary
print(f"Treatment {TREATMENT}: {experiment.treatment(TREATMENT).tname}")
print(f"Silking (ADAP)   {summary['ADAP']:6.0f} days after planting")
print(f"Maturity         {summary['MDAP']:6.0f} days after planting")
print(f"Grain yield      {summary['HWAM']:6.0f} kg/ha (dry)")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha")
print(f"Grains           {summary['H#AM']:6.0f} per m², {summary['H#UM']:.0f} per ear")
print(f"Grain weight     {summary['HWUM'] * 1000:6.0f} mg")
print(f"Irrigation       {summary['IRCM']:6.0f} mm, rain {summary['PRCM']:.0f} mm")
print(f"N applied        {summary['NICM']:6.0f} kg N/ha, taken up {summary['NUCM']:.0f} kg N/ha")

days = [day["DAP"] for day in result.daily]
figure, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
left.plot(days, [day["LAID"] for day in result.daily], color="#008a17")
left.set(xlabel="Days after planting", ylabel="Leaf area index (m²/m²)", title="Leaf area")
right.plot(days, [day["CWAD"] for day in result.daily], color="#257de0", label="Above-ground")
right.plot(days, [day["VWAD"] for day in result.daily], color="#00b894", label="Leaves and stems")
right.plot(days, [day["GWAD"] for day in result.daily], color="#f2a600", label="Grain")
right.set(xlabel="Days after planting", ylabel="Dry weight (kg/ha)", title="Biomass and grain")
right.legend()
for axis in (left, right):
    axis.axvline(summary["ADAP"], color="gray", linestyle=":", linewidth=1)
    axis.axvline(summary["MDAP"], color="gray", linestyle="--", linewidth=1)
figure.suptitle(f"Maize, Florida 1982, treatment {TREATMENT} (dotted: silking, dashed: maturity)")
plt.show()
