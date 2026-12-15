"""Pack the mode-A reports produced by DSSAT-CSM v4.8.6.4.

Run with the unmodified Docker output directory used by validate_soybean.py.
FileX, observations and Summary.OUT already live under tests/data/soybean or canola.
By default pack the numeric tables. Use --supplemental for the remaining reports.
Each archive contains only original output files, never Python predictions.
"""

import argparse
from pathlib import Path
from zipfile import ZIP_LZMA, ZipFile, ZipInfo

from validate_soybean import DAILY, SEASONAL

DATA = Path(__file__).resolve().parents[1] / "data"


SUPPLEMENTAL = {
    "INFO.OUT", "MgmtEvent.OUT", "OVERVIEW.OUT", "RunList.OUT", "SoilCBal.OUT",
    "SoilNiBal.OUT", "SoilNoBal.OUT", "SoilWatBal.OUT", "WARNING.OUT", "OUTPUT.LST",
}  # fmt: skip


def pack(reference: Path, out: Path, *, crop: str = "SB", supplemental: bool = False) -> None:
    folder_name, count = {"SB": ("soybean", 36), "CN": ("canola", 5)}[crop]
    experiments = sorted((DATA / folder_name).glob(f"*/*.{crop}X"))
    if len(experiments) != count:
        raise ValueError(f"Expected the {count} {folder_name} experiments")
    with ZipFile(out, "x", compression=ZIP_LZMA) as archive:
        for filex in experiments:
            folder = reference / filex.stem
            summary = filex.parent / "Summary.OUT"
            # Ignore the banner with the run clock, keep the header and all records.
            lines = (folder / summary.name).read_bytes().splitlines()
            if lines[3:] != summary.read_bytes().splitlines()[3:]:
                raise ValueError(f"Different summary in {folder}")
            numeric = {name + ".OUT" for name in (DAILY.keys() | SEASONAL.keys()) - {"Summary"}}
            for name in sorted(SUPPLEMENTAL if supplemental else numeric):
                report = folder / name
                if report.is_file():
                    info = ZipInfo(f"{filex.stem}/{report.name}")
                    archive.writestr(info, report.read_bytes(), compress_type=ZIP_LZMA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crop", choices=("SB", "CN"), default="SB")
    parser.add_argument("reference", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--supplemental", action="store_true", help="Pack the other nine reports and OUTPUT.LST"
    )
    args = parser.parse_args()
    pack(args.reference, args.out, crop=args.crop, supplemental=args.supplemental)
