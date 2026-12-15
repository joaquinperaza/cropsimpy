"""Export the results of a simulation to CSV and JSON.

Runs one treatment of IEBR8201 (barley, Syria, 1982-83) and writes its results to the output/
folder of your workspace, from where you can download them or open them in another script:

- one CSV file per daily output, named like DSSAT's files (PlantGro, PlantN, SoilWat, SoilNi,
  ET, Weather), one row per day and DSSAT's codes as column names;
- one CSV file with a selection of variables of all of them, side by side, day by day;
- one JSON file with the end-of-season results, the soil nitrogen balance and the daily growth;
- the experiment itself as JSON, the inputs that produced these results.

To run your own files instead, upload them to the workspace (data/ is a good place) and change
the paths below: Weather.from_wth("data/MYST2401.WTH"), Soil.from_sol("data/MY.SOL", "SOIL_ID"),
Cultivar.from_cul("data/MY.CUL", "CULTIVAR_ID"). The example "Use your own weather" builds a
weather from a CSV file.
"""

import json
import os

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 3  # A. Abiad with 40 kg N/ha
OUTPUT = "output"  # folder of the workspace for the files
# The variables of the combined table, from each daily output.
SELECTED = {
    "daily": ["DAP", "GSTD", "LAID", "CWAD", "HWAD", "WFGD", "NFGD"],
    "soil_water": ["SWTD", "SWXD", "PREC", "DRNC"],
    "et": ["ETAA", "EPAA", "ESAA"],
    "soil_n": ["NIAD", "NUCM", "NLCC"],
}

experiment = Experiment.from_filex("data/IEBR8201.BAX")
treatment = experiment.treatment(TREATMENT)
cultivar = Cultivar.from_cul("data/BACER048.CUL", experiment.cultivar(treatment.cu).ingeno)
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/IEBR8201.WTH", "data/IEBR8301.WTH"),
    soil=Soil.from_sol("data/IB.SOL", "IBBA980008"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/BACER048.ECO", cultivar.eco),
    species=Species.from_spe("data/BACER048.SPE"),
)

os.makedirs(OUTPUT, exist_ok=True)
name = f"IEBR8201_trt{TREATMENT}"
written = []

# 1. One CSV per daily output, as DSSAT writes one file per output.
outputs = {
    "PlantGro": result.daily,
    "PlantN": result.plant_n,
    "SoilWat": result.soil_water,
    "SoilNi": result.soil_n,
    "ET": result.et,
    "Weather": result.weather,
}
for output, records in outputs.items():
    path = f"{OUTPUT}/{name}_{output}.csv"
    pd.DataFrame(records).to_csv(path, index=False)
    written.append(path)

# 2. A selection of variables side by side. The records are matched by their date (YEAR and
#    DOY); the crop's start on the planting day, the others on the first day of the simulation.
combined = pd.DataFrame(result.weather)[["YEAR", "DOY", "DAS", "TMXD", "TMND", "PRED"]]
for output, codes in SELECTED.items():
    records = pd.DataFrame(getattr(result, output))[["YEAR", "DOY", *codes]]
    combined = combined.merge(records, on=["YEAR", "DOY"], how="left")
path = f"{OUTPUT}/{name}_daily.csv"
combined.to_csv(path, index=False)
written.append(path)

# 3. The end-of-season results and the daily growth as JSON.
path = f"{OUTPUT}/{name}.json"
with open(path, "w") as file:
    json.dump(
        {
            "experiment": experiment.name,
            "treatment": TREATMENT,
            "treatment_name": treatment.tname.strip(),
            "cultivar": cultivar.id,
            "summary": result.summary.values,
            "n_balance": result.n_balance,
            "daily": result.daily,
        },
        file,
        indent=1,
    )
written.append(path)

# 4. The inputs: the experiment as JSON (Experiment.from_json reads it back).
path = f"{OUTPUT}/IEBR8201_experiment.json"
experiment.to_json(path)
written.append(path)

print(f"Treatment {TREATMENT}: {treatment.tname.strip()}; yield {result.summary['HWAM']:.0f} kg/ha")
print("Files written:")
for path in written:
    print(f"  {path} ({os.path.getsize(path) / 1024:.0f} KB)")

# Read the combined file back, as another script would, and look at it.
daily = pd.read_csv(f"{OUTPUT}/{name}_daily.csv")
display(daily, title=f"{OUTPUT}/{name}_daily.csv")  # noqa: F821

figure, (top, bottom) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
top.plot(daily["DAS"], daily["CWAD"], color="#257de0", label="Above-ground biomass")
top.plot(daily["DAS"], daily["HWAD"], color="#f2a600", label="Grain")
top.set(ylabel="Dry weight (kg/ha)", title="Growth (PlantGro)")
top.legend(loc="upper left")
bottom.plot(daily["DAS"], daily["SWXD"], color="#257de0")
bottom.set(
    xlabel="Days after the start of the simulation",
    ylabel="Extractable water (mm)",
    title="Water in the soil that the crop can extract (SoilWat)",
)
figure.suptitle(f"Read back from {OUTPUT}/{name}_daily.csv")
plt.show()
