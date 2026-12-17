"""Measure the coupled soybean model on the 189 treatments after one warm-up run.

PYTHONPATH=src python tests/reference/benchmark_soybean.py --repeat 3
Use --baseline-src to alternate with the src directory of an earlier checkout.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import cropsimpy


def measure():
    if __package__:
        from .validate_soybean import DEFAULT_GENOTYPES, Experiment, Inputs
    else:
        from validate_soybean import DEFAULT_GENOTYPES, Experiment, Inputs

    files = sorted((DEFAULT_GENOTYPES.parent / "soybean").glob("*/*.SBX"))
    experiments = [(path, Experiment.from_filex(path)) for path in files]
    inputs = Inputs(DEFAULT_GENOTYPES / "soybean", DEFAULT_GENOTYPES)
    first, exp = experiments[0]
    inputs.start_experiment(first)
    inputs.run(exp, exp.treatments[0].n)
    count = days = 0
    start = time.perf_counter()
    cpu = time.process_time()
    for path, exp in experiments:
        inputs.start_experiment(path)
        for trt in exp.treatments:
            result = inputs.run(exp, trt.n)
            days += len(result.daily)
            count += 1
    report = {
        "wall": time.perf_counter() - start,
        "cpu": time.process_time() - cpu,
        "runs": count,
        "days": days,
    }
    if count != 189:
        raise ValueError(f"unexpected treatment count {count}")
    print(json.dumps(report))


def benchmark(repeat, baseline_src=None):
    cases = [("current", Path(cropsimpy.__file__).resolve().parent.parent)]
    if baseline_src is not None:
        if not (baseline_src / "cropsimpy").is_dir():
            raise ValueError("expected the src directory of a cropsimpy checkout")
        cases.append(("baseline", baseline_src.resolve()))
    times = {name: [] for name, _ in cases}
    for _ in range(repeat):
        for name, folder in cases:
            log = subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), "--measure"],
                env=dict(os.environ, PYTHONPATH=str(folder)),
                text=True,
            )
            sample = json.loads(log)
            print(name, sample, file=sys.stderr, flush=True)
            times[name].append(sample)
        cases.reverse()
    medians = {
        name: {key: statistics.median(row[key] for row in runs) for key in ("wall", "cpu")}
        for name, runs in times.items()
    }
    print(
        json.dumps(
            {"python": sys.version, "times": times, "median_seconds": medians},
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--baseline-src", type=Path)
    args = parser.parse_args()
    if args.measure:
        measure()
    else:
        benchmark(args.repeat, args.baseline_src)
