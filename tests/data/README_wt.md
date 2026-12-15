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
`Summary.OUT` that the nitrogen tests compare (63 for maize, 51 for wheat and barley).

The irrigation module of cropsimpy does not read the `IR007` operations yet. The test takes
them out of the experiment of `ufga8201_wt_ir007_trt1` and hands their depths to the water
balance on their dates (`Watbal.mgmtwtd`), which is what `IRRIG` does in DSSAT-CSM.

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

### Known differences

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
