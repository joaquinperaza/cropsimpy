"""Your first potato simulation: irrigated potato at Paterson, Washington, in 1992.

Runs one treatment of WAPA9202, an experiment distributed with DSSAT: the cultivars Russet
Burbank and Hilite Russet under three tillage systems, all with the same irrigation and nitrogen.
The lines show the daily estimates of SUBSTOR-Potato and the points come from samples collected
in the field (FileT). With the cultivar coefficients distributed with DSSAT, the model loses its
leaf area earlier than the crop did and gives fewer tubers than were harvested.

Potato has no simulated maturity: the season ends on the harvest date of the experiment.
Change TREATMENT to run another one, then press Run again.
"""

import matplotlib.pyplot as plt

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 1  # 1, 3, 5: Russet Burbank; 2, 4, 6: Hilite Russet, each with tillage T1, T2, T3

experiment = Experiment.from_filex("data/WAPA9202.PTX")
treatment = experiment.treatment(TREATMENT)
cultivar = Cultivar.from_cul("data/PTSUB048.CUL", experiment.cultivar(treatment.cu).ingeno)
result = simulate(
    experiment,
    TREATMENT,
    weather=Weather.from_wth("data/WAPA9201.WTH"),
    soil=Soil.from_sol("data/WA.SOL", "WAPA920016"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/PTSUB048.ECO", cultivar.eco),
    species=Species.from_spe("data/PTSUB048.SPE"),
    observed=read_observed("data/WAPA9202.PTA"),
)

summary = result.summary
print(f"Treatment {TREATMENT}: {treatment.tname.strip()}")
print(f"Tuber initiation {summary['ADAP']:6.0f} days after planting")
print(f"Harvest          {result.daily[-1]['DAP']:6.0f} days after planting")
print(f"Biomass          {summary['CWAM']:6.0f} kg/ha (tubers, leaves and stems, dry)")
print(f"Tuber yield      {summary['HWAM']:6.0f} kg/ha (dry)")
print(f"Observed yield   {result.evaluate['UWAHM']:6.0f} kg/ha (dry, FileA)")
print(f"Irrigation       {summary['IRCM']:6.0f} mm")
print(f"Nitrogen applied {summary['NICM']:6.0f} kg/ha, taken up {summary['NUCM']:.0f} kg/ha")

planting = experiment.planting(treatment.mp).pdate
samples = [row for row in read_observed("data/WAPA9202.PTT") if row["TRNO"] == TREATMENT]
days = [day["DAP"] for day in result.daily]
variables = {
    "LAID": ("Leaf area index", "m²/m²", "#008a17"),
    "CWAD": ("Tubers, leaves and stems", "kg/ha", "#257de0"),
    "UWAD": ("Tuber dry weight", "kg/ha", "#bf7300"),
}
figure, axes = plt.subplots(1, 3, figsize=(11, 3.8), layout="constrained", sharex=True)
for axis, (code, (title, unit, color)) in zip(axes, variables.items()):
    axis.plot(days, [day[code] for day in result.daily], color=color, label="Simulated")
    measured = [row for row in samples if row[code] is not None]
    axis.scatter(
        [(row["DATE"] - planting).days for row in measured],
        [row[code] for row in measured],
        color=color,
        edgecolors="white",
        zorder=3,
        label="Observed",
    )
    axis.set(title=title, xlabel="Days after planting", ylabel=unit, ylim=(0, None))
    axis.grid(alpha=0.25)
axes[0].legend()
figure.suptitle(f"{cultivar.name} potato at Paterson, Washington, 1992 (treatment {TREATMENT})")
plt.show()
