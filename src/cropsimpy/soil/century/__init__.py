"""The CENTURY soil organic matter model (simulation method ``MESOM = P``, after Parton).

DSSAT-CSM has two models of the soil organic matter: the CERES one (Godwin, ``MESOM = G``, the
default; `cropsimpy.soil.organic`) and this one, based on the CENTURY model. CENTURY keeps on
the soil surface (layer 0) and in each soil layer:

- two litter pools, the residues being decomposed: the metabolic litter, which decomposes
  fast, and the structural litter, slower the more lignin it has;
- three soil organic matter pools: the microbial or active pool (``SOM1``, also on the
  surface), the intermediate pool (``SOM2``) and the passive pool (``SOM3``), which turns over
  in centuries;

each with its carbon and its nitrogen. Every residue that reaches the soil is split between
the two litter pools; every day each pool decomposes at a rate that the soil temperature and
water content and a recent tillage change; part of the carbon is respired, the rest flows to
other pools, and the nitrogen flows with it: mineralized when the receiving pool needs less of
it, immobilized from the mineral nitrogen when it needs more. The surface pools make the mulch,
which tillage buries. The carbon respired feeds the methane module and the DayCent
denitrification.

Without the soil water balance (``WATER = N``) the module does nothing: there is no organic
matter. With the phosphorus balance, the metabolic, structural and microbial pools also carry
phosphorus, and the intermediate and passive pools share a stable organic phosphorus pool.
Both mineral N and labile P can limit decomposition.

Examples:
    Run a treatment with the CENTURY model and look at its soil organic carbon pools. Change
    `MESOM` to `"G"` to compare with the CERES model.

    ```pyrun
    from cropsimpy.core.simulation import simulate
    from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
    from cropsimpy.management import Experiment
    from cropsimpy.soil import Soil
    from cropsimpy.weather import Weather

    MESOM = "P"  # P: CENTURY; G: CERES

    experiment = Experiment.from_filex("KSAS8101.WHX")
    experiment.simulation_control(1).methods.mesom = MESOM
    cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
    result = simulate(
        experiment,
        6,
        weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
        soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
        cultivar=cultivar,
        ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
        species=Species.from_spe("WHCER048.SPE"),
        outputs={"Summary.OUT", "SOMLITC.OUT"},
    )
    print(f"Grain yield         {result.summary['HWAM']:8.0f} kg/ha")
    print(f"Organic C at the end {result.summary['OCAM']:8.0f} kg/ha")
    if result.som_carbon:
        first, last = result.som_carbon[0], result.som_carbon[-1]
        for code, name in (("S1CTD", "Microbial"), ("S2CTD", "Intermediate"),
                           ("S3CTD", "Passive")):
            print(f"{name:13s} pool: {first[code]:7.0f} -> {last[code]:7.0f} kg C/ha")
    ```

Fortran source: ``Soil/CENTURY_OrganicMatter/`` (see the modules of this package).
"""

from cropsimpy.soil.century.century import Century, CenturyMemory, Residues

__all__ = ["Century", "CenturyMemory", "Residues"]
