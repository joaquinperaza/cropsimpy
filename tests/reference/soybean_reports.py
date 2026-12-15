"""Pack the numeric mode-A reports produced by DSSAT-CSM v4.8.6.4.

Run with the unmodified Docker output directory used by validate_soybean.py.
FileX, observations and Summary.OUT already live under tests/data/soybean.
The archive contains only original output files, never Python predictions.
"""

import argparse
from pathlib import Path
from zipfile import ZIP_LZMA, ZipFile, ZipInfo

from validate_soybean import DAILY, SEASONAL

DATA = Path(__file__).resolve().parents[1] / "data/soybean"


def pack(reference: Path, out: Path) -> None:
    experiments = sorted(DATA.glob("*/*.SBX"))
    if len(experiments) != 36:
        raise ValueError("Expected the 36 soybean experiments")
    with ZipFile(out, "x", compression=ZIP_LZMA) as archive:
        for filex in experiments:
            folder = reference / filex.stem
            summary = filex.parent / "Summary.OUT"
            # Ignore the banner with the run clock, keep the header and all records.
            lines = (folder / summary.name).read_bytes().splitlines()
            if lines[3:] != summary.read_bytes().splitlines()[3:]:
                raise ValueError(f"Different summary in {folder}")
            for name in sorted((DAILY.keys() | SEASONAL.keys()) - {"Summary"}):
                report = folder / (name + ".OUT")
                if report.is_file():
                    info = ZipInfo(f"{filex.stem}/{report.name}")
                    archive.writestr(info, report.read_bytes(), compress_type=ZIP_LZMA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    pack(args.reference, args.out)
