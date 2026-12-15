"""Your first soybean simulation in Morris, Minnesota, in 1985.

Change TREATMENT and press Run to switch between the two plots of Evans soybean in CLMO8501.
The lines show CROPGRO's daily estimates. The points come from samples collected in the field
(FileT). The harvest yield reported in FileA comes from a larger plot.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 1  # 1 irrigated, 2 rainfed

experiment = Experiment.from_filex("data/CLMO8501.SBX")
treatment = experiment.treatment(TREATMENT)
cultivar = Cultivar.from_cul("data/SBGRO048.CUL", experiment.cultivar(treatment.cu).ingeno)
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/CLMO8501.WTH"),
    soil=Soil.from_sol("data/SB.SOL", "IBSB910032"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/SBGRO048.ECO", cultivar.eco),
    species=Species.from_spe("data/SBGRO048.SPE"),
)

summary = result.summary
print(f"Treatment {TREATMENT}: {treatment.tname.strip()}")
print(f"First flower     {summary['ADAP']:6.0f} days after planting")
print(f"Maturity         {summary['MDAP']:6.0f} days after planting")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha")
print(f"Seed yield       {summary['HWAM']:6.0f} kg/ha (dry)")
print(f"Observed yield   {result.evaluate['HWAMM']:6.0f} kg/ha (FileA)")

planting = experiment.planting(treatment.mp).pdate
observed = [row for row in read_observed("data/CLMO8501.SBT") if row["TRNO"] == TREATMENT]
days = [day["DAP"] for day in result.daily]
variables = {
    "LAID": ("Leaf area index", "m²/m²", "#008a17"),
    "CWAD": ("Above-ground biomass", "kg/ha", "#257de0"),
    "GWAD": ("Seed dry weight", "kg/ha", "#bf7300"),
}
figure, axes = plt.subplots(1, 3, figsize=(11, 3.8), layout="constrained", sharex=True)
for axis, (code, (title, unit, color)) in zip(axes, variables.items()):
    axis.plot(days, [day[code] for day in result.daily], color=color, label="Simulated")
    samples = [row for row in observed if row[code] is not None]
    axis.scatter(
        [(row["DATE"] - planting).days for row in samples],
        [row[code] for row in samples],
        color=color,
        edgecolors="white",
        zorder=3,
        label="Observed",
    )
    axis.set(title=title, xlabel="Days after planting", ylabel=unit, ylim=(0, None))
    axis.grid(alpha=0.25)
axes[0].legend()
label = "Irrigated" if TREATMENT == 1 else "Rainfed"
figure.suptitle(f"Evans soybean at Morris, Minnesota, 1985 · {label} (treatment {TREATMENT})")
plt.show()
