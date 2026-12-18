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

  In `LAND.for`, SPAM runs before PLANT in both `RATE` and `INTEGR`. Step 3 must establish on
  which call `rwu_nw` is computed and which SPAM call consumes it. If XTRACT uses the uptake
  computed the day before, the port must reproduce that one-day lag, not fix it.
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
- **Outputs.** `WH_OPGROW` writes `PlantGro.OUT` with 51 columns, among them `DCCD`, `GSTD`,
  `G#AD2`, `KSTD`, `TPSM` and `CWID`. `WH_OPNIT` writes `PlantN.OUT` with 22 columns, among
  them `NFact1` to `NFact4`, `RootN` and `lfshthN`. `WH_OPHARV` writes `Summary.OUT`, `OVERVIEW.OUT` and `Evaluate.OUT`.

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
   - Add `"WHAPS": ("WH",)` to `MODEL_CROPS`. Make `model_name()` write `WHAPS048` to
     `DSSAT48.INP`.
   - Read the CUL by IPVAR's format 850 and the ECO by format 3100, with the optional `TSEN`
     and `CDAY`. Make sure `read_spe` reads every row of `WHAPS048.SPE` as the Fortran reads it
     (by position where DSSAT does), including `rootfr`, the text row and the phosphorus table.
   - Copy `WHAPS048.{CUL,ECO,SPE}` to `tests/data/inputs/` and `WHAPS048.PST` to the pest
     data, and add them to `NOTICE`.
   - Test: `DSSAT48.INP` from cropsimpy matches DSSAT's for the three experiments.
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
5. **Nitrogen.** `WH_NFACTO`, `nwheats_set_nconc`/`set_nfact`, demand (`ndmd`, `gndmd`),
   supply and uptake (`nsupply`, `nuptk`, `GrN_Ptl`), grain N (`grnit`), and senesced N to the
   soil (SENESCE, with lignin). Compare `PlantN.OUT`, `SoilNi.OUT` and the balances
   (`SoilNiBal.OUT`, `SoilNBalSum.OUT`).
6. **Options.** Each option gets a reference run and a test. These are the switches NWheat
   has, beyond those CSCER already covers:
   - phosphorus (`PHOSP = Y`, `P_Ceres`) and potassium (`POTAS = Y`, `WH_KUPTAK`);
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
   - In the Web and desktop IDE, add WHAPS coefficient descriptions and units to
     `website/ide/cultivar-coefficients.js`, a WHAPS choice for new wheat cultivar files, and
     the WHAPS files in `website/Dockerfile` and `desktop/examples.txt`.
   - Cropy's SDK reference is regenerated by the build.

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
- `claude/plagas-completas` ports the whole generic pest module for CROPGRO and CERES-Maize.
  Reuse it for NWheat's pests in step 6 instead of duplicating it.
- The Cultivar Editor (PR 12) reads named ECO files by 6-column slots from column 24. That
  matches format 3100, so `WHAPS048.ECO` should open in it. Check this in step 8.

## Afterwards

`Plant/NTEF/` (tef, `TFAPS`) is a near copy of NWheat: the same driver, phenology and growth,
with its own CUL format 1855. Port it on its own branch after this one, reusing the `whaps`
package where the Fortran is the same.
