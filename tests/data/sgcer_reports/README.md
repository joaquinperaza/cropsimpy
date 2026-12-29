# CERES-Sorghum reports

All references are from DSSAT-CSM 4.8.6.4, treatment 1 in Patancheru, India.
Run the following in a fresh directory containing ITHY8001.SGX, ITHY8001.SGA
and ITHY8001.SGT from tests/data/inputs, using the DSSAT distribution soils,
genotypes and weather.

    dscsm048 SGCER048 C ITHY8001.SGX 1

OVERVIEW.OUT, Evaluate.OUT and EnvSum.OUT are the unmodified reports.
The short-day test uses the same cultivar variant as the short extract
in sgcer_phenology. Set PBASE to 12 and PSAT to 11 for IB0026. The
expected coefficient line is from OVERVIEW.OUT and the anthesis date,
maturity date and yield are from Summary.OUT.

For the cold day during grain filling, set WATER and NITRO to N. On day
80250 of ITHY8001.WTH, change TMAX to 7.0, TMIN to 2.0 and RAIN to 0.0.
The model reports extreme stress, MDAT 1980252 and HWAM 3021 kg/ha.

For the partial harvest test, set HPCNP to 75 and HPCNR to 40 in the
automatic harvest row. Summary.OUT reports HWAM 5465, HWAH 4099 and
BWAH 3074 kg/ha.

For the pest case, replace the FileT with ITHY8001.SGT from this directory.
This is a synthetic pulse of six simultaneous damage variables during grain
filling. Set DISES and DIOUT to Y in the FileX and run the same command.
Pest.OUT.gz is the complete compressed daily report. PestSummary.OUT is
Summary.OUT from that run.
