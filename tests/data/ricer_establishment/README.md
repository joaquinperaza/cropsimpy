# CERES-Rice establishment and development

The reference is DSSAT-CSM v4.8.6.4, with its matching RICER048 genotype files
and the Rice and Weather directories of dssat-csm-data v4.8.6.0. The files here
check individual processes. Daily growth and soil inputs come from DSSAT-CSM. The development tests
read the treatment from DTSP8502.RIX and the weather from DTSP8501.WTH.
They compute day length and twilight from the station latitude and date. These checks do not validate an independent Python yield prediction.

## Daily phenology

Run `trace.py` in this directory with Python 3.11 or later, a gfortran CMake
build using Unix Makefiles and `-ffp-contract=off`, and a DSSAT installation
containing the weather files. Use a run directory containing DTSP8502.RIX,
DTSP8502.RIA, DTSP8502.RIT and the installation's DSSATPRO.L48.

```sh
DSSAT_HOME=/path/to/install python trace.py /path/to/source /path/to/build /path/to/run
```

The script inserts two list-directed writes in a temporary copy of RICE.for,
relinks against the original build and runs `dscsm048 RICER048 C DTSP8502.RIX 4`.
Each compressed file contains alternating input and output records around the
daily call to RI_PHENOL, in the variable order in `trace.py`. The input includes
the soil depths, lower limits and daily water content of all six layers. The
test supplies those inputs and retains the Python phenology state between days.
It recomputes the water stress factors from EOP, TRWUP and flood depth.

| Trace | Change from treatment 4 | Days | Heading | Maturity |
| --- | --- | ---: | ---: | ---: |
| phenol | Original transplanting | 95 | 1985308 | 1985340 |
| temperature | IB0020 THOT 26, TCLDP 29, TCLDF 24 | 107 | 1985318 | 1985352 |
| dry | Zero rainfall from 1985275 through 1985304 | 99 | 1985318 | 1985344 |
| seed | PLME S | 106 | 1985321 | 1985351 |
| pregerminated | PLME P | 103 | 1985318 | 1985348 |
| nursery | PLME N | 108 | 1985322 | 1985353 |

## Establishment and transplant shock

Run `sh generate.sh /path/to/source /path/to/build/mod` from this directory.
The script compiles the unmodified RiceInit, PlantInit, GNURSE, TRNSPL_PHENOL,
TRNSPL_GROSUB, RI_NFACTO and CALCSHK routines with `reference.f90`, which
supplies initial conditions, a warning sink and four days of thermal time at
18 °C·d per day. It uses the original Fortran interpolation and date functions.
`reference.txt` records the case, shock method, day offset and 21 REAL fields
listed in the driver's PRINT statement.

The first case uses the inputs of DTSP8502 treatment 4. Case 2 uses transplant
day 190, a 15-day seedling, PLWT 30 and maximum temperature 25 °C. Case 3 uses
day 190, a 10-day seedling, PLWT 0 and maximum temperature 27 °C. The two
shock methods are checked independently in all cases.

## Output excerpts

Run `dscsm048 RICER048 C DTSP8502.RIX 4` in separate directories with PLME
set to S, N, P, T and R. Keep the planting date and other inputs unchanged.

- `events.txt` contains the sowing, transplanting, pregerminated sowing,
  germination and emergence lines in September from OVERVIEW.OUT, prefixed
  by the planting method.
- `weather.txt` contains the header and first seven daily rows of Weather.OUT
  for S. `thermal_days.txt` holds YEAR, DOY and DTTC from the corresponding
  seven PlantGro.OUT rows.
- `cultivars.txt` contains the data line after *CULTIVAR in DSSAT48.INP for
  DTSP8502 T, followed by the same line after `dscsm048 RICER048 A IRPI8001.RIX`.
