# CERES-Sorghum development

Extracts from DSSAT-CSM 4.8.6.4, SGCER048, ITHY8001.SGX treatment 1,
station ITHY (17.53° N), cultivar IB0026. Each file preserves the printed
values of the named columns, from planting on day 169 of 1980 through maturity
or day 278, whichever came first. The tests read the original weather
from inputs/ITHY8001.WTH. The three daily extracts come from PlantGro.OUT.

- pot uses the distributed cultivar and disables water and nitrogen.
- short uses the original water and nitrogen switches and appends 12.00 and
  11.00 to the cultivar record (PBASE and PSAT).
- long uses the same switches and appends 16.00 and 12.50. The crop stays
  in stage 2 throughout the interval shown.

The test uses the soil layer depths and lower limits in OVERVIEW.OUT and
the soil water contents at germination from SoilWat.OUT. Development dates
in the test come from OVERVIEW.OUT. The comparison covers phenology and leaf
appearance only.

## Process checks

The other two extracts are independent subroutine calls, compiled from
the same release with gfortran and `-ffp-contract=off`. To regenerate them,
use the inputs in `tests/test_sgcer_roots_nitrogen.py` with the original
`SG_ROOTGR.for` or `SG_NFACT.for` and print each indicated REAL with
`ES16.9`. These figures allow a round trip to the original single precision.

- rootgr.txt uses the first three layers of the experiment as a starting
  profile, with synthetic initial roots and daily growth. Change the parameters
  for each case before calling SG_ROOTGR with DEPMAX = 22 and ESW = DUL - LL.
- nfact.txt uses DYNAMIC = INTEGR and RANC = 0.025. The first three columns
  are the inputs, the remainder the resulting concentrations and factors.

## Additional potential runs

For CSKU8201.SGX (three treatments) and ITSA1415.SGX (sixteen treatments),
set WATER, NITRO and PHOSP to N on every OP row of the original FileX.
Run `dscsm048 SGCER048 A CSKU8201.SGX` and `dscsm048 SGCER048 A ITSA1415.SGX`
in separate directories. The weather files are CSKU8201.WTH for Kununurra
and SMKO1401.WTH plus SMKO1501.WTH for Samanko. All three files in
`tests/data/inputs` are the original DSSAT weather records.

- potential_dates.txt gives the four dates from Summary.OUT by treatment.
- potential_daily.txt.gz gives YEAR and DOY combined as YRDOY, L#SD, GSTD
  and DTTD from PlantGro.OUT. Each of the 2,358 records starts with the
  experiment code and the treatment number.

The potential development tests use only FileX, genotype and weather inputs
for prediction. They compare the independently computed dates and daily values
to the two extracts.
