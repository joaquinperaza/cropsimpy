"""CERES-Sorghum in ITHY8001. Compare a control with incorporated and split urea at Patancheru, India.

The treatments, fertilization schedules and soil profile come from DSSAT.
Treatments 2 and 3 receive the same amount of nitrogen at different times.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("data/ITHY8001.SGX")
weather = Weather.from_wth("data/ITHY8001.WTH")
soil = Soil.from_sol("data/CERES-SG.SOL", "IBSG910085")
species = Species.from_spe("data/SGCER048.SPE")


def genotype(entry):
    cultivar = Cultivar.from_cul("data/SGCER048.CUL", entry.ingeno)
    ecotype = Ecotype.from_eco("data/SGCER048.ECO", cultivar.eco)
    return cultivar, ecotype, species


results = list(simulate_treatments(
    experiment, weather=weather, soil={soil.id: soil}, genotypes=genotype, rnmode="A"
))
fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
print("Treatment                      Grain     Biomass    N uptake (kg/ha)")
for result in results:
    summary = result.summary
    treatment = experiment.treatment(result.trtnum)
    label = f"T{treatment.n}"
    print(f"{label} {treatment.tname:26s} {summary['HWAM']:7.0f} {summary['CWAM']:10.0f} {summary['NUCM']:9.1f}")
    left.bar(label, summary["HWAM"] / 1000, color="#177952")
    right.plot([d["DAP"] for d in result.daily], [d["LAID"] for d in result.daily], label=label)
left.set(title="Sorghum grain yield", xlabel="Treatment", ylabel="Dry grain (t/ha)")
right.set(title="Canopy development", xlabel="Days after planting", ylabel="Leaf area index (m²/m²)")
right.legend(ncol=2, frameon=False)
plt.show()
