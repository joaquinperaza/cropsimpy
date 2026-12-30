"""The simulation driver: runs one treatment of an experiment, day by day.

Each day every module is asked for its rates, then to integrate them and then for its outputs,
in the order in which DSSAT-CSM calls them: weather, management, soil, soil-plant-atmosphere
and crop.

The driver runs wheat and barley (CSCER), maize (MZCER or MZIXM), sweet corn (SWCER), sorghum (SGCER), rice (RICER),
and the CROPGRO crops, with or without the soil water balance (simulation option ``WATER``) and, with it, with or without the
nitrogen balance (``NITRO``). `cropsimpy.crops.plant` chooses the crop model.

Fortran source: ``CSM_Main/CSM.for`` (the season and day loops), ``CSM_Main/LAND.for`` (the
order of the module calls), ``Soil/SOIL.for`` (the order of the soil processes) and
``Management/MgmtOps.for`` (the order of the management operations, and ``OpMgmt``, the daily
output of the operations).
"""

from collections.abc import Collection, Mapping, Sequence
from copy import copy
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from cropsimpy.core.control import Control
from cropsimpy.core.dates import (
    from_yrdoy,
    incdat,
    incyd_run,
    start_date,
    to_yrdoy,
    weather_century,
    yr_doy,
)
from cropsimpy.core.fortran import NL, nint, single
from cropsimpy.core.messages import (
    HeldMessages,
    Message,
    MessageLog,
    collect,
    hold_crop_season,
    info,
    start_crop_season,
    switches_of,
    warning,
)
from cropsimpy.core.outputs import (
    EVERY_FROP,
    EVERY_FROP_AND_FIRST_DAY,
    EVERY_FROP_AND_LAST_DAY,
    EVERY_FROP_FIRST_AND_LAST_DAY,
    OutputSwitches,
    selected,
    wants_csv,
)
from cropsimpy.core.phases import Phase
from cropsimpy.core.precision import add, crop_real, land_precision, rounded, total
from cropsimpy.core.reports import Reports, input_messages
from cropsimpy.crops.ceres.lignin import SenLig
from cropsimpy.crops.ceres.output import OpGrow
from cropsimpy.crops.codes import NFIX_CROPS
from cropsimpy.crops.crgro.stages import stnames
from cropsimpy.crops.crgro.state import FreshFile
from cropsimpy.crops.cscer.output import CerOutputMemory
from cropsimpy.crops.cscer.saved import carry_over as cscer_carry_over
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.mzcer.model import STNAME as MZ_STNAME
from cropsimpy.crops.plant import Plant, PlantDay, PlantSetup, crop_model
from cropsimpy.crops.plantp import OpPlantP, RootSoilVol
from cropsimpy.crops.summary import Opsum, SiteData, Summary, aborted, with_defaults
from cropsimpy.io.observed import ObservedRows
from cropsimpy.management.chemical import Chemical
from cropsimpy.management.experiment import Experiment, Treatment
from cropsimpy.management.fertilizer import FertData, FertPlace
from cropsimpy.management.flood import FloodWat, PaddyMgmt
from cropsimpy.management.harvest import AutHar, input_harvests
from cropsimpy.management.irrigation import ACTIVE as IRRIGATION_ACTIVE
from cropsimpy.management.irrigation import Irrig, check_level_order
from cropsimpy.management.opmgmt import OpMgmt
from cropsimpy.management.planting import AutPlt
from cropsimpy.management.residue import OmPlace
from cropsimpy.management.tillage import Till
from cropsimpy.soil.century import Century, CenturyMemory, Residues
from cropsimpy.soil.century.outputs import CenturyNBalSum, SoilNoBalC
from cropsimpy.soil.floodn import FloodN
from cropsimpy.soil.formats import filex_name
from cropsimpy.soil.methane import Methane, ghg_output
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.nbalance import SoilNBalSum
from cropsimpy.soil.organic import SoilOrg
from cropsimpy.soil.pbalance import SoilPBalSum
from cropsimpy.soil.reports import SoilReports
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soildyn import Soildyn, initial_nitrogen, read_soil
from cropsimpy.soil.soilni import MineralN, SoilNi
from cropsimpy.soil.soilpi import OpSoilPi, SoilPi
from cropsimpy.soil.soilpi_init import HedleyFractions
from cropsimpy.soil.watbal import Watbal
from cropsimpy.spam.pet import METHODS as PET_METHODS
from cropsimpy.spam.spam import Spam
from cropsimpy.spam.stemp import Stemp
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.co2 import Co2Table, Co2Val
from cropsimpy.weather.weather import Weather
from cropsimpy.weather.weathr import (
    WeatherVars,
    Weathr,
    check_method,
    first_weather_date,
    makefilew,
    unnamed_file,
)
from cropsimpy.weather.wthmod import WthMod


@dataclass
class SimulationResult:
    """What a simulated season produced.

    The daily records are keyed by DSSAT's output codes, each list after one of its output
    files. ``daily`` and ``plant_n`` start on the planting day and the others on the first day
    of the simulation; ``soil_water`` has before it a record of the initial conditions, as
    DSSAT's file has, and so have ``soil_n`` and ``mulch``. Without a soil water balance
    ``soil_water``, ``et``, ``soil_temperature`` and ``mulch`` are empty (``mulch`` also when
    the simulation option ``INFIL`` leaves out the effects of the mulch), and without a
    nitrogen balance ``soil_n`` and ``n2o`` are, and so is ``n_balance``, the nitrogen balance
    of the soil over the season; ``plant_n`` is then empty for wheat and barley and holds zeros
    for maize, as in DSSAT. The variables of ``daily`` and ``plant_n`` are those of the crop
    model: CERES-Maize does not write the ones of wheat and barley. ``management`` holds the
    management operations to date (irrigations, tillage, fertilizer and residue
    applications), with the columns of the options that are on; it is empty when none is.
    ``management_events`` holds the events of ``MgmtEvent.OUT`` (planting, the growth stages
    of CERES-Maize and CROPGRO, every operation, the end of the season and the harvest),
    which `cropsimpy.management.opmgmt.format_event` writes as DSSAT does. With the nitrogen balance
    ``methane`` and ``ghg`` hold the methane and the greenhouse gases of the soil; in a field
    with bunds ``flood`` holds the flood water (with the water balance) and ``flood_n`` its
    nitrogen (with the nitrogen balance).

    The daily records are the lines that DSSAT writes: one a day when the output switches of
    the experiment ask for it (``FROPT`` = 1, or ``VBOSE`` = A or D), and otherwise every
    ``FROPT`` days, with the first day, the last day, the planting day or the harvest day as
    each of DSSAT's output routines decides, a last day sometimes twice (see
    `cropsimpy.core.outputs.OutputDays`); ``et`` then holds the means over the days since the
    record before (and is produced only if ``ET.OUT`` is asked for), and ``soil_water`` the
    mean depth of the water table.

    Examples:
        Follow the crop through the season. The daily records hold the variables DSSAT writes to
        `PlantGro.OUT`; this example plots the leaf area index and the weight of each part of the
        plant. Press **Run**: the code runs in your browser. Change `VARIABLES` to plot others.

        ```pyrun
        import matplotlib.pyplot as plt

        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        VARIABLES = {"LWAD": "Leaves", "SWAD": "Stems", "HWAD": "Grain", "RWAD": "Roots"}

        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        result = simulate(
            Experiment.from_filex("KSAS8101.WHX"),
            6,
            weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
            soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
        )

        days = [day["DAP"] for day in result.daily]
        figure, (top, bottom) = plt.subplots(2, 1, figsize=(7, 6), sharex=True)
        top.plot(days, [day["LAID"] for day in result.daily], color="green")
        top.set_ylabel("Leaf area index")
        for code, label in VARIABLES.items():
            bottom.plot(days, [day[code] for day in result.daily], label=label)
        bottom.set_ylabel("Dry weight (kg/ha)")
        bottom.set_xlabel("Days after planting")
        bottom.legend()
        figure.suptitle("Wheat, Kansas 1981-82, treatment 6")
        plt.show()

        print("Variables of each daily record:", ", ".join(result.daily[0]))
        ```
    """

    daily: list[dict[str, float]] = field(default_factory=list)  # PlantGro.OUT
    summary: Summary = field(default_factory=Summary)  # End-of-season results
    soil_water: list[dict[str, float]] = field(default_factory=list)  # SoilWat.OUT
    plant_c: list[dict[str, float]] = field(default_factory=list)  # PlantC.OUT
    pest: list[dict[str, float]] = field(default_factory=list)  # Pest.OUT
    fresh_weight: list[dict[str, float]] = field(default_factory=list)  # FreshWt.OUT
    plant_n_balance: dict[str, float] = field(default_factory=dict)  # PlantNBal.OUT
    etphot: list[dict[str, float]] = field(default_factory=list)  # ETPhot.OUT
    et: list[dict[str, float]] = field(default_factory=list)  # ET.OUT
    soil_temperature: list[dict[str, float]] = field(default_factory=list)  # SoilTemp.OUT
    weather: list[dict[str, float]] = field(default_factory=list)  # Weather.OUT
    plant_n: list[dict[str, float]] = field(default_factory=list)  # PlantN.OUT
    soil_n: list[dict[str, float]] = field(default_factory=list)  # SoilNi.OUT
    n2o: list[dict[str, float]] = field(default_factory=list)  # N2O.OUT
    mulch: list[dict[str, float]] = field(default_factory=list)  # Mulch.OUT
    n_balance: dict[str, float] = field(default_factory=dict)  # SoilNBalSum.OUT
    management: list[dict[str, float]] = field(default_factory=list)  # MgmtOps.OUT
    management_events: list[dict] = field(default_factory=list)  # MgmtEvent.OUT
    ghg: list[dict[str, float]] = field(default_factory=list)  # GHG.OUT
    methane: list[dict[str, float]] = field(default_factory=list)  # Methane.OUT
    flood: list[dict[str, float]] = field(default_factory=list)  # FloodW.OUT
    flood_n: list[dict[str, float]] = field(default_factory=list)  # FloodN.OUT
    messages: list[Message] = field(default_factory=list)  # WARNING.OUT and INFO.OUT
    overview: str = ""  # OVERVIEW.OUT, as text
    evaluate: dict[str, Any] = field(default_factory=dict)  # Evaluate.OUT: the line of the run
    # The run of the session that gave the result (see cropsimpy.core.session)
    run: int = 1  # number of the run (RUN), each season of a seasonal run being one
    trtnum: int = 1  # treatment number (TRNO)
    rotnum: int = 0  # rotation component of a sequence (R#), 0 if none
    multi: int = 1  # season of a seasonal run, from 1 (MULTI)
    repno: int = 1  # replication of a sequence (REPNO)
    run_list: dict[str, Any] = field(default_factory=dict)  # RunList.OUT: the line of the run
    # The reports of the soil modules (see cropsimpy.soil.reports)
    soil_water_balance: dict[str, Any] = field(default_factory=dict)  # SoilWatBal.OUT
    water_balance_summary: dict[str, Any] = field(default_factory=dict)  # SWBalSum.OUT
    soil_water_layers: list[dict[str, float]] = field(default_factory=list)  # SoilWater.OUT
    inorganic_n_balance: dict[str, Any] = field(default_factory=dict)  # SoilNiBal.OUT
    organic_n_balance: dict[str, Any] = field(default_factory=dict)  # SoilNoBal.OUT
    carbon_balance: dict[str, Any] = field(default_factory=dict)  # SoilCBal.OUT
    carbon_balance_summary: dict[str, Any] = field(default_factory=dict)  # SoilCBalSum.OUT
    soil_organic: list[dict[str, float]] = field(default_factory=list)  # SoilOrg.OUT
    soil_dynamics: list[dict[str, float]] = field(default_factory=list)  # SoilDyn.OUT
    # The other files of the wheat and barley model (see cropsimpy.crops.cscer.output)
    plant_gr2: list[dict[str, float]] = field(default_factory=list)  # PlantGr2.OUT
    plant_grf: list[dict[str, float]] = field(default_factory=list)  # PlantGrf.OUT
    plant_sum: dict[str, Any] = field(default_factory=dict)  # Plantsum.OUT: the line of the run
    leaves: dict[str, Any] = field(default_factory=dict)  # Leaves.OUT: leaf number, the leaves
    phenology_simulated: dict[str, Any] = field(default_factory=dict)  # Phenols.OUT
    phenology_measured: dict[str, Any] = field(default_factory=dict)  # Phenolm.OUT
    phases: list[dict[str, Any]] = field(default_factory=list)  # Phases.OUT
    measured: list[dict[str, Any]] = field(default_factory=list)  # Measured.OUT: FileT, DAP, DAS
    plant_res: dict[str, Any] = field(default_factory=dict)  # Plantres.OUT: the line of the run
    plant_rem: dict[str, Any] = field(default_factory=dict)  # Plantrem.OUT: the line of the run
    plant_errors_a: dict[str, Any] = field(default_factory=dict)  # Plantera.OUT: the line
    plant_errors_t: list[dict[str, Any]] = field(default_factory=list)  # Plantert.OUT
    # The reports of the run (see cropsimpy.core.reports)
    # The line that OPSUM adds to the Evaluate.OUT of a model that writes its own (CSCER and
    # CSCRP without summary: cropsimpy.crops.summary.Opsum)
    evaluate_opsum: dict[str, Any] = field(default_factory=dict)
    env_summary: dict[str, Any] = field(default_factory=dict)  # EnvSum.OUT: the line of the run
    output_list: str = ""  # OUTPUT.LST, as text: the output files of the run
    header: str = ""  # The header of the run that the daily output files carry, as text
    # What only the comma-separated files hold, by file, when one of them is asked for (see
    # cropsimpy.io.csvout)
    csv_values: dict[str, Any] = field(default_factory=dict)
    # The outputs of the CENTURY organic matter model (see cropsimpy.soil.century.outputs)
    som_carbon: list[dict[str, float]] = field(default_factory=list)  # SOMLITC.OUT
    som_nitrogen: list[dict[str, float]] = field(default_factory=list)  # SOMLITN.OUT
    som_phosphorus: list[dict[str, float]] = field(default_factory=list)  # SOMLITP.OUT
    som_layers: str = ""  # SOMLIT1.OUT, as text: the pools of every layer, every day
    # The phosphorus of the plant and of the soil (see cropsimpy.crops.plantp,
    # cropsimpy.soil.soilpi and cropsimpy.soil.pbalance)
    plant_p: list[dict[str, float]] = field(default_factory=list)  # PlantP.OUT
    plant_p_balance: dict[str, Any] = field(default_factory=dict)  # PlantPBal.OUT
    soil_p: list[dict[str, float]] = field(default_factory=list)  # SoilPi.OUT
    inorganic_p_balance: dict[str, Any] = field(default_factory=dict)  # SoilPiBal.OUT
    organic_p_balance: dict[str, Any] = field(default_factory=dict)  # SoilPoBal.OUT
    p_balance_summary: list[dict[str, Any]] = field(default_factory=list)  # SoilPBalSum.OUT


def _run_experiment(experiment: Experiment) -> Experiment:
    """IPEXP takes EXPER and CG from the name of the experiment file, not from its title.

    The code in the title of a file (``*EXP.DETAILS: SWIF0607LT``) may be another one than
    its name (``SWIF0002.LTX``): every output of DSSAT-CSM names the file.
    """
    source = getattr(experiment, "_source_path", None)
    if source is not None and source.match("????????.??[Xx]"):
        name = source.stem + source.suffix[1:3]
        if experiment.name != name:
            # Keep the input object and its FileX serialization unchanged.
            experiment = copy(experiment)
            experiment.name = name
    return experiment


def simulate(
    experiment: Experiment,
    treatment: int,
    *,
    weather: Weather | None = None,
    soil: Soil,
    cultivar: Cultivar,
    ecotype: Ecotype | None = None,
    species: Species,
    co2: Co2Table | None = None,
    path_t: str | Path | None = None,
    run: int = 1,
    outputs: Collection[str] | None = None,
    climate: Climate | None = None,
    observed: Sequence[Mapping[str, Any]] | None = None,
    observed_daily: Sequence[Mapping[str, Any]] | None = None,
    hedley: HedleyFractions | None = None,
    model: str | None = None,
) -> SimulationResult:
    """Simulate one treatment of an experiment and return its daily and final results.

    The experiment says what was done: planting, fertilizer, irrigation and the simulation
    options. The weather, the soil and the genotype are given as objects, so any of them can be
    changed before the run.

    Rice uses a cultivar and a species file. Omit ``ecotype`` for RICER.
    Sorghum and maize use all three genotype files.

    With the phosphorus model (simulation option ``PHOSP = Y``) the soil needs its extractable
    P, from the soil file or from the soil analysis of the experiment; with ``PHOSP = H`` the
    Hedley fractionation of the soil P (``hedley``, from the file ``.??H`` of the experiment,
    `cropsimpy.io.hedley.read_hedley`) gives the initial inorganic P instead. DSSAT-CSM
    simulates phosphorus with CERES-Maize, CERES-Sorghum, CROPGRO soybean and fallow
    and stops a run that asks for potassium (``POTAS = Y``) whatever its crop: so does
    cropsimpy, with ``ValueError``.

    ``observed`` and ``observed_daily`` are the measurements of the experiment, the rows of its
    FileA and of its FileT as `cropsimpy.io.observed.read_observed` reads them: DSSAT sets them
    beside the simulated values in ``OVERVIEW.OUT`` and ``Evaluate.OUT``. ``outputs`` names the
    output files to produce (see `cropsimpy.core.outputs`); by default, those of
    `cropsimpy.core.outputs.default_outputs`.

    With ``DISES = Y``, ``path_t`` can supply the pest observations instead of the FileT
    beside the FileX. The crop model looks for its .PST coefficients beside the FileX,
    then beside the FileT, then in the package.

    The simulation option ``WTHER`` says where the weather comes from: ``M`` and ``G`` read it
    from ``weather`` (a `Weather`, from a ``.WTH`` or a ``.WTG`` file), ``W`` and ``S`` generate
    it from ``climate`` (a `Climate`, from a ``.CLI`` file; see `cropsimpy.weather.wgen`). The
    one that the method needs must be given: ``ValueError`` says which one is missing.

    The crop model is the one that the simulation controls of the experiment name
    (``SMODEL``); if they name none that simulates the crop, ``model`` (``"MZCER"`` or
    ``"MZCER048"``), which is the model on DSSAT-CSM's command line; and failing that, the
    default model of the crop. A model that does not simulate the crop is discarded with the
    warning ``MODELN``, as in DSSAT-CSM, and a model that cropsimpy has not ported is
    ``NotImplementedError`` (see `cropsimpy.crops.plant.crop_model`).

    Examples:
        These examples run in your browser: edit the code and press **Run**. The files they
        read belong to experiment `KSAS8101` (wheat, Kansas, 1981-82), distributed with DSSAT.

        Run a treatment and look at the results.

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        experiment = Experiment.from_filex("KSAS8101.WHX")
        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")

        result = simulate(
            experiment,
            6,  # treatment 6: irrigated, 180 kg N/ha
            weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
            soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
        )

        summary = result.summary
        print(f"Anthesis            {summary['ADAP']:6.0f} days after planting")
        print(f"Maturity            {summary['MDAP']:6.0f} days after planting")
        print(f"Grain yield         {summary['HWAM']:6.0f} kg/ha")
        print(f"Biomass             {summary['CWAM']:6.0f} kg/ha")
        print(f"Nitrogen uptake     {summary['NUCM']:6.0f} kg/ha")
        print(f"Evapotranspiration  {summary['ETCM']:6.0f} mm")
        print(f"Irrigation          {summary['IRCM']:6.0f} mm")
        ```

        How much does the crop respond to nitrogen? Change the doses and run it again.

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        doses = [0, 30, 60, 90, 120, 180, 240]  # kg N/ha, applied at planting

        weather = Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH")
        soil = Soil.from_sol("SOIL.SOL", "IBWH980018")
        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        ecotype = Ecotype.from_eco("WHCER048.ECO", cultivar.eco)
        species = Species.from_spe("WHCER048.SPE")

        print("N dose   Yield   N uptake")
        print("kg/ha    kg/ha      kg/ha")
        for dose in doses:
            experiment = Experiment.from_filex("KSAS8101.WHX")
            # Treatment 2 is rainfed, with one application of fertilizer at planting.
            experiment.fertilizer(2).applications[0].famn = dose
            result = simulate(
                experiment, 2, weather=weather, soil=soil,
                cultivar=cultivar, ecotype=ecotype, species=species,
            )
            print(f"{dose:6.0f} {result.summary['HWAM']:7.0f} {result.summary['NUCM']:10.0f}")
        ```

        What would a wetter or a drier season have given? Scale the rain of every day.

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        rain_factors = [0.5, 0.75, 1.0, 1.25, 1.5]

        experiment = Experiment.from_filex("KSAS8101.WHX")
        soil = Soil.from_sol("SOIL.SOL", "IBWH980018")
        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        ecotype = Ecotype.from_eco("WHCER048.ECO", cultivar.eco)
        species = Species.from_spe("WHCER048.SPE")

        print("Rain     Rain   Yield")
        print("factor     mm   kg/ha")
        for factor in rain_factors:
            weather = Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH")
            for day in weather.days:
                day.rain *= factor
            result = simulate(
                experiment, 3, weather=weather, soil=soil,  # treatment 3: rainfed, 180 kg N/ha
                cultivar=cultivar, ecotype=ecotype, species=species,
            )
            print(f"{factor:6.2f} {result.summary['PRCM']:6.0f} {result.summary['HWAM']:7.0f}")
        ```
    """
    experiment = _run_experiment(experiment)
    result = SimulationResult(run=run, trtnum=treatment)
    control = Control(run=run, trtnum=treatment)
    switches = _switches(experiment, treatment, control.rnmode)
    entry = treatment_entry(experiment, treatment)
    control.yrsim = weather_start(experiment, entry, weather, climate)[0]
    with collect(MessageLog(control, result.messages, switches.idetl)):
        start_run(control, experiment, treatment, 0, result, switches, expno=1)
        land = Land(
            experiment,
            treatment,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
            co2=co2,
            path_t=path_t,
            run=run,
            outputs=outputs,
            control=control,
            climate=climate,
            observed=observed,
            observed_daily=observed_daily,
            hedley=hedley,
            model=model,
        )
        land.run(Phase.SEASINIT, result)
        while not land.ended:
            land.next_day()
            land.run(Phase.RATE, result)
            land.run(Phase.INTEGR, result)
            land.run(Phase.OUTPUT, result)
        land.run(Phase.SEASEND, result)
        end_run(control)
    return result


def start_run(
    control: Control,
    experiment: Experiment,
    treatment: int,
    rotation: int,
    result: SimulationResult,
    switches: OutputSwitches,
    expno: int,
) -> None:
    """What ``CSM`` does when a run starts, after the input module: ``RunList.OUT``.

    The start of the simulation is put in ``control`` if it is not there yet. The line of
    ``RunList.OUT`` is that of every run, whatever its verbosity: only the last run of a
    session can delete the file (`cropsimpy.core.outputs`).
    """
    entry = treatment_entry(experiment, treatment, rotation)
    if control.yrsim <= 0:
        control.yrsim = simulation_start(experiment, entry)
    # RUNLIST, with the number of seasons of the run
    result.run_list = {
        "NREP": control.run,
        "EXP": expno,
        # CSM's TRTNUM: the position of the treatment in modes A and I, else its number
        "TRT": control.trtnum,
        "NYR": control.nyrs,
        "FILEX": f"{experiment.name[:8]}.{experiment.name[8:10]}X",
    }


def csm_note(
    control: Control, experiment: Experiment, entry: Treatment, model: str | None = None
) -> None:
    """``CSM``'s note on a run, dated with its start, just before ``RUNINIT``.

    ``model`` is the crop model that the caller asked for, if any (see `simulate`).
    """
    controls = experiment.simulation_control(entry.sm)
    cultivar = experiment.cultivar(entry.cu)
    crop = (cultivar.cr or "").upper() if cultivar is not None else ""
    smodel = controls.general.smodel if controls is not None else None
    lines = [
        f"RNMODE = {control.rnmode}",
        "PATHEX =",
        f"FILEX  = {experiment.name[:8]}.{experiment.name[8:10]}X",
        "FILEB  =",
        "FILEIO = DSSAT48.INP",
        f"MODEL  = {model_name(crop, smodel, model)}",
        f"TRTNUM = {control.trtnum:5d}",
    ]
    if control.rnmode in ("F", "Q"):
        lines.append(f"ROTNUM = {control.rotnum:5d}")
    info("CSM", lines)


def end_run(control: Control) -> None:
    """``LAND``'s note at the end of a season (``ENDRUN``)."""
    if control.errcode > 0:
        lines = [f"End of run {control.run:8d}"]
        lines.append(f"Simulation ended with error code {control.errcode:3d}")
        warning("ENDRUN", lines)
        info("ENDRUN", lines)
    else:
        info("ENDRUN", [f"Normal end of run {control.run:8d}"])


def fallow_entry(entry: Any) -> bool:
    """Whether a cultivar entry of an experiment is a fallow (crop code ``FA``)."""
    return entry is not None and (entry.cr or "").upper() == "FA"


def model_name(crop: str, smodel: str | None, model: str | None = None) -> str:
    """The crop model of a run as ``CONTROL % MODEL`` names it, e.g. ``CSCER048``.

    ``smodel`` is the model of the simulation controls and ``model`` the one that the caller
    asked for (`cropsimpy.crops.plant.crop_model`).
    """
    return f"{crop_model(crop, smodel, model)}048"


def _switches(
    experiment: Experiment, treatment: int, rnmode: str, rotation: int = 0
) -> OutputSwitches:
    """Return the output switches of a treatment."""
    controls = experiment.simulation_control(treatment_entry(experiment, treatment, rotation).sm)
    return OutputSwitches.from_controls(controls.outputs if controls else None, rnmode)


def treatment_entry(experiment: Experiment, treatment: int, rotation: int = 0) -> Treatment:
    """Return the line of a treatment, or of a component of a rotation (``IPEXP``).

    In a sequence the lines of a treatment are the components of its rotation, told by their
    rotation number (the ``R`` column). ``rotation`` 0 is the first line of the treatment.
    Raises ``KeyError`` if the experiment has no such line.
    """
    if not rotation:
        return experiment.treatment(treatment)
    for entry in experiment.treatments:
        if entry.n == treatment and entry.r == rotation:
            return entry
    raise KeyError((treatment, rotation))


def weather_start(
    experiment: Experiment,
    entry: Treatment,
    weather: Weather | None,
    climate: Climate | None,
    generated: Weather | None = None,
    kept: tuple[int, int] = (-99, -99),
) -> tuple[int, int]:
    """Return the start of the simulation and the first date of its weather file.

    The date is that of `cropsimpy.weather.weathr.first_weather_date`, which decides the
    century of every date of the experiment (``Y4K_DOY``), also that of the start: with the
    weather of 2050 a simulation that starts on the day 50100 starts in 2050, not in 1950. In a
    forecast with generated weather (``generated``) the file is that one, not the observed.
    ``kept`` are the dates of the planting of the run before (see `planting_dates`).

    ``MAKEFILEW`` names the file after the year of ``SDATE``, whatever ``START`` is: a run that
    starts on a planting or an emergence of the next year takes the first date of the file of
    the year before.
    """
    start = simulation_start(experiment, entry, kept=kept)
    weather = _input_weather(experiment, entry, weather, generated)
    sources = weather.sources if weather is not None else ()
    if not any(source is not None and source.y4k for source in sources):
        return start, -99
    controls = experiment.simulation_control(entry.sm)
    field = experiment.field(entry.fl)
    first = -99
    for _ in range(2):  # The file is that of the year of SDATE, once its century is known
        sdate = start_date(weather_century(to_yrdoy(controls.general.sdate), first))
        first = first_weather_date(
            weather, climate, controls.methods.wther, sdate, field.wsta if field else None
        )
    return simulation_start(experiment, entry, first, kept=kept), first


def _input_weather(
    experiment: Experiment, entry: Treatment, weather: Weather | None, generated: Weather | None
) -> Weather | None:
    """Return the weather whose file the input module looks at (``MAKEFILEW``)."""
    wther = (experiment.simulation_control(entry.sm).methods.wther or "").upper()
    return generated if generated is not None and wther == "G" else weather


def planting_dates(
    experiment: Experiment,
    entry: Treatment,
    first_weather_date: int = -99,
    kept: tuple[int, int] = (-99, -99),
) -> tuple[int, int]:
    """Return the dates of the planting and of the emergence that the input module has.

    They are those of the planting level of the treatment (``IPPLNT_Inp``). A fallow may have
    none (``MP = 0``): the input module then keeps those of the run before it in the session
    (``kept``), whatever experiment that was.
    """
    planting = experiment.planting(entry.mp)
    if planting is None:
        return kept
    yrplt, iemrg = (
        -99 if day is None else weather_century(to_yrdoy(day), first_weather_date)
        for day in (planting.pdate, planting.edate)
    )
    controls = experiment.simulation_control(entry.sm)
    if controls is not None and (controls.general.start or " ").upper() == "E":
        yrplt = iemrg
    return yrplt, iemrg


def simulation_start(
    experiment: Experiment,
    entry: Treatment,
    first_weather_date: int = -99,
    initial_conditions: bool = True,
    kept: tuple[int, int] = (-99, -99),
) -> int:
    """Return the start of the simulation of a treatment, ``YRDOY``, as the input module sets it.

    The option ``START`` of the simulation controls (``IPEXP``, ``INPUT_SUB``): ``S`` starts
    on the date ``SDATE``, ``P`` on the planting date,
    ``E`` on the emergence date (which is then the planting date too) and ``I`` on the date of
    the initial conditions if it is before ``SDATE``. A fallow "planted" on its first day starts
    the day before: ``YRSIM - 1``, which DSSAT-CSM computes as an integer. So does the fallow of
    a batch that has no planting level and starts on the planting date of the run before it,
    which the input module keeps (``kept``, see `planting_dates`).
    ``first_weather_date`` is the first date of the weather file, from which ``Y4K_DOY`` takes
    the century of the dates (see `weather_start`).

    ``IPEXP`` checks the dates of the operations before ``INPUT_SUB`` reads the initial
    conditions: with ``START = I`` it compares them with ``SDATE``, the start that this function
    returns without ``initial_conditions``.
    """

    def yrdoy(day: date | None) -> int:
        return -99 if day is None else weather_century(to_yrdoy(day), first_weather_date)

    controls = experiment.simulation_control(entry.sm)
    general = controls.general
    if general.sdate is None:
        # MAKEFILEW needs it to name the weather file, whatever START is
        raise ValueError("the simulation controls have no start date (SDATE)")
    yrsim = yrdoy(general.sdate)
    yrplt, iemrg = planting_dates(experiment, entry, first_weather_date, kept)
    isimi = (general.start or " ").upper()
    if isimi == "P":
        yrsim = yrplt
    elif isimi == "E":
        yrsim = iemrg
        yrplt = iemrg
    cultivar = experiment.cultivar(entry.cu)
    if cultivar is not None and (cultivar.cr or "").upper() == "FA" and yrplt == yrsim:
        yrsim = yrsim - 1
    if isimi == "I" and initial_conditions:
        initial = experiment.initial_condition(entry.ic)
        yric = yrdoy(initial.icdat) if initial is not None else -99
        if yrsim > yric > 0:
            yrsim = yric
    return yrsim


class Land:
    """A unit of land: its weather, its soil, its crop and their management (``LAND``).

    Creating it is the ``RUNINIT`` phase. `run` carries out one of the other phases by
    calling the modules in the order of DSSAT-CSM.
    """

    @land_precision
    def __init__(
        self,
        experiment: Experiment,
        treatment: int,
        *,
        weather: Weather | None = None,
        soil: Soil,
        cultivar: Cultivar,
        ecotype: Ecotype | None = None,
        species: Species,
        co2: Co2Table | None = None,
        path_t: str | Path | None = None,
        run: int = 1,
        outputs: Collection[str] | None = None,
        control: Control | None = None,
        climate: Climate | None = None,
        observed: Sequence[Mapping[str, Any]] | None = None,
        observed_daily: Sequence[Mapping[str, Any]] | None = None,
        rotation: int = 0,
        previous: "Land | None" = None,
        generated: Weather | None = None,  # Forecast mode: weather generated for the ensemble
        hedley: HedleyFractions | None = None,  # Hedley fractions of the soil P (PHOSP = H)
        model: str | None = None,  # Crop model asked for, as on DSSAT's command line
    ) -> None:
        trt = treatment_entry(experiment, treatment, rotation)
        controls = experiment.simulation_control(trt.sm)
        self.opsoilpi: OpSoilPi | None = None  # OpSoilPi, with the phosphorus model
        # The measurements of the experiment: the rows of its FileA and of its FileT
        # (`ObservedRows`, which know the lines of their file, are kept as they are)
        self.observed = observed if isinstance(observed, ObservedRows) else list(observed or ())
        self.observed_daily = list(observed_daily) if observed_daily is not None else []
        # Whether the experiment has a FileA and a FileT, and the lines of the FileT if its
        # reader counted them: CSCRP warns of a file that it does not find or that is empty.
        self.has_observed = observed is not None
        self.has_observed_daily = observed_daily is not None
        self.observed_daily_lines: int | None = getattr(observed_daily, "lines", None)
        # The control variable (CONTROL) that the modules read, and the output switches
        self.control = control if control is not None else Control(run=run, trtnum=treatment)
        self.switches = OutputSwitches.from_controls(
            controls.outputs if controls else None, self.control.rnmode
        )
        if previous is not None and self.control.rnmode in ("F", "Q"):
            # IPSIM reads the output switches in the first run of a sequence only: the runs
            # after it keep them.
            self.switches = previous.switches
        # The verbosity of the run before, which the input module has until it stores that of
        # the run (IPSIM); none in the first run of a session
        self.idetl_before: str = previous.switches.idetl if previous is not None else ""
        # The frequency of the daily outputs (see cropsimpy.core.outputs.OutputDays)
        self.frop = self.switches.frop
        # The output files that the simulation produces
        self.outputs = selected(outputs)
        self.csv = wants_csv(self.outputs)  # a comma-separated file (cropsimpy.io.csvout)
        planting = experiment.planting(trt.mp)
        entry = experiment.cultivar(trt.cu)
        fallow = entry is not None and (entry.cr or "").upper() == "FA"
        if controls is None or entry is None or (planting is None and not fallow):
            raise ValueError(
                f"treatment {treatment} needs simulation controls, planting and cultivar"
            )
        options = controls.options
        methods = controls.methods
        management = controls.management

        crop_code = (entry.cr or "").upper()
        self.crop_code = crop_code
        # IPSIM: the model of the experiment, then the one asked for, then the default of the
        # crop. `input_messages` writes the warnings of those that do not simulate the crop.
        self.model_argument = model
        self.model = model = crop_model(crop_code, controls.general.smodel, model)
        # The species file that the input module names for the run (FILEC), which a fallow
        # keeps from the crop of a run before
        self.crop_species = (
            getattr(previous, "crop_species", None)
            if fallow_entry(entry)
            else f"{crop_code}{model[2:]}048.SPE"
        )
        self.iswwat = iswwat = (options.water or "").upper()
        if iswwat not in ("Y", "N"):
            raise ValueError(f"simulation option WATER must be Y or N, not {iswwat!r}")
        # Without a water balance there is no nitrogen balance (IPSIM).
        self.iswnit = iswnit = (options.nitro or "").upper() if iswwat == "Y" else "N"
        if iswnit not in ("Y", "N"):
            raise ValueError(f"simulation option NITRO must be Y or N, not {iswnit!r}")
        # Planting option (IPSIM): in capitals. A is automatic and F forced planting; any other
        # value is planting on the reported date.
        iplti = (management.plant or " ").upper()
        # IPEXP: a run that starts at emergence (START = E) is planted on its emergence date
        # (EDATE), so its planting date may be missing (TXTE8401.COX). Without the date that it
        # starts on, a run with START = E or P ends before its first day (`simulation_start`).
        on_planting = (controls.general.start or "").upper() in ("E", "P")
        if not fallow and iplti not in ("A", "F") and planting.pdate is None and not on_planting:
            raise ValueError("the planting date is missing")

        # Methods, with the defaults of the input module (IPSIM).
        meevp = (methods.evapo or " ").upper()
        meinf = (methods.infil or " ").upper()
        if meevp == "Z" and model != "CRGRO":
            # DSSAT-CSM refuses it, with or without a water balance: the hourly energy balance
            # needs the leaf-level photosynthesis (PHOTO = L), which the input module changes
            # to C for any model but CROPGRO.
            raise NotImplementedError(
                "evapotranspiration method EVAPO = Z (hourly energy balance, ETPHOT) needs the "
                "leaf-level photosynthesis of the CROPGRO models (PHOTO = L): DSSAT-CSM refuses "
                f"it for the crop model {model}"
            )
        if meevp == "Z" and (methods.photo or " ").upper() != "L":
            # IPSIM: "Impossible combination--for MEEVP='Z', MEPHO must be 'L'"
            raise ValueError(
                "evapotranspiration method EVAPO = Z (hourly energy balance) needs the "
                "leaf-level photosynthesis, PHOTO = L, and the experiment asks for PHOTO = "
                f"{(methods.photo or '').upper()}: DSSAT-CSM stops (impossible combination)"
            )
        mesev = "S" if (methods.mesev or "R").upper() == "S" else "R"
        mesom = (methods.mesom or "").upper()
        mesom = mesom if mesom in ("P", "G") else "G"
        mesol = methods.mesol if methods.mesol in ("1", "2", "3") else "2"
        # Soil temperature (IPSIM): D, DSSAT's (Kimball's) by default, R the earlier one of
        # DSSAT, E EPIC's.
        metmp = (methods.metmp or "D").upper()
        if metmp not in ("E", "D", "R"):
            metmp = "D"
        # Greenhouse gases (IPSIM): 0, DSSAT's (CERES) denitrification, by default; 1, DayCent's.
        meghg = (methods.meghg or "0").upper()
        if meghg not in ("0", "1"):
            meghg = "0"
        if iswwat == "Y":
            _check_water_options(meevp, mesom)
        # IPSIM: a sequence with the CERES organic matter (Godwin) leaves out the effects of
        # the mulch, and warns once a session (`input_messages`).
        self.mulch_warned: bool = getattr(previous, "mulch_warned", False)
        self.mulch_warning = False
        if mesom == "G" and self.control.rnmode in ("F", "Q") and meinf != "N":
            # IPSIM: a sequence with the CERES organic matter (Godwin) leaves out the effects
            # of the mulch, and warns once a session (MulchWarn), among the other warnings of
            # the input module (`input_messages`).
            meinf = "N"
            self.mulch_warning = previous is None or not getattr(previous, "mulch_warned", False)
            self.mulch_warned = True
        # OM_Place's notes on the default N and P of residues, once a session (see OmPlace)
        self.residue_note = getattr(previous, "residue_note", False)
        # The output files written so far in the session (OUTPUT.LST lists those that exist)
        self.files_written: set[str] = set(getattr(previous, "files_written", ()))
        # ... and the lists of the comma-separated files of the crop that have a line
        # (`cropsimpy.core.outputs.csv_crop_files`)
        self.csv_crop_lists: set[tuple[str, str]] = set(getattr(previous, "csv_crop_lists", ()))
        # The tables of `SimulationResult` that OPGROW and those like it (``daily``) and
        # MZ_OPNIT (``plant_n``) gave a line in the run, when it ends
        self.plant_tables: frozenset[str] = frozenset()
        # What IRRIG takes from ModuleData, with the names it has there: the potential
        # transpiration and the evaporation of SPAM and the runoff of WATBAL. No module sets
        # them before the rates of the day: on the first one they are those of the last day of
        # the run before, and without the water balance the runoff is so all the season.
        self.module_data: dict[str, float] = dict(
            previous.module_data
            if previous is not None
            else {"EOP": 0.0, "EVAP": 0.0, "RUNOFF": 0.0}
        )
        # Whether a run before left OVERVIEW.OUT open (`cropsimpy.core.reports`)
        self.overview_open: bool = getattr(previous, "overview_open", False)
        # Whether a run before of the session wrote to OVERVIEW.OUT, by the rules of DSSAT-CSM:
        # the run that makes the file writes its title
        self.overview_exists: bool = getattr(previous, "overview_exists", False)
        # The pest codes that PEST keeps from the last pest file read in the session (PID)
        self.pest_pid = getattr(previous, "pest_pid", None)
        # The crop, the model and the folder of the last run with a crop: IPEXP names the pest
        # file (FILEP) only for a crop, and a fallow keeps that of the crop before it
        self._pest_crop = getattr(previous, "_pest_crop", None)
        self.residue_p_note = getattr(previous, "residue_p_note", False)
        # The phosphorus and potassium switches (IPSIM): in capitals. A switch the experiment
        # does not give (None) is N here; without the water balance there is no phosphorus.
        iswpho = (options.phosp or "N").upper()[:1]
        iswpot = (options.potas or "N").upper()[:1]
        if iswwat == "N":
            iswpho = "N"
        _check_phosphorus_potassium(iswpho, iswpot, model, crop_code)
        if ecotype is None and model != "RICER" and not fallow:
            raise ValueError(f"{model} requires an ecotype")
        if iswpho == "H" and hedley is None and iswnit == "Y":
            from cropsimpy.io.hedley import read_hedley

            source = getattr(experiment, "_source_path", None)
            if source is not None and not self.control.carries_over:
                # IPHedley replaces the last character of FileX, including sequence files.
                fileh = source.with_name(source.name[:-1] + "H")
                if fileh.is_file():
                    hedley = read_hedley(fileh)
        # IPIBS: without the N balance there is no phosphorus either.
        if iswnit == "N":
            iswpho = "N"
        # The switches of the run that FILL_ISWITCH puts in ISWITCH. In the runs of a sequence
        # after the first (run modes F and Q) it keeps those of the first run: the water and N
        # balances, the phosphorus and potassium, the CO2 and the weather sources and every
        # method but the photosynthesis (the management, the tillage, the chemicals, the pests
        # and the symbiosis are those of the run).
        # CO2 option (IPSIM): any value but W, M and D is the static default in seasonal and
        # sequence runs and the measured values of the table (M) in the other run modes.
        ico2 = (options.co2 or " ").upper()
        if ico2 not in ("W", "M", "D"):
            ico2 = "D" if self.control.rnmode in "FNQS" else "M"
        self.iswitch = {
            "iswwat": iswwat, "iswnit": iswnit, "iswpho": iswpho, "iswpot": iswpot,
            "ico2": ico2, "mewth": methods.wther, "mesom": mesom, "meinf": meinf,
            "mesev": mesev, "mesol": mesol, "metmp": metmp, "meghg": meghg,
            "nswit": methods.nswit, "meevp": meevp, "mehyd": (methods.hydro or "R").upper(),
        }  # fmt: skip
        self._zonal_refused = False
        if previous is not None and self.control.rnmode in ("F", "Q"):
            self.iswitch = previous.iswitch
            first = self.iswitch
            self.iswwat = iswwat = first["iswwat"]
            self.iswnit = iswnit = first["iswnit"]
            iswpho = first["iswpho"]
            mesom, meinf, mesev = first["mesom"], first["meinf"], first["mesev"]
            mesol, metmp, meghg, meevp = (
                first["mesol"],
                first["metmp"],
                first["meghg"],
                first["meevp"],
            )
            if meevp == "Z" and model != "CRGRO" and not fallow:
                # PLANT's RUNINIT: the hourly energy balance of the first run is not for this
                # crop, whose runs and those after it take Priestley-Taylor's method instead.
                # (SPAM's own RUNINIT, which comes before, still saw Z; and STEMP, which the
                # energy balance never called and which starts in the first run only, then
                # divides by a depth of the profile that it never computed: see `Stemp`.)
                meevp = first["meevp"] = "R"
                self._zonal_refused = True  # PLANT says so in its RUNINIT (`_init_plant`)
        # The mulch intercepts rain, evaporates and holds back runoff with INFIL = R, S or M.
        # With any other value (N) DSSAT-CSM leaves those effects out and writes no Mulch.OUT.
        self.mulch_effects = meinf in ("R", "S", "M")
        self.iswpho = iswpho
        # The elements of the organic matter and of the residues (N_ELEMS of IPIBS)
        self.n_elems = (2 if iswpho in ("Y", "H") else 1) if iswnit == "Y" else 0
        # Whether ETINP has read the leaf angle of a species file in the session (`ETPhot`), and
        # whether SPAM calls ETPHOT in this fallow, and then the line that it adds to etphot.csv
        self.leaf_angle: bool = getattr(previous, "leaf_angle", False)
        self.leaf_fallow = bool(fallow) and (methods.photo or "C").upper() == "L"
        self.leaf_fallow_line = False
        self._last_etphot = getattr(previous, "_last_etphot", None)
        # What ETPHOT keeps from one run of the session to the next (see `EtphotMemory`)
        self.etphot_memory = getattr(previous, "etphot_memory", None)
        if self.etphot_memory is None:
            from cropsimpy.spam.etphot import EtphotMemory

            self.etphot_memory = EtphotMemory()
        if self.leaf_fallow:
            # The leaf-level photosynthesis stays L for a fallow, whose model is CROPGRO's
            # (IPEXP changes it to C for the other models only), and SPAM's initialization
            # calls ETPHOT, whose ETINP reads the leaf angle from the !*PHOT section of the
            # species file of the input module. A fallow has none of its own: DSSAT-CSM stops.
            if self.crop_species is None:
                # The first crop of the session: the species file has no name
                raise ValueError(
                    "ETPINP: a fallow with the leaf-level photosynthesis (PHOTO = L) reads the "
                    "photosynthesis parameters of a species file, and the fallow has none: "
                    "DSSAT-CSM stops (Treatment not found in input file)"
                )
            # The species file is that of the crop of a run before, which the input module
            # keeps for the fallow. Those of CROPGRO have the section. The others do not, and
            # ETINP takes the line that it read last (C80, which the end of a file leaves as it
            # was). Without one the leaf angle is zero and
            # LFANGD(2) = 0.974 * (1 - 1.109 * EXP(-1.037 * 0)) ** 1.408 is an invalid operation,
            # which DSSAT-CSM, compiled to trap it, stops on (ETINP of SPAM/ETPHOT.for).
            self.leaf_angle = self.leaf_angle or self.crop_species[2:5] == "GRO"
            if not self.leaf_angle:
                raise FloatingPointError(
                    "ETINP: a fallow with the leaf-level photosynthesis (PHOTO = L) takes the "
                    f"leaf angle from the species file of the crop before ({self.crop_species}), "
                    "which has no !*PHOT section: DSSAT-CSM stops with a floating point "
                    "exception (a power of a negative number in LFANGD)"
                )
        # Pest and disease option (IPSIM): in capitals. Y calls the generic pest module in
        # CERES-Maize and in CROPGRO, whatever the crop: it needs the pest coefficient file of
        # the crop model and the FileT of the experiment (`cropsimpy.crops.pest`), also in a
        # fallow, for which CROPGRO reads the FileT and does nothing else. O asks CERES-Maize
        # and CROPGRO for the damage of ozone.
        # CERES-Wheat and Barley (CSCER) take Y and simulate no damage: CSCER.for ends with
        # `cswdis = 'N'` and its call of Disease is commented out. Only OVERVIEW.OUT shows the
        # option (PESTS :Y).
        iswdis = (options.dises or "N").upper()
        # CROPSIM calls Disease with any option but N, also that of the ozone damage of CERES-Maize
        # and CROPGRO (CSCRP.for:261), and does not admit a blank one (CRP_SeasInit.for:186): the
        # stock 4.8.6.4 executable aborts with all of them before the first RATE.
        if model == "CSCRP" and not (options.dises or "").strip():
            raise IndexError(
                "CSCRP: the pest and disease option DISES is blank: DSSAT-CSM stops "
                "(CRP_SeasInit.for:186, substring out of bounds). N simulates none"
            )
        if model == "CSCRP" and iswdis != "N":
            raise FileNotFoundError(
                "CSCRP DISES=" + iswdis + ": CSDISEASE.for:292 opens an empty file name"
            )

        field_ = experiment.field(trt.fl)
        initial = experiment.initial_condition(trt.ic)
        control = self.control
        # A run of a sequence after the first: the soil, the field and the weather go on from
        # the run before (the input module reads no field, soil, initial conditions or soil
        # analysis, and the soil modules skip their initialization).
        carry = previous is not None and control.carries_over
        # What the input module has of the field, the initial conditions and the soil analysis
        self.soil_inputs = (
            previous.soil_inputs if carry
            else (field_, initial, experiment.soil_analysis(trt.sa))
        )  # fmt: skip
        # The start of the simulation as the input module reads it (IPEXP, IPSIM), against
        # which it checks the dates of the operations; and the start of the run, which is the
        # same but in the seasons of a seasonal run and in the runs of a sequence after the
        # first, where the driver of the runs sets it (CSM).
        # The first date of the weather file gives the century of the dates (Y4K_DOY).
        # A fallow without a planting level has the planting dates of the run before.
        kept = previous.planting_dates if previous is not None else (-99, -99)
        # MAKEFILEW reads WTHER in every run, also in those of a sequence, which keep the method
        # of the first one, and before IPSIM changes it to capitals (error 16)
        check_method(methods.wther or " ")
        self.yrsim_input, self.first_weather_date = weather_start(
            experiment, trt, weather, climate, generated, kept
        )
        self.yrsim_checked = simulation_start(experiment, trt, self.first_weather_date, False, kept)
        self.planting_dates = planting_dates(experiment, trt, self.first_weather_date, kept)
        # IPPLNT_Inp asks for a date only if planting is on the reported date, but IPSIM has not
        # read the option of the run yet: it is that of the run before in the session
        dated = planting is None or planting.pdate is not None or planting.edate is not None
        if previous is not None and previous.autplt.iplti == "R" and not dated:
            raise ValueError("the planting date is missing")
        # The input module then starts on the date of the initial conditions (START = I), and
        # writes its year into the name of the weather file (see Weathr).
        self.renamed: int | None = None
        # A run that starts on a date that the experiment does not give looks for a file whose
        # name has no year either
        self.unnamed = None
        if self.yrsim_input <= 0:
            field = experiment.field(trt.fl)
            self.unnamed = unnamed_file(
                _input_weather(experiment, trt, weather, generated),
                (field.wsta or "") if field else "",
                (methods.wther or " ").upper(),
            )
        if carry:
            self.yrsim_input = self.yrsim_checked  # INPUT_SUB reads no initial conditions
        elif self.yrsim_input < self.yrsim_checked:
            self.renamed = self.yrsim_checked // 1000
        if not carry:
            # IPSLIN and IPSLAN give it to the dates of the measurements of the soil too: one
            # of the year before the weather file has none, and DSSAT-CSM stops.
            analysis = experiment.soil_analysis(trt.sa)
            for measured in (initial and initial.icdat, analysis and analysis.sadat):
                if measured:
                    weather_century(to_yrdoy(measured), self.first_weather_date)
        if control.yrsim <= 0:
            control.yrsim = self.yrsim_input
        self.yrsim = control.yrsim
        self.start: date = start_date(self.yrsim)
        # The input module runs once per treatment, before the soil and weather
        # modules. Later seasons and forecast members reuse these inputs.
        self._inputs = (experiment, trt, controls, cultivar, ecotype, species)
        input_messages(self)
        # MAKEFILEW checks a changed input file before the run has a date: that of the year of
        # SDATE, whatever START is.
        field = experiment.field(trt.fl)
        sdate = from_yrdoy(
            weather_century(to_yrdoy(controls.general.sdate), self.first_weather_date)
        )
        with switches_of(self.idetl_before):
            self.input_filew = makefilew(
                _input_weather(experiment, trt, weather, generated),
                climate, methods.wther, sdate,
                previous.input_filew if previous is not None else None,
                field.wsta if field else None,
            )  # fmt: skip
        # RUNINIT is dated with the start of the run, or in a run of a sequence or of a farm
        # after the first with the day before it (CSM).
        control.yrdoy = self.yrsim
        if previous is not None and control.run > 1 and control.rnmode in ("F", "Q"):
            before = previous.yrdoy if control.rnmode == "Q" else incyd_run(self.yrsim, -1)
            control.yrdoy = before
        csm_note(control, experiment, trt, self.model_argument)
        control.crop, control.model, control.filex = crop_code, model, experiment.name
        self.fallow = fallow
        self.day = self.start - timedelta(days=1)  # The day being simulated
        self.yrdoy = to_yrdoy(self.day)
        self.das = 0  # Days from the day before the start of the simulation
        self.ended = False
        self.soil_input = soil  # The soil profile as read, for the header of the run (OPHEAD)

        # The modules
        # WTHER: the weather read (M, G) or generated (S, W); RSEED: the seed (IPSIM: 2150 if
        # it is not positive).
        rseed1 = controls.general.rseed if (controls.general.rseed or 0) > 0 else 2150
        wthmod = WthMod(experiment.environment(trt.me), self.first_weather_date)
        co2val = Co2Val(self.iswitch["ico2"], co2)
        if previous is not None:
            # The weather module keeps what it has read from one run to the next (IPWTH, the
            # weather generator, CO2VAL), and its RUNINIT decides what a new run changes.
            self.weathr = previous.weathr
            self.weathr._real = crop_real()
            self.weathr.runinit(
                weather, climate, self.iswitch["mewth"], rseed1, wthmod, co2val, generated
            )
        else:
            self.weathr = Weathr(
                weather, wthmod, co2val, real=crop_real(),
                climate=climate, mewth=self.iswitch["mewth"], rseed1=rseed1, control=control,
                generated=generated,
            )  # fmt: skip
        # The site of the run that OPSUM writes (SiteData): it stays from one run to the next,
        # and the input module puts the field's again but in a run of a sequence after the
        # first (IPFLD).
        self.site = previous.site if previous is not None else SiteData()
        if not carry:
            self.site.ipfld(field_)
        # What OPSUM keeps from one run of a session to the next
        self.opsum = previous.opsum if previous is not None else Opsum()
        # Tillage option (IPSIM): in capitals, and N if it is blank. Y and R switch it on.
        iswtil = (options.till or "N").upper()
        # The fraction of each layer in contact with roots (FracRts of LAND), which the plant
        # and the soil P models share, with what RootSoilVol keeps: both go on from one run of
        # a session to the next.
        self.rootsoilvol = previous.rootsoilvol if previous is not None else RootSoilVol()
        # SoilPBalSum: what it keeps goes on from one run of a session to the next.
        self.pbalsum_memory = previous.pbalsum_memory if previous is not None else SoilPBalSum()
        # OpSoilPi and SoilPiBal keep the sums of the last season that started them, which a
        # season that ends before SoilPi starts reports again (`_soilpi_seasinit`).
        self.opsoilpi_memory = previous.opsoilpi_memory if previous is not None else None
        self.soilpibal_memory = previous.soilpibal_memory if previous is not None else None
        self.soilpi_started = False
        # DLTPI1, which SoilOrg keeps from run to run (see `dltpi1`)
        self._dltpi1 = previous.dltpi1 if previous is not None else 0.0
        if carry:
            assert previous is not None
            # SOILDYN's RUNINIT returns at once, and the soil keeps the properties that the
            # runs before gave it; the soil water, the organic matter, the inorganic N, the
            # mulch, the methane and the soil temperature go on from where they were.
            self.soilprop = previous.soilprop
            self.mulch = previous.mulch
            self.soildyn = previous.soildyn
            self.watbal = previous.watbal
            self.watbal.runinit_sequence(iswwat, meinf, mesev, meevp)
            self.soilorg = previous.soilorg
            self.soilorg.runinit_sequence(crop_code, iswnit)
            self.methane = previous.methane
            self.soilni = previous.soilni if iswnit == "Y" else None
            self.nbalsum = previous.nbalsum
            self.soilpi = previous.soilpi
        else:
            self.soilprop, sw = read_soil(
                soil, mesol, iswwat, initial, iswnit, experiment.soil_analysis(trt.sa),
                pmalb=field_.pmalb if field_ else None,
                pmwd=field_.pmwd if field_ else None,
                rowspc=planting.plrs if planting else None,
                defaults_length=previous.soilprop.defaults_length if previous is not None else 0,
                # SOILDYN's warning on the texture that CENTURY needs: in the first run of a
                # seasonal, sequence or forecast analysis only
                century_note=mesom == "P"
                and (control.rnmode not in "QFNY" or (control.run == 1 and control.repno == 1)),
                iswpho=iswpho,
            )  # fmt: skip
            # WBAL reads the previous mulch evaporation for its day-zero row.
            # LAND initializes SPAM only after the soil reports are written. MULCHWATER sets the
            # water that comes with new residues when a season starts only for an infiltration
            # method that accounts for the mulch: with another one WBAL goes on adding every
            # day the water of the last day of the run before.
            self.mulch = Mulch()
            if previous is not None:
                self.mulch.mulchevap = previous.mulch.mulchevap
                self.mulch.newmulchwat = previous.mulch.newmulchwat
            self.soildyn = Soildyn(self.soilprop, iswwat, meinf, iswtil)
            if previous is not None:
                self.soildyn.carry_over(previous.soildyn)
            self.watbal = Watbal(
                self.soilprop,
                sw,
                iswwat,
                meinf,
                mesev,
                meevp,
                fldd=_or_missing(field_.fldd) if field_ else 0.0,
                flds=_or_missing(field_.flds) if field_ else -99.0,
                icwd=_or_missing(initial.icwd) if initial else -99.0,
                drains=previous.watbal.tiledrain if previous is not None else None,
            )
            if mesom == "P":
                # CENTURY, which does nothing without the water balance. What its routines
                # keep for the session goes on from the run before.
                memory = getattr(previous, "century_memory", None) or CenturyMemory()
                before = getattr(previous, "soilorg", None)
                nh4i, no3i = initial_nitrogen(initial, self.soilprop.input_depths, iswwat, iswnit)
                self.soilorg = Century(
                    self.soilprop, crop_code, initial, iswnit, iswwat, control,
                    field_history=_field_history(field_),
                    memory=memory, somlite=before.somlite if before is not None else None,
                    nh4i=nh4i, no3i=no3i, iswpho=iswpho, hedley=hedley,
                )  # fmt: skip
            else:
                # SoilOrg runs without a water balance too: its switch of the water balance
                # is never set (ISWWAT is a local variable that its RUNINIT leaves blank).
                self.soilorg = SoilOrg(self.soilprop, crop_code, initial, iswnit, iswpho)
                self.soilorg.dltpi1 = self._dltpi1
            # Methane, which SoilOrg calls. A run after the first that solved its steady-state
            # model in a DSSAT-CSM session starts it without a buffer (see ArahModel).
            before = getattr(previous, "methane", None)
            self.methane = Methane(
                self.soilprop, iswnit, first_run=before is not None or control.run == 1
            )
            if before is not None:
                self.methane.inherit(before)
            self.soilni = (
                SoilNi(self.soilprop, initial, iswwat, self.iswitch["nswit"] or 0, self.yrsim)
                if iswnit == "Y"
                else None
            )
            self.nbalsum = SoilNBalSum()
            # The inorganic P of the soil (SoilPi), called whatever the phosphorus switch
            self.soilpi = SoilPi(
                self.soilprop, iswpho, self.rootsoilvol, hedley, filex_name(experiment.name)
            )
        # The nitrate and the ammonium that SOIL and LAND keep from run to run (`MineralN`)
        self.mineral_n = MineralN()
        if previous is not None:
            self.mineral_n.carry_over(previous.mineral_n, previous.soilni)
        if self.soilni is None:
            self.mineral_n.without_balance(control.run, control.rnmode)
        elif not carry:
            self.soilni.keep_deeper_layers(self.mineral_n)
        # What the rice model gives LAND of the flood water, which keeps it from run to run
        self._floodn = previous.floodn_kept if previous is not None else FloodN()
        if self.soilni is not None:
            self.soilni.floodchem.floodn.keep(self._floodn)
        self.mesom = mesom
        self.century = self.soilorg if isinstance(self.soilorg, Century) else None
        if self.century is not None:
            self.century_memory = self.century.memory
            self.century.idetl = self.switches.idetl
            # The organic N balance of CENTURY (SoilNoBal_C), which SoilNBalSum takes
            self.soilnobal_c = SoilNoBalC(
                self.switches.idetl in ("A", "D") and self.wants("SoilNoBal.OUT"),
                # SoilNoBal_C returns at once, and does not set what it keeps, without the
                # outputs of the nitrogen or with a verbosity of 0 or N
                self.century.memory
                if iswnit == "Y"
                and self.switches.idetn != "N"
                and self.switches.idetl not in ("0", "N")
                else None,
                # SOILCBAL, which CENTURY calls first, sets HARVRES to zero outside a
                # sequence when it runs: with the carbon outputs (CAOUT) and a verbosity
                # other than 0
                self.switches.idetc != "N" and self.switches.idetl != "0",
            )
            if iswnit == "Y":
                self.nbalsum = CenturyNBalSum(self.soilnobal_c)
        elif previous is not None:
            self.century_memory = getattr(previous, "century_memory", None)
        if self.soilni is not None:
            # The denitrification method, which SOILNI reads from the switches of the run
            self.soilni.meghg = meghg
        self.iswtil = iswtil
        self.meevp = meevp
        self.iswdis = iswdis
        self.path_t = path_t
        self.latitude = weather.lat if weather is not None else 0.0
        from cropsimpy.spam._et_real import Spam as RealSpam

        spam_class = RealSpam if crop_real() else Spam
        self.spam = spam_class(
            self.soilprop, crop_code, iswwat, meevp, meinf, mesev, metmp,
            control=control,
            # What SOILT_EPIC (METMP = E) keeps from one run of the session to the next
            epic_memory=previous.spam.epic_memory if previous is not None else None,
        )  # fmt: skip
        # ET.OUT and SoilWat.OUT print means over the days between two lines: their modules
        # keep the sums when the daily files are not written every day. ET.OUT, whose sums
        # cost time every day, is then produced only if it is asked for.
        self.et_daily = self.frop == 1 or self.wants("ET.OUT")
        self.spam.keep_means(self.frop > 1 and self.et_daily)
        self.watbal.means = self.frop > 1
        if previous is not None:
            # What SPAM and the soil modules keep from the run before, which their
            # initialization does not set again (see `_carry_over`).
            self._carry_over(previous, carry)
        else:
            self._mharvest = 0, 0.0  # ModuleData's, at the start of the process
        self._prior_omplace = previous.omplace if previous is not None else None
        self._prior_fert = previous.fert if previous is not None else None
        if self._prior_fert is not None:
            self._prior_fert.check_detail()  # IPEXP reads the name of the crop (GET_CROPD)
        self._prior_irrig = previous.irrig if previous is not None else None
        self._prior_till = previous.till if previous is not None else None
        self._read_management(previous.autplt.pudltime if previous is not None else 0)
        self.yrend = -99  # Last day of the season, once it is known
        # The date of the last line of OpSoilPi in the run before (see `_soilpi_seasinit`)
        self.soilpi_date = 0
        if previous is not None:
            before = previous.opsoilpi
            self.soilpi_date = before.written_date if before is not None else previous.soilpi_date
        # What CER_Output (CSCER) keeps from one run of the session to the next
        self.cer_memory = getattr(previous, "cer_memory", None) or CerOutputMemory()
        # The CSCER module survives intervening runs of other crop models.
        self._cscer_state = previous._cscer_state if previous is not None else None
        # The measurements of the experiment of that state, by the names of `_MEASURED`
        # ... and those of the experiment of this run
        self._own_measured: dict[str, Any] | None = None
        self._cscer_measured: dict[str, Any] | None = (
            previous._cscer_measured if previous is not None else None
        )
        self._ixim_state = previous._ixim_state if previous is not None else None
        # The last crop that MZ_CERES simulated in the session: CERES-Maize, IXIM or sweet corn
        self._mz_ceres_state = previous._mz_ceres_state if previous is not None else None
        self._last_whaps = previous._last_whaps if previous is not None else None
        self._cscrp_state = previous._cscrp_state if previous is not None else None
        # So does CROPGRO: the last crop that it simulated in the session, whatever ran since.
        self._last_crgro = previous._last_crgro if previous is not None else None
        # ... and FRESHWT, the file of its fresh weights
        self.fresh_file = getattr(previous, "fresh_file", None) or FreshFile()
        # And CERES-Sorghum and CERES-Rice: the last crop of each model in the session
        self._last_ceres = dict(previous._last_ceres) if previous is not None else {}
        # And P_Plant, which the crop models share: that of the last crop that ran it
        self._last_pplant = previous._last_pplant if previous is not None else None
        # What SenLig_Ceres (the CERES models) keeps from one run of the session to the next
        self.senlig = getattr(previous, "senlig", None) or SenLig()
        # What MZ_OPGROW keeps from one run of the session to the next, whatever the crop
        # models of the runs in between
        self.opgrow = getattr(previous, "opgrow", None) or OpGrow()
        self._init_plant()
        self._carry_crop(previous.plant if previous is not None else None)

        self.tsomc_init = 0.0  # Carbon in the humus when the season starts, kg/ha
        self.co2enc = 0.0  # Net CO2 emitted since then, estimated from that carbon, kg C/ha
        self.co2enc_y = 0.0  # The same, the day before
        # What the output phase of the last day leaves for the end of the season: the emissions
        # (OpN2O, OpGHG) and the organic C of the soil and the surface (SOILCBAL). A season that
        # ends before its first day reports those of the last day simulated before it, of its
        # run or of another run of the session.
        self.emissions: dict[str, float] = (
            previous.emissions
            if previous is not None
            else {"N2OEM": 0.0, "CO2EM": 0.0, "TCEQM": 0.0}
        )
        self.soilcbal_totalc: float = previous.soilcbal_totalc if previous is not None else 0.0
        self.totir = 0.0  # Irrigation applied, as the crop knows it, mm
        self.irramt = 0.0  # Irrigation that reaches the soil today, mm
        # The dry matter of the tops of the crop as ModuleData holds it (PLANT BIOMAS, kg/ha),
        # which the EPIC soil temperature reads: OPVIEW puts it in the outputs of each day, and
        # CSCER and CSCRP never call OPVIEW. It goes on from one run of a session to the next.
        self.biomas = previous.biomas if previous is not None else 0.0
        self.wvars: WeatherVars = self.weathr.vars
        self._zeros1 = [0.0] * (NL + 1)

    def _read_management(self, pudltime: int) -> None:
        """Read the management of the season, and keep its messages for the ``SEASINIT``.

        LAND calls MGMTOPS after WEATHR: its messages follow those on the weather file.
        """
        self.management_messages = HeldMessages()
        with collect(self.management_messages):
            self._init_management(pudltime)

    def _init_management(self, pudltime: int) -> None:
        """Read the management of the season (``MGMTOPS``, ``INIT``).

        DSSAT-CSM's management modules read their inputs every season, check them against the
        start of the simulation of the input module, and move their dates to the season of a
        seasonal run or to the run of a sequence (``move_dates``). They are called in
        ``MGMTOPS``'s order.
        """
        experiment, trt, controls, *_ = self._inputs
        control = self.control
        options, management = controls.options, controls.management
        crop_code = control.crop
        iswwat, iswnit, iswtil = self.iswwat, self.iswnit, self.iswtil
        yrsim, first = self.yrsim_input, self.first_weather_date
        checked = self.yrsim_checked  # IPEXP reads the operations before the initial conditions
        harvest = experiment.harvest(trt.mh)
        ihari = (management.harvs or "M").upper()
        if control.run != 1 and control.rnmode == "Q" and crop_code == "FA" and ihari != "D":
            # MGMTOPS: a fallow of a sequence takes the years that its operations move by from
            # its harvest date, the first one on or after the start of the run (IPAHAR).
            harvests = input_harvests(harvest, ihari, checked, first)
            hdate = harvests[0][0] if harvests else -99
            yrs = int(control.yrsim / 1000)
            yro = int(hdate / 1000)
            idate = hdate - yro * 1000
            yrdif = yrs - yro
            if (yro + yrdif) * 1000 + idate < control.yrsim:
                yrdif = yrdif + 1
            control.yrdif = yrdif

        # Planting option (IPSIM): in capitals. A is automatic and F forced planting; any other
        # value is planting on the reported date.
        planting = experiment.planting(trt.mp)
        iplti = (management.plant or " ").upper()
        reported = -99
        if planting is not None:
            pdate = planting.pdate
            if (controls.general.start or "").upper() == "E":
                pdate = planting.edate  # IPEXP: the crop is planted on its emergence date
            reported = weather_century(to_yrdoy(pdate), first) if pdate is not None else -99
        sdate = controls.general.sdate
        self.autplt = AutPlt(
            controls.planting,
            iplti,
            crop_code,
            reported,
            yrsim,
            plme=planting.plme if planting else None,
            pudltime=pudltime,
            first_weather_date=first,
            sdate=weather_century(to_yrdoy(sdate), first) if sdate is not None else -99,
            ideto=self.switches.ideto,
        )
        self.autplt.move_dates(control)
        self.yrplt = self.autplt.yrplt
        if self.yrplt < self.yrsim and not self.fallow and iplti not in ("A", "F"):
            # LAND, SEASINIT
            raise ValueError("the planting date is before the start of the simulation")
        # The management module ends the season from the maturity date that the crop reports,
        # or on a date of its own (AUTHAR). CSCER also ends it itself, when it harvests.
        self.harvests = input_harvests(harvest, ihari, checked, first)
        self.authar = AutHar(
            harvest, controls.harvest, ihari, checked, controls.planting, first_weather_date=first,
            ideto=self.switches.ideto,
        )  # fmt: skip
        self.authar.move_dates(control)
        self.authar.harvf = getattr(self, "_prior_harvf", 0)
        # Chemical option (IPSIM): in capitals. The applications change nothing (Chemical).
        iswche = (options.chem or "N").upper()
        chemicals = None
        if iswche == "Y" and trt.mc:
            # IPCHEM finds no application of a level that the experiment lacks.
            chemicals = next((c for c in experiment.chemicals if c.level == trt.mc), None)
        self.chemical = Chemical(chemicals, iswche, checked, bool(experiment.chemicals), first)
        self.chemical.move_dates(control)
        # Fertilizer option (IPSIM): in capitals. Fert_Place applies the fertilizer without a
        # nitrogen balance too: only the soil modules that would take it up are off.
        fertilizer = experiment.fertilizer(trt.mf)
        prior_fert = getattr(self, "fert", None) or self._prior_fert
        iswpho, iswpot = self.iswitch["iswpho"], self.iswitch["iswpot"]
        self.fert = FertPlace(
            fertilizer, (management.ferti or " ").upper(), checked, iswnit, iswpho, iswpot,
            first_weather_date=first,
        )  # fmt: skip
        if prior_fert is not None:
            self.fert.keep(prior_fert)
        if self.model == "CSCER" and control.crop != "FA":
            # CSCER reads the descriptions of its measurements (GETDESC) when a season starts:
            # DATA.CDE is opened as the unit of DETAIL.CDE, which is closed.
            self.fert.cde_at_end = False
        self.fert.move_dates(control)
        self.fertdata = FertData()
        # Residue option (IPSIM): in capitals; a blank applies nothing, as any unknown value.
        # OM_Place keeps the date, the depth and the material of its last application, and its
        # mixing, from one season and one run to the next (a run without residues reports an
        # application of nothing on the date of the last one of the run before).
        prior = getattr(self, "omplace", None) or self._prior_omplace
        self.omplace = OmPlace(
            experiment.residue(trt.mr),
            controls.residues,
            (management.resid or " ").upper(),
            checked,
            iswnit=iswnit,
            n_msg=self.residue_note,
            iswpho=iswpho,
            p_msg=self.residue_p_note,
            first_weather_date=first,
        )
        if prior is not None:
            self.omplace.keep(prior)
        self.omplace.move_dates(control)
        self.residue_note = self.omplace.n_msg
        self.residue_p_note = self.omplace.p_msg
        prior_till = getattr(self, "till", None) or self._prior_till
        self.till = Till(
            experiment.tillage(trt.mt),
            iswtil,
            checked,
            control,
            first,
            prior_till.tillvals if prior_till is not None else None,
        )
        # Irrigation option (IPSIM): in capitals.
        automatic = [controls.irrigation] if controls.irrigation is not None else []
        check_level_order(experiment.irrigations, trt.mi)
        self.irrig = Irrig(
            experiment.irrigation(trt.mi),
            (management.irrig or " ").upper(),
            iswwat,
            yrsim,
            [*automatic, *controls.irrigation_stages],
            self.soilprop.dlayr,
            before=getattr(self, "irrig", None) or self._prior_irrig,
            first_weather_date=first,
            yrsim_checked=checked,
        )
        self.irrig.move_dates(control)
        # The flood water of a field with bunds (FloodWatType), which the irrigation, the
        # flood management, the water balance, the soil-plant-atmosphere module, the
        # inorganic and organic N and the methane share. The irrigation level sets its bunds
        # and its puddling.
        self.floodwat = FloodWat(nbund=self.irrig.nbund, puddled=self.irrig.puddled)
        self.paddy = PaddyMgmt()
        # The report of the management operations (OpMgmt) looks at the options. An option of
        # fertilizer that is not one of DSSAT-CSM's is N (Fert_Place).
        iferi = (management.ferti or " ").upper()
        self.opmgmt = OpMgmt(
            self.irrig.iirri,
            iferi if iferi in "AFRDN" else "N",
            (management.resid or " ").upper(),
            iswtil,
            iswche,
            iswnit,
            crop_code,
            iswpho=iswpho,
            iswpot=iswpot,
            run=control.run,
            idetr=self.switches.idetr,
        )

    def _seasinit_multi(self) -> int:
        """Return the season number that the crop model sees in its ``SEASINIT`` (``MULTI``).

        The crop of the first season is created while the run starts (``RUNINIT``), when CSM
        has ``MULTI`` at zero; CSM sets it to one before ``SEASINIT``, but for the members of
        a forecast ensemble (mode ``Y`` with several years), which keep the zero. IPPROG moves
        the dates of the pest observations by ``MULTI - 1`` years.
        """
        control = self.control
        if control.multi == 0 and not (control.rnmode == "Y" and control.nyrs > 1):
            return 1
        return control.multi

    def _pest(self):
        """Return the pest module of the crop model, if the crop has one this season."""
        plant = getattr(self, "plant", None)
        if plant is None:
            return None
        if plant.ceres is not None:
            return plant.ceres.pest
        if plant.crgro is not None:
            return plant.crgro.state.pest
        return None

    def _init_plant(self) -> None:
        """Create the crop model of the season (``PLANT``, ``RUNINIT`` and ``SEASINIT``)."""
        # RUNINIT comes once a run: not in the seasons after the first of a seasonal run, nor in
        # the members of a forecast after the first, for which MULTI stays at zero
        runinit = getattr(self, "plant", None) is None
        if not runinit:
            self._floodn = self.floodn_kept  # What the season before left in LAND
        hold_crop_season()
        experiment, trt, controls, cultivar, ecotype, species = self._inputs
        options, management = controls.options, controls.management
        iswnit = self.iswnit
        planting = experiment.planting(trt.mp)
        path_t = self.path_t
        source = getattr(experiment, "_source_path", None)
        if self.iswdis == "Y" and path_t is None and source is not None:
            from cropsimpy.crops.pest import observation_file

            path_t = observation_file(source, self.crop_code)
        if self.iswdis == "Y" and self.fallow and self.model == "CRGRO":
            # CROPGRO starts the pest module of a fallow too. IPPARM reads the pest file of the
            # last crop of the session, and stops DSSAT-CSM if that crop has none; with no crop
            # before there is no file to read. IPPROG stops DSSAT-CSM if there is no FileT, and
            # compares its headers with the pests of that file (it warns "No valid pest types
            # found in T file" if none matches). A fallow has no crop to damage.
            from cropsimpy.crops.pest import MAXPEST, ipparm, ipprog, pest_file

            if self._pest_crop is not None:
                crop, model, folder = self._pest_crop
                path_p = pest_file(crop, model, experiment_dir=folder)
                self.pest_pid = ipparm(path_p, self.pest_pid)[0]
            pid = self.pest_pid if self.pest_pid is not None else ["     "] * (MAXPEST + 1)

            if path_t is None or not Path(path_t).is_file():
                raise ValueError(
                    "pests and diseases (DISES = Y) in a fallow: DSSAT-CSM stops when it "
                    "cannot open the FileT of the experiment (IPPROG)"
                )
            ipprog(path_t, pid, self.yrplt, trt.n, first_weather_date=self.first_weather_date)
        if not self.fallow:
            folder = source.parent if source is not None else None
            self._pest_crop = (self.crop_code, self.model, folder)
        mepho = (controls.methods.photo or "C").upper() if self.model == "CSCRP" else "C"
        if mepho == "L":  # IPSIM keeps the leaf-level photosynthesis for CROPGRO alone
            mepho = "C"
        if self.model == "CRGRO":
            if not self.fallow:
                mepho = (controls.methods.photo or "L").upper()
            if source is not None:
                # IPEXP names FileA after the FileX (EXPER.CG, with A): UFGA7801.SNA beside
                # UFGA7801.SNX, whatever the crop of the treatment.
                from cropsimpy.crops.pest import observation_file

                file_a = observation_file(source, self.crop_code, "A")
                if not self.observed and file_a.is_file():
                    # READA_Y4K takes measurements by position. Only OPHARV knows
                    # which fields are dates and which season a bare day belongs to.
                    from cropsimpy.crops.crgro.evaluate import read_filea

                    self.observed = read_filea(file_a)
        if self._zonal_refused:
            # PLANT's RUNINIT, after those of the weather, the soil and SPAM
            warning(
                "PLANTS",
                [
                    "You have specified use of the Zonal evapotranspiration",
                    f"option, which is not available for crop {self.control.crop:2s}.",
                    "The Priestly-Taylor potential evapo-transpiration ",
                    "option will be used.",
                ],
            )
        self.plant = Plant(
            PlantSetup(
                model=self.model,
                crop_code=self.control.crop,
                cultivar=cultivar,
                ecotype=ecotype,
                species=species,
                planting=planting,
                management=management,
                harvests=self.harvests,
                fertilizer=experiment.fertilizer(trt.mf),
                soilprop=self.soilprop,
                yrsim=self.yrsim,
                # CER_Init reads YEARSIM from the date of RUNINIT. In a sequence and in a farm
                # this is the day before the start of the run, before SEASINIT.
                runinit_yrdoy=(
                    self.control.yrdoy if self.control.rnmode in ("F", "Q") else self.yrsim
                ),
                cscer_kept=(
                    self.model == "CSCER"
                    and self._cscer_state is not None
                    and self._cscer_state.cflinit == "Y"
                ),
                yrplt=self.yrplt,
                iswwat=self.iswwat,
                iswnit=iswnit,
                iswpho=self.iswitch["iswpho"],
                iswpot=self.iswitch["iswpot"],
                iswdis=self.iswdis,
                mepho=mepho,
                isimi=controls.general.start or "S",
                # IPSIM disables fixation for non-legumes even when FileX requests it.
                iswsym=(options.symbi or "N").upper() if self.crop_code in NFIX_CROPS else "N",
                initial=experiment.initial_condition(trt.ic),
                latitude=self.latitude,
                path_t=Path(path_t) if path_t is not None else None,
                pest_pid=self.pest_pid,
                experiment_dir=source.parent if source is not None else None,
                treatment_number=trt.n,
                multi=self._seasinit_multi(),
                rnmode=self.control.rnmode,
                yrdif=self.control.yrdif,
                frop=self.frop,
                idetl=self.switches.idetl,
                growth_report=self.switches.idetg == "Y",
                idetg=self.switches.idetg,
                nitrogen_report=self.switches.idetg != "N" and self.switches.idetn != "N",
                harvfrac=self.authar.harvfrac,
                automatic_planting=controls.planting,
                automatic_harvest=controls.harvest,
                meevp=self.meevp,
                mesom=self.mesom,
                runinit=runinit,
                first_weather_date=self.first_weather_date,
                rootsoilvol=self.rootsoilvol,
                plantp_outputs=self._plantp_outputs(),
                senlig=self.senlig,
                opgrow=self.opgrow,
                **_cscer_run(experiment, trt, controls),
            )
        )
        self.plant.control = self.control
        if self.model == "RICER" and self.plant.ceres is not None:
            if self.soilni is None:
                self.plant.ceres.state.floodn.keep(self._floodn)
            # RI_NUPTAK sets the N that the crop takes up from the flood water to zero when the
            # season starts. The other models leave that of the last day of the rice before.
            floodn = self.floodn_kept
            floodn.frnh4u = floodn.frno3u = 0.0
        if self.plant.cscer is not None:
            # What CER_Output keeps from the runs before
            if self.model == "CSCER":
                self.plant.cscer.use_memory(self.cer_memory)
                # The two blocks of CER_Output that work out the productivity of the
                # resources: that of OVERVIEW.OUT, and the one for a run without it
                self.plant.cscer.productivity = (
                    self.switches.ideto in ("Y", "E", "N") or self.switches.idetl == "A"
                )
            # CER_Growth takes the planting date of CSM in some run modes
            self.plant.cscer.state.rnmode = self.control.rnmode
        if self.plant.ceres is not None:
            # HRes_Ceres leaves residues to the next crop only in a sequence
            self.plant.ceres.rnmode = self.control.rnmode
        self.crop = self.plant.cscer or self.plant.ceres or self.plant.crgro
        pest = self._pest()
        if pest is not None:
            self.pest_pid = pest.pid
        self.etphot = None
        # SPAM calls ETPHOT for the leaf-level photosynthesis and for the energy balance: a
        # run of a sequence with PHOTO = C that keeps the EVAPO = Z of the first one has the
        # second without the first.
        zonal = self.meevp == "Z" and not self.fallow
        if self.plant.crgro is not None and (mepho == "L" or zonal):
            from cropsimpy.crops.crgro.inputs import planting_inputs
            from cropsimpy.spam.etphot import ETPhot

            rows = planting_inputs(planting)
            self.etphot = ETPhot(
                cultivar, species, rows["rowspc"], rows["azir"], self.soilprop,
                ecotype=ecotype, iswdis=self.iswdis, meevp=self.meevp, iswwat=self.iswwat,
                memory=self.etphot_memory, runinit=runinit, mepho=mepho,
            )  # fmt: skip
            self.leaf_angle = True
            # (ETPHOT sets the photosynthesis of the day to zero when a season starts, and
            # without PHOTO = L nothing sets it again: `fallow_output`.)
            self._last_etphot = self.etphot if self.etphot.leaf else None
        self.plant.set_yrplt(self.yrplt)
        # The crop coefficients of the species for the ASCE evapotranspiration methods.
        self.spam.petstate.skc = self.plant.skc
        self.spam.petstate.kcbmax = self.plant.kcbmax

    def _plantp_outputs(self) -> OpPlantP | None:
        """The outputs of the plant P model (``OpPlantP``), if they are asked for.

        ``OpPlantP`` writes nothing for a fallow, without the phosphorus model, without the
        outputs of the minerals (``MIOUT``) or with a verbosity of ``0`` or ``N``.
        """
        s = self.switches
        self.plantp_op: OpPlantP | None = None
        if self.fallow or s.idetp == "N" or s.idetl in ("N", "0") or self.iswpho == "N":
            return None
        names = ("PlantP.OUT", "PlantPBal.OUT", "plantp.csv")
        if not any(self.wants(name) for name in names):
            return None
        self.plantp_op = OpPlantP(daily=s.idetl in ("A", "D"), csv=self.wants("plantp.csv"))
        return self.plantp_op

    def _carry_over(self, previous: "Land", carry: bool) -> None:
        """Take from the run before what DSSAT-CSM's modules keep from one run to the next.

        Variables that a Fortran module keeps (``SAVE``) and that neither its ``RUNINIT`` nor
        its ``SEASINIT`` set again reach the next run of the session. In a run of a sequence
        after the first (``carry``), that is everything of the soil, by design; in the other
        run modes it is a few variables, found by comparing the runs of DSSAT-CSM in one session
        with the same runs one at a time.
        """
        # LAND keeps the soil temperature (ST) of the last day of the run before: SoilNi's
        # initialization, which comes before SPAM's, takes yesterday's temperature factor of
        # the nitrification from it.
        # WATBAL keeps the runoff of the last day (see `Watbal.seasinit`).
        self.watbal.runoff = previous.watbal.runoff
        # ModuleData keeps MHARVEST % HARVF from the run before.
        self._prior_harvf = previous.authar.harvf
        self._mharvest = previous._in_season_harvest()
        # LAND keeps the potential root water uptake of the last day (TRWUP), which SPAM sets
        # to zero when a season starts but with the hourly energy balance (see `Spam.seasinit`).
        self.spam.trwup = previous.spam.trwup
        # PETMEY keeps its temperatures of the last three days, which it sets again in the first
        # days after YRSIM: not in a season without a date of start (see `petmey`).
        new_pet, old_pet = self.spam.petstate, previous.spam.petstate
        new_pet.tavt, new_pet.tavy1, new_pet.tavy2 = old_pet.tavt, old_pet.tavy1, old_pet.tavy2
        old, new = previous.spam.stemp, self.spam.stemp
        if carry and type(new) is type(old):
            self.spam.stemp = old
        elif carry and isinstance(new, Stemp) and isinstance(old, Stemp):
            # Changing crop can switch the arithmetic of STEMP within one sequence.
            # Keep the incoming implementation and continue with yesterday's state.
            new.continue_from(old)
        else:
            new.st = list(old.st)
        # The last soil N module of the session: a run without the nitrogen balance does not
        # call SOILNI, which then still has what the run before it left.
        last_soilni = previous.soilni or getattr(previous, "_last_soilni", None)
        self._last_soilni = last_soilni
        if self.soilni is not None and last_soilni is not None and not carry:
            # SOILNI keeps the N2O and the NO of the nitrification of the last day, which the
            # integration at the start of the next season adds to their cumulative totals.
            self.soilni.n2onitrif = list(last_soilni.n2onitrif)
            self.soilni.tnofluxd = last_soilni.tnofluxd
            # N2Oemit sets the N2O of the layers of the soil only, and N2O.OUT prints four at
            # least: the fourth of a soil of three layers is that of the run before.
            self.soilni.n2o.n2oflux = list(last_soilni.n2o.n2oflux)
            # Denit_DayCent keeps its results of the last day (see DenitDayCent).
            self.soilni.denit_daycent.keep(last_soilni.denit_daycent)
            # FCHEM retains its saved flood concentrations until the next flood.
            self.soilni.floodchem.fchem.keep(last_soilni.floodchem.fchem)
        if not carry:
            self.nbalsum.litei = previous.nbalsum.litei  # (see SoilNBalSum.seasinit)
        if isinstance(self.soilorg, Century):
            # HARVRES as SOIL sees it when the season starts: the residues that the crop of
            # the run before left at harvest (PLANT sets it to zero after the soil has used it),
            # which CENTURY adds to the soil in a sequence, and whose N SoilNoBal_C reports in
            # any run after the first. CROPGRO, which simulates the fallows too, sets HARVRES
            # to zero when a run starts (RUNINIT) outside a sequence: the soil sees none.
            if self.model == "CRGRO" and self.control.rnmode not in ("Q", "F"):
                self.soilorg.harvres = Residues()
            else:
                self.soilorg.harvres = _harvres(previous.plant)
            self.soilorg.prev_crop = previous.crop_code
        elif carry:
            # The residues that the crop of the run before left at harvest (HARVRES), which
            # SoilOrg adds to the soil, and that crop (PREV_CROP).
            self.soilorg.harvres = list(previous.plant.harvres)
            self.soilorg.harvres_n = list(previous.plant.harvres_n)
            self.soilorg.harvres_p = list(previous.plant.harvres_p)
            self.soilorg.prev_crop = previous.crop_code
        if not carry:
            # SoilPi keeps, from one run of a session to the next, the fraction of the labile P
            # of the root zone of the last immobilization that had P to take (PFracRts).
            self.soilpi.pfracrts = previous.soilpi.pfracrts
            # ... and the totals of the profile, until it integrates.
            for name in ("spiactprof", "spilabprof", "spistaprof", "spitotprof"):
                setattr(self.soilpi, name, getattr(previous.soilpi, name))

    def _carry_crop(self, old: Plant | None, season: bool = False) -> None:
        """Take from the crop model what it keeps from its last run of the session.

        ``old`` is the crop of the run before. CERES-Sorghum and CERES-Rice take what they
        keep (``SAVE``, see their ``carry_over``) from their own last crop of the session,
        whatever ran since: the rice that follows a wheat in a rotation and does not germinate
        ends with the anthesis date and the grain weight of the rice of the year before.
        CSCER keeps the variables of its module that its initialization does not set (see
        `cropsimpy.crops.cscer.saved`): the crop of a run after the first starts with those
        that the crop of the run before left, for example its cold hardening. ``season`` is a
        season of a seasonal run after the first, which no ``RUNINIT`` precedes.

        CROPGRO keeps its variables too (``SAVE``, see `Crgro.carry_over`), and neither the
        run of another crop model nor a fallow, for which it skips its routines, changes them:
        the soybean that follows a wheat or a fallow in a rotation starts with what the soybean
        of the year before left, for example the ``SDPROR`` with which ``GROW`` computes the
        respiration cost of the seed (``CPFSD1``) when the run starts.

        ``P_Plant``, the phosphorus of the plant, is one routine for the crop models that call
        it (CERES-Maize, IXIM, CERES-Sorghum and CROPGRO): what it keeps (see
        `cropsimpy.crops.plantp.PPlant.carry_over`) goes from the last crop that ran it to the
        next one, of whatever model.
        """
        if old is not None:
            self.plant.carry_canopy_height(old)
        if self.model == "MZIXM" and self.plant.mzcer is not None:
            # MZ_IX_GROSUB retains green-leaf weight across RUNINIT/SEASINIT.
            # WTMAIN uses yesterday's LFWTG before the first recalculation.
            state = self.plant.mzcer.state
            if self._ixim_state is not None:
                state.lfwtg = self._ixim_state.lfwtg
                # PSPARAM clears only 1:LFN. More leaves can appear when
                # LEAFAREA replaces the cultivar estimate by NINT(TLNO).
                first = state.lfn + 1
                state.apk[first:] = self._ixim_state.apk[first:]
            self._ixim_state = state
        if self.plant.mzcer is not None:
            # MZ_CERES keeps KSTRES, and only MZ_GROSUB sets it: MZ_IX_GROSUB and SW_GROSUB do
            # not return it. IXIM and sweet corn give MZ_OPGROW the one that the last
            # CERES-Maize of the session left (1.0 without the potassium model), and zero when
            # none ran before: the KSTD of PlantGro.OUT is one over the days since the last
            # line, or zero.
            state = self.plant.mzcer.state
            if self.model != "MZCER" and self._mz_ceres_state is not None:
                state.kstres = self._mz_ceres_state.kstres
            self._mz_ceres_state = state
        if self.plant.whaps is not None:
            # WH_GROSUB (SAVE) clears LAI but leaves AREAH intact, even if another model ran
            # since the last NWheat crop. SPAM sees XHLAI = AREAH / 10000 before PLANT clears
            # the canopy. The VPD that it reports stays in the weather variables of LAND
            # (`Weathr.vars`, which the runs of a session share): nothing sets them again
            # until an NWheat crop grows, not even a run of NWheat whose crop never emerges.
            # WH_PHENOL clears neither the thermal time of the day nor the decimal code of the
            # growth stage: PlantGro.OUT has those of the crop before if none is planted.
            # WH_OPGROW does not clear its count of the days since its last line (COUNT): those
            # that a season leaves divide the stresses of the first line of the next. The rest
            # that WH_COLD, WH_GROSUB and nwheats_ad_rtloss keep: `Growth.carry_over`.
            last = self._last_whaps
            whaps = self.plant.whaps
            if last is not None:
                saved, growth = last.growth, whaps.growth
                self.plant.xhlai = growth.xhlai = saved.xhlai
                growth.p.dtt, growth.p.dc_code = saved.p.dtt, saved.p.dc_code
                whaps.count = last.count
                growth.carry_over(saved)
            self._last_whaps = whaps
        crgro = self.plant.crgro
        if crgro is not None:
            if self._last_crgro is not None:
                crgro.carry_over(self._last_crgro, season)
            self._last_crgro = crgro
        if crgro is not None or self.fallow:
            self._start_fresh_weight(season)
        if self.model in ("SGCER", "RICER"):
            last = self._last_ceres.get(self.model)
            if last is not None:
                self.plant.ceres.carry_over(last, season)
            self._last_ceres[self.model] = self.plant.ceres
        cscer = self.plant.cscer
        if cscer is not None and self.model == "CSCER":
            if self._own_measured is None:
                self._own_measured = {name: getattr(self, name) for name in _MEASURED}
            if self._cscer_state is not None:
                measured = self._own_measured
                if self._cscer_state.cflinit == "Y" and self._cscer_measured is not None:
                    # The whole state of the crop before, its experiment and its treatment too:
                    # CER_Output reads the FileA and the FileT that they name. A season after
                    # one that was sown has those of its own experiment again.
                    measured = self._cscer_measured
                for name, value in measured.items():
                    setattr(self, name, value)
                cscer.state = cscer_carry_over(self._cscer_state, cscer.state, season)
            self._cscer_state = cscer.state
            self._cscer_measured = {name: getattr(self, name) for name in _MEASURED}
        if cscer is not None and self.model == "CSCRP":
            if self._cscrp_state is not None:
                cscer.carry_over(self._cscrp_state, season)
            self._cscrp_state = cscer.state
        pplant = self.plant.pplant
        if pplant is not None:
            # One routine for all the crop models that call it: what it keeps goes from a
            # maize to the sorghum or the soybean after it.
            if self._last_pplant is not None:
                pplant.carry_over(self._last_pplant)
            self._last_pplant = pplant

    def _start_fresh_weight(self, season: bool) -> None:
        """Start the fresh weights of a run of CROPGRO, also of a fallow (``FRESHWT``).

        The routine takes the number of the unit of ``FreshWt.OUT`` when a run starts, if the
        verbosity that it saw in the season before lets it write the file, and opens the file
        when a season starts, with the verbosity of the run. In a session whose runs differ in
        their verbosity the unit may have no number yet: DSSAT-CSM then stops, for it uses the
        zero as an index (``NOHEADER`` in ``HEADER``).
        """
        file, last, idetl = self.fresh_file, self._last_crgro, self.switches.idetl
        fresh = last is not None and last.state.pods.iswfwt == "Y"
        if fresh and not season and not self.fallow and file.idetl not in ("N", "0"):
            file.unit = True
        file.idetl = idetl
        if not fresh or idetl in ("N", "0"):
            return
        if not file.unit:
            raise IndexError(
                "HEADER: a run with fresh weights (FreshWt.OUT) and VBOSE = "
                f"{idetl}, after a run of CROPGRO with VBOSE = N or 0 and before any other that "
                "wrote the file: DSSAT-CSM stops (index '0' of array 'noheader')"
            )
        if self.fallow:
            from cropsimpy.crops.crgro.freshwt import freshwt

            freshwt(last.state, Phase.SEASINIT, idetl=idetl, crop="FA")

    @land_precision
    def start_season(self) -> None:
        """Start a season after the first of a seasonal run (``MULTI`` > 1).

        DSSAT-CSM calls no ``RUNINIT`` between the seasons of a seasonal run: the soil modules
        start the season from what they read when the run started, the management modules read
        their inputs again and move their dates by a year a season, and the crop model starts
        again. `run` with `Phase.SEASINIT` follows.
        """
        control = self.control
        self.yrsim = control.yrsim
        self.start = start_date(self.yrsim)
        self.day = self.start - timedelta(days=1)
        self.yrdoy = to_yrdoy(self.day)
        self.das = 0
        self.ended = False
        self._read_management(self.autplt.pudltime)
        self.yrend = -99
        old = self.plant
        if isinstance(self.soilorg, Century):
            # HARVRES of the season before (see `_carry_over`)
            self.soilorg.harvres = _harvres(old)
        self._init_plant()
        self._carry_crop(old, season=True)
        self.totir = 0.0
        self.irramt = 0.0

    @property
    def planted(self) -> bool:
        """True from the planting day on: the crop model is called. Never in a fallow."""
        return not self.fallow and self.yrdoy >= self.yrplt and self.yrplt != -99

    @property
    def floodn_kept(self) -> FloodN:
        """``FLOODN``, the record of the flood water that LAND keeps from run to run.

        Only the rice model writes some of it: ``NDAT``, the days from transplanting, from its
        planting day on, and ``FRNH4U`` and ``FRNO3U``, the N that the crop takes up from the
        flood water, which stay those of the last day it took up any. Until then FLOOD_CHEM
        reads what the rice crop before left. A puddled soil is taken to have settled for as
        many days as that crop was in the field, and its bulk density (``FLBD`` of
        ``FloodN.OUT``) is not that of the soil when that crop was harvested before 65 days; the
        flood water of a crop of another model gets the uptake of that last day every day.
        """
        if self.soilni is not None:
            return self.soilni.floodchem.floodn
        plant = getattr(self, "plant", None)
        if self.model == "RICER" and plant is not None and plant.ceres is not None:
            return plant.ceres.state.floodn
        return self._floodn

    @property
    def dltpi1(self) -> float:
        """``DLTPI1`` of ``SoilOrg``, the last change of the P of the fresh organic matter.

        The routine keeps it from run to run and does not set it in a layer without fresh
        organic matter: the first run with one reports, as phosphorus that the layer
        mineralizes or takes, that of the last layer of the last run with phosphorus. A run
        with CENTURY does not call the routine.
        """
        return self.soilorg.dltpi1 if isinstance(self.soilorg, SoilOrg) else self._dltpi1

    def wants(self, name: str) -> bool:
        """Return whether the simulation produces an output file (see `cropsimpy.core.outputs`)."""
        return name in self.outputs

    def next_day(self) -> None:
        self.day += timedelta(days=1)
        self.yrdoy = to_yrdoy(self.day)
        self.das += 1
        self.control.yrdoy = self.yrdoy
        self.control.das = self.das

    @land_precision
    def run(self, phase: Phase, result: SimulationResult) -> None:
        """Carry out a phase of the simulation."""
        if phase == Phase.SEASINIT:
            self._seasinit(result)
        elif phase == Phase.RATE:
            self._rate()
        elif phase == Phase.INTEGR:
            self._integr()
        elif phase == Phase.OUTPUT:
            self._output(result)
        elif phase == Phase.SEASEND:
            self._seasend(result)
        else:
            raise ValueError(f"phase {phase.name} is not carried out by the driver")

    def _seasinit(self, result: SimulationResult) -> None:
        self.control.yrdoy, self.control.das = self.yrsim, 0
        # The weather station of the file read last, before the season reads its own: what
        # CSM's MULTIRUN puts in the header of a season after the first (WSTA).
        self.wsta_before = self.weathr.wsta
        # Weather: that of the day before the start, with the day length of the start date.
        lastfilew = self.weathr.lastfilew
        field_ = self._inputs[0].field(self._inputs[1].fl)
        self.weathr.initial_station = (field_.wsta or "").strip() if field_ else ""
        self.weathr.renamed = self.renamed
        self.weathr.undated, self.weathr.unnamed = self.yrsim_input <= 0, self.unnamed
        self.weathr.y4k = self.first_weather_date > 0
        self.wvars = self.weathr.seasinit(self.start)
        # The coordinates of the weather file or the climate, and the station (SiteData)
        self.site.season(self.weathr, lastfilew, self.control, field_.wsta if field_ else None)
        self.opsum.seasinit(self.switches.idets, self.site.wsta)

        # Management: its inputs are read by now, and the flood water starts at zero every season.
        self.management_messages.release()
        self.paddy.seasinit(self.floodwat)

        # Soil: properties, organic matter and mulch, inorganic nitrogen, then the water
        # balance. In a run of a sequence after the first they go on from the run before:
        # SOILDYN skips its initialization, and so do the others for what they carry over.
        carry = self.control.carries_over
        # The output routines write the initial conditions only in the first run of a
        # sequence: the runs of a sequence are one block of daily records.
        first_record = self.control.rnmode != "Q" or self.control.run == 1
        self.soildyn.seasinit(self.till.tillvals.ntil, self.iswtil, carry)
        pest = self._pest()
        if pest is not None:
            # ROOTDM adds up the depth of the profile in its SEASINIT, after SOILDYN set the
            # layers again: not the layers that tillage left in the season before.
            pest.profile(self.soilprop.nlayr, self.soilprop.dlayr)
        if self.soilorg is not None:
            if self.century is not None:
                self.century.seasinit(self.mulch, self.yrsim)
            else:
                self.soilorg.seasinit(self.mulch)
            self.tsomc_init = self.soilorg.tsomc
            self.co2enc = 0.0
            self.co2enc_y = 0.0
            self.methane.seasinit(carry)
            if self.century is not None and self.iswnit == "Y":
                # SoilNoBal_C, which CENTURY calls at the end of its SEASINIT
                self.soilnobal_c.seasinit(self.century, self.yrsim)
        if self.soilni is not None and self.soilorg is not None:
            record = self.soilni.seasinit(
                self.watbal.sw_init, self.yrsim, 0, self.spam.st, self.floodwat.nbund, carry
            )
            if first_record:
                result.soil_n.append(record)
            self.nbalsum.seasinit(self.soilorg, self.soilni, self.mulch)
        # SENESCE % CumResE(P), the P of the senesced matter of the season, which SoilOrg sets
        # to zero when the season starts and P_Ceres and SoilOrg update
        self.senesce_cumresp = 0.0
        # SoilPi, after SoilNi: the inorganic P starts its season and integrates, with the soil
        # water that SoilNi sees too.
        self._soilpi_seasinit(result, carry, first_record)
        # WATBAL reads the initial conditions again in the seasons after the first of a
        # seasonal run, and in a forecast.
        self.watbal.reread = self.control.multi > 1 or self.control.rnmode == "Y"
        first = self.watbal.seasinit(self.mulch)
        if first is not None and first_record:
            # The initial conditions are dated the day before the simulation starts.
            year, doy = yr_doy(incdat(self.yrsim, -1))
            result.soil_water.append({"YEAR": year, "DOY": doy, "DAS": 0, **first})
            # OPWBAL writes zero as the flow of the tile drains and the runoff of that line of
            # SoilWat.OUT, and in soilwat.csv those that WATBAL has: of the last day of the run
            # before
            if self.wants("soilwat.csv"):
                drains = single(self.watbal.tiledrain.tdfd * 10.0)
                result.csv_values["soilwat.csv"] = (drains, self.module_data["RUNOFF"])
        if first is not None and self.mulch_effects:
            # OPMULCH writes the initial conditions in every run, also in the runs of a
            # sequence after the first, whose daily records go on in one table.
            result.mulch.append(self._mulch_record(incdat(self.yrsim, -1), 0))

        # The reports of the soil modules (SoilWatBal.OUT, SoilCBal.OUT...) that are asked for
        self.soil_reports = SoilReports(self, result)

        # Soil-plant-atmosphere. Without a water balance it computes the soil temperature only.
        # The EPIC soil temperature reads the initial soil water again, without the limit of
        # saturation that SOILDYN sets to it, and the mass of the mulch that SoilOrg put when
        # the season started.
        self.spam.seasinit(
            self.watbal.sw, self.wvars, yr_doy(self.yrsim)[1], carry,
            swi=self.watbal.sw_read, mulchmass=self.mulch.mulchmass,
        )  # fmt: skip
        # MULCH_EVAP, which SPAM calls in its SEASINIT: no evaporation from the mulch yet. The
        # mulch of a member of a forecast is that of the member before.
        self.mulch.mulchevap = 0.0
        if self.etphot is not None and self.meevp == "Z":
            # The hourly energy balance: ETPHOT starts the soil at the normal temperature of
            # the day, and gives the crop the temperatures of the canopy that it has, those of
            # the last day of the run before, until it computes those of the first day.
            if self.etphot.zonal:
                self.etphot.seasinit_zonal(self.wvars.ta, self.spam.st, self.spam.rootwu)
                self.spam.trwup = 0.0
            self.etphot_memory.stemp_open = True  # OPSTEMP, which ETPHOT calls here
            self.wvars.tgroav, self.wvars.tgrody = self.etphot.tcanav, self.etphot.tcandy
        # OPSTEMP keeps the number of layers of the heading that it writes when a season
        # starts (but in the later runs of a sequence), called by STEMP or by ETPHOT: no one
        # calls it then in a fallow with the energy balance.
        switches = self.switches
        if (
            (self.meevp != "Z" or self.etphot is not None)
            and not (switches.idetw == "N" or switches.idetl == "0" or self.iswwat == "N")
            and (self.control.rnmode != "Q" or self.control.run == 1)
        ):
            from cropsimpy.spam.stemp import opstemp_layers

            self.etphot_memory.stemp_layers = opstemp_layers(self.soilprop.nlayr)

        # Crop: its extinction coefficient partitions the potential evapotranspiration.
        start_crop_season()
        self.plant.seasinit()

        # The reports of the run (OVERVIEW.OUT, Evaluate.OUT, EnvSum.OUT, OUTPUT.LST)
        self.reports = Reports(self)

        if self.yrdoy <= self.weathr.yrend:
            # The daily loop goes on while YRDOY > YREND, -99 until the season ends. The weather
            # to start the season with had errors (WeatherError): the season ends on its first
            # day, before the loop. The end of the season sees the date of the start
            # (CONTROL % YRDOY) and no day after it. So does a season that starts on -99, a date
            # that the experiment does not give; the next one, which starts on 901, has a day
            # (INCYD gives 2169 for the day before).
            self.yrend = self.authar.yrend = self.weathr.yrend
            self.yrdoy = self.yrsim
            self.ended = True

    def _soilpi_seasinit(self, result: SimulationResult, carry: bool, first_record: bool) -> None:
        """``SoilPi``'s ``SEASINIT``: the inorganic P, its integration and its outputs."""
        soilpi = self.soilpi
        floodwat = self.floodwat
        soilorg = self.soilorg
        # An error in the weather of the first day ends the season before the P starts, except
        # in a run of a sequence after the first, whose P goes on from the run before. A run
        # that starts on -99 is taken for one: that is YREND when it has no value yet.
        failed = self.weathr.yrend == self.yrsim
        soilpi.seasinit(self.watbal.sw_init, floodwat.nbund, floodwat.flood, carry, failed)
        if self.opsoilpi is not None:
            self.soilpi_date = self.opsoilpi.written_date
        self.opsoilpi = None
        self.soilpi_started = False
        if self.iswpho == "N":
            return
        if failed and not carry:
            # SoilPi returns before it starts its outputs. At the end of the season they report
            # what they keep of the last season that did start them.
            self.opsoilpi = self.opsoilpi_memory or OpSoilPi(False)
            return
        self.soilpi_started = True
        soilpi.integr(
            self.yrsim, self.watbal.sw_init, soilorg.imm_p, soilorg.mnr_p, floodwat.nbund,
            floodwat.flood,
        )  # fmt: skip
        switches = self.switches
        written = (
            switches.idetp == "Y"
            and switches.idetl != "0"
            and (self.wants("SoilPi.OUT") or self.wants("soilpi.csv"))
        )
        self.opsoilpi = OpSoilPi(written, csv=self.wants("soilpi.csv"))
        self.opsoilpi_memory = self.opsoilpi
        # OpSoilPi keeps the year and the day of its last line: its comma-separated line of the
        # start of a run of a sequence after the first, which the text file does not have,
        # shows the last day of the run before.
        self.opsoilpi.written_date = self.soilpi_date
        # The line of the initial conditions, dated the start of the run, except in a run of a
        # sequence after the first
        prints = not (self.control.rnmode in ("Q", "F") and self.control.run > 1)
        self.opsoilpi.seasinit(
            soilpi, self.yrsim, 0, self.fertdata.amtfer_p, self.plant.puptake, prints
        )
        result.soil_p = self.opsoilpi.records
        if self.wants("soilpi.csv"):
            result.csv_values["soilpi.csv"] = self.opsoilpi.csv_lines

    def _rate(self) -> None:
        yrdoy = self.yrdoy
        nlayr = self.soilprop.nlayr
        watbal = self.watbal
        spam = self.spam
        plant = self.plant

        # Weather. A day without a record, or with errors in it, ends the season today
        # (WeatherError sets YREND, which the management module then leaves as it is).
        wvars = self.wvars = self.weathr.rate(self.day)
        if self.weathr.yrend == yrdoy:
            self.yrend = self.authar.yrend = yrdoy
            if (crop := plant.ceres or plant.crgro) is not None:
                crop.opstress.weather = self.weathr.last_weather()

        # Management: the planting date, if it is automatic.
        if self.autplt.iplti in ("A", "F") and not self.fallow:
            s = self.soilprop
            self.yrplt = self.autplt.rate(
                yrdoy,
                self.iswwat,
                s.dlayr,
                s.dul,
                s.ll,
                spam.st,
                watbal.sw,
                flood=self.floodwat.flood,
            )
            plant.set_yrplt(self.yrplt)
            if self.autplt.mdate == yrdoy:
                # The crop could not be planted: the season ends as if it had matured today.
                # MDATE is one variable that the management module and the crop model share.
                plant.set_mdate(yrdoy)
                # CONTROL % CropStatus is one too, of the planting and of the harvest: a season
                # that the harvest module does not end keeps the failure to plant.
                self.authar.cropstatus = self.autplt.cropstatus
        floodwat = self.floodwat
        self.fertdata = self.fert.rate(
            yrdoy, nlayr, self.soilprop.dlayr, self.yrplt, self.soilprop.ds, floodwat.flood
        )
        omadata = self.omplace.rate(yrdoy, self.yrplt, nlayr, self.soilprop.dlayr, real=crop_real())
        tillvals = self.till.rate(yrdoy)
        s = self.soilprop
        # The irrigation as ModuleData holds it (MGMT DEPIR), which the EPIC soil temperature
        # reads: IRRIG puts it when the season starts and in its integration, so the rates of
        # the day see yesterday's.
        depir = self.irrig.depir
        # The automatic irrigations look at the soil water of the start of the day, or at
        # the evapotranspiration and the runoff of the day before.
        self.irramt = self.irrig.rate(
            yrdoy,
            self.yrplt,
            plant.mdate,
            plant.stgdoy,
            wvars.rain,
            s.dlayr,
            s.dul,
            s.ll,
            nlayr,
            watbal.sw,
            self.module_data["EOP"],
            self.module_data["EVAP"],
            self.module_data["RUNOFF"],
            floodwat,
            s.sat,
        )
        if self.irrig.mgmtwtd is not None:
            # The water table is managed: the water balance keeps it at this depth.
            watbal.mgmtwtd = self.irrig.mgmtwtd
        if self.iswwat == "Y" and self.irrig.iirri in IRRIGATION_ACTIVE:
            # The irrigation that settles a tilled soil as rain does: the water applied
            # today, before the irrigation efficiency, but for drip irrigation.
            tillvals.til_irr = self.irrig.til_irr

        # Soil
        soilni = self.soilni
        if self.soilorg is not None:
            self.soildyn.rate(
                plant.ktrans,
                self.mulch,
                self.soilorg.somlit,
                watbal.sw,
                plant.xhlai,
                yrdoy,
                tillvals,
            )
        watbal.rate(wvars.rain, wvars.tmax, self.irramt, self.mulch, yrdoy, tillvals, floodwat)
        if self.iswwat == "Y":
            self.module_data["RUNOFF"] = watbal.runoff
        if self.soilorg is not None:
            # The organic matter sees the ammonium and the nitrate of yesterday's integration.
            self.soilorg.rate(
                plant.senesce,
                plant.senesce_n,
                soilni.nh4 if soilni is not None else self._zeros1,
                soilni.no3 if soilni is not None else self._zeros1,
                spam.st,
                watbal.sw,
                self.mulch,
                yrdoy,
                tillvals,
                omadata,
                floodwat.flood,
                # The N of yesterday's algae of the flood water (FLOODN % ALGFON)
                soilni.floodchem.floodn.algfon if soilni is not None else 0.0,
                # CENTURY also takes the lignin of the matter senesced
                **({"senlig": plant.senesce_lig} if self.century is not None else {}),
                # The P of the matter senesced, and yesterday's labile P of the soil
                senp=plant.senesce_p,
                spi_labile=self.soilpi.spi_labile,
            )
            if self.n_elems > 1 and self.soilorg.sensum > 0.0:
                # SoilOrg puts the P senesced since the start of the season in SENESCE.
                self.senesce_cumresp = self.soilorg.cumsenp
            # MethaneDynamics, at the end of the rates of SoilOrg
            self.methane.rate(
                watbal.sw,
                plant.rlv,
                self.soilorg.newco2,
                watbal.drain,
                floodwat.flood,
                self.fertdata.addbuffer,
            )
        if soilni is not None and self.soilorg is not None:
            soilni.rate(
                yrdoy,
                watbal.drn,
                spam.es,
                self.fertdata,
                self.soilorg.imm,
                self.soilorg.litc,
                self.soilorg.mnr,
                wvars.rain,
                watbal.snow,
                wvars.srad,
                self.soilorg.ssomc,
                spam.st,
                watbal.sw,
                wvars.tmax,
                wvars.tmin,
                plant.unh4,
                plant.uno3,
                watbal.upflow,
                plant.xhlai,
                tillvals,
                tdfc=watbal.tiledrain.tdfc,
                tdlno=watbal.tiledrain.tdlno,
                floodwat=floodwat,
                newco2=self.soilorg.newco2,
            )
        if self.iswpho != "N":
            # The inorganic P: yesterday's uptake by the plant, today's fertilizer, tillage,
            # mineralization and transformations (SoilPi)
            self.soilpi.rate(
                yrdoy,
                watbal.sw,
                plant.puptake,
                self.fertdata,
                tillvals,
                self.soilorg.imm_p,
                self.soilorg.mnr_p,
                floodwat.nbund,
                floodwat.flood,
            )

        # Soil-plant-atmosphere. Without a water balance DSSAT-CSM still computes the soil
        # temperature: the automatic planting looks at it.
        spam.rate(
            yrdoy,
            plant.ksevap,
            plant.ktrans,
            self.mulch,
            plant.pormin,
            plant.rlv,
            plant.rwumx,
            watbal.sw,
            watbal.swdelts,
            watbal.swdeltu,
            plant.uh2o,
            wvars,
            watbal.winf,
            plant.xhlai,
            plant.xlai,
            plant=not self.fallow,
            canht=plant.canht,
            eoratio=plant.eoratio,
            flood=floodwat.flood,
            # What the EPIC soil temperature reads from ModuleData: the snow, which WATBAL puts
            # in its rates only with the water balance (zero from its RUNINIT otherwise),
            # yesterday's irrigation and the dry matter of the crop of yesterday's outputs.
            snow=watbal.snow if self.iswwat == "Y" else 0.0,
            depir=depir,
            biomas=self.biomas,
            **self._energy_balance(),
        )
        if spam.xhlai < plant.xhlai:
            plant.limit_leaf_area(spam.xhlai)
        # The potential evaporation of the flood water, which the flood management may lower
        floodwat.ef = spam.ef
        if self.iswwat == "Y" and self.meevp != "Z":
            # SPAM resets UPFLOW and only Suleiman-Ritchie supplies a new flux.
            # Under standing water WATBAL skips UP_FLOW, so tomorrow's NFLUX
            # must see SPAM's value instead of reusing the last dry day's flow.
            watbal.upflow = spam.upflow

        # SPAM calls ETPHOT for leaf-level photosynthesis after computing the potential
        # transpiration. The canopy is that of yesterday's integration.
        if self.etphot is not None and self.meevp != "Z":
            state = plant.crgro.state
            self.etphot.rate(
                wvars, watbal.sw, self.das, plant.xlai, plant.canht, state.canwh,
                state.pltpop, state.rnitp, state.slaad, state.excess, state.nr5,
                state.dxr57, state.xpod, spam.eop, spam.trwup, self.iswwat, state.pstres1,
                xhlai=plant.xhlai, pdla=state.pdla, betals=state.betals,
            )  # fmt: skip
            if plant.xhlai > 0.0:
                # SPAM overwrites total evaporation with that of the soil after ETPHOT.
                spam.evap = spam.es
        elif self.etphot is not None:
            # The hourly energy balance: the crop grows at the temperature of the canopy, which
            # ETPHOT puts in the weather of the day in place of that of the air (zero, as the
            # means, without a water balance). ETPhot.OUT reports the mean of the canopy only
            # when Weather.OUT is written, whose routine then keeps it for ETPHOT.
            etphot = self.etphot
            wvars.tgroav, wvars.tgrody = etphot.tcanav, etphot.tcandy
            if self.switches.idetg == "Y" and self.switches.idetl != "0":
                etphot.tgroav = etphot.tcanav
        self.module_data.update(EOP=spam.eop, EVAP=spam.evap)

        # Crop: before planting it only sets its leaf area and its roots to zero.
        if self.model == "CSCRP":
            plant.cscer.state.irramt = self.irramt
            plant.cscer.state.fernit = self.fertdata.amtfer
        plant.rate(self._plant_day())

    def _energy_balance(self) -> dict[str, Any]:
        """Return SPAM's call of ETPHOT for the hourly energy balance (``EVAPO = Z``), if any.

        SPAM calls ETPHOT every day of a season with a crop, planted or not, in place of its
        own evapotranspiration, and takes the evapotranspiration and the root water uptake
        from it. The canopy is that of the crop model after yesterday's integration (ETPHOT
        reads it from ModuleData).
        """
        etphot = self.etphot
        if self.meevp != "Z" or etphot is None:
            return {}
        spam, plant, watbal = self.spam, self.plant, self.watbal

        def call() -> None:
            state = plant.crgro.state
            etphot.rate(
                self.wvars, watbal.sw, self.das, plant.xlai, state.canht, state.canwh,
                state.pltpop, state.rnitp, state.slaad, state.excess, state.nr5,
                state.dxr57, state.xpod, spam.eop, spam.trwup, self.iswwat, state.pstres1,
                xhlai=plant.xhlai, pdla=state.pdla, betals=state.betals, rlv=plant.rlv,
                pormin=plant.pormin, rwumx=plant.rwumx, rootwu=spam.rootwu, st=spam.st,
            )  # fmt: skip
            if etphot.zonal:
                spam.eop, spam.ep, spam.es = etphot.eop, etphot.ep, etphot.es
                spam.rwu, spam.trwup = etphot.rwu, etphot.trwup

        return {"energy_balance": call}

    def _plant_day(self) -> PlantDay:
        """Return what the crop is told today, as the other modules have it now."""
        watbal = self.watbal
        spam = self.spam
        soilni = self.soilni
        zonal = self.etphot is not None and self.meevp == "Z"
        return PlantDay(
            yrdoy=self.yrdoy,
            das=self.das,
            weather=self.wvars,
            snow=watbal.snow,
            wtdep=watbal.actwtd,
            es=spam.es,
            sw=watbal.sw,
            st=spam.st,
            # SOILNI returns before it sets them when the nitrogen is not simulated: NWheat,
            # whose roots grow where they find N whatever the switch, then has what the last
            # run with the balance left.
            no3=soilni.no3_plant if soilni is not None else self.mineral_n.no3_plant,
            nh4=soilni.nh4_plant if soilni is not None else self.mineral_n.nh4_plant,
            pg=self.etphot.pg if self.etphot is not None else 0.0,
            agefac=self.etphot.agefac if self.etphot is not None else 1.0,
            pcinpd=self.etphot.pcinpd if self.etphot is not None else 0.0,
            tgro=self.etphot.tcan if zonal else self.wvars.tairhr,
            tgroav=self.wvars.tgroav,
            eo=spam.eo,
            eop=spam.eop,
            ep=spam.ep,
            et=spam.et,
            evap=spam.evap,
            trwup=spam.trwup,
            yrend=self.yrend,
            spi_avail=self.soilpi.spi_avail,
            harvf=self.authar.harvf,
            flood=self.floodwat.flood,
            bunded=self.floodwat.bunded,
            floodn=soilni.floodchem.floodn if soilni is not None else None,
        )

    def _integr(self) -> None:
        watbal = self.watbal
        spam = self.spam
        plant = self.plant

        # Soil
        if self.soilorg is not None:
            self.soildyn.integr(
                self.soilorg.somlitc, self.wvars.rain, self.yrdoy, self.till.tillvals
            )
        watbal.integr(self.wvars.rain, spam.es, spam.swdeltx, self.mulch)
        if self.soilorg is not None:
            self.soilorg.integr(self.mulch)
            self.methane.integr()
        if self.soilni is not None and self.soilorg is not None:
            self.soilni.integr(self.soilorg.imm, self.soilorg.mnr, self.floodwat)
        if self.iswpho != "N":
            self.soilpi.integr(
                self.yrdoy, watbal.sw, self.soilorg.imm_p, self.soilorg.mnr_p,
                self.floodwat.nbund, self.floodwat.flood,
            )  # fmt: skip

        # Soil-plant-atmosphere
        spam.integr()

        # Crop: it sees the soil water and the evapotranspiration as just updated.
        if self.planted:
            plant.integr(self._plant_day())
            if plant.whaps is not None:
                # WH_PHENOL writes the shared SNOW variable. When its SNOW
                # switch is off, no pack survives to melt on the next day.
                self.watbal.snow = plant.whaps.snow
            if self.n_elems > 1 and (plant.ceres is not None or plant.crgro is not None):
                # P_Ceres adds the P of the roots senesced today (SenSoilP, their sum over the
                # layers) to SENESCE % CumResE(P), and P_CGRO the P of the surface before it:
                # sums of REAL, on which the day that adds nothing leaves the total as it was
                # (SoilPoBal.OUT writes the difference from a day to the next).
                roots = 0.0
                for layer in range(1, self.soilprop.nlayr + 1):
                    roots = single(roots + plant.senesce_p[layer])
                total = self.senesce_cumresp
                if plant.crgro is not None:
                    total = single(total + plant.senesce_p[0])
                self.senesce_cumresp = single(total + roots)
            if plant.harvested:
                # CSCERES_Interface sets the end of the season, YREND, which the harvest
                # module shares: it then has nothing more to decide today.
                self.ended = True
                self.authar.yrend = self.yrdoy
            elif plant.crgro is not None and plant.crgro.state.cropstatus == 100:
                # CROPGRO ended the run with an error code (ErrorCode in DEMAND): YREND
                # is today for the harvest module too.
                self.authar.yrend = self.yrdoy

        # Management. The crop knows the irrigation applied up to yesterday.
        self.totir = self.irrig.totir
        self.irrig.integr()
        if self.floodwat.nbund > 0:
            # PADDY_MGMT: the depth of the flood water at the end of the day
            self.paddy.integr(self.floodwat, self.yrdoy, self.wvars.rain, self.irramt)
        s = self.soilprop
        self.yrend = self.authar.integr(
            self.yrdoy,
            plant.mdate,
            plant.cropstatus,
            self.yrplt,
            plant.stgdoy,
            self.iswwat,
            s.dlayr,
            s.dul,
            s.ll,
            watbal.sw,
        )
        if self.yrdoy == self.yrend:
            self.ended = True
        if plant.cscer is not None:
            # LAND calls the crop in the OUTPUT phase of every day, planted or not, and there
            # CSCERES_Interface and CSCRP_Interface leave MDATE = -99. The harvest module sees
            # the maturity date that a planting given up sets only on that day: an automatic
            # harvest finds no maturity on the next ones, and the season goes on.
            plant.set_mdate(-99)

    def _soil_temperature_record(
        self, das: int, season_end: bool = False
    ) -> dict[str, float] | None:
        """Return today's line of ``SoilTemp.OUT`` (``OPSTEMP``), if it has one.

        With the hourly energy balance ETPHOT writes it, with the temperature of the soil
        surface that it solved at noon and the mean of the day of the layers. SPAM does not
        call ETPHOT in a fallow, nor STEMP with that method: a fallow of a sequence whose
        first run asked for the energy balance writes no line, but for the one of the end of
        the season (``season_end``) if its own line says ``PHOTO = L``, which SPAM calls
        ETPHOT for whatever the crop: it has the temperatures that the last crop left. It is
        in the comma-separated file, and in the text file only if a crop with ``PHOTO = C``
        left it open (``EtphotMemory.stemp_open``; closed, the line goes to ``fort.47``), and
        has the layers of the last heading of the file (``EtphotMemory.stemp_layers``).
        """
        if self.meevp == "Z" and (self.etphot is None or not self.etphot.leaf):
            # (SPAM calls ETPHOT in the output phases for the leaf photosynthesis only.)
            written = self.switches.fmopt == "C" or self.etphot_memory.stemp_open
            if season_end and self.leaf_fallow and written:
                from cropsimpy.spam.stemp import opstemp_record

                memory = self.etphot_memory
                return opstemp_record(
                    self.yrdoy, das, memory.srftemp, self.spam.st, 0, memory.stemp_layers
                )
            return None
        if self.etphot is not None and self.etphot.zonal:
            from cropsimpy.spam.stemp import opstemp_record

            return opstemp_record(
                self.yrdoy, das, self.etphot.srftemp, self.spam.st, self.soilprop.nlayr
            )
        return self.spam.stemp.daily_output(self.yrdoy, das)

    def _output(self, result: SimulationResult) -> None:
        wvars = self.wvars
        # The daily files are written every FROPT days, some also on the first day (see
        # cropsimpy.core.outputs.OutputDays): `every` and `first` say whether today is one of
        # their days.
        das, frop = self.das, self.frop
        every = EVERY_FROP.output(das, frop)
        first = EVERY_FROP_AND_FIRST_DAY.output(das, frop)
        if first:
            if self.etphot is not None and self.etphot.leaf:
                result.etphot.append(self.etphot.daily_output(self.yrdoy, das))
            result.weather.append(self.weathr.daily_output(self.yrdoy, das))
        self.weathr.output(printed=first)
        if self.etphot is not None and self.meevp == "Z" and self.etphot.leaf:
            # ETPHOT, which SPAM calls after WEATHR in this phase too, ends every call by
            # putting the temperatures of the canopy back in the weather of the day: the line
            # that the end of the season writes for a day that was not printed has them.
            wvars.tgroav, wvars.tgrody = self.etphot.tcanav, self.etphot.tcandy
        if self.iswwat == "Y":
            soil_water = self.watbal.daily_output(self.day, das, self.mulch, every)
            if soil_water is not None:
                result.soil_water.append(soil_water)
            if self.spam.et_means is not None:
                self.spam.add_to_means(wvars.srad, wvars.tmax, wvars.tmin)  # OPSPAM, INTEGR
            if first and self.et_daily:
                result.et.append(
                    self.spam.daily_output(
                        self.yrdoy, das, wvars.srad, wvars.tmax, wvars.tmin, self.floodwat.cef
                    )
                )
            if first and (record := self._soil_temperature_record(das)) is not None:
                result.soil_temperature.append(record)
            if self.mulch_effects and every:
                result.mulch.append(self._mulch_record(self.yrdoy, das))
        if self.soilorg is not None:
            # Net CO2 emitted, estimated from the change of the carbon in the humus (OpGHG).
            self.co2enc_y = self.co2enc
            self.co2enc = self.tsomc_init - self.soilorg.tsomc
        if self.soilni is not None:
            if every:
                result.soil_n.append(self.soilni.daily_output(self.yrdoy, das, self.fertdata))
                result.n2o.append(self.soilni.n2o_output(self.yrdoy, das))
            # OpGHG and OpMethane (which writes every day, only with VBOSE = D and FROPT 1)
            day = {"YEAR": yr_doy(self.yrdoy)[0], "DOY": yr_doy(self.yrdoy)[1], "DAS": das}
            n2o = self.soilni.n2o
            if every:
                result.ghg.append(
                    day
                    | ghg_output(
                        self.methane, n2o.n2o_emitted, n2o.cn2o_emitted, self.co2enc, self.co2enc_y
                    )
                )
            result.methane.append(day | self.methane.daily_output())
            if self.floodwat.nbund > 0 and first:
                # FLOOD_CHEM and FCHEM: FloodN.OUT
                result.flood_n.append(day | self.soilni.floodchem.daily_output(self.floodwat))
        if self.century is not None and self.iswnit == "Y":
            # SoilNoBal_C: the mineralization and immobilization of the season
            self.soilnobal_c.output(
                self.century, self.omplace.omadata.cumresn, self.yrdoy, self.das
            )
        if self.opsoilpi is not None:
            # OpSoilPi: the P taken up since the start of the season, and SoilPi.OUT
            self.opsoilpi.output(
                self.soilpi, self.yrdoy, das, self.fertdata.amtfer_p, self.plant.puptake, every
            )
        self.soil_reports.output(self, result)
        if first:
            management = self._management_record()
            if management is not None:
                result.management.append(management)
        if self.floodwat.nbund > 0 and self.iswwat == "Y" and every:
            # PADDY_MGMT and OpFlood: FloodW.OUT
            result.flood.append(self._flood_record())
        # OPPEST writes from the first day, including the days before planting: LAND calls
        # the crop model for its outputs every day, unless it is a fallow.
        if self.iswdis == "Y" and self.switches.idetd == "Y" and self.wants("Pest.OUT") and every:
            if self.plant.ceres is not None and self.plant.ceres.pest is not None:
                result.pest.append(self.plant.ceres.pest_output(self.yrdoy, das))
            elif self.plant.crgro is not None:
                state = self.plant.crgro.state
                result.pest.append(state.pest.output(state, self.yrdoy, das))
        # RI_OPHARV accumulates the nursery environment before RI_OPGROW
        # starts writing daily transplant records.
        if self.planted or self.model == "RICER":
            if self.etphot is not None and not self.etphot.leaf:
                # The energy balance without the leaf photosynthesis (a run of a sequence):
                # SPAM does not call ETPHOT in this phase, and the crop reads the weather as
                # WEATHR left it, with the temperatures of the air of each hour (TGNN).
                state = self.plant.crgro.state
                state.tgro = list(map(single, wvars.tairhr))
                state.tgroav = single(wvars.tgroav)
            growth, nitrogen = self.plant.output(self._plant_day(), frop)
            if growth is not None:
                result.daily.append(growth)
                if self.plant.crgro is not None:
                    result.plant_c.append(self.plant.crgro.plant_c)
                    if self.csv:
                        # CsvOut_crgro: what plantgro.csv has and PlantGro.OUT does not
                        result.csv_values.setdefault("plantgro.csv", []).append(
                            self.plant.crgro.csv_growth
                        )
            if self.plant.crgro is not None and self.plant.crgro.fresh_output:
                result.fresh_weight.append(self.plant.crgro.fresh_output)
            self._sweetcorn_fresh_weight(result)
            # CERES-Maize writes PlantN.OUT, full of zeros, without a nitrogen balance too.
            if nitrogen is not None and (
                self.iswnit == "Y" or self.model not in ("CSCER", "CSCRP")
            ):
                result.plant_n.append(nitrogen)
            if self.plant.cscer is not None:
                self._cscer_outputs(result, seasend=False, prints=growth is not None)
        elif self.plant.ceres is not None and self.yrplt == -99:
            # A crop that could not be planted: its planting date is -99 from the day the
            # window closed, and CERES-Maize writes its outputs from the day that is not
            # before it (MZ_CERES), PlantGro.OUT but not PlantN.OUT, which also asks for a
            # planting date (MZ_OPNIT).
            growth, nitrogen = self.plant.output(self._plant_day(), frop)
            if growth is not None:
                result.daily.append(growth)
            self._sweetcorn_fresh_weight(result)
        elif self.plant.sees_days_before_planting and not self.fallow:
            # Before the planting day: SG_OPHARV sums the environment in the phase that the
            # last season left, and OPHARV in that of a cabbage that is planted automatically
            self.plant.output_before_planting(self._plant_day())
        # CROPGRO sets the harvest stage in OUTPUT. OPVIEW must see it before OpMgmt.
        result.management_events.extend(self._management_events())
        self.reports.daily()  # OPVIEW: the lines of the crop in OVERVIEW.OUT
        if self.plant.ceres is not None:
            # OPVIEW puts the dry matter of the tops (TOPWT * 10 of MZ_OPHARV and SG_OPHARV) every
            # day, also before planting (PLANT BIOMAS of ModuleData, see __init__).
            state = self.plant.ceres.state
            rice = self.crop_code == "RI"  # RI_OPHARV passes the PBIOMS that RI_GROSUB left
            self.biomas = state.pbioms if rice else single(state.topwt * 10.0)
        elif self.plant.crgro is not None and not self.fallow:  # OPHARV; OPVIEW skips a fallow
            self.biomas = single(self.plant.crgro.state.topwt * 10.0)
        if self.csv:
            self._csv_output(result)

    def _sweetcorn_fresh_weight(self, result: SimulationResult) -> None:
        """Keep today's line of the ``FreshWt.OUT`` of sweet corn (``SW_FreshWt``)."""
        if self.plant.mzcer is not None and self.plant.mzcer.fresh_output is not None:
            result.fresh_weight.append(self.plant.mzcer.fresh_output)

    def _csv_output(self, result: SimulationResult) -> None:
        """Keep today's values that only the comma-separated files hold (`csv_values`)."""
        if self.iswwat == "Y" and self.wants("et.csv"):
            values = self.spam.csv_output(self.yrdoy, self.das)
            result.csv_values.setdefault("et.csv", []).append(values)
        if self.soilni is not None and self.frop > 1 and self.wants("n2o.csv"):
            # OpN2O writes n2o.csv every day, whatever the frequency of N2O.OUT.
            values = self.soilni.n2o_output(self.yrdoy, self.das)
            result.csv_values.setdefault("n2o.csv", []).append(values)

    def _csv_seasend(self, result: SimulationResult) -> None:
        """Keep what the comma-separated files of the season and the run need (`csv_values`).

        The identifiers of the run (the experiment, and those that CSCER writes), the number
        of soil layers (the headers of the files name as many layers as the run with most has)
        and the frequency of the daily files; and the values of ``Summary.OUT`` before
        ``OPSUM`` writes some as -99 (those of ``PrintText`` and ``PrintFlex``), which
        ``summary.csv`` writes as they are.
        """
        run = {
            "EXPNAME": self._inputs[0].name[:8],
            # CONTROL % TRTNUM, which the daily lines have: the position of the treatment
            # in the experiment in modes A and I, not its number (cropsimpy.core.session)
            "TRTNUM": self.control.trtnum,
            "NLAYR": self.soilprop.nlayr,
            "FROP": self.frop,
        }
        cscer = self.plant.cscer
        if cscer is not None:
            s = cscer.state
            run |= {"EXCODE": s.excode, "TN": s.tn, "RN": s.rn, "SN": s.sn, "ON": s.on,
                    "REP": s.rep, "CN": s.cn}  # fmt: skip
        result.csv_values["run"] = run
        if self.wants("summary.csv"):
            result.csv_values["summary.csv"] = dict(result.summary.values)

    def _management_record(self) -> dict[str, float] | None:
        """Return the values that DSSAT writes to ``MgmtOps.OUT`` today (``OpMgmt``)."""
        tillvals = self.till.tillvals
        omadata = self.omplace.omadata
        return self.opmgmt.daily(
            self.yrdoy,
            self.das,
            self.yrplt,
            self.irrig.nap,
            self.irrig.totir,
            self.till.tillno,
            tillvals.tildate,
            tillvals.tildep,
            self.soilprop.nlayr,
            self.soilprop.bd,
            self.soilprop.dlayr,
            self.fertdata.napfer,
            self.fertdata.amtfer,
            omadata.napres,
            omadata.cumresn,
            omadata.cumresp,
            self.fertdata.napfer_p,
            self.fertdata.amtfer_p,
            self.fertdata.napfer_k,
            self.fertdata.amtfer_k,
        )

    def _management_events(self) -> list[dict]:
        """Return today's events of ``MgmtEvent.OUT`` (``OpMgmt``).

        CERES-Maize and CROPGRO pass stage dates to ``OPVIEW`` each day. CSCER reports none.
        """
        opmgmt = self.opmgmt
        if self.plant.ceres is not None:
            stgdoy = list(self.plant.stgdoy)
            if self.model == "RICER":
                names = self.plant.ceres.state.stname
            elif self.model == "SGCER":
                from cropsimpy.crops.sgcer.model import STNAME as names
            else:
                names = self.plant.whaps.stage_names if self.plant.whaps is not None else MZ_STNAME
                if self.yrdoy == self.yrend:
                    stgdoy[16] = self.yrend  # MZ_CERES, before MZ_OPHARV calls OPVIEW
            opmgmt.opview(self.yrdoy, stgdoy, names)
        elif self.plant.crgro is not None:
            planting = self.plant.crgro.setup.planting
            names = stnames(self.crop_code, planting.plme or "S")
            stgdoy = self.plant.stgdoy
            if self.yrdoy == self.yrend and not self.planted:
                # CROPGRO, OUTPUT: the harvest stage is the last day of the season, also of a
                # crop that was never planted, whose outputs are not called here.
                stgdoy = list(stgdoy)
                stgdoy[16] = self.yrend
            opmgmt.opview(self.yrdoy, stgdoy, names)
        fertdata = self.fertdata
        fert_n = fert_p = fert_k = 0.0
        if self.yrdoy == fertdata.fertday:
            # MgmtOps sums each chemical form over the layers in REAL
            # before combining the three nitrogen totals for the event.
            fert_n = add(total(fertdata.addsnh4), total(fertdata.addsno3), total(fertdata.addurea))
            fert_p = total(fertdata.addspi)
            fert_k = total(fertdata.addski)
        omadata = self.omplace.omadata
        tillvals = self.till.tillvals
        return opmgmt.events(
            self.yrdoy,
            self.das,
            self.yrplt,
            fertdata.fertday,
            fert_n,
            omadata.resdat,
            _total(omadata.reswt),
            tillvals.tildate,
            tillvals.tildep,
            self.irramt if self.iswwat == "Y" else 0.0,
            self.irrig.depir,
            fert_p,
            fert_k,
            *self._in_season_harvest(),
        )

    def _in_season_harvest(self) -> tuple[int, float]:
        """Return the date and the weight of the last in-season harvest (``MHARVEST``).

        Only the fresh weight routine sets them, to -99 when a season with fresh weight starts:
        the runs of other crops see what the last one left, or zero.
        """
        crgro = self.plant.crgro
        if crgro is not None and crgro.state.fresh.ish_date is not None:
            self._mharvest = crgro.state.fresh.ish_date, crgro.state.fresh.ish_weight
        return self._mharvest

    def _mulch_record(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return the values of the variables DSSAT writes to ``Mulch.OUT`` (``OPMULCH``)."""
        year, doy = yr_doy(yrdoy)
        mulch = self.mulch
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "MCFD": mulch.mulchcover,
            "MDEPD": mulch.mulchthick,
            "MWAD": nint(mulch.mulchmass),
            "MWTD": mulch.mulchwat,
        }

    def _flood_record(self) -> dict[str, float]:
        """Return today's values of ``FloodW.OUT`` (``PADDY_MGMT`` and ``OpFlood``)."""
        year, doy = yr_doy(self.yrdoy)
        return {"YEAR": year, "DOY": doy, "DAS": self.das} | PaddyMgmt.daily_output(
            self.floodwat, self.weathr.rain_written, self.irramt
        )

    def _cscer_outputs(self, result: SimulationResult, seasend: bool, prints: bool) -> None:
        """The other files of CSCER's ``CER_Output`` (see `cropsimpy.crops.cscer.output`).

        Called every day from sowing, and once more at the end of a season that the
        management module ended (``seasend``); ``prints`` says whether ``CER_Output`` writes
        its daily files then (`cropsimpy.crops.cscer.output.prints_today`). On the harvest
        day, or at that end, the end-of-season files are made.
        """
        cscer = self.plant.cscer
        assert cscer is not None
        if prints and self.wants("PlantGr2.OUT"):
            result.plant_gr2.append(cscer.daily_output_gr2())
        if prints and self.wants("PlantGrf.OUT"):
            result.plant_grf.append(cscer.daily_output_grf())
        if not (seasend or cscer.harvested):
            return
        if self.model == "CSCRP":
            from cropsimpy.crops.cscrp import output

            output.harvest(
                cscer.state,
                result,
                seasend=seasend,
                run=self.control.run,
                observed=self.observed,
                daily=self.observed_daily,
                switches=self.switches,
                wants=self.wants,
                filea=self.has_observed,
                filet=self.has_observed_daily,
                filet_lines=self.observed_daily_lines,
            )
            cscer.season_end_written()
            return
        files = cscer.harvest_output(
            seasend=seasend,
            totir=self.totir,
            run=self.control.run,
            rnmode=self.control.rnmode,
            switches=self.switches,
            observed=self.observed,
            observed_daily=self.observed_daily,
            first_weather_date=self.first_weather_date,
            wants=self.wants,
        )
        result.plant_sum = files.plant_sum
        result.leaves = files.leaves
        result.measured = files.measured
        result.evaluate = files.evaluate
        result.plant_res = files.plant_res
        result.plant_rem = files.plant_rem
        result.plant_errors_a = files.plant_errors_a
        result.plant_errors_t = files.plant_errors_t
        if not result.overview and files.overview:
            # The part of OVERVIEW.OUT that CSCER writes after the header of the run
            # (`Cscer.overview_lines`): until the overview of the run is assembled here.
            result.overview = "\n".join(files.overview)

    def _seasend(self, result: SimulationResult) -> None:
        plant = self.plant
        if self.control.crop != "FA" and self.model not in ("CSCER", "CSCRP"):
            if plant.compares_measured:
                # The descriptions of the measured dates (GETDESC) are in DATA.CDE, which is
                # opened as the same unit: DETAIL.CDE is closed.
                self.fert.cde_at_end = False
            self.fert.check_detail()  # OPVIEW reads the name of the crop (GET_CROPD)
        das, frop = self.das, self.frop
        if EVERY_FROP_FIRST_AND_LAST_DAY.season_end(das, frop):
            # OPETPHOT, OPWEATH, OPSPAM and OpStemp write the last day at season end if they
            # did not write it in its OUTPUT phase, and a season that ended on its first day
            # again (they write on the first day whatever the phase). ET.OUT has the means
            # since its last line: of nothing (zero) for that first day.
            if self.etphot is not None and self.etphot.leaf:
                result.etphot.append(self.etphot.daily_output(self.yrdoy, das))
            elif self.leaf_fallow and self.csv and self.switches.idetc == "Y":
                # SPAM leaves ETPHOT out of a fallow but for its first and last calls: the
                # line of the last day has what the last crop left there (a text file is
                # closed by then, and the line is not in ETPhot.OUT).
                from cropsimpy.spam.etphot import fallow_output

                result.etphot.append(fallow_output(self._last_etphot, self.yrdoy, das, self.wvars))
                self.leaf_fallow_line = True
            result.weather.append(self.weathr.daily_output(self.yrdoy, das))
            if self.iswwat == "Y":
                cef = self.floodwat.cef
                if das == 1 and self.et_daily:
                    result.et.append(self.spam.season_end_output(self.yrdoy, das, cef))
                elif self.et_daily:
                    wvars = self.wvars
                    result.et.append(
                        self.spam.daily_output(
                            self.yrdoy, das, wvars.srad, wvars.tmax, wvars.tmin, cef
                        )
                    )
                if (record := self._soil_temperature_record(das, True)) is not None:
                    result.soil_temperature.append(record)
        if self.meevp == "Z" and (self.leaf_fallow or (self.etphot and self.etphot.leaf)):
            self.etphot_memory.stemp_open = False  # OPSTEMP, in ETPHOT's last call
        if EVERY_FROP_AND_LAST_DAY.season_end(das, frop) and self.iswwat == "Y":
            # OPWBAL, OPMULCH and OpFlood write the last day at the end of the season if they did
            # not write it in its OUTPUT phase.
            result.soil_water.append(self.watbal.season_end_output(self.day, das, self.mulch))
            if self.mulch_effects:
                result.mulch.append(self._mulch_record(self.yrdoy, das))
            if self.floodwat.nbund > 0:
                result.flood.append(self._flood_record())
        if (
            plant.cscer is not None
            and (plant.cscer.planted or self.model == "CSCRP")
            and not plant.harvested
            # (CSCRP: only the first season of a seasonal run, see `writes_season_end`)
            and (self.model != "CSCRP" or plant.cscer.writes_season_end)
        ):
            # The season ended without CSCER harvesting the crop: the management module ended
            # it on a date or at a growth stage. CER_Output is called once more, at the end of
            # the season, and writes the daily outputs of the last day again if it is one of
            # its days. CRP_Output writes its end of season for a crop that was never planted
            # too (an automatic planting that found no day in its window).
            if self.model == "CSCRP":
                plant.cscer.season_ended()
            prints = plant.cscer.planted and plant.cscer.prints_today(frop)
            if prints:
                result.daily.append(plant.cscer.daily_output())
                if self.iswnit == "Y":
                    result.plant_n.append(plant.cscer.daily_output_n())
            self._cscer_outputs(result, seasend=True, prints=prints)
        if (
            self.control.rnmode == "Q"
            and self.iswdis == "Y"
            and self.switches.idetd == "Y"
            and self.wants("Pest.OUT")
            and plant.crgro is not None
        ):
            # OPPEST ends the Pest.OUT of each run of a sequence with a line of zeros dated
            # the day after, so that the daily data of a long sequence graph correctly.
            # CROPGRO calls PEST at the end of the season; MZ_CERES does not, and writes no
            # such line.
            from cropsimpy.crops.pest import sequence_end_output

            result.pest.append(sequence_end_output(incyd_run(self.yrdoy, 1)))
        result.summary = plant.seasend(
            self.yrdoy, self.totir, self.irrig.totir, self.spam.cep, self.fertdata.amtfer
        )
        if self.plantp_op is not None:
            # OpPlantP: PlantP.OUT and PlantPBal.OUT
            op = self.plantp_op
            if self.wants("PlantP.OUT") or self.wants("plantp.csv"):
                result.plant_p = op.records
            if self.wants("PlantPBal.OUT"):
                result.plant_p_balance = {"daily": op.balance, "season": op.season}
            if self.wants("plantp.csv"):
                result.csv_values["plantp.csv"] = op.csv_lines
        # OPSUM writes the start of the simulation, the planting date of the management module
        # (LAND passes its YRPLT to OPSUM, whatever the crop did), and the last day of the
        # season as the harvest date and year.
        result.summary.values["SDAT"] = self.yrsim
        if not self.fallow:
            # (a fallow's planting date, -99, is that of its summary)
            result.summary.values["PDAT"] = self.yrplt
        result.summary.values["HDAT"] = self.yrdoy
        result.summary.values["HYEAR"] = yr_doy(self.yrdoy)[0]
        # PLANT: the status that the harvest gives, unless the crop model set one.
        cropstatus = plant.cropstatus if plant.cropstatus > 0 else self.authar.cropstatus
        result.summary.values["CRST"] = cropstatus
        if self.plant.crgro is not None:
            from cropsimpy.crops.crgro.n_balance import plant_n_balance

            result.plant_n_balance = plant_n_balance(self.plant.crgro.state, switches=self.switches)
        if self.soilorg is not None:
            result.summary.values.update(self.soilorg.summary(self.omplace.omadata.cumreswt))
        if self.opsoilpi is not None:
            # OpSoilPi: the P of the season, and the last line of SoilPi.OUT
            result.summary.values.update(
                self.opsoilpi.seasend(
                    self.soilpi, self.yrdoy, das, self.fertdata.amtfer_p, self.fertdata.napfer_p,
                    self.plant.puptake, das % frop != 0,
                )
            )  # fmt: skip
        if self.soilni is not None and self.soilorg is not None:
            result.summary.values.update(self.soilni.summary(self.fertdata))
            if self.das > 0:
                # OpGHG: the CO2-equivalent emissions of the season, which EnvSum.OUT writes
                n2o = self.soilni.n2o
                ghg = ghg_output(
                    self.methane, n2o.n2o_emitted, n2o.cn2o_emitted, self.co2enc, self.co2enc_y
                )
                self.emissions = {
                    "N2OEM": n2o.cn2o_emitted, "CO2EM": self.co2enc, "TCEQM": ghg["TCEQC"]
                }  # fmt: skip
            result.summary.values.update(self.emissions)
            if self.century is not None:
                # SoilNoBal_C, whose balance SoilNBalSum takes
                self.soilnobal_c_report = self.soilnobal_c.seasend(
                    self.century,
                    self.omplace.omadata.cumresn,
                    self.plant.senesce_n,
                    self.yrsim,
                    self.yrdoy,
                )
            result.n_balance = self.nbalsum.seasend(
                self.soilorg,
                self.soilni,
                self.mulch,
                self.fertdata.amtfer,
                self.omplace.omadata.cumresn,
                self.fertdata.unreleasedn,
                _total(self.plant.senesce_n),
            )
        if self.iswwat == "Y":
            # OpMethane: the methane emitted (-99 without the nitrogen balance)
            result.summary.values["CH4EM"] = self.methane.cumch4emission
        elif self.mesom != "P":
            # Without the water balance CENTURY does not call it (ISWWAT). SoilOrg asks the
            # same of a variable that it never sets, and so calls it.
            result.summary.values["CH4EM"] = -99.0
        # MgmtOps: the irrigations, with or without a water balance.
        result.summary.values.update({"IR#M": self.irrig.nap, "IRCM": self.irrig.totir})
        # OpMgmt: the end of the simulation and the harvest, with the yield as OPSUM has it
        opsum = self.opsum
        opsum.sumvals(result.summary.values, plant.bwah_sent, self.control.errcode)
        result.management_events.extend(
            self.opmgmt.seasend(
                self.das,
                self.authar.harvfrac,
                opsum.values["HWAH"],
                opsum.values["BWAH"],
                plant.harvres if self.control.sequence else (),
                self.yrdoy,
                *self._in_season_harvest(),
            )
        )
        if self.iswwat == "Y":
            result.summary.values.update(
                {
                    "PRCM": self.watbal.crain,
                    "ETCM": self.spam.cet,
                    "EPCM": self.spam.cep,
                    "ESCM": self.spam.cevap,
                    # The runoff, and the water that went over the bunds (OPWBAL)
                    "ROCM": add(self.watbal.trunof, self.floodwat.totbundro),
                    "DRCM": self.watbal.tdrain,
                    "SWXM": rounded(self.watbal.pesw() * 10.0),
                }
            )
        self.soil_reports.seasend(self, result)
        # OPSUM: the identifiers and the site of the run (SiteData)
        experiment, trt, controls, *_ = self._inputs
        model = model_name(self.crop_code, controls.general.smodel, self.model_argument)
        # The weather year that WEATHR puts at the end of the season (WYEAR)
        wyear = getattr(self.weathr, "wyear", 0) or yr_doy(self.yrsim)[0]
        result.summary.site = self.site.columns(
            self.control, trt, self.crop_code, model, experiment.name, wyear
        )
        if self.control.errcode > 0:
            aborted(result.summary)  # SUMVALS
        opsum.sumvals(result.summary.values, plant.bwah_sent, self.control.errcode)
        crop = plant.ceres or plant.crgro
        if crop is not None:
            # OPSTRESS: the productivities as it sends them, and the environment of the season
            # (EnvSumDat), but for a season without a day in the field
            opsum.sumvals(crop.opstress.productivity, None, self.control.errcode)
            if crop.opstress.env_sent:
                opsum.env = crop.opstress.env
        if opsum.summarizes(self.switches.idets):
            opsum.summary(result.summary, model, self.crop_code, self.switches.fmopt)
        if self.csv:
            self._csv_seasend(result)
        with_defaults(result.summary)
        self.reports.seasend(result)  # OVERVIEW.OUT, Evaluate.OUT, EnvSum.OUT, OUTPUT.LST
        # MgmtOps calls OM_Place again, once the soil and the crop have ended their season: what
        # it applies on this day starts the sums of the next season (`OmPlace.keep`).
        self.omplace.rate(
            self.yrdoy, self.yrplt, self.soilprop.nlayr, self.soilprop.dlayr, real=crop_real()
        )


def _check_water_options(meevp: str, mesom: str) -> None:
    """Refuse the options of the water balance that are not ported yet."""
    if meevp != "Z" and meevp not in PET_METHODS:
        # DSSAT-CSM stops on the first day: "Undefined EVAPO parameter in FileX."
        raise ValueError(
            f"evapotranspiration method EVAPO = {meevp!r} is not one of DSSAT-CSM: "
            f"use one of {', '.join(PET_METHODS)}"
        )


# The crop models and the crops with which IPSIM allows the phosphorus model, and the names of
# the crops of DETAIL.CDE that its messages give
_P_MODELS = ("CRGRO", "MZCER", "SGCER")
_P_CROPS = ("SB", "FA", "MZ", "PN", "SG", "TM", "GB")
_K_MODELS = ("MZCER", "RICER")
# The measurements of the experiment of a run: the attributes of `Land` that have them
_MEASURED = (
    "observed",
    "observed_daily",
    "has_observed",
    "has_observed_daily",
    "observed_daily_lines",
)
_CROP_NAMES = {
    "MZ": "Maize",
    "WH": "Wheat",
    "BA": "Barley",
    "FA": "Fallow",
    "RI": "Rice",
    "SG": "Sorghum",
}


def _check_phosphorus_potassium(iswpho: str, iswpot: str, model: str, crop: str) -> None:
    """Stop where DSSAT-CSM's input module stops on the phosphorus and potassium switches.

    ``IPSIM`` allows the phosphorus model only with the crop models and the crops it has been
    linked to and tested with (here CERES-Maize, CERES-Sorghum, CROPGRO soybean and fallow).
    Version 4.8.6.4 stops every run that requests potassium (``POTAS`` other than N), with a
    warning and an error. cropsimpy writes the warning and raises ``ValueError``.
    """
    if iswpho != "N":
        if model not in _P_MODELS:
            warning(
                "IPSIM",
                [
                    f"Phosphorus model has not been enabled for {model} model.",
                    "Please contact the CSM development team if you wish to contribute to ",
                    f"development of a P model for {model}.",
                ],
            )
            raise ValueError(
                f"the phosphorus model (PHOSP = {iswpho}) is not enabled for the crop model "
                f"{model}: DSSAT-CSM stops (Phosphorus model not enabled for this crop)"
            )
        if crop not in _P_CROPS:
            name = _CROP_NAMES.get(crop, crop)
            warning(
                "IPSIM",
                [
                    f"Phosphorus model has not been tested for {model} {name}.",
                    "Please contact the CSM development team if you wish to ",
                    f"contribute to development of a P model for {model} {name}.",
                ],
            )
            raise ValueError(
                f"the phosphorus model (PHOSP = {iswpho}) has not been tested for {model} "
                f"{name}: DSSAT-CSM stops"
            )
    if iswpot != "N":
        if model in _K_MODELS:
            name = _CROP_NAMES.get(crop, crop)
            warning(
                "IPSIM",
                [
                    f"Potassium model has not been tested for {model} {name}.",
                    "Please contact the CSM development team if you wish to ",
                    f"contribute to development of a K model for {model} {name}.",
                ],
            )
        else:
            warning(
                "IPSIM",
                [
                    f"Potassium model has not been enabled for {model} model.",
                    "Please contact the CSM development team if you wish to contribute to ",
                    f"development of a K model for {model}.",
                ],
            )
        raise ValueError(
            f"the potassium model (POTAS = {iswpot}) is not enabled for the crop model "
            f"{model}: DSSAT-CSM v4.8.6.4 stops every run that asks for it (Potassium model not "
            "enabled for this crop)"
        )


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


def _field_history(field_: Any) -> tuple[str, float]:
    """The field history that ``SOMFRAC_INIT`` reads: ``FLHST`` (five characters) and ``FHDUR``.

    A history without its duration is not used (``FHDUR`` -99).
    """
    if field_ is None or field_.fhdur is None:
        return "ERROR", -99.0
    # A blank A5 with a nonnegative duration is looked up as five blanks.
    code = field_.flhst or ""
    return code[:5].rjust(5), float(field_.fhdur)


def _harvres(plant: Plant) -> Residues:
    """The residues that a crop left at harvest (``HARVRES``): dry matter, lignin and N."""
    return Residues(
        list(plant.harvres), list(plant.harvres_lig), list(plant.harvres_n), list(plant.harvres_p)
    )


def _cscer_run(experiment: Experiment, trt: Treatment, controls: Any) -> dict[str, Any]:
    """Return what CSCER reads of the run for its outputs (``CER_Init``), for `PlantSetup`."""
    entry = experiment.cultivar(trt.cu)
    return {
        "excode": experiment.name,
        "ename": experiment.description,
        "trtno": trt.n,
        "rotation": trt.r,
        "tname": trt.tname,
        "sname": controls.general.sname or "",
        "ingeno": (entry.ingeno or "") if entry is not None else "",
        "cname": (entry.cname or "") if entry is not None else "",
    }


def _total(values: list[float]) -> float:
    """Return the sum of the values, added in order, as a Fortran loop adds them."""
    total = 0.0
    for value in values:
        total = total + value
    return total
