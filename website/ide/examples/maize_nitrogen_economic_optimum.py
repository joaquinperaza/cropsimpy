"""Nitrogen response of maize and its economic optimum.

Runs the irrigated maize of UFGA8201 (Florida, 1982) with each of N_DOSES, keeping the six
split applications of the experiment and scaling them to each total. A quadratic-plateau curve
is fitted to the yields, and the economic optimum dose is where one more kilogram of N pays
exactly for the grain it adds: where the slope of the curve equals the price ratio.

The prices are at the top: change them to see how the optimum moves. The model gives dry grain;
the yields are converted to MOISTURE for the market.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import curve_fit

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 4  # irrigated; its fertilizer level has six applications, 401 kg N/ha in all
N_DOSES = [0, 40, 80, 120, 160, 200, 240, 280, 320, 360, 400]  # kg N/ha in the season
GRAIN_PRICE = 0.20  # USD per kg of grain at market moisture
N_PRICE = 1.20  # USD per kg of N, applied
MOISTURE = 0.155  # market moisture of the grain, fraction

experiment = Experiment.from_filex("data/UFGA8201.MZX")
weather = Weather.from_wth("data/UFGA8201.WTH")
soil = Soil.from_sol("data/MZ.SOL", "IBMZ910014")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", "IB0035")
ecotype = Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco)
species = Species.from_spe("data/MZCER048.SPE")

applications = experiment.fertilizer(experiment.treatment(TREATMENT).mf).applications
original = [application.famn for application in applications]
total = sum(original)

rows = []
for dose in N_DOSES:
    for application, amount in zip(applications, original):
        application.famn = amount * dose / total
    summary = simulate(
        experiment,
        TREATMENT,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    ).summary
    rows.append(
        {
            "N applied (kg/ha)": dose,
            "Yield (kg/ha, market)": round(summary["HWAM"] / (1 - MOISTURE)),
            "N uptake (kg/ha)": round(summary["NUCM"]),
            "N leached (kg/ha)": round(summary["NLCM"]),
            "Mineral N left (kg/ha)": round(summary["NIAM"]),
        }
    )
table = pd.DataFrame(rows).set_index("N applied (kg/ha)")
display(table, title="Maize, Florida 1982: nitrogen response")  # noqa: F821


def quadratic_plateau(n, a, b, c):
    """Yield that rises as a + b*n + c*n**2 up to its maximum, then stays there."""
    join = -b / (2 * c)
    n = np.minimum(n, join)
    return a + b * n + c * n**2


doses = table.index.to_numpy(dtype=float)
yields = table["Yield (kg/ha, market)"].to_numpy(dtype=float)
start = np.polyfit(doses, yields, 2)[::-1]  # a quadratic fit as the first guess
(a, b, c), _ = curve_fit(quadratic_plateau, doses, yields, p0=start)
join = -b / (2 * c)  # the dose at which the plateau starts
ratio = N_PRICE / GRAIN_PRICE  # kg of grain that pay for 1 kg of N
optimum = min(max((ratio - b) / (2 * c), 0.0), join)  # where the slope b + 2cN equals the ratio
optimum_yield = quadratic_plateau(optimum, a, b, c)

print(
    f"Fitted: yield = {a:.0f} + {b:.1f} N {c:+.4f} N², plateau of "
    f"{quadratic_plateau(join, a, b, c):.0f} kg/ha from {join:.0f} kg N/ha"
)
print(f"Price ratio: {ratio:.1f} kg of grain per kg of N")
print(f"Economic optimum: {optimum:.0f} kg N/ha, for {optimum_yield:.0f} kg/ha of grain")
print(
    f"Net return there: {optimum_yield * GRAIN_PRICE - optimum * N_PRICE:.0f} USD/ha "
    "(grain minus nitrogen)"
)

curve = np.linspace(0, max(N_DOSES), 200)
fitted = quadratic_plateau(curve, a, b, c)
figure, (left, middle, right) = plt.subplots(1, 3, figsize=(14, 4.5), layout="constrained")

left.scatter(doses, yields, color="#257de0", label="Simulated", zorder=3)
left.plot(curve, fitted, color="black", label="Quadratic-plateau fit")
left.axvline(optimum, color="#008a17", linestyle="--", label=f"Optimum: {optimum:.0f} kg N/ha")
left.set(
    xlabel="N applied (kg N/ha)",
    ylabel="Grain yield at market moisture (kg/ha)",
    title="Yield response",
)
left.legend()

middle.plot(curve, fitted * GRAIN_PRICE - curve * N_PRICE, color="black")
middle.scatter(doses, yields * GRAIN_PRICE - doses * N_PRICE, color="#257de0", zorder=3)
middle.axvline(optimum, color="#008a17", linestyle="--")
middle.set(
    xlabel="N applied (kg N/ha)",
    ylabel="Grain income minus N cost (USD/ha)",
    title=f"Net return (grain {GRAIN_PRICE} USD/kg, N {N_PRICE} USD/kg)",
)

right.plot(
    doses, table["N uptake (kg/ha)"], marker="o", color="#257de0", label="Taken up by the crop"
)
right.plot(doses, table["N leached (kg/ha)"], marker="o", color="#f47230", label="Leached")
right.plot(
    doses,
    table["Mineral N left (kg/ha)"],
    marker="o",
    color="#00b894",
    label="Left in the soil at harvest",
)
right.axvline(optimum, color="#008a17", linestyle="--")
right.set(
    xlabel="N applied (kg N/ha)", ylabel="Nitrogen (kg N/ha)", title="Where the nitrogen went"
)
right.legend()
figure.suptitle(f"Maize, Gainesville 1982, treatment {TREATMENT}: economic optimum nitrogen dose")
plt.show()
