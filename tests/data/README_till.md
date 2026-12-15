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
`SoilNi.OUT` and `Mulch.OUT`, with `Summary.OUT` (51 values are compared for wheat, 63 for
maize) and `SoilNBalSum.OUT` (26 values). Every day and every column is compared: 262, 191 and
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

### Known differences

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
