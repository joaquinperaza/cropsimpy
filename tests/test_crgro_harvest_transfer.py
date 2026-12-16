"""CROPGRO harvest residues and their transfer to CERES wheat in a Godwin sequence."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_century import BY_FOLDER, GENOTYPES, genotype, inputs

from cropsimpy.core.fortran import single
from cropsimpy.core.session import simulate_sequence
from cropsimpy.crops.crgro.harvest import hres_cgro
from cropsimpy.crops.crgro.state import State
from cropsimpy.soil.organic import SoilOrg


@pytest.mark.parametrize("rooted", [True, False])
def test_hres_cgro_with_nodules_and_phosphorus(rooted):
    """Compare with HRes_CGRO.for from DSSAT-CSM 4.8.6.4, compiled with gfortran.

    Q mode, N_ELEMS=2. Each row is dry matter, lignin, nitrogen and phosphorus
    (kg/ha), starting at the surface. With no root length, soil layers still
    receive the last day's senescence.
    """
    s = State(crop="SB", nlayr=3, iswnit="Y")
    s.dlayr[1:4] = map(single, [12.5, 17.5, 32.0])
    if rooted:
        s.rlv[1:4] = map(single, [0.032, 0.0115, 0.007])
    s.wtlf, s.stmwt, s.sdwt, s.shelwt = map(single, [41.23, 127.78, 312.54, 76.29])
    s.rtwt, s.dwnod = map(single, [45.689, 2.317])
    s.wtnlf, s.wtnst, s.wtnsd, s.wtnsh = map(single, [0.867, 0.771, 12.307, 0.682])
    s.wtnrt, s.wtnnod = map(single, [0.794, 0.0812])
    s.pliglf, s.pligst, s.pligsd, s.pligsh = map(single, [0.12, 0.151, 0.026, 0.149])
    s.pligrt, s.pligno = map(single, [0.095, 0.11])
    s.senesce_reswt[:4] = map(single, [0.92, 0.04, 0.21, 0.05])
    s.senesce_reslig[:4] = map(single, [0.18, 0.02, 0.025, 0.002])
    s.senesce_rese[:4] = map(single, [0.08, 0.0015, 0.006, 0.001])
    pp = SimpleNamespace(pconc_shut=0.0018, pconc_root=0.0013, pconc_shel=0.0021, pconc_seed=0.0042)
    senesce_p = list(map(single, [0.012, 0.0007, 0.0008, 0.0002]))
    hres_cgro(s, (0.86, 0.31), SimpleNamespace(pp=pp, senesce_p=senesce_p))

    actual = list(
        zip(s.harvres_reswt, s.harvres_reslig, s.harvres_rese, s.harvres_resp, strict=True)
    )
    assert actual[0] == (2367.544921875, 292.5009765625, 35.43199920654297, 5.550929069519043)
    if rooted:
        assert actual[1:4] == [
            (232.72584533691406, 2.247361421585083, 4.2436089515686035, 0.2885918915271759),
            (117.28006744384766, 1.1456410884857178, 2.1403110027313232, 0.1456456035375595),
            (130.3540802001953, 1.2493222951889038, 2.3765809535980225, 0.16141948103904724),
        ]
    else:
        assert actual[1:4] == list(
            zip(
                s.senesce_reswt[1:4],
                s.senesce_reslig[1:4],
                s.senesce_rese[1:4],
                senesce_p[1:4],
                strict=True,
            )
        )
    assert not any(any(row) for row in actual[4:])


def test_soybean_harvest_enters_wheat_godwin_pools_once(monkeypatch):
    """Check HARVRES before decomposition in a direct SB to WH rotation (MESOM=G)."""
    values = inputs(BY_FOLDER["ufga8201_century_sequence"])
    experiment = values["experiment"]
    experiment.treatments.pop(1)  # No intervening fallow.
    experiment.cultivars[0] = replace(
        experiment.cultivars[0], cr="SB", ingeno="IB0010", cname="Williams"
    )
    experiment.cultivars[1] = replace(
        experiment.cultivars[1], cr="WH", ingeno="IB0488", cname="Newton"
    )
    experiment.treatments[1].cu = 2
    monkeypatch.setitem(GENOTYPES, "SB", "SBGRO048")
    controls = experiment.simulation_controls[0]
    controls.general.nyers = 1
    controls.methods.photo = "L"
    controls.methods.mesom = "G"
    controls.options.symbi = "Y"

    # HRes_CGRO.for (gfortran) replay of the soybean harvest state, including
    # nodules and the final day's senescence. Layer 0 belongs to the mulch.
    mass = [
        580.447754,
        4.59419632,
        24.7336388,
        25.6664772,
        10.7354355,
        10.4504108,
        2.95336294,
        0.723329723,
        0.00186306797,
        0.0,
    ]
    nitrogen = [
        7.69058657,
        0.0461270213,
        0.248163685,
        0.257569462,
        0.107819907,
        0.104861379,
        0.0296204891,
        0.00725457072,
        0.0000186854741,
        0.0,
    ]
    initialize = SoilOrg._init_sequence
    transitions = []

    def observe(soil, mulch):
        transitions.append((soil.prev_crop, soil.crop))
        assert soil.harvres[:10] == pytest.approx(mass, rel=1e-6)
        assert soil.harvres_n[:10] == pytest.approx(nitrogen, rel=1e-6)
        old_mass = [mulch.mulchmass, *soil.fom[1:10]]
        old_n = [mulch.mulchn, *soil.fon[1:10]]
        initialize(soil, mulch)
        new_mass = [mulch.mulchmass, *soil.fom[1:10]]
        new_n = [mulch.mulchn, *soil.fon[1:10]]
        for layer in range(10):
            assert new_mass[layer] == pytest.approx(old_mass[layer] + mass[layer], rel=1e-6)
            assert new_n[layer] == pytest.approx(old_n[layer] + nitrogen[layer], rel=1e-6)

    monkeypatch.setattr(SoilOrg, "_init_sequence", observe)
    runs = simulate_sequence(
        experiment,
        weather=values["weather"],
        soil=next(iter(values["soils"].values())),
        genotypes=genotype,
        outputs={"Summary.OUT"},
    )
    assert [run.summary["CR"] for run in runs] == ["SB", "WH"]
    assert transitions == [("SB", "WH")]
