<!-- --8<-- [start:intro] -->
# cropsimpy

A Python implementation of the DSSAT Cropping System Model (DSSAT-CSM).

cropsimpy is a **port, not a wrapper**. It translates
[DSSAT-CSM](https://github.com/DSSAT/dssat-csm-os) into Python and never calls the DSSAT
executable, so it needs neither a DSSAT installation nor a Fortran compiler.

> **About the name.** DSSAT-CSM contains crop modules called CROPSIM (`CSCER`, `CSCRP`,
> `CSCAS`). cropsimpy is not a port of those modules alone: it targets the whole of DSSAT-CSM.

<!-- --8<-- [end:intro] -->
<!-- --8<-- [start:status] -->
## Installation

Install [the latest release of cropsimpy from PyPI](https://pypi.org/project/cropsimpy/) with Python 3.11 or newer.

```bash
python -m pip install cropsimpy
```

## Status

**Early development.** The package supports wheat, barley, maize, sweet corn, sorghum, rice, potato and the crops of CROPGRO:
soybean, canola and 25 more (peanut, dry bean, chickpea, lentil, sunflower, cotton, tomato...).

CROPGRO runs all [189 soybean treatments](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#soybean-seasons),
[14 canola treatments](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#canola-seasons) and
[721 treatments of 25 other crops](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#the-other-cropgro-crops-crgro-teststest_crgro_cropspy) from the original DSSAT inputs.

- Reading DSSAT's files into Python objects: experiments (FileX), weather (`.WTH`), climate
  (`.CLI`), soils (`.SOL`), genotypes (`.CUL`, `.ECO`, `.SPE`) and daily outputs (`PlantGro.OUT`
  and the like); writing experiment files that DSSAT-CSM reads and simulates as the originals
  (`Experiment.to_filex()`).
- **CROPSIM wheat and barley** (DSSAT module `CSCRP`) as an explicit alternative to
  CERES. Use `model="CSCRP048"` and the matching `WHCRP048` or `BACRP048` files.
  The 41 distributed treatments are checked against daily crop and soil tables,
  seasonal summaries, the full `OVERVIEW.OUT`, soil balances, greenhouse gas emissions
  and all eight CSV files produced by those experiments. Any disease option
  (`DISES`) but `N` stops the stock model before the first crop day, in
  `CSDISEASE.for` or, if it is blank, in `CRP_SeasInit.for`. With 20 soil layers, the reference
  can stop when root N concentration exceeds its maximum and CROPSIM reads
  layer 21. Python reports both errors at the same point as DSSAT.
- **Sorghum** (`SGCER`) simulates growth, water, nitrogen, phosphorus and pest damage.
  The IDE compares the timing of two urea applications at Patancheru.
- **Rice** (`RICER`) includes direct seeding, transplanting, floodwater and nitrogen uptake.
  Pass the cultivar and species without an ecotype. The IDE compares six rates of nitrogen.
- **Sweet corn** (`SWCER`) has the phenology, roots, nitrogen uptake and pest damage of CERES-Maize,
  its own growth routine, and the fresh weight and marketable ears of `FreshWt.OUT`. The 14
  distributed treatments are checked file by file. As in DSSAT-CSM, a run that asks for plant
  phosphorus or potassium stops, and so does a crop that never emerges, by a division by zero.
  DSSAT-CSM has no pest file for this model: put a `SWCER048.PST` beside the experiment.
  The Web IDE does not offer this crop yet.
- **Potato** (`PTSUB`, the SUBSTOR-Potato model) simulates growth, water and nitrogen. The 55
  distributed treatments, in ten experiments, agree with DSSAT-CSM at the printed precision.
  The model reports no maturity date: the season ends with the harvest of the experiment (on a
  date, on days after planting or at a growth stage). With `HARVS = M` it runs to the end of
  the simulation.
  As in DSSAT-CSM, a run that asks for plant phosphorus or potassium, automatic planting
  (`PLANT = A`) or automatic harvest (`HARVS = A`) stops; forced planting (`PLANT = F`) works.
  The model is not linked to the pest module, so `DISES` changes nothing in the plant. The IDE
  plots the tubers of irrigated potato in Washington with the field measurements.
- **Wheat, barley and maize** (the CERES models, DSSAT modules `CSCER`, `MZCER` and `MZIXM`), with the
  soil water balance and the nitrogen balance:
  - water: runoff, infiltration, drainage, soil evaporation, transpiration, root water uptake,
    reported irrigation, surface mulch and soil temperature;
  - nitrogen: soil nitrate and ammonium, mineralization and immobilization of organic matter,
    nitrification, denitrification, leaching, reported fertilizer applications, uptake by the
    crop and the nitrogen of the plant;
  - soil organic matter: the CERES model (`MESOM = G`, the default) or CENTURY (`MESOM = P`,
    `cropsimpy.soil.century`), with its surface and soil litter (metabolic and structural, with
    lignin), its microbial, intermediate and passive pools, the history of the field, residues
    and tillage, its daily files (`SOMLITC.OUT`, `SOMLITN.OUT`, `SOMLIT1.OUT`) and balances;
  - flooded fields: bunds, puddling and percolation, flood irrigation to a depth and constant
    flood depths, the flood water balance with its runoff over the bunds, the nitrogen of the
    flood water (fertilizer into it, its algae, ammonia losses, N lost over the bunds, and the
    nitrogen switches `NSWIT` 7 and 10);
  - greenhouse gases: N2O and NO, and the methane of flooded and wet soils (the steady-state
    model of Arah), with the daily report of DSSAT (`GHG.OUT`, `Methane.OUT`);
  - soil temperature and denitrification methods: DSSAT's soil temperature (`METMP = D`, the
    default) and EPIC's (`METMP = E`), and the denitrification and N2O of CERES (`MEGHG = 0`)
    or of DayCent (`MEGHG = 1`).
- Management: planting on a date or automatic (by soil water and temperature, or forced),
  irrigation on dates, on days after planting or automatic (by soil water or by
  evapotranspiration, by growth stage, with limits of water and frequency), water table
  management, every fertilizer material and application method (slow release, urease and
  nitrification inhibitors), residue and organic fertilizer applications, tillage, harvest at
  maturity, on a date, on days after planting, at a growth stage or automatic, chemical
  applications (which DSSAT-CSM only reads) and fallow; the report of the management events
  (`MgmtEvent.OUT`).
- Environment and soil: environmental modifications of the weather, the CO2 concentration from
  the table of measurements, the weather file or the default, ozone damage of maize, the
  methods of potential evapotranspiration, water tables, tile drains, soil analyses, plastic
  mulch, and weather files with missing or wrong records (DSSAT's weather that starts the
  season, and the end of the season on a day without weather).
- Generated weather: the WGEN generator with the parameters of a climate file (`WTHER = W`) or
  with those that SIMMETEO derives from its monthly means (`S`), value by value as DSSAT-CSM
  generates it, also over the seasons of a seasonal run; and weather files generated
  beforehand (`.WTG`, `G`).
- Every output file that DSSAT-CSM writes for these modules, value by value: besides the daily
  files of the crop, the soil, the weather and the management, the balances of the soil water,
  nitrogen and carbon (`SoilWatBal.OUT`, `SWBalSum.OUT`, `SoilNiBal.OUT`, `SoilNoBal.OUT`,
  `SoilCBal.OUT`, `SoilCBalSum.OUT`), the daily soil organic matter and soil properties
  (`SoilOrg.OUT`, `SoilDyn.OUT`, `SoilWater.OUT`), the secondary files of the wheat and barley
  model (`PlantGr2.OUT`, `PlantGrf.OUT`, `Plantsum.OUT`, `Plantres.OUT`, `Plantrem.OUT`,
  `Leaves.OUT`, `Measured.OUT`), the report of the run (`OVERVIEW.OUT`: the crop at its
  development stages, simulated against measured values, environment and stress of each phase,
  resource productivity), `Evaluate.OUT`, `EnvSum.OUT`, `OUTPUT.LST`, `Summary.OUT` with the site
  and identifiers of each run (`Summary.site`), and the warnings and notes of `WARNING.OUT` and
  `INFO.OUT` as structured messages. The daily records are the lines DSSAT writes: every
  `FROPT` days of the output switches, with the means of the interval where DSSAT prints means
  (`cropsimpy.core.outputs.OutputDays`). The comma-separated files of the output format
  `FMOPT = C` (`plantgro.csv`, `et.csv`, `summary.csv`, `somlitc.csv`...) are written as DSSAT
  writes them (`cropsimpy.io.csvout.write_csv`); potato has its own `PlantGro.csv` and
  `PlantN.csv`, with a line every day and a header every season (on Windows `PlantGro.csv` and the
  `plantgro.csv` of the other crops are one file). The measured values come from the
  experiment's FileA and FileT (`observed`, `observed_daily`). The output switches of the
  experiment file say which files DSSAT writes (`cropsimpy.core.outputs.dssat_outputs`); a
  simulation produces the files it is asked for (`outputs=`), by default every file but the
  detailed daily ones.
- Run control as DSSAT-CSM does it: seasonal runs (a treatment over the years of its simulation
  controls, `simulate_seasons`), crop rotations (`simulate_sequence`: each run goes on with the
  soil water, nitrogen, organic matter, residues, mulch, soil temperature and soil properties
  that the run before left, and the rotation repeats over its years and replications), and
  several treatments in one session (`simulate_treatments`), and yield forecasts
  (`simulate_forecast`: the weather of the season up to the forecast date, then that of each
  year of the ensemble), with what DSSAT's modules keep from one run to the next. DSSAT's
  seasonal, sequence and forecast examples with wheat, maize and fallow run unmodified
  (`UFGA8201.SNX`, `DTCM0301.SNX`, `CAPE8404.SNX`, `CAPE8405.SNX`, `EBAF1101.SQX`,
  `CAPE2002.FCX`); `QUKY1101.SQX` to `QUKY1103.SQX` stop at their fallow, as they stop DSSAT
  itself (a fallow with the leaf photosynthesis takes the species file of the wheat before
  it). See `cropsimpy.core.session` for what each run mode of DSSAT does.
- The wheat and barley experiments distributed with DSSAT (41 treatments) run unmodified, and
  so do all **76 maize treatments**. For each maize treatment, 83 numerical fields in
  `Summary.OUT` agree with DSSAT-CSM v4.8.6.4 at the printed precision used by the tests.
  This includes the nine Ghana nitrogen × phosphorus treatments and 14 Iowa treatments
  with pest, disease or hail damage. Maize reads the daily damage from FileT (`.MZT`).
  With pests DSSAT-CSM stops on day 301 of a maize simulation (an array of the pest module
  overflows): cropsimpy raises the same error on that day.
  Both undamaged controls reproduce the daily root N concentration (`RN%D`) of
  IUAF9901 treatment 4 at the printed precision.
- **IXIM maize** models the growth and senescence of individual leaves, hourly radiation
  absorption and photosynthesis, kernel set and respiration. Pass `model="MZIXM"` to
  `simulate` or `Session.run` with the three MZIXM048 genotype files. The IDE provides
  [the corrected ecotype file](tests/data/inputs/mzixm_corrected/MZIXM048.ECO).
  DSSAT 4.8.6.4 reads columns 86–90 twice. The integer field `   15` gives an ear
  partition of 0.15 and 15 cold days. The original decimal fails the integer read
  in both implementations. The 67 treatments supported by DSSAT run in their original
  order, with plant and soil outputs compared daily. The nine phosphorus treatments
  at Wa, Ghana, are incompatible with IXIM in this DSSAT release.
- **Phosphorus in maize** couples root uptake, plant demand and partitioning, fertilizer,
  mineral pools, and the exchange with organic matter in CENTURY or Godwin. `PHOSP = H`
  reads Hedley fractions from the experiment's companion file. Daily results include
  `PlantP.OUT`, `SoilPi.OUT`, `SOMLITP.OUT` (CENTURY) and the balances of plant, mineral
  and organic P. The [validation notes](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#maize-phosphorus)
  describe the checks on daily fluxes and balance residuals at the printed precision.

- **Soybean** (`CRGRO`) uses hourly leaf (`PHOTO=L`) or daily canopy (`PHOTO=C`)
  photosynthesis, phenology, root
  growth, nodulation, nitrogen uptake and fixation, vegetative and reproductive growth,
  senescence and harvest. Six treatments use pest damage observations from FileT.
  Soybean also supports plant and soil P in single-season runs. Four [additional
  phosphorus tests](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#soybean-phosphorus)
  use synthetic soil analyses separately from the original 189 treatments.
  All 189 treatments in 36 experiments agree with DSSAT at printed precision for
  biomass, yield and the three daily plant reports. The [coupled validation](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#coupled-results)
  compares 7,943,655 fields. [Daily checks](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#daily-root-and-fixation-processes)
  require the same REAL values for root depth, root growth and daily and cumulative N
  fixation on all 23,073 integration days.
- **Canola** (`CN`, `CRGRO`) uses long-day development and disables symbiotic nitrogen
  fixation as DSSAT does. All 14 treatments in five experiments agree at printed precision
  in `Summary.OUT`, `PlantGro.OUT`, `PlantN.OUT` and `PlantC.OUT`. The [canola tests](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#canola-seasons)
  cover 706,517 fields and the printed overview, including 210 stage records.
- **Pests and diseases** (`DISES = Y`): DSSAT's generic pest module (`cropsimpy.crops.pest`),
  in CROPGRO, CERES-Maize and CERES-Sorghum. The levels of the pests are the columns of the experiment's
  FileT, and what each pest damages comes from the pest coefficient file of the crop model
  (`SBGRO048.PST`, `PNGRO048.PST`, `MZCER048.PST`, `MZIXM048.PST`...: cropsimpy ships the file of every
  CROPGRO crop for which DSSAT-CSM has one). The model looks beside FileX first, then beside
  FileT, then in the package. All four
  damage types (absolute and percentage daily rates, observed cumulative damage, and rates
  with preference and competition) act on every coupling point of DSSAT: leaf area and mass,
  diseased leaf area, stem, root mass and length, the seeds and shells of each cohort by size
  class, nodes, whole plants, assimilate and mowing. Tests compare daily `Pest.OUT` and
  nutrient balances, including phosphorus in maize and peanut. The
  [pest runs](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#pests-and-diseases-pest_soybean-pest_maize-teststest_pest_variantspy)
  cover individual pests and up to six attacking together. The 14 trials with simultaneous
  observations match DSSAT-CSM in all 223,776 fields at the printed precision. Other tests
  cover automatic planting, seasonal runs, sequences and phosphorus. Where DSSAT-CSM itself stops (damage to the shell mass of a
  cohort without shells, a pest with too many coupling points), cropsimpy raises the error
  on the same day. The example experiments of DSSAT-CSM with pests run unmodified: besides
  those of soybean and maize, eight of peanut (defoliation and diseased leaf area, two of them
  with phosphorus) and seven of brachiaria (mowing), 80 treatments whose `Pest.OUT` agrees
  too. DSSAT-CSM has no pest file for canola and some other CROPGRO crops (sunflower, cabbage,
  flax...) and stops when their pests are asked for, and so
  does cropsimpy. CERES-Wheat and Barley take the option and, as in DSSAT-CSM, simulate no
  damage; a fallow reads the FileT and nothing else.

- **The other CROPGRO crops**: amaranth, carinata, bambara groundnut, dry bean,
  brachiaria, cabbage, chickpea, chia, cotton, cowpea, faba bean, flax, green bean, guar,
  hemp, lentil, peanut, pigeon pea, bell pepper, quinoa, safflower, strawberry, sunflower,
  tomato and velvet bean. Each uses the species, ecotype and cultivar files of DSSAT.
  All 721 treatments in 124 example experiments agree with DSSAT-CSM across 53,648,924
  fields at the printed precision. The overview, messages, management events and balances
  also agree. These comparisons cover the fresh weight of
  tomato, bell pepper, strawberry and green bean with its multiple harvests (`FreshWt.OUT`),
  the lint of cotton, crops that start at emergence or as transplants, pod detachment and
  the phosphorus of peanut, the comma-separated crop files (`plantgro.csv`, `plantn.csv`,
  `plantc.csv` and `etphot.csv` with `FMOPT = C`), ozone damage (`DISES = O`) with the
  leaf and the canopy photosynthesis, and soybean pests with phosphorus ([validation notes](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#the-other-cropgro-crops-crgro-teststest_crgro_cropspy)).
  Seven brachiaria experiments and eight peanut experiments exercise mowing, defoliation
  and disease, with 27,934 daily records compared in `Pest.OUT`.

The crop model of a run is chosen as DSSAT-CSM chooses it: the model that the simulation
controls of the experiment name (`SMODEL`), then the one that the caller asks for (the `model`
argument of `simulate` and of the session functions, which is the model on DSSAT's command
line), then the default model of the crop. A model that does not simulate the crop (`SMODEL =
MZCER` for wheat) is discarded with DSSAT's warning `MODELN` and the next choice runs; a model
that DSSAT-CSM would run and cropsimpy has not ported is `NotImplementedError`, never another
model. In a session, the genotype of each run is looked up by crop and model
(`("WH", "WHAPS")`), then by crop.

For APSIM-NWheat select `model="WHAPS"` and load `WHAPS048.CUL`, `.ECO` and `.SPE`.
The Kansas, Rothamsted and Swift Current experiments are checked in three configurations
against DSSAT-CSM 4.8.6.4. The default wheat model stays CERES. Six additional treatments in each of five Kansas
variants cover pests, ozone, frost, snow and five-day reports.

The FORAGE model (bahia, alfalfa and
the brachiaria experiments that name it), the phosphorus of crops that DSSAT-CSM has not
linked, potassium and the hourly energy balance (`EVAPO = Z`) are still unsupported. A pest
file that DSSAT-CSM distributes for a model cropsimpy has not ported raises
`NotImplementedError` naming it.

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
`soil_temperature` (`SoilTemp.OUT`), `mulch` (`Mulch.OUT`), `n2o` (`N2O.OUT`), `ghg`
(`GHG.OUT`), `methane` (`Methane.OUT`), `flood` (`FloodW.OUT`), `flood_n` (`FloodN.OUT`),
`weather` (`Weather.OUT`) and `management` (`MgmtOps.OUT`, the management operations);
`management_events` holds the events of `MgmtEvent.OUT`. The end-of-season files are
dictionaries (`summary`, `n_balance`, `water_balance_summary`, `carbon_balance_summary`,
`env_summary`, `evaluate`, `plant_sum`...), `overview` is the text of `OVERVIEW.OUT` and
`messages` holds the warnings and notes. `cropsimpy.core.outputs.OUTPUT_FILES` maps every file
to its field; the detailed daily files (`PlantGr2.OUT`, `SoilOrg.OUT`, `SoilDyn.OUT`...) are
produced when they are asked for: `simulate(..., outputs={"PlantGro.OUT", "SoilOrg.OUT"})`.

Several seasons or runs give a list of results, one per season:

```python
from cropsimpy.core.session import simulate_seasons, simulate_sequence, simulate_treatments

experiment.simulation_control(1).general.nyers = 6  # six seasons, with the weather of six years
seasons = simulate_seasons(experiment, 1, weather=..., soil=..., cultivar=..., ...)
runs = simulate_treatments(experiment, weather=..., soil=..., genotypes={"WH": (cul, eco, spe)})
rotation = simulate_sequence(Experiment.from_filex("EBAF1101.SQX"), 1, climate=..., soil=...,
                             genotypes={"MZ": (cul, eco, spe)})
```

## Desktop and web IDE

The [IDE guide and downloads](https://cropsimpy.agronomia.uy/web-ide/) offer native
CPython apps for macOS on Apple silicon, Windows x64 and Ubuntu or Debian amd64.
Each preview includes Python 3.13 and the scientific packages. Use workspace ZIPs to
move projects between desktop and the browser. Large batches can take several minutes
in the Web IDE. Google Drive sharing is available in the browser.


Both the documentation and the Web IDE run the real package in the browser with Pyodide
(Python compiled to WebAssembly). No installation is needed.

- **The documentation**, https://cropsimpy.agronomia.uy: the examples in the API reference
  have a Run button. Edit the code (a dose, a date, a factor) and run it again; plots made with
  matplotlib appear under the example.
- **The Web IDE**, https://cropsimpy.agronomia.uy/ide/: an editor (Monaco, VS Code's editor)
  with a workspace kept in the browser. **Share** optionally saves a ZIP to Google Drive
  that anyone with the link can read. Write Python files, upload your own `.WTH`, `.SOL`,
  `.CUL` or CSV files, run, and see the console, the plots and the tables. numpy, pandas,
  matplotlib and scipy can be imported. Its home page has examples for wheat,
  barley, maize, soybean, canola and potato. The [soybean examples](https://cropsimpy.agronomia.uy/web-ide/#examples) show growth against
  field observations and nitrogen fixation against soil uptake. The canola example compares
  four nitrogen rates in Ontario.

<!-- --8<-- [start:details] -->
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
| `.CLI`                   | `Climate`                        | yes  | yes  | `to_cli()`   |
| FileX (`.WHX`, `.BAX`..) | `Experiment`                     | yes  | yes  | `to_filex()` |
| `.CUL`, `.ECO`, `.SPE`   | `Cultivar`, `Ecotype`, `Species` | yes  | yes  | not yet      |
| Daily `.OUT` files       | `OutputTable`                    | yes  | yes  | no           |
| FileA, FileT (observed)  | list of dictionaries             | yes  | no   | no           |

The `.SPE` reader handles the layouts of the CROPSIM family of models (`CSCER`, `CSCRP`),
CERES-Maize, CERES-Sweetcorn, IXIM, CERES-Sorghum, CERES-Rice, SUBSTOR-Potato, APSIM-NWheat and CROPGRO. It reads the files of
CERES-Maize and CERES-Sweetcorn as the model does: each coefficient from the place of its line in a section and
from fixed columns, whatever the name of the line says; the cultivar and ecotype files of
both are read by the columns of each cell too. The `.CUL` and `.ECO` readers take the
cells of CROPGRO, IXIM, CERES-Sorghum, CERES-Rice, SUBSTOR-Potato and NWheat by column position, as DSSAT-CSM
does. Optional cells may be blank. The Cultivar Editor of the IDE opens and saves these tables
with the same code (`cropsimpy.io.genotype_table`).

## Package layout

Each package corresponds to a part of DSSAT-CSM:

| Package                | DSSAT-CSM counterpart                                                |
| ---------------------- | -------------------------------------------------------------------- |
| `cropsimpy.core`       | CSM main program and run modes, `LAND` unit, phase control (`DYNAMIC`), `CONTROL`, `WARNING` and `INFO`, `OPHEAD` |
| `cropsimpy.weather`    | `WEATHR`, with the weather generators (`WGEN`, SIMMETEO)             |
| `cropsimpy.soil`       | `SOIL`, with the CERES and the CENTURY organic matter (`cropsimpy.soil.century`) |
| `cropsimpy.spam`       | `SPAM`: evapotranspiration, root water uptake, soil temperature      |
| `cropsimpy.crops`      | Crop models: CERES, CROPGRO, CROPSIM, SUBSTOR; the routines that the CERES models share (`cropsimpy.crops.ceres`); DSSAT's table of models and crops (`cropsimpy.crops.codes`) |
| `cropsimpy.management` | `MGMT`                                                               |
| `cropsimpy.io`         | File formats: FileX, `.WTH`, `.CLI`, `.SOL`, `.CUL`, `.ECO`, `.SPE`, outputs |

## Roadmap

The coupled CERES tests run each treatment separately and in batches.

| Crop    | DSSAT-CSM model           | State                                         |
| ------- | ------------------------- | --------------------------------------------- |
| Wheat   | APSIM-NWheat (`WHAPS`)    | 84 baseline runs and 30 Kansas variants       |
| Wheat   | CROPSIM (`CSCRP`)         | 28 distributed treatments, daily and summary |
| Barley  | CROPSIM (`CSCRP`)         | 13 distributed treatments, daily and summary |
| Wheat   | CERES-Wheat (`CSCER`)     | Validated: potential, water and nitrogen      |
| Barley  | CERES-Barley (`CSCER`)    | Validated: potential, water and nitrogen      |
| Maize   | CERES-Maize (`MZCER`)     | Validated: potential, water and nitrogen      |
| Sorghum | CERES-Sorghum (`SGCER`) | 22 treatments, 69 seasonal runs and 281 option runs |
| Rice | CERES-Rice (`RICER`) | 69 treatments and 1,560 seasonal runs |
| Maize   | CERES-IXIM (`MZIXM`)      | Corrected ECO, 67 runs and 11 variants       |
| Sweet corn | CERES-Sweetcorn (`SWCER`) | 14 distributed treatments, every output file |
| Potato  | SUBSTOR-Potato (`PTSUB`)  | 55 distributed treatments: growth, water and nitrogen |
| Soybean | CROPGRO-Soybean (`CRGRO`) | Coupled validation on 189 treatments         |
| Canola  | CROPGRO-Canola (`CRGRO`)  | Coupled validation on 14 treatments          |

For soybean, pass the experiment, treatment, soil, weather, cultivar, ecotype and species
to `simulate`. The [season tests](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/test_crgro_seasons.py) provide a runnable example.
The [validation guide](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#soybean-seasons) separates coupled runs from
the independent PHENOL replay.

## Validation

cropsimpy is checked against outputs of the Fortran DSSAT-CSM, stored in `tests/data`. A test
runs the same experiment in cropsimpy and compares every day and every variable with what
DSSAT printed. `tests/data/README.md` says where each file comes from and how the reference
outputs were produced.

Where DSSAT-CSM has a quirk, cropsimpy reproduces it. For example, DSSAT rounds the cultivar
coefficients before it hands them to the wheat model, and cropsimpy does the same.

For soybean and canola, the coupled model reproduces DSSAT REAL operations along the
path from weather, light and soil through root uptake and reproductive growth. The
[validation guide](https://github.com/joaquinperaza/cropsimpy/blob/main/tests/data/README.md#daily-root-and-fixation-processes)
explains how to compare each reserve and flower and pod cohort, including on days
between printed reports. These checks cover 189 soybean and 14 canola treatments.

For maize, wheat and barley, CERES and the shared soil, weather and water
routines now use REAL at the DSSAT assignment boundaries. The validation
set covers 76 maize, 28 wheat and 13 barley treatments. The checks include
daily plant and profile values, seasonal totals, and the residuals of the
water, carbon, nitrogen and phosphorus balances wherever DSSAT writes them.

Across these 320 treatments, both wheels match the checked DSSAT-CSM 4.8.6.4
outputs within the resolution of each printed field. The same comparison
covers 72 La Estanzuela rotations (3,744 seasons), including transfers of
soil water, nutrients and crop residues between seasons. Separate tests cover
flooded fields and methane. Printed agreement alone cannot establish bitwise
identity of every internal state.

## Development

cropsimpy requires Python 3.11 or newer and has no required dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check
```

### Optional numerical extension

Platform wheels include a CPython extension for REAL arithmetic, interpolation,
exponentials, powers, gas diffusivity and CENTURY nutrient transfers. The
portable wheel evaluates the same operations in Python. Both use the same
model inputs and retain the intermediate rounding steps. Check the installed wheel with
`from cropsimpy.core.acceleration import ENABLED`. For a controlled comparison set
`CROPSIMPY_DISABLE_NATIVE=1` before starting Python. A missing extension is supported.
A broken binary in a platform wheel raises an import error.

The extension holds no crop equations. Phenology, photosynthesis, partitioning and every other
process of the plant are written in Python only, so changing one never requires C. Besides
arithmetic, the extension repeats two soil formulas that also exist in Python: the nutrient
flow between CENTURY pools (`eflow_c` in `cropsimpy/soil/century/decomposition.py`) and the gas
diffusivity of DayCent (`cropsimpy/soil/ghg.py`). With the extension loaded the model runs the
compiled copy of those two, so an edit to their Python version has no effect: set
`CROPSIMPY_DISABLE_NATIVE=1`, or install the portable wheel, when you change them.

Build both wheels from the repository root with a C11 compiler and Python headers
available for the second command. Test installed wheels from outside the source tree.

```bash
python -m build --wheel
CROPSIMPY_BUILD_NATIVE=1 python -m build --wheel
```

Build the browser wheel and its portable fallback with the same interpreter and
Emscripten versions as the IDE.

```bash
docker build -f website/Dockerfile --target web-wheels --output type=local,dest=dist .
```

Cross builds pass the path to the compiled `_cast` module as `CROPSIMPY_NATIVE_FILE`
and its full interpreter, ABI and platform tag as `CROPSIMPY_NATIVE_TAG`. Keep fast
math and fused multiply-add disabled to preserve individual REAL assignments.

<!-- --8<-- [end:details] -->
GitHub Pages hosts the documentation and Web IDE as a static site. The Pages workflow
builds the documentation from docstrings and runs the examples with the same Python
runtime as the browser. For an optional local preview, use the development container.

```bash
docker compose up -d --build docs   # http://127.0.0.1:8101
```

### Google Drive sharing

The GitHub Pages site talks directly to Google. Enable the Drive API and register
`https://cropsimpy.agronomia.uy` as a JavaScript origin for the web client in
`website/ide/drive-config.js`. The browser requests only the `drive.file` scope.
Keep the OAuth client secret out of the project.

The Pages workflow reads the Actions secret `CROPSIMPY_DRIVE_API_KEY` and writes
`ide/drive-key.json` into the published site. This browser key is public at runtime.
Restrict it to the Drive API and the HTTP referrer `https://cropsimpy.agronomia.uy/*`.
For local development, use a separate restricted test key in the ignored file
`website/ide/drive-key.json` with the format `{"GOOGLE_API_KEY":"your-browser-key"}`.

Run `node --test website/test_workspace_zip.mjs` to check ZIP import. With Playwright
and Chromium installed, run `node website/test_drive_browser.mjs path/to/_runtime`
against the built site's runtime. This uses simulated Google responses and real
Monaco and Pyodide sessions.

<!-- --8<-- [start:authors] -->
## Authors

Joaquín Peraza and Gonzalo Rizzo.

<!-- --8<-- [end:authors] -->
## License

BSD 3-Clause; see [LICENSE](https://github.com/joaquinperaza/cropsimpy/blob/main/LICENSE). cropsimpy is derived from DSSAT-CSM, which is also
distributed under the BSD 3-Clause License; see [NOTICE](https://github.com/joaquinperaza/cropsimpy/blob/main/NOTICE).

cropsimpy is an independent project. It is not affiliated with or endorsed by the DSSAT
Foundation.
