# CERES-Rice root growth and nitrogen

The driver calls RI_ROOTGR, RI_NFACTO and RI_NUPTAK from DSSAT-CSM
v4.8.6.4 on a four-layer soil. It supplies the planting depth directly,
skipping the FileIO read. The root cases cover nursery and transplanted
rice, flood water, water shortage and the bottom of the profile. The N
cases keep the cumulative uptake and the flood-water object across calls.
Rows R, F and N contain the variables printed by reference.f90, in order.
Run the following from this directory with a local DSSAT CMake build.

```sh
sh generate.sh /path/to/dssat-csm-os /path/to/build/mod
```
