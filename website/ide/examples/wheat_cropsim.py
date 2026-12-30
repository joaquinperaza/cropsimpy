"""Compare CROPSIM and CERES wheat for one treatment at Ashland Bottoms, Kansas.

Each model uses its own Newton cultivar record and ecotype. The FileX is the same.
Choose a treatment from 1 to 6. The other five treatments use the same cultivar.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 6
experiment = Experiment.from_filex("data/KSAS8101.WHX")
t = experiment.treatment(TREATMENT)
weather = Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH")
soil = Soil.from_sol("data/SOIL.SOL", "IBWH980018")
cultivar_id = experiment.cultivar(t.cu).ingeno
fig, (leaf, mass) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
print("Model      Cultivar   Ecotype  Anthesis (DAP)   Yield (kg/ha)")
cultivar = Cultivar.from_cul("data/WHCRP048.CUL", cultivar_id)
cropsim = simulate(
    experiment,
    TREATMENT,
    model="CSCRP048",
    weather=weather,
    soil=soil,
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCRP048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCRP048.SPE"),
)
ceres_files = ("data/WHCER048.CUL", "data/WHCER048.ECO", "data/WHCER048.SPE")
newton = Cultivar.from_cul(ceres_files[0], cultivar_id)
ceres = simulate(
    experiment,
    TREATMENT,
    model="CSCER048",
    weather=weather,
    soil=soil,
    cultivar=newton,
    ecotype=Ecotype.from_eco(ceres_files[1], newton.eco),
    species=Species.from_spe(ceres_files[2]),
)
for model, cultivar, result in [("CSCRP048", cultivar, cropsim), ("CSCER048", newton, ceres)]:
    summary = result.summary
    print(f"{model}   {cultivar.id}     {cultivar.eco}  {summary['ADAP']:14.0f}   {summary['HWAM']:13.0f}")
    days = [r["DAP"] for r in result.daily]
    leaf.plot(days, [r["LAID"] for r in result.daily], label=model)
    mass.plot(days, [r["CWAD"] for r in result.daily], label=model)
leaf.set_title(f"Newton wheat, Kansas 1981–82 · treatment {TREATMENT}")
leaf.set_ylabel("Leaf area index")
leaf.legend()
mass.set_ylabel("Above-ground mass (kg/ha)")
mass.set_xlabel("Days after planting")
fig.tight_layout()
plt.show()
