"""APSIM-NWheat on the Kansas winter wheat experiment.

Run all six treatments of KSAS8101 in one session. Compare grain yield and
nitrogen uptake with and without irrigation. The WHAPS coefficient files
and model must be selected together. The default wheat model is CERES.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("data/KSAS8101.WHX")
cultivar = Cultivar.from_cul("data/WHAPS048.CUL", "IB0488")  # Newton
ecotype = Ecotype.from_eco("data/WHAPS048.ECO", cultivar.eco)
species = Species.from_spe("data/WHAPS048.SPE")
runs = simulate_treatments(
    experiment,
    model="WHAPS",
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=Soil.from_sol("data/SOIL.SOL", "IBWH980018"),
    genotypes={("WH", "WHAPS"): (cultivar, ecotype, species)},
)

print("Treatment                     Yield (kg/ha)   Uptake (kg N/ha)")
for run in runs:
    name = experiment.treatment(run.trtnum).tname
    print(f"{name:28s} {run.summary['HWAM']:10.0f} {run.summary['NUCM']:17.1f}")

figure, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
for axis, code, title in zip(axes, ("HWAM", "NUCM"), ("Grain yield (kg/ha)", "N uptake (kg N/ha)")):
    for group, label, color in (
        (runs[:3], "Rainfed", "#a85b28"),
        (runs[3:], "Irrigated", "#136a87"),
    ):
        axis.plot(
            [r.summary["NICM"] for r in group],
            [r.summary[code] for r in group],
            marker="o",
            color=color,
            label=label,
        )
    axis.set(xlabel="Applied nitrogen (kg N/ha)", ylabel=title, xticks=[0, 60, 180])
    axis.grid(axis="y", alpha=0.2)
axes[0].legend(frameon=False)
figure.suptitle("APSIM-NWheat · Newton winter wheat · Kansas, 1981–82")
plt.show()
