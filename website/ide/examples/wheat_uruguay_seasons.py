"""Wheat at La Estanzuela, Uruguay: 26 seasons of weather, 1966-1991.

There is no wheat experiment for Uruguay among the example files, so this script takes one
that exists (KSAS8101, Kansas) as a template and changes what makes it a Uruguayan sowing: the
start of the simulation, the sowing date, the dates and doses of nitrogen, the initial water
and nitrogen of the soil and the plant population. The soil is a Luvic Phaeozem of Colonia
from the WISE database (UY.SOL) and the weather comes from La Estanzuela (UYLE6601.WTH to
UYLE9201.WTH).

The same management is simulated every year, so the differences between the yields are those
of the weather: the figure shows their distribution and how they follow the rain of the season.
The yields are those of a crop limited by water, nitrogen and the weather only: free of
diseases, pests and weeds.

Change the constants below: the sowing date, the nitrogen, the soil (any profile of UY.SOL),
the cultivar of WHCER048.CUL or the years. The cultivar is that of the template, Newton, a
winter wheat: sown in June at La Estanzuela it flowers in early November, like a long-cycle
wheat there.
"""

from datetime import date, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment, InitialLayer
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

FIRST_YEAR = 1966  # first sowing year
LAST_YEAR = 1991  # last sowing year (the weather files go to 1992)
SOIL_ID = "WI_PHUY047"  # a profile of UY.SOL: Luvic Phaeozem, Colonia
CULTIVAR_ID = "IB0488"  # Newton, in WHCER048.CUL
SOWING = (6, 15)  # month, day
DAYS_BEFORE_SOWING = 30  # the simulation starts this many days before sowing
POPULATION = 250  # plants/m2
N_AT_SOWING = 40  # kg N/ha
N_TOPDRESS = 60  # kg N/ha
TOPDRESS = (8, 10)  # month, day: at tillering
INITIAL_WATER = 0.7  # fraction of the plant-available water at the start, 0 to 1
INITIAL_NO3 = 10.0  # nitrate in the top 30 cm at the start, g N/Mg soil (ppm); half below
INITIAL_NH4 = 2.0  # ammonium in every layer, ppm

TEMPLATE = "data/KSAS8101.WHX"
TEMPLATE_TREATMENT = 3  # rainfed, nitrogen split in two applications

weather = Weather.from_wth(
    *[f"data/UYLE{year % 100:02d}01.WTH" for year in range(FIRST_YEAR, LAST_YEAR + 2)]
)
# These files do not give the mean annual temperature (TAV) nor the difference between the
# warmest and the coldest month (AMP), which the soil temperature needs: without them DSSAT
# takes 20 and 5 deg C. Work them out from the data.
temperatures = pd.DataFrame(
    {
        "month": [day.date.month for day in weather.days],
        "mean": [(day.tmax + day.tmin) / 2 for day in weather.days],
    }
)
monthly = temperatures.groupby("month")["mean"].mean()
weather.tav = round(monthly.mean(), 1)
weather.amp = round(monthly.max() - monthly.min(), 1)

soil = Soil.from_sol("data/UY.SOL", SOIL_ID)
cultivar = Cultivar.from_cul("data/WHCER048.CUL", CULTIVAR_ID)
ecotype = Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco)
species = Species.from_spe("data/WHCER048.SPE")

# The initial conditions, one line per layer of the soil profile.
initial_layers = []
for layer in soil.layers:
    water = layer.slll + INITIAL_WATER * (layer.sdul - layer.slll)
    no3 = INITIAL_NO3 if layer.slb <= 30 else INITIAL_NO3 / 2
    initial_layers.append(InitialLayer(icbl=layer.slb, sh2o=water, snh4=INITIAL_NH4, sno3=no3))


def uruguayan_sowing(year):
    """Return the template experiment changed to sow in a year at La Estanzuela."""
    experiment = Experiment.from_filex(TEMPLATE)
    treatment = experiment.treatment(TEMPLATE_TREATMENT)
    sowing = date(year, *SOWING)
    start = sowing - timedelta(days=DAYS_BEFORE_SOWING)

    experiment.simulation_control(treatment.sm).general.sdate = start

    planting = experiment.planting(treatment.mp)
    planting.pdate = sowing
    planting.ppop = POPULATION
    planting.ppoe = POPULATION

    first, second = experiment.fertilizer(treatment.mf).applications
    first.fdate, first.famn = sowing, N_AT_SOWING
    second.fdate, second.famn = date(year, *TOPDRESS), N_TOPDRESS

    initial = experiment.initial_condition(treatment.ic)
    initial.icdat = start
    initial.layers = initial_layers
    # The residue of the previous crop (initial.icres, 6500 kg/ha of wheat straw in the
    # template) and the rest of the experiment stay as they are.
    return experiment


def rain_between(first, last):
    """Return the rain that fell from one date to another, both included, mm."""
    return sum(day.rain for day in weather.days if first <= day.date <= last)


seasons = []
for year in range(FIRST_YEAR, LAST_YEAR + 1):
    result = simulate(
        uruguayan_sowing(year),
        TEMPLATE_TREATMENT,
        weather=weather,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )
    summary = result.summary
    sowing = date(year, *SOWING)
    end = from_yrdoy(summary["HDAT"])
    seasons.append(
        {
            "Year": year,
            "Anthesis": from_yrdoy(summary["ADAT"]) if summary["ADAT"] > 0 else None,
            "Maturity": end,
            "Yield (kg/ha)": round(summary["HWAM"]),
            "Biomass (kg/ha)": round(summary["CWAM"]),
            "Season rain (mm)": round(rain_between(sowing, end)),
            "ET (mm)": round(summary["ETCM"]),
            "N uptake (kg/ha)": round(summary["NUCM"]),
        }
    )

table = pd.DataFrame(seasons).set_index("Year")
display(table, title=f"Wheat at La Estanzuela, sown on {SOWING[1]}/{SOWING[0]}")  # noqa: F821

yields = table["Yield (kg/ha)"]
rain = table["Season rain (mm)"]
print(f"{len(table)} seasons, {FIRST_YEAR} to {LAST_YEAR}, soil {SOIL_ID}, {cultivar.name}")
print(f"Yield: median {yields.median():.0f} kg/ha, from {yields.min()} to {yields.max()}")
print(f"       10% of the years below {yields.quantile(0.1):.0f} kg/ha")
print(f"Correlation of the yield with the season rain: r = {np.corrcoef(rain, yields)[0, 1]:.2f}")

figure, axes = plt.subplot_mosaic(
    [["years", "years"], ["distribution", "rain"]], figsize=(10, 7), layout="constrained"
)
axes["years"].bar(table.index, yields, color="#f2a600")
axes["years"].axhline(yields.median(), color="black", linestyle="--", label="Median")
axes["years"].set(xlabel="Sowing year", ylabel="Grain yield (kg/ha)", title="Yield of each season")
axes["years"].legend()

# The share of the years in which the yield was at most each value.
ordered = np.sort(yields)
share = np.arange(1, len(ordered) + 1) / len(ordered)
axes["distribution"].step(ordered, share, where="post", color="#f2a600")
axes["distribution"].set(
    xlabel="Grain yield (kg/ha)",
    ylabel="Share of the years with this yield or less",
    title="Cumulative distribution",
)
axes["distribution"].grid(alpha=0.3)

slope, intercept = np.polyfit(rain, yields, 1)
line = np.linspace(rain.min(), rain.max(), 2)
axes["rain"].scatter(rain, yields, color="#257de0")
axes["rain"].plot(line, intercept + slope * line, color="black", label=f"{slope:.1f} kg/ha per mm")
for year in (yields.idxmin(), yields.idxmax()):
    axes["rain"].annotate(
        str(year), (rain[year], yields[year]), xytext=(4, 4), textcoords="offset points"
    )
axes["rain"].set(
    xlabel="Rain from sowing to harvest (mm)",
    ylabel="Grain yield (kg/ha)",
    title="Yield and season rain",
)
axes["rain"].legend()
figure.suptitle(f"Wheat at La Estanzuela, Uruguay, {FIRST_YEAR}-{LAST_YEAR}: one sowing a year")
plt.show()
