# Plan: port CERES-Rice

> **Working plan.** This file is the working plan of the branch `claude/arroz-ceres-rice`. It
> will be deleted before the branch is merged into `main`. The code and the docstrings are the
> lasting documentation; this file only guides the work.

Written on 2026-12-18 against `main` at `5d712c7` (the merge of PR 13), DSSAT-CSM v4.8.6.4
(`25c93b9`) and `dssat-csm-data` v4.8.6.0, and revised after the review of PR 19 on `main` at
`c999cb2` (PR 14 and the orchestration board). No code is changed on this branch yet. Section 12
lists how each finding of the review was resolved. "Verified" means run in
`dssat-csm-ref:4.8.6.4` on `jperaza@192.168.0.174`.

**Dependency.** The shared CERES code, the model dispatch, the precision list and the editor
selectors come from the task `shared-ceres-and-dispatch` (Fable, branch
`claude/shared-ceres-dispatch`). No shared file (`crops/plant.py`, `crops/codes.py`,
`crops/mzcer/`, `crops/ceres*`, `core/simulation.py`, `io/genotype*.py`,
`website/ide/cultivar-coefficients.js`) is changed on this branch until that PR is merged. The
names this plan cites for the shared code are the final ones of that branch at `14a882b`, read
there on 2026-12-18; that PR is not merged yet.

## 1. Goal and definition of done

Port DSSAT-CSM's rice model, CERES-Rice (module `RICER`, genotype files `RICER048`), to Python
as a new crop model package, `cropsimpy.crops.ricer`. It is a port, not a wrapper, and follows
`CLAUDE.md`: a literal translation that keeps the Fortran names, statement order and 1-based
arrays, reproduces DSSAT's quirks, and is validated at the precision DSSAT prints.

Nothing of CERES-Rice is out of scope. The port is finished only when:

- every routine of section 3 is translated, including the code that DSSAT-CSM cannot reach
  today (section 5.6);
- every planting method, management option, switch, coefficient, output file and output variable
  of section 5 is ported and validated;
- the rice branches of the shared modules (automatic planting after puddling, flood water
  chemistry, potential evapotranspiration) run and are validated with rice;
- no `NotImplementedError` is left on a rice path. It is allowed only as an interim state
  between milestones, and each one is tracked in section 11.

CERES-Rice is the only rice model to port: ORYZA2000 (`RIORZ`) is commented out in
`Plant/plant.for` of v4.8.6.4. `DSSATPRO.v48` names `RICER048` for `MRI`, so `RICER` becomes
the default model of crop `RI`.

## 2. What was learned from DSSAT before planning

Read: the code of `RICE.for` and the 14 `RI_*.for` files of `Plant/CERES-Rice/`, and the places
that treat rice apart in `Plant/plant.for`, `Management/AUTPLT.for`, `Management/Paddy_Mgmt.for`,
`Soil/FloodN/Flood_Chem.for`, `SPAM/PET.for`, `InputModule/IPSIM.for`, `IPVAR.for`,
`optempy2k.for` and `ipexp.for`.

### Exploratory runs (2026-12-18)

Run with `dscsm048 RICER048` in the `dssat-csm-ref:4.8.6.4` image, in a scratch folder. Nothing
was kept; section 7 says which runs to regenerate and commit.

- **All 69 treatments of the seven distributed experiments run**: `DTSP8502` 6, `IRMZ8601` 10,
  `IRPI8001` 9, `IRPL8501` 10, `PULU0001` 4, `UAFD0011` 15 and `UAFD0012` 15. The seasonal
  example `UAFD7465.SNX` (52 treatments, 30 seasons each, automatic irrigation, `FNAME = Y`)
  runs too: its treatment 1 gives 30 lines, in `UAFD7465.OSU` because of `FNAME`.
- Variants of `DTSP8502` treatment 4 (base yield 4695 kg/ha):

  | Change                                 | Result                                                      |
  | -------------------------------------- | ----------------------------------------------------------- |
  | `PLME = N` (nursery)                   | 4113 kg/ha, other dates                                      |
  | `PLME = P` (pregerminated seed)        | 3944 kg/ha, other dates                                      |
  | `PLME = S` (dry seed)                  | 3977 kg/ha, other dates                                      |
  | `PLME = R` (ratoon)                    | Same as `T`: the `CASE DEFAULT` of `RiceInit`                |
  | `SHME = 2` in a local `RICER048.SPE`   | 4998 kg/ha: the second transplanting shock method            |
  | `MESOM = P` (CENTURY)                  | 4623 kg/ha                                                   |
  | `DISES = O` (ozone)                    | No change: every cultivar has `FOZ1 = SFOZ1 = 0`              |
  | `FMOPT = C`                            | `plantgro.csv` written by `CsvOut_RICER`                     |
  | `PHOSP = Y`                            | DSSAT stops: "Phosphorus model has not been enabled for RICER model" |
  | `POTAS = Y`                            | DSSAT stops: "Potassium model has not been tested for RICER Rice" |

- The distributed experiments only use transplanting (`T`) and dry seeding (`S`, in
  `IRPI8001`), `MESOM = G`, `IRRIG = R`, and no CENTURY, ozone, P, K, nursery or pregerminated
  seed. Those paths need runs made for this port.
- Flooded irrigation codes used: `IR006`, `IR008`, `IR009`, `IR010`, `IR011` (and `IR001`,
  `IR003`). cropsimpy already simulates all of them for wheat, barley and maize.

### What cropsimpy reads today

Checked with the current readers in a container:

- `Experiment.from_filex` reads the seven `.RIX` files (69 treatments) and `UAFD7465.SNX` (52).
- `Cultivar.from_cul` reads `RICER048.CUL` with its 14 coefficients.
- **`Species.from_spe` misreads `RICER048.SPE` without any error.** It takes the file for the
  table layout of the CROPSIM models and keeps only the evapotranspiration values: `SHME`,
  `SHFC`, `CO2X`, `CO2Y`, `RWEP`, `PORM`, `RWMX` and `RLWR` are lost. This is the first thing
  to fix (M0), and the reader must refuse a layout that it does not recognize.
- There is no `RICER048.ECO`: the `.CUL` points to ecotypes (`IB0001`) that no file defines,
  and the Fortran reads none. `simulate` must accept rice without an ecotype.

## 3. Fortran sources and their mapping

### 3.1 Files

| File (v4.8.6.4, `Plant/CERES-Rice/`) | Lines | Contents |
| ------------------- | ----: | -------- |
| `RICE.for`          |   450 | `RICE`: phase dispatch, water stresses (`SWFAC`, `TURFAC`, `PHEFAC`), harvest residues |
| `RI_Phenol.for`     | 1,175 | `RI_PHENOL`, `RI_Stress`, `PhaseInit`, `RiceInit`, `StnameFill`, `RI_IPPHEN` |
| `RI_Grosub.for`     | 1,517 | `RI_GROSUB`, `PlantInit`, `RI_IPGROSUB` |
| `RI_Tillsub.for`    |   193 | `RI_TILLSUB`: tiller number, leaf, stem and grain of the tillers |
| `RI_Rootgr.for`     |   227 | `RI_ROOTGR`, `RI_IPROOTGR` |
| `RI_Nuptak.for`     |   346 | `RI_NUPTAK`: uptake from the soil and from the flood water |
| `RI_Nfacto.for`     |   116 | `RI_NFACTO`: N stress factors |
| `RI_KUPTAK.for`     |    52 | `RI_KUPTAK`: the statements of `MZ_KUPTAK` under another name |
| `RI_Calcshk.for`    |   196 | `CALCSHK`: transplanting shock, two methods |
| `RI_Transpl_p.for`  |    89 | `TRNSPL_PHENOL` |
| `RI_Transpl_g.for`  |   153 | `TRNSPL_GROSUB` |
| `RI_GNURSE.for`     |    38 | `GNURSE` |
| `RI_Ipcrop.for`     |   190 | `RI_IPCROP`: species file |
| `RI_Opgrow.for`     |   401 | `RI_OPGROW`: `PlantGro.OUT`, `PlantN.OUT`, CSV |
| `RI_Opharv.for`     |   490 | `RI_OPHARV`: `Summary.OUT`, `OVERVIEW.OUT`, `Evaluate.OUT` |

5,633 lines. For scale, `Plant/CERES-Maize/` has 6,400 lines and became 2,914 lines of Python in
`crops/mzcer/`, the closest model to follow.

### 3.2 Crop model routines

"New" is code to write, "reuse" exists and is called as it is, "adapt" exists and needs a
change.

| Fortran routine | What it does | cropsimpy target | Status |
| --------------- | ------------ | ---------------- | ------ |
| `plant.for`, `CASE('RICER')` | Calls `RICE`; `XHLAI = XLAI` at `INTEGR`; hands `FLOODWAT`, `FLOODN`, `OZON7` | `crops/codes.py`: `"RICER": ("RI",)` in `PORTED_MODEL_CROPS` (`DSSAT_MODEL_CROPS`, `DSSAT_DEFAULT_MODELS` and `MODELS_WITHOUT_ECOTYPE` already have rice). `crops/plant.py`: the `RICER` branch of the set-up, `Plant.ceres` returning the rice model, daily exchange and flood N | adapt |
| `RICE` | All growth in `INTEGR`, as CERES-Maize. `RI_ROOTGR` runs in the daily `INTEGR` only with `ISWWAT = Y`, but `RICE.for:211-216` calls it unconditionally in `SEASINIT`, where it sets `RLV`, `RTDEP` and the planting depth `SDEPTH` even in potential production. `EDATE` by planting method; `PHEFAC` from `TRWUP/EP1` below 3.25 when there is no flood | `crops/ricer/model.py` (`Ricer`) | new |
| `RI_PHENOL` | Stages 1 to 9 and 20; thermal time from soil temperature up to leaf 10, hourly beyond it outside 9–28 °C; photoperiod (`P2O`, `P2R`); panicle initiation held back by cold nights (`TCLDP`); sterility by cold (`TCLDF`) and heat (`THOT`); crop failure | `crops/ricer/phenol.py` | new |
| `RiceInit` | `PLME` to `ITRANS`: `S` 1, `N` 2, `T` and any other code 3, `P` 4; `S` with a seedling age between 0 and 5 days becomes `P`; sowing date from the age | `crops/ricer/phenol.py` | new |
| `RI_Stress`, `PhaseInit`, `StnameFill` | Mean stresses of a phase, counters, stage names | `crops/ricer/phenol.py` | new |
| `RI_GROSUB`, `PlantInit` | Photosynthesis (`RUEA*PAR**RUEX`), CO2, temperature, ozone, shock; leaf, stem, tiller, panicle and grain growth by stage; grain number; grain N; senescence; hills and row spacing | `crops/ricer/grosub.py` | new |
| `RI_TILLSUB` | Tillers and their leaf, stem and grain | `crops/ricer/tillsub.py` | new |
| `CALCSHK` | Shock: method 1 (7 to 14 days after transplanting) or 2 (degree-days). Method 2 sets `CARBO = 0` while `SHOCKLAI > 0` (`RI_Calcshk.for:183-185`), but that value does not last: right after `CALCSHK` returns, `RI_Grosub.for:626-649` recomputes `CARBO` from `PCARB` and the limiting factors, `TSHOCK` among them. Holding assimilation at zero for the whole leaf shock would change biomass | `crops/ricer/transplant.py` | new |
| `TRNSPL_PHENOL`, `TRNSPL_GROSUB`, `GNURSE` | Age and biomass of the seedlings, losses at transplanting | `crops/ricer/transplant.py` | new |
| `RI_ROOTGR` | Root depth and length density; the flood N of layer 1 counts for root growth | `crops/ricer/roots.py` | new |
| `RI_NUPTAK` | Uptake by layer with soil temperature; uptake from the flood water; root N losses | `crops/ricer/nitrogen.py` | new |
| `RI_NFACTO` | `NFAC`, `NSTRES`, `AGEFAC`, `NDEF3` from a table of critical N | `crops/ricer/nitrogen.py` | new |
| `RI_KUPTAK`, `MZ_KUPTAK` | K uptake | `cropsimpy.crops.ceres.potassium.kuptak(s)` for both. `RI_GROSUB` calls `RI_KUPTAK` once in `SEASINIT` (`RI_Grosub.for:297`) and `MZ_KUPTAK` every day in `INTEGR` (`RI_Grosub.for:1250`, section 5.5). The two files differ only in the name | reuse |
| `P_Ceres` | Plant P | `PCeres` of `crops/plantp.py` | reuse |
| `SenLig_Ceres`, `HRes_Ceres` | Lignin, harvest residues | `cropsimpy.crops.ceres.lignin.senlig_ceres(memory, crop, species, *wanted)` with `SenLig`, and `cropsimpy.crops.ceres.residues.hres_ceres(s, rnmode)`, which reads `s.pceres` and `s.senlig`: the rice state carries both | reuse |
| `RI_OPGROW` | `PlantGro.OUT` (36 columns), `PlantN.OUT` (18), `plantgro.csv` | `crops/ricer/model.py`, `io/csvout.py` | new |
| `RI_OPHARV` | `Summary.OUT` (18 values), 19 measured variables for `Evaluate.OUT` and `OVERVIEW.OUT`, `STRESS` phases | `crops/ricer/opharv.py`, with `opview.py` and `opstress.py` | new |
| `RI_IPPHEN`, `RI_IPGROSUB`, `RI_IPROOTGR`, `RI_IPCROP` | Inputs from `DSSAT48.INP` and the species file | `crops/ricer/init.py` (`Inputs`), `io/genotype.py` | new and adapt |

### 3.3 Shared modules

| Module | State in cropsimpy today | Work for rice |
| ------ | ------------------------ | ------------- |
| `management/planting.py` (`AUTPLT`) | "The delay of five days after puddling of transplanted rice is not translated" | Port it: with `PLME` `T` or `N`, once the soil temperature is right, the date is 5 days after the flood first passes 25 mm, whatever the soil water |
| `management/flood.py` (`PADDY_MGMT`) | Ported, including the note that its `RATE` section is never called | Validate with rice; keep the `RATE` section uncalled, as in DSSAT |
| `soil/floodn.py` (`Flood_Chem` and the rest) | Holds `ndat`, `frnh4u`, `frno3u`, marked "rice only" and always 0 | Feed them from the crop every day. `ndat` changes the bulk density of the puddled layers over 65 days |
| `management/irrigation.py` | Every flood operation and the old rice codes | Validate with the rice files |
| `soil/methane.py`, `soil/ghg.py` | Validated with flooded wheat, barley and maize | Validate with rice: root mass and transport through the plant |
| `spam/pet.py` | Already has the albedo of rice in the method of Meyer (`crop == "RI"`) | Validate |
| `spam/rootwu.py`, `trans.py` | Root water uptake with the crop's `RWUMX` and `PORMIN` | `PORM = 0.00` in the species file: check the excess-water branch |
| `crops/opstress.py`, `opview.py`, `summary.py` | Used by maize and CROPGRO | The five phases and 20 stage names of rice |
| `core/simulation.py`, `core/reports.py`, `core/overview.py`, `core/outputs.py`, `io/csvout.py` | These, with `crops/plant.py`, name `mzcer` or `"MZCER"` in about 60 lines | `shared-ceres-and-dispatch` adds `Plant.ceres` in place of the `plant.mzcer` branches; rice plugs into it and adds no third branch |
| `core/precision.py` (`land_precision`) | On `c999cb2` the list has `MZ`, `WH`, `BA`, `FA` and the CROPGRO crops, not `RI` | Nothing to add: on `shared-ceres-and-dispatch` the list is gone and `land_precision` follows `crop_is_ported`, so the soil of rice runs in REAL once `RICER` is in `PORTED_MODEL_CROPS`. That PR tests it (`test_a_crop_runs_in_real_as_soon_as_its_model_is_registered`, `test_an_interleaved_run_restores_the_arithmetic_of_the_run_around_it`); M1 checks it with a rice run |
| `core/session.py` | Seasonal, sequence and forecast runs | What rice keeps between runs (`SAVE` variables) |

## 4. Package layout

```text
src/cropsimpy/crops/ricer/
    __init__.py      # docstring: CERES-Rice, Fortran sources, a pyrun example
    state.py         # the variables RICE and its routines share and SAVE
    init.py          # Inputs, RI_IPPHEN, RI_IPGROSUB, RI_IPROOTGR
    model.py         # RICE and RI_OPGROW
    phenol.py        # RI_PHENOL, RiceInit, PhaseInit, RI_Stress
    grosub.py        # RI_GROSUB, PlantInit
    tillsub.py       # RI_TILLSUB
    transplant.py    # TRNSPL_PHENOL, TRNSPL_GROSUB, CALCSHK, GNURSE
    roots.py         # RI_ROOTGR
    nitrogen.py      # RI_NUPTAK, RI_NFACTO
    opharv.py        # RI_OPHARV
```

The routines that rice shares with maize live in one package, `cropsimpy.crops.ceres` (a
package, not a `crops/ceres.py` module), extracted once by `shared-ceres-and-dispatch` and
used by sorghum (PR 18) too. Its final names, on `claude/shared-ceres-dispatch` at `14a882b`:

| Module | Function | Fortran | Rice |
| --- | --- | --- | --- |
| `ceres.output` | `opgrow(s, prints=True)`, `opnit(s, prints=True)` | `MZ_OPGROW`, `MZ_OPNIT` | Not used: rice has `RI_OPGROW` |
| `ceres.residues` | `hres_ceres(s, rnmode)` | `HRes_Ceres` | Needs `s.pceres` and `s.senlig` on the state |
| `ceres.lignin` | `senlig_ceres(memory, crop, species, *wanted)`, dataclass `SenLig` | `SenLig_Ceres` | Used |
| `ceres.nitrogen` | `nuptak(s, trnlos_factor=1.0)` | `MZ_NUPTAK`, `SG_NUPTAK` | Not used: rice has `RI_NUPTAK` |
| `ceres.potassium` | `kuptak(s)` | `MZ_KUPTAK` | `RI_KUPTAK` in `SEASINIT` and `MZ_KUPTAK` in `INTEGR` |

The package re-exports all of them. `crops/ricer/` holds only what is rice's own and never
copies a shared routine.

## 5. Everything CERES-Rice can use

### 5.1 Planting

| Field | Use |
| ----- | --- |
| `PLME` | `S`, `N`, `T`, `P` and the default (as `T`) |
| `PPOP`, `PPOE` | Plants or hills per m2. With `T` and `N`, plants = hills × `PLPH` |
| `PLPH` | Plants per hill; below 0.001 it becomes 3 |
| `PAGE` | Seedling age (`TAGE`): sowing date, thermal time, biomass and shock. A planting after day 200 adds its days past 200 to the age, as the Fortran does |
| `PENV` | Mean temperature of the nursery (`ATEMP`) |
| `PLWT` | Dry weight of the transplants; 0 or less uses the regression |
| `PLRS`, `PLDP` | Row spacing and depth. The 2 cm fallback of `RI_ROOTGR` for a depth of 0 or less cannot be reached from a FileX: `IPPLNT` stops on a depth of 0 or less, or above 100 (`ipexp.for:1027-1040`, error 14, "Error in planting depth input"); `PLDP` 0 and -99 both stop there in `DTSP8502` treatment 4 (verified) |
| `PLME` codes | `IPPLNT` accepts only `T S P N R C B H I V` (error 19, "Invalid planting method"): `PLME = Z` stops there (verified). `R` passes and runs as `T` (4,695 kg/ha both, verified) |
| `PLANT` | `R`, `A` and `F`, with the branch for puddled fields |

### 5.2 Management and environment

Every option that CERES-Maize supports in cropsimpy must also run with rice and match DSSAT:

- water and nitrogen switches, including potential production;
- flooded and upland fields: bunds, puddling, percolation, flood depths, permanent floods,
  alternating wet and dry periods;
- reported and automatic irrigation, every fertilizer and application method, urease and
  nitrification inhibitors (`IRMZ8601` and `IRPL8501` are titled "urease inhibitors", but as
  distributed they only apply plain urea, `FE005`), green manure and residues, tillage;
- every harvest option; `HARVFRAC` for grain and straw;
- `MESOM` `G` and `P`, `MESEV`, `INFIL`, every `EVAPO` method, `METMP`, `MEGHG`, `NSWIT`;
- CO2, environmental modifications, ozone (`DISES = O` with `OZON7` in the weather file),
  generated weather, incomplete weather files, water tables, tile drains, plastic mulch, `FROPT`.

`DISES = Y` (FileT damage): CERES-Rice has no call to the pest module. Run it in DSSAT and
reproduce what it does.

### 5.3 Coefficients

- **Cultivar** (14): `P1`, `P2R`, `P5`, `P2O`, `G1`, `G2`, `G3`, `PHINT`, `THOT`, `TCLDP`,
  `TCLDF`, `FOZ1`, `SFOZ1`, `OBASE`. They reach the model rounded by FORMAT 1985 of
  `optempy2k.for` (`5F6.1, F6.3, 2F6.2, 3F6.1, 2F6.2, F6.1`). That changes real cultivars:
  `P2O = 12.87` of IR 36 becomes 12.9, and `G1 = 77.03` of IR 58 becomes 77.0 (checked in the
  `DSSAT48.INP` of the exploratory runs).
- **Ecotype**: none.
- **Species** (`RICER048.SPE`): `SHME` (shock method 1 or 2), `SHFC`, `CO2X`, `CO2Y`, `RWEP`,
  `PORM`, `RWMX`, `RLWR`, read in fixed columns by their acronym, and the evapotranspiration
  section that `PLANT` reads. `PHIN` is recognized and ignored.

### 5.4 Output files

| File | Contents |
| ---- | -------- |
| `PlantGro.OUT` | 36 columns, from the planting day, every `FROPT` days and at maturity |
| `PlantN.OUT` | 18 columns, with `NITRO = Y` |
| `plantgro.csv` | `CsvOut_RICER`. Its header repeats the root columns after `DTTC`, one per soil layer in the run made (`RL1D` to `RL6D`), but its lines repeat only five values |
| `Summary.OUT` | 18 values: `ADAT`, `MDAT`, `DWAP`, `CWAM`, `HWAM`, `HWAH`, `BWAH`, `HWUM`, `H#AM`, `H#UM`, `NFXM`, `NUCM`, `CNAM`, `GNAM`, `PWAM`, `LAIX`, `HIAM`, `EDAT` |
| `Evaluate.OUT` | 19 pairs of simulated and measured values, among them panicle initiation (`IDAT`) and panicles per m2 (`P#AM`) |
| `OVERVIEW.OUT` | Stages, main variables, the five phases (emergence to end of juvenile, panicle initiation, end of leaf growth, beginning of grain filling, grain filling), yield, and the messages that `RI_PHENOL` writes to it directly |
| `EnvSum.OUT` | Environment and stress of the five phases |
| `FloodW.OUT`, `FloodN.OUT`, `Methane.OUT` | Flooded fields, with the crop's uptake in them |
| `WARNING.OUT` | The `RIPHEN` messages: late transplanting, tray seedlings, deep sowing, crop failure |

With `FNAME = Y`, as in the seasonal example, the files take the name of the experiment
(`UAFD7465.OSU`, `.OEV`, `.OES`).

### 5.5 Quirks to reproduce

Found while reading; each needs a comment naming the Fortran, and most need a test:

- `PHEFAC` changes development only when the field has bunds. The Fortran comment says the
  opposite ("drought stress applies only to upland rice"). Its direction depends on the stage
  (`RI_Phenol.for:325-335`): in stages 1 and 2 `DTT = MIN(DTT*PHEFAC, DTT)`, in stage 3
  `MIN(DTT*PHEFAC**1.33, DTT)`, and in stages 4 and 5 `DTT*MIN(1.5, 1.5 - PHEFAC)` but never
  below the original `DTT`, which speeds development up when `PHEFAC < 0.5`. Test it with a
  dry-down across stages 3 and 4 in a bunded field and the same weather and soil without bunds,
  comparing daily `DTT` and the stage dates.
- `RI_GROSUB` calls `RI_KUPTAK` once in `SEASINIT`, after `RI_NUPTAK` (`RI_Grosub.for:297`),
  and `MZ_KUPTAK` in `INTEGR` (`RI_Grosub.for:1250`), inside `XSTAGE < 10` and `FIELD` but
  outside the `ISWNIT = Y` test, so it runs without the N balance too. The two routines have the
  same statements; with `ISWPOT` other than `Y` both set `KSTRES = 1` and return.
- `SLFK = (1 - FSLFP) + FSLFK*KSTRES` uses the P coefficient in the K factor.
- `RTWT` is updated twice a day (`RTWT + 0.5*GRORT - 0.005*RTWT`), before and after the N
  uptake.
- `LFWT` loses the accumulated senescence, not the day's. In the last 10 % of grain filling it
  is not recomputed from its parts first, so the same senescence is taken off again each day,
  unless the biomass would fall (then `LFWT` goes back to its value before senescence).
- Senesced leaves go to `SENESCE` as the accumulated amount, not the day's, and
  `RI_OPGROW` accumulates it again for `SNW0C`.
- `PLAS` above 2.5 % of the leaf area becomes 1.5 % of it.
- The stage logic returns early on many days, so `PhaseInit` runs only on the days a stage ends.
- Up to leaf 10 the temperatures of the soil above the optimum are folded back by a block that
  the Fortran calls "mystery code".
- In stage 3 no branch sets `TI` once `SUMDTT` passes `P3 - 20 - PHINT` (the second condition
  repeats the first with `.LE.`), so `TI` keeps the value of the last day that set it.
- `TRNSPL_PHENOL` and `TRNSPL_GROSUB` use different limits for tray seedlings (260 and
  240 °C·d), and a transplanting after day 200 raises `TAGE` between the two calls.
- `PLME = R` is ratoon in `DETAIL.CDE`, and rice runs it as a transplanted crop.
- `PUDLTIME = 5 + YRDOY` adds to a year and day number, so a flood in the last five days of the
  year gives a date that never comes.
- The flood N uptake needs `RLV(1) > 1.0`.
- Only `RI_NUPTAK` writes the flood N uptake (`FRNH4U`, `FRNO3U`). On the days when it returns
  early (a supply below 0.0001) or is not called (after maturity, for one), `Flood_Chem` uses the
  last value again.
- The timing of that flux: `Flood_Chem.for:164-165` adds the fluxes it has (those of the day
  before) during `RATE`, and `RI_Nuptak.for:342-343` publishes the new ones later, during
  `INTEGR`. `FloodN.OUT` does not print the two fluxes, so test them with a trace of two
  consecutive days, in the soil and in the crop: positive uptake followed by a day with
  `ANDEM > 0` and `TRNU < 0.0001` (the early return keeps the previous values), and by a day
  with `ANDEM <= 0` (`NUF = 0` writes zeros). Check the sign and the day on which each flux
  enters the flood N balance.

### 5.6 Code DSSAT-CSM does not reach

What `IPSIM` does depends on the order of its checks (`ipsim.for:635-639`, `899-905`,
`948-973`): it first switches `PHOSP` and `NITRO` off when `WATER = N`, and only then checks
phosphorus and potassium. Verified with `DTSP8502` treatment 4:

| `WATER` | `PHOSP` | `POTAS` | DSSAT |
| --- | --- | --- | --- |
| N | Y | N | Runs: `PHOSP` (and `NITRO`) switched off; 5,053 kg/ha, the potential run's yield |
| Y | Y | N | Stops in `IPSIM`: "Phosphorus model not enabled for this crop" |
| N | N | Y | Stops in `IPSIM`: "Potassium model not enabled for this crop"; `WATER = N` does not reset `POTAS` |

These are stock outcomes: test each one, in that order of checks, before any run of the
modified executable below. cropsimpy names the crop `RI` in its message where DSSAT writes
`Rice`: add it to `_CROP_NAMES`. The code is still there: `P_Ceres` calls with rice's
tissue pools, `KSTRES` and `PSTRES` in growth, senescence and tillering. `RICER048.SPE` has no
`*PHOSPHORUS` section either.

Port this code as written. To validate it, build DSSAT in a scratch image with the two checks
of `IPSIM` removed, and give the run a species file with a phosphorus section; commit only the
inputs, the outputs and the patch, and say in `tests/data/README.md` that they come from a
modified DSSAT-CSM. cropsimpy keeps raising where v4.8.6.4 stops.

## 6. Order of work and milestones

Each milestone ends with its reference runs committed, its tests green with the native extension
and with `CROPSIMPY_DISABLE_NATIVE=1`, `ruff check` and `ruff format` clean, and the README
status updated. All commands run in containers (`python:3.13-slim` and the DSSAT image), never
on the host.

### M0. Groundwork

1. `.SPE` reader: the rice layout, and an error for an unknown layout instead of a silent
   misread.
2. Model selection: `"RICER": ("RI",)` in `PORTED_MODEL_CROPS` (`crops/codes.py`, after
   `shared-ceres-and-dispatch`), which also puts the soil of rice in REAL; the `RICER` branch of
   `Plant` and `Plant.ceres`; rice without an ecotype in `simulate` (`RICER` is in
   `MODELS_WITHOUT_ECOTYPE`); `NotImplementedError` until M1.
3. Rounding of the cultivar coefficients as `DSSAT48.INP` carries them.
4. Shared CERES code: nothing to move here. `shared-ceres-and-dispatch` moves `HRes_Ceres`,
   `SenLig_Ceres` and `MZ_KUPTAK` into `cropsimpy.crops.ceres` and adds `Plant.ceres`; this
   branch writes no code before that PR is merged, then merges `main`.
5. Copy `RICER048.CUL` and `.SPE` and the rice experiments to `tests/data/inputs/`; update
   `NOTICE`.

### M1. Potential production (`WATER = N`, `NITRO = N`)

Phenology with the four planting methods, transplanting, growth, tillering, grain filling,
senescence, `PlantGro.OUT` and `Summary.OUT`. `CALCSHK` returns 1 without the water balance, so
the shock waits for M2. The `SEASINIT` call of `RI_ROOTGR` belongs here: it sets `RLV`,
`RTDEP` and `SDEPTH` without the water balance. Test a dry-seeded crop (`PLME = S`) at two
depths with `WATER = N`, checking emergence and the root state before M2.

### M2. Water: upland, then flooded (`WATER = Y`, `NITRO = N`)

Roots, `SWFAC`, `TURFAC`, `PHEFAC`, both shock methods, uptake through SPAM. For `SHME = 2`,
trace `CARBO` on return from `CALCSHK` and after `RI_GROSUB` recomputes it, on a day with
`SHOCKLAI > 0` and a positive `TSHOCK`. First fields without
bunds (`IRPI8001`, `UAFD0011`, `UAFD0012`), then flooded ones (`DTSP8502`, `IRMZ8601`,
`IRPL8501`, `PULU0001`). Validate `SoilWat.OUT`, `ET.OUT`, `FloodW.OUT` and the balances.

### M3. Nitrogen: upland, then flooded (`WATER = Y`, `NITRO = Y`)

`RI_NFACTO`, `RI_NUPTAK`, grain N, uptake from the flood water and `NDAT` in `Flood_Chem`,
senesced roots and harvest residues to the soil. Then the **69 treatments** with every daily file,
and `Summary.OUT` for each. This is the milestone that makes rice usable.

### M4. Outputs

`OVERVIEW.OUT`, `Evaluate.OUT`, `EnvSum.OUT`, the management events with the rice stages,
`plantgro.csv`, every output switch, `FROPT`, `FNAME = Y`, FileA and FileT, messages.

### M5. Management, methods and environment

Automatic planting after puddling, all options of section 5.2, ozone with cultivars that respond
to it, CENTURY, methane and greenhouse gases.

### M6. Run modes

`UAFD7465.SNX` (52 treatments, 30 seasons), rice in sequences and after other crops (flooded rice
followed by wheat, with the puddled soil and its organic matter carried over), forecasts,
several treatments in a session, and what rice keeps between runs.

### M7. Unreached code and closure

P and K (section 5.6), a sweep for `NotImplementedError`, documentation and Web IDE (section 9),
removal of this file.

## 7. DSSAT reference runs

Generated with the `dssat-csm-ref:4.8.6.4` image as `tests/data/README.md` ("Regenerating")
says, with `dssat-csm-data` v4.8.6.0 on `/data`. They go in `tests/data/rice/`, one subfolder per
run, with the experiment file that was run, the outputs compared, `DSSAT48.INP`, and a row in a
new "Rice" section of `tests/data/README.md`: origin, changes, command, purpose.

```bash
dscsm048 RICER048 C DTSP8502.RIX 4   # one treatment
dscsm048 RICER048 A DTSP8502.RIX     # the whole experiment, one session
```

| Milestone | Runs | Change | Exercises |
| --------- | ---- | ------ | --------- |
| M1 | `DTSP8502` 4, `IRPI8001` 5, `PULU0001` 1, `UAFD0011` 5 | `WATER = N`, `NITRO = N` | Transplants and dry seed, four cultivars |
| M1 | `DTSP8502` 4 | Potential, with `PLME` `N`, `P`, `S`; `PLWT` given; `PLPH` 0 | Every planting method and seedling option |
| M1 | `DTSP8502` 4 | Potential, `PLME = S` at two depths | The `SEASINIT` call of `RI_ROOTGR`: emergence and root state without the water balance |
| M0 | `DTSP8502` 4 | `PLDP` 0 and -99; `PLME` `Z` and `R` | Reader errors of `IPPLNT` (the first three stop, verified) apart from the internal defaults; `R` runs as `T` |
| M2 | `IRPI8001` 1 and 6, `UAFD0012` 1 | `NITRO = N` | Upland water balance, water stress |
| M2 | `DTSP8502` 4, `IRMZ8601` 1, `PULU0001` 1 to 4 | `NITRO = N` | Puddling, flood to a depth, permanent flood, intermittent flood |
| M2 | `DTSP8502` 4 | `NITRO = N`, `SHME = 2`, two values of `SHFC` | Second shock method, with the `CARBO` trace of M2 |
| M2 | A bunded field and the same field without bunds | Water withheld across stages 3 and 4 | The stage-dependent `PHEFAC` (section 5.5): daily `DTT` and stage dates |
| M3 | `DTSP8502` 4, traced | Two consecutive days of flood N uptake, then `ANDEM > 0` with `TRNU < 0.0001`, and `ANDEM <= 0` | The timing and sign of `FRNH4U` and `FRNO3U` (section 5.5) |
| M3 | All seven experiments, `A` mode | None | The 69 treatments: daily files and `Summary.OUT` |
| M3 | `DTSP8502` 4, `IRPI8001` 5 | `PLME` `N` and `P` with N | N in the nursery |
| M4 | `DTSP8502` 4 | Output switches, `FMOPT = C`, `FROPT = 5`, `FNAME = Y`, no FileA | Which files are written, and their format |
| M5 | `DTSP8502` 4 | `PLANT = A` with the distributed window | Stops in `IPSIM`: `PFRST = 85239` comes before `SDATE = 85246`, "Automatic planting date is defined prior to the start of simulation" (verified) |
| M5 | `DTSP8502` 4 | `PFRST = 85246`, `PLAST = 85253`, `PLANT` `A` and `F` | `A`: "Conditions not met during defined window for planting", `PDAT = -99`; `F`: planted on 1985253, 3,082 kg/ha. `FloodW.OUT` shows no standing water before planting in either (verified): `Flood_Irrig.for:77-126` waits for a valid `YRPLT` before it sets the bund and irrigation dates |
| M5 | A fixture that proves `FLOOD > 25` before planting, or an isolated `AUTPLT` test | Flood above 25 mm inside the window | The five-day rule after puddling, and the boundary `PUDLTIME = PLAST` (the failure check comes before the transplant check). No coverage of the rule is claimed until `FLOOD > 25` is shown |
| M5 | `IRPI8001` 5 | `IRRIG = A`, other `EVAPO` methods (Meyer's with rice albedo), every `HARVS` | Upland management |
| M5 | `DTSP8502` 4 | `MESOM = P`, `MEGHG = 1`, `NSWIT` values, residues, tillage | Flooded soil methods |
| M5 | `DTSP8502` 4 | `DISES = O`, `OZON7` in the weather, `FOZ1` and `SFOZ1` above 0 | Ozone, as `ufga8201_ozone_trt4` for maize |
| M5 | `DTSP8502` 4 | `DISES = Y` with a FileT | What DSSAT does with damage in rice |
| M6 | `UAFD7465.SNX` 1 in full, all 52 in `Summary.OUT` | None | Seasonal runs, automatic irrigation |
| M6 | `UAFD7465.SNX` treatment 39 | None | The regression case of section 8: the 1994 season prints `HWAM = 8804` in the reference image (verified, run 1161 of the whole batch and run 21 of treatment 39 alone) |
| M6 | Rice and wheat sequence, rice forecast | Built for this port | Carry-over and run modes |
| M7 | `DTSP8502` 4 | `PHOSP = Y`, `POTAS = Y` in a modified DSSAT | Section 5.6 |

The weather, soil and FileA and FileT of each experiment come from `dssat-csm-data`.

## 8. Validation criteria

- Every day and every column of every daily file, and every value of the one-line files, at the
  precision DSSAT printed, **compared strictly**. The helper of `tests/conftest.py` is looser:
  `printed_tolerance` adds `1e-4 * abs(value)` to half a unit of the last digit, which allows
  about 1.38 for an `HWAM` of 8804, and `differences()` skips text and `******`. In
  `UAFD7465.OSU` the 1994 season of treatment 39 printed `HWAM = 8804` in the reference image and
  8803 in a local 4.8.6.4 build (the only differing `HWAM` of 1,560 rows): the current helper
  would pass a one-unit error there. The rice tests use the strict comparison shared with PR 17
  and PR 18: a value agrees only if, formatted with the Fortran format of its column, it gives
  DSSAT's text; dates, identifiers, run and treatment numbers, missing markers and overflow markers
  are compared as text; that 8804 is a regression test, and a test shows 8803 failing.
- The reference is the pinned image `dssat-csm-ref:4.8.6.4` (`ba1564f8080b` on the validation
  host). A local build of the same version is not a reference.
- Messages and `OVERVIEW.OUT` text are compared exactly, and the presence and absence of each
  output file follows DSSAT's for the switches of the run.
- The files of the soil, flood, methane and balances of the same run are compared too: an error
  in the crop often shows there first.
- No loosened tolerance. Find the first day and variable that differ. A difference that cannot
  be removed is listed in the test by run, day and variable, and explained in
  `tests/data/README.md`.
- REAL arithmetic at DSSAT's assignment boundaries with the helpers of `cropsimpy.core.fortran`,
  from the first line, as in `crops/mzcer/`. Loops instead of `sum()`.
- Both engines, Python 3.11 and 3.13.
- Maize, wheat, barley, soybean and canola tests stay green, and the flooded runs of
  `tests/test_options_flood.py` do not change.

## 9. Web IDE and documentation

- **Docstrings**: each module names its Fortran source; a short `pyrun` example in
  `crops/ricer/__init__.py`.
- **`README.md`**: status, roadmap table, and the list of unsupported models; the statement that
  wheat, barley and maize are the CERES models. **`CLAUDE.md`**: the "Scope and release" line.
- **`website/Dockerfile`**: copy `RICER048.CUL`, `RICER048.SPE` and the rice example inputs. The
  editor and the examples must accept a crop without an `.ECO`.
- **`desktop/examples.txt` and `website/build_reference.py`** need the no-ecotype path too.
  `example_setup()` calls `Ecotype.from_eco` for every genotype, and the catalog indexes
  `genotypes[".ECO"]` (lines 197 and 447 on `c999cb2`). Adding `DTSP8502` to the manifest also
  hits `exp.general.site.strip()` (lines 316 and 324) on an experiment whose site is missing
  (`@SITE -99`). Add a build test that indexes a rice example with no `.ECO` and no site, and
  checks that Cropy retrieves its set-up and its cultivars.
- **Examples** (`website/ide/examples/`, `examples.json`): a first simulation of transplanted
  flooded rice; water saving (permanent against intermittent flood, with water use and methane);
  N rates; seedling age.
- **Input forms** (`form-experiment.js`): `RI` and `RICER048`; the planting fields that only rice
  uses (`PLME`, `PAGE`, `PENV`, `PLPH`) with their units; the flood operations `IR006` to
  `IR011`. An input template for a flooded transplanted field, with puddling and bunds, because
  an incomplete one stops the run.
- **Cultivar Editor** (`cultivar-coefficients.js`): a `rice` table for the 14 coefficients, with
  the definitions and ranges of the header of `RICER048.CUL`, chosen when the columns include
  `TCLDP` or `TCLDF`, never `P2R`: `SGCER048.CUL` has `P2R` too (PR 18), and sorghum is chosen by
  `PANTH`. On `c999cb2` rice opens (57 cultivars, saved unchanged) but every coefficient is
  "Model-specific coefficient". `shared-ceres-and-dispatch` identifies the model with
  `fileModel(path)` and `genotypeModel(path, codes, extension)`: the file name decides first,
  then `PANTH` (sorghum) or `TCLDP`/`TCLDF` (rice), and `P2R` never selects; `withoutEcotype`
  lets the editor work without an ecotype tab. That branch already has a `rice` table; this
  port checks its definitions and ranges against the header of `RICER048.CUL` and adds what is
  missing. The editor test checks the shipped headers of `RICER048.CUL`, `SGCER048.CUL` and
  `MZCER048.CUL` together.
- **`docs/web-ide.md`**: the rice examples.

## 10. Risks and open questions

- **Shared code.** PR 14 (`claude/cropgro-completo`) is merged, with `crops/codes.py` and the
  positional reader. Every shared change has one owner, `shared-ceres-and-dispatch` (Fable), on
  `claude/shared-ceres-dispatch` at `14a882b` and not merged yet: the `cropsimpy.crops.ceres`
  package (section 4), `Plant.ceres`, the registry of `crops/codes.py` (`DSSAT_MODEL_CROPS`,
  `DSSAT_DEFAULT_MODELS`, `PORTED_MODEL_CROPS`, `crop_is_ported`, `genotype_model`,
  `MODELS_WITHOUT_ECOTYPE`) with `crop_model(crop_code, smodel=None, model=None, *, warn=False)`,
  the strict positional reader (`genotype_table.MODEL_COLUMNS`, with `("RICER", "CUL")` and no
  ecotype), the editor selectors and models without an ecotype file, and `land_precision`
  following the registry. Rice waits for that PR. The rice layout of the `.SPE` reader (M0) is
  rice's own and goes through the shared reader of that PR.
- **`claude/cscrp-trigo-cebada`** (PR 17) and **`claude/sorgo-sgcer`** (PR 18) use the same
  package, the same model tables and the same editor; their selectors do not overlap with rice's.
- **Coupling.** This is the first crop that takes N from the flood water and changes the puddled
  soil. The flood modules were validated with crops that do neither, so a difference in
  `FloodN.OUT` can come from either side. Compare the flooded runs with N switched off first.
- **Order of calls.** `FRNH4U` and `FRNO3U` are computed by the crop in `INTEGR` and used by
  `Flood_Chem` in the next `RATE`. `FloodN.OUT` does not print them: check them with the trace of
  section 5.5, not with that file alone.
- **Knife-edges.** Stage changes compare sums of thermal time with thresholds, `IFIX(TAGE)` and
  `INT(SHOCKD + 0.5)` truncate, and the daily hourly loop of `DTT` adds 24 REAL terms. One wrong
  rounding moves a stage by a day.
- **Saved variables.** Every routine has `SAVE`, so values survive between treatments. Runs after
  the first in a session need their own test, as for maize.
- **The refactor of M0** (shared CERES code) touches validated maize code. Do it in its own
  commit with no change in results.
- **Modified DSSAT** for P and K (section 5.6): the results are not those of the official model.
  Label them so in the README and the tests.
- **Licensing.** The genotype files come from `dssat-csm-os` (BSD 3-Clause) and go in `NOTICE`.
  `dssat-csm-data` states no license; the rice experiments are in the same situation as the ones
  already in `tests/data/inputs/`.

## 11. Progress

| Milestone | State | PR |
| --------- | ----- | -- |
| M0 Groundwork | not started | |
| M1 Potential production | not started | |
| M2 Water, upland and flooded | not started | |
| M3 Nitrogen, upland and flooded | not started | |
| M4 Outputs | not started | |
| M5 Management, methods and environment | not started | |
| M6 Run modes | not started | |
| M7 Unreached code and closure | not started | |

Open `NotImplementedError` on rice paths: none yet (no code).

## 12. Review of PR 19 (2026-12-18)

The review of PR 19 by Astra is worked into this plan. Each run-level fact was reproduced in
`dssat-csm-ref:4.8.6.4` on `jperaza@192.168.0.174` before it was written down; the call-order
facts were read from the Fortran and get traces in the milestones.

| Finding | Where it is resolved | Check |
| --- | --- | --- |
| `RI_ROOTGR` is called in `SEASINIT` without the water balance | Sections 3.2 and M1, run of two depths | `RICE.for:211-216` |
| `CARBO = 0` of `CALCSHK` does not last | Sections 3.2 and M2, `CARBO` trace | `RI_Calcshk.for:183-185`, `RI_Grosub.for:626-649` |
| The 2 cm depth fallback is unreachable from a FileX | Section 5.1, M0 run | `PLDP` 0 and -99 stop in `IPPLNT`; `PLME = Z` stops; `R` gives 4,695 as `T` (verified) |
| `PHEFAC` changes direction by stage | Section 5.5, M2 run with an unbunded control | `RI_Phenol.for:325-335` |
| Switch normalization comes before the P check | Section 5.6 | `WATER = N, PHOSP = Y` gives 5,053; `WATER = Y, PHOSP = Y` and `WATER = N, POTAS = Y` stop (verified) |
| `RI` in `land_precision` | Sections 3.3 and M0 | `core/precision.py` on `c999cb2`; on `claude/shared-ceres-dispatch` (`14a882b`) it follows `PORTED_MODEL_CROPS`, so registering `RICER` is enough |
| The automatic planting fixture | Section 7, three M5 rows | `PFRST` before `SDATE` stops; `A` gives `PDAT = -99`, `F` plants on 1985253; no standing water before planting (verified) |
| The comparator hides an 8804 against 8803 | Section 8, M6 regression run | 8804 in the reference image (verified) |
| No-ecotype and no-site examples in the build | Section 9 | `website/build_reference.py` lines 197, 316, 324, 447 on `c999cb2` |
| The timing of the flood N uptake | Sections 5.5 and 10, M3 trace | `Flood_Chem.for:164-165`, `RI_Nuptak.for:342-343` |
| One shared CERES layout with PR 18 | Sections 3.2, 4, M0 and 10 | `cropsimpy.crops.ceres` as a package, owned by `shared-ceres-and-dispatch`; final names read on `claude/shared-ceres-dispatch` at `14a882b` |
| Distinct editor selectors | Section 9 | `TCLDP`/`TCLDF` for rice, `PANTH` for sorghum; one test with three crops |

Found while aligning with the final names, not raised in the review: the earlier text said
`RI_KUPTAK` is never called. `RI_Grosub.for:297` calls it once in `SEASINIT`; sections 3.2 and
5.5 now say so, and both K calls map to `cropsimpy.crops.ceres.potassium.kuptak`.
