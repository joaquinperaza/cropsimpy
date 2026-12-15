"""Stage CROPGRO with the development driver and its CENTURY implementation.

Run ``python tests/reference/integrate_soybean.py --upstream /path/to/cropsimpy
--out /tmp/soy-src`` with the development source tree used for validation.
Set ``PYTHONPATH=/tmp/soy-src`` to run ``validate_soybean.py`` and the season
tests. The output directory must be new. The two source trees are read only.

This is a temporary integration step while the driver and crop are developed
on separate branches. Git applies the accompanying patch to a scratch copy of
the driver. The staged Python package is standalone and needs neither Git nor
a DSSAT executable. The patch contains no CENTURY code or reference outputs.
"""

import argparse
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
CROP = HERE.parents[1] / "src" / "cropsimpy"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def stage(upstream: Path, out: Path) -> None:
    """Create one importable package without writing to either source tree."""
    driver = (upstream / "src" / "cropsimpy").resolve()
    if not (driver / "soil/century/outputs.py").is_file():
        raise ValueError("--upstream needs a cropsimpy checkout with CENTURY and its outputs")
    if out.exists():
        raise FileExistsError(f"choose a new output directory: {out}")
    if any(out.resolve().is_relative_to(source) for source in (driver, CROP)):
        raise ValueError("the output must be outside both package directories")
    with TemporaryDirectory(prefix="soybean-driver-") as tmp:
        package = Path(tmp) / "cropsimpy"
        shutil.copytree(driver, package, ignore=SKIP)
        subprocess.run(
            ["git", "apply", "--no-index", str(HERE / "soybean_driver.patch")],
            check=True,
            cwd=tmp,
        )
        shutil.copytree(CROP / "crops/crgro", package / "crops/crgro", ignore=SKIP)
        for name in (
            "crops/genotype.py",
            "io/genotype.py",
            "data/SBGRO048.PST",
            "spam/etphot.py",
            "spam/etphr.py",
            "spam/radabs.py",
        ):
            shutil.copyfile(CROP / name, package / name)
        # The driver already has the full CURV catalogue. Keep it and add
        # the two single-precision variants used by the soybean routines.
        utils = package / "crops/utils.py"
        shared = utils.read_text(encoding="utf-8")
        crop_utils = (CROP / "crops/utils.py").read_text(encoding="utf-8")
        real = crop_utils[crop_utils.index("def tabex_real(") :]
        if "def tabex_real(" in shared or "def curv_real(" in shared:
            raise ValueError("the development driver already includes REAL crop utilities")
        shared = shared.replace(
            "from math import cos, exp",
            "from math import cos, exp\n\nfrom cropsimpy.core.fortran import single",
        )
        utils.write_text(shared.rstrip() + "\n\n\n" + real, encoding="utf-8")
        shutil.copytree(tmp, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="driver checkout")
    parser.add_argument("--out", required=True, type=Path, help="new PYTHONPATH directory")
    args = parser.parse_args()
    stage(args.upstream, args.out)
    print(f"PYTHONPATH={args.out.resolve()}")
