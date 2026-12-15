"""Plant population of maize: yield and its components.

Sows the irrigated maize of UFGA8201 (Florida, 1982) at each of POPULATIONS, with the high and
the low nitrogen of the experiment, and plots how the yield responds and how the crop builds
it: grains per m², grains per ear and the weight of a grain. With more plants there are more
grains per m² but fewer per ear. Above 12 plants/m², CERES-Maize makes some plants barren when
they set few grains: the grains per m², and the yield, drop.

Change the populations, the treatments compared or the row spacing.
"""

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

POPULATIONS = list(range(2, 17))  # plants/m2, 2 to 16 (the experiment had 7.2)
TREATMENTS = {4: "High N (401 kg/ha)", 3: "Low N (116 kg/ha)"}  # both irrigated
ROW_SPACING = 61  # cm
COLORS = {4: "#257de0", 3: "#f47230"}

experiment = Experiment.from_filex("data/UFGA8201.MZX")
weather = Weather.from_wth("data/UFGA8201.WTH")
soil = Soil.from_sol("data/MZ.SOL", "IBMZ910014")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", "IB0035")
ecotype = Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco)
species = Species.from_spe("data/MZCER048.SPE")

rows = []
for number, label in TREATMENTS.items():
    planting = experiment.planting(experiment.treatment(number).mp)
    planting.plrs = ROW_SPACING
    for population in POPULATIONS:
        planting.ppop = population  # at sowing
        planting.ppoe = population  # at emergence
        summary = simulate(
            experiment,
            number,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
        ).summary
        rows.append(
            {
                "Nitrogen": label,
                "Treatment": number,
                "Plants/m²": population,
                "Grain yield (kg/ha)": round(summary["HWAM"]),
                "Grains/m²": round(summary["H#AM"]),
                "Grains/ear": round(summary["H#UM"]),
                "Grain weight (mg)": round(summary["HWUM"] * 1000),
                "Max. LAI": round(summary["LAIX"], 2),
            }
        )

table = pd.DataFrame(rows)
display(table, title="Maize, Florida 1982: plant population")  # noqa: F821
for label, group in table.groupby("Nitrogen", sort=False):
    best = group.loc[group["Grain yield (kg/ha)"].idxmax()]
    print(
        f"{label}: highest yield {best['Grain yield (kg/ha)']} kg/ha "
        f"at {best['Plants/m²']} plants/m²"
    )

panels = [
    ("Grain yield (kg/ha)", "Grain yield"),
    ("Grains/m²", "Grains per m²"),
    ("Grains/ear", "Grains per ear"),
    ("Grain weight (mg)", "Weight of a grain"),
]
figure, axes = plt.subplots(2, 2, figsize=(10, 7), sharex=True, layout="constrained")
for axis, (column, title) in zip(axes.flat, panels):
    for number, label in TREATMENTS.items():
        group = table[table["Treatment"] == number]
        axis.plot(group["Plants/m²"], group[column], marker="o", color=COLORS[number], label=label)
    axis.set(ylabel=column, title=title)
    axis.set_ylim(bottom=0)
    axis.grid(alpha=0.3)
for axis in axes[1]:
    axis.set_xlabel("Plant population (plants/m²)")
axes[0, 0].legend()
figure.suptitle("Maize, Gainesville 1982: response to plant population")
plt.show()
