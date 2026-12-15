"""How did canola respond to nitrogen in West Nipissing, Ontario, in 2012?

Run the four treatments of NOTH1201 in one session. The treatment names give the extra
nitrogen above the 4 kg N/ha starter dose. Use the total fertilizer N applied (NICM)
for the horizontal axis, so even Sim-0N appears at 4 kg N/ha.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("data/NOTH1201.CNX")
weather = Weather.from_wth("data/NOTH1201.WTH")
soil = Soil.from_sol("data/NO.SOL", "NOTH030003")
cultivar = Cultivar.from_cul("data/CNGRO048.CUL", "CA0001")  # Invigor5440
ecotype = Ecotype.from_eco("data/CNGRO048.ECO", cultivar.eco)
species = Species.from_spe("data/CNGRO048.SPE")

results = simulate_treatments(
    experiment, weather=weather, soil=soil, genotypes={"CN": (cultivar, ecotype, species)}
)

rows = []
for result in results:
    summary = result.summary
    rows.append(
        {
            "Treatment": experiment.treatment(result.trtnum).tname.strip(),
            "Total N (kg/ha)": summary["NICM"],
            "Seed yield (kg/ha)": round(summary["HWAM"]),
            "Above-ground biomass (kg/ha)": round(summary["CWAM"]),
        }
    )
display(rows, title="Invigor5440 canola at maturity")  # noqa: F821

rates = [row["Total N (kg/ha)"] for row in rows]
figure, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
for axis, variable, color in [
    (axes[0], "Seed yield (kg/ha)", "#1265ae"),
    (axes[1], "Above-ground biomass (kg/ha)", "#22824b"),
]:
    values = [row[variable] for row in rows]
    bars = axis.bar(rates, values, width=30, color=color)
    axis.bar_label(bars, padding=4)
    axis.set(title=variable, xlabel="Total fertilizer N (kg N/ha)", xticks=rates)
    axis.set_axisbelow(True)
    axis.grid(axis="y", alpha=0.25)
    axis.margins(y=0.15)

figure.suptitle("Canola response to nitrogen in West Nipissing, Ontario, 2012")
plt.show()
