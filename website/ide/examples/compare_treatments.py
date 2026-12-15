"""Compare all the treatments of an experiment.

Runs every treatment of one of the example experiments, shows the end-of-season results
in a table (Tables panel) and the yield and biomass of each treatment in a bar chart.

Change CROP to "barley", "maize" or "soybean" to compare the treatments of another experiment.
To use your own experiment, add an entry to EXPERIMENTS with its files.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CROP = "wheat"  # "wheat", "barley", "maize" or "soybean"

# The files of each experiment: its FileX, its weather, its soil and its genotype files.
EXPERIMENTS = {
    "wheat": {
        "title": "Wheat, Kansas 1981-82 (KSAS8101)",
        "filex": "data/KSAS8101.WHX",
        "weather": ["data/KSAS8101.WTH", "data/KSAS8201.WTH"],
        "soil": ("data/SOIL.SOL", "IBWH980018"),
        "genotype": ("data/WHCER048.CUL", "data/WHCER048.ECO", "data/WHCER048.SPE"),
    },
    "barley": {
        "title": "Barley, Breda (Syria) 1982-83 (IEBR8201)",
        "filex": "data/IEBR8201.BAX",
        "weather": ["data/IEBR8201.WTH", "data/IEBR8301.WTH"],
        "soil": ("data/IB.SOL", "IBBA980008"),
        "genotype": ("data/BACER048.CUL", "data/BACER048.ECO", "data/BACER048.SPE"),
    },
    "maize": {
        "title": "Maize, Florida 1982 (UFGA8201)",
        "filex": "data/UFGA8201.MZX",
        "weather": ["data/UFGA8201.WTH"],
        "soil": ("data/MZ.SOL", "IBMZ910014"),
        "genotype": ("data/MZCER048.CUL", "data/MZCER048.ECO", "data/MZCER048.SPE"),
    },
    "soybean": {
        "title": "Soybean, Minnesota 1985 (CLMO8501)",
        "filex": "data/CLMO8501.SBX",
        "weather": ["data/CLMO8501.WTH"],
        "soil": ("data/SB.SOL", "IBSB910032"),
        "genotype": ("data/SBGRO048.CUL", "data/SBGRO048.ECO", "data/SBGRO048.SPE"),
    },
}

files = EXPERIMENTS[CROP]
experiment = Experiment.from_filex(files["filex"])
weather = Weather.from_wth(*files["weather"])
soil = Soil.from_sol(*files["soil"])
cul_file, eco_file, spe_file = files["genotype"]
species = Species.from_spe(spe_file)

rows = []
for treatment in experiment.treatments:
    # Each treatment may use another cultivar: take it from the experiment.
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
    rows.append(
        {
            "Treatment": treatment.n,
            "Name": treatment.tname.strip(),
            "Cultivar": cultivar.name,
            "N applied (kg/ha)": summary["NICM"],
            "Irrigation (mm)": summary["IRCM"],
            "Anthesis (DAP)": summary["ADAP"],
            "Maturity (DAP)": summary["MDAP"],
            "Grain yield (kg/ha)": round(summary["HWAM"]),
            "Biomass (kg/ha)": round(summary["CWAM"]),
            "Harvest index": round(summary["HIAM"], 2),
            "Max. LAI": round(summary["LAIX"], 2),
            "N uptake (kg/ha)": round(summary["NUCM"]),
            "ET (mm)": round(summary["ETCM"]),
        }
    )

table = pd.DataFrame(rows).set_index("Treatment")
display(table, title=files["title"])  # noqa: F821

best = table["Grain yield (kg/ha)"].idxmax()
print(files["title"])
print(f"{len(table)} treatments simulated")
print(f"Highest yield: treatment {best}, {table.loc[best, 'Name']}, ", end="")
print(f"{table.loc[best, 'Grain yield (kg/ha)']} kg/ha")

# A horizontal bar chart: the treatment names are long.
labels = [f"{number}  {name}" for number, name in zip(table.index, table["Name"])]
positions = np.arange(len(table))
height = 0.4
figure, axis = plt.subplots(figsize=(9, max(3, 1 + 0.6 * len(table))), layout="constrained")
axis.barh(
    positions - height / 2, table["Biomass (kg/ha)"], height, color="#257de0", label="Biomass"
)
axis.barh(
    positions + height / 2, table["Grain yield (kg/ha)"], height, color="#f2a600", label="Grain"
)
axis.set_yticks(positions, labels)
axis.invert_yaxis()  # treatment 1 at the top
axis.set(xlabel="Dry weight at maturity (kg/ha)", title=files["title"])
axis.grid(axis="x", alpha=0.3)
axis.legend(loc="upper left", bbox_to_anchor=(1, 1))
plt.show()
