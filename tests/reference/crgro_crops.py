"""Collect the reference runs of the CROPGRO crops other than soybean and canola.

Run from the repository root, with the outputs of the unmodified DSSAT-CSM 4.8.6.4 (mode A,
one folder per crop code and, inside it, one per experiment: see ``tests/data/README.md``)::

    PYTHONPATH=src python tests/reference/crgro_crops.py REFERENCE DSSAT_DATA GENOTYPE

``DSSAT_DATA`` is the checkout of dssat-csm-data (its ``Weather`` and ``Soil`` folders give
the inputs) and ``GENOTYPE`` the ``Data/Genotype`` folder of dssat-csm-os. For every experiment
that DSSAT ran with CROPGRO the script writes, under ``tests/data``:

* ``crgro/<crop>/<experiment>/``: the FileX, FileA and FileT as distributed and DSSAT's
  ``Summary.OUT``;
* ``crgro/<crop>/reports.zip`` and ``supplemental.zip``: the other outputs of DSSAT, as
  ``soybean_reports.py`` packs them (never a value computed by cropsimpy);
* ``inputs/crgro/Weather`` and ``inputs/crgro/Soil``: the weather files and the soil profiles
  that the experiments use (each profile as it is in its file of dssat-csm-data);
* ``inputs/<crop>GRO048.CUL``, ``.ECO`` and ``.SPE``.

An experiment that the FORAGE model simulates (``SMODEL`` PRFRM: every bahia experiment and
two of brachiaria) is not a CROPGRO run and is left out.
"""

import argparse
import shutil
from pathlib import Path
from zipfile import ZIP_LZMA, ZipFile, ZipInfo

from soybean_reports import SUPPLEMENTAL
from validate_soybean import DAILY, SEASONAL, Inputs

from cropsimpy.management import Experiment

DATA = Path(__file__).resolve().parents[1] / "data"
NUMERIC = {name + ".OUT" for name in (DAILY.keys() | SEASONAL.keys()) - {"Summary"}}
# The reports of the phosphorus model, which a variant with phosphorus keeps apart
PHOSPHORUS = {
    "PlantP.OUT", "SoilPi.OUT", "PlantPBal.OUT", "SoilPBalSum.OUT", "SoilPiBal.OUT",
    "SoilPoBal.OUT",
}  # fmt: skip


def cropgro_experiments(folder: Path, crop: str) -> list[Path]:
    """The experiment files of a crop that DSSAT ran with CROPGRO, by name."""
    found = []
    for filex in sorted(folder.glob(f"*/*.{crop}X")):
        overview = filex.parent / "OVERVIEW.OUT"
        summary = filex.parent / "Summary.OUT"
        if not summary.is_file():
            continue
        text = overview.read_text(encoding="latin-1") if overview.is_file() else ""
        if "MODEL          : CRGRO048" in text or not text:
            found.append(filex)
    return found


def pack(experiments: list[Path], out: Path, names: set[str]) -> None:
    out.unlink(missing_ok=True)
    with ZipFile(out, "x", compression=ZIP_LZMA) as archive:
        for filex in experiments:
            for name in sorted(names):
                report = filex.parent / name
                if report.is_file():
                    info = ZipInfo(f"{filex.stem}/{name}")
                    archive.writestr(info, report.read_bytes(), compress_type=ZIP_LZMA)


def profile_text(path: Path, code: str) -> str:
    """The lines of a soil profile, from its title to the line before the next one."""
    lines = path.read_text(encoding="latin-1").splitlines()
    start = next(
        i for i, line in enumerate(lines) if line[:1] == "*" and line[1:11].strip() == code
    )
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i][:1] == "*"),
        len(lines),
    )
    return "\n".join(lines[start:end]).rstrip() + "\n"


def collect(reference: Path, data: Path, genotype: Path, crops: list[str]) -> None:
    weather_out = DATA / "inputs/crgro/Weather"
    soil_out = DATA / "inputs/crgro/Soil"
    weather_out.mkdir(parents=True, exist_ok=True)
    soil_out.mkdir(parents=True, exist_ok=True)
    profiles: dict[str, dict[str, str]] = {}
    for existing in soil_out.glob("*.SOL"):
        existing.unlink()
    for crop in crops:
        experiments = cropgro_experiments(reference / crop, crop)
        target = DATA / "crgro" / crop
        shutil.rmtree(target, ignore_errors=True)
        inputs = Inputs(data, genotype, crop)
        for filex in experiments:
            folder = target / filex.stem
            folder.mkdir(parents=True)
            for suffix in "XAT":
                source = filex.with_suffix(f".{crop}{suffix}")
                if source.is_file():
                    shutil.copyfile(source, folder / source.name)
            shutil.copyfile(filex.parent / "Summary.OUT", folder / "Summary.OUT")
            experiment = Experiment.from_filex(filex)
            for trt in experiment.treatments:
                field = experiment.field(trt.fl)
                date = experiment.simulation_control(trt.sm).general.sdate
                if date is None:
                    date = experiment.planting(trt.mp).pdate
                last = inputs.last_year(experiment, trt)
                weather = inputs.weather(field.wsta, date.year, last)
                for source in weather.sources:
                    path = Path(source.path)
                    shutil.copyfile(path, weather_out / path.name)
                path = inputs.profiles[field.id_soil]
                profiles.setdefault(path.name, {})[field.id_soil] = profile_text(
                    path, field.id_soil
                )
        pack(experiments, target / "reports.zip", NUMERIC)
        pack(experiments, target / "supplemental.zip", SUPPLEMENTAL)
        for suffix in ("CUL", "ECO", "SPE"):
            name = f"{crop}GRO048.{suffix}"
            shutil.copyfile(genotype / name, DATA / "inputs" / name)
        print(crop, len(experiments), "experiments")
    for name, blocks in sorted(profiles.items()):
        header = f"*SOILS: the profiles of {name} that the CROPGRO crop tests use\n\n"
        text = header + "\n".join(blocks[code] for code in sorted(blocks))
        (soil_out / name).write_text(text, encoding="latin-1")


def variant(reference: Path, name: str, crop: str) -> None:
    """Store the runs of a controlled variant (``crgro_options/<name>``): see the README."""
    target = DATA / "crgro_options" / name
    shutil.rmtree(target, ignore_errors=True)
    experiments = sorted(reference.glob(f"*/*.{crop}X"))
    for filex in experiments:
        folder = target / filex.stem
        folder.mkdir(parents=True)
        for suffix in "XAT":
            source = filex.with_suffix(f".{crop}{suffix}")
            if source.is_file():
                shutil.copyfile(source, folder / source.name)
        if (filex.parent / "Summary.OUT").is_file():  # none of a run that stopped DSSAT
            shutil.copyfile(filex.parent / "Summary.OUT", folder / "Summary.OUT")
    pack(experiments, target / "reports.zip", NUMERIC)
    if name.endswith("_phosphorus"):
        pack(experiments, target / "phosphorus.zip", PHOSPHORUS)


def csv_variant(reference: Path, name: str, crop: str) -> None:
    """Store a run with ``FMOPT = C`` (``crgro_csv/<name>``): see the README.

    ``reference`` is the folder in which DSSAT ran one experiment: its files, ``OUTPUT.LST``
    and every comma-separated file that DSSAT wrote (``csv.zip``).
    """
    target = DATA / "crgro_csv" / name
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    (filex,) = sorted(reference.glob(f"*.{crop}X"))
    for suffix in "XAT":
        source = filex.with_suffix(f".{crop}{suffix}")
        if source.is_file():
            shutil.copyfile(source, target / source.name)
    shutil.copyfile(reference / "OUTPUT.LST", target / "OUTPUT.LST")
    with ZipFile(target / "csv.zip", "x", compression=ZIP_LZMA) as archive:
        for report in sorted(reference.glob("*.csv")):
            archive.writestr(ZipInfo(report.name), report.read_bytes(), compress_type=ZIP_LZMA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("data", type=Path, nargs="?")
    parser.add_argument("genotype", type=Path, nargs="?")
    parser.add_argument("--crops", nargs="+")
    parser.add_argument("--variant", nargs=2, metavar=("NAME", "CROP"))
    parser.add_argument("--csv", nargs=2, metavar=("NAME", "CROP"))
    args = parser.parse_args()
    if args.variant:
        variant(args.reference, *args.variant)
        raise SystemExit
    if args.csv:
        csv_variant(args.reference, *args.csv)
        raise SystemExit
    crops = args.crops or sorted(
        p.name for p in args.reference.iterdir() if p.is_dir() and p.name not in ("SB", "CN")
    )
    collect(args.reference, args.data, args.genotype, crops)
