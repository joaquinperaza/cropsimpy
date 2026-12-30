"""CERES wheat in sequences and mixed sessions with DSSAT-CSM 4.8.6.4."""

from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS, arguments

from cropsimpy.core.fortran import nint, single
from cropsimpy.core.session import Session
from cropsimpy.crops.cscer.integrate import _distribute_reserves, _per_area
from cropsimpy.crops.cscer.model import Cscer
from cropsimpy.crops.cscer.saved import carry_over
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.csuts import yvalxy
from cropsimpy.crops.plant import Plant
from cropsimpy.soil.soildyn import SoilProp


def test_wheat_co2_response_on_day_159_of_2021():
    # Interpolating the slope first changes CARBO, then the root mass on day 162.
    x = [0.0, 330.0, 440.0, -99.0]
    y = [0.0, 1.0, single(1.08), -99.0]
    co2fp = yvalxy(x, y, single(415.82))
    # All other assimilation factors are one. Compare CER_Integrate's CARBO.
    assert single(single(0.000658043136) * co2fp) == single(6.99114695e-4)


def test_root_depth_at_the_bottom_of_the_profile_on_day_287_of_2002():
    # DS(NLAYR) and DLAYR after SOILDYN updated the organic matter in this profile.
    soil = SoilProp()
    soil.nlayr = 8
    soil.dlayr[1:9] = map(single, [5.11907959, 10, 15, 15, 15, 30.0166302, 30.0039883, 30])
    soil.ds[8] = single(150.139709)
    layers = Plant._cscer_layers(SimpleNamespace(soilprop=soil))
    state = State()
    state.nlayr = soil.nlayr
    assert layers.depmax == soil.ds[8]
    Cscer.update_soil(SimpleNamespace(state=state), layers)
    assert state.depmax == single(150.139709)

    # Standalone Cscer users can supply layer thicknesses alone.
    layers.depmax = None
    Cscer.update_soil(SimpleNamespace(state=state), layers)
    assert state.depmax == single(150.139709)


def test_intervening_maize_preserves_the_wheat_module_only_within_its_session():
    # CER_First_Trans_m is saved for the program lifetime. Neither maize nor
    # the next CER_Init resets wheat's cold hardening and shoot partition.
    def wheat():
        return arguments(
            DATA / "ksas8101_experiment" / "KSAS8101.WHX",
            3,
            ("KSAS8101.WTH", "KSAS8201.WTH"),
            "SOIL.SOL",
            "WHCER048",
        )

    session = Session("A", outputs={"PlantGro.OUT"})
    (first,) = session.run(**wheat())
    session.run(**arguments(INPUTS / "UFGA8201.MZX", 1, ("UFGA8201.WTH",), "MZ.SOL", "MZCER048"))
    (after_maize,) = session.run(**wheat())
    (independent,) = Session("A", outputs={"PlantGro.OUT"}).run(**wheat())

    def initial(result):
        row = result.daily[0]
        return round(row["TKILL"], 1), round(row["PTFD"], 2)

    assert initial(first) == initial(independent) == (-6.0, 0.0)
    assert initial(after_maize) == (-9.7, 0.98)


def test_specific_leaf_area_of_a_crop_with_almost_no_leaves():
    # CER_Output computes SLAOUT with more than 1e-6 g of leaves only, and clears it only with
    # an SLA of zero or less: the lines between have that of the last one, of any run.
    state = State()
    state.lshfr = state.senla = state.llrswt = 0.0
    state.lfwt, state.pla, state.sla = single(0.5), 100.0, 200.0
    crop = SimpleNamespace(state=state)
    assert Cscer.daily_output(crop)["SLAD"] == 200.0
    state.lfwt, state.pla, state.sla = single(5.0e-7), single(1.0e-4), 200.0
    assert Cscer.daily_output(crop)["SLAD"] == 200.0
    assert carry_over(state, State()).slaout == 200.0
    state.sla = -99.0
    assert Cscer.daily_output(crop)["SLAD"] == -99.0


def test_the_first_leaf_area_change_of_a_session_is_that_of_all_its_wheats():
    # CER_Init reads SLACF only when LAWCF is not above zero, and nothing clears it.
    old, new = State(), State()
    old.lawcf, new.lawcf = single(0.01), single(0.02)
    assert carry_over(old, new).lawcf == single(0.01)


@pytest.mark.parametrize(
    "lfwt,rswt,stwt,chwt,pltpop,cumdu,llrswt,swad",
    [
        pytest.param(
            0.945075273513794,
            1.2628934383392334,
            1.058990240097046,
            0.2728891372680664,
            270.0,
            1385.412841796875,
            0.16320817172527313,
            5224.5,
            id="UYLETM22-2009312",
        ),
        pytest.param(
            0.6549558639526367,
            0.2717680037021637,
            0.05824093148112297,
            0.0,
            150.0,
            356.98272705078125,
            0.029144426807761192,
            775.5,
            id="UYLESM33-2007236",
        ),
    ],
)
def test_wheat_leaf_reserves_and_stem_weight(lfwt, rswt, stwt, chwt, pltpop, cumdu, llrswt, swad):
    # Exact REAL values traced in CER_Integrate and CER_Output. Dividing
    # CUMDU by the stage duration first lowers both printed SWADs by 1 kg/ha.
    state = State()
    state.pd[1:5] = [400.0, 285.0, 190.0, 200.0]
    state.lshfr, state.rsclx = single(0.33), single(0.2)
    state.lfwt, state.rswt, state.stwt, state.chwt = lfwt, rswt, stwt, chwt
    state.pltpop, state.cumdu = pltpop, cumdu
    _distribute_reserves(state)
    assert state.llrswt == llrswt
    _per_area(state)
    row = Cscer.daily_output(SimpleNamespace(state=state))
    assert row["SWAD"] == swad
    assert nint(row["SWAD"]) == int(swad) + 1
