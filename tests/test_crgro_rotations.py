"""CERES–CROPGRO sequences against DSSAT-CSM 4.8.6.4 (mode Q, treatment 1).

The two *_Summary.OUT tables are the original Summary.OUT columns and rows
from the Gainesville CENTURY sequence with PHOTO=L and cultivar 3 substituted
for the 1983 maize as below. The treatment names are unchanged. The daily
reference values are from SoilTemp.OUT, Mulch.OUT, SOMLITC.OUT and SOMLITN.OUT.
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from reference.validate_soybean import difference
from test_century import BY_FOLDER, GENOTYPES, genotype, inputs

from cropsimpy.core.session import simulate_sequence
from cropsimpy.core.simulation import Land
from cropsimpy.crops.crgro.harvest import hres_cgro
from cropsimpy.crops.crgro.state import State
from cropsimpy.io.out import read_summary_text

REFERENCE = BY_FOLDER["ufga8201_century_sequence"]
CULTIVARS = {"SB": ("IB0010", "Williams"), "CN": ("CA0001", "Invigor5440")}


def rotation(monkeypatch, crop, method="D", first=False, fallow=True):
    values = inputs(REFERENCE)
    experiment = values["experiment"]
    ingeno, name = CULTIVARS[crop]
    monkeypatch.setitem(GENOTYPES, crop, f"{crop}GRO048")
    experiment.cultivars.append(
        replace(experiment.cultivars[0], level=3, cr=crop, ingeno=ingeno, cname=name)
    )
    experiment.treatments[0 if first else 2].cu = 3
    methods = experiment.simulation_controls[0].methods
    methods.photo = "L"
    methods.metmp = method
    if not fallow:
        experiment.treatments.pop(1)
    return simulate_sequence(
        experiment,
        weather=values["weather"],
        soil=next(iter(values["soils"].values())),
        genotypes=genotype,
        outputs={"Summary.OUT", "SoilTemp.OUT", "Mulch.OUT", "SOMLITC.OUT", "SOMLITN.OUT"},
    )


@pytest.mark.parametrize(
    "crop, temperatures, mulch, litter_c, litter_n",
    [("SB", (27.7, 27.6, 23.4), 1562, 588, 11.38), ("CN", (26.0, 25.9, 22.1), 214, 65, 2.29)],
)
def test_mixed_sequence_matches_dssat(monkeypatch, crop, temperatures, mulch, litter_c, litter_n):
    runs = rotation(monkeypatch, crop)
    assert [r.summary["CR"] for r in runs] == ["MZ", "FA", crop, "MZ"]
    assert sum(len(r.soil_temperature) for r in runs) == 867
    reference = read_summary_text(REFERENCE.path / f"{crop}_Summary.OUT")
    for run, row in zip(runs, reference, strict=True):
        assert len(row) == 99
        for code, printed in row.items():
            actual = run.summary[code]
            assert difference(printed, actual, code)[0] == "match", (run.run, code, printed, actual)

    # The two transitions out of and back into CERES. The residues are present
    # already at DAS=0, before the first day of evaporation and decomposition.
    for run, expected in ((runs[2], (14.1, 14.1, 16.4)), (runs[3], temperatures)):
        day = run.soil_temperature[0]
        assert [day[k] for k in ("TS0D", "TS1D", "TS9D")] == pytest.approx(expected, abs=0.05)
    maize = runs[3]
    assert maize.mulch[0]["DAS"] == 0
    assert maize.mulch[0]["MWAD"] == mulch
    assert maize.som_carbon[0]["LC0D"] == litter_c
    assert maize.som_nitrogen[0]["LN0D"] == pytest.approx(litter_n, abs=0.005)


@pytest.mark.parametrize(
    "crop, method, first", [("SB", "D", False), ("CN", "R", True), ("SB", "E", True)]
)
def test_direct_switch_retains_soil_temperature(monkeypatch, crop, method, first):
    carry_over = Land._carry_over
    transitions = []

    def observe(land, previous, carry):
        carry_over(land, previous, carry)
        if not carry:
            return
        old, new = previous.spam.stemp, land.spam.stemp
        assert new.cumdpt == old.cumdpt == 1800.0
        assert land.weathr is previous.weathr
        saved = ("x2_avg", "ndays", "wetday") if method == "E" else ("atot", "hday")
        for field in ("st", "srftemp", "tma", "dsmid", "tdl", *saved):
            assert getattr(new, field) == getattr(old, field)
        transitions.append((previous.crop_code, land.crop_code))

    monkeypatch.setattr(Land, "_carry_over", observe)
    rotation(monkeypatch, crop, method, first, fallow=False)
    pair = (crop, "MZ") if first else ("MZ", crop)
    assert transitions == [pair, pair[::-1]]


def test_harvest_fractions_nodules_and_last_day_senescence():
    """Exercise the parts of HRes_CGRO absent in the two sequences (SYMBI=N, PHOSP=N)."""
    s = State(nlayr=2, iswnit="Y")
    s.wtlf, s.stmwt, s.sdwt, s.shelwt = 2.0, 4.0, 8.0, 1.0
    s.wtnlf, s.wtnst, s.wtnsd, s.wtnsh = 0.125, 0.25, 0.5, 0.0625
    s.pliglf = s.pligst = 0.25
    s.pligsd = s.pligsh = 0.125
    s.rtwt, s.dwnod = 3.0, 1.0
    s.wtnrt, s.wtnnod = 0.125, 0.375
    s.pligrt, s.pligno = 0.125, 0.25
    s.rlv[1:3], s.dlayr[1:3] = [1.0, 1.5], [10.0, 20.0]
    s.senesce_reswt[:3] = [1.0, 2.0, 3.0]
    s.senesce_rese[1] = 0.0625
    s.senesce_reslig[0] = 0.5
    pp = SimpleNamespace(pconc_shut=0.125, pconc_seed=0.25, pconc_shel=0.0625, pconc_root=0.125)
    phosphorus = SimpleNamespace(pp=pp, senesce_p=[0.0, 0.0, 0.25])
    hres_cgro(s, (0.75, 0.5), phosphorus)
    assert s.harvres_reswt[:3] == [61.0, 12.0, 33.0]
    assert s.harvres_rese[:3] == [3.75, 1.3125, 3.75]
    assert s.harvres_reslig[:3] == [11.75, 0.15625, 0.46875]
    assert s.harvres_resp[:3] == [9.375, 0.9375, 3.0625]
