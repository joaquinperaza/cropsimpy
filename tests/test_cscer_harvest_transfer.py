"""Daily and harvest transfers from the CERES wheat/barley interface."""

from types import SimpleNamespace

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.plant import Plant


@pytest.mark.parametrize(
    "harvested, last_day, carbon, residue_c, lignin, residue_lig, dry_matter, total_lig",
    [
        # Day 182 in 2000, daily senescence. Rounding after division by
        # a double-precision 0.40 would change the surface mulch on day 184.
        (False, False, 1.04584861, 0.0, 0.261462152, 0.0, 2.61462140, 0.261462152),
        # Day 336, harvest. Include root senescence and harvest residues together.
        (True, True, 0.0570109002, 59.4430008, 0.0142527251, 14.8607492, 148.750031, 14.8750019),
        # The same senescence on a last day that is not a harvest of the crop model (the
        # weather ends, or the management ends the season): YREND = YRDOY in the interface.
        (False, True, 1.04584861, 0.0, 0.261462152, 0.0, 2.61462140, 0.261462152),
    ],
)
def test_cscer_transfer_matches_real(
    harvested, last_day, carbon, residue_c, lignin, residue_lig, dry_matter, total_lig
):
    """DSSAT-CSM 4.8.6.4, UYLETM12 rainfed Yw, first wheat in mode Q.

    The input and output values are the arguments and results of the
    CSCERES_Interface.for INTEGR loop. Supply the completed crop state
    to isolate the transfer from the preceding growth calculations.
    """
    layer = 1 if harvested else 0
    state = State()
    state.sencalg[layer], state.rescalg[layer] = map(single, (carbon, residue_c))
    state.senlgalg[layer], state.reslgalg[layer] = map(single, (lignin, residue_lig))
    plant = SimpleNamespace(
        soilprop=SimpleNamespace(nlayr=1),
        cscer=SimpleNamespace(state=state, integrate=lambda: None, harvested=harvested),
        iswwat="N",
        fixcanht=False,
        senesce=[0.0, 0.0],
        senesce_n=[0.0, 0.0],
        senesce_lig=[0.0, 0.0],
    )
    day = SimpleNamespace(yrdoy=2000336, yrend=2000336 if last_day else -99)
    Plant.integr(plant, day)
    if last_day:
        assert plant.harvested is harvested
        assert not any(plant.senesce) and not any(plant.senesce_lig)
        assert plant.harvres[layer] == single(dry_matter)
        assert plant.harvres_lig[layer] == single(total_lig)
    else:
        assert plant.senesce[layer] == single(dry_matter)
        assert plant.senesce_lig[layer] == single(total_lig)


@pytest.mark.parametrize(
    "year_day, plants, root_mass, dry_matter, carbon, lignin",
    [
        # UYLECS11, wheat cover crop preceding soybean in run 8.
        (2003259, 150.0, 7.65013993e-2, 114.752106, 45.9008446, 11.4752102),
        # UYLESM11, grain wheat preceding soybean in run 4.
        (2001323, 270.0, 4.52312566e-2, 122.124397, 48.8497581, 12.2124405),
    ],
)
def test_wheat_root_residues_per_hectare(year_day, plants, root_mass, dry_matter, carbon, lignin):
    """Layer 1 of CER_Integrate.for, mode Q, rainfed Yw, DSSAT-CSM 4.8.6.4.

    Both transfers feed the structural litter of layer 1. Reassociating
    PLTPOP and 10 changes its mass, then the thickness computed by SOILDYN.
    """
    from cropsimpy.crops.cscer.integrate import _harvest

    state = State()
    state.stgdoy[11] = state.yeardoy = year_day
    state.nlayr = 1
    state.pltpop, state.rligp = plants, 10.0
    state.rtwtl[1] = single(root_mass)
    _harvest(state)
    assert state.reswalg[1] == single(dry_matter)
    assert state.rescalg[1] == single(carbon)
    assert state.reslgalg[1] == single(lignin)
