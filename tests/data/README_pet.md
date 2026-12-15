<!-- Section to add to tests/data/README.md (written by the agent that ported the
     evapotranspiration methods and the infiltration options). -->

## Rows to add to the table of `inputs/`

| File                             | From                                                       |
| -------------------------------- | ---------------------------------------------------------- |
| `EMSC1801.WTH`                   | `dssat-csm-data/Weather` (Sao Carlos, Brazil, 2018): dew point, wind run and relative humidity every day; no height for the wind |
| `IRLB9201.WTH`                   | `dssat-csm-data/Weather` (Los Banos, Philippines, 1992): wind run, relative humidity and vapor pressure, no dew point |
| `SWIF2101.WTH`                   | `dssat-csm-data/Weather` (Swift Current, Saskatchewan, 2021): wind run measured at 10 m and relative humidity, no dew point; elevation 817 m |

None of the weather files that were in `inputs/` has wind, dew point, humidity or vapor
pressure, so these three were added. They are not the weather of any wheat, barley or maize
experiment of DSSAT: experiments were moved to their year (see below).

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
and 102 for `SWSW7501`) and every value of `Summary.OUT` that cropsimpy computes (63 for maize,
51 for wheat). While the methods were ported, all the daily files of the 19 runs were compared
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

### Known differences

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
