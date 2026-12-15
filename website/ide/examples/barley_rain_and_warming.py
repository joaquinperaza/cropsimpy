"""Barley under a drier or wetter and a warmer season: Breda, Syria, 1982-83.

Changes the weather of the season before each run: every day's rain is multiplied by a factor
and the maximum and minimum temperatures are raised by the same number of degrees. The crop is
dryland barley with 40 kg N/ha (treatment 3 of IEBR8201), so the yield follows the rain. A
warmer season is shorter: the crop has less time to grow, but it fills its grain before the
end of the spring, when the drought is worst.

Change RAIN_FACTORS, WARMING or the treatment.
"""

import copy

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 3  # A. Abiad with 40 kg N/ha, rainfed
RAIN_FACTORS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]  # 1.0 is the rain of 1982-83
WARMING = [0, 1, 2, 3, 4]  # deg C added to the maximum and minimum temperatures
# One color per warming, from light (0 deg C) to dark (the warmest).
COLORS = ["#fcbba1", "#fc9272", "#ef3b2c", "#cb181d", "#67000d"]

experiment = Experiment.from_filex("data/IEBR8201.BAX")
observed_weather = Weather.from_wth("data/IEBR8201.WTH", "data/IEBR8301.WTH")
soil = Soil.from_sol("data/IB.SOL", "IBBA980008")
cultivar_level = experiment.treatment(TREATMENT).cu
cultivar = Cultivar.from_cul("data/BACER048.CUL", experiment.cultivar(cultivar_level).ingeno)
ecotype = Ecotype.from_eco("data/BACER048.ECO", cultivar.eco)
species = Species.from_spe("data/BACER048.SPE")


def changed_weather(rain_factor, warming):
    """Return a copy of the weather with the rain scaled and the temperatures raised."""
    weather = copy.deepcopy(observed_weather)  # the original stays as read
    for day in weather.days:
        day.rain *= rain_factor
        day.tmax += warming
        day.tmin += warming
    return weather


rows = []
for warming in WARMING:
    for factor in RAIN_FACTORS:
        summary = simulate(
            experiment,
            TREATMENT,
            weather=changed_weather(factor, warming),
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
        ).summary
        rows.append(
            {
                "Warming (°C)": warming,
                "Rain factor": factor,
                "Season rain (mm)": round(summary["PRCM"]),
                "Grain yield (kg/ha)": round(summary["HWAM"]),
                "Biomass (kg/ha)": round(summary["CWAM"]),
                "Anthesis (DAP)": summary["ADAP"],
                "Maturity (DAP)": summary["MDAP"],
                "ET (mm)": round(summary["ETCM"]),
            }
        )
table = pd.DataFrame(rows)
display(table, title="Barley, Breda 1982-83: rain and warming")  # noqa: F821

# The runs with the rain as observed, one per warming.
observed_rain = table[table["Rain factor"] == 1.0].set_index("Warming (°C)")
base = observed_rain.loc[0]
print(
    f"As observed: {base['Season rain (mm)']:.0f} mm of rain, "
    f"{base['Grain yield (kg/ha)']:.0f} kg/ha, maturity {base['Maturity (DAP)']:.0f} DAP"
)
for warming, row in observed_rain.iloc[1:].iterrows():
    change = row["Grain yield (kg/ha)"] / base["Grain yield (kg/ha)"] - 1
    days = row["Maturity (DAP)"] - base["Maturity (DAP)"]
    print(
        f"+{warming} °C: {row['Grain yield (kg/ha)']:.0f} kg/ha ({change:+.0%}), "
        f"maturity {days:+.0f} days"
    )

figure, (left, right) = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained")
for warming, color in zip(WARMING, COLORS):
    group = table[table["Warming (°C)"] == warming]
    left.plot(
        group["Season rain (mm)"],
        group["Grain yield (kg/ha)"],
        marker="o",
        color=color,
        label=f"+{warming} °C",
    )
left.set(xlabel="Rain of the season (mm)", ylabel="Grain yield (kg/ha)", title="Yield")
left.legend(title="Warming")
left.grid(alpha=0.3)

right.plot(
    observed_rain.index,
    observed_rain["Anthesis (DAP)"],
    marker="o",
    color="#257de0",
    label="Anthesis",
)
right.plot(
    observed_rain.index,
    observed_rain["Maturity (DAP)"],
    marker="o",
    color="#f47230",
    label="Maturity",
)
right.set(
    xlabel="Warming (°C)",
    ylabel="Days after planting",
    title="Length of the season (rain as observed)",
)
right.legend()
right.grid(alpha=0.3)
figure.suptitle(f"Barley, Breda (Syria) 1982-83, treatment {TREATMENT}: rain and temperature")
plt.show()
