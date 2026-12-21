#!/bin/sh
# Run from the repository root. The reference image contains the original
# source tree and compiler. The two temporary WRITE statements disappear
# with the container. The FileX inside whaps.zip is the water-only variant.
set -eu
root=$(pwd)
work=$(mktemp -d)
trap 'rm -f "$work/KSAS8101.WHX" "$work/trace.txt"; rmdir "$work"' EXIT
# The stock KSAS8101 FileX has exactly one OPTION line.
sed '/^ 1 OP/s/Y     Y/Y     N/' tests/data/inputs/KSAS8101.WHX > "$work/KSAS8101.WHX"
docker run --rm -i --network none \
    -v "$root/tests/data/inputs:/inputs:ro" -v "$work:/case:ro" \
    dssat-csm-ref:4.8.6.4 bash -s > "$work/trace.txt" <<'TRACE'
set -eu
cd /src
sed -i "/^ *rwu_nw = prwu/a\\      WRITE(*,'(A,I8,20(1X,Z8.8))') 'CROP',YRDOY,\n     \&      rwu_nw(1:nlayr)" Plant/NWHEAT/WH_GROSUB.for
sed -i "/^      EP = TRWU \\* 10\\./a\\      WRITE(*,'(A,40(1X,Z8.8))') 'SPAM',UH2O(1:NLAYR),\n     \&      RWU(1:NLAYR)" SPAM/SPSUBS.for
cmake --build build --target dscsm048 -j 3 >/tmp/make.log 2>&1 || { tail -28 /tmp/make.log;exit 1; }
mkdir /tmp/case
cd /tmp/case
cp /case/KSAS8101.WHX /inputs/KSAS8101.WHA /inputs/KSAS8101.WHT /inputs/KSAS*WTH /inputs/SOIL.SOL .
cp /src/build/bin/dscsm048 /opt/dssat/dscsm048
/opt/dssat/dscsm048 WHAPS048 A KSAS8101.WHX > /tmp/trace 2>&1 || { tail /tmp/trace;exit 1; }
grep -E "^(CROP|SPAM)" /tmp/trace
TRACE
# Mode A runs the six treatments. Retain all days of the first treatment.
awk '$1 == "SPAM" { n++ } n == 262 { exit } { print }' "$work/trace.txt" |
    gzip -n -9 > tests/data/whaps-water-trace.txt.gz
