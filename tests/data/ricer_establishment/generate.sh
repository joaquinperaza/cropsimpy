#!/bin/sh
# Pass the v4.8.6.4 source tree and its CMake build's mod directory.
set -eu
src=$1
mod=$2
rice="$src/Plant/CERES-Rice"
build=$(mktemp -d)
trap 'rm -f "$build/parts.for" "$build/reference"; rmdir "$build"' EXIT
{
    sed -n '/^      SUBROUTINE RiceInit(/,/^      END SUBROUTINE RiceInit/p' "$rice/RI_Phenol.for"
    sed -n '/^      SUBROUTINE PlantInit(/,/^      END SUBROUTINE PlantInit/p' "$rice/RI_Grosub.for"
    sed -n '/^      REAL FUNCTION ALIN /,/^      END FUNCTION ALIN/p' "$src/Utilities/UTILS.for"
    sed -n -e '32,40p' -e '50,59p' -e '279,286p' -e '296,314p' -e '409,434p' \
        -e '494,503p' -e '/^      LOGICAL FUNCTION LEAP /,/^      END FUNCTION LEAP/p' "$src/Utilities/DATES.for"
} > "$build/parts.for"
gfortran -O0 -ffp-contract=off -ffree-line-length-none -I"$mod" -o "$build/reference" \
    reference.f90 "$build/parts.for" "$rice/RI_GNURSE.for" "$rice/RI_Transpl_p.for" \
    "$rice/RI_Transpl_g.for" "$rice/RI_Nfacto.for" "$rice/RI_Calcshk.for"
"$build/reference" | awk '{$1=$1; print}' > reference.txt
