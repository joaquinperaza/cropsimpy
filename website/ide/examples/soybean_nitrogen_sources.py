"""Where does soybean get its nitrogen?

Run the two treatments of CLMO8501 and follow cumulative nitrogen fixation in the nodules
(NFXC) and uptake from the soil (NUPC). Compare both sources with the seed yield in Tables.
The irrigated and rainfed plots also differ in plant density and row spacing, so their
difference in yield cannot be attributed to irrigation alone.
"""

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("data/CLMO8501.SBX")
weather = Weather.from_wth("data/CLMO8501.WTH")
soil = Soil.from_sol("data/SB.SOL", "IBSB910032")
cultivar = Cultivar.from_cul("data/SBGRO048.CUL", "IB0011")  # Evans in both treatments
ecotype = Ecotype.from_eco("data/SBGRO048.ECO", cultivar.eco)
species = Species.from_spe("data/SBGRO048.SPE")

rows = []
figure, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained", sharex=True, sharey=True)
for axis, (number, label) in zip(axes, [(1, "Irrigated"), (2, "Rainfed")]):
    result = simulate(
        experiment,
        number,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )
    summary = result.summary
    rows.append(
        {
            "Treatment": label,
            "Irrigation (mm)": round(summary["IRCM"]),
            "N fixed (kg/ha)": round(summary["NFXM"], 1),
            "Soil N uptake (kg/ha)": round(summary["NUCM"], 1),
            "Biomass (kg/ha)": round(summary["CWAM"]),
            "Seed yield (kg/ha)": round(summary["HWAM"]),
        }
    )
    nitrogen = pd.DataFrame(result.plant_n)
    axis.plot(nitrogen["DAP"], nitrogen["NFXC"], label="Fixation", color="#008a17")
    axis.plot(nitrogen["DAP"], nitrogen["NUPC"], label="Soil uptake", color="#257de0")
    axis.set(title=label, xlabel="Days after planting", ylim=(0, None))
    axis.grid(alpha=0.25)

display(pd.DataFrame(rows).set_index("Treatment"), title="Evans soybean at maturity")  # noqa: F821
axes[0].set_ylabel("Cumulative nitrogen (kg N/ha)")
axes[0].legend()
figure.suptitle("Nitrogen sources for Evans soybean at Morris, Minnesota, 1985")
plt.show()
