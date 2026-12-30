"""CERES-Rice in DTSP8502. Compare six nitrogen rates on transplanted rice in a flooded field.

The treatments, fertilization schedules and soil profile come from DSSAT.
RICER uses a cultivar and a species file. It has no ecotype file.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("data/DTSP8502.RIX")
weather = Weather.from_wth("data/DTSP8501.WTH")
soil = Soil.from_sol("data/CERES-RI.SOL", "IBRI910024")
species = Species.from_spe("data/RICER048.SPE")


def genotype(entry):
    cultivar = Cultivar.from_cul("data/RICER048.CUL", entry.ingeno)
    ecotype = None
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
left.set(title="Rice grain yield", xlabel="Treatment", ylabel="Dry grain (t/ha)")
right.set(title="Canopy development", xlabel="Days after planting", ylabel="Leaf area index (m²/m²)")
right.legend(ncol=2, frameon=False)
plt.show()
