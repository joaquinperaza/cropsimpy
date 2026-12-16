"""Check the coupled CROPGRO run or isolate the crop with DSSAT driver inputs.

Run with PYTHONPATH=src python tests/reference/crgro_interface.py TRACE_DIRECTORY.
The default compares a regular simulation after integration. With --isolated the
soil and weather records drive the crop twice daily. Neither test sets any
internal crop state from a reference output.
"""

import argparse
import gzip
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from validate_soybean import DEFAULT_GENOTYPES, Experiment, Inputs

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult
from cropsimpy.crops.crgro.model import Crgro

RATE = ["dlayr", "ll", "dul", "sat", "st", "sw"]
INTEGR = ["dlayr", "dul", "ll", "sat", "wr", "kg2ppm", "sw", "st", "nh4", "no3", "ds", "spi_avail"]
WEATHER = ["dayl", "tmin", "tavg", "tday", "par", "co2", "ozon7"]
DAILY = [
    "nveg0",
    "nr1",
    "nr2",
    "dtx",
    "tdumx",
    "vstage",
    "drpp",
    "swfac",
    "turfac",
    "wtnew",
    "rnitp",
    "sdnpl",
    "potcar",
    "potlip",
    "wcrlf",
    "wcrst",
    "wcrrt",
    "wcrsh",
    "wnrlf",
    "wnrst",
    "wnrrt",
    "wnrsh",
    "wtnlf",
    "wtnst",
    "wtnrt",
    "wtnsh",
    "wtnsd",
    "rtdep",
    "nfixn",
    "wrdotn",
    "wtnfx",
    "trnu",
    "ctonod",
    "ndmrep",
    "ngrsd",
    "ngrsh",
    "dwnod",
    "xlai",
    "topwt",
    "sdwt",
    "seedno",
    "podno",
    "agrsd2",
]
FLOWER = ("pntim", "flwn")
POD = ("phtim", "sheln", "sdno", "wtshe", "wtsd", "supde", "avtem")


def new_crop(inputs, experiment, run, previous):
    treatment = experiment.treatments[run - 1]
    field = experiment.field(treatment.fl)
    date = experiment.simulation_control(treatment.sm).general.sdate
    if date is None:
        date = experiment.planting(treatment.mp).pdate
    cultivar, ecotype = inputs.genotype(experiment.cultivar(treatment.cu).ingeno)
    land = Land(
        experiment=experiment,
        treatment=treatment.n,
        run=run,
        weather=inputs.weather(field.wsta, date.year),
        soil=inputs.soil(field.id_soil),
        cultivar=cultivar,
        ecotype=ecotype,
        species=inputs.species,
        **inputs.options,
    )
    land.run(Phase.SEASINIT, SimulationResult())
    if previous is not None:
        land.crop.carry_over(previous)
    return land.crop


def read_days(stream):
    """Require paired RATE/INTEGR inputs, optional PODS, then end-of-day state."""

    def record(line):
        tag, n, day, date, *values = line.split()
        return tag, (int(n), int(day), int(date)), [single(float(v)) for v in values]

    for line in stream:
        tag, key, r = record(line)
        assert tag == "R", key
        tag, k, i = record(next(stream))
        assert tag == "I" and k == key and i[0] == r[0], key
        tag, k, outputs = record(next(stream))
        pods = None
        if tag == "P":
            assert k == key
            pods = outputs
            tag, k, outputs = record(next(stream))
        assert tag == "F" and k == key, key
        yield key, r, i, pods, dict(zip(DAILY, outputs, strict=True))


def set_profile(crop, day, fields, data):
    profile = crop.setup.soilprop
    assert len(data) == profile.nlayr * len(fields)
    for index, name in enumerate(fields):
        values = data[index :: len(fields)]
        if name in ("sw", "st", "nh4", "no3", "spi_avail"):
            setattr(day, name, [0.0, *values] + [0.0] * (20 - profile.nlayr))
        else:
            # At the interface SOILPROP is a Fortran array, updated in place.
            getattr(profile, name)[1 : profile.nlayr + 1] = values


def setup(folder):
    name = folder.name
    data = DEFAULT_GENOTYPES.parent
    code, crop_name = ("CN", "canola") if (data / "canola" / name).exists() else ("SB", "soybean")
    filex = data / crop_name / name / f"{name}.{code}X"
    exp = Experiment.from_filex(filex)
    inputs = Inputs(DEFAULT_GENOTYPES / crop_name, DEFAULT_GENOTYPES, code)
    inputs.start_experiment(filex)
    return name, inputs, exp


def check_day(name, key, crop, pods, outputs, counts):
    _, das, _ = key
    s = crop.state
    counts["days"] += 1

    def check(
        field,
        actual,
        ref,
    ):
        if single(actual) != ref:
            raise AssertionError((name, key, field, actual, ref))
        counts["values"] += 1

    for field, ref in outputs.items():
        check(field, getattr(s, field), ref)
    assert (pods is not None) == (das >= s.nr1), (name, key)
    if pods is None:
        return
    counts["reproductive"] += 1
    nf, np = int(pods[0]) + 1, int(pods[1]) + 1
    assert nf == das - s.nr1 + 1 and np == max(1, das - s.nr2 + 1)
    check("pgnpod", s.pods.pgnpod, pods[2])
    check("navpod", s.pods.navpod, pods[3])
    offset = 4
    for size, fields in ((nf, FLOWER), (np, POD)):
        for j in range(1, size + 1):
            for field in fields:
                target = s.pods if field in ("avtem", "supde") else s
                if fields is FLOWER or das >= s.nr2:
                    check(f"{field}[{j}]", getattr(target, field)[j], pods[offset])
                offset += 1
    assert offset == len(pods)


def coupled(folder):
    """Ignore the recorded inputs and observe each normal mode-A integration."""
    name, inputs, exp = setup(folder)
    counts = Counter()
    integrate = Crgro.integr
    with gzip.open(folder / "interface.txt.gz", "rt", encoding="ascii") as stream:
        days = read_days(stream)

        def observe(crop, day):
            integrate(crop, day)
            key, _, _, pods, outputs = next(days)
            assert key == (run, day.das, day.yrdoy), (name, key, day.das, day.yrdoy)
            check_day(name, key, crop, pods, outputs, counts)

        with patch.object(Crgro, "integr", observe):
            for run, treatment in enumerate(exp.treatments, 1):
                inputs.run(exp, treatment.n)
                counts["runs"] += 1
        assert next(days, None) is None, name
    return counts


def isolated(folder):
    """Supply only the two sets of external drivers for each day."""
    name, inputs, exp = setup(folder)
    counts = Counter()
    crop = None
    last_run = last_day = 0
    with gzip.open(folder / "interface.txt.gz", "rt", encoding="ascii") as stream:
        for key, r, i, pods, outputs in read_days(stream):
            run, das, date = key
            if run != last_run:
                assert run == last_run + 1
                crop = new_crop(inputs, exp, run, crop)
                last_run, last_day = run, das - 1
                assert date == crop.setup.yrplt, (key, crop.setup.yrplt)
                counts["runs"] += 1
            assert das == last_day + 1 and crop.setup.soilprop.nlayr == i[0]
            last_day = das
            day = SimpleNamespace(
                das=das,
                yrdoy=date,
                yrend=-99,
                eop=r[1],
                trwup=r[2],
                weather=SimpleNamespace(**dict(zip(WEATHER, i[1:8], strict=True))),
                tgro=[0.0, *i[11:35]],
                tgroav=i[8],
                pg=i[9],
                agefac=i[10],
            )
            set_profile(crop, day, RATE, r[3:])
            crop.rate(day)
            set_profile(crop, day, INTEGR, i[35:])
            crop.integr(day)
            check_day(name, key, crop, pods, outputs, counts)
    assert last_run == len(exp.treatments)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--isolated",
        action="store_true",
        help="use reference weather and soil at the crop interface",
    )
    args = parser.parse_args()
    evaluate = isolated if args.isolated else coupled
    cases = sorted(p.parent for p in args.traces.glob("*/interface.txt.gz"))
    if not cases:
        parser.error("no CROPGRO trace files")
    total = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for path, result in zip(cases, pool.map(evaluate, cases), strict=True):
            print(path.name, dict(result), flush=True)
            total.update(result)
    print("TOTAL", dict(total))
