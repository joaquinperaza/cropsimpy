"""Focused checks of CENTURY's organic P pathways, including DSSAT's Fortran conventions."""

import pytest

from cropsimpy.core.fortran import NL, single
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.management.experiment import InitialConditions
from cropsimpy.soil.century.century import Century
from cropsimpy.soil.century.decomposition import immoblimit_c
from cropsimpy.soil.century.init import kg2ppm_single, soilcnpinit_c
from cropsimpy.soil.century.outputs import SoilPoBalC, somlitp_line
from cropsimpy.soil.century.phosphorus import PFlows, _Flow, sominit_p
from cropsimpy.soil.century.residues import incorpor_c
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.pbalance import SoilPBalSum
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.soilpi_init import HedleyFractions, HedleyLayer


def century(layers=1, *, pcr="MZ", iswpho="Y", hedley=None):
    soil = SoilProp()
    soil.nlayr = layers
    for layer in range(1, layers + 1):
        soil.dlayr[layer] = 10.0
        soil.ds[layer] = layer * 10.0
        soil.bd[layer] = 1.0
        soil.ph[layer] = 6.0
        soil.oc[layer] = 1.0
        soil.soillayertype[layer] = "HIGHLYWEATHERED  "
    initial = InitialConditions(level=1, pcr=pcr)
    return Century(soil, "MZ", initial, iswnit="Y", iswpho=iswpho, hedley=hedley)


@pytest.mark.parametrize(
    ("met", "struct", "lignin", "microbes", "demand"),
    [
        # IMM and MNR of the flows of a layer, and IMMSUMNET(L,P), as DSSAT-CSM had them on three
        # days of a peanut season
        (
            (1.60489835e-05, 3.56857709e-06), (2.36957135e-06, 1.16869739e-06),
            (2.37401935e-07, 4.06974891e-07), (5.06376475e-03, 3.15659232e-02), 1.35117070e-05,
        ),
        (
            (1.31304969e-05, 2.91036849e-06), (1.95882353e-06, 9.62478794e-07),
            (1.95510040e-07, 3.35160394e-07), (5.68336248e-03, 3.48542035e-02), 1.10768233e-05,
        ),
        (
            (6.86579915e-06, 1.44348542e-06), (1.91918662e-06, 8.85972725e-07),
            (1.79964161e-07, 3.08509470e-07), (1.42965429e-02, 6.12974688e-02), 6.32698266e-06,
        ),
    ],
)  # fmt: skip
def test_the_flows_of_the_structural_litter_are_added_term_by_term(
    met, struct, lignin, microbes, demand
):
    flows = PFlows.__new__(PFlows)
    for name, values in (("met", met), ("struct", struct), ("lignin", lignin),
                         ("to_stable", (0.0, 0.0)), ("to_microbes", microbes)):  # fmt: skip
        setattr(flows, name, _Flow((0.0, *map(single, values))))
    assert flows.demand == single(demand)


def test_measured_organic_p_split_and_cp_bounds():
    c = century(3)
    c.soilprop.orgp[1:4] = [0.0, 100.0, 900.0]
    c.som1c[1:4] = [300.0] * 3
    c.som2c[1:4] = [8000.0] * 3
    c.som3c[1:4] = [4000.0] * 3
    sominit_p(c, kg2ppm_single(c.soilprop))
    # At 1 kg/ha per ppm, bounds are C/(150,30) for SOM1 and C/(400,100) for SOM23.
    assert c.som1e_p[1:4] == pytest.approx([2.0, 3.0, 10.0])
    assert c.som23e_p[1:4] == pytest.approx([30.0, 97.0, 120.0])
    assert c.soilprop.orgp[1:4] == pytest.approx([32.0, 100.0, 130.0])


def test_grass_residue_and_total_phosphorus_limit():
    c = century(pcr="BM")
    c.som1c[1], c.som2c[1] = 300.0, 9000.0
    c.soilprop.orgp[1], c.soilprop.totp[1] = 120.0, 80.0
    sominit_p(c, kg2ppm_single(c.soilprop))
    assert c.som1e_p[1] == pytest.approx(0.06 * 80.0)
    assert c.ssome_p[1] == pytest.approx(80.0)


def test_hedley_fumigation_and_missing_layer_fallback():
    h = HedleyFractions(
        layers=[
            HedleyLayer(10.0, pfumi=6.0),
            HedleyLayer(20.0, ptotl=1000.0),
        ]
    )
    c = century(2, iswpho="H", hedley=h)
    c.som1c[1:3] = [300.0, 300.0]
    c.som2c[1:3] = [15000.0, 15000.0]
    sominit_p(c, kg2ppm_single(c.soilprop))
    # PFUMI measured in the first layer, otherwise 0.5% of PTOTL for maize.
    assert c.som1e_p[1:3] == pytest.approx([6.0, 5.0])
    assert c.ssome_p[1:3] == pytest.approx([125.5, 125.5])
    h.layers[1].ptotl = None
    c.soilprop.orgp[1:3] = [100.0, 110.0]
    sominit_p(c, kg2ppm_single(c.soilprop))
    assert c.som1e_p[1:3] == pytest.approx([3.0, 3.3])


def test_the_file_of_hedley_data_has_the_name_of_the_experiment():
    # IPHEDL: "Error in Hedley fractionation data file, HESP5106.SGH."
    c = century(iswpho="H")
    c.control.filex = "HESP5106SG"
    with collect(MessageLog(c.control)) as log:
        sominit_p(c, kg2ppm_single(c.soilprop))
    assert log.messages[0].errkey == "IPHEDL"
    assert log.messages[0].lines[0].endswith("data file, HESP5106.SGH.")


def test_labile_p_limits_carbon_and_nitrogen_together():
    c = century()
    c.aminrl[1] = 10.0
    c.aminrl_p[1] = 0.01
    c.metabc[1] = 100.0
    c.metabe_p[1] = 0.10
    c.cfmets1[1] = 10.0
    c.efmets1[1] = 1.0
    ratio = 150.0 - 6.0 * 0.01
    demand = 10.0 / ratio - 0.01
    factor = 0.01 / demand
    immoblimit_c(c)
    assert c.imm_p[1] == pytest.approx(0.01)
    assert c.cfmets1[1] == pytest.approx(10.0 * factor)
    assert c.efmets1[1] == pytest.approx(factor)
    assert c.dltmetabe_p[1] + c.dltsom1e_p[1] == pytest.approx(c.imm_p[1])


def test_som1_to_stable_returns_transfer_but_not_local_mineralization():
    c = century()
    c.som1c[1], c.som1e_p[1] = 300.0, 10.0
    c.cfs1s2[1], c.cfs1s3[1], c.co2fs1[1] = 2.0, 1.0, 4.0
    c.aminrl_p[1] = 20.0
    flux = PFlows(c, 1)
    # MNRS1S23 belongs to SOMDEC_C and is absent from its arguments in DSSAT 4.8.6.4.
    assert flux.to_stable.ef == pytest.approx(0.03)
    assert flux.to_stable.mnr == 0.0
    immoblimit_c(c)
    assert c.dltsom1e_p[1] == pytest.approx(-0.03)
    assert c.dltsom23e_p[1] == pytest.approx(0.03)
    assert c.mnr_p[1] == 0.0


def test_senescence_threshold_preserves_cumulative_phosphorus():
    c = century()
    mass, n, p, lig = ([0.0] * (NL + 1) for _ in range(4))
    mass[:2], n[:2], p[:2] = [10.0, 5.0], [0.1, 0.05], [0.02, 1.0e-5]
    c.senesadd.seasinit("MZ")
    c.senesadd.rate(c, "MZ", mass, lig, n, Mulch(), p)
    assert c.sensum == 15.0
    assert c.cumsenp == pytest.approx(0.02001)
    assert c.dltmetabe_p[0] + c.dltstruce_p[0] == pytest.approx(0.02)
    assert c.dltmetabe_p[1] == c.dltstruce_p[1] == 0.0


def test_harvest_residue_and_partial_incorporation_conserve_p():
    c = century(2)
    c.control.run, c.control.rnmode = 2, "Q"
    c.harvres.reswt[0] = 250.0
    c.harvres.rese[0] = 3.0
    # In a sequence the default C:P ratio for a residue without P is 100.
    soilcnpinit_c(c, Mulch())
    assert c.metabe_p[0] + c.struce_p[0] == pytest.approx(1.0)
    c.som1e_p[0] = 3.0
    incorpor_c(c, mixdep=15.0, mixpct=75.0)
    changes = [c.dltmetabe_p[i] + c.dltstruce_p[i] + c.dltsom1e_p[i] for i in range(3)]
    assert changes == pytest.approx([-3.0, 2.0, 1.0])


def test_profile_outputs_aggregate_deep_layers_and_report_senescence_a_day_later():
    c = century(6)
    c.som1e_p[:7] = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    c.som23e_p[1:7] = [10.0] * 6
    c.tsomlit_c(Mulch())
    row = somlitp_line(c, 0.0, 2004001, 0)
    assert row["SP5+D"] == 33.0
    assert row["S23P+D"] == 20.0
    assert row["SPS20D"] == 26.0
    assert row["SPS40D"] == 29.0
    assert row["SOPD"] == 88.0
    balance = SoilPoBalC(True, SoilPBalSum())
    balance.seasinit(c, 2004001)
    balance.output(c, 0.0, 2004001, 1, 0.25)
    c.metabe_p[0] += 0.25
    c.tsomlit_c(Mulch())
    balance.output(c, 0.0, 2004002, 2, 0.25)
    assert [r["SENESP"] for r in balance.daily] == [0.0, 0.0, 0.25]
    assert balance.daily[-1]["CUMUL."] == 0.0
    assert balance.daily[0]["DOY"] == 365


def test_fully_incorporated_initial_residues_need_no_surface_pool():
    c = century(2)
    c.initial.icres = 1000.0
    c.initial.icrip = 100.0
    c.initial.icrid = 20.0
    c.initial.icren = 1.1
    c.initial.icrep = 0.32
    c.control.yrsim = 2004001
    c.soilprop.sasc[1:3] = [0.8, 0.8]
    c.soilprop.kg2ppm[1:3] = [1.0, 1.0]
    c.soilprop.clay[1:3] = [25.0, 25.0]
    c.soilprop.sand[1:3] = [25.0, 25.0]
    c.seasinit(Mulch(), 2004001)
    assert c.lite_p[:3] == pytest.approx([0.0, 1.6, 1.6])
