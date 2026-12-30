"""Recreate the Rice growth fixtures with DSSAT-CSM 4.8.6.4 in C mode.

Usage: python generate.py /path/to/DSSAT48
The install tree must include dscsm048, DSSATPRO.L48, Genotype/, Weather/ and Soil/.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
INPUTS = HERE.parent / "inputs"
VARIANTS = (
    "seed",
    "pregerminated",
    "nursery",
    "salaam",
    "basmati",
    "automatic",
    "forced",
    "unpuddled",
    "short",
    "seasonal",
)


def filex(variant: str, text: str) -> str:
    """Modify one or more values of the reported FileX without changing the column headers."""
    method = {"seed": "S", "pregerminated": "P", "nursery": "N"}.get(variant, "T")
    text = text.replace("    25     T     H", f"    25     {method}     H")
    if variant == "basmati":
        text = text.replace("IB0020 RD 23 (cal.)", "IB0055 Basmati 385")
    if variant == "short":
        text = text.replace("     0    25    25     3", "     0    12    25     3")
    if variant == "unpuddled":
        text = text.replace(" 1 85246 IR010     0\n", "")
    if variant in ("automatic", "forced"):
        mode = "A" if variant == "automatic" else "F"
        last = 260 if mode == "A" else 251
        text = text.replace(" 1 85246 IR0", " 1 85247 IR0")
        text = text.replace(" 1 MA              R", f" 1 MA              {mode}")
        text = text.replace(" 1 PL          85239 85253", f" 1 PL          85246 85{last}")
    if variant == "seasonal":
        text = text.replace(" 1 GE              1", " 1 GE              3")
    return text


def generate(home: Path, variant: str, archive: ZipFile) -> None:
    """Run an independent Fortran process and collect the original numeric records."""
    season = variant == "seasonal"
    stem = "UAFD0011" if season else "DTSP8502"
    treatment = "9" if season else "4"
    name = stem + ".RIX"
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        work = Path(tmp)
        raw = (INPUTS / name).read_text(encoding="latin1")
        (work / name).write_text(filex(variant, raw), encoding="latin1")
        for pattern in ("*.CDE", "*.ERR", "*.CTR", "DSSATPRO.L48"):
            for p in home.glob(pattern):
                shutil.copy(p, work)
        if variant == "salaam":
            species = "RICER048.SPE"
            data = (home / "Genotype" / species).read_text(encoding="latin1")
            (work / species).write_text(
                data.replace("SHME      1", "SHME      2"), encoding="latin1"
            )
        args = [home / "dscsm048", "RICER048", "C", name, treatment]
        subprocess.run(
            args,
            cwd=work,
            env=dict(os.environ, DSSAT_HOME=str(home)),
            check=True,
            stdout=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )

        def save(filename: str, data: bytes) -> None:
            member = ZipInfo(f"{variant}/{filename}")
            archive.writestr(member, data, compress_type=ZIP_DEFLATED, compresslevel=9)

        save(name, (work / name).read_bytes())
        if variant == "salaam":
            save(species, (work / species).read_bytes())
        for output in ("PlantGro.OUT", "PlantN.OUT", "Summary.OUT"):
            lines = (work / output).read_bytes().splitlines()
            # Skip the wall clock, installation paths and verbose experiment description.
            data = (
                b"\n".join(
                    line.rstrip()
                    for line in lines
                    if line.startswith((b"@", b"*RUN")) or line.lstrip()[:1].isdigit()
                )
                + b"\n"
            )
            save(output, data)


if __name__ == "__main__":
    with ZipFile(HERE / "runs.zip", "w") as archive:
        for variant in VARIANTS:
            generate(Path(sys.argv[1]).resolve(), variant, archive)
