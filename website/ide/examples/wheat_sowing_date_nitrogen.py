"""Sowing date by nitrogen dose: a grid of simulations for wheat in Kansas.

Takes a rainfed treatment of KSAS8101 (Kansas, 1981-82), sows it on each of SOWING_DATES with
each of N_DOSES, and shows the grain yield of every combination as a heatmap. Half of the
nitrogen is applied at sowing and half at TOPDRESS, as in the experiment.

All the runs start on the same day, before the earliest sowing, with the initial soil water
and nitrogen measured in the experiment, so that they differ only in the sowing date and the
dose. Change the dates, the doses or the treatment (4 to 6 are irrigated). The weather file
begins on 1 October 1981: no simulation can start before 2 October.
"""

from datetime import date

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 3  # rainfed, nitrogen split in two applications
SOWING_DATES = [
    date(1981, 10, 6),
    date(1981, 10, 16),  # the date of the experiment
    date(1981, 10, 26),
    date(1981, 11, 5),
    date(1981, 11, 15),
    date(1981, 11, 25),
]
N_DOSES = [0, 40, 80, 120, 160, 200]  # kg N/ha in all
TOPDRESS = date(1982, 2, 25)  # date of the second half of the nitrogen
START = date(1981, 10, 2)  # start of every simulation: before the earliest sowing

experiment = Experiment.from_filex("data/KSAS8101.WHX")
weather = Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH")
soil = Soil.from_sol("data/SOIL.SOL", "IBWH980018")
cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")
ecotype = Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco)
species = Species.from_spe("data/WHCER048.SPE")

# The records of the treatment that change from one run to the next.
treatment = experiment.treatment(TREATMENT)
experiment.simulation_control(treatment.sm).general.sdate = START
planting = experiment.planting(treatment.mp)
at_sowing, topdress = experiment.fertilizer(treatment.mf).applications

yields = np.zeros((len(N_DOSES), len(SOWING_DATES)))
rows = []
for j, sowing in enumerate(SOWING_DATES):
    for i, dose in enumerate(N_DOSES):
        planting.pdate = sowing
        at_sowing.fdate, at_sowing.famn = sowing, dose / 2
        topdress.fdate, topdress.famn = TOPDRESS, dose / 2
        result = simulate(
            experiment,
            TREATMENT,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
        )
        yields[i, j] = result.summary["HWAM"]
        rows.append(
            {
                "Sowing": sowing,
                "N (kg/ha)": dose,
                "Grain yield (kg/ha)": round(result.summary["HWAM"]),
                "Anthesis (DAP)": result.summary["ADAP"],
                "Maturity (DAP)": result.summary["MDAP"],
                "N uptake (kg/ha)": round(result.summary["NUCM"]),
            }
        )

table = pd.DataFrame(rows)
display(table, title="Every run")  # noqa: F821

i, j = np.unravel_index(yields.argmax(), yields.shape)
print(f"{len(rows)} simulations of treatment {TREATMENT}, each with its own sowing date and N dose")
print(
    f"Highest yield: {yields[i, j]:.0f} kg/ha, sown on {SOWING_DATES[j]:%d %b} with "
    f"{N_DOSES[i]} kg N/ha"
)
for j, sowing in enumerate(SOWING_DATES):
    print(f"Sown {sowing:%d %b}: from {yields[:, j].min():5.0f} to {yields[:, j].max():5.0f} kg/ha")

figure, axis = plt.subplots(figsize=(8, 5.5), layout="constrained")
image = axis.imshow(yields / 1000, origin="lower", cmap="Greens", aspect="auto")
axis.set_xticks(range(len(SOWING_DATES)), [f"{sowing:%d %b}" for sowing in SOWING_DATES])
axis.set_yticks(range(len(N_DOSES)), [str(dose) for dose in N_DOSES])
axis.set(
    xlabel="Sowing date",
    ylabel="Nitrogen applied (kg N/ha)",
    title=f"Wheat, Kansas 1981-82, treatment {TREATMENT}: grain yield (t/ha)",
)
# Write the yield on each cell, in white on the dark cells.
for i in range(len(N_DOSES)):
    for j in range(len(SOWING_DATES)):
        value = yields[i, j] / 1000
        color = "white" if value > 0.6 * yields.max() / 1000 else "black"
        axis.text(j, i, f"{value:.1f}", ha="center", va="center", color=color)
figure.colorbar(image, ax=axis, label="Grain yield (t/ha)")
plt.show()
