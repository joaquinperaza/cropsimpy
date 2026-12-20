"""CERES-Rice inputs from the FileX treatment levels (IPEXP, IPVAR, RI_IPCROP)."""

from pathlib import Path

from cropsimpy.crops.ceres.treatment import reported_treatment
from cropsimpy.crops.ricer.init import Inputs
from cropsimpy.management import Experiment


def inputs_from_experiment(
    experiment: Experiment, treatment: int, *, genotype_dir: str | Path
) -> Inputs:
    """Prepare establishment inputs for the reported planting of a rice treatment.

    The directory must contain RICER048.CUL and RICER048.SPE. Rice never reads
    an ECO file. Pass the result to `initialize` to obtain the initial crop state.
    """
    cultivar, species, planting, options, yrsim, yrplt = reported_treatment(
        experiment, treatment, "RI", genotype_dir
    )
    return Inputs(
        cultivar, species, planting, yrsim, yrplt, iswwat=options.water, iswnit=options.nitro
    )
