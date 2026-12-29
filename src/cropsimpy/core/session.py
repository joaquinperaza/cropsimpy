"""Several runs in one session: seasonal runs, sequences and the treatments of an experiment.

DSSAT-CSM simulates, in one call of the program, a list of runs that its run mode decides
(``CSM_Main/CSM.for``): one treatment (``C``), every treatment of an experiment (``A``) or
those of a batch file (``B``), each of them over several seasons when its simulation controls
ask for several years (``NYERS``; the seasonal analysis, ``N``), or the components of a crop
rotation one after the other, the soil of each run going on from the run before (the sequence
analysis, ``Q``). A `Session` is that call of the program: it numbers the runs, moves the dates
of each season and of each run of a sequence, and keeps what the modules keep from one run to
the next. Each season gives a `cropsimpy.core.simulation.SimulationResult`.

Four functions cover the usual cases: `simulate_seasons` (one treatment over the years of its
simulation controls), `simulate_sequence` (a crop rotation), `simulate_treatments` (several
treatments in one session, as DSSAT runs an experiment) and `simulate_forecast` (a yield
forecast: the season of one year over an ensemble of the weather of past years).
`cropsimpy.core.simulation.simulate` runs one season of one treatment.

What the other run modes of DSSAT-CSM do:

| Mode | What it is | In cropsimpy |
| ---- | ---------- | ------------ |
| ``A`` | Every treatment of an experiment file | `simulate_treatments` |
| ``B`` | The treatments listed in a batch file | `simulate_treatments` with ``rnmode="B"`` |
| ``C`` | One treatment from the command line | `simulate`, or `simulate_seasons` with ``rnmode="C"`` |
| ``N`` | Seasonal analysis: treatments of a batch file over ``NYERS`` years | `simulate_seasons` |
| ``Q`` | Sequence analysis: the rotation of a batch file, ``NREPS`` times | `simulate_sequence` |
| ``F`` | Farm model: as ``Q``, but one run per batch line, all of the first line of the treatment | `simulate_sequence` with ``rnmode="F"`` |
| ``S`` | Spatial analysis: the lines of a batch file, each a grid cell | `simulate_treatments` with ``rnmode="S"`` |
| ``E`` | Sensitivity analysis from a batch file | `simulate_treatments` with ``rnmode="E"`` (see below) |
| ``G``, ``T`` | GENCALC, the genetic coefficient calculator | `simulate_treatments` with ``rnmode="G"`` (one year) |
| ``L`` | Gene-based model (locus) from a batch file | `simulate_treatments` with ``rnmode="L"`` |
| ``I`` | Interactive: menus to choose and change the inputs | Python itself |
| ``D`` | Debug: reads the temporary input file of the input module | not needed: the inputs are objects |
| ``Y`` | Yield forecast: treatments of a batch file, each over an ensemble of ``NYERS`` years | `simulate_forecast`, or `Session` with ``rnmode="Y"`` |

The modes differ in a few places of the modules, which are reproduced: in ``N``, ``Q`` and ``F``
the weather generator is seeded only in the first run of the session (in ``Y``, in the first
member of each forecast), ``G`` runs one season whatever ``NYERS`` says, ``Q`` and ``F`` carry
the soil from one run to the next and move the dates of the operations to the years of the run,
and ``S``, ``N`` and ``Y`` write no ``Evaluate.OUT`` when the outputs are off (``VBOSE = 0``).
The sensitivity analysis of DSSAT (``E`` and the menus of ``I``) changes the inputs before a run
through its menus (``SENS``): in cropsimpy the inputs are objects, which a program changes
before it simulates.

A yield forecast (``Y``) runs the season of a treatment once for each year of an ensemble: the
``NYERS`` years before the year of the start of the simulation. Every member has the weather
observed up to the day before the forecast date (``FODAT`` of the line ``SIMDATES`` of the
simulation controls; missing, the day after the last weather record) and from it the weather of
the same days in its year of the ensemble (`cropsimpy.weather.forecast`). The dates of the
simulation are those of the forecast year in every member. Each member is a run (``RUNNO``)
and a replication (``REPNO``, the ``P#`` column of ``Summary.OUT``); the season counter
``MULTI`` stays 0, so the modules treat every member as a first season (the warnings of the
soil initialization are repeated, the dates of the operations do not move), but the input module
runs once a forecast, and CSM rewrites the header of each member (``MULTIRUN``). The modules also
read the forecast mode in a few places: WATBAL reads the initial conditions again in every
member, ``CER_Growth`` (wheat and barley) takes the planting date from CSM, ``OPVIEW``
(maize) rewrites the header on the planting day, and ``MgmtEvent.OUT`` has one header for the
whole forecast.

Fortran source: ``CSM_Main/CSM.for`` (the run and season loops, and the forecast mode),
``Utilities/RunList.for`` (``RunList.OUT``), ``Utilities/CheckRunMode.f90``,
``InputModule/ipexp.for`` (the treatment line of a sequence run) and ``InputModule/IPSIM.for``
(the forecast date, ``SIMDATES``).
"""

import inspect
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

from cropsimpy.core.control import RUN_MODES, Control
from cropsimpy.core.dates import incyd_run, to_yrdoy, yr_doy
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import (
    Land,
    SimulationResult,
    _run_experiment,
    _switches,
    end_run,
    start_run,
    treatment_entry,
    weather_start,
)
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.plant import crop_model
from cropsimpy.management.experiment import CultivarEntry, Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.co2 import Co2Table
from cropsimpy.weather.weather import Weather

Genotype = tuple[Cultivar, Ecotype | None, Species]
# The genotype of each crop: by crop code ("MZ") or by crop and model (("WH", "WHAPS")), or a
# function of the cultivar entry, or of the cultivar entry and the model of the run
Genotypes = (
    Mapping[str | tuple[str, str], Genotype]
    | Callable[[CultivarEntry], Genotype]
    | Callable[[CultivarEntry, str], Genotype]
)


class Session:
    """One call of DSSAT-CSM, including the state shared between runs.

    In a crop rotation (mode ``Q``), the session carries the soil state from each run into the
    next. See `simulate_sequence` for the components of a rotation.

    ``rnmode`` is the run mode (see the table of the module). `run` makes one pass of the run
    loop of ``CSM``: the input module, the ``RUNINIT`` phase and the seasons of a treatment (or
    of a component of a rotation, or the members of a yield forecast), and returns their
    results.

    Examples:
        The three forecasts of DSSAT's example ``CAPE2002.FCX`` in one session, as DSSAT runs
        its batch file (here with the CERES organic matter; ``CAPE8437.WTH`` and ``KZ.SOL`` are
        in DSSAT's data): 108 results, numbered as the runs of DSSAT.

        ```python
        from cropsimpy.core.session import Session
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        experiment = Experiment.from_filex("CAPE2002.FCX")
        for controls in experiment.simulation_controls:
            controls.methods.mesom = "G"
        cultivar = Cultivar.from_cul("WHCER048.CUL", "KZ0001")
        inputs = dict(
            weather=Weather.from_wth("CAPE8437.WTH"),
            soil=Soil.from_sol("KZ.SOL", "KZ01826030"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
        )
        session = Session("Y")
        for treatment in (1, 2, 3):
            members = session.run(experiment, treatment, **inputs)
            mean = sum(member.summary["HWAM"] for member in members) / len(members)
            runs = f"{members[0].run}-{members[-1].run}"
            print(f"treatment {treatment}: runs {runs}, mean yield {mean:.0f} kg/ha")
        ```
    """

    def __init__(self, rnmode: str = "A", outputs: Collection[str] | None = None) -> None:
        rnmode = rnmode.upper()
        if rnmode not in RUN_MODES:
            # CheckRunMode
            raise ValueError(f"run mode {rnmode!r} is not one of DSSAT-CSM: {RUN_MODES}")
        self.control = Control(rnmode=rnmode, run=0)
        self.outputs = outputs
        self.land: Land | None = None  # The land of the run before
        self.nyrs = 1
        self.nreps = 1
        self.yrsim = -99
        self.yrsim_save = -99
        self.yrdoy = 0
        self.yrdoy_end = 9999999
        self.expno = 0  # RunList: the experiment files, numbered
        self._filex_last = ""

    def run(
        self,
        experiment: Experiment,
        treatment: int,
        rotation: int = 0,
        *,
        weather: Weather | None = None,
        climate: Climate | None = None,
        soil: Soil,
        cultivar: Cultivar | None,
        ecotype: Ecotype | None = None,
        species: Species | None,
        co2: Co2Table | None = None,
        observed: Sequence[Mapping[str, Any]] | None = None,
        observed_daily: Sequence[Mapping[str, Any]] | None = None,
        generated: Weather | None = None,
        model: str | None = None,
    ) -> list[SimulationResult]:
        """Simulate a treatment (or a component of a rotation, by its rotation number).

        Returns one result per season: ``NYERS`` of them (one in a sequence and in ``G``). In
        the forecast mode (``Y``) the seasons are the members of the ensemble: ``weather`` is the
        observed weather of the forecast year (with ``WTHER = M``, also that of the years of the
        ensemble), ``climate`` the climate that generates the weather of the members (``W``,
        ``S``) and ``generated`` the weather generated beforehand of the years of the ensemble
        (``G``). See `simulate_forecast`. ``model`` is the crop model asked for, which counts
        when the experiment names none (see `cropsimpy.core.simulation.simulate`).
        """
        experiment = _run_experiment(experiment)
        c = self.control
        c.run += 1
        c.yrdoy = 0
        c.rotnum, c.trtnum = rotation, treatment
        c.errcode, c.cropstatus = 0, -99
        if c.rnmode == "F":
            rotation = 0  # IPEXP looks for the rotation number only in Q: the headers name it
        entry = treatment_entry(experiment, treatment, rotation)
        if c.rnmode in ("A", "I"):
            # In these modes the input module counts the lines of the treatments (TRTN) and
            # CSM takes CONTROL % TRTNUM from that counter: the position of the treatment in
            # the experiment, not its number. The balance summaries (SWBalSum.OUT,
            # SoilCBalSum.OUT, SoilNBalSum.OUT, SoilPBalSum.OUT) print it as TN.
            c.trtnum = next(i for i, line in enumerate(experiment.treatments, 1) if line is entry)
        controls = experiment.simulation_control(entry.sm)
        if controls is None:
            raise ValueError(f"treatment {treatment} needs simulation controls")
        if c.run == 1 or c.rnmode != "Q":
            # The input module (IPSIM, IPEXP): the years, the replications and the start
            general = controls.general
            self.nyrs = general.nyers if general.nyers is not None else 1
            if c.rnmode == "G":
                self.nyrs = 1
            if self.nyrs < 1:
                raise ValueError(f"no year to simulate (NYERS = {self.nyrs})")
            self.nreps = general.nreps if general.nreps is not None else 1
            kept = self.land.planting_dates if self.land is not None else (-99, -99)
            self.yrsim = weather_start(experiment, entry, weather, climate, generated, kept)[0]
            if controls.planting is not None:
                # IPSIM reads the forecast date from the line after those of the automatic
                # management (SIMDATES), when they are there; otherwise CONTROL keeps it.
                simdates = controls.simdates
                c.fodat = -99
                if simdates is not None and simdates.fodat is not None:
                    c.fodat = to_yrdoy(simdates.fodat)
                elif simdates is not None and simdates.foday is not None:
                    c.fodat = simdates.foday  # A blank: zero, before any start of a simulation
        if self.nyrs > 1:
            self.yrsim_save = self.yrsim
        if c.rnmode in ("F", "Q"):
            if c.run == 1:
                yr, isim = yr_doy(self.yrsim)
                self.yrdoy_end = incyd_run((yr + self.nyrs) * 1000 + isim, -1)
            self.nyrs = 1
        if c.rnmode == "Y":
            c.repno = 1
        if c.rnmode != "Q" or c.run == 1:
            self.yrdoy = self.yrsim
        multi = 0
        yrdif = 0
        endyrs = 0
        if c.rnmode in ("F", "Q") and c.run > 1:
            self.yrsim = incyd_run(self.yrdoy, 1)
            yrdif = yr_doy(self.yrsim)[0] - yr_doy(self.yrsim_save)[0]
        nyrs = self.nyrs
        c.nyrs, c.multi, c.yrdif = nyrs, multi, yrdif
        c.yrsim = self.yrsim  # CONTROL % YRDOY stays 0 while the input module runs

        results: list[SimulationResult] = []
        result = SimulationResult()
        if self.land is not None and c.rnmode in ("F", "Q"):
            # FILL_ISWITCH: the runs of a sequence keep the output switches of the first one,
            # with the verbosity that decides their warnings and notes.
            switches = self.land.switches
        else:
            switches = _switches(experiment, treatment, c.rnmode, rotation)
        log = MessageLog(c, result.messages, switches.idetl)
        filex = f"{experiment.name[:8]}.{experiment.name[8:10]}X"
        if filex != self._filex_last:
            self.expno = self.expno + 1
            self._filex_last = filex
        with collect(log):
            start_run(c, experiment, treatment, rotation, result, switches, self.expno)
            land = Land(
                experiment,
                treatment,
                weather=weather,
                soil=soil,
                cultivar=cultivar,  # type: ignore[arg-type]
                ecotype=ecotype,  # type: ignore[arg-type]
                species=species,  # type: ignore[arg-type]
                co2=co2,
                run=c.run,
                outputs=self.outputs,
                control=c,
                climate=climate,
                observed=observed,
                observed_daily=observed_daily,
                rotation=rotation,
                previous=self.land,
                generated=generated,
                model=model,
            )
            # The last stage saved by OPVIEW survives a change of crop or season.
            last_report = self.land.opmgmt if self.land is not None else None
            # The seasons
            while endyrs != nyrs:
                if nyrs > 1:
                    endyrs = endyrs + 1
                    if c.rnmode != "Y":
                        multi = multi + 1
                else:
                    multi = 1
                    endyrs = 1
                if multi > 1:
                    c.run = c.run + 1
                    yr, isim = yr_doy(self.yrsim_save)
                    self.yrsim = (yr + multi - 1) * 1000 + isim
                    if c.errcode != 0:
                        c.errcode = 0
                        if c.rnmode in ("Q", "Y"):
                            break
                    result = SimulationResult()
                    log.messages = result.messages
                # Forecast mode: each member of the ensemble after the first is a run, and a
                # replication; the start of the simulation stays that of the forecast year.
                member = c.rnmode == "Y" and endyrs > 1
                if member:
                    c.run = c.run + 1
                    c.repno = c.repno + 1
                    result = SimulationResult()
                    log.messages = result.messages
                if c.rnmode != "Q" or c.run > 1:
                    self.yrdoy = self.yrsim
                c.das, c.yrsim, c.yrdoy = 0, self.yrsim, self.yrdoy
                c.multi, c.endyrs = multi, endyrs
                result.run, result.trtnum, result.rotnum = c.run, treatment, c.rotnum
                result.multi, result.repno = multi, c.repno
                if multi > 1 or member:
                    land.start_season()
                if last_report is not None:
                    land.opmgmt.keep_stage(last_report)
                last_report = land.opmgmt
                land.run(Phase.SEASINIT, result)
                while not land.ended:
                    land.next_day()
                    land.run(Phase.RATE, result)
                    land.run(Phase.INTEGR, result)
                    land.run(Phase.OUTPUT, result)
                land.run(Phase.SEASEND, result)
                forecast = land.weathr.forecast
                if c.rnmode == "Y" and endyrs == nyrs and forecast is not None:
                    # WEATHR, SEASEND: the observed weather is freed after the last member
                    forecast.finish()
                self.yrdoy = land.yrdoy
                end_run(c)
                results.append(result)
        self.land = land
        return results

    @property
    def sequence_done(self) -> bool:
        """True when a sequence has reached the end of its years (``YRDOY >= YRDOY_END``)."""
        return self.yrdoy >= self.yrdoy_end

    def next_replication(self) -> bool:
        """Start the next replication of a sequence; return False after the last (``CSM``)."""
        c = self.control
        c.repno = c.repno + 1
        if c.repno > self.nreps:
            return False
        c.run = 0
        return True


def run_model(experiment: Experiment, entry: Any, model: str | None = None) -> str | None:
    """Return the crop model that a treatment line of an experiment runs with.

    ``entry`` is the line of the treatment (or of the component of a rotation) and ``model``
    the model asked for. It is the choice of `cropsimpy.crops.plant.crop_model`, made before the
    run so that the genotype of that model can be looked up. ``None`` without a cultivar.
    """
    cultivar = experiment.cultivar(entry.cu)
    if cultivar is None:
        return None
    controls = experiment.simulation_control(entry.sm)
    smodel = controls.general.smodel if controls is not None else None
    return crop_model((cultivar.cr or "").upper(), smodel, model)


def _takes_model(function: Callable[..., Any]) -> bool:
    """Whether a function of the cultivar entry also asks for the model of the run."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    required = [
        p
        for p in parameters
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) and p.default is p.empty
    ]
    return len(required) >= 2


def _genotype(
    genotypes: Genotypes, entry: CultivarEntry | None, model: str | None = None
) -> Genotype | tuple[None, ...]:
    """Return the cultivar, the ecotype and the species of a cultivar entry.

    ``model`` is the crop model of the run. A crop with several models has a cultivar file for
    each, and the same identifier is another cultivar in each of them (wheat ``IB0488`` is in
    ``WHCER048.CUL``, ``WHAPS048.CUL`` and ``WHCRP048.CUL``): a mapping is looked up by crop
    and model first (``("WH", "WHAPS")``), then by crop alone (``"WH"``), which is the genotype
    of the crop whatever its model.
    """
    if entry is None:
        return (None, None, None)
    if callable(genotypes):
        if model is not None and _takes_model(genotypes):
            return genotypes(entry, model)
        return genotypes(entry)
    crop = (entry.cr or "").upper()
    if crop == "FA" and crop not in genotypes:
        # A fallow uses no genotype; DSSAT-CSM does not read one.
        return next(iter(genotypes.values())) if genotypes else (None, None, None)
    if model is not None and (crop, model) in genotypes:
        return genotypes[(crop, model)]
    return genotypes[crop]


def _pick(value: Any, key: str | None) -> Any:
    """A single object, or the one of a mapping by its key (a soil id, a station)."""
    if isinstance(value, Mapping):
        return value[key]
    return value


def simulate_seasons(
    experiment: Experiment,
    treatment: int,
    *,
    weather: Weather | None = None,
    climate: Climate | None = None,
    soil: Soil,
    cultivar: Cultivar,
    ecotype: Ecotype | None = None,
    species: Species,
    co2: Co2Table | None = None,
    outputs: Collection[str] | None = None,
    observed: Sequence[Mapping[str, Any]] | None = None,
    observed_daily: Sequence[Mapping[str, Any]] | None = None,
    rnmode: str = "N",
    model: str | None = None,
) -> list[SimulationResult]:
    """Simulate a treatment over the years of its simulation controls (a seasonal analysis).

    The simulation controls give the number of seasons (``NYERS``). Each season starts on the
    start date of the first moved by a year a season, and so do the dates of the operations
    (planting, irrigation, fertilizer...); the soil starts every season from the initial
    conditions, and the weather is that of the season's years: ``weather`` must hold them all
    (or ``climate`` generate them, as the seasonal examples of DSSAT do). DSSAT runs a seasonal
    analysis in mode ``N``, where the weather generator goes on from one season to the next;
    ``rnmode="C"`` gives the seasons as a single treatment of mode ``C`` (or ``A``) runs them,
    with the generator seeded again each season. ``model`` is the crop model asked for, which
    counts when the experiment names none (see `cropsimpy.core.simulation.simulate`).

    Returns one result per season.

    Examples:
        Six seasons of the maize of Gainesville, Florida, 1982 to 1987, on the weather measured
        in those years (the weather files of DSSAT's data repository, ``UFGA8201.WTH`` to
        ``UFGA8701.WTH``). Change `TREATMENT` (1 to 6) to compare the irrigation and the
        nitrogen.

        ```python
        from cropsimpy.core.session import simulate_seasons
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        TREATMENT = 1  # rainfed, low nitrogen
        YEARS = 6

        experiment = Experiment.from_filex("UFGA8201.MZX")
        experiment.simulation_control(1).general.nyers = YEARS
        cultivar = Cultivar.from_cul("MZCER048.CUL", "IB0035")
        results = simulate_seasons(
            experiment,
            TREATMENT,
            weather=Weather.from_wth(*(f"UFGA{year}01.WTH" for year in range(82, 82 + YEARS))),
            soil=Soil.from_sol("MZ.SOL", "IBMZ910014"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("MZCER048.ECO", cultivar.eco),
            species=Species.from_spe("MZCER048.SPE"),
        )
        print("Year  Maturity  Yield kg/ha  Rain mm")
        for result in results:
            summary = result.summary
            year = summary["SDAT"] // 1000
            print(f"{year}  {summary['MDAT']:8d}  {summary['HWAM']:11.0f}  {summary['PRCM']:7.0f}")
        ```
    """
    session = Session(rnmode, outputs)
    return session.run(
        experiment,
        treatment,
        weather=weather,
        climate=climate,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
        co2=co2,
        observed=observed,
        observed_daily=observed_daily,
        model=model,
    )


def simulate_forecast(
    experiment: Experiment,
    treatment: int,
    *,
    weather: Weather,
    climate: Climate | None = None,
    generated: Weather | None = None,
    soil: Soil,
    cultivar: Cultivar,
    ecotype: Ecotype | None = None,
    species: Species,
    co2: Co2Table | None = None,
    outputs: Collection[str] | None = None,
    observed: Sequence[Mapping[str, Any]] | None = None,
    observed_daily: Sequence[Mapping[str, Any]] | None = None,
    model: str | None = None,
) -> list[SimulationResult]:
    """Forecast the yield of a treatment over an ensemble of past weather (run mode ``Y``).

    DSSAT-CSM's yield forecast simulates the season of the treatment once for each year of an
    ensemble: the ``NYERS`` years before the year of the start of the simulation (its
    simulation controls), from the oldest. Every member of the ensemble has the weather observed
    in the forecast year up to the day before the forecast date, ``FODAT`` of the line
    ``SIMDATES`` of the simulation controls
    (`cropsimpy.management.experiment.SimulationDates`), and from the forecast date on the
    weather of the same days of the year in its year of the ensemble. The dates of
    the simulation, its planting and its operations are those of the forecast year in every
    member; only the weather changes. A forecast date that is missing is the day after the last
    record of the weather: if that is before the start of the simulation, the whole season is
    forecast (a pre-season forecast). A forecast date before the start stops DSSAT-CSM:
    ``ValueError``.

    The weather of the ensemble comes from the method ``WTHER`` of the simulation controls:

    - ``M``: from ``weather``, which holds the observed weather of the forecast year and the
      weather of the years of the ensemble (a weather file of many years, or the files of the
      years read together, `Weather.from_wth`);
    - ``G``: from ``generated``, the weather generated beforehand (``.WTG``) of the years of the
      ensemble; ``weather`` holds the observed weather;
    - ``W``, ``S``: from the weather generator, with ``climate`` (a `Climate`, from a ``.CLI``
      file); ``weather`` holds the observed weather. The generator is seeded in the first member
      and goes on from member to member; it gives no weather before the forecast date.

    A day of the ensemble that the weather lacks keeps the weather of the day before, as DSSAT
    does in this mode (see `cropsimpy.weather.forecast`).

    Returns one result per member of the ensemble, in the order of its years. A result's
    ``run`` is the number of the run (one per member), ``repno`` the member, from 1 (the
    ``P#`` of ``Summary.OUT``), and its weather year is `cropsimpy.weather.weathr.Weathr.wyear`
    (``WYEAR``). To forecast several treatments in one session, as DSSAT runs a batch file,
    call `Session.run` of a `Session` with ``rnmode="Y"`` for each.

    Examples:
        The forecast of the wheat of 2020 near Petropavl, Kazakhstan, from July 1 (treatment 2
        of DSSAT's example ``CAPE2002.FCX``, here with the CERES organic matter), over the
        weather of 1984 to 2019. ``CAPE8437.WTH`` and ``KZ.SOL`` are in the ``Weather`` and
        ``Soil`` folders of DSSAT's data.

        ```python
        from cropsimpy.core.session import simulate_forecast
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        experiment = Experiment.from_filex("CAPE2002.FCX")
        experiment.simulation_control(2).methods.mesom = "G"
        cultivar = Cultivar.from_cul("WHCER048.CUL", "KZ0001")
        members = simulate_forecast(
            experiment,
            2,
            weather=Weather.from_wth("CAPE8437.WTH"),
            soil=Soil.from_sol("KZ.SOL", "KZ01826030"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
        )
        yields = sorted(member.summary["HWAM"] for member in members)
        print(f"{len(yields)} members: yield from {yields[0]:.0f} to {yields[-1]:.0f} kg/ha,")
        print(f"median {yields[len(yields) // 2]:.0f} kg/ha")
        ```
    """
    session = Session("Y", outputs)
    return session.run(
        experiment,
        treatment,
        weather=weather,
        climate=climate,
        generated=generated,
        soil=soil,
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
        co2=co2,
        observed=observed,
        observed_daily=observed_daily,
        model=model,
    )


def simulate_sequence(
    experiment: Experiment,
    treatment: int = 1,
    *,
    weather: Weather | None = None,
    climate: Climate | None = None,
    soil: Soil,
    genotypes: Genotypes,
    co2: Co2Table | None = None,
    outputs: Collection[str] | None = None,
    replications: int | None = None,
    rnmode: str = "Q",
    model: str | None = None,
) -> list[SimulationResult]:
    """Simulate a crop rotation: the components of a treatment, one after the other.

    The components of the rotation are the lines of the treatment in the experiment file, in
    their order (``R`` is their rotation number); a fallow is a component whose crop is ``FA``.
    Each run starts the day after the run before ended, with the soil it left: water,
    nitrogen, organic matter, the residues of the crop harvested, mulch, soil temperature and
    the soil properties. The dates of the operations of each component move to the first year
    that puts its planting (or its harvest, for a fallow) on or after the start of its run. The
    rotation repeats until the years of the simulation controls of the first component
    (``NYERS``) are over, and the whole sequence is replicated ``NREPS`` times (the weather
    generator goes on from one replication to the next; measured weather repeats).

    The field, the soil and the weather are those of the first component; ``genotypes`` gives
    the cultivar, the ecotype and the species of each crop: a mapping by crop code (``"MZ"``),
    or a function of the cultivar entry (see `simulate_treatments`). ``replications`` overrides
    ``NREPS``. ``model`` is the crop model asked for, which counts for the components whose
    simulation controls name none that simulates their crop.

    In the farm model (``rnmode="F"``) DSSAT-CSM runs each line of the batch file once, with the
    soil that the run before left, and does not look for the rotation number in the experiment:
    every run is that of the first line of the treatment. There is then one run per component.

    Returns one result per run. If a run stops the session (DSSAT-CSM would stop there too),
    the exception carries the results of the runs before it in its attribute ``results``.
    """
    session = Session(rnmode, outputs)
    entries = [entry for entry in experiment.treatments if entry.n == treatment]
    if not entries:
        raise KeyError(treatment)
    first = entries[0]
    field_ = experiment.field(first.fl)
    soil_object = _pick(soil, field_.id_soil if field_ else None)
    weather_object = _pick(weather, field_.wsta if field_ else None)
    results: list[SimulationResult] = []
    farm = session.control.rnmode == "F"
    lines = 0  # Lines of the batch file that the farm model has read
    while True:
        k = 0
        while True:
            entry = entries[k % len(entries)]
            rotation = entry.r
            if farm:
                rotation = entries[lines].r
                entry = first
                lines += 1
            try:
                cultivar, ecotype, species = _genotype(
                    genotypes, experiment.cultivar(entry.cu), run_model(experiment, entry, model)
                )
                runs = session.run(
                    experiment,
                    entry.n,
                    rotation,
                    weather=weather_object,
                    climate=climate,
                    soil=soil_object,
                    cultivar=cultivar,
                    ecotype=ecotype,
                    species=species,
                    co2=co2,
                    model=model,
                )
            except Exception as error:
                error.results = results  # type: ignore[attr-defined]
                raise
            results.extend(runs)
            k = k + 1
            if session.sequence_done or lines == len(entries):
                break
        if replications is not None:
            session.nreps = replications
        if lines == len(entries) or not session.next_replication():
            break
    return results


def simulate_treatments(
    experiment: Experiment,
    treatments: Iterable[int] | None = None,
    *,
    weather: Weather | Mapping[str, Weather] | None = None,
    climate: Climate | Mapping[str, Climate] | None = None,
    soil: Soil | Mapping[str, Soil],
    genotypes: Genotypes,
    co2: Co2Table | None = None,
    outputs: Collection[str] | None = None,
    observed: Sequence[Mapping[str, Any]] | None = None,
    observed_daily: Sequence[Mapping[str, Any]] | None = None,
    rnmode: str = "A",
    generated: Weather | Mapping[str, Weather] | None = None,
    model: str | None = None,
) -> list[SimulationResult]:
    """Simulate several treatments in one session, as DSSAT-CSM runs an experiment file.

    The treatments run one after the other (all of them by default, in their order), each over
    the seasons of its simulation controls. A run is not quite independent of the runs before
    it: DSSAT's modules keep a few values from one run to the next, and so does a session (for
    example the soil temperature that the first day of nitrification looks at, and the buffer
    of the methane model). ``soil``, ``weather`` and ``climate`` are one object or a mapping by
    the soil id and the weather station of each treatment's field; ``genotypes`` gives the
    cultivar, the ecotype and the species of each crop (a mapping by crop code, or a function of
    the cultivar entry). ``model`` is the crop model asked for, as on DSSAT-CSM's command line:
    it counts for the treatments whose simulation controls name none that simulates their crop.
    A crop with several models has a cultivar file for each: give the genotype of a model under
    the key ``(crop, model)``, for example ``("WH", "WHAPS")``, beside that of the crop
    (``"WH"``), or a function of the cultivar entry and the model of the run. With
    ``rnmode="Y"`` each treatment is a yield forecast over its ensemble (see
    `simulate_forecast`), and ``generated`` the weather generated beforehand of the years of
    the ensemble (``WTHER = G``), one object or a mapping by station.

    Returns one result per run (per season of a seasonal treatment, per member of a forecast).
    If a run stops the session, the exception carries the results of the runs before it in its
    attribute ``results``.

    Examples:
        The six treatments of the wheat of Kansas, 1981-82, as DSSAT runs the experiment.
        Each crop after the first starts with the cold hardening that the crop before it left,
        which shows in its killing temperature (``TKILL``) on its first days.

        ```pyrun
        from cropsimpy.core.session import simulate_treatments
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        wheat = (cultivar, Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
                 Species.from_spe("WHCER048.SPE"))
        results = simulate_treatments(
            Experiment.from_filex("KSAS8101.WHX"),
            weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
            soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
            genotypes={"WH": wheat},
        )
        print("Run  Treatment  Yield kg/ha  TKILL on the planting day")
        for result in results:
            first = result.daily[0]["TKILL"]
            print(f"{result.run:3d}  {result.trtnum:9d}  {result.summary['HWAM']:11.0f}  {first:8.1f}")
        ```
    """
    session = Session(rnmode, outputs)
    if treatments is None:
        treatments = [entry.n for entry in experiment.treatments]
    results: list[SimulationResult] = []
    for number in treatments:
        entry = experiment.treatment(number)
        field_ = experiment.field(entry.fl)
        try:
            cultivar, ecotype, species = _genotype(
                genotypes, experiment.cultivar(entry.cu), run_model(experiment, entry, model)
            )
            runs = session.run(
                experiment,
                number,
                weather=_pick(weather, field_.wsta if field_ else None),
                climate=_pick(climate, field_.wsta if field_ else None),
                soil=_pick(soil, field_.id_soil if field_ else None),
                cultivar=cultivar,
                ecotype=ecotype,
                species=species,
                co2=co2,
                observed=observed,
                observed_daily=observed_daily,
                generated=_pick(generated, field_.wsta if field_ else None),
                model=model,
            )
        except Exception as error:
            error.results = results  # type: ignore[attr-defined]
            raise
        results.extend(runs)
    return results


__all__ = [
    "Genotype",
    "Genotypes",
    "Session",
    "run_model",
    "simulate_forecast",
    "simulate_seasons",
    "simulate_sequence",
    "simulate_treatments",
]
