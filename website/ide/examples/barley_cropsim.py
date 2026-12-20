"""CROPSIM barley at Breda, Syria. Change TREATMENT from 1 to 4 to compare N and cultivar.

Use the BACRP048 cultivar, ecotype and species files together with CSCRP048.
Both treatments 1 and 3 grow A. Abiad. Treatments 2 and 4 grow Beecher.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 3
experiment = Experiment.from_filex("data/IEBR8201.BAX")
t = experiment.treatment(TREATMENT)
cultivar = Cultivar.from_cul("data/BACRP048.CUL", experiment.cultivar(t.cu).ingeno)
result = simulate(
    experiment,
    TREATMENT,
    model="CSCRP048",
    weather=Weather.from_wth("data/IEBR8201.WTH", "data/IEBR8301.WTH"),
    soil=Soil.from_sol("data/IB.SOL", "IBBA980008"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/BACRP048.ECO", cultivar.eco),
    species=Species.from_spe("data/BACRP048.SPE"),
)
print(f"{cultivar.name}, treatment {TREATMENT} · {result.summary['HWAM']:.0f} kg grain/ha")
days = [row["DAP"] for row in result.daily]
fig, (mass, stress) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
for key, label in [("CWAD", "Above ground"), ("GWAD", "Grain"), ("RWAD", "Roots")]:
    mass.plot(days, [row[key] for row in result.daily], label=label)
mass.set_title(f"CROPSIM barley, Breda 1982–83 · {cultivar.name}")
mass.set_ylabel("Dry weight (kg/ha)")
mass.legend()
for key, label in [("WFPD", "Water"), ("NFPD", "Nitrogen")]:
    stress.plot(days, [row[key] for row in result.daily], label=label)
stress.set_ylabel("Photosynthesis stress")
stress.set_ylim(-0.02, 1.02)
stress.set_xlabel("Days after planting")
stress.legend()
fig.tight_layout()
plt.show()
