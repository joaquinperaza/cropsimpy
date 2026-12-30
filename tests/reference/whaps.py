"""Collect the daily and seasonal outputs of unmodified DSSAT-CSM 4.8.6.4.

From the repository root run PYTHONPATH=src python tests/reference/whaps.py
to run the experiments and option cases in Docker, or append --from-runs PATH to use
existing outputs. Each run has a separate working directory. Nothing from
the Python kernel is used to produce the reference.
"""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_LZMA, ZipFile, ZipInfo

from cropsimpy.io.out import read_out_text, read_summary_text

DATA = Path(__file__).resolve().parents[1] / "data"
SITES = {"KSAS8101": 6, "RORO7401": 8, "SWSW7501": 14}
SWITCHES = {"stock": "Y     Y", "water": "Y     N", "potential": "N     N"}


def generate(root: Path, image: str) -> None:
    """Override the two balance switches in FileX, keeping the remaining inputs."""
    inputs = DATA / "inputs"
    for site in SITES:
        for variant, switches in SWITCHES.items():
            folder = root / f"{site}-{variant}"
            folder.mkdir()
            for path in [
                inputs / "SOIL.SOL",
                *inputs.glob(site[:4] + "*.WTH"),
                *inputs.glob(site + ".WH?"),
            ]:
                shutil.copyfile(path, folder / path.name)
            filex = folder / f"{site}.WHX"
            original = filex.read_bytes().splitlines(keepends=True)
            options = [line for line in original if line.startswith(b" 1 OP")]
            if len(options) != 1 or b"Y     Y" not in options[0]:
                raise ValueError(f"Check OPTIONS in {filex}")
            filex.write_bytes(
                b"".join(
                    line.replace(b"Y     Y", switches.encode(), 1) if line == options[0] else line
                    for line in original
                )
            )
            run_reference(folder, image, filex)

    for kind in OPTIONS:
        create(root, inputs, kind)
        folder = root / ("KSAS8101-" + kind)
        run_reference(folder, image, folder / "KSAS8101.WHX")


OPTIONS = ("pest", "frost", "snow", "frop", "ozone")


def create(root, inputs, kind):
    d = root / ("KSAS8101-" + kind)
    d.mkdir(exist_ok=True)
    for pattern in ("KSAS81*.WH?", "KSAS81*.WTH", "KSAS8201.WTH", "SOIL.SOL", "WHAPS048.SPE"):
        for path in inputs.glob(pattern):
            shutil.copy(path, d / path.name)
    path = d / "KSAS8101.WHX"
    lines = path.read_bytes().splitlines(keepends=True)

    def option(header, column, value):
        i = next(i for i, line in enumerate(lines) if line.startswith(header.encode()))
        col = lines[i].index(column.encode()) + len(column) - 1
        row = lines[i + 1]
        lines[i + 1] = row[:col] + value.encode() + row[col + 1 :]

    if kind == "pest":
        option("@N OPTIONS", "DISES", "Y")
        option("@N OUTPUTS", "DIOUT", "Y")
        file = d / "KSAS8101.WHT"
        text = [
            "*EXP. DATA (T): KSAS8101WH",
            "",
            "@TRNO     DATE  PLMD  PSMD  PRTD  PASM  PNLA  PWPD",
        ]
        for tr in range(1, 7):
            for date, value in (
                (81344, 0),
                (82060, 0),
                (82063, 1),
                (82067, 0),
                (82103, 0),
                (82105, 1),
                (82108, 0),
            ):
                text.append(
                    f"{tr:6}{date:8}"
                    + "".join(f"{value * x:6.1f}" for x in (1, 0.2, 0.5, 0.1, 2, 0.1))
                )
        file.write_text("\n".join(text) + "\n")
    if kind == "frop":
        option("@N OUTPUTS", "FROPT", "5")
    if kind in ("frost", "snow"):
        file = d / "WHAPS048.SPE"
        values = file.read_bytes().replace(b"TTHLD -30.0", b"TTHLD  -5.0")
        if kind == "snow":
            values = values.replace(b"SNOW   0", b"SNOW   1")
        file.write_bytes(values)
    if kind == "ozone":
        option("@N OPTIONS", "DISES", "O")
        for file in d.glob("*.WTH"):
            data = file.read_text(encoding="latin1").splitlines()
            for i, line in enumerate(data):
                if line.startswith("@DATE"):
                    data[i] = line.rstrip() + " OZON7"
                    for j in range(i + 1, len(data)):
                        if data[j][:5].isdigit():
                            data[j] = data[j].rstrip() + "  45.0"
                    break
            file.write_text("\n".join(data) + "\n", encoding="latin1")
    path.write_bytes(b"".join(lines))


def run_reference(folder, image, filex):
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-u",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{folder.resolve()}:/work",
            "-w",
            "/work",
            image,
            "/opt/dssat/dscsm048",
            "WHAPS048",
            "A",
            filex.name,
        ],
        check=True,
    )


def collect(root: Path, archive: ZipFile) -> None:
    """Save DSSAT's input, headers, rows and original digits, in treatment order."""
    for site, count in SITES.items():
        for variant in (*SWITCHES, *(OPTIONS if site == "KSAS8101" else ())):
            folder = root / f"{site}-{variant}"
            summary = read_summary_text(folder / "Summary.OUT")
            plant = read_out_text(folder / "PlantGro.OUT")
            if len(summary) != count or len(plant) != count:
                raise ValueError(f"Missing WHAPS runs in {folder}")
            for i, (result, (run, _, _, _)) in enumerate(zip(summary, plant, strict=True)):
                if run != i + 1 or result["MODEL"] != "WHAPS048" or result["TRNO"] != str(run):
                    raise ValueError(f"Unexpected WHAPS run in {folder}")
            extras = [folder / "DSSAT48.INP"]
            if variant == "pest":
                extras.append(folder / (site + ".WHT"))
            if variant in ("frost", "snow"):
                extras.append(folder / "WHAPS048.SPE")
            if variant == "ozone":
                extras.extend(sorted(folder.glob("*.WTH")))
            for path in [folder / (site + ".WHX"), *extras, *sorted(folder.glob("*.OUT"))]:
                info = ZipInfo(f"{folder.name}/{path.name}")
                archive.writestr(info, path.read_bytes(), compress_type=ZIP_LZMA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-runs", type=Path)
    parser.add_argument("--image", default="dssat-csm-ref:4.8.6.4")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        folder = args.from_runs or Path(temp)
        if not args.from_runs:
            generate(folder, args.image)
        with ZipFile(DATA / "whaps.zip", "w") as archive:
            collect(folder, archive)
