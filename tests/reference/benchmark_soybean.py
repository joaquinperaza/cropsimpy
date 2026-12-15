"""Measure the cost of explicit REAL rounding in Python's CROPGRO growth routines.

PYTHONPATH=/path/to/integrated-src python tests/reference/benchmark_soybean.py

This is a timing experiment, not a second simulator. In a scratch copy only,
instrument six Python kernels so real arithmetic goes through the project's
binary32 conversion. Keep integer indexing, the other modules, inputs, output
selection and treatment order unchanged. Do not time rewriting or imports.
"""

import argparse
import ast
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import cropsimpy
from cropsimpy.core.fortran import single

KERNELS = ("allocation", "balance", "growth", "reproductive", "root", "vegetative")
COUNTERS = {
    "das",
    "nveg0",
    "nr1",
    "nr2",
    "nr3",
    "nr5",
    "nr7",
    "yrnr1",
    "yrnr2",
    "nr1tim",
    "nr2tim",
    "nlayr",
    "l1",
    "yrdoy",
    "ndset",
    "nage",
    "ndleaf",
}
INDICES = {"npp", "i", "j", "l", "h", "NCOHORTS", "NL"}


class RealArithmetic(ast.NodeTransformer):
    """Wrap floating point arithmetic, preserving loop bounds and subscripts."""

    @staticmethod
    def rounded(node):
        return ast.Call(ast.Name("single", ast.Load()), [node], [])

    def visit_Subscript(self, node):
        return node

    def visit_Constant(self, node):
        if isinstance(node.value, float):
            node.value = single(node.value)
        return node

    def visit_BinOp(self, node):
        if (
            isinstance(node.op, ast.BitOr)
            or isinstance(node.left, ast.List)
            or isinstance(node.right, ast.List)
        ):
            return node
        real = any(
            isinstance(x, (ast.Div, ast.Subscript))
            or (isinstance(x, ast.Constant) and isinstance(x.value, float))
            or (isinstance(x, ast.Attribute) and x.attr not in COUNTERS)
            or (isinstance(x, ast.Name) and x.id not in INDICES)
            for x in ast.walk(node)
        )
        self.generic_visit(node)
        return self.rounded(node) if real else node

    def visit_Call(self, node):
        name = getattr(node.func, "id", "")
        if name in ("range", "timdif", "getattr"):
            return node
        self.generic_visit(node)
        if name in ("sqrt", "exp", "log", "tabex", "curv"):
            return self.rounded(node)
        if (
            name == "single"
            and isinstance(node.args[0], ast.Call)
            and getattr(node.args[0].func, "id", "") == "single"
        ):
            return node.args[0]
        return node


def instrument(source, folder):
    dest = folder / "cropsimpy"
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in KERNELS:
        path = dest / "crops/crgro" / (name + ".py")
        tree = RealArithmetic().visit(ast.parse(path.read_text(encoding="utf-8")))
        path.write_text(
            "from cropsimpy.core.fortran import single\n" + ast.unparse(tree) + "\n",
            encoding="utf-8",
        )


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
    inputs.run(exp, exp.treatments[0].n, 1)
    count = days = 0
    start = time.perf_counter()
    cpu = time.process_time()
    for path, exp in experiments:
        inputs.start_experiment(path)
        for run, trt in enumerate(exp.treatments, 1):
            result = inputs.run(exp, trt.n, run)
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


def benchmark(repeat):
    source = Path(cropsimpy.__file__).resolve().parent
    with TemporaryDirectory(prefix="soybean-benchmark-") as tmp:
        instrument(source, Path(tmp))
        cases = [("mixed", source.parent), ("explicit_real", tmp)]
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
            {"python": sys.version, "kernels": KERNELS, "times": times, "median_seconds": medians},
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.measure:
        measure()
    else:
        benchmark(args.repeat)
