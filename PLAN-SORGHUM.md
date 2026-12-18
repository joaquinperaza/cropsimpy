# Plan: port sorghum (CERES-Sorghum, model `SGCER`)

> **This is a working plan. It will be deleted before the branch is merged.** What remains
> true after the port goes into the docstrings, `README.md` and `tests/data/README.md`.

Branch `claude/sorgo-sgcer`, cut from `main` at `5d712c7` (after PR 13, the generic pest
module). Reference: DSSAT-CSM v4.8.6.4 (`~/development/dssat-csm-os`) and dssat-csm-data
v4.8.6.0 (`~/development/dssat-csm-data`). "Verified" below means observed on 2026-12-18 in a
run of the `dssat-csm-ref:4.8.6.4` image; the rest comes from reading the Fortran.

## 1. Goal and definition of done

Nothing of DSSAT is out of scope. `NotImplementedError` is an interim state that this plan
lists as pending, never a decision. Sorghum is finished only when:

- every routine of `Plant/CERES-Sorghum/` is translated, with every branch, including the
  optional photoperiod method (`PBASE`, `PSAT`);
- the 22 treatments of the three sorghum experiments and the 69 seasons of the seasonal
  example match DSSAT-CSM every day and in every column, at the precision DSSAT prints, with
  no loosened tolerance;
- every option run of section 8 matches in the same way: potential, water, nitrogen,
  phosphorus, pests, management, ends of the season, sessions, seasons, sequences, forecasts;
- every file that DSSAT writes for `SGCER` is produced, as text and as CSV, with its messages;
- both engines (portable and compiled) give the same results;
- the SDK, the command line, the Web IDE, the desktop IDE and Cropy know the crop.

## 2. How DSSAT simulates sorghum

### 2.1 One model

`SGCER` is the only model. The places that could route sorghum elsewhere were checked:

| Place | Finding |
| --- | --- |
| `Data/SIMULATION.CDE` | One line for crop `SG`: `SGCER SG CERES-Sorghum` |
| `Plant/plant.for` | One branch, `CASE('SGCER')`, which calls `SG_CERES` |
| `DSSATPRO` (`MSG`) | Default model `dscsm048 SGCER048` |
| `Data/Genotype/`, `Data/Pest/` | Only `SGCER048.CUL`, `.ECO`, `.SPE` and `.PST` |
| `Plant/CROPSIM/CRP_Growth.for:210` | CSCRP has a C4 leaf resistance for `SG`, but DSSAT refuses `CSCRP` for sorghum (verified), so the line is never reached |
| CROPGRO, FORAGE (`PRFRM`) | No sorghum species, cultivar or crop code. The forage grasses are other crops |

### 2.2 Model selection

`IPSIM` tries the external control file, then `SMODEL` of FileX, then the command line, then
`DSSATPRO`. Verified:

- `ITSA1415.SGX` names `SGCER` in its eight simulation control levels. `ITHY8001.SGX`,
  `CSKU8201.SGX` and `ITHY7501.SNX` leave `SMODEL` blank and run with `SGCER`, with or without
  the model on the command line.
- A model that does not simulate sorghum (`SMODEL = MZCER`, or `CSCRP048` on the command line)
  does not stop the run. DSSAT writes the warning `MODELN`, "Invalid model specified. Crop: SG;
  Model: MZCER048. Use default model from DSSATPRO.", and runs `SGCER`.

Use the crop/model compatibility list from DSSAT. An incompatible sorghum model triggers
`MODELN` and selects `SGCER`. Keep a valid unported model such as maize `MZIXM` explicit.

### 2.3 Calling sequence

`PLANT` calls `SG_CERES` in `RUNINIT`, `SEASINIT`, `OUTPUT` and `SEASEND` always, and in `RATE`
and `INTEGR` only from the planting day on. As in CERES-Maize, the crop grows in `INTEGR`,
after the soil and SPAM have integrated the day. Inside `INTEGR` the order is `PEST`,
`SG_PHENOL` (which calls `SG_PHASEI`), `SG_GROSUB` (only if `ISTAGE < 6`) and `SG_ROOTGR` (only
with the water balance). `SG_GROSUB` calls `SG_NFACT`, `SG_NUPTAK` and `P_Ceres`.

On most days `P_Ceres` receives masses from the preceding OUTPUT. At emergence,
`SG_GROSUB` recomputes `WTLF`, `STMWTO` and `RTWTO` before `P_Ceres(EMERG)`. With P active,
also trace `P_Ceres(INTEGR)` later that day.

`PLANT` sets `KTRANS = KSEVAP = KEP` in `SEASINIT`, with `KEP = KCAN/(1-0.07)*(1-0.25)`, and
`XHLAI = XLAI` in `INTEGR`. The crop leaves water uptake to SPAM.

## 3. Routine inventory

5,350 Fortran lines. Reuse: call the existing Python. Adapt: move or parameterize existing
Python, with the maize results unchanged. New: translate.

| Fortran | Lines | Verdict | Python target | Notes |
| --- | ---: | --- | --- | --- |
| `SG_CERES.for` | 1854 | New | `crops/sgcer/model.py`, `init.py` | About 270 lines of it are an old input section, commented out. Reads CUL, ECO and SPE; computes the output variables in `OUTPUT` |
| `SG_PHENOL.for` | 786 | New, one part shared | `crops/sgcer/phenol.py` | The daily thermal time (crown temperature, snow, soil temperature up to 10 leaves, hourly loop) is that of `MZ_PHENOL` with `CTYPE = 1`. Stages, photoperiod, anthesis and P fractions are its own |
| `SG_PHASEI.for` | 377 | New | `crops/sgcer/phasei.py` | Maize has no equivalent file: its phases start inside `MZ_PHENOL` and `MZ_GROSUB` |
| `SG_GROSUB.for` | 1174 | New | `crops/sgcer/grosub.py` | Tillering, leaf area from `PLAM` and `G1`, panicle growth, its own partitioning. The water stress, saturation and temperature blocks resemble maize's, with other constants: translate them, do not share them |
| `SG_NFACT.for` | 112 | New | `crops/sgcer/nitrogen.py` | Computes `TCNP`, `TMNC` and `RCNP` from `XSTAGE`, and has an exponential stress in stages 3 and 4. `MZ_NFACTO` differs |
| `SG_NUPTAK.for` | 345 | Adapt | `crops/mzcer/nitrogen.py`, `nuptak` | Same statements as `MZ_NUPTAK` but one: the N lost with the roots is divided by `PLTPOP*10.0` here and by `PLTPOP` in maize. Give `nuptak` that divisor as a parameter |
| `SG_ROOTGR.for` | 175 | New, short | `crops/sgcer/roots.py` | The loop is maize's, but it runs every day from planting without the `GRORT` test, does not truncate `RLV` to three decimals, guards `TRLDF > 0`, and does not start the roots (`SG_PHASEI` does) |
| `SG_OPHARV.for` | 527 | Adapt | `crops/sgcer/opharv.py` | 23 evaluation variables (maize has 22: `IDAT` is first), its own stage names, and the planting-to-harvest stresses up to `MDATE`. Reuse `reada_dates`, `OpStress`, `OpView` |
| `MZ_OPGROW.for`, `MZ_OPNIT.for` | shared | Adapt | `crops/ceres/output.py` | Sorghum calls the maize routines themselves. Move `Mzcer._opgrow` and `_opnit` to functions of the state |
| `HResCeres.for` | shared | Adapt | `crops/ceres/residues.py` | Move `Mzcer._hres_ceres` to a function |
| `SLigCeres.for` | shared | Adapt | `crops/ceres/lignin.py` | Now inside `mzcer/init.py`. `SGCER048.SPE` has no `*PLANT COMPOSITION`: DSSAT uses the defaults and writes the `SENLIG` note in `INFO.OUT`, once per crop and session (verified). cropsimpy writes no such note yet |
| `Generic-PlantP/*` (`P_Ceres`) | shared | Reuse | `crops/plantp.py`, `PCeres` | Reads `pltpop`, `rowspc`, masses, `vegfrac`, `seedfrac`, `stem2ear`, `cumleafsenes` from the state. Sorghum never sets the last two: they stay at 0 |
| `Generic-Pest/*` | shared | Adapt | `crops/mzcer/pest.py`, `MaizePest` | `"MZ"`, `"MZCER"` and the error text are fixed there. `crops/pest.py` already lists `SGCER` |
| `TABEX`, `CURV` | shared | Reuse | `crops/utils.py` | Use the `_real` versions |

New package `src/cropsimpy/crops/sgcer/`: `__init__.py`, `state.py`, `saved.py`, `init.py`,
`model.py`, `phenol.py`, `phasei.py`, `grosub.py`, `nitrogen.py`, `roots.py`, `opharv.py`,
`pest.py`. Every module names its Fortran sources. Translate literally, keep the Fortran names
and 1-based arrays, round with `single` at every operation as `mzcer` does, and add in loops.

### 3.1 Shared modules

| Module | State for sorghum |
| --- | --- |
| Soil water, temperature, tillage, tile drains, mulch, flood | Reuse as they are |
| Soil nitrogen, CENTURY, Godwin, gases | Reuse. `SG` residue (`RE204`) is in `RESCH048.SDA` |
| Soil phosphorus | Reuse. `SG` is in the crop list of `soil/century/phosphorus.py`, and `SGCER`/`SG` in `_P_MODELS`/`_P_CROPS` |
| SPAM | Reuse. `SG` is in the C4 list of `spam/trans.py` and in the canopy height list of `EVAPO = D` |
| Management, weather, forecasts, sequences | Reuse. FileX files of sorghum are read today (checked) |
| `io/csvout.py` | Already sends `SGCER` to the maize layouts, as `csvoutput.f90` does |

### 3.2 Places in cropsimpy that name the maize model

Counted at `5d712c7`. Decide each from the Fortran, not by adding `SGCER` everywhere.

- `crops/plant.py`: `DEFAULT_MODELS`, `MODEL_CROPS`, the model table and every
  `self.mzcer is not None` branch.
- `core/simulation.py`: pests (1107, 1849), run mode and crop (1201-1204), senesced P (1743), a
  crop that could not be planted (1865), biomass (1876), the CSV summary (1915), management
  events (1958) and `_CROP_NAMES` (2236).
- `core/reports.py`: 67, 267, 309, 358.
- `core/overview.py`: `CROPD` (48) and the genetic coefficients of the header (642).
- `core/precision.py`: 36. Without `SG` in that list the soil runs in double precision.

`SG_CERES` and `MZ_CERES` expose the same things to the driver: `state`, `pest`, `opstress`,
`opview`, `report`, `overview_day`, `output`, `summary`, `evaluation`. Add one property to
`Plant` that returns the CERES model of the run, whichever it is, and use it in those branches.
CERES-Millet and CERES-Rice can use it too.

## 4. Genotype files and planting details

### 4.1 Cultivar (`SGCER048.CUL`, 57 entries)

- `IPVAR` reads format 800, `(A6,1X,A16,7X,A6,21F6.0)`: 13 fields of six columns, `P1 P2 P2O
  P2R PANTH P3 P4 P5 PHINT G1 G2 PBASE PSAT`. A blank field is 0.
- **No cultivar of the file gives `PBASE` and `PSAT`.** DSSAT turns a value below 0.01 into
  -99, and passes both to the crop only if both are positive. With only one of them it uses
  the standard method (verified: the results do not change).
- A blank compulsory coefficient is read as 0 without a message. With `P3` blank DSSAT stops
  with a floating-point exception (verified). cropsimpy must raise an error there too.
- `Cultivar.from_cul` splits on blanks. It reads the 57 entries correctly today (checked),
  but a blank field in the middle would shift the rest, and it would take a lone `PSAT` for
  `PBASE`. Read `SGCER` rows by position, like format 800.
- **The crop receives rounded coefficients.** `optempy2k.for` writes format 1900: one decimal
  for `P1 P2O P2R PANTH P3 P5 PHINT G1 G2`, two for `P2` and `P4`, and two for `PBASE PSAT`
  (format 1901). RS610 goes in as `P2O` 12.29, `G1` 21.99, `G2` 5.954 and grows with 12.3, 22.0
  and 6.0; CSH-1 loses its `G1` of 0.031 (verified in `DSSAT48.INP`). `OVERVIEW.OUT` prints the
  values before rounding.
- The file has CRLF line ends, like `.ECO`.

### 4.2 Ecotype (`SGCER048.ECO`, 3 entries)

- Format `(A6,1X,A16,1X,10(1X,F5.0))`: `TBASE TOPT ROPT GDDE RUE KCAN STPC RTPC TILFC PLAM`.
  The header says `TILFC`; the variable is `TILFAC`. `Ecotype.from_eco` reads all three today.
- A blank field is 0. A `PLAM` of 0 or less stops DSSAT (error 37), also when it belongs to an
  entry before the one it looks for.
- A missing ecotype stops DSSAT (error 38, verified). `DFAULT` is not a fallback.

### 4.3 Species (`SGCER048.SPE`)

- Sections are found by name and lines read by position, as in maize. `Species.from_spe`
  reads every coefficient of the distributed file today (checked).
- `STPC` and `RTPC` under `*PARTITIONING` are not read by the model: those of the ecotype
  count. `DSGT` is read and never used.
- `FSLFP` is read only with phosphorus on.
- The phosphorus section has no `FracPUptake` row, so DSSAT reads the `ROOTRAD` row into it.
  The value is not used. Check that `ROOTRAD` comes from the first row that names it.
- There is no `*PLANT COMPOSITION` section (section 3, `SLigCeres`).

### 4.4 Planting details

Population is read with `F6.0`, row spacing and depth with `F5.2`, after `IPPLNT` and
`optempy2k` have rounded them as for maize. Reuse that part of `mzcer/init.py`.

## 5. DSSAT behaviour to reproduce

Reproduce these; do not fix them. Say so in a comment where the code does it.

**Verified in runs**

1. **Optional photoperiod can stall in stage 2.** The test is `CUMP2 < RATEIN` with
   `CUMP2 = 0`. In ITHY8001 treatment 1, PBASE/PSAT of 16/12.5 stalled. With 12/11,
   `RATEIN` allowed progression, anthesis was 1980230 and maturity was 1980272.
2. **N uptake and root growth go on after maturity.** `SG_GROSUB` is not called from stage 6
   on, so `UNO3`, `UNH4`, `TRNU` and `GRORT` keep their last values. With harvest 140 days after
   planting (maturity at 109) `NUPC` rises about 0.75 kg/ha a day and the soil loses that N,
   while `CNAD` stays fixed and the root length density of the second layer rises from 1.4 to 4.0.
   Maize sets them to zero.
3. **The population is read once per run, not per season.** Plants destroyed by pests stay
   dead in the next seasons of a seasonal run: with 50 % destroyed, `H#UM` is 2319, 5540 and 11000
   in three seasons, against 1269, 1494 and 1536 without damage.
4. **A crop harvested before maturity changes the next run of the session.** `ISTAGE` and
   `CUMDTT` are not reset. In the second run of a session harvested at 60 days, the four days
   before planting count in "End Lf Grth-Beg Grn Fil" of `OVERVIEW.OUT` (7 days instead of 3), and
   the roots deepen at the rate of an old crop from the first day, which changes every row of
   `PlantGro.OUT` and many of the soil files.
5. **`PlantP.OUT` starts a run with the last masses of the run before** (`RWAD`, `SHAD`,
   `GWAD`) until emergence.
6. **`OVERVIEW.OUT` and the stress table never show P stress.** `SG_OPHARV` has its own
   `Pstres1` and `Pstres2`, fixed at 1. `PlantGro.OUT` shows up to 0.575 in the same runs.
7. **There is no "Start Sim" stage** in `MgmtEvent.OUT`: `SG_PHENOL` sets `STGDOY` to -99
   after `SG_CERES` stores the start date. Maize prints it.
8. **Deep sowing kills the seed** when `50 + GDDE*SDEPTH` exceeds `DGET` (`CRST` 12, warning
   `SGPHEN`, a line in `OVERVIEW.OUT`). It is the only crop failure of the model. Cold or drought
   never end the crop, and a seed in dry soil waits until the weather ends.
9. `GSTD` is 6 from the end of grain filling and 7 from the day of maturity.
10. With pests, DSSAT stops on day 301 of a simulation (the array `PHTIM` of the pest module
    overflows), as with maize. The shared pest module already raises that error.

**From the code**

11. `SG_ROOTGR` adds to the root depth from the planting day, on top of the `0.15*DTT` of
    stage 9.
12. Stage 5 with no growth (`CARBO = 0`) ends the crop early, with the warning "Crop matured
    early due to extreme stress" (`SG_GRO`).
13. `TSS` (days a layer has been saturated) is never reset between runs. `SATFAC` reduces
    nothing: it is only printed, as `EWSD`.
14. Leaf senescence reduces the leaf area but not the leaf mass, and gives nothing to the soil
    surface. Only roots senesce into the soil.
15. `SG_PHASEI` moves the first panicle mass out of the stem without setting `Stem2Ear`, so
    `P_Ceres` does not move its P.
16. `BIOMAS` at emergence is the mass of one plant, not of a square metre.
17. Check canopy height outside the crop routine. With `EVAPO=D` the plant driver changes
    `CHTD` from 0.00 to 0.50 on day 174 in ITHY8001 treatment 1.

The reference executable stops on invalid floating-point operations. Where the Fortran
would divide by zero, cropsimpy must raise an error, not return a number.

Item 4 needs a `saved.py` like that of `cscer`: the list of `SAVE`d variables that no
initialization sets. Build it from the Fortran and check it with mode `A` against mode `C`.

## 6. Options and outputs

### 6.1 What the options do with `SGCER`

| Option | DSSAT-CSM | cropsimpy |
| --- | --- | --- |
| `WATER`, `NITRO` = N | Runs. `PlantN.OUT` is written with zeros | Milestones 2 to 4 |
| `PHOSP` = Y, H | Y runs; without soil P data DSSAT stops in `SPINIT` (both verified). H was not tried | Milestone 5 |
| `POTAS` = Y | Stops in `IPSIM`: "Potassium model has not been enabled for SGCER model." (verified) | The check exists; test it with `SG` |
| `DISES` = Y | Runs with `SGCER048.PST`, the 13 pests of maize (verified) | Milestone 5 |
| `PHOTO` = L | Changed to C with a warning (verified) | Exists; test it |
| `EVAPO` = Z | Stops: it needs `PHOTO = L`, which was changed to C (verified) | Test it |
| `EVAPO` = R F P S T D M H | Shared code. H stops for lack of the cassava parameters | Milestone 5 |
| `SYMBI` | Forced to N | Exists |
| `MESOM` G, P; `MESEV`, `METMP`, `MEGHG`, `INFIL`, `NSWIT` | Shared code | Milestone 5 |
| `PLANT` A, F; `IRRIG`, `FERTI`, `RESID`, `HARVS` in all modes | Shared code | Milestone 5 |
| `TILL`, `CHEM`, environment, CO2, flood, drains, water table | Shared code | Milestone 5 |
| `FMOPT` = C, `FROPT`, `VBOSE`, `FNAME` | `SGCER` uses the maize CSV routines (verified) | Milestone 6 |

The interactive sensitivity menus (`INVAR`, `SEVAR`) have no equivalent in cropsimpy for any
crop. The scripts and the Cultivar Editor take their place.

### 6.2 Files that `SGCER` writes (verified)

- Crop: `PlantGro.OUT` (all columns of `MZ_OPGROW`), `PlantN.OUT`, `PlantP.OUT`,
  `PlantPBal.OUT`, `Pest.OUT`.
- Run: `OVERVIEW.OUT`, `Summary.OUT`, `Evaluate.OUT` (`IDAP` first), `EnvSum.OUT`,
  `OUTPUT.LST`, `RunList.OUT`, `WARNING.OUT`, `INFO.OUT`, `MgmtEvent.OUT`, `MgmtOps.OUT`.
- Soil, weather and gases: those of any crop with the same options. `ITSA1415` writes 33 files.
- CSV: `plantgro.csv`, `plantn.csv`, `plantp.csv`, `evaluate.csv`, `summary.csv` and those of
  the soil.

The `OVERVIEW.OUT` header prints `P1 P2O P2R P5` (format 902) and `G1 G2 PHINT P3 P4` (1002),
then `PBASE PSAT` (1010) if both are given. It does not print `P2` or `PANTH`.

## 7. Milestones

**Coupled model implemented.** The full-season `simulate` driver now runs root and shoot
growth, grain filling, biomass and yield with water, nitrogen, phosphorus and pest damage.
The 22 original treatments run independently and in batches. ITHY7501 adds 69 seasonal
runs from 1975 to 1997. See `tests/test_ceres_coupled.py` and `tests/data/README.md`
for the comparisons against DSSAT-CSM. Additional tests cover six simultaneous pest
damage variables, partial harvest and a cold day during grain filling.

For weather-only development, `sgcer.potential_phenology` still requires a reported
planting date with water, nutrient and pest switches off. The separate potential runs
in `tests/data/sgcer_phenology` cover 2,468 daily records. The milestones below describe
the original plan. Coverage of options outside the tested matrix remains open.

Each milestone is one or more commits and closes only when its reference runs, under
`tests/data/`, pass every day and every column at DSSAT's printed precision. Do not loosen a
tolerance: find the first day and variable that differ. A single-precision tie that cannot be
removed is listed by run, day and variable and explained in `tests/data/README.md`.

**M0. Groundwork.** Rebase on `main` (section 10). Move the CERES routines that sorghum shares
out of `mzcer` (section 3) and add the CERES property to `Plant`. No result changes: all maize
tests pass untouched, with both engines.

**M1. Inputs and model selection.** `SG` and `SGCER` in the model tables, crop names and
single-precision list. Positional reading of the cultivar, the rounding of formats 1900 and 1901,
ecotype and species, planting details. The fallback to the default model with its warning.
A run raises `NotImplementedError("SGCER growth")` until M2. Tests: the 57 cultivars and 3
ecotypes; the coefficients against `DSSAT48.INP`; the errors of section 4.

**M2. Potential production** (`WATER = N`, `NITRO = N`). `SG_PHENOL`, `SG_PHASEI`, `SG_GROSUB`
without stresses, the `OUTPUT` section, `PlantGro.OUT` and `Summary.OUT`. Do the optional
photoperiod method and deep sowing here.

**M3. Water** (`WATER = Y`, `NITRO = N`). Water stress factors, `SG_ROOTGR`, the first roots of
`SG_PHASEI`, saturation, and the coupling with SPAM (`KEP`, `PORMIN`, `RWUMX`). Compare the
soil water, ET, soil temperature and mulch files too.

**M4. Nitrogen.** `SG_NFACT`, `SG_NUPTAK`, the N of the grain in stage 5, the senesced roots and
the N taken up after maturity. Compare `PlantN.OUT`, the soil N files, the gases and the balances.
Close with `ITHY8001` and `CSKU8201` complete.

**M5. Every remaining option.**

- *Phosphorus*: `P_Ceres` with the `VegFrac` and `SeedFrac` of sorghum. Close with the 16
  treatments of `ITSA1415`, and with Godwin and Hedley variants.
- *Pests*: the 13 coupling points, with the damage block of `SG_GROSUB`, and plants destroyed
  over seasons.
- *Management and ends of the season*: automatic and forced planting, a crop that cannot be
  planted, harvest by date, days, stage and automatic, harvest before and after maturity, early
  maturity from stress, dry soil at sowing.
- *Methods and environment*: evapotranspiration, infiltration, soil evaporation, soil
  temperature, denitrification, organic matter, CO2, environmental changes, flood, drains and
  water table. These are shared: one sorghum run per family shows that the coupling is right.
- *Run modes*: sessions (`A`), seasonal (`N`), sequences with fallow (`Q`, with the residues of
  `HRes_Ceres`) and forecasts (`Y`), with the variables kept between runs.

**M6. Outputs.** `OVERVIEW.OUT` whole, `Evaluate.OUT`, `EnvSum.OUT`, `MgmtEvent.OUT`,
`OUTPUT.LST`, all values of `Summary.OUT`, `FROPT`, every CSV file, and the messages of
`WARNING.OUT` and `INFO.OUT`.

**M7. Documentation, IDE and Cropy** (section 9).

**M8. Closure.** Search the package for `NotImplementedError` reachable with `SG`. Run the whole
suite with and without `CROPSIMPY_DISABLE_NATIVE=1` and on Python 3.11 and 3.13. Update the
`README.md` status, move what remains true from this file, and delete it.

## 8. Reference runs

### 8.1 What the examples do today

All 22 treatments run to maturity with `CRST` 1, one mode `A` session per experiment:

| Experiment | Treatments | Model in FileX | Options | `HWAM`, kg/ha | Days to anthesis, maturity |
| --- | ---: | --- | --- | --- | --- |
| `ITHY8001.SGX`, India 1980, rainfed, N | 3 | blank | water, N, CENTURY | 5465, 6205, 6218 | 67, 109 |
| `CSKU8201.SGX`, Australia 1982, irrigated, N | 3 | blank | water, N, CENTURY | 4012, 6852, 7174 | 78, 121 |
| `ITSA1415.SGX`, Mali 2014-15, P by cultivar | 16 | `SGCER` | water, N, P, CENTURY, `MESEV` R and S | 668 to 4583 | 71 to 116, 101 to 143 |
| `ITHY7501.SNX`, seasonal, 1975 to 1997 | 3 x 23 | blank | water, N, Godwin | 69 seasons | |

Warnings to reproduce:

- all: residue N content changed to its recommended range (`SOILNI`);
- `ITHY8001`: initial soil water below the lower limit, missing texture for CENTURY, zero
  hydraulic conductivity;
- `CSKU8201`: missing `TAV` and `TAMP`, soil fertility factor 0.80;
- `ITSA1415`: factor 0.60, residue P content, C:N of the soil organic matter (`SOMINI`), nutrient
  ratio of the residue (`NCHECK`), and the N:P ratio below its minimum (`PUPTAK`).

With harvest at maturity (`HARVS = M`) `AUTHAR` sets `CRST` to 1 every day, so it is 1 also when
the weather ends before the crop does. cropsimpy already does that.

The daily and balance files of the 22 treatments run one by one (mode `C`) differ from mode `A`
only in `N2O.OUT`, `GHG.OUT` (carry-overs already known) and the rows of `PlantP.OUT` before
emergence.

### 8.2 Runs to generate

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" \
    -v "$DATA:/data:ro" -v "$RUN:/work" \
    dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 SGCER048 A ITHY8001.SGX
```

One clean folder per run, with the FileX that was run. Seasonal and sequence runs take a batch
file (`SGCER048 N BATCH.v48`, `Q BATCH.v48`). Genotype variants mount a changed file over
`/opt/dssat/Genotype/SGCER048.CUL`. Compress the daily files with gzip (`ITSA1415` writes
12 MB).

| Folder | Change | Exercises |
| --- | --- | --- |
| `ithy8001_potential/`, `csku8201_potential/`, `itsa1415_potential/` | `WATER = N`, `NITRO = N` | Three latitudes, six cultivars, tillering off and on (`TILFC`). `ITHY8001` gives 6930 kg/ha |
| `ithy8001_pbase/` | `PBASE` 16.0 and `PSAT` 12.5, with weather of 1980 only | Behaviour 1 |
| `ithy8001_deep/` | `PLDP = 20` | Behaviour 8 |
| `ithy8001_water/`, `csku8201_water_noirrig/` | `NITRO = N`; the second without irrigation | Little stress and severe stress |
| `ithy8001_experiment/`, `csku8201_experiment/`, `itsa1415_experiment/` | none | Every file, every treatment |
| `itsa1415_godwin/`, `itsa1415_hedley/` | `MESOM = G`; `PHOSP = H` | Soil P paths |
| `ithy8001_pest_*/` | `DISES = Y`, own FileT | 13 pests, alone and combined |
| `ithy8001_seasons_pest/` | `NYERS = 3`, plants destroyed | Behaviour 3 |
| `ithy8001_harvest140/`, `ithy8001_harvest60/`, `ithy8001_harvest90/` | `HARVS = D` | At 90 days compare daily GWAD 4752 with summary HWAM and HWAH 0, MDAT -99 and CRST 2 |
| `ithy8001_harvest_g/`, `_harvest_a/`, `_plant_a/`, `_plant_a_fail/`, `_plant_f/` | Management options | Shared modules with the stages of sorghum |
| `csku8201_dry/` | No irrigation, soil at the lower limit | The seed never germinates |
| `ithy8001_stress_end/` | Water withheld in stage 5; find the dates that trigger it | Behaviour 12 |
| `ithy8001_evapo_*/`, `_mesev_s/`, `_metmp_e/`, `_meghg_1/`, `_infil_n/`, `_flood/`, `_wt/` | One method each | Coupling |
| `ithy7501_seasonal/` | Original and separate daily variant, with ITHY7501.WTH through ITHY9701.WTH | 69 rows of ITHY7501.OSU in the original, daily records in the variant |
| `ebaf1101_sorghum_sequence/` | `EBAF1101.SQX` of `tests/data` with `SG IB0026` instead of maize | Sorghum and fallow, `HRes_Ceres` (it runs) |
| `ithy8001_forecast/` | Mode `Y` | Forecast |
| `ithy8001_csv/`, `ithy8001_fropt5/` | `FMOPT = C`; `FROPT = 5` | Formats |

Add a section "Sorghum (CERES-Sorghum, model `SGCER048`)" to `tests/data/README.md`: source,
change, command, what is compared and what the runs show of DSSAT. Copy `SGCER048.CUL`, `.ECO`,
`.SPE` and the experiments, weather (`ITHY8001`, `CSKU8201`, `SMKO1401`, `SMKO1501`) and soil
profiles (`IBSG910085`, `IBSG910011`, `ICML050002`, `ICML130001`) to `tests/data/inputs/`,
`SGCER048.PST` to `src/cropsimpy/data/`, and list them in `NOTICE`.

Tests: `tests/test_sgcer_genotype.py`, `_potential.py`, `_water.py`, `_nitrogen.py`,
`_phosphorus.py`, `_pest.py`, `_options.py`, `_outputs.py`, `_runs.py`, with the shared criteria of
`tests/conftest.py`.

## 9. Web IDE, desktop, documentation and Cropy

### 9.1 Cultivar Editor, tested on `5d712c7` with the files of DSSAT

- **`SGCER048.CUL` does not open**: "Expected 13 separate coefficients on line 43." The parser
  (`website/runtime/webrun_inputs.py`, `_genotype_table`) wants a value for every code of the
  header, and no cultivar gives `PBASE` and `PSAT`. With those two codes taken from the header
  the 57 cultivars open and save unchanged. Accept blank optional cells at the end of a row, as
  CROPGRO ecotypes do, show "standard photoperiod method" when both are empty, and keep them
  blank on saving. Ask for both or neither. The IXIM plan has the same problem with `AX` and
  `ALL`: make one mechanism.
- **`SGCER048.ECO` opens** with its three ecotypes and saves unchanged.
- **The descriptions are wrong, not just missing.** `coefficientInfo` in
  `cultivar-coefficients.js` takes any `.CUL` with `P1`, `P2` and `G2` for maize. For sorghum it
  calls `P2` a delay "per hour above the critical day length" in days/h (it is thermal time) and
  `G2` the "maximum number of kernels per plant" (it scales the panicle), and it has nothing for
  eight of the 13 codes. In the `.ECO`, `STPC`, `RTPC`, `TILFC` and `PLAM` have no description.
  Add a `sorghum` table, recognized by `PANTH`, before the maize test, and a `sorghumEco`
  table, recognized by `TILFC` or `PLAM`.
- Check the single-precision conversion before F6.1. A G2 of 5.95 becomes 5.9 while
  5.954 and 5.98 both become 6.0. Compare the exported record and the parsed value.

### 9.2 Other places

- Crop lists and templates: `ide/python.js` (`EXPERIMENTS`, `GENOTYPES`), `ide/inputs.js`,
  `ide/form-experiment.js`, `ide/app.js` (`CROPS` and its texts), `ide/icons.js`,
  `ide/cropy-mcp.js` (crop codes), `ide/cropy-reference.js` (`sorghum sorgo`).
- Files: `website/Dockerfile` (two lists) and `desktop/examples.txt`, with `ITHY8001.SGX`, its
  FileA, FileT, weather, soil profile and genotype files.
- Examples: `sorghum_first_simulation.py`, and sorghum in `compare_treatments.py`,
  `validation_end_of_season.py` and `crop_sequence.py`; `examples.json`.
- Tests: `test_inputs.py`, `test_cultivar_editor.mjs`, `test_cultivar_index.py`,
  `test_cultivar_simulations.py` and the Cropy search tests.
- Documentation: module docstring of `crops/sgcer` with a short `pyrun` example, the model table
  of `crops/plant.py`, `README.md`, `docs/index.md`, `docs/web-ide.md`, and the scope of
  `CLAUDE.md`.
- Cropy: refresh the shared service profile once the package documents the model.

## 10. Coordination with unmerged branches

| Branch | State on 2026-12-18 | Overlap |
| --- | --- | --- |
| `claude/cropgro-completo` | Code, 5 commits ahead of `main` | The most important. Changes `crops/plant.py`, `core/simulation.py`, `precision.py`, `overview.py`, `reports.py`, `session.py`, `opstress.py`, `opview.py`, `io/genotype.py`, `csvout.py`, `spam.py`, `weathr.py`, and adds `crops/codes.py` with crop names and lists. **Start M0 after it is merged** |
| `claude/plagas-trigo-cebada` | Already contained in `main` | None. The sorghum pests use the module of PR 13 |
| `claude/maiz-ixim` | Plan only | Extends `crops/mzcer/model.py`, which M0 splits, and adds the `model` argument and the blank cells of the editor. The first of the two to start does the shared change and the other rebases |
| `claude/nwheat-whaps` | Plan only | Also wants `HRes_Ceres` and `SenLig_Ceres` out of `mzcer`. M0 gives it that |
| `claude/cscrp-trigo-cebada` | Plan only | Model choice for a crop with two models (`crop_model`) and the editor tables |

A CERES-Rice plan (`claude/arroz-ceres-rice`) is being written and is not on GitHub yet. It
will touch the same model tables, positional cultivar reader and editor lists.

Agree on one owner for each shared change: the split of `mzcer` (M0 here), `crop_model` with
the `model` argument (IXIM), the positional reader (`cropgro-completo`, then extend it), and the
optional cells of the editor (the first to need them). Work in an own clone; the other checkouts
under `~/development` hold other sessions' work.

## 11. Risks

1. **Overlap.** Six branches touch the same dispatch code. M0 first, small, and merged alone if
   possible, lowers the cost for all of them.
2. **Maize regressions from M0.** Moving `_opgrow`, `_opnit`, `_hres_ceres` and `nuptak` must not
   change one printed digit. All maize, pest, phosphorus, sequence and forecast tests guard it.
3. **State kept between runs.** Sorghum initializes less than maize. Single-treatment runs can
   pass while sessions fail. Compare mode `A` and mode `C` from M2 on, not only in M5.
4. **Single precision at thresholds.** Stage changes (`SUMDTT` against sums of coefficients), the
   `GROLF`/`GRORT` branches, the truncation of `TURFAC` to three decimals and `TILN` at 1.0 decide
   whole days. Write the arithmetic as REAL from the start.
5. **Few examples.** Three experiments cover neither pests, nor potential production, nor
   management options, nor crop failures. The runs of section 8.2 are the validation, not an extra.
6. **Optional photoperiod.** Warn that some pairs can stall development. Include both
   the stalled and the maturing cases in section 5.

## 12. Open questions

1. Which other `SAVE`d variables reach the results of the next run? Section 5 has `ISTAGE`,
   `CUMDTT`, the masses of `P_Ceres`, `TSS` and, over seasons, `PLTPOP`. Finish the list from the
   Fortran.
2. Can stage 5 with `CARBO = 0` be reached with an unmodified model, or does `CARBO` stay above
   zero in every realistic drought? If it cannot, test the branch at unit level.
3. `PHOSP = H` needs a companion file with the Hedley fractions (`ITSA1415.SGH`), and DSSAT has
   none for sorghum. Which profile values should the reference use? The maize test writes a
   synthetic one.
4. Should the CERES property of `Plant` replace `plant.mzcer` everywhere, or live beside it until
   IXIM is in? Decide with the IXIM branch.
