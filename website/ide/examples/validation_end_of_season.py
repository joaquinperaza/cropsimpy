"""Simulated against observed at the end of the season, for every treatment.

Runs the wheat, barley, maize and soybean experiments. Each simulated treatment is compared
with observations from its FileA (.WHA, .BAA, .MZA, .SBA). The measurements include
grain yield, biomass, maximum leaf area index, and the anthesis and maturity dates. For each
variable it reports the root mean square error (RMSE, also as a percentage of the observed
mean), the bias (the mean of simulated minus observed: positive when the model
overestimates) and Willmott's index of agreement d (1 is a perfect fit), over all the crops and
for each one, and draws the 1:1 plots. Over all the crops, d of the dates is close to 1 because
the crops differ much more than the model errs: look at each crop in the table.

Remove an experiment from EXPERIMENTS to validate the others only, or add yours with its FileA.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

EXPERIMENTS = {
    "Wheat": {
        "filex": "data/KSAS8101.WHX",
        "observed": "data/KSAS8101.WHA",
        "weather": ["data/KSAS8101.WTH", "data/KSAS8201.WTH"],
        "soil": ("data/SOIL.SOL", "IBWH980018"),
        "genotype": ("data/WHCER048.CUL", "data/WHCER048.ECO", "data/WHCER048.SPE"),
    },
    "Barley": {
        "filex": "data/IEBR8201.BAX",
        "observed": "data/IEBR8201.BAA",
        "weather": ["data/IEBR8201.WTH", "data/IEBR8301.WTH"],
        "soil": ("data/IB.SOL", "IBBA980008"),
        "genotype": ("data/BACER048.CUL", "data/BACER048.ECO", "data/BACER048.SPE"),
    },
    "Maize": {
        "filex": "data/UFGA8201.MZX",
        "observed": "data/UFGA8201.MZA",
        "weather": ["data/UFGA8201.WTH"],
        "soil": ("data/MZ.SOL", "IBMZ910014"),
        "genotype": ("data/MZCER048.CUL", "data/MZCER048.ECO", "data/MZCER048.SPE"),
    },
    "Soybean": {
        "filex": "data/CLMO8501.SBX",
        "observed": "data/CLMO8501.SBA",
        "weather": ["data/CLMO8501.WTH"],
        "soil": ("data/SB.SOL", "IBSB910032"),
        "genotype": ("data/SBGRO048.CUL", "data/SBGRO048.ECO", "data/SBGRO048.SPE"),
    },
}
# The variables compared: their code in the FileA and in the summary, and a label with units.
VARIABLES = {
    "HWAM": "Grain yield (kg/ha)",
    "CWAM": "Biomass at maturity (kg/ha)",
    "LAIX": "Maximum leaf area index",
    "ADAT": "Anthesis (days after planting)",
    "MDAT": "Maturity (days after planting)",
}
COLORS = {"Wheat": "#257de0", "Barley": "#f47230", "Maize": "#00b894", "Soybean": "#8854cc"}

pairs = []  # one row per crop, treatment and variable
for crop, files in EXPERIMENTS.items():
    experiment = Experiment.from_filex(files["filex"])
    weather = Weather.from_wth(*files["weather"])
    soil = Soil.from_sol(*files["soil"])
    cul_file, eco_file, spe_file = files["genotype"]
    species = Species.from_spe(spe_file)
    observed = {row["TRNO"]: row for row in read_observed(files["observed"])}
    for treatment in experiment.treatments:
        if treatment.n not in observed:
            continue
        cultivar = Cultivar.from_cul(cul_file, experiment.cultivar(treatment.cu).ingeno)
        result = simulate(
            experiment,
            treatment.n,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=Ecotype.from_eco(eco_file, cultivar.eco),
            species=species,
        )
        summary = result.summary
        sowing = experiment.planting(treatment.mp).pdate
        for code in VARIABLES:
            measured = observed[treatment.n].get(code)
            if measured is None:
                continue
            if code.endswith("DAT"):
                # Dates: compare days after planting (ADAP, MDAP in the summary).
                dap = code[0] + "DAP"
                # CLMO8501 records only day of year. CROPGRO resolves the year in Evaluate.OUT.
                if crop == "Soybean":
                    measured = result.evaluate[dap + "M"]
                else:
                    measured = (measured - sowing).days
                simulated = summary[dap]
            else:
                simulated = summary[code]
            pairs.append(
                {
                    "Crop": crop,
                    "Treatment": treatment.n,
                    "Variable": code,
                    "Observed": measured,
                    "Simulated": simulated,
                }
            )
pairs = pd.DataFrame(pairs)


def statistics(rows):
    """Return the agreement between the observed and the simulated values of some rows."""
    observed = rows["Observed"].to_numpy(dtype=float)
    simulated = rows["Simulated"].to_numpy(dtype=float)
    mean = observed.mean()
    rmse = np.sqrt(np.mean((simulated - observed) ** 2))
    # Willmott's d: 1 - sum of squared errors / potential error.
    potential = np.sum((np.abs(simulated - mean) + np.abs(observed - mean)) ** 2)
    d = 1 - np.sum((simulated - observed) ** 2) / potential if potential > 0 else np.nan
    return {
        "n": len(rows),
        "Observed mean": round(mean, 2),
        "Simulated mean": round(simulated.mean(), 2),
        "RMSE": round(rmse, 2),
        "RMSE (%)": round(100 * rmse / mean, 1),
        "Bias": round(np.mean(simulated - observed), 2),
        "Willmott d": round(d, 3),
    }


rows = []
for code, label in VARIABLES.items():
    of_variable = pairs[pairs["Variable"] == code]
    rows.append({"Variable": label, "Crop": "All", **statistics(of_variable)})
    for crop, of_crop in of_variable.groupby("Crop", sort=False):
        rows.append({"Variable": label, "Crop": crop, **statistics(of_crop)})
table = pd.DataFrame(rows)
display(table, title="Agreement with the observations (FileA)")  # noqa: F821

print(f"{pairs['Treatment'].groupby(pairs['Crop']).nunique().sum()} treatments compared")
for _, row in table[table["Crop"] == "All"].iterrows():
    print(
        f"{row['Variable']:32s} RMSE {row['RMSE']:8.2f} ({row['RMSE (%)']:5.1f} %)  "
        f"bias {row['Bias']:8.2f}  d {row['Willmott d']:.3f}"
    )

figure, axes = plt.subplots(2, 3, figsize=(12, 8), layout="constrained")
for axis, (code, label) in zip(axes.flat, VARIABLES.items()):
    of_variable = pairs[pairs["Variable"] == code]
    for crop, of_crop in of_variable.groupby("Crop", sort=False):
        axis.scatter(of_crop["Observed"], of_crop["Simulated"], color=COLORS[crop], label=crop)
    values = of_variable[["Observed", "Simulated"]].to_numpy(dtype=float)
    limits = [values.min() * 0.9, values.max() * 1.05]
    axis.plot(limits, limits, color="gray", linestyle="--", linewidth=1)
    all_crops = table[(table["Variable"] == label) & (table["Crop"] == "All")].iloc[0]
    rmse = all_crops["RMSE"]
    rmse = f"{rmse:.0f}" if rmse >= 10 else f"{rmse:.2f}"
    axis.set(
        xlim=limits,
        ylim=limits,
        xlabel="Observed",
        ylabel="Simulated",
        title=f"{label}\nRMSE {rmse}, d {all_crops['Willmott d']:.2f}",
    )
    axis.set_aspect("equal")
# The last panel holds the legend.
axes.flat[-1].axis("off")
handles, labels = axes.flat[0].get_legend_handles_labels()
axes.flat[-1].legend(handles, labels, loc="center", title="Crop (dashed: 1:1 line)")
figure.suptitle("Simulated against observed at the end of the season")
plt.show()
