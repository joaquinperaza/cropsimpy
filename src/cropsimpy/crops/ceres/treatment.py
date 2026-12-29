"""Planting and genotype selection of a treatment for the CERES models.

`reported_treatment` reads what the input module gives the crop of one treatment: its
cultivar and species, its planting details, the switches that the crop sees and the dates of
the start of the simulation and of planting. With automatic planting (``PLANT = A`` or
``F``) the input module has no planting date to give: ``AUTPLT`` finds it day by day from
the soil in the planting window, and the date returned is -99, as it is in DSSAT-CSM until
the day the crop is planted. `cropsimpy.core.simulation.simulate` runs that search.

Fortran sources: InputModule/ipexp.for, IPVAR.for and ipsim.for.
"""

from dataclasses import replace
from pathlib import Path

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.simulation import _check_phosphorus_potassium, simulation_start
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.plant import crop_model
from cropsimpy.management import Experiment, Planting, SimulationOptions


def reported_treatment(
    experiment: Experiment, treatment: int, crop: str, genotype_dir: str | Path
) -> tuple[Cultivar, Species, Planting, SimulationOptions, int, int]:
    """Read one treatment and its model-specific files; the planting date is -99 if automatic."""
    trt = experiment.treatment(treatment)
    entry = experiment.cultivar(trt.cu)
    if entry is None or (entry.cr or "").upper() != crop or not entry.ingeno:
        raise ValueError(f"treatment {treatment} requires a {crop} cultivar")
    controls = experiment.simulation_control(trt.sm)
    planting = experiment.planting(trt.mp)
    if (
        controls is None
        or controls.management is None
        or controls.general is None
        or controls.options is None
        or planting is None
    ):
        raise ValueError(f"treatment {treatment} needs simulation controls and planting details")
    automatic = (controls.management.plant or "").upper() in ("A", "F")
    # IPPLNT_Inp validates the FileX values before any rounding in DSSAT48.INP.
    method = (planting.plme or "").upper()
    if len(method) != 1 or method not in "TSPNRCBHIV":
        raise ValueError(f"invalid planting method {method!r} (PLME)")
    if crop != "RI" and method == "T" and (planting.plwt is None or planting.plwt < 0):
        raise ValueError("transplant weight (PLWT) must be nonnegative")
    if planting.plrd is not None and (-90 < planting.plrd < 0 or planting.plrd > 99999):
        raise ValueError("invalid row direction (PLRD)")
    yrsim = simulation_start(experiment, trt)
    if automatic:
        # IPSIM: the window must lie in the simulated period. AUTPLT sets the date.
        window = controls.planting
        if window is None or window.pfrst is None or window.plast is None:
            raise ValueError("automatic planting (PLANT = A or F) needs a planting window")
        first, last = to_yrdoy(window.pfrst), to_yrdoy(window.plast)
        if first < yrsim or last < yrsim:
            raise ValueError("the planting window starts before the simulation")
        if first > last:
            raise ValueError("the planting window ends before it starts")
        yrplt = -99
    else:
        date = planting.edate if (controls.general.start or "").upper() == "E" else planting.pdate
        if date is None:
            raise ValueError("the planting date is missing")
        yrplt = to_yrdoy(date)
        if yrplt < yrsim:
            raise ValueError("planting precedes the start of the simulation")
    model = crop_model(crop, controls.general.smodel)
    # IPSIM checks phosphorus before IPIBS turns it off for a crop without N.
    options = controls.options
    water = (options.water or "").upper()
    nitrogen = (options.nitro or "").upper() if water == "Y" else "N"
    if water not in ("Y", "N") or nitrogen not in ("Y", "N"):
        raise ValueError("WATER and active NITRO switches must be Y or N")
    phosphorus = (options.phosp or "N").upper()[:1] if water == "Y" else "N"
    potassium = (options.potas or "N").upper()[:1]
    _check_phosphorus_potassium(phosphorus, potassium, model, crop)
    switches = replace(
        options,
        water=water,
        nitro=nitrogen,
        phosp=phosphorus if nitrogen == "Y" else "N",
        potas=potassium,
    )
    stem = Path(genotype_dir) / f"{crop}{model[2:]}048"
    cultivar = Cultivar.from_cul(stem.with_suffix(".CUL"), entry.ingeno)
    species = Species.from_spe(stem.with_suffix(".SPE"))
    return cultivar, species, planting, switches, yrsim, yrplt
