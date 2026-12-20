# Plan: port CROPSIM-CSCRP (wheat and barley)

> **Working plan.** This file is the working plan of the branch `claude/cscrp-trigo-cebada`. It
> will be deleted before the branch is merged into `main`. The code and the docstrings are the
> lasting documentation; this file only guides the work.

Written on 2026-12-18 against `main` at `adb3f86` (the merge of PR 12) and DSSAT-CSM
v4.8.6.4 (`25c93b9`), and revised after the review of PR 17 on `main` at `c999cb2` (PR 14 and
the orchestration board). No code is changed on this branch yet. Section 12 lists how each
finding of the review was resolved. "Verified" means run in `dssat-csm-ref:4.8.6.4` on
`jperaza@192.168.0.174`.

**Dependency.** The model dispatch, the genotype lookup by model and the editor selectors come
from the task `shared-ceres-and-dispatch` (Fable, branch `claude/shared-ceres-dispatch`). No
shared file (`crops/plant.py`, `crops/codes.py`, `crops/mzcer/`, `crops/ceres*`,
`core/simulation.py`, `io/genotype*.py`, `website/ide/cultivar-coefficients.js`) is changed on
this branch until that PR is merged. The names this plan cites for the shared code are the final
ones of that branch at `14a882b`, read there on 2026-12-18; that PR is not merged yet.

## 1. Goal and definition of done

Port DSSAT-CSM's CROPSIM cereal model, module `CSCRP` (crop files `WHCRP048` for wheat and
`BACRP048` for barley), to Python as a new crop model package, `cropsimpy.crops.cscrp`. It is a
port, not a wrapper, and it follows `CLAUDE.md`: a literal translation that keeps the Fortran
names, statement order and 1-based arrays, reproduces DSSAT's quirks, and is validated against
DSSAT-CSM outputs at the printed precision.

Nothing of CSCRP is out of scope. The port is finished only when:

- every routine listed in section 3 is translated, including the branches that DSSAT-CSM never
  reaches through its input module (section 5.8);
- every management option, method switch, genotype coefficient, output file and output
  variable listed in section 5 is ported and validated;
- no `NotImplementedError` is left on a CSCRP path. A `NotImplementedError` is allowed only as an
  interim state between milestones, and each one is tracked in section 11.

CERES (`CSCER`) stays the default model for wheat and barley, as in DSSAT (`DSSATPRO` names
CSCER for `MWH` and `MBA`). CSCRP runs when the experiment names it: `SMODEL = CSCRP048` on the
`GENERAL` line of the simulation controls, as `dscsm048 CSCRP048 ...` does on the command line.

## 2. What CSCRP is and how DSSAT-CSM runs it

- `Data/SIMULATION.CDE` lists `CSCRP BA CROPSIM-Barley` and `CSCRP WH CROPSIM-Wheat`.
  `InputModule/PATH.for` (`MODEL_NAME`, `ValidModel`) accepts `CSCRP048` for `WH` and `BA`.
  The genotype files are the crop code plus `CRP048`: `WHCRP048.CUL/.ECO/.SPE` and
  `BACRP048.CUL/.ECO/.SPE` in `Data/Genotype`.
- `Plant/plant.for`, `CASE('CSCRP')`, calls `CSCRP_Interface`, which calls `CSCRP`. `CSCRP` runs
  the `DYNAMIC` phases through `CRP_RunInit`, `CRP_SeasInit`, `CRP_Growth` (`RATE`),
  `CRP_Integrate` (`INTEGR`) and `CRP_Output` (`OUTPUT` and `SEASEND`). After every phase it may
  call `Disease` (`Utilities/CSDISEASE.for`) and, in `INTEGR`, `Cscrplayers`.
- CSCRP reads its inputs itself from `DSSAT48.INP` with the `XREAD*` routines of
  `Utilities/CSREADS.for`, and reads the ecotype and species files with `ECREAD*` and
  `SPREAD*`. A few "experimental controls" (`PHASE`, `PHINT`) are read from the FileX directly.
  It writes its own `Evaluate.OUT` and `OVERVIEW.OUT` part and computes its own environment and
  stress summaries: `OPSUM` skips `Evaluate.OUT` and `EnvSum.OUT` for CSCRP
  (`Utilities/OPSUM.for`, the `CASE('CSCER', 'CSCRP', ...)` branches), as for CSCER.

### Exploratory DSSAT run (2026-12-18)

Before writing this plan, the five wheat and barley experiments distributed with DSSAT were run
with `dscsm048 CSCRP048 A <file>` in the `dssat-csm-ref:4.8.6.4` image, in a scratch folder
(nothing was kept). Findings:

- All **41 treatments** run (`KSAS8101` 6, `SWSW7501` 14, `RORO7401` 8, `IEBR8201` 4,
  `MTBO7701` 9). Every cultivar of those experiments exists in `WHCRP048.CUL` or
  `BACRP048.CUL` (`IB0488`, `IB1015`, `IB1500`, `IB0101`, `IB0102`, `IB0030`).
- With `VBOSE = A`, CSCRP writes `PlantGro.OUT` (49 columns), `PlantN.OUT` (32),
  `PlantGr2.OUT` (29), `PlantGrf.OUT` (28), `Phases.OUT` (13), `Phenols.OUT` (11),
  `Phenolm.OUT` (10), `Plantsum.OUT` (49), `Plantres.OUT` (36), `Plantrem.OUT` (36),
  `Plantera.OUT` (38), `Plantert.OUT`, `Leaves.OUT` (13), `Evaluate.OUT` (47), `Measured.OUT`
  and its part of `OVERVIEW.OUT`. `Phases.OUT`, `Phenols.OUT` and `Phenolm.OUT` have no CSCER
  counterpart in cropsimpy yet.
- It also leaves an empty `Measured.out` beside `Measured.OUT`: `CRP_Output` opens the file
  under two spellings, which on a case-sensitive file system are two files.
- `WARNING.OUT` holds CSCRP messages on every run: "Photosynthesis method C not an option
  Changed to R (RUE)" (all distributed experiments have `PHOTO = C`), "Seed reserves all used
  but leaf number only 3.x", "Final senescence trigger(Water)" and "(Nitrogen)", "Could not
  find T-file", "Pc difference between final,time-course yields", "Time-course data used for
  TNUMAMM" and "ProductNo/area/ShootNo used for H#GMM".

## 3. Fortran sources and their mapping

### 3.1 Files

| File (v4.8.6.4)                       | Lines | Contents                                                     |
| ------------------------------------- | ----: | ------------------------------------------------------------ |
| `Plant/CROPSIM/CSCRP_Interface.for`   |   248 | `CSCRP_Interface`: CSM types to CSCRP arguments and back      |
| `Plant/CROPSIM/CSCRP.for`             |   910 | `CSCRP` (phase dispatch), `CSCRPROOTWU`, `Cscrplayers`, `EVAPO` |
| `Plant/CROPSIM/CRP_First_Trans_m.for` | 2,043 | The module of ~1,480 shared variables, `clear_CRP_First_Trans_m` |
| `Plant/CROPSIM/CRP_RunInit.for`       |   421 | `RUNINIT`: output file names and headers                      |
| `Plant/CROPSIM/CRP_VarInit.for`       |   647 | Variables set at the start of each season                     |
| `Plant/CROPSIM/CRP_SeasInit.for`      | 2,531 | `SEASINIT`: experiment, genotype, defaults, derived coefficients |
| `Plant/CROPSIM/CRP_Growth.for`        | 2,445 | `RATE`                                                        |
| `Plant/CROPSIM/CRP_Integrate.for`     | 1,610 | `INTEGR`                                                      |
| `Plant/CROPSIM/CRP_Output.for`        | 3,511 | `OUTPUT` and `SEASEND`: every file of section 5.6             |
| `Utilities/CSDISEASE.for`             |   772 | `Disease`: three leaf diseases                                |
| `Utilities/CSUTS.for`                 | 3,115 | Shared CROPSIM utilities (subset used, see 3.3)               |
| `Utilities/CSREADS.for`               | 4,627 | `XREAD*`, `CUREAD*`, `ECREAD*`, `SPREAD*`, `AREAD*` (subset used) |

The CROPSIM folder alone is 14,366 lines, against 10,273 for `CERES-Wheat_Barley`, which became
4,836 lines of Python in `crops/cscer/`.

### 3.2 Crop model routines

"New" is code to write; "reuse" is code that exists in cropsimpy and is called as it is;
"adapt" is existing code that needs a change.

| Fortran routine | What it does | cropsimpy target | Status |
| --------------- | ------------ | ---------------- | ------ |
| `plant.for`, `CASE('CSCRP')` | Calls the interface; `KTRANS = KSEVAP = KEP` at `SEASINIT`; `XHLAI = XLAI` only at `INTEGR` (CSCER also sets it at `SEASINIT`) | `crops/codes.py`: `"CSCRP": ("WH", "BA")` in `PORTED_MODEL_CROPS` (`DSSAT_MODEL_CROPS` already pairs `CSCRP` with both crops). `crops/plant.py`: the `CSCRP` branch of the set-up of `Plant` and the exchange with SPAM, soil and management | adapt |
| `CSCRP_Interface` | Unpacks `CONTROL`, `ISWITCH`, `SOILPROP`, `WEATHER`; `GET`s fertilizer, irrigation, drainage, runoff, N fluxes, mineralization, `EO`, `EP`, `ET`, `UH2O`; `DEWDUR = 12`, `PARIP = PARIPA = -99`; `XLAI = CAID` (canopy, not leaf, area index); `MDATE` and `YREND` when stage 11 is reached; senesced matter as `(SENCALG + RESCALG) / 0.40` every `INTEGR`; harvest residues moved from `SENESCE` to `HARVRES` on `YREND`; the CENTURY warning under the key `"WHCER "` | `crops/cscrp/model.py` (`Cscrp`) | new |
| `CSCRP` | Phase dispatch; `EXCODEPREV`, `DYNAMICPREV`, `SEASENDOUT`; `Disease` when `ISWDIS` has one or two characters and its last one is not `N`; `Cscrplayers` in `INTEGR` once there are leaves | `crops/cscrp/model.py` | new |
| `CRP_First_Trans_m`, `clear_CRP_First_Trans_m` | Shared state | `crops/cscrp/state.py` (`State`), `crops/cscrp/saved.py` (what a run keeps from the run before, derived as for CSCER) | new |
| `CRP_RunInit` | Output file names (`FNAME = Y` gives `<EXCODE>.OP2` and `.OPF` for `PlantGr2` and `PlantGrf`), headers of the first run | `crops/cscrp/init.py` | new |
| `CRP_VarInit` | Season variables | `crops/cscrp/init.py` | new |
| `CRP_SeasInit` | Experiment inputs (planting, harvest, fertilizer, water table, diseases, methods, names); genotype file names and version check (`FVCHECK`); cultivar, ecotype and species coefficients with the cultivar → ecotype → species fallback; defaults; phase durations from `PHINT` when missing; thresholds; seed dormancy; derived coefficients; initial seed, shoot and root states; `WTDEP` from the water module; run descriptors | `crops/cscrp/inputs.py` (an `Inputs` data class filled from `Experiment`, as `cscer.Inputs`) and `crops/cscrp/init.py` | new |
| `CRP_Growth` | Planting day (fixed or automatic), weather equivalents, leaf and canopy resistances, the ET comparison (five `EVAPO` calls) and canopy temperature, germination, emergence, vernalization and its loss, cold hardening and its loss, development units by phase with `TFAC4`, the Aitken final leaf number, leaf appearance, seed reserves, removal by grazing and cuts, water, N, reserve, temperature and VPD factors, leaf expansion by cohort, cold kill of leaves, tillers and plants, leaf senescence (final, injury, water or N, tiller death, low light), stem senescence, photosynthesis by method `R`, `M` or `I`, CO2 response, partitioning to stem and chaff, grain set, number and size (`G#RF`, `G#RT`, `GWTAF`, `GWTAT`, `TKGF`), grain growth (lag, linear, end), stem, height, reserves and overflow, tillering, root depth and root weight by layer, root senescence, N demand, uptake (`RNUMX` method) and distribution, remobilization, minimum grain N, senesced matter to the soil, the establishment flag | `crops/cscrp/growth.py` | new |
| `CRP_Integrate` | States; leaf positions and cohorts (senesced, grazed, harvested); stages (primary and secondary, Zadoks); vernalization and hardening; N concentrations; harvest and failure decisions (`HARVS` `A`, `D`, `G`, `M`, `R`; 90 days after maturity; crop failure); weights for output; residues at harvest (surface and soil); cumulatives, extremes, season and monthly means; planting date relative to emergence | `crops/cscrp/integrate.py` | new |
| `CRP_Output` | Every file of section 5.6, `SUMVALS` (37 values) | `crops/cscrp/output.py` and `Cscrp.daily_output` | new, with the structure of `cscer/output.py` |
| `CSCRPROOTWU` | The crop's own root water uptake: `SWCON1`, `SWCON2`, `SWCON3`, the excess-water factor, `MEWNU = W` or `B` | `crops/cscrp/rootwu.py` | new; only reached in stand-alone CROPSIM (section 5.8) |
| `Cscrplayers` | Leaf area by canopy layer (`CHT%`, `CLA%`), `LAIL`, `LAILA`, `LAIA` | `crops/cscrp/layers.py` | new |
| `EVAPO` | Penman, Penman–Monteith, Priestley–Taylor (the CROPSIM variant, not the 1972 formula) and energy-budget evaporation; the iterative canopy temperature (`TASKFLAG = 'C'`); `RATM` stored between calls | `crops/cscrp/evapo.py` (separate from `cropsimpy.spam.pet`) | new |
| `Disease` (`CSDISEASE.for`) | Three leaf diseases: favourability, initiation on a date or automatic, latent and sporulating periods, pustules, infected area by leaf (`LAPP`), control applications; `LEAVESDI.OUT` and `DISEASE0.OUT` to `DISEASE5.OUT` | `crops/csdisease.py`, shared with a future CSCAS | new |

### 3.3 Utilities

| Fortran | Used for | cropsimpy | Status |
| ------- | -------- | --------- | ------ |
| `TFAC4`, `YVALXY`, `YVAL1` (`CSUTS.for`) | Temperature factors, table interpolation | `crops/csuts.py` | reuse |
| `CSYVAL`, `CSVPSAT`, `CSIDLAYR`, `CSYDOY`, `TL10FROMI`, `CSCLEAR5`, `CSUCASE` | Interpolation, vapour pressure, layer of a depth, dates, text | `crops/csuts.py` | new |
| `CSOPLINE`, `CALENDAR`, `DAPCALC` | Output formatting and dates | now in `crops/cscer/output.py`: move to `crops/csuts.py` and import from both models | adapt |
| `CSTIMDIF` | Days between dates | `core/dates.py` (`cstimdif`), also a copy in `cscer/output.py` | reuse; remove the copy |
| `VPSLOP` | Slope of saturated vapour pressure (`EVAPO`) | `weather/weathr.py` (`vpslop`, `vpslop_real`) | reuse |
| `XREADC/I/R/T`, `XREADCA/IA/RA` | Experiment inputs from `DSSAT48.INP` | `management.Experiment` and the `Inputs` data class | adapt: reproduce what each field is when missing (-99, blank) |
| `CUREADR/C`, `ECREADR`, `SPREADR/C/RA/CA` | Genotype coefficients by header code | `io/genotype.py`, `crops/genotype.py` | adapt (section 5.3) |
| `AREADR`, `AREADI` | FileA values | `io/observed.py` (`read_observed`) | reuse |
| `FVCHECK`, `FINDDIR`, `GETLUN`, `Y4K_DOY`, `YR_DOY`, `LTRIM`, `GETSTR*` | Files and dates | `core.dates`, nothing for file units | reuse where needed |
| `HEADER` (`OPHEAD.for`) | Header of each run in `OVERVIEW.OUT` | `core/overview.py`, `core/reports.py` | reuse; add the CSCRP cultivar lines of `OPHEAD` (`VREQ VBASE VEFF PPS1 PPS2 P1 ... P8`, `GNOWT GWTS SHWTS PHINT LA1S LAFV LAFR`) |
| `IPVAR` (FORMAT 810) and `OPTEMPXY2K` (FORMAT 164) | The cultivar line read from the `.CUL` and written to `DSSAT48.INP` | new helper beside the CSCER one that rounds the cultivar coefficients | new |
| `WARNING`, `INFO` | Messages | `core/messages.py` | reuse |
| `SUMVALS`, `OPSUM` | `Summary.OUT` | `crops/summary.py`, `core/outputs.py` (`_OWN_EVALUATE` already lists CSCRP) | adapt |

### 3.4 Shared CSM modules

CSCRP exchanges the same things as CSCER with the rest of CSM, so the shared modules are reused
as they are. What changes is the wiring in `crops/plant.py` and `core/simulation.py`.

| Module | Reused for | Expected change |
| ------ | ---------- | --------------- |
| `cropsimpy.spam` | Potential ET, soil evaporation, transpiration and root water uptake (`EOP`, `TRWUP`, `UH2O` with CSCRP's `RLV`, `RWUMX`, `PORMIN`, `KCAN`, `KEP`), soil temperature, snow | None expected; the canopy height unit (cm, as CSCER) and `XLAI = CAID` go through `plant.py` |
| `cropsimpy.soil` | Water balance, N (`NO3`, `NH4`, uptake `UNO3`, `UNH4`), CERES and CENTURY organic matter, residues, tillage, flood, GHG, `SOILDYN` | None expected; senesced matter and harvest residues arrive as CSCER's do |
| `cropsimpy.management` | Planting, irrigation, fertilizer, residues, harvest (`HARVFRAC`, `YREND`), tillage, chemicals | `plant.py` builds `cscrp.Inputs` from these levels, as it builds `cscer.Inputs` |
| `cropsimpy.weather` | Daily weather, `TAIRHR`, `TDEW`, `WINDSP`, `CLOUDS`, `DAYL`, CO2 | None expected |
| `cropsimpy.core` | Phases, sessions (seasonal, sequence, forecast), output switches, `Summary.OUT`, `OVERVIEW.OUT`, messages | `outputs.py`: the CSCRP files (`Phases.OUT`, `Phenols.OUT`, `Phenolm.OUT`, disease files) in `OUTPUT_FILES` and in the switch rules |

## 4. Package layout

One Python module per Fortran file, as in `crops/cscer/`, so the two can be read side by side:

```text
src/cropsimpy/crops/cscrp/
    __init__.py      # docstring: CROPSIM-CSCRP, Fortran sources
    state.py         # CRP_First_Trans_m
    saved.py         # what a run keeps from the run before
    inputs.py        # the inputs CRP_SeasInit reads with XREAD*
    init.py          # CRP_RunInit, CRP_VarInit, CRP_SeasInit
    growth.py        # CRP_Growth
    integrate.py     # CRP_Integrate
    output.py        # CRP_Output
    model.py         # CSCRP_Interface and CSCRP
    rootwu.py        # CSCRPROOTWU
    layers.py        # Cscrplayers
    evapo.py         # EVAPO
src/cropsimpy/crops/csdisease.py   # Utilities/CSDISEASE.for
src/cropsimpy/crops/csuts.py       # Utilities/CSUTS.for (extended)
```

`CRP_Growth` and `CRP_Integrate` are long. If one Python module becomes unreadable, split it
along the comment banners of the Fortran (phenology, leaves, photosynthesis, grain, roots,
nitrogen) and keep the call order of the original in one driver function.

## 5. Everything CSCRP can use

### 5.1 Experiment inputs that CSCRP reads itself

| Field(s) | Branches to port |
| -------- | ---------------- |
| `PLANT` | `R` (reported date `PDATE`), `A` and `F` (automatic: `PFRST`, `PLAST`, `PH2OL`, `PH2OU`, `PH2OD`, `PSTMX`, `PSTMN`; forced at the end of the window); `IDATE` (start at the first irrigation) and `EDATE` (start at emergence) |
| `PPOP`, `PPOE`, `PLRS`, `PLDP`, `PLWT`, `PAGE`, `SPRL`, `PLPH`, `PLME` | Population, row spacing, depth, seed rate (seed reserves), age, sprout length, plants per hill, method |
| `HARVS`, `HDATE`, `HPC`, `HBPC` | `A`, `D`, `G`, `M`, `R`; the final harvest's product and by-product percentages; under CSM `HARVFRAC` replaces them (`FILEIOT` is `DS4`) |
| `HOP`, `HAMT`, `CWAN`, `LSNUM`, `LSWT` (up to 20 events) | Harvest operations: final (`F`) and grazing or cuts (`G`) with amount, canopy weight left, leaf number and weight left |
| `FERTI`, `FDATE`, `FAMN` | N applied during the cycle, for the outputs |
| `ICWD` and `WTDEP` | Water table depth (initial, and from the water module) |
| `DISES` (`ISWDIS`) | `N`; `Y` (growth factors 1 for the three diseases); `R` with `D1DAT`..`D3DAT`, `D1GF`..`D3GF`, `D1FFR`..`D3FFR`, `DCDAT`, `DCDUR`, `DCFAC`, `DCTAR`; longer strings (one digit per disease, half-written in the Fortran) |
| `PHOTO` (`MEPHS`) | `R` (PAR use efficiency), `M` (Monteith resistances), `I` (internal CO2); any other value, the `C` of every distributed experiment among them, becomes `R` with a warning |
| `MEWNU` | `R`, `W`, `B`, `N` (water uptake method, used by `CSCRPROOTWU`) |
| `METHODS` (`MEEXP`) | `E` adds `EXPERIMENTAL` to the run name |
| `PHASE`, `PHINT` from the FileX | `CFLPHASEADJ` (default `Y`) and `CFLPHINTADJ` (default `N`) |
| `ENAME`, `EXPER`, `TNAME`, `SNAME`, `CR`, `INGENO`, `CNAME`, `ECO#`, `FNAME` | Names in the outputs; `FNAME = Y` renames `PlantGr2` and `PlantGrf` |

### 5.2 Run control and sessions

- Run modes: CSCRP branches on `RNMODE` in `CRP_Growth` (`F`, `Q`, `N`, `Y`), `CRP_SeasInit`
  (`G`, `T`: genotype modes skip `FVCHECK` and change the cultivar path) and `CRP_Output`
  (`E`, `G`). Port them all, and run CSCRP in every run mode that cropsimpy supports
  (`simulate`, `simulate_treatments`, `simulate_seasons`, `simulate_sequence`,
  `simulate_forecast`).
- Session state: what CSCRP keeps from one run to the next (`saved.py`), the headers written
  only by the first run, `EXCODEPREV`, `CUDIRFLPREV`, `IDETGNUM`, and the start-of-run
  `tfdnext` noted in the header comments of `CSCRP.for`.
- **Genotype lookup by model, not by crop.** `core/session.py::_genotype` returns the genotype
  of a treatment by its crop code alone (or passes only the cultivar entry to a callback). With
  two wheat models that is wrong: the same cultivar has another ecotype in each model's files.
  `IB0488` (NEWTON) belongs to ecotype `USWH01` in `WHCER048.CUL`, `DFAULT` in `WHAPS048.CUL`
  and `US0001` in `WHCRP048.CUL` (checked). The model must be resolved first (`SMODEL`, the
  command-line equivalent, the default), and the cultivar, ecotype and species looked up for that
  model. `shared-ceres-and-dispatch` keys the lookup by model: `run_model(experiment, entry,
  model=None)` in `core/session.py` resolves the model of a treatment with `crop_model`, and
  `_genotype` takes the genotype given for `(crop, model)` (`("WH", "CSCRP")`) first, then the
  one given for the crop (`"WH"`); a genotype function may take `(entry, model)`. Its test
  `test_two_treatments_of_one_cultivar_take_the_genotype_of_their_own_model`
  (`tests/test_model_dispatch.py`) already checks the lookup for NEWTON in WHCER, WHAPS and
  WHCRP, with the two unported models patched into `PORTED_MODEL_CROPS`. This port adds the
  end-to-end test, shared with PR 15 (NWheat) and PR 16 (IXIM): two treatments of one session
  with the same crop and cultivar code and different `SMODEL` (`CSCER048` and `CSCRP048`), each
  run against DSSAT with its own genotype, and a third without `SMODEL` that keeps the CERES
  default.
- The harvest date of seasonal and sequence runs (`CRP_SeasInit`, "Upgrade harvest date for
  seasonal and sequential runs"; `HARVS = D` in days after planting).

### 5.3 Genotype coefficients

- **Cultivar** (20 coefficients): `P1`..`P8`, `VREQ`, `VBASE`, `VEFF`, `PPS1`, `PPS2`,
  `PHINT`, `LA1S`, `LAFV`, `LAFR`, `SHWTS`, `G#WTS`, `GWTS`. **CSCRP reads them from
  `DSSAT48.INH`, not from `DSSAT48.INP`.** `CRP_RunInit.for:121-130` replaces the final `P` of
  the input file name with `H` and sets `FILEIOT = 'DS4'`, so every `XREADR` reads the `.INH`
  file. In `KSAS8101` (verified) its cultivar header and the 20 values of NEWTON are lines 46
  and 47 of `DSSAT48.INH`:

  ```text
  @C  CR INGENO CNAME...   ECO#    P1    P2    P3    P4    P5    P6    P7    P8  VREQ VBASE  VEFF  PPS1  PPS2 PHINT  LA1S  LAFV  LAFR SHWTS G#WTS  GWTS
    1 WH IB0488 NEWTON   US0001 400.0  71.0 214.0 190.0  50.0  20.0 130.0 370.0  25.0   0.0  1.00  75.0   0.0  95.0   2.0  0.25  0.00  3.20  22.0  30.0
  ```

  That row, and the values `XREADR` returns from it, are the rounding reference of M0, not the
  `.CUL` and not `DSSAT48.INP` (whose `*CULTIVARS` section holds only the crop, the cultivar
  code and its name). Values with more decimals than the `.INH` row prints may reach the model
  rounded (for example `VREQ = .0187` of `AW0071`): confirm each with the row and an
  instrumented print before reproducing it. Include a code that the `.INH` row does not carry,
  so that the fallback to the cultivar file (`CUREADR`, then the ecotype and the species) is
  tested too. Besides the 20, `CRP_SeasInit` asks the cultivar level for about 40 more codes
  (`VREQX`, `VREQN`, `VEFFX`, `PPS3`..`PPS9`, `PPEXP`, `PPFPE`, `P9`, `P1L`..`P9L`, `LLIFA`,
  `STFR`, `LAXS`, `SLAS`, `NFPU`, `NFPL`, `NFGU`, `NFGL`, `RDGS`, `RLWR`, `PARUE`, `PARU2`,
  `TDFAC`, `TDSF`, `GWTAT`, `GWTAF`, `G#RF`, `G#RT`, ...), which a `.CUL` may carry and which
  otherwise fall back to the ecotype or the species. Port every one of them.
- **Ecotype** (26 columns in `WHCRP048.ECO`, 32 in `BACRP048.ECO`): `PARUE`, `PARU2`, `PHL2`,
  `PHF3`, `SLAS`, `LSENI`, `LSPHS`, `LSPHE`, `TIL#S`, `TILPE`, `TIFAC`, `TDPHS`, `TDPHE`,
  `TDFAC`, `TDSF`, `RDGS`, `HTSTD`, `AWNS`, `KCAN`, `RS%A`, `GN%S`, `GN%MN`, `GM%H`, `TKFH`,
  `SSPHS`, `SSPHE`, and in barley `GWTAF`, `GWTAT`, `G#RF`, `RTNUP`, `NUPNF`, `NUPWF`.
  `CRP_SeasInit` also asks the ecotype for `TIPHS`, `PPS2`, `PHL1`, `PHF2`, `SWFRX`,
  `SWFRN`, `SWFNL`, `SWFXL`, `SLACF`, `G#RT`, `LA1S`, `LAXS`, `LAFV`, `LAFR`, `NFGU`, `NFGL`,
  `NUPCF`, `NO3MN`, `NH4MN`: a coefficient missing from the ecotype falls back to the species
  (and some from the cultivar to the ecotype).
- **Species** (about 150 codes, `SPREADR`/`SPREADRA`): principal and secondary stage tables,
  phase durations (`PGERM`, `PEMRG`, `P0`, `P9`), photoperiod and vernalization, roots, leaves,
  canopy layers (`CHT%`, `CLA%`), transmission, tillers, reserves, stem and chaff, grain, seed,
  CO2 (`CO2RF`, `CO2F`, and `CO2CC`, `CO2EX`, `PARFC` "for comparison"), partitioning, cold
  kill and hardening, the four-point temperature responses (`RRATE`, `TRGEM`, `TRDV1`..`TRDV8`
  with the fallback chain `TRDV2 = TRDV1`..., `TRLFG`, `TRPHS`, `TRVRN`, `TRHAR`, `TRGFW`,
  `TRGFN`), resistances (`RATM`, `RCROP`, `EORAT`), water uptake (`RWUPM`, `RWUMX`), water
  and N stress thresholds, N uptake and concentrations, the diseases (`DI_NAME`, `DAPX`,
  `DLDUR`, `DSDUR`, `DDEWN`, `DINMX`, `DITYP`, `TBASE`, `TOPT1`, `TOPT2`, `TTOP`, `TKILL`,
  `DINCO`, `DIFFR`) and the `!*EVAPOTRANSPIRATION` section that `PLANT` reads.
- Reader quirks to reproduce, found while planning:
  - `BACRP048.ECO` names its tillering column `TIPHE`, but `CRP_SeasInit` asks for `TILPE`:
    barley never reads that column and takes `TILPE` from the species file.
  - `BACRP048.SPE` has a second `@RRATE` header whose data lines are commented out, and its
    first header has 14 columns (`xRGFW`, `xRGFN`) against 11 in wheat. Find what `SPREADRA`
    returns in each case and test it.
  - `CSREADS` finds a value by its header code and a level; the existing `.SPE` reader
    (`io/genotype.py`, "the CSCER/CSCRP layout") must be checked against every code that
    `CRP_SeasInit` reads, value by value, before any growth code is written.

### 5.4 CSM options outside the crop

Every option that CSCER supports in cropsimpy must also run with CSCRP and match DSSAT, since
CSCRP sits on the same soil, SPAM, weather and management modules: water and nitrogen switches,
`MESOM` `G` and `P` (CENTURY, with the warning that `CSCRP_Interface` writes), `MESEV`, `INFIL`,
`EVAPO` (every PET method, including those that raise in cropsimpy today), `METMP`, `MEGHG`,
`NSWIT`, `CO2` (`M`, `W`, `D`), environmental modifications, irrigation (every method and the
automatic ones), fertilizers, residues and organic fertilizers, tillage, flooded fields,
water tables and tile drains, plastic mulch, soil analyses, generated weather (`WTHER` `W`,
`S`, `G`), weather files that end early or have missing records, and `FROPT`.
`PHOSP` and `POTAS`: CSCRP has no plant P or K; run DSSAT with each switched on and reproduce
what it does (warning, ignore, or stop).

### 5.5 Diseases

CSCRP, unlike CSCER, has a leaf disease routine: with `DISES = Y` or `R`, `CSCRP` calls
`Disease` every phase, and `Plantsum.OUT` has the columns `D1INI`, `D2INI`, `D3INI`. `Disease`
reads its parameters from the species file, initiates each disease on a fixed date (`R`) or
when the favourability sum passes `DIFFR`, and changes the infected (`LAPP`) and senesced
(`LAPS`) leaf area that the crop uses. The generic pest module (FileT damage) is not called for
CSCRP in `plant.for`.

**The stock executable never completes a disease run.** In a fresh process, `DISES = Y` and
`DISES = R` in each of the five distributed experiments (ten runs, `dscsm048 CSCRP048 A`,
verified) stop at `CSDISEASE.for:292` with `Fortran runtime error: Cannot open file '': No such
file or directory` and exit code 2, before `Summary.OUT` is written. `CSCRP.for:260` calls
`Disease` when `LENDIS` (set from `ISWDIS` in `CRP_SeasInit.for:178`) is 1 or 2 and the last
character is not `N`, but `Disease` sets the file name `FNAMELF` (`'LEAVESDI.OUT'`, line 210)
only in its `RUNINIT` branch. At `RUNINIT` the gate is still closed, because `LENDIS` is set
later, in `SEASINIT`, so that branch never runs, and the first season's `OPEN` at line 292
gets a blank name.

So:

- These ten runs are kept as regression cases (`tests/data/cscrp/dises_*`): cropsimpy stops
  where DSSAT stops, with the same message, and writes the files DSSAT wrote before the stop. It
  never claims end-to-end parity for a disease run.
- The disease equations are still ported (`crops/csdisease.py`) and validated, but against a
  separately identified instrumented driver: the v4.8.6.4 `Disease` routine compiled in the
  reference image with `FNAMELF` set before the first `OPEN`, and nothing else changed. Its
  patch, inputs and printed outputs are kept under `tests/data/cscrp/units/disease/` and labelled
  in `tests/data/README.md` and in the tests as outputs of a modified DSSAT-CSM, never as the
  reference of a run.
- `core/simulation.py` must tell CSCER from CSCRP for `DISES`: CSCER takes the option and
  simulates no damage (on `main` since PR 13 and `claude/plagas-trigo-cebada`); CSCRP with
  `DISES` other than `N` reproduces the stop above. That check is in a shared file: it lands
  after `shared-ceres-and-dispatch`, in this port's own commit.

### 5.6 Output files and variables

Every column of every file, as `CRP_Output` writes it, by the output switches:

| File | Columns | Written when |
| ---- | ------: | ------------ |
| `PlantGro.OUT` | 49 | `GROUT` ≠ N and `VBOSE` ≠ 0, or `VBOSE = A` |
| `PlantN.OUT` | 32 | the same, with `NITRO = Y` |
| `PlantGr2.OUT` (`<EXCODE>.OP2` with `FNAME = Y`) | 29 | the same |
| `PlantGrf.OUT` (`<EXCODE>.OPF`) | 28 | the same |
| `OVERVIEW.OUT` (CSCRP part) | text | `OVVEW = Y`, or `VBOSE = A` |
| `Evaluate.OUT` | 47 | `OVVEW` `Y` or `E`, or `VBOSE = 0` |
| `Measured.OUT` (and the empty `Measured.out`) | FileT | `GROUT` ≠ N with `OVVEW`, or `VBOSE = A` |
| `Plantsum.OUT` | 49 | `SUMRY` ≠ N and `VBOSE` ≠ 0, or `VBOSE = A` |
| `Leaves.OUT`, `Phases.OUT` | 13, 13 | `VBOSE` `Y`, `D` or `A` |
| `Phenols.OUT`, `Phenolm.OUT`, `Plantres.OUT`, `Plantrem.OUT` | 11, 10, 36, 36 | `VBOSE = D` with `OVVEW` ≠ N, or `VBOSE = A` |
| `Plantera.OUT`, `Plantert.OUT` | 38, by FileT | `VBOSE = A` |
| `LEAVESDI.OUT`, `DISEASE0.OUT`..`DISEASE5.OUT` | — | `Disease`, when it runs (to be inventoried in M6) |
| `Summary.OUT` | 37 values from `SUMVALS` | by the switches of `OPSUM` (`OPSUM.for:588-626`), not always; see below (`ADAT`, `MDAT`, `DWAP`, `CWAM`, `HWAM`, `HWAH`, `BWAH`, `HWUM`, `H#AM`, `H#UM`, `NUCM`, `CNAM`, `GNAM`, `PWAM`, `LAIX`, `HIAM`, the 12 productivities, `EDAT`, `NDCH`, `TMINA`, `TMAXA`, `SRADA`, `DAYLA`, `CO2A`, `PRCP`, `ETCP`) |
| `WARNING.OUT`, `INFO.OUT` | messages | every `CALL WARNING(...,'CSCRP',...)` (about 60 sites) and the reader messages |

Which files exist depends on the switches, and the tests check presence and absence as well as
values. Verified with `KSAS8101` treatment 3 and `CSCRP048`:

| Switches | Seasonal files written | Not written |
| --- | --- | --- |
| Distributed (`SUMRY = Y`, `FMOPT = A`) | `Summary.OUT`, `Plantsum.OUT`, `Evaluate.OUT`, `OVERVIEW.OUT` | `EnvSum.OUT` |
| `FMOPT = C` | `summary.csv`, `Version.OUT`, the CSV files of the soil and weather (`et.csv`, `soilwat.csv`...), `PlantGro.OUT` and the other CSCRP text files | `Summary.OUT` |
| `SUMRY = N` | `EnvSum.OUT`, the daily files (`PlantGro.OUT`...) | `Summary.OUT`, `Plantsum.OUT` |

`VBOSE = 0` and `A` are meta switches (section "IDETL" of `CRP_Output`). Also the variables
CSCRP hands to CSM every day (`XLAI`, `CANHT`, `KCAN`, `KEP`, `RLV`, `RWUMX`, `PORMIN`,
`NSTRES`, `UNO3`, `UNH4`, `SENESCE`, `HARVRES`, `STGDOY`, `MDATE`) are compared through the
coupled files (`SoilWat.OUT`, `ET.OUT`, `SoilNi.OUT`, `SoilOrg.OUT`, the balances).

Whether CSCRP writes any comma-separated file with `FMOPT = C` (`CRP_Output` has no `FMOPT`
code) is to be checked with a reference run; the files of the shared modules are written as now.

### 5.7 Messages and quirks to reproduce

Reproduce, with a comment naming the Fortran, at least: `XLAI = CAID`; the C → dry matter
factor 0.40 every `INTEGR`; the CENTURY warning under `"WHCER "`; `PHOTO` falling back to `R`;
the two spellings of `Measured.OUT`; the barley `TIPHE`/`TILPE` mismatch; the "LAH" temporary
code paths that are active (for example the grazing test block in `CRP_SeasInit`, inactive
because `tvi1` is 0 in both branches, and the height increase on the emergence day); values
not reset between runs.

### 5.8 Paths DSSAT-CSM does not reach

Some code runs only in stand-alone CROPSIM, when the input file is not a `DS*` file:
`CSCRPROOTWU`, the crop's own `EOP`, the genotype file paths (`FINDDIR`) and the reading of
the cultivar straight from the `.CUL` with `CUREADR`/`CUREADC`. Some inputs may never reach
CSCRP through `DSSAT48.INP` (the harvest operations `HOP`/`HAMT`/`CWAN`/`LSNUM`/`LSWT`, the
`DISES = R` dates and factors, `MEWNU`). Milestone 0 establishes, with an instrumented DSSAT
build, which fields arrive and with what values.

The rule is the same for these paths: port them and validate them against DSSAT-CSM. Where no
experiment file can reach a branch, validate the routine itself: a small Fortran driver,
compiled in the `dssat-csm-ref:4.8.6.4` image against the v4.8.6.4 sources, calls the routine
with chosen inputs and prints its outputs; the driver, its inputs and its printed outputs are
kept under `tests/data/cscrp/units/` and documented in `tests/data/README.md`, as the
`SOILDYN` print of `ksas8101_lowoc_trt6` is today.

## 6. Order of work and milestones

Each milestone ends with its reference runs committed, its tests green on both engines (with
the native extension and with `CROPSIMPY_DISABLE_NATIVE=1`), `ruff check` and `ruff format`
clean, and the README status updated. All commands run in containers (`python:3.13-slim` and
the DSSAT image), never on the host.

### M0. Groundwork

1. Model selection: `"CSCRP": ("WH", "BA")` in `PORTED_MODEL_CROPS`, the one place where a
   port registers its model (it also keeps the soil of both crops in REAL, as today). Then
   `crop_model` and `model_name` give `CSCRP048` for `SMODEL = CSCRP048`, and `CSCRP048` on
   the command line (`model=`) for an experiment that names no valid model; a CSCRP run raises
   `NotImplementedError` until M1. Until that line is added, `crop_model` already refuses
   `CSCRP` explicitly and never runs CSCER in its place.
2. Genotype files: `shared-ceres-and-dispatch` already copies `WHCRP048.CUL`/`.ECO` and
   `BACRP048.CUL`/`.ECO` to `tests/data/inputs/` and lists them in `NOTICE`; this port adds
   `WHCRP048.SPE` and `BACRP048.SPE` to both. Check `Cultivar.from_cul`, `Ecotype.from_eco` and `Species.from_spe` against
   every code `CRP_SeasInit` reads (section 5.3), including the barley quirks; `Cultivar`
   rounding as `DSSAT48.INP` carries it.
3. Instrumented DSSAT build (only in a scratch image, never committed as a binary): print the
   values CSCRP receives from `XREAD*`, `CUREAD*`, `ECREAD*`, `SPREAD*` for each reference
   experiment. Record the findings in the docstrings of `inputs.py`.
4. `state.py` from `CRP_First_Trans_m` and `clear_CRP_First_Trans_m`; `inputs.py`; `init.py`
   (`CRP_RunInit`, `CRP_VarInit`, `CRP_SeasInit`) with the derived coefficients compared
   against the instrumented print.
5. Move `csopline`, `calendar`, `dapcalc` from `cscer/output.py` to `crops/csuts.py`; add the
   other utilities of section 3.3. CSCER tests stay green.

### M1. Potential production (`WATER = N`, `NITRO = N`)

Phenology (germination, emergence, vernalization, photoperiod, development units, stages,
Aitken leaf number, `CFLPHASEADJ`, `CFLPHINTADJ`), leaf appearance and expansion by cohort,
tillers, photosynthesis method `R`, CO2, partitioning, stem and chaff, grain set and growth,
reserves, seed reserves, roots, height, cold hardening and cold kill, senescence that does not
depend on water or N, harvest at maturity. Validate `PlantGro.OUT`, `PlantGr2.OUT`,
`PlantGrf.OUT` and `Summary.OUT` every day and column.

### M2. Water balance (`WATER = Y`, `NITRO = N`)

Coupling with SPAM (`EOP`, `TRWUP`, `RWUMX`, `PORMIN`, `KCAN`, `KEP`, canopy height), water
stress factors on photosynthesis, growth, tillering, senescence and root growth, the
`EVAPO` comparison and canopy temperature (`TCDIF` of `PlantGrf.OUT`), snow, irrigation.
Validate also `SoilWat.OUT`, `ET.OUT`, `SoilTemp.OUT`, `Weather.OUT` and the water balances.

### M3. Nitrogen (`WATER = Y`, `NITRO = Y`)

N demand, uptake by layer, distribution and remobilization, minimum grain N, N stress, the
senesced and harvested matter to the soil (CERES and CENTURY organic matter), `PlantN.OUT`.
Then the 41 treatments of the five experiments in one session (`*_experiment`), with
`Summary.OUT` and the daily files of every treatment.

### M4. Outputs and messages

`OVERVIEW.OUT`, `Evaluate.OUT`, `Measured.OUT`, `Plantsum.OUT`, `Plantres.OUT`,
`Plantrem.OUT`, `Plantera.OUT`, `Plantert.OUT`, `Leaves.OUT`, `Phases.OUT`, `Phenols.OUT`,
`Phenolm.OUT`; every combination of `GROUT`, `SUMRY`, `OVVEW` (`Y`, `E`, `N`) and `VBOSE`
(`0`, `N`, `Y`, `D`, `A`); `FNAME = Y`; `FROPT`; `FMOPT = C`; FileA and FileT present,
partial or absent; every message of `WARNING.OUT` and `INFO.OUT`.

### M5. Management, methods and environment

Automatic and forced planting, start at irrigation or emergence, every `HARVS`, multiple
harvests, cuts and grazing, `PHOTO` `M` and `I`, `MEWNU`, water table, and the CSM options of
section 5.4 run with CSCRP.

### M6. Diseases and canopy layers

`Disease` with `DISES = Y` and `R`, its files, its effect on leaf area and growth;
`Cscrplayers` (`LAIL`, `LAILA`, `LAIA`).

### M7. Run modes and sessions

Seasonal, sequence (including wheat or barley after maize and soybean, and the La Estanzuela
rotations with `CSCRP048`), forecast, several treatments in one session, `RNMODE` `G` and `T`
where cropsimpy supports them; what a run keeps from the one before.

### M8. Stand-alone paths and closure

`CSCRPROOTWU`, the crop's `EOP`, the other paths of section 5.8, validated with the unit
drivers; a sweep for `NotImplementedError` on CSCRP paths (there must be none); the README,
`CLAUDE.md` scope line, docs and Web IDE (section 9); delete this file.

## 7. DSSAT reference runs

Generated with the `dssat-csm-ref:4.8.6.4` image (built as `tests/data/README.md`,
"Regenerating", says), with `dssat-csm-data` v4.8.6.0 mounted on `/data`. They go in a new
folder, `tests/data/cscrp/`, one subfolder per run, so they are not confused with the CSCER
folders of the same experiments. Each subfolder keeps the experiment file that was run (with
`CSCRP048` in `SMODEL`, so that cropsimpy reads the model from the file), the outputs the tests
compare, `DSSAT48.INP` and `DSSAT48.INH`, and its line in a new `tests/data/README.md`
section ("CROPSIM-CSCRP (`tests/data/cscrp/`)") that says where each file comes from, what
differs from the original, the command and what the run exercises.

```bash
dscsm048 CSCRP048 C KSAS8101.WHX 1   # one treatment
dscsm048 CSCRP048 A KSAS8101.WHX     # the whole experiment, one session
```

| Milestone | Folder(s) | Experiment, treatment, change | Exercises |
| --------- | --------- | ----------------------------- | --------- |
| M1 | `ksas8101_potential_trt1` | `KSAS8101.WHX` 1, `WATER = N`, `NITRO = N` | Winter wheat, vernalization, cold hardening, snow cover |
| M1 | `swsw7501_potential_trt1` | `SWSW7501.WHX` 1, potential | Spring wheat with a low vernalization requirement: `IB1500` MANITOU has `VREQ = 1` and `VBASE = 0`, so it still takes the positive branch of `CRP_Integrate.for:878` |
| M1 | `swsw7501_vreq0_trt1` | The same with `VREQ = 0` in a local `WHCRP048.CUL` | The other branch (`VRNSTAGE = 1`). Verified: it changes the run (`CWAM` 4,292 against 4,339 kg/ha) |
| M1 | `roro7401_potential_trt1` | `RORO7401.WHX` 1, potential | Long season, UK ecotype |
| M1 | `iebr8201_potential_trt1`, `_trt2` | `IEBR8201.BAX` 1 and 2, potential | Barley, two cultivars and ecotypes |
| M1 | `mtbo7701_potential_trt1` | `MTBO7701.BAX` 1, potential | Barley, US ecotype |
| M2 | `ksas8101_water_trt1`, `_trt4`, `_mulch_trt4` | As the CSCER water runs | Rainfed, three irrigations, surface mulch |
| M2 | `swsw7501_water_trt1`, `iebr8201_water_trt1`, `mtbo7701_water_trt1` | As the CSCER water runs | Water stress, severe stress in barley, irrigated barley |
| M3 | `ksas8101_trt1`, `_trt3`, `_trt6`, `iebr8201_trt3`, `ksas8101_urea_trt3` | As the CSCER N runs | N stress, two applications, irrigation, broadcast N, urea |
| M3 | `ksas8101_experiment`, `swsw7501_experiment`, `roro7401_experiment`, `iebr8201_experiment`, `mtbo7701_experiment` | All 41 treatments, `A` mode, daily files and `Summary.OUT` | Every distributed treatment and the runs after the first |
| M3 | `ksas8101_century_trt3`, `iebr8201_century_trt3` | `MESOM = P` | CENTURY coupling and its warning |
| M4 | `ksas8101_vbose_{0,n,y,d,a}_trt3`, `ksas8101_ovvew_e_trt3`, `ksas8101_grout_n_trt3`, `ksas8101_fname_trt3`, `ksas8101_fropt5_trt3`, `ksas8101_csv_trt3`, `ksas8101_sumry_n_trt3`, `ksas8101_filea_trt3` | Output switches, FileA without the treatment, no FileT | Which files CSCRP writes and which it does not (the table of section 5.6), renaming, intervals, measured data |
| M5 | `ksas8101_plant_a_trt3`, `_plant_f_`, `_plant_a_fail_`, `_idate_`, `_edate_` | Automatic, forced, never sown, start at irrigation or emergence | Planting paths |
| M5 | `ksas8101_harvs_{a,d,g,r}_trt3`, `_harvs_multi_` | Every harvest option; several harvest events (if `DSSAT48.INP` carries them, else unit drivers) | Harvest, cuts, grazing |
| M5 | `ksas8101_photo_{m,i}_trt3`, `ksas8101_photo_l_trt3` | `PHOTO` `M`, `I`, and `L` (falls back to `R`) | Photosynthesis methods |
| M5 | twins of the CSCER option runs (`co2_*`, `evapo_*`, `irrig_*`, `ferti_*`, `fert_*`, `resid_*`, `till_*`, `flood_*`, `nswit*`, `metmp_e`, `meghg_1`, `pmulch_*`, `wther_*`, `wx_*`, `sa`, `infil_n`, `lowoc`, water table and drains) | Same changes, with `CSCRP048` | The shared modules under CSCRP |
| M5 | `ksas8101_phosp_y_trt3`, `ksas8101_potas_y_trt3` | `PHOSP = Y`, `POTAS = Y` | What DSSAT does with P and K under CSCRP |
| M6 | `dises_{ksas8101,swsw7501,roro7401,iebr8201,mtbo7701}_{y,r}` | `DISES = Y` and `R`, mode `A`, fresh process | The ten stock stops at `CSDISEASE.for:292` (verified), kept as regression cases |
| M6 | `units/disease` | The instrumented `Disease` driver of section 5.5 | The disease equations, labelled as a modified DSSAT-CSM |
| M7 | `ksas8101_seasonal`, `quky1101_sequence` and following, `estanzuela_cscrp_*`, `ksas8101_forecast` | Seasonal and sequence runs, rotations with `CSCRP048` for the small grain, forecast | Runs after the first, carry-over |
| M8 | `units/cscrprootwu`, `units/evapo`, `units/cscrplayers`, `units/disease`, others found in M0 | Fortran drivers against the v4.8.6.4 sources | Paths no experiment reaches |

Changes to an experiment file are kept minimal and listed in the README line of the folder. If
a run is made and not kept, the README says so, as it does for CSCER today.

## 8. Validation criteria

- Every day and every column of every daily file, and every value of every one-line file, at
  the precision DSSAT printed, **compared strictly**. The current helper of
  `tests/conftest.py` is looser than that: `printed_tolerance` adds `1e-4 * abs(value)` to half
  a unit of the last digit (about 1.05 instead of 0.05 for a printed 10000.0), and
  `differences()` skips text and `******`. The CSCRP tests use the strict comparison shared with
  PR 18 and PR 19: a value agrees only if, formatted with the Fortran format of its column, it
  gives DSSAT's text; dates, identifiers, run and treatment numbers, missing markers (-99) and
  overflow markers are compared as text; and one test shows a difference that the current
  helper accepts (a printed 10000.0 against 10000.9) failing.
- Text (headers of `OVERVIEW.OUT`, messages) is compared exactly, and the presence and absence
  of each output file follows DSSAT's for the switches of the run (section 5.6).
- No loosened tolerance. A difference is a bug until the first day and variable where the two
  differ have been found and explained. Only a difference that cannot be removed (single
  against double precision at a print tie) may be listed in the test by run, day and variable,
  and explained in `tests/data/README.md`.
- The coupled files are compared too (water, N, organic matter, temperature, balances), so a
  crop error that only shows in the soil is caught.
- Both engines, Python 3.11 and 3.13; translated sums with loops, not `sum()`; REAL rounding at
  DSSAT's assignment boundaries with `cropsimpy.core.fortran`, as in `crops/cscer/`.
- Unit drivers (section 5.8) compare every printed output of the routine at full printed
  precision.
- CSCER, CERES-Maize and CROPGRO tests stay green at every commit.

## 9. Web IDE and documentation

- **Docstrings** (the site is built from them): the package and each module name their
  Fortran sources; a short `pyrun` example in `crops/cscrp/__init__.py` (CSCRP wheat on
  `KSAS8101`, yield and LAI) that runs in the browser.
- **`README.md`**: the status list, the roadmap table (wheat and barley with two models:
  `CSCER` default, `CSCRP` validated), the sentence that lists unsupported models, the package
  table if `crops/csdisease.py` is added. **`CLAUDE.md`**: the "Scope and release" line.
- **`website/Dockerfile`**: copy `WHCRP048.*` and `BACRP048.*` beside the CERES files (the two
  `COPY` lists, for the editor and for the examples).
- **Examples** (`website/ide/examples/*.py`, listed in `examples.json`): CROPSIM and CERES wheat
  side by side on `KSAS8101`; CROPSIM barley in Syria; one that turns diseases on.
- **Input templates and forms**: the experiment form's `SMODEL` field (`form-experiment.js`)
  should offer `CSCER048` and `CSCRP048` for wheat and barley; any new-file template for a
  wheat or barley FileX gets a CSCRP variant.
- **Cultivar Editor** (`website/ide/cultivar-coefficients.js`): on `c999cb2`,
  `coefficientInfo` picks the small-grain definitions when a `.CUL` has `P1V` or `P1D`, and when
  an `.ECO` has `P2FR1` or `VEFF`, so a CSCRP `.CUL` (`VREQ`, `PPS1`, `G#WTS`, no `P1V`) and
  `.ECO` (`LSENI`, `RS%A`, `SSPHS`, no `P2FR1`) fall through to "Model-specific coefficient".
  On `shared-ceres-and-dispatch` the model comes first from the file name: `fileModel(path)`
  maps `WHCRP048.*` and `BACRP048.*` to `CSCRP`, and `genotypeModel(path, codes, extension)`
  falls back on codes that only one model has; `coefficientInfo(code, codes, extension, model)`
  then reads `definitions[model]`. That branch has no `CSCRP` entry in `definitions` and no
  `CSCRP` selector. This port adds `definitions.CSCRP = { CUL: cropsimCul, ECO: cropsimEco }`,
  with descriptions and units taken from the headers of `WHCRP048.CUL`/`.ECO` and
  `BACRP048.ECO` (for example `P1`..`P8` are phase durations in °C·d in CSCRP but have other
  meanings in CERES), and selectors for a renamed file on codes that only CSCRP has among the
  files of `Data/Genotype` (checked): `G#WTS` in the `.CUL`, `LSENI` or `SSPHS` in the `.ECO`.
  `PPS1` is also in `CSCAS048.CUL` and `CSYCA048.ECO`, and `VEFF` is in the CSCRP cultivar files
  and the CSCER ecotype files, so neither selects. Extend the editor's comparison against direct
  SDK simulations (PR 12) to the two CSCRP crops.
- **`docs/web-ide.md`**: mention the CSCRP examples.

## 10. Risks and open questions

- **Shared code.** PR 14 (`claude/cropgro-completo`) is merged, with `crops/codes.py` and
  the positional reader `io/genotype_table.py`, and `claude/plagas-trigo-cebada` is contained in
  `main`. What CSCRP needs from the shared files comes from `shared-ceres-and-dispatch`
  (Fable, on `claude/shared-ceres-dispatch` at `14a882b`, not merged yet): the registry of
  `crops/codes.py` (`DSSAT_MODEL_CROPS`, `DSSAT_DEFAULT_MODELS`, `PORTED_MODEL_CROPS`,
  `crop_is_ported`, `genotype_model`), `crop_model(crop_code, smodel=None, model=None, *,
  warn=False)` with the `MODELN` fallback, `model=` on `simulate`, `Land`, `Session.run` and the
  session helpers, the genotype lookup by `(crop, model)` (section 5.2), and the editor's
  `fileModel` and `genotypeModel`. CSCRP uses none of `cropsimpy.crops.ceres`. CSCRP's own lines
  in those files (`CSCRP` in `PORTED_MODEL_CROPS`, its `definitions` and selectors in the
  editor, the `DISES` check that tells CSCER from CSCRP, the CSCRP files in `core/outputs.py`)
  come after that PR is merged, in small commits.
- **Diseases.** The stock executable stops on every disease run (section 5.5). The equations are
  validated only against the instrumented driver; a run with diseases must stop as DSSAT does.
  Folder names under `tests/data/cscrp/` avoid collisions with the CSCER folders.
- **Size.** About 14,400 lines of Fortran plus the used parts of `CSREADS`, `CSUTS` and
  `CSDISEASE`, against about 10,300 for CSCER. Expect several PRs, one per milestone, each
  validated before the next starts.
- **`CSREADS` semantics.** CSCRP finds inputs by header code in `DSSAT48.INP`, whose cultivar
  line is written with FORMAT 164 under the `.CUL` header line. Which value each code gets,
  and its rounding, is settled by the instrumented print of M0, not by reading the code.
- **Single precision.** CSCRP has long chains of REAL arithmetic (cohort loops, iterative canopy
  temperature, threshold tests on development units). Use the REAL helpers from the start;
  knife-edge `INT()` and stage-change tests are the likely sources of one-day shifts.
- **Unreachable paths** need unit drivers (section 5.8): compiling single routines that `USE`
  `CRP_First_Trans_m` and `ModuleDefs` requires building them with those modules; plan for a
  small CMake or gfortran script kept with the drivers.
- **Performance.** CSCRP's daily work is heavier than CSCER's (leaf cohorts, five `EVAPO`
  calls, diseases). Measure the 41-treatment session in M3 in Python and with the native
  extension, and in the Web IDE (Pyodide).
- **Quirks that look like bugs** (section 5.7) must be kept and commented, not fixed.
- **Licensing.** The DSSAT data repository states no license; the genotype files come from
  `dssat-csm-os` (BSD 3-Clause) and are added to `NOTICE`.

## 11. Progress

| Milestone | State | PR |
| --------- | ----- | -- |
| M0 Groundwork | not started | |
| M1 Potential production | not started | |
| M2 Water | not started | |
| M3 Nitrogen | not started | |
| M4 Outputs and messages | not started | |
| M5 Management, methods, environment | not started | |
| M6 Diseases (stock stops and instrumented driver) and canopy layers | not started | |
| M7 Run modes and sessions | not started | |
| M8 Stand-alone paths and closure | not started | |

Open `NotImplementedError` on CSCRP paths: none yet (no code).

## 12. Review of PR 17 (2026-12-18)

The review of PR 17 by Astra is worked into this plan. Each fact was reproduced in
`dssat-csm-ref:4.8.6.4` on `jperaza@192.168.0.174` before it was written down.

| Finding | Where it is resolved | Check |
| --- | --- | --- |
| `XREADR` reads `DSSAT48.INH`, not `.INP` | Section 5.3 (cultivar) and M0 | `CRP_RunInit.for:121-130`; NEWTON's header and 20 values on lines 46-47 of the `.INH` of `KSAS8101` (verified) |
| All ten fresh-process disease variants fail | Sections 5.5, 7 (M6), 10, 11 | `DISES = Y` and `R` in the five experiments stop at `CSDISEASE.for:292`, "Cannot open file ''", exit code 2 (verified, ten runs). Kept as regression cases; equations against a separately identified instrumented driver |
| `Summary.OUT` depends on the switches | Section 5.6 and run `ksas8101_sumry_n_trt3` | `FMOPT = C`: `summary.csv` and `Version.OUT`, no `Summary.OUT`; `SUMRY = N`: no `Summary.OUT` nor `Plantsum.OUT`, daily files kept (verified) |
| Genotype lookup by model, shared with PR 15 and PR 16 | Section 5.2 and section 10 | NEWTON is `USWH01`, `DFAULT` and `US0001` in WHCER, WHAPS and WHCRP (checked); lookup by `(crop, model)` then by crop in `shared-ceres-and-dispatch` (`run_model`, `_genotype`, tested there at `14a882b`); end-to-end test of two `SMODEL` in one session here |
| `IB1500` still takes the vernalization branch | Section 7, runs `swsw7501_potential_trt1` and `swsw7501_vreq0_trt1` | `VREQ = 1`, `VBASE = 0` in `WHCRP048.CUL`; with `VREQ = 0`, `CWAM` 4,292 against 4,339 (verified) |
| The comparator is looser than the criterion | Section 8 | `printed_tolerance` and `differences()` read on `c999cb2` |
| `DISES` in `simulation.py` must tell CSCER from CSCRP (board note) | Sections 5.5 and 10 | CSCER takes the option and simulates nothing; CSCRP stops as DSSAT does |
