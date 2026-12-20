"""Harvest carryover in mixed crop rotations."""

from datetime import date

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.session import Session
from cropsimpy.crops.crgro.harvest import harvest_residues
from cropsimpy.crops.crgro.state import State
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management.experiment import Experiment, Harvest, HarvestEvent
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.climate import Climate


@pytest.mark.parametrize("nitrogen", ["Y", "N"])
def test_soybean_harvest_residues_include_uncollected_litter(nitrogen):
    state = State(
        nlayr=2,
        iswnit=nitrogen,
        wtlf=3.0,
        stmwt=8.0,
        sdwt=20.0,
        shelwt=2.0,
        pliglf=0.1,
        pligst=0.2,
        pligsd=0.05,
        pligsh=0.15,
        rtwt=6.0,
        dwnod=2.0,
        pligrt=0.1,
        pligno=0.2,
        wtnrt=0.3,
        wtnnod=0.1,
    )
    state.dlayr[1:3] = [10.0, 30.0]
    state.rlv[1:3] = [2.0, 2.0]
    state.senesce_reswt[:3] = [1.0, 2.0, 3.0]
    state.senesce_reslig[:3] = [0.1, 0.2, 0.3]

    harvest_residues(state, (0.75, 0.5))

    assert state.harvres_reswt[:3] == pytest.approx([126.0, 22.0, 63.0])
    assert state.harvres_reslig[:3] == pytest.approx([15.1, 0.45, 1.05])
    assert state.harvres_rese[1:3] == ([1.0, 3.0] if nitrogen == "Y" else [0.0, 0.0])
    assert state.senesce_reswt[:3] == [1.0, 2.0, 3.0]


def test_repeated_wheat_cover_returns_residues_on_the_shifted_harvest_date():
    experiment = Experiment.from_filex(DATA / "roro7401_seasons_w" / "RORO7401.WHX")
    experiment.treatment(1).mh = 1
    experiment.harvests = [Harvest(1, [HarvestEvent(hdate=date(1975, 5, 1), hbpc=20.0)])]
    experiment.simulation_control(1).management.harvs = "R"
    cultivar = Cultivar.from_cul(INPUTS / "WHCER048.CUL", experiment.cultivar(1).ingeno)
    session = Session("Q", ["Summary.OUT"])
    for harvest in (1975121, 1976121):
        session.run(
            experiment,
            1,
            climate=Climate.from_cli(INPUTS / "RORO.CLI"),
            soil=Soil.from_sol(INPUTS / "SOIL.SOL", experiment.field(1).id_soil),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco(INPUTS / "WHCER048.ECO", cultivar.eco),
            species=Species.from_spe(INPUTS / "WHCER048.SPE"),
        )
        # Ending the season in management alone would leave the following crop no mulch.
        assert session.land.plant.cscer.state.yearharf == harvest
        assert session.land.plant.harvested
        assert session.land.plant.harvres[0] > 0.0
