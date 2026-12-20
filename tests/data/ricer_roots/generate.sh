#!/bin/sh
# Pass the DSSAT-CSM v4.8.6.4 source tree and the mod folder of its CMake build.
set -eu
src=$1
mod=$2
rice="$src/Plant/CERES-Rice"
build=$(mktemp -d)
trap 'rm -f "$build/parts.for" "$build/reference"; rmdir "$build"' EXIT
{
    sed -n '/^      SUBROUTINE RI_ROOTGR /,/^      END SUBROUTINE RI_ROOTGR/p' "$rice/RI_Rootgr.for"
    sed -n '/^      REAL FUNCTION ALIN /,/^      END FUNCTION ALIN/p' "$src/Utilities/UTILS.for"
} > "$build/parts.for"
gfortran -O0 -ffp-contract=off -ffree-line-length-none -I"$mod" -o "$build/reference" \
    reference.f90 "$build/parts.for" "$rice/RI_Nfacto.for" "$rice/RI_Nuptak.for"
"$build/reference" | awk '{$1=$1; print}' > reference.txt
