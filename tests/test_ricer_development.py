"""Validate RI_PHENOL from a real treatment, weather and daily soil and crop inputs."""

import gzip
from dataclasses import replace

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import single
from cropsimpy.crops.ricer import DevelopmentDay, develop, initialize, inputs_from_experiment
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather
from cropsimpy.weather._real import daylen_real, twilight_real

REF = DATA / "ricer_establishment"


def _season(method="T"):
    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    inputs = inputs_from_experiment(experiment, 4, genotype_dir=INPUTS)
    inputs.planting = replace(inputs.planting, plme=method)
    return initialize(inputs)


def _trace(variant="phenol"):
    weather = Weather.from_wth(INPUTS / "DTSP8501.WTH")
    with gzip.open(REF / f"{variant}.txt.gz", "rt") as stream:
        for line in stream:
            before = line.split()
            after = next(stream).split()
            yrdoy = int(before[0])
            record = weather.day(from_yrdoy(yrdoy))
            day = DevelopmentDay(
                yrdoy=yrdoy,
                agefac=float(before[1]),
                biomas=float(before[2]),
                dayl=daylen_real(yrdoy % 1000, weather.lat)[0],
                leafno=int(before[4]),
                nstres=float(before[5]),
                srad=single(record.srad),
                tgrogrn=float(before[9]),
                tilno=float(before[10]),
                tmax=single(record.tmax),
                tmin=single(record.tmin),
                twilen=twilight_real(yrdoy % 1000, weather.lat),
                bunded=before[15] == "T",
                lai=float(before[16]),
                eop=float(before[18]),
                trwup=float(before[19]),
                flood=float(before[20]),
            )
            yield day, before, after


@pytest.mark.parametrize(
    "variant,days,maturity",
    [
        ("phenol", 95, 1985340),
        ("temperature", 107, 1985352),
        ("dry", 99, 1985344),
        ("seed", 106, 1985351),
        ("nursery", 108, 1985353),
        ("pregerminated", 103, 1985348),
    ],
)
def test_dtsp8502_daily_fortran_phenology(variant, days, maturity):
    method = {"seed": "S", "nursery": "N", "pregerminated": "P"}.get(variant, "T")
    s = _season(method)
    if variant == "temperature":
        s.thot, s.tcldp, s.tcldf = 26.0, 29.0, 24.0
    count = 0
    for day, before, after in _trace(variant):
        assert s.plants == single(float(before[17]))
        layers = [single(float(value)) for value in before[21:]]
        n = len(layers) // 3
        assert n == 6
        develop(
            s, day, dlayr=[0, *layers[:n]], ll=[0, *layers[n : 2 * n]], sw=[0, *layers[2 * n :]]
        )
        count += 1
        assert s.istage == int(after[0]), day.yrdoy
        assert s.ndat == int(after[1]), day.yrdoy
        assert s.new_phase == (after[2] == "T"), day.yrdoy
        assert s.stgdoy[1:] == list(map(int, after[10:30])), day.yrdoy
        assert s.si3[1:] == [single(float(value)) for value in after[30:36]], day.yrdoy
        names = [
            "phefac",
            "swfac",
            "turfac",
            "dtt",
            "sumdtt",
            "cumdtt",
            "p1",
            "xstage",
            "seedfrac",
            "vegfrac",
            "wstres",
            "p3",
            "p4",
            "strcold",
            "strheat",
            "stressw",
            "fertile",
            "tsgrwt",
        ]
        values = [before[6], before[8], before[14], *after[3:10], *after[36:44]]
        for code, expected in zip(names, values, strict=True):
            assert getattr(s, code) == single(float(expected)), (day.yrdoy, code)
        assert s.emat == int(after[44])
        assert s.mdate == int(after[45])
    assert count == days
    assert s.istage == 20 and s.mdate == maturity


def test_cold_nights_delay_panicle_initiation():
    s = _season()
    day, _, _ = next(_trace())
    develop(s, day)
    s.istage = 2
    s.sind = 1.0
    s.phase_init()
    cool = replace(day, yrdoy=1985247, leafno=11, tmax=20, tmin=10, twilen=11)
    develop(s, cool)
    assert s.istage == 2 and s.idur1 == 0
    warm = replace(cool, tmax=24, tmin=13)
    develop(s, replace(warm, yrdoy=1985248))
    assert s.istage == 2 and s.idur1 == 1
    develop(s, replace(warm, yrdoy=1985249))
    assert s.istage == 2 and s.pi_tf
    develop(s, replace(cool, yrdoy=1985250))
    assert s.istage == 3 and s.stgdoy[2] == 1985250


def test_crop_failure_at_heading():
    s = _season()
    for day, _, _ in _trace():
        if day.yrdoy == 1985308:
            develop(s, replace(day, biomas=0.0))
            break
        develop(s, day)
    assert s.istage == 6 and s.stgdoy[3] == 1985308
    assert s.plants == 0 and not s.tf_gro
    assert s.stgdoy[4:6] == [9999999, 9999999]


def test_leaf_area_can_end_main_stem_grain_fill_early():
    s = _season()
    for day, _, _ in _trace():
        if s.istage == 5:
            develop(s, replace(day, lai=0.0))
            break
        develop(s, day)
    assert s.ism == 1 and s.stgdoy[5] == 1985316
    assert s.sumdtt < single(single(0.90) * s.p5)
    assert not s.new_phase
