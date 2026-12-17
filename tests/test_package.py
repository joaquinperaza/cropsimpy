import tomllib
from pathlib import Path

import cropsimpy
from cropsimpy import Phase
from cropsimpy.core import phases


def test_version_matches_pyproject():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with pyproject.open("rb") as f:
        declared = tomllib.load(f)["project"]["version"]

    assert cropsimpy.__version__ == declared == "0.0.4"


def test_phase_is_exported_from_the_package():
    assert Phase is phases.Phase


def test_phase_values_match_dssat_csm():
    assert [(phase.name, phase.value) for phase in Phase] == [
        ("RUNINIT", 1),
        ("SEASINIT", 2),
        ("RATE", 3),
        ("INTEGR", 4),
        ("OUTPUT", 5),
        ("SEASEND", 6),
        ("ENDRUN", 7),
    ]


def test_phases_compare_in_the_order_they_run():
    assert (
        Phase.RUNINIT
        < Phase.SEASINIT
        < Phase.RATE
        < Phase.INTEGR
        < Phase.OUTPUT
        < Phase.SEASEND
        < Phase.ENDRUN
    )
