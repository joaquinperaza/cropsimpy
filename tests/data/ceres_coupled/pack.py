"""Pack the daily and summary columns printed by reference DSSAT-CSM 4.8.6.4.

Usage and the directory layout are documented in tests/data/README.md.
This tool does not import a crop model or calculate any reference values.
"""

import gzip
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from cropsimpy.io.out import read_out_text, read_summary_text

FILES = (
    "PlantGro",
    "PlantN",
    "PlantP",
    "SoilWat",
    "SoilNi",
    "SoilPi",
    "SoilTemp",
    "ET",
    "FloodW",
    "FloodN",
)
DEST = Path(__file__).parent


def summary(row):
    fields = list(row)
    return {name: row[name] for name in fields[fields.index("SDAT") :]}


def tables(folder):
    return {
        name: read_out_text(folder / f"{name}.OUT")
        for name in FILES
        if (folder / f"{name}.OUT").is_file()
    }


def compact(table):
    _, _, columns, records = table
    return [" ".join(columns), *(" ".join(row[key] for key in columns) for row in records)]


def write(path, data):
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("ascii")
    path.write_bytes(gzip.compress(raw, mtime=0))


def pack_outputs(source):
    for path in sorted(source.glob("*_base/Summary.OUT")):
        experiment = path.parent.name.removesuffix("_base")
        batch = tables(path.parent)
        treatments = []
        for i, row in enumerate(read_summary_text(path)):
            n = int(row["TRNO"])
            assert n == i + 1
            folder = source / f"{experiment}_C{n}"
            (single,) = read_summary_text(folder / "Summary.OUT")
            assert single["TRNO"] == row["TRNO"]
            one = tables(folder)
            assert one.keys() == batch.keys()
            individual = {name: compact(records[0]) for name, records in one.items()}
            group = {name: compact(records[i]) for name, records in batch.items()}
            # Store the batch's own data only for files that differ between modes.
            changed = {name: data for name, data in group.items() if individual[name] != data}
            treatments.append(
                {"C": summary(single), "A": summary(row), "daily": individual, "batch": changed}
            )
        write(DEST / f"{experiment}.json.gz", treatments)
    for path in sorted(source.glob("*_base/*.OSU")):
        series = []
        for row in read_summary_text(path):
            series.append(
                {
                    k: row[k]
                    for k in (
                        "TRNO",
                        "SDAT",
                        "PDAT",
                        "EDAT",
                        "ADAT",
                        "MDAT",
                        "HDAT",
                        "CWAM",
                        "HWAM",
                        "HWAH",
                        "ETCM",
                        "EPCM",
                        "ESCM",
                        "PRCM",
                        "IRCM",
                        "ROCM",
                        "DRCM",
                        "NUCM",
                        "CNAM",
                        "GNAM",
                        "CRST",
                    )
                }
            )
        write(DEST / f"{path.stem}.json.gz", series)


def pack_weather(weather):
    with ZipFile(DEST / "seasons.zip", "w") as archive:
        for station, start, stop in (("ITHY", 1975, 1997), ("UAFD", 1974, 2003)):
            for year in range(start, stop + 1):
                name = f"{station}{year % 100:02d}01.WTH"
                archive.writestr(
                    ZipInfo(name), (weather / name).read_bytes(), compress_type=ZIP_DEFLATED
                )


if __name__ == "__main__":
    pack_outputs(Path(sys.argv[1]))
    pack_weather(Path(sys.argv[2]))
