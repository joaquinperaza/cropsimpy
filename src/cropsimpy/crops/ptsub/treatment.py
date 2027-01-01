"""SUBSTOR-Potato inputs from the FileX treatment levels (IPEXP, IPVAR, IPECO)."""

from pathlib import Path

from cropsimpy.crops.ceres.treatment import reported_treatment
from cropsimpy.crops.genotype import Ecotype
from cropsimpy.crops.ptsub.init import Inputs
from cropsimpy.management import Experiment


def inputs_from_experiment(
    experiment: Experiment, treatment: int, *, genotype_dir: str | Path
) -> Inputs:
    """Prepare establishment inputs for the reported planting of a potato treatment.

    The directory must contain PTSUB048.CUL, PTSUB048.ECO and PTSUB048.SPE. Pass the result to
    `initialize` to obtain the initial crop state.
    """
    cultivar, species, planting, options, yrsim, yrplt = reported_treatment(
        experiment, treatment, "PT", genotype_dir
    )
    ecotype = Ecotype.from_eco(Path(genotype_dir) / "PTSUB048.ECO", cultivar.eco)
    return Inputs(
        cultivar, ecotype, species, planting, yrsim, yrplt,
        iswwat=options.water, iswnit=options.nitro,
    )  # fmt: skip
