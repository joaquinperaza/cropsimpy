"""Potential CERES-Sorghum development against every CSKU8201 and ITSA1415 treatment."""

import gzip
from collections import defaultdict

import pytest
from conftest import DATA, INPUTS

from cropsimpy.crops import sgcer
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather

REFERENCE = DATA / "sgcer_phenology"


@pytest.mark.parametrize(
    ("name", "files", "treatments", "days"),
    [
        ("CSKU8201", ["CSKU8201.WTH"], 3, 366),
        ("ITSA1415", ["SMKO1401.WTH", "SMKO1501.WTH"], 16, 1992),
    ],
)
def test_potential_from_experiment(name, files, treatments, days):
    experiment = Experiment.from_filex(INPUTS / f"{name}.SGX")
    weather = Weather.from_wth(*(INPUTS / filename for filename in files))
    daily = defaultdict(list)
    with gzip.open(REFERENCE / "potential_daily.txt.gz", "rt") as records:
        next(records)
        for row in records:
            stem, number, values = row.strip().split(maxsplit=2)
            if stem == name:
                daily[int(number)].append(values)
    dates = {}
    for row in (REFERENCE / "potential_dates.txt").read_text().splitlines()[1:]:
        stem, number, *values = row.split()
        if stem == name:
            dates[int(number)] = tuple(map(int, values))

    assert len(dates) == len(daily) == treatments
    assert sum(map(len, daily.values())) == days
    for number in range(1, treatments + 1):
        run = sgcer.inputs_from_experiment(experiment, number, genotype_dir=INPUTS)
        run.iswwat = run.iswnit = run.iswpho = "N"
        result = sgcer.potential_phenology(run, weather)
        assert result.cropstatus == 1
        actual = (result.stgdoy[7], result.stgdoy[9], result.isdate, result.mdate)
        assert actual == dates[number], number
        for day, reference in zip(result.daily, daily[number], strict=True):
            assert f"{day.yrdoy} {day.xn:.1f} {day.gstd} {day.dtt:.2f}" == reference, number
