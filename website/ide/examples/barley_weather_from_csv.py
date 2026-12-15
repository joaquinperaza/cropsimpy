"""Use your own weather: build a Weather from a CSV file with pandas.

Using your own files: upload them to your workspace (for example into data/) and open them by
their path, as the examples open the files of data/:

- weather in DSSAT format: `Weather.from_wth("data/MYST2401.WTH")`, or several yearly files of
  one station at once: `Weather.from_wth("data/MYST2401.WTH", "data/MYST2501.WTH")`;
- a soil profile: `Soil.from_sol("data/MY.SOL", "MY00000001")`, where the id is the
  10-character code after the `*` of the profile's first line;
- a cultivar: `Cultivar.from_cul("data/MY.CUL", "MY0001")` (its ecotype comes from the .ECO
  file: `Ecotype.from_eco("data/MY.ECO", cultivar.eco)`).

Then pass them to `simulate` in place of those of an example.

Weather often comes as a spreadsheet or a CSV file instead. This script first writes such a
file (output/breda_weather.csv, from the .WTH files of Breda, Syria), so that it runs as it
is; then it reads it back as you would read yours: change CSV_FILE, COLUMNS and the station
constants, and delete step 1. It checks the data, builds the Weather, saves it as a .WTH and as
JSON, and simulates barley with it.
"""

import os

import matplotlib.pyplot as plt
import pandas as pd

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather, WeatherDay

CSV_FILE = "output/breda_weather.csv"
# The columns of the CSV and the DSSAT variable each one holds.
DATE_COLUMN = "date"
COLUMNS = {
    "radiation_MJ_m2": "srad",  # solar radiation, MJ/m2/day
    "tmax_C": "tmax",  # maximum temperature, deg C
    "tmin_C": "tmin",  # minimum temperature, deg C
    "rain_mm": "rain",  # rain, mm
}
STATION = "BRED"  # 4 characters
LATITUDE = 35.2  # degrees, north positive
LONGITUDE = 37.1  # degrees, east positive
ELEVATION = 390  # m

os.makedirs("output", exist_ok=True)

# 1. Write a CSV file, as a weather station would give it. Delete this step for your own file.
original = Weather.from_wth("data/IEBR8201.WTH", "data/IEBR8301.WTH")
station_csv = pd.DataFrame(
    {
        DATE_COLUMN: [day.date for day in original.days],
        "radiation_MJ_m2": [day.srad for day in original.days],
        "tmax_C": [day.tmax for day in original.days],
        "tmin_C": [day.tmin for day in original.days],
        "rain_mm": [day.rain for day in original.days],
    }
)
station_csv.to_csv(CSV_FILE, index=False)

# 2. Read the CSV, and give its columns the names of the DSSAT variables.
data = pd.read_csv(CSV_FILE, parse_dates=[DATE_COLUMN])
data = data.rename(columns=COLUMNS).sort_values(DATE_COLUMN)
print(
    f"{CSV_FILE}: {len(data)} days, from {data[DATE_COLUMN].min():%Y-%m-%d} "
    f"to {data[DATE_COLUMN].max():%Y-%m-%d}"
)

# 3. Check it: the model needs every day, with all four variables.
missing = data[list(COLUMNS.values())].isna().sum()
gaps = (data[DATE_COLUMN].diff().dt.days > 1).sum()
print("Missing values:", ", ".join(f"{name} {count}" for name, count in missing.items()))
print("Gaps in the dates:", gaps)
if missing.any() or gaps:
    raise ValueError("fill the missing days and values before simulating")

# 4. The soil temperature needs the mean annual temperature (TAV) and the difference between
#    the warmest and the coldest month (AMP). Work them out from the data.
data["tmean"] = (data["tmax"] + data["tmin"]) / 2
monthly = data.groupby(data[DATE_COLUMN].dt.month)["tmean"].mean()
tav = monthly.mean()
amp = monthly.max() - monthly.min()
print(f"TAV {tav:.1f} °C, AMP {amp:.1f} °C (the .WTH file says {original.tav} and {original.amp})")

# 5. Build the Weather: one WeatherDay per row.
weather = Weather(
    insi=STATION,
    lat=LATITUDE,
    long=LONGITUDE,
    elev=ELEVATION,
    tav=round(tav, 1),
    amp=round(amp, 1),
    days=[
        WeatherDay(date=row.date.date(), srad=row.srad, tmax=row.tmax, tmin=row.tmin, rain=row.rain)
        for row in data.itertuples()
    ],
)

# 6. Save it: as a .WTH, to use it in DSSAT or in another script, and as JSON.
first_year = weather.first_date.year % 100
weather.to_wth(f"output/{STATION}{first_year:02d}01.WTH")
weather.to_json(f"output/{STATION}{first_year:02d}01.json")
print(f"Saved output/{STATION}{first_year:02d}01.WTH and output/{STATION}{first_year:02d}01.json")

# 7. Simulate with it, and with the .WTH files, for comparison.
experiment = Experiment.from_filex("data/IEBR8201.BAX")
cultivar = Cultivar.from_cul("data/BACER048.CUL", "IB0101")
inputs = {
    "soil": Soil.from_sol("data/IB.SOL", "IBBA980008"),
    "cultivar": cultivar,
    "ecotype": Ecotype.from_eco("data/BACER048.ECO", cultivar.eco),
    "species": Species.from_spe("data/BACER048.SPE"),
}
from_csv = simulate(experiment, 3, weather=weather, **inputs)
from_wth = simulate(experiment, 3, weather=original, **inputs)
print(f"Barley yield with the weather of the CSV: {from_csv.summary['HWAM']:.0f} kg/ha")
print(f"Barley yield with the .WTH files:         {from_wth.summary['HWAM']:.0f} kg/ha")
print("A small difference comes from TAV and AMP, which the CSV does not give.")

# 8. Plot the weather of the CSV, with the season of the crop.
sowing = experiment.planting(1).pdate
harvest = sowing + pd.Timedelta(days=from_csv.summary["MDAP"])
figure, (top, bottom) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
top.fill_between(
    data[DATE_COLUMN],
    data["tmin"],
    data["tmax"],
    color="#f47230",
    alpha=0.35,
    label="Minimum to maximum",
)
top.plot(data[DATE_COLUMN], data["tmean"], color="#f47230", linewidth=1, label="Mean")
top.set(ylabel="Air temperature (°C)", title="Temperature")
top.legend(loc="upper left")
bottom.bar(data[DATE_COLUMN], data["rain"], width=1, color="#257de0")
bottom.set(xlabel="Date", ylabel="Rain (mm/day)", title="Rain")
for axis in (top, bottom):
    axis.axvspan(sowing, harvest, color="gray", alpha=0.12)
figure.suptitle(f"Weather read from {CSV_FILE} (shaded: the barley season)")
plt.show()
