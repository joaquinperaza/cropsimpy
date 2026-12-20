# Plan: port sorghum (CERES-Sorghum, model `SGCER`)

> **This is a working plan. It will be deleted before the branch is merged.** What remains
> true after the port goes into the docstrings, `README.md` and `tests/data/README.md`.

Branch `claude/sorgo-sgcer`, cut from `main` at `5d712c7` (after PR 13, the generic pest
module) and merged with `main` at `c999cb2` (PR 14 and the orchestration board). Reference:
DSSAT-CSM v4.8.6.4 (`~/development/dssat-csm-os`) and dssat-csm-data v4.8.6.0
(`~/development/dssat-csm-data`). "Verified" below means observed on 2026-12-18 in a run of the
`dssat-csm-ref:4.8.6.4` image on `jperaza@192.168.0.174`; the rest comes from reading the
Fortran. Section 13 lists how the review of PR 18 was resolved.

**Dependency.** The code shared with CERES-Maize and the model dispatch come from the task
`shared-ceres-and-dispatch` (Fable, branch `claude/shared-ceres-dispatch`). No sorghum code is
written, and no shared file (`crops/plant.py`, `crops/codes.py`, `crops/mzcer/`,
`crops/ceres*`, `core/simulation.py`, `io/genotype*.py`, `website/ide/cultivar-coefficients.js`)
is changed on this branch, until that PR is merged. The names this plan cites for the shared
code are the final ones of that branch at `14a882b`, read there on 2026-12-18; that PR is not
merged yet.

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

DSSAT decides compatibility from its whole registry: `ValidModel` in
`InputModule/PATH.for:391-412` accepts a model only if `Data/SIMULATION.CDE`
(`ReadCropModels`) pairs it with the crop. On `main` (`c999cb2`), `plant.MODEL_CROPS` lists only
the models already ported, so it cannot tell an incompatible pair from a compatible model that
is not ported, and raises `NotImplementedError` for both. The two must end differently:

| Request | DSSAT | cropsimpy |
| --- | --- | --- |
| `SG` with `SMODEL = MZCER` (incompatible) | Warning `MODELN`, runs the default, `SGCER` (verified) | The same warning and the default model |
| `SG` with `SMODEL = SGCER` (compatible) | Runs `SGCER` | `NotImplementedError` until this port lands, then `SGCER` |
| `MZ` with `SMODEL = MZIXM` (compatible, not ported) | Runs IXIM | Fails explicitly until IXIM lands. It must never run `MZCER` silently |

That logic is part of `shared-ceres-and-dispatch`. `plant.MODEL_CROPS` and
`plant.DEFAULT_MODELS` no longer exist there; the registry is in `cropsimpy.crops.codes`:
`DSSAT_MODEL_CROPS` (what `SIMULATION.CDE` accepts), `DSSAT_DEFAULT_MODELS` (the `M` lines of
`DSSATPRO.L48`), `PORTED_MODEL_CROPS` (what cropsimpy has ported), `crop_is_ported`,
`genotype_model` and `MODELS_WITHOUT_ECOTYPE`. `crop_model(crop_code, smodel=None, model=None,
*, warn=False)` in `crops/plant.py` makes the choice: `MODELN` and the default model for an
incompatible pair, `NotImplementedError` for a compatible model that is not in
`PORTED_MODEL_CROPS`. `simulate`, `Land`, `Session.run` and the session helpers take `model=`,
and a session looks a genotype up by `(crop, model)` first, then by crop. Its regression tests
are in `tests/test_mzcer_potential.py` (`test_a_model_that_does_not_simulate_the_crop_is_warned_of_as_in_dssat`,
`test_a_valid_model_that_is_not_ported_never_runs_another_model`) and
`tests/test_model_dispatch.py`. This port only adds `"SGCER": ("SG",)` to `PORTED_MODEL_CROPS`
(milestone 1) and checks `SG` + `MZCER` against the reference.

### 2.3 Calling sequence

`PLANT` calls `SG_CERES` in `RUNINIT`, `SEASINIT`, `OUTPUT` and `SEASEND` always, and in `RATE`
and `INTEGR` only from the planting day on. As in CERES-Maize, the crop grows in `INTEGR`,
after the soil and SPAM have integrated the day. Inside `INTEGR` the order is `PEST`,
`SG_PHENOL` (which calls `SG_PHASEI`), `SG_GROSUB` (only if `ISTAGE < 6`) and `SG_ROOTGR` (only
with the water balance). `SG_GROSUB` calls `SG_NFACT`, `SG_NUPTAK` and `P_Ceres`.

`OUTPUT` computes the masses and the nitrogen per square metre (`WTLF`, `STMWTO`, `RTWTO`,
`PODWT`, `SDWT`, `PCNVEG`). `P_Ceres` therefore sees the masses of the day before in `INTEGR`,
with two exceptions:

- **Emergence.** On the day `YRDOY = STGDOY(9)`, `SG_GROSUB.for:327-343` recomputes `WTLF`,
  `STMWTO` and `RTWTO` from the plant's own state and calls `P_Ceres(EMERG)` before growth.
  With phosphorus on, it then calls `P_Ceres(INTEGR)` at lines 1064-1074 with the same values.
  `PODWT` and `SDWT` are not recomputed there: they are the values of the last `OUTPUT`, zero
  by then. Traced with an instrumented build in the second treatment of `ITSA1415` (emergence
  on 2014179), in mode `A` and in a fresh mode `C` run: both calls get `WTLF` 0.06700,
  `STMWTO` 0.04020, `RTWTO` 0.04020, `PODWT` 0 and `SDWT` 0 in both modes. On the next day
  `INTEGR` gets the masses of the emergence day's `OUTPUT` (`WTLF` 0.06968, `RTWTO` 0.04137).
- **The start of a season.** `P_Ceres(SEASINIT)` is called from `SG_GROSUB` with `RTWTO`,
  `PODWT` and `SDWT` as the run before left them. In a mode `A` session, `PlantP.OUT` of the
  runs after the first prints the root, shell and grain masses of the crop before (`RWAD`,
  `SHAD`, `GWAD`) until emergence (behaviour 5). A fresh run prints zeros.

So the port must not copy every pool from the previous `OUTPUT` row on every day. Test both
exceptions in M5: the emergence day of the second treatment of `ITSA1415` in a session against
a fresh run, and the rows of `PlantP.OUT` before emergence.

`PLANT` sets `KTRANS = KSEVAP = KEP` in `SEASINIT`, with `KEP = KCAN/(1-0.07)*(1-0.25)`, and
`XHLAI = XLAI` in `INTEGR`. The crop leaves water uptake to SPAM.

`SG_CERES` never computes the canopy height, but `PLANT` changes it under the dynamic
Penman-Monteith method. With `EVAPO = D` it warns once (`plant.for:262-269`) and sets
`CANHT = 0.5` on the first `INTEGR` with leaf area (`plant.for:764-766`). `SG_CERES` passes
that same variable to `MZ_OPGROW`, so `CHTD` changes in `PlantGro.OUT`, and SPAM uses it for
ET. Verified in `ITHY8001` treatment 1: `CHTD` is 0.00 through day 173 of 1980 and 0.50 from
day 174, and the yield is 5,402 kg/ha against 5,465 with `EVAPO = R`. The run
`ithy8001_evapo_d` of section 8 tests the transition and its effect on ET.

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
| `SG_NUPTAK.for` | 345 | Reuse | `cropsimpy.crops.ceres.nitrogen.nuptak` | Same statements as `MZ_NUPTAK` but one: the N lost with the roots is divided by `PLTPOP*10.0` here and by `PLTPOP` in maize. The shared `nuptak(s, trnlos_factor=1.0)` takes the factor of the population; sorghum calls `nuptak(s, 10.0)` (checked by `test_sorghum_divides_the_nitrogen_lost_with_the_roots_by_ten_times_the_population`) |
| `SG_ROOTGR.for` | 175 | New, short | `crops/sgcer/roots.py` | The loop is maize's, but it runs every day from planting without the `GRORT` test, does not truncate `RLV` to three decimals, guards `TRLDF > 0`, and does not start the roots (`SG_PHASEI` does) |
| `SG_OPHARV.for` | 527 | Adapt | `crops/sgcer/opharv.py` | 23 evaluation variables (maize has 22: `IDAT` is first), its own stage names, and the planting-to-harvest stresses up to `MDATE`. Reuse `reada_dates`, `OpStress`, `OpView` |
| `MZ_OPGROW.for`, `MZ_OPNIT.for` | shared | Reuse | `cropsimpy.crops.ceres.output` | Sorghum calls the maize routines themselves: `opgrow(s, prints=True)` and `opnit(s, prints=True)`, functions of the state |
| `HResCeres.for` | shared | Reuse | `cropsimpy.crops.ceres.residues` | `hres_ceres(s, rnmode)`. It reads `s.pceres` and `s.senlig`, so the sorghum state carries both |
| `SLigCeres.for` | shared | Reuse | `cropsimpy.crops.ceres.lignin` | `senlig_ceres(memory, crop, species, *wanted)`, with the dataclass `SenLig` for what the Fortran saves, and the `SENLIG` note in `INFO.OUT` once per crop and session. `SGCER048.SPE` has no `*PLANT COMPOSITION`, so DSSAT uses the defaults and writes that note for sorghum (verified) |
| `MZ_KUPTAK.for` | shared | Not used | `cropsimpy.crops.ceres.potassium.kuptak` | `SG_GROSUB` calls no K uptake routine (`MZ_GROSUB`, `RI_Grosub` and `TEFF_Grosub` call `MZ_KUPTAK`) |
| `Generic-PlantP/*` (`P_Ceres`) | shared | Reuse | `crops/plantp.py`, `PCeres` | Reads `pltpop`, `rowspc`, masses, `vegfrac`, `seedfrac`, `stem2ear`, `cumleafsenes` from the state. Sorghum never sets the last two: they stay at 0. See section 2.3 for which day's masses it sees |
| `Generic-Pest/*` | shared | Reuse | `crops/pest.py` | `shared-ceres-and-dispatch` passes the resolved model to the pest-file lookup (`MaizePest(..., model=...)`), so sorghum takes `SGCER048.PST`. `crops/pest.py` already lists `SGCER` |
| `TABEX`, `CURV` | shared | Reuse | `crops/utils.py` | Use the `_real` versions |

New package `src/cropsimpy/crops/sgcer/`: `__init__.py`, `state.py`, `saved.py`, `init.py`,
`model.py`, `phenol.py`, `phasei.py`, `grosub.py`, `nitrogen.py` (`SG_NFACT` only),
`roots.py`, `opharv.py`. Every module names its Fortran sources. Translate literally, keep the
Fortran names and 1-based arrays, round with `single` at every operation as `mzcer` does, and
add in loops.

**One shared CERES layout.** The routines that sorghum shares with maize live in one package,
`cropsimpy.crops.ceres` (a package, not a `crops/ceres.py` module), extracted once by
`shared-ceres-and-dispatch`. The same package serves rice (PR 19) and the other CERES ports.
Its final names, on `claude/shared-ceres-dispatch` at `14a882b`:

| Module | Function | Fortran | Sorghum |
| --- | --- | --- | --- |
| `ceres.output` | `opgrow(s, prints=True)`, `opnit(s, prints=True)` | `MZ_OPGROW`, `MZ_OPNIT` | Called as they are |
| `ceres.residues` | `hres_ceres(s, rnmode)` | `HRes_Ceres` | Needs `s.pceres` and `s.senlig` on the state |
| `ceres.lignin` | `senlig_ceres(memory, crop, species, *wanted)`, dataclass `SenLig` | `SenLig_Ceres` | The `SENLIG` note for sorghum |
| `ceres.nitrogen` | `nuptak(s, trnlos_factor=1.0)` | `MZ_NUPTAK`, `SG_NUPTAK` | `nuptak(s, 10.0)` |
| `ceres.potassium` | `kuptak(s)` | `MZ_KUPTAK` | Not called |

The package re-exports all of them (`from cropsimpy.crops.ceres import nuptak`). The sorghum
package holds only what is sorghum's own, and never copies a shared routine.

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

`crops/plant.py`, `core/simulation.py`, `core/reports.py` and `core/overview.py` test
`plant.mzcer is not None` in about 25 places: pests, the run mode, senesced P, a crop that could
not be planted, biomass, the CSV summary, management events and the overview. `SG_CERES` and
`MZ_CERES` expose the same things to the driver (`state`, `pest`, `opstress`, `opview`,
`report`, `overview_day`, `output`, `summary`, `evaluation`), and so does `RICE`. Fable's
`shared-ceres-and-dispatch` adds the property `Plant.ceres`, which returns the CERES model of the
run (today `self.mzcer`, the only one), and uses it in those branches. Sorghum plugs into that
property; it adds no `sgcer` branch beside each `mzcer` one.

What remains for this port in the shared files, after that PR is merged, and only through a
small commit reviewed with it:

- `crops/codes.py`: `"SGCER": ("SG",)` in `PORTED_MODEL_CROPS`, the one place where a crop PR
  registers its model. `DSSAT_MODEL_CROPS` and `DSSAT_DEFAULT_MODELS` already have `SGCER` and
  `SG`, and `CROP_NAMES` already has `Sorghum`.
- `crops/plant.py`: the `SGCER` branch of the set-up of `Plant`, and `Plant.ceres` returning the
  sorghum model.
- `core/overview.py`: the cultivar lines of the header (formats 902, 1002 and 1010, section 6.2).
- `core/precision.py`: nothing. `land_precision` follows `crop_is_ported`, so the soil of
  sorghum runs in REAL as soon as `SGCER` is registered
  (`test_a_crop_runs_in_real_as_soon_as_its_model_is_registered` in `tests/test_model_dispatch.py`,
  with a test of an interleaved run).

## 4. Genotype files and planting details

### 4.1 Cultivar (`SGCER048.CUL`, 57 entries)

- `IPVAR` reads format 800, `(A6,1X,A16,7X,A6,21F6.0)`: 13 fields of six columns, `P1 P2 P2O
  P2R PANTH P3 P4 P5 PHINT G1 G2 PBASE PSAT`. A blank field is 0.
- **No cultivar of the file gives `PBASE` and `PSAT`.** DSSAT turns a value below 0.01 into
  -99, and passes both to the crop only if both are positive. With only one of them it uses
  the standard method (verified: the results do not change).
- A blank compulsory coefficient is read as 0 without a message. With `P3` blank DSSAT stops
  with a floating-point exception (verified). cropsimpy must raise an error there too.
- `SGCER` rows are read by position, like format 800, with the strict positional reader of
  `shared-ceres-and-dispatch`: `cropsimpy.io.genotype_table.MODEL_COLUMNS[("SGCER", "CUL")]`,
  whose `optional` cells are `PBASE` and `PSAT` with `pairs=(("PBASE", "PSAT"),)`. They are
  optional trailing cells: both or neither, as `optempy2k` writes them only when both are above
  0.01. A blank field in the middle must not shift the rest, and a lone `PSAT` must not be taken
  for `PBASE` (`test_the_optional_cells_of_sorghum_go_together` and
  `test_sorghum_cultivars_leave_the_second_photoperiod_method_blank` in
  `tests/test_genotype_tables.py`).
- **The crop receives rounded coefficients.** `IPVAR` stores each value as a REAL, then
  `optempy2k.for` writes format 1900: one decimal for `P1 P2O P2R PANTH P3 P5 PHINT G1 G2`,
  two for `P2` and `P4`, and two for `PBASE PSAT` (format 1901). The conversion to single
  precision comes before the rounding of the format. RS610 goes in as `P2O` 12.29, `G1` 21.99,
  `G2` 5.954 and grows with 12.3, 22.0 and 6.0; CSH-1 loses its `G1` of 0.031 (verified in
  `DSSAT48.INP`). `OVERVIEW.OUT` prints the values before rounding.
- **A rounding boundary** (verified, `ITHY8001` treatment 1, CSH-1 with only `G2` changed):

  | `G2` in the `.CUL` | In `DSSAT48.INP` | `HWAM`, kg/ha |
  | --- | --- | --- |
  | 5.982 (distributed) | 6.0 | 5,465 |
  | 5.954 | 6.0 | 5,465 |
  | 5.98 | 6.0 | 5,465 |
  | 5.95 | 5.9 | 5,447 |

  5.95 is 5.9499998 as a REAL, so it rounds down. Test 5.954 and 5.98 as a pair that gives
  the same run, and 5.95 as the boundary, in the Cultivar Editor's export and in the
  simulation.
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

1. **The optional photoperiod method ends stage 2 only when its rate is zero or negative.**
   `SG_PHASEI.for:183-188` sets `CUMP2 = 0` when stage 2 starts. With `PBASE` and `PSAT` the
   method of `SG_PHENOL.for:573-602` sets `SIND = RATEIN*SUMDTT` but never adds to `CUMP2`,
   and the stage still ends by the test of the standard method, `CUMP2 < RATEIN`, with
   `RATEIN = (TWILEN - PBASE)/(P1*(PSAT - PBASE))` above `PSAT` and `1/P1` at or below it.
   With `CUMP2` at 0, the stage ends on the first day of stage 2 on which `RATEIN <= 0`, and
   never otherwise:

   | Day length (`TWILEN`) | With `PSAT < PBASE` (the meaning of the `.CUL` header) | With `PSAT > PBASE` |
   | --- | --- | --- |
   | At or below `PSAT` | `RATEIN = 1/P1 > 0`: no progress | `1/P1 > 0`: no progress |
   | Between `PSAT` and `PBASE` | `RATEIN > 0`: no progress | Does not occur |
   | Above `PSAT` and at or above `PBASE` | `RATEIN <= 0`: panicle initiation that day | `RATEIN > 0`: no progress |

   Both cases verified in `ITHY8001` treatment 1 with CSH-1 (`IB0026`), whose day length is
   about 13 h in stage 2:

   | `PBASE`, `PSAT` | Result |
   | --- | --- |
   | none (standard method) | Anthesis 1980236, maturity 1980278, 5,465 kg/ha |
   | 16.0, 12.5 | `RATEIN > 0` every day: the crop stays in stage 2 for 20 years, until a weather file is missing |
   | 12.0, 11.0 | `RATEIN < 0` on the first day of stage 2: anthesis 1980230, maturity 1980272, 5,012 kg/ha |

   The negative or positive `SIND` also enters `XSTAGE = 2 + SIND`, and through it the
   critical N concentration of `SG_NFACT`. Reproduce all three outcomes, with a run each.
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
   `GWAD`) until emergence, where `SG_GROSUB` recomputes them (section 2.3).
6. **A harvest during grain filling keeps the grain of the daily file out of the summary.**
   With `HARVS = D` at 90 days in `ITHY8001` treatment 1 (anthesis at 67 days), the last row of
   `PlantGro.OUT` (1980259) has `GSTD` 5 and `GWAD` 4,752 kg/ha, while `Summary.OUT` has
   `MDAT` -99, `HWAM` 0, `HWAH` 0, `CWAM` 11,696 and `CRST` 2: the yield of the summary is
   computed only at maturity (`SG_PHENOL`, stage 6). The 60-day harvest of behaviour 4 comes
   before anthesis and cannot show this.
7. **`OVERVIEW.OUT` and the stress table never show P stress.** `SG_OPHARV` has its own
   `Pstres1` and `Pstres2`, fixed at 1. `PlantGro.OUT` shows up to 0.575 in the same runs.
8. **There is no "Start Sim" stage** in `MgmtEvent.OUT`: `SG_PHENOL` sets `STGDOY` to -99
   after `SG_CERES` stores the start date. Maize prints it.
9. **Deep sowing kills the seed** when `50 + GDDE*SDEPTH` exceeds `DGET` (`CRST` 12, warning
   `SGPHEN`, a line in `OVERVIEW.OUT`). It is the only crop failure of the model. Cold or drought
   never end the crop, and a seed in dry soil waits until the weather ends.
10. `GSTD` is 6 from the end of grain filling and 7 from the day of maturity.
11. With pests, DSSAT stops on day 301 of a simulation (the array `PHTIM` of the pest module
    overflows), as with maize. The shared pest module already raises that error.

**From the code**

12. `SG_ROOTGR` adds to the root depth from the planting day, on top of the `0.15*DTT` of
    stage 9.
13. Stage 5 with no growth (`CARBO = 0`) ends the crop early, with the warning "Crop matured
    early due to extreme stress" (`SG_GRO`).
14. `TSS` (days a layer has been saturated) is never reset between runs. `SATFAC` reduces
    nothing: it is only printed, as `EWSD`.
15. Leaf senescence reduces the leaf area but not the leaf mass, and gives nothing to the soil
    surface. Only roots senesce into the soil.
16. `SG_PHASEI` moves the first panicle mass out of the stem without setting `Stem2Ear`, so
    `P_Ceres` does not move its P.
17. `BIOMAS` at emergence is the mass of one plant, not of a square metre.
18. `SG_CERES` never computes `CANWH`, `WTCO`, `WTLO`, `WTSO`, `EARWT`, `SHELPC` or `KSTRES`:
    they stay constant. It never computes `CANHT` either, but `PLANT` sets it to 0.5 with
    `EVAPO = D` (section 2.3), so `CHTD` is 0.50 from the first day with leaf area in that
    method and 0.00 in the others.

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
| `EVAPO` = R F P S T D M H | Shared code. D also sets the canopy height (section 2.3). H stops for lack of the cassava parameters | Milestone 5 |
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

Each milestone is one or more commits and closes only when its reference runs, under
`tests/data/`, pass every day and every column at DSSAT's printed precision. Do not loosen a
tolerance: find the first day and variable that differ. A single-precision tie that cannot be
removed is listed by run, day and variable and explained in `tests/data/README.md`.

**M0. Groundwork: wait for `shared-ceres-and-dispatch`.** Fable's PR moves the CERES routines
that sorghum shares into `cropsimpy.crops.ceres`, adds `Plant.ceres`, the model registry of
`crops/codes.py` with `crop_model` and the `MODELN` fallback, the strict positional genotype
reader with optional trailing cells (`MODEL_COLUMNS`), and the editor selectors (section 3).
This branch writes no code before that PR is merged; it then merges `main` and starts M1. If
that PR leaves out something sorghum needs, it is asked of Fable, not added here.

**M1. Inputs and model selection.** `"SGCER": ("SG",)` in `PORTED_MODEL_CROPS`, which also puts
the soil of sorghum in REAL, and the `SGCER` branch of `Plant`. The `SGCER`
layout for the positional reader, the rounding of formats 1900 and 1901, ecotype and species,
planting details. A run with `SG` and `SMODEL = MZCER` warns `MODELN` and runs sorghum.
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
| `ithy8001_pbase/` | `PBASE` 16.0 and `PSAT` 12.5, with weather of 1980 only | Behaviour 1: stage 2 never ends |
| `ithy8001_pbase_ends/` | `PBASE` 12.0 and `PSAT` 11.0 | Behaviour 1: stage 2 ends at once, 5,012 kg/ha |
| `ithy8001_g2_{5954,598,595}/` | `G2` 5.954, 5.98 and 5.95 in a local `.CUL` | The rounding boundary of section 4.1 |
| `ithy8001_deep/` | `PLDP = 20` | Behaviour 9 |
| `ithy8001_water/`, `csku8201_water_noirrig/` | `NITRO = N`; the second without irrigation | Little stress and severe stress |
| `ithy8001_experiment/`, `csku8201_experiment/`, `itsa1415_experiment/` | none | Every file, every treatment |
| `itsa1415_godwin/`, `itsa1415_hedley/` | `MESOM = G`; `PHOSP = H` | Soil P paths |
| `ithy8001_pest_*/` | `DISES = Y`, own FileT | 13 pests, alone and combined |
| `ithy8001_seasons_pest/` | `NYERS = 3`, plants destroyed | Behaviour 3 |
| `ithy8001_harvest140/`, `ithy8001_harvest60/` | `HARVS = D` | Behaviours 2 and 4 |
| `ithy8001_harvest90/` | `HARVS = D` at 90 days, during grain filling | Behaviour 6: `GWAD` 4,752 in `PlantGro.OUT`, `HWAM` 0 and `CRST` 2 in `Summary.OUT` |
| `ithy8001_harvest_g/`, `_harvest_a/`, `_plant_a/`, `_plant_a_fail/`, `_plant_f/` | Management options | Shared modules with the stages of sorghum |
| `csku8201_dry/` | No irrigation, soil at the lower limit | The seed never germinates |
| `ithy8001_stress_end/` | Water withheld in stage 5; find the dates that trigger it | Behaviour 13 |
| `ithy8001_evapo_d/` | `EVAPO = D` | The canopy height set by `PLANT` (section 2.3): `CHTD` 0.00 to 0.50 on day 174, 5,402 kg/ha |
| `ithy8001_evapo_*/`, `_mesev_s/`, `_metmp_e/`, `_meghg_1/`, `_infil_n/`, `_flood/`, `_wt/` | One method each | Coupling |
| `itsa1415_experiment/` (again) | none, mode `A` against mode `C` for treatment 2 | The emergence-day masses of `P_Ceres` and the rows of `PlantP.OUT` before emergence (section 2.3) |
| `ithy7501_seasonal/` | none: the distributed `ITHY7501.SNX` (`FNAME = Y`) | 69 rows of `ITHY7501.OSU`, no daily files (verified) |
| `ithy7501_seasonal_daily/` | `FNAME = N`, `GROUT`, `WAOUT`, `NIOUT` and `VBOSE` on | The same 69 seasons (verified identical in `Summary.OUT`), every day of every file |
| `ebaf1101_sorghum_sequence/` | `EBAF1101.SQX` of `tests/data` with `SG IB0026` instead of maize | Sorghum and fallow, `HRes_Ceres` (it runs) |
| `ithy8001_forecast/` | Mode `Y` | Forecast |
| `ithy8001_csv/`, `ithy8001_fropt5/` | `FMOPT = C`; `FROPT = 5` | Formats |

Add a section "Sorghum (CERES-Sorghum, model `SGCER048`)" to `tests/data/README.md`: source,
change, command, what is compared and what the runs show of DSSAT. Copy `SGCER048.CUL`, `.ECO`,
`.SPE` and the experiments, weather and soil profiles to `tests/data/inputs/`, `SGCER048.PST`
to `src/cropsimpy/data/`, and list them in `NOTICE`:

- weather: `ITHY8001`, `CSKU8201`, `SMKO1401`, `SMKO1501`, and for the seasonal runs the 23
  annual files `ITHY7501.WTH` to `ITHY9701.WTH` (the run reads all 23; verified in `INFO.OUT`);
- soil profiles: `IBSG910085`, `IBSG910011` (`SOIL.SOL`), `ICML050002`, `ICML130001`
  (`IC.SOL`).

Tests: `tests/test_sgcer_genotype.py`, `_potential.py`, `_water.py`, `_nitrogen.py`,
`_phosphorus.py`, `_pest.py`, `_options.py`, `_outputs.py`, `_runs.py`.

### 8.3 Strict comparison

The helper of `tests/conftest.py` is looser than "the precision DSSAT prints":
`printed_tolerance` adds one part in ten thousand of the value to half a unit of the last digit
(about 1.05 for a printed 10000., against 0.05), and `differences()` skips text and overflow
markers (`******`). The `UAFD7465` case of PR 19 shows what that hides: a printed `HWAM` of
8804 against 8803 passes. The sorghum tests therefore use a strict comparison, shared with the
other ports (PR 17 and PR 19), and do not loosen `printed_tolerance` either:

- a number agrees only if cropsimpy's value, formatted with the Fortran format of its column
  (`cropsimpy.core.fortran`), gives the same text as DSSAT's;
- dates, identifiers, run and treatment numbers, `-99` and other missing markers, and overflow
  markers are compared as text, and so are the messages and the text of `OVERVIEW.OUT`;
- the presence and absence of each file follows DSSAT's for the output switches of the run;
- a test with a deliberately wrong value (8803 against 8804, and a `******` against a number)
  shows that the comparison fails where the current helper passes.

A single-precision tie that cannot be removed is listed by run, day and variable, as before.

## 9. Web IDE, desktop, documentation and Cropy

### 9.1 Cultivar Editor, tested again on `main` at `c999cb2` with the files of DSSAT

- **`SGCER048.CUL` does not open**: "Expected 13 separate coefficients on line 43." The parser
  (`website/runtime/webrun_inputs.py`, `_genotype_table`) wants a value for every code of the
  header, and no cultivar gives `PBASE` and `PSAT`. With those two codes taken from the header
  the 57 cultivars open and save unchanged. The optional trailing cells (here and in IXIM's
  `AX`/`ALL` and NWheat's `TSEN`/`CDAY`) are one mechanism of `shared-ceres-and-dispatch`:
  accept them blank, show "standard photoperiod method" when both are empty, keep them blank on
  saving, and ask for both or neither.
- **`SGCER048.ECO` opens** with its three ecotypes and saves unchanged.
- **The descriptions are wrong, not just missing.** `coefficientInfo` in
  `cultivar-coefficients.js` takes any `.CUL` with `P1`, `P2` and `G2` for maize. For sorghum it
  calls `P2` a delay "per hour above the critical day length" in days/h (it is thermal time) and
  `G2` the "maximum number of kernels per plant" (it scales the panicle), and it has nothing for
  eight of the 13 codes. In the `.ECO`, `STPC`, `RTPC`, `TILFC` and `PLAM` have no description.
- **Selectors.** `P2R` is in `RICER048.CUL` too, so a test on it mislabels whichever crop comes
  second. Fable's PR identifies the model in `cultivar-coefficients.js` with
  `fileModel(path)` and `genotypeModel(path, codes, extension)`: the file name decides first;
  without one, sorghum is recognized by `PANTH` (only in `SGCER048.CUL`) and rice by
  `TCLDP`/`TCLDF` (PR 19), both before the maize test, and `P2R` never selects. That branch
  already has the `sorghum` and `sorghumEco` tables; this port checks their descriptions
  against the Fortran and adds what is missing. The editor test checks the shipped headers of
  `SGCER048.CUL`, `RICER048.CUL` and `MZCER048.CUL` together, so that each gets its own
  descriptions.
- `form-cultivar.js` needs no change of its own beyond the optional cells. It warns about the
  decimals that the crop receives (section 4.1), with the verified case: `G2` 5.954 and 5.98
  both reach the crop as 6.0, while 5.95 reaches it as 5.9 and changes the yield.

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

## 10. Coordination

PR 14 (`claude/cropgro-completo`) is merged (`e3df4fe`), with `crops/codes.py` and
`io/genotype_table.py`. Every shared change now has one owner, the task
`shared-ceres-and-dispatch` (Fable, branch `claude/shared-ceres-dispatch`), agreed with Fable
on 2026-12-18. Every row owned by Fable is on that branch at `14a882b`, which is not merged yet:

| Shared change | Owner | Users | Names on `14a882b` |
| --- | --- | --- | --- |
| `cropsimpy.crops.ceres` (output, residues, lignin with the `SENLIG` note, N and K uptake) | Fable | Sorghum, rice, IXIM, NWheat | `output.opgrow`, `output.opnit`, `residues.hres_ceres`, `lignin.senlig_ceres` and `lignin.SenLig`, `nitrogen.nuptak`, `potassium.kuptak` |
| One CERES property on `Plant` in place of the `plant.mzcer` branches | Fable | Sorghum, rice, IXIM | `Plant.ceres` |
| `crop_model` with DSSAT's registry, `MODELN`, explicit failure for compatible unported models, the resolved model passed to the genotype and pest lookups | Fable | All ports | `crops/codes.py`: `DSSAT_MODEL_CROPS`, `DSSAT_DEFAULT_MODELS`, `PORTED_MODEL_CROPS`, `crop_is_ported`, `genotype_model`, `MODELS_WITHOUT_ECOTYPE`; `crop_model(crop_code, smodel=None, model=None, *, warn=False)`; `MaizePest(..., model=...)` |
| Strict positional genotype reader with optional trailing cells (`PBASE`/`PSAT` both or neither, `AX`/`ALL`, `TSEN`/`CDAY`) | Fable | Sorghum, IXIM, NWheat | `genotype_table.MODEL_COLUMNS[(model, "CUL" or "ECO")]` |
| Editor: model identified explicitly, unambiguous selectors (`PANTH`, `TCLDP`/`TCLDF`), models without an ecotype file | Fable | Sorghum, rice, CSCRP | `fileModel(path)`, `genotypeModel(path, codes, extension)`, `withoutEcotype` |
| The soil of every ported crop in REAL | Fable | Sorghum, rice | `land_precision` follows `crop_is_ported`: no list to edit |
| The strict comparison of section 8.3 | The first port to start, shared | All ports | |

| Open plan PR | Overlap with this one |
| --- | --- |
| PR 15 (`claude/nwheat-whaps`), PR 16 (`claude/maiz-ixim`) | The shared package and the reader; nothing else |
| PR 17 (`claude/cscrp-trigo-cebada`) | Model lookup per treatment and the editor tables |
| PR 19 (`claude/arroz-ceres-rice`) | The same `cropsimpy.crops.ceres` package and Plant property, and the editor: rice is recognized by `TCLDP`/`TCLDF`, sorghum by `PANTH` |

Work in an own clone; the other checkouts under `~/development` hold other sessions' work.

## 11. Risks

1. **Overlap.** Six ports touch the same dispatch code. They wait for one prerequisite PR,
   `shared-ceres-and-dispatch`, instead of each moving code. A delay there delays all of them.
2. **Maize regressions from the shared extraction.** Moving `_opgrow`, `_opnit`, `_hres_ceres`
   and `nuptak` must not change one printed digit. That is a requirement of Fable's PR, guarded by
   all maize, pest, phosphorus, sequence and forecast tests. This port runs them again after it
   merges `main`.
3. **State kept between runs.** Sorghum initializes less than maize. Single-treatment runs can
   pass while sessions fail. Compare mode `A` and mode `C` from M2 on, not only in M5.
4. **Single precision at thresholds.** Stage changes (`SUMDTT` against sums of coefficients), the
   `GROLF`/`GRORT` branches, the truncation of `TURFAC` to three decimals and `TILN` at 1.0 decide
   whole days. Write the arithmetic as REAL from the start.
5. **Few examples.** Three experiments cover neither pests, nor potential production, nor
   management options, nor crop failures. The runs of section 8.2 are the validation, not an extra.
6. **The optional photoperiod method.** In DSSAT it either ends stage 2 on its first day or
   never, depending only on whether the day length reaches `PBASE` (behaviour 1); it never acts as
   a gradual delay. Document that where a user would set `PBASE` and `PSAT` (docstring and Cultivar
   Editor), with both outcomes, so that it does not look like a bug of cropsimpy.
7. **A looser comparator hides real differences.** Section 8.3 replaces it for these tests.

## 12. Open questions

1. Which other `SAVE`d variables reach the results of the next run? Section 5 has `ISTAGE`,
   `CUMDTT`, the masses of `P_Ceres`, `TSS` and, over seasons, `PLTPOP`. Finish the list from the
   Fortran.
2. Can stage 5 with `CARBO = 0` be reached with an unmodified model, or does `CARBO` stay above
   zero in every realistic drought? If it cannot, test the branch at unit level.
3. `PHOSP = H` needs a companion file with the Hedley fractions (`ITSA1415.SGH`), and DSSAT has
   none for sorghum. Which profile values should the reference use? The maize test writes a
   synthetic one.
4. Settled: the final module and function names of `cropsimpy.crops.ceres` and the `Plant`
   property (`Plant.ceres`) are those of `claude/shared-ceres-dispatch` at `14a882b`, written
   into sections 2.2, 3, 3.2, 4.1, 7, 9.1 and 10. If review of that PR renames anything, this
   plan follows it.

## 13. Review of PR 18 (2026-12-18)

The review of PR 18 by Astra is worked into this plan. Each finding was reproduced in
`dssat-csm-ref:4.8.6.4` on `jperaza@192.168.0.174` before it was written down, except the two
that are only about code layout.

| Finding | Where it is resolved | Check |
| --- | --- | --- |
| Incompatible crop/model against compatible but unported model | Section 2.2 | `SG` + `MZCER` warns `MODELN` and runs sorghum (verified); the registry is `PATH.for:391-412` |
| Emergence is an exception to the previous-day masses | Section 2.3, M5 tests | Traced with an instrumented build: same masses in mode `A` and `C` on 2014179 |
| The optional photoperiod method can leave stage 2 | Behaviour 1, risk 6, runs `ithy8001_pbase*` | 16.0/12.5 never ends; 12.0/11.0 gives 1980230, 1980272, 5,012 kg/ha (verified) |
| `CANHT` changes with `EVAPO = D` | Section 2.3, behaviour 18, run `ithy8001_evapo_d` | `CHTD` 0.00 to 0.50 on day 174, 5,402 against 5,465 kg/ha (verified) |
| A harvest during grain filling | Behaviour 6, run `ithy8001_harvest90` | `GWAD` 4,752, `HWAM` 0, `MDAT` -99, `CRST` 2 (verified) |
| The seasonal example and its 23 weather files | Section 8.2, runs `ithy7501_seasonal*` | 69 rows of `ITHY7501.OSU` and no daily file; with daily outputs the same 69 seasons (verified) |
| Editor selectors `P2R` against rice | Section 9.1 | `PANTH` for sorghum, `TCLDP`/`TCLDF` for rice, one test with three crops |
| `G2` 5.95 against 5.98 | Sections 4.1 and 9.1, runs `ithy8001_g2_*` | 5.95 gives 5.9 and 5,447 kg/ha; 5.954 and 5.98 give 6.0 and 5,465 (verified) |
| One shared CERES layout with PR 19 and `shared-ceres-and-dispatch` | Sections 3, 3.2, 7 (M0) and 10 | `cropsimpy.crops.ceres` as a package, owned by Fable; final names read on `claude/shared-ceres-dispatch` at `14a882b` |
| The comparator is looser than the criterion (PR 17 and 19, for all ports) | Section 8.3 | `printed_tolerance` read on `c999cb2` |
