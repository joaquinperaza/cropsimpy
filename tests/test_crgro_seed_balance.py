"""Carbon left for vegetative N demand when seeds and pods use all available C."""

import pytest
from conftest import DATA, arguments

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult


@pytest.mark.parametrize("treatment", [1, 2])
def test_reproductive_carbon_exhaustion_leaves_no_old_or_new_n_demand(treatment):
    # DEMAND.for, DSSAT-CSM 4.8.6.4, IUAM9702 on simulation day 99.
    # Adding the two costs in double precision can leave either sign of
    # residue when the seed and shell allocation consumes the whole supply.
    land = Land(
        **arguments(
            DATA / "soybean/IUAM9702/IUAM9702.SBX",
            treatment,
            ["soybean/Weather/IUAM9702.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for _ in range(99):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
    s = land.crop.state
    c = s.demand
    assert s.das == 99
    assert s.xfrt == 1.0 and c.cdmsd > 0.0 and c.cdmsh > 0.0
    assert single(c.cavtot) == single(s.cdmrep)
    assert c.cdmveg == c.cnold == 0.0
    assert s.ndmveg == s.ndmold == 0.0
    assert s.ndmtot == s.ndmrep
