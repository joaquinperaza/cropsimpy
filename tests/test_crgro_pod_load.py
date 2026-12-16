"""Seed demand at the transition to full pod load in CROPGRO."""

import pytest
from conftest import DATA, arguments

from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult


def test_carbon_limited_pod_set_and_subsequent_shell_demand():
    """Trace of PODS and DEMAND from DSSAT-CSM 4.8.6.4, NCRM8701 treatment 8."""
    land = Land(
        **arguments(
            DATA / "soybean/NCRM8701/NCRM8701.SBX",
            8,
            ["soybean/Weather/NCRM8701.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 194):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        s = land.crop.state
        if das == 190:
            assert s.pods.triggr == 0
        if das == 191:
            assert s.pods.triggr == 1
            assert s.pods.navpod == 2.0**-30
            assert s.sheln[s.pods.nr2tim + 1] == pytest.approx(1.76613287e-6, abs=1e-12)
        land.run(Phase.OUTPUT, result)
    # The cohort need not contribute much mass to affect the next non-empty
    # cohort's demand. Skipping it raises GDMSH from 1.546 to 1.800 g/m2.
    assert s.demand.gdmsh == pytest.approx(1.54557025, abs=5e-6)
    assert s.ndmrep == pytest.approx(0.102605477, abs=2e-7)


def test_first_shell_supply_at_seed_set():
    """DSSAT-CSM 4.8.6.4, PARA1801 treatment 12, PODS and DEMAND trace."""
    land = Land(
        **arguments(
            DATA / "soybean/PARA1801/PARA1801.SBX",
            12,
            ["soybean/Weather/PARA1801.WTH"],
            "soybean/Soil/BR.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 131):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        s = land.crop.state
        if das == 125:
            assert s.sheln[32] > 0.0
            assert s.pods.supde[32] == 0.0
        if das == 126:
            assert s.pods.navpod == 2.0**-24
            assert s.sheln[32] > 0.0
        land.run(Phase.OUTPUT, result)
    # A surviving shell changes ADDSHL in the next DEMAND call. Aborting
    # the entire cohort would raise GDMSH to 4.927 g/m2 on day 130.
    assert s.demand.addshl == pytest.approx(3.05990e-7, rel=1e-5)
    assert s.demand.gdmsh == pytest.approx(1.3296247e-5, rel=1e-5)


def test_first_carbon_shortfall_with_fixed_n():
    """DSSAT-CSM 4.8.6.4, LQBR1905 treatment 7, PODS and DEMAND trace."""
    land = Land(
        **arguments(
            DATA / "soybean/LQBR1905/LQBR1905.SBX",
            7,
            ["soybean/Weather/PIR21801.WTH", "soybean/Weather/PIR21901.WTH"],
            "soybean/Soil/BR.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 124):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        s = land.crop.state
        if das == 120:
            assert s.pods.cumsig == 1.0
        if das == 121:
            assert s.pods.triggr == 0
            assert s.pods.navpod == 2.0**-24
            assert s.sheln[s.pods.nr2tim + 1] == pytest.approx(9.65485888e-5, rel=1e-6)
        land.run(Phase.OUTPUT, result)
    # Without that cohort, demand is 20.068 g/m2 on day 123 and fixation
    # increases from 7.5 to 8.3 kg N/ha/day.
    assert s.demand.gdmsh == pytest.approx(15.64621735, abs=2e-5)
    assert s.nfixn * 10.0 == pytest.approx(7.476, abs=0.001)


def test_carbon_exhaustion_after_seed_composition_changes():
    """DSSAT-CSM 4.8.6.4, LUGO9501 treatment 12, PODS and DEMAND trace."""
    land = Land(
        **arguments(
            DATA / "soybean/LUGO9501/LUGO9501.SBX",
            12,
            ["soybean/Weather/LUGO9501.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 135):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        s = land.crop.state
        if das == 132:
            assert s.podcomp.nrsd < 1.0 < s.podcomp.crsd2
            assert s.podcomp.dmsdc < s.podcomp.dmsdn
            assert s.pods.pgnpod == 0.0
            assert s.sheln[s.pods.nr2tim + 1] == 0.0
        land.run(Phase.OUTPUT, result)
    assert s.demand.gdmsh == pytest.approx(2.3018165, rel=1e-5)
    assert s.nfixn == pytest.approx(0.2035520, abs=5.0e-7)


def test_pod_set_when_carbon_and_nitrogen_limit_growth_together():
    """UFGW8801 mode A. A false pod on DAS 94 lowers N fixation on DAS 96."""
    land = Land(
        **arguments(
            DATA / "soybean/UFGW8801/UFGW8801.SBX",
            1,
            ["soybean/Weather/UFGW8801.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 97):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        s = land.crop.state
        if das == 94:
            assert s.pods.nr2tim + 1 == 29
            assert s.pods.crsd < 1.0 and s.pods.nrsd <= 1.0
            assert s.pods.pgnpod == s.sheln[29] == 0.0
        land.run(Phase.OUTPUT, result)
    assert s.ndmrep == pytest.approx(0.9089769721, abs=5e-6)
    assert s.nfixn * 10.0 == pytest.approx(5.1207602024, abs=2e-5)
