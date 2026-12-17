"""CROPGRO's saved state between FileX treatments in DSSAT mode A."""

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.model import Crgro
from cropsimpy.management import Experiment


@pytest.mark.parametrize(
    "name, residuals",
    [
        ("GAGR0201", ("sdnpl", "ndmold")),
        ("LUGO9102", ("crussh", "gdmsd", "cdmrep")),
    ],
)
def test_saved_variables_until_emergence(monkeypatch, name, residuals):
    # In DSSAT-CSM 4.8.6.4 the values saved at the end of treatment 4
    # are still present on every pre-emergence day of treatment 5.
    filex = DATA / "soybean" / name / f"{name}.SBX"
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    experiment = Experiment.from_filex(filex)
    inputs.run(experiment, 4)
    old = inputs.session.land.crop.state
    keys = ("wtnew", "rnitp", "xfrt", "grrat1", *residuals)
    saved = {field: getattr(old, field) for field in keys}
    assert all(saved.values())

    integrate = Crgro.integr
    checked = []

    def observe(crop, day):
        integrate(crop, day)
        state = crop.state
        if day.das < state.nveg0:
            assert {field: getattr(state, field) for field in keys} == saved
            assert state.xlai == state.wtlf == state.wcrlf == state.wtnlf == 0.0
            checked.append(day.das)
        elif day.das == state.nveg0:
            assert checked[-1] == day.das - 1
            assert state.sdnpl != old.sdnpl
            assert state.xlai > 0.0

    monkeypatch.setattr(Crgro, "integr", observe)
    inputs.run(experiment, 5)
    assert checked
    assert inputs.session.land.crop.state.nveg0 == checked[-1] + 1


def test_seed_composition_is_retained_until_sdcomp(monkeypatch):
    """POTCAR and POTLIP enter AGRSD2 from emergence through the first pod day."""
    filex = DATA / "soybean" / "UFGA7902" / "UFGA7902.SBX"
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    experiment = Experiment.from_filex(filex)
    inputs.run(experiment, 1)
    previous = inputs.session.land.crop.state
    saved = previous.potcar, previous.potlip
    assert all(saved)

    integrate = Crgro.integr
    trace = {}

    def observe(crop, day):
        integrate(crop, day)
        s = crop.state
        trace[day.das] = (s.potcar, s.potlip), s.agrsd2

    monkeypatch.setattr(Crgro, "integr", observe)
    inputs.run(experiment, 2)
    state = inputs.session.land.crop.state
    # DSSAT-CSM 4.8.6.4, mode A. The second treatment emerges on DAS 9,
    # reaches NR2 on DAS 50 and first calls SDCOMP on DAS 51.
    assert (state.nveg0, state.nr2) == (9, 50)
    assert all(trace[day][0] == saved for day in range(1, state.nr2 + 1))
    assert single(trace[9][1]) == single(2.12242889)
    assert trace[51][0] != saved
