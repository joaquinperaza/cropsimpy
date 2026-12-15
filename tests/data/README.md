# Reference data

cropsimpy is validated against the outputs of the Fortran DSSAT-CSM. This folder holds the
inputs and the outputs of those reference runs. cropsimpy itself never runs DSSAT: the outputs
were generated once and are kept here.

## Versions

| What                | Repository                                  | Version  | Commit    |
| ------------------- | ------------------------------------------- | -------- | --------- |
| DSSAT-CSM (source)  | https://github.com/DSSAT/dssat-csm-os       | v4.8.6.4 | `25c93b9` |
| DSSAT data          | https://github.com/DSSAT/dssat-csm-data     | v4.8.6.0 | `6f83f1f` |

DSSAT-CSM was compiled with gfortran 13 (`cmake -DCMAKE_BUILD_TYPE=RELEASE`). The official
Windows release is compiled with another compiler, so its outputs may differ in the last digit.

## Soybean seasons

`test_crgro_seasons.py` drives `simulate` directly from FileX, genotype, soil and weather
inputs. The 36 original experiments include 189 treatments. Files in `inputs/soybean`
contain the 21 soil profiles and 44 weather files those treatments use. FileA and
FileT observations are beside each experiment when supplied by DSSAT. Pest damage
uses FileT. No simulated reference trajectory is an input to a coupled run.
`growth.txt.gz` holds the 18,129 PlantGro records for the CWAD and GWAD tests.
Regenerate it with `python tests/reference/soybean_growth.py "$REFERENCE" tests/data/soybean/growth.txt.gz`.

The standalone driver supports the 155 treatments using its soil models. It rejects
the 34 that request CENTURY. For all 189, stage the current crop with a separate
CENTURY-enabled checkout. The integration patch targets the development driver
with `soil/century/outputs.py` and `core/session.py` and changes only a temporary copy.
The staged package has no runtime dependency on the original source directories.

```bash
python tests/reference/integrate_soybean.py --upstream "$DRIVER" --out "$STAGED"
export PYTHONPATH="$STAGED"
python tests/reference/run_soybean.py --out "$RUNS"
python -m pytest tests/test_crgro_*.py tests/test_etphot.py tests/test_soybean_validation.py
python tests/reference/validate_soybean.py --reference "$REFERENCE" \
    --data tests/data/inputs/soybean --out "$REPORT"
python tests/reference/benchmark_soybean.py --repeat 3
```

`REFERENCE` holds one directory per experiment with the files from an unmodified
DSSAT-CSM 4.8.6.4 mode A run. The validator uses one session per experiment in
FileX order. It compares all columns in 25 numeric reports and records missing
dates and fields. Python keeps every simulated day. Days between DSSAT print
intervals are listed as extra rows. Human-readable logs and event narratives
are outside this comparison.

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

The timing experiment compares the regular Python implementation with a temporary
copy that inserts explicit binary32 rounding in six crop kernels. It times complete
seasons with the same driver, report selection, input files and warm-up. The
comparison measures the cost of emulating REAL arithmetic in Python.

### Tracking the remaining differences

Run the following with the mode-A driver on `PYTHONPATH` as described above.
The tests read the original numeric output files in `soybean/reports.zip` and
the existing per-experiment `Summary.OUT`. No Docker installation is needed.
With only the standalone driver the two fixture and comparison checks still
run, and pytest reports the coupled tests as skipped. Use `-rs` to see why.

```bash
python -m pytest -q -rxXs tests/test_soybean_reports.py
python -m pytest -q --runxfail --tb=short tests/test_soybean_reports.py -k 'no_new_or_worse or soil'
python -m pytest -q --runxfail --tb=short tests/test_soybean_reports.py -k 'preplant'
```

The first command checks all 189 treatments in FileX order, once per session
for each experiment. An unexpected discrepancy, larger absolute error at a
recorded location, missing day, missing field or failed simulation fails the
suite. The 5% limit and the printed-zero rule are unchanged. A separate check
classifies known differences by report, soil model and timing. Only the
exception raised for a known numerical discrepancy is marked as an expected
failure. With `--runxfail` the output shows counts, the first discrepancy and
the largest relative error for each group, including treatment, date and both
values. Running a subset still simulates the full inventory.

The group names describe which report and soil model were in use. They do
not assign a cause. In particular, the preplant checks isolate discrepancies
before the crop starts growing. The original comparison had 53 of these in
LQBR1905. Treatment 23 on 2019307 had CO2END of 438 in DSSAT and 406.25 in
Python. The 83 CH4GED differences in that experiment were after planting.

`soybean/known_differences.txt` lists individual exceptions from the coupled
comparison at dd98093. The last column records the absolute error seen then,
not a replacement target. A dash denotes a seasonal result. Remove corrected
lines after verifying the fix against DSSAT. Once an entire group is fixed
pytest reports a strict XPASS until its entries have been removed. Keep
the independent regression check enabled when changing this list.

To reproduce the compressed fixture, run the following against the saved
unmodified mode-A Docker results and compare the files before replacing it.

```bash
python tests/reference/soybean_reports.py "$REFERENCE" /tmp/soybean-reports.zip
```

### Coupled results

With the 15 December 2026 development driver, the unmodified Docker runs gave
the following results. Exact means agreement at printed precision. All columns
of Summary.OUT were compared, including site and management fields.

| Output | Compared | Exact | Outside tolerance |
| --- | ---: | ---: | ---: |
| All 25 numeric reports | 7,943,655 | 7,886,832 | 1,298 |
| Summary.OUT | 18,711 | 18,456 | 0 |
| CWAM, aboveground biomass | 189 | 165 | 0 |
| HWAM, grain yield | 189 | 174 | 0 |
| CWAD, daily aboveground biomass | 18,129 | 17,575 | 0 |
| GWAD, daily grain weight | 18,129 | 17,831 | 0 |

Maximum absolute relative errors were 0.933% for CWAM and 0.356% for HWAM,
and 1.018% and 0.466% respectively for CWAD and GWAD (upper bounds).
All emergence, flowering, maturity and harvest dates agreed, including absent dates.
There were 1,263 other fields over 5% and 35 deviations from a printed zero.
These include crop carbon flows, root extension, greenhouse gases and small
soil and water balance residuals. The all-report tolerance check fails on these
discrepancies. The validation script retains them in the diagnostics.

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
| `RORO7401.WHX`                   | `dssat-csm-data/Wheat` (wheat, Rothamsted, England, 1974-75) |
| `RORO7401.WTH`, `RORO7501.WTH`   | `dssat-csm-data/Weather`                                   |
| `IEBR8201.BAX`                   | `dssat-csm-data/Barley` (barley, Breda, Syria, 1982-83)     |
| `IEBR8201.WTH`, `IEBR8301.WTH`   | `dssat-csm-data/Weather`                                   |
| `MTBO7701.BAX`, `MTBO7701.WTH`   | `dssat-csm-data/Barley` and `Weather` (barley, Bozeman, Montana, 1977) |
| `IB.SOL`                         | Profiles `IBBA980008` and `IBBA980060` of `dssat-csm-data/Soil/SOIL.SOL` |
| `BACER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`                               |
| `UFGA8201.MZX`, `BRPI0202.MZX`, `FLSC8101.MZX`, `IBWA8301.MZX`, `IUAF9901.MZX`, `SIAZ9501.MZX`, `SIAZ9601.MZX` | `dssat-csm-data/Maize`: the maize experiments that cropsimpy runs |
| `EBPL8501.MZX`, `GAGR0201.MZX`, `GHWA0401.MZX`, `IUAF9902.MZX`, `IUAF9903.MZX` | `dssat-csm-data/Maize`: the maize experiments that need something that is not ported |
| `UFGA8201.WTH`, `BRPI0201.WTH`, `FLSC8101.WTH`, `IBWA8302.WTH`, `IUAF9901.WTH`, `SIAZ9501.WTH`, `SIAZ9601.WTH` | `dssat-csm-data/Weather`                    |
| `MZ.SOL`                         | Profiles `IBMZ910013`, `IBMZ910014`, `IBMZ910023` and `ISUV950008` of `dssat-csm-data/Soil/SOIL.SOL`, `BRPI020001` and `BRPI020002` of `BR.SOL` and `SIAZ950001` of `SI.SOL` |
| `MZCER048.CUL`, `.ECO`, `.SPE`   | `dssat-csm-os/Data/Genotype`                               |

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
| `Summary.OUT`     | End-of-season results: 51 values are compared                         |                    |
| `SoilNBalSum.OUT` | Nitrogen balance of the soil over the season: 26 values               |                    |
| `DSSAT48.INP`     | The inputs as the input module passes them: the initial ammonium and nitrate on the model's layers, the fertilizer applications | |
| `DSSAT48.INH`     | The inputs as the wheat and barley module receives them               |                    |

Every day and every column is compared: 251 days of the crop outputs and 261 of the others for
the runs of `KSAS8101` (the files that start with the initial conditions have one line more),
178 and 199 for `IEBR8201`, whose soil has 8 layers.

DSSAT-CSM writes other files in these runs that cropsimpy does not reproduce: `GHG.OUT` and the
`CH4EM` column of `Summary.OUT` need the methane module, which is not ported, and
`SoilNiBal.OUT` and `SoilNoBal.OUT` are reports of the balances whose seasonal values are in
`SoilNBalSum.OUT`.

#### Known differences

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
compares 51 values of that line: the dates, the yield and its components, the water balance,
the nitrogen applied, taken up, leached and left in the soil, the net mineralization, the
nitrogen of the crop and of the grain, the N2O emitted, the organic carbon and nitrogen of the
soil, the CO2 emitted and the productivity of rain, evapotranspiration, irrigation and
nitrogen. All agree. No treatment needs something that is not ported.

DSSAT-CSM gives each treatment the same results when it runs them in one go as when it runs
them one at a time: the lines of `Summary.OUT` were compared.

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
`SoilTemp.OUT`, `Mulch.OUT`, `Summary.OUT` (54 values) and `DSSAT48.INP`.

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
`Summary.OUT` (63 values are compared: those of wheat and the 12 that only the CERES and CROPGRO
models write, the environment from planting to harvest and the status of the crop at the end)
and `SoilNBalSum.OUT` (26 values), and `DSSAT48.INP`. Every day and every column is compared:
129 days of the crop outputs and 130 of the others for `UFGA8201`, 142 and 143 for `SIAZ9501`,
158 and 190 for `IUAF9901`.

18 values do not agree: 2 of `N2O.OUT` in `ufga8201_trt2`, 2 in `ufga8201_trt4`, and 11 of
`PlantN.OUT`, 1 of `N2O.OUT` and 2 of `ET.OUT` in `iuaf9901_trt4`. The test lists every one.
They have the cause of the differences of the wheat runs: DSSAT rounds the water content of
each layer to six decimals every day, in single precision, and now and then a layer rounds to
the other side. That this is the only cause was checked as for wheat, with the water content of
each layer set, after each day's integration, to the one printed by a DSSAT-CSM built with an
extra `WRITE` statement: with those corrections (5 layer-days in `ufga8201_trt2`, 10 in
`ufga8201_trt4`, 22 in `iuaf9901_trt4`) all the values of the eight daily files agree.

The 11 values of `PlantN.OUT` are the N concentration of the roots (`RN%D`) on 11 of the last
23 days of grain filling, 5.36 % against 5.352 % on the first of them. By then the roots have
given most of their nitrogen to the grain, and what is left is a small difference of two
large numbers that the uptake of each day, which depends on the water content of the layers,
moves in the third digit.

#### Whole experiments (`*_experiment/`)

Every treatment of the twelve maize experiments distributed with DSSAT, run by DSSAT-CSM in one
go (`dscsm048 MZCER048 A UFGA8201.MZX`). Each folder holds the experiment file, which is the
one of `inputs/`, and the `Summary.OUT` that DSSAT-CSM wrote. `IUAF9902` and `IUAF9903` also
need their `.MZT` file, with the observed pest damage, next to the experiment file.

| Folder                 | Experiment                                        | Treatments | Result |
| ---------------------- | ------------------------------------------------- | ---------- | ------ |
| `ufga8201_experiment/` | Gainesville, Florida, 1982: rainfed, irrigated and with stress in the vegetative phase, 116 and 401 kg N/ha | 6 | agree |
| `brpi0202_experiment/` | Piracicaba, Brazil, 2002: four hybrids, rainfed and irrigated | 8 | agree |
| `flsc8101_experiment/` | Florence, South Carolina, 1981: irrigated and rainfed | 2 | agree |
| `ibwa8301_experiment/` | Waipio, Hawaii, 1983-84: two hybrids, 0, 50 and 200 kg N/ha | 6 | agree |
| `iuaf9901_experiment/` | Ames, Iowa, 1999: two populations, 56 and 224 kg N/ha, harvest on the reported date | 4 | agree |
| `siaz9501_experiment/` | Zaragoza, Spain, 1995: irrigation withheld in phases of the crop; Suleiman-Ritchie soil evaporation | 8 | agree |
| `siaz9601_experiment/` | Zaragoza, Spain, 1996: the same                    | 9          | agree |
| `ebpl8501_experiment/` | Planaltina, Brazil, 1984-85: maize after a green manure, and fallow | 4 | not ported: residue applications (treatments 1 and 2), fallow (3 and 4) |
| `gagr0201_experiment/` | Gainesville, 2002, growth chambers                 | 6          | not ported: environmental modifications; automatic irrigation |
| `ghwa0401_experiment/` | Wa, Ghana, 2004: nitrogen by phosphorus            | 9          | not ported: CENTURY organic matter module; phosphorus; soil analyses |
| `iuaf9902_experiment/` | Ames, Iowa, 1999: examples of pest damage          | 7          | not ported: pests and diseases |
| `iuaf9903_experiment/` | Ames, Iowa, 1999: examples of hail damage          | 7          | not ported: pests and diseases |

For each of the 43 treatments of the first seven experiments the test compares 63 values of its
line of `Summary.OUT`. All agree. The other 33 treatments are refused with
`NotImplementedError`, and the test checks that each one is, and why. The weather and soil
files of the experiments that do not run are not kept.

DSSAT-CSM gives each treatment the same results when it runs them in one go as when it runs
them one at a time, but for the methane emitted (`CH4EM`, which cropsimpy does not compute) in
the four irrigated treatments of `BRPI0202`.

The 43 treatments were also compared day by day, without keeping DSSAT's daily outputs. 109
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
