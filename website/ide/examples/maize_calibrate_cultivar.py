"""Calibrate a maize cultivar: phenology first, then grain.

Suppose the hybrid of UFGA8201 (Florida, 1982) were not in MZCER048.CUL. You would start from a
similar cultivar and fit its coefficients to what was measured in the experiment
(UFGA8201.MZA), in the usual order:

1. Phenology, by a grid search: P1 (thermal time from emergence to the end of the juvenile
   phase) to the observed silking date, then P5 (thermal time from silking to maturity) to the
   observed maturity date, on the treatment with the least stress.
2. Grain, with scipy.optimize: G2 (maximum grains per plant) and G3 (grain filling rate) to the
   observed yield and grain weight of the irrigated treatments. Yield alone cannot tell the
   two apart (more grains or heavier grains give the same yield): the grain weight does.

The script prints the coefficients before and after, compares them with those of the hybrid in
the .CUL file, and shows the fit before and after, on all six treatments (the rainfed ones
were not used in the fit). Change the starting cultivar, the grids or the treatments used for
each step.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

START_CULTIVAR = "990002"  # MEDIUM SEASON, a generic cultivar of MZCER048.CUL
REFERENCE_CULTIVAR = "IB0035"  # McCurdy 84aa, the hybrid of the experiment, as calibrated in DSSAT
PHENOLOGY_TREATMENT = 4  # irrigated, high nitrogen: the least stressed
P1_GRID = range(150, 351, 10)  # degree-days
P5_GRID = range(600, 1001, 20)  # degree-days
GRAIN_TREATMENTS = [3, 4, 5, 6]  # the irrigated treatments
MAX_RUNS = 30  # evaluations of the objective that scipy may make (each runs 4 treatments)

experiment = Experiment.from_filex("data/UFGA8201.MZX")
weather = Weather.from_wth("data/UFGA8201.WTH")
soil = Soil.from_sol("data/MZ.SOL", "IBMZ910014")
species = Species.from_spe("data/MZCER048.SPE")
cultivar = Cultivar.from_cul("data/MZCER048.CUL", START_CULTIVAR)
ecotype = Ecotype.from_eco("data/MZCER048.ECO", cultivar.eco)
start = dict(cultivar.coefficients)
# The .CUL file gives the lowest and highest values of each coefficient as two cultivars.
lowest = Cultivar.from_cul("data/MZCER048.CUL", "999991").coefficients
highest = Cultivar.from_cul("data/MZCER048.CUL", "999992").coefficients

# The observations, by treatment. Dates become days after planting, as the model reports them.
sowing = experiment.planting(1).pdate
observed = {}
for row in read_observed("data/UFGA8201.MZA"):
    observed[row["TRNO"]] = {
        "silking": (row["ADAT"] - sowing).days,
        "maturity": (row["MDAT"] - sowing).days,
        "yield": row["HWAM"],
        "grain weight": row["HWUM"] * 1000,  # mg
    }


def run(treatment):
    """Simulate a treatment with the cultivar as it is now; return the observed variables."""
    summary = simulate(
        experiment,
        treatment,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    ).summary
    return {
        "silking": summary["ADAP"],
        "maturity": summary["MDAP"],
        "yield": summary["HWAM"],
        "grain weight": summary["HWUM"] * 1000,
    }


def fit_table(label):
    """Simulate every treatment and set the results beside the observations."""
    rows = []
    for treatment, measured in observed.items():
        simulated = run(treatment)
        for variable, value in measured.items():
            rows.append(
                {
                    "Calibration": label,
                    "Treatment": treatment,
                    "Variable": variable,
                    "Observed": value,
                    "Simulated": simulated[variable],
                }
            )
    return pd.DataFrame(rows)


before = fit_table("before")

# 1. Phenology: try every value of the grid and keep the one that misses the date by the fewest
#    days (the first one, if several do as well).
target = observed[PHENOLOGY_TREATMENT]
p1_errors = []
for p1 in P1_GRID:
    cultivar.coefficients["P1"] = p1
    p1_errors.append(abs(run(PHENOLOGY_TREATMENT)["silking"] - target["silking"]))
cultivar.coefficients["P1"] = P1_GRID[int(np.argmin(p1_errors))]

p5_errors = []
for p5 in P5_GRID:
    cultivar.coefficients["P5"] = p5
    p5_errors.append(abs(run(PHENOLOGY_TREATMENT)["maturity"] - target["maturity"]))
cultivar.coefficients["P5"] = P5_GRID[int(np.argmin(p5_errors))]


# 2. Grain: minimize the mean squared relative error of yield and grain weight.
def grain_error(g):
    cultivar.coefficients["G2"], cultivar.coefficients["G3"] = g
    errors = []
    for treatment in GRAIN_TREATMENTS:
        simulated = run(treatment)
        for variable in ("yield", "grain weight"):
            measured = observed[treatment][variable]
            errors.append((simulated[variable] - measured) / measured)
    return float(np.mean(np.square(errors)))


fit = minimize(
    grain_error,
    x0=[start["G2"], start["G3"]],
    method="Nelder-Mead",
    bounds=[(lowest["G2"], highest["G2"]), (lowest["G3"], highest["G3"])],
    options={"maxfev": MAX_RUNS},
)
cultivar.coefficients["G2"], cultivar.coefficients["G3"] = fit.x
print(f"scipy.optimize: {fit.nfev} evaluations, {fit.message}")

after = fit_table("after")

reference = Cultivar.from_cul("data/MZCER048.CUL", REFERENCE_CULTIVAR).coefficients
coefficients = pd.DataFrame(
    {
        f"Start ({START_CULTIVAR})": start,
        "Fitted": {code: round(value, 2) for code, value in cultivar.coefficients.items()},
        f"In the .CUL ({REFERENCE_CULTIVAR})": reference,
    }
)
display(coefficients, title="Cultivar coefficients")  # noqa: F821
print(coefficients.to_string())


def rmse(table, variable):
    rows = table[table["Variable"] == variable]
    return np.sqrt(np.mean((rows["Simulated"] - rows["Observed"]) ** 2))


print("\nRoot mean square error over the six treatments:")
for variable, unit in [
    ("silking", "days"),
    ("maturity", "days"),
    ("yield", "kg/ha"),
    ("grain weight", "mg"),
]:
    print(
        f"  {variable:13s} before {rmse(before, variable):7.1f}  after "
        f"{rmse(after, variable):7.1f} {unit}"
    )
display(pd.concat([before, after]), title="Observed and simulated, by treatment")  # noqa: F821

figure, axes = plt.subplots(2, 2, figsize=(10, 8), layout="constrained")
axes[0, 0].plot(list(P1_GRID), p1_errors, marker="o", color="#257de0")
axes[0, 0].set(
    xlabel="P1 (degree-days)",
    ylabel="Error in the silking date (days)",
    title="1a. P1 to the silking date",
)
axes[0, 1].plot(list(P5_GRID), p5_errors, marker="o", color="#257de0")
axes[0, 1].set(
    xlabel="P5 (degree-days)",
    ylabel="Error in the maturity date (days)",
    title="1b. P5 to the maturity date",
)
for axis, variable, unit in [(axes[1, 0], "yield", "kg/ha"), (axes[1, 1], "grain weight", "mg")]:
    for table, color, marker in [(before, "#f47230", "o"), (after, "#257de0", "s")]:
        rows = table[table["Variable"] == variable]
        axis.scatter(
            rows["Observed"],
            rows["Simulated"],
            color=color,
            marker=marker,
            label=f"{table['Calibration'].iloc[0].capitalize()} calibration",
        )
    both = pd.concat([before, after])
    values = both[both["Variable"] == variable][["Observed", "Simulated"]].to_numpy()
    limits = [values.min() * 0.8, values.max() * 1.1]
    axis.plot(limits, limits, color="gray", linestyle="--", linewidth=1, label="1:1")
    axis.set(
        xlim=limits,
        ylim=limits,
        xlabel=f"Observed {variable} ({unit})",
        ylabel=f"Simulated {variable} ({unit})",
        title=f"2. {variable.capitalize()}",
    )
    axis.set_aspect("equal")
    axis.legend()
figure.suptitle("Calibrating a maize cultivar to UFGA8201 (Florida, 1982)")
plt.show()
