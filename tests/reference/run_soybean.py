"""Run the 36 soybean experiments from inputs alone, without reference outputs.

From the checkout use PYTHONPATH=/path/to/staged-src python tests/reference/run_soybean.py
--out /path/to/results. Use --experiment CLMO8501 to run a single experiment.
"""

import argparse
import csv
from pathlib import Path

from cropsimpy.management import Experiment

if __package__:
    from .validate_soybean import DEFAULT_GENOTYPES, Inputs
else:
    from validate_soybean import DEFAULT_GENOTYPES, Inputs

FIELDS = (
    "PDAT",
    "EDAT",
    "ADAT",
    "MDAT",
    "HDAT",
    "CRST",
    "CWAM",
    "HWAM",
    "HWAH",
    "PWAM",
    "BWAH",
    "HWUM",
    "H#AM",
    "H#UM",
    "LAIX",
    "HIAM",
    "CNAM",
    "GNAM",
    "NFXM",
    "NUCM",
)
DAILY = ("YEAR", "DOY", "DAS", "DAP", "GSTD", "LAID", "CWAD", "GWAD", "RWAD", "RDPD")


def run(out: Path, experiment: str | None = None) -> int:
    """Keep DSSAT treatment order and start a fresh session for each experiment."""
    inputs = Inputs(DEFAULT_GENOTYPES / "soybean", DEFAULT_GENOTYPES)
    cases = sorted((DEFAULT_GENOTYPES.parent / "soybean").glob("*/*.SBX"))
    if experiment:
        cases = [p for p in cases if p.stem == experiment]
    if not cases:
        raise ValueError(f"No soybean experiments found for {experiment!r}")
    out.mkdir(exist_ok=True, parents=True)
    count = 0
    with (
        (out / "summary.csv").open("w", newline="", encoding="utf-8") as season,
        (out / "growth.csv").open("w", newline="", encoding="utf-8") as growth,
    ):
        summaries, days = csv.writer(season), csv.writer(growth)
        summaries.writerow(("experiment", "treatment", *FIELDS))
        days.writerow(("experiment", "treatment", *DAILY))
        for filex in cases:
            exp = Experiment.from_filex(filex)
            inputs.start_experiment(filex)
            for position, trt in enumerate(exp.treatments, 1):
                result = inputs.run(exp, trt.n, position)
                key = filex.stem, trt.n
                summaries.writerow((*key, *(result.summary[name] for name in FIELDS)))
                for record in result.daily:
                    days.writerow((*key, *(record[name] for name in DAILY)))
                count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--experiment", type=str.upper)
    args = parser.parse_args()
    print(f"{run(args.out, args.experiment)} treatments completed")
