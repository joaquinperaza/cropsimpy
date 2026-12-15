"""Soil water by layer through a wheat season, with the rain, the irrigation and the ET.

Runs one treatment of KSAS8101 (Kansas, 1981-82) and draws, on a common time axis:

- the daily rain and irrigation;
- the daily evapotranspiration, split into transpiration by the crop and evaporation from the
  soil;
- the volumetric water content of every soil layer, as a heatmap of depth against time: the
  rain wets the soil from the top down, and the crop dries it as its roots go deeper.

The layers are those the model works with, which DSSAT builds from the layers of the soil
profile. Change TREATMENT (1 to 3 are rainfed, 4 to 6 irrigated).
"""

from datetime import date, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.soil.layers import model_depths
from cropsimpy.weather import Weather

TREATMENT = 6  # irrigated, 180 kg N/ha

experiment = Experiment.from_filex("data/KSAS8101.WHX")
soil = Soil.from_sol("data/SOIL.SOL", "IBWH980018")
cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=soil,
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCER048.SPE"),
)


def day_of(record):
    """Return the date of a daily record, from its year and day of the year."""
    return date(record["YEAR"], 1, 1) + timedelta(days=record["DOY"] - 1)


# The first record of soil_water holds the initial conditions; the others, one per day.
water = pd.DataFrame(result.soil_water)
water["date"] = [day_of(record) for record in result.soil_water]
# IRRC is the cumulative irrigation that reached the soil: the experiment gives an irrigation
# efficiency of 0.7, so the bars are 70 % of the amounts applied.
water["irrigation"] = water["IRRC"].diff().fillna(0)
et = pd.DataFrame(result.et)
et["date"] = [day_of(record) for record in result.et]
rain = pd.DataFrame(result.weather)
rain["date"] = [day_of(record) for record in result.weather]

# The depths of the model's layers (simulation option MESOL, soil layer distribution).
mesol = experiment.simulation_control(experiment.treatment(TREATMENT).sm).methods.mesol
depths = model_depths([layer.slb for layer in soil.layers], mesol or "2")
layer_codes = [f"SW{layer}D" for layer in range(1, len(depths) + 1)]
content = water[layer_codes].to_numpy().T  # one row per layer, one column per day

summary = result.summary
print(f"Treatment {TREATMENT}: {experiment.treatment(TREATMENT).tname}")
print(f"Rain {summary['PRCM']:.0f} mm, irrigation {summary['IRCM']:.0f} mm")
print(
    f"ET {summary['ETCM']:.0f} mm: transpiration {summary['EPCM']:.0f} mm, "
    f"soil evaporation {summary['ESCM']:.0f} mm"
)
print(f"Drainage {summary['DRCM']:.0f} mm, runoff {summary['ROCM']:.0f} mm")
print(
    f"Water in the profile: {water['SWTD'].iloc[0]:.0f} mm at the start, "
    f"{water['SWTD'].iloc[-1]:.0f} mm at the end"
)
print(
    "Model layers (cm):",
    ", ".join(f"{top:.0f}-{base:.0f}" for top, base in zip([0, *depths[:-1]], depths)),
)

figure, (inputs, losses, layers) = plt.subplots(
    3, 1, figsize=(11, 9), sharex=True, layout="constrained", height_ratios=[1, 1, 2]
)
inputs.bar(rain["date"], rain["PRED"], width=1, color="#257de0", label="Rain")
inputs.bar(
    water["date"],
    water["irrigation"],
    width=1,
    color="#f47230",
    label="Irrigation reaching the soil",
)
inputs.set(ylabel="Water (mm/day)", title="Rain and irrigation")
inputs.legend(loc="upper left")

losses.plot(et["date"], et["ETAA"], color="black", linewidth=1, label="Evapotranspiration")
losses.plot(et["date"], et["EPAA"], color="#008a17", linewidth=1, label="Transpiration")
losses.plot(et["date"], et["ESAA"], color="#f2a600", linewidth=1, label="Soil evaporation")
losses.set(ylabel="Water (mm/day)", title="Evapotranspiration")
losses.legend(loc="upper left")

# Each cell spans one day and one layer: the edges are the days and the layer boundaries.
edges_time = pd.to_datetime(list(water["date"]) + [water["date"].iloc[-1] + timedelta(days=1)])
edges_depth = np.array([0, *depths])
mesh = layers.pcolormesh(edges_time, edges_depth, content, cmap="Blues", shading="flat")
layers.invert_yaxis()
layers.set(xlabel="Date", ylabel="Depth (cm)", title="Soil water content by layer")
figure.colorbar(mesh, ax=layers, label="Water content (cm³/cm³)")
for axis in (inputs, losses, layers):
    axis.axvline(pd.Timestamp(experiment.planting(1).pdate), color="gray", linestyle=":")
figure.suptitle(
    f"Wheat, Kansas 1981-82, treatment {TREATMENT}: the water of the soil (dotted: sowing)"
)
plt.show()
