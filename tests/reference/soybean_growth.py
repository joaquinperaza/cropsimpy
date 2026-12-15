"""Keep DSSAT daily biomass and grain weights for the coupled season tests.

Run with the same mode-A results directory used by validate_soybean.py.
"""

import argparse
import gzip
from pathlib import Path

from validate_soybean import read_reference


def extract(reference: Path, out: Path) -> None:
    records = ["experiment trno year doy das cwad gwad"]
    for case in sorted(reference.glob("*/*.SBX")):
        for _, tables in sorted(read_reference(case.parent).items()):
            treatment = tables["Summary"]["TRNO"]
            for day in tables["PlantGro"]:
                values = [day[name] for name in ("YEAR", "DOY", "DAS", "CWAD", "GWAD")]
                records.append(" ".join([case.stem, treatment, *values]))
    if len(records) != 18130:
        raise ValueError(f"expected 18,129 daily records, found {len(records) - 1}")
    raw = ("\n".join(records) + "\n").encode("ascii")
    out.write_bytes(gzip.compress(raw, mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    extract(args.reference, args.out)
