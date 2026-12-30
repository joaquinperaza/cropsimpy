# Reference data

cropsimpy is validated against the outputs of the Fortran DSSAT-CSM. This folder holds the
inputs and the outputs of those reference runs. cropsimpy itself never runs DSSAT: the outputs
were generated once and are kept here.

## Current comparison criteria

The regression tests use half a unit of the last printed digit for numerical
fields, including the daily and seasonal water, carbon, nitrogen and phosphorus
balance residuals. They check dates, treatment identity and missing values
separately. A residual can be nonzero in both models. Historical notes below
describe discrepancies observed while translating earlier versions. The tests
record the current comparisons and any exclusions for unavailable fields.

## Versions

| What                | Repository                                  | Version  | Commit    |
| ------------------- | ------------------------------------------- | -------- | --------- |
| DSSAT-CSM (source)  | https://github.com/DSSAT/dssat-csm-os       | v4.8.6.4 | `25c93b9` |
| DSSAT data          | https://github.com/DSSAT/dssat-csm-data     | v4.8.6.0 | `6f83f1f` |

DSSAT-CSM was compiled with gfortran 13 (`cmake -DCMAKE_BUILD_TYPE=RELEASE`). The official
Windows release is compiled with another compiler, so its outputs may differ in the last digit.

## CERES-Rice and CERES-Sorghum

Run `python -m pytest -q tests/test_ceres_coupled.py` to reproduce the comparisons
without a Fortran installation. Each simulation starts from FileX, weather, soil
and genotype inputs. The Python crop model supplies its own growth, root uptake
and soil states throughout the run. Reference outputs enter only the assertions.

| Model | Experiments | Treatments | PlantGro days | Daily values per mode |
| --- | --- | ---: | ---: | ---: |
| RICER | DTSP8502, IRMZ8601, IRPI8001, IRPL8501, PULU0001, UAFD0011, UAFD0012 | 69 | 6,995 | 2,332,476 |
| SGCER | CSKU8201, ITHY8001, ITSA1415 | 22 | 2,688 | 1,714,880 |

Mode C runs each treatment independently. Mode A runs each experiment as a batch
and exercises the state that DSSAT retains between treatments. Each mode checks all
83 fields from SDAT onward in Summary.OUT, plus every printed field in PlantGro,
PlantN, SoilWat, SoilNi, SoilTemp and ET. The tests also check FloodW and FloodN
where printed for rice, and PlantP and SoilPi where printed for sorghum. They include all
printed fields in Weather, SoilWater, Mulch, SOMLITC/N/P, N2O, GHG and MgmtOps when present.
Match each file by its run number because a batch may omit files for selected treatments.
Integers use Fortran NINT and fixed-point values use the precision of each printed field.

Seasonal mode N adds 1,560 rice seasons (UAFD7465, 52 treatments over 1974–2003)
and 69 sorghum seasons (ITHY7501, three treatments over 1975–1997). The tests check
treatment identity and 83 fields per season from the OSU file, including grain
yield, aboveground biomass, stage dates, water balance and nitrogen uptake.
The seasonal tests request summary output only.

The reference is the Linux build of DSSAT-CSM 4.8.6.4. In an independent macOS
build the grain yield of UAFD7465 treatment 39 in 1994 printed as 8,803 kg/ha.
The Linux reference prints 8,804 and the Python result of 8,803.5009765625 rounds
to 8,804. The regression uses the Linux value without a special tolerance.

### Regenerating the coupled references

Use the source and data versions above. The two CERES soil files in `inputs/`
contain the ten profiles used from SOIL.SOL, IC.SOL, PU.SOL and UA.SOL. The
weather archive holds the original 53 annual ITHY and UAFD files. Fortran reads
the distribution's complete soils, weather and genotype files. Use a separate
working directory for each run so DSSAT cannot append to an earlier report.

1. Copy each experiment and the matching FileA and FileT, if present, from `inputs/`
   to a directory named `<experiment>_base` under a fresh output root. Run
   `dscsm048 RICER048 A DTSP8502.RIX` for DTSP8502. Substitute the corresponding
   FileX for each experiment and use `SGCER048` for sorghum.
2. For each TRNO, place the same inputs in `<experiment>_C<TRNO>` and run
   `dscsm048 RICER048 C DTSP8502.RIX 4` for treatment 4, for example.
3. In `ITHY7501_base` and `UAFD7465_base`, use the respective SNX file and a
   seasonal BATCH.v48 containing one entry per treatment in ascending order,
   with RP 1 and SQ, OP and CO 0. Run `dscsm048 SGCER048 N BATCH.v48` for ITHY7501
   and `dscsm048 RICER048 N BATCH.v48` for UAFD7465. Keep both OSU files.
4. From the repository root run
   `PYTHONPATH=src python tests/data/ceres_coupled/pack.py <output-root> <DSSAT48/Weather>`.
   The script preserves the printed fields as text and stores a separate batch table only
   when it differs from the independent output.

Additional rice tests cover sowing methods, transplant shock, cultivar and seedling
age, puddling, automatic and forced planting and a three-year run. Regenerate those
variants with `python tests/data/ricer_growth/generate.py <DSSAT48>`. See
[the rice root driver](ricer_roots/README.md) for the isolated soil-layer tests
and [the sorghum report fixtures](sgcer_reports/README.md) for the cold day,
partial harvest and six simultaneous pest damage variables.

Run `pytest tests/test_ceres_csv.py` to compare 115 CSV files from mode A. The
checks cover the headers and all rows, including field order, spaces and decimals.
Only line endings are normalized. To regenerate the fingerprints, use separate
`<experiment>_base` directories with the same inputs and set FMOPT to C (column
98 of each OUTPUTS record). Run the Fortran model in mode A, then run
`python tests/data/ceres_coupled/csvref.py <csv-output-root>` in the development
container. Do not reuse directories that contain outputs from earlier runs.

The same mode A and C runs also check the observed FileA fields in Evaluate,
EnvSum, OVERVIEW, RunList, the water, nitrogen, carbon and phosphorus balances
where printed, management events, warnings and information messages. To regenerate
the compressed secondary reports from the reference output directories, run
`PYTHONPATH=src:tests python tests/reference/ceres_secondary.py <output-root>`.

`sgcer_seasons_pests/` is treatment 1 of `Seasonal/ITHY7501.SNX` for three seasons
(`NYERS = 3`) with `DISES = Y`, the daily reports and a FileT (`ITHY7501.SNT`) whose pests
destroy 5 % of the plants a day from day 200 to day 210, which `IPPROG` moves by a year each
season (`dscsm048 SGCER048 N BATCH.v48`). `SG_CERES` reads the planting details when the run
starts (`RUNINIT`) and not in its seasons (the reading of its `SEASINIT` is commented out), so
a season starts with the population that the one before left: of the 18 plants per m2, 10.2
reach the end of the first season, 5.8 that of the second and 3.3 that of the third, and the
grains per plant (`H#UM`) are 2421.1, 4065.6 and 7221.2. The test compares the 83 fields of
the summary of each season and every day and column of `PlantGro.OUT`, `PlantN.OUT` and
`Pest.OUT`.

### The option matrix (`sgcer_matrix/`)

The three experiments use few of the options that DSSAT-CSM accepts with `SGCER048`.
`tests/reference/sgcer_variants.py` writes the inputs of 291 variants of them (the cells of
`CELLS`), each with a switch, a method, a management rule, an output control, a genotype
coefficient or a run mode changed; DSSAT-CSM 4.8.6.4 ran each one in a fresh folder, and
`tests/test_sgcer_matrix.py` simulates the same session and compares **every output file
that DSSAT-CSM wrote**, each value at the precision printed (`reference.validate_soybean.
difference`: half a unit of the last decimal, no relative tolerance) and each text line as
it is: 290 cells packed, 534 runs, 7,278 files and 25.9 million fields, with both engines.

DSSAT-CSM ran 281 of those cells in the Docker image `dssat-csm-ref:4.8.6.4`, as below. The
other nine (`session_nitro_nyn`, `session_water_nyn`, `session_pests_yny`,
`sequence_nitro_n_phosp_y`, `sequence_nitro_n_first`, `sequence_water_n_first`,
`sequence_godwin_metmp_e`, `seasonal_metmp_e` and `sequence_water_table`) come from DSSAT-CSM
4.8.6.4 built from the same sources with gfortran 13.3.0 on Windows and linked with the mathematical functions of glibc
2.36. That program also ran the cells of the image: it wrote the same files, but for four
values of `seasonal_simmeteo` (see the last-bit differences).

```bash
OUT=$(mktemp -d)
PYTHONPATH=src:tests python tests/reference/sgcer_variants.py "$OUT"
for cell in "$OUT"/*/; do
    # A folder's own SGCER048.CUL or .ECO replaces DSSAT's; EXIT keeps the exit status.
    mounts=""
    for f in SGCER048.CUL SGCER048.ECO; do
        [ -f "$cell$f" ] && mounts="$mounts -v $cell$f:/opt/dssat/Genotype/$f:ro"
    done
    docker run --rm --network none --ulimit core=0 --user "$(id -u):$(id -g)" \
        -v "$DATA:/data:ro" -v "$cell:/work" $mounts -w /work \
        dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 $(cat "$cell/COMMAND")
    echo $? > "$cell/EXIT"
done
PYTHONPATH=src:tests python tests/reference/sgcer_matrix.py "$OUT/plant_a"   # one cell
PYTHONPATH=src:tests python tests/reference/sgcer_matrix.py --pack "$OUT" tests/data/sgcer_matrix $(ls "$OUT")
PYTHONPATH=src:tests python tests/reference/sgcer_matrix.py --manifest "$OUT" tests/data/sgcer_matrix/manifest.json
```

`sgcer_matrix.py` takes the weather, the soils and the climate that a cell does not hold
from `dssat-csm-data` mounted at `/data`, then from `inputs/`; the tests take the weather of
Patancheru (1975 to 1997) from `ceres_coupled/seasons.zip` and the climate from
`sgcer_matrix/ITHY.CLI` (`dssat-csm-data/Weather/Climate`, unchanged). A fixture
(`<cell>.tar.xz`) holds the FileX, FileA and FileT of the cell, its batch file, the files
that it changes (`SGCER048.CUL`, `SGCER048.ECO`, a weather file) and every output file of
DSSAT-CSM. `manifest.json` records for each cell its command, the runs, files and fields
compared, how both programs stopped and the known differences. The cell `harvs_g_5`
(harvest at a stage that sorghum never reports: DSSAT-CSM runs on for 20 years, 2.96 million
fields, all equal) is not packed; `weather_ends_before_stage` is the same run with one year
of weather.

| Cells | What changes | Base |
| ----- | ------------ | ---- |
| `potential*`, `water_only*`, `symbi_y`, `co2_d`, `co2_w`, `phosp_y_no_soil_p`, `potas_y` | Water, nitrogen, symbiosis, phosphorus, potassium and CO2 switches | ITHY8001 1, CSKU8201, ITSA1415 (16 runs) |
| `phosp_n`, `phosp_godwin*`, `phosp_h`, `phosp_h_godwin`, `phosp_h_no_file` | Phosphorus off, with the CERES organic matter (one run and the 16 treatments), and from Hedley fractions (`PHOSP = H`, a hypothetical `ITSA1415.SGH`) with both organic matter methods and without the file | ITSA1415 6 |
| `evapo_{f,p,s,t,d,m,h,z}`, `infil_{r,n}`, `photo_{l,r}`, `mesom_g`, `mesev_s`, `mesol_{1,3}`, `nswit_{0,8}` | Evapotranspiration, infiltration, photosynthesis, organic matter, soil evaporation, soil layers, N options | ITHY8001 1 |
| `metmp_e*`, `meghg_1*`, `plastic_mulch*`, `no_initial_conditions`, `initial_residue`, `initial_conditions_later` | EPIC soil temperature, DayCent gases, a plastic mulch, a run without initial conditions, with another residue, and with conditions dated after the start | ITHY8001 1, CSKU8201 3 |
| `wther_{w,s,g}`, `wther_w_csku` | WGEN, SIMMETEO and a `.WTG` file; a station without climate file | ITHY8001 1, CSKU8201 1 |
| `plant_a*`, `plant_f`, `potential_plant_{a,f}`, `plme_*`, `plds_*`, `plrs_missing`, `plrd_*`, `ppo*_missing`, `population_missing`, `pldp_*`, `pdate_missing`, `start_{p,e}`, `edate_given`, `deep_sowing` | Automatic and forced planting (planted, window failed, too cold, dry topsoil, window before the start), the nine planting methods, distributions, missing and invalid planting details | ITHY8001 1 |
| `irrig_*`, `flood*`, `bund`, `water_table*`, `drains*` | Irrigation options A F E T P W N D R, efficiencies, methods, growth-stage lines, drip depth; bunds, flood and puddling; water table; tile drains | CSKU8201 1 |
| `ferti_{n,a,f,d}`, `fert_*` | Fertilizer options, 18 materials, 19 application methods, slow release, inhibitors, depths, a missing depth or amount | ITHY8001 1 and 2 |
| `resid_{r,d,a,n}`, `till_*`, `potential_till`, `chem_y`, `environment*` | Residue applications, tillage, chemicals, environmental modifications with every operator (and with six evapotranspiration methods) | ITHY8001 1 |
| `harvs_*` | Harvest on a date, days after planting, at stages 1 to 6, automatic (window, wet soil, late), `X`, harvest fractions | ITHY8001 1 |
| `ovvew_*`, `sumry_n`, `grout_n`, `caout_y`, `waout_n`, `niout_n`, `miout_*`, `diout_y`, `chout_y`, `opout_y`, `fname_y`, `vbose_{0,n,y,d,a}*`, `fropt_*`, `fmopt_c*`, `all_outputs_off`, `*_n_itsa` | Every output switch, `VBOSE` levels, `FROPT` 0 to 50, comma-separated files, files named after the experiment | ITHY8001 1, ITSA1415 6 (phosphorus) |
| `pbase_*`, `psat_alone`, `g2_*`, `p3_blank`, `p5_zero`, `phint_zero`, `g1_large_tillers`, `ecotype_*`, `cultivar_missing` | The second photoperiod method (`PBASE`, `PSAT`), the rounding of `G2`, coefficients of zero, the ecotype | ITHY8001 1 |
| `pest_*` | The 13 pests of `SGCER048.PST` alone and together, in a session, without water, with phosphorus; no FileT, a FileT without pests, day 301 | ITHY8001, ITSA1415 6 |
| `cold_day_grain_filling*`, `dry_seed`, `weather_ends_before_stage` | Maturity forced by a day without growth; a seed that never germinates; a crop that outlives its weather | ITHY8001 1, CSKU8201 1 |
| `mode_a_*`, `mode_b_*`, `mode_c_trt3` | Sessions of every treatment (`A`), batches (`B`), one treatment (`C`), with `VBOSE = D` | the three experiments |
| `session_*` | What a crop leaves to the next run of a session: harvests before maturity at several stages, a seed sown too deep, a crop never planted, with and without water, N, P and pests; N, water or pests off in some runs of the session (`session_nitro_nyn`, `session_water_nyn`, `session_pests_yny`) | ITHY8001, ITSA1415 |
| `seasonal_*` | Mode `N`: `ITHY7501.SNX` as distributed (69 seasons) and with daily outputs, CENTURY, automatic planting, harvest and irrigation, WGEN, SIMMETEO, pests that destroy plants, early harvest, deep sowing, EPIC soil temperature | ITHY7501 |
| `sequence_*` | Mode `Q`: maize (`MZCER048`), sorghum, soybean (`CRGRO048`), sorghum, three years, with CENTURY and with the CERES organic matter, with the EPIC soil temperature, with P but without N or water in every component or in the first, with a water table, and two replications of two years | soil and weather of ITHY8001 |
| `forecast*` | Mode `Y`: ITHY8001 in 1985 with ensembles of the years before, forecast dates in and at the start of the season, CENTURY and CERES organic matter, WGEN, automatic planting | ITHY8001 |

**Where DSSAT-CSM stops** (30 cells; cropsimpy raises an exception in all of them):
`forecast_blank_date` (`FORCST`: a blank forecast date is a date of zero), `potas_y` and `evapo_z` (`IPSIM`), `phosp_y_no_soil_p` (`SPINIT`),
`evapo_h` (`TRANS`, on the first day with leaves), `plant_a_window_before_start`,
`plme_invalid`, `plme_t_no_weight`, `plrd_negative`, `pldp_zero`, `pldp_over_100`,
`population_missing` (`IPPLNT`), `fert_depth_missing`, `fert_amount_missing` (`IPFERT`),
`pdate_missing`, `cultivar_missing`, `ecotype_missing`,
`ecotype_plam_zero`, `ecotype_plam_zero_other` (a `PLAM` of zero in an ecotype before the
one of the run), `pest_no_file_t`, `wther_w_csku` (no climate file), and with a
floating-point exception or an array out of bounds (no `ERROR.OUT`; `EXIT` holds the exit
status 136 or 2): `p3_blank`, `p5_zero`, `phint_zero`, `pest_leaf_stem`,
`pest_root_seed_plants`, `pest_artd`, `pest_nwpd` (pests that leave no leaf, root or plant),
`seasonal_pests_all_plants` and `pest_day_301`. After a crash the lines in the buffers of
DSSAT's files are lost, so the day of the crash is only known to be later than the last day
written: the tests check that cropsimpy does not stop before it.

**What the runs show of DSSAT-CSM** (each was a difference of cropsimpy before this work):

- `SG_CERES` reads the population in `RUNINIT` only: plants that pests destroy, or the zero
  population of a seed sown too deep, last through the seasons of a seasonal run.
- No initialization sets `ISTAGE`, `CUMDTT`, `GNUP`, `RTDEP` or `DTT`. After a crop harvested
  before maturity, `SG_OPHARV` counts the days before the next sowing in the stress phase of
  the stale stage (`OVERVIEW.OUT`, `EnvSum.OUT`), `SG_ROOTGR` deepens the roots of the sowing
  day at the rate of a crop past 275 degree days (every daily file changes), a crop that
  does not mature reports the grain N of the last that did (`GNAM`), and a crop that is
  never planted prints the stale root depth and thermal time on its last day.
- A crop that outlives its weather ends as a normal run: `WEATHR` reads the day with a copy
  of the control variable, so the error code never reaches `CSM` (`Evaluate.OUT`,
  `OVERVIEW.OUT`, `INFO.OUT`).
- `PEST` reads the FileT in `SEASINIT`, after the soil modules (the order of `WARNING.OUT`).
- `MgmtOps.OUT` is written only with an irrigation, fertilizer, residue, tillage or chemical
  option on (`DPRINT`).
- In a sequence the header names the component as the treatment and keeps the initial
  residue of the first run; with the CERES organic matter it shows `INFIL:N`, and `IPSIM`
  warns once, after `MODELN`. The runs are numbered again in each replication: the title of
  `OVERVIEW.OUT` and the surface buffer of the methane model belong to the first run of the
  session only. The first methane of a session in a later run (a member of a forecast, a
  component of a sequence) starts without that buffer.
- A forecast with generated weather reports the coordinates of the observed weather file.
- With the Hedley fractions (`PHOSP = H`) `Summary.OUT` has no organic P (`OPTAM`, `OPAM`),
  and `IPHedley_C` warns of a file it cannot use before `SOMINIT_C` warns of its layers.
- `IPPLNT` and `IPFERT` stop a run with an invalid planting method, row direction or
  transplant weight, and with a fertilizer application without depth or amount of N.

- A run without N or without water prints what the last run with them left: the N of the leaves
  and of the stem in `PlantGro.OUT` and `PlantN.OUT` (`session_nitro_nyn`, `session_water_nyn`).
- The EPIC soil temperature reads the dry matter of the crop that `OPVIEW` puts: CROPGRO,
  CERES-Maize, sorghum, rice and NWheat cover the soil; CSCER and CSCRP do not
  (`sequence_godwin_metmp_e`, `seasonal_metmp_e`).
- In a sequence or a farm, `IRRIG` reads the initial depth of the water table (`ICWD`) in the
  first run alone. The runs after it have no water table, until an irrigation operation `IR007`
  brings one, and the next run has none again (`sequence_water_table`).
- A season without phases writes its line of `EnvSum.OUT` after the header, in the same line
  (`environment_abort`).

**What CERES-Sorghum does that may look like an error of the port** (each reproduced, and
checked by the cell named):

- *The second photoperiod method* (`PBASE` and `PSAT`, both above 0.01; with one of them the
  standard method runs: `pbase_alone`, `psat_alone`). `SG_PHENOL` sets `SIND` from the rate
  but never adds to `CUMP2`, and stage 2 still ends by the test `CUMP2 >= RATEIN`: panicle
  initiation comes on the first day of stage 2 whose rate is zero or negative (day length
  at or above `PBASE` with `PSAT < PBASE`: `pbase_ends_stage_2`, 12 and 11 h, anthesis
  1980230 instead of 1980236), and never otherwise (`pbase_never_ends_stage_2`, 16 and
  12.5 h; `pbase_psat_above`): the crop stays in stage 2 until the weather ends.
- *The crop receives rounded coefficients.* The input module writes one decimal for `P1`,
  `P2O`, `P2R`, `PANTH`, `P3`, `P5`, `PHINT`, `G1` and `G2` and two for `P2`, `P4`, `PBASE`
  and `PSAT`, after it stored them as REAL: a `G2` of 5.954 or 5.98 grows as 6.0 and 5.95
  (5.9499998) as 5.9 (`g2_5954`, `g2_598`, `g2_595`). A coefficient of zero stops DSSAT-CSM
  with a floating-point exception on the day it divides by it (`p3_blank`, `p5_zero`,
  `phint_zero`); a missing ecotype and a `PLAM` of zero in any entry before the ecotype of
  the run stop it with a message (`ecotype_missing`, `ecotype_plam_zero_other`).
- *N uptake and root growth go on after maturity* (`harvs_d_140`, `harvs_r_late`):
  `SG_GROSUB` is not called from stage 6 on, so the uptake and the root growth of the last
  day repeat until harvest.
- *A harvest during grain filling reports no yield* (`harvs_d_90`, `harvs_r_grain_fill`):
  `PlantGro.OUT` has the grain of the last day, `Summary.OUT` a yield of zero and no
  maturity date; the yield is computed only at maturity.
- `GSTD` is 6 from the end of grain filling and 7 from the day of maturity, the day after.
  `MgmtEvent.OUT` has no "Start Sim" stage (`SG_PHENOL` clears the stage dates).
- *Deep sowing kills the seed* when `50 + GDDE*SDEPTH` exceeds `DGET` (`deep_sowing`, crop
  status 12); a seed in dry soil waits until the weather ends (`dry_seed`); a day without
  growth in grain filling ends the crop ("matured early", `cold_day_grain_filling*`).
- `OVERVIEW.OUT` and the stress tables never show P stress (`SG_OPHARV` has P factors of its
  own, fixed at 1), while `PlantGro.OUT` does (`mode_a_itsa`). `PlantP.OUT` starts a run of
  a session with the root, shell and grain masses of the run before, until emergence.
- `SG_ROOTGR` deepens the roots from the planting day, on top of the 0.15 cm per degree day
  of stage 9; the days a layer has been saturated (`TSS`) are never reset between runs.
- The model computes no canopy height: `PLANT` sets it to 0.5 m from the first day with
  leaf area under `EVAPO = D` (`evapo_d`, `CHTD`), and it is 0 with the other methods.
- With pests, DSSAT-CSM stops on day 301 of a simulation (`pest_day_301`, an array of the
  pest module), and pests that leave no leaf, root or plant stop it with a floating-point
  exception (`pest_leaf_stem`, `pest_artd`, `pest_nwpd`, `seasonal_pests_all_plants`).

**Last-bit differences** (1 cell, pinned in `manifest.json` and in `TIES` of the test):

- With SIMMETEO (`seasonal_simmeteo`) four values of the 124,130 differ from the stored files:
  `EOAC` 356.76 against 356.75, `EPAA` 1.605 against 1.604, `N2FLC` 2.363 against 2.364, and
  the final balance of `SoilNoBal.OUT` 0.001 against 0.000. The cause is not in cropsimpy
  alone: DSSAT-CSM 4.8.6.4 built with gfortran 13.3.0 on Windows and linked with the
  mathematical functions of glibc 2.36, with and without FMA, reproduces every other file of
  the matrix and writes in this cell the values that cropsimpy computes. What differs in the
  machine that ran the stored files is not known.

## Canola seasons

The five original `.CNX` experiments in `canola/` have 14 treatments. The three Ontario
experiments each have four nitrogen rates. NOTH1201 and NOTH1301 use CENTURY.
NOTH1401 uses Godwin, as specified by `MESOM = G` in its FileX. DSSAT turns off symbiotic nitrogen fixation for canola even when the FileX
requests it. The two Sardinian experiments (USON0801 and USOT0801) cross New Year.
Tests check the measured dates both when FileA is discovered automatically and when
the caller supplies observations. The weather and soil inputs are in `inputs/canola/`
and the three CNGRO048 genotype files are in `inputs/`.

Run `python -m pytest -q tests/test_canola*.py` from the repository root after installing
the package or setting `PYTHONPATH=src`. The tests read the original DSSAT output from
`canola/*/Summary.OUT`, `canola/reports.zip` and `canola/supplemental.zip`. Each run uses the
experiment and its inputs. Tests compare the outputs only after the simulation.

To regenerate the references, set `DATA` to the absolute path of the DSSAT data checkout
above, and use a new directory per experiment. The Docker image contains the unmodified
Fortran executable. Run from the repository root.

```bash
export PYTHONPATH=src
REFERENCE=$(mktemp -d)
for file in "$DATA"/Canola/*.CNX; do
    exp=$(basename "$file" .CNX)
    mkdir "$REFERENCE/$exp"
    cp "$DATA"/Canola/"$exp".CN* "$REFERENCE/$exp/"
    docker run --rm --network none --user "$(id -u):$(id -g)" \
        -v "$DATA:/data:ro" -v "$REFERENCE/$exp:/work" \
        dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 CRGRO048 A "$exp.CNX"
done
python tests/reference/soybean_reports.py "$REFERENCE" "$REFERENCE/reports.zip" --crop CN
python tests/reference/soybean_reports.py "$REFERENCE" "$REFERENCE/supplemental.zip" --crop CN --supplemental
python tests/reference/validate_soybean.py --crop CN --reference "$REFERENCE" \
    --data tests/data/inputs/canola --out "$REFERENCE/comparison" --check-tolerance
```

The 14 runs cover 706,517 fields. The tests require all numeric reports,
including soil, gases and balance summaries, to agree at printed precision.
They also verify the run list, output list, complete overview and 210 stage
records, including first flower N stress in NOTH1401 treatment 1.

For this diagnostic only, `canola/NOTH1401/first_flower_nstres.txt` contains the daily
`YRDOY` and `NSTRES` values of a separate instrumented Fortran run. To reproduce it,
log these variables after integration in CROPGRO, before rounding the output, and select
run 1, days 2014165 to 2014191 inclusive. The test compares all 27 daily values with
`1 - NSTD` and recomputes the OPVIEW mean using single precision. The archives contain
only reports from the unmodified Docker image.

All 120 management events, 114 informational messages and eight warnings agree.
The four detailed balance files contribute 48 sections. The tests treat a new
out-of-tolerance residual as a failure.

## The other CROPGRO crops (`crgro/`, `tests/test_crgro_crops.py`)

DSSAT-CSM 4.8.6.4 assigns 30 crops to CROPGRO (`Data/SIMULATION.CDE`). Besides soybean and
canola, 25 of them have a species file and example experiments in the DSSAT data repository;
napier grass and pea have neither, and every bahia experiment and two of brachiaria name the
FORAGE model (`SMODEL` PRFRM), which is another model. `crgro/<crop>/` holds, for each of the
124 experiments that DSSAT runs with CROPGRO, its FileX, FileA and FileT as distributed and
DSSAT's `Summary.OUT`; `reports.zip` and `supplemental.zip` hold the other outputs of the same
runs. `inputs/crgro/Weather` has the 165 weather files and `inputs/crgro/Soil` the soil profiles
they use (each profile as it is in its file of the data repository, under the name of that
file); the genotype files are in `inputs/`.

| Crop | Experiments | Treatments | Numeric fields | Lines of `OVERVIEW.OUT` |
| --- | ---: | ---: | ---: | ---: |
| AM amaranth | 2 | 12 | 381,078 | 1,784 |
| BC carinata | 6 | 18 | 1,669,608 | 2,860 |
| BG bambara groundnut | 2 | 8 | 501,688 | 1,281 |
| BN dry bean | 6 | 65 | 2,337,790 | 10,361 |
| BR brachiaria | 7 | 28 | 11,614,456 | 3,967 |
| CB cabbage | 4 | 33 | 246,442 | 3,380 |
| CH chickpea | 6 | 60 | 1,866,174 | 9,594 |
| CI chia | 3 | 9 | 628,419 | 1,399 |
| CO cotton | 3 | 5 | 342,559 | 819 |
| CP cowpea | 4 | 15 | 400,348 | 1,970 |
| FB faba bean | 2 | 6 | 393,460 | 938 |
| FX flax | 2 | 2 | 96,286 | 313 |
| GB green bean | 1 | 5 | 154,783 | 784 |
| GY guar | 5 | 39 | 2,062,980 | 6,109 |
| HM hemp | 4 | 15 | 1,616,671 | 2,354 |
| LT lentil | 10 | 92 | 12,198,955 | 13,980 |
| PN peanut | 21 | 111 | 6,152,007 | 17,052 |
| PP pigeon pea | 2 | 3 | 274,232 | 472 |
| PR bell pepper | 1 | 5 | 285,025 | 724 |
| QU quinoa | 2 | 16 | 594,456 | 2,322 |
| SF safflower | 5 | 28 | 988,761 | 4,149 |
| SR strawberry | 4 | 7 | 206,185 | 720 |
| SU sunflower | 9 | 117 | 7,522,155 | 18,353 |
| TM tomato | 10 | 10 | 203,076 | 1,172 |
| VB velvet bean | 3 | 12 | 911,330 | 1,739 |
| Total | 124 | 721 | 53,648,924 | 108,596 |

`tests/test_crgro_crops.py` runs every treatment of those 124 experiments, one session per
experiment in the order of its file (mode A), from the inputs of the checkout alone, and
requires every value to agree with DSSAT at the precision DSSAT printed: the numeric reports
of `validate_soybean.py` (`Summary.OUT`, `PlantGro.OUT`, `PlantN.OUT`, `PlantC.OUT`,
`Evaluate.OUT`, the soil, weather and gas reports and the balance summaries, with
`FreshWt.OUT` for tomato, bell pepper, strawberry and green bean and `SoilDyn.OUT` for sunflower
(TRKO1501 and TRKO1601) and `Pest.OUT` for the experiments with pests),
and line by line
`OVERVIEW.OUT`, `RunList.OUT`, `OUTPUT.LST`, the messages of `WARNING.OUT` and `INFO.OUT`, the
events of `MgmtEvent.OUT` and the detailed water, carbon and nutrient balances. The tests
require a match for every field. A value that DSSAT printed as asterisks (a canopy temperature below -10 in
`PlantC.OUT` of WASP0201.LTX) must not fit its field in cropsimpy either.

The table includes all 80 treatments in the 15 experiments that use the generic pest
module. `BRGRO048.PST`, `PNGRO048.PST` and the pest files of the other CROPGRO crops in
`src/cropsimpy/data` come unchanged from `/opt/dssat/Pest` in the reference image. They agree
byte for byte with `Data/Pest` in dssat-csm-os v4.8.6.4. The original FileX controls and FileT observations
are used for all treatments, including the control with `DISES = N` (UFGA7602, treatment 2).

| Experiments | Treatments | Daily rows in `Pest.OUT` | Fields across numeric reports |
| --- | ---: | ---: | ---: |
| Seven brachiaria experiments | 28 | 21,748 | 11,614,456 |
| Eight peanut experiments | 52 | 6,186 | 2,817,759 |
| Total | 80 | 27,934 | 14,432,215 |

- Brachiaria uses `MOW` for the target aboveground mass after cutting. Six experiments
  need weather beyond the second calendar year. The fixture collector and the tests
  load annual files through the last scheduled harvest, starting in the simulation year.
- The peanut experiments GHNY9701, GHNY9801, GHWA0205, GHWA0305, UFGA7602, UFGA8601,
  UFGA8602 and UFGA8701 use `PCLA` (defoliation) and `PDLA` (diseased leaf area).
  In GHWA0305 treatment 7 the REAL exponent in PGLFEQ on day 248 affects the seed
  composition printed in `PlantC.OUT` from day 258.
- The 16 Ghana treatments in GHWA0205 and GHWA0305 also simulate phosphorus. The field
  counts include `PlantP.OUT`, `SoilPi.OUT` and `SOMLITP.OUT`. Separate checks cover
  `PlantPBal.OUT`, `SoilPiBal.OUT`, `SoilPoBal.OUT` and `SoilPBalSum.OUT` including the
  opening soil inventory.

No other example of a CROPGRO crop in the DSSAT data repository asks for pests: besides these
fifteen, `DISES = Y` is in UFGA7802.SBX and UFQU7902.SBX (soybean, among the 189 treatments),
IUAF9902.MZX and IUAF9903.MZX (maize) and the three sugar beet experiments of the CERES-Beet
model, which is not ported (the files of the `Sequence`, `Seasonal` and `YieldForecast`
folders included).

What the examples show of DSSAT-CSM, which cropsimpy reproduces:

- The genotype files are read by position. An ecotype file may name its columns otherwise
  (`PP-SS` for `THVAR`), a cultivar may have a blank inside a field (`12.0 20.5` of
  BGGRO048.CUL is read as 12. and 020.5), a routine that reads more records than its section
  of the species file holds goes on into the next one, and a code shorter than six characters
  (`DESI`) matches the record that has it followed by blanks.
- In modes A and I, `CONTROL % TRTNUM` is the position of the treatment in the experiment,
  not its number: `RunList.OUT`, the note of CSM in `INFO.OUT` and the `TN` column of the
  balance summaries show it (UFBR9401.TMX has only treatment 4, which they call 1).
- The code of an experiment is the name of its file, whatever its title says (SWIF0002.LTX is
  titled SWIF0607LT).
- A fertilizer date of fewer than four digits under `FERTI = R` is a date of year 00
  (`Y4K_DOY`), which the season never reaches: the applications of UCCO9301.SUX are never
  made. A CO2 option that is not W, M or D is M (D in seasonal and sequence runs).
- A run without the nitrogen balance in a session shows what the modules kept from the last
  run with nitrogen: the humus N of CENTURY in `SoilOrg.OUT`, the CO2 of the methane routine
  in `SoilCBalSum.OUT` (also added to the daily balance, whose sum is then far from zero) and,
  in the next run with nitrogen, the nitrification state of SOILNI (GLOB1632.LTX, treatments
  18, 19 and 36).
- `OUTPUT.LST` lists the files that exist, those of the earlier runs of the session too.
- A crop transplanted has no emergence date in `Summary.OUT` (`EDAT` -99): OPHARV drops the
  dates of the stages that are not after planting.
- The fruits sold fresh report their pods as yield (`HWAM`), and the reported harvest dates
  after the first remove the pods that have reached the age `XMAGE` of the ecotype
  (UFGA0602.TMX, the strawberry experiments).
- The texture of a soil whose one-letter code is not in the first column of its field (`L`
  of TXVERNON01) is not taken: the overview shows -99.
- The effect of the diseased leaf area on the leaf photosynthesis is a REAL power with a REAL
  exponent, `(1.0-PDLA/100.)**BETALS` in `PGLFEQ`: the compiled DSSAT calls `powf`, whose
  result is not always the power in double precision rounded to REAL (three units in the last
  place of `PG` on day 248 of 2003 in GHWA0305 treatment 7, which showed in the lipid of the
  seed, `GL%D`, on five days).
- `ETPhot.OUT` exists only with the leaf photosynthesis: `OUTPUT.LST` of the experiments with
  `PHOTO = C` does not list it.
- A previous crop that is missing in the initial conditions (`PCR` -99) is the crop code `99`
  for the soil organic matter (`IPSLIN` reads the last two characters of the column), which
  the warnings on the N and P of the initial residues show (GHWA0205, GHWA0305).
- The second line of a field without the columns of the field history (`FLHST`, `FHDUR`) gives
  a blank history of zero years, not a missing one: CENTURY looks for it in `SOMFR048.SDA` and
  notes that it is not there (SAUR9001.BRX).
- The notes of the plant phosphorus (`RTSOLV`) come when the season of the crop starts, after
  those of the soil modules.

To regenerate the references, with `DATA` the absolute path of the DSSAT data checkout and
`CSM` that of dssat-csm-os (tag v4.8.6.4), from the repository root:

```bash
export PYTHONPATH=src
REFERENCE=$(mktemp -d)
while read -r folder crop; do
    for file in "$DATA/$folder"/*."${crop}X"; do
        exp=$(basename "$file" ".${crop}X")
        mkdir -p "$REFERENCE/$crop/$exp"
        cp "$DATA/$folder/$exp.$crop"* "$REFERENCE/$crop/$exp/"
        docker run --rm --network none --user "$(id -u):$(id -g)" \
            -v "$DATA:/data:ro" -v "$REFERENCE/$crop/$exp:/work" \
            dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 CRGRO048 A "$exp.${crop}X"
    done
done <<'CROPS'
Amaranth AM
Carinata BC
BambaraGroundnut BG
Drybean BN
Brachiaria BR
Cabbage CB
Chickpea CH
Chia CI
Cotton CO
Cowpea CP
Fababean FB
Flax FX
GreenBean GB
Guar GY
Hemp HM
Lentil LT
Peanut PN
Pigeonpea PP
BellPepper PR
Quinoa QU
Safflower SF
Strawberry SR
Sunflower SU
Tomato TM
Velvetbean VB
CROPS
python tests/reference/crgro_crops.py "$REFERENCE" "$DATA" "$CSM/Data/Genotype"
python -m pytest -q tests/test_crgro_crops.py
```

The two brachiaria experiments of the FORAGE model stop DSSAT in these folders (they need
their `.MOW` file) and are left out. `crgro_crops.py` copies the weather file of every year
from the start of the simulation to the last reported harvest of each treatment. `python tests/reference/validate_soybean.py --crop PN
--reference "$REFERENCE/PN" --data "$DATA" --genotypes "$CSM/Data/Genotype" --out report
--strict` compares a crop from the uncompressed outputs and writes the first difference of
every variable.

### Options that no example exercises (`crgro_options/`, `tests/test_crgro_options.py`)

Fifteen controlled variants of the examples, run with the same unmodified executable, cover
code of CROPGRO that the distributed files never reach (the eight of the energy balance were
run, without the image, by the DSSAT-CSM 4.8.6.4 built with gfortran 13.3.0 on Windows that
the option matrix of sorghum describes above). Each folder holds the experiment
files that were run, DSSAT's `Summary.OUT` and its numeric reports (`reports.zip`); the tests
require every field to agree at the printed precision.

| Case | Variant | Treatments | Numeric fields |
| --- | --- | ---: | ---: |
| `photo_r` | UFGA7801.SBX with `PHOTO = R` | 2 | 88,376 |
| `detach` | UFGA7901, UFGA8101 and UFGA9002.PNX with `DETACH = Y` in `PNGRO048.SPE` | 9 | 490,509 |
| `detach_year_end` | GHWA0305.PNX sown on October 1, without pests, with `DETACH = Y` | 1 (DSSAT stops) | 95,529 |
| `phosphorus` | GHWA0205 and GHWA0305.PNX with `DISES = N` | 16 | 1,215,152 |
| `ozone` | UFGA7801.SBX with `DISES = O`, an ozone column in the weather and a sensitive ecotype | 2 | 98,888 |
| `ozone_canopy` | The same with `PHOTO = C` | 2 | 94,360 |
| `pests_phosphorus` | UFGA7802.SBX with `PHOSP = Y` and a soil analysis | 4 | 72,304 and 11,030 of the P reports |
| `energy_balance` | CCPA8629.BNX with `EVAPO = Z` | 12 | 540,510 |
| `energy_balance_dry` | The same with `WATER = N` | 12 | 2,100,624 |
| `energy_balance_stop` | UFGA7801.SBX with `EVAPO = Z` | 1 (DSSAT stops) | 9,821 |
| `energy_balance_stop_later` | UFGA8601.BNX with `EVAPO = Z` | 2 of 10 (DSSAT stops) | 67,100 |
| `energy_balance_fpe` | OHWO8801.SBX with `EVAPO = Z` | 1 (DSSAT stops) | 936 |
| `energy_balance_radiation` | UFMA8301.PNX with `EVAPO = Z` | 1 (DSSAT stops) | 25,032 |
| `energy_balance_century` | UAFD0801.SUX, its second treatment alone, with `EVAPO = Z` | 1 (DSSAT stops) | 37,874 |
| `energy_balance_frequency` | CCPA8629.BNX with `EVAPO = Z` and `FROPT = 7` | 12 | 83,400 |

- `photo_r`: `IPSIM` accepts any letter as photosynthesis method, and CROPGRO takes
  assimilation only from ETPHOT (`L`) or PHOTO (`C`): with another letter the crop emerges
  and assimilates nothing (6 and 5 kg/ha of tops at maturity).
- `detach`: no species file of DSSAT-CSM 4.8.6.4 sets the pod detachment switch, so `PODDET`
  never runs. `crgro_options/detach/PNGRO048.SPE` is the peanut file with `DETACH` changed
  from N to Y in its `!*POD LOSS PARAMETERS` line and nothing else; DSSAT read it mounted
  over `/opt/dssat/Genotype/PNGRO048.SPE`. The nine treatments lose between 63 and 2,012
  kg/ha of pods (`PWDD`), and the yield of UFGA9002 treatment 4 falls from 4,538 to 21 kg/ha.
- `detach_year_end`: PODDET counts its cohorts with the difference of two dates
  (`YRDOY - YRNR2`), which is a number of days only within a year. GHWA0305.PNX sown on
  October 1, 2003 (`PDATE` 03274) reaches the stage R2 (first peg) on November 3; on January
  1, 2004 the difference is 694, the first loop of PODDET reads past its 300 cohorts, and
  DSSAT-CSM, which is compiled to check array bounds, stops: `At line 170 of file
  /src/Plant/CROPGRO/PODDET.for Fortran runtime error: Index '301' of dimension 1 of array
  'wtshe' above upper bound of 300`. It leaves the daily files of the first treatment up to
  December 31 and no `Summary.OUT`; the other seven treatments are never run. cropsimpy raises
  `IndexError` in the integration of January 1, and the 17 daily reports up to December 31
  agree (95,529 fields). The same stop comes 300 days after R2 within a year.
- `phosphorus`: the two phosphorus experiments of peanut (Wa, Ghana) simulate pests in every
  treatment. Setting `DISES` to N in the two lines of their simulation controls tests plant
  and soil phosphorus in isolation from the effects of defoliation and disease.
- `ozone` and `ozone_canopy`: ozone damage (`DISES = O`) of a CROPGRO crop.
  `crgro_options/ozone/UFOZ7801.WTH` is `UFGA7801.WTH` with a column `OZON7` = 2.6 times the
  whole degrees of `TMAX` - 10, rounded (8 to 84 ppb; the `awk` command below read the whole
  degrees under a locale with a decimal comma: run it with such a locale, or take the file
  from `tests/reference/crgro_run_modes.py`, which writes the same bytes), and the field of
  the experiment names it (`WSTA` UFOZ);
  `crgro_options/ozone/SBGRO048.ECO` is the ecotype file with `FOZ1` 0.40 and `SFOZ1` 0.35 in
  the ecotype SB0701 of the cultivar (0.00 in every ecotype as distributed), which DSSAT read
  mounted over `/opt/dssat/Genotype/SBGRO048.ECO`. With the leaf photosynthesis ETPHOT
  reduces the photosynthesis of the day by the smaller of the water stress and the ozone
  factor `PRFO3 = MIN(1, FO3*PRATIO/SWFAC)` (and `LMXSLN`, `LMXSHN`, `PGNOON` of
  `ETPhot.OUT`), with the CO2 response of the species read by `PGINP`; with the canopy
  photosynthesis PHOTO does. SENES sheds leaves in both. The yields fall from 2,806 and
  1,088 kg/ha to 1,288 and 810 (leaf) and to 1,349 and 822 (canopy).
- `pests_phosphorus`: the phosphorus of a soybean crop with pest damage, which no example
  has. UFGA7802.SBX (corn earworm on the leaves and seeds of treatments 3 and 4) with
  `PHOSP = Y`, `MIOUT = Y` and a **synthetic** soil analysis for its four treatments (`SA005`,
  5 mg/kg of resin P down to 180 cm, as in the soybean phosphorus variants below): the P
  stress reaches 0.15. Besides the numeric reports of every case, with `Pest.OUT`, the test
  compares `PlantP.OUT`, `SoilPi.OUT`, the three P balances and `SoilPBalSum.OUT`
  (`phosphorus.zip`), which DSSAT writes for the first and the third run only.
- `energy_balance`: the hourly energy balance of ETPHOT (`ETPHR.for`: `CANOPG`, `CANPET`,
  `ETSOLV`, `HSOILT`), which no example asks for. With `EVAPO = Z` and the leaf photosynthesis
  (`IPSIM` stops with any other: "Impossible combination--for MEEVP='Z', MEPHO must be 'L'",
  a `ValueError` here) every hour solves the temperatures of the sunlit and the shaded leaves
  and of the soil surface with the transpiration and the evaporation that they allow: the
  photosynthesis and the crop use the temperature of the canopy (`TGRO`; `TGAD` of
  `Weather.OUT` is not the `TAVD` of the air in 1,314 of its 1,342 lines), SPAM takes the
  transpiration and the soil evaporation of the day from the hours and does not call `STEMP`
  (the soil temperature is `HSOILT`'s), and `ETPhot.OUT` has the temperatures of the canopy.
  CCPA8629.BNX (bean, Palmira; it has `PHOTO = L`) ends its twelve treatments: 3,482 kg/ha in
  the first instead of 3,171.
- `energy_balance_dry`: without the water balance ETPHOT does not solve the energy balance and
  leaves the temperatures of the canopy at zero, and it still ends every call by putting them in
  the weather of the day (`WEATHER % TGRO`, `TGROAV`, `TGRODY`). The crop grows at 0 degrees:
  it emerges and never flowers (`ADAT` and `MDAT` -99, no yield), and each treatment runs
  until the weather files end (January 1, 1990; `TGAD` is 0.0 in the 14,688 lines of
  `Weather.OUT`, 1,224 of each treatment). cropsimpy reproduces it.
- `energy_balance_stop`, `energy_balance_stop_later`: the evaporation of the energy balance is
  not limited to the water that the top layer has. In UFGA7801.SBX it leaves the first layer
  below zero on the 26th day (July 10, 1978, from 0.069 to -0.021): WATBAL writes its balance
  of the layer to `WARNING.OUT` and stops (`ERROR.OUT`: error 99, key `WATBAL`), the daily
  files of the first treatment end on July 9, there is no `Summary.OUT` and the second
  treatment is never run. cropsimpy raises `ArithmeticError` in the integration of July 10,
  and the 14 daily reports up to July 9 agree (9,821 fields). In UFGA8601.BNX the first
  treatment (irrigated every day) ends and the second (every fourth day) stops so on June 17,
  1986: `Summary.OUT` has one line, and the reports of both runs agree (67,100 fields).
- `energy_balance_fpe`: OHWO8801.SBX stops on its third day (May 3, 1988) with a floating
  point exception (`SIGFPE`) inside the energy balance. DSSAT-CSM traps invalid operations,
  divisions by zero and overflows (`-ffpe-trap=invalid,zero,overflow`), and the signal loses
  what its output buffers held: run as the others, it leaves every daily file empty. The
  reference is the same executable run with unbuffered output (`GFORTRAN_UNBUFFERED_ALL=1`
  in its environment, a setting of the runtime library of gfortran: nothing of DSSAT
  changes), which writes each line when it is formatted: the daily files end on May 2, the
  day before the stop. cropsimpy raises `FloatingPointError` in the rates of May 3, and the
  14 daily reports up to May 2 agree (936 fields).
- `energy_balance_century`: such a stop outside ETPHOT. In the second treatment of
  UAFD0801.SUX (sunflower, with the CENTURY organic matter of its file; the experiment file
  kept has that treatment alone) the energy balance of May 3, 2008 leaves a soil layer
  between -49.7 and -46 degrees, where the temperature factor of the decomposition
  (`DECRAT_C`: `0.32*EXP(5.51 - 308.56/(ST + 46))`) is more than a `REAL` holds: the
  exponential overflows in the rates of May 4, before the energy balance of that day. Run
  with unbuffered output too: the daily files end on May 3. cropsimpy raises
  `FloatingPointError` in the rates of May 4, and the 16 daily reports agree (37,874 fields).
- `energy_balance_radiation`: with the energy balance RADABS takes the infrared radiation of
  the hour as the solar radiation less the photosynthetically active one (`IRHR = RADHR -
  PARHR/4.6`), and stops where it is not positive in an hour of the day with leaves. The
  weather of UFMA8301.PNX gives 48.8 mol/m2 of `PAR` for July 3, 1983 with 3.9 MJ/m2 of `SRAD`:
  RADABS writes "Error in RADHR or PARHR for hour  6." and "Program will stop." to
  `WARNING.OUT` and ends the program with a `STOP` statement (the files closed, the exit status
  0, no `ERROR.OUT` and no `Summary.OUT`; the other three treatments are never run). cropsimpy
  writes the same warning and raises `ArithmeticError` in the rates of that day, and the daily
  reports up to July 2 agree (25,032 fields). Without the energy balance that radiation is
  not computed and the experiment ends.
- `energy_balance_frequency`: the daily files every seven days. The energy balance runs every
  day, and the line that the end of the season adds for a day that was not printed
  (`Weather.OUT`: December 15, 1986 in the first treatment, 111 days after the start) has
  the temperatures of the canopy, as every other line with the energy balance.

To regenerate them, after the commands of the section above (for each variant, edit the copy
of the file as said, run the same `docker run`, then
`python tests/reference/crgro_crops.py "$REFERENCE/<folder>" --variant <case> <crop>`):

```bash
sed '/^@N METHODS/{n;s/^\(.\{49\}\)L/\1R/}' "$DATA/Soybean/UFGA7801.SBX"       # photo_r
sed '/^@N OPTIONS/{n;s/^\(.\{49\}\)Y/\1N/}' "$DATA/Peanut/GHWA0205.PNX"        # phosphorus
sed 's/^     N   6.0 .3961/     Y   6.0 .3961/' "$CSM/Data/Genotype/PNGRO048.SPE"  # detach
# detach, detach_year_end: add to docker run
#   -v "$PWD/PNGRO048.SPE:/opt/dssat/Genotype/PNGRO048.SPE:ro"
sed 's/^ 1 03170 03177 / 1 03274 03281 /; /^@N OPTIONS/{n;s/^\(.\{49\}\)Y/\1N/}' \
    "$DATA/Peanut/GHWA0305.PNX"                                                # detach_year_end
# ozone: the weather file (in the folder of the run), the ecotype file (mounted over
# /opt/dssat/Genotype/SBGRO048.ECO) and the experiment; ozone_canopy also changes PHOTO to C
awk '{sub(/\r$/,"")} /^@DATE/{sub(/ +$/,""); print $0 "   OZON7"; next}
     /^[0-9][0-9][0-9][0-9][0-9] /{line=$0; sub(/ +$/,"",line); t=substr($0,13,6)+0;
       printf "%s%8d\n", line, int(2.6*t-10+0.5); next}
     NR==1{print "*WEATHER DATA : OZONE ADDED, Gainesville,Florida,USA"; next} {print}' \
    "$DATA/Weather/UFGA7801.WTH" > UFOZ7801.WTH
awk '/^SB0701 /{print substr($0,1,144) "  0.40  0.35" substr($0,157); next} {print}' \
    "$CSM/Data/Genotype/SBGRO048.ECO" > SBGRO048.ECO
sed '/^@N OPTIONS/{n;s/^\(.\{49\}\)[YN]/\1O/};s/^ 1 UFGA0001 UFGA    / 1 UFGA0001 UFOZ    /' \
    "$DATA/Soybean/UFGA7801.SBX"
# pests_phosphorus: the soil analysis for every treatment, PHOSP and MIOUT
awk 'BEGIN{ORS="\r\n"} {sub(/\r$/,"")}
     /^ [1-4] 1 0 0 /{sub(/  1  1  0  1  1/,"  1  1  1  1  1")}
     /^\*INITIAL CONDITIONS/{print "*SOIL ANALYSIS"; print "@A SADAT  SMHB  SMPX  SMKE  SANAME";
       print " 1 78166   -99 SA005   -99  -99";
       print "@A  SABL  SADM  SAOC  SANI SAPHW SAPHB  SAPX  SAKE  SASC";
       print " 1   180   -99   -99   -99   -99   -99   5.0   -99   -99"; print ""}
     opt{sub(/^ 1 OP              Y     Y     Y     N/," 1 OP              Y     Y     Y     Y"); opt=0}
     out{$0=substr($0,1,67) "Y" substr($0,69); out=0}
     /^@N OPTIONS/{opt=1} /^@N OUTPUTS/{out=1} {print}' "$DATA/Soybean/UFGA7802.SBX"
# The energy balance: EVAPO = Z and PHOTO = L in every line of the simulation controls
zonal='/^@N METHODS/{n;s/^\(.\{37\}\)./\1Z/;s/^\(.\{49\}\)./\1L/}'
sed "$zonal" "$DATA/Drybean/CCPA8629.BNX"    # energy_balance
sed "$zonal" "$DATA/Soybean/UFGA7801.SBX"    # energy_balance_stop
sed "$zonal" "$DATA/Drybean/UFGA8601.BNX"    # energy_balance_stop_later
sed "$zonal" "$DATA/Soybean/OHWO8801.SBX"    # energy_balance_fpe
sed "$zonal" "$DATA/Peanut/UFMA8301.PNX"     # energy_balance_radiation
# energy_balance_dry: and WATER = N; energy_balance_frequency: and FROPT = 7
sed "$zonal;"'/^@N OPTIONS/{n;s/^\(.\{19\}\)./\1N/}' "$DATA/Drybean/CCPA8629.BNX"
sed "$zonal;"'/^@N OUTPUTS/{n;s/^\(.\{37\}\)./\17/}' "$DATA/Drybean/CCPA8629.BNX"
# energy_balance_century: and the second treatment alone
sed "$zonal;"'/^\*TREATMENTS/,/^\*CULTIVARS/{/^ *[0-9]/{/^ 2 /!d}}' \
    "$DATA/Sunflower/UAFD0801.SUX"
# energy_balance_fpe, energy_balance_century (floating point exceptions): run with
#   GFORTRAN_UNBUFFERED_ALL=1 in the environment of DSSAT-CSM
```

### The options of CROPGRO in every run mode (`crgro_run_modes/`, `tests/test_crgro_run_modes.py`)

The options above and the comma-separated files of CROPGRO (below) were first compared in
experiment runs. Here each of them is run by the unmodified DSSAT-CSM in every run mode, and
every file that DSSAT writes is compared: as a session of treatments (mode `A`) and with its
last treatment alone (`C`), over several seasons (`N`, an `.SNX` file), in a sequence with
maize before and after under both organic matter methods (`Q`, an `.SQX` file; `_qg` Godwin,
`_qp` CENTURY) and as a yield forecast (`Y`, an `.FCX` file). The yield forecast is DSSAT's
mode `Y`; mode `F` is the farm model, a sequence whose batch lines are fields (below).

`tests/reference/crgro_run_modes.py inputs OUT DSSAT_DATA` writes the inputs of every case,
with `Experiment.from_filex`, changes and `to_filex`, from the mode-A variants of
`crgro_options` and DSSAT's examples; every case asks for every output file every day (all the
switches of the line `OUTPUTS` on, `VBOSE = Y`, `FROPT = 1`):

| Base | Experiment | What it is |
| --- | --- | --- |
| `ozone` | `crgro_options/ozone` (UFGA7801.SBX, treatments 1 and 2) | `DISES = O` with the leaf photosynthesis; the weather `UFOZ7801.WTH` and the same column in `UFOZ7901.WTH` to `UFOZ8201.WTH` (in the folder of the fixtures) |
| `canopy` | `crgro_options/ozone_canopy` | The same with `PHOTO = C` (modes `N`, `Q` Godwin and `Y`) |
| `pestp` | `crgro_options/pests_phosphorus` (UFGA7802.SBX; treatments 1 and 3, 4 alone in `C`) | The pests of soybean with phosphorus |
| `csv` | UFGA7801.SBX with `FMOPT = C` | `plantgro.csv`, `plantn.csv`, `plantc.csv` and `etphot.csv` |
| `pcsv` | GHWA0305.PNX with `FMOPT = C` (modes `N` and `Q` CENTURY) | The same with pests, phosphorus (`plantp.csv`, `soilpi.csv`) and CENTURY |
| `detach` | `crgro_options/detach` (UFGA7901.PNX, with `PNGRO048.SPE` of that folder) | `DETACH = Y` |
| `yearend` | `crgro_options/detach_year_end` (GHWA0305.PNX sown on October 1) | The stop of PODDET on January 1 |
| `peanut` | GHWA0305.PNX (treatments 1 and 8) | The pest file of peanut (`PNGRO048.PST`), with phosphorus and CENTURY |
| `brach` | `crgro/BR/CCQU7901.BRX` harvested on May 4, 1980 instead of 1982, its FileT mown to 1000 kg/ha instead of 5000 (treatments 1 and 4, mode `N`) | The pest file of a third crop (`BRGRO048.PST`, `MOW`) |
| `zonal` | `crgro_options/energy_balance` (CCPA8629.BNX; its twelve treatments in `A`, 1 and 12 in `N` and `Y`, 12 alone in `C` and in the sequences) | The hourly energy balance, `EVAPO = Z` |
| `zdry` | `crgro_options/energy_balance_dry` (modes `C` and `N`) | The same without the water balance |
| `zstop` | `crgro_options/energy_balance_stop` (UFGA7801.SBX; modes `A`, `C`, `N` and `Y`) | The stop of WATBAL with the soil water below zero |
| `zlater` | `crgro_options/energy_balance_stop_later` (UFGA8601.BNX, mode `A`: it stops in the second of its ten treatments) | The same stop in the second run of a session |
| `zfpe` | `crgro_options/energy_balance_fpe` (OHWO8801.SBX, mode `A`: it stops in the first treatment) | A floating point exception in the energy balance |
| `zrad` | `crgro_options/energy_balance_radiation` (UFMA8301.PNX, mode `A`: it stops in the first of its four treatments) | The stop of RADABS with more `PAR` than solar radiation |

- **Seasonal** (`_n`): the experiment as `.SNX` with `NYERS = 3` (2 for GHWA0305, whose weather
  has 2003 and 2004), its FileA and FileT as `.SNA` and `.SNT`.
- **Sequence** (`_qg`, `_qp`): maize, then the treatment of the option, and so on. At
  Gainesville the maize is the irrigated one of `ufga8201_century_sequence` sown on February
  26 of the year of the experiment; the soybean or peanut of that year is sown before the maize
  matures, so DSSAT moves it to the next year (`YRDIF`): maize, crop, maize, crop over four
  years (`NYERS = 3`). In Ghana the maize is treatment 4 of `GHWA0401.MZX` sown on January 20,
  2003 and irrigated automatically, then the peanut of June 2003, then the maize again in 2004
  (`NYERS = 1`; `GHWA0201.WTH` ends on December 29, and a sequence cannot go from 2002 into
  2003). FileT has the lines of the treatment under the number 1 (`IPPROG` looks for the
  treatment of the sequence) and FileA under the number 2 (OPHARV looks for the component).
- **Sequences of the energy balance** (`zonal_qg`, `_qs`, `_qw`, `_qx`, `_qh`, `_qf`, `_qe`;
  Godwin organic matter, four years). The runs of a sequence keep the evapotranspiration method of the first
  one (`FILL_ISWITCH`), so that it is the order that decides: after the maize (`_qg`, maize
  first as above) the beans have Priestley and Taylor's method, whatever their line says;
  `_qs` is the treatment alone, again every year from the day after its harvest (four runs
  with the energy balance); `_qw` adds a fallow from the harvest to March 1 (`FA`, `IB0001`;
  its line says `EVAPO = R`, `PHOTO = C`, and both lines `MESEV = S`, with which `ET.OUT`
  prints the potential root water uptake); `_qx` has in the place of the fallow the beans
  again, sown on January 20, with `EVAPO = R` and `PHOTO = C` in their line, and `_qh`
  harvests those the day after (January 21, `HARVS = R`) with the daily files every seven
  days; `_qf` puts the beans first and the maize after them, and `_qe` is `_qf` with the soil
  temperature of EPIC (a column `METMP` = `E` in both lines).
- **Forecast** (`_y`): the experiment moved three years (1978 to 1981, 1979 to 1982; GHWA0305
  one year, to 2004) with `NYERS` years of ensemble before it and the forecast date on August
  15 (October 27 for `yearend`, with one year of ensemble: 2003). With pests, FileT is dated a
  year after the forecast year (`_y`) or in the forecast year (`_y0`), see below.

DSSAT-CSM ran in each folder (`run` as in the section of the pests; `SBGRO048.ECO` and
`PNGRO048.SPE`, where a folder has them, mounted over DSSAT's):

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD:/w:ro" -v "$OUT:/out" \
    -v "$DATA:/data:ro" -e PYTHONPATH=/w/src:/w/tests cropsimpy-dev:py311 \
    python /w/tests/reference/crgro_run_modes.py inputs /out /data
for folder in "$OUT"/*; do
    filex=$(ls "$folder" | grep -E '^.{8}\.[A-Z]{2}X$')
    case ${folder##*_} in
        a) run "$folder" CRGRO048 A "$filex" ;;
        c) run "$folder" CRGRO048 C "$filex" N ;;  # N: the last treatment of the file
        n) run "$folder" CRGRO048 N BATCH.v48 ;;
        q*) run "$folder" Q BATCH.v48 ;;
        y*) run "$folder" Y BATCH.v48 ;;
    esac
done
# The cases of the energy balance (z*) were run by the Windows build of DSSAT-CSM 4.8.6.4, as
# the variants they come from; zfpe_a, zonal_qf and zonal_qe, which end with a floating point
# exception, again with unbuffered output (GFORTRAN_UNBUFFERED_ALL=1, see energy_balance_fpe)
# compare every file of every folder, and store the fixtures (in the development container)
python tests/reference/crgro_run_modes.py compare "$OUT"
python tests/reference/crgro_run_modes.py pack "$OUT"
```

Each folder of `crgro_run_modes/` keeps the files that DSSAT read and every file it wrote
(`outputs.zip`; of the comma-separated files, those of CROPGRO and of the run: `plantgro.csv`,
`plantn.csv`, `plantc.csv`, `etphot.csv`, `summary.csv`, `evaluate.csv`, `EnvSum.csv`). The
test runs cropsimpy as DSSAT ran each case and compares every file
(`reference.crgro_run_modes.compare`): the daily files and the summaries field by field at
the precision DSSAT printed, with no tolerance; `OVERVIEW.OUT` and the comma-separated files
as text; `MgmtEvent.OUT`, `RunList.OUT` and `OUTPUT.LST`; the detailed balances (`SoilNiBal`,
`SoilNoBal`, `SoilWatBal`, `SoilCBal`, `SoilPiBal`, `SoilPoBal`, `PlantPBal`), `SoilPBalSum.OUT`;
and the messages of `WARNING.OUT` and `INFO.OUT` one by one, in their order (the name of the
batch file, `FILEB`, is not an input of a session). 63 cases, 239 runs, 15,924,650 fields of
2,007 files, with both engines:

| Base | `_a` | `_c` | `_n` | `_qg` | `_qp` | `_y` | `_y0` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ozone` | 103,416 | 50,098 | 318,206 | 449,662 | 617,362 | 318,208 | |
| `canopy` | | | 305,787 | 435,516 | | 306,956 | |
| `pestp` | 254,205 | 61,423 | 402,897 | 547,542 | 782,387 | 402,899 | 402,899 |
| `csv` | 39,073 | 19,049 | 120,747 | 88,807 | 89,032 | 121,509 | |
| `pcsv` | | | 105,769 | | 60,307 | | |
| `detach` | 101,874 | 46,976 | 303,510 | 432,358 | 595,707 | 303,121 | |
| `peanut` | 605,556 | 75,744 | 301,489 | 182,420 | 264,961 | 302,767 | 302,774 |
| `brach` | | | 738,329 | | | | |
| `yearend` (stops) | | 115,763 | 115,763 | 135,905 | 200,166 | 115,764 | |

| Base | `_a` | `_c` | `_n` | `_qg` | `_qs` | `_qw` | `_qx` | `_qh` | `_qf`, `_qe` | `_y` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `zonal` | 564,957 | 48,063 | 281,140 | 465,616 | 443,982 | 453,166 | 458,055 | 68,305 | 47,228 and 47,229 (stop) | 280,703 |
| `zdry` | | 191,140 | 800,673 | | | | | | | |
| `zstop` (stops) | 10,223 | 10,220 | 10,223 | | | | | | | 2,545 |
| `zlater` (stops) | 69,772 | | | | | | | | | |
| `zfpe` (stops) | 982 | | | | | | | | | |
| `zrad` (stops) | 25,725 | | | | | | | | | |

With every comma-separated file that DSSAT wrote (`weather.csv`, `soilwat.csv`, `et.csv`,
`soiltemp.csv`, `soilni.csv`, `n2o.csv`, `soilorg.csv`, `mulch.csv`, `somlitc.csv`,
`somlitn.csv`, `plantp.csv`, `soilpi.csv`), which `compare` checks on DSSAT's folders and the
fixtures do not keep, and with `yearend_a` (the run of `yearend_c` in mode `A`), the 44 cases
of the first table are 13,525,602 fields of 1,559 files, all of them DSSAT's.

What the runs show of DSSAT-CSM:

- **The session** (`_a` against `_c`). The last treatment after the others and alone differs
  in one daily file, `N2O.OUT` (75 to 118 lines of each base): the gases of the nitrification of the last
  day of the run before, which the integration at the start of the run adds to the totals (see
  "Seasonal runs, sequences and sessions"). `PlantGro.OUT` and the files of the options are the
  same text in both modes; cropsimpy agrees with each.
- **The depth of the profile.** ROOTS takes `DEPMAX = DS(NLAYR)` in RUNINIT, which a seasonal
  run has once: the roots of the later seasons stop at the depth that the first season found
  (180 cm), not at the layers that its tillage and organic matter left (180.03 cm). cropsimpy
  took the latter, and seasons 2 and 3 of every seasonal run of CROPGRO left DSSAT's from the
  day the roots reached the bottom (1,216 values of `PlantGro.OUT` in UFGA7801).
- **FileA** is `EXPER.CG` with `A` (IPEXP): `UFGA7801.SNA` beside `UFGA7801.SNX`. In a
  sequence OPHARV looks in it for the number of the component (`ROTNUM`), IPPROG in FileT for
  the number of the treatment.
- **The header of a run of a sequence** (OPHEAD) has the number of the component in its line
  `TREATMENT`, and the switches that `FILL_ISWITCH` keeps from the first run, whatever the
  line of the component says: CO2, weather, evapotranspiration, infiltration, hydrology, soil
  evaporation, layers, soil temperature, phosphorus and `NSWIT` (the peanut after the maize of
  GHWA0401 shows `EVAP :S`, its own line says `R`). With the Godwin organic matter the
  infiltration is `N` (IPSIM), with one warning in the session.
- **The dates of the messages.** The management modules read their inputs in SEASINIT: their
  warnings (RPLACE's default P of a residue) have the date of the start of the run, also in a
  run of a sequence after the first, whose RUNINIT has the day before.
- **The initial water of a season after the first and of a forecast.** SOILDYN limits the
  initial water content to saturation in RUNINIT and puts its values back in every SEASINIT;
  WATBAL, called last in SEASINIT, calls IPWBAL again when `MULTI > 1` and in mode `Y`, and
  IPWBAL has the values of the initial conditions with the lower limits only. GHWA0305.PNX
  gives 0.23 for a layer that saturates at 0.171: the first season starts with 0.171, the
  second season and every member of a forecast with 0.23 (203 mm in the profile instead of
  194). The organic matter, the nitrogen and the phosphorus start before, with SOILDYN's.
- **The mulch of a member of a forecast.** SPAM's SEASINIT sets the evaporation from the mulch
  to zero (`MULCH_EVAP`), which the water of the mulch of the first day takes.
- **The pests of a forecast.** IPPROG moves the dates of FileT by `MULTI - 1` years, and
  `MULTI` is 0 in a forecast of several years: the pests of a FileT dated in the forecast year
  come a year early and none is ever applied (`pestp_y0`, `peanut_y0`: treatment 3 of
  UFGA7802 is treatment 1, member by member); dated a year later they are applied (`_y`). The
  ozone column of the weather is read in the members of a forecast as the rest of the weather.
- **The comma-separated files of a session** are those of the crop model of the last run
  (`CsvOutputs`): after maize, peanut and maize (`pcsv_qp`), `plantgro.csv` and `plantn.csv`
  are the maize's and there is no `plantc.csv`, nor is it in `OUTPUT.LST`; `etphot.csv`, which
  no model owns, has the lines of the peanut. `soilpi.csv` has a line of the start of every
  run of a sequence (`SoilPi.OUT` in the first only), with the year and the day of the last
  line that OpSoilPi printed: the last day of the run before.
- **The stop of PODDET** comes in every mode on the first day of the year after R2
  (`IndexError` in cropsimpy, in the integration of that day): in the first season of a
  seasonal run, in the second run of a sequence (after the maize, whose files are complete),
  and in the first member of a forecast, on January 1, 2005 with the weather of January 1,
  2004. DSSAT leaves the daily files up to December 31, which agree, the header of the run in
  `OVERVIEW.OUT`, `PlantPBal.OUT` and the summaries of the balances, and the line `INIT` of
  `SoilPBalSum.OUT`; a run of cropsimpy that stops gives no such headers.
- **The farm mode** (`F`) takes each line of the batch file as a field. With the batch file
  of `ozone_n` DSSAT runs treatment 1 (its yield is 1,278 kg/ha, not the 1,288 of the other
  modes: the infiltration is `N`), starts treatment 2 the day after and stops ("Planting date
  is defined prior to the start of simulation date", LAND); a `Session("F")` gives the same
  daily files and summaries in the first run and stops in the second with the same reason.
  The measurements of `Evaluate.OUT` and `OVERVIEW.OUT` differ (DSSAT looks in FileA for
  component 0 of the batch line, cropsimpy for the `R` column of the treatment), and the
  messages and headers of the run that stopped were not compared. Not kept.
- **The energy balance and the weather of the day.** ETPHOT ends every call, that of the
  outputs too, by putting the temperatures of the canopy in the weather of the day
  (`TGRO`, `TGROAV`, `TGRODY`), and `OpWeath` reads the weather only when it prints: the line
  that the end of a season adds to `Weather.OUT` for a day that the frequency of the outputs
  skipped has the temperature of the canopy in `TGAD` (IBPF8601.CBX, `FROPT = 5`). Without the
  water balance those temperatures are zero (`zdry`): the crop never flowers.
- **A sequence keeps the evapotranspiration method of its first run** (`FILL_ISWITCH`), and
  the photosynthesis method of each. A fallow after the beans (`zonal_qw`) has `Z` and no
  crop: SPAM, which leaves the evaporation and the soil temperature to ETPHOT, computes
  neither, and the fallow has no evaporation at all and no line in `SoilTemp.OUT` (983 lines
  for 1,207 days). Nor does anything set the potential root water uptake of LAND again:
  `TWUPD` of `ET.OUT` is, on every day of the fallow, that of the last day of the beans.
  Beans with the canopy photosynthesis after the beans (`zonal_qx`) keep the energy balance
  without the leaf photosynthesis, which DSSAT-CSM refuses in a first run: ETPHOT reads the
  canopy of the run and keeps the leaf parameters and the albedo of the last run that had
  `PHOTO = L`; in the hours of daylight with leaves it computes the absorbed radiation alone
  (no transpiration, no soil evaporation, the canopy at the temperature of the air), and at
  night and over bare soil it solves the balance with the leaves closed. Those beans transpire
  nothing by day (a tenth to a fifth of the evapotranspiration of the ones before), SPAM
  does not call ETPHOT in the output phases (no line of `ETPhot.OUT` or of `SoilTemp.OUT`),
  and CROPGRO prints the air temperature of noon as `TGNN` beside the mean of the canopy,
  `TGAV` (`PlantC.OUT`). For the same reason a day that is not printed loses the temperatures
  that ETPHOT left in the weather of the day (WEATHR puts its own back, and only OPWEATH,
  when it prints, takes the shared ones): the line that the end of the season adds to
  `Weather.OUT` has `TGAD` and `TGRD` of the air (`zonal_qh`, over bare soil, where the
  printed lines have 2 to 9 degrees more in `TGRD`). A fallow whose own line says `PHOTO = L`
  is called by SPAM at the end of its season, and ETPHOT writes then a line of soil
  temperature with what the last crop left: with comma-separated files it is in
  `soiltemp.csv`, and with text files in `SoilTemp.OUT` only while a crop with `PHOTO = C`,
  which opened the file at its start and, not being called at its end, never closed it, was
  the last to open it (after a crop with `PHOTO = L`, or another such fallow, the unit is
  closed and the line goes to `fort.47`). It has the number of layers of the last heading of
  that file, those of the soil of another run in a session of several soils. The
  line of that fallow in `etphot.csv` has then zeros in the photosynthesis, which the start
  of the crop with `PHOTO = C` set. Both are reproduced and were compared with DSSAT in runs
  that are not kept. Maize after the beans
  (`zonal_qf`): PLANT finds in RUNINIT that the model has no energy balance and changes `Z`
  to `R` with a warning (`PLANTS`), after the RUNINIT of SPAM; the soil temperature (`STEMP`),
  which starts in the first run of a sequence only and which SPAM did not call then, never
  started, and its first rate divides by the depth of the profile, zero. DSSAT-CSM stops with
  a floating point exception on the first day of the maize; cropsimpy raises
  `FloatingPointError` there. So does the soil temperature of EPIC (`STEMP_EPIC`,
  `zonal_qe`), after its warning of that day.
- **The stop of WATBAL** (`zstop`, `zlater`; `ArithmeticError` in cropsimpy, in the
  integration) comes on July 10, 1978 in a session, with one treatment and in the first
  season of a seasonal run, and on June 21, 1981 in the first member of a forecast. DSSAT
  leaves the daily files up to the day before, the two messages of WATBAL and `ERROR.OUT`,
  which cropsimpy does not write (`compare` returns it as not compared, and the test reads the
  error number and the key in DSSAT's).
- **The stop of RADABS** (`zrad_a`) is a `STOP` statement after two lines in `WARNING.OUT`
  ("Error in RADHR or PARHR for hour  6.", "Program will stop."): the files are closed and
  whole, there is no `ERROR.OUT`, and the summaries that DSSAT had opened have their headers
  and no line (not compared). cropsimpy writes the same warning and raises `ArithmeticError`
  in the rates of July 3, 1983.
- **A floating point exception** (`zfpe_a`, `zonal_qf`, `zonal_qe`) loses what DSSAT's buffers
  held: run as the others, its files end anywhere or are empty, and the short files have
  nothing of the runs before either. The three cases were run again with unbuffered output (see
  `energy_balance_fpe` above), which leaves every line that DSSAT wrote before the signal:
  the daily files end the day before the stop (May 2, 1988; December 18, 1986), the warning
  of PLANT is in `WARNING.OUT`, and `compare` treats them as any other stop (of a stop in the
  first run it has no run of `OVERVIEW.OUT` to compare). A field that DSSAT printed as
  asterisks is skipped by `compare`: the soil temperature of the deep layers on the last day
  of `zfpe_a`, which had left the format (the test of the variant `energy_balance_fpe`
  requires that the value of cropsimpy does not fit the field either).

One difference is not of CROPGRO and is compared apart: in a sequence with phosphorus the note
of `RootSoilVol` (`RTSOLV` in `INFO.OUT`) of the maize runs comes with the initialization of
CERES-Maize, before the notes of the weather and the soil in the first run and dated a day
early in the later ones; the notes themselves, run by run, are DSSAT's (`MAIZE_NOTES` in the
test).

## Soybean seasons

`test_crgro_seasons.py` drives `simulate` directly from FileX, genotype, soil and weather
inputs. The 36 original experiments include 189 treatments. Files in `inputs/soybean`
contain the 21 soil profiles and 44 weather files those treatments use. FileA and
FileT observations are beside each experiment when supplied by DSSAT. Pest damage
uses FileT. No simulated reference trajectory is an input to a coupled run.
`growth.txt.gz` holds the 18,129 PlantGro records for the CWAD and GWAD tests.
Regenerate it with `python tests/reference/soybean_growth.py "$REFERENCE" tests/data/soybean/growth.txt.gz`.

The same driver runs 155 treatments using the Godwin model and 34 using CENTURY.
Run these commands from the repository root. The first simulation needs only the
inputs in the checkout. The separate validation command reads an external copy of
the Docker outputs for an independent comparison.

```bash
export PYTHONPATH=src
python tests/reference/run_soybean.py --out "$RUNS"
python -m pytest tests/test_crgro_*.py tests/test_etphot.py tests/test_soybean_validation.py
python tests/reference/validate_soybean.py --reference "$REFERENCE" \
    --data tests/data/inputs/soybean --out "$REPORT"
python tests/reference/benchmark_soybean.py --repeat 3
```

`REFERENCE` holds one directory per experiment with the files from an unmodified
DSSAT-CSM 4.8.6.4 mode A run. The validator uses one session per experiment in
FileX order. It compares all columns in 25 numeric reports and records missing
dates and fields. The validator also rejects extra rows. The crop still grows every day.
PlantGro, PlantN and PlantC follow the FileX print interval plus planting and maturity.
Pest prints only on the interval. ETPhot includes the first and last days. These rules
remove 22,078 extra rows across the 189 soybean treatments without changing the number
of compared cells. The tests below separately compare the other nine output types
and the file list, including the text and the numbers in the seasonal reports.

`seasonal.csv` lists all end-of-season fields. `large.csv` lists daily discrepancies
above 5%, changes from zero and changes of missing status. Both use the precision of
the printed reference first, then the absolute difference divided by the absolute
DSSAT value. Calendar dates must match exactly. Use `--check-tolerance`
to fail the command on coverage gaps or out-of-tolerance differences and `--strict`
for equality to the printed precision. `growth.csv` gives signed residuals for every
printed CWAD and GWAD. Percentages are blank when DSSAT reports zero. `variables.csv` gives counts and worst
errors by variable, and `validation.json` gives counts by report and treatment.
Agreement on `Summary.OUT` does not imply agreement on every daily flux. In particular,
small remaining amounts of carbon or nitrogen can change pod set and root extension.

The benchmark times the coupled simulation after one warm-up. To compare two
checkouts, add `--baseline-src /path/to/previous/src` to alternate their order.

### Checking all coupled reports

The tests read the original numeric output files in `soybean/reports.zip` and
the per-experiment `Summary.OUT`. The supplemental runs also check operations,
stage dates, warnings, informational messages and the seasonal balance reports.
The simulations need only the package and its inputs. All reference comparisons
take place after computing the respective Python values.

```sh
PYTHONPATH=src python -m pytest -q tests/test_soybean_reports.py tests/test_canola.py
PYTHONPATH=src python -m pytest -q tests/test_{soybean,canola}_supplemental.py tests/test_crgro_{messages,overview,interface}.py
```

To reproduce the compressed fixtures, run the following against the saved
unmodified mode-A Docker results and compare the files before replacing them.

```bash
python tests/reference/soybean_reports.py "$REFERENCE" /tmp/soybean-reports.zip
python tests/reference/soybean_reports.py "$REFERENCE" /tmp/soybean-supplemental.zip --supplemental
```

### Coupled results

The 189 soybean treatments compare 7,943,655 fields across 25 numeric reports.
The tests require every report to agree at printed precision, including the
seasonal balance residuals. A missing row, unexpected day, missing variable or
change of missing status also fails the comparison.

### Daily root and fixation processes

`soybean/processes.txt.gz` contains the internal DSSAT-CSM 4.8.6.4 values for
all 23,073 integration days of 189 soybean treatments. It includes days skipped by
the output interval. A single extra Fortran WRITE records root depth (RTDEP, cm),
daily symbiotic fixation (NFIXN, g N/m²/day), daily root growth (WRDOTN,
g dry matter/m²/day) and the plant's accumulated fixation pool (WTNFX, g N/m²).
To regenerate the trace in a disposable container from the repository root, set
`DSSAT_DATA` to the absolute path of the DSSAT data distribution and run

```sh
docker run --rm -i --network none -v "$DSSAT_DATA:/data:ro" \
  --entrypoint python3 dssat-csm-ref:4.8.6.4 - \
  < tests/reference/soybean_processes.py > tests/data/soybean/processes.txt.gz
```

The normal mode-A test observes the end of each integration day. It requires
exact agreement in REAL precision, including at zero. A mismatch identifies
the treatment, date, day after sowing and process. No reference value enters
the simulation.

The larger audit also compares leaf, stem, root and shell C and N reserves,
seed N, organ N, grain and pod numbers, flower production, cohort ages, wall
and seed masses, and their resource supplies. It includes 24,760 dates for
203 treatments, of which 15,202 dates have reproductive records. The
5,022,501 comparisons include every active cohort. A compact subset of eight
treatments in `crgro_interface/` runs in the ordinary test suite.

To regenerate the full trace with the same Docker image, use an empty directory.
The recorder adds list-directed writes in a disposable container. Compare
`Summary.OUT`, `PlantGro.OUT` and `PlantN.OUT` with the plain runs to check
that instrumentation preserved the results.

```sh
mkdir traces
docker run --rm -i --network none -v "$DSSAT_DATA:/data:ro" \
  --entrypoint python3 dssat-csm-ref:4.8.6.4 - \
  < tests/reference/crgro_trace.py | tar -xz -C traces
PYTHONPATH=src python tests/reference/crgro_interface.py traces
PYTHONPATH=src python tests/reference/crgro_interface.py traces --isolated
```

The first comparison uses the original FileX and simulates weather, soil,
canopy and crop together. The second supplies the external drivers at RATE
and INTEGR to isolate the crop calculations. Both preserve internal plant
state from day to day and respect the mode-A run order. The crop reads the
current layer arrays again after SOILDYN replaces them. CROPGRO also retains
POTCAR and POTLIP between runs until SDCOMP updates the seed growth cost.

In UFGA7902 treatment 3, the former arithmetic first changed WCRST and WNRST
on day 9, FLWN on day 40 and SHELN on day 51. On day 62 a positive remainder
of 2⁻²⁵ g N/m² allows root extension. In UFGA7801 treatment 2, the allocation
on day 81 keeps cohort 16 alive through seed set. In UFGW8801 treatment 1,
seed growth exhausts carbon on day 94 and prevents an extra cohort. The
tests run each case from planting with its own soil and weather.

### Reproductive carbon and nitrogen transfers

Run the following tests with the same source tree as the full-season checks.

```sh
python -m pytest -q tests/test_crgro_{carbon_supply,mobil,nodule_budget,seed_balance,reproductive_budget,nfix,pod_load}.py
```

The numeric inputs in these tests come from extra list-directed writes in a
disposable build of DSSAT-CSM 4.8.6.4. Run each original FileX in mode A. Index
the records by experiment, run, DAS and YRDOY. To reproduce the daily transfer
test, use UFGA7902 run 3, DAS 62, YRDOY 1979135. Record the following values
before any rounding for printed reports.

| Location | Record |
| --- | --- |
| CROPGRO.for before DEMAND | maintenance, mobilizable carbohydrate and assimilate supply |
| Before MOBIL and after mineral uptake | labile reserves, N demand, uptake and available C and N |
| Before and after NFIX | nodule state, eight water stress values, soil conditions, C cost and fixed N |
| PODS.for before PODCOMP and loop 1300 | seed composition, seed demand and the 12 cohorts in physiological age order |
| After PODS and before VEGGR | growth of seeds and shells, N allocated to each, carbon costs and remaining pools |
| VEGGR.for at SUPPN and CROPGRO.for before ROOTS | tissue composition, stress, partition fractions and growth by organ |
| ROOTS.for at the first layer containing RTDEP | layer, water factors, RFAC1, RFAC2, new root length and depth before and after extension |

The linked test starts after mineral uptake. It computes each succeeding
carbon and nitrogen transfer, including the 2⁻²⁵ g N/m² remainder that permits
extension. The independent single-day check at LUGO9301 run 1, DAS 108
covers the Linux reference library's single-precision power in PODCOMP.
The coupled model uses the same REAL arithmetic through consecutive days,
including the comparison and subtraction order in CROPGRO and PODS.

### Soybean phosphorus

`ufga7901_phosphorus.zip` stores two controlled variants of the Florida soybean experiment
and their DSSAT-CSM 4.8.6.4 mode-A outputs. The original experiment has no soil P
measurement. Enabling PHOSP alone stops at SPINIT in Fortran and raises a ValueError
in Python. For the variants choose soil analysis 1 for both irrigated and rainfed
treatments, set PHOSP and MIOUT to Y, and use SA005 (resin) with **synthetic** labile P
of either 1 or 12 mg/kg throughout the 180 cm profile. The two levels exercise the response
to P supply. They do not describe measured field conditions.

For each archived FileX, copy the original UFGA7901.SBA and UFGA7901.SBT, UFGA7901.WTH
and the SOIL.SOL from the soybean inputs into a clean directory. Run
`dscsm048 SBGRO048 A UFGA7901.SBX` in `dssat-csm-ref:4.8.6.4`. The regression tests use
the saved outputs and require no Docker installation. `tests/test_crgro_phosphorus.py`
checks all 396 summary fields, the plant and soil P balances, and 91,344 fields from
six daily tables. The yields in kg/ha for irrigated and rainfed soybean were 351 and
348 at 1 mg/kg, and 2,859 and 2,787 at 12 mg/kg. The corresponding aboveground biomass
values were 623 and 617, and 5,989 and 5,726. Each pair agrees at printed precision.
All 91,344 daily fields and the 396 summary fields agree at the printed precision. The
daily test checks plant P uptake, demand
and uptake from layers 4 and 5 throughout the 12 mg/kg irrigated treatment.
These four additional runs are separate from the 189 standard treatments.

### Additional soybean reports

All runs completed. The supplemental checks use the same unmodified Fortran runs.

| Output | Compared | Outside tolerance |
| --- | ---: | ---: |
| Simulated numeric fields in OVERVIEW.OUT | 40,058 | 0 |
| RunList.OUT | 189 runs | 0 |
| MgmtEvent.OUT | 539 stages and 218 operations | 0 |
| WARNING.OUT and INFO.OUT | 780 warnings and 1,486 notes | 0 |
| OUTPUT.LST | 36 experiments | 0 |
| SoilWatBal.OUT | 174 final residuals | 0 |
| SoilCBal.OUT | 178 final residuals | 0 |
| SoilNiBal.OUT | 140 final residuals | 0 |
| SoilNoBal.OUT | 140 final residuals | 0 |

All 28,750 overview lines match in structure. The 632 detailed balances are
reported separately because some fields repeat in the numeric tables.
SoilCBalSum adds daily residuals while SoilCBal recomputes the balance from
the seasonal totals. Both depend on how REAL additions round large stocks.

## Soybean phenology

The 36 `soybean/<experiment>/` folders cover all 189 treatments in the Soybean directory
of DSSAT data at the revision above. Each holds the original `.SBX`, the reference
`Summary.OUT` from `dscsm048 A <experiment>.SBX` and a compressed trace of the Fortran
PHENOL routine. `inputs/SBGRO048.CUL`, `.ECO` and `.SPE` come from the model's
`Data/Genotype` directory.

`pytest tests/test_crgro_phenology.py` runs the Python development model from the cultivar,
ecotype, species and planting details. The trace supplies the daily inputs from the rest of
CROPGRO. Each day in `PHENOL.txt.gz` has the following records in order.

- `R` holds RUN, YRSIM, YRPLT, YRDOY, DAS, ISIMI, ISWWAT, DAYL, TMIN, SWFAC, NSTRES,
  PStres2, TURFAC, XPOD and 24 hourly TGRO values.
- `S` holds DLAYR, LL, DUL, SAT, ST and SW for each layer through 10 cm until emergence.
- `O` holds RUN, YRDOY and 38 reference outputs after integration. The test names each
  field, including 13 stage dates, and compares every value at Fortran REAL precision.

The 23,073 days cover planting through the last day of each run. EDAT, ADAT and MDAT
in the summary correspond to emergence, R1 and R7. Six GAGR0201 treatments were
harvested before flowering. Frost ended NCRM8701 treatments 8, 16 and 24 before R7.
The test preserves the missing dates in these cases.

### Reproducing the reference runs

Use the development image `dssat-csm-ref:4.8.6.4` with its source and CMake build
in `/src`, the original executable in `/opt/dssat` and the DSSAT data checkout mounted
read-only. Run from the CropSimPy repository with `DSSAT_DATA` set to that checkout.

```bash
docker run --rm --network none \
  -v "$DSSAT_DATA:/data:ro" -v "$PWD:/work:ro" -w /work \
  -e PYTHONPATH=/work/src -e PYTHONDONTWRITEBYTECODE=1 \
  dssat-csm-ref:4.8.6.4 python3 tests/reference/soybean.py > soybean.tar.gz
```

The script builds a second executable inside the disposable container. For each experiment
it runs the original executable, the instrumented Fortran model and the same model with
Python handling PHENOL's daily RATE and INTEGR calls. Both variants must reproduce each
original output file byte for byte after removal of the run timestamp. The check includes
all 960 output files, including biomass and grain yield in the summaries. The archive
contains the verified reference files for `tests/data/soybean/`. CropSimPy itself runs
the phenology equations in Python. The Fortran comparison is confined to this test tool.

## `inputs/`

| File                             | From                                                       |
| -------------------------------- | ---------------------------------------------------------- |
| `KSAS8101.WHX`, `KSAS8101.WHA`   | `dssat-csm-data/Wheat` (wheat, Ashland, Kansas, 1981-82)    |
| `KSAS8101.WTH`, `KSAS8201.WTH`   | `dssat-csm-data/Weather`                                   |
| `SOIL.SOL`                       | Profiles `IBWH980018`, `IBWH980019` and `IBWH980020` of `dssat-csm-data/Soil/SOIL.SOL` |
| `WHCER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`                               |
| `SWSW7501.WHX`, `SWSW7501.WTH`   | `dssat-csm-data/Wheat` and `Weather` (wheat, Swift Current, Saskatchewan, 1975) |
| `KSAS8101.WHT`, `UFGA8201.MZA`, `UFGA8201.MZT`, `IEBR8201.BAA` | `dssat-csm-data/Wheat`, `Maize`, `Barley`: observed data (FileA, FileT), read by `tests/test_observed.py` and by the website examples |
| `BRPI0202.MZA`, `EBPL8501.MZA`, `FLSC8101.MZA`, `GAGR0201.MZA`, `IBWA8301.MZA`, `IUAF9901.MZA`, `SIAZ9501.MZA`, `SIAZ9601.MZA` | `dssat-csm-data/Maize`: the FileA of the maize experiments, whose measurements `OVERVIEW.OUT` and `Evaluate.OUT` set beside the simulated values (`tests/test_mzcer_outputs.py`) |
| `SWSW7501.WHA`, `SWSW7501.WHT`, `RORO7401.WHA`, `MTBO7701.BAA` | `dssat-csm-data/Wheat` and `Barley`: the other observed data of the wheat and barley experiments, read by `tests/test_cscer_outputs.py` |
| `RORO7401.WHX`                   | `dssat-csm-data/Wheat` (wheat, Rothamsted, England, 1974-75) |
| `RORO7401.WTH`, `RORO7501.WTH`   | `dssat-csm-data/Weather`                                   |
| `IEBR8201.BAX`                   | `dssat-csm-data/Barley` (barley, Breda, Syria, 1982-83)     |
| `IEBR8201.WTH`, `IEBR8301.WTH`   | `dssat-csm-data/Weather`                                   |
| `MTBO7701.BAX`, `MTBO7701.WTH`   | `dssat-csm-data/Barley` and `Weather` (barley, Bozeman, Montana, 1977) |
| `IB.SOL`                         | Profiles `IBBA980008` and `IBBA980060` of `dssat-csm-data/Soil/SOIL.SOL` |
| `BACER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`                               |
| `UFGA8201.MZX`, `BRPI0202.MZX`, `FLSC8101.MZX`, `IBWA8301.MZX`, `IUAF9901.MZX`, `SIAZ9501.MZX`, `SIAZ9601.MZX` | `dssat-csm-data/Maize`: the maize experiments that cropsimpy runs |
| `EBPL8501.MZX`, `GAGR0201.MZX`   | `dssat-csm-data/Maize`: maize after a green manure, and fallow (Planaltina, Brazil, 1984-85); growth chambers (Griffin, Georgia, 2002) |
| `GHWA0401.MZX`, `IUAF9902.MZX`, `IUAF9903.MZX` | `dssat-csm-data/Maize`: maize with phosphorus in Ghana and examples of pest and hail damage in Iowa |
| `UFGA8201.WTH`, `BRPI0201.WTH`, `FLSC8101.WTH`, `IBWA8302.WTH`, `IUAF9901.WTH`, `SIAZ9501.WTH`, `SIAZ9601.WTH` | `dssat-csm-data/Weather`                    |
| `EBCH8401.WTH`, `EBCH8501.WTH`, `GAGR9626.WTH` | `dssat-csm-data/Weather`: the weather of `EBPL8501` and of `GAGR0201` (a file of 1996 to 2021) |
| `MZ.SOL`                         | Profiles `IBMZ910013`, `IBMZ910014`, `IBMZ910023`, `IBMZ910114` and `ISUV950008` of `dssat-csm-data/Soil/SOIL.SOL`, `BRPI020001` and `BRPI020002` of `BR.SOL`, `SIAZ950001` of `SI.SOL` and `EBMZ850001` of `EB.SOL` |
| `EMSC1801.WTH`                   | `dssat-csm-data/Weather` (Sao Carlos, Brazil, 2018): dew point, wind run and relative humidity every day; no height for the wind |
| `IRLB9201.WTH`                   | `dssat-csm-data/Weather` (Los Banos, Philippines, 1992): wind run, relative humidity and vapor pressure, no dew point |
| `SWIF2101.WTH`                   | `dssat-csm-data/Weather` (Swift Current, Saskatchewan, 2021): wind run measured at 10 m and relative humidity, no dew point; elevation 817 m |
| `CHWC0012.SQX`                   | `dssat-csm-data/Sequence`: a sequence of cotton, wheat and fallow (Chillicothe, Texas, 2011-15), with rotation numbers of two digits, a soil analysis, tillage, chemicals and three levels of simulation controls; read by `tests/test_filex_write.py` |
| `UAFD7465.SNX`                   | `dssat-csm-data/Seasonal`: a seasonal experiment of rice (Faisalabad, Pakistan, 1974), with 52 treatments and every section; read by `tests/test_filex_write.py` |
| `UFGA.CLI`, `RORO.CLI`, `NITL.CLI`, `MWCZ.CLI`, `DTCM.CLI`, `EBAF.CLI` | `dssat-csm-data/Weather/Climate`: the climate of Gainesville (Florida), Rothamsted (England; station code `ROR1`), Tillabery (Niger; no annual temperature and its amplitude, no WGEN parameters), Chitedze (Malawi, southern hemisphere), Chiang Mai (Thailand) and, for the sequence `EBAF1101.SQX` of `tests/test_runs.py`, its station `EBAF`, from which the tests generate the weather |
| `UFGA8201.WTG`                   | `dssat-csm-data/Weather/Gen`: weather of Gainesville for 1982 generated beforehand (`WTHER = G`) |

None of the weather files of the experiments has wind, dew point, humidity or vapor pressure, so
the last three were added for the methods of evapotranspiration. They are not the weather of any
wheat, barley or maize experiment of DSSAT: experiments were moved to their year (see below).
| `MZCER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`                               |
| `SWCER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`, unchanged                    |
| `WHAPS048.CUL`, `.ECO`, `.SPE`; `WHCRP048.CUL`, `.ECO` | `dssat-csm-os/Data/Genotype`, unchanged: the cultivar and ecotype files of the two other wheat models of DSSAT-CSM (NWheat and CROPSIM). They hold the cultivar `IB0488` of the CERES file with other coefficients: `tests/test_model_dispatch.py` looks up the genotype of a run by its model |
| `SGCER048.CUL`, `.ECO`; `RICER048.CUL`; `MZIXM048.CUL`, `.ECO`; `BACRP048.CUL`, `.ECO` | `dssat-csm-os/Data/Genotype`, unchanged: the cultivar and ecotype files of CERES-Sorghum, CERES-Rice (which has no ecotype file), IXIM and CROPSIM barley. With the wheat files of the line above, the tests open every entry and write the tables back byte for byte (see "Genotype tables read by position") |

The DSSAT data repository does not state a license. Check with the DSSAT Foundation before
redistributing these files.

## `ksas8101_potential/`

Treatment 1 of `KSAS8101.WHX` with the water and nitrogen balances switched off (simulation
options `WATER = N`, `NITRO = N`): potential production. The `KSAS8101.WHX` in this folder is
the file that was run; it differs from the original only in those two options.

```bash
dscsm048 CSCER048 C KSAS8101.WHX 1
```

`DSSAT48.INH` is the temporary file through which DSSAT-CSM passes the inputs to the wheat
module. It shows the values the module actually receives, rounded.

## Runs with the soil water balance (`*_water_*/`)

Treatments run with the water balance switched on and the nitrogen balance off (simulation
options `WATER = Y`, `NITRO = N`). The experiment file in each folder is the file that was run;
it differs from the original in `inputs/` only in the `NITRO` option and, in the mulch run, in
the initial conditions.

| Folder                  | Experiment, treatment           | What it exercises                        |
| ----------------------- | ------------------------------- | ---------------------------------------- |
| `ksas8101_water_trt1/`  | `KSAS8101.WHX` 1, wheat         | Rainfed; snow; one day of water stress    |
| `ksas8101_water_trt4/`  | `KSAS8101.WHX` 4, wheat         | Three irrigations with 70% efficiency     |
| `ksas8101_water_mulch_trt4/` | `KSAS8101.WHX` 4, wheat    | The same with a mulch of 4550 kg/ha: 70% of the initial residue is left on the surface (`ICRIP` = 30 instead of 100) |
| `swsw7501_water_trt1/`  | `SWSW7501.WHX` 1, wheat         | Rainfed, with water stress; a soil without bulk density (DSSAT's default is used) |
| `iebr8201_water_trt1/`  | `IEBR8201.BAX` 1, barley        | Rainfed, with severe water stress         |
| `mtbo7701_water_trt1/`  | `MTBO7701.BAX` 1, barley        | Four irrigations; mixed profile layers    |

```bash
dscsm048 CSCER048 C KSAS8101.WHX 4
```

Each folder keeps the outputs that `tests/test_cscer_water.py` compares, and the two temporary
files that show what the modules received:

| File            | Contents                                                              |
| --------------- | --------------------------------------------------------------------- |
| `PlantGro.OUT`  | Daily growth of the crop                                              |
| `SoilWat.OUT`   | Daily soil water: by layer and in the profile, runoff, drainage, irrigation, water in the mulch |
| `ET.OUT`        | Daily potential and actual evaporation and transpiration              |
| `SoilTemp.OUT`  | Daily soil temperature by layer                                       |
| `Weather.OUT`   | Daily weather as the modules receive it                               |
| `Summary.OUT`   | End-of-season results                                                 |
| `DSSAT48.INP`   | The inputs as the input module passes them to the other modules: the soil on the model's layers, the initial soil water, the irrigations |
| `DSSAT48.INH`   | The inputs as the wheat and barley module receives them               |

One value of these runs does not agree with DSSAT at the printed precision: the soil evaporation
of `iebr8201_water_trt1` on day 26 of 1983 (`ESAA` of `ET.OUT`), 0.456 mm in DSSAT and 0.45545 mm
in cropsimpy. DSSAT rounds the water content of each layer to six decimals every day, and it
computes in single precision: on the day before, the top layer rounds to 0.121735 in DSSAT and
to 0.121734 in cropsimpy, and the evaporation of day 26 is the water left in that 50 mm layer
above air-dry: (0.121735 - 0.112625) x 50 mm = 0.4555 mm, against 0.45545 mm. The test lists
that value as a known difference.

## Runs with the water and nitrogen balances

With the nitrogen balance switched on (simulation options `WATER = Y`, `NITRO = Y`) the
experiment files distributed with DSSAT run as they are. There are two tiers of reference runs,
both compared by `tests/test_cscer_nitrogen.py`.

### Daily comparison (`*_trt*/` without `water` or `potential` in the name)

One treatment per folder, run by DSSAT-CSM on its own:

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
```

| Folder                 | Experiment, treatment     | What it exercises                               |
| ---------------------- | ------------------------- | ----------------------------------------------- |
| `ksas8101_trt1/`       | `KSAS8101.WHX` 1, wheat   | No fertilizer, rainfed: N stress                |
| `ksas8101_trt3/`       | `KSAS8101.WHX` 3, wheat   | 180 kg N/ha as ammonium nitrate in two incorporated applications, rainfed |
| `ksas8101_trt6/`       | `KSAS8101.WHX` 6, wheat   | The same fertilizer, with three irrigations      |
| `iebr8201_trt3/`       | `IEBR8201.BAX` 3, barley  | 40 kg N/ha broadcast and not incorporated: the oxidized layer at the soil surface and the loss of ammonia |
| `ksas8101_urea_trt3/`  | `KSAS8101.WHX` 3, wheat   | Urea instead of ammonium nitrate, the second application left on the surface: hydrolysis of urea |
| `ksas8101_lowoc_trt6/` | `KSAS8101.WHX` 6, wheat   | A soil that gains organic matter: its layers get thicker and lighter (`SOILDYN`) |

The experiment file in the first four folders is the one in `inputs/`. The last two are not
experiments of DSSAT: they were made to run code that no distributed wheat or barley experiment
runs.

- `ksas8101_urea_trt3/KSAS8101.WHX` differs from the original in the two applications of
  fertilizer level 3: `FE005` (urea) instead of `FE001`, and the second one `AP001` (broadcast,
  not incorporated) at depth 0 instead of `AP002` at 15 cm.
- `ksas8101_lowoc_trt6/KSAS8101.WHX` differs in the initial conditions: no roots and no
  residues of the previous crop (`ICRT` and `ICRES` are 0). The folder has its own `SOIL.SOL`,
  which DSSAT-CSM finds before the one of its `Soil` folder: profile `IBWH980018` with the
  organic carbon (`SLOC`) lowered to 0.03 % in the top 30 cm and 0.02 % below. With so little
  humus and no residues to decompose, the roots that the crop sheds make the organic matter of
  the layers grow, which is when `SOILDYN` changes their thickness, bulk density and water
  limits. The changes are too small to show in the outputs, so the test also compares the
  properties of three layers on day 150 of 1982 with values printed by a DSSAT-CSM built with a
  `WRITE` statement added to `SOILDYN.for`.

Each folder keeps the outputs that the test compares, and the two temporary files:

| File              | Contents                                                              | Columns (9 layers) |
| ----------------- | --------------------------------------------------------------------- | ------------------ |
| `PlantGro.OUT`    | Daily growth of the crop, with its nitrogen stress factors            | 49                 |
| `PlantN.OUT`      | Daily nitrogen of the crop: uptake, amounts and concentrations by organ | 32               |
| `SoilNi.OUT`      | Daily inorganic nitrogen of the soil: nitrate and ammonium by layer, fertilizer, mineralization, nitrification, denitrification, volatilization, uptake, leaching | 45 |
| `N2O.OUT`         | Daily nitrification, denitrification and fluxes of N2O, N2 and NO, by layer | 66           |
| `SoilWat.OUT`     | Daily soil water                                                      | 27                 |
| `ET.OUT`          | Daily evaporation and transpiration                                   | 24                 |
| `SoilTemp.OUT`    | Daily soil temperature by layer                                       | 13                 |
| `Mulch.OUT`       | Daily cover, thickness, mass and water of the mulch                   | 7                  |
| `Summary.OUT`     | End-of-season results: 53 values are compared                         |                    |
| `SoilNBalSum.OUT` | Nitrogen balance of the soil over the season: 26 values               |                    |
| `DSSAT48.INP`     | The inputs as the input module passes them: the initial ammonium and nitrate on the model's layers, the fertilizer applications | |
| `DSSAT48.INH`     | The inputs as the wheat and barley module receives them               |                    |

Every day and every column is compared: 251 days of the crop outputs and 261 of the others for
the runs of `KSAS8101` (the files that start with the initial conditions have one line more),
178 and 199 for `IEBR8201`, whose soil has 8 layers.

DSSAT-CSM writes other files in these runs that cropsimpy does not reproduce: `SoilNiBal.OUT`
and `SoilNoBal.OUT` are reports of the balances whose seasonal values are in `SoilNBalSum.OUT`.
`GHG.OUT` (and `Methane.OUT`, with `VBOSE = D`) are compared in the runs of "Flooded fields and
methane" below; the methane emitted (`CH4EM`) is compared here.

#### Historical comparison notes

85 values do not agree with DSSAT at the printed precision: 84 of `N2O.OUT` (34 in
`ksas8101_trt3`, 16 in `ksas8101_trt6`, 33 in `ksas8101_urea_trt3` and 1 in
`ksas8101_lowoc_trt6`, out of some 17 000 in each file) and 1 of `ET.OUT`
(`ksas8101_urea_trt3`). The test lists every one. `PlantGro.OUT`, `PlantN.OUT`, `SoilNi.OUT`,
`SoilWat.OUT`, `SoilTemp.OUT`, `Mulch.OUT`, `Summary.OUT` and `SoilNBalSum.OUT` agree in every
value, and `ksas8101_trt1` and `iebr8201_trt3` in every file.

They have the cause of the difference of the runs with the water balance: DSSAT rounds the
water content of each layer to six decimals every day, and it computes in single precision. A
water content of 0.09 has, in single precision, steps of 0.0075 units of the sixth decimal,
and the flow between layers is a difference of nearly equal numbers that single precision gets
right to four digits only: now and then a layer rounds to the other side in DSSAT, and keeps
that unit of the sixth decimal for days. In `ksas8101_trt3` it happens 19 times in 2349
layer-days. Few results are sensitive to it. Denitrification is: it starts when the water
content exceeds the drained upper limit and is proportional to the excess, so just above the
limit one millionth is a visible part of it. On day 340 of 1981 the layer from 60 to 90 cm
(drained upper limit 0.091, saturation 0.141) holds 0.092551 in DSSAT and 0.092550 in
cropsimpy: the water factor of the denitrification is 0.03102 against 0.03100 and the
denitrification 2.851 g N/ha, printed as 2.9, against 2.849. The N2O, the N2 and the NO that
come from denitrification differ likewise, and so do their totals of the day (`N2ODD`, `N2FLD`,
`NOFLD`). The value of `ET.OUT` is the soil evaporation of a day in which it is the water left
in the top layer: 0.075 mm against 0.07445 mm, one millionth of 50 mm.

That this is the only cause was checked by running `ksas8101_trt3` and `ksas8101_urea_trt3`
with the water content of each layer set, after each day's integration, to the one a DSSAT-CSM
built with an extra `WRITE` statement printed: with those corrections (19 in the first run, 21
in the second) all the values of the eight daily files agree.
Computing the flow between layers in single precision, as DSSAT does, removes most of the
differences (28 of the 34 of `ksas8101_trt3`) but not all, because the evaporation and the
uptake of the crop also reach the water balance with the noise of single precision.

The 41 treatments of the whole experiments (see below) were also compared day by day, without
keeping DSSAT's daily outputs. `N2O.OUT` has 101 such differences in all (none in 20 of the
treatments). In the other seven daily files, 12 values of four treatments differ:

- `RORO7401` treatment 1, day 185 of 1975, and the day after in the soil: 4 values of
  `PlantGro.OUT`, 1 of `PlantN.OUT` and 4 of `SoilNi.OUT`. The crop does not take up nitrate
  from a layer whose concentration gives an uptake factor below 0.04, which is 0.5103 mg/kg.
  That day the layer from 35 to 45 cm has 0.510275 mg/kg in DSSAT (factor 0.03999996) and
  0.510280 in cropsimpy (0.04000038), so cropsimpy takes up 0.017 kg N/ha more, and 1.4 kg/ha
  more grain grows, which DSSAT makes up for the day after. With DSSAT's water contents (60
  corrections) every value agrees.
- `SWSW7501` treatment 9, day 229 of 1975: the N concentration of the leaves (`LN%D`), 0.925 %
  against 0.927 %, on the last day that the crop has leaves. What is left of them is 0.000153
  g per plant, and the two models differ in it by 0.0000003 g: the rounding of single precision
  when the leaves weighed half a gram.
- `IEBR8201` treatment 4 (day 114 of 1983, 0.454 against 0.45345 mm) and `SWSW7501` treatment 2
  (day 182 of 1975, 0.368 against 0.36745 mm): the soil evaporation (`ESAA` of `ET.OUT`) of a day
  in which it is the water left in the top layer.

The end-of-season results of these treatments agree.

One state variable is rounded to single precision on purpose: the carbon of the humus of each
layer, some 10 000 kg/ha that change by less than 1 kg/ha a day. DSSAT's sums are rounded to
about 0.001 kg/ha every day, to the same side while the daily change stays alike, and the
`CO2EM` of `Summary.OUT` is the change of that carbon over the season: computed in double
precision it differed from DSSAT's by 0.06 kg/ha in three treatments of `RORO7401`.

### Whole experiments (`*_experiment/`)

Every treatment of the wheat and barley experiments distributed with DSSAT, run by DSSAT-CSM in
one go:

```bash
dscsm048 CSCER048 A KSAS8101.WHX
```

| Folder                 | Experiment                                  | Treatments |
| ---------------------- | ------------------------------------------- | ---------- |
| `ksas8101_experiment/` | Wheat, Ashland, Kansas, 1981-82: 0, 60 and 180 kg N/ha, rainfed and irrigated | 6 |
| `swsw7501_experiment/` | Wheat, Swift Current, Saskatchewan, 1975: 0 to 164 kg N/ha, rainfed and irrigated | 14 |
| `roro7401_experiment/` | Wheat, Rothamsted, England, 1974-75: 0 to 210 kg N/ha | 8    |
| `iebr8201_experiment/` | Barley, Breda, Syria, 1982-83: two cultivars, without N and with 40 kg N/ha broadcast | 4 |
| `mtbo7701_experiment/` | Barley, Bozeman, Montana, 1977: 0 to 150 kg N/ha as ammonium sulfate, split in several ways, one of them partly broadcast | 9 |

Each folder holds the experiment file, which is the one of `inputs/`, and the `Summary.OUT`
that DSSAT-CSM wrote, with one line per treatment. For each of the 41 treatments the test
compares 83 values of that line, among them: the dates, the yield and its components, the water balance,
the nitrogen applied, taken up, leached and left in the soil, the net mineralization, the
nitrogen of the crop and of the grain, the N2O emitted, the organic carbon and nitrogen of the
soil, the CO2 emitted and the productivity of rain, evapotranspiration, irrigation and
nitrogen. All agree. No treatment needs something that is not ported.

DSSAT-CSM gives each treatment the same results when it runs them in one go as when it runs
them one at a time: the lines of `Summary.OUT` were compared.

## Maize (CERES-IXIM-Maize, model `MZIXM048`)

The genotype inputs `inputs/MZIXM048.CUL`, `.ECO`, `.SPE` and the pest table
`src/cropsimpy/data/MZIXM048.PST` come from DSSAT-CSM 4.8.6.4, commit `25c93b9`.
The unchanged ecotypes stop eleven example experiments in MZ_IX_PHENOL.
PSTM and PEAR overlap TSEN and CDAY. A decimal PEAR (0.15) fails the second,
integer read. The file `inputs/mzixm_corrected/MZIXM048.ECO` changes only columns
86–90 of IB0001–IB0004 to `   15`. With F5.2 the value remains 0.15, and I5
reads 15. The Ghana experiment GHWA0401 stops earlier in IPSIM because phosphorus
is unavailable with IXIM. Its nine treatments have no simulated harvest in DSSAT.

The archives in `mzixm/` contain the original DSSAT output files. Each reference
used the unmodified binary in `dssat-csm-ref:4.8.6.4`
with the corrected file mounted at `/opt/dssat/Genotype/MZIXM048.ECO`, the FileX,
FileT and FileA where present, weather files and `MZ.SOL` as `SOIL.SOL`.
Run `dscsm048 MZIXM048 A NAME.MZX` in a clean directory for each of the 11 examples.
For the seven potential and water-only variants, use the FileX and treatment of
the corresponding CERES-Maize case in `test_mzcer_potential.py` or
`test_mzcer_water.py` and run `dscsm048 MZIXM048 C NAME.MZX N`.

`test_mzixm.py` compares all 67 treatments and eleven individual runs. Order
matters. The first maintenance respiration of a new treatment uses LFWTG left
by the preceding one. The leaf age array APK is reset only up to the cultivar's
initial leaf count. Zaragoza 1996 starts with 21 leaves and ends with 23.
Both effects were checked against an instrumented build of the same source.
The outputs used in the archives come from the uninstrumented binary.
The separate CSV run uses the FileX in `ufga8201_csv_trt4/` and
`dscsm048 MZIXM048 C UFGA8201.MZX 4`. It verifies the ten CSV files and
`OUTPUT.LST`. With this model DSSAT omits the plant and evaluation CSV files.

The four `*evapo*` archives also include two runs each of treatment 4, first with
the FileX in the corresponding folder of `test_options_pet.py`, then with only
`FMOPT` changed to C. The references use Gainesville weather for D and T and São
Carlos weather for S and T. Run `dscsm048 MZIXM048 C UFGA8201.MZX 4` separately
for each format. Keep the original reports from A and all nine CSV files from C.
The CSV comparisons check every printed digit of the ASCE and dynamic
Penman-Monteith estimates and their effects on the water and N balances.

`mzixm_rotation.zip` contains the reference outputs for three IXIM seasons
and a four-phase CENTURY sequence. Use the supplied batch files with the
corrected ecotype from the IXIM input directory and the commands documented
in `tests/test_mzixm_rotation.py`. Growth reads the numeric composition row.
Harvest reads the separate, labelled PLIG coefficients for the residues.

## Sweet corn (CERES-Sweetcorn, model `SWCER048`)

`inputs/SWCER048.CUL`, `.ECO` and `.SPE` are those of `dssat-csm-os/Data/Genotype`, unchanged.
DSSAT-CSM has no coefficient file of pests for this model: a run with `DISES` Y stops, unless a
`SWCER048.PST` is beside the experiment. Those of `sweet_corn_with_pests` and
`sweet_corn_damaged_in_the_filling` are `MZCER048.PST` with another name.

`MZ_CERES` runs sweet corn with the routines of CERES-Maize but for the growth, `SW_GROSUB`, and
the fresh weight of the ears, `SW_FreshWt`. The four experiments of DSSAT, one of them with
comma-separated files too, six drawn cultivars,
two experiments with pests and one whose crops end early, a session with maize and tomato and a
rotation with IXIM and maize, a run without growth outputs, a spatial run, a yield forecast and a farm with a maize are cases of `tests/test_session_controls.py` (`sweet_corn_*`, see
"Sessions with several simulation controls"): every file that DSSAT-CSM left is compared. `tests/test_swcer.py` changes one input of
the third treatment of UFCI0201 at a time, or of the first one for the crops that do not emerge.
Its numbers are those of `dscsm048 SWCER048 A UFCI0201.SWX` with the same change.

What the runs show of DSSAT-CSM:

- `SW_GROSUB` reads the population from the file of the input module (`DSSAT48.INP`) a column
  later than `MZ_GROSUB`: `(25X,F5.2)` where `OPTEMPY2K` writes `F6.1` from the
  column 25. A population of 1000 plants/m2 or more loses its first digit: 1100 grows as 100, and
  1000 as none, which stops the run. With more than 9999 seeds/m2 the population is written without a decimal point,
  and `F5.2` gives it two decimals: 12000 grows as 120. No field of sweet corn is so dense.
- It has no test for a crop that did not germinate or emerge, which `MZ_GROSUB` has
  (`MDATE == YRDOY`), and divides by the population, zero. So it does when the pests kill every
  plant. The reference executable traps the division by zero: the session ends there, and the
  crops after it do not run. cropsimpy raises `FloatingPointError`. An executable without the
  traps would go on with numbers that are not finite.
- The critical nitrogen concentration has its two coefficients in the code (1.52 and 0.160):
  `CTCNP1` and `CTCNP2` of `SWCER048.SPE` are not read. `RANCE` is read and not used: the roots
  emerge without nitrogen.
- `CsvOutputs` has no line for this model: with `FMOPT` C, a session whose last crop is a sweet
  corn leaves no `plantgro.csv`, `plantn.csv` or `evaluate.csv`.
- The fresh weight needs a capital `Y` in the first ten columns of the first record after the
  heading `*FRESH`: any other record is an `N`, and `FreshWt.OUT` is not written.
- `KSTRES`, the potassium stress, is given a value by `MZ_GROSUB` alone, as with IXIM. `KSTD` of
  `PlantGro.OUT` is one over the days since the last line in a sweet corn (0.100 every ten days)
  until a CERES-Maize runs in the same session, and 0 from then on.

## Maize (CERES-Maize, model `MZCER048`)

The maize runs follow the three steps of wheat and barley, each with its own reference runs:
potential production (`tests/test_mzcer_potential.py`), with the water balance
(`tests/test_mzcer_water.py`) and with the water and nitrogen balances
(`tests/test_mzcer_nitrogen.py`). DSSAT-CSM was run with the model named on the command line;
no maize experiment names a model.

```bash
dscsm048 MZCER048 C UFGA8201.MZX 4
```

### Potential production (`*_potential*/`)

The experiment file of each folder differs from the original in the options `WATER` and
`NITRO`, both `N`.

| Folder                     | Experiment, treatment | What it exercises                             |
| -------------------------- | --------------------- | --------------------------------------------- |
| `ufga8201_potential/`      | `UFGA8201.MZX` 1      | Gainesville, Florida, 1982. The six treatments are the same run without water or nitrogen limitation |
| `ibwa8301_potential_trt4/` | `IBWA8301.MZX` 4      | Waipio, Hawaii, planted on 30 November: short days, another cultivar |
| `siaz9501_potential_trt1/` | `SIAZ9501.MZX` 1      | Zaragoza, Spain: long days, 8 plants per m2 |

Each folder keeps `PlantGro.OUT` (40 columns and the root length density of each layer, which
is zero without a water balance), `PlantN.OUT` (17 columns, all zero: CERES-Maize writes the
file without a nitrogen balance too), `Summary.OUT` (42 values are compared) and `DSSAT48.INP`,
which shows the cultivar coefficients and the planting details as the model receives them,
rounded. Every day and every column agrees.

### The choice of the crop model (`ufga8201_potential_modeln/`)

`IPSIM` takes the model of a run from the simulation controls of the experiment (`SMODEL`),
then from the command line, then from `DSSATPRO` (the lines `M` + crop code), and `MODEL_NAME`
(`InputModule/PATH.for`) checks each name against the section `*Simulation/Crop Models` of
`SIMULATION.CDE`. A model that does not simulate the crop does not stop DSSAT-CSM. These runs
of `UFGA8201.MZX` (all its treatments, mode `A`) and of `UFGA7801.SBX` show it:

| `SMODEL` | Command line | `WARNING.OUT` of each run | Model that runs |
| -------- | ------------ | ------------------------- | --------------- |
| blank | `MZCER048` | no `MODELN` | `MZCER048` |
| `SGCER` | `MZCER048` | one `MODELN`, "Crop: MZ; Model: SGCER048" | `MZCER048`, same `Summary.OUT` |
| blank | `SGCER048` | one `MODELN` | `MZCER048`, the default of `DSSATPRO` |
| `SGCER` | `SGCER048` | two `MODELN`, one for each name | `MZCER048` |
| `SGCER` | none (`dscsm048 A UFGA8201.MZX`) | one `MODELN` | `MZCER048` |
| `XXXXX` | `MZCER048` | one `MODELN`, "Model: XXXXX048" | `MZCER048` |
| `mzcer` | `SGCER048` | no `MODELN`: the name is put in capitals, and the experiment comes first | `MZCER048` |
| `MZCER` (soybean) | `MZIXM048` | two `MODELN`: "Crop: SB; Model: MZCER048", then "Model: MZIXM048" | `CRGRO048`, same `Summary.OUT` |
| `MZCER` (the fallows of `EBPL8501.MZX`, and of the sequence below) | `MZCER048` | one `MODELN` in each run of a fallow, "Crop: FA; Model: MZCER048" | `CRGRO048`, the only model of a fallow in `SIMULATION.CDE`: `IPSIM` puts `CRGRO` in the place of the model of the command line |

The warning is "Invalid model specified." / "Crop: MZ; Model: SGCER048" / "Use default model
from DSSATPRO.", without a date (the input module writes it), after the warning of a missing
row spacing (`IPPLNT`) and before that of the photosynthesis method (`IPEXP`). A name whose
last three characters are not digits gets the version of the program. A valid model of another
version (`MZCER047`) is taken as it is and stops DSSAT-CSM, which finds no `MZCER047.CUL`:
cropsimpy rejects unsupported numeric versions before looking up the genotype.

`ufga8201_potential_modeln/` keeps one of them: `ufga8201_potential/UFGA8201.MZX` with
`SMODEL = SGCER`, `PHOTO = L` and a missing row spacing (`PLRS = -99`), run as

```bash
dscsm048 SGCER048 C UFGA8201.MZX 1
```

with its `WARNING.OUT` (`IPPLNT`, `MODELN`, `MODELN`, `IPEXP`, then those of the soil) and its
`Summary.OUT`. The test asks for the same model (`simulate(..., model="SGCER048")`) and compares
every warning but that of the weather file, which names its path, and the 42 values of
`Summary.OUT`. Without the missing row spacing, the daily files of the run are those of
`ufga8201_potential/` byte for byte.

`ufga8201_century_sequence_modeln/` keeps the fallow case in a sequence:
`ufga8201_century_sequence/UFGA8201.SQX` with `SMODEL = MZCER` in the simulation controls of
its fallow, run as `dscsm048 MZCER048 Q BATCH.v48`, with its `WARNING.OUT`. The warning is the
first of the run of the fallow, `Summary.OUT` names its model `CRGRO048`, and `Summary.OUT`,
`SOMLITC.OUT` and `PlantGro.OUT` are those of the sequence without the name, byte for byte.
Before this change cropsimpy named the model of such a fallow after its `SMODEL` (`MZCER048`)
and wrote no warning; no reference run had the case.

cropsimpy keeps DSSAT-CSM's whole table (`cropsimpy.crops.codes`: 24 models, 50 crops and
their default models) apart from the list of the models it has ported. A valid pair that is
not ported raises `NotImplementedError`: a run
never takes another model than the one DSSAT-CSM would run.

### With the soil water balance (`*_water_*/`)

The experiment file differs from the original in the `NITRO` option only.

| Folder                  | Experiment, treatment | What it exercises                                |
| ----------------------- | --------------------- | ------------------------------------------------ |
| `ufga8201_water_trt1/`  | `UFGA8201.MZX` 1      | Rainfed: severe water stress                     |
| `ufga8201_water_trt4/`  | `UFGA8201.MZX` 4      | Sixteen irrigations                              |
| `siaz9501_water_trt3/`  | `SIAZ9501.MZX` 3      | Soil evaporation by the Suleiman-Ritchie method (`MESEV = S`), a third of the irrigation: the crop matures early because its grain stops filling |
| `brpi0202_water_trt1/`  | `BRPI0202.MZX` 1      | Piracicaba, Brazil: rainfed, simulation started 12 days before planting |

Each folder keeps `PlantGro.OUT`, `SoilWat.OUT`, `ET.OUT` (with the Suleiman-Ritchie method it
also has the evaporation of each layer and the root water uptake: 33 columns for 7 layers),
`SoilTemp.OUT`, `Mulch.OUT`, `Summary.OUT` (55 values) and `DSSAT48.INP`.

The Suleiman-Ritchie method belongs to the soil-plant-atmosphere module, not to the crop. It was
also compared for wheat, without keeping the outputs: treatments 1 and 6 of `KSAS8101.WHX` with
`MESEV = S` agree with DSSAT-CSM in every value of the eight daily files and of `Summary.OUT`,
but for 16 values of the `N2O.OUT` of treatment 1, of the kind described above.

Two values do not agree, both in `brpi0202_water_trt1`: the root length density of the third
layer (`RL3D` of `PlantGro.OUT`) on days 117 and 137 of 2002, 2.70 and 2.88 in DSSAT, 2.706 and
2.886 in cropsimpy. CERES-Maize truncates the root length density of each layer to three
decimals every day. On day 103 that of the third layer is 1.865999937 in DSSAT's single
precision, which it truncates to 1.865; in double precision it is 1.86600000, which stays
1.866. The inputs of that sum already differ in the seventh digit between the two (26 days
after planting, the root growth of the day is 1.1738580 g per plant in DSSAT and 1.1738586 in
cropsimpy), so computing the sum itself in single precision does not reproduce DSSAT. From then on the layer has 0.001 cm/cm3 more roots in cropsimpy; it shows
on the two days in which DSSAT's value, printed with two decimals, ends in a 5. With the
density of that layer and day set to DSSAT's (printed by a DSSAT-CSM built with a `WRITE`
statement in `MZ_ROOTS.for`), every value of the five files agrees.

### With the water and nitrogen balances

The experiment files run as distributed.

#### Daily comparison

| Folder            | Experiment, treatment | What it exercises                                    |
| ----------------- | --------------------- | ---------------------------------------------------- |
| `ufga8201_trt1/`  | `UFGA8201.MZX` 1      | Rainfed, 116 kg N/ha as ammonium nitrate: water stress |
| `ufga8201_trt2/`  | `UFGA8201.MZX` 2      | Rainfed, 401 kg N/ha                                 |
| `ufga8201_trt3/`  | `UFGA8201.MZX` 3      | Irrigated, 116 kg N/ha: nitrogen stress              |
| `ufga8201_trt4/`  | `UFGA8201.MZX` 4      | Irrigated, 401 kg N/ha                               |
| `siaz9501_trt1/`  | `SIAZ9501.MZX` 1      | Full irrigation, 300 kg N/ha as urea, Suleiman-Ritchie soil evaporation |
| `iuaf9901_trt4/`  | `IUAF9901.MZX` 4      | Ames, Iowa: anhydrous ammonia, a soil of 11 layers, simulation started 32 days before planting, harvest on the reported date (`HARVS = R`), two days after maturity |

Each folder keeps the files of the wheat runs: `PlantGro.OUT`, `PlantN.OUT` (17 columns for
maize), `SoilNi.OUT`, `N2O.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilTemp.OUT`, `Mulch.OUT`,
`Summary.OUT` (64 values are compared: those of wheat and the 11 that only the CERES and CROPGRO
models write, the environment from planting to harvest and the status of the crop at the end)
and `SoilNBalSum.OUT` (26 values), and `DSSAT48.INP`. Every day and every column is compared:
129 days of the crop outputs and 130 of the others for `UFGA8201`, 142 and 143 for `SIAZ9501`,
158 and 190 for `IUAF9901`.

The checks include the late grain filling period in IUAF9901. Root nitrogen
concentration (`RN%D`) is particularly sensitive to uptake and soil moisture on
preceding days because most of the nitrogen has already moved into the grain.

#### Whole experiments (`*_experiment/`)

Every treatment of the twelve maize experiments distributed with DSSAT, run by DSSAT-CSM in one
go (`dscsm048 MZCER048 A UFGA8201.MZX`). Each folder holds the experiment file, which is the
one of `inputs/`, and the `Summary.OUT` that DSSAT-CSM wrote. `IUAF9902` and `IUAF9903` also
include their `.MZT` file from `dssat-csm-data/Maize`, with the simulated damage observations.

| Folder                 | Experiment                                        | Treatments | Result |
| ---------------------- | ------------------------------------------------- | ---------- | ------ |
| `ufga8201_experiment/` | Gainesville, Florida, 1982: rainfed, irrigated and with stress in the vegetative phase, 116 and 401 kg N/ha | 6 | agree |
| `brpi0202_experiment/` | Piracicaba, Brazil, 2002: four hybrids, rainfed and irrigated | 8 | agree |
| `flsc8101_experiment/` | Florence, South Carolina, 1981: irrigated and rainfed | 2 | agree |
| `ibwa8301_experiment/` | Waipio, Hawaii, 1983-84: two hybrids, 0, 50 and 200 kg N/ha | 6 | agree |
| `iuaf9901_experiment/` | Ames, Iowa, 1999: two populations, 56 and 224 kg N/ha, harvest on the reported date | 4 | agree |
| `siaz9501_experiment/` | Zaragoza, Spain, 1995: irrigation withheld in phases of the crop; Suleiman-Ritchie soil evaporation | 8 | agree |
| `siaz9601_experiment/` | Zaragoza, Spain, 1996: the same                    | 9          | agree |
| `ebpl8501_experiment/` | Planaltina, Brazil, 1984-85: maize after a green manure (residue applications), and fallow | 4 | agree (the fallow plots, 3 and 4, with the CENTURY organic matter) |
| `gagr0201_experiment/` | Griffin, Georgia, 2002, growth chambers: environmental modifications, automatic irrigation | 6 | agree |
| `ghwa0401_experiment/` | Wa, Ghana, 2004: nitrogen by phosphorus            | 9          | agree with phosphorus, CENTURY and soil analyses. Weather and soil from `ghwa0401_century/` |
| `iuaf9902_experiment/` | Ames, Iowa, 1999: examples of pest damage          | 7          | agree |
| `iuaf9903_experiment/` | Ames, Iowa, 1999: examples of hail damage          | 7          | agree |

For each of the 76 treatments the test compares all 83 values of its line of
`Summary.OUT` (see "`Summary.OUT`: every value" below).

For `IUAF9902` and `IUAF9903`, the daily tables of `Pest.OUT`, `PlantGro.OUT` and
`PlantN.OUT` are also kept, compressed with gzip. `tests/test_mzcer_pest.py` checks
every day and every column, including the days before planting in `Pest.OUT`. In both
experiments, the control is the same as treatment 4 of `IUAF9901`: its nitrogen table is
identical in each model to that control's. Both controls also match DSSAT directly.

The subfolders `organs/` and `plants/` of `iuaf9902_experiment/` exercise the seven
other damage variables of `MZCER048.PST`. The FileX, weather and soil are unchanged.
For each subfolder, replace the original FileT with the supplied `IUAF9902.MZT` and run
`dscsm048 MZCER048 A IUAF9902.MZX`. The first six treatments of `organs/` exercise
`ALMD`, `ALAD`, `PLMD`, `ASMD`, `ARTD` and `ASDD`, respectively. The seventh treatment
of `plants/` uses `NWPD`. DSSAT-CSM reads up to six damage columns per FileT.
The tests compare every field of `Pest.OUT` and all 83 numerical values of `Summary.OUT`
for those seven treatments.

DSSAT-CSM gives each treatment the same results when it runs them in one go as when it runs
them one at a time, but for the methane emitted (`CH4EM`) in the four irrigated treatments of
`BRPI0202`: the first call of the methane model in a session changes one of its constants, so
that the first run starts with a little of the soil's buffer of electron acceptors in the
profile and the runs after it with none. The test runs each treatment with its run number
(`simulate(..., run=...)`), as DSSAT ran them.

In an earlier check, 43 treatments were compared day by day, without keeping DSSAT's daily outputs. 109
values of the eight daily files differ, in 19 of the treatments: 82 of `N2O.OUT` (none in 28 of
the treatments), 11 of `PlantN.OUT` (`iuaf9901` treatment 4, above), 9 of `ET.OUT`, 4 of
`PlantGro.OUT` and 3 of `SoilNi.OUT`. With the water content of the layers set to DSSAT's
after each day's integration (699 layer-days in all, of some 55 000) every value of every file
agrees in the 43 treatments. Besides the kinds seen in the wheat runs, maize has one of its
own: the water stress factor of leaf growth (`WSGD` of `PlantGro.OUT`) of three treatments on
one day each (`brpi0202` 3, `flsc8101` 2 and `ibwa8301` 6: for example 0.849 against 0.850).
CERES-Maize truncates that factor to three decimals, and the potential root water uptake that
it comes from changes by up to one part in ten thousand with one millionth of water content in
a dry layer.

The root length density of one layer was truncated to the other side than in DSSAT once in the
43 treatments (`siaz9601` treatment 1, day 242 of 1996, seventh layer: 2.024 against 2.025),
with no effect on any printed value.

### Maize phosphorus

Run `python -m pytest -q tests/test_phosphorus.py tests/test_century_phosphorus.py
tests/test_phosphorus_csv.py` with the package installed. The references are outputs of
the unmodified DSSAT-CSM 4.8.6.4 executable in the Docker image `dssat-csm-ref:4.8.6.4`.
For each variant run `dscsm048 MZCER048 A GHWA0401.MZX` in a clean directory with the
two GHWA weather years, the GH soil profiles and the standard MZCER048 genotype files.

The two folders in `ghwa0401_experiment/phosphorus.zip` contain the exact input FileX
and outputs. Each variant changes only one option from the distributed experiment.
`century` requests detailed daily balances (`VBOSE = D`). `godwin` changes `MESOM` from P to G.
The ordinary mode-A test also runs the original FileX. The CSV archive
`phosphorus_csv.zip` changes only `FMOPT` to C and stores the original `plantp.csv`,
`soilpi.csv` and `soilorg.csv`. All checks preserve treatment order and session state.
Godwin writes five rows of SoilPBalSum for nine treatments. CENTURY writes the initial
stocks and all nine seasonal rows.

For both soil models the tests compare the daily and seasonal phosphorus
results, including closure residuals, at the precision DSSAT prints. In
SoilPoBal the two TOTAL columns are read as TOTADD and TOTSUB. The three
phosphorus CSV files are compared field by field at full numeric precision.


#### Ends of the season that no experiment has

Three runs were made for `tests/test_mzcer_nitrogen.py` from experiments of DSSAT with one
change each, to run the code of a harvest before maturity and of two crop failures. DSSAT-CSM
ran them, and all their daily outputs and their `Summary.OUT` were compared; the test keeps
12 values of each `Summary.OUT`, not the files.

| Run                                                       | Change                             | End of the season |
| --------------------------------------------------------- | ---------------------------------- | ----------------- |
| `IUAF9901.MZX` 2                                          | Harvest on 30 September (`HDATE` 99273) | Harvested 30 days before maturity (`CRST` 2) |
| `IUAF9901.MZX` 2                                          | Planted on 12 September (`PDATE` 99255) | Killed by cold on day 297 (`CRST` 32) |
| `SIAZ9501.MZX` 1                                          | No irrigation (`MI` 0), top 30 cm at 0.090 cm3/cm3 | Killed by water stress 25 days after planting (`CRST` 33) |

### The species file, as the model reads it (`ufga8201_species_rows/`, `tests/test_mzcer_species.py`)

`MZ_GROSUB` looks for each of its sections of `MZCER048.SPE` from the top of the file (`FIND`:
the first six characters of a line, in capitals or not) and takes one coefficient from each of
the records that `IGNORE` then returns, with a fixed format: `(7X,4(1X,F5.2))` for the two
temperature responses, `(8X,F6.3)`, `(7X,10(1X,F5.0))` and `(7X,10(1X,F5.2))` for the
photosynthesis, `(9X,F6.3)` for the stress, the emergence and the roots, `(8X,F6.4)` and
`(8X,F6.3)` for the seed, `(9X,F8.4)` and `(9X,F8.3)` for the nitrogen. `MZ_PHENOL` takes the
fifth, sixth and seventh records of the section of the seed with `(9X,F7.3)`. The name of a
line is not read. A record is a line that is not blank and does not begin with `!` or `@`;
the heading of the next section is one too. Treatment 1 of UFGA8201 was run as
`dscsm048 MZCER048 C UFGA8201.MZX 1` with these species files in the run folder:

| Species file | The run of DSSAT-CSM |
| ------------ | -------------------- |
| The stock file | 2293 kg/ha of grain, 6556 of tops: the outputs of `ufga8201_trt1/`, byte for byte |
| `RWMX` and `RLWR` in the line of each other (`rows_swapped/`) | 1013 and 3154: 19 of the 25 output files change |
| `PARSR` two columns to the right (`value_right/`) | 0 and 27, maturity 33 days earlier: the field holds `    0.` |
| `RLWR      98`, without a decimal point (`no_point/`) | 1354 and 4304: 0.098, the three implied decimals of `F6.3` |
| A row before `PORM` (`row_added/`) | 0 and 43: every coefficient of the roots is that of the line before |
| The file ends after `RLWR` (`file_ends/`) | 2013 and 6392: at the end of the file `IGNORE` leaves the line of `RLWR`, which is read once more as `RWUEP1` (0.98) |
| The file ends after `RLWR` and a blank line | 1878 and 6243: `RWUEP1` is read from the blank line, 0 |
| The file ends after `RLWR` and the line `! RWUEP1  1.50` | the stock run but for the note of the lignin in `INFO.OUT`: 1.50 is in the columns of the field |
| `RLWR` named `XLWR`; a comment, a blank line and a line `@` before `RLWR`; `*root parameters`; `PRFTC` one column to the right; `SDSZ    2750`; no `FSLFP` (the run has no phosphorus) | the stock run: all 25 output files |
| A second `*ROOT` section, with `RLWR 0.50`, before the first | 1759 and 5676: the first section of a name is read |
| `CTCNP1  1.60` and `CTCNP2  0.200` | 2316 and 6629 |
| `CTCNP1  1.60` and no `CTCNP2`, or `CTCNP2  0.200` and no `CTCNP1` | the stock run: both take their defaults, 1.52 and 0.160 |
| No `RWUEP1` | stops: `Unknown ERROR. Error number: 5010`, `File: MZCER048.SPE Line: 49 Error key: MZ_GRO` (the record is the heading of the next section) |
| No `*ROOT` section | stops: `Input section not found.`, `Error key: *ROOT` |
| `SDSZ  2.75E-1` | stops with error 5010 at line 20: the field holds `2.75E-` |
| No `DSGT`, or no `RSGR` | stops: the seventh record of `MZ_PHENOL` is the heading of the next section |

cropsimpy reads the file of CERES-Maize, which its name or its title tells, in the same way
(`cropsimpy.io.genotype._read_spe_maize`), and gives each coefficient the code that the stock
file has in its line. A coefficient that DSSAT-CSM cannot read is absent, and the model asks
for it: `the species lacks the coefficient RWUEP1`. Before this change it read the file by
the names of its lines: with `rows_swapped/`, `value_right/` and `row_added/` it gave the
2293 kg/ha of the stock file, with `no_point/` 1452 (a ratio of 98), with `file_ends/` and
with `XLWR` it did not run, and it took a file with a line `@` for one of the CROPSIM layout.
All 92 species files of the repository and of DSSAT-CSM give the same coefficients as before.

The five folders keep their species file and the `Summary.OUT`, `PlantGro.OUT` and
`PlantN.OUT` of their run. The tests run each of them and compare the season and every day and
column of the two daily files; the other rows of the table are tested on the coefficients read
from a file written with each of them, and those that stop DSSAT-CSM also on the run that
does not start.

A field is read as the `Fw.d` of GNU Fortran reads it (`cropsimpy.io.genotype_table.real`): blanks count nowhere, a number
without a decimal point has `d` implied decimals, an exponent may have a letter or only its
sign, and a number without digits is zero (`.`, `-`, `E2`). gfortran 13.3.0 read 6,201 fields
of 5 to 8 characters into a `REAL`, each with `READ (field, '(Fw.d)', IOSTAT=ios) x`: 67
chosen ones with 0, 3 and 4 implied decimals, and 6,000 drawn from the characters of a number
with 0, 2, 3 or 4. `real` gives the same `REAL` for 3,351 of them and an error for the 2,835
that are an error of the `READ`. It refuses the other 15, the names of infinity and of not a
number, which gfortran reads.

### The cultivar and ecotype files, as the model reads them (`ufga8201_genotype_cells/`, `tests/test_mzcer_genotype_cells.py`)

`IPVAR` looks for the row of the cultivar (the first whose six first characters are its code;
a row that begins with a blank is not one) and reads it with `(A6,1X,A16,7X,A6,6F6.0)`: six
cells of six columns from column 37, `P1` to `PHINT`. `MZ_PHENOL` reads every row of the
ecotype file from the top down to the ecotype with
`(A6,1X,A16,1X,10(1X,F5.0),6X,3(1X,F5.0))`, and then `TSEN` once more from columns 80 to 84
and `CDAY` from 86 to 90 with `I5`, each with a default (6.0 and 15) when its five columns are
blank. Neither reads the header, and neither takes a `!` in a row for a comment. Treatment 1
of UFGA8201 (cultivar `IB0035`, ecotype `IB0001`) was run with these files in the run folder:

| File | The run of DSSAT-CSM |
| ---- | -------------------- |
| Cultivar: `P5` and `G2` without a blank, `947.11000.0` (`cul_joined/`) | 2369 kg/ha of grain, 6667 of tops: two cells, 947.1 and 1000.0 |
| Cultivar: the cell of `P2` blank (`cul_blank/`) | 2195 and 6419, anthesis two days earlier: `P2` is zero |
| Cultivar: the header names `P2` before `P1`, the row says `259.0 0.300` (`cul_header/`) | 2293 and 6557: `P1` is 259.0 and `P2` 0.300 |
| Cultivar: the six values one column to the right | no anthesis and no grain, 220 kg/ha of tops, and the season ends on 1983 018 after 15 cold days: the cells hold 259., 1.19, 3947., 1924., 38.16 and 843. |
| Cultivar: one column to the left; `P1` as `259`; a seventh value; a comment after the values; a second row of the cultivar after the first; no header | the stock run |
| Cultivar: a second row of the cultivar before the first | the run of that row (1748 and 5846) |
| Cultivar: `G3` not a number; a `!` inside the six cells; `G2` as `9.243E2` (its cell holds `9.243E`) | stops with an error of the `READ` |
| Cultivar: the row ends after `G2` | ends in its first days without a message (exit 3): `G3` and `PHINT` are zero |
| Cultivar: the row begins with a blank | stops: the cultivar is not found |
| Ecotype: `RUE` one column to the right (`eco_right/`), or as `4` | 2200 and 6355: the cell holds `   4.`, the column before it is skipped |
| Ecotype: the row ends after `RUE` (`eco_short/`) | 7593 and 13486: `KCAN` is zero |
| Ecotype: the row ends after `KCAN`; `TSEN` and `CDAY` blank; `TSEN 0.0` and `CDAY -1`; a character in the column before `TBASE`; `RUE` one column to the left; no header; a second row of the ecotype, or a row that cannot be read, after the first | the stock run |
| Ecotype: `CDAY` as `15.0` | stops: it is not an integer |
| Ecotype: a row that cannot be read before the ecotype | stops, although the row is of another ecotype |
| Ecotype: the ecotype is not in the file | stops |

The SDK (`read_cul`, `read_eco`) reads the two files of CERES-Maize, which their name or
their title tells, by these cells (`cropsimpy.io.genotype_table.SDK_COLUMNS`), each as its
`Fw.d` field. A row that stops DSSAT-CSM is an error (`Check G3 on line 4.`), and with the
row that ends after `G2` the run stops on a division by zero. Before this change it took the
values of a cultivar as the words of the row, under the names of the header, and those of an
ecotype from cells of six columns: of the 32 files of the table, 11 gave another result than
DSSAT-CSM (2293 kg/ha with the values one column to the right; an error where DSSAT-CSM runs
for `cul_joined/`, `cul_blank/`, `eco_right/`, `eco_short/`, the character before `TBASE` and
the two files without a header; a season without grain with the header in another order; a
run where DSSAT-CSM stops for `CDAY 15.0` and for the row that cannot be read). The editors
of the IDE are unchanged: they open the tables by their header and refuse a row whose values
are not each alone in its columns. All 2,459 cultivars and ecotypes of the files of the repository
and of DSSAT-CSM, of every model, are read as before.

The five folders keep their file and the `Summary.OUT`, `PlantGro.OUT` and `PlantN.OUT` of
their run (the cultivar files hold the title, the header and the row of the cultivar); the
tests run each and compare the season and every day and column of the two daily files. The
other rows of the table are tested on the cells read.

## Pests and diseases (`pest_soybean/`, `pest_maize/`, `tests/test_pest_variants.py`)

DSSAT's examples exercise a few pests: defoliation observed in two soybean experiments
(`UFGA7802`, `UFQU7902`) and the thirteen pests of `MZCER048.PST` in `IUAF9902` and `IUAF9903`
(above). The generic pest module (`Plant/Generic-Pest`, `cropsimpy.crops.pest`) has four
damage types and some thirty coupling points. These runs go through all of them, in soybean
(CROPGRO) and in maize (CERES-Maize), with individual pests and combinations of up to six.

`tests/reference/pest_variants.py OUT` writes the inputs, also those of the other runs below
(seasons, sequences, phosphorus). A variant is a folder with a FileT of
at most six pest columns (the limit of `IPPROG`) and, where DSSAT's pest file lacks the pests,
a pest coefficient file that adds them to DSSAT's (`SBGRO048.PST`, `MZCER048.PST`): DSSAT-CSM
checks its run directory first. In cropsimpy the FileX directory serves as the run
directory. If there is no local file, cropsimpy checks the FileT directory and finally
the packaged coefficients. In the single-column trials, treatment `k` has the pest of
column `k` and treatment 7 has all six. The simultaneous trials below supply several
positive observations on each peak date, including two pests attacking the same organ.
A bare `@` header leaves Fortran's `IPPROG` on the same line forever. The Python reader
raises `ValueError` for this malformed input.

- **Soybean**: `pest_soybean/UFGA7802.SBX` is `UFGA7802.SBX` with seven treatments like its
  first one (irrigated), the simulation started two weeks before planting (`SDATE` 78152) and
  a line of output every day (`FROPT` 1).
- **Maize**: `iuaf9902_experiment/IUAF9902.MZX` as it is, with its seven treatments.

| Variant | Pest file | Pests (damage type: coupling points) |
| ------- | --------- | ------------------------------------- |
| `pest_soybean/simultaneous` | DSSAT's | Combinations of `VBC5`, `PSTM`, `PRTM`, `PRP`, `SGSB` and `CCCC` on days 70, 82 and 94 after planting |
| `pest_maize/simultaneous` | DSSAT's | Overlapping peaks of `ALMD`, `PLMD`, `PSMD`, `PRTD`, `PSDD` and `PASM`. Treatments 1 and 7 combine absolute and percentage leaf loss |
| `pest_soybean/standard_1` | DSSAT's | `PCLA` (2: `LAD`, with two values on one day), `PSTM` (2: `SMD`), `FAW` (1: `LMD`), `SL6` (1: `LAD`), `RTWM` (1: `RLV`), `VBC5` (1: `LAD`, `SDNL`, `LAD`) |
| `pest_soybean/standard_2` | DSSAT's | `PDLA` (3: `PDLA`), `PRP` (3: `ASM`), `PLAI` (3: `LAD`), `PLM` (3: `LMD`), `PWP` (3: `WPD`), `PRTM` (3: `RMD`) |
| `pest_soybean/standard_3` | DSSAT's | `PSDN` (3: `SDNL`, `SDNS`, `SDNM`), `PSHN` (3: `SHNL`, `SHNS`, `SHNM`), `PPDN` (3: `PPDN`), `MOW` (3: `TOPWT`, two mowings), `SGSB` (4: `SDNS`, `SDNM`), `CCCC` (4: `SDNL`, `LAD`) |
| `pest_soybean/canopy` | DSSAT's | Those of `standard_2` with the canopy photosynthesis (`PHOTO = C`, its own `UFGA7802.SBX`): the diseased leaf area lowers the healthy leaf area index instead of the leaf photosynthesis |
| `pest_soybean/absolute_1` | added | Type 1: `PDLA`, `SMD`, `RMD`, `RLF`, `VSTG`, `ASM` |
| `pest_soybean/absolute_2` | added | Type 1: `WPD`, `WPDM`, `WLA`, `SDNS`, `SDNL`, `SDNM` |
| `pest_soybean/absolute_3` | added | Type 1: `SDM`, `SDMS`, `SDML`, `SDMM`, `SHNS`, `SHNL` |
| `pest_soybean/absolute_4` | added | Type 1: `SHNM`, `SHMS`, `SHML`, and six points at once (`LMD`, `SMD`, `RMD`, `SDNL`, `SHNL`, `ASM`); type 4: `SHMS`; type 2: `LMD` |
| `pest_soybean/percent_1` | added | Type 3: `SMD`, `RLV`, `RLF`, `SDM`, `SDMS`, `SDML` |
| `pest_soybean/percent_2` | added | Type 3: `SDMM`, `SHMS`, `SHML`, `SHMM`, `VSTG`, `PPLD` |
| `pest_soybean/percent_3` | added | Type 3: `WLA`, `PDLA` with coefficient 4 (the exponent of the leaf photosynthesis), `SDNS`, `SDNL`, `SDNM`, `SHNS` |
| `pest_soybean/percent_4` | added | Type 3: `SHNL`, `SHNM`, six points at once (`LAD`, `LMD`, `SMD`, `RMD`, `VSTG`, `ASM`), `TOPWT` with coefficient 0.5; type 4: `LMD`, `SMD` |
| `pest_soybean/preference_1` | added | Type 4: `RMD`; `VSTG`; `LMD`, `SMD`, `RMD`; `SHNS`, `SHNL`, `SHNM`; `SDMS`, `SDML`, `SDMM`; `SHML` |
| `pest_soybean/preference_2` | added | Type 4: `LAD`, `RLV`, `ASM`, `WPD`, `LMD` (points without a food source in the chain); `VSTG`, `LAD`; `SDNS`, `SDNL`, `SDNM`; a level below 0.0001, which type 4 skips; the invalid types 5 and 0, which do nothing |
| `pest_soybean/layout` | DSSAT's | A FileT that `IPPROG` reads in its own way (below) |
| `pest_soybean/stops` | added | Type 1 `SHML` and `SHMM` and type 4 `SHMS`, `SHML`, `SHMM`: DSSAT-CSM stops (below) |
| `pest_maize/added_1` | added | Type 1: `PDLA`, `RLV`, `RLF`, `VSTG`, `ASM`, `WPD` |
| `pest_maize/added_2` | added | Type 1: `WLA`, `SDML`, `SDNL`, `SHMM`; type 2: `LAD`, `SMD` |
| `pest_maize/added_3` | added | Type 3: `RLV`, `RLF`, `SDMM`, `VSTG`, `WPD`, `PPDN` |
| `pest_maize/added_4` | added | Type 3: `WLA`, `PDLA`, `TOPWT`; type 4: `LMD`; `LAD`; `LMD`, `SMD`, `RMD` |
| `pest_maize/added_5` | added | Type 4: `VSTG`, `SDNL`, `SMD`; type 3: `SDNS`; type 1: `SHNS`; `WPDM` with `RMD`; and `PLMD` (two values on one day and a missing one) and `PASM` of DSSAT's file |

DSSAT-CSM ran in each folder, with the image of [Versions](#versions) (`DATA` is the DSSAT data
checkout):

```bash
docker run --rm --network none -v "$PWD:/w:ro" -v "$OUT:/out" python:3.13-slim \
    python /w/tests/reference/pest_variants.py /out
run() {  # run DSSAT-CSM in a folder: run FOLDER ARGUMENTS...
    docker run --rm --network none --user "$(id -u):$(id -g)" -v "$DATA:/data:ro" \
        -v "$1:/work" -w /work dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 "${@:2}"
}
for folder in "$OUT"/soybean/*; do run "$folder" CRGRO048 A UFGA7802.SBX; done
for folder in "$OUT"/maize/*; do run "$folder" MZCER048 A IUAF9902.MZX; done
```

Each folder of `tests/data` keeps the FileT, the pest file if it has one, and `Pest.OUT`,
`PlantGro.OUT`, `PlantN.OUT`, `PlantC.OUT` (soybean) and `Summary.OUT`, compressed with gzip.
`tests/test_pest_variants.py` compares every day and every column of the daily files, and
every shared numerical field in `Summary.OUT` at the printed precision. The original 104
soybean and 35 maize runs cover 1,608,832 and 572,915 fields respectively, including 214
fixed-width overflows. The tests check the asterisks with the original Fortran field formats.
The seven additional simultaneous treatments per crop compare 109,193 soybean and 114,583
maize values. The tests use `NINT` for integer masses and counts and round decimal fields
to the places printed, with no relative tolerance.

Other runs of the same test file:

| Folder | Run | What it shows |
| ------ | --- | ------------- |
| `pest_maize/autoplant` | `dscsm048 MZCER048 A IUAF9902.MZX` with automatic planting over 99119–99199. Run both generated directories `maize/autoplant` and `maize/autonone` | The original FileT and `inputs/UFGA8201.MZT` copied as `IUAF9902.MZT` (no matching pest columns) give identical numerical tables. Both runs use the same stored outputs. The 14 comparisons cover 255,430 fields, including all 190 days of `Pest.OUT` in each treatment. |
| `pest_soybean/autoplant` | `dscsm048 CRGRO048 A UFGA7802.SBX`: the variant `standard_2` with automatic planting (`PLANT = A`); `Pest.OUT` and `Summary.OUT` only | `IPPROG` counts the days after planting of the observations when the season starts, from a planting date that is not known yet: no pest is ever applied, and the seven treatments are one and the same. The days after planting of `Pest.OUT` are those of the real planting |
| `pest_soybean/seasonal` | `dscsm048 CRGRO048 N BATCH.v48`: treatment 7 of `standard_1` with `NYERS = 2` | `IPPROG` moves the dates of the FileT by a year in the second season (`MULTI`); `ROOTDM` takes the depth of the soil profile after `SOILDYN` has set the layers again, not the layers that tillage left |
| `pest_soybean/sequence` | `dscsm048 CRGRO048 Q BATCH.v48`: treatment 1 as the only crop of a sequence (`UFGA7802.SQX`), the six pests of `standard_3` in `UFGA7802.SQT` | The FileT has the name of the FileX, whatever the crop; the second run, a year later, has the pests a year later (`YRDIF`); `OPPEST` ends each run of CROPGRO with a line of zeros dated the day after |
| `pest_maize/sequence` | `dscsm048 Q BATCH.v48`: `ebaf1101_sequence/EBAF1101.SQX` with `NYERS = 3`, `NREPS = 1`, `DISES = Y` and `DIOUT = Y` in both components, and three pests in `EBAF1101.SQT` | The maize planted in 2011 is simulated in 2001 (see `ebaf1101_sequence`) and its pests with it (`AUTPLT` sets `YRDIF`); `MZ_CERES` does not call `PEST` at the end of the season: no line of zeros; the fallow reads the FileT with the pests that `PEST` kept from the maize, and does not warn (`WARNING.OUT`) |
| `pest_maize/phosphorus` | `dscsm048 MZCER048 C GHWA0401.MZX 1`: treatment 1 of `ghwa0401_experiment/GHWA0401.MZX` started on 2004100 instead of 2003283, with `DISES = Y`, `DIOUT = Y` and six pests of `MZCER048.PST` | The phosphorus that leaves the plant with the leaf, stem, root and seed that pests remove (`PlantP.OUT`, also compared) |

### What the runs show of DSSAT-CSM

- **`Pest.OUT` starts on the first day of the simulation**, also in CROPGRO: `LAND` calls the
  crop model for its outputs from the first day, and `OPPEST` writes zeros until planting.
- **`IPPROG` reads the FileT in fixed columns.** A column starts two characters after the
  header before it ends and its value is the first five characters. A header is a pest when
  it is *part of* a pest code: `LAI` is `PLAI`, `FA` is `FAW`. A value beyond the fifth
  character is not read, and what is read instead, blanks, is an observation of zero; so is
  the value that a short line lacks. In a second table, the pests are read in the columns of
  the first pests of the file. A header line repeated ends the reading. Several values of a
  pest on a day are averaged, a negative value is missing, and observations on or before the
  planting day are not read. The variant `layout` has all of this, and
  `test_headers_that_are_part_of_a_pest_code_and_a_second_table` says what `IPPROG` reads.
- **`LINDM` adds a `REAL` increment a day** between two observations: the level on the day
  of an observation is not exactly the value of the file. After the last observation the
  level is zero.
- **Coupling points are matched as parts of the code** (`INDEX`): `SDMS`, `SDML` and `SDMM`
  are `SDM` too, so that damage to the seed mass of a size class also takes the same mass
  from the total seed mass; `WPDM` is `WPD` too, and its plants are counted twice.
- **`SDDES`**, the seeds eaten out of their shells that `PODS` and `DEMAND` use, is set to
  zero at the start of the season only: it adds up day after day.
- **Damage to the shell mass (`SHMS`, `SHML`, `SHMM` of types 1 and 4) stops DSSAT-CSM**
  as soon as a cohort of the class has no shells, which the first cohort never has: `SEEDDM`
  divides by the shell mass of the cohort, and DSSAT-CSM is compiled to trap it (`SIGFPE`).
  cropsimpy raises `FloatingPointError` on the same day. `pest_soybean/stops` has three such
  treatments and `absolute_4` a fourth (its treatment 7). To know the day, each one was run
  on its own with unbuffered output (`docker run -e GFORTRAN_UNBUFFERED_ALL=1 ... dscsm048
  CRGRO048 C UFGA7802.SBX 1`): `Pest_1.OUT.gz`... end the day before DSSAT-CSM stops. The
  same damage in a window in which every cohort of the class has shells runs (`SHMS` and
  `SHML` in `absolute_4` and `preference_1`).
- **Other stops**, which `-fbounds-check` makes of what would be undefined behaviour, each
  one checked with a run and raised by cropsimpy on the same day (`IndexError`,
  `ValueError`): a pest of type 4 with six coupling points (`PESTCP` looks at a seventh:
  "Index '7' of dimension 2 of array 'pcpid' above upper bound of 6"), a pest with seven
  coupling points (`IPPARM`), a FileT with seven pest columns (`IPPROG`, array `pcol`), and
  **any maize simulation with pests that reaches its 301st day**: `MZ_CERES` leaves the day
  of the first pod at zero, and `SEEDDM` loops over one cohort per day of simulation ("Index
  '301' of dimension 1 of array 'phtim' above upper bound of 300"; `IUAF9902.MZX` started on
  1999001 stops on 1999301).
- **CERES-Maize has no cohorts and no record of the leaf and stem ever grown.** A pest of
  seeds or shells by size class damages nothing (but for the total seed mass that `SDMS`,
  `SDML` and `SDMM` also take), and an observed percentage of defoliation or of stem damage
  (type 2) removes all the leaf or all the stem (`added_2`). The nodes that a pest removes
  come back the next day (`MZ_GROSUB` sets them from the leaf number).
- **Canola has no pest file**: `dscsm048 CRGRO048 A NOTH1401.CNX` with `DISES = Y` stops
  ("File: CNGRO048.PST   Line:     0   Error key: IPPARM"). cropsimpy raises `ValueError`.
  With a `CNGRO048.PST` beside the experiment both would simulate its pests.
- **A fallow with `DISES = Y`** reads the FileT (CROPGRO starts the pest module, and nothing
  else): without the file DSSAT-CSM stops ("File: EBPL8501.MZT   Line:     0   Error key:
  IPPROG", treatment 4 of `EBPL8501.MZX`); with it, `IPPROG` warns "No valid pest types found
  in T file:" and the run is that of `DISES = N` (the same `Summary.OUT` as
  `ebpl8501_fallow_g_trt4`).
- **Wheat and barley**: see `ksas8101_experiment_dises_y` and `iebr8201_experiment_dises_y`.
  `CSCER.for` sets `cswdis = 'N'` and its call of `Disease` is commented out. Even with
  `DISES = Y` and `VBOSE = A`, `Pest.OUT` has no rows and does not appear in `OUTPUT.LST`.

## Methods of potential evapotranspiration and infiltration options (`tests/test_options_pet.py`)

No wheat, barley or maize experiment distributed with DSSAT uses a method of potential
evapotranspiration other than Priestley-Taylor (`EVAPO = R`, the fourth value of the `METHODS`
line of the simulation controls) or an infiltration option other than `INFIL = S` (the fifth).
The reference runs are variants of the experiments of `inputs/` with one change each, run by
DSSAT-CSM one treatment at a time with the water and nitrogen balances:

```bash
dscsm048 MZCER048 C UFGA8201.MZX 4
dscsm048 CSCER048 C KSAS8101.WHX 6
```

The experiment file in each folder is the file that was run. The runs have six bases:

| Base                         | Made from                               | Changes besides the option |
| ---------------------------- | --------------------------------------- | -------------------------- |
| `ufga8201_evapo_*_trt4`      | `UFGA8201.MZX` 4: maize, irrigated, 401 kg N/ha | None. Weather `UFGA8201.WTH`: no wind, no dew point (the defaults of the weather module) |
| `ksas8101_evapo_*_trt6`      | `KSAS8101.WHX` 6: wheat, irrigated, 180 kg N/ha | None. Weather `KSAS8101.WTH` and `KSAS8201.WTH`: no wind, no dew point |
| `ufga8201_emsc_evapo_*_trt4` | `UFGA8201.MZX` 4                        | Every date moved from 1982 to 2018 (`82ddd` to `18ddd`) and the weather station of the field changed from `UFGA` to `EMSC`: measured dew point and wind |
| `ufga8201_irlb_evapo_*_trt4` | `UFGA8201.MZX` 4                        | Every date moved to 1992 and the weather station changed to `IRLB`: measured vapor pressure, relative humidity and wind |
| `swsw7501_swif_evapo_*_trt14`| `SWSW7501.WHX` 14: wheat, irrigated, 164 kg N/ha | Every date moved from 1975 to 2021 and the weather station changed from `SWSW` to `SWIF`: wind at 10 m, relative humidity |
| `ksas8101_infil_n_trt6`      | `KSAS8101.WHX` 6                        | 70% of the residue of the previous crop left on the surface (`ICRIP` = 30 instead of 100), a mulch of 4550 kg/ha, as in `ksas8101_water_mulch_trt4` |

The table gives, for each run, the potential evapotranspiration of the season in DSSAT (the
last `EOAC` of `ET.OUT`), the evapotranspiration and the grain yield, next to those of the same
run with Priestley-Taylor (not kept, except `ufga8201_trt4` and `ksas8101_trt6`):

| Folder                         | `EVAPO` | Method                                   | EO, mm | ET, mm | Yield, kg/ha | With `R`: EO, ET, yield |
| ------------------------------ | ------- | ---------------------------------------- | ------ | ------ | ------------ | ----------------------- |
| `ufga8201_evapo_f_trt4`        | F | FAO-56 Penman-Monteith (`PETPEN`)              | 511    | 433    | 11858        | 565, 471, 11854         |
| `ufga8201_evapo_t_trt4`        | T | ASCE, tall reference (`PETASCE`)               | 791    | 577    | 10845        |                         |
| `ufga8201_evapo_d_trt4`        | D | Dynamic Penman-Monteith (`PETDYN`)             | 539    | 463    | 11858        |                         |
| `ufga8201_evapo_m_trt4`        | M | Meyer (`PETMEY`)                               | 593    | 465    | 11856        |                         |
| `ufga8201_evapo_h_trt4`        | H | Hourly Priestley-Taylor (`PETPTH`)             | stops on day 14 | |          |                         |
| `ksas8101_evapo_f_trt6`        | F | FAO-56 Penman-Monteith                         | 504    | 434    | 3493         | 570, 458, 3627          |
| `ksas8101_evapo_s_trt6`        | S | ASCE, short reference                          | 766    | 523    | 4138         |                         |
| `ksas8101_evapo_p_trt6`        | P | FAO-24 Penman (`PETPNO`)                       | 633    | 496    | 3853         |                         |
| `ufga8201_emsc_evapo_f_trt4`   | F | with measured dew point and wind               | 522    | 364    | 11722        | 567, 377, 11427         |
| `ufga8201_emsc_evapo_s_trt4`   | S |                                                | 616    | 375    | 11192        |                         |
| `ufga8201_emsc_evapo_t_trt4`   | T |                                                | 645    | 379    | 10331        |                         |
| `ufga8201_emsc_evapo_d_trt4`   | D |                                                | 572    | 375    | 10331        |                         |
| `ufga8201_emsc_evapo_p_trt4`   | P |                                                | 632    | 387    | 9840         |                         |
| `ufga8201_emsc_evapo_m_trt4`   | M |                                                | 653    | 389    | 10071        |                         |
| `ufga8201_irlb_evapo_f_trt4`   | F | with measured vapor pressure and wind          | 500    | 311    | 5222         | 552, 322, 4531          |
| `ufga8201_irlb_evapo_s_trt4`   | S |                                                | 570    | 321    | 5000         |                         |
| `swsw7501_swif_evapo_f_trt14`  | F | wind at 10 m, dew point from the humidity; leaf area index above 6 | 595 | 390 | 6686 | 550, 373, 6797 |
| `swsw7501_swif_evapo_s_trt14`  | S | relative humidity instead of dew point         | 1027   | 484    | 6149         |                         |
| `ksas8101_infil_n_trt6`        | R | `INFIL = N`: no effects of the mulch           | 574    | 461    | 3048         | with `INFIL = S`: 469, 306, 2200 |

Each folder keeps the experiment file, `Summary.OUT` and `ET.OUT`, which is where the method
shows: the potential evapotranspiration (`EOAA`), its parts for the crop and the soil (`EOPA`,
`EOSA`), the actual ones and, with the ASCE methods, the reference evapotranspiration (`REFA`)
and the crop coefficients (`KCAA`, `KBSA`, `KEAA`; -99 with the other methods). Five folders keep
one more file:

| Folder                        | File           | Why                                                    |
| ----------------------------- | -------------- | ------------------------------------------------------ |
| `ufga8201_evapo_d_trt4`       | `PlantGro.OUT` | The canopy height (`CHTD`): 0.5 m on the first day with leaves (see below) |
| `ufga8201_emsc_evapo_f_trt4`  | `Weather.OUT`  | The dew point (`TDWD`) and the wind at 2 m (`WDSD`) as measured |
| `ufga8201_irlb_evapo_f_trt4`  | `Weather.OUT`  | The dew point computed from the relative humidity      |
| `swsw7501_swif_evapo_f_trt14` | `Weather.OUT`  | The same, and the wind brought from 10 m to 2 m        |
| `ksas8101_infil_n_trt6`       | `SoilWat.OUT`  | Runoff, drainage and the water in the mulch (`MWTD`, zero) |

The test compares every day and every column of the files kept (24 columns of `ET.OUT`; 130
days for `UFGA8201`, 261 for `KSAS8101`, 145 with the weather of `EMSC`, 104 with that of `IRLB`
and 102 for `SWSW7501`) and every value of `Summary.OUT` (83). While the methods were ported, all the daily files of the 19 runs were compared
(`PlantGro.OUT`, `PlantN.OUT`, `SoilNi.OUT`, `N2O.OUT`, `SoilWat.OUT`, `ET.OUT`,
`SoilTemp.OUT`, `Mulch.OUT` and `Weather.OUT`); only those above are kept.

### What the runs exercise

- **The defaults of the weather module** (`ufga8201_evapo_*`, `ksas8101_evapo_*`): without wind
  the wind run is 86.4 km/d and without dew point the dew point is the minimum temperature;
  the ASCE methods take 2 m/s and the minimum temperature less 2 degrees instead.
- **Measured values**: a dew point and a wind run (`EMSC`); a vapor pressure, which the FAO-56
  and the ASCE methods use instead of the dew point (`IRLB`); a relative humidity without dew
  point, from which the weather module computes the dew point and which the ASCE methods use
  directly (`SWIF`, `IRLB`); a wind measured at 10 m and an elevation of 817 m (`SWIF`).
- **The leaf area index above 6 with the FAO-56 method** (`swsw7501_swif_evapo_f_trt14`, days
  198 and 199). `PETPEN` limits the leaf area index to 6 in the variable of its caller, so the
  potential transpiration of the next day is computed with 6 too: without that, `EOPA` would be
  4.903 instead of 4.894 on day 199.
- **The canopy height.** The dynamic Penman-Monteith and the ASCE methods use the height that
  the crop model gives. With `EVAPO = D`, `PLANT` warns that the crop model "does not calculate
  this value" and sets it to 0.5 on the first day with leaves; CERES-Maize, which does compute
  it, overwrites it the day after (`CHTD` of `PlantGro.OUT` of `ufga8201_evapo_d_trt4`: 0.50 on
  the day of emergence, 0.00 the next).
- **The crop coefficients of the ASCE methods**, from the section `!*EVAPOTRANSPIRATION` of the
  species file (`SSKC`, `SKCBMAX`, `TSKC`, `TKCBMAX`), which `PLANT` reads for `PET`.
- **A cumulative value above 1000 mm**, which DSSAT prints without decimals
  (`swsw7501_swif_evapo_s_trt14`).
- **`INFIL = N`**: the mulch does not intercept rain, does not evaporate, does not reduce the
  runoff and does not change the albedo. DSSAT writes no `Mulch.OUT`.

### Options that stop DSSAT-CSM

- **`EVAPO = H`** (hourly Priestley-Taylor). The potential transpiration of this method needs
  two parameters of the response to the vapor pressure deficit (`PHSV`, `PHTV`) that only the
  cassava model gives to `SPAM`. With maize, wheat or barley DSSAT-CSM runs while the soil is
  bare and stops on the first day with leaves: "VPD sensitivity parameter PHSV missing for
  EVAPO method H". `ufga8201_evapo_h_trt4` keeps the `ET.OUT` of that run: 13 days. cropsimpy
  computes the same 13 days (all the daily files were compared) and raises `ValueError` on the
  same day, day 69 of 1982. The same was checked for `KSAS8101.WHX` 6 (17 days, stops on day
  296 of 1981).
- **`EVAPO = D` with wheat or barley.** `CSCER` gives its canopy height in cm and `PLANT` passes
  it on to `PETDYN`, which takes metres. Above 13.33 the routine asks for the logarithm of a
  negative number and DSSAT-CSM stops with a floating point exception. A DSSAT-CSM built with a
  `WRITE` statement before the call to `PETDYN` stopped on day 86 of 1982 with a height of
  13.3460 (`KSAS8101.WHX` 6) and on day 170 of 2021 with 13.8937 (`SWSW7501.WHX` 14 with the
  weather of `SWIF`); cropsimpy raises `ValueError` on those days with those heights, and the
  heights and leaf area indices that `PETDYN` receives on all the days before agree. No output
  of these runs is kept: the test holds the day and the height of the first one.
- **`EVAPO = Z`** (hourly energy balance) needs `PHOTO = L`, which the input module changes to
  `C` for any model but CROPGRO: "Impossible combination--for MEEVP='Z', MEPHO must be 'L'".
  cropsimpy raises `NotImplementedError`.
- **Any other value**: "Undefined EVAPO parameter in FileX." cropsimpy raises `ValueError`.

### Historical comparison notes

4 values of the files kept do not agree with DSSAT at the printed precision, all of `ET.OUT`.
The test lists them.

- `ufga8201_irlb_evapo_f_trt4`: the evapotranspiration and the transpiration of day 89 of 1992
  (`ETAA` 3.174 against 3.170, `EPAA` 3.166 against 3.161) and the transpiration of the day
  after (1.702 against 1.703). They are days of severe water stress, in which the transpiration
  is what the roots can take up from layers near their lower limit.
- `ufga8201_emsc_evapo_d_trt4`: the soil evaporation of day 111 of 2018 (`ESAA` 0.100 against
  0.10055), a day in which it is the water left in the top layer.

They have the cause of the differences of the other runs: DSSAT rounds the water content of
each layer to six decimals every day, in single precision, and now and then a layer rounds to
the other side. It was checked as before, with the water content of each layer set after each
day's integration to the one printed by a DSSAT-CSM built with an extra `WRITE` statement: with
those corrections (7 layer-days in the first run, 8 in the second) every value of the nine daily
files agrees.

In the files that are not kept, 52 more values of the 19 runs differ: 39 of `N2O.OUT`, 9 of
`PlantGro.OUT`, 3 of `SoilNi.OUT` and 1 of `SoilTemp.OUT`; eight of the complete runs, and the
13 days of the run that stops, agree in every value of every file. With DSSAT's water contents
all agree, but for three values of
`PlantGro.OUT` of `ufga8201_emsc_evapo_f_trt4` (`RL5D` on two days and `WSGD` on one), which come
from the truncation of the root length density described for `brpi0202_water_trt1`: on day 125
of 2018 the fifth layer is truncated to 3.084 in DSSAT and to 3.085 in cropsimpy. With that
layer-day set to DSSAT's value every value agrees.

### Other runs compared with DSSAT-CSM and not kept

Every daily file and `Summary.OUT` of some 70 more runs were compared in the same way:

- The six methods (F, S, T, D, P, M) with `UFGA8201.MZX` 4 and its own weather, and with the
  weathers of `EMSC` and `IRLB`; F, S, T, P and M with `KSAS8101.WHX` 6 and with `SWSW7501.WHX`
  14 and the weather of `SWIF`: the runs kept are a part of these.
- `BRPI0202.MZX` 6 moved to 2018 with the weather of `EMSC`: R and the six methods.
- Barley: `IEBR8201.BAX` 3 with F, S, T, P and M; `MTBO7701.BAX` 5 with F and T, and 9 with S,
  P and M.
- Wheat: `RORO7401.WHX` 8 and `SWSW7501.WHX` 1 with F, S, T, P and M.
- Maize: `SIAZ9501.MZX` 1 (soil evaporation by the Suleiman-Ritchie method) with the six
  methods; `IBWA8301.MZX` 4 (a weather file without elevation, which the ASCE methods take as
  -99 m) with F, S, T and D, and 6 with P and M; `FLSC8101.MZX` 1 with S, D and M;
  `IUAF9901.MZX` 4 with F, S and P, and 2 with T, D and M; `BRPI0202.MZX` 1 with F and S.
- The mulch: `UFGA8201.MZX` 1 with 4000 kg/ha of residues, 80% of them on the surface, and
  `INFIL` = S, M, N, X and blank (the last three give the results of N), and with `EVAPO = S`
  and `INFIL` = S and N; `KSAS8101.WHX` 6 with the soil of `ksas8101_lowoc_trt6` and
  `INFIL = N`.

In all of them the end-of-season results and the potential evapotranspiration of every day
agree. The values that differ are of the kinds described above and in the sections on wheat and
maize (most of them in `N2O.OUT`). With the ASCE methods there is one more column in which
they show: `KCAA`, the evapotranspiration over that of the reference (`IEBR8201.BAX` 3: 0.240
against 0.2395 on one day with S; 0.030 against 0.0295 on one day with T, with its soil
evaporation, 0.086 against 0.0855 mm). For the seven runs of `BRPI0202.MZX` 6, which
have the most because of their water stress, and for those of `IEBR8201.BAX` 3 with S and T, it
was checked that every difference disappears with DSSAT's water contents (and, in one run, one
root length density). One value is of another kind: the N concentration of the leaves (`LN%D`)
of `SWSW7501.WHX` 1 with `EVAPO = S` on day 227 of 1975, the last day that the crop has leaves
(0.942 against 0.941), as in treatment 9 of that experiment with Priestley-Taylor.

### Regenerating

The variants were made with `sed`. The method of evapotranspiration is the fourth value of the
`METHODS` line and the infiltration option the fifth:

```bash
# EVAPO = F
sed -E 's/^( 1 ME +[A-Z] +[A-Z] +[A-Z] +)[A-Z]/\1F/' inputs/UFGA8201.MZX > UFGA8201.MZX
# INFIL = N, and 70% of the residue on the surface
sed -E 's/^( 1 ME +[A-Z] +[A-Z] +[A-Z] +[A-Z] +)[A-Z]/\1N/; 37s/     0   100    15 -99/     0    30    15 -99/' \
    inputs/KSAS8101.WHX > KSAS8101.WHX
# UFGA8201 in 2018 with the weather of EMSC (twice: two dates may share a blank)
sed -E 's/(^| )82([0-9]{3})( |$)/\118\2\3/g; s/(^| )82([0-9]{3})( |$)/\118\2\3/g; s/ UFGA0002 UFGA / UFGA0002 EMSC /' \
    inputs/UFGA8201.MZX > UFGA8201.MZX
# The same for 1992 and IRLB, and for SWSW7501: 75 to 21, 's/SWSW0001 SWSW /SWSW0001 SWIF /'
```

## Tillage (`*_till_*/`)

No wheat, barley or maize experiment distributed with DSSAT tills the soil: `GAGR0201.MZX` has a
tillage section, but its treatments do not use it (`MT` = 0) and its tillage option is off
(`TILL = N`). The reference runs of `tests/test_options_tillage.py` are experiments of DSSAT
to which a tillage level was added. The experiment file of each folder is the file that was
run.

```bash
dscsm048 CSCER048 C KSAS8101.WHX 6
dscsm048 MZCER048 C IUAF9901.MZX 4
dscsm048 MZCER048 C UFGA8201.MZX 4
```

| Folder                | Experiment, treatment   | What it exercises |
| --------------------- | ----------------------- | ----------------- |
| `ksas8101_till_trt6/` | `KSAS8101.WHX` 6, wheat | A mulch of 4550 kg/ha that tillage buries; two operations on one day, one that loosens the soil and one that compacts it; operations on the days of the two fertilizer applications; a tilled soil that an irrigation settles |
| `iuaf9901_till_trt4/` | `IUAF9901.MZX` 4, maize | Tillage from 29 days before planting, after rain and before the fertilizer; a subsoiler with three layers, to 40 cm; a soil with saturated hydraulic conductivity and with clay and silt that change with depth; a mulch of 4000 kg/ha |
| `ufga8201_till_trt4/` | `UFGA8201.MZX` 4, maize | `TILL = R`; tillage on the day the simulation starts; an operation without depth; operations the day before an irrigation and on the day of a broadcast fertilizer application; a mulch of 600 kg/ha |

What was changed in each experiment file:

- `ksas8101_till_trt6/KSAS8101.WHX`: `TILL = Y`; 70 % of the residues of the previous crop left
  on the surface (`ICRIP` = 30, as in `ksas8101_water_mulch_trt4`); tillage level 1 for
  treatment 6: a moldboard plow at 20 cm (`TI003`) on day 281 of 1981, a tandem disk at 8 cm
  (`TI009`, an implement of 7.5 cm) and a roller packer at 4 cm (`TI024`) on day 286, the day
  after 6.3 mm of rain, a drill at 3 cm (`TI025`, an implement of 5 cm, whose layers DSSAT
  scales) on day 289 with the first fertilizer, a row cultivator at 10 cm (`TI012`, an
  implement of 2.5 cm: DSSAT uses 2.5 cm) on day 56 of 1982 with the second fertilizer, and a
  spike harrow (`TI014`) on day 94, two days before the first irrigation.
- `iuaf9901_till_trt4/IUAF9901.MZX`: 4000 kg/ha of residues with 0.8 % of N on the surface
  (`ICRES` 4000, `ICREN` 0.8, `ICRIP` 0, `ICRID` 0); tillage level 1 for treatment 4: a
  moldboard plow at 25 cm (`TI041`) on day 118 of 1999, a subsoiler at 40 cm (`TI002`, an
  implement of 45 cm) on day 129, an applicator at 5 cm (`TI019`) on day 130 with the
  anhydrous ammonia, a field cultivator at 10 cm (`TI011`) on day 146, a planter (`TI033`) on
  day 147 and a row cultivator (`TI012`) on day 168. The experiment already had `TILL = Y`.
- `ufga8201_till_trt4/UFGA8201.MZX`: `TILL = R`; 60 % of the residues left on the surface
  (`ICRIP` = 40); tillage level 1 for treatment 4: a disk plow at 10 cm (`TI007`) on day 56 of
  1982, a no-till planter with a depth of 0 (`TI034`: DSSAT does not till) on day 57, a
  roller harrow at 12 cm (`TI039`, two layers scaled from 15 cm) on day 62, a field cultivator
  at 8 cm on day 74 with a broadcast fertilizer, a chisel plow at 15 cm (`TI006`) on day 90
  and a row cultivator on day 106.

Tillage changes the results a great deal. The wheat run without it (`TILL = N`, run by
DSSAT-CSM too) yields 2200 kg/ha instead of 3549: the mulch stays on the surface, the soil
evaporates 111 mm instead of 229, 380 mm drain instead of 250 and the crop takes up 68 kg N/ha
instead of 95. The test checks that cropsimpy gives those values without tillage.

Each folder keeps the three daily files that tillage changes most, `SoilWat.OUT`,
`SoilNi.OUT` and `Mulch.OUT`, with `Summary.OUT` (83 values are compared) and
`SoilNBalSum.OUT` (26 values). Every day and every column is compared: 262, 191 and
131 records. The other daily files (`PlantGro.OUT`, `PlantN.OUT`, `N2O.OUT`, `ET.OUT`,
`SoilTemp.OUT`) were compared in the same way and not kept.

### `SoilProperties.txt`

DSSAT does not print most of the soil properties that tillage changes. `SoilProperties.txt`
holds values printed by a DSSAT-CSM built with a `WRITE` statement added at the end of the
integration of `SOILDYN.for`, with nine significant digits:

```fortran
      DO L = 1, NLAYR
        WRITE(9907,'(I8,1X,I3,1X,L1,20(1X,1PE16.8))') YRDOY, L, TILLED,
     &    CN, SUMKE, CRAIN, BD(L), DLAYR(L), DS(L), DUL(L), LL(L),
     &    SAT(L), SWCN(L), KG2PPM(L), OC(L), POROS(L),
     &    SOILPROP % CLAY(L), SOILPROP % SILT(L), SOILPROP % SAND(L),
     &    KECHGE(L), BD_SOM(L), DLAYR_SOM(L), SW(L)
      ENDDO
```

The file keeps, for the top layers (4, or 6 in `iuaf9901_till_trt4`), the days of the tillage
operations, the two days after each one, every ninth day while the soil is tilled, the day it
settles and the first and last days of the run: 22 or 23 days. Its columns are the date, the
layer, whether the soil is still tilled, the runoff curve number (`CN`), the kinetic energy of
the rain since the last tillage (`SUMKE`), the rain and irrigation since then (`CRAIN`), what is
left of the effect of tillage in the layer (`KECHGE`, 0 to 1), the bulk density, the thickness,
the drained upper limit, the lower limit, the saturated water content, the saturated hydraulic
conductivity, the organic carbon and the clay and silt of the layer. The test compares the 13
values of every line with a relative tolerance of 2 x 10^-6. All the lines that the
instrumented DSSAT-CSM wrote (every day and every layer, 19 values each: 44 631, 39 710 and
22 230 values in the three runs) were compared in the same way, and agree.

In `ksas8101_till_trt6` the soil harrowed on day 94 of 1982 settles on day 96 with an
irrigation of 65 mm and no rain: the irrigation counts with the amount applied, not with the
45.5 mm that reach the soil with an efficiency of 70 %.

### Historical comparison notes

One value of the kept files does not agree: the overall nitrogen balance (`SNBAL` of
`SoilNBalSum.OUT`) of `iuaf9901_till_trt4`, 0.01 kg/ha in DSSAT and 0.00 in cropsimpy. DSSAT
adds and subtracts in single precision the organic nitrogen of the soil at the start and at
the end of the season, 18 219 kg/ha, of which single precision keeps 0.002 kg/ha: its own
report (`SoilNoBal.OUT`) gives a balance of 0.006 kg/ha. The test lists that value.

`SoilNBalSum.OUT` shows a quirk of DSSAT that these runs are the first to meet, because they
have nitrogen in a mulch when they start: the nitrogen of the initial surface residues is
printed as 0.00 (`SN0Di`) and the organic balance of the file (`OrgNBal`) is off by it (51.87,
32.00 and 4.80 kg/ha). `SoilNoPoBal` passes that value in an array that it only sets in the
seasons of a sequence after the first (`LITEi`). cropsimpy does the same; the overall balance,
which DSSAT takes from the balances of the two modules, is not affected.

In the files that were compared and not kept, 8 values of `N2O.OUT` differ, 3 in
`ksas8101_till_trt6` and 5 in `ufga8201_till_trt4`, of the kind described above for the runs
with the nitrogen balance: DSSAT rounds the water content of each layer to six decimals every
day, in single precision, and now and then a layer rounds to the other side. With the water
content of each layer set after each day's integration to the one that the instrumented
DSSAT-CSM printed (24 layer-days of 2340 in the first run, 8 of 1161 in the second), every
value of the eight daily files agrees. `iuaf9901_till_trt4` agrees in every value of every
file.

### Other runs, compared and not kept

Four more runs were made in the same way, to run tillage with other parts of the model. All
their daily files, their `Summary.OUT` and `SoilNBalSum.OUT` and the soil properties of every
day and layer were compared.

| Run | Tillage | Result |
| --- | ------- | ------ |
| `SIAZ9501.MZX` 1, maize, with 3000 kg/ha of residues on the surface | Soil evaporation by the Suleiman-Ritchie method (`MESEV = S`), urea, nine irrigations: a moldboard plow at 30 cm (`TI042`, three layers) on the first day with the urea, a double disk, a row cultivator the day before an irrigation, an applicator with the second urea and a ridge-till cultivator | Every value agrees |
| `IEBR8201.BAX` 3, barley, with 1600 kg/ha of residues on the surface | Fertilizer broadcast and not incorporated (the oxidized layer): a chisel plow after rain, a tine harrow, a deep furrow drill and a rod weeder on the days of the two applications | Every value agrees |
| `KSAS8101.WHX` 4, wheat, without the nitrogen balance (`NITRO = N`) | The mulch of 4550 kg/ha, a plow, a disk, a drill and a harrow | Every value of the five files agrees |
| `KSAS8101.WHX` 6, wheat, on a copy of the soil with conductivity in some layers only (1.2 cm/h to 15 cm, missing to 30 cm, 0.35 to 60 cm) and clay and silt that change with depth | A plow at 12 cm, whose layers do not match those of the soil, a plow of three layers at 30 cm and a roller harrow the same day | 4 values of `N2O.OUT` differ, of the kind above (none with DSSAT's water contents, 22 layer-days); the rest agrees, and so does the conductivity that `TillEvent` leaves unchanged where the layer below has none: the test has those values |

The 84 treatments of the wheat, barley and maize experiments that cropsimpy runs were also
run with tillage, twice: every treatment with half of the residues of the previous crop left on
the surface (`ICRIP` = 50) and one of two tillage levels, dated from the latest start of
simulation of the experiment (a moldboard plow the day after, a tandem disk and a roller packer
11 days later and a row cultivator after 40 days; or a subsoiler at 45 cm on the first day, a
roller harrow, a bedder, a sweep plow and a rotary hoe 9, 20, 33 and 60 days later). DSSAT-CSM
ran each experiment in one go (`dscsm048 MZCER048 A UFGA8201.MZX`) and the lines of its
`Summary.OUT` were compared: 9600 values of 168 runs, of which 12 differ, in three runs. Those
three were then run one at a time by the instrumented DSSAT-CSM and compared day by day:

- `RORO7401` treatment 2 with the second tillage level (grain yield 3576 against 3574.7 kg/ha)
  and treatment 3 with the first (`CO2EM` -29.1 against -29.16 kg/ha): with DSSAT's water
  contents (74 and 62 layer-days of 2740) every value of the daily files and of `Summary.OUT`
  agrees.
- `BRPI0202` treatment 2 with the second tillage level (grain yield 4373 against 4371.1 kg/ha):
  with DSSAT's water contents (22 layer-days of 1216), 106 values of `PlantGro.OUT`, 7 of
  `PlantN.OUT` and 30 of `ET.OUT` still differ, from day 200 of 2002 on.
  `ROOTWU` gives no potential uptake to a layer whose water content is not above its lower
  limit. The roots had taken the water of the fourth layer down to that limit, 0.181446, and
  the limit, which follows the organic matter of the layer, was going down by 0.00000002 a
  day. On day 199 DSSAT has 0.181446001 for both, the same single-precision number, and
  cropsimpy has a lower limit of 0.181445994: the layer has potential uptake one day earlier,
  and the water stress factors of that day differ. With that comparison made in single
  precision as well, every value agrees.

DSSAT-CSM stops with an error, and cropsimpy raises `ValueError`, when the tillage level of the
treatment has an operation dated before the start of the simulation, without a date, without
a depth or without a valid implement code, whatever the tillage option is, and when the
option is on and `TILOP048.SDA` does not have the implement. These were checked with
DSSAT-CSM, and so were `TILL = y` (tillage) and `TILL = A` (none).

## Water table, tile drains and the nitrogen switch

Reference runs of `tests/test_options_watertable.py`. No wheat, barley or maize experiment
distributed with DSSAT has a water table (`ICWD` of the initial conditions), tile drains (`FLDD`
of the field) or a nitrogen switch other than 1 (`NSWIT` of the simulation controls), so these
runs are variants of the experiments of `inputs/` with one or two values changed. DSSAT-CSM ran
each of them on its own, with the water and nitrogen balances:

```bash
dscsm048 MZCER048 C UFGA8201.MZX 1
dscsm048 CSCER048 C KSAS8101.WHX 3
```

The experiment file in each folder is the file that was run. Each folder keeps `Summary.OUT`
and the one to four output files that the option changes most; all the daily files were
compared when the runs were made (see below).

| Folder                         | Experiment, treatment | Changed with respect to `inputs/` | Files kept |
| ------------------------------ | --------------------- | --------------------------------- | ---------- |
| `ufga8201_wt120_trt1/`         | `UFGA8201.MZX` 1, maize | `ICWD` = 120 cm: a water table inside the profile of 180 cm, at the base of the seventh layer | `SoilWat.OUT`, `PlantGro.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT` |
| `ufga8201_wt250_trt1/`         | `UFGA8201.MZX` 1      | `ICWD` = 250 cm: below the profile | `SoilWat.OUT` |
| `ufga8201_wt_ir007_trt1/`      | `UFGA8201.MZX` 1      | Five irrigation operations `IR007` in irrigation level 1: the water table at 150 cm on day 70 of 1982, 60 cm on day 90, 140 cm on day 120, 999 (none) on day 145 and 100 cm on day 160 | `SoilWat.OUT`, `PlantGro.OUT` |
| `ufga8201_wt120_vg_trt1/`      | `UFGA8201.MZX` 1      | `ICWD` = 120 cm, and its own `SOIL.SOL`: profile `IBMZ910014` with a third tier of layer data, the Van Genuchten parameters (`ALFVG`, `MVG`, `NVG`, `WCRES`) | `SoilWat.OUT`, `SOIL.SOL` |
| `ksas8101_wt100_trt3/`         | `KSAS8101.WHX` 3, wheat | `ICWD` = 100 cm: inside the profile of 180 cm, in the sixth layer | `SoilWat.OUT`, `PlantGro.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT` |
| `ksas8101_wt250_trt3/`         | `KSAS8101.WHX` 3      | `ICWD` = 250 cm: below the profile | `SoilWat.OUT` |
| `iuaf9901_drains_trt4/`        | `IUAF9901.MZX` 4, maize | `FLDD` = 100 cm, `FLDS` = 20 (and `FLDT` = `DR002`, which DSSAT-CSM only echoes): tile drains in the ninth layer of the Iowa soil | `SoilWat.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT` |
| `iuaf9901_drains_irrig_trt4/`  | `IUAF9901.MZX` 4      | The same drains, and six irrigations of 80 mm (a new irrigation level, `MI` = 1 in the treatment, `IRRIG = R`) | `SoilWat.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT` |
| `iuaf9901_drains_wt90_trt4/`   | `IUAF9901.MZX` 4      | `FLDD` = 60 cm and `ICWD` = 90 cm: drains above a water table | `SoilWat.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT` |
| `swsw7501_drains_wt40_trt14/`  | `SWSW7501.WHX` 14, wheat | `FLDD` = 100 cm, `ICWD` = 40 cm, and its own `SOIL.SOL`: profile `IBWH980019` with `SSAT` 0.55 instead of 0.44 in every layer and `SLDR` 0.20 instead of 0.50 | `SoilWat.OUT`, `SoilNi.OUT`, `SoilNBalSum.OUT`, `SOIL.SOL` |
| `ksas8101_nswit5_trt3/`        | `KSAS8101.WHX` 3      | `NSWIT` = 5: no nitrification | `SoilNi.OUT`, `N2O.OUT`, `SoilNBalSum.OUT` |
| `ksas8101_nswit6_trt3/`        | `KSAS8101.WHX` 3      | `NSWIT` = 6: no denitrification | `SoilNi.OUT`, `N2O.OUT`, `SoilNBalSum.OUT` |
| `iebr8201_nswit8_trt3/`        | `IEBR8201.BAX` 3, barley | `NSWIT` = 8: no loss of ammonia from the oxidized layer | `SoilNi.OUT`, `SoilNBalSum.OUT` |

A soil file in the folder of a run is found by DSSAT-CSM before those of its `Soil` folder if
it is called `SOIL.SOL` (or after the first two characters of the profile).

### What the options do, in these runs

| Run | Without the option | With it |
| --- | ------------------ | ------- |
| `ufga8201_wt120_trt1` | 2293 kg/ha of grain, 358 mm drained | 6943 kg/ha; 7741 mm of lateral inflow (`LATFC`) keep the water table, 7472 mm drain |
| `ufga8201_wt250_trt1`, `ksas8101_wt250_trt3` | | The same `Summary.OUT`; `SoilWat.OUT` shows the managed depth (`DTWTM` 250 instead of 1000) |
| `ufga8201_wt_ir007_trt1` | 2293 kg/ha | 6547 kg/ha. The water table moves half of the way to its new depth every day (`DTWT`) |
| `ufga8201_wt120_vg_trt1` | 6943 kg/ha with the fitted parameters | 7713 kg/ha with those of the soil file, which reach the model with two decimals |
| `ksas8101_wt100_trt3` | 4848 kg/ha, 135 kg N/ha leached | 1987 kg/ha, 319 kg N/ha leached |
| `iuaf9901_drains_trt4` | 81 mm drained | 69 mm drained and 12.8 mm through the drains (`TDFC`), with 4.45 kg N/ha (`TDNC`); they flow on 7 days |
| `iuaf9901_drains_irrig_trt4` | 9626 kg/ha with the irrigations and no drains, 68.8 kg N/ha leached | 7672 kg/ha; 99.7 mm and 92.6 kg N/ha through the drains, 24.5 kg N/ha leached |
| `iuaf9901_drains_wt90_trt4` | | 1653 mm and 184 kg N/ha through the drains; 1337 kg/ha. On 94 days the saturated zone above the drains spans more than one layer |
| `swsw7501_drains_wt40_trt14` | | 3666 mm and 98 kg N/ha through the drains. Every day the drains can take less than the water above the drained upper limit (`ETDR` x head), and on one the layers next to them stay saturated |
| `ksas8101_nswit5_trt3` | 195.5 kg N/ha nitrified (`NITC`) | 0; 4673 kg/ha instead of 4848 |
| `ksas8101_nswit6_trt3` | 3.84 kg N/ha denitrified (`NDNC`) | 0 |
| `iebr8201_nswit8_trt3` | 1.22 kg N/ha lost as ammonia (`AMLC`) | 0 |

### What is compared

Every day and every column of the files kept, at the precision DSSAT printed: `SoilWat.OUT`
(27 columns for 9 layers; they include the lateral flow `LATFC`, the depth of the water table
`DTWT`, its managed depth `DTWTM` and the flow through the drains `TDFD` and `TDFC`),
`PlantGro.OUT`, `SoilNi.OUT` (with the N lost to the drains, `TDNC`), `N2O.OUT`, the 26 values
of `SoilNBalSum.OUT` (its `TDFC` column is the N lost to the drains) and the values of
`Summary.OUT` that the nitrogen tests compare (64 for maize, 53 for wheat and barley).

The irrigation module reads the `IR007` operations of `ufga8201_wt_ir007_trt1` and hands their
depths to the water balance on their dates, as `IRRIG` does in DSSAT-CSM.

When the runs were made, the eight daily files (`PlantGro.OUT`, `PlantN.OUT`, `SoilNi.OUT`,
`N2O.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilTemp.OUT`, `Mulch.OUT`) and `Summary.OUT` of each of
them were compared, and those of 44 more runs that are not kept:

- Water table: `UFGA8201.MZX` with `ICWD` 0, 3, 5 (treatment 3), 40 (treatment 4), 133.3
  (treatment 2), 179.5, 180 and 999.9 cm; `KSAS8101.WHX` 1 with 74.96 cm, and 6 with four
  `IR007` operations (90, 160, 0 and 45.5 cm); `IEBR8201.BAX` 3 with 60 cm; `MTBO7701.BAX` 5
  with 80 cm; `SIAZ9501.MZX` 1 with 100 cm (Suleiman-Ritchie soil evaporation); `IUAF9901.MZX`
  4 with 90 cm and 1 with 60 cm; the soil file with one Van Genuchten parameter missing in one
  layer (all are fitted then).
- Tile drains: `IUAF9901.MZX` 4 with `FLDD` 3 (the top layer: DSSAT-CSM finds no drains), 17.6,
  60, 91, 152 and 200 cm (below the profile: none either), 60 cm with the six irrigations,
  100 cm in a soil with a slowly permeable subsoil, and with a water table (`ICWD`/`FLDD`
  70/100, 100/100, 120/100, 130/80, 140/120); `SWSW7501.WHX` 14 with 60 and 100 cm, with a
  water table (100/70, 50/80, and 70/100 in treatment 7), and 60/100 in the modified soil.
- Nitrogen switch: `KSAS8101.WHX` 3 with `NSWIT` 0, 2, 3, 4 and 9, which give the results of 1
  (no routine of DSSAT-CSM looks for those values; 9 is meant to switch off the leaching);
  `UFGA8201.MZX` 2 with 5 and 6; `SIAZ9501.MZX` 1 and `KSAS8101.WHX` 3 with urea, with 8.

`Summary.OUT` agrees in every one of the 57 runs. 31 of them agree in every value of the eight
daily files, and 8 more have only the differences of their run without the option (the 34
values of `N2O.OUT` of `ksas8101_trt3` with a water table below the profile or `NSWIT` 0, 2, 3,
4 or 9; the 14 of `iuaf9901_trt4` with drains that DSSAT-CSM does not find).

### Historical comparison notes

In the files kept, 4 values of `N2O.OUT` of `ksas8101_nswit5_trt3` do not agree (denitrification
of one layer on one day, and the N2O and N2 of three days: for example 3.7 against 3.649 g
N/ha). They have the cause of the differences of the other nitrogen runs, described in the
README: DSSAT rounds the water content of each layer to six decimals every day, in single
precision, and now and then a layer rounds to the other side. With the water content of each
layer set, after each day's integration, to the one printed by a DSSAT-CSM built with a `WRITE`
statement in `WATBAL.for` (19 layer-days of 2349), every value agrees.

The same check was made for the 17 other runs that have differences of their own, in files
that are not kept (1 to 4 values each, most of them in `N2O.OUT`, but for two runs with 24 and
48): with DSSAT's water contents (5 to 67 layer-days) all their values agree, but for the root
length density of one layer on two days in one run (`ICWD`/`FLDD` 140/120), which is the
truncation described for `brpi0202_water_trt1`. One of the 17 is `iuaf9901_drains_irrig_trt4`,
with one value of `N2O.OUT` (also there without the drains). The run with most differences, 20
of `SoilNi.OUT` and 28 of `N2O.OUT` in its last nine days, has drains at 100 cm under a water
table at 70 cm: every other day the drains leave the layers at their drained upper limit, give
or take one millionth, and above that limit the nitrification is halved and the
denitrification starts.

DSSAT's organic N balance of `iuaf9901_drains_irrig_trt4` (`OrgNBal` of `SoilNBalSum.OUT`) is
-0.01 kg/ha, and cropsimpy's is zero: every term of the balance agrees, so the residue is the
rounding of DSSAT's single-precision sums of 18 000 kg N/ha.

### Single precision

A water table gives a layer the same water content day after day: saturation below it, and
above it the water content of the capillary fringe, which depends on the soil and on the depth
of the water table only. Computed in double precision, a value that lies at a rounding boundary
of the six decimals would be rounded to the other side than in DSSAT every day. So the
capillary fringe (`CapFringe`), the rest of `WaterTable` and, for the layers that the water
table or the drains change on the day, the integration of `WATBAL` are rounded to single
precision operation by operation, as the Fortran computes them. With the integration in single
precision the layer-days whose water content has to be set to DSSAT's go from 17 to 38 to 5 to
20, of 1170 to 2349, in seven runs with a water table. Nothing changes in a run without a water
table or drains.

The test also compares, with values printed by a DSSAT-CSM built with `WRITE` statements in
`SOILDYN.for` and `WaterTable.f90`:

- The Van Genuchten parameters that `RETC_VG` fits to the nine layers of the soil of `UFGA8201`
  (alpha, m, n), their residual water content and bubbling pressure: the same single-precision
  numbers.
- The water content of the capillary fringe of every layer, for water tables at 120, 133.3 and
  40 cm in that soil and at 60 cm in the soil of `IUAF9901`: the same single-precision numbers.

## Management and environment options (`tests/test_options_management.py`)

The automatic management, the options of the irrigations, the fertilizers and the residues,
the harvest options, environmental modifications, the CO2 options, ozone, soil analyses,
chemical applications and fallow. Few of them are used by the wheat, barley and maize
experiments distributed with DSSAT, so most of these reference runs are variants of the
experiments of `inputs/`, with one change or a few. DSSAT-CSM ran each of them on its own:

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 MZCER048 C UFGA8201.MZX 1
```

The experiment file in each folder is the file that was run. Besides the changes in the table,
the output option `OPOUT` of the variants of `KSAS8101.WHX` is `Y` (`N` in the original), so
that DSSAT-CSM writes `MgmtOps.OUT`; it changes nothing else. Variants of `KSAS8101.WHX` use
treatment 3 (rainfed, 180 kg N/ha in two applications) unless the name ends in `trt6`
(irrigated); those of `UFGA8201.MZX` treatment 1 (rainfed, 116 kg N/ha) or 4 (irrigated, 401
kg N/ha).

| Folder | Option | Changed with respect to `inputs/` |
| ------ | ------ | --------------------------------- |
| `ksas8101_ferti_a_trt3` | `FERTI = A` | Automatic fertilization. DSSAT-CSM v4.8.6.4 has it commented out in `Fert_Place`: nothing is applied. `F` gave the same run |
| `ksas8101_ferti_d_trt3` | `FERTI = D` | The two applications given as days 0 and 132 after planting: the results of the original |
| `ksas8101_fert_types_trt3` | Materials | 13 applications of 13 materials: ammonium sulfate, DAP (N and P), anhydrous ammonia injected, UAN on the surface, superphosphate (P only), potassium chloride (K only), potassium nitrate, the blend `FE027` (`var`), calcium nitrate, urea ammonium sulfate banded on the surface, calcium cyanamide (`-99` inhibitor), ureaform (`-99` release) and ammonium nitrate sulfate |
| `ksas8101_fert_methods_trt3` | Methods | 19 applications with the methods `AP001` to `AP021`: broadcast, banded, in the irrigation water (`AP005`), foliar (`AP006`, counted and not added to the soil), deep placement, on the seed, `AP010` (not active), the ten methods of flooded soils with their mixing efficiencies, urea super granules, and `AP021`, which is not valid and is taken as `AP001` |
| `ksas8101_fert_sr_trt3` | Slow release | Five slow-release applications (`FE201` linear, `FE206` step, `FE903`, `FE904`, `FE909` sigmoid), the most that DSSAT-CSM follows, and ammonium nitrate between them: the released N goes to the layers of the last application of any fertilizer |
| `ksas8101_fert_inhib_trt3` | Inhibitors | Urease and nitrification inhibitors (`FE202`, `FE203`, `FE204`, `FE205`, `FE906`, `FE908`) at several depths: only the last of each kind acts |
| `ksas8101_resid_r_trt3` | `RESID = R` | A residue level (`MR` = 1) with five applications of five materials, incorporated or not, with and without N: wheat straw, barnyard manure (default N), generic residue, green manure on the surface, hairy vetch |
| `ksas8101_resid_d_trt3` | `RESID = D` | The same on days after planting |
| `ksas8101_resid_a_trt3` | `RESID = A` | The same, all applied one day after planting (`RTIME` of the automatic management) |
| `ksas8101_irrig_a_trt3`, `_f_`, `_e_`, `_t_` | `IRRIG = A, F, E, T` | Automatic irrigation by the soil water (refill, or a fixed amount) and by the evapotranspiration (a part of it, or a fixed amount); methods `IR001`, `IR004` and `IR005`; efficiencies below 1 |
| `ksas8101_irrig_p_trt6`, `_w_` | `IRRIG = P, W` | As reported, then automatic from the day after the last reported irrigation (threshold 85 %) |
| `ksas8101_irrig_d_trt6` | `IRRIG = D` | The three irrigations given as days after planting |
| `ufga8201_irrig_gs_trt1` | `IRRIG = A` | Three lines of automatic irrigation, from growth stages 0, 3 and 5, each with its own depth, thresholds, efficiency, water available (`AVWAT`) and frequency (`IFREQ`) |
| `ufga8201_irrig_avwat_trt1` | `IRRIG = F` | A limit of water for the season (150 mm, one value) and two lines with frequencies |
| `ufga8201_plant_a_trt1` | `PLANT = A` | A planting window from day 60 to 80 |
| `ufga8201_plant_f_trt1` | `PLANT = F` | A window whose soil water limits are never met: planted on its last day |
| `ufga8201_plant_a_fail_trt1` | `PLANT = A` | The same with `A`: not planted, the season ends when the window closes (`MDAT` and `HDAT` that day, and one line of `PlantGro.OUT`) |
| `ufga8201_potential_plant_a` | `PLANT = A` | Without the water and nitrogen balances: the planting date follows the soil temperature alone (`PSTMN` 22) |
| `ksas8101_plant_a_trt3`, `_fail_` | `PLANT = A` | Wheat: planted in the window, and a window in which it is not |
| `ksas8101_potential_plant_f` | `PLANT = F` | Wheat without the water and nitrogen balances, forced planting: the soil temperature (`PSTMN` 15) delays the planting |
| `ufga8201_harvs_a_trt1`, `_a_late_` | `HARVS = A` | Automatic harvest from 5 days after maturity with 80 % of the product and 20 % of the by-product, and conditions that are never met (harvest the day after `HLAST`) |
| `ufga8201_harvs_d_trt1`, `_g_`, `_x_` | `HARVS = D, G, X` | A harvest level (`MH` = 1): 110 days after planting, at growth stage 4, and the mowing option `X` on a date |
| `ksas8101_harvs_a_trt3`, `_d_`, `_g_`, `_r_` | `HARVS = A, D, G, R` | The same for wheat. CSCER harvests the crop itself on the reported date and on the day the automatic harvest finds its conditions; on a day after planting and at a growth stage the management module ends the season |
| `ksas8101_till_drip_trt6` | `IR005` | The tilled run `ksas8101_till_trt6` with two of its irrigations by drip, which does not settle the tilled soil |
| `ksas8101_till_deep_trt6` | Tillage | The tilled run on a copy of the soil cut to 30 cm (`SOIL.SOL` of the folder), with a subsoiler and a V-ripper deeper than the soil |
| `ksas8101_potential_till_trt6` | Tillage | The tilled run without the water and nitrogen balances (`WATER = N`, `NITRO = N`) |
| `ebpl8501_trt2` | `RESID = R` | `EBPL8501.MZX` 2 as distributed: maize after 5590 kg/ha of mucuna tops, on a soil that adsorbs nitrate in its subsoil (`SADC`) |
| `ebpl8501_root_pests_trt2` | `DISES = Y` | `ebpl8501_trt2` with `DIOUT = Y` and a pest that takes 2 % of the roots a day from 85030 to 85090 (`PRTD`, the `EBPL8501.MZT` of the folder). The mucuna is tilled in and the rain settles the tilled layers from day to day: `ROOTDM` shares the root length that the pest takes among the layers with their thickness of the day before (its RATE phase) and takes it from each one with that of the day (INTEGR). The folder keeps `Pest.OUT`, `PlantGro.OUT`, `SoilNi.OUT`, `N2O.OUT` and `Summary.OUT` |
| `ebpl8501_fallow_g_trt4` | Fallow | `EBPL8501.MZX` 4 (crop `FA`) with `MESOM = G` instead of `P`: the fallow plots of the experiment with the CERES organic matter module |
| `gagr0201_trt2` | `ME` | `GAGR0201.MZX` 2 as distributed: day length, radiation, temperatures and CO2 replaced (`R`) and the rest unchanged (`A 0`), automatic irrigation, harvest on a date |
| `ufga8201_emsc_env_trt4` | `ME` | `ufga8201_emsc_evapo_f_trt4` (measured dew point and wind, FAO-56) with four records of environmental modifications: every variable added to, subtracted from, multiplied and replaced; a CO2 multiplier of 1.5 that the input module truncates to 1 |
| `ksas8101_co2_w_trt3` | `CO2 = W` | The weather file with a station CO2 of 450 vpm (`KSCW8101.WTH`, `KSCW8201.WTH` in the folder, station `KSCW`) |
| `ksas8101_co2_wd_trt3` | `CO2 = W` | A daily CO2 column (`DCO2`) with a missing value every seventh day, which keeps the value of the day before (`KSCD`) |
| `ksas8101_co2_d_trt3` | `CO2 = D` | The default concentration, 380 vpm |
| `ufga8201_ozone_trt4` | `DISES = O` | A weather file with an ozone column (`UFOZ8201.WTH`: `OZON7` = 2.6 `TMAX` - 10, rounded) and an ecotype file whose ecotype `IB0001` is sensitive to ozone (`FOZ1` 0.30, `SFOZ1` 0.20) |
| `ksas8101_sa_trt3` | `SA` | A soil analysis of the top 50 cm: bulk density, organic carbon, total N, pH in water and in buffer, P and stable C |
| `ufga8201_sa_trt4` | `SA` | A soil analysis of organic carbon and N to 45 cm, with the bulk density of the top layer missing (the column is then not used) |
| `ufga8201_chem_trt4` | `CHEM = Y` | Two chemical applications: DSSAT-CSM only reads them. The run is that of `ufga8201_trt4` |
| `ksas8101_potential_opout` | `OPOUT = Y` | Treatment 1 without the water and nitrogen balances (`WATER = N`, `NITRO = N`): `MgmtEvent.OUT` with the fertilizer applications and no amount of N |
| `ufga8201_potential_opout` | `OPOUT = Y` | Maize without the water and nitrogen balances: the irrigations and the fertilizer are written without amounts |
| `ufga8201_potential_noops` | `OPOUT = Y` | The same with `IRRIG = N`, `FERTI = N` and `TILL = N`: no option of the daily report of the operations is on, and every event is written with the date its variables start with |
| `ufga8201_wx_gap_before_trt1` | Weather | `UFGA8201.WTH` without the day before the start (day 55 of 1982) |
| `ufga8201_wx_bad_before_trt1` | Weather | The day before the start with its maximum temperature below its minimum |
| `ufga8201_wx_late_start_trt1` | Weather | The weather file starts the day after the start of the simulation |
| `ufga8201_wx_gap_mid_trt1` | Weather | Day 100 of 1982 missing |
| `ufga8201_wx_bad_last_trt1` | Weather | The day before the start missing and the last day of the file (day 365) with its maximum temperature below its minimum |

Each folder keeps the experiment file, `Summary.OUT` and the daily files that show the option:
`SoilNi.OUT` for the fertilizers, `Mulch.OUT` for the residues, `SoilWat.OUT` for the
irrigations, `PlantGro.OUT` (and `PlantN.OUT`) for planting and harvest, `Weather.OUT` for the
weather, `MgmtOps.OUT` (the daily file of the management operations: irrigations, tillage,
fertilizer and residue applications), `SoilNBalSum.OUT` where the N balance is of interest, and
`DSSAT48.INP` for the soil analyses (the soil as the input module passes it on). The test
compares every day and every column of the daily files, and checks that cropsimpy produces
every column; it compares the 83 values of `Summary.OUT` and the 26 of `SoilNBalSum.OUT`, and
the report of the management events (`MgmtEvent.OUT`, see below).

When the runs were made, all the daily files of each of them (`PlantGro.OUT`, `PlantN.OUT`,
`SoilNi.OUT`, `N2O.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilTemp.OUT`, `Mulch.OUT`, `Weather.OUT`,
`MgmtOps.OUT`) were compared. 18 of the 48 runs agree in every value of every file. The others
differ in values of `N2O.OUT` (1 to 46 a run) and, in three runs, of `ET.OUT` and `SoilNi.OUT`:
the differences of the kind described for the runs with the nitrogen balance, where DSSAT
rounds the water content of a layer to the other side. For every one of those runs the check
was made with the water content of each layer set, after each day's integration, to the one
printed by the instrumented DSSAT-CSM (5 to 35 layer-days): every value of every file agrees.

### Historical comparison notes

Two values of the files kept do not agree, and the test lists them:

- `ksas8101_resid_r_trt3`, the ammonium of the ninth layer on day 329 of 1981 (`NH9D` of
  `SoilNi.OUT`): 0.01 in DSSAT, 0.0150 in cropsimpy, a print tie.
- `ufga8201_emsc_env_trt4`, the soil evaporation of day 72 of 2018 (`ESAA` of `ET.OUT`):
  0.140 against 0.13945 mm, the water left in the top layer.

Both disappear with DSSAT's water contents.

### What the runs show of DSSAT-CSM

- **The automatic fertilization** (`FERTI = A` or `F`) is commented out in `Fert_Place` of
  v4.8.6.4: no N is applied, and `NI#M` and `NICM` are 0.
- **Harvest options of wheat and barley.** CSCER harvests itself on the reported date (`R`),
  at the end of the automatic window (`A`) and at maturity (`M`), and then sets the end of the
  season, which the management module shares: `AUTHAR` returns without setting the status of
  the crop, which `Summary.OUT` prints as -99 (`ksas8101_harvs_r_trt3`). In the runs with a
  harvest on a day after planting (`D`) and at a growth stage (`G`) CSCER does not harvest; the
  management module ends the season, and `CER_Output` is called once more at the end: `PlantGro.OUT` and `PlantN.OUT` have
  the last day twice. The percentages harvested are those of the harvest level until CSCER
  harvests, and those of the management module (`HARVFRAC`) when it does. `OPSUM` prints the
  by-product harvested (`BWAH`) times 10, as if CSCER gave it in g/m2.
- **A crop that is not planted** (`ufga8201_plant_a_fail_trt1`): the planting date becomes -99
  on the last day of the window and the maturity date that day. CERES-Maize writes its outputs
  from the day that is not before the planting date: `PlantGro.OUT` gets one line, with zeros,
  and `PlantN.OUT` none. The harvest at maturity sets the status 1. CSCER never planted sends
  nothing to `Summary.OUT` (`ksas8101_plant_a_fail_trt3`): the defaults of `OPSUM`.
- **The overall N balance of an early harvest.** `SoilNoPoBal` takes the N that the crop
  senesced on the last day out of its additions, though the soil has it: `SNBAL` of
  `SoilNBalSum.OUT` is that N (0.07 kg/ha in `ufga8201_harvs_d_trt1`, 0.06 in `_x_`).
- **Without a water balance** the soil organic matter module runs: its switch of the water
  balance is a local variable that its `RUNINIT` never sets. `Summary.OUT` has the organic
  carbon of the soil (`OCTAM`, `OCAM`) and the residues (`RECM`), and tillage mixes the
  organic matter (`ksas8101_potential_till_trt6`: `OCAM` 81153 instead of 79348 kg/ha). The
  soil temperature is computed too, and the automatic planting follows it.
- **Tillage deeper than the soil** (`ksas8101_till_deep_trt6`). `SoilMixing` sets the number of
  tilled layers only when the depth lies within the profile; deeper, it uses the number of its
  previous call (any module's, `SAVE`), zero before the first, and gives the mixed amount of the
  whole profile back to those layers over the tillage depth: part of it is lost. The first
  subsoiler of the run mixes nothing.
- **Environmental modifications.** The input module writes each amount in four characters,
  with one decimal, two for a multiplier of day length, radiation or rain below 10, and none
  for temperatures replaced with -10 or less; the CO2 as an integer (a multiplier of 1.5
  becomes 1). An amount that does not fit stops DSSAT-CSM (`WTHMOD`, error 5010); cropsimpy
  raises `ValueError`.
- **CO2 from the weather file** (`W`): the station's concentration for the season, or that of
  each day; a day without it keeps the day before's.
- **The chemical applications** are read and checked, and change nothing.
- **Weather.OUT** has four columns that only some crop models fill: `VPDF` and `VPD` (0 for
  CERES), `OZON7` (-99 without ozone in the weather file) and `WDATE` (the date).

### The report of the management events (`MgmtEvent.OUT`)

DSSAT-CSM writes `MgmtEvent.OUT` when the output option `OPOUT` is `Y`: one line for the start
of the season, the planting, each growth stage of CERES-Maize, each irrigation, fertilizer and
residue application and tillage operation, and the end of the season with the share of the
product and the by-product harvested. Its events are in `SimulationResult.management_events`;
`format_event` writes them as DSSAT does.

47 of the 48 runs of the table above keep the `MgmtEvent.OUT` that DSSAT-CSM wrote in the same
run (all but `gagr0201_trt2`, whose experiment file, as distributed, has `OPOUT = N`; the
experiment files of the other variants were run with `OPOUT = Y`, which changes nothing
else). The test compares every event: its date, crop, stage and operation as text, and its
numbers (run, day of the year, days after start and after planting, stage, amounts) at the
precision DSSAT printed; for `ufga8201_irrig_gs_trt1` it also checks that `format_event`
writes every line of the file as it is. The runs of the flooded fields keep it too.

What the runs show of `OpMgmt`:

- The events of a day are written in the `OUTPUT` phase with the date of the day, which
  `OpMgmt` keeps in variables of its own. They are set only when one of the options of the
  daily report of the operations is on (irrigation, fertilizer, residues or tillage, and the
  water or nitrogen balance that they need): with none (`ufga8201_potential_noops`) every
  event has the date the variables start with, `JAN  0,    0`, and day 0.
- The growth stages come from `OPVIEW`, which stores one stage a day, the last of the day:
  two stages of CERES-Maize on one day are one line. CSCER has no such call: the wheat and
  barley runs have no stage lines.
- `Fert_Place` runs without the nitrogen balance too: the fertilizer applications are written,
  without their amount of N.
- The by-product harvested of the end of the season is that of `SumDat`, in kg/ha, before
  `OPSUM` turns a missing value into -99.

### Weather files with missing or wrong records (`ufga8201_wx_*`)

`IPWTH` reads the weather file of the start of the simulation in batches of up to 10000
records, and gives the season the weather of the day before the start, or of the start itself
when it is the first record. When that day is missing it takes the last record of the batch,
the last day of the file (`ufga8201_wx_gap_before_trt1`: day 365 of 1982, 2.0 MJ/m2, 16.7 and
12.8 degrees); when the record fails the checks of `DailyWeatherCheck`, the next one
(`ufga8201_wx_bad_before_trt1`: the start date). A record that is missing or fails the checks
during the season ends it on that day, as a weather error does: the end of the season is set
to the day, the weather module returns without changing the weather, and the modules run that
day with yesterday's (`ufga8201_wx_gap_mid_trt1`: the season ends on day 100, 45 days after
the start, at the stage the crop has). When the start date itself is missing
(`ufga8201_wx_late_start_trt1`) the season lasts one day; when the record that would start it
fails too (`ufga8201_wx_bad_last_trt1`) the season ends before its first day: the day loop
does not run, the daily files have only the records of the initial conditions, and
`MgmtEvent.OUT` writes the end of the season without a date (no `OUTPUT` phase set it).
When a season ends on its first day, `OPWEATH`, `OPSPAM` and `OpStemp` write that day again at
the end of the season, `OPSPAM` with its averages set to zero.

Each folder keeps the modified `UFGA8201.WTH`, the experiment file (unchanged),
`Summary.OUT`, `MgmtEvent.OUT` and the daily files of the modules the weather reaches. Every
value agrees.

#### The reports of a season that the weather ends (`ufga8201_weather_ends/`, `tests/test_weather_ends_reports.py`)

`WEATHR` gives `IPWTH` a copy of the control variable (`CONTROL2 = CONTROL`, at the start of a
season and on each of its days; `WGEN` gets the copy at the start of a season and the variable
itself on its days, and `WTHMOD` always the variable itself). `WeatherError` sets the error
code and the crop status (200) in the variable it got, stores it (`PUT`) and warns; the main
program stores its own again before the next phase (`CSM`). So a missing record ends the
season with no error code where the reports of its end look for one: `OPSUM` writes the
simulated values of `Evaluate.OUT` (for a run with an error code it writes -99 for each),
`OPVIEW` the table of the main variables of `OVERVIEW.OUT` and the yield (not "SIMULATION
ABORTED, ERROR CODE"), `OPSTRESS` its tables, and `LAND` notes "Normal end of run" in
`INFO.OUT`. `WARNING` reads the stored variable: with `VBOSE = 0` it writes nothing for a run
until a warning comes while an error code is stored, which is the one of `WeatherError`.

Treatment 1 of UFGA8201 with every report (the experiment file of `ufga8201_trt1_reports/`),
the FileA of `inputs/` beside it and the weather file of 1982 in the folder of the run, cut:

| Folder         | Weather file              | What DSSAT-CSM does |
| -------------- | ------------------------- | ------------------- |
| `rate/`        | Ends on 9 June (day 160)  | The season ends on day 161, 28 days after silking: anthesis 76 days after planting, no maturity, 1064 kg/ha of grain and 5233 kg/ha of biomass in `Evaluate.OUT` and in the table of `OVERVIEW.OUT`, whose last stage is the harvest |
| `rate_vbose0/` | The same, with `VBOSE = 0` | `Evaluate.OUT`, `EnvSum.OUT` and `Summary.OUT` as above; `WARNING.OUT` has only the warning of the weather error, and there is no `INFO.OUT` |
| `seasinit/`    | Begins on 1 March (day 60); the simulation starts on day 56 | The season lasts its first day: every simulated value of `Evaluate.OUT` is 0 or, for the dates, -99, and the table of `OVERVIEW.OUT` is written |

```bash
dscsm048 C UFGA8201.MZX 1
```

Each folder keeps the experiment file, the weather file, `Evaluate.OUT`, `EnvSum.OUT`,
`Summary.OUT`, `WARNING.OUT` and, but with `VBOSE = 0`, `OVERVIEW.OUT` and `INFO.OUT`. Every
line of the three reports is compared as text (but the one with the date of the run), every
warning and note (the paths of the files they name cut to their names), and ten values of
`Summary.OUT`. The same run with the whole weather file gives the `OVERVIEW.OUT`,
`Evaluate.OUT` and `EnvSum.OUT` of `ufga8201_trt1_reports/`, byte for byte.

Before this was ported the error code went to the control variable of the run: the three
folders gave -99 for every simulated value of `Evaluate.OUT`, no table in `OVERVIEW.OUT` and
"Simulation ended with error code 10". The maize experiments distributed with DSSAT never
show it, as all their seasons mature; with a cultivar that never matures (`P5` = 9999 in every
row of `MZCER048.CUL`) 16 of their 76 treatments end with the weather file (BRPI0202 1 to 8,
IBWA8301 1 to 6, FLSC8101 1 and 2): 272 values of `Evaluate.OUT` and 2001 lines of
`OVERVIEW.OUT` differed, none now (6,758,818 values compared).

### A plastic mulch (`*_pmulch_*`)

A field may have a plastic mulch: the third line of `*FIELDS` (header `PMALB  PMWD`) gives its
albedo and its width in cm. `SETPM` (`SOILDYN.for`) takes the fraction of the surface that it
covers as the width over the row spacing (all of it when the width reaches the row spacing,
and then the soil takes the albedo of the plastic), and three routines see that fraction: all
the rain that falls on the plastic runs off (`RNOFF`), and neither method of soil evaporation
takes water from under it (`SOILEV` scales the evaporation, `ESR_SoilEvap` the change of water
content of each layer). No experiment of DSSAT has a plastic mulch: the runs are variants
written with `Experiment.to_filex` from the files of `inputs/`, with the field line and, where
the name says so, another option changed:

| Folder                              | Experiment, treatment | Plastic mulch                 | Also changed       |
| ----------------------------------- | --------------------- | ----------------------------- | ------------------ |
| `ufga8201_pmulch_part_trt4/`        | `UFGA8201.MZX` 4      | albedo 0.6, 40 cm of 61 cm    |                    |
| `ufga8201_pmulch_mesev_s_trt4/`     | `UFGA8201.MZX` 4      | albedo 0.6, 40 cm of 61 cm    | `MESEV = S`        |
| `ksas8101_pmulch_part_trt3/`        | `KSAS8101.WHX` 3      | albedo 0.5, 10 cm of 16 cm    |                    |
| `ksas8101_pmulch_full_irrig_a_trt3/`| `KSAS8101.WHX` 3      | albedo 0.3, 200 cm: all of it | `IRRIG = A`        |

Each folder keeps the experiment file, `PlantGro.OUT`, `SoilWat.OUT` (the runoff), `ET.OUT`
(the evaporation), `Summary.OUT` and, for the full cover, `SoilTemp.OUT` (the albedo). One value
does not agree: the temperature of the deepest layer of `ksas8101_pmulch_full_irrig_a_trt3` on
day 25 of 1982, printed 8.1 by DSSAT and 8.1508 in cropsimpy, a print tie. The other files of
these runs were compared and not kept: they agree but for values of the kinds described
elsewhere (the daily change of the carbon of the humus in `GHG.OUT`, a few small values of
`N2O.OUT`, the ammonium of a layer at 0.01 kg/ha).

Two more runs with the whole surface covered, `UFGA8201.MZX` treatment 4 with its reported
irrigations and with automatic irrigation, were compared and not kept: all the rain runs off,
and the soil dries to near its lower limit. In the first, from day 107 of 1982 the
transpiration of the crop is 1.219 mm in cropsimpy against 1.222 in DSSAT, and the crop
differs a little from then on; in the second the root length density of the fourth layer
differs by 0.006 cm/cm3 on three days near the end. Both have the cause described for
`brpi0202_water_trt1`: CERES-Maize truncates the root length density of each layer to three
decimals every day, and a density within a few hundred-millionths of a thousandth is truncated
to the other side than in DSSAT. On day 107 the transpiration is what the roots can take up
from a soil that dry, mostly from the fifth layer, whose density cropsimpy has at 0.240 cm/cm3
(DSSAT prints 0.24): 0.001 cm/cm3 more there is 0.4 % more uptake from it, the 0.003 mm of the
difference. That was worked out from cropsimpy's uptake of each layer, not confirmed with an
instrumented build of DSSAT-CSM.

## Flooded fields and methane (`tests/test_options_flood.py`)

The flooded-field experiments distributed with DSSAT are rice, which this older test did not
simulate yet. These reference runs are variants of the wheat, barley and maize experiments of
`inputs/` with bunds (`IR009`), puddling (`IR010`), percolation rates (`IR008`), floods to a
depth (`IR006`) and constant flood depths (`IR011`) added to an irrigation level, fertilizer
applied into the flood water, and the options that change the flood. DSSAT-CSM ran each of
them on its own, as in the other option runs; the experiment files have `VBOSE = D`, so that
DSSAT writes `Methane.OUT`, and `OPOUT = Y`. The wheat variants change treatment 3 of
`KSAS8101.WHX` (irrigation level 2, fertilizer level 4, both new), the barley one treatment 3 of
`IEBR8201.BAX` (a new irrigation section), the maize ones treatment 1 or 4 of `UFGA8201.MZX`
(irrigation level 4, fertilizer level 3).

| Folder | What the variant has |
| ------ | -------------------- |
| `ufga8201_flood_trt1` | Puddled, bunds of 100 mm, percolation 2 mm/d, a constant flood of 30 mm from the start, ended on day 110, a flood of 40 mm on day 140; ammonium nitrate and urea broadcast on the surface or incorporated. The maize does not survive: the season ends on day 81 with a crop failure (`CRST` 33) |
| `ufga8201_bund_trt4` | Bunds of 60 mm, not puddled, two floods of 50 mm and the 16 irrigations of the treatment, which in a field with bunds the flood irrigation routine applies; fertilizer broadcast and into the flood water with five methods of flooded soils (`AP011`, `AP012`, `AP015` to `AP017`) |
| `ufga8201_bund_auto_trt4` | The same with automatic irrigation (`IRRIG = A`): the irrigation options are not used in a field with bunds, and the run is that of `ufga8201_bund_trt4` |
| `ufga8201_bund_water_trt4` | The same without the nitrogen balance |
| `ufga8201_flood_none_trt1` | The operations of `ufga8201_flood_trt1` with `IRRIG = N`: the irrigation module applies nothing and the bunds stay at 0 mm, but the field is puddled; the rain that the puddled soil does not take goes over the bunds |
| `ksas8101_flood_trt3` | Bunds of 100 mm and puddling (day 285 of 1981), percolation 1 mm/d, a constant flood of 20 mm from day 300 to day 330, floods of 30 and 40 mm on days 50 and 100 of 1982; fertilizer into the flood water (`AP011`, `AP014`, `AP018`) and urea broadcast on it |
| `ksas8101_flood_nswit7_trt3` | The same with `NSWIT = 7`: no ammonia lost from the flood water |
| `ksas8101_flood_low_bund_trt3` | Bunds of 20 mm: the flood goes over them (`FROD`), with its N (`RNRO` of `SoilNBalSum.OUT`) |
| `ksas8101_flood_nswit10_trt3` | `ksas8101_flood_low_bund_trt3` with `NSWIT = 10`: no N lost over the bunds (see below) |
| `ksas8101_flood_dap_trt3` | The flood operations on days after planting (`IRRIG = D`), the bunds and puddling on day 0 |
| `ksas8101_flood_wtable_trt3` | `ksas8101_flood_trt3` with a water table at 60 cm from day 280 of 1981 and at 40 cm from day 120 of 1982 (`IR007`) |
| `ksas8101_flood_mesev_s_trt3` | `ksas8101_flood_trt3` with the soil evaporation of Suleiman and Ritchie (`MESEV = S`) |
| `ksas8101_flood_iirv_trt3` | An old file: bund records with 7 (a permanent flood) and 6 (a single flood) in a fourth column without header (`IIRV`), and flood irrigations `IR003` |
| `ksas8101_flood_unpuddled_trt3` | Bunds of 60 mm without puddling, four floods to a depth, an irrigation of 25 mm, fertilizer into the flood water |
| `ksas8101_flood_potential_trt3` | `ksas8101_flood_trt3` without the water and nitrogen balances: nothing is flooded |
| `iebr8201_flood_trt3` | Barley: bunds of 80 mm, percolation 3 mm/d, floods of 60 and 50 mm, an irrigation of 30 mm, urea into the flood water (`AP013`) |
| `iebr8201_ir011_trt3` | A constant flood depth without puddling: DSSAT-CSM stops (`ERROR.OUT` kept) |
| `iuaf9901_methane_wt90_trt4` | `iuaf9901_drains_wt90_trt4` (upland maize over a water table) with `VBOSE = D`: methane of a wet soil |
| `mtbo7701_methane_trt1` | `MTBO7701.BAX` 1 with the water and nitrogen balances and `VBOSE = D`: methane of an upland barley field |

Each folder keeps the experiment file, `Summary.OUT`, `MgmtEvent.OUT`, `SoilNBalSum.OUT` and the
daily files of the flood and of the modules it changes: `FloodW.OUT` (the flood water balance),
`FloodN.OUT` (the N of the flood water), `Methane.OUT`, `GHG.OUT`, `SoilWat.OUT`, `ET.OUT`,
`SoilNi.OUT` and `PlantGro.OUT`; `ksas8101_flood_trt3` keeps every daily file. DSSAT writes
`FloodW.OUT` for a field with bunds and the water balance, `FloodN.OUT` with the nitrogen
balance too, `GHG.OUT` with the water and nitrogen balances and `Methane.OUT` with `VBOSE = D`
as well; the test checks that cropsimpy gives the same files. It compares every day and every
column of them, the 83 values of `Summary.OUT`, the 26 of `SoilNBalSum.OUT` and every event of
`MgmtEvent.OUT`.

`ksas8101_flood_trt3/MethaneInputs.txt` holds what DSSAT's methane module received every day of
that season: the date, the number of layers, the flood depth and the drainage, the CO2 of the
decomposition at the surface and, for each layer, that CO2, the water content, the root length
density, the bulk density, the thickness and the buffer added by fertilizer. It was written by
a DSSAT-CSM built with these statements after `FLOOD = FLOODWAT % FLOOD` in the `RATE` section
of `Soil/GHG/Methane.for` (copied as `fort.783` from the run of `ksas8101_flood_trt3`):

```fortran
      WRITE(783,'(I8,I4,2ES17.9E2)') CONTROL%YRDOY, NLAYR, FLOOD, DRAIN
      WRITE(783,'(ES17.9E2)') newCO2(0)
      DO i = 1, NLAYR
        WRITE(783,'(6ES17.9E2)') newCO2(i), SW(i), RLV(i), BD(i),
     &    DLAYR(i), FERTDATA % AddBuffer(i)
      ENDDO
```

Its `Methane.OUT` is that of the run without the statements.

DSSAT-CSM reads `NSWIT` from the experiment file as one character (`FORMAT 61` of `IPSIM`, the
last column of the header): `10` is read as 0, which becomes 1. The run of
`ksas8101_flood_nswit10_trt3` was made with a DSSAT-CSM built with `NSWITCH = 10` after
`NSWITCH = ISWITCH % NSWI` in `Soil/FloodN/Flood_Chem.for`, the only routine that looks for
that value; its experiment file is that of `ksas8101_flood_low_bund_trt3`, and the test sets
the switch to 10 on the `Experiment`.

### What the runs show of DSSAT-CSM

- **A constant flood depth needs puddling.** `IR011` in a field that is not puddled stops
  DSSAT-CSM on the day of the operation: "Must set puddling and bund height to maintain a
  permanent flood pool. IROP 11 must also include IROP 9 & 10.", "Invalid combination of
  flooded field parameters" (`iebr8201_ir011_trt3`, day 330 of 1982). cropsimpy raises
  `ValueError` with the date. A first version of `ksas8101_flood_unpuddled_trt3` and of
  `ksas8101_flood_iirv_trt3` stopped in the same way.
- **Old rice files.** `IPIRR` reads a fourth value after the amount of an irrigation event
  (`IIRV`, columns 25 and 26). On a bund or flood record, 6, 7 or 8 turn the irrigations of that
  date into a flood to a depth (6) or a constant flood depth: those read before the record,
  and the record itself; those after it keep their code (`ksas8101_flood_iirv_trt3`: the 50
  and 40 mm `IR003` of days 320 and 330 are amounts).
- **Bunds without irrigation** (`IRRIG = N`): the irrigation module applies no operation, so the
  bunds keep their height of 0 mm, but the level's puddling counts. The puddled soil takes
  little of the rain, and the rest goes over the bunds the same day (`FROD` of `FloodW.OUT`,
  250 mm in `ufga8201_flood_none_trt1`, which `ROCM` of `Summary.OUT` adds to the runoff).
- **The runoff of a puddled field is not computed**: `WATBAL` leaves it as it was the last day
  the field was not puddled. Under flood water the water table is not kept, and its lateral
  flow and its changes of the water content of the layers of the last day without a flood
  are added again every day.
- **The water held by the mulch** is computed only in an upland field: in a field with bunds
  its rate is not called, and its integration adds again every day the water of the last
  upland day.
- **The N balances of a flooded field are not zero.** The N of the algae of the flood water,
  which goes to the organic matter of the top layer when they die or the flood dries up, is
  not counted as an addition to the soil organic N, nor is the N that the algae took from the
  flood water counted out of the inorganic N: `OrgNBal` of `ksas8101_flood_trt3` is 10.60 kg/ha
  and `InNBal` -10.12.
- **A new flood** (`FLOODI`) gives the oxidized layer the nitrate of the top layer as its
  ammonium and the ammonium as its nitrate.
- **Methane.** The stored methane is the concentration of the steady-state model over the
  profile in mol/m2, which `MethaneDynamics` takes as kg C/ha; the leaching of the totals of
  oxygen is that of methane; the derivative of the consumption of oxygen has a parenthesis that
  puts its second term in the denominator of the first. The first call of the model in a
  session sets its surface concentration of the buffer to zero (see the whole experiments of
  maize, above): the reference runs are first runs.

### Methane and nitrogen in flooded fields

The stopping point of the methane solver depends on the last bits of its inputs. For the
261 days of `ksas8101_flood_trt3` the tests replay DSSAT's `MethaneInputs.txt` through the
solver and also run the coupled simulation from the experiment file. The latter checks the
inputs against the trace at Fortran `REAL` precision for every day and layer. These include
the flood depth, drainage, CO2 from decomposition, water content, root length density, bulk
density, layer thickness and the buffer added by fertilizer.

`SPAM` clears `UPFLOW` before the soil evaporation calculation. The Suleiman–Ritchie method
can supply a new flux. Under standing water `WATBAL` skips `UP_FLOW`, so the value that
`SPAM` supplied is the one that `NFLUX` uses the next day. Carrying a flux from the last dry
day into that calculation changes nitrate transport, root distribution and methane emissions.
The flood water and nitrogen calculations also follow the order and precision of DSSAT's
`REAL` operations.

The tests compare all the retained daily columns at DSSAT's printed precision, including
`CH4BLC` in `Methane.OUT`, and the seasonal `CH4EM` in `Summary.OUT`. The 26 values of
`SoilNBalSum.OUT` are checked at both printed decimal places, including the residuals.

### Other runs compared with DSSAT-CSM and not kept

`ksas8101_flood_trt3` without the nitrogen balance (`NITRO = N`) agrees in every value until day
79 of 1982, when the photosynthesis of the crop differs (`PARUD` 0.00 against 0.006). Its top
layer is saturated under the flood, and the root water uptake of a layer that has been
saturated for more than two days is cut in proportion to the pore space left (`ROOTWU`,
`(SAT - SW) / PORMIN`): with one millionth of water content left, a layer rounded to the other
side doubles the uptake. The run follows from there a crop a little different from DSSAT's,
and is not kept; `ufga8201_bund_water_trt4` is the run without the nitrogen balance.

## `Summary.OUT`: every value

The tests compare every value of the line of `Summary.OUT` of each run (83) from the dates on
(the identifiers and the site that come before them, in the section "The site of a run in
`Summary.OUT`" below), among them the methane emitted (`CH4EM`, of the methane module): those
that the crop models and the soil modules send, and the defaults of `OPSUM` for those that no
module sends (-99, or the by-product harvested, -9.9 printed times 10). Among them are the
start of the simulation (`SDAT`), the harvest year (`HYEAR`), the seed weight (`DWAP`, from
CSCER; -99 for CERES-Maize), the irrigations (`IR#M`, `IRCM`, also without a water balance)
and the phosphorus, potassium and fresh-weight columns, -99 for these models.

## The curve types of `CURV` (`curv/`)

CERES-Maize only asks `CURV` (`Utilities/UTILS.for`) for linear curves. The other curve types
were checked against the Fortran function itself: `curv/main.for` evaluates it, compiled with
gfortran 13 in the image of the reference runs together with a copy of the function, for the
15 types on a grid of 26 values each, and `curv/CURV.txt` is what it printed (single
precision, eight significant digits).

```bash
gfortran -O2 -o curvtab main.for curv.for && ./curvtab > CURV.txt
```

## Writing experiment files (`tests/test_filex_write.py`)

`Experiment.to_filex()` (`cropsimpy.io.filex.write_filex`) writes a FileX in the layout of
DSSAT's own files. It was checked in two ways.

**Through the reader.** `tests/test_filex_write.py` reads every FileX of this folder (the `.WHX`,
`.BAX` and `.MZX` files of `inputs/` and of the run folders, and the copies of `CHWC0012.SQX` and
`UAFD7465.SNX` in `inputs/`), writes it, reads the written file and compares the two
`Experiment` objects field by field; writing the written file again must give the same text.
Other tests check the columns in which the `FORMAT`s of DSSAT's input routines read the values.
The same round trip was run once, and not kept as a test, on the 300 FileX of `dssat-csm-data`
(every crop folder, and the seasonal, sequence, spatial, climate change and yield forecast
examples): every one read back equal.

**Through DSSAT-CSM.** For each FileX, two folders: `orig/` with the original file and
`written/` with the file that the writer writes from what the reader reads, with the same name:

```python
from cropsimpy.io.filex import read_filex, write_filex

write_filex(read_filex("orig/KSAS8101.WHX"), "written/KSAS8101.WHX")
```

Both folders got the same other inputs: the weather, soil and genotype files of the run folder
in `tests/data`, the other files of the experiment next to it (FileA, FileT, the mowing file
`.MOW` of the forages) and, for the seasonal, sequence and forecast runs, the same batch file.
DSSAT-CSM ran in each folder in the same way, in the image of [Regenerating](#regenerating):

```bash
run() {  # run DSSAT-CSM in a folder: run FOLDER ARGUMENTS...
    docker run --rm --user "$(id -u):$(id -g)" -v /path/to/dssat-csm-data:/data:ro \
        -v "$1:/work" dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 "${@:2}"
}
run "$PWD/orig" CSCER048 A KSAS8101.WHX       # every treatment (MZCER048 for maize)
run "$PWD/orig" CSCER048 C KSAS8101.WHX 3     # the treatment of a run folder (*_trt3)
run "$PWD/orig" A UFGA7801.SBX                # the other crops: DSSAT chooses the model
run "$PWD/orig" N BATCH.v48                   # seasonal
run "$PWD/orig" Q BATCH.v48                   # sequence
run "$PWD/orig" Y BATCH.v48                   # yield forecast
# ...and the same in "$PWD/written"
```

A line of a batch file has the FileX name left-justified in 92 columns, then `TRTNO RP SQ OP CO`
as five `(1X,I6)` (`CSM_Main/CSM.for` reads the first three with `FORMAT` 110):

```text
$BATCH(CROPSIMPY)

@FILEX                                                                                        TRTNO     RP     SQ     OP     CO
CHWC0012.SQX                                                                                      1      1      1      1      0
CHWC0012.SQX                                                                                      1      1      2      1      0
```

A seasonal run has a line per treatment (`RP` 1, `SQ` 0). A sequence has a line per rotation
component of one treatment number, whose `R`, `O` and `C` are `SQ`, `OP` and `CO`, and a batch
file per treatment number (`UFGA7803.SQX` holds two sequences). Every run used the years and
replications of its file (`NYERS`, `NREPS`): none had to be shortened.

What was compared: every file that the two runs left in their folders but the FileX (the `.OUT`
files, the outputs named after the experiment when `FNAME = Y`, such as `CHWC0012.OSU`, and
`DSSAT48.INP` and `DSSAT48.INH`), the exit status and the screen output, after the date and time
of the run (`DEC 15, 2026 07:37:17`, in the title of each output) were replaced; nothing else
was changed:

```bash
sed -E 's/[A-Z]{3} +[0-9]{1,2}, [0-9]{4};? +[0-9]{2}:[0-9]{2}:[0-9]{2}/<DATE>/g'
```

The memory dumps of the runs that crashed (`core.<pid>`, named after their process) were left
out of the comparison.

| Runs                                                                   | Runs | Identical |
| ---------------------------------------------------------------------- | ---- | --------- |
| Every FileX of `tests/data` (`.WHX`, `.BAX`, `.MZX`), mode `A`          | 174  | 174       |
| The treatment of each run folder (`*_trtN`), mode `C`                   | 133  | 133       |
| `Seasonal/*.SNX` and `ClimateChange/*.SNX` of `dssat-csm-data`, mode `N` | 14   | 13        |
| `Sequence/*.SQX`, mode `Q` (12 sequences)                               | 12   | 11        |
| `YieldForecast/CAPE2002.FCX`, mode `Y`                                  | 1    | 1         |
| The other 274 FileX of `dssat-csm-data` (49 crop folders), mode `A`     | 274  | 272       |

The 608 runs took four minutes. In 19 of the identical ones DSSAT-CSM stops early, the same way
with both files: the run folders whose options stop it (`iebr8201_ir011_trt3`,
`ufga8201_evapo_h_trt4`), or stop it in mode `A` at a treatment that is not theirs (the
`ksas8101_harvs_*` and `ufga8201_harvs_*` folders: their runs in mode `C` end normally),
`IUAF9902` and `IUAF9903` of `tests/data`, whose FileT was absent at the time of this
round-trip test (it is now in each experiment folder), two runs that end with a Fortran runtime error
(`ksas8101_irrig_p_trt6`, `ksas8101_irrig_w_trt6`) and the three sequences of `QUKY110*.SQX`,
which end with a floating point exception.

The four that differ, and why:

- `ClimateChange/CAPE8405.SNX`: its treatment names have a degree sign in Latin-1, one byte
  (`Temperature offset -2°C`). The reader takes the names as text and the writer writes UTF-8,
  so DSSAT prints the sign as two bytes in the names of `Plantsum.OUT`, `CAPE8405.OSU` and
  `WARNING.OUT`. Every value is the same.
- `Brachiaria/SAUR9001.BRX`: its elevation is written `1850.00`, which DSSAT copies as text to
  `Summary.OUT`; the data class holds the number, written `1850`. And the file lacks the columns
  `FLHST` and `FHDUR`, which DSSAT then reads blank and the writer writes `-99`, as the other
  299 files of `dssat-csm-data` have them: DSSAT notes four times in `INFO.OUT` that it does not
  find a blank field history code in `SOMFR048.SDA`. Every simulated value is the same.
- `Soybean/UFGA7601.SBX`: an irrigation of 0 mm on day 0 of 1977 (`77000`), a date that DSSAT
  accepts and never reaches. A `date` cannot hold day 0, so the reader makes it missing and the
  writer writes `-99`, which `IPIRR` rejects: DSSAT stops at the first treatment ("Error in date
  of irrigation input").
- `Sequence/EBAF1101.SQX`: the line `GENERAL` of level 1 is one column to the left from `START`
  on. `IPSIM` reads it in fixed columns and takes `SDATE` as `1244`, the year 2001; the reader
  finds `11244` under its header, the year 2011, and the written file has it in the columns of
  the `FORMAT`. The sequence starts ten years later.

The runs also found two places where a first version of the writer did not write what DSSAT's
files have, since changed: a missing `SNAME` is blank (a `-99` reached `DSSAT48.INP` and
`DSSAT48.INH` of `IUAM8801.SBX`), and a missing `INGENO` is right-aligned in its field
(`ITHY7501.SQX`). The forages first stopped for lack of their `.MOW` file, which was then copied
to both folders. The outputs of these runs are not kept.

## Generated weather and the messages of the weather module (`tests/test_weather_generator.py`)

The simulation option `WTHER` says where the weather comes from: `M` reads a weather file
(`.WTH`), `G` a file of weather generated beforehand (`.WTG`), and `W` and `S` generate the
weather of each day from the climate of the station (`.CLI`): `W` with its WGEN parameters,
`S` with the parameters that SIMMETEO derives from its monthly means. The distributed
experiments that generate their weather are seasonal runs and sequences (`Seasonal/UFGA8201.SNX`
`W`, `Seasonal/DTCM0301.SNX` `S`, `Sequence/EBAF1101.SQX` `W`); these reference runs are
variants of the experiments of `inputs/` with each method, two seasonal runs shortened to three
seasons, and runs with weather files that DSSAT-CSM warns about. The climate files and
`UFGA8201.WTG` are in `inputs/`.

| Folder | Experiment, treatment | Changed with respect to `inputs/` | What it exercises |
| ------ | --------------------- | --------------------------------- | ----------------- |
| `ufga8201_wther_w_trt1` | `UFGA8201.MZX` 1, maize | `WTHER = W` | WGEN with the climate of the station (`UFGA.CLI`) |
| `ufga8201_wther_s_trt1` | `UFGA8201.MZX` 1 | `WTHER = S` | SIMMETEO with the same climate |
| `ufga8201_wther_g_trt1` | `UFGA8201.MZX` 1 | `WTHER = G` | `UFGA8201.WTG`, read as a `.WTH` |
| `ksas8101_wther_w_roro_trt3` | `KSAS8101.WHX` 3, wheat | `WTHER = W`, station `RORO` | The climate of Rothamsted: generated radiation below 1 MJ/m2 in winter (`WGEN` warnings) |
| `ksas8101_wther_s_nitl_trt3` | `KSAS8101.WHX` 3 | `WTHER = S`, station `NITL` | Tillabery: no `TAV` and `AMP` (`WEATHR` warnings), months without rain, no WGEN parameters; the wheat never flowers |
| `iebr8201_wther_w_mwcz_trt1` | `IEBR8201.BAX` 1, barley | `WTHER = W`, station `MWCZ` | Chitedze, Malawi: the southern hemisphere |
| `ufga8201_wx_messages_trt1` | `UFGA8201.MZX` 1 | `UFGA8201.WTH` of the folder | A latitude that is not a number (`abc`), no `TAV` and `AMP`, day 100 twice, day 110 with `TMAX` = `TMIN`, day 120 with 0.05 MJ/m2, day 130 with `TMAX` below `TMIN` (ends the season) |
| `ufga8201_wx_nonseq_trt1` | `UFGA8201.MZX` 1 | `UFGA8201.WTH` of the folder | Days 80 and 81 in the wrong order: the season ends before its first day |
| `ufga8201_seasonal_w` | `Seasonal/UFGA8201.SNX` 1 | `NYERS` 3 (30), outputs `FNAME = N`, `GROUT = Y`, `VBOSE = Y` | Three seasons of WGEN (seed 4317) |
| `dtcm0301_seasonal_s` | `Seasonal/DTCM0301.SNX` 1 | `NYERS` 3 (50), the same outputs, `FROPT` 1 (5) | Three seasons of SIMMETEO (`DTCM.CLI`, without heights of the measurements) |

`weather_bits.txt.gz`, in the folders of the two seasonal runs, is the weather that DSSAT-CSM
generated each day, bit by bit: a build whose `WEATHR` writes, at the end of its rates, the
run, the date and `SRAD`, `TMAX`, `TMIN`, `RAIN` and `PAR` in hexadecimal (`Z8.8`) ran the
experiment of the folder (399 and 530 days; its `Weather.OUT` is that of the folder).
`Weather.OUT` prints one decimal, and the crop models follow the bits that it hides. WGEN and
SIMMETEO take their logarithms, exponentials, powers and trigonometric functions from the
mathematical library of the executable (see "The REAL functions of the reference library"
below): with the functions of Python rounded to single precision, 8 of the 399 days of
`ufga8201_seasonal_w` had other bits.

The output switches change which files DSSAT-CSM writes, not what it simulates. Each folder
keeps the experiment file that was run (or the weather file, with the experiment of `inputs/`),
`Summary.OUT`, `WARNING.OUT`, `INFO.OUT` and the daily files that show the weather and its
effects: `Weather.OUT`, `PlantGro.OUT`, `PlantN.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilNi.OUT`,
`SoilTemp.OUT` (fewer for the last three runs). `weather_messages/<folder>/` keeps `WARNING.OUT`
and `INFO.OUT` of reference runs of other sections, run again with their files: `ufga8201_trt1`
(the original maize run), the five `ufga8201_wx_*` runs, `gagr0201_trt2` (a weather file of 26
years, environmental modifications), `ufga8201_emsc_env_trt4` and `ksas8101_co2_w_trt3` (CO2 from
the weather file).

```bash
dscsm048 MZCER048 C UFGA8201.MZX 1
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 MZCER048 N BATCH.v48   # the seasonal runs, with the batch file of the folder
```

A batch file of a seasonal run has `$BATCH(SEASONAL)` on its first line, a header, and the
experiment file left-justified in 92 columns followed by `TRTNO RP SQ OP CO` in five
`(1X,I6)` fields. A `.SNX` file names the output files after the experiment when `FNAME = Y`.

What is compared:

- every day and every column of the daily files that a folder keeps, and the 83 values of
  `Summary.OUT`;
- the warnings and notes of the weather routines (`MAKEFW`, `IPWTH`, `WTHINIT`, `WEATHR`, `WGEN`,
  `WTHMOD`, `CO2VAL`) in `WARNING.OUT` and `INFO.OUT`, read with `cropsimpy.io.out.read_messages`:
  routine, date, run and every line. DSSAT-CSM gives the path where it found a file
  (`///opt/dssat/Weather/UFGA8201.WTH`, or the name alone when the file is in the folder where it
  runs), cropsimpy the path the file was read from: the test compares the names of the files.
  Both cut a path to its first 78 characters, so the test reads the weather files by their
  paths relative to the working directory;
- the seasonal runs, at the level of the weather module: the test drives `Weathr` day by day
  over the seasons, with the control variable as `CSM.for` sets it (run mode `N`, `RUN` and
  `MULTI` 1 to 3, the start date moved to the year of the season), and compares every value of
  `Weather.OUT`. Building the module again every season, which sets the seeds again, changes
  the weather of the second and third seasons.

Every value agrees, but those listed below.

### What the runs show of DSSAT-CSM

- **The generator.** WGEN works in single precision: cropsimpy computes it operation by
  operation in single precision, and the random numbers decide which days are wet, so the
  generated weather agrees value by value only so. The seeds are set from `RSEED` when a run
  starts (`MULTI` 1, the first run of a sequence); the next seasons go on from the state of the
  generator. The climate file is read again every season, and yesterday's state of the Markov
  chain and of the residuals is reset. The start date is generated twice: at the start of the
  season, as the weather that initializes it, and again as the first day.
- **What generated weather leaves unset.** `WEATHR` never sets the dew point, the wind, the
  vapor pressure, the ozone and the elevation with `W` and `S`: they keep the value of a
  program that starts, zero. `Weather.OUT` has a dew point of 0.0 (measured, for the methods of
  evapotranspiration) and an ozone of 0.00, and the wind is 86.4 km/d: zero, hence "no wind" and
  its default, in the weather that initializes the season, then that default taken as a wind
  measured at 2 m from the first day on (`NOWIND` false). The heights of the measurements are 1.5
  and 2 m and the CO2 of the station missing.
- **`TAV` and `AMP`** missing (or 0) in a climate file take the defaults of `WEATHR`, 20 and
  5 °C, with its warnings, whose format has a degree sign that the source file of DSSAT-CSM
  keeps as a replacement character (`U+FFFD`, three bytes): cropsimpy writes it too. In a
  seasonal run or a sequence `WEATHR` checks them only in the first run.
- **`WGEN`'s warnings** name the climate file without a path and line 0, and print a radiation
  just below 1 MJ/m2 as `1.00`.
- **`G`** reads the `.WTG` file as a `.WTH`: the same routine, the same checks and messages;
  only the folder (`Weather/Gen`) and the extension differ.
- **The input module** notes, before the run is dated, that the weather file has no dates of
  seven digits (`MAKEFW`, "Y4KDOY"): for every climate file and every weather file without a
  `$WEATHER` title and dates of seven digits.
- **A latitude that is not a number** keeps its missing value, -99, without a warning: the
  error code of its `READ` is overwritten by the next `READ`. Only `NaN` gives the warning and a
  latitude of zero.
- **A record with errors during the season** ends it that day: `WEATHR` returns before it
  computes the weather of the day, so the modules have yesterday's weather, but `OPWEATH` writes
  `WEATHR`'s own variables, which hold the record: the dew point and the wind of the file as
  they are (-99), the radiation, temperatures and rain of the record, and yesterday's derived
  values.
- **A repeated record** is skipped with a warning the next day; **records out of order** end
  the season before its first day (no `Weather.OUT`).
- **CO2VAL** notes the records it read from its table in the first season with `CO2 = M`.

### What the run of a crop that fails shows

In `ksas8101_wther_s_nitl_trt3` the wheat never flowers: the yield per unit of rain,
evapotranspiration, transpiration, N applied and N taken up (`YPPM`, `YPEM`, `YPTM`, `YPNAM`,
`YPNUM`) that CSCER sends to `Summary.OUT` are 0, which `OPSUM` writes with `PrintText` as -99,
as it writes every value of those columns that is not positive. cropsimpy's summary holds the
values as `OPSUM` writes them. Every value of the kept files of the run agrees.

### Other runs compared with DSSAT-CSM and not kept

- `ufga8201_wther_g_trt1`: `N2O.OUT` differs in one value (`NDN7D`, day 176), and
  `ksas8101_wther_w_roro_trt3` in four of `N2O.OUT`: the water content of a layer rounded to the
  other side (see the runs with the nitrogen balance). The files are not kept.
- `ksas8101_wther_s_nitl_trt3`: `ET.OUT` (one value), `SoilNi.OUT` (the cumulative
  denitrification from one day), `N2O.OUT` and `Mulch.OUT` (`MWAD` one unit lower on eight days)
  differ: not kept. The wheat of that run never flowers in the heat of Niger.
- `MTBO7701.BAX` 2 with `WTHER = W` and the climate of Chitedze: the weather agrees, but the
  crop's ratio of water uptake to demand (`WUPRD`) differs from day 273 of 1977 on (0.23 in
  DSSAT-CSM, 0.206 in cropsimpy), and the crop with it. The same difference appears with that
  weather written to a `.WTH` file and run as measured weather: it is of CSCER or the root water
  uptake, not of the generator. Treatment 1 differs in one value of `PlantN.OUT`.
- The sequence `Sequence/EBAF1101.SQX` (`W`, seed 3517) with `NYERS` 2 and `NREPS` 1, run in mode
  `Q`: a maize component and a fallow of ten years (the start date of the file is read as
  2001, its harvest date as 2012). The test's driver of the weather module, with run mode `Q`
  and `RUN` 1 and 2, gives every value of its `Weather.OUT` (4078 days): the second run keeps
  the method and the seed of the first and does not set the seeds again. The output is too
  large to keep.
- The messages of the variants of the management section with environmental modifications, a
  weather file of 26 years and CO2 from the weather file are kept (`weather_messages/`); those of
  the other runs of this section agree too.

## The REAL functions of the reference library (`glibc236_real_functions.json.gz`, `tests/test_real_functions.py`)

gfortran calls the single-precision functions of the C library for the intrinsic functions
of a REAL argument, and the reference executable of DSSAT-CSM v4.8.6.4 is linked to glibc
2.36, whose functions (`sysdeps/ieee754/flt-32`, the variants for a processor with FMA) do
not always give the single-precision number nearest to the result. The function of Python
rounded to single precision is then another number, by the last bit:

| Function | Other bits with the function of Python | Where cropsimpy has it |
| -------- | -------------------------------------- | ---------------------- |
| `cosf` | 5,598 of 500,000 arguments | `weather/_real.py` |
| `sinf` | 6,401 of 500,000 | `weather/_real.py` |
| `logf` | 1,433 of 400,000 | `spam/_optics.py` |
| `expf` | 193 of 300,000 | `crops/crgro/_power.py`, and the extension |
| `asinf` | 16,237 of 300,006 | `weather/_real.py` |
| `atanf` | 3,270 of 200,000 | `spam/_optics.py` |
| `atan2f` | 73,024 of 400,008 | `weather/_real.py` |
| `powf` | 197 of 300,000 | `crops/crgro/_power.py`, and the extension up to an exponent of 6 |

The arguments of those counts are those of the weather generator and wider intervals; the
functions of cropsimpy gave the bits of the library for all of them. The file keeps, for each
function, a list of arguments (as hexadecimal floating-point numbers) and the bits of the
result of the library: special arguments (zeros, the ends of the domain, an arctangent beyond
2**25, the quadrants and the extreme quotients of `atan2f`), 120 arguments for which the
function of Python gives another number, and 120 at random. It was made by calling the
functions of a library built from the sources of glibc 2.36 with the options of the reference
executable.

## The reports of the soil modules (`tests/test_soil_outputs.py`)

The soil modules of DSSAT-CSM write, besides their daily files, the balances of the soil water
(`SoilWatBal.OUT`, `SWBalSum.OUT`, from `WBAL`), of the inorganic and organic N
(`SoilNiBal.OUT` from `SoilNiBal`, `SoilNoBal.OUT` from `SoilNoPoBal`) and of the soil carbon
(`SoilCBal.OUT`, `SoilCBalSum.OUT`, from `SOILCBAL`), the water limits and bulk density of the
layers (`SoilWater.OUT`, `OPSWBL`), the soil organic matter (`SoilOrg.OUT`, `OpSoilOrg`) and the
soil properties that tillage and the organic matter change (`SoilDyn.OUT`, `OPSOILDYN`), and
the warnings and notes of the soil modules and of the soil part of the input module. Which of
the files DSSAT writes depends on the output switches: the default switches of the distributed
experiments (`VBOSE = Y`, `CAOUT = N`) give the seasonal reports of the water and N balances and
`SoilWater.OUT`; `CAOUT = Y` adds the carbon reports and `SoilOrg.OUT`; `VBOSE = A` or `D`
adds the daily tables of the balances (the carbon one only with `D`) and `SoilDyn.OUT`.

The reference runs are existing reference runs run again with more output switches on: the
experiment file of each folder is the one of the folder named in the table with the line
`OUTPUTS` of its simulation controls changed, which changes which files DSSAT-CSM writes, not
what it simulates.

| Folder | Experiment file from | Treatment | Switches changed | What it exercises |
| ------ | -------------------- | --------- | ---------------- | ----------------- |
| `ksas8101_trt3_soilout` | `ksas8101_trt3` | 3 | `VBOSE = D`, `CAOUT = Y` | Wheat with the N balance: every file |
| `ksas8101_lowoc_trt6_soilout` | `ksas8101_lowoc_trt6` (with its `SOIL.SOL`) | 6 | `VBOSE = D`, `CAOUT = Y` | `SOILDYN` changes the thickness, the bulk density and the water limits of the layers |
| `ksas8101_water_mulch_trt4_soilout` | `ksas8101_water_mulch_trt4` | 4 | `VBOSE = D`, `CAOUT = Y` | Without the N balance, with a mulch: the water of the mulch; the carbon balance without the methane module |
| `iebr8201_trt3_soilout` | `iebr8201_trt3` | 3 | `VBOSE = D`, `CAOUT = Y` | Barley: the oxidized layer and the loss of ammonia; initial soil water below the lower limit |
| `ufga8201_trt4_soilout` | `ufga8201_trt4` | 4 | `VBOSE = D`, `CAOUT = Y` | Maize, irrigated, with the N balance |
| `ufga8201_potential_soilout` | `ufga8201_potential` | 1 | `VBOSE = D`, `CAOUT = Y` | Potential production: only the carbon reports and `SoilOrg.OUT` |
| `ksas8101_flood_trt3_soilout` | `ksas8101_flood_trt3` | 3 | `CAOUT = Y` (it had `VBOSE = D`) | A flooded field: the flood water, its N and its algae, the methane |
| `ebpl8501_fallow_g_trt4_soilout` | `ebpl8501_fallow_g_trt4` | 4 | `VBOSE = D` (it had `CAOUT = Y`) | A fallow |
| `ebpl8501_trt2_soilout` | `ebpl8501_trt2` | 2 | `VBOSE = D` | Residue applications (`OMAC`, `ONAC`, `ARESN`, `RESC0D`) |
| `iuaf9901_till_trt4_soilout` | `iuaf9901_till_trt4` | 4 | `VBOSE = D`, `CAOUT = Y` | Tillage: the days `SoilDyn.OUT` prints because a layer settles |
| `iuaf9901_drains_wt90_trt4_soilout` | `iuaf9901_drains_wt90_trt4` | 4 | `VBOSE = D`, `CAOUT = Y` | Tile drains above a water table: lateral flow, drain flow and the N lost to the drains |
| `ksas8101_trt6_soilout_y` | `ksas8101_trt6` | 6 | `CAOUT = Y`, `FROPT = 3` | `VBOSE = Y`: the seasonal reports without daily tables; the daily files every third day |
| `ufga8201_trt1_soilout_a` | `ufga8201_trt1` | 1 | `VBOSE = A`, `CAOUT = Y` | The daily tables, but that of the carbon balance |

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 MZCER048 C UFGA8201.MZX 4
```

Each folder keeps the experiment file, the files of the table above that the test compares
(all of them for `ksas8101_trt3_soilout`, those that the run exercises for the others),
`WARNING.OUT`, `INFO.OUT` and `written.txt`, the list of the `.OUT` files that DSSAT-CSM wrote
in the run (`ls *.OUT`).

### What is compared

- Every day and every column of `SoilWater.OUT`, `SoilOrg.OUT` and `SoilDyn.OUT`, of the daily
  tables of the four balance reports and every value of `SWBalSum.OUT` and `SoilCBalSum.OUT`,
  at the precision DSSAT printed, including the residuals. The seasonal reports of the
  balances are compared line by line: the same text, the same numbers at the printed
  precision, each ending in the column where DSSAT ends it.
- The flooded field `ksas8101_flood_trt3_soilout` includes the methane terms throughout the
  daily and seasonal carbon balances in `SoilCBal.OUT` and `SoilCBalSum.OUT`.
- The files DSSAT writes: the `written` rules of `cropsimpy.core.outputs` against
  `written.txt`.
- The warnings and notes of `IPSOIL` and `IPSLIN` (written before the run is dated),
  `SOILDYN` (initial soil water out of the limits, the albedo, the photosynthesis factor, the
  curve number, the defaults it gives, the pH, missing organic C, the properties of the soil),
  `RETC` (the parameters of the water retention curve), `SETPM` (the plastic mulch), `SOLORG`
  and `NCHECK`/`CCHECK` in `WARNING.OUT` and `INFO.OUT`, read with
  `cropsimpy.io.out.read_messages`: routine, date, run and every line. All of them agree in
  the 13 runs.

### Daily and seasonal residuals

The original absolute bounds of 0.01 mm, 0.01 kg N/ha and 0.05 kg C/ha
could mask changes in a daily balance. The tests now check `WBAL`,
`CUMWBAL`, `DBAL`, `CBAL`, `DAYBAL`, `CUMBAL` and the final seasonal
residual with the same printed precision rule as the other columns.
Inorganic N uses the daily fluxes and subtotals in SoilNiBal order. For
CENTURY, SoilNoBal_C carries the previous day's senesced N into today's
additions, then stores the daily and cumulative balances in REAL.

### What the runs show of DSSAT-CSM

- `SoilWatBal.OUT` and `SWBalSum.OUT` are written with the water balance and `WAOUT = Y`,
  `SoilWater.OUT` too unless `VBOSE = 0` or the format is CSV (`FMOPT = C`), and `SoilDyn.OUT`
  with `VBOSE = A` or `D`. `SoilNiBal.OUT` and `SoilNoBal.OUT` need the N balance, `NIOUT = Y`
  and `VBOSE` other than `0` and `N`. `SoilCBal.OUT` and `SoilCBalSum.OUT` need `CAOUT = Y` and
  `VBOSE` other than `0`, with or without the water balance; `SoilOrg.OUT` needs `CAOUT = Y`
  and the text format.
- In `WBSUM`, DSSAT adds the initial water of the layers as `REAL` values in cm. `WBAL`
  converts the sum to mm. When this calculation changes the stock by more than half a
  unit of the final balance (`CUMWBAL`, F12.4, or 0.00005 mm), the reports use that
  single-precision stock. This does not change soil water or the daily fluxes.
  `tests/test_wbsum_precision.py` compares five profiles with the Fortran subroutine.
- The soil evaporation of `SWBalSum.OUT` (`ESCM`) is that of the soil, the mulch and the flood
  water (`CEVAP`); that of the report of `SoilWatBal.OUT` is the soil's alone (`CES`).
- **The final date of the carbon report** is the last date its daily part worked out: with
  `VBOSE` other than `D` it is the initial date (`ksas8101_trt6_soilout_y`: 1981-278 for both).
- **Without the N balance** the methane module gives `SOILCBAL` -99 for its values on the first
  day, and from the second day on zero, but for the methane emitted of the season, which stays
  -99: the carbon balance of a potential run is off by those -99 (`ufga8201_potential_soilout`:
  -398 kg C/ha on the first day, -582.7 for the season).
- **`SCDD` and `SNDD` of `SoilOrg.OUT`**, the humus C and N of the top 20 cm, come from
  `INTERPOLATE`, which takes the depths of the bases of the layers for their thicknesses.
- **The defaults that `SOILDYN` lists**: the check of the pH uses a variable that only the
  other checks set, and starts the list afresh when it is below 2. With the N balance the input
  module gives the bulk density and the pH their defaults itself (`INSOIL`), so they are not
  listed and the pH is not warned about. `SoilLayerClass` turns the name and the family of the
  soil to capitals before `PRINT_SOILPROP` writes them. `CACO3` is set for all the layers by the
  last layer.
- `NCHECK_inorg` never writes its warnings: it sets a negative value to zero before it checks
  whether it is negative.

## The other outputs of the wheat and barley model (`cscer_outputs/`, `tests/test_cscer_outputs.py`)

Besides `PlantGro.OUT` and `PlantN.OUT`, CSCER (`CER_Output`) writes two daily files,
`PlantGr2.OUT` (stage, leaf area produced and senesced, height, roots by layer) and
`PlantGrf.OUT` (the factors that limit development and growth); files of one line a run,
`Plantsum.OUT`, `Evaluate.OUT`, `Plantres.OUT`, `Plantrem.OUT` (the measured responses) and
`Plantera.OUT` (the errors of the simulated values against the FileA); `Leaves.OUT` (each leaf
of the main stem); `Measured.OUT` (the FileT of the treatment, with the days after planting and
sowing); `Plantert.OUT` (the errors against the FileT); and its own part of `OVERVIEW.OUT`.
The reference runs of `cscer_outputs/` were made with `VBOSE = A`, which writes them all and
changes nothing that is simulated, and with the FileA and the FileT of the experiment beside
the experiment file, where `CER_Output` looks for them, so that the measured values reach the
files.

| Folder | Experiment, treatment | Experiment file from | What it exercises |
| ------ | --------------------- | -------------------- | ----------------- |
| `ksas8101_trt3` | `KSAS8101.WHX` 3, wheat | `ksas8101_trt3/` | The water and N balances, 180 kg N/ha; FileA and FileT |
| `ksas8101_trt1` | `KSAS8101.WHX` 1 | `ksas8101_trt1/` | No fertilizer: N stress |
| `ksas8101_water_trt1` | `KSAS8101.WHX` 1 | `ksas8101_water_trt1/` | The water balance without N: the N variables are missing |
| `ksas8101_potential` | `KSAS8101.WHX` 1 | `ksas8101_potential/` | Potential production |
| `iebr8201_trt3` | `IEBR8201.BAX` 3, barley | `iebr8201_trt3/` | Barley; a FileA, no FileT |
| `mtbo7701_water_trt1` | `MTBO7701.BAX` 1, barley | `mtbo7701_water_trt1/` | Barley with irrigation, without N |
| `ksas8101_planting_days` | `KSAS8101.WHX`, three dryland treatments: NEWTON planted on 81289, TAMU112 on 81280 and on 81289 | the folder | The planting day of `Plantres.OUT` and `Plantrem.OUT` in a session: 289, 645 and 654 |
| `ksas8101_nint` | `KSAS8101.WHX` 3, planted six days later and 1.6 cm deep, without N | the folder | A crop left with next to no shoots nor weight: percentages of `Plantera.OUT` that do not fit an `INTEGER*4` |
| `ksas8101_harvs_r_trt3` | `KSAS8101.WHX` 3 | `ksas8101_harvs_r_trt3/` | CSCER harvests on the reported date |
| `ksas8101_harvs_d_trt3` | `KSAS8101.WHX` 3 | `ksas8101_harvs_d_trt3/` | The management module ends the season 132 days after planting: `CER_Output` writes at the end of the season |
| `ksas8101_flood_trt3` | `KSAS8101.WHX` 3 | `ksas8101_flood_trt3/` | A flooded field |
| `ksas8101_wx_end_trt3` | `KSAS8101.WHX` 3 | `ksas8101_trt3/` | The weather ends on day 120 of 1982 (`KSAS8201.WTH` of the folder, cut there; `KSAS8101.WTH` of `inputs/` was beside it): the season ends before anthesis, with harvest at maturity |
| `ksas8101_wther_s_nitl_trt3` | `KSAS8101.WHX` 3 | `ksas8101_wther_s_nitl_trt3/` | Weather generated for Tillabery (`NITL.CLI` of `inputs/` beside it): the wheat never flowers and fails |
| `ksas8101_filea_trt3` | `KSAS8101.WHX` 3 | `ksas8101_trt3/` | The folder's `KSAS8101.WHA`, without treatment 3, and no FileT: the measured data are not used, with a note in `INFO.OUT` |
| `ksas8101_plant_a_fail_trt3` | `KSAS8101.WHX` 3 | `ksas8101_plant_a_fail_trt3/` | The crop is never sown: no file of CSCER, and no `OVERVIEW.OUT` |
| `ksas8101_experiment`, `swsw7501_experiment`, `roro7401_experiment`, `iebr8201_experiment`, `mtbo7701_experiment` | All 41 treatments, run in one go | `inputs/` | One line per treatment, and the runs after the first of a session |
| `ksas8101_experiment_dises_y`, `iebr8201_experiment_dises_y` | All treatments of `KSAS8101.WHX` (6) and `IEBR8201.BAX` (4), run in one go | the folder's: that of `ksas8101_experiment/` and `iebr8201_experiment/` with `DISES = Y` on the options line | Pests and diseases switched on. CERES-Wheat and Barley simulate no damage (`CSCER.for` sets `cswdis = 'N'` and its call of `Disease` is commented out): every file is the same as with `DISES = N` but for the options line of `OVERVIEW.OUT` (`PESTS :Y`), which `test_the_options_line_of_every_overview` compares |

`cscer_odd_measurements/` has the same experiment and FileA as `cscrp_odd_measurements/` (zeros, -9 and
-99.9 among the missing values, days of the year of a column `YEAR`), run by `CSCER048` in mode A:
`CER_Output.for:1614-1615` gives -99 for a measured number of grains below zero.

The experiment file of each folder is the file that was run: that of the folder or of
`inputs/` named in the table, with `VBOSE = A` on the line of the outputs. The FileA and the
FileT are those of `inputs/`, unless the folder has its own.

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 CSCER048 A KSAS8101.WHX   # the *_experiment folders
```

Each folder keeps the files that the test reads: `Plantsum.OUT`, `Evaluate.OUT`,
`Plantres.OUT`, `Plantrem.OUT`, `Plantera.OUT`, `Plantert.OUT` (when DSSAT wrote it), `Leaves.OUT`,
`Measured.OUT` and `OVERVIEW.OUT`; `PlantGr2.OUT` and `PlantGrf.OUT` in the first ten folders
of the table but `ksas8101_harvs_r_trt3`; `WARNING.OUT` and `INFO.OUT` in
`ksas8101_trt3` and `ksas8101_filea_trt3`; only the experiment file in
`ksas8101_plant_a_fail_trt3`.

What is compared:

- every day and every column of `PlantGr2.OUT` (29 columns) and `PlantGrf.OUT` (29);
- every value of the line of each run of `Plantsum.OUT` (41 values), `Evaluate.OUT` (45),
  `Plantres.OUT` (32), `Plantrem.OUT` (32) and `Plantera.OUT` (37), read with
  `cropsimpy.io.out.read_run_table`, and the header line of `Evaluate.OUT`, which only the
  first run of a session writes;
- `Leaves.OUT`: the leaf number, the leaf and the area at which the increase of the leaf size
  changes, and the 12 columns of every leaf;
- every line and column of `Measured.OUT`;
- the lines that CSCER writes to `OVERVIEW.OUT` after the header of the run, from the two blank
  lines before `*SIMULATED CROP AND SOIL STATUS AT MAIN DEVELOPMENT STAGES` to the line of
  asterisks after the yield: the stages, the main variables simulated and measured, the
  environment and the stresses of each phase, the productivity of the resources and the yield;
  the text exactly, the numbers at the printed precision;
- `Plantert.OUT`, which has its heading and no line (see below);
- the files that DSSAT writes, by the output switches (the rules of `cropsimpy.core.outputs`):
  besides these runs, `ksas8101_trt3` with `VBOSE` = N, Y, D and 0, and with `OVVEW`,
  `SUMRY`, `GROUT` and `VBOSE` = N, gave the files that the test lists (outputs not kept);
- the messages of the routines that CSCER calls (`READA`: the FileA lacks the treatment), in
  `WARNING.OUT` and `INFO.OUT`. The other runs have none: checked when they were made.

The daily files of the 41 treatments of the experiments, run in one session, were compared
too and agree in every value (they are not kept); so did the five files of one line a run,
`Leaves.OUT`, `Measured.OUT` and `OVERVIEW.OUT`, which are kept.

### What the runs show of DSSAT-CSM

- **`Dapcalc`** changes its argument: a date in `YYYYDDD` form that is not after planting
  becomes its day of the year. Writing the stages to `OVERVIEW.OUT` changes the sowing date of
  the crop that way, and its days after planting print as 365 (the day of the year taken in the
  next year). `Plantrem.OUT` and `Plantera.OUT` give `Dapcalc` the measured anthesis and
  maturity as days after planting, which it takes as days of the year: a maturity 250 days
  after planting on day 289 of 1981 is written as 326 days after planting.
- **The FileA** is read by `READA_Y4K`, which reads `HWAH` as `HWAM`, `BWAH` as `BWAM` and
  `CWAH` as `CWAM`. `CER_Output` then overwrites the leaf number at maturity (`L#SM`) with
  `LNOSM`, the grain N concentration (`GN%M`) with `HN%M` and the vegetative one with `VNCD`:
  they are missing unless those columns are given; the grain N concentration is computed from
  the grain N and the yield, the vegetative one from the canopy N, the grain N, the canopy
  weight and the yield. A canopy N at anthesis (`CNAA`) is taken as that at maturity when the
  FileA has no anthesis date. The unit weight of the grain in mg becomes g; the harvest index in
  % becomes a ratio.
- **The measured anthesis** keeps its value from the run before when there is no FileA: 0 in
  the first run of a session (`Evaluate.OUT` and `OVERVIEW.OUT`).
- **A season that the management module ends** (`ksas8101_harvs_d_trt3`, `ksas8101_wx_end_trt3`)
  gets the note "RUN TERMINATED PREMATURELY (PROBABLY BECAUSE OF MISSING WEATHER DATA)" in
  `OVERVIEW.OUT`, whatever ended it, and no productivity of the resources; the harvest date of
  `Plantsum.OUT` is 9999 999 (the placeholder of a stage not reached). With harvest at maturity
  most of the simulated values are missing.
- **`Plantert.OUT`** reads `Measured.out`, which on a system whose file names are case sensitive
  is not `Measured.OUT`: an empty file. DSSAT writes the heading of the file, in the first run
  of a session with a FileT, and no line.
- **The blank lines of the FileT.** `CER_Output` reads the treatment of a line only from a line
  longer than three characters: a blank line keeps the treatment of the line before, of the run
  before for the blank line after the title. When that is the treatment of the run, the blank
  line is written with the days after planting and sowing of the line before (the date of a
  blank line, -99, gives days of more than three digits, which are not written).
  `KSAS8101.WHT` and `SWSW7501.WHT` end with five blank lines after the lines of their last
  treatment: the run of that treatment writes six such lines, the first before the title of its
  table.
- **The runs after the first of a session** start with the share of the assimilates for the tops
  that the run before ended with (`PTFSS`, see `cropsimpy.crops.cscer.saved`): `PTFD` of the
  daily files before emergence is that value (0.98 in the treatments 2 to 6 of `KSAS8101`).

### Historical comparison notes

`read_observed` returns the lines of the tables of a FileT, not its blank lines: the lines that
DSSAT writes for them (six in the last run of `ksas8101_experiment` and of
`swsw7501_experiment`) are counted by the test and left out of the comparison.

Lines of `OVERVIEW.OUT` in which a number sits on a rounding boundary, the test lists each one:
the yield of `ksas8101_trt3` and `ksas8101_filea_trt3` (and the third run of
`ksas8101_experiment`), 4847.49 kg/ha in cropsimpy and 4848 in DSSAT, in "Product wt" and in the
line of the yield; the evapotranspiration from germination to the end of grain filling of
`ksas8101_trt1` (and the first run of the experiment), 399.45002 mm (399.4 in DSSAT); the
biomass at the beginning of grain filling of `iebr8201_trt3` (and the third run of the
experiment), 3501.4947 kg/ha (3502 in DSSAT); the N uptake of `ksas8101_wther_s_nitl_trt3`,
287.849 kg/ha (287.9); in the experiments, the reserves of `KSAS8101` treatment 4 (1432.5014
kg/ha, 1432 in DSSAT), the water factor of growth of the season of `SWSW7501` treatment 5
(0.2295001, 0.229), the vegetative weight of `RORO7401` treatment 1 (2709.517 kg/ha, 2709), the
N factor of grain filling of `MTBO7701` treatment 1 (0.1954932, 0.196) and its biomass at
anthesis of treatment 4 (4848.5004 kg/ha, 4848). DSSAT holds these values in single precision
and adds them up day after day in single precision: they differ from cropsimpy's by one part in
a million or less, and the other files, which give the unrounded value, agree at the printed
precision.

## The reports of the run (`*_reports/`, `tests/test_mzcer_outputs.py`, `tests/test_generic_outputs.py`)

`OVERVIEW.OUT`, `Evaluate.OUT`, `EnvSum.OUT` and `OUTPUT.LST`, the header of the run and the
warnings and notes of the management modules, of CERES-Maize, of `PLANT` and of the input
module (but its soil and weather routines). The runs are copies of existing reference runs
with every output switched on: in the experiment file only `VBOSE` changed, to `D` (line
`OUTPUTS` of the simulation controls), and DSSAT-CSM found the FileA of the experiment
(`inputs/`) beside it. Each folder keeps the experiment file that was run.

| Folder                                    | From, treatment              | What it exercises |
| ----------------------------------------- | ---------------------------- | ----------------- |
| `ufga8201_trt1_reports/`                  | `ufga8201_trt1/`, 1          | Rainfed, 116 kg N/ha |
| `ufga8201_trt3_reports/`                  | `ufga8201_trt3/`, 3          | Irrigated, 116 kg N/ha |
| `ufga8201_trt4_reports/`                  | `ufga8201_trt4/`, 4          | Irrigated, 401 kg N/ha; also `OUTPUT.LST` |
| `ufga8201_potential_reports/`             | `ufga8201_potential/`, 1     | No water and nitrogen balances (the header and the soil table change); `OUTPUT.LST` |
| `ufga8201_water_trt1_reports/`            | `ufga8201_water_trt1/`, 1    | Water balance only |
| `ufga8201_flood_trt1_reports/`            | `ufga8201_flood_trt1/`, 1    | Flooded field: the crop fails 24 days after planting (`MZ_GRO`); bund records among the irrigations of the header |
| `ufga8201_plant_a_fail_trt1_reports/`     | `ufga8201_plant_a_fail_trt1/`, 1 | The planting window closes (`AUTPLT`): no header, a phase table without days |
| `ufga8201_auto_trt1_reports/`             | `ufga8201_plant_a_trt1/`, 1, with `IRRIG` and `HARVS` = `A` and `HLAST` 82180 | Automatic planting, irrigation and harvest; the harvest window closes before maturity (`AUTHAR`) |
| `iuaf9901_trt4_reports/`                  | `iuaf9901_trt4/`, 4          | Harvest on a date (a line of the header), 11 layers, a crop that matures early (`MZ_GRO`) |
| `ebpl8501_fallow_g_trt4_reports/`         | `ebpl8501_fallow_g_trt4/`, 4 | Fallow: no `OVERVIEW.OUT` nor `EnvSum.OUT`; the line of `Evaluate.OUT` without a header; the warning of `IPRES` and the note of `READA` |
| `ksas8101_trt3_reports/`, `iebr8201_trt3_reports/` | `ksas8101_trt3/`, `iebr8201_trt3/`, 3 | Wheat and barley: the header of `OVERVIEW.OUT` before the part CSCER writes, no `EnvSum.OUT`; `OUTPUT.LST` |
| `*_experiment_reports/` (nine)            | `*_experiment/`, every treatment | The maize experiments that run (`ufga8201`, `brpi0202`, `flsc8101`, `ibwa8301`, `iuaf9901`, `siaz9501`, `siaz9601`, `gagr0201`, `ebpl8501`) as distributed, in one go (`dscsm048 MZCER048 A UFGA8201.MZX`): `Evaluate.OUT` and `EnvSum.OUT` |
| `ufga8201_trt4_csv/`                      | `ufga8201_trt4/`, 4, with `FMOPT = C` too | `EnvSum.csv` and `evaluate.csv` |

```bash
dscsm048 MZCER048 C UFGA8201.MZX 4      # the *_reports folders, one treatment each
dscsm048 MZCER048 A UFGA8201.MZX        # the *_experiment_reports folders
```

**What is compared.** Every line of `OVERVIEW.OUT`, `Evaluate.OUT` and `EnvSum.OUT`, as text,
but the line with the version of DSSAT-CSM and the date and time of the run, which cropsimpy
writes with the version it reproduces (4.8.6.004, branch `-HEAD`, as the reference build
writes it) and the time at which it ran; the data path of the header is written empty, as for
an experiment in DSSAT's working folder. The values of the lines of `Evaluate.OUT` and
`EnvSum.OUT` are also compared, by their header codes, with the dictionaries of
`SimulationResult.evaluate` and `SimulationResult.env_summary`. In the experiments, the line of
each treatment (`simulate(..., run=n)`). For wheat and barley, the lines of `OVERVIEW.OUT` up
to the part that CSCER writes. `OUTPUT.LST`: every file whose rule cropsimpy knows (the
`written` rules of `cropsimpy.core.outputs`) is listed as DSSAT lists it. The warnings and notes
of `AUTPLT`, `AUTHAR`, `FPLACE`, `RPLACE`, `IRRIG`, `TILLAG`, `PLANTS`, `MZPHEN`, `MZ_GRO`,
`READA`, `IPEXP`, `IPSIM`, `IPRES` and `IPPLNT` in `WARNING.OUT` and `INFO.OUT`. The rules of
which of the four files DSSAT writes are checked for maize, wheat, barley, a fallow, `FMOPT = C`
and `VBOSE = 0`.

The measured values are the text of the FileA, as DSSAT copies it (`3847.`, a date given as a
day of the year): the tests read the FileA with `cropsimpy.io.observed.read_observed_text`.
With `read_observed`, which gives numbers and dates, the numbers are the same but their text may
not be (`3847` for `3847.`), and a date given as a day of the year alone is taken in 2000.

**The comma-separated files** (`FMOPT = C`, `Utilities/CsvOuts/`) were compared with the text
files of `ufga8201_trt4`: they hold the same values with all their digits. cropsimpy writes them
(`cropsimpy.io.csvout`); what they carry that the text files do not, and how they are compared
with DSSAT's, is in the section "The comma-separated files" below. `EnvSum.csv` has the names of
the phases in columns `Phase0` to `Phase5` of each line (cropsimpy gives them in `env_summary`).
`Version.OUT` replaces the header of `Summary.OUT` (the version and the date of the run).

**Historical comparison notes.** One value: `BWAMS` of `EBPL8501` treatment 2 in `Evaluate.OUT`, 9913 in
DSSAT and 9912 in cropsimpy. The by-product (stover and senesced leaves, `NINT(BWAM)`) is
9912.499 kg/ha in cropsimpy, and half a kg/ha more in DSSAT's single-precision state.
`OPSTRESS` and the totals of the soil in the header (`INSOIL`) are summed in single precision, as
DSSAT sums them: in double precision a mean temperature of 23.95 and an extractable water of
160.95 mm print on the other side.

**Not produced.** The `INFO` of `TillEvent` (the layers before and after each tillage, which
needs the thickness of the layers on the day, not an argument of `tillevent`); the optional
text after the coefficients of a wheat or barley cultivar in the header (`PLAINTXT`, which the
reader of the cultivar file does not keep); the update of the header in seasonal runs and
sequences (`MULTIRUN`). In a session of several runs DSSAT dates the messages of the input
module with the last day of the run before; cropsimpy dates them zero.

## Seasonal runs, sequences and sessions (`tests/test_runs.py`)

DSSAT-CSM simulates, in one call, a list of runs that its run mode decides (`CSM_Main/CSM.for`):
the seasons of a treatment whose simulation controls ask for several years (`NYERS`, the seasonal
analysis, mode `N`), the components of a crop rotation one after the other (the sequence
analysis, mode `Q`), or several treatments (mode `A`); the yield forecast (mode `Y`) has a
section of its own, "Yield forecast runs". These runs were made with a batch file
(the FileX name left-justified in 92 columns, then `TRTNO RP SQ OP CO` as five `(1X,I6)`
fields; the batch file is in the folder) or from the command line:

```bash
dscsm048 MZCER048 N BATCH.v48      # seasonal
dscsm048 Q BATCH.v48               # sequence (the model of each component from DSSATPRO)
dscsm048 CSCER048 A KSAS8101.WHX   # every treatment in one session
```

The daily files of the long runs are compressed (`.gz`); the test decompresses them. Each season
(or run) of a cropsimpy session is compared with its part of DSSAT's files: every day and every
column of the daily files, matched by year, day and `DAS` (a sequence writes the runs of a
replication as one table), and every value of `Summary.OUT`.

| Folder | Run | What it exercises |
| ------ | --- | ----------------- |
| `ufga8201_seasons_n6/` | `UFGA8201.MZX` with `NYERS = 6`, treatments 1 and 4, mode `N`, measured weather of 1982 to 1987 (`UFGA8301.WTH` to `UFGA8701.WTH` are in the folder) | 12 seasons: the start, the planting, the irrigations and the fertilizer move by a year a season; the soil starts again from the initial conditions. `Summary.OUT` and `RunList.OUT` |
| `ufga8201_seasons_n3/` | The same with `NYERS = 3`, treatment 1 | Every daily file of three seasons, and `OVERVIEW.OUT`, `Evaluate.OUT` and `EnvSum.OUT` |
| `ufga8201_snx_w/` | `dssat-csm-data/Seasonal/UFGA8201.SNX`, treatment 1, mode `N` (only `FNAME` changed to `N`) | DSSAT's seasonal example: 30 seasons of WGEN weather; `Summary.OUT` |
| `dtcm0301_snx_s/` | `dssat-csm-data/Seasonal/DTCM0301.SNX`, treatment 1, mode `N`, with `NYERS = 10` instead of 50 (and `FNAME = N`); the folder's `SOIL.SOL` holds profile `IBSB910015` | DSSAT's seasonal example with SIMMETEO weather; `Summary.OUT` |
| `roro7401_seasons_n/`, `roro7401_seasons_c/` | `RORO7401.WHX` with `NYERS = 2`, treatments 1 and 8 in mode `N`, treatment 8 in mode `C` (`RORO7601.WTH` is in the folder) | Wheat over two seasons: the weather file of 1975 ends on day 245, and the second season ends on its first day, in both modes (see below). `Summary.OUT` and `PlantGro.OUT` |
| `roro7401_seasons_w/` | `RORO7401.WHX` with `NYERS = 3` and `WTHER = W` (WGEN weather from `RORO.CLI` of `inputs/`), treatments 1 and 8, mode `N` | Wheat over three seasons with a crop each: the days after the start of the later seasons, the overview of each season. `Summary.OUT`, `PlantGro.OUT`, `OVERVIEW.OUT`, `Plantsum.OUT` and `Evaluate.OUT` |
| `ebaf1101_sequence/` | `dssat-csm-data/Sequence/EBAF1101.SQX` with `NYERS = 12` and `NREPS = 2` instead of 50 and 15, and the daily outputs on (`OUTPUTS` line); the folder's `SOIL.SOL` holds profile `IBMZ910032` | DSSAT's sequence example: maize and fallow. The soil goes on from one run to the next, the maize leaves its residues to the fallow, the second replication starts again from the soil of the file. `Summary.OUT`, `RunList.OUT`, `INFO.OUT` and five daily files |
| `ksas8101_session_a/` | `KSAS8101.WHX`, mode `A` | Six treatments in one session: what a run keeps from the run before. `PlantGro.OUT`, `N2O.OUT` and `Summary.OUT` |
| `uyle66_sequence_cropgro/soybean_barley/`, `uyle66_sequence_cropgro/soybean_fallow/` | Soybean (Evans) and barley (A.Abiad), and soybean and a fallow, at La Estanzuela from 1966 with `NYERS = 3` (`UYLE6607.SQX`, `UYLE6701.SQX`), mode `Q`; the weather and the soil are those of `website/data` (the weather files with station `UYLE`, `TAV` 16.4 and `AMP` 12.5, and `UY.SOL` as `WI.SOL`) | What CROPGRO keeps while another crop model or a fallow runs: `PlantC.OUT` of the four and of the three soybean seasons, and `Summary.OUT` (`tests/test_sequence_cropgro_memory.py`). The barley of 1969 is harvested on day 288, before the day of the year on which the sequence started (290), so DSSAT-CSM starts a seventh run |
| `uyle_sequence_models/ixim_maize/`, `rice_wheat/`, `sorghum_nwheat/`, `barley_barley/` | Four sequences at La Estanzuela, mode `Q`, with the weather and the soil of `uyle66_sequence_cropgro`: IXIM and CERES-Maize (`UYTS6601.SQX`, from 1966, `NYERS = 2`, `FROPT` 7); rice and wheat (`UYTS8001.SQX`, from 1980, `NYERS = 4`, `FROPT` 7); sorghum and NWheat with CENTURY (`UYTS6603.SQX`, from 1966, `NYERS = 2`); two CROPSIM barleys, the second sown on day 46 (`UYTS6606.SQX`, from 1966, `NYERS = 2`). The genotype files are those of `inputs/` (IXIM with the ecotype file of `inputs/mzixm_corrected/`) | What the models of the other crops keep, or read anew, from run to run (see below): `Summary.OUT`, and `PlantGro.OUT` and `PlantN.OUT` in `reports.zip`, of every run (`tests/test_sequence_model_memory.py`) |

What DSSAT carries from one run (or season) to the next, and cropsimpy reproduces:

- In a sequence (`Q`, and the farm mode `F`), everything of the soil: the soil properties
  (SOILDYN skips its initialization), the soil water and the depth of the managed water table
  (`IPWBAL`, `IRRIG`), the organic matter (`SoilOrg_init`'s branch of crop rotations, which adds
  the residues that the crop of the run before left at harvest, `HRes_Ceres` for maize and
  CSCER's own, and sets the carbohydrate, cellulose and lignin of the fresh organic matter
  again in the proportions of that crop's residues), the ammonium, nitrate and urea, the oxidized
  layer, the gases of the soil layers, the methane buffers, the mulch and its saturation, and
  the soil temperature. Each run starts the day after the run before ended; its dates move to the
  first year that puts its planting (or the harvest of a fallow) on or after that day (`YRDIF`).
  The input module also leaves out the effects of the mulch in a sequence with the CERES organic
  matter (`MEINF = N`, with a warning): the fallow of `EBAF1101` keeps 2205 kg/ha of maize
  residue on the surface that neither intercepts rain nor shades the soil.
- In any session, a few variables that the modules keep and do not initialize: the soil
  temperature of the last day, which the first temperature factor of the nitrification of the
  next run takes; the N2O and NO of the nitrification of the last day, which the integration at
  the start of the next season adds to their cumulative totals (`NOFLC`, `N2ONC` of `N2O.OUT`);
  the variables of CSCER that `CER_Init` does not set (`cropsimpy.crops.cscer.saved`: for
  example the cold hardening, which shows in `TKILL` on the first days of the next crop); the
  methane buffer of the first run; and what `CER_Output` keeps for its evaluation files.
- CROPGRO's variables that neither its `RUNINIT` nor its `SEASINIT` set (`Crgro.carry_over`),
  through the runs of other crop models and through fallows too: DSSAT-CSM calls CROPGRO only
  for its crops, and for a fallow CROPGRO skips its routines. `GROW` computes the respiration
  cost of the seed (`CPFSD1`) at `RUNINIT` with `SDPROR`, which `INCOMP` sets at the start of
  the season: it is that of the last crop that CROPGRO simulated. In
  `uyle66_sequence_cropgro/` the growth respiration of every soybean after the first (`GRAD` of
  `PlantC.OUT`) is that of the `SDPROR` of the soybean of the year before, 4.0474 g/m2/d on day
  31 of 1968 against 4.0484 with none, after a barley and after a fallow alike; no other value
  of the runs depends on it.
- What the CERES models of sorghum and rice keep (`SAVE`), through the runs of other models
  too (`Sgcer.carry_over`, `Ricer.carry_over`): the growth stage and the thermal time of sorghum, which no
  `SEASINIT` sets (`tests/test_sgcer_saved_stage.py`), and the anthesis date (`ISDATE`) and the
  mean temperature of the grain filling (`TSGRWT`) of rice. In `uyle_sequence_models/rice_wheat/`
  the rice of the third run does not germinate: its `ADAT` is that of the rice of the first run
  (1981099, before the start of its own run) and its `HWUM` 0.0218, with a wheat in between.
- The potassium stress of `MZ_CERES` (`KSTRES`), which only CERES-Maize sets: `MZ_IX_GROSUB`
  does not return it, and IXIM writes the `KSTD` of `PlantGro.OUT` with the one that the last
  CERES-Maize of the process left, or zero when none ran. In `uyle_sequence_models/ixim_maize/`
  the `KSTD` of the first IXIM is one over the days since the line before (1.000, 0.333, 0.143)
  and that of the IXIM after a CERES-Maize is 0.000.
- The variables of the module of CSCRP that neither `clear_CRP_First_Trans_m` nor
  `CRP_VarInit`, `CRP_RunInit` and `CRP_SeasInit` set (`cropsimpy.crops.cscrp.saved`). The
  initialization sets the potential area of the first leaf only (`LAPOTX(1)`), and `CRP_Growth`
  that of the leaf after the youngest one. When more than one leaf appears in a day a leaf is
  skipped, and its potential area is that of the CSCRP crop before (zero in the first run of a
  process, in which that leaf and those after it do not grow). In
  `uyle_sequence_models/barley_barley/` the second barley, sown in February, yields 6765 kg/ha
  of tops with the leaves of the first.
- Nothing of the soil is kept by NWheat: `WH_APSIM` and `WH_GROSUB` copy the layers of
  `SOILPROP` on every call (`DLAYR`, `LL`, `DUL`, `SAT`, `WR`, `KG2PPM`, and `BD` in
  `nwheats_fac`), which `SOILDYN` changes when the organic matter of a layer grows or the soil is
  tilled. In `uyle_sequence_models/sorghum_nwheat/` the second wheat (9279 kg/ha of tops) grows
  with layers that are no longer those of the start of its run.
- CSCER's flag of initialization: `CER_Init` sets it at the end of an initialization and
  returns at once, initializing nothing, while it is set; `CER_Growth` clears it on the first day
  the crop is in the field. A season that ends before planting leaves it set, and the next season
  or run starts with the whole state of that crop, its inputs too: in `roro7401_seasons_n` the
  second season of treatment 1 ends on its first day, and the first season of treatment 8 counts
  the N applied of treatment 1 (none), so that its productivity of nitrogen (`DPNAM`, `YPNAM`) is
  -99. `CER_Init` also sets the start of the simulation in `RUNINIT` only: the days after the
  start (`DAS`) of the later seasons of a seasonal run count from the start of the first (370 and
  735 on the planting days of `roro7401_seasons_w`). And in the seasonal, sequence and forecast
  modes `CER_Growth` takes the planting date from CSM.
- In the seasons of a seasonal run, the water balance reads the initial conditions again, in which
  a missing water table is 9999 cm (`DTWTM` of the first line of `SoilWat.OUT`), and the weather
  generator goes on from season to season in mode `N`.
- In the seasons of a seasonal run with measured weather, IPWTH starts a season with the weather
  file named after its year. If that is the file it read last (at the turn of the year in the
  season before), it does not read its station header again, and it takes the records it has in
  memory: in `roro7401_seasons_n` the file of 1975 ends on day 245, the second season (from day
  305) starts with that last record and ends on its first day, when the record of day 305 is not
  found ("Weather record not found", naming `RORO7501.WTH`).
- The header of a run in `OVERVIEW.OUT`: before each season after the first, CSM rewrites the
  number of the run, the start and the weather station (the name of the weather file read last,
  or of the climate file) in it (`MULTIRUN`); `WARNING` does the same before the first warning of
  such a season, and `OPVIEW` (CERES-Maize) on the planting day of any run in the seasonal,
  sequence and forecast modes, with the planting date too, which blanks the first letter of
  `PLANTS/m2` (`ufga8201_seasons_n3`).

These were found by running every FileX of `tests/data` in mode `A` and in mode `C`, one
treatment at a time, and comparing every daily file of DSSAT's two outputs, then the runs of a
cropsimpy session with those of mode `A`: with the carry-overs above, a session differs from
DSSAT only where cropsimpy's single runs differ from DSSAT's, and in flooded runs after the first
of a session, whose methane starts without the buffer of the first run and then follows the
last bits of its inputs (see "Flooded fields and methane").

### Historical comparison notes

- `ufga8201_seasons_n3`: `N2FLD` of `N2O.OUT` on days 175 and 180 of 1984, the denitrification
  of a layer whose water content rounds to the other side (see above).
- `roro7401_seasons_n`: treatment 1 has the difference of its single run on day 185 of 1975 (see
  above). The planting date of the second season, a crop never planted, is that of the management
  module (`OPSUM` writes the `YRPLT` of `LAND`), 1975310.
- `roro7401_seasons_w`: the second season of treatment 1 takes up nitrate from a layer at the
  threshold of uptake on day 189 of 1976 (as treatment 1 of `RORO7401` does in its single run, see
  above): 5 values of `PlantGro.OUT` that day, 2 two days later and the weight of the chaff at
  harvest, and its yield, 3006.35 kg/ha against 3006.5 or more in DSSAT, which shows in
  `OVERVIEW.OUT` (printed 3006 and 3007), `Plantsum.OUT` and `Evaluate.OUT` (the vegetative
  weight). Two more values of `OVERVIEW.OUT` are at a print tie. `Summary.OUT` agrees.
- `ebaf1101_sequence`: the first replication agrees but for print ties of `N2O.OUT`, which is not
  kept. The second leaves DSSAT's on day 329 of 2001 (the maize of its first run, 24 days after
  planting), in the water content of layers 5 and 8 (0.312 against 0.310, 0.291 against 0.293),
  after 85 days that agree at the printed precision; its maize yields 1307 kg/ha against 1308.
  Single precision decides it, at a tie of the rounding of the water content to six decimals
  (found with `WRITE` statements in `WATBAL.for`). On day 328 layer 5 (45 to 60 cm, DUL 0.310)
  drains from 0.315999 to 0.3129995: `SATFLO` takes from it half the water above DUL (`SWCON`
  0.5), 0.0029995. `SATFLO` stores 0.3129995 in single precision as 0.31299949, the nearest
  single-precision number (its change, `SWDELTS`, is -2.999514E-3), and `WATBAL` rounds that to
  0.312999 (`SW * 1.E6` is 312999.47 before `ANINT`); in double precision it is 312999.5, which
  rounds to 0.313000. On day 329 `SATFLO` drains a layer only from DUL + 0.003 = 0.313: in DSSAT
  layer 5 keeps its water, in cropsimpy 0.0015 of it drains through layers 6 and 7 to layer 8
  (0.311880 and 0.291357 at the end of the day in DSSAT, 0.310381 and 0.292853 in cropsimpy). The
  nitrate moves with that water and the maize takes up a little less nitrogen. Until day 328
  the two agree within 4E-6 in every layer, every day of the replication, which starts from the
  same soil and the same generated weather as DSSAT's (`Weather.OUT` agrees on every day of both
  replications). With DSSAT's 0.312999 put into layer 5 at the end of day 328, every value of
  `Summary.OUT`, `PlantGro.OUT`, `PlantN.OUT`, `SoilWat.OUT` and `SoilTemp.OUT` agrees with DSSAT
  through the 12 years of the replication, and `SoilNi.OUT` but for the ammonium and nitrate of
  layer 5 on 13 days from day 144 of 2008: on days 143 and 144 of 2008 that layer holds 0.310001
  in DSSAT and 0.310000 in cropsimpy (one in the sixth decimal, which single precision leaves),
  its DUL, where the water factor of the nitrification (`SOILNI`) drops from 1 to 0.77.
- `ksas8101_session_a`: the daily fluxes of `N2O.OUT` have the differences of the single runs of
  `KSAS8101`; the cumulative nitrification and its gases, which carry over, agree.

DSSAT's seasonal and sequence examples with crops that cropsimpy did not simulate when these runs
were made (soybean, dry bean, peanut, chickpea, cotton, rice, sorghum) are not kept here:
`Seasonal/ITHY7501.SNX` (sorghum),
`UAFD7465.SNX` (rice), `UFGA7805.SNX`, `UFGA7812.SNX`, `UFGA9701.SNX` (soybean), `UFGA9702.SNX`
(soybean, maize, peanut, dry bean; its maize treatment 2 runs), `Sequence/CHWC0012.SQX` and
`CHWC0014.SQX` (cotton, wheat, fallow), `ITHY7501.SQX` (soybean, chickpea), `MSKB8901.SQX` and
`MSKB8902.SQX` (maize, soybean, wheat, with CENTURY), `UFGA7803.SQX` and `UFGA7804.SQX` (soybean,
dry bean). `QUKY1101.SQX` to `QUKY1103.SQX` (wheat, fallow, maize, with CENTURY) stop DSSAT itself
at the fallow, and cropsimpy stops there too (see "The CENTURY organic matter"). All of them were
later run in their own mode, with every output on, and compared with DSSAT-CSM: no value differs.

## The EPIC soil temperature and the DayCent denitrification (`tests/test_options_methods.py`)

Two methods of the `METHODS` line of the simulation controls that no wheat, barley or maize
experiment distributed with DSSAT asks for: the soil temperature of EPIC (`METMP = E`,
`SPAM/STEMP_EPIC.for`, the twelfth value of the line) and the denitrification of DayCent
(`MEGHG = 1`, `Soil/GHG/Denit_DayCent.for`, the thirteenth). The reference runs are variants of
earlier reference runs, written with `Experiment.to_filex` from the experiment file of the folder
named in the table, with the method set on the simulation controls of the treatment (the
`METHODS` line then gains the columns `METMP` and `MEGHG`) and nothing else changed but where
the table says so:

```python
experiment = Experiment.from_filex("ksas8101_trt3/KSAS8101.WHX")
methods = experiment.simulation_control(experiment.treatment(3).sm).methods
methods.metmp = "E"  # and/or methods.meghg = "1"
experiment.to_filex("ksas8101_metmp_e_trt3/KSAS8101.WHX")
```

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 MZCER048 C UFGA8201.MZX 4
dscsm048 MZCER048 N BATCH.v48      # ufga8201_seasons_methods_n3: treatments 1 and 4
dscsm048 CSCER048 A KSAS8101.WHX   # ksas8101_session_methods_a
```

| Folder | Made from | What it exercises |
| ------ | --------- | ----------------- |
| `ksas8101_metmp_e_trt3/` | `ksas8101_trt3`, wheat with the N balance, `METMP = E` | Snow on the soil (up to 5.8 mm), no mulch (the residues are incorporated), the crop does not cover the soil (see below) |
| `ksas8101_water_metmp_e_trt1/` | `ksas8101_water_trt1`, without the N balance | The water balance alone; snow |
| `ksas8101_potential_metmp_e_trt1/` | `ksas8101_potential`, without the water and N balances | No `SoilTemp.OUT`; the water content at the drained upper limit, which grows every day (see below); the decomposition of the organic matter |
| `iebr8201_metmp_e_trt3/` | `iebr8201_trt3`, barley | A mulch on the soil |
| `ufga8201_metmp_e_trt4/` | `ufga8201_trt4`, maize, 16 irrigations | The dry matter of the crop covers the soil (up to 21631 kg/ha); the irrigations make wet days |
| `ebpl8501_fallow_g_metmp_e_trt4/` | `ebpl8501_fallow_g_trt4`, a fallow | No crop |
| `ksas8101_meghg_1_trt3/`, `iebr8201_meghg_1_trt3/`, `ufga8201_meghg_1_trt4/`, `ebpl8501_fallow_g_meghg_1_trt4/` | The same four, `MEGHG = 1` | Wheat, barley, maize, a fallow: 0.00, 0.01, 0.00 and 0.07 kg N/ha denitrified in the season (see below) |
| `ksas8101_flood_meghg_1_trt3/` | `ksas8101_flood_trt3`, `MEGHG = 1` | A flooded field; no denitrification |
| `ksas8101_flood_clarion_meghg_1_trt3/` | The same with the soil of the field changed to `ISUV950008` (Clarion loam, of `IUAF9901`; `ID_SOIL` of `*FIELDS`) | Flooded layers that denitrify: 31 kg N/ha, on 164 flooded days in the top layer |
| `iuaf9901_wt90_meghg_1_trt4/` | `iuaf9901_methane_wt90_trt4`, `MEGHG = 1` | Maize over a water table at 90 cm: 3.3 kg N/ha denitrified, in the layers that the water table fills |
| `ufga8201_metmp_e_meghg_1_trt4/` | `ufga8201_trt4`, both methods | Both |
| `ufga8201_seasons_methods_n3/` | `ufga8201_seasons_n3` (`NYERS = 3`), both methods, treatments 1 and 4 in mode `N` (`BATCH.v48` in the folder; the weather of 1983 and 1984 is that of `ufga8201_seasons_n6`) | Six seasons: the maize of a season covers the soil on the first day of the next, `SOILT_EPIC` goes on from its last call |
| `ksas8101_session_methods_a/` | `ksas8101_session_a`, both methods, mode `A` | Six runs in one session |

The folders keep the experiment file, `Summary.OUT`, `WARNING.OUT` and some of `SoilTemp.OUT`,
`PlantGro.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilNi.OUT`, `N2O.OUT`, `GHG.OUT`, `FloodN.OUT` and
`SoilNBalSum.OUT`; the sessions keep `SoilTemp.OUT` and `N2O.OUT`, compressed. The test compares
every day and every column of the daily files, the 83 values of `Summary.OUT`, the 26 of
`SoilNBalSum.OUT` and every warning (the input module's, written before the run is dated,
without their order: for `EBPL8501` cropsimpy writes the note on the residue applications,
`IPRES`, before that on the soil, `IPSOIL`, and DSSAT after it).

The EPIC soil temperature was also checked inside the routine, with a DSSAT-CSM built with a
`WRITE` statement after the call to `SOILT_EPIC` in the rates of `STEMP_EPIC.for` (the date, the
surface temperature, the dry matter of the crop, the mass of the mulch, the snow, the
irrigation, the rain, the fraction of wet days, the extractable water of the profile, the cover
of the soil, the mean of the five days and the temperature of each layer, `ES17.9`): in the six
EPIC runs of the table and in two more (`KSAS8101.WHX` 6 and `ksas8101_flood_trt3` with
`METMP = E`) every input agrees within a millionth, every layer temperature within 1e-5 of its
value; with DSSAT's water contents, within 2e-6. The DayCent denitrification was checked in the
same way in `ksas8101_flood_clarion_meghg_1_trt3` (a `WRITE` before the end of the layer loop
of `Denit_DayCent.for`: the diffusivity, the CO2 of the decomposition, the nitrate, the
water-filled pore space, the corrected CO2, the factors and the denitrification of each layer
and day): given the same inputs it gives the same denitrification to seven digits.

### What the runs show of DSSAT-CSM

- **What `STEMP_EPIC` reads from `ModuleData`, as the other modules put it.** The mass of the
  mulch, as `SoilOrg` puts it when the season starts and in its integration. The snow, which the
  water balance puts in its rates only with the water balance switched on (zero from its
  `RUNINIT` otherwise). The dry matter of the tops of the crop, which `OPVIEW` puts in the outputs
  of each day: only CERES-Maize calls `OPVIEW`, so the rates of the next day see it, also in the
  first day of the next season of a session; the wheat and barley model never calls it, and its
  crop never covers the soil. The irrigation, which `IRRIG` puts when the season starts and in its
  integration: the routine counts a wet day on the irrigation of the day before.
- **The five-day memory of the surface temperature** gets each day's value twice: `SOILT_EPIC`
  stores it in its first place and then shifts the others, so the first two places hold today's.
- **Without a water balance** the extractable water of the profile is that at the drained upper
  limit, which `STEMP_EPIC` adds again every day without resetting it. DSSAT writes no
  `SoilTemp.OUT`, but the soil temperature drives the decomposition of the organic matter: the
  organic carbon of the soil at the end of `ksas8101_potential_metmp_e_trt1` is 81170 kg/ha,
  against 81213 with DSSAT's method (`OCTAM`).
- **The initial soil water** is read from the temporary file and raised to the lower limit; the
  depths of the layers are those of the first day.
- **`SOILT_EPIC` keeps its mean surface temperature** (`X2_PREV`) from one run of a session to the
  next, and `STEMP_EPIC` warns at the start of every season, with the `ERRKEY` `"EPIC S"` (the six
  characters of `"EPIC STEMP"`).
- **DayCent rarely denitrifies with DSSAT's soils.** The water-filled pore space is the water
  content over the porosity computed from the bulk density (`1 - BD/2.65`), and the saturation of
  a soil file is often far below it: the Haynie silt loam of `KSAS8101` is saturated at 0.275 of a
  porosity of 0.566, a water-filled pore space of 0.49, and the effect of the water-filled pore
  space on the denitrification is zero below about 0.8. The Clarion loam (0.361 of 0.453) and the
  layers that a water table fills do denitrify.
- **The flood does not change the DayCent denitrification.** `Denit_DayCent` would denitrify half
  of the nitrate of a flooded layer a day, but the flood depth it looks at is a local variable that
  it never sets (zero). On day 301 of 1981 of `ksas8101_flood_clarion_meghg_1_trt3`, the first of
  the flood with denitrification in the top layer, the layer denitrifies 22 g/ha, when half of its
  nitrate would have been 12 kg/ha.
- DayCent uses Fortran `REAL` arithmetic to compute denitrification and partition N2 and N2O.
  The tests for `ksas8101_flood_meghg_1_trt3` and `ksas8101_flood_clarion_meghg_1_trt3`
  compare all retained daily values, the seasonal methane emission (`CH4EM`) and the soil N
  balance at the precision DSSAT prints.
- **The minimum of potential denitrification** (0.066 mg/kg) applies to the layers of the top
  30 cm, the layer at 30 cm if at least half of it is above that depth.
- `Denit_DayCent` keeps its results of the last day (`SAVE`) and gives them to the other routines
  when a season starts; they would show with the denitrification switched off (`NSWIT = 6`).

### Historical comparison notes

- **The water content of a layer rounded to the other side than in DSSAT** (see the runs with
  the nitrogen balance): `ksas8101_metmp_e_trt3`, 23 values of `N2O.OUT` and the water factor of
  growth (`WFTD` of `PlantGro.OUT`) on day 112 of 1982 (0.04 against 0.0452); the water used per
  unit of production of `iebr8201_metmp_e_trt3` (`WUPRD`, day 81 of 1983: 1.45 against 1.4449);
  two values of `N2O.OUT` of `ufga8201_metmp_e_trt4`; the soil evaporation of
  `ebpl8501_fallow_g_metmp_e_trt4` on day 146 of 1985 (`ESAA`, `ETAA`: 0.294 against 0.29459); the
  root length density of the fourth layer of `iuaf9901_wt90_meghg_1_trt4` on days 190 and 197 of
  1999 (2.15 against 2.156, CERES-Maize truncates it to three decimals). Every one disappears
  with DSSAT's water contents, set after each day's integration from a DSSAT-CSM built with the
  `WRITE` statement of `WATBAL.for` described above (25, 31, 10, 36 and 33 layer-days).
- **The daily change of the carbon of the humus** (`CO2END` of `GHG.OUT`, see the flooded fields):
  `ksas8101_meghg_1_trt3`, days 52, 53, 84 and 87 of 1982.

### Other runs compared with DSSAT-CSM and not kept

Every daily file of `KSAS8101.WHX` 6 and of `ksas8101_flood_trt3` with `METMP = E`, of
`ksas8101_trt3` with both methods, of `ufga8201_flood_trt1`, `iebr8201_flood_trt3` and
`ufga8201_bund_trt4` with `MEGHG = 1` and of `iuaf9901_methane_wt90_trt4` with `METMP = E`: they
agree but for values of the kinds above (the water content of a layer, the carbon of the humus,
the methane of a flood, and `CH4BLC` of `Methane.OUT`, the balance of the methane module).

## The frequency of the daily outputs (`*_fropt*/`, `tests/test_fropt.py`)

DSSAT-CSM writes its daily files every `FROPT` days, the fourth value of the line `OUTPUTS` of
the simulation controls (10 when it is 0 or blank, 1 with `VBOSE = A` or `D`, 3 for a treatment
without simulation controls). On which days each output routine writes, the first and the last
day included, and which files print means over the days between two lines, is in
`cropsimpy.core.outputs.OutputDays`. The reference runs are earlier reference runs run again with
another `FROPT` and the daily files on: the experiment file of each folder was written with
`Experiment.to_filex` from that of the folder named in the table, with the line `OUTPUTS` of
every level of the simulation controls changed to the `FROPT` of the table, `VBOSE = Y` (which
keeps the frequency) and `OVVEW`, `SUMRY`, `GROUT`, `CAOUT`, `WAOUT`, `NIOUT` and `OPOUT` set to
`Y`, which changes which files DSSAT-CSM writes and how often, not what it simulates; nothing
else was changed but where the table says so.

```python
experiment = Experiment.from_filex("ksas8101_trt6/KSAS8101.WHX")
for controls in experiment.simulation_controls:
    outputs = controls.outputs
    outputs.fropt, outputs.vbose = 5, "Y"
    outputs.ovvew = outputs.sumry = outputs.grout = outputs.caout = "Y"
    outputs.waout = outputs.niout = outputs.opout = "Y"
experiment.to_filex("ksas8101_trt6_fropt5/KSAS8101.WHX")
```

```bash
dscsm048 CSCER048 C KSAS8101.WHX 6
dscsm048 MZCER048 C UFGA8201.MZX 4
dscsm048 MZCER048 N BATCH.v48      # ufga8201_seasons_n3_fropt3
dscsm048 Q BATCH.v48               # ebaf1101_sequence_fropt5
```

| Folder | Made from | `FROPT` | What it exercises |
| ------ | --------- | ------- | ----------------- |
| `ksas8101_trt6_fropt5` | `ksas8101_trt6` | 5 | Wheat, irrigated, with the N balance. The season ends on DAS 261, which CSCER counts as its day 260 and writes as the harvest day; the other files write it at the end of the season |
| `ksas8101_trt3_fropt7` | `ksas8101_trt3` | 7 | Rainfed wheat with a mulch (`Mulch.OUT`) |
| `ksas8101_trt3_fropt0` | `ksas8101_trt3` | 0 | `FROPT = 0`: every 10 days |
| `ksas8101_harvs_d_trt3_fropt5`, `ksas8101_harvs_d_trt3_fropt7` | `ksas8101_harvs_d_trt3` | 5, 7 | The management module ends the season 110 days after planting (DAS 241, CSCER's day 240): `CER_Output` is called once more at the end of the season and writes the last day again (every 5 days) or not at all (every 7) |
| `iebr8201_trt3_fropt4` | `iebr8201_trt3` | 4 | Barley |
| `ufga8201_trt4_fropt3` | `ufga8201_trt4` | 3 | Maize, irrigated: maturity on DAS 130, not a multiple of 3 |
| `ufga8201_trt1_fropt10` | `ufga8201_trt1` | 10 | Maize with water and N stress |
| `ufga8201_harvs_d_irrig_trt1_fropt5` | `ufga8201_harvs_d_trt1`, with the irrigations of level 2 (`MI` 2) and the harvest 105 days after planting instead of 110 (`HDATE` of `*HARVEST DETAILS`) | 5 | The season ends on 1982-162 (DAS 107), the day of an irrigation of 25 mm, before maturity: no line of the crop that day |
| `ksas8101_water_trt4_fropt3` | `ksas8101_water_trt4` | 3 | Without the N balance; the season ends on a multiple of 3 |
| `ufga8201_potential_fropt5` | `ufga8201_potential` | 5 | Potential production |
| `ufga8201_potential_fropt5_a` | `ufga8201_potential`, with `VBOSE = A` | 5 | `VBOSE = A` writes every day |
| `ksas8101_flood_trt3_fropt3` | `ksas8101_flood_trt3` (which had `VBOSE = D`) | 3 | A flooded field: `FloodW.OUT`, `FloodN.OUT` |
| `ebpl8501_fallow_g_trt4_fropt4` | `ebpl8501_fallow_g_trt4` | 4 | A fallow |
| `iuaf9901_drains_wt90_trt4_fropt3` | `iuaf9901_drains_wt90_trt4` | 3 | A water table at 90 cm with tile drains: the lateral flow and the drain flow of `SoilWat.OUT` |
| `ufga8201_seasons_n3_fropt3` | `ufga8201_seasons_n3`, mode `N` (the weather of 1983 and 1984 is that of `ufga8201_seasons_n6`) | 3 | Three seasons |
| `roro7401_seasons_w_fropt5` | `roro7401_seasons_w`, mode `N`, treatment 1 only (`BATCH.v48` in the folder) | 5 | Wheat over three seasons of WGEN weather: CSCER counts its days from the start of the first season |
| `ebaf1101_sequence_fropt5` | `ebaf1101_sequence`, mode `Q`, with `NYERS = 3` and `NREPS = 1`, and `FROPT` 5 in the simulation controls of the maize and 2 in those of the fallow | 5 | A sequence: the maize, then a fallow of ten years (to its harvest date of 2012) |

Each folder keeps the experiment file (and `BATCH.v48`) and, compressed (`.gz`), the daily files
that DSSAT-CSM wrote and cropsimpy produces: `PlantGro.OUT`, `PlantN.OUT`, `PlantGr2.OUT`,
`PlantGrf.OUT`, `SoilWat.OUT`, `ET.OUT`, `SoilTemp.OUT`, `Weather.OUT`, `SoilNi.OUT`, `N2O.OUT`,
`GHG.OUT`, `Mulch.OUT`, `MgmtOps.OUT`, `FloodW.OUT`, `FloodN.OUT`, `SoilWater.OUT` and
`SoilOrg.OUT`; the sequence all but `N2O.OUT`, `SoilWater.OUT` and `GHG.OUT` (their size, and in
`GHG.OUT` the daily change of the carbon of the humus over a fallow of ten years, see below),
`ufga8201_potential_fropt5_a` only `PlantGro.OUT` and `Weather.OUT`, `roro7401_seasons_w_fropt5`
only the four files of the crop and `Weather.OUT`. The test compares every line
of every file: the same days (year, day of the year, days after the start) in the same order, and
every column at the precision DSSAT printed, with the frequency that the output switches give.
`Methane.OUT` is written only with `VBOSE = D`, which makes the frequency 1. For
`ksas8101_flood_trt3_fropt3` the tests check the methane columns in `GHG.OUT` for every
reported interval.

### What the runs show of DSSAT-CSM

- **The days of each file**: every `FROPT` days after the start of the run (`MOD(DAS, FROP) =
  0`); `Weather.OUT`, `ET.OUT`, `SoilTemp.OUT`, `FloodN.OUT` and `MgmtOps.OUT` also the first
  day; `SoilWat.OUT`, `Mulch.OUT`, `FloodW.OUT`, `SoilOrg.OUT`, `Weather.OUT`, `ET.OUT` and
  `SoilTemp.OUT` the last day, at the end of the season, if it is not a multiple of `FROPT`;
  `SoilNi.OUT`, `N2O.OUT`, `GHG.OUT` and `SoilWater.OUT` never the last day for itself. The crop
  writes its planting (sowing) day, and CERES-Maize its day of maturity, CSCER its harvest day.
- **CSCER counts its own days** (`DAS` of `PlantGro.OUT`): one less than the other files in
  `KSAS8101` (day 261 of the season is its day 260), and in a seasonal run from the start of the
  first season. A season that the management module ends gets a line of the crop at its end if
  that day is one of CSCER's: the line of the last day is then written twice
  (`ksas8101_harvs_d_trt3_fropt5`).
- **`ET.OUT` prints means** of every column but the cumulative ones and the evaporation of each
  layer over the days since its line before, which `OPSPAM` adds up in its integration.
- **`SoilWat.OUT` prints the mean depth of the water table** (`DTWT`, `DTWTM`) over the days on
  which there is one; without a water table `DTWT` is the depth of the saturated zone at the
  bottom of the profile, which irrigation changes (`ufga8201_harvs_d_irrig_trt1_fropt5`).
  `OPWBAL` adds the values of the last day to its counters again before
  it writes the line of the end of the season: the irrigation of that day, and its lateral flow,
  count twice (`ufga8201_harvs_d_irrig_trt1_fropt5`: 17 irrigations and 289 mm on 1982-162,
  for 16 and 264).
- **The stresses of CERES-Maize** (`WSPD`, `WSGD`, `NSTD`, `EWSD`, `PST1A`, `PST2A`, `KSTD`):
  `MZ_OPGROW` sets their sums back to zero every day and divides them by the days since its line
  before, so it prints the stresses of the day divided by that number (`ufga8201_trt1_fropt10`:
  a tenth of the day's stress). Its count of days is never set back to zero when a season
  starts, but the first line of a season, on its planting day, has no stress to divide.
- **In a sequence each run counts its days from its own start**, and writes its first day
  where the files write it; DSSAT reads the line `OUTPUTS` in the first run of a sequence only
  (`IPSIM`, modes `F` and `Q`): the fallow of `ebaf1101_sequence_fropt5` writes every 5 days,
  not every 2 as its simulation controls say.

### Historical comparison notes

All the differences are of kinds found with `FROPT = 1`, on days that differ in those runs too:

- **The daily change of the carbon of the humus** (`CO2END` of `GHG.OUT`, see "Flooded fields and
  methane"), on individual days of runs with the N balance, and `CCEQC`, the same
  carbon times 3.67, on day 96 of 1983 of `iebr8201_trt3_fropt4` (138 against 138.51).
- **The water content of a layer rounded to the other side than in DSSAT** (see the runs with
  the nitrogen balance): the denitrification and NO of `N2O.OUT` of `KSAS8101` treatment 3 (the
  days of its run with `FROPT = 1`), of the fallow (14 values) and of `ufga8201_trt4_fropt3` (day
  94 of 1982), and day 175 of 1984 of the seasons.
- **The nitrate uptake of a layer at the threshold of uptake** on day 189 of 1976 in the second
  season of `roro7401_seasons_w_fropt5` (see "Seasonal runs, sequences and sessions"): the chaff
  (`CHWAD` of `PlantGro.OUT`) and the N of the crop (`TNAD` of `PlantN.OUT`) at its harvest.

## Yield forecast runs (`*_forecast*/`, `tests/test_forecast.py`)

The yield forecast mode of DSSAT-CSM (`RNMODE = Y`, `Weather/ModForecast.f90`) simulates the
season of a treatment once for each year of an ensemble, the `NYERS` years before the year of
the start of the simulation: every member has the weather observed up to the day before the
forecast date (`FODAT` of the line `SIMDATES` of the simulation controls) and from that date the
weather of the same days of the year in its year of the ensemble. DSSAT runs it from a batch
file (the model from `DSSATPRO`, `CSCER048` for wheat and `MZCER048` for maize; the batch file is
in each folder):

```bash
dscsm048 Y BATCH.v48
```

DSSAT's example is `dssat-csm-data/YieldForecast/CAPE2002.FCX`: wheat near Petropavl,
Kazakhstan, sown automatically from May 14, 2020, with forecasts from June 1, July 1 and
August 1 (treatments 1 to 3) over the 36 years of 1984 to 2019, on the weather file
`CAPE8437.WTH` (13 379 records with years of two digits, 1984 to August 16, 2020), the soil
`KZ01826030` of `Soil/KZ.SOL` and the cultivar `KZ0001` of `WHCER048.CUL` (in `inputs/`). It asks
for the CENTURY organic matter (`MESOM = P`) and for the leaf photosynthesis (`PHOTO = L`), which
the input module changes to `C` for CSCER with a warning (`IPEXP`). The variants were made with
`Experiment.from_filex(...)`, changed, and `to_filex(...)`; the maize variants moved every date
of `UFGA8201.MZX` (from `inputs/`) by whole years (`date.replace(year=...)`) and added a line
`SIMDATES` (`SimulationDates(fodat=...)`). `FNAME = N` in every variant, so that the outputs
have their usual names.

| Folder | Run | What it exercises | Files kept |
| ------ | --- | ----------------- | ---------- |
| `cape2002_forecast/` | `CAPE2002.FCX` as distributed (`MESOM = P`), treatments 1 to 3 | DSSAT's example, with the CENTURY organic matter: the 108 members. With `FNAME = Y` DSSAT named its summary `CAPE2002.OSU`, kept as `Summary.OUT` | `Summary.OUT`; `CAPE8437.WTH.gz` (the weather file, compressed) and `KZ.SOL` (the profile `KZ01826030`), which the other CAPE folders use too |
| `cape2002_forecast_daily/` | The same, treatment 2 only, with `NYERS = 10` (2010 to 2019) and the daily outputs on (`VBOSE = Y`, `GROUT`, `WAOUT`, `NIOUT` and `OVVEW` = `Y`, `FROPT = 1`) | Every day of ten members with CENTURY | `Summary.OUT`, `PlantGro.OUT`, `SoilWat.OUT`, `SoilNi.OUT` (compressed), `WARNING.OUT` |
| `cape2002_forecast_g/` | `CAPE2002.FCX` with `MESOM = G`, treatments 1 to 3 | The three forecasts over the 36 years in one session: 108 runs. IPWTH reads the file in two batches of up to 10 000 records; the members from 2011 take their weather from the second | `Summary.OUT` |
| `cape2002_forecast_g_daily/` | The same, treatment 2 with `NYERS = 10` and the daily outputs on, as `cape2002_forecast_daily` | Every day of ten members (across the two batches), the reports and the messages | `Summary.OUT`, `PlantGro.OUT`, `PlantN.OUT`, `SoilWat.OUT`, `SoilNi.OUT`, `Weather.OUT`, `Mulch.OUT`, `PlantGr2.OUT`, `PlantGrf.OUT`, `OVERVIEW.OUT` (compressed), `Evaluate.OUT`, `Plantsum.OUT`, `RunList.OUT`, `WARNING.OUT`, `INFO.OUT` |
| `cape2002_forecast_g_branches/` | `CAPE2002.FCX` with `MESOM = G`, five treatments of treatment 1 with a level of simulation controls each (`VBOSE = N`, `GROUT = Y`): a forecast date on the start (January 1, 2020; four years); missing (four years); on August 27, after the weather (four years); a pre-season forecast of 2021 (`SDATE`, the planting window and `HLAST` a year later, forecast date missing, five years: 2016 to 2020); one year of ensemble (July 1, `NYERS = 1`). The second to the fourth are sown from June 18 to 28 | The edges of `ModForecast.f90` (see below) | `Summary.OUT`, `Weather.OUT` (compressed), `WARNING.OUT` |
| `ufga8201_forecast_m/` | `UFGA8201.MZX` moved to 1987, `NYERS = 5`, forecast from April 15, 1987, treatments 1 and 4 | Maize, measured weather of files of one year: the member of each year reads `UFGA82..8601.WTH` (`UFGA8201.WTH` of `inputs/`, the others and `UFGA8701.WTH` of `ufga8201_seasons_n6/`; DSSAT ran with copies in the folder) | `Summary.OUT`, `PlantGro.OUT`, `SoilWat.OUT`, `Weather.OUT`, `OVERVIEW.OUT`, `MgmtEvent.OUT` (compressed), `Evaluate.OUT`, `RunList.OUT`, `WARNING.OUT`, `INFO.OUT` |
| `ufga8201_forecast_g/` | `UFGA8201.MZX` moved to 1984, `NYERS = 2`, forecast from April 15, `WTHER = G`, treatments 1 and 4 | Weather generated beforehand: the observed weather from `UFGA8401.WTH` (`ufga8201_seasons_n6/`), the ensemble from `UFGA8201.WTG` (`inputs/`) and `UFGA8301.WTG` (`dssat-csm-data/Weather/Gen`, in the folder) | `Summary.OUT`, `PlantGro.OUT`, `Weather.OUT`, `OVERVIEW.OUT` (compressed), `WARNING.OUT`, `INFO.OUT`, `UFGA8301.WTG` |
| `ufga8201_forecast_ws/` | `UFGA8201.MZX` moved to 1987, `NYERS = 5`, forecast from April 15 with WGEN (`WTHER = W`, treatment 1) and SIMMETEO (`S`, treatment 4, its own level), and with WGEN from the start (forecast date February 25, the start; treatment 2, its own level) | The weather generator in a forecast, from `UFGA.CLI` (`inputs/`); the observed weather from `UFGA8701.WTH` | `Summary.OUT`, `Weather.OUT`, `OVERVIEW.OUT` (compressed), `WARNING.OUT`, `INFO.OUT` |

The test runs the treatments of each batch file in one `Session("Y")` and compares every value of
`Summary.OUT` (with the run, the treatment and the member, `P#`), every day and every column of
the daily files kept (one table per member), `OVERVIEW.OUT` line by line, `Evaluate.OUT` and
`Plantsum.OUT` value by value, the events of `MgmtEvent.OUT`, `RunList.OUT`, and the messages of
`WARNING.OUT` and `INFO.OUT` routine by routine (with the file that a message names left out:
DSSAT gives the path where it found it, cropsimpy the path it read it from). A forecast date
before the start (`CAPE2002.FCX` with `FODAT` on December 1, 2019) stops DSSAT ("Forecast date is
before start of simulation date.", error key `FORCST` in `ERROR.OUT`): the test checks the
`ValueError`.

### What the runs show of DSSAT-CSM

- **The members.** Each member is a run (`RUNNO` goes on across the treatments of the batch file)
  and a replication (`REPNO`, the `P#` of `Summary.OUT`, from 1 in each forecast); `MULTI`
  stays 0 (1 with one year of ensemble), so every member is a first season for the modules:
  the dates of the operations do not move, and the warnings of the initialization of the soil
  organic matter (`SOLORG`) come in every member. The start, the planting and the operations
  are those of the forecast year. The input module runs once a forecast (the `IPEXP` warning of
  `PHOTO`), `RunList.OUT` has one line with the number of years, CSM rewrites the header of each
  member (`MULTIRUN`) and OPVIEW that of each maize member on its planting day. `MgmtEvent.OUT`
  has the header of the run in the first member only (`MgmtOps`: `INDEX('FQNY',RNMODE) <= 0 .OR.
  RUN == 1`). `WYEAR` of `Summary.OUT` is the year of the member, and `WSTA` the weather file it
  read last: `CAPE8437`, `UFGA8201` to `UFGA8601` (the files of one year, and the `.WTG`), or
  `UFGA.CLI` with the generator. `Weather.OUT` gives in `WDATE` the day of the ensemble whose
  weather the day takes.
- **The weather of the season** is read once, in the first member of each forecast
  (`FCAST_STORE`): IPWTH reads the station header of the file again for it (its `INFO` note), and
  checks the records then (the radiation below 1 MJ/m2 of January 2, 2020 is written once,
  dated with the start). The ensemble re-reads the station header in its first member too. The
  day before the start takes the record of that day; with a file of one year that starts on
  January 1, IPWTH would take the last record of the file.
- **The ensemble** is the `NYERS` years before the forecast year. On the forecast date a member
  takes the same day of the year of its year, and then the next days of that year: when the
  forecast year is a leap year and the member's is not (or the other way round), the member
  takes its weather one calendar day off (`CAPE2002`: July 1, 2020 is day 183, which is July 2
  in 2010). The generator (`W`, `S`) is seeded in the first member of each forecast and is not
  called before the forecast date: from it, `WGEN` goes on from where the first day left it,
  catching up a month at a time.
- **The edges.** A missing forecast date is the day after the last record of the weather file
  (August 17, 2020); if that is before the start, the forecast date is the start, with the
  warning `FORCST` ("Pre-season forecast."). In this mode IPWTH looks for the record of a day
  without checking the dates before it, and a day that the file lacks keeps the weather of the
  day before: a forecast date after the weather repeats the last record (August 16) from August
  17 to the forecast date, and the member of 2020 of the pre-season forecast repeats it to the
  end of the season (with its 0.7 mm of rain a day). Past the end of a file of fewer than 10 000
  records the run stops (errors 10 and 30 of `WeatherError` stop DSSAT in this mode). With a
  forecast date on the start, the weather of the day before the start is that of the member's
  year.
- **The methods of the weather.** `M` reads the ensemble from the same file (a long file) or from
  the file of each year (IPWTH writes the year of the member in the name of a file of one
  season); `G` reads the observed weather from the `.WTH` of the forecast year and the ensemble
  from the `.WTG` of each year, whose names the input module and IPWTH build in the same way; `W`
  and `S` read the observed weather from the `.WTH` and generate the rest. The input module also
  checks that the `.WTG` of the forecast year exists (`UFGA8401.WTG`), which no member reads.

- **The files of the weather.** The forecast looks for the last day of the observed weather in the
  first seven columns of its records, whatever its dates have: a file of five digits gives its
  last date only if its next columns are blank, and otherwise a number of a year far away or none
  (a pre-season forecast, or the end of the program). The number of digits of the dates of every
  file is that of the file that the input module opened for the weather method of the experiment:
  the climate file (`W`, `S`) has no dates, so that an observed file with dates of seven digits
  has no record of any day and the program stops, and with `G` the observed weather is read with
  the digits of the `.WTG`. If the observed file ends before the day that IPWTH looks for, the
  reading of the next treatment goes on from there.
- **The first member** alone writes the messages of the start of a run (`RUNINIT`), and its
  coordinates in `Summary.OUT` are those of the observed weather; the others have those of the
  file of their weather. The forecasts of `session_controls/` have these cases.

### Forecast regression checks

The daily forecasts for July 2020 match the archived `SoilNi.OUT` nitrate
leaching values with both organic matter models. The CENTURY run also
matches the previously discrepant `AWAD` and `PARUD` values during grain
filling. The tests compare the Gainesville forecasts with generated weather
against `PlantGro.OUT` and `OVERVIEW.OUT`, including stress, biomass and ET
at the printed precision.

### Other runs compared with DSSAT-CSM and not kept

In the folders above, the daily files that are not kept were compared too: `ET.OUT`,
`SoilTemp.OUT`, `N2O.OUT`, `GHG.OUT`, `SoilWater.OUT` and `Measured.OUT` of
`cape2002_forecast_g_daily`, and every daily file of the three maize forecasts. They agree but
for differences of the kinds of the single runs: `ETAA` of `ET.OUT` on day 155 of 2020 in every
member (0.7444 against 0.745), which treatment 2 of `CAPE2002.FCX` run alone in mode `C` with the
observed weather has too; values of `N2O.OUT` in most members (5 in that run alone); `CO2END` of
`GHG.OUT` in the maize; and the stress factor of photosynthesis of the first member of
treatment 2 of `ufga8201_forecast_ws` on day 102 of 1987 (`WSPD`, 0.1175 against 0.117). The NO
pulse of the first rain on a dry soil (`nox_pulse`) compared the rain with 0.1 mm in double
precision: a day of generated rain of 0.1 mm (a `REAL`, 0.10000000149) started a pulse that DSSAT
does not start, in the fourth member of treatment 1 of `ufga8201_forecast_ws`; it compares in
single precision now (`cropsimpy.soil.ghg`).

## The site of a run in `Summary.OUT` (`tests/test_summary_site.py`)

A line of `Summary.OUT` starts with the identifiers and the site of the run (format 500 of
`OPSUM`): `RUNNO TRNO R# O# P# CR MODEL EXNAME TNAM FNAM WSTA WYEAR SOIL_ID XLAT LONG ELEV`.
cropsimpy gives them in `Summary.site` (`cropsimpy.crops.summary.SiteData`). The test compares
them with the `Summary.OUT` files of existing reference runs, as values (read by their fixed
widths, `cropsimpy.io.out.read_summary_text`) and as the text of the first 150 characters of the
line (`site_text`); no run was added:

| What | Folders |
| ---- | ------- |
| Wheat, barley, maize, a fallow | `ksas8101_trt3`, `iebr8201_trt3`, `ufga8201_trt4`, `ebpl8501_fallow_g_trt4` |
| Generated weather (`W`, `S`), with the coordinates of the field or of the climate file; a `.WTG` file | `ufga8201_wther_w_trt1`, `ufga8201_wther_s_trt1`, `ksas8101_wther_s_nitl_trt3`, `iebr8201_wther_w_mwcz_trt1`, `ufga8201_wther_g_trt1` |
| The last treatment of each experiment that cropsimpy runs (its line of the run in mode `A`) | the 14 `*_experiment` folders of the maize, wheat and barley experiments |
| Seasonal runs (one weather file a season, WGEN and SIMMETEO weather) | `ufga8201_seasons_n6`, `ufga8201_snx_w`, `dtcm0301_snx_s`, `roro7401_seasons_n`, `roro7401_seasons_c`, `roro7401_seasons_w` |
| A sequence (maize and fallow, two replications, WGEN weather) | `ebaf1101_sequence` |
| A session of six treatments | `ksas8101_session_a` |
| Forecasts: the weather year of each member of the ensemble | `ufga8201_forecast_m`, `ufga8201_forecast_ws`, `ufga8201_forecast_g`, `cape2002_forecast_g` |

Where `OPSUM` takes each value: the run (`CONTROL % RUN`); the treatment, the rotation component
and the option of the treatment line of the temporary file (`N`, `R`, `O` of the experiment
file; `R#` is 0 in `SIAZ9501`, whose treatments say so); the replication (`CONTROL % REPNO`); the
crop and the model of the run (`CRGRO048` for a fallow); the first eight characters of the
experiment code; the first 25 of the treatment name (of the component in a sequence); the field
and the soil of the field (those of the first run in a sequence, whose later runs read no field);
the weather station, the name of the weather file of the season as the weather module puts it
when the season starts (the climate file with generated weather, the `.WTG` file; in a sequence
the file read last, as the weather module returns at once in the runs after the first); the year
of the weather of the season (`WYEAR` of `WEATHR`: of the start of the simulation, or of the
member of the ensemble in a forecast); and the latitude, longitude and elevation as
text, as the modules put them in `ModuleData`. The input module puts those of the field
(`IPFLD`) when the coordinates are valid (a latitude within 90 degrees, a longitude within 180,
not both zero), the elevation when it is above -99 (without valid coordinates, also not zero);
`-99` otherwise. When the season starts, the weather module puts those of the station header of
the weather file it read (`IPWTH`, under the same rules, the text of the first word of each
column) or of the climate file (`WGENIN`, `SIMMIN`: the numbers written `F9.4` and `F6.0`,
`16.4700`, `823.`) for what the field did not give, and they stay from one run to the next. So
the field of `UFGA8201`, whose experiment file has the latitude and the longitude swapped, gives
`-82.3689` and `29.638`; `IBWA8302.WTH` gives `21.00`, `-158.00` and an elevation of `-99`;
`FLSC8101.WTH` an elevation of `0`; `MTBO7701.WTH` `-109.0`. cropsimpy keeps the text that the
readers of the experiment file and of the weather file read (a number of an object built in
Python, or changed after it was read, is written in its shortest form). Every value of every run
agrees.

## The comma-separated files (`*_csv_*/`, `tests/test_csv_outputs.py`)

With the output switch `FMOPT = C` DSSAT writes comma-separated files instead of the text files of
the same routines (`Utilities/CsvOuts/`). cropsimpy writes them from its results
(`cropsimpy.io.csvout.write_csv`). The reference runs are variants of earlier reference runs,
written with `Experiment.to_filex` from the experiment file of the folder named, with `FMOPT = C`
and `VBOSE = D` (every daily file every day) on the simulation controls of the treatment, and
nothing else changed but where the table says so:

```python
experiment = Experiment.from_filex("ksas8101_trt3/KSAS8101.WHX")
outputs = experiment.simulation_control(experiment.treatment(3).sm).outputs
outputs.fmopt, outputs.vbose = "C", "D"
experiment.to_filex("ksas8101_csv_trt3/KSAS8101.WHX")
```

```bash
dscsm048 CSCER048 C KSAS8101.WHX 3
dscsm048 CSCER048 A KSAS8101.WHX   # ksas8101_csv_session_a: every level of simulation controls
dscsm048 MZCER048 A EBPL8501.MZX   # ebpl8501_csv_session_a
dscsm048 Q BATCH.v48               # uyle8001_csv_sequence, uyle8002_csv_sequence: both components
dscsm048 A UFGA8201.MZX            # ufga8201_csv_ixim_then_maize, ..._maize_then_ixim: no model
dscsm048 MZCER048 A UFGA8201.MZX   # ufga8201_csv_then_text, ufga8201_csv_text_csv
```

| Folder | Made from | What it exercises | Files kept |
| ------ | --------- | ----------------- | ---------- |
| `ksas8101_csv_trt3/` | `ksas8101_trt3`, wheat with N | Every file of CSCER (`plantgro`, `plantn`, `plantgr2`, `plantgrf`, `evaluate`) and of the soil | 13 files, all but `n2o.csv` |
| `iebr8201_csv_trt3/` | `iebr8201_trt3`, barley | The files of CSCER | `plantgro`, `plantn`, `plantgr2`, `plantgrf`, `evaluate`, `summary` |
| `ufga8201_csv_trt4/` | `ufga8201_trt4`, maize with N | Every file of CERES-Maize, `OPSUM` and the soil | 13 files |
| `ufga8201_water_csv_trt1/` | `ufga8201_water_trt1`, water only | `plantn.csv` of zeros, no N files | `plantgro`, `plantn`, `et`, `soilwat`, `soiltemp`, `summary`, `EnvSum`, `evaluate` |
| `ebpl8501_fallow_csv_trt4/` | `ebpl8501_fallow_g_trt4`, a fallow | No file of the crop but `evaluate.csv` | `evaluate`, `summary`, `soilwat`, `et`, `soilni`, `soilorg`, `mulch` |
| `ksas8101_flood_csv_trt3/` | `ksas8101_flood_trt3`, a flooded field | The evaporation of the flood in `et.csv` | `et`, `soilwat`, `summary`, `plantgro` |
| `ufga8201_mesev_s_csv_trt4/` | `ufga8201_trt4`, `MESEV = S` | The evaporation of each layer | `et`, `summary` |
| `iuaf9901_mesev_s_csv_trt4/` | `iuaf9901_trt4`, `MESEV = S` | 11 soil layers: the tenth columns (`ES10D`, the sum of layers 10 and 11; `NI10D`, `TS10D`, `SW10D`, `NDN10`...) | `et`, `soilni`, `soiltemp`, `soilwat`, `n2o`, `plantgro`, `summary` |
| `ufga8201_csv_fropt3_trt4/` | `ufga8201_trt4`, `VBOSE = Y`, `FROPT = 3`, `CAOUT = Y` | The daily files every three days, with the means of `OPSPAM` | `et`, `mulch`, `n2o`, `soilwat`, `plantgro`, `soilorg`, `summary` |
| `ksas8101_csv_session_a/` | `inputs/KSAS8101.WHX`, mode `A` | Six runs in one file | `summary`, `evaluate`, `mulch` |
| `ksas8101_century_csv_trt3/` | `inputs/KSAS8101.WHX` with `MESOM = P`, `VBOSE = D` and the output switches on, treatment 3 | The pools of CENTURY (`somlitc.csv`, `somlitn.csv`) and its `soilorg.csv` | `somlitc`, `somlitn`, `soilorg` |
| `ebpl8501_csv_session_a/` | `inputs/EBPL8501.MZX`, mode `A` | Two runs of maize and then two fallows (CROPGRO): the files of the crop of a session, by the crop model of its last run | none (`OUTPUT.LST`) |
| `uyle8001_csv_sequence/`, `uyle8002_csv_sequence/` | `uyle80_sequence/UYLE8001.SQX` and `UYLE8002.SQX`, mode `Q` | Soybean, or maize, and then wheat (CSCER): the same in a rotation | none (`OUTPUT.LST`) |
| `ufga8201_csv_ixim_then_maize/`, `ufga8201_csv_maize_then_ixim/` | `inputs/UFGA8201.MZX`, treatments 1 and 2, each with a level of simulation controls that names its model (`MZIXM048` with `inputs/mzixm_corrected/MZIXM048.ECO`, and `MZCER048`), mode `A` | The lines of IXIM in the files of CERES-Maize, and no file of the crop when the session ends with IXIM | `evaluate`, `plantgro`, `plantn` of the first (`OUTPUT.LST` of both) |
| `ufga8201_csv_then_text/`, `ufga8201_csv_text_csv/` | `inputs/UFGA8201.MZX`, treatments 1 and 2, or 1 to 3, each with a level of simulation controls that has its `FMOPT` (`C` and `A`; `C`, `A` and `C`), mode `A` | A session writes its comma-separated files only when its last run has `FMOPT = C` | none (`OUTPUT.LST`) |

Each folder keeps the experiment file, `OUTPUT.LST` and the files of the last column (the daily
ones compressed, `.csv.gz`).

**What is compared.** The header line, the number of lines and of fields of every line, and every
field: the identifiers of the runs, the integers and the texts as text; the real values, which
DSSAT writes with the nine significant digits of their single-precision value (`G0`), at the
precision of the text file of the same routine (the decimals of its format, and a part in ten
thousand): cropsimpy computes in double precision, and the further digits differ (a stress factor
of 1 - 0.99999988 is 1.2e-7 in DSSAT and zero in cropsimpy). About 70% of the values are the same
text (53% to 86% by run). The format `g0` was checked against gfortran 13 (a program that writes edge
values), and on every real value of the files kept: written again from its single-precision value
it is the same text. `OUTPUT.LST` of each run, and the rules of `cropsimpy.core.outputs`.

**What the runs show of DSSAT-CSM.**

- With `FMOPT = C` the routines that write a comma-separated file do not write their text file:
  `SoilWat.OUT`, `SoilTemp.OUT`, `ET.OUT`, `SoilNi.OUT`, `N2O.OUT`, `Weather.OUT`, `Mulch.OUT`,
  `SoilOrg.OUT`, the `PlantGro.OUT` and `PlantN.OUT` of CERES-Maize, and `OPSUM`'s
  `Summary.OUT` (`Version.OUT` instead), `Evaluate.OUT` and `EnvSum.OUT`; nor `SoilWater.OUT`,
  which has no comma-separated file. CSCER writes its text files too. `GHG.OUT`, `Methane.OUT`,
  the balances, `MgmtOps.OUT`, `MgmtEvent.OUT`, `FloodW.OUT`, `FloodN.OUT` and `SoilDyn.OUT` are
  written as usual. `OUTPUT.LST` lists the comma-separated files but `EnvSum.csv`.
- The files are written at the end of the session, from the lines of every run. Their headers
  name the soil layers by the largest number of layers of the runs (at least 4 and at most 10 in
  most files; every layer in `et.csv` and `n2o.csv`, the tenth being the sum of the others in
  `et.csv`); the lines have the layers of their run. The files of the crop are those of the crop
  model of the last run: a session that ends with a fallow writes no `plantgro.csv`, and the
  lines of the maize before it are lost. The header of `evaluate.csv` of `OPSUM` has the headings
  of the last run and is padded to 700 characters.
- The routine that writes a text file of the crop adds the lines of its run to a list of its own,
  and `CsvOutputs` writes the lists of the crop model of the last run (`CSV_LIST_OF_MODEL` and
  `CSV_CROP_LISTS` of `cropsimpy.core.outputs`). IXIM runs in `MZ_CERES`: `MZ_OPGROW` and
  `MZ_OPNIT`, which CERES-Sorghum calls too, keep its lines with those of CERES-Maize, and
  `OPSUM` keeps the evaluation of every model that does not write its own. So a session of IXIM
  and then CERES-Maize has the lines of both in `plantgro.csv`, `plantn.csv` and `evaluate.csv`
  (`ufga8201_csv_ixim_then_maize`, every line and every digit of them), also when the run of
  CERES-Maize adds none (`GROUT = N`, `OVVEW = N`); `CsvOutputs` has no lists for IXIM, CSCRP and
  NWheat, and only the `plantgro.csv` of CERES-Rice, so a session that ends with IXIM writes no
  file of the crop (`ufga8201_csv_maize_then_ixim`). `OUTPUT.LST`, which `OPNAMES` writes after
  them, lists the files of the crop that the session wrote: not the `plantgro.csv` that the
  maize of `ebpl8501_csv_session_a` would have left had the session ended with it, nor the
  `plantc.csv` of the soybean of `uyle8001_csv_sequence`. In a rotation (mode `Q`) the output
  switches are those of its first component.
- `LAND` calls `CsvOutputs` when the session ends, and only with `FMOPT = C` in the last run.
  A run with `FMOPT = C` and then one with `FMOPT = A` (`ufga8201_csv_then_text`) leave no
  comma-separated file at all, not even `summary.csv`: the lines of the first run are lost,
  and it has no text file either. With a third run that has `FMOPT = C`
  (`ufga8201_csv_text_csv`) the files have the lines of the first and of the third.
- `G0` writes nine significant digits, the trailing zeros kept, an exponent below 0.1 and from
  10^9 (`0.600464344E-1`); the integers that the routines round (`NINT`) and the texts as they
  are, with their blanks (`TNAM` in 25 characters, the coordinates right-justified in 15, the
  `A6` and `A8` values of `Csopline` and of `Evaluate.OUT`); the blanks of the whole line on its
  left are removed, which takes those of the first value of a line of `evaluate.csv`.
- The identifiers: `ROTNUM` of the daily files is `CONTROL % ROTNUM`, 0 but in a sequence; the
  daily files of CSCER have `TN RN SN ON REP CN` under the header `TRTNUM ROTNUM REPNO ON REP CN`.
- `n2o.csv` has a line every day, also with `FROPT` > 1 (`OpN2O` writes it outside the test of
  the frequency); `mulch.csv` has not the last day that `OPMULCH` adds to `Mulch.OUT` at the end
  of the season.
- `somlitc.csv` and `somlitn.csv` are written by `OPSOMLIT_C` in the block of its N file: both
  need the N outputs (`NIOUT`) and the N balance, whatever the carbon outputs. `CsvOutSomC`
  writes the metabolic litter C of the top five layers and the structural litter C of the profile
  and of the five layers as `REAL`s (it passes `MET`, `TSTRUCC` and `STR`, not their `NINT`), and
  its format has one item more than its values: every line of `somlitc.csv` ends with a comma.
  Its header names the columns `SCS20D`, `C%20D`, `L%20D`, `SC5D`... where `SOMLITC.OUT` has
  `SC%20D`, `SL%20D`, `SC5+D`, and that of `somlitc.csv` begins `RUN,EXP,TR,RN,REP`.

**What only the comma-separated files hold** (and cropsimpy keeps in
`SimulationResult.csv_values` when one is asked for, or derives from the records):

- `et.csv`: the root water uptake (`TRWUD`, `TWUPD`) and the evaporation of each layer also with
  `MESEV = R`, whose layers evaporate nothing (zeros: the method of Ritchie takes the evaporation
  from the top layer without them); the crop coefficients over the reference evapotranspiration
  also when it is -99 (with the methods that are not ASCE's), which `ET.OUT` writes as -99; the
  means over the days of a line, as `OPSPAM` sums them.
- `soilwat.csv`: the real values of the water in the profile, the extractable water (in cm), the
  runoff, the drainage, the rain, the irrigation and the depth of the water table, which
  `SoilWat.OUT` rounds, and a depth of zero on the line of the initial conditions.
- `summary.csv`: the identifiers and the site; the values before `PrintText` and `PrintFlex` (a
  productivity of zero, for a crop without yield, that `Summary.OUT` writes -99, and the
  environment of the season of `OPSTRESS`), the economic yield unrounded.
- `EnvSum.csv`: the values of the five phases as `OPSTRESS` sent them (also those that are not
  positive, -99 in `EnvSum.OUT`), and the names of the phases.
- `evaluate.csv`: the crop group (`CG`, the last two characters of the experiment code, part of
  `EXCODE` in the text file), in a column of its own.
- `soilni.csv` has always ten layers: those that `SoilNi.OUT` prints (at least 4, at most 10; with
  ten or more `SoilNi.OUT` prints the tenth too, as `NI10`), then `-99`. No value is only there.
- Lacking from them: `n2o.csv` names `N2OGED`, `N2GED`, `NOGED` `N2OED`, `N2ED`, `NOED`;
  `soilni.csv` has no `NT1D`..., `NURTD`, `TDNC`; `soilwat.csv` no `DTWTM`, `LATFC`, `ROSD`;
  `weather.csv` no `OZON7`, `WDATE`.

The CSV comparisons include the seasonal methane emission (`CH4EM`) in the summary of
`ksas8101_flood_csv_trt3`. The single-run and session tests require an empty list of
differences at the precision used by the CSV comparison.

**Not produced.** The comma-separated files of the crop models that cropsimpy does not have
yet.

### The comma-separated files of CROPGRO (`crgro_csv/`, `tests/test_crgro_csv.py`)

OPGROW writes `plantgro.csv`, `plantn.csv` and `plantc.csv` with `FMOPT = C` (`CsvOut_crgro`,
`CsvOutPlNCrGro`, `CsvOutPlCCrGro`) and OPETPHOT `etphot.csv` (`CsvOutETPhot`). Six runs of
example experiments, unmodified but for the format, were made with the unmodified executable
in mode A (every treatment in one session). Each folder of `crgro_csv/` keeps the experiment
files that were run, DSSAT's `OUTPUT.LST` and every comma-separated file that DSSAT wrote
(`csv.zip`):

| Folder | Experiment | Runs | Files | Fields | What it adds |
| --- | --- | ---: | ---: | ---: | --- |
| `soybean` | UFGA7801.SBX | 2 | 15 | 94,057 | The leaf photosynthesis (`etphot.csv`) |
| `soybean_fropt3` | UFGA7801.SBX with `FROPT = 3` | 2 | 15 | 44,143 | The means of the stresses of OPGROW and of the ratios of OPSPAM over three days |
| `canola` | NOTH1201.CNX | 4 | 17 | 247,772 | CENTURY (`somlitc.csv`, `somlitn.csv`) |
| `cotton` | GACM0401.COX | 2 | 15 | 99,318 | The lint (`LIWAM`, `LINTP`) |
| `tomato` | UFBR9401.TMX | 1 | 9 | 18,396 | No water balance; a treatment 4 that is the first of its file |
| `peanut` | GHWA0305.PNX | 8 | 19 | 534,776 | Pests, phosphorus (`plantp.csv`, `soilpi.csv`) and CENTURY |

The test runs each experiment in one session and requires every file to be the text that
DSSAT wrote: the header, the number of lines and every field of every line, the reals with the
nine significant digits of their single-precision value (1,038,462 fields in 19 runs, with no
tolerance); that cropsimpy writes those files and no other; and that `OUTPUT.LST` is DSSAT's.

What the runs show of DSSAT-CSM:

- `plantgro.csv` of CROPGRO has two columns that `PlantGro.OUT` has only for cotton, the lint
  and its percentage (`LIWAM`, `LINTP`: zeros in the other crops), and writes the root length
  (`RLAD`) and the senesced matter (`SNW0C`, `SNW1C`) as `REAL`s where the text file has their
  `NINT`. `plantn.csv` has the columns of `PlantN.OUT` up to `SNN1C` (not `RNAD`, `SHNAD`,
  `FRN%D`, `FRNAD`). `etphot.csv` and `plantc.csv` have those of their text files, and the
  lines of the same days.
- The treatment of a daily line is `CONTROL % TRTNUM`: in mode A, the position of the
  treatment in the experiment file, not its number. The only treatment of UFBR9401.TMX,
  number 4, is `1` in the daily files and `4` in `summary.csv` and `evaluate.csv`, which take
  the number of the treatment line.
- With `FMOPT = C` OPGROW and OPETPHOT do not write `PlantGro.OUT`, `PlantN.OUT`,
  `PlantC.OUT` and `ETPhot.OUT`. `Pest.OUT`, `FreshWt.OUT`, `PlantNBal.OUT`, the balances and
  `SOMLITP.OUT` (the organic phosphorus of CENTURY, which has no comma-separated file) are
  written as text.
- `summary.csv` of a run without the water balance has zeros in `ETCP`, `ESCP` and `EPCP`
  (the sums of OPSTRESS), where `Summary.OUT` has -99.
- Three sums that only these files show to the last digit are `REAL` in DSSAT: the rain of the
  season (`CPRED` of `weather.csv`: `CPRED + RAIN`), the soil, mulch and flood evaporation
  over the reference evapotranspiration (`KEAA` of `et.csv`: `(ES+EM+EF)/REFET`) and the
  ratios of each day that OPSPAM averages when `FROPT` is above 1.

To regenerate them (`DATA` and `CSM` as above; for `soybean_fropt3` the `sed` also changes
`FROPT` from 1 to 3):

```bash
for run in "Soybean SB UFGA7801 soybean" "Canola CN NOTH1201 canola" "Cotton CO GACM0401 cotton" \
        "Tomato TM UFBR9401 tomato" "Peanut PN GHWA0305 peanut"; do
    set -- $run
    work=$(mktemp -d)
    sed '/^@N OUTPUTS/{n;s/A\(\r\?\)$/C\1/}' "$DATA/$1/$3.${2}X" > "$work/$3.${2}X"
    cp "$DATA/$1/$3.${2}A" "$DATA/$1/$3.${2}T" "$work/" 2>/dev/null
    docker run --rm --network none --user "$(id -u):$(id -g)" \
        -v "$DATA:/data:ro" -v "$work:/work" \
        dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 CRGRO048 A "$3.${2}X"
    python tests/reference/crgro_crops.py "$work" --csv "$4" "$2"
done
# soybean_fropt3:
#   sed '/^@N OUTPUTS/{n;s/A\(\r\?\)$/C\1/;s/^\( *[0-9]* OU  *[A-Z]  *[A-Z]  *[A-Z]  *\)1 /\13 /}'
```

### The by-product of `summary.csv` and the files of rice (`gagr0201_csv_summary/`, `pulu0001_csv_files/`)

Every comma-separated file of the experiments of the new crop models and of CERES-Maize was
compared with DSSAT-CSM v4.8.6.4 (`FMOPT = C`, `dscsm048 <MODEL> A <experiment>`, every cell
with the nine digits of its `REAL`). Two differences are kept as tests:

- `gagr0201_csv_summary/` (`tests/test_csv_byproduct.py`): `GAGR0201.MZX` with `FMOPT = C`,
  and the `summary.csv` and `OUTPUT.LST` that `dscsm048 A GAGR0201.MZX` wrote for its six
  treatments. A crop model sends `OPSUM` a tenth of the by-product that it harvested, and
  `OPSUM` writes `NINT(BWAH * 10.0)` to `Summary.OUT` and to `summary.csv` alike. `GAGR0201`
  is the only maize experiment that harvests by-product (`HBPC = 100`): its `BWAH` is `1266`
  in both files.
- `pulu0001_csv_files/` (`tests/test_csv_rice.py`): `PULU0001.RIX` with `FMOPT = C` and the
  `OUTPUT.LST` that `dscsm048 RICER048 A PULU0001.RIX` wrote. `CsvOutputs`
  (`Utilities/CsvOuts/csvoutput.f90`) writes the files of the crop for the crop model of the
  last run, and for CERES-Rice it writes `plantgro.csv` alone: the calls that write
  `plantn.csv` and `evaluate.csv` for the other CERES models are commented out, and
  `RI_OPGROW` writes `PlantN.OUT` whatever the format. The list of the files of cropsimpy is
  the text of that `OUTPUT.LST`.

## The CENTURY organic matter (`*_century*/`, `cape840*_n3/`, `quky1101_crash/`, `tests/test_century.py`)

With `MESOM = P` DSSAT-CSM simulates the soil organic matter with its CENTURY-based module
(`Soil/CENTURY_OrganicMatter/`, `cropsimpy.soil.century`): litter (metabolic and structural, with
lignin) and microbial organic matter on the surface, and litter and three pools of organic matter
(microbial, intermediate, passive) in each layer, initialized from the organic carbon, the
texture and the history of the field (`SOMFR048.SDA`, `SOMFX048.SDA`), with the residues, the
senesced matter and the tillage of the season. Its outputs are `SOMLITC.OUT` and `SOMLITN.OUT`
(the pools every `FROPT` days), `SOMLIT1.OUT` (every layer every day, `VBOSE` `A` or `D`),
`SoilOrg.OUT`, the balance of the organic N (`SoilNoBal.OUT`, CENTURY's version) and of the
carbon (`SoilCBal.OUT`, `SoilCBalSum.OUT`, `SoilNBalSum.OUT`), and `somlitc.csv` and
`somlitn.csv` with `FMOPT = C`. The phosphorus of the module runs only with `PHOSP = Y`, which
cropsimpy refuses.

The variants were made with `Experiment.from_filex(...)`, `methods.mesom = "P"` on every level of
simulation controls, every output switch on (`VBOSE = D`, `GROUT`, `CAOUT`, `WAOUT`, `NIOUT`,
`MIOUT`, `OPOUT` = `Y`), and `to_filex(...)`; the residues and tillage variant took the tillage of
`ksas8101_till_trt6` and the residues of `ksas8101_resid_d_trt3` (`RESID = D`) for every
treatment. DSSAT ran each FileX in mode `A` (every treatment in one session), the variant with
`FROPT = 5` in mode `C`, the sequences and the seasonal runs from a batch file:

```bash
dscsm048 MZCER048 A EBPL8501.MZX
dscsm048 CSCER048 C KSAS8101.WHX 3      # ksas8101_century_fropt5, ksas8101_century_csv_trt3
dscsm048 Q BATCH.v48                    # the sequences
dscsm048 CSCER048 N BATCH.v48           # cape8404_n3, cape8405_n3
```

| Folder | Run | What it exercises | Files kept |
| ------ | --- | ----------------- | ---------- |
| `ebpl8501_century/` | `EBPL8501.MZX` (`inputs/`), the four treatments with `MESOM = P` | Maize after a green manure applied as residue, and the fallow plots | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `SoilOrg.OUT`, `PlantGro.OUT`, `SoilNi.OUT`, `Mulch.OUT`, `SoilNoBal.OUT`, `SoilCBal.OUT`, `SoilNBalSum.OUT`, `SoilCBalSum.OUT`, `WARNING.OUT`, `INFO.OUT` |
| `ksas8101_century/` | `KSAS8101.WHX` (`inputs/`), the six treatments | Wheat with the N balance; what CENTURY keeps from one run to the next | the same, `GHG.OUT` instead of `Mulch.OUT` and `SoilCBal.OUT` |
| `ksas8101_century_water/` | The same with `NITRO = N` | CENTURY without the N balance: no N file | `Summary.OUT`, `SOMLITC.OUT`, `SoilOrg.OUT`, `SoilWat.OUT`, `SoilCBal.OUT`, `SoilCBalSum.OUT`, `WARNING.OUT` |
| `ksas8101_century_potential/` | The same with `WATER = N` | CENTURY does nothing without the water balance | `Summary.OUT`, `WARNING.OUT` |
| `ksas8101_century_till/` | Tillage and residues (one applied on the surface, one incorporated) in every treatment | `RPLACE_C`, `INCORPOR_C` and the mixing of the soil, the disturbance of the soil (`DOCULT`) | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `SoilOrg.OUT`, `Mulch.OUT`, `SoilNi.OUT`, `WARNING.OUT` |
| `ksas8101_century_flood/` | Treatment 3 flooded, as `ksas8101_flood_trt3` | The methane module, which CENTURY calls | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `Methane.OUT`, `SoilNi.OUT`, `WARNING.OUT` |
| `ksas8101_century_fropt5/` | Treatment 3, `FROPT = 5`, mode `C` | The lines every five days and on the last day; the pools of every layer | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `SoilOrg.OUT`, `SoilCBal.OUT`, `SoilNoBal.OUT`, `SOMLIT1.OUT` |
| `ufga8201_century/`, `iebr8201_century/` | `UFGA8201.MZX`, `IEBR8201.BAX` (`inputs/`), every treatment | Maize and barley | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `WARNING.OUT`; `PlantGro.OUT`, `SoilWat.OUT`, `SoilNi.OUT` of the maize, `GHG.OUT` of the barley |
| `ghwa0401_century/` | `GHWA0401.MZX` of `dssat-csm-data` with `PHOSP = N`, the nine treatments | DSSAT's maize of Wa, Ghana, which asks for CENTURY and phosphorus: CENTURY with a soil analysis | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `SoilNi.OUT`, `WARNING.OUT`; `GH.SOL`, `GHWA0301.WTH` and `GHWA0401.WTH` (compressed) |
| `ufga8201_century_sequence/` | `UFGA8201.SQX`, written by hand: the maize of treatment 4 in 1982, a fallow with a residue applied on the surface, a moldboard plow and a residue incorporated with a disk, rainfed maize in 1983, and the first component again in 1984 (`NYERS = 2`); `UFGA8301.WTH` and `UFGA8401.WTH` of `ufga8201_seasons_n6/` | A sequence with CENTURY, residues and tillage | `Summary.OUT`, `SOMLITC.OUT`, `SOMLITN.OUT`, `SoilOrg.OUT`, `PlantGro.OUT`, `SoilNi.OUT`, `Mulch.OUT`, `MgmtOps.OUT`, `WARNING.OUT` |
| `quky1101_century/` to `quky1103_century/` | `Sequence/QUKY110N.SQX` with `PHOTO = C` in the fallow (see below); its outputs named after the experiment (`FNAME = Y`) | DSSAT's sequences of wheat, fallow and maize of Kingaroy with CENTURY | `QUKY110N.OSU` (`Summary.OUT`), `.OPG`, `.OSN`, `.OLC`, `.OLN`, `.OSC`, `WARNING.OUT`; `QU.SOL`, `QDKY1101.WTH` and `QDKY1201.WTH` in `quky1101_century/` |
| `quky1101_crash/` | `Sequence/QUKY1101.SQX` as distributed | The wheat, and the stop at the fallow | `PlantGro.OUT`, `SOMLITC.OUT` (of the wheat) |
| `cape8404_n3/`, `cape8405_n3/` | `ClimateChange/CAPE8404.SNX` and `CAPE8405.SNX` with `NYERS = 3` instead of 36, mode `N` | DSSAT's seasonal examples with CENTURY (wheat of Petropavl, CO2 by N; temperature offsets) | `CAPE840N.OSU`; the weather and the soil of `cape2002_forecast/` |
| `ksas8101_century_csv_trt3/` | see "The comma-separated files" | | |

**What is compared.** Every value of `Summary.OUT`; every day and every column of the daily files
kept, run by run (in a sequence the runs are one table, but the crop files, whose header each
crop model writes); the daily tables and the seasonal reports of `SoilNoBal.OUT` and
`SoilCBal.OUT`, line by line, and the lines of `SoilNBalSum.OUT` and `SoilCBalSum.OUT` (the
balances at printed precision, as in "The reports of the soil modules"); `SOMLIT1.OUT` line by
line; the messages of `WARNING.OUT` and `INFO.OUT`, routine by routine (without trailing
blanks); which of the CENTURY files DSSAT writes (`written.txt`); the summaries of the seasonal
runs. The test of `quky1101_crash` checks that cropsimpy stops at the fallow and that the wheat
before it agrees day by day; a fallow with `PHOTO = L` first in a session (`EBPL8501.MZX`
treatment 4 run alone with `PHOTO = L`) stops DSSAT ("Treatment not found in input file", error
key `ETPINP`) and cropsimpy (`ValueError`).

**What the runs show of DSSAT-CSM.**

- **Without the water balance** CENTURY returns at once in every phase: no `SOMLITC.OUT`, no
  `SoilOrg.OUT`, no carbon balance, no methane, and `RECM`, `OCTAM` and `OCAM` of `Summary.OUT`
  stay -99. Without the N balance it has no N to give: `SOMLITN.OUT` and `SoilNoBal.OUT` are not
  written, and `SoilCBal.OUT` does not close: its CO2 of the decomposition is zero.
- **Its quirks, reproduced.** `LITDEC_C` passes the lignin of the structural litter to the
  intermediate pool with a C:N ratio that it never sets (zero: no N flows with it); the
  fraction of structural litter of the surface (`FRLSTR(SRFC)`) is computed in the seasonal
  initialization only; `CE_RATIO_C` changes the C:N ratio of the flow from the microbial to the
  intermediate pool of the soil for the next layers; `SoilCNPinit_C` takes the N of the initial
  residues into a local variable (no N leaves the mineral pool), and the disturbance of the soil
  starts each season from it; the depth of a residue application (`OMAData % ResDepth`) is an
  integer; the note on default N concentrations of residues (`RPLACE`, `OM_Place`) comes once a
  session, and once a run rejects the total N of a soil analysis (`UseDefaultN` of `SOMINIT_C`)
  the runs after it in the session take the default N of the pools too. The pools are
  `REAL`s: cropsimpy keeps them in single precision, initializes them operation by operation in
  single precision (`SOMINIT_C`, `SoilCNPinit_C`, `SOMFRAC_INIT`) and adds them up in single
  precision (`TSOMLIT_C`, `OPSOMLIT_C`), so that their totals and the mulch they make are
  DSSAT's.
- **The residues of the crop before** (`HARVRES`). `SoilNoBal_C` starts the balance of a run
  after the first with the residues of the crop of the run before, which `SOILCBAL`, called just
  before it, sets to zero outside a sequence when it runs (with the carbon outputs and a
  verbosity other than 0): in a session of mode `A` the N balance has them only when `CAOUT = N`.
  CSCER gives the lignin of the senesced leaves and stems of the last day before the end of the
  green leaf area to the harvest residue: its surface lignin is never set to zero.
- **Sequences.** The input module keeps the switches of the first run in the runs after it
  (`FILL_ISWITCH`): the water and N balances, the CO2, the weather, the organic matter and every
  method but the photosynthesis (`EVAPO` of the maize of `QUKY110N` is `F`, that of the wheat,
  `R`, is used). With CENTURY it does not turn off the effects of the mulch (`MEINF = N` is for
  the CERES organic matter). `OPMULCH` and `OPSOMLIT_C` write the line of the initial conditions
  in every run (`OPSOMLIT_C` sets `DOPRINT` to leave it out and does not look at it in that
  phase). SOILDYN takes the tillage option and the number of tillage operations of each run
  before it skips its initialization: the tillage of a fallow of a sequence changes the soil
  (cropsimpy tilled no run after the first before, with either organic matter).
- **`QUKY1101.SQX` to `QUKY1103.SQX`** stop DSSAT with a floating point exception at the
  initialization of run 2, the fallow (DSSAT is built with `-ffpe-trap=invalid,zero,overflow`,
  `cmake/Modules/SetFortranFlags.cmake`). The fallow keeps `PHOTO = L` (the input module changes it
  to `C` for the models but CROPGRO's, which a fallow uses), and SPAM's initialization calls
  `ETPHOT`, whose `ETINP` reads the leaf angle from the section `!*PHOT` of the species file of
  the input module: the fallow has none, and the input module kept `WHCER048.SPE` of the wheat,
  which lacks the section (`FIND` returns at the end of the file and the error is not checked: the
  line read last in the session is used, which here is of no species file with the section).
  The leaf angle is zero and `LFANGD(2) = 0.974*(1.0-1.109*EXP(-1.037*LFANGB))**1.408` raises a
  negative number to a real power. The CERES organic matter (`MESOM = G`) stops the same way; with
  `PHOTO = C` in the fallow, or a build without the trap, the three runs complete with the same
  outputs. DSSAT's buffers of the session are lost: `RunList.OUT`, the balances' summaries and
  `EnvSum.OUT` are empty or missing, the daily files of the wheat are complete. cropsimpy raises
  `FloatingPointError` naming `ETINP` at the initialization of the fallow, with the runs before
  it in the attribute `results` of the exception (`simulate_sequence`, `simulate_treatments`); a
  fallow with `PHOTO = L` first in a session raises `ValueError` (`ETPINP`).
- **The seasonal examples.** The 504 seasons of `CAPE8404.SNX` (10 treatments) and `CAPE8405.SNX`
  (4) were compared in full (44 s in cropsimpy) and agree but one value, `CO2EM` of run 170 of
  `CAPE8404` (240.625 kg/ha against 240.7, see below). They found a knife edge of CSCER: three
  days of 14.2, 13.5 and 12.95 degree-days on a phyllochron of 45 make 0.99999994 leaves in
  DSSAT's single precision and exactly one in double, where a new leaf (and its weight per
  area) begins: CSCER's leaf number is now added up in single precision, operation by operation
  (`CER_Integrate`), and run 125 of `CAPE8405` agrees.
- **SOILDYN** changes the bulk density and the water limits of the layers with the organic
  matter (also with the CERES organic matter); cropsimpy computes it in single precision,
  operation by operation, as the lower limit of a layer decides the root water uptake on a day
  when the water of the layer is on it (`UFGA8201` treatments 2 and 6 with CENTURY, day 131 of
  1982: 0.024999 against 0.02499900199). With it a mean of `EnvSum.OUT` of `SIAZ9501` treatment
  2 moved to the other side of its print tie (`EPCP3`, 194.5 against 194.6, see
  `tests/test_mzcer_outputs.py`).

For treatment 3 of `ksas8101_century_flood`, the tests compare all retained daily values of
`Methane.OUT` and `SoilNi.OUT` and the seasonal methane total in `Summary.OUT`, including
the days after the flood begins.

**Historical comparison notes**

- **Integers at a print tie.** `SOMLITC.OUT`, `SOMLITN.OUT` and `SoilOrg.OUT` print the pools as
  `NINT` of their single-precision values: a pool within a part in 10^6 of a half kg/ha rounds to
  the other side now and then (1 to 16 a session; the surface pools of the fallow of `QUKY1102`,
  see below, on many days). The fluxes of carbon and N between the pools are computed in double
  precision: the pools drift from DSSAT's in their last single-precision bits.
- **The daily change of the carbon of the humus** (`CO2END` of `GHG.OUT`): the difference of two
  totals of about 80 000 kg/ha whose last bit is 7.8 g, in pairs of days (as with the CERES
  organic matter, see "Flooded fields and methane"); with CENTURY it differs on 2 to 27 days a
  run, as its pools drift (`humus` in the test).
- **The immobilization limit.** On day 20 of 1982 in `KSAS8101` treatments 1 and 4 the mineral N
  of the top layer is 0.1017 kg/ha, just above the 0.1 kg/ha below which CENTURY immobilizes no
  N (`IMMOBLIMIT_C`): the flows are reduced by the 0.0017 kg/ha above the limit over the N they
  would immobilize, and a difference in the last digits of the mineral N moves the CO2 of the
  decomposition of that day by 0.1% (`CO2GED` of `GHG.OUT`, `CO2TD` and `CO2ED` of
  `Methane.OUT`: 0.6085 against 0.6092).
- **`QUKY1102`**: the water of layer 3 is 0.190001 in DSSAT and 0.19 in cropsimpy on day 329 of
  2011, its lower limit (single against double precision, rounded to six decimals), and the root
  water uptake of CSCER takes water from a layer above its lower limit at full rate: DSSAT's
  wheat takes water from it on day 330 and cropsimpy's does not (`WUPRD` 0.13 against 0.108, and
  the stresses and the assimilation of that day). The wheat leaves 4098.08 kg/ha of residue on
  the surface in DSSAT and 4097.65 in cropsimpy (0.01%, its water uptake since day 202 of 2011
  differs in the fifth digit), and the surface pools of the fallow and the maize after it are at
  a print tie of their integers on many days; their N mineralized and immobilized (`NNMNC`,
  `NIMC` of `SoilNi.OUT`) on some.
- **`SOMLIT1.OUT`**: 22 of the 3424 lines of `ksas8101_century_fropt5` have a value at a print tie
  of its two decimals.
- Print ties of the water stress of the grain growth (`WSGD`, `EBPL8501` treatment 1 on day 47
  of 1985, `QUKY1103` on day 94 of 2012), of the mulch (`MWAD`) and of the N of the top layer.

**Other runs compared with DSSAT-CSM and not kept.** The daily files that are not kept were
compared too in the sessions above (`ET.OUT`, `SoilTemp.OUT`, `Weather.OUT`, `N2O.OUT`,
`SoilWat.OUT`, `PlantN.OUT`, `MgmtOps.OUT`, `SoilDyn.OUT`, `SoilWater.OUT`): they agree but for
values of `N2O.OUT`, which differ in every session as they do with `MESOM = G` (185 values in
`EBPL8501` with the CERES organic matter), print ties, and the flooded run of
`ksas8101_century_flood` (`ET.OUT` and `PlantGro.OUT` on day 172 of 1982, the day the flood dries
out). The sequence of Gainesville was also run with `MESOM = G`: it found the tillage of the
fallow, which cropsimpy did not apply, and then agreed. The forecast example with CENTURY is in
"Yield forecast runs". DSSAT's examples with CENTURY and crops that cropsimpy did not have then
(`Sequence/CHWC0012.SQX`, `CHWC0014.SQX`, `MSKB8902.SQX`) were compared later, with the other
seasonal and sequence examples: no value differs.

## The routines that the CERES models share (`tests/test_ceres_shared.py`)

`cropsimpy.crops.ceres` holds the routines of `Plant/CERES-SharedFiles` (`HRes_Ceres`,
`SenLig_Ceres`) and the routines of CERES-Maize that other CERES models call themselves
(`MZ_OPGROW`, `MZ_OPNIT`, `MZ_KUPTAK`, and `MZ_NUPTAK`, which `SG_NUPTAK` copies but for one
divisor). Maize is the only model that uses them today, and every maize reference of this
folder runs through them. Two things have no stock maize run:

**`SenLig_Ceres` without lignin in the species file.** `MZCER048.SPE` has the section
`*PLANT COMPOSITION VALUES`; `SGCER048.SPE` has none. DSSAT-CSM then takes default fractions
(0.07 for leaf, stem and root, 0.28 for the shell, 0.02 for the seed) and writes the note
`SENLIG`, "Default values used for plant lignin fractions.", in `INFO.OUT`, once per crop in a
session. To check the branch with maize, the sequence of `ufga8201_century_sequence/` (maize, a
fallow, maize and maize, with CENTURY, which uses the lignin of the senesced roots and of the
harvest residues) was run with a `MZCER048.SPE` in the run folder, which DSSAT-CSM takes before
that of its `Genotype` folder:

```bash
# in a copy of tests/data/ufga8201_century_sequence with UFGA8301.WTH and UFGA8401.WTH
sed '50,55d' "$CSM/Data/Genotype/MZCER048.SPE" > MZCER048.SPE         # none/: no section
sed '52d;54,55d' "$CSM/Data/Genotype/MZCER048.SPE" > MZCER048.SPE     # leaf_root/: PLIGLF, PLIGRT
dscsm048 MZCER048 Q BATCH.v48
```

| Folder of `ufga8201_century_sequence_senlig/` | Species file | `INFO.OUT` |
| ------------ | ------------ | ---------- |
| `none/` | Without the section | One `SENLIG` note in the four runs, dated 1982 056: `MZ_GROSUB` asks for the lignin of leaves and roots when the first run starts |
| `leaf_root/` | With `PLIGLF` and `PLIGRT` only | One note, dated 1982 185, the last day of the first run: `HRes_Ceres`, which asks for every part at the end of a season of a sequence, finds three missing |

In both, every other output file of DSSAT-CSM (33 files) is that of the stock run byte for
byte, but for the line with the date of the run: the defaults are the values of the stock
file. A third run with other values (`PLIGLF` and `PLIGRT` 0.15, `PLIGSH` 0.10) changed
`Summary.OUT`, `SOMLITC.OUT` and 28 other files, so the sequence does depend on the fractions;
it was not kept. Each folder keeps the `INFO.OUT` of its run. The test runs the sequence with
the same coefficients removed from the species, compares `Summary.OUT`, `SOMLITC.OUT`,
`SOMLITN.OUT`, `SoilOrg.OUT`, `PlantGro.OUT` and `Mulch.OUT` with the stored outputs of the
stock run, and the note with DSSAT's: its run, its date and its place among the other notes.

`SenLig_Ceres` saves its variables between runs: it reads the species file only when the crop
differs from that of its last call, and looks for the crop in the list of crops already noted
with `INDEX` (a code that straddles two entries of the list counts as noted). Both are
reproduced and tested on the routine itself.

**The divisor of `SG_NUPTAK`.** `diff` of `MZ_NUPTAK.for` and `SG_NUPTAK.for` without comments
shows two statements that differ: the nitrogen lost with the senesced roots is divided by
`PLTPOP` in maize and by `PLTPOP*10.0` in sorghum, for the tops and for the roots. `nuptak`
takes that factor as an argument (1.0 by default); the test checks that 10.0 changes the
nitrogen of tops and roots by nine tenths of the loss and nothing else. The sorghum model
itself is not ported: its runs will validate the value.

## Genotype tables read by position (`tests/test_genotype_tables.py`, `website/test_inputs.py`)

DSSAT-CSM reads the cultivar and ecotype files by column position, each model with the
`FORMAT` of its own `READ`, and some of the shipped files leave cells blank at the end of a
row because the model has a default for them. `cropsimpy.io.genotype_table` declares the layout
of the models to come (`MODEL_COLUMNS`), and the SDK readers (`Cultivar.from_cul`,
`Ecotype.from_eco`) and the editors of the IDE (`website/runtime/webrun_inputs.py`) decode
them with the same code. The files in `inputs/` are those of `dssat-csm-os/Data/Genotype`,
unchanged, with their CRLF line ends.

| File | `READ` and format | Cells that may be blank |
| ---- | ----------------- | ----------------------- |
| `SGCER048.CUL` (57 entries) | `IPVAR`, format 800, `21F6.0` from column 37 | `PBASE` and `PSAT`, independently. `IPVAR` turns each one below 0.01 into -99, and `SG_CERES` and `SG_PHENOL` use the second photoperiod method only if both are positive: a row with only one retains it and uses the standard method. No entry of the file gives them |
| `SGCER048.ECO` (3) | `SG_CERES`, `10(1X,F5.0)` from column 25 | none |
| `RICER048.CUL` (57) | `IPVAR`, format 800 | none. CERES-Rice has no `.ECO`: its cultivars name ecotypes (`IB0001`) that no file defines (`MODELS_WITHOUT_ECOTYPE` of `cropsimpy.crops.codes`) |
| `WHAPS048.CUL` (17) | `IPVAR`, format 850, `9F6.0` | none. The header names `P1` the cell that `IPVAR` reads into `P2` |
| `WHAPS048.ECO` (11) | `WH_PHENOL`, `49(F6.0)` from column 25, then `TSEN` from columns 321 to 325 (`F5.0`) and `CDAY` from 327 to 331 (`I5`) | `TSEN` and `CDAY`, each on its own: each has its default (6.0 and 15) when its five columns are blank. Two entries of the file give both |
| `MZIXM048.CUL` (134) | `IPVAR`, format 800 | `AX` and `ALL`, each on its own: `IPVAR` computes `AX` from the leaf number when it is zero, and `LX` (the column `ALL`) from `AX` when it is zero. 117 entries leave both blank |
| `MZIXM048.ECO` (4) | `MZ_IX_PHENOL`, `9(1X,F5.1),2(1X,F5.2)` from column 25 | none. The header also lists `TSEN` and `CDAY`, which no `READ` takes: the model reads them from columns 80 to 84 and 86 to 90, the cells of `PSTM` and `PEAR` (see the IXIM plan). The reader gives the eleven cells of the format and leaves what follows them untouched |
| `WHCRP048.CUL`, `.ECO`, `BACRP048.CUL`, `.ECO` | CROPSIM reads them by the codes of their header (`Utilities/CSREADS.for`) | not declared: they are read as the CERES wheat and barley files are |

A blank optional cell is left out by the SDK (the model takes its default) and is an empty
field in the editors, which write it back blank: every file above comes back byte for byte
when nothing is edited. A blank compulsory cell is the zero that the Fortran `READ` gives for
the SDK, and an error for an editor. Cells of `F5.1` and `F5.2` keep their decimal point when
they are written: without it Fortran would take their last digits as decimals. The model of a
file is told by its name (`SGCER048.CUL`), then by its title (`*SORGHUM CULTIVAR
COEFFICIENTS: SGCER048 MODEL`), then by a header that lists exactly the codes of a layout.

Before and after this change the reader was run on the 113 `.CUL` and `.ECO` files of
`Data/Genotype`: the SDK gives the same record for each of their 1413 entries, and the
editors the same table for 109 files; the other four (`SGCER048.CUL`, `WHAPS048.ECO`,
`MZIXM048.CUL`, `MZIXM048.ECO`) could not be opened before ("Expected 13 separate coefficients
on line 43", "Check TSEN on line 59") and open now.

## Regenerating

The image used to produce the outputs, built from the DSSAT-CSM source tree:

```dockerfile
FROM gcc:13
RUN apt-get update && apt-get install -y --no-install-recommends cmake make
COPY . /src
RUN mkdir /src/build && cd /src/build \
 && cmake -DCMAKE_BUILD_TYPE=RELEASE -DCMAKE_INSTALL_PREFIX=/opt/dssat .. \
 && make -j16 && make install
RUN ln -s /data/Weather /opt/dssat/Weather && ln -s /data/Soil /opt/dssat/Soil
WORKDIR /work
```

Run it with the DSSAT data repository mounted on `/data` and the folder with the experiment
file mounted on `/work`.

## Wheat (APSIM-NWheat, model `WHAPS048`)

`whaps.zip` contains the FileX and the original DSSAT-CSM 4.8.6.4 output files
for Kansas (6 treatments), Rothamsted (8) and Swift Current (14). Each experiment
is run in mode A three times. The original water and nitrogen switches are Y/Y,
the water-only variant sets Y/N and potential production sets N/N. All other
settings stay unchanged. The files in `inputs` provide the weather, soil, observed
data and genotype. To regenerate, run `PYTHONPATH=src python tests/reference/whaps.py`
in the Docker development environment with access to the reference image, or supply
`--from-runs PATH` for existing runs. The reference command in each directory is
`/opt/dssat/dscsm048 WHAPS048 A <site>.WHX`.

`tests/test_whaps.py` compares every daily column at printed precision, the water
and nitrogen balance reports, and the numeric values of Summary, Evaluate and EnvSum.
The first day of each treatment sees the same preceding session state as in mode A.

Five more Kansas variants (30 runs) exercise the five-day reporting interval,
a six-pest FileT, 45 ppb ozone in the weather, and a frost threshold of −5 °C
with and without snow. They use the same six treatments. The archive includes
the modified inputs and DSSAT48.INP for each case. The generator documents the
exact changes in each file. These mode A regressions cover 114 growing seasons.

Run `sh tests/reference/whaps-water-trace.sh` to rebuild the separate
`whaps-water-trace.txt.gz` fixture. Two diagnostic writes in a disposable
DSSAT container emit the IEEE binary32 words for WH_GROSUB's `rwu_nw` (mm)
and XTRACT's `UH2O` (mm) and `RWU` (cm), for all nine soil layers of the first
Kansas water-only run. The test compares each word including the day when
SPAM performs its own extraction and a 4 mm change from one day to the next.

`whaps-sequence.zip` exercises the handover of harvest residues, soil nitrogen
and water, and NWheat state across intervening CSCER runs. The synthetic
sequence uses the soil, cultivar and management of KSAS8101. The treatments
become rotation components, started in 1996 with measured weather from
Griffin, Georgia, to span five harvests. It is a model regression case,
not an observed Kansas rotation. Extract only `KSAS9601.SQX` and
`DSSBatch.v48` into a clean directory. Copy `inputs/GAGR9626.WTH` and
`inputs/SOIL.SOL` there and run `/opt/dssat/dscsm048 Q DSSBatch.v48` in
`dssat-csm-ref:4.8.6.4`. Archive the SQX, batch file and original *.OUT
files with ZIP_LZMA. The test checks all 1,702 days of the soil and weather
tables, the five crops’ PlantGro and PlantN, Summary, Evaluate, EnvSum,
and the water and nitrogen balances at DSSAT’s printed precision.

`whaps-century.zip` repeats this five-harvest sequence with `MESOM=P` in both
simulation controls. Regenerate it with the same command and the SQX and batch
files in that archive. The CENTURY case also checks every row of Mulch and
SOMLITN. On day 69 of 1998 CERES sends surplus reserves to the roots. The
separate additions of STWT and GROST in TVR3 of CER_Growth.for affect root
senescence and later soil C, mineral N and evaporation.

### Powers with an exponent of the ecotype file (`whaps_autoplant/`, `tests/test_whaps_power.py`)

`WH_temp.for:1208` and `:1221` limit the nitrogen that a layer gives with `smdfr**WFNU`, and
`WFNU` is 2.0 in `WHAPS048.ECO`. For a constant (`x**2.0`) gfortran 13.3 writes the product;
for a variable it calls `powf`, and that of glibc 2.36 is not always the rounded product (28
of 30,000 random values differ by the last bit). The pairs of the test are the output of a
program with both expressions, compiled with `gfortran -O3` and linked with that `powf`; the
port of `powf` in cropsimpy (Python and C) gave the same bits as the library in 210,000 values
with the exponents 2, 0.63, 0.6, 1, 3, 0.5 and 1.5.

`swsw7501.zip` holds the `WARNING.OUT` of `dscsm048 WHAPS048 A SWSW7501.WHX` (DSSAT-CSM
v4.8.6.4) with PLANT = A and a planting window of 45 days from the start of the simulation
(PFRST 75132, PLAST 75177). In treatment 8 `nwheats_grnit` writes `pnout bound check >navl
error` on 1975-233, 1975-237 and 1975-238: the last one only when the uptake of 1975-219 has
the bit that `powf` gives (from then on the nitrate of the upper layers and the nitrogen of
the roots differ by one to four units in the last place, which no output file shows).

### Pests (`whaps_pests.zip`, `tests/test_whaps_pests.py`)

The distributed experiments of NWheat have no pests. `KSAS8101/` and `RORO7401/` are the two
experiments with `DISES = Y`, `DIOUT = Y` and a FileT (`.WHT`) that gives one pest of
`WHAPS048.PST` to each treatment, from a day of the season to its end: `ALMD`, `ALAD`, `PLMD`,
`PLAD`, `PWPD` and `PSMD` in the six treatments of KSAS8101; `ARTD`, `PRTD`, `ASDD`, `PSDD`,
`PNLA` and `PASM` in the first six of RORO7401, and two of them together in its last two.
DSSAT-CSM v4.8.6.4 ran all the treatments of each in one run (`dscsm048 WHAPS048 A <FileX>`,
with the FileX and the FileT of the folder). The test compares every day and column of
`Pest.OUT`, `PlantGro.OUT` and `PlantN.OUT` at the precision DSSAT-CSM printed, and the lines
of `Summary.OUT`, `Evaluate.OUT` and `EnvSum.OUT`.

Four more folders hold the inputs of a run of one treatment that stops DSSAT-CSM
(`dscsm048 WHAPS048 C <FileX> <treatment>`), and `DSSAT.txt`: its exit code, the end of its
`WARNING.OUT` or of its standard output, and the last day whose growth a build that writes it
reached. cropsimpy raises an error that names the same day, and for the fourth one when it
reads the file, as DSSAT-CSM.

| Folder | The run | How DSSAT-CSM ends |
| ------ | ------- | ------------------ |
| `RORO7401-overflow/` | Treatment 7 with the six pests at once | The two pests of the roots take more than the roots grow in a day. `WH_GROSUB` takes the nitrogen of the roots in the proportion of the mass taken to the mass that there is: more than all of it, and the nitrogen changes sign and grows from day to day until it does not fit in a REAL. Floating-point exception (SIGFPE, exit code 3) after day 103 of 1975, in `WH_OPNIT`, which multiplies the g/m2 by ten for `PlantN.OUT` |
| `RORO7401-overflow-no-report/` | The same without `PlantN.OUT` (`NIOUT = N`) | The same exception two days later (after day 105), in the g/m2 of `WH_GROSUB` |
| `KSAS8101-stem/` | Treatment 5 with `ASMD`, 0.3 g/m2 of stem a day from 82032 | The wheat, sown in October, has no stem yet: error 99 of NWheat the next day ("plant top wt is zero" in `WARNING.OUT`) |
| `RORO7401-seven-pests/` | Treatment 1 with seven pests in the FileT (`ALMD`, `ALAD`, `PLMD`, `PLAD`, `PSMD`, `PRTD`, `PWPD`) | `IPPROG` keeps the column, the header and the number of each pest of the file in arrays of six elements (`PCOL`, `PSTHD`, `PNO`). The reference build checks the bounds of its arrays and stops at the seventh (exit code 2, `Index '7' of dimension 1 of array 'pcol' above upper bound of 6`); so it does with CERES-Maize, CERES-IXIM and CERES-Sorghum. A build without the check would write past the arrays |

## CROPSIM wheat and barley (CSCRP)

`cscrp/reference.zip` contains the original text tables from the unmodified
DSSAT-CSM 4.8.6.4 reference image, one directory for each of the five distributed
experiments. Run `/opt/dssat/dscsm048 CSCRP048 A KSAS8101.WHX` in a fresh
directory with the FileX, observation files, weather and soil. Repeat in
separate directories for RORO7401.WHX, SWSW7501.WHX, IEBR8201.BAX and
MTBO7701.BAX. Keep all the treatments in a FileX together. CRP_VarInit
resets SNO3PROFILE twice and leaves SNH4PROFILE untouched, which affects SNXD
at the start of the next treatment. Tests use one Session per FileX.

`test_cscrp.py` compares all 83 fields from SDAT through CRST in Summary.OUT
and every row and column in PlantGro, PlantN, PlantGr2, PlantGrf, SoilWat,
SoilNi, SoilTemp and ET. Values are checked at the printed precision, using
NINT for fields that Fortran rounds before writing. No relative tolerance is
added. Raw records include the three reserve outputs RSWAD, RS%D and RSNAD.

For the disease control, replace DISES (column 50 of every OPTIONS line)
with Y or R. In a fresh process all ten combinations stop before Summary.OUT,
with exit code 2 at Utilities/CSDISEASE.for:292. CSCRP sets LENDIS in SEASINIT,
so the Disease call in RUNINIT never assigned the file name LEAVESDI.OUT.
The Python exception describes that failure. These cases do not establish
the numerical accuracy of a disease simulation.

The same archive supplies Plantsum.OUT, Phases.OUT, Leaves.OUT and Evaluate.OUT.
The last one also needs the distributed FileA and FileT measurements. CROPSIM's
STANDC routine treats the last field as text and backs up at most two columns.
For a seven-digit date under a final four-character MDAT heading that leaves
only the leading digit for AREADI. This explains the measured maturity dates
in the two barley experiments. It does not change simulated maturity.

The canopy-layer unit tests use gfortran outputs from Cscrplayers
(Plant/CROPSIM/CSCRP.for, lines 483-612) linked to Yvalxy
(Utilities/CSUTS.for, lines 2478-2534). The heights exercise a partial top
layer and the 30-layer limit. Both run with default Fortran REAL.

`cscrp/diagnostics.zip` holds six more mode-A runs of each FileX. Change
one control at a time, leaving all other inputs as above. Keep SUMMARY and
Plantsum for each run. In the verbose mode also keep Evaluate, Phenols,
Phenolm, Plantres, Plantrem, Plantera, Measured and Plantert when present.

| Folder | FileX control |
| --- | --- |
| potential | WATER=N and NITRO=N |
| nonit | NITRO=N |
| frop | FROPT=5 |
| photoM | PHOTO=M |
| photoI | PHOTO=I |
| verbose | VBOSE=A |

All five options and the verbose reports are exercised over all 41 treatments.
For the two experiments with FileT, Plantert.OUT has only the title. The
measured table includes both the original FileT date and its seven-digit date.

`cscrp/reports.zip` holds the reports of the five experiments above. Regenerate
each folder in a fresh directory with the same mode-A command and matching
observation files. The `refs` folder uses the original controls. The `verbose`
folder uses VBOSE=A and the `csv` folder uses FMOPT=C (column 98 in the
OUTPUTS records), each as the only change to the distributed FileX.

- All three runs retain OVERVIEW.OUT. Only the run clock and trailing blanks
  are excluded when comparing the complete report. CRP_Integrate adds ET to
  ETPC, an array left intact between runs. The displayed ET of each phase
  therefore accumulates across treatments. ETCC, the season total, resets.
- The verbose runs keep SoilWater, SoilOrg, SoilDyn, GHG and N2O daily tables,
  SoilWatBal, SoilNiBal, SoilNoBal and SoilCBal (including the seasonal reports),
  and SWBalSum, SoilCBalSum and SoilNBalSum. GHG_mod.for:743-747 converts CO2
  and the CO2 equivalents to integers using NINT. The initial MEVAP in WBAL
  reads the preceding run's last evaporation from the mulch structure.
- In CSV mode the stock executable still writes the crop and evaluation
  tables as text. The tests compare the complete et, mulch, n2o, soilni,
  soiltemp, soilwat, summary and weather CSV files as strings, including all
  digits of Fortran G0 fields.

CRP_Integrate.for:456-465 uses L after looping from 1 through NLAYR. At
that point L is NLAYR + 1. With fewer than 20 layers, SENWALG(L) is the
zero beyond the active layers. Subtracting the deepest active layer first changed
ROOTNEXCESS on 1982-131 (KSAS8101, treatment 3) and 1983-098 (IEBR8201,
treatment 1), and later changed N uptake, the inorganic N balance and
the gas fluxes. The CSV regressions exercise both cases at full precision.

The layer boundary fixture (`cscrp/layer-limit.zip`) uses the same Docker
image, mode A, KSAS8101.WHX and VBOSE=A. Split IBWH980018 at 5, 15, 20,
25 cm, then every 10 cm from 30 to 180 cm. Keep every property of the
original horizons, with the original seven IC depths. For the 19-layer
control omit only the boundary at 25 cm. All six treatments complete.
The 20-layer run stops on 1981-291 in treatment 1, when RANC exceeds
RNCX and CRP_Integrate.for:465 tries to read SENWALG(21) from an array
declared 0:20. The archive retains the 19-layer Summary.OUT, all 13
daily tables checked before the failure, and the first two stderr lines.
OPSUM.for:1389-1390 applies NINT to OCTAM and OCAM. The 19-layer control
includes the OCAM tie at 79302.5 kg/ha in treatment 6.

### Automatic planting (`cscrp_automatic_planting/`, `tests/test_cscrp_automatic_planting.py`)

Two more mode-A runs of CSCRP wheat (`dscsm048 CSCRP048 A <FileX>`, DSSAT-CSM v4.8.6.4
compiled with gfortran 13 as above), each with its FileX, its `Summary.OUT` and a
`reports.zip` with `Evaluate.OUT`, `OVERVIEW.OUT`, `Plantsum.OUT`, `Leaves.OUT`, `Phases.OUT`
and `WARNING.OUT`. Every value of `Summary.OUT`, `Evaluate.OUT`, `PlantGro.OUT` and
`Plantsum.OUT` is compared as DSSAT writes it, `OVERVIEW.OUT` line by line, and the warnings
of CSCRP one by one.

| Folder | FileX | What it shows |
| --- | --- | --- |
| `KSAS8101/` | The stock file with a second level of simulation controls. Level 1 has PLANT = A (treatments 1, 3, 4 and 6) and level 2 the reported planting (treatments 2 and 5). The stock file ends with a Ctrl-Z, which is removed: it is no blank line for `IGNORE`, and DSSAT does not find the second level after it. | The planting date that CSCRP keeps (`PlantGro.OUT` is in the archive too) |
| `SWSW7501/` | The stock file with PLANT = A | A crop that is never planted (the archive has the `fort.93` of the run too) |

What the runs show of DSSAT-CSM, which cropsimpy reproduces:

- `CRP_SeasInit.for:63-81` reads `PDATE` and `EDATE` only when the planting is not automatic.
  With PLANT = A or F they are those of the CSCRP crop before in the process, and zero in its
  first run. `CRP_Output` counts the days after planting of the measured dates of
  `Evaluate.OUT` and of the stages of `OVERVIEW.OUT` from the day of the year of that `PDATE`
  (`Dapcalc(..., PLYEAR, PLDAY)`), not from the day on which the crop was planted. In
  `KSAS8101/` the first run, planted on 1981-282, has its measured anthesis of 1982-141 at 506
  days, its measured maturity at 539 and its measured emergence (none in the file) at 365, and
  its germination of 1981-283 on day 283; the simulated ones (`ADAPS` 224) count from the
  planting. The run 3, an automatic planting after the reported one of 1981-289, has them at
  217 and 250 days, and its germination, six days before that date, on day 359.
- A crop that is never planted ends its season in the output files. In `SWSW7501/` the soil
  is colder than 10 °C during the whole window (1975-138 to 1975-152). `CRP_Output` is called at
  the end of the season as for any crop that does not reach its harvest: `Summary.OUT` has the
  seed sown (`DWAP` 71), zeros for `BWAH` and `GNAM`, and -99 in the variables that
  `CRP_Output.for:60-69` sets for a cycle that was not completed; `Evaluate.OUT` has a line of
  the run, and `OVERVIEW.OUT` its header and tables.
- `CRP_Output.for:1800-1880` closes `OVERVIEW.OUT` only after the lines of a crop that reached
  maturity or was harvested on the day. The unit stays open after any other crop, and `GETLUN`
  gives the same unit to the file name and to the alias (`OUTO`) with which `AUTPLT` and
  `AUTHAR` write their messages. The message of `AUTPLT` of the first run of a process goes to
  a file of the unit (`fort.93`); that of each run after one that left the unit open is in
  `OVERVIEW.OUT`, before the lines of its run: 13 messages for the 14 runs of `SWSW7501/`.
- `CRP_Output.for:2011-2013` writes `PLYEAR` and `PLDAY`, the year and the day of that `PDATE`,
  as the planting date of `Plantsum.OUT`: day 0 in the first run of `KSAS8101/` and 289, the
  reported date, in the automatic plantings after it, all of 1981-282. It warns of a measured
  emergence more than 200 days after planting (`CRP_Output.for:1329`) in the first run, whose
  emergence of the experiment is 365 days after day zero.
- For the crop that is never planted `CRP_Output` also writes `Plantsum.OUT`, and `Leaves.OUT`
  and `Phases.OUT` with their headings and no line.

### Warnings about the measurements (`cscrp_messages/`, `tests/test_cscrp_messages.py`)

The `WARNING.OUT` of four mode-A runs of CSCRP wheat (DSSAT-CSM v4.8.6.4, as above), one
archive each. Every warning of every run is compared: its routine, its day, its place among
the others and its lines (but for the path of the weather file).

| Archive | Run | What it shows |
| --- | --- | --- |
| `roro7401.zip` | The stock `RORO7401.WHX`, which has no FileT | `Could not find T-file: RORO7401.WHT` on the day of the harvest (`CRP_Output.for:825-828`), and the warning of `CRP_SeasInit` after those of the weather of the first day |
| `roro7401_no_files.zip` | The same without `RORO7401.WHA` beside the FileX (with `Evaluate.OUT`) | `Could not find A-file: RORO7401.WHA`, with `DSSAT48.INH` as the experiment file (`CRP_Output.for:682-687`). `CRP_Output` then sets no measured day of the secondary stages (`SSDAPM`): `DRAPM` of `Evaluate.OUT` is the zero that the process starts with |
| `ksas8101_vbose_a.zip` | The stock `KSAS8101.WHX` with VBOSE = A | The FileT completes the FileA (`Time-course data used for TNUMAMM`) and is compared with it (`Pc difference between final,time-course yields =`), `CRP_Output.for:1028-1158` |
| `ksas8101_harvs_a.zip` | The stock `KSAS8101.WHX` with HARVS = A | `No harvest date set although plantingflag set to: A` after the warning about the photosynthesis method (`CRP_SeasInit.for:2124-2158`, which writes the first of its two lines and harvests at maturity) |
| `ksas8101_century.zip` | The stock `KSAS8101.WHX` with MESOM = P | `CSCRP_Interface.for:119-125` writes, each time a run starts and with the key of CSCER (`WHCER`), that the routines are not calibrated for CENTURY: after the warning of SOILDYN about the texture and before that of SOILNI |

### The cultivar that CROPSIM reads (`cscrp_cultivar/`, `tests/test_cscrp_cultivar.py`)

`Summary.OUT` and `Evaluate.OUT` of `dscsm048 CSCRP048 A KSAS8101.WHX` (DSSAT-CSM v4.8.6.4)
with the `WHCRP048.CUL` of each folder beside the FileX, and nothing else changed. Every value
of both files is compared as DSSAT writes it, for the six treatments.

| Folder | The cultivar file | What it shows |
| --- | --- | --- |
| `decimals/` | The stock file with more digits in every coefficient below 100 (71.0 is 71.05, 0.25 is 0.295, 3.20 is 3.245), in the six columns of each | `OPTEMPXY2K.for:279-286` writes the twenty coefficients to `DSSAT48.INH` with the decimals of their position (`10F6.1, F6.2, 3F6.1, F6.1, 3F6.2, 2F6.1`) and `CRP_SeasInit` reads that file: P2 is 71.1, VEFF 1.04, LAFV 0.29, SHWTS 3.24 |
| `nocoeff/` | The stock file with -99 for LA1S, SHWTS, G#WTS and GWTS (and `warning.zip`, the `WARNING.OUT` of the run) | `XREADR` (`CSREADS.for`, with `STANDC` of `CSUTS.for`) takes the words of the line of `DSSAT48.INH`, not its columns. SHWTS is written `-99.00`, with no blank after the `0.00` of LAFR: `0.00-99.00` is no number, LAFR is -99 with two warnings of `CSUTS` (and then the 0.1 that `CRP_SeasInit` gives a missing LAFR), and every code after it gets the cell of the next one. `CRP_SeasInit.for:1774-1852` then sets the four coefficients and tells of each |

The line of the cultivar in the `DSSAT48.INH` of each run is in the test. To regenerate, put
the cultivar file of the folder beside the experiment files and run
`dscsm048 CSCRP048 A KSAS8101.WHX`.

### The errors of the grain nitrogen (`cscrp_errors/`, `tests/test_cscrp.py`)

`Plantera.OUT` and `Plantres.OUT` of two mode-A runs of `CSCRP048` (DSSAT-CSM v4.8.6.4), each
with two treatments of `RORO7401.WHX` and `VBOSE` = A: the third one, and the same crop sown a year
later without fertilizer, whose season ends with the weather (day 365 of 1975) before the harvest.
`roro7401_gnam` has the stock FileA, with the measured grain N under `GNAM`; in `roro7401_hnam`
the column is `HNAM`. `CRP_Output.for:2876` gives the error of `HNAM` only when `GNAM` has a
measured and a simulated value: with an `HNAM` in the FileA `GNAM` is not read (line 750) and the
error is -99, and the simulated `GNAM` of the crop before gives the second treatment, which has no
grain, an error of -230 %.

### Odd measurements (`cscrp_odd_measurements/`, `tests/test_cscrp.py`)

Three treatments of `RORO7401.WHX` with `VBOSE` = A and a FileA and a FileT written for the test
(DSSAT-CSM v4.8.6.4, mode A, `CSCRP048`): zeros, -9 and -99.9 among the missing values and dates
that are the day of the year of a column `YEAR`, one of them before the planting. `CRP_Output.for:700-805`
keeps an `HWAM` of zero when there is no `GWAM`, gives -99 for a grain N below or equal to zero and
for a number of grains below zero, dates a day of the year with `CSYDOY`, which drops the century
(not that of `EDAT`), and counts the days to a double ridges date (`DRDAT`) of zero. The FileT has `GWAD` and `HWAD`: a
heading `GW..` is renamed `HW..` (line 895) and the first of both columns completes the yield of the
third treatment (`Phenolm.OUT`, `Plantrem.OUT`, `Plantera.OUT` and `Evaluate.OUT`).

`year_2000/` and `year_missing/` have another FileA and FileT of the same experiment and its
`WARNING.OUT` (`tests/test_cscrp_messages.py`): no `ADAT`, an `MDAT` that is a day of the year and a
`YEAR` of 2000 or -99. `PSDATM = CSYDOY(YEARM,PSDATM(L))` (line 786) gives the date to all the stages,
with 2000 the same day of the year: the FileT is then not asked for the anthesis, as it is with -99.

### The daylength factor (`cscrp_daylength_factor.zip`, `tests/test_cscrp.py`)

`CRP_Growth.for:488-491` computes the daylength factor of the long-day response of the wheat
and barley species files (`PPSEN = LQ`) with `(PPTHR-DAYLT)**PPEXP`. `PPEXP` is a variable,
read from the species file (2.0): the program calls `powf`, whose square is not always the
rounded product. A build of DSSAT-CSM v4.8.6.4 whose `CRP_Growth` writes the date and `DF`,
`DFNEXT`, `DAYLT`, `PPTHR` and `PPEXP` in hexadecimal after those statements ran
`dscsm048 CSCRP048 C RORO7401.WHX 1`:

| File | The species file | The run |
| ---- | ---------------- | ------- |
| `stock.txt` | As distributed (`PPTHR` 20, `PPEXP` 2) | 268 days. On day 26 of 1975 `DF` is `0x3E24A0D8`, and `0x3E24A0E0` with the product: the only day of the 12,513 of the five experiments (every treatment) where the two differ, in each of the eight treatments of `RORO7401.WHX` |
| `threshold14_exponent2.txt` | `PPTHR` 14, `PPEXP` 2 | 243 days, 97 of them longer than the threshold: `powf` raises the negative difference to a whole exponent, and the factor is limited to the interval from 0 to 1 |
| `threshold14_exponent3.txt` | `PPTHR` 14, `PPEXP` 3 | 256 days, 110 of them longer than the threshold |
| `threshold14_exponent1.5.txt` | `PPTHR` 14, `PPEXP` 1.5 | `powf` gives no number for a negative base and an exponent that is not whole: DSSAT-CSM stops with a floating-point exception (exit code 3) on day 93 of 1975, the first that is longer than the threshold; the file ends the day before. cropsimpy raises `FloatingPointError` that day |

### The evaporation from the soil (`cscrp_surface_residue.zip`, `tests/test_cscrp.py`)

`plant.for` gives CSCRP the evaporation from the soil (`ES`), which `CRP_Growth.for:287` adds
to the water that the roots take (`TVR1 = (TRWU*10.0+ES)`) before its fifth call of `EVAPO`.
With residue on the surface the mulch evaporates too (`EMAA` of `ET.OUT`), and the
evaporation of the day, which cropsimpy gave the model, is not that of the soil.
`cscrp_surface_residue.zip` is `KSAS8101.WHX` with the 6500 kg/ha of residue of its initial
conditions left on the surface (`ICRIP` 0), and `ET.OUT`, `PlantGro.OUT` and `Summary.OUT`
of `dscsm048 CSCRP048 C KSAS8101.WHX 1` (DSSAT-CSM v4.8.6.4): 261 days, 224 with
evaporation from the mulch. The test compares every day and column of both daily files and
what the model is given with `ESAA` of each day.

That call computes the canopy temperature from `EO`, and the sum stays in a variable that a
crop with no tops compares with its maximum concentration of reserves
(`CRP_Growth.for:1900-1905`). No output of the experiments followed the other number: with
the residue on the surface the five experiments of CROPSIM and those of the other new models
agreed with DSSAT-CSM in every value (17,256,388, with CERES-Maize) before and after.

## The products that the evaluation rounds (`brpi0202_ixim_autoplant/`, `tests/test_evaluate_real_products.py`)

`Summary.OUT` and `Evaluate.OUT` of `dscsm048 MZIXM048 A BRPI0202.MZX` (DSSAT-CSM v4.8.6.4,
with the ecotype file of `inputs/mzixm_corrected/`), with PLANT = A and a planting window from
the start of the simulation (PFRST 02060, PLAST 02105) as the only changes to the stock file.
Every value of both files is compared as DSSAT writes it, for the eight treatments.

`MZ_OPHARV.for:442-450` writes `NINT(WTNCAN*10.)`, `NINT(CANWAA*10)` and `NINT(CANNAA*10)` to
`Evaluate.OUT` and to the table of `OVERVIEW.OUT` (`WH_OPHARV` of NWheat does the same), and
`OPVIEW.for:293` `NINT(WTNCAN*10.)` to the line of each growth stage. The products are single
precision. In treatment 1 the tops at anthesis are 568.3499755859375 g/m2; ten times that is
5683.499755859375, the nearest single is 5683.5, and DSSAT writes 5684 kg/ha. A product in
double precision rounds to 5683.
## A rice crop that is never planted (`dtsp8502_rice_unplanted/`, `tests/test_rice_autoplant.py`)

`Summary.OUT` and `Evaluate.OUT` of `dscsm048 RICER048 A DTSP8502.RIX` (DSSAT-CSM v4.8.6.4) with
PLANT = A and the planting window 85246 to 85291 as the only changes to the stock file. No
treatment is planted and `YRPLT` stays at -99. `RI_Opharv.for:356-369` asks for a planting date
only for the days to maturity: the days to the panicle initiation are `TIMDIF(-99, 9999999)`,
3653232, and those to an anthesis date of zero are 99. DSSAT writes them in `Evaluate.OUT` and
in the table of `OVERVIEW.OUT`, and cropsimpy does too.

## Two-digit years of the automatic management (`two_digit_years/`, `tests/test_two_digit_years.py`)

`Y4K_DOY` (`Utilities/DATES.for`) gives its century to a date that an experiment file writes
with five digits. With a weather file whose dates have seven digits, `MAKEFILEW` keeps the first
date of the file (`FirstWeatherDate`) and the date is placed in the hundred years that start on
it; a date outside them stops DSSAT-CSM. Without one, the years up to 35 are of this century.
In the 1,866 treatments of `dssat-csm-data` this moves a date in 119 treatments of 27 files, and
only the window of the automatic planting (`PFRST`, `PLAST`) and the latest date of the automatic
harvest (`HLAST`): placeholders that DSSAT-CSM reads only with `PLANT` or `HARVS` = A or F
(`IPSIM`; CROPSIM reads its own with `PLANT` = A or F, `CRP_SeasInit`). cropsimpy gives them that century
(`cropsimpy.core.dates.weather_century`).

Each case is a stock experiment with `PLANT = A` or `HARVS = A` as its only change, run with
`dscsm048 A <FileX>` (DSSAT-CSM v4.8.6.4), in the layout of `crgro/`: a folder per experiment
with the file that DSSAT-CSM ran and its `Summary.OUT`, the numeric reports in `reports.zip` and
the reports that are text in `supplemental.zip`. Every value is compared at the precision that
DSSAT prints, and `OVERVIEW.OUT`, `EnvSum.OUT`, `WARNING.OUT`, `INFO.OUT`, `MgmtEvent.OUT` and
the balances as text.

| Case | Experiment | What it shows |
|---|---|---|
| `planting_sb` | `GAGR0201.SBX` (6 treatments) | `PFRST` 82050 with weather from 1996001: a window of 2082. Never planted, the season ends on the reported harvest date |
| `planting_sb` | `LQBR1905.SBX`, treatments 1 to 4 | The window (2018-001) closes without a planting: `YRPLT` = -99, and CROPGRO sets its harvest stage on that day, which `OPVIEW` writes to `OVERVIEW.OUT` (`YRDOY >= YRPLT`) and `OpMgmt` to `MgmtEvent.OUT` |
| `planting_su` | `TRKO1601.SUX` (2) | `PFRST` 15001 with weather from 2016001: a window of 2115. The weather ends first: the harvest stage is an event and not a line of `OVERVIEW.OUT` (`YRPLT` is still 9999999) |
| `planting_mz` | `GAGR0201.MZX` (6) | The same window with CERES-Maize: `Summary.OUT`, `Evaluate.OUT`, `EnvSum.OUT` and `OVERVIEW.OUT` |
| `harvest_fx` | `GSDX2001.FXX` (1) | `HLAST` 02001 with weather from 2020001: harvested at maturity, before a latest date of 2102 |
| `harvest_su` | `TRKO1501.SUX` (2) | `HLAST` 01001 is 2101. The first treatment is never harvested and `DEMAND` ends its run with an error code |
| `stopped` | `LQBR1905.SBX`, treatment 5 | Starts after its window: `ERROR.OUT` of DSSAT-CSM ("Automatic planting date is defined prior to the start of simulation"), and a `ValueError` here |
| `planting_cscrp` | `KSAS8101.WHX` (6) with CROPSIM, `PFRST` 80200 and `PLAST` 80230 | Its weather files rewritten with dates of seven digits (`KSAS8101.WTH`, `KSAS8201.WTH` of the folder), which no wheat experiment has: a window of 2080, never planted, and the season ends with the weather |
| `planting_cscrp/late` | The same with `PFRST` 80279 | More than 99 years after the first date of the weather file: `ERROR.OUT` of DSSAT-CSM ("Input date is greather than 99 years after start simulation date", key `Y4KDOY`), and a `ValueError` here |

The first four treatments of `LQBR1905` are run from a copy of the file that has only those four
lines in its section of treatments, because DSSAT-CSM stops at the fifth.

### What the runs show of DSSAT-CSM

- **A run that a module ends with an error code.** `DEMAND.for:257-263` has room for 300 cohorts
  of flowers. On the day after the 300th from the first flower it warns ("Number of flower
  cohorts exceeds maximum limit of  300") and calls `ErrorCode` (`Utilities/ERROR.for`), which
  sets `CONTROL % ErrCode` to 100, the end of the season to that day, and warns "Run       1
  will be terminated.". With an error code `SUMVALS` (`OPSUM.for:1326-1333`) stores -99 for every
  value that a module sends at the end of the season, so `Summary.OUT` keeps only what `LAND`
  gave it (the start of the simulation, the planting date and the last day); `EnvSum.OUT` has
  -99 in every column; `OPVIEW` and `OPSTRESS` write "*** SIMULATION ABORTED, ERROR CODE 100
  ***" and "See Warning.OUT file for additional information." in the place of their tables;
  `Evaluate.OUT` has -99 for the simulated values; `OpMgmt` reports the yield that `OPSUM` has,
  -99 kg/ha, and ten times its by-product, -990 kg/ha; and `LAND` ends with "Simulation ended
  with error code 100" in `WARNING.OUT` and `INFO.OUT`.
- **`EnvSum.OUT` after a first run without a crop.** `OPSUM` writes the line of a first run that
  was never planted, or that ended with an error code, in the line of the header of the file.
  The file is compared as text.

`scripts` of the review: the scan of the dates is `y4k_scan.py`, the references are those of
`gen_y4k_refs.py` and `gen_cscrp_y4k.py`, and `gen_two_digit_tests.py` builds this folder from
them.

## Wheat with a harvest level (`wheat_harvest/`, `tests/test_wheat_harvest_level.py`)

No wheat or barley experiment of `dssat-csm-data` has harvest details, so the stock files never
reach what CERES-Wheat (CSCER), CROPSIM (CSCRP) and NWheat (WHAPS) do with a harvest date. Each
case is `KSAS8101.WHX` with a harvest level of one date in its six treatments and other
simulation controls, run with `dscsm048 <MODEL> A KSAS8101.WHX` (DSSAT-CSM v4.8.6.4). The folder
of a case has the file that DSSAT-CSM ran and its `Summary.OUT`; `Evaluate.OUT`, `OVERVIEW.OUT`,
`PlantGro.OUT`, `WARNING.OUT` and, in one case, the seasonal N balances are in `reports.zip`.
Every value is compared at the precision that DSSAT prints, and `OVERVIEW.OUT` and the balances
line by line.

| Case | Model | Controls | Harvest of DSSAT-CSM |
|---|---|---|---|
| `cscer_automatic` | CSCER048 | `PLANT` = A, `HARVS` = A, harvest date 82190 | 1982-190 in the first run, and the last day of the weather (1982-213) in the other five |
| `cscrp_automatic` | CSCRP048 | The same, `PH2OL` = 0 | At maturity, 1982-174 |
| `cscrp_given_date` | CSCRP048 | `PLANT` = R, `HARVS` = A, `PH2OL` = 0 | 1982-190 |
| `cscrp_stage` | CSCRP048 | `HARVS` = G, a stage that the crop does not reach | The weather ends on 1982-213 |
| `cscrp_days` | CSCRP048 | `HARVS` = D, 200 days written `00200` | 1982-124, before anthesis |
| `nwheat_before_maturity` | WHAPS048 | `HARVS` = R, harvest date 82150 | 1982-150, after anthesis |
| `nwheat_after_maturity` | WHAPS048 | `HARVS` = R, harvest date 82190 | 1982-190, 16 days after maturity |

### What the runs show of DSSAT-CSM

- **CERES-Wheat keeps the planting year of the crop before.** `CER_Init.for:321-323` moves the
  harvest date to the year of the planting (`PLYEAR + HYEAR - PLYEARREAD`), and reads the
  planting date, and with it `PLYEARREAD` and the emergence date, only when the planting is not
  automatic. `CER_Output.for:744` leaves in `PLYEAR` the year in which the crop was planted.
  With an automatic planting the first run has both years zero and harvests on its date; every
  run after it adds the planting year of the crop before to a `PLYEARREAD` that is still zero,
  and its harvest date is in the year 3963.
- **CROPSIM reads the limits of the automatic planting only for an automatic planting**
  (`CRP_SeasInit.for:61-76`, `PFRST` to `PSTMN`, `HFRST` and `HLAST`), and keeps those of the
  crop before otherwise (zero in a first run). `CRP_Integrate.for:1074-1079` harvests an
  automatic harvest once the crop is mature and the water of the first layer, a fraction, is
  between the limits of soil water, which are percentages: on the day of maturity with a lower
  limit of zero, and never with the usual 40, when the season ends on the harvest date.
- **The last day of a season leaves no senesced matter to the soil.** `CSCRP_Interface.for:236`
  and `CSCERES_Interface.for:161` move what the crop senesced to its harvest residue on the day
  on which the season ends (`YREND` = `YRDOY`), whatever ends it: the harvest of the crop model,
  the weather or the management.
- **A number of days after planting may have five digits.** `IPHAR` (`IPMAN.for:650`) reads the
  cell as a number and gives it a century only when `HARVS` is not D.
- **CROPSIM turns the days after planting into a date** (`CRP_SeasInit.for:336-349`), which
  `CRP_Integrate.for:1119` compares with the days after planting: the crop model never harvests
  by itself, and the management ends the season. On that date, though, `CRP_Integrate.for:1492`
  works out what is harvested and `CRP_Output` writes the lines of a harvest: the season ends
  with the products of the crop as it stands.
- **The phase of the whole cycle of a crop that is not mature** ends in `Harvest`, which
  `CRP_Output.for:1808` writes as a constant of seven characters in a field of ten: to the
  right, unlike the names of the stages.
- **NWheat has no N in the grain of a crop harvested before maturity.** `WH_GROSUB.for:3410`
  works out `GNUP` and `XGNP` only on the day of maturity; they are zero otherwise
  (`Summary.OUT`, `Evaluate.OUT` and `OVERVIEW.OUT`), with a grain yield that is not.
- **NWheat has no water stress of photosynthesis from the day of maturity on.** `WH_PHENOL`
  leaves the stage of grain filling on that day, and `WH_APSIM.for:743-749` then sets `SWFAC`
  to 1 instead of calling `WH_GROSUB`; the other factors keep their values. The phase from
  planting to harvest of `OVERVIEW.OUT` ends the day before the harvest (`WH_OPHARV.for:267`),
  so the day of maturity and those after it are part of it only with a later harvest.

The other models of the review were run with the same seven harvests (`gen_cscrp_harvest.py
--others`: `CSKU8201.SGX`, `IRPL8501.RIX` and `FLSC8101.MZX` with IXIM) and agree with DSSAT-CSM
in every value, but for the rice case below.

## Rice harvested early, and the run after it (`rice_days_from_transplanting/`, `tests/test_rice_days_from_transplanting.py`)

`IRPL8501.RIX` with a harvest 60 days after planting in its ten treatments (`HARVS` = D), run
with `dscsm048 RICER048 A IRPL8501.RIX`; the folder has the file, its `Summary.OUT` and
`FloodN.OUT` in `reports.zip`. `FLOOD_CHEM` (`Flood_Chem.for:186-195`) takes the bulk density of
the two top layers of a puddled soil from the days after transplanting (`FLOODN % NDAT`), with
which the soil settles in 65 days. `LAND` keeps the record of the flood water from run to run,
and only the rice model writes those days in it, from its planting day on (`RICE.for:369`).
Before the planting of a run `FLOOD_CHEM` reads the days of the rice crop before: nothing shows
when that crop stood 65 days or more, as in every stock experiment; after one that was harvested
at 60 days, the density of the first layer (`FLBD`) is 0.73 and 0.93 g/cm3 in the days in which
that of the first run is 0.75 and 0.95. The test runs the first three treatments in one process
and the second one alone.

## Cabbage planted automatically (`cabbage_automatic_planting/`, `tests/test_cabbage_automatic_planting.py`)

`IBMC9601.CBX`, a transplanted crop, with `PLANT` = A and a window of 45 days from the start of
the simulation (`gen_crgro_autoplant.py`), run with `dscsm048 A IBMC9601.CBX`. The folder has the
file, its two weather files, the profile of its soil (`SOIL.SOL`), `Summary.OUT`, and
`Evaluate.OUT`, `OVERVIEW.OUT` and `PlantGro.OUT` in `reports.zip`. The same change was run in
31 other experiments, transplanted and sown: the 32, of ten crops, agree with DSSAT-CSM in their
147 treatments (7.1 million values).

- **The planting stage of an automatic planting.** `RSTAGES` sets `STGDOY(15)` to the planting
  date when the season starts and on the planting day, and `AUTPLT` gives -9999999 until the
  crop is planted. The transplanting (`RSTAGES`, `VSTAGES`, `PHENOL`) happens on that day.
- **The phase of cabbage before its planting.** `LAND` calls CROPGRO for its outputs every day,
  and `OPHARV.for:302` has every day after the planting stage in the first phase of cabbage,
  which has no name: the days before an automatic planting are in it (six here, of 99), and
  the planting day is not. A cabbage that is never planted has the whole season in it.

## Every row of the cultivar files (`cultivar_rows/`, `tests/test_cultivar_rows.py`)

The experiments of `dssat-csm-data` use a handful of the cultivars of each genotype file. One
treatment of an experiment of each of these models was run with every row of its cultivar file,
the rows of the limits and of the defaults included, as treatments 1 to N of a copy of the
experiment file (`gen_cultivar_sweep.py`, `dscsm048 <MODEL> A <experiment>`, DSSAT-CSM
v4.8.6.4). Every output file is compared at the precision that DSSAT prints.

| Model | Experiment and treatment | Cultivar file | Rows run | Rows that stop DSSAT-CSM | Values compared |
|---|---|---|---|---|---|
| WHAPS048 | `KSAS8101` 2 | `WHAPS048.CUL` | 15 | 2 | 1,308,413 |
| CSCRP048 | `KSAS8101` 2 | `WHCRP048.CUL` | 7 | 2 | 378,117 |
| CSCRP048 | `IEBR8201` 1 | `BACRP048.CUL` | 6 | 0 | 498,162 |
| MZIXM048 | `FLSC8101` 2 | `MZIXM048.CUL` | 130 | 4 | 5,369,120 |
| SGCER048 | `CSKU8201` 1 | `SGCER048.CUL` | 57 | 0 | 2,832,946 |
| RICER048 | `IRPL8501` 1 | `RICER048.CUL` | 57 | 0 | 2,281,505 |

IXIM was run with the ecotype file whose row of `IB0001` is complete (see the section of
CERES-IXIM-Maize). Three cases are kept as tests, each a folder with the file that DSSAT-CSM
ran, its `Summary.OUT`, and `Evaluate.OUT`, `OVERVIEW.OUT`, `PlantGro.OUT` and (CROPSIM)
`PlantN.OUT` in `reports.zip`: `cropsim_wheat` and `cropsim_barley`, the two runs of CROPSIM of
the table, and `sorghum`, which is `CSKU8201` treatment 1 with `MAXIMA`, `MINIMA` and `MAXIMA`
again (`gen_cultivar_rows_tests.py`).

### What the runs show of DSSAT-CSM

- **CROPSIM reports the resource productivity of the last crop that matured.**
  `CRP_Output.for:1819-1853` works out the dry matter and the yield per unit of rain, of
  evapotranspiration, of transpiration, of irrigation, of N applied and of N uptake with the
  last lines of the overview, which it writes for a crop that matured or that the model
  harvested (`PDAYS(MSTG)` > 0 or a harvest today), and lines 3292-3332 for a run without
  overview. They are variables of the module, and nothing clears them: a crop that fails or
  that the weather file ends sends those of the crop before to `Summary.OUT` (`DMPPM` to
  `YPNUM`), and nothing (-99) in the first runs of a process. In `cropsim_wheat` only `NEWTON`,
  the fifth, matures: the four crops before it have no productivity, and the two after it, which
  the winter kills with 46 kg/ha of dry matter, have that of `NEWTON`.
- **CROPSIM writes the last day twice, the second time without the N uptake.** When a season
  ends that the model did not harvest, `CRP_Output` is called once more. It starts by marking
  as unknown what a cycle that was not completed leaves so (`CRP_Output.for:59-68`: the maximum
  leaf area, the N uptake, the yield), and then writes the daily lines of the day again:
  `PlantN.OUT` ends with two lines of the same day, with `NUAC` 227.2 and -99.0 for `MAXIMA`.
- **`EVAPO` leaves its potential evaporations as they are when it is asked for the canopy
  temperature.** `CRP_Growth.for:287-290` sets `TVR1` to the evapotranspiration of the day and
  calls `EVAPO` with it, `TVR2` and `TVR3` in the place of the three potential evaporations and
  with the task `C`, with which `EVAPO` (`CSCRP.for:619`) works out the energy budget only.
  `TVR1` is also the concentration of reserves that `CRP_Growth.for:1900` works out when the
  crop has tops, to send to the roots what exceeds `RSPCX`. A crop without tops (the row of
  defaults of barley, whose weights turn negative in winter) is left with the
  evapotranspiration, which is above that fraction: its reserves, negative, go to the roots
  (`RWAD` from -2432 to -1751 kg/ha on 1983-041, and `LWAD` -1135).
- **CROPSIM writes as text some values of its seasonal files** (`Csopline` of
  `AMAX1(-99.0, value)`, `CRP_Output.for:1380-1391`): a value below -99 is missing in
  `Evaluate.OUT`, `Plantres.OUT`, `Plantrem.OUT` and `Plantsum.OUT`, as the N harvest index of
  -147 of that barley crop, and is written as it is in `OVERVIEW.OUT`.
- **A sorghum crop that does not mature reports the grain N of the crop before.**
  `SG_PHENOL.for:724-731` works out `GNUP` on the day of maturity, and no initialization of
  CERES-Sorghum sets it (`SG_OPHARV.for:218-230` clears the other products). `MAXIMA`, in the
  field when the weather file ends, has a `GNAM` of 0 in the first run and the 35 kg/ha of
  `MINIMA` in the third.
- **Eight rows name an ecotype that the ecotype file of their model does not have**, and
  DSSAT-CSM stops when it is asked for one of them: `999991` and `999992` of `WHAPS048.CUL`
  (ecotypes `999991` and `999992`; error 7 of `WHAPS`), `AW0071` and `CI0001` of `WHCRP048.CUL`
  (ecotype `CI0001`; `AMAKE1` does not find the level), and `999991`, `999992`, `IB9999` and
  `IB9998` of `MZIXM048.CUL` (ecotypes `DFAULT`, `IB0099` and `IB0098`; error 7 of `MZPHEN`).
  `Ecotype.from_eco` raises `KeyError` for them.

## Seasonal runs of the new crop models (`seasonal_models.zip`, `tests/test_seasonal_models.py`)

The seasonal experiments of DSSAT (`Seasonal/`) are of the crops of the older models. One
treatment of an experiment of NWheat, CERES-IXIM and CROPSIM was run for several seasons with
DSSAT-CSM v4.8.6.4 (`dscsm048 <MODEL> N BATCH.v48`, a batch file with treatment 1): the
experiment file with the number of seasons in `NYERS`, `FNAME = N`, `GROUT = Y`, `NIOUT = Y`
and `VBOSE = N`, and nothing else changed but the weather method of the wheat. Each folder of
the archive keeps the experiment file that was run, `Summary.OUT`, `PlantGro.OUT` and
`PlantN.OUT`. The test compares every field of the summary from `SDAT` on as DSSAT-CSM wrote
it, and every day and column of the two daily files at the precision it printed.

| Folder | Experiment, model | Seasons | What it exercises |
| ------ | ----------------- | ------- | ----------------- |
| `nwheat/` | `Wheat/RORO7401.WHX` 1, `WHAPS048` | 3, `WTHER = S` (`RORO.CLI`) | The state of NWheat and of the generator from season to season. The model follows the last bits of the generated weather: with the functions of Python rounded to single precision 20 of the 814 days had other bits, and the stem weight of day 89 of 1975 (`VWAD`, `CWAD`) was printed as 647 where DSSAT-CSM prints 648 |
| `cscrp-wheat/` | The same, `CSCRP048` | 3, `WTHER = S` | CROPSIM over three seasons that it harvests |
| `ixim/` | `Seasonal/UFGA8201.SNX` 1, `MZIXM048` | 3, `WTHER = W` (`UFGA.CLI`) | CERES-IXIM in a seasonal experiment of maize, with the ecotype file of `inputs/mzixm_corrected/` |
| `cscrp-barley/` | `Barley/IEBR8201.BAX` 1, `CSCRP048` | 2, its weather files | The weather ends on day 274 of 1983: the second season starts on day 298, finds no weather and ends there. `Evaluate.OUT` and `Plantsum.OUT` of the run are in the folder too |

CROPSIM is called to write the end of a season that it did not harvest only if it has not
written the end of one in the run (`CSCRP.for:229`, `SEASENDOUT.NE.'Y'`): `CRP_Output.for:3421`
sets the flag after the first harvest, and only `CRP_RunInit.for:414` clears it, once in a
seasonal run. The second season of `cscrp-barley/` has no line in `Evaluate.OUT` and
`Plantsum.OUT`, and its line of `Summary.OUT` holds what `OPSUM` starts a season with: -99 in
the fields of the crop, the planting date of the experiment moved by a year (`PDAT` 1983319)
and the day the season ended (`HDAT` 1983298).

## Inputs beyond those of the experiments (`beyond_the_experiments/`, `tests/test_beyond_the_experiments.py`)

The experiments of DSSAT sow their crops in a narrow range of conditions. One treatment of an
experiment of each new model was run with DSSAT-CSM v4.8.6.4 over a range of one input
(`gen_input_sweeps.py`, `dscsm048 <MODEL> A <experiment>`), and every output file compared at
the precision that DSSAT prints:

| Range | Runs of each model | Treatment |
|---|---|---|
| Sowing date | 24, every 15 days through a year, emergence simulated | `RORO7401` 1 (NWheat and CROPSIM wheat), `IEBR8201` 1, `SIAZ9501` 1, `ITHY8001` 1, `UAFD0011` 1 |
| Sowing date with no rain and no irrigation | 12, every 15 days, with weather files of `RAIN` 0 | those of the sowing date, rice with `IRPI8001` 1; also CERES-Maize with `SIAZ9501` 1 |
| Sowing depth | 13, from 0.5 to 30 cm | `KSAS8101` 1 (NWheat and CROPSIM wheat), `IEBR8201` 1, `UFGA8201` 1, `ITHY8001` 1, `IRPI8001` 1 |
| Sowing depth on a shallow profile | 9, from 20 to 120 cm, on `IBRI910001` (50 cm deep) and on `IB00000003` (60 cm) | those of the sowing depth; also CERES-Maize with `UFGA8201` 1 |
| Population | 13, from 0.1 to 1500 plants per m2 | those of the sowing depth |
| Soil | 124, each profile of `SOIL.SOL` | those of the sowing depth, rice with `IRPL8501` 1 |
| Initial water table (`ICWD`) | 10, from 15 to 300 cm deep | those of the soil |

The models are APSIM-NWheat (`WHAPS048`), CROPSIM (`CSCRP048`) with wheat and with barley,
CERES-IXIM (`MZIXM048`, with the ecotype file whose row of `IB0001` is complete), CERES-Sorghum
(`SGCER048`) and CERES-Rice (`RICER048`). CERES-IXIM with 400 plants per m2 or more stops
DSSAT-CSM itself (a floating point exception), and those three runs have no reference.

Twenty-three cases are kept as tests, each a folder with the file that DSSAT-CSM ran, the
profiles of its soils (`SOIL.SOL`, which DSSAT-CSM read from the folder of the run), its
`Summary.OUT`, and `PlantGro.OUT`, `Evaluate.OUT`, `OVERVIEW.OUT`, `WARNING.OUT` and the
reports named below in `reports.zip` (`beyond_fixtures.py`). The weather files with no rain of
the dry cases are in `weather_without_rain/`, and the one with a radiation of 0.5 MJ/m2 on
every day of the case of dim light in `weather_without_light/`.

| Case | Model | Treatment | Runs | Also compared |
|---|---|---|---|---|
| `maize_dry_seedbed` | MZCER048 | `SIAZ9501` 1 with no rain, sown on its date and 15 days later | 2 | |
| `ixim_dry_seedbed` | MZIXM048 | the same | 2 | |
| `nwheat_dry_seedbed` | WHAPS048 | `RORO7401` 1 with no rain, sown 90, 120 and 135 days later | 3 | `Weather.OUT` |
| `nwheat_deep_sowing` | WHAPS048 | `KSAS8101` 1 sown 18, 21 and 25 cm deep | 3 | `Weather.OUT` |
| `rice_deep_sowing` | RICER048 | `IRPI8001` 1 sown 12 and 15 cm deep | 2 | |
| `cropsim_wheat_stand` | CSCRP048 | `KSAS8101` 1 with 800 and 1500 plants per m2 | 2 | |
| `cropsim_barley_stand` | CSCRP048 | `IEBR8201` 1 with 800 and 1500 plants per m2 | 2 | |
| `nwheat_lowland_soil` | WHAPS048 | `KSAS8101` 1 on `IBRI910024` | 1 | `SoilWat.OUT` |
| `nwheat_water_table` | WHAPS048 | `KSAS8101` 1 with a water table 30 and 80 cm deep | 2 | `SoilWat.OUT` |
| `cropsim_water_table` | CSCRP048 | `KSAS8101` 1 with a water table 60 and 80 cm deep | 2 | `SoilWat.OUT` |
| `ixim_air_dry_topsoil` | MZIXM048 | `UFGA8201` 1 on `IBAR910043` | 1 | `GHG.OUT`, `SoilWat.OUT` |
| `sorghum_air_dry_topsoil` | SGCER048 | `ITHY8001` 1 on `IBAR910043` | 1 | `GHG.OUT`, `SoilWat.OUT` |
| `cropsim_soil_message` | CSCRP048 | `KSAS8101` 1 on `IB00830002` | 1 | `INFO.OUT` |
| `maize_seed_below_the_profile` | MZCER048 | `UFGA8201` 1 on `IB00000003`, sown 20, 55 and 65 cm deep | 3 | `N2O.OUT` |
| `ixim_seed_below_the_profile` | MZIXM048 | `UFGA8201` 1 on `IB00000003`, sown 55 and 65 cm deep | 2 | `N2O.OUT` |
| `sorghum_seed_below_the_profile` | SGCER048 | `ITHY8001` 1 on `IB00000003`, sown 55 and 65 cm deep | 2 | `N2O.OUT` |
| `rice_seed_below_the_profile` | RICER048 | `IRPI8001` 1 on `IB00000003`, sown 55 and 65 cm deep | 2 | |
| `nwheat_seed_below_the_profile` | WHAPS048 | `KSAS8101` 1 on `IB00000003`, sown 55 and 65 cm deep | 2 | |
| `rice_pregerminated_after_sown` | RICER048 | `IRPI8001` 1 as it is (`PLME = S`) and with pregerminated seed (`PLME = P`), in one process | 2 | |
| `rice_pregerminated` | RICER048 | `IRPI8001` 1 with pregerminated seed, alone | 1 | |
| `rice_old_seedlings_first` | RICER048 | `IRPL8501` 1 (seedlings of 23 days) with seedlings of 60 days, alone | 1 | |
| `rice_dim_light` | RICER048 | `IRPI8001` 1 under 0.5 MJ/m2 of radiation a day, with 200, 5 and 1 plants per m2 | 3 | |
| `rice_old_seedlings` | RICER048 | `IRPL8501` 1 with seedlings of 45, 60 and 100 days, in one process | 3 | |

### What the runs show of DSSAT-CSM

- **The overview of a maize crop that does not germinate has a line cut short.** `MZ_PHENOL`
  and `MZ_IX_PHENOL` write the failure with `FORMAT 3500`, which has the days in it
  (`F7.3`): `WRITE (MESSAGE(1),3500) DSGT` for `WARNING.OUT`, and `WRITE (NOUTDO,3500)`, with
  no number, for the overview (`MZ_PHENOL.for:575-582`). The line of `OVERVIEW.OUT` ends where
  the number was to be: `Crop failure because of lack of germination within`.
- **NWheat ends a crop that does not germinate, or whose seed is too deep, with no plants.**
  `WH_PHENOL.for:907-927` and `993-1006` set `PLTPOP = 0.00` and `GPP = 1.0`, and write
  `Crop failure because of lack of germination within 15 days of sowing` (with the key
  `MZPHEN`) or, with ten blanks before it, `Seed ran out of metabolite due to deep planting`
  (key `WHPHEN`) to `WARNING.OUT` and to `OVERVIEW.OUT`.
- **NWheat reports the vapour pressure deficit of the last day of growth of the crop before.**
  `WH_GROSUB.for:3198-3214` is the only place that gives the weather module the temperature of
  the canopy and the two reports of the vapour pressure deficit (`VPDF` and `VPD` of
  `Weather.OUT`), in the `WEATHER` variable of `LAND`, which no run of a process clears. It
  returns before them on the day that the crop fails (`WH_GROSUB.for:1754`,
  `IF (MDATE == YRDOY) RETURN`). A crop that does not germinate has, from the first day of its
  season, the factor of 0.46 and the 2.34 kPa of the last day of the crop before it in the
  process, and 0.00 if it is the first.
- **The water table that NWheat asks for is the managed one.** `WH_GROSUB` reads
  `GET('WATER','WTDEP')`, which `WaterTable` sets to the depth of the water table that it
  keeps, 1000 cm when the experiment has none, and not the depth to the first saturated layer
  that `SoilWat.OUT` reports (`DTWT`). On the lowland soil `IBRI910024`, 51 cm deep, whose lower
  layers are saturated on 89 of the 262 days of the run (`DTWT` of 41 to 50 cm), the roots
  reach the bottom of the profile.
- **CERES-Rice says that the seed ran out of reserves, and the crop goes on.**
  `RI_Phenol.for:451-459` writes `Seed ran out of metabolite due to deep planting.` to
  `WARNING.OUT` and, with `(A78)`, to the overview on the day of emergence of a crop sown
  15 cm deep; the crop matures.
- **CROPSIM reads a population of 1000 plants per m2 or more as missing.** The input module
  writes the populations and the depth of the planting line of the temporary file with `F5.1`
  and the seed weight with `F5.0`. A population of 1500 is five asterisks, which the reader of
  CROPSIM returns as -99 with two warnings each time that it reads them (`Problem in
  Tvrfromccde` and `Problem in Tvrfromc`, key `CSUTS`). `CRP_Integrate` assumes a crop failure
  on the day of planting (`Plant population < 0.0`). The leaf area index of that day is the
  product of no area and of a negative population, a negative zero, of which the compiled
  `AMAX1(0.0, ...)` of `CRP_Integrate.for:342-343` makes its maximum: `Summary.OUT` has a
  `LAIX` of `-0.0`, and the overview `Maximum leaf area index -0.0`. gfortran writes the sign of
  a negative zero in every `F` field.
- **`OPWBAL` adds the lateral flow of a water table in single precision.**
  `OPWBAL.for:286` accumulates `CumNetLatFlow`, the water that comes in to keep a managed
  water table (`LATFC` of `SoilWat.OUT`), in a `REAL`: with a water table 80 cm deep the sum
  of 1982-146 is 6117.5 mm, written `6118`, where the sum in double precision is 6117.498.
- **The note of the soil layers is written from single precision.** `SOILDYN.for:1774-1778`
  writes the cation exchange capacity and the adsorption coefficient of each layer of the
  model to `INFO.OUT` with one decimal. A layer that is half of one of 26.4 cmol/kg and half
  of one of 24.5 has 25.45, which the `REAL` nearest to it makes `25.5`.
- **A topsoil drier than air-dry soil starts at a product of single precision.**
  `SOILDYN.for:379` (and `WBSUBS.for:173`) raise the initial water of the top layer to
  `SWAD = 0.30 * LL(L)`. With the lower limit of 0.305 of `IBAR910043` the product of the two
  `REAL` numbers is 0.09150000662, one unit of the last place above the `REAL` nearest to
  0.0915. The solver of the methane model (`Methmod.for`) does not converge to a steady state
  in an aerated soil, where it stops when the difference between two iterations grows, and
  what it leaves follows the last bit of its inputs: the methane fluxes of every day of the
  season (`CH4GED` and `CH4EC` of `GHG.OUT`, of either sign with CERES-IXIM, and the
  equivalents of CO2 that include them) are those of DSSAT-CSM only with that product.
- **A seed in the last layer of the profile, or below it, germinates the day after sowing.**
  `MZ_PHENOL`, `MZ_IX_PHENOL`, `SG_PHENOL`, `RI_Phenol` and `WH_PHENOL` look for the layer of
  the seed with a `DO` loop over the layers of the profile, which ends at `NLAYR + 1` when
  the seed is below them all, and germinate the seed with the water of that layer and of the
  next one (`SW(L0) - LL(L0)` and `SW(L0+1) - LL(L0+1)`). `SOILDYN` gives -99 to every
  property of the 20 layers before it reads the profile, and nothing gives water to a layer
  that the profile does not have: there the water (0) is above the lower limit (-99). Sown 55
  and 65 cm deep in the profile of 60 cm, maize, sorghum and NWheat run out of reserves
  before they emerge (`No emergence. Seed ran out of metabolite.` and `Seed ran out of
  metabolite due to deep planting`, in `WARNING.OUT` and in the overview), and rice emerges
  37 and 43 days after sowing. The roots of maize and of rice start at the seed and go on from
  there, below the profile (`RDPD` of 0.65 m on the first day); those of sorghum stop at the
  bottom of the profile; those of NWheat are at the seed on the day of sowing and at the bottom
  from the next day, since `WH_GROSUB` bounds the root depth with the bottom of the root zone
  after `nwheats_rtdp` sets it to the sowing depth.
- **A planting depth over 100 cm stops the run.** `IPEXP` ends the run with its error 14 when
  the planting depth is not positive or is over 100 cm, for every crop but sugarcane and
  before a crop model reads it: the treatments sown 120 cm deep stop DSSAT-CSM for the seven
  pairs of model and crop, on both profiles.
- **Pregerminated rice starts with the germination of the rice crop before it.** `RI_PHENOL`
  starts a pregerminated crop (`PLME = P`) on its planting day with the thermal time of the
  phase less `P8` (`RI_Phenol.for:216`, `SUMDTT = SUMDTT - P8`). `P8` is the thermal time
  from sowing to germination, which the routine computes on the day that a sown seed
  germinates (and `TRNSPL_PHENOL` for a transplanted crop) and keeps (`SAVE`): nothing sets
  it when a run starts. The pregerminated treatment 1 of `IRPI8001` emerges on day 11 of
  1980 and matures on day 115 when it is the first crop of the process, and on days 13 and
  117 after its sown version in the same process (`dscsm048 RICER048 A IRPI8001.RIX`, whose
  sown treatment emerges on day 16 and matures on day 119). cropsimpy keeps `P8` from one
  rice crop to the next of a session. With the last planting of each experiment
  pregerminated and the others as they are (the experiments with several: `IRPI8001`,
  `UAFD0011`, `UAFD0012`, 39 treatments), 173,473 of 1,421,213 values differed before, in
  the 14 pregerminated treatments, and none of 1,427,079 differs now; with every planting
  pregerminated (7 experiments, 69 treatments, 2,582,537 values) none differed.
- **CERES-Rice says that the seedlings were transplanted too late before the header of their
  run.** A transplanted crop (`PLME = T`) starts on its planting day with the thermal time
  that `TRNSPL_PHENOL` estimates from the age of the seedlings (`PAGE`) and the temperature
  of the nursery. Past the thermal time of the juvenile phase it starts in the phase that
  ends at the panicle initiation and, when the photoperiod induction that the routine
  computes that day is already over (`SIND > 1.0`), `RI_Phenol.for:516-524` writes
  `Seedlings were transplanted too late.` to `WARNING.OUT` and, with `(A78)`, to the
  overview, and the crop goes on in the next phase, which ends at heading. `OPVIEW` writes
  the header of the run in the output step of that day, after the sentence: in
  `OVERVIEW.OUT` it is the last line of the run before, below the line of asterisks that
  ends it, and the second line of the file, below `*SIMULATION OVERVIEW FILE`, in the first
  run of a process. With the seedlings of 23 days of `IRPL8501` aged to 60 days the
  sentence is written, and the first day of the crop is in growth stage 3. The same lines
  for a crop whose nursery the model would simulate from its sowing (`PLME = N`,
  `RI_Phenol.for:618-625`) are never reached: `LAND` calls the crop from the planting day
  on, when such a crop is at its sowing.
- **CERES-Rice ends a crop that weighs nothing at heading.** `RI_Phenol.for:655-667`: with
  1 g/m2 of tops or less at the end of the phase before heading the crop goes to maturity,
  and the routine writes the day (`Day 1980  91:`) and `Crop failure because of severe
  stress.` to `WARNING.OUT` and, between two blank lines (`'(/,A78,/,A78,/)'`), to the
  overview. Under a radiation of 0.5 MJ/m2 a day `IRPI8001` 1 matures with its 200 plants
  per m2 (58 kg/ha of grain) and fails at heading with 5 and with 1 (maturity the next day,
  no yield). With 0.03 plants per m2 or fewer and the radiation of the experiment the
  reference build of DSSAT-CSM stops with a floating point exception before it writes a day
  of `PlantGro.OUT`, and cropsimpy with a division by zero in the leaf nitrogen of its first
  day of output: those runs have no reference.
- **Rice transplanted too late starts with the senescence of the rice crop before it.**
  `RI_GROSUB` computes the factors of the leaf senescence (`SLFW`, `SLFT`, `SLFN`) at the end
  of each day of growth (`RI_Grosub.for:1149-1180`), and `TCARB1`: zero through the phase
  that ends at the panicle initiation, the assimilate that the tillers did not take in the
  one that ends at heading, and the assimilate of the day while the grain of the main culm
  fills (lines 839, 899, 947). The four are kept (`SAVE`) and nothing sets them when a run
  starts. A crop that starts in the phase that ends at heading reads them on its first
  day before it computes them: `RI_TILLSUB` for the tillers that die (`RI_Tillsub.for:119`)
  and `RI_GROSUB` for the leaf and the stem (lines 842-847). The seedlings of 60 days of
  `IRPL8501` have 75 tillers per m2 on their first day when they are the first crop of the
  process, with factors of zero, and 83 after the crop of 45 days, with those of its last
  day; the day after, 349 and 361 kg/ha of leaf and 49 and 36 of stem. The season ends with
  6265 kg/ha of tops and 2912 of grain in the first case and with 6272 and 2906 in the
  second, on the same days. cropsimpy keeps the four from one rice crop to the next of a
  session. Seedlings of 45 days are transplanted before the panicle initiation (their first
  day is in growth stage 2, and nothing is written), and those of 100 days, the third crop
  of the case, too late. With every transplanting of the experiments of `dssat-csm-data`
  aged (6 experiments, 60 treatments), 55,159 of 1,714,507 values differed before with
  seedlings of 60 days, in 18 treatments, and 131,755 values and 104 rows with seedlings
  of 100 days, in 54; with those of 45 days none of 1,824,052 did. None differs now.

### Changes to the comparison

- DSSAT-CSM reads a profile from `SOIL.SOL` when it is there, and from the file of the first
  two characters of its code otherwise. `UFBG760002` and `UFON780006` are in `SOIL.SOL` and
  in `UF.SOL` with other values: `validate_soybean.soil_file` gives the comparison of the
  experiments the file that DSSAT-CSM read.

## The title of `OVERVIEW.OUT` (`overview_sessions/`, `tests/test_overview_sessions.py`)

Sessions of mode A whose first run does not write `OVERVIEW.OUT`. Each treatment has its own
level of simulation controls, with its crop model (`SMODEL`) and its `OVVEW`; DSSAT-CSM ran the
file with no model on the command line (`dscsm048 A <FileX>`). Each folder keeps the experiment
file, `OVERVIEW.OUT` (compressed) if DSSAT-CSM made one, and `OUTPUT.LST`.

| Folder | Runs | `OVERVIEW.OUT` of DSSAT-CSM |
|---|---|---|
| `maize-silent-then-loud` | `UFGA8201` 1 and 2, CERES-Maize, `OVVEW` = N and Y | title and run 2 |
| `maize-fallows-first` | `EBPL8501` with its treatments in the opposite order: two fallows and two maize crops | title, runs 3 and 4 |
| `cscrp-silent-then-loud` | `KSAS8101` 1 and 2, CROPSIM, N and Y | title and run 2 |
| `cscer-silent-then-loud` | `KSAS8101` 1 and 2, CSCER, N and Y | no file (`fort.505`) |
| `cscer-loud-silent-loud` | `KSAS8101` 1 to 3, CSCER, Y, N and Y | title, runs 1 and 3 |
| `wheat-three-models` | `KSAS8101` 1 to 5: CROPSIM and NWheat with N, then CSCER, CROPSIM and NWheat with Y | title, runs 4 and 5 (`fort.506`) |

- **The run that makes the file writes its title.** `OPVIEW` (`Utilities/OPVIEW.for`, the
  generic report) asks whether the file exists when the season starts: it adds to it, or makes
  it and writes `*SIMULATION OVERVIEW FILE`. `CRP_Output` (CROPSIM) does the same in every
  run but the first, in which it opens the file and writes the title. A session that starts
  with fallows (which have no overview) or with runs of `OVVEW = N` has its title with the
  first run that writes. cropsimpy wrote it only with run 1: the file of `EBPL8501` in the
  opposite order had 288 lines for the 289 of DSSAT-CSM.
- **CSCER writes to a file that it did not open.** `CER_Output` opens `OVERVIEW.OUT` and writes
  the title in run 1 (`RUN.EQ.1`); in a later run it opens the file to add to it only if it
  exists. With no file (the first run had `OVVEW = N` or `E`, or was of another model with
  `OVVEW = N`), the unit is never connected and the lines of the run go to the file that
  gfortran gives an unconnected unit, `fort.505` (`fort.506` when another crop model ran
  before and took a unit number): the session has no `OVERVIEW.OUT`, or one without the runs
  of CSCER, and `OUTPUT.LST` does not list it. In `wheat-three-models` the wheat of CSCER is
  in `fort.506` and CROPSIM, the run after it, makes `OVERVIEW.OUT` with its title. This is a
  defect of DSSAT-CSM, reproduced as it is: the rule of `cropsimpy.core.outputs` for the
  overview of CSCER says that the run does not write it (`result.overview` has the text, as
  for every file that is asked for).

The same twelve sessions that `overview_mixed.py` of the review ran (those of the table, and
others with `OVVEW = E`, with `VBOSE = A` and with IXIM) give the same lines in both engines.

## Pests and phosphorus between runs (`itsa1415_pests_p_session/`, `ghwa0205_pests_p_session/`, `p_pests_between_models/`, `tests/test_plant_p_session.py`)

The treatments 7 and 8 of `ITSA1415.SGX` (CERES-Sorghum with phosphorus) in one process, from
a batch file (`dscsm048 SGCER048 B BATCH.v48`), with `DISES = Y`, `VBOSE = D` (the daily tables
of the balances) and a file of pests (`ITSA1415.SGT`) that has six pests of `SGCER048.PST` on
treatment 7 from 2014-224 to 2014-287 and the assimilate loss on treatment 8. The folder keeps
the three inputs, `Summary.OUT` and, compressed, `PlantPBal.OUT` and `SoilPoBal.OUT`.

- **A crop starts with the P that pests took from the crop before on its last day.** `P_Plant`
  (`Plant/Generic-PlantP/P_Plant.for`) computes `PestShutP`, `PestRootP`, `PestShelP` and
  `PestSeedP` only in its integration, keeps them (`SAVE`) and does not set them when a
  season starts. `OpPlantP` adds them to the losses of the season in every call for the
  outputs from the planting day on. Treatment 7 is harvested while its pests feed, with a loss
  of 0.013084 kg P/ha on its last day; treatment 8 counts that loss on its five days from
  planting to the eve of its first integration (0.065 kg/ha), when it has no P at all:
  `PlantPBal.OUT` reports `Pest / disease damage - 0.065 0.065` and `Total P balance 0.065`
  for a crop whose pest takes no tissue. `P_Plant` is one routine for CERES-Maize, IXIM,
  CERES-Sorghum (`P_Ceres`) and CROPGRO (`P_CGRO`): the value goes from the last crop that ran
  it to the next one, of whatever model, through the runs with no phosphorus between them.
  This is a defect of DSSAT-CSM, reproduced as it is; cropsimpy started every crop with zero
  (0.000 in both lines of the 16 treatments of the experiment with those pests: runs 8 and
  15).
- **The senesced P of a day is a difference of sums in single precision.** `P_Ceres` sums the
  P of the roots senesced today over the layers and adds the sum to `SENESCE % CumResE(P)`;
  `P_CGRO` adds the P of the surface and then that of the roots. `SoilPoBal.OUT` writes the
  total of today minus that of yesterday (`SENESP`, `F8.3`). cropsimpy added each layer to the
  total in double precision: on a day without senescence the difference was some -1e-11 kg/ha
  in place of zero, written `-0.000` (4 days of these two runs, 27 of the 16 treatments).
- **The same with CROPGRO** (`ghwa0205_pests_p_session/`). The treatments 4 and 5 of
  `GHWA0205.PNX` (peanut with phosphorus) from a batch file (`dscsm048 CRGRO048 B BATCH.v48`),
  with `DISES = Y`, `VBOSE = D` and a file of pests (`GHWA0205.PNT`) that has a root worm
  (`RTWM`) on treatment 4 and a leaf disease (`PCLA`) on treatment 5, from 35 to 95 days after
  planting. The root worm ends the first crop 38 days after its planting, with a loss of P to
  pests of -0.0025 kg/ha on its last day (the P of the roots is negative by then in DSSAT-CSM);
  the second crop counts that on its six days from planting to its emergence, and
  `PlantPBal.OUT` reports `Pest / disease damage - -0.015 0.000 -0.015` and
  `Total P balance -0.015`. With the two peanut experiments that have phosphorus (`GHWA0205`,
  `GHWA0305`: 16 treatments with pests) cropsimpy, which started every crop with zero, had 224
  values and 4 lines of `PlantPBal.OUT` that were not those of DSSAT-CSM. The folder keeps the
  three inputs, `Summary.OUT` and, compressed, `PlantPBal.OUT`.
- **From one model to another** (`p_pests_between_models/`). Treatment 4 of that peanut, then
  treatment 1 of `UFGA8201.MZX` (CERES-Maize, whose phosphorus is not simulated) and treatment 3
  of `GHWA0401.MZX` (CERES-Maize with phosphorus and no pest), from a batch file
  (`dscsm048 B BATCH.v48`). `PlantPBal.OUT` has no table for the second run, and the third one
  counts the -0.0025 kg/ha of the peanut on its days before emergence:
  `Pest / disease damage - -0.012 0.000 -0.012` and `Total P balance -0.012`.

## Options that no experiment uses (`uncommon_options/`, `tests/test_uncommon_options.py`)

The experiments of DSSAT use few of the simulation options, and few of them together. Some 580
experiments with a random combination each (the method of every process, the balances, the
management, the reports, the soil, the cultivar and the sowing of an experiment of DSSAT, drawn
from a seeded generator: 1,118 treatments of the eight crop models) and 24 rotations of random
crops were run with DSSAT-CSM v4.8.6.4 and compared value by value, and the origin of each
difference was looked for in the Fortran. The cases of this folder are the smallest run that
shows each of them: an experiment of DSSAT with one or two options changed.

The rows from `rice_without_growth_report` on come from other sets, drawn with other seeds when
the differences of the first ones were gone: 635 experiments and 1,212 treatments (50,036,536
values, with one mismatch, that of the rice) and 40 rotations (516 seasons, 25,421,497 values,
none).

The rows from `nwheat_file_of_two_years` on come from two more sets that look where those did
not (treatments of several seasons with `NYERS`, all the weather files of DSSAT, the inorganic
phosphorus, the daily balances of every element, a line every few days: 585 experiments, 1,628
treatments and 44,372,453 values), and from experiments made for what the reading of the Fortran
suggested.

The rows from `sunflower_tillage_then_century` on come from a last set of that kind, with another
seed (262 experiments, 503 treatments and 26,869,488 values), and from the weather files of DSSAT
that have more than 10,000 days.

The rows from `maize_carbon_of_some_layers` on come from the sets of the next section, whose
treatments have different simulation controls, and from the reading of the Fortran that their
differences led to.

The two rows with ozone come from sets with drawn weather files, and the other six of the last
eight rows from sets with drawn soils: the number of layers and their depths, the
limits of the water, the density, the organic matter, the texture, the pH and the phosphorus of
each layer, with missing values as those of the soil files of DSSAT, for experiments with a random
combination of options.

| Case | Experiment and treatments | What changes in the FileX | What differed before |
|---|---|---|---|
| `wheat_asce_weather_ends`, `nwheat_asce_weather_ends` | `RORO7401` 1, 5 (CSCER, NWheat) | `EVAPO` S; sown on day 160 of 1975, no fertilizer: `RORO7501.WTH` ends on day 245 | the evapotranspiration of the last day |
| `wheat_meyer_weather_ends` | `RORO7401` 1, 5 (CSCER) | the same with `EVAPO` M | the evapotranspiration of the last day |
| `nwheat_penman` | `KSAS8101` 1, 6 (NWheat) | `EVAPO` D | `CHTD` of `PlantGro.OUT`, zero from the first day with leaves |
| `nwheat_penman_then_ritchie` | `KSAS8101` 5, 6 (NWheat) | 5 with `EVAPO` D and a harvest 3 days after planting | `CHTD` of treatment 6 (`EVAPO` R) |
| `nwheat_with_leaves_at_maturity` | `KSAS8101` 4, 5 (NWheat) | `NITRO` N, `EVAPO` D | the evapotranspiration of treatment 5 the day after its planting, and its sums |
| `wheat_no_water_balance`, `cropsim_no_water_balance` | `KSAS8101` 1, 6 (CSCER, CROPSIM) | `WATER` N, `NITRO` Y | the whole crop: 16 kg/ha of tops in place of 11908 (CSCER), 7 in place of 14433 (CROPSIM) |
| `wheat_half_centimetres` | `RORO7401` 1 (CSCER) | `MESOL` 1 | the initial nitrate (78.79 and not 78.80 kg/ha) and the soil nitrogen after it: 509 values |
| `cropsim_no_overview`, `cropsim_no_overview_then_one` | `KSAS8101` 4, 5 and 4, 5, 6 (CROPSIM) | `WATER` N; `OVVEW` N, in the first run alone in the second case | the nitrogen of `Summary.OUT` and `Plantsum.OUT`, and three texts of the latter |
| `wheat_minus_zero` | `KSAS8101` 1 (CSCER) | an environment modification of the maximum temperature of `A-0.0` | the sign in a line of `OVERVIEW.OUT` |
| `maize_cold`, `ixim_cold` | `UFGA8201` 2 (CERES-Maize, IXIM) | sown in Kansas on day 285 of 1981, without nitrogen or irrigation | the length of a line of `OVERVIEW.OUT` |
| `wheat_seed_reserves` | `KSAS8101` 3 (CSCER) | 190 plants per square metre | two values, of `PlantGro.OUT` and of `PlantN.OUT` |
| `cropsim_barley_asce` | `IEBR8201` 2, 3 (CROPSIM) | `EVAPO` S, `INFIL` R, the cultivar IB0030, wetter soil, sown on day 359 (a random combination as it was drawn) | one `KEAA` of `ET.OUT` |
| `wheat_weather_error` | `KSAS8101` 1, 2 (CSCER) | a maximum temperature 9 degrees lower and a minimum 9 higher from day 283 on, before the planting; `VBOSE` A | the by-product of `MgmtEvent.OUT`: -990 and not -99 kg/ha |
| `cropsim_leaf_photosynthesis` | `KSAS8101` 1 (CROPSIM) | `PHOTO` L | the method that a warning names |
| `wheat_old_measurements`, `cropsim_old_measurements` | `KSAS8101` 1 (CSCER, CROPSIM) | `VBOSE` A; a line of day 200 of 1980 in the FileT, after two of the season | the days after planting and after sowing of that line in `Measured.OUT` |
| `maize_short_dates` | `UFGA8201` 3 (CERES-Maize) | the year 2000 in Florida (`UAFD0001.WTH`), with irrigation and residue dates of three figures | cropsimpy refused the experiment |
| `soybean_other_photosynthesis` | `UFGA7801` 1 (CROPGRO) | `PHOTO` V | the mean effect of the leaf nitrogen in `OVERVIEW.OUT` (1.00 and not 0.00) |
| `soybean_other_after_leaf` | `UFGA7801` 1, 2 (CROPGRO) | `PHOTO` L in 1 and V in 2 | the whole second crop: 5 kg/ha in place of 219 |
| `wheat_methane_second_run` | `KSAS8101` 2, 3 (CSCER) | a flooded field; `NITRO` N in 2 | the methane of treatment 3: 35.9 kg/ha of carbon in place of 35.6 |
| `wheat_layer_without_water` | `KSAS8101` 1 (CSCER) | `WATER` N, `NITRO` N; the second layer of `SOIL.SOL` with `SDUL` = `SLLL` = 0.070 | cropsimpy ran it; DSSAT-CSM stops with a floating point exception |
| `wheat_layer_with_water` | `KSAS8101` 1 (CSCER) | that soil with the water balance | nothing: DSSAT-CSM lowers the lower limit |
| `rice_without_growth_report` | `DTSP8502` 2 (CERES-Rice) | `GROUT` N; planted on day 308 of 1985: `DTSP8501.WTH` ends before the panicle | the grains per panicle of a crop without grain (`H#UM` of `Summary.OUT`): 0 and not 1 |
| `nwheat_no_pests_in_filet` | `RORO7401` 1 (NWheat) | `DISES` Y, with a FileT that has no pest | the order of the messages of `WARNING.OUT` |
| `maize_organic_phosphorus`, `maize_organic_phosphorus_century` | `GHWA0401` 2 (CERES-Maize) | `VBOSE` D; `MESOM` G in the first | the sign of a zero in some 70 fields of `SoilPoBal.OUT` |
| `maize_first_roots` | `GHWA0401` 2 (CERES-Maize) | `VBOSE` D and a random combination as it was drawn (sown at 2.6 cm, `EVAPO` T, `INFIL` S, another weather and population) | 44 values of `SoilPiBal.OUT` |
| `maize_next_weather_file` | `UFGA8201` 2 (CERES-Maize) | sown in Bradenton on day 300 of 1995, no nitrogen or irrigation: `UFBR9601.WTH` begins in September | the file that a warning names |
| `wheat_weather_ends_then_a_dark_day` | `RORO7401` 1, 5 (CSCER) | no fertilizer; 1 sown on day 160 of 1975: `RORO7501.WTH` ends on day 245, and `RORO7601.WTH` begins in March | the line of the file in a warning of treatment 5 |
| `maize_early_irrigation` | `UFGA8201` 2 (CERES-Maize) | `WATER` N; the first irrigation the day before the start of the simulation | cropsimpy ran it; DSSAT-CSM stops |
| `nwheat_file_of_two_years` | `KSAS8101` 1, 2 (NWheat) | `NYERS` 2 at `IETH`, from day 300 of 1979: `IETH7901.WTH` has the days of 1980 too, and a record out of order | the weather of the last day of the second season, that of `IETH8001.WTH`, and the message that ends it |
| `maize_two_station_headers` | `UFGA8201` 2 (CERES-Maize) | `NYERS` 2 from 2006, no irrigation: the mean annual temperature is 21.3 degrees in `UFGA0601.WTH` and 20.9 in `UFGA0701.WTH` | the soil temperature of the second season, and the rest of it: up to 0.1 degrees |
| `wheat_record_out_of_order` | `KSAS8101` 1, 2 (CSCER) | the weather file `IETH7901`, from day 200 of 1980: a record of that file is out of order | the whole second treatment: DSSAT-CSM does not read the file again, and takes the weather of the first day from what it has |
| `wheat_record_out_of_order_at_once` | `KSAS8101` 1, 2 (CSCER) | the same from day 300 of 1979 | nothing: the season ends at the same day |
| `maize_wet_layers_two_seasons` | `UFGA8201` 2 (CERES-Maize) | `NYERS` 2; two layers with more initial water than their saturation | the soil water of the first days of the second season (235 mm in place of 246) and the rest of it |
| `wheat_seasons_without_files` | `KSAS8101` 1, 2 (CSCER) | `NYERS` 3 with the weather file `HHIH8201`: there is none of 1983 | the emissions and the carbon of the seasons that end on their first day, zero in place of those of the season before; with it, the soil nitrogen of the next treatment |
| `soybean_fao56_large_canopy` | `UFGA7801` 1 (CROPGRO) | `EVAPO` F, `PHOTO` C, 99.9 plants per square metre: a leaf area index above 6 | the crop from day 218 on (3268 kg/ha of stems in place of 3261) |
| `soybean_tillage_two_seasons` | `UFGA7801` 1 (CROPGRO) | `NYERS` 2, with tillage | a few values of the second season in the last digit, and the date of its warning on the depth of the tillage |
| `wheat_second_season_without_weather` | `KSAS8101` 1, 2 (CSCER) | `NYERS` 2: there is no `KSAS8301.WTH` | the soil under the second treatment: DSSAT-CSM gives it the senesced matter of the last day of the crop before, every day |
| `wheat_two_seasons_of_rothamsted` | `RORO7401` 2, 6 (CSCER) | `NYERS` 2: `RORO7601.WTH` begins in March | the same, and the line of the weather file in a warning |
| `wheat_leaf_table` | `SWSW7501` 8 (CSCER) | a random combination as it was drawn: sown on day 225, 250 plants per square metre | the shoots of a leaf in `Leaves.OUT` |
| `nwheat_never_planted` | `KSAS8101` 4, 5 (NWheat) | 5 starts in 1981 and is sown on day 60 of 1982 in an automatic window that never opens | the thermal time and the growth stage of a crop that does not exist: 23.6 and 90, those of treatment 4 |
| `soybean_residue_on_the_last_day` | `UFGA7801` 1 (CROPGRO) | `NYERS` 2; harvested on day 290, the day of a residue | the residue of the second season: 2000 kg/ha and not 1000 |
| `lentil_second_season_without_weather` | `SWIF2101` 6 (CROPGRO) | `NYERS` 2 without the weather of the second; an option of the residues that does not exist | the order of the messages of the second season, and its emissions |
| `soybean_unknown_ecotype` | `UFGA7801` 1 (CROPGRO) | `NYERS` 2, with a cultivar whose ecotype is not in the file | the warning, twice and not once |
| `wheat_soil_without_densities` | `KSAS8101` 1 (CSCER) | `WATER` N, `NITRO` N on `IBSG910010`, that has no bulk densities | cropsimpy ran it; DSSAT-CSM stops |
| `rice_second_season_without_weather` | `DTSP8502` 1 (CERES-Rice) | `NYERS` 2: there is no `DTSP8601.WTH` | the weight of the grain and the seed of the second season in `Summary.OUT` |
| `sorghum_second_season_without_weather` | `CSKU8201` 1 (CERES-Sorghum) | `NYERS` 2: there is no `CSKU8301.WTH` | the panicles and the grains per area of the second season in `Summary.OUT` |
| `maize_phosphorus_seasons_without_weather` | `GHWA0401` 5 (CERES-Maize) | `NYERS` 3: there is no `GHWA0501.WTH` | the inorganic phosphorus of the third season in `SoilPBalSum.OUT` |
| `cropsim_barley_no_growth_reports` | `IEBR8201` 2, 3 (CROPSIM) | `VBOSE` 0, `NYERS` 3, treatment 2 without fertilizer and another soil and sowing (from a random combination) | a warning, and the nitrogen of a crop without tops in `Evaluate.OUT`; before that, a ratio of three figures in a message |
| `ixim_roots_after_the_soil` | `EBPL8501` 2 (IXIM) | `NYERS` 2, with tillage and `EVAPO` S (from a random combination) | the second season: 1453 kg/ha of tops in place of 1450 |
| `nwheat_frost` | `KSAS8101` 4 (NWheat) | an environment modification with minimum temperatures of -31 and -32 degrees on days 95, 121 and 122 | the text of the messages on the frost |
| `nwheat_weekly_lines` | `KSAS8101` 4 (NWheat) | `FROPT` 7; harvested 200 days after planting | the mean temperature of the last line of `Weather.OUT`: 30.2 in place of 24.5 |
| `nwheat_one_run_without_reports`, `ixim_one_run_without_reports` | `KSAS8101` 1, 2, 6 (NWheat), `UFGA8201` 1, 2, 3 (IXIM) | `FROPT` 7; harvested 201 and 72 days after planting; the second with `GROUT` N | the potassium stress of the first line of the third run: 0.33 and 0.20, and not 1 |
| `soybean_sections_twice` | `UFGA7801` 1 (CROPGRO) | every section twice, the second with another planting, residue, irrigation, initial water and harvest | cropsimpy read the second, or both |
| `sunflower_tillage_then_century` | `INRA0502` 4 (CROPGRO) | `NYERS` 2, with tillage, `MESOM` P and other options (from a random combination) | a value of `SoilOrg.OUT` in the second season, in its last digit |
| `cropsim_never_planted_automatic_harvest` | `RORO7401` 3 (CROPSIM) | an automatic planting window that never opens, and `HARVS` A (from a random combination) | the end of the season: a harvest on day 114 of 1975, and not the end of the weather on day 246 |
| `lentil_weather_of_three_years_begins_late` | `MONT1903` 1 (CROPGRO) | `NYERS` 3 from day 359 of 2018, with `POST1903.WTH`, of 2019 to 2021 | the second and the third season, that DSSAT-CSM ends on their first day |
| `soybean_weather_begins_late` | `PARA1801` 12, 15, 19 (CROPGRO) | `NYERS` 2 from day 332 of 2017 and of 2018, with `PARA1801.WTH` and `PARA1901.WTH` | the day and the message with which four of the six seasons end |
| `wheat_long_weather_file` | `KSAS8101` 1, 2, 3 (CSCER) | `SWIF6752.WTH`, of 18,993 days: from day 279 of 1993 (`NYERS` 2), 1990 and 1997, sown on day 110 of the next year | the line of the file in the warnings of treatment 3: 40,332 and not 11,329 |
| `wheat_long_weather_file_read` | `KSAS8101` 1, 2 (CSCER) | `AZMC8832.WTH`, of 12,056 days: from day 279 of 2020 (`NYERS` 2), after its end, and of 2016 | nothing: DSSAT-CSM stops at the second treatment, and cropsimpy too |
| `maize_carbon_of_some_layers` | `GHWA0401` 1 (CERES-Maize) | no phosphorus; the soil analysis has the stable organic carbon (`SASC`) of every layer but the first | the organic carbon of the other layers |
| `sunflower_water_table` | `KHWT1501` (CROPGRO, from a random combination) | a water table near the roots | the last digit of `SoilWatBal.OUT` |
| `soybean_every_report` | `UFGA7801` 2 (CROPGRO) | `NIOUT` N and `VBOSE` A | cropsimpy did not write `PlantNBal.OUT` |
| `cropsim_monteith` | `KSAS8101` 1, 6 (CROPSIM) | `EVAPO` M | the last digit of the evapotranspiration of some days |
| `nwheat_layer_without_roots` | `SWSW7501` 1 (NWheat, from a random combination) | a layer without roots above one that has them | cropsimpy ran it; DSSAT-CSM stops |
| `soybean_drains_too_far` | `UFGA7801` 2 (CROPGRO) | tile drains 1,500 m apart | cropsimpy ran it; DSSAT-CSM stops |
| `soybean_drains` | `UFGA7801` 2 (CROPGRO) | tile drains 999 m apart | nothing: the number fits |
| `rice_without_balances` | `DTSP8502` 1, 2 (CERES-Rice) | `WATER` N, `NITRO` N, `SUMRY` D | the methane of `Summary.OUT`, missing and not zero |
| `wheat_harvest_by_days`, `cropsim_harvest_by_days` | `RORO7401` 1, 3, 5 (CSCER, CROPSIM) | `NYERS` 2, harvested 230 days after planting; one with `PLANT` A | the date of the harvest, and the planting year of `Plantsum.OUT` |
| `nwheat_irrigation_by_evapotranspiration`, `maize_irrigation_by_evapotranspiration` | `KSAS8101` 1, 2, 6 (NWheat), `UFGA8201` 1, 4 (CERES-Maize) | `IRRIG` E and `IMDEP` 3; `IRRIG` T, `IMDEP` 5 and `NYERS` 2 | the irrigations, and with them the whole crop |
| `rice_record_with_an_error` | `DTSP8502` 1, 2 (CERES-Rice) | sown in `ITDE6601.WTH`, where the record of a day has a `TMAX` below its `TMIN`; `VBOSE` A | the rain of the last day in `FloodW.OUT` and `SoilWatBal.OUT` |
| `rice_flood_dates_of_the_run_before` | `IRPI8001` (CERES-Rice, from a random combination) | an automatic planting after the first irrigations | the irrigations of the second run before its planting |
| `rice_puddled_again` | `IRPL8501` 2 (CERES-Rice) | a puddling on day 74, after 30 days without flood water | the percolation of 53 days |
| `maize_century_after_ceres` | `UFGA8201` 2, 4 (CERES-Maize) | the initial residue on the surface; 4 with `MESOM` P and `NITRO` N | the nitrogen of the surface in `SoilOrg.OUT` in the second run: 0 and not 8 kg/ha |
| `wheat_weather_of_2051`, `cropsim_weather_of_2051`, `nwheat_weather_of_2051` | `KSAS8101` 1, 3, 6 (CSCER, CROPSIM, NWheat) | the experiment and its measurements 70 years later, with the weather of `KSAS8101` and `KSAS8201` in a file with dates of seven digits | the whole run: cropsimpy looked for the weather of 1951 |
| `maize_weather_of_2052`, `rice_weather_of_2055` | `UFGA8201` 2, 4 (CERES-Maize), `DTSP8502` 1, 2 (CERES-Rice) | the same | the same |
| `sunflower_weather_of_2051` | `TRKO1501` (CROPGRO) | the same, 36 years later | the same |
| `sunflower_operations_before_the_weather` | `TRKO1501` (CROPGRO) | a fertilizer and an irrigation dated in 2013, with weather from 2015 | nothing in the crop: they are operations of 2113 |
| `maize_methane_of_the_run_before` | `UFGA8201` 2, 4 (CERES-Maize) | 4 with `WATER` N, `MESOM` P and `SUMRY` D | the methane of `Summary.OUT` in the second run: that of the first one, and not missing |
| `maize_window_before_the_start` | `UFGA8201` 2, 4 (CERES-Maize) | `START` P and `PLANT` A, with a window that opens on `SDATE`, a day before the reported planting | cropsimpy did not run it |
| `cropsim_several_harvests` | `KSAS8101` 2, 4, 6 (CROPSIM) | `HARVS` R and M with two harvests in the level, and M with one of 80.6% of the grain | the harvest: the first date of the level with R; the percentages |
| `maize_blank_numbers` | `UFGA8201` 4 (CERES-Maize) | residues, a tillage and a harvest, with `RINP`, `RAMT`, `TDEP`, `HPC` and `ICRIP` blank | cropsimpy did not run it |
| `wheat_very_fertile_soil` | `KSAS8101` 2, 6 (CSCER) | that `SOIL.SOL` with an `SLPF` of 1.20 | the growth: 15% less biomass in treatment 6 |
| `cropsim_very_fertile_soil` | `KSAS8101` 2, 6 (CROPSIM) | the same soil; `PHOTO` I in 2 and M in 6 | the growth |
| `maize_zero_degrees` | `UFGA8201` 2, 4 (CERES-Maize) | the weather of `UFGA8201`, with a `TMAX` and a `TMIN` of -0.0; `VBOSE` A | the sign of the two temperatures in `ET.OUT` |
| `peanut_eaten_by_the_pests` | `UFGA8602` 2 (CROPGRO, from a random combination) | pests that eat more leaves than there are | cropsimpy ran it; DSSAT-CSM stops |
| `maize_unknown_fertilizer` | `UFGA8201` 1, 2 (CERES-Maize) | three applications in 1, the second of a material that `FERCH048.SDA` does not have (`FE998`) | the last application of the level, that DSSAT-CSM leaves out |
| `maize_unknown_fertilizer_then_another` | `UFGA8201` 1 (CERES-Maize) | materials `FE998`, `FE001`, `FE900` and `FE005` | cropsimpy ran it; DSSAT-CSM stops when it looks for the name of the second one that it does not have |
| `wheat_unknown_fertilizer_two_seasons` | `RORO7401` 1 (CSCER) | a material that the file does not have, in two seasons | the last application of the level; the second season goes on, for CSCER closes `DETAIL.CDE` when it starts |
| `maize_unknown_residues` | `UFGA8201` 1 (CERES-Maize) | residues `RE050` and `RE998`, with `MESOM` G in 1 and P in 2 | the warnings on a residue that `RESCH048.SDA` does not have |
| `maize_slow_release_fertilizers` | `UFGA8201` 1, 2 (CERES-Maize) | fertilizers of slow release and with inhibitors, on several dates and depths | the nitrogen released, in its last digits |
| `peanut_slow_release_fertilizers` | `UFGA8201` 5, 7 of the peanut (CROPGRO, from a random combination) | fertilizers of slow release, by date in 5 and by days after planting in 7, in two seasons | the nitrogen released, and the growth |
| `maize_inhibitor_below_the_profile` | `UFGA8201` 1, 2 (CERES-Maize) | an inhibitor at 250 cm in 2, after one at 60 cm in 1 | the layer that the inhibitor reaches, which is that of the run before |
| `nwheat_methane_null_pivot` | `RORO7401` 1 (NWheat) | a drawn soil | the methane, in the days whose equations have a null pivot at the last depth |
| `soybean_saturated_at_the_drained_limit` | `CLMO8501` 2 (CROPGRO) | a drawn soil: `SSAT` is `SDUL` in a layer | the water of the profile at saturation in `OVERVIEW.OUT`: 34.7 and not 34.6 cm |
| `soybean_saturated_without_the_water_balance` | `CLMO8501` 2 (CROPGRO) | a drawn soil with layers whose `SSAT` is their `SDUL`, and `WATER` N | cropsimpy ran it; DSSAT-CSM stops with a floating point exception |
| `nwheat_day_without_evapotranspiration` | `HAAL8303` 4 (NWheat, everything drawn) | a day with EO = 0 | cropsimpy ran it; DSSAT-CSM stops |
| `wheat_twenty_layers` | `KSAS8101` 4 (CSCER) | a drawn soil of 20 layers | cropsimpy ran it; DSSAT-CSM stops |
| `nwheat_ozone` | `RORO7401` 3, 6, 7 (NWheat) | weather files with the ozone and other columns, `DISES` O | the water that evaporates and the nitrate of a layer, a day each: the ozone is a `REAL` |
| `cotton_ozone` | `TXTE8401` 1 (CROPGRO) | the same, and an ecotype file with the coefficients of the damage of ozone | the crop: their columns are not in the header that the file of cotton has in DSSAT |
| `cropsim_senescence_after_maturity` | `IEBR8201` 1, 2, 3, 4 (CROPSIM, barley) | drawn soils, weather and coefficients, two seasons a treatment | the leaves of the crops of treatment 3 at the end of their cycle: `LSPHE` of their ecotype is 10.36, after its last stage |
| `rice_flood_uptake_of_the_season_before` | `IRPL8501` 3, 5, 8, 10 (CERES-Rice) | the same | the ammonium of the flood water of the second season of treatments 3 and 10 from its first flood, and the methane with it |
| `nwheat_frost_on_the_day_of_emergence` | `KSAS8101` 1 twice (NWheat) | `TTHLD` -5, the first cut after 80 days and the second sown on day 45 of 1982 | the leaves that the frost of the day of emergence takes: of the area of the first |
| `nwheat_hardened_by_the_winter_before` | the same | the same, with a weather of small frosts and then a day of -16 oC | the second stands that day with the hardening of the first |
| `nwheat_stem_of_the_crop_before` | `KSAS8101` 1, 3 (NWheat) | `FREAR` 0 | the minimum weight of the stem of the second crop, and with it its grain |
| `nwheat_layers_flooded_before` | `KSAS8101` 4, 5 (NWheat) | `P4AF` 100, a water table at 60 cm that rises to 45 cm | the roots of the second crop in the layers that the first one left flooded |
| `nwheat_grain_nitrogen_of_the_crop_before` | `KSAS8101` 3, 4 (NWheat) | a second cultivar whose few grains hardly grow | the grain of the second crop and its nitrogen |
| `nwheat_after_one_with_pests` | `KSAS8101` 1, 2 (NWheat) | the first with diseased leaves and lost assimilates (`PNLA`, `PASM`), the second without pests | the whole second crop |
| `nwheat_without_grains` | `KSAS8101` 1 (NWheat) | `GRNO` 0.0002 | the number of grains of the last day, one a plant |
| `sorghum_after_one_with_pests` | `CSKU8201` 1, 2 (CERES-Sorghum) | the first with lost assimilates (`PASM`), the second without pests | the whole second crop |
| `rice_shock_of_the_crop_before` | `DTSP8502` 1 twice (CERES-Rice) | `SHME` 2 and `SHFC` 3, the first transplanted and cut after three days, the second sown | the development and the leaves of the second crop |
| `rice_transplanted_on_a_cold_day` | `DTSP8502` 1 twice (CERES-Rice) | the first sown, the second of seedlings of 60 days on a day with a maximum of 8.5 oC | the grain of the second crop, sterile with the temperatures that it adds up |
| `maize_hedley_data_century` | `GHWA0401` 1, 3, 7, 9 (CERES-Maize) | drawn soils, `MESOM` P and `PHOSP` H, Y, N, H, with a file of Hedley fractionation data | the organic phosphorus of the volcanic layers of the last run, that of `Summary.OUT`, and two messages |
| `soybean_phosphorus_without_fresh_matter` | `LUGO9502` 1, 2 (CROPGRO) | drawn soils, `PHOSP` H with a file that has an error in 2 | the phosphorus mineralized in the first days of the second run, and with it the crop |
| `wheat_blank_coefficient` | `KSAS8101` 2, 5 (CSCER) | a cultivar with nothing under `P1D` | everything: DSSAT reads a zero there, and not the next coefficient |
| `cropsim_joined_coefficients` | `KSAS8101` 2, 5 (CROPSIM) | a cultivar whose last two cells have no blank between them | everything: they are two numbers in the cultivar file |
| `cropsim_shifted_coefficients` | `KSAS8101` 2, 5 (CROPSIM) | a cultivar with a cell moved one column to the right | everything, and a number over 99999 in `Plantsum.OUT` |
| `wheat_codes_in_another_order` | `KSAS8101` 2, 5 (CSCER) | a `WHCER048.CUL` with two codes of the header exchanged and coefficients of the ecotype after `PHINT` | everything: the decimals of a cell are those of its place |
| `wheat_thousand_plants` | `KSAS8101` 2, 5 (CSCER) | 1000 plants/m2 | everything: DSSAT hands -99 to the model |
| `cropsim_ecotype_in_words` | `KSAS8101` 2, 5 (CROPSIM) | an ecotype with `200r` for a coefficient | everything: it is a 200 |
| `wheat_ecotype_with_a_letter` | `KSAS8101` 2, 5 (CSCER) | an ecotype with `x` for its last coefficient | the two warnings about it |
| `wheat_ecotype_two_columns_right` | `KSAS8101` 2, 5 (CSCER) | an ecotype whose cells are two columns to the right from the seventh on | the crop, which the cold kills: the last coefficient (`TKFH`) is read below its code, where the row has the end of the one before |
| `wheat_anthesis_on_the_day_of_planting` | `KSAS8101` 1, 2 (CSCER) | an ecotype with `P4FR1` = 0 | the date of the anthesis in `Summary.OUT`: 289, not 1981289 |
| `nwheat_stage_without_duration` | `KSAS8101` 1, 2 (NWheat) | an ecotype with nothing under `DSGFT` | the crop, from the first day of its stage 4 on |

The cultivar and the ecotype files of the last eight cases have the title and the header of those of
DSSAT and the row that the case uses.

**The reference of `maize_hedley_data_century` is not that of DSSAT-CSM v4.8.6.4.** `IPHedley_C`
(`Soil/CENTURY_OrganicMatter/IPHedley_C.for`) gives `LMATCH` the depths of the layers in a local array,
`DS`, that it never sets. With `PHOSP` H, `MESOM` P and such a file, a run of DSSAT-CSM depends on what
the memory had: two runs of one executable differ, and many of them stop with a floating point
exception. No experiment of DSSAT has a file of that kind. The case was run with the same sources and one more
statement in that routine, `DS = SOILPROP % DS`, which is what cropsimpy does. Its second and third
runs, without those data, are the same in both.

Each folder has the FileX, the soil profile in a `SOIL.SOL`, the FileA and the FileT when they are
not those of `inputs/`, the weather files that `inputs/` does not have, `Summary.OUT` and, in `reports.zip`, the reports compared. All the runs
are `dscsm048 <MODEL> A <FileX>`; IXIM reads the corrected `MZIXM048.ECO` of `inputs/mzixm_corrected/`.

`SOIL.SOL` of DSSAT has a profile with such a layer, `AUTA810001` (the tenth, below 150 cm): a
run on it without the water balance stops too.

`texture_classes.txt.gz` has the class that `TEXTURECLASS` (`Soil/SoilUtilities/TextureClass.for`,
compiled with the options of DSSAT-CSM and called by a program of twenty lines) gives to the
501,501 pairs of clay and silt in steps of 0.1%, read from text as the model does, as runs of
equal classes: count, class and whether it is coarse. cropsimpy gave another class to 58 of them,
all on the line between sand and loamy sand or between loamy sand and sandy loam. No layer of the
18,378 of the soil files of DSSAT is one of them.

`cropsim_evapo.txt.gz` has what `EVAPO` of CROPSIM (compiled with the options of DSSAT-CSM and
called by a short program) gives for the weather of 250 days drawn at random: ten arguments and
the five results of the methods M and C, as the hexadecimal digits of each REAL.

## Sessions with several simulation controls (`session_controls/`, `tests/test_session_controls.py`)

The treatments of an experiment of DSSAT share, nearly always, one level of simulation controls:
no two of its runs have other balances, methods or outputs. What a module keeps from one run to
the next (`SAVE`, or the variables of `LAND` and of `ModuleData`) hardly shows then, and neither
does which files a run writes, adds lines to or deletes. The sessions here have a level for each
treatment, drawn from a seeded generator (balances, methods, verbosity, summary, overview, output
frequency and format, seasons), or the treatments of several experiments in one file, with their
soils, weather and measurements. They come from sets of many such sessions, compared whole with
DSSAT-CSM v4.8.6.4; these are small ones that show, together, every difference that was found.

Each folder has the FileX, `SOIL.SOL`, the measurements and the weather files that `inputs/` does
not have and, in `reports.zip`, **every** file that DSSAT-CSM left but `DSSAT48.*`: their names are
part of the reference. The runs are `dscsm048 <MODEL> A <FileX>`, and
`dscsm048 <MODEL> N <batch file>` with all the treatments for those of mode N (Y in the yield
forecasts, whose folders have every weather file that DSSAT-CSM found, observed and generated).
Other cases are of several experiments: `dscsm048 B BATCH.v48` or `dscsm048 N BATCH.v48`, without a model,
so that each FileX names its own (`SMODEL`) or takes that of its crop. A module finds then what
another run left before those of other models.

| Case | Model, mode, runs | What changes from run to run |
|---|---|---|
| `soybean_without_operations` | CROPGRO, A, 2 | the summary; no operation to report in `MgmtOps.OUT` |
| `cotton_never_sown` | CROPGRO, A, 2 | the verbosity and the summary, in comma-separated files; a crop never sown |
| `maize_in_batch` | CERES-Maize, N, 3 | the verbosity (N, N, Y) and the summary (D, D, N) |
| `ixim_in_batch` | IXIM, N, 2 of 2 seasons | the verbosity (D, N), in comma-separated files |
| `sorghum_in_batch` | CERES-Sorghum, N, 2 | the summary (N, D) and the overview (Y, D) |
| `sorghum_with_and_without_nitrogen` | CERES-Sorghum, A, 3 | the nitrogen balance, the organic matter module and the verbosity |
| `nwheat_with_and_without_nitrogen` | NWheat, A, 5 of 2 seasons | the water and nitrogen balances, the organic matter module, the verbosity and the summary |
| `rice_with_and_without_mulch` | CERES-Rice, A, 6 | `INFIL` S, R and N, the balances and the outputs, in comma-separated files |
| `rice_in_batch` | CERES-Rice, N, 2 | `GROUT`; summary and overview D, in comma-separated files |
| `wheat_never_sown` | CSCER, A, 5 of 2 seasons | the balances and the outputs, with crops that are never sown |
| `wheat_with_and_without_overview` | CSCER, A, 3 | the verbosity (Y, 0, Y), the summary and the overview |
| `cropsim_with_and_without_outputs` | CROPSIM, A, 2 | the verbosity (D, A) and the summary (D, N), without the overview |
| `cropsim_in_batch` | CROPSIM, N, 4 | the overview (E, N, E, N) and the format of the outputs |
| `soybean_of_two_experiments` | CROPGRO, A, 4 | the experiment, the balances and the verbosity |
| `rice_of_two_experiments` | CERES-Rice, A, 4 | the experiment, the balances, the organic matter module and the outputs |
| `barley_of_two_experiments` | CSCER, A, 2 | the experiment and the overview |
| `cropsim_barley_of_two_experiments` | CROPSIM, A, 2 | the experiment, the summary and the overview |
| `cropsim_barley_not_always_sown` | CROPSIM, A, 3 | the outputs, with crops that are never sown |
| `maize_soybean_and_tomato` | CERES-Maize, IXIM and CROPGRO, B, 7 | the crop, the model and the controls |
| `nwheat_sorghum_and_tomato` | NWheat, CERES-Sorghum and CROPGRO, N, 5 | the crop, the model and the controls |
| `beans_rice_barley_and_sorghum` | CROPGRO, CERES-Rice, CROPSIM and CERES-Sorghum, N, 8 | the crop, the model and the controls |
| `barley_after_wheat_never_sown` | CSCER, N, 2 | a barley after a wheat that was never sown |
| `canola_and_maize_in_shallow_soils` | CROPGRO and IXIM, B, 2 | the crop, the model and a soil of two and three layers |
| `soybean_and_maize_of_two_stations` | CROPGRO and CERES-Maize, B, 2 | a station with its elevation, and another without it |
| `peanut_after_tomato` | CROPGRO, B, 3 | a tomato harvested on the last day of its season |
| `flooded_rice_after_sorghum` | CERES-Sorghum and CERES-Rice, B, 2 | a runoff on the last day of the sorghum, and a puddled rice |
| `fallow_after_maize` | IXIM and CROPGRO, B, 3 | a fallow with `DISES` Y, the first run and after a crop without pests |
| `maize_without_drains_after_one_with_them` | IXIM and CERES-Maize, N, 2 | a field with tile drains, and then another without them |
| `barleys_after_a_wheat_never_sown` | CSCER, N, 8 of 2 and 3 seasons | two treatments of barley after a wheat whose second season was never sown: the measurements that each season compares |
| `barley_after_cropsim_without_harvest` | CROPSIM and CSCER, N, 3 | `OVERVIEW.OUT` left open by a wheat that is not harvested, and a barley of CSCER; a wheat with a weight of the by-product (`BWAH`) below -1 |
| `fallows_after_a_tomato_a_wheat_and_a_sorghum` | CROPGRO, CROPSIM and CERES-Sorghum, B, 6 | fallows with `PHOTO` L after crops whose species files have no leaf angle, with CENTURY after a wheat, and with `START` P: what a fallow keeps of the crops before it |
| `wheat_without_a_start_after_a_barley` | CROPSIM and CSCER, B, 2 of 2 and 3 seasons | `START` E without the emergence date (`EDATE`): the wheat starts on -99, and its next seasons on 901 and 1901 |
| `ixim_after_a_maize_without_a_start` | CERES-Maize and IXIM, N, 2 | the first run has no date of start; the weather file that the second one opens after it |
| `fallow_without_a_start_after_a_sunflower` | CROPGRO, N, 2 of 1 and 2 seasons | a fallow with `EVAPO` M, which keeps the temperatures of the sunflower: it has no date of start, and `weather.csv` has its days |
| `sorghum_with_phosphorus_without_nitrogen_outputs` | CERES-Sorghum, B, 2 | the phosphorus model with the organic matter of Godwin and `NIOUT` N: `SoilNBalSum.OUT` has its title alone |
| `sorghum_without_a_start` | CERES-Sorghum, A, 8 | none has a date of start; `SoilNBalSum.OUT` has its title alone, with the phosphorus model and `NIOUT` N |
| `barley_with_100_tonnes_of_dead_leaves` | CROPSIM and CSCER, B, 2 | the cultivar 999992, sown in June 1967 and not harvested until its weather ends: `SNWLD` passes 99999 kg/ha, and `Csopline` writes -99 |
| `peanut_without_a_start` | CROPGRO, A, 2 | none has a date of start; the measured dates of the FileA |
| `rainfed_cotton_after_an_irrigated_one` | CROPGRO, A, 2 | the irrigation, in a tilled soil |
| `sunflower_evaluation_that_ends_blank` | CROPGRO, A, 2 | lines of `evaluate.csv` whose last measurements are blank |
| `rice_without_nitrogen_after_a_flooded_one` | CERES-Rice, A, 2 | the nitrogen balance, after a flooded rice that stores methane |
| `rotation_with_partial_harvests` | CERES-Rice and NWheat, Q, 4 | a rotation whose crops leave a tenth of the grain or half of the straw in the field: the residues that the next crop finds, for CENTURY |
| `rotation_on_a_soil_that_settles` | CROPGRO, NWheat, CERES-Rice and CROPSIM, Q, 4 | tillage of 50 cm in the season of a wheat: the soil settles, and its bottom rises above the roots |
| `rotation_of_two_fields_and_verbosities` | CERES-Maize and CROPGRO, Q, 4 | a rotation of maize and fallow: the field (with and without tile drains), the verbosity, the frequency of the outputs and the initial conditions of each component |
| `nwheat_after_soybean_with_phosphorus` | CROPGRO and NWheat, Q, 2 | only the soybean asks for the phosphorus model, which goes on in the wheat |
| `sorghum_and_wheat_with_phosphorus` | CERES-Sorghum and CSCER, Q, 2 | a soil analysis whose layers are not those of the profile: the phosphorus fractions with weighted pH, clay and carbonates |
| `flooded_wheat_after_a_flooded_rice` | CERES-Rice and CSCER, Q, 2 | `MESOM` G and a flood that methane is stored under: the carbon balance of the wheat starts with it (`CH4STDi` of `SoilCBalSum.OUT`) |
| `maize_started_on_its_initial_conditions` | CERES-Maize, A, 3 | the second run has `START` I and initial conditions before `SDATE` |
| `cropsim_started_on_its_initial_conditions` | CROPSIM, A, 3 | the same in every run, without `Weather.OUT` |
| `maize_with_a_harvest_before_its_start` | CERES-Maize, A, 2 | the same with the weather generator, and a harvest between both dates |
| `wheat_started_on_its_planting_date` | CSCER, A, 3 | `START` S and P, with a planting date of the year after `SDATE` |
| `maize_with_a_start_date_in_the_year_before` | CERES-Maize, A, 2 | `START` E and P with `SDATE` in the year before: the first date of the weather file, from which the dates take their century, is that of the file of the year of `SDATE` |
| `maize_with_phosphorus_two_years` | CERES-Maize, A, 1 | two seasons with the phosphorus model |
| `sorghum_with_phosphorus_in_two_soils` | CERES-Sorghum, A, 2 | the phosphorus model on a soil of three layers after one on a deeper soil, and fertilizers without the N or the P that the experiment gives them |
| `sorghum_of_an_analysis_without_its_method` | CERES-Sorghum, A, 1 | a soil analysis with extractable phosphorus and `SMPX` missing, and an organic carbon of 1.085 % |
| `forecast_of_cropsim_with_warnings` | CROPSIM, Y | the messages of the start of a run (`RUNINIT`), which only the first member of a forecast writes |
| `forecast_of_rice_with_the_generator` | CERES-Rice, Y | the coordinates of the station, which are those of the observed weather and not those of the climate file |
| `forecast_of_tomato_read_as_preseason` | CROPGRO, Y | an observed weather file whose dates do not fill the seven columns in which the forecast looks for its last day |
| `forecast_of_barley_without_overview` | CSCER, Y | a window of the automatic planting that closes, without `OVERVIEW.OUT` |
| `forecast_of_rice_past_the_last_record` | CERES-Rice, Y | an observed weather file that ends early, and where the next treatment goes on reading it |
| `forecast_of_barley_with_a_window_it_does_not_use` | CROPSIM, Y | the window of an automatic planting that the experiment does not ask for, before the first day of the weather file |
| `wheat_in_a_year_of_other_columns` | CSCER, N, 1 of 2 seasons | a weather file for each year, each with its own columns |
| `soybean_without_weather_on_its_first_day` | CROPGRO, N, 1 of 2 seasons | the same, with dates of five and of seven digits: a season that ends on the day of its start, on which it is sown |
| `planting_details_with_more_decimals` | IXIM, CERES-Maize and NWheat, B, 3 | a row azimuth of 45.4, a population of 10000 and one of 81.27 with a negative one at emergence, a depth of 5.26 cm: with how many decimals each model reads them |
| `soybean_after_rice_with_the_epic_soil_temperature` | CERES-Rice and CROPGRO, B, 2 | `METMP` E, which reads the dry matter of the crop, and finds that of the crop before on the first day of the next one |
| `wheat_never_sown_with_a_population_that_does_not_fit` | CSCER, A | a population of 1500, which `CSUTS` warns of: a crop after one that was never sown gives no warning |
| `rotation_with_phosphorus_every_ten_days` | CROPGRO and CSCER, Q | `FROPT` 10 in comma-separated files: the date of the lines of `soilpi.csv` before the first one printed; `WATER`, `NITRO` and `MESOM` in small letters |
| `sweet_corn_of_2002`, `..._2003`, `..._2004`, `..._2005` | CERES-Sweetcorn, A, 5, 5, 2 and 2 | nothing: the four experiments that DSSAT distributes (UFCI0201 to UFCI0501), as they are |
| `sweet_corn_in_csv_files` | CERES-Sweetcorn, A, 2 | `FMOPT` C in UFCI0401: the comma-separated files, without `plantgro.csv`, `plantn.csv` or `evaluate.csv` |
| `sweet_corn_of_drawn_cultivars` | CERES-Sweetcorn, A, 6 | the cultivar and its ecotype, drawn over a wider range than those of `SWCER048.CUL` |
| `sweet_corn_with_pests` | CERES-Sweetcorn, A, 5 | the damage: to the leaves, the stems, the roots, the grains, the assimilates and the plants, two or three in each treatment |
| `sweet_corn_damaged_in_the_filling` | CERES-Sweetcorn, A, 5 | pests in the grain filling: less than one plant in 100 m², and stems and leaves with less nitrogen than the grains need |
| `sweet_corn_that_ends_early` | CERES-Sweetcorn, A, 5 | the ends of `SW_GROSUB` before the maturity: grains that fill too slowly, days without assimilates, cold days, and a crop without leaves in the cold and without water |
| `sweet_corn_maize_and_tomato` | CERES-Sweetcorn, CERES-Maize and CROPGRO, B, 5 | the crop, with `FROPT` 10: `KSTD` of `PlantGro.OUT` in a sweet corn before and after a maize; `FreshWt.OUT` of two models |
| `rotation_of_sweet_corn_ixim_and_maize` | CERES-Sweetcorn, IXIM, CERES-Maize and CROPGRO, Q, 4 components | `FROPT` 7 and CENTURY: the days since the last line that `MZ_OPGROW` counts from one model to the next, and the residues of each harvest |
| `sweet_corn_without_growth_outputs` | CERES-Sweetcorn, A, 5 | `GROUT` N in UFCI0201: `SW_FreshWt` asks for the growth outputs, and there is no `FreshWt.OUT`, `PlantGro.OUT` or `PlantN.OUT` |
| `sweet_corn_in_a_spatial_run` | CERES-Sweetcorn, S, 2 | the spatial analysis: the two treatments of UFCI0501, a line of the batch file each |
| `forecast_of_sweet_corn` | CERES-Sweetcorn, Y, 2 | the yield forecast of UFCI0501 from April 10, 2005 (`FODAT`) over the weather of 2002 to 2004: six runs |
| `farm_of_a_soybean_and_a_wheat` | CROPGRO and CSCER, F, 2 | the farm model: each line of the batch file once, on the soil that the run before left; the measurements, which the soybean finds and the wheat does not |
| `farm_of_a_sweet_corn_and_a_maize` | CERES-Sweetcorn and CERES-Maize, F, 2 | the farm model with a sweet corn and then a maize: the second line starts after the first crop ended, in the year of the weather file that it left open |

The last five, and those of sweet corn, were made with the DSSAT-CSM 4.8.6.4 built on Windows that
the option matrix of sorghum describes above, as the other ones of this folder.
The four of sweet corn added at its review (`sweet_corn_without_growth_outputs`,
`sweet_corn_in_a_spatial_run`, `forecast_of_sweet_corn` and `farm_of_a_sweet_corn_and_a_maize`)
were made with the Docker image `dssat-csm-ref:4.8.6.4`: `dscsm048 SWCER048 A UFCI0201.SWX`,
`dscsm048 S BATCH.v48`, `dscsm048 Y BATCH.v48` and `dscsm048 F BATCH.v48`. That image also wrote, for the
other eleven cases of sweet corn, the files stored here (the rotation with
`inputs/mzixm_corrected/MZIXM048.ECO`): only the paths of the input files in `INFO.OUT` and
`WARNING.OUT` differ.

### What the runs show of DSSAT-CSM

- A fallow is a run of CROPGRO, and it finds what the crops before it left:
  - `ETINP` takes the leaf angle from the species file of the crop before or, if that file has no
    section `!*PHOT`, from the last line that it read in the session: a fallow with `PHOTO` L stops
    DSSAT only when no crop of CROPGRO came before (as in `QUKY1101.SQX`, see above). At its end it
    adds a line to `etphot.csv`, with the values of the last crop with leaf photosynthesis, and
    writes none in `ETPhot.OUT`.
  - The input module does not read a planting date for it (`IPPLNT_Inp`) and keeps that of the run
    before, of any experiment: a fallow with `START` P starts on that date, and any fallow whose
    start is that date starts a day before (`YRSIM = YRSIM - 1`).
  - After a crop with fresh weights (tomato, bell pepper, green bean, strawberry) it writes the
    headings of `FreshWt.OUT` without a line. `FRESHWT` asks for the number of that file only if
    `VBOSE` was not N or 0 in the crop of CROPGRO before: a tomato with outputs after a cotton
    without them stops DSSAT (`HEADER`, `noheader(0)`).
  - `OPHARV` reads the measurements of the experiment of the fallow, and warns that it has none.
  - `OPHARV` sends `OPSUM` the evaluation of the fallow with `OVVEW` Y or E, or outside the modes
    N, Q, F and Y. Without it, the line of `Evaluate.OUT` that `OPSUM` adds in a later run without
    `SUMRY` has as many missing values as the crop model before the fallow sent.
- CROPGRO sets the residues of the harvest (`HARVRES`) to zero when a run starts, unless it is of a
  rotation or a forecast. The other models do not, and the balance of organic nitrogen of CENTURY
  subtracts those of the crop before from the litter of the surface: `SN0Di` of `SoilNBalSum.OUT`
  may be negative.
- The file of a season is that of the year of `SDATE`, also when the season starts in another year.
  `IPWTH` then takes its last record to initialize the season, even if it is the day 366 of a year
  of 365 (`UAFD0901.WTH` and `TXCH2101.WTH`).
- `N2Oemit` keeps the N2O of the layers of the soil from run to run, and sets only those of the
  soil of the run. `N2O.OUT` prints four layers at least: the fourth of a soil of three layers has,
  every day, the last value of a run before on a deeper soil.
- The method of the extractable phosphorus of a soil analysis (`SMPX`) replaces that of the soil
  file whenever the analysis has values of `SAPX`, also if it is missing: the phosphorus model
  then stops (`SPINIT`).
- The warnings on a fertilizer without the N, the P or the K that the experiment gives it have the
  text of `DETAIL.CDE`, which is not always that of `FERCH048.SDA`, and is blank for the codes
  FE901 to FE909, which `DETAIL.CDE` does not have.
- `LAND` starts the season of `OPSUM` only with `SUMRY` Y or A. With N or D a value that no module
  sends is that of the run before, or zero in the first run of the session.
- `CER_Output` and `CRP_Output` delete the files that their switches do not ask for, with the lines
  of the runs before. `OUTPUT.LST` lists what is left.
- `RUNLIST` notes every run in `RunList.OUT`, and deletes the file, with `INFO.OUT` if the note of
  the end of a run did not close it, when the last run of the session has `VBOSE` 0 or N.
- A run without the nitrogen balance has what the last one with it left: the nitrate and the
  ammonium where the roots of NWheat grow, the critical concentrations of sorghum in its panicle,
  the nitrogen of the leaves that `PlantGro.OUT` of rice prints.
- An infiltration method that does not account for the mulch (`INFIL` N) leaves the cover and the
  water of the mulch as the run before had them.
- `SoilNoBal.OUT` of CENTURY starts from the last run that wrote it, and the first line of
  `soilwat.csv` has the runoff of the last day of the run before.
- The columns of a FileA are those of its first line of headings, for every table of the file.
- CSCER starts nothing for a crop after one that was never sown: the second one grows with the
  state and the coefficients of the one before, and compares itself with its measurements.
- The soil layers that a profile does not have count as -99 in the means of `MgmtOps.OUT` and in
  the columns of `SoilDyn.OUT`, which always report the first ones.
- `IPWTH` sends the coordinates and the elevation of the station that its file has: without one,
  `Summary.OUT` has that of the station before.
- The shells that a crop with fresh weights loses on its last day are taken from the next crop of
  CROPGRO without them, every day; and a puddled field, that never computes its runoff, reports
  that of the last day of the run before.
- A fallow with pests reads the pest file of the last crop of the session, and stops DSSAT-CSM if
  that crop has none.
- A rotation keeps the switch of the phosphorus model of its first run. A crop whose species file
  has no `*PHOSP` section (rice, canola) stops DSSAT-CSM; NWheat starts the phosphorus of the plant
  and takes none up.
- With `START` I and initial conditions before `SDATE`, the input module writes their year, of four
  digits, in two columns of the name of the weather file: `UFGA**01.WTH`. The season ends on its
  first day with `WTHER` M or G, a rotation stops and a forecast aborts. The dates of the
  operations are checked against `SDATE`, which is also the starting date of the overview.
- A season that goes on into the weather file of the next year does not read its heading: IPWTH
  takes each variable from the columns that the file of the start of the season gives it, and
  the dates with its number of digits. A station that adds the wind or the humidity from one
  year to the next, or that widens a column, has then other numbers from January 1 to the end of
  a crop that crosses it. The next season starts by reading the heading, but for a season that
  starts in the file that the one before was reading.
- `WEATHR` returns before it gives the weather to `OPSTRESS` on a day that has none. If the
  season ends so on its first day, and the crop is sown on it, `EnvSum.OUT`, `Summary.OUT` and the
  tables of `OVERVIEW.OUT` have as means of the season the weather of the last day of the season,
  or of the run, before.
- `CER_Init` returns before it reads its inputs while a run before did not sow its crop
  (`CFLINIT`): the crops of CSCER after it give none of the warnings on their inputs.
- In a sequence and in a farm, `CER_Output` asks `READA_Y4K` for the row of the FileA of
  `CONTROL % ROTNUM`, where `CONTROL` is a variable of its own that nothing fills: with its
  `SAVE` and the first values of its type it is zero in the memory of the program. The FileA has
  no treatment 0, so that CSCER notes in `INFO.OUT` that it does not use the measurements, and
  has none in `OVERVIEW.OUT` and `Evaluate.OUT`. It finds those of the FileT, by the treatment
  (`Measured.OUT`), and the other models find both.
- The farm model (mode F) reads the experiment as a batch does, by the number of the treatment:
  the rotation number of the batch file only goes to the heading of `OVERVIEW.OUT` and to the row
  of the FileA. The soil goes on from a run to the next one, which starts on the day after.
- The switches of the simulation controls may be in small letters, but for `WTHER`.

## Values that stop the input module (`input_stops/`, `tests/test_input_stops.py`)

`runs.json` has 133 runs of the same DSSAT-CSM, each an experiment of `session_controls/` with one
or two values changed, and whether the input module stopped (`stop`, the error key) or not (null).
The planting details have the same rules in every model (`IPPLNT_Inp`), also in a fallow that has a
planting level:

| Value | DSSAT-CSM |
|---|---|
| `PPOP` and `PPOE` missing, or zero | stops |
| `PPOE` missing | takes `PPOP` |
| `PLRD` below zero, but for the missing values; above 99999 | stops |
| `PLDP` zero, missing or above 100 cm | stops |
| `PLME` of a letter that it does not know, or in small letters | stops |
| `PLME` T without `PLWT` | stops, but in rice |
| neither `PDATE` nor `EDATE` | stops if the run before had `PLANT` R, whatever this one has: the input module has not read its option yet. With `PLANT` R and any other run before, it is `LAND` that stops |
| `FDEP` and `FAMN` of a fertilizer below zero, also -0.4; above 99999 | stops (`IPFERT`) |
| `WTHER` in small letters | stops (`MAKEFW`) |
| the other methods and switches in small letters | runs |

## Seasons and replications (`tests/test_seasons_and_replications.py`)

Two files that DSSAT distributes, with fewer years, every output on and `FROPT = 10`, run by
DSSAT-CSM 4.8.6.4 from a batch file, with the model that each crop has by default:

| Folder of `seasons_and_replications/` | FileX | What it has |
|---|---|---|
| `wheat_of_three_years` | `ClimateChange/CAPE8404.SNX`, treatment 1, mode N, `NYERS = 3` | `OVERVIEW.OUT` |
| `beans_and_soybean_twice` | `Sequence/UFGA7804.SQX`, mode Q, `NYERS = 2`, `NREPS = 2` | `SoilNBalSum.OUT`, and the profile of the field (`SOIL.SOL`) |

- `CSM` updates the header of a season after the first (`MULTIRUN`) before it gives the modules
  the date on which the season starts, so the header has the date of the season before. A warning
  updates it again, and `OPVIEW` does on the planting day. CSCER and CSCRP do not call `OPVIEW`:
  the overview of a season without warnings starts a year before its own.
- `SoilNoPoBal` gives `LITEi(0,N)`, the nitrogen of the surface when the season starts, a value
  only in the runs of a rotation after the first. `SoilNBalSum.OUT` has zero in the first run of
  the first replication, and in that of any other the value of the last run before it, which its
  organic balance (`OrgNBal`) then lacks.
