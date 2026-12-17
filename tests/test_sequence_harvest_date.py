"""Reported wheat harvests in sequences, against DSSAT-CSM 4.8.6.4 in mode Q.

Use the Gainesville CENTURY sequence with its first maize replaced by Newton wheat,
cut on day 120 each year. Repeat either that component alone or wheat followed by
a fallow through day 30 of the next year. The references are HDAT and CWAM from
Summary.OUT and the surface mulch MWAD at DAS=0 from Mulch.OUT.
"""

from dataclasses import replace
from datetime import date

import pytest
from test_century import BY_FOLDER, genotype, inputs

from cropsimpy.core.session import simulate_sequence
from cropsimpy.management.experiment import Harvest


@pytest.mark.parametrize(
    "fallow, biomass, surface_mulch",
    [
        (False, [1309, 2105, 1678], [0, 1199, 388]),
        (True, [1309, 0, 2188, 0, 1767], [0, 1199, 134, 1950, 129]),
    ],
)
def test_reported_harvest_in_successive_years(fallow, biomass, surface_mulch):
    values = inputs(BY_FOLDER["ufga8201_century_sequence"])
    experiment = values["experiment"]
    experiment.treatments = experiment.treatments[: (2 if fallow else 1)]
    experiment.cultivars[0] = replace(
        experiment.cultivars[0], cr="WH", ingeno="IB0488", cname="Newton"
    )
    planting = experiment.planting(1)
    planting.ppop = planting.ppoe = 150.0
    planting.plrs, planting.pldp = 20.0, 4.0
    experiment.treatments[0].mh = 1
    experiment.simulation_controls[0].management.harvs = "R"
    cut = experiment.harvest(1).events[0]
    if fallow:
        experiment.treatments[1].mh = 2
        end = replace(cut, hdate=date(1983, 1, 30))
        experiment.harvests.append(Harvest(level=2, events=[end]))
    cut.hdate, cut.hbpc = date(1982, 4, 30), 20.0

    runs = simulate_sequence(
        experiment,
        weather=values["weather"],
        soil=next(iter(values["soils"].values())),
        genotypes=genotype,
        outputs={"Summary.OUT", "Mulch.OUT"},
    )
    # AUTHAR ends both wheat sequences on the same dates. CER_Init derives its harvest
    # year from the year when this component starts. Without the fallow it starts in
    # the preceding year, so CSCER misses the second cut and returns no harvest residue.
    wheat = [run for run in runs if run.summary["CR"] == "WH"]
    assert [run.summary["HDAT"] for run in wheat] == [1982120, 1983120, 1984120]
    assert all(run.mulch[0]["DAS"] == 0 for run in runs)
    assert [run.mulch[0]["MWAD"] for run in runs] == surface_mulch
    assert [round(run.summary["CWAM"]) for run in runs] == biomass
