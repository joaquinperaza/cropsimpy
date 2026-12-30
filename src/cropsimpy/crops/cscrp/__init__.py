"""CROPSIM wheat and barley, DSSAT-CSM module CSCRP.

Fortran sources: ``Plant/CROPSIM/CSCRP.for``, ``CSCRP_Interface.for`` and the
``CRP_*`` routines in the same directory.

Examples:
    Simulate Newton wheat at Ashland Bottoms with the CROPSIM genotype. The
    CERES cultivar with the same identifier has a different ecotype.

    ```pyrun
    from cropsimpy.core.simulation import simulate
    from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
    from cropsimpy.management import Experiment
    from cropsimpy.soil import Soil
    from cropsimpy.weather import Weather

    cultivar = Cultivar.from_cul("WHCRP048.CUL", "IB0488")
    result = simulate(
        Experiment.from_filex("KSAS8101.WHX"), 6, model="CSCRP048",
        weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
        soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
        cultivar=cultivar,
        ecotype=Ecotype.from_eco("WHCRP048.ECO", cultivar.eco),
        species=Species.from_spe("WHCRP048.SPE"),
    )
    print("Yield (kg/ha)", round(result.summary["HWAM"]))
    print("Peak leaf area index", result.summary["LAIX"])
    ```
"""

from .model import Cscrp

__all__ = ["Cscrp"]
