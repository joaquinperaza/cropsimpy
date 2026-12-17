"""CROPGRO and SPAM at the same dates in DSSAT-CSM 4.8.6.4.

The assertions use unformatted REAL values recorded after PODS, CROPGRO
and SPAM INTEGR. Run the original FileX from its first day without any
external daily state, including through the very small resource remainders.
"""

from conftest import DATA, arguments

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult


def _season(name: str, treatment: int, station: str, last_day: int):
    land = Land(
        **arguments(
            DATA / "soybean" / name / f"{name}.SBX",
            treatment,
            [f"soybean/Weather/{station}.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, last_day + 1):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        yield das, land.crop.state, land.spam
        land.run(Phase.OUTPUT, result)


def test_no_new_cohort_when_seed_filling_exhausts_carbon():
    """UFGW8801 T1. A false 29th cohort changes the N demand two days later."""
    for das, s, et in _season("UFGW8801", 1, "UFGW8801", 96):
        if das == 6:
            assert s.nveg0 == das
            assert (s.wcrlf, s.wnrlf, s.wcrrt, s.wnrrt) == tuple(
                map(single, (0.0492082722, 0.0499375798, 0.0578169301, 0.0086773634))
            )
        elif das == 48:
            assert s.nr1 == das
            assert s.flwn[1] == single(87.4786072)
            assert (s.wcrrt, s.wnrrt) == (single(1.79335916), single(0.219840884))
        elif das == 66:
            assert s.nr2 == das
            assert s.sheln[1] == single(28.0727196)
        elif das == 94:
            assert s.pods.nr2tim == 28
            assert s.pods.pgnpod == 0.0
            assert s.pods.navpod == single(0.00168591738)
            assert s.sheln[29] == 0.0
            assert (s.wcrsh, s.wnrsh) == (single(4.4970541), single(2.38337183))
            # SPAM integrates each flux separately. With leaf photosynthesis
            # EVAP is reset to ES after ETPHOT, even when mulch evaporated.
            assert (et.ceo, et.cep, et.ces, et.cem, et.cevap, et.cet) == tuple(
                map(single, (503.488434, 219.352005, 108.3937, 0.851355255, 108.3937, 327.745728))
            )
        elif das == 96:
            assert s.nfixn == single(0.512076020)
            assert s.wrdotn == 0.0


def test_partial_shell_supply_survives_until_seed_set():
    """UFGA7801 T2. The day-81 N remainder keeps part of cohort 16 alive."""
    for das, s, et in _season("UFGA7801", 2, "UFGA7801", 88):
        if das == 81:
            assert s.pods.nleft == 2.0**-30
            assert s.pods.supde[16] == single(5.69696716e-8)
            assert s.sheln[16] == single(41.0859604)
            assert (et.eop, et.ep) == (single(4.96082211), single(2.05026364))
        elif das == 88:
            assert s.pods.supde[16] == single(7.12120984e-9)
            assert s.sheln[16] == single(4.87636214e-7)
            assert s.sdno[16] == single(9.75272428e-7)
            assert s.nfixn == single(0.0288017299)


def test_reproductive_budget_preserves_root_advance():
    """UFGA7902 T3. Residual N feeds a small but positive root growth rate."""
    for das, s, et in _season("UFGA7902", 3, "UFGA7901", 62):
        if das == 62:
            assert (et.eop, et.trwup) == (single(4.04954529), single(0.189990640))
            assert (et.cep, et.ces) == (single(89.0790558), single(50.1675453))
            assert s.nfixn == single(0.0620608144)
            assert s.wrdotn == single(1.56234171e-6)
            assert s.rtdep == single(113.363937)
