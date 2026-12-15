"""Soil nitrate by layer and the nitrogen taken up by maize.

Runs the irrigated, high-nitrogen maize of UFGA8201 (Florida, 1982): 401 kg N/ha in six
applications on a sandy soil, with rain and irrigation. The figure follows the nitrogen:

- the water that falls and is applied, which moves the nitrate down;
- the fertilizer applications;
- the nitrate of every soil layer, as a heatmap of depth against time;
- what has happened to the nitrogen so far: applied, mineralized from the organic matter,
  taken up by the crop and leached below the profile.

Change TREATMENT to compare with the low nitrogen (3) or the rainfed treatments (1 and 2).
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

TREATMENT = 4  # irrigated, high nitrogen

experiment = Experiment.from_filex("data/UFGA8201.MZX")
soil = Soil.from_sol("data/MZ.SOL", "IBMZ910014")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", "IB0035")
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/UFGA8201.WTH"),
    soil=soil,
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/MZCER048.SPE"),
)


def day_of(record):
    """Return the date of a daily record, from its year and day of the year."""
    return date(record["YEAR"], 1, 1) + timedelta(days=record["DOY"] - 1)


# The first record of soil_n and of soil_water holds the initial conditions.
nitrogen = pd.DataFrame(result.soil_n)
nitrogen["date"] = [day_of(record) for record in result.soil_n]
nitrogen["applied"] = nitrogen["NAPC"].diff().fillna(0)  # NAPC is the cumulative N applied
water = pd.DataFrame(result.soil_water)
water["date"] = [day_of(record) for record in result.soil_water]
# PREC and IRRC are the cumulative rain and irrigation: their daily steps are the amounts.
water["rain"] = water["PREC"].diff().fillna(0)
water["irrigation"] = water["IRRC"].diff().fillna(0)

# SoilNi.OUT has the nitrate of the first ten layers of the model at most (NI1D, NI2D...).
mesol = experiment.simulation_control(experiment.treatment(TREATMENT).sm).methods.mesol
depths = model_depths([layer.slb for layer in soil.layers], mesol or "2")[:10]
codes = [f"NI{layer}D" if layer < 10 else "NI10" for layer in range(1, len(depths) + 1)]
nitrate = nitrogen[codes].to_numpy().T  # mg N per kg of soil, one row per layer

end = nitrogen.iloc[-1]
print(f"Treatment {TREATMENT}: {experiment.treatment(TREATMENT).tname}")
print(f"N applied                 {end['NAPC']:5.0f} kg N/ha in {end['NI#M']:.0f} applications")
print(f"Net mineralization        {end['NNMNC']:5.0f} kg N/ha")
print(f"Taken up by the crop      {end['NUCM']:5.0f} kg N/ha")
print(f"Leached below the profile {end['NLCC']:5.0f} kg N/ha")
print(
    f"Mineral N left at harvest {end['NIAD']:5.0f} kg N/ha "
    f"(at the start: {nitrogen['NIAD'].iloc[0]:.0f})"
)
print(f"Grain yield {result.summary['HWAM']:.0f} kg/ha")

figure, (inputs, fertilizer, layers, fate) = plt.subplots(
    4, 1, figsize=(11, 11), sharex=True, layout="constrained", height_ratios=[1, 0.8, 2, 1.5]
)
inputs.bar(water["date"], water["rain"], width=1, color="#257de0", label="Rain")
inputs.bar(
    water["date"],
    water["irrigation"],
    width=1,
    color="#f47230",
    label="Irrigation",
    bottom=water["rain"],
)
inputs.set(ylabel="Water (mm/day)", title="Rain and irrigation")
inputs.legend(loc="upper left")

fertilizer.bar(nitrogen["date"], nitrogen["applied"], width=2, color="#6a4ce2")
fertilizer.set(ylabel="N applied (kg N/ha)", title="Fertilizer")

edges_time = pd.to_datetime(
    list(nitrogen["date"]) + [nitrogen["date"].iloc[-1] + timedelta(days=1)]
)
# The top layer holds a lot of nitrate for a few days after each application: the color scale
# stops at the 98th percentile, so that the rest of the profile shows.
mesh = layers.pcolormesh(
    edges_time,
    np.array([0, *depths]),
    nitrate,
    cmap="Purples",
    shading="flat",
    vmin=0,
    vmax=np.percentile(nitrate, 98),
)
layers.invert_yaxis()
layers.set(ylabel="Depth (cm)", title="Soil nitrate by layer")
figure.colorbar(mesh, ax=layers, label="Nitrate (mg N/kg soil)", extend="max")

fate.plot(nitrogen["date"], nitrogen["NAPC"], color="#6a4ce2", label="Applied")
fate.plot(nitrogen["date"], nitrogen["NNMNC"], color="#008a17", label="Net mineralization")
fate.plot(nitrogen["date"], nitrogen["NUCM"], color="#257de0", label="Taken up by the crop")
fate.plot(nitrogen["date"], nitrogen["NLCC"], color="#f47230", label="Leached")
fate.set(xlabel="Date (1982)", ylabel="Cumulative N (kg N/ha)", title="Where the nitrogen went")
fate.legend(loc="upper left")
figure.suptitle(f"Maize, Gainesville 1982, treatment {TREATMENT}: the nitrogen of the soil")
plt.show()
