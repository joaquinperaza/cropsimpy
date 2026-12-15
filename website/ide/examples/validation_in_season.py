"""Simulated against observed during the season: leaf area and biomass.

Runs every treatment of an experiment and draws the simulated course of each variable as a
line, with the measurements of its FileT (.WHT, .MZT, .SBT) as points: one panel per treatment. It
also reports, for each treatment, the RMSE and Willmott's d of the measurements that the
simulation covers.

Change CROP to "maize" for Florida or "soybean" for Minnesota. Barley has no FileT here.
Add a variable to VARIABLES with its code in the FileT, such as "GWAD" for grain weight.
The wheat model calls it HWAD (see SIMULATED_AS).
"""

import math

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CROP = "wheat"  # "wheat", "maize" or "soybean"
VARIABLES = {
    "LAID": "Leaf area index (m²/m²)",
    "CWAD": "Above-ground biomass (kg/ha)",
}

EXPERIMENTS = {
    "wheat": {
        "title": "Wheat, Kansas 1981-82",
        "filex": "data/KSAS8101.WHX",
        "observed": "data/KSAS8101.WHT",
        "weather": ["data/KSAS8101.WTH", "data/KSAS8201.WTH"],
        "soil": ("data/SOIL.SOL", "IBWH980018"),
        "genotype": ("data/WHCER048.CUL", "data/WHCER048.ECO", "data/WHCER048.SPE"),
        # Codes of the FileT that the crop model writes under another code.
        "SIMULATED_AS": {"GWAD": "HWAD"},
    },
    "maize": {
        "title": "Maize, Florida 1982",
        "filex": "data/UFGA8201.MZX",
        "observed": "data/UFGA8201.MZT",
        "weather": ["data/UFGA8201.WTH"],
        "soil": ("data/MZ.SOL", "IBMZ910014"),
        "genotype": ("data/MZCER048.CUL", "data/MZCER048.ECO", "data/MZCER048.SPE"),
        "SIMULATED_AS": {},
    },
    "soybean": {
        "title": "Soybean, Minnesota 1985 (CLMO8501)",
        "filex": "data/CLMO8501.SBX",
        "observed": "data/CLMO8501.SBT",
        "weather": ["data/CLMO8501.WTH"],
        "soil": ("data/SB.SOL", "IBSB910032"),
        "genotype": ("data/SBGRO048.CUL", "data/SBGRO048.ECO", "data/SBGRO048.SPE"),
        "SIMULATED_AS": {},
    },
}

files = EXPERIMENTS[CROP]
experiment = Experiment.from_filex(files["filex"])
weather = Weather.from_wth(*files["weather"])
soil = Soil.from_sol(*files["soil"])
cul_file, eco_file, spe_file = files["genotype"]
species = Species.from_spe(spe_file)
measurements = read_observed(files["observed"])

simulated = {}  # treatment number: its daily records
for treatment in experiment.treatments:
    cultivar = Cultivar.from_cul(cul_file, experiment.cultivar(treatment.cu).ingeno)
    simulated[treatment.n] = simulate(
        experiment,
        treatment.n,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=Ecotype.from_eco(eco_file, cultivar.eco),
        species=species,
    ).daily


def days_after_planting(treatment_number, day):
    """Return the days from the planting of a treatment to a date."""
    sowing = experiment.planting(experiment.treatment(treatment_number).mp).pdate
    return (day - sowing).days


rows = []
for code, label in VARIABLES.items():
    model_code = files["SIMULATED_AS"].get(code, code)
    columns = min(3, len(simulated))
    lines = math.ceil(len(simulated) / columns)
    figure, axes = plt.subplots(
        lines,
        columns,
        figsize=(4 * columns, 3.2 * lines),
        sharex=True,
        sharey=True,
        squeeze=False,
        layout="constrained",
    )
    for axis, (number, daily) in zip(axes.flat, simulated.items()):
        line = {day["DAP"]: day[model_code] for day in daily}
        points = [
            (days_after_planting(number, row["DATE"]), row[code])
            for row in measurements
            if row["TRNO"] == number and row.get(code) is not None
        ]
        axis.plot(list(line), list(line.values()), color="#257de0", label="Simulated")
        if points:
            dap, values = zip(*points)
            axis.scatter(dap, values, color="#f47230", zorder=3, label="Observed")
        axis.set_title(f"{number}. {experiment.treatment(number).tname.strip()}", fontsize="medium")
        axis.grid(alpha=0.3)

        # The measurements made on days that the simulation covers.
        matched = [(value, line[dap]) for dap, value in points if dap in line]
        if matched:
            observed_values, simulated_values = np.array(matched).T
            mean = observed_values.mean()
            potential = np.sum((abs(simulated_values - mean) + abs(observed_values - mean)) ** 2)
            rows.append(
                {
                    "Variable": label,
                    "Treatment": number,
                    "n": len(matched),
                    "RMSE": round(np.sqrt(np.mean((simulated_values - observed_values) ** 2)), 2),
                    "Willmott d": round(
                        1 - np.sum((simulated_values - observed_values) ** 2) / potential, 3
                    ),
                }
            )
    for axis in axes.flat[len(simulated) :]:
        axis.axis("off")
    for axis in axes[-1]:
        axis.set_xlabel("Days after planting")
    for axis in axes[:, 0]:
        axis.set_ylabel(label)
    axes.flat[0].legend()
    figure.suptitle(f"{files['title']}: {label.split(' (')[0].lower()} through the season")
    plt.show()

table = pd.DataFrame(rows)
display(table, title=f"{files['title']}: fit during the season")  # noqa: F821
for label, group in table.groupby("Variable", sort=False):
    print(
        f"{label}: RMSE from {group['RMSE'].min()} to {group['RMSE'].max()}, "
        f"d from {group['Willmott d'].min()} to {group['Willmott d'].max()}"
    )
