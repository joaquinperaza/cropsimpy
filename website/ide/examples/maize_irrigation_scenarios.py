"""Irrigation scenarios for maize in Florida, 1982.

Takes the irrigated, high-nitrogen treatment of UFGA8201 (a sandy soil at Gainesville) and
replaces its irrigations with each scenario: no irrigation, the irrigations of the experiment,
and regular schedules of a fixed amount every so many days. For each one the script reports
the yield, the water used and its productivity, and plots the schedule and the water stress
of the crop through the season.

Add or change the SCHEDULES: amount, interval and the window in days after planting.
"""

from datetime import timedelta
from itertools import accumulate

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment, IrrigationEvent
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 4  # irrigated, high nitrogen: water is the only limit
# name: (mm per irrigation, days between irrigations, first and last day after planting)
SCHEDULES = {
    "15 mm every 4 days": (15, 4, 20, 110),
    "25 mm every 7 days": (25, 7, 20, 110),
    "40 mm every 14 days": (40, 14, 20, 110),
    "25 mm every 7 days, DAP 55-95 only": (25, 7, 55, 95),
}
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]

experiment = Experiment.from_filex("data/UFGA8201.MZX")
weather = Weather.from_wth("data/UFGA8201.WTH")
soil = Soil.from_sol("data/MZ.SOL", "IBMZ910014")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", "IB0035")
ecotype = Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco)
species = Species.from_spe("data/MZCER048.SPE")

treatment = experiment.treatment(TREATMENT)
irrigation = experiment.irrigation(treatment.mi)
sowing = experiment.planting(treatment.mp).pdate


def schedule(amount, every, first, last):
    """Return the irrigation events of a fixed amount every so many days after planting."""
    return [
        IrrigationEvent(idate=sowing + timedelta(days=dap), irop="IR001", irval=amount)
        for dap in range(first, last + 1, every)
    ]


scenarios = {"Rainfed": [], "As in the experiment": list(irrigation.events)}
for name, (amount, every, first, last) in SCHEDULES.items():
    scenarios[name] = schedule(amount, every, first, last)

results = {}
for name, events in scenarios.items():
    irrigation.events = events
    results[name] = simulate(
        experiment,
        TREATMENT,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )

rainfed_yield = results["Rainfed"].summary["HWAM"]
rows = []
for name, result in results.items():
    summary = result.summary
    irrigated = summary["IRCM"]
    rows.append(
        {
            "Scenario": name,
            "Irrigations": summary["IR#M"],
            "Irrigation (mm)": irrigated,
            "Grain yield (kg/ha)": round(summary["HWAM"]),
            "ET (mm)": round(summary["ETCM"]),
            "Drainage (mm)": round(summary["DRCM"]),
            "Grain per mm of ET (kg/ha/mm)": round(summary["HWAM"] / summary["ETCM"], 1),
            "Extra grain per mm irrigated (kg/ha/mm)": (
                round((summary["HWAM"] - rainfed_yield) / irrigated, 1) if irrigated else None
            ),
        }
    )
table = pd.DataFrame(rows).set_index("Scenario")
display(table, title="Maize, Florida 1982: irrigation scenarios")  # noqa: F821

print(f"Rain during the season: {results['Rainfed'].summary['PRCM']:.0f} mm")
for name, row in table.iterrows():
    print(f"{name:36s} {row['Irrigation (mm)']:5.0f} mm  {row['Grain yield (kg/ha)']:6.0f} kg/ha")

figure, axes = plt.subplot_mosaic(
    [["yield", "irrigation"], ["stress", "stress"]], figsize=(11, 8), layout="constrained"
)
names = list(results)
colors = COLORS[: len(names)]
axes["yield"].barh(names, table["Grain yield (kg/ha)"], color=colors)
axes["yield"].invert_yaxis()
axes["yield"].set(xlabel="Grain yield (kg/ha)", title="Yield")
axes["yield"].grid(axis="x", alpha=0.3)

for name, color in zip(names, colors):
    # The schedule: water applied up to each day after planting.
    days = [0] + [(event.idate - sowing).days for event in scenarios[name]]
    applied = [0] + list(accumulate(event.irval for event in scenarios[name]))
    axes["irrigation"].step(days, applied, where="post", color=color, label=name)
    # The water stress of the crop: 0 none, 1 growth stops. A weekly mean reads better.
    daily = results[name].daily
    stress = pd.Series([day["WSPD"] for day in daily]).rolling(7, min_periods=1).mean()
    axes["stress"].plot([day["DAP"] for day in daily], stress, color=color, label=name)
axes["irrigation"].set(
    xlabel="Days after planting", ylabel="Irrigation applied (mm)", title="Irrigation schedules"
)
axes["stress"].set(
    xlabel="Days after planting",
    ylabel="Water stress of photosynthesis\n(0 = none, weekly mean)",
    title="Water stress",
)
axes["stress"].legend(fontsize="small")
figure.suptitle(f"Maize, Gainesville 1982, treatment {TREATMENT}: irrigation scenarios")
plt.show()
