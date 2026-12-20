# Plan: port APSIM-NWheat (DSSAT-CSM model `WHAPS`)

> **Working file. Delete it before this branch is merged.** What remains true after the merge
> goes into the docstrings, `README.md` and `tests/data/README.md`, as the repository's rules
> ask.

Branch `claude/nwheat-whaps`, cut from `main` at `adb3f86` (after PR 12). The reference is
DSSAT-CSM v4.8.6.4 (`~/development/dssat-csm-os`) and its data v4.8.6.0
(`~/development/dssat-csm-data`).

## Goal and definition of done

NWheat is DSSAT's second wheat model. It is APSIM's N-wheat, rewritten into DSSAT on top of
the CERES-Maize driver (`MZ_CERES`). It is not a variant of `CSCER`. It has its own phenology
(vernalisation, photoperiod, cold hardening, crown temperature, snow), its own growth and
partitioning, its own nitrogen demand and supply, and its own root growth. It also has its own
root water uptake: it is the first model in cropsimpy that does not leave water uptake to
SPAM.

The model is finished only when all of the following hold:

- Every routine, option and output of `Plant/NWHEAT/` is ported. Every switch in
  `WHAPS048.SPE` and `WHAPS048.ECO` is covered. An option that is not ported yet raises
  `NotImplementedError` while it waits in this plan. It is never left out.
- Every daily file and `Summary.OUT` match DSSAT-CSM, day by day and column by column, at the
  printed precision. This holds for every treatment of the three wheat experiments in DSSAT's
  data, in potential production, with the water balance, and with water and nitrogen. The
  option runs listed below must match as well.
- Both engines agree. The portable wheel (`CROPSIMPY_DISABLE_NATIVE=1`) and the compiled
  extension must give the same results.
- `WHAPS` is reachable from the SDK, the CLI, the Web IDE, the desktop IDE and Cropy, and
  documented in the docstrings with a live example.

## What DSSAT does with `WHAPS`

- **Selection.** `SIMULATION.CDE` lists `WHAPS WH NWHEAT-Wheat`. No experiment in DSSAT's data
  names it, so the references are run with the model on the command line, as for maize:
  `dscsm048 WHAPS048 A KSAS8101.WHX`. In cropsimpy, `DEFAULT_MODELS["WH"]` stays `CSCER`. A
  FileX whose `SMODEL` is `WHAPS` (or an explicit model argument) selects NWheat.
- **`PLANT`** (`Plant/plant.for`, `CASE('WHAPS')`). It calls `WH_APSIM` with `SNOW`, `EO`,
  `ES`, `EOP`, `TRWUP`, `NH4`, `NO3` and `SPi_AVAIL`. It gets back `KCAN`, `KEP`, `KUptake`,
  `PUptake`, `FracRts`, `RLV`, `UH2O`, `SENESCE`, `HARVRES` and `CropStatus`. When
  `DYNAMIC < RATE` it sets `KTRANS = KEP` and `KSEVAP = KEP`.
- **Water uptake.** `WH_APSIM` returns `UH2O` (`rwu_nw` from `nwheats_watup_new`). SPAM's
  `XTRACT` uses it in place of its own extraction when its sum exceeds `1.E-6`
  (`SPAM/SPSUBS.for`). cropsimpy already ports that branch (`spam/spsubs.py`,
  `spam/_et_real.py`). Until now `PLANT` always passed zeros (`plant.py`: "left to SPAM by
  both models").

  In `LAND.for`, SPAM runs before PLANT in both `RATE` and `INTEGR`, and SPAM calls `XTRACT`
  in `RATE` (`SPAM.for:435`). `WH_GROSUB` computes the uptake in `INTEGR`
  (`WH_GROSUB.for:2332-2339`: `nwheats_watup_new`, then `rwu_nw = prwu`), after SPAM has run.
  So `XTRACT` extracts on day t+1 the uptake that the plant computed on day t. The port must
  reproduce that one-day lag, not fix it. `XTRACT` divides `UH2O` by 10 (mm to cm) and uses
  it only when its sum exceeds `1.E-6` (`SPSUBS.for:444-449`). Otherwise it falls back to
  SPAM's own extraction. Potential production cannot show a one-day shift or a factor of
  ten here: step 4 has the test for both.
- **Inputs.**
  - **CUL.** `IPVAR.for` reads it with format 850: `VARTY, VRNAME, ECONO, VSEN, PPSEN, P2,
    P5, PHINT, GRNO, MXFIL, STMMX, SLAP1`. The file's header says `P1` where the variable is
    `P2`.
  - **ECO.** `WH_PHENOL` reads it with format `(A6,1X,A16,1X,49(F6.0))`. Two optional columns
    follow: `TSEN`, read from `C255(321:325)` with a default of 6.0, and `CDAY`.
  - **SPE.** It has named sections. Some rows hold several values (`CO2X`, `SENST`,
    `p_fdsw`...). There is a text row (`istage ...`), a `rootfr` row with a comment about
    values "not being read correctly", and a phosphorus table read by position. The
    `!*EVAPOTRANSPIRATION` section is read as well.
  - **Pests.** `WHAPS048.PST` holds the pest coefficients.
  - **Weather.** `OZON7` comes from the weather. `wth.py` already reads it.
- **Shared routines** that NWheat calls:
  - already in cropsimpy: `P_Ceres` (`plantp.PCeres`), `HRes_Ceres` (`mzcer.model._hres_ceres`),
    `SenLig_Ceres` (`mzcer.init`), `PEST` (`crops/pest.py`) and the snow model
    (`soil/snow.py`). Generalise the CERES helpers that live inside `mzcer` instead of copying
    them.
  - `HEADER`, `YR_DOY` and DSSAT's messages, which also exist already.
  - The call to `WTDEPT` in `WH_GROSUB` is commented out, so it does not need porting.
- **Outputs.** `WH_OPGROW` writes `PlantGro.OUT`, among its columns `DCCD`, `GSTD`, `G#AD2`,
  `KSTD`, `TPSM` and `CWID`. Its width depends on the soil. It writes
  `MIN(10, MAX(4, NLAYR))` root-density columns (`RL1D`...) before `CDAD`
  (`WH_OPGROW.for:113-138`). The trial runs have 51 fields for KSAS8101 and SWSW7501 (nine
  `RL` columns) and 52 for RORO7401 (ten). Derive the header and the rows from that count.
  Assert the whole header for both widths, so that the last seven fields (`CDAD` to
  `SUMDTT`) stay aligned. `WH_OPNIT` writes `PlantN.OUT` with 22 columns, among them
  `NFact1` to `NFact4`, `RootN` and `lfshthN`. `WH_OPHARV` writes `Summary.OUT`,
  `OVERVIEW.OUT` and `Evaluate.OUT`.

  DSSAT writes warnings to `WARNING.OUT`. In the trial runs, KSAS8101 gave "pnout bound check
  >navl error" 7 times and RORO7401 2 times. They come from `bound_check_real_var` and must be
  reproduced like the other messages.

### Fortran to translate (`Plant/NWHEAT/`, 12,738 lines)

| File            | Lines | Contents                                                                 |
| --------------- | ----: | ------------------------------------------------------------------------ |
| `WH_APSIM.for`  | 1131 | Driver (adapted from `MZ_CERES`): phases, calls, pests, harvest residues |
| `WH_PHENOL.for` | 1763 | Phenology, `StageFlags`; inlined `nwheats_phase`, `nwheats_crown_temp`, `nwheats_set_zstag`, `nwheats_dc_code`, `nwheats_cfail`, `nwheats_germn` |
| `WH_COLD.for`   |  394 | Cold hardening and kill, snow cover                                      |
| `WH_GROSUB.for` | 3795 | Growth, partitioning, senescence, grain, N and water stress; inlined `nwheats_crtot`, `nwheats_gpp_stemwt`, `nwheats_respiration` |
| `WH_ROOTS.for`  | 1428 | `nwheats_set_adf`, `nwheats_ad_rtloss`, `nwheats_root_distrib`, `nwheats_rtdp`, `nwheats_rtlv`, `nwheats_add_sen_roots` |
| `WH_SW_SUBS.for`| 1094 | `set_swdef_new`, `nwheats_watup_new`, `nwheats_cwdmd`, `nwheats_cwpot` and array helpers |
| `WH_temp.for`   | 1490 | `nwheats_fac`, `germn`, `gndmd`, `grnit`, `lyrck`, `ndmd`, `nuptk`, `nsupply`, `plnin`, `bound_check_real_var` |
| `WH_NFACTO.for` |  365 | `WH_NFACTO`, `nwheats_set_nconc`, `nwheats_set_nfact`                    |
| `WH_NUPTAK.for` |  158 | `GrN_Ptl`                                                                |
| `WH_KUPTAK.for` |   53 | Potassium uptake                                                         |
| `WH_OPGROW.for` |  339 | `PlantGro.OUT`                                                           |
| `WH_OPNIT.for`  |  174 | `PlantN.OUT`                                                             |
| `WH_OPHARV.for` |  520 | Summary, overview, evaluation                                            |
| `WH_module.f90` |   34 | Shared state                                                             |

Most APSIM routines are inlined in DSSAT's code. The `!*!` comments mark the APSIM original.
Translate in DSSAT's order, keeping its variable names. Use the APSIM names only to name the
Python helpers that DSSAT itself keeps as routines.

## Layout in cropsimpy

New package `src/cropsimpy/crops/whaps/`, named after the model code like `cscer`, `mzcer`
and `crgro`:

| Module         | Fortran                                                        |
| -------------- | -------------------------------------------------------------- |
| `state.py`     | `WH_module.f90` and the `SAVE`d variables of each routine      |
| `init.py`      | `RUNINIT`/`SEASINIT` of the routines, reading CUL/ECO/SPE      |
| `model.py`     | `WH_APSIM.for`                                                 |
| `phenol.py`    | `WH_PHENOL.for`                                                |
| `cold.py`      | `WH_COLD.for`                                                  |
| `grosub.py`    | `WH_GROSUB.for`                                                |
| `roots.py`     | `WH_ROOTS.for`                                                 |
| `water.py`     | `WH_SW_SUBS.for`                                               |
| `nitrogen.py`  | `WH_NFACTO.for`, `WH_NUPTAK.for`, the N routines of `WH_temp.for`, `WH_KUPTAK.for` |
| `functions.py` | The rest of `WH_temp.for` (`nwheats_fac`, `lyrck`, `bound_check_real_var`) |
| `output.py`    | `WH_OPGROW.for`, `WH_OPNIT.for`                                |
| `opharv.py`    | `WH_OPHARV.for`                                                |

Each module names its Fortran sources in its docstring. Keep Fortran's 1-based arrays.
`dlayr_nw` and the other APSIM arrays are in mm. Use `single()` and the helpers in
`cropsimpy.core.fortran` where a result depends on them, and add with loops, never `sum()`.

## Steps

Each step ends with its tests passing and one commit. The checks of step 6 run from step 2
onwards.

1. **Selection and inputs.**
   - Add `"WHAPS": ("WH",)` to `MODEL_CROPS`, so that `model_name()` returns `WHAPS048`.
   - Read the CUL by IPVAR's format 850 and the ECO by format 3100, with the optional `TSEN`
     and `CDAY`. Make sure `read_spe` reads every row of `WHAPS048.SPE` as the Fortran reads it
     (by position where DSSAT does), including `rootfr`, the text row and the phosphorus table.
   - Copy `WHAPS048.{CUL,ECO,SPE}` to `tests/data/inputs/` and `WHAPS048.PST` to the pest
     data, and add them to `NOTICE`.
   - Test: cropsimpy does not write `DSSAT48.INP`. `model_name()` returns a string and the
     simulation passes its inputs in memory. So the test compares the resolved model and the
     input values, rounded as DSSAT's formats round them, with the same fields of the
     `DSSAT48.INP` that the Fortran wrote for the three experiments (`read_inp` in
     `tests/conftest.py`, as the CSCER and MZCER tests do). A writer of that file is not part
     of this port. If it is ever wanted byte for byte, it is a deliverable of its own.
2. **Phenology without stress.** `WH_PHENOL`, `WH_COLD` and the driver in potential
   production (`WATER = N`, `NITRO = N`), with growth stubbed only as far as phenology needs.
   Compare `GSTD`, `DCCD` and the stage dates of `Summary.OUT` (`ADAT`, `MDAT`, `EDAT`).
3. **Growth in potential production.** `WH_GROSUB` without stresses, `WH_ROOTS` (root depth
   and `RLV`), `nwheats_cwpot`/`cwdmd`, `PLANT` passing `UH2O` to SPAM, and harvest residues.
   Every column of `PlantGro.OUT` and `Summary.OUT` must match in every treatment of the three
   experiments.
4. **Water balance.** `set_swdef_new`, `nwheats_watup_new`, the aeration deficit
   (`nwheats_set_adf`, `ad_rtloss`) and XTRACT receiving the plant's uptake. Compare
   `SoilWat.OUT`, `ET.OUT` and `PlantGro.OUT` (`WSPD`, `WSGD`).

   Add a `WATER = Y` test of the hand-over of the uptake to SPAM. Take a run with a sharp
   change in uptake from one day to the next, and compare each layer on days t and t+1
   with a Fortran trace of `rwu_nw` and of the `RWU` of `XTRACT`. Include a day on which the
   sum of `UH2O` is not above `1.E-6`, so that the fallback to SPAM's own extraction is
   covered. The test must fail with a shift of one day and with a factor of ten.
5. **Nitrogen.** `WH_NFACTO`, `nwheats_set_nconc`/`set_nfact`, demand (`ndmd`, `gndmd`),
   supply and uptake (`nsupply`, `nuptk`, `GrN_Ptl`), grain N (`grnit`), and senesced N to the
   soil (SENESCE, with lignin). Compare `PlantN.OUT`, `SoilNi.OUT` and the balances
   (`SoilNiBal.OUT`, `SoilNBalSum.OUT`).
6. **Options.** Each option gets a reference run and a test. These are the switches NWheat
   has, beyond those CSCER already covers:
   - phosphorus (`PHOSP = Y`) and potassium (`POTAS = Y`): DSSAT does not run either with
     WHAPS, so these are negative reference cases (see "Phosphorus and potassium" below);
   - pests and diseases (FileT damage with `WHAPS048.PST`);
   - snow and frost: the `SNOW` switch (1), `TTHLD`/`FRSTF` turned on, and cold kill (a crop
     failure must set `MDATE` and `CropStatus` as DSSAT does);
   - temperature effects on grain number (`GRDUH`, `GRDUL`, `DTTF` turned on together), and
     canopy temperature (`TCSLP`, `TCINT` with `VPDF`);
   - CO2 (`TEFAC`, `RUEFAC` on and off, `CO2X/CO2Y`) and ozone (`FOZ1`, `SFOZ1`, `OBASE` with
     an `OZON7` column in the weather);
   - flooding and water tables (aeration deficit), and the ET methods and `MESEV = S`;
   - automatic planting and harvest; sequences, seasonal runs and sessions (the `SAVE`d state
     of `WH_*` between runs); forecasts; `FROPT` and CSV outputs.
7. **Reports.** `WH_OPHARV`: `Summary.OUT` (every value), `OVERVIEW.OUT` and `Evaluate.OUT`
   against FileA/FileT. Also the messages in `WARNING.OUT` and `INFO.OUT`.
8. **Both engines, docs and IDE.**
   - Run the suite with and without the compiled extension.
   - Write the package docstring with a short `pyrun` example (KSAS8101 with NEWTON, one
     treatment), and update the model table in `plant.py` and `README.md`.
   - Make the Cultivar Editor open the WHAPS files. On `main` (`5d712c7`) it reads
     `WHAPS048.CUL` and refuses `WHAPS048.ECO` with "Check TSEN on line 59":
     `_genotype_table` in `website/runtime/webrun_inputs.py` accepts empty cells only on its
     CROPGRO path. The editor also picks its descriptions from the column names
     (`website/ide/cultivar-coefficients.js`): `PPSEN` means CROPGRO and `GDDE` means maize,
     and the WHAPS files have both. Identify WHAPS explicitly, keep the blank optional `TSEN`
     and `CDAY` cells blank on export, and test opening, editing and reloading the official
     files with the same effective defaults as `WH_PHENOL` (6 and 15).
   - In the Web and desktop IDE, add WHAPS coefficient descriptions and units to
     `website/ide/cultivar-coefficients.js`, a WHAPS choice for new wheat cultivar files, and
     the WHAPS files in `website/Dockerfile` and `desktop/examples.txt`.
   - Cropy's SDK reference is regenerated by the build.

### Phosphorus and potassium

DSSAT does not run WHAPS with either. `IPSIM.for:899-989` enables phosphorus only for
`CRGRO`, `MZCER` and `SGCER`, and potassium only for `MZCER` and `RICER`. Any other model
stops there. Checked on 2026-12-18 with `KSAS8101.WHX` and `WHAPS048` in the reference image:

| `WATER` | `PHOSP` | `POTAS` | DSSAT                                                            |
| ------- | ------- | ------- | ---------------------------------------------------------------- |
| Y       | Y       | N       | Stops in `IPSIM`, error 6: "Phosphorus model not enabled for this crop" |
| Y       | N       | Y       | Stops in `IPSIM`, error 7: "Potassium model not enabled for this crop"  |
| Y       | Y       | Y       | Stops on phosphorus, which `IPSIM` checks first                  |
| N       | Y       | N       | `IPSIM.for:635-639` resets `PHOSP` and `NITRO` to `N`: all six treatments finish |
| N       | N       | Y       | Stops on potassium: `WATER = N` does not reset `POTAS`           |

Each row is a reference case. cropsimpy must end the same way, with the same message, and
check the switches in the same order.

`WH_GROSUB` still calls `P_Ceres` (`WH_GROSUB.for:1500` and `1742`), and the call to
`WH_KUPTAK` is commented out (`WH_GROSUB.for:1496`). Translate what the Fortran has, but no
WHAPS run reaches that code with phosphorus or potassium on. Keep any test that calls those
routines directly apart from the tests of what a WHAPS run does, and say in it that
DSSAT-CSM cannot reach that code.

## Reference runs

The trial runs (`dscsm048 WHAPS048 A <exp>.WHX` in `dssat-csm-ref:4.8.6.4`, `--network none`)
were done on 2026-12-18. All three wheat experiments run to the end with WHAPS:

| Experiment     | Treatments | Cultivar (present in `WHAPS048.CUL`) | Notes                             |
| -------------- | ---------: | ------------------------------------ | --------------------------------- |
| `KSAS8101.WHX` |          6 | IB0488 NEWTON (winter wheat)          | 7 "pnout bound check" warnings    |
| `SWSW7501.WHX` |         14 | IB1500 MANITOU                        |                                   |
| `RORO7401.WHX` |          8 | IB1015 MARIS FUNDIN                   | 2 "pnout" warnings; its weather lacks `TAMP` (default 5.0 °C, a weather warning) |

Keep the references in `tests/data/whaps_*` (`whaps_ksas8101_potential/`,
`whaps_swsw7501_water_trt1/`, ...). Each folder gets the modified FileX and the DSSAT outputs.
Document each folder in a new `tests/data/README.md` section, "Wheat (APSIM-NWheat, model
`WHAPS048`)", with the command that regenerates it, as the maize section does. Tests:
`tests/test_whaps_potential.py`, `_water.py`, `_nitrogen.py`, `_options.py` and
`_outputs.py`, with the shared criteria of `tests/conftest.py`. Do not loosen a tolerance.
List any irreducible single-precision tie by run, day and variable.

## Coordination with other branches

- `claude/cropgro-completo` (not merged yet) rewrites `io/genotype.py` ("read every CROPGRO
  species, ecotype and cultivar file by position") and touches `plant.py`, `simulation.py`
  and `spam/spam.py`. Rebase this branch on `main` after it merges, before step 1 is
  finished.
- The generic pest module for CROPGRO and CERES-Maize is on `main` since PR 13. Reuse it for
  NWheat's pests in step 6 instead of duplicating it.
- The Cultivar Editor (PR 12) does not open `WHAPS048.ECO` today. Step 8 says why and what
  to change.

## Review of 2026-12-18

The review comments of PR 15 are worked into this plan: the one-day lag of the water uptake
and its test (step 4), the width of `PlantGro.OUT`, the test of the inputs against
`DSSAT48.INP` (step 1), phosphorus and potassium as negative cases, and the Cultivar Editor
(step 8). Their facts were reproduced in `dssat-csm-ref:4.8.6.4`: the 28 treatments of the
three experiments finish with `WHAPS048`, the `PlantGro.OUT` headers have 51 and 52 fields,
and the five switch runs end as the table above says. The editor's parser was run on `main`
(`5d712c7`). The call order of the water uptake was read from the Fortran, not traced.

## Afterwards

`Plant/NTEF/` (tef, `TFAPS`) is a near copy of NWheat: the same driver, phenology and growth,
with its own CUL format 1855. Port it on its own branch after this one, reusing the `whaps`
package where the Fortran is the same.
