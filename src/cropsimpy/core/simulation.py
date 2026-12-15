"""The simulation driver: runs one treatment of an experiment, day by day.

Each day every module is asked for its rates, then to integrate them and then for its outputs,
in the order in which DSSAT-CSM calls them: weather, management, soil, soil-plant-atmosphere
and crop.

The driver runs wheat and barley (CSCER), maize (MZCER) and soybean (CROPGRO, CRGRO), with or
without the soil water balance (simulation option ``WATER``) and, with it, with or without the
nitrogen balance (``NITRO``). `cropsimpy.crops.plant` chooses the crop model.

Fortran source: ``CSM_Main/CSM.for`` (the season and day loops), ``CSM_Main/LAND.for`` (the
order of the module calls), ``Soil/SOIL.for`` (the order of the soil processes) and
``Management/MgmtOps.for`` (the order of the management operations).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from os import PathLike
from pathlib import Path

from cropsimpy.core.dates import incyd, to_yrdoy, yr_doy
from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.phases import Phase
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.plant import Plant, PlantDay, PlantSetup, crop_model
from cropsimpy.crops.summary import Summary
from cropsimpy.management.experiment import Experiment, SimulationControls, Treatment
from cropsimpy.management.fertilizer import FertData, FertPlace
from cropsimpy.management.harvest import AutHar
from cropsimpy.management.irrigation import ACTIVE as IRRIGATION_ACTIVE
from cropsimpy.management.irrigation import Irrig
from cropsimpy.management.planting import AutPlt
from cropsimpy.management.residue import OmPlace
from cropsimpy.management.tillage import Till
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.nbalance import SoilNBalSum
from cropsimpy.soil.organic import SoilOrg
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soildyn import Soildyn, read_soil
from cropsimpy.soil.soilni import SoilNi
from cropsimpy.soil.watbal import Watbal
from cropsimpy.spam.pet import METHODS as PET_METHODS
from cropsimpy.spam.spam import Spam
from cropsimpy.weather.co2 import DEFAULT_CO2, Co2Table, standard_co2
from cropsimpy.weather.weather import Weather
from cropsimpy.weather.weathr import WeatherVars, Weathr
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
    model. Soybean also reports hourly photosynthesis aggregated by day in ``etphot``,
    daily carbon in ``plant_c``, pest damage in ``pest`` when enabled, and plant nitrogen
    at harvest in ``plant_n_balance`` when the nitrogen report is enabled. The ``evaluate``
    record pairs simulated soybean values with measurements from FileA. The driver
    retains every crop day. On output dates, soybean stress factors are means over the
    configured reporting interval (``FROPT``).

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
    et: list[dict[str, float]] = field(default_factory=list)  # ET.OUT
    etphot: list[dict[str, float]] = field(default_factory=list)  # ETPhot.OUT
    soil_temperature: list[dict[str, float]] = field(default_factory=list)  # SoilTemp.OUT
    weather: list[dict[str, float]] = field(default_factory=list)  # Weather.OUT
    plant_c: list[dict[str, float]] = field(default_factory=list)  # PlantC.OUT
    pest: list[dict[str, float]] = field(default_factory=list)  # Pest.OUT
    plant_n: list[dict[str, float]] = field(default_factory=list)  # PlantN.OUT
    soil_n: list[dict[str, float]] = field(default_factory=list)  # SoilNi.OUT
    n2o: list[dict[str, float]] = field(default_factory=list)  # N2O.OUT
    mulch: list[dict[str, float]] = field(default_factory=list)  # Mulch.OUT
    plant_n_balance: dict[str, float] = field(default_factory=dict)  # PlantNBal.OUT
    n_balance: dict[str, float] = field(default_factory=dict)  # SoilNBalSum.OUT
    evaluate: dict[str, object] = field(default_factory=dict)  # Evaluate.OUT
    run: int = 1
    trtnum: int = 0


def simulate(
    experiment: Experiment,
    treatment: int,
    *,
    weather: Weather,
    soil: Soil,
    cultivar: Cultivar,
    ecotype: Ecotype,
    species: Species,
    co2: Co2Table | None = None,
    path_t: str | PathLike[str] | None = None,
    run: int = 1,
) -> SimulationResult:
    """Simulate one treatment of an experiment and return its daily and final results.

    The experiment says what was done: planting, fertilizer, irrigation and the simulation
    options. The weather, the soil and the genotype are given as objects, so any of them can be
    changed before the run. For soybean with ``DISES = Y``, ``path_t`` gives the FileT pest
    observations. When omitted, the driver looks beside the original experiment file for
    a file with the same name and the extension ``.SBT``. Soybean evaluation uses ``.SBA``
    measurements beside the experiment when available. ``run`` labels the report.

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
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    while not land.ended:
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
    land.run(Phase.SEASEND, result)
    return result


class Land:
    """A unit of land: its weather, its soil, its crop and their management (``LAND``).

    Creating it is the ``RUNINIT`` phase. `run` carries out one of the other phases by
    calling the modules in the order of DSSAT-CSM.
    """

    def __init__(
        self,
        experiment: Experiment,
        treatment: int,
        *,
        weather: Weather,
        soil: Soil,
        cultivar: Cultivar,
        ecotype: Ecotype,
        species: Species,
        co2: Co2Table | None = None,
        path_t: str | PathLike[str] | None = None,
        run: int = 1,
    ) -> None:
        trt = experiment.treatment(treatment)
        self.run_number = run
        self.trt = trt
        self.excode = experiment.name[:10]
        source = getattr(experiment, "_source_path", None)
        self.filea = source.with_suffix(".SBA") if source is not None else None
        controls = experiment.simulation_control(trt.sm)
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
        self.model = model = crop_model(crop_code, controls.general.smodel)
        self.iswwat = iswwat = options.water
        if iswwat not in ("Y", "N"):
            raise ValueError(f"simulation option WATER must be Y or N, not {iswwat!r}")
        # Without a water balance there is no nitrogen balance (IPSIM).
        self.iswnit = iswnit = options.nitro if iswwat == "Y" else "N"
        if iswnit not in ("Y", "N"):
            raise ValueError(f"simulation option NITRO must be Y or N, not {iswnit!r}")
        # Planting option (IPSIM): in capitals. A is automatic and F forced planting; any other
        # value is planting on the reported date.
        iplti = (management.plant or " ").upper()
        if not fallow and iplti not in ("A", "F") and planting.pdate is None:
            raise ValueError("the planting date is missing")
        if iplti in ("A", "F") and iswwat != "Y" and not fallow:
            raise NotImplementedError(
                "automatic planting (PLANT = A or F) without a water balance needs the soil "
                "temperature, which is not simulated without it yet"
            )

        # Methods, with the defaults of the input module (IPSIM).
        meevp = (methods.evapo or " ").upper()
        meinf = (methods.infil or " ").upper()
        if meevp == "Z":
            if crop_code == "SB":
                raise NotImplementedError(
                    "hourly energy balance (EVAPO = Z) is not simulated yet for soybean"
                )
            # DSSAT-CSM refuses it too, with or without a water balance: the hourly energy
            # balance needs the leaf-level photosynthesis (PHOTO = L), which the input module
            # changes to C for any model but CROPGRO.
            raise NotImplementedError(
                "evapotranspiration method EVAPO = Z (hourly energy balance, ETPHOT) needs the "
                "leaf-level photosynthesis of the CROPGRO models (PHOTO = L): DSSAT-CSM refuses "
                f"it for the crop model {model}"
            )
        mesev = "S" if (methods.mesev or "R").upper() == "S" else "R"
        mesom = methods.mesom if methods.mesom in ("P", "G") else "G"
        mesol = methods.mesol if methods.mesol in ("1", "2", "3") else "2"
        metmp = "D"  # The experiment file has no column for the soil temperature method.
        if iswwat == "Y":
            _check_water_options(controls, trt, meevp, meinf, mesom)
        # The mulch intercepts rain, evaporates and holds back runoff with INFIL = R, S or M.
        # With any other value (N) DSSAT-CSM leaves those effects out and writes no Mulch.OUT.
        self.mulch_effects = meinf in ("R", "S", "M")
        if iswnit == "Y" and "Y" in (options.phosp, options.potas):
            raise NotImplementedError("phosphorus and potassium are not simulated yet")
        iswdis = (options.dises or "N").upper()
        if iswdis != "N" and (crop_code != "SB" or iswdis != "Y"):
            raise NotImplementedError(
                f"pests and diseases (DISES = {iswdis}) are not simulated for {crop_code}"
            )

        field_ = experiment.field(trt.fl)
        initial = experiment.initial_condition(trt.ic)
        fertilizer = experiment.fertilizer(trt.mf)
        harvest = experiment.harvest(trt.mh)
        self.start: date = controls.general.sdate
        self.yrsim = to_yrdoy(self.start)
        self.fallow = fallow
        reported = to_yrdoy(planting.pdate) if planting and planting.pdate else -99
        self.autplt = AutPlt(controls.planting, iplti, crop_code, reported, self.yrsim)
        self.yrplt = self.autplt.yrplt
        if self.yrplt < self.yrsim and not fallow and iplti not in ("A", "F"):
            raise ValueError("the planting date is before the start of the simulation")
        self.day = self.start - timedelta(days=1)  # The day being simulated
        self.yrdoy = to_yrdoy(self.day)
        self.das = 0  # Days from the day before the start of the simulation
        self.ended = False

        self._co2_option = options.co2
        self._co2_table = co2 if co2 is not None else standard_co2()
        self._cco2 = weather.cco2

        # The modules
        self.weathr = Weathr(weather, WthMod(experiment.environment(trt.me)))
        try:
            analysis = experiment.soil_analysis(trt.sa)
        except KeyError:
            raise NotImplementedError("the treatment refers to missing soil analyses") from None
        self.soilprop, sw = read_soil(soil, mesol, iswwat, initial, iswnit, analysis)
        self.mulch = Mulch()
        # Tillage option (IPSIM): in capitals, and N if it is blank. Y and R switch it on.
        iswtil = (options.till or "N").upper()
        self.soildyn = Soildyn(self.soilprop, iswwat, meinf, iswtil)
        self.watbal = Watbal(
            self.soilprop,
            sw,
            iswwat,
            meinf,
            mesev,
            meevp,
            fldd=_or_missing(field_.fldd) if field_ else 0.0,
            icwd=_or_missing(initial.icwd) if initial else -99.0,
        )
        self.soilorg = SoilOrg(self.soilprop, crop_code, initial, iswnit) if iswwat == "Y" else None
        self.soilni = (
            SoilNi(self.soilprop, initial, iswwat, methods.nswit or 0, self.yrsim)
            if iswnit == "Y"
            else None
        )
        # Fertilizer option (IPSIM): in capitals.
        self.fert = (
            FertPlace(fertilizer, (management.ferti or " ").upper(), self.yrsim)
            if iswnit == "Y"
            else None
        )
        self.fertdata = FertData()
        # Residue option (IPSIM): in capitals; a blank applies nothing, as any unknown value.
        self.omplace = OmPlace(
            experiment.residue(trt.mr),
            controls.residues,
            (management.resid or " ").upper(),
            self.yrsim,
        )
        self.nbalsum = SoilNBalSum()
        self.spam = Spam(self.soilprop, crop_code, iswwat, meevp, meinf, mesev, metmp)
        # Irrigation option (IPSIM): in capitals.
        automatic = [controls.irrigation] if controls.irrigation is not None else []
        self.irrig = Irrig(
            experiment.irrigation(trt.mi),
            (management.irrig or " ").upper(),
            iswwat,
            self.yrsim,
            [*automatic, *controls.irrigation_stages],
            self.soilprop.dlayr,
        )
        self.till = Till(experiment.tillage(trt.mt), iswtil, self.yrsim)
        # The management module ends the season from the maturity date that the crop reports,
        # or on a date of its own (AUTHAR). CSCER also ends it itself, when it harvests.
        self.authar = AutHar(
            harvest,
            controls.harvest,
            (management.harvs or "M").upper(),
            self.yrsim,
            controls.planting,
        )
        self.yrend = -99  # Last day of the season, once it is known
        mepho = (methods.photo or "L").upper() if crop_code == "SB" else "C"
        if iswdis == "Y" and path_t is None and source is not None:
            path_t = source.with_suffix(".SBT")
        # IPSIM uses an interval of three when the output line is absent.
        self.output_controls = controls.outputs
        self.frop = 3 if controls.outputs is None else (controls.outputs.fropt or 0)
        if controls.outputs and controls.outputs.vbose in ("A", "D"):
            self.frop = 1
        if self.frop <= 0:
            self.frop = 10
        self.plant = Plant(
            PlantSetup(
                model=model,
                crop_code=crop_code,
                cultivar=cultivar,
                ecotype=ecotype,
                species=species,
                planting=planting,
                management=management,
                harvest=harvest,
                fertilizer=fertilizer,
                soilprop=self.soilprop,
                yrsim=self.yrsim,
                yrplt=self.yrplt,
                iswwat=iswwat,
                iswnit=iswnit,
                nitro=options.nitro,
                iswpho=(options.phosp or "N") if iswnit == "Y" else "N",
                iswpot=(options.potas or "N") if iswnit == "Y" else "N",
                iswdis=iswdis,
                harvfrac=self.authar.harvfrac if model != "CSCER" else (1.0, 0.0),
                automatic_planting=controls.planting,
                automatic_harvest=controls.harvest,
                meevp=meevp,
                mepho=mepho,
                isimi=controls.general.start or "S",
                iswsym=(options.symbi or "N").upper(),
                initial=initial,
                latitude=weather.lat,
                path_t=Path(path_t) if path_t is not None else None,
                treatment_number=trt.n,
                frop=self.frop,
            )
        )
        self.crop = self.plant.cscer or self.plant.mzcer or self.plant.crgro
        self.etphot = None
        if self.plant.crgro is not None and mepho == "L":
            from cropsimpy.crops.crgro.inputs import planting_inputs
            from cropsimpy.spam.etphot import ETPhot

            rows = planting_inputs(planting)
            self.etphot = ETPhot(cultivar, species, rows["rowspc"], rows["azir"], self.soilprop)
        self.plant.set_yrplt(self.yrplt)
        # The crop coefficients of the species for the ASCE evapotranspiration methods.
        self.spam.petstate.skc = self.plant.skc
        self.spam.petstate.kcbmax = self.plant.kcbmax

        self.tsomc_init = 0.0  # Carbon in the humus when the season starts, kg/ha
        self.co2enc = 0.0  # Net CO2 emitted since then, estimated from that carbon, kg C/ha
        self.totir = 0.0  # Irrigation applied, as the crop knows it, mm
        self.irramt = 0.0  # Irrigation that reaches the soil today, mm
        self.wvars: WeatherVars = self.weathr.vars
        self._zeros1 = [0.0] * (NL + 1)

    @property
    def planted(self) -> bool:
        """True from the planting day on: the crop model is called. Never in a fallow."""
        return not self.fallow and self.yrdoy >= self.yrplt and self.yrplt != -99

    def next_day(self) -> None:
        self.day += timedelta(days=1)
        self.yrdoy = to_yrdoy(self.day)
        self.das += 1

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

    def _co2(self, yrdoy: int) -> float:
        """Return the CO2 concentration of a day (``CO2VAL``)."""
        if self._co2_option == "M":
            return self._co2_table.on(yrdoy)
        if self._co2_option == "W" and self._cco2 and self._cco2 > 1.0:
            return self._cco2
        return self._co2_table.base if self._co2_table.base > 1.0 else DEFAULT_CO2

    def _seasinit(self, result: SimulationResult) -> None:
        result.run = self.run_number
        result.trtnum = self.trt.n
        # Weather: that of the day before the start, with the day length of the start date.
        self.wvars = self.weathr.seasinit(self.start, self._co2(self.yrsim))

        # Soil: properties, organic matter and mulch, inorganic nitrogen, then the water
        # balance.
        self.soildyn.seasinit(self.till.tillvals.ntil)
        if self.soilorg is not None:
            self.soilorg.seasinit(self.mulch)
            self.tsomc_init = self.soilorg.tsomc
            self.co2enc = 0.0
        if self.soilni is not None and self.soilorg is not None:
            result.soil_n.append(self.soilni.seasinit(self.watbal.sw_init, self.yrsim, 0))
            self.nbalsum.seasinit(self.soilorg, self.soilni, self.mulch)
        first = self.watbal.seasinit(self.mulch)
        if first is not None:
            # The initial conditions are dated the day before the simulation starts.
            result.soil_water.append(
                {"YEAR": self.day.year, "DOY": self.yrdoy % 1000, "DAS": 0, **first}
            )
            if self.mulch_effects:
                result.mulch.append(self._mulch_record(incyd(self.yrsim, -1), 0))

        # Soil-plant-atmosphere
        if self.iswwat == "Y" or self.plant.crgro is not None:
            self.spam.seasinit(self.watbal.sw, self.wvars, self.yrsim % 1000)

        # Crop: its extinction coefficient partitions the potential evapotranspiration.
        self.plant.seasinit()

    def _rate(self) -> None:
        yrdoy = self.yrdoy
        nlayr = self.soilprop.nlayr
        watbal = self.watbal
        spam = self.spam
        plant = self.plant

        # Weather
        wvars = self.wvars = self.weathr.rate(self.day, self._co2(yrdoy))

        # Management: the planting date, if it is automatic.
        if self.autplt.iplti in ("A", "F") and not self.fallow:
            s = self.soilprop
            self.yrplt = self.autplt.rate(
                yrdoy, self.iswwat, s.dlayr, s.dul, s.ll, spam.st, watbal.sw
            )
            plant.set_yrplt(self.yrplt)
            if self.autplt.mdate == yrdoy:
                # The crop could not be planted: the season ends as if it had matured today.
                plant.mdate = yrdoy
        if self.fert is not None:
            self.fertdata = self.fert.rate(
                yrdoy, nlayr, self.soilprop.dlayr, self.yrplt, self.soilprop.ds
            )
        omadata = self.omplace.rate(yrdoy, self.yrplt, nlayr, self.soilprop.dlayr)
        tillvals = self.till.rate(yrdoy)
        s = self.soilprop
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
            spam.eop,
            spam.evap,
            watbal.runoff,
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
        watbal.rate(wvars.rain, wvars.tmax, self.irramt, self.mulch, yrdoy, tillvals)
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
            )

        # CROPGRO also receives the soil temperature in potential production.
        if self.iswwat == "Y" or plant.crgro is not None:
            spam.rate(
                yrdoy % 1000,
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
            )

            if spam.mesev == "S":
                # With the Suleiman-Ritchie method the upward flow comes from the evaporation
                # of each layer: the soil sees it tomorrow.
                watbal.upflow = spam.upflow

        # SPAM calls ETPHOT for leaf-level photosynthesis after computing the potential
        # transpiration. The canopy is that of yesterday's integration.
        if self.etphot is not None:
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

        # Crop: before planting it only sets its leaf area and its roots to zero.
        plant.rate(self._plant_day())

    def _plant_day(self) -> PlantDay:
        """Return what the crop is told today, as the other modules have it now."""
        watbal = self.watbal
        spam = self.spam
        soilni = self.soilni
        return PlantDay(
            yrdoy=self.yrdoy,
            das=self.das,
            weather=self.wvars,
            snow=watbal.snow,
            sw=watbal.sw,
            st=spam.st,
            no3=soilni.no3_plant if soilni is not None else self._zeros1,
            nh4=soilni.nh4_plant if soilni is not None else self._zeros1,
            eo=spam.eo,
            eop=spam.eop,
            ep=spam.ep,
            et=spam.et,
            evap=spam.evap,
            trwup=spam.trwup,
            yrend=self.yrend,
            pg=self.etphot.pg if self.etphot is not None else 0.0,
            agefac=self.etphot.agefac if self.etphot is not None else 1.0,
            pcinpd=self.etphot.pcinpd if self.etphot is not None else 0.0,
            tgro=self.wvars.tairhr,
            tgroav=self.wvars.tgroav,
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
        if self.soilni is not None and self.soilorg is not None:
            self.soilni.integr(self.soilorg.imm, self.soilorg.mnr)

        # Soil-plant-atmosphere
        spam.integr()

        # Crop: it sees the soil water and the evapotranspiration as just updated.
        if self.planted:
            plant.integr(self._plant_day())
            if plant.harvested:
                self.ended = True

        # Management. The crop knows the irrigation applied up to yesterday.
        self.totir = self.irrig.totir
        self.irrig.integr()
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

    def _output(self, result: SimulationResult) -> None:
        wvars = self.wvars
        result.weather.append(self.weathr.daily_output(self.das))
        if self.etphot is not None:
            result.etphot.append(self.etphot.daily_output(self.yrdoy, self.das))
        if self.iswwat == "Y":
            result.soil_water.append(self.watbal.daily_output(self.day, self.das, self.mulch))
            result.et.append(
                self.spam.daily_output(self.yrdoy, self.das, wvars.srad, wvars.tmax, wvars.tmin)
            )
            result.soil_temperature.append(self.spam.stemp.daily_output(self.yrdoy, self.das))
            if self.mulch_effects:
                result.mulch.append(self._mulch_record(self.yrdoy, self.das))
        if self.soilorg is not None:
            # Net CO2 emitted, estimated from the change of the carbon in the humus (OpGHG).
            self.co2enc = self.tsomc_init - self.soilorg.tsomc
        if self.soilni is not None:
            result.soil_n.append(self.soilni.daily_output(self.yrdoy, self.das, self.fertdata))
            result.n2o.append(self.soilni.n2o_output(self.yrdoy, self.das))
        if self.planted:
            growth, nitrogen = self.plant.output(self._plant_day())
            result.daily.append(growth)
            if self.plant.crgro is not None:
                result.plant_c.append(self.plant.crgro.plant_c)
                if self.plant.crgro.pest_output:
                    result.pest.append(self.plant.crgro.pest_output)
            # CERES-Maize writes PlantN.OUT, full of zeros, without a nitrogen balance too.
            if self.iswnit == "Y" or self.model != "CSCER":
                result.plant_n.append(nitrogen)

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

    def _seasend(self, result: SimulationResult) -> None:
        result.summary = self.plant.seasend(
            self.yrdoy, self.totir, self.irrig.totir, self.spam.cep, self.fertdata.amtfer
        )
        if self.plant.crgro is not None:
            from cropsimpy.crops.crgro.evaluate import evaluate, read_filea
            from cropsimpy.crops.crgro.n_balance import plant_n_balance

            observed = read_filea(self.filea) if self.filea and self.filea.is_file() else ()
            evaluation = evaluate(self.plant.crgro.state, observed, self.trt.n, self.autplt.iplti)
            result.evaluate = evaluation.record(
                self.run_number, self.excode, self.trt.n, self.trt.r
            )

            result.plant_n_balance = plant_n_balance(
                self.plant.crgro.state, outputs=self.output_controls
            )
            result.summary.values.update(
                {
                    "SDAT": self.yrsim,
                    "HYEAR": self.yrdoy // 1000,
                    "IR#M": self.irrig.nap,
                    "IRCM": self.irrig.totir,
                }
            )
        if self.model != "CSCER" and self.plant.cropstatus <= 0:
            # The crop did not say how it ended: the harvest does.
            result.summary.values["CRST"] = self.authar.cropstatus
        if self.soilorg is not None:
            result.summary.values.update(self.soilorg.summary(self.omplace.omadata.cumreswt))
        if self.soilni is not None and self.soilorg is not None:
            result.summary.values.update(self.soilni.summary(self.fertdata))
            result.summary.values["CO2EM"] = self.co2enc
            result.n_balance = self.nbalsum.seasend(
                self.soilorg,
                self.soilni,
                self.mulch,
                self.fertdata.amtfer,
                self.omplace.omadata.cumresn,
                self.fertdata.unreleasedn,
            )
        if self.iswwat == "Y":
            result.summary.values.update(
                {
                    "IR#M": self.irrig.nap,
                    "IRCM": self.irrig.totir,
                    "PRCM": self.watbal.crain,
                    "ETCM": self.spam.cet,
                    "EPCM": self.spam.cep,
                    "ESCM": self.spam.cevap,
                    "ROCM": self.watbal.trunof,
                    "DRCM": self.watbal.tdrain,
                    "SWXM": self.watbal.pesw() * 10.0,
                }
            )


def _check_water_options(
    controls: SimulationControls, trt: Treatment, meevp: str, meinf: str, mesom: str
) -> None:
    """Refuse the options of the water balance that are not ported yet."""
    if meevp not in PET_METHODS:
        # DSSAT-CSM stops on the first day: "Undefined EVAPO parameter in FileX."
        raise ValueError(
            f"evapotranspiration method EVAPO = {meevp!r} is not one of DSSAT-CSM: "
            f"use one of {', '.join(PET_METHODS)}"
        )
    if mesom == "P":
        raise NotImplementedError(
            "soil organic matter method MESOM = P (CENTURY) is not simulated yet: use G"
        )


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value
