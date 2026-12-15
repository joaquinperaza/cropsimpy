"""Canola photoperiod response in CROPGRO's IPPHENOL and PHENOL."""

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro import Phenology, SeedbedLayer
from cropsimpy.management import Experiment


@pytest.mark.parametrize(
    "name,induction_to_flower,short_day_rate",
    [("NOTH1201", 23.5, 0.956), ("USOT0801", 40.0, 0.976)],
)
def test_long_days_accelerate_canola_flowering(name, induction_to_flower, short_day_rate):
    experiment = Experiment.from_filex(DATA / "canola" / name / f"{name}.CNX")
    model = Phenology.from_experiment(experiment, 1, genotype_dir=INPUTS)
    assert model.p.crop == "CN"
    assert model.p.phthrs[5] == induction_to_flower
    assert model.p.cldvar < model.p.csdvar == 16.0

    # With negative PPSEN a 12-hour day slows phases 4 and 5. Once 16 hours
    # are reached, development runs at the full rate. Pod set is day-neutral.
    layer = SeedbedLayer(10.0, 0.1, 0.2, 0.4, 20.0, 0.2)
    for hours, rate in [(12, single(short_day_rate)), (16, 1.0), (18, 1.0)]:
        model.rate(1, model.stages.yrplt, dayl=hours, tmin=20.0, tgro=[20.0] * 24, layers=[layer])
        assert model.fuday[4:7] == [rate, rate, 1.0]
