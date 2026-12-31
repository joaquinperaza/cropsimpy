"""Rye (``RY``, ``RYCER048``) on the CERES wheat and barley model against DSSAT-CSM v4.8.6.4.

DSSAT-CSM gives rye to ``CSCER``, which has lines of its own for wheat and for barley only. The
six experiments that DSSAT distributes, the other cultivars of ``RYCER048.CUL``, sessions with
wheat and barley, the run modes and two rotations are cases of ``test_session_controls.py``
(``rye_*``, ``forecast_of_rye`` and ``rotation_of_*rye*``), which compares every file that DSSAT
leaves. Here are the runs that DSSAT-CSM stops, and what tells rye from the other two crops. The
numbers are those of ``dscsm048 CSCER048 A JKBG1101.RYX``.
"""

import re

import pytest
from conftest import INPUTS
from test_session_controls import CASES
from test_uncommon_options import inputs

from cropsimpy.core.session import Session
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.codes import DSSAT_MODEL_CROPS, PORTED_MODEL_CROPS
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.plant import crop_model
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CASE = CASES / "rye_of_braunschweig_in_2011"
ECOTYPES = INPUTS / "RYCER048.ECO"


def arguments(treatment=1):
    return inputs(CASE, treatment, "JKBG1101.RYX", "JKBG1101", "CSCER048")


def ecotype_without(tmp_path, name: str) -> Ecotype:
    """The ecotype of the experiment (JKWR10) with -99 in a column of ``RYCER048.ECO``."""
    lines = ECOTYPES.read_text(encoding="latin-1").splitlines()
    head = next(line for line in lines if line.startswith("@ECO#"))
    end = re.search(rf" +{name}(?= |$)", head).end()
    at = next(n for n, line in enumerate(lines) if line.startswith("JKWR10"))
    lines[at] = lines[at][: end - 6] + "   -99" + lines[at][end:]
    path = tmp_path / ECOTYPES.name
    path.write_text("\n".join(lines) + "\n", encoding="latin-1")
    return Ecotype.from_eco(path, "JKWR10")


def test_rye_is_a_crop_of_cscer_only():
    assert "RY" in PORTED_MODEL_CROPS["CSCER"]
    assert [model for model, crops in DSSAT_MODEL_CROPS.items() if "RY" in crops] == ["CSCER"]
    assert crop_model("RY") == crop_model("RY", "CSCER048") == "CSCER"
    # CROPSIM has wheat and barley, not rye: MODELN, and the model of the crop (DSSATPRO)
    assert crop_model("RY", "CSCRP048") == "CSCER"


def test_the_experiment_runs_from_its_files():
    """The run of the documentation: the files that DSSAT distributes, read one by one."""
    experiment = Experiment.from_filex(INPUTS / "JKBG1101.RYX")
    cultivar = Cultivar.from_cul(INPUTS / "RYCER048.CUL", experiment.cultivar(1).ingeno)
    found = {}
    for treatment in (1, 2):
        result = simulate(
            experiment,
            treatment,
            weather=Weather.from_wth(INPUTS / "BSJK1001.WTH", INPUTS / "BSJK1101.WTH"),
            soil=Soil.from_sol(INPUTS / "JK.SOL", "JKSTBG0001"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco(ECOTYPES, cultivar.eco),
            species=Species.from_spe(INPUTS / "RYCER048.SPE"),
        )
        found[treatment] = [
            round(result.summary[code]) for code in ("ADAP", "MDAP", "CWAM", "HWAM")
        ]
    assert found == EXPERIMENT


# ADAP, MDAP, CWAM and HWAM of Summary.OUT: the severe drought, harvested on its date before
# the maturity, and the well watered crop of 2011
EXPERIMENT = {1: [231, -99, 8321, 3745], 2: [231, 295, 30145, 9970]}


def test_a_rye_without_its_first_phase_has_no_default_duration(tmp_path):
    """``CER_Init`` gives P1 of the original CERES to wheat (400 PHINT/95) and to barley only.

    With -99 the first phase of rye has no duration: the crop reaches no anthesis or maturity
    and is harvested with what it grew by then, without grain. DSSAT-CSM: 209 kg/ha on the
    harvest that it reports in 2010347.
    """
    kw = arguments() | {"ecotype": ecotype_without(tmp_path, "P1")}
    (result,) = Session("A", outputs=["Summary.OUT"]).run(**kw)
    summary = result.summary
    assert [round(summary[code]) for code in ("ADAT", "MDAT", "HDAT")] == [-99, -99, 2010347]
    assert [round(summary[code]) for code in ("CWAM", "HWAM")] == [209, 0]


def test_a_rye_without_a_lag_phase_stops_as_in_dssat(tmp_path):
    """``Lag phase duration <= 0.0!``: ``CER_Init`` stops, whatever the crop."""
    kw = arguments() | {"ecotype": ecotype_without(tmp_path, "P4")}
    with pytest.raises(ValueError, match="lag phase of grain growth has no duration"):
        Session("A", outputs=["Summary.OUT"]).run(**kw)


@pytest.mark.parametrize("option", ["phosp", "potas"])
def test_phosphorus_and_potassium_stop_as_in_dssat(option):
    """``IPSIM`` stops a rye with PHOSP or POTAS = Y: CSCER has neither model."""
    kw = arguments()
    for controls in kw["experiment"].simulation_controls:
        setattr(controls.options, option, "Y")
    with pytest.raises(ValueError, match="not enabled for the crop model CSCER: DSSAT-CSM"):
        Session("A", outputs=["Summary.OUT"]).run(**kw)


def test_a_start_at_emergence_without_its_date_stops_as_in_dssat():
    """``START`` E plants the crop on ``EDATE``, which the experiments of rye do not have.

    The input module writes no planting date and ``CER_Init`` stops reading it: ``No planting
    date,day,or year!``. It is so for the wheat and the barley of ``CSCER`` too.
    """
    kw = arguments()
    for controls in kw["experiment"].simulation_controls:
        controls.general.start = "E"
    with pytest.raises(ValueError, match="No planting date,day,or year!"):
        Session("A", outputs=["Summary.OUT"]).run(**kw)
