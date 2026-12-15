"""How a wheat crop builds itself: biomass by organ, leaf area, tillers and leaves.

Runs one treatment of KSAS8101 (Kansas, 1981-82) and follows the crop through the season:

- the above-ground biomass split into leaves, stems, chaff, grain and the dead material still on
  the plant (these add up to the biomass, CWAD), with the roots for comparison;
- the leaf area index;
- the number of tillers per m²;
- the number of leaves on the main stem.

Dotted lines mark anthesis and dashed lines maturity. The leaves and stems include the
reserves they hold. Change TREATMENT, or EVERY to tabulate the partition more or less often.
"""

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 6  # irrigated, 180 kg N/ha
EVERY = 20  # days between the rows of the table
ORGANS = {  # code of PlantGro.OUT: (label, color)
    "LWAD": ("Leaves", "#008a17"),
    "SWAD": ("Stems", "#257de0"),
    "CHWAD": ("Chaff", "#f47230"),
    "HWAD": ("Grain", "#f2a600"),
    "SNWPD": ("Dead, on the plant", "#9e9e9e"),
}

experiment = Experiment.from_filex("data/KSAS8101.WHX")
cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=Soil.from_sol("data/SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCER048.SPE"),
)
daily = pd.DataFrame(result.daily)  # one row per day after planting
summary = result.summary

# The partition every EVERY days, and at maturity, as a share of the biomass.
rows = daily[(daily["DAP"] % EVERY == 0) | (daily["DAP"] == daily["DAP"].max())]
table = rows[["DAP", "CWAD", *ORGANS, "RWAD", "LAID", "T#AD", "L#SD"]].round(1).set_index("DAP")
table = table.rename(columns={code: label for code, (label, _) in ORGANS.items()})
table = table.rename(
    columns={
        "CWAD": "Above-ground",
        "RWAD": "Roots",
        "LAID": "LAI",
        "T#AD": "Tillers/m²",
        "L#SD": "Leaves/main stem",
    }
)
display(table, title=f"Wheat, treatment {TREATMENT}: dry weight (kg/ha) and canopy")  # noqa: F821

at_maturity = daily.iloc[-1]
print(f"Treatment {TREATMENT}: {experiment.treatment(TREATMENT).tname}")
print(
    f"At maturity ({summary['MDAP']:.0f} days after planting), of "
    f"{at_maturity['CWAD']:.0f} kg/ha above ground:"
)
for code, (label, _) in ORGANS.items():
    print(
        f"  {label:20s} {at_maturity[code]:6.0f} kg/ha  {at_maturity[code] / at_maturity['CWAD']:5.1%}"
    )
print(
    f"Maximum leaf area index {daily['LAID'].max():.2f}, "
    f"{daily['T#AD'].max():.0f} tillers/m² at most"
)

days = daily["DAP"]
figure, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True, layout="constrained")
weights = axes[0, 0]
weights.stackplot(
    days,
    [daily[code] for code in ORGANS],
    labels=[label for label, _ in ORGANS.values()],
    colors=[color for _, color in ORGANS.values()],
)
weights.plot(days, daily["RWAD"], color="black", linestyle="--", label="Roots")
weights.set(ylabel="Dry weight (kg/ha)", title="Biomass by organ")
weights.legend(loc="upper left", fontsize="small")

axes[0, 1].plot(days, daily["LAID"], color="#008a17")
axes[0, 1].set(ylabel="Leaf area index (m²/m²)", title="Leaf area")
axes[1, 0].plot(days, daily["T#AD"], color="#257de0")
axes[1, 0].set(ylabel="Tillers (no./m²)", title="Tillers")
axes[1, 1].plot(days, daily["L#SD"], color="#6a4ce2")
axes[1, 1].set(ylabel="Leaves on the main stem (no.)", title="Leaf number")
for axis in axes.flat:
    axis.axvline(summary["ADAP"], color="gray", linestyle=":", linewidth=1)
    axis.axvline(summary["MDAP"], color="gray", linestyle="--", linewidth=1)
    axis.grid(alpha=0.3)
for axis in axes[1]:
    axis.set_xlabel("Days after planting")
figure.suptitle(f"Wheat, Kansas 1981-82, treatment {TREATMENT}: growth of the crop")
plt.show()
