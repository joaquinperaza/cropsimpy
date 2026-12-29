"""CERES-Sorghum inputs from the FileX treatment levels (IPEXP, IPVAR, SG_CERES)."""

from pathlib import Path

from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.ceres.treatment import reported_treatment
from cropsimpy.crops.genotype import Ecotype
from cropsimpy.management import Experiment


def inputs_from_experiment(
    experiment: Experiment, treatment: int, *, genotype_dir: str | Path
) -> Inputs:
    """Prepare the inputs of the sorghum model for one treatment.

    The directory must contain SGCER048.CUL, SGCER048.ECO and SGCER048.SPE.
    For potential phenology, disable water, nutrient and pest switches in the
    experiment or explicitly change them on the returned inputs. With automatic
    planting (``PLANT = A`` or ``F``) the planting date of the inputs is -99: the
    simulation finds it in the planting window (``AUTPLT``).
    """
    cultivar, species, planting, options, yrsim, yrplt = reported_treatment(
        experiment, treatment, "SG", genotype_dir
    )
    if not cultivar.eco:
        raise ValueError(f"cultivar {cultivar.id} has no ecotype")
    ecotype = Ecotype.from_eco(Path(genotype_dir) / "SGCER048.ECO", cultivar.eco)

    def value(number: float | None) -> float:
        return -99.0 if number is None else number

    return Inputs(
        crop="SG",
        model="SGCER",
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
        yrsim=yrsim,
        yrplt=yrplt,
        ppop=value(planting.ppop),
        ppoe=value(planting.ppoe),
        plrs=value(planting.plrs),
        pldp=value(planting.pldp),
        plme=planting.plme or "",
        plwt=value(planting.plwt),
        plrd=0.0 if planting.plrd is None else planting.plrd,
        iswwat=options.water,
        iswnit=options.nitro,
        iswpho=options.phosp,
        iswpot=options.potas,
        iswdis=(options.dises or "N").upper(),
        treatment_number=treatment,
    )
