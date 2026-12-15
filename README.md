<!-- --8<-- [start:intro] -->
# cropsimpy

A pure-Python implementation of the DSSAT Cropping System Model (DSSAT-CSM).

cropsimpy is a **port, not a wrapper**. It translates
[DSSAT-CSM](https://github.com/DSSAT/dssat-csm-os) into Python and never calls the DSSAT
executable, so it needs neither a DSSAT installation nor a Fortran compiler.

> **About the name.** DSSAT-CSM contains crop modules called CROPSIM (`CSCER`, `CSCRP`,
> `CSCAS`). cropsimpy is not a port of those modules alone: it targets the whole of DSSAT-CSM.

<!-- --8<-- [end:intro] -->
<!-- --8<-- [start:status] -->
## Status

**Early development.** Version 0.0.1 has not been published.

The [soybean port](tests/data/README.md#soybean-seasons) runs CROPGRO through harvest.
The crop and the CENTURY soil model are being developed on separate branches.

What works today:

- Reading DSSAT's files into Python objects: experiments (FileX), weather (`.WTH`), soils
  (`.SOL`), genotypes (`.CUL`, `.ECO`, `.SPE`) and daily outputs (`PlantGro.OUT` and the like).
- **Wheat, barley and maize** (the CERES models, DSSAT modules `CSCER` and `MZCER`), with the
  soil water balance and the nitrogen balance:
  - water: runoff, infiltration, drainage, soil evaporation, transpiration, root water uptake,
    reported irrigation, surface mulch and soil temperature;
  - nitrogen: soil nitrate and ammonium, mineralization and immobilization of organic matter,
    nitrification, denitrification, leaching, reported fertilizer applications, uptake by the
    crop and the nitrogen of the plant.
- The wheat and barley experiments distributed with DSSAT (41 treatments) run unmodified, and
  so do 43 of the 76 treatments of the maize experiments. Their end-of-season results agree
  with DSSAT-CSM v4.8.6.4 at the precision DSSAT prints. The other 33 maize treatments ask for
  something that is not supported yet and are refused. For a subset the daily outputs are
  compared too, value by value (see [Validation](#validation)).

- **Soybean** (`CRGRO`) uses hourly leaf photosynthesis (`PHOTO=L`), phenology, root
  growth, nodulation, nitrogen uptake and fixation, vegetative and reproductive growth,
  senescence and harvest. The six pest treatments use the damage observations in FileT.
  The driver in this branch can simulate 155 treatments. The other 34 request CENTURY
  (`MESOM=P`) and run with the development driver. The same crop code runs in both.

The standalone driver has limited management and pest options. It does not yet support
CENTURY, flooded soils, methane, phosphorus and potassium, or writing experiment files.
Unsupported crop options raise `NotImplementedError`.

<!-- --8<-- [end:status] -->
## Example

```python
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

experiment = Experiment.from_filex("KSAS8101.WHX")  # an experiment distributed with DSSAT
cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")

result = simulate(
    experiment,
    1,  # treatment
    weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
    soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("WHCER048.SPE"),
)

result.summary["HWAM"]  # grain yield at maturity, kg/ha
result.daily[100]["LAID"]  # leaf area index on the 101st day after planting
result.et[100]["ETAA"]  # evapotranspiration on the 101st day of the simulation, mm
```

Results use DSSAT's own output codes (`HWAM`, `CWAD`, `LAID`...). Each list of daily records
corresponds to one of DSSAT's output files: `daily` (`PlantGro.OUT`), `plant_n`
(`PlantN.OUT`), `soil_water` (`SoilWat.OUT`), `soil_n` (`SoilNi.OUT`), `et` (`ET.OUT`),
`soil_temperature` (`SoilTemp.OUT`), `mulch` (`Mulch.OUT`), `n2o` (`N2O.OUT`) and `weather`
(`Weather.OUT`).

<!-- --8<-- [start:details] -->
## In the browser

Two ways to use cropsimpy without installing anything; both run the real package in the
browser with Pyodide (Python compiled to WebAssembly), and nothing is sent to a server:

- **The documentation**, https://cropsimpy.agronomia.uy: the examples in the API reference
  have a Run button. Edit the code (a dose, a date, a factor) and run it again; plots made with
  matplotlib appear under the example.
- **The Web IDE**, https://cropsimpy.agronomia.uy/ide/: an editor (Monaco, VS Code's editor)
  with a workspace kept in the browser. Write Python files, upload your own `.WTH`, `.SOL`,
  `.CUL` or CSV files, run, and see the console, the plots and the tables. numpy, pandas,
  matplotlib and scipy can be imported. Its home page has examples for wheat, barley and maize:
  simulations, management, weather, calibration, validation and plots over the season.

## Data model and file formats

cropsimpy reads the legacy DSSAT files into Python objects: a `.SOL` file becomes a
`Soil(...)`, a `.WTH` file becomes a `Weather(...)`, a FileX becomes an `Experiment(...)`.
Field names are DSSAT's header codes in lowercase (`srad`, `tmax`, `slll`, `pdate`), and a
value that is missing in the file (-99) is `None`.

Every object can be written out in two ways:

- **JSON** (`to_json()`, and `from_json()` to read it back): the preferred format in cropsimpy.
- **Legacy DSSAT format**: for exchanging files with DSSAT.

```python
weather = Weather.from_wth("UFGA8201.WTH")  # legacy DSSAT file -> Weather(...)
weather.to_json("UFGA8201.json")  # preferred format
weather.to_wth("UFGA8201.WTH")  # legacy format
```

| File                     | Class                            | Read | JSON | Write legacy |
| ------------------------ | -------------------------------- | ---- | ---- | ------------ |
| `.WTH`                   | `Weather`                        | yes  | yes  | `to_wth()`   |
| `.SOL`                   | `Soil`                           | yes  | yes  | `to_sol()`   |
| FileX (`.WHX`, `.BAX`..) | `Experiment`                     | yes  | yes  | not yet      |
| `.CUL`, `.ECO`, `.SPE`   | `Cultivar`, `Ecotype`, `Species` | yes  | yes  | not yet      |
| Daily `.OUT` files       | `OutputTable`                    | yes  | yes  | no           |
| FileA, FileT (observed)  | list of dictionaries             | yes  | no   | no           |

The `.SPE` reader handles the layouts of the CROPSIM family of models (`CSCER`, `CSCRP`),
CERES-Maize and CROPGRO soybean.

## Package layout

Each package corresponds to a part of DSSAT-CSM:

| Package                | DSSAT-CSM counterpart                                                |
| ---------------------- | -------------------------------------------------------------------- |
| `cropsimpy.core`       | CSM main program, `LAND` unit, phase control (`DYNAMIC`)             |
| `cropsimpy.weather`    | `WEATHR`                                                             |
| `cropsimpy.soil`       | `SOIL`                                                               |
| `cropsimpy.spam`       | `SPAM`: evapotranspiration, root water uptake, soil temperature      |
| `cropsimpy.crops`      | Crop models: CERES, CROPGRO, CROPSIM                                 |
| `cropsimpy.management` | `MGMT`                                                               |
| `cropsimpy.io`         | File formats: FileX, `.WTH`, `.SOL`, `.CUL`, `.ECO`, `.SPE`, outputs |

## Roadmap

The first crops are wheat, barley, maize and soybean:

| Crop    | DSSAT-CSM model           | State                                         |
| ------- | ------------------------- | --------------------------------------------- |
| Wheat   | CERES-Wheat (`CSCER`)     | Validated: potential, water and nitrogen      |
| Barley  | CERES-Barley (`CSCER`)    | Validated: potential, water and nitrogen      |
| Maize   | CERES-Maize (`MZCER`)     | Validated: potential, water and nitrogen      |
| Soybean | CROPGRO-Soybean (`CRGRO`) | Coupled validation on 189 treatments         |

For soybean, pass the experiment, treatment, soil, weather, cultivar, ecotype and species
to `simulate`. The [season tests](tests/test_crgro_seasons.py) provide a runnable example.
The [validation guide](tests/data/README.md#soybean-seasons) separates coupled runs from
the independent PHENOL replay. Some daily records differ from DSSAT by more than 5%.

Version 0.0.1 will not be published until the examples and tests of the Fortran DSSAT-CSM have
been migrated to cropsimpy and its results compared with the official ones.

## Validation

cropsimpy is checked against outputs of the Fortran DSSAT-CSM, stored in `tests/data`. A test
runs the same experiment in cropsimpy and compares every day and every variable with what
DSSAT printed. `tests/data/README.md` says where each file comes from and how the reference
outputs were produced.

Where DSSAT-CSM has a quirk, cropsimpy reproduces it. For example, DSSAT rounds the cultivar
coefficients before it hands them to the wheat model, and cropsimpy does the same.

DSSAT-CSM computes in single precision and cropsimpy in double. That is invisible at the
printed precision except, rarely, when a value sits on a rounding boundary: DSSAT rounds the
water content of each soil layer to six decimals every day, and now and then a layer rounds to
the other side. In the daily comparisons this shows in a few values of soil evaporation (0.456
mm in DSSAT, 0.455 mm in cropsimpy) and of the daily denitrification written to `N2O.OUT`.
The tests list each of those values by run, day and variable, and `tests/data/README.md`
explains them; tolerances are not widened to hide them. No end-of-season result is affected.

## Development

cropsimpy requires Python 3.11 or newer and has no required dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check
```

The website (the documentation, generated from the docstrings, and the Web IDE, in
`website/ide/`) is one Docker image. Its build runs every example of both, in the same Python the
browser uses, and fails if one fails. To build and serve it locally:

```bash
docker compose up -d --build docs   # http://127.0.0.1:8101
```

## Authors

Joaquín Peraza and Gonzalo Rizzo.

<!-- --8<-- [end:details] -->
## License

BSD 3-Clause; see [LICENSE](LICENSE). cropsimpy is derived from DSSAT-CSM, which is also
distributed under the BSD 3-Clause License; see [NOTICE](NOTICE).

cropsimpy is an independent project. It is not affiliated with or endorsed by the DSSAT
Foundation.
