"""The crop of the simulation: which crop model runs and what it exchanges (``PLANT``).

DSSAT-CSM has many crop models, each with its own interface. ``PLANT`` calls the one that the
run asks for and hands its results to the soil, the soil-plant-atmosphere and the management
modules in a common form: leaf area index, root length density, extinction coefficients,
uptake of nitrogen, senesced matter, residues left at harvest and the date of maturity.

The model selected for each crop follows DSSAT-CSM.

| Model   | Crops         | Fortran interface                                    |
| ------- | ------------- | ---------------------------------------------------- |
| `CSCER` | wheat, barley | ``CSCERES_Interface`` and ``CSCER``                    |
| `WHAPS` | wheat         | ``WH_APSIM``                                          |
| `MZCER` | maize         | ``MZ_CERES``                                           |
| `MZIXM` | maize         | ``MZ_CERES`` with the IXIM routines                    |
| `SWCER` | sweet corn    | ``MZ_CERES`` with ``SW_GROSUB``                        |
| `RICER` | rice          | ``RICE``                                               |
| `SGCER` | sorghum       | ``SG_CERES``                                           |
| `PTSUB` | potato        | ``PT_SUBSTOR``                                         |
| `CRGRO` | 25 crops        | ``CROPGRO``                                           |

They differ in more than their equations. CSCER computes its rates in the ``RATE`` phase and
integrates them in ``INTEGR``; it decides the harvest itself and gives its senesced matter and
its harvest residues as carbon. CERES-Maize computes everything in ``INTEGR``; its season
ends when the management module says so, from the maturity date it reports; only its roots
senesce into the soil during the season, and in a single season it leaves no harvest residues
to the soil. CROPGRO computes daily canopy photosynthesis or uses hourly leaf fluxes from SPAM. It returns
the canopy, roots and senesced matter after integration. NWheat supplies its own uptake profile to SPAM on the next day. The other models leave water uptake to SPAM
and give it their extinction coefficients and canopy height. ``PLANT`` passes the height on in
the units of each model, centimetres for CSCER and metres for the other models.

`crop_model` chooses the model of a run as DSSAT-CSM's input module does: the model that the
experiment names, then the one that the caller asks for, then the default model of the crop.
DSSAT-CSM's whole table of models and crops, and the part of it that is ported, are in
`cropsimpy.crops.codes`.

Fortran source: ``Plant/plant.for`` (``PLANT``, ``READ_ASCE_KT``),
``Plant/CERES-Wheat_Barley/CSCERES_Interface.for``, ``Plant/CERES-Maize/MZ_CERES.for``,
``Plant/CERES-Rice/RICE.for``, ``Plant/CERES-Sorghum/SG_CERES.for``,
``Plant/NWHEAT/WH_APSIM.for``, ``Plant/CROPGRO/CROPGRO.for``, and for the choice of the model ``InputModule/IPSIM.for``
and ``InputModule/PATH.for`` (``MODEL_NAME``, ``ValidModel``).
"""

from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path

from cropsimpy.core.control import Control
from cropsimpy.core.dates import to_yrdoy, weather_century, y4k_doy
from cropsimpy.core.fortran import NL, as_written, one_based, single
from cropsimpy.core.messages import HeldMessages, collect, warning
from cropsimpy.crops import cscer, cscrp, mzcer
from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.ceres.lignin import SenLig
from cropsimpy.crops.ceres.output import OpGrow
from cropsimpy.crops.codes import DSSAT_DEFAULT_MODELS, DSSAT_MODEL_CROPS, PORTED_MODEL_CROPS
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.plantp import OpPlantP, RootSoilVol
from cropsimpy.crops.summary import Summary
from cropsimpy.crops.whaps.model import Whaps
from cropsimpy.management.experiment import (
    AutomaticHarvest,
    AutomaticPlanting,
    Fertilizer,
    HarvestEvent,
    InitialConditions,
    Planting,
    SimulationManagement,
)
from cropsimpy.management.harvest import harvest_percentages
from cropsimpy.management.planting import check_planting
from cropsimpy.soil.floodn import FloodN
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.weather.weathr import WeatherVars


def _model_argument(name: str | None) -> str:
    """Return a model name as ``MODEL_NAME`` takes it: in capitals, with its version.

    A name without three digits after its five letters gets the version of the program
    (``MZCER`` and ``mzcer`` are ``MZCER048``). A blank name is the empty string.
    """
    name = (name or "")[:8].rstrip().upper()
    if not name:
        return ""
    version = name[5:8]
    if len(version) != 3 or not version.isdigit():
        version = "048"
    return f"{name[:5]:5s}{version}"


def crop_model(
    crop_code: str, smodel: str | None = None, model: str | None = None, *, warn: bool = False
) -> str:
    """Return the crop model (its five-letter code) that simulates a crop in a run.

    ``smodel`` is the model that the simulation controls of the experiment name (``SMODEL``),
    and ``model`` the one that the caller asks for, which is the model on DSSAT-CSM's command
    line (``dscsm048 MZIXM048 A UFGA8201.MZX``). As ``IPSIM``, the model of the experiment
    comes first; the caller's counts when the experiment names none or one that does not
    simulate the crop; and the crop's default of ``DSSATPRO`` when neither is valid
    (`cropsimpy.crops.codes.DSSAT_DEFAULT_MODELS`).

    A model that does not simulate the crop (``SMODEL = MZCER`` for sorghum, by
    `cropsimpy.crops.codes.DSSAT_MODEL_CROPS`) does not stop DSSAT-CSM: it writes the warning
    ``MODELN`` and goes on to the next choice. With ``warn`` the warnings go to the messages
    of the run, as DSSAT writes them (``MODEL_NAME``), one for each name that it discards.

    A valid choice that cropsimpy has not ported yet is ``NotImplementedError``: a run never
    takes another model than the one DSSAT-CSM would run
    (`cropsimpy.crops.codes.PORTED_MODEL_CROPS`).

    Examples:
        >>> crop_model("MZ")
        'MZCER'
        >>> crop_model("WH", "MZCER048")  # MODELN: wheat is not a crop of CERES-Maize
        'CSCER'
        >>> crop_model("SB", None, "CRGRO048")
        'CRGRO'
        >>> crop_model("FA", "MZCER048")  # MODELN: a fallow goes with CROPGRO
        'CRGRO'
    """
    # A fallow goes with the CROPGRO model, which does nothing for it: SIMULATION.CDE gives it
    # no other, and IPSIM puts CRGRO in the place of the model of the command line.
    fallow = crop_code == "FA"
    chosen = None
    for name in (_model_argument(smodel), "CRGRO048" if fallow else _model_argument(model)):
        if not name:
            continue  # MODEL_NAME: no model given, no warning
        valid = name[:5] == "CRGRO" if fallow else crop_code in DSSAT_MODEL_CROPS.get(name[:5], ())
        if valid:  # ValidModel
            if name[5:] != "048":
                raise NotImplementedError(
                    f"Model {name} requires version {name[5:]} genotype files. "
                    "This implementation supports DSSAT 048 only."
                )
            chosen = name[:5]
            break
        if warn:
            warning(
                "MODELN",
                [
                    "Invalid model specified.",
                    f"Crop: {crop_code[:2]:2s}; Model: {name:8s}",
                    "Use default model from DSSATPRO.",
                ],
            )
    if fallow:
        return "CRGRO"
    if chosen is None:
        chosen = DSSAT_DEFAULT_MODELS.get(crop_code)
        if chosen is None:
            # DSSAT-CSM stops: "Code not found in DSSATPRO file."
            raise NotImplementedError(f"crop {crop_code!r} is not a crop of DSSAT-CSM")
    if crop_code not in PORTED_MODEL_CROPS.get(chosen, ()):
        if chosen in PORTED_MODEL_CROPS:
            raise NotImplementedError(
                f"crop {crop_code!r} is not ported yet to the crop model {chosen}"
            )
        raise NotImplementedError(f"crop model {chosen!r} is not ported yet (crop {crop_code!r})")
    return chosen


@dataclass
class PlantSetup:
    """What a crop model needs to know about the run."""

    model: str  # Five-letter model code
    crop_code: str  # Two-letter crop code, or FA for a fallow
    cultivar: Cultivar | None  # A fallow has no genotype
    ecotype: Ecotype | None
    species: Species | None
    planting: Planting | None  # A fallow needs no planting level
    management: SimulationManagement
    harvests: list[tuple[int, HarvestEvent]]  # Those that IPHAR keeps, with their dates
    fertilizer: Fertilizer | None
    soilprop: SoilProp
    yrsim: int  # First day of the simulation
    yrplt: int  # Planting date
    iswwat: str  # Water balance simulated
    iswnit: str  # Nitrogen balance simulated
    iswpho: str = "N"  # Phosphorus simulated
    iswpot: str = "N"  # Potassium simulated
    iswdis: str = "N"  # Pests and diseases simulated
    harvfrac: tuple[float, float] = (1.0, 0.0)  # Fractions of product and by-product harvested
    automatic_planting: AutomaticPlanting | None = None  # Window and limits, with PLANT = A or F
    automatic_harvest: AutomaticHarvest | None = None  # Window of the automatic harvest
    meevp: str = "R"  # Method of evapotranspiration (simulation option EVAPO)
    mesom: str = "G"  # Method of the soil organic matter (P is CENTURY)
    runinit: bool = True  # The run starts here: not so in a later season of a seasonal run
    # The first date of the weather file when its dates have seven digits (FirstWeatherDate)
    first_weather_date: int = -99
    mepho: str = "C"  # Canopy or leaf-level photosynthesis
    isimi: str = "S"  # Start of the simulation
    iswsym: str = "N"  # Symbiotic nitrogen fixation
    initial: InitialConditions | None = None
    latitude: float = 0.0
    path_t: Path | None = None  # FileT pest observations
    treatment_number: int = 1
    # The pest codes that the session has from the pest file read before (PID of IPPARM)
    pest_pid: list[str] | None = None
    frop: int = 1  # CROPGRO output interval and averaging period for stress factors
    idetl: str = "Y"  # Switch of the detailed outputs (FreshWt.OUT of CROPGRO)
    # The growth output is on (GROUT = Y, VBOSE other than 0): RICER starts its variables
    growth_report: bool = True
    # The switch itself (IDETG: GROUT, or N with VBOSE = 0), which CSCRP asks for more than its
    # reports and without which MZ_OPGROW and WH_OPGROW do not count the days
    idetg: str = "Y"
    # The growth and the nitrogen outputs are both on: NWheat computes its PlantN.OUT line
    nitrogen_report: bool = True
    # The run, which the outputs of CSCER name
    excode: str = ""  # Experiment code and crop, e.g. "KSAS8101WH"
    ename: str = ""  # Experiment description
    trtno: int = 1  # Treatment number
    rotation: int = 1  # Rotation number of the treatment (its R column)
    tname: str = ""  # Treatment name
    sname: str = ""  # Title of the simulation controls
    ingeno: str = ""  # Cultivar identifier
    cname: str = ""  # Cultivar name
    # The volume of soil in contact with roots, which the plant and the soil P models share
    # (cropsimpy.crops.plantp.RootSoilVol); a new one if not given
    rootsoilvol: RootSoilVol | None = None
    # The outputs of the plant P model (cropsimpy.crops.plantp.OpPlantP), if asked for
    plantp_outputs: OpPlantP | None = None
    runinit_yrdoy: int | None = None  # CSCER reads YEARDOY at RUNINIT
    # CSCER keeps the crop of the run before, never planted (CFLINIT = Y): CER_Init returns
    # before it reads the inputs of this one, so that it gives no warning about them
    cscer_kept: bool = False
    # The run, for the dates of the pest observations of FileT (IPPROG)
    multi: int = 1  # Season of a seasonal run, from 1 (MULTI)
    rnmode: str = "B"  # Run mode (RNMODE)
    yrdif: int = 0  # Years between the experiment and a run of a sequence (YRDIF)
    experiment_dir: Path | None = None  # Run directory for local pest coefficients (IPEXP)
    # What SenLig_Ceres keeps between the runs of a session (the CERES models); a new one if
    # not given
    senlig: SenLig | None = None
    # What MZ_OPGROW keeps between the runs of a session (CERES-Maize and IXIM); a new one if
    # not given
    opgrow: OpGrow | None = None


@dataclass
class PlantDay:
    """What the other modules tell the crop on a given day.

    Per-layer values are lists that keep the Fortran indices: index 0 is not used.
    """

    yrdoy: int
    das: int  # Days from the day before the start of the simulation
    weather: WeatherVars
    snow: float  # Snow on the ground, mm
    sw: list[float]  # Soil water, cm3/cm3
    st: list[float]  # Soil temperature, deg C
    no3: list[float]  # Nitrate, mg N per kg soil
    nh4: list[float]  # Ammonium, mg N per kg soil
    eo: float  # Potential evapotranspiration, mm/d
    eop: float  # Potential plant transpiration, mm/d
    ep: float  # Plant transpiration, mm/d
    et: float  # Evapotranspiration, mm/d
    evap: float  # Evaporation from the soil and the mulch, mm/d
    trwup: float  # Potential root water uptake, cm/d
    yrend: int = -99  # Last day of the season, once the management module knows it
    spi_avail: list[float] | None = None  # Soil P available for uptake, kg/ha
    ski_avail: list[float] | None = None  # Soil K available for uptake, kg/ha
    pg: float = 0.0  # Gross photosynthesis from ETPHOT
    agefac: float = 1.0  # Reduction of leaf photosynthesis with age
    pcinpd: float = 0.0  # Percentage of PAR intercepted
    tgro: list[float] = field(default_factory=lambda: [0.0] * 25)  # Hourly growth temperatures
    tgroav: float = 0.0  # Mean growth temperature, deg C
    # Depth of the water table that WaterTable keeps, cm: GET('WATER','WTDEP'). It is 1000 cm
    # without a managed water table, whatever saturates at the bottom of the profile.
    wtdep: float = 1000.0
    es: float = 0.0  # Evaporation directly from the soil (mm/d)
    harvf: int = 0  # A reported harvest date was reached (AUTHAR, MHARVEST % HARVF)
    flood: float = 0.0  # Depth of standing water, mm
    bunded: bool = False
    floodn: FloodN | None = None  # Shared with FLOOD_CHEM for rice uptake


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


def read_asce_kt(species: Species, meevp: str, crop: str = "") -> tuple[float, float]:
    """Return the crop coefficient parameters of the ASCE evapotranspiration methods.

    They are the shape coefficient and the maximum of the basal crop coefficient, for the
    short reference crop (``meevp`` S) or the tall one (T), from the evapotranspiration
    section of the species file. With any other method nothing is read: zeros are returned.
    As DSSAT-CSM, it refuses a species file without the section and values out of range. A
    fallow (``crop`` FA) has no species file: it gets the lowest values of the ranges.
    """
    if meevp not in ("S", "T"):
        return 0.0, 0.0
    if crop == "FA":
        return 0.30, 0.25
    codes = ("SSKC", "SKCBMAX") if meevp == "S" else ("TSKC", "TKCBMAX")
    coefficients = species.coefficients
    if any(not coefficients.get(code) for code in ("SSKC", "SKCBMAX", "TSKC", "TKCBMAX")):
        raise ValueError(
            f"EVAPO = {meevp} (ASCE evapotranspiration): the species file lacks the section "
            "!*EVAPOTRANSPIRATION or the crop coefficients SSKC, SKCBMAX, TSKC and TKCBMAX in it"
        )
    skc = coefficients[codes[0]][0]
    kcbmax = coefficients[codes[1]][0]
    if skc < 0.30 or skc > 1.0:
        raise ValueError(f"{codes[0]} = {skc} for the ASCE evapotranspiration is out of range")
    if kcbmax < 0.25 or kcbmax > 1.5:
        raise ValueError(f"{codes[1]} = {kcbmax} for the ASCE evapotranspiration is out of range")
    return skc, kcbmax


class Plant:
    """The crop: one method per phase. Its attributes are what ``PLANT`` returns."""

    control: Control | None = None

    def __init__(self, setup: PlantSetup) -> None:
        """Create the crop model of the run (the ``RUNINIT`` and ``SEASINIT`` phases)."""
        self.model = setup.model
        self.soilprop = soilprop = setup.soilprop
        self.iswwat = setup.iswwat
        self.iswnit = setup.iswnit
        self.yrplt = setup.yrplt
        planting = setup.planting
        management = setup.management

        # What the crop gives to the other modules, with the defaults of PLANT.
        self.ksevap = -99.0  # Extinction coefficient for the evaporation from the soil
        self.ktrans = 1.0  # Extinction coefficient for the transpiration
        self.pormin = 0.02  # Pore space that the roots need to work at their best
        self.rwumx = 0.03  # Maximum water uptake per unit root length, cm3/cm d
        self.xhlai = 0.0  # Leaf area index
        self.xlai = 0.0
        self.canht = 0.0  # Canopy height, in the unit of the crop model
        # Evapotranspiration of the crop over that of the reference at a leaf area index of
        # 6: neither model gives it, so it stays at the default of PLANT.
        self.eoratio = 1.0
        # The dynamic Penman-Monteith method needs the canopy height, which PLANT takes as
        # not computed by these crop models: it sets a default when the crop gets leaves. It
        # does so once for a run (``RUNINIT``): see `carry_canopy_height`.
        self.fixcanht = setup.runinit and setup.meevp == "D" and setup.crop_code in "RIWHMLMZSGPTBA"
        if self.fixcanht:
            warning(
                "PLANTS",
                [
                    "You are using the Penman-Monteith potential evapo-",
                    "transpiration method, which requires canopy height.",
                    f"The {setup.crop_code[:2]:2s} crop routine does not calculate this ",
                    "value.  A default value will be used.",
                ],
            )
        if (
            setup.model == "CSCRP"
            and setup.mesom == "P"
            and setup.runinit
            and setup.crop_code != "FA"
        ):
            # CSCRP_Interface:119-125, each time a run starts
            warning(
                "WHCER ",
                [
                    "You have selected the Century soil nutrient model. ",
                    "The CSCER (wheat/barley) routines have not been ",
                    "calibrated for use with this model.",
                ],
            )
        # Crop coefficient parameters of the ASCE methods, for SPAM (PET).
        self.skc, self.kcbmax = read_asce_kt(setup.species, setup.meevp, setup.crop_code)
        self.rlv: list[float] = [0.0] * (NL + 1)  # Root length density by layer, cm/cm3
        self.uh2o: list[float] = [0.0] * (NL + 1)  # Water uptake: left to SPAM by both models
        # Matter shed by the crop, and its nitrogen: on the surface (index 0) and in each
        # layer, kg/ha
        self.senesce: list[float] = [0.0] * (NL + 1)
        self.senesce_n: list[float] = [0.0] * (NL + 1)
        self.senesce_lig: list[float] = [0.0] * (NL + 1)  # Its lignin, kg/ha
        # Residues that the crop leaves at harvest, their nitrogen and their lignin, kg/ha
        self.harvres: list[float] = [0.0] * (NL + 1)
        self.harvres_n: list[float] = [0.0] * (NL + 1)
        self.harvres_lig: list[float] = [0.0] * (NL + 1)
        # Nitrogen taken up by the crop from each layer, kg/ha/d
        self.unh4: list[float] = [0.0] * (NL + 1)
        self.uno3: list[float] = [0.0] * (NL + 1)
        # Phosphorus and potassium taken up from each layer, kg/ha/d (PUptake, KUptake)
        self.puptake: list[float] = [0.0] * (NL + 1)
        self.kuptake: list[float] = [0.0] * (NL + 1)
        self.senesce_p: list[float] = [0.0] * (NL + 1)  # P of the matter shed, kg/ha
        self.harvres_p: list[float] = [0.0] * (NL + 1)  # P of the harvest residues, kg/ha
        # The fraction of each layer in contact with roots (FracRts), which the plant and the
        # soil P models share
        self.rootsoilvol = setup.rootsoilvol if setup.rootsoilvol is not None else RootSoilVol()
        self.fracrts = self.rootsoilvol.fracrts
        for layer in range(NL + 1):
            self.fracrts[layer] = 0.0  # PLANT, SEASINIT
        self.mdate = -99  # Maturity date
        self.cropstatus = -99  # How the crop ended, when the crop model says so
        self.harvested = False  # True when the crop model itself has ended the season
        # By-product harvested as the crop model sends it to OPSUM (None: it sends nothing)
        self.bwah_sent: float | None = None
        self.yrsim = setup.yrsim
        # What the crop model compares with the measurements at the end of the season: the
        # rows of the FileA ("observed"), the treatment ("trtnum"), the planting option
        # ("iplti") and the error code of the run ("errcode"); and the comparison it makes
        # (an Evaluation of cropsimpy.crops.mzcer.opharv), for OVERVIEW.OUT and Evaluate.OUT.
        self.evaluate_inputs: dict = {}
        self.evaluation = None
        # The end of the season reads the FileA (IDETO, IDETS and the run mode decide)
        self.compares_measured = True

        self.cscer: cscer.Cscer | cscrp.Cscrp | None = None
        self._ceres = None
        self.crgro = None
        self.whaps = None
        self.fallow = setup.crop_code == "FA"  # No crop: the crop model is never called
        if planting is not None:
            check_planting(planting, setup.crop_code)
        if self.fallow:
            return
        if planting is None or setup.cultivar is None:
            raise ValueError("a crop needs a planting level and a cultivar")
        # OPTEMPY2K has a format of its own for more than 9999 kg/ha of planting material, which
        # does not match what it writes with it: DSSAT-CSM stops, whatever the crop
        if (planting.plwt or 0.0) > 9999.0 >= (planting.ppop or 0.0):
            raise ValueError("the planting material must be at most 9999 kg/ha")
        if self.model in ("CSCER", "CSCRP"):
            fertilizer = setup.fertilizer
            automatic = setup.automatic_planting
            window = setup.automatic_harvest

            def limit(name: str) -> float:
                given = getattr(automatic, name) if automatic is not None else None
                return as_written(-99.0 if given is None else given, 0)

            # CRP_SeasInit reads the dates of the automatic management in FileX itself, all of
            # them and only for an automatic planting, and gives them the century of the
            # weather file. CER_Init has them from the input module, which reads them as dates
            # of the weather file only for an automatic planting or harvest (IPSIM).
            automatic_planting = (management.plant or "").upper() in ("A", "F")
            automatic_harvest = (management.harvs or "").upper() in ("A", "F")
            own_reading = self.model == "CSCRP" and automatic_planting
            read_as_dates = {
                "planting": automatic_planting,
                "harvest": automatic_planting if self.model == "CSCRP" else automatic_harvest,
            }

            # HFRST, a number of days that CRP_SeasInit reads as a date, also of five digits
            hfrst = -99 if window is None or window.hfrst is None else window.hfrst
            if own_reading and hfrst > 0:
                hfrst = y4k_doy(hfrst, setup.first_weather_date)

            def yrdoy(day: date | None) -> int:
                # The input module and the model give the dates their century (Y4K_DOY)
                return weather_century(to_yrdoy(day), setup.first_weather_date) if day else -99

            def century(day: date | None, operation: str) -> int:
                if day and not read_as_dates[operation]:
                    return to_yrdoy(day)
                return yrdoy(day)

            # CER_Init reads the date and the percentages of the first harvest of the level, as
            # the input module writes them.
            hdate = -99
            hpc = hbpc = -99.0
            if setup.harvests:
                hdate = y4k_doy(setup.harvests[0][0], setup.first_weather_date)
                hpc, hbpc = harvest_percentages(setup.harvests[0][1])
            factory = cscer.Cscer
            extra = {}
            if self.model == "CSCRP":
                factory = cscrp.Cscrp
                extra = {
                    "ppoe": _or_missing(planting.ppoe),
                    "plme": planting.plme,
                    "plph": _or_missing(planting.plph),
                    "sprl": _or_missing(planting.sprl),
                    "photo": setup.mepho,
                    "albedo": soilprop.msalb,
                    "idetg": setup.idetg,
                    "frop": setup.frop,
                    "hdates": [date for date, _ in setup.harvests],
                }
            unread = collect(HeldMessages()) if setup.cscer_kept else nullcontext()
            with unread:
                self.cscer = factory(
                    cscer.Inputs(
                        crop=setup.crop_code,
                        cultivar=setup.cultivar,
                        ecotype=setup.ecotype,
                        species=setup.species,
                        yeardoy=setup.runinit_yrdoy or setup.yrsim,
                        ppop=_or_missing(planting.ppop),
                        pldp=planting.pldp,
                        # CER_Init and CRP_SeasInit read the original PDATE and HDATE together, in
                        # each season. They shift the harvest by the change in planting year,
                        # which can differ from the date advanced by AUTHAR, and keep the date as
                        # read for a crop with automatic planting after this one.
                        pdate=yrdoy(planting.pdate) if planting.pdate is not None else setup.yrplt,
                        plrs=_or_missing(planting.plrs),
                        plwt=_or_missing(planting.plwt),
                        page=_or_missing(planting.page),
                        iplti=management.plant,
                        ihari=management.harvs,
                        hdate=hdate,
                        hpc=hpc,
                        hbpc=hbpc,
                        harvfrac=setup.harvfrac,
                        # The window and the limits of the automatic planting and harvest
                        # CER_Init and CRP_SeasInit: with the century of Y4K_DOY
                        pfrst=century(automatic.pfrst if automatic else None, "planting"),
                        plast=century(automatic.plast if automatic else None, "planting"),
                        ph2ol=limit("ph2ol"),
                        ph2ou=limit("ph2ou"),
                        ph2od=limit("ph2od"),
                        pstmx=limit("pstmx"),
                        pstmn=limit("pstmn"),
                        hfrst=hfrst,
                        hlast=century(window.hlast if window else None, "harvest"),
                        iferi=management.ferti,
                        # The amounts reach the crop without decimals, as the input module writes
                        # them.
                        fertilizer=[
                            (yrdoy(application.fdate), as_written(_or_missing(application.famn), 0))
                            for application in (fertilizer.applications if fertilizer else [])
                            if application.fdate is not None
                        ],
                        iswwat=setup.iswwat,
                        iswnit=setup.iswnit,
                        slpf=soilprop.slpf,
                        excode=setup.excode,
                        ename=setup.ename,
                        tn=setup.trtno,
                        sn=setup.rotation,
                        tname=setup.tname,
                        runname=setup.sname,
                        varno=setup.ingeno,
                        vrname=setup.cname,
                        edate=yrdoy(planting.edate),
                    ),
                    self._cscer_layers(),
                    **extra,
                )
        elif self.model == "RICER":
            from cropsimpy.crops.ricer import Inputs as RiceInputs
            from cropsimpy.crops.ricer import Ricer

            self._ceres = Ricer(
                RiceInputs(
                    cultivar=setup.cultivar,
                    species=setup.species,
                    senlig=setup.senlig,
                    planting=planting,
                    yrsim=setup.yrsim,
                    yrplt=setup.yrplt,
                    iswwat=setup.iswwat,
                    iswnit=setup.iswnit,
                    iswdis=setup.iswdis,
                    slpf=soilprop.slpf,
                    harvfrac=setup.harvfrac,
                    growth_report=setup.growth_report,
                    iswpho=setup.iswpho,
                ),
                self._ceres_layers(),
                defer_seasinit=True,
            )
        elif self.model == "PTSUB":
            from cropsimpy.crops.ptsub import Inputs as PotatoInputs
            from cropsimpy.crops.ptsub import Ptsub

            self._ceres = Ptsub(
                PotatoInputs(
                    cultivar=setup.cultivar,
                    ecotype=setup.ecotype,
                    species=setup.species,
                    planting=planting,
                    yrsim=setup.yrsim,
                    yrplt=setup.yrplt,
                    iswwat=setup.iswwat,
                    iswnit=setup.iswnit,
                    slpf=soilprop.slpf,
                    iswpho=setup.iswpho,
                    senlig=setup.senlig,
                    harvfrac=setup.harvfrac,
                    growth_report=setup.growth_report,
                ),
                self._ceres_layers(),
            )
        elif self.model in ("MZCER", "MZIXM", "SWCER", "SGCER"):
            if self.model == "SGCER":
                from cropsimpy.crops.sgcer import Sgcer

                model_class = partial(Sgcer, defer_seasinit=True)
            else:
                model_class = mzcer.Mzcer
            self._ceres = model_class(
                Inputs(
                    crop=setup.crop_code,
                    cultivar=setup.cultivar,
                    ecotype=setup.ecotype,
                    species=setup.species,
                    yrsim=setup.yrsim,
                    yrplt=setup.yrplt,
                    ppop=_or_missing(planting.ppop),
                    ppoe=_or_missing(planting.ppoe),
                    plrs=_or_missing(planting.plrs),
                    pldp=_or_missing(planting.pldp),
                    plme=planting.plme or "",
                    plwt=_or_missing(planting.plwt),
                    plrd=_or_missing(planting.plrd),
                    iswwat=setup.iswwat,
                    iswnit=setup.iswnit,
                    iswpho=setup.iswpho,
                    iswpot=setup.iswpot,
                    iswdis=setup.iswdis,
                    slpf=soilprop.slpf,
                    harvfrac=setup.harvfrac,
                    rootsoilvol=self.rootsoilvol,
                    plantp_outputs=setup.plantp_outputs,
                    path_t=setup.path_t,
                    experiment_dir=setup.experiment_dir,
                    treatment_number=setup.treatment_number,
                    multi=setup.multi,
                    rnmode=setup.rnmode,
                    yrdif=setup.yrdif,
                    first_weather_date=setup.first_weather_date,
                    pest_pid=setup.pest_pid,
                    model=self.model,
                    senlig=setup.senlig,
                    # MZ_OPGROW returns at once without the growth outputs (GROUT = N, or
                    # VBOSE = 0): the count of the session does not see those days
                    opgrow=setup.opgrow if setup.idetg != "N" else None,
                ),
                self._ceres_layers(),
            )
        elif self.model == "WHAPS":
            self.whaps = Whaps(setup)
        elif self.model == "CRGRO":
            from cropsimpy.crops.crgro.model import Crgro

            self.crgro = Crgro(setup)
            if self.crgro.phosphorus is not None:
                self.rootsoilvol = self.crgro.phosphorus.rootsoilvol
                self.fracrts = self.rootsoilvol.fracrts
        else:
            raise NotImplementedError(f"crop model {self.model!r} is not ported yet")

    @property
    def ceres(self):
        """The CERES model of the run, or ``None`` if the crop runs on another model.

        The CERES models that DSSAT-CSM drives like CERES-Maize (``MZ_CERES``, ``SG_CERES``,
        ``ML_CERES``, ``RICE``) show the driver the same things: ``state``, ``pest``,
        ``opstress``, ``opview``, ``evaluation`` and the methods ``report``, ``overview_day``,
        ``output`` and ``summary``. NWheat shares the same reporting protocol.
        """
        return self._ceres or self.whaps

    def _cscer_layers(self) -> cscer.SoilLayers:
        """Return the properties of the soil layers that CSCER needs, as they are today."""
        soilprop = self.soilprop
        return cscer.SoilLayers(
            dlayr=soilprop.layers("dlayr"),
            depmax=soilprop.ds[soilprop.nlayr],
            ll=soilprop.layers("ll"),
            dul=soilprop.layers("dul"),
            sat=soilprop.layers("sat"),
            bd=soilprop.layers("bd"),
            shf=soilprop.layers("wr"),
        )

    @property
    def pplant(self):
        """The generic plant phosphorus model of the crop model (``P_Plant``), if it runs one.

        CERES-Maize, IXIM, CERES-Sweetcorn and CERES-Sorghum have it whether phosphorus is
        simulated or not (``P_Ceres`` initializes it every season), CROPGRO when it is
        simulated.
        """
        if self.crgro is not None:
            phosphorus = self.crgro.phosphorus
            return phosphorus.pp if phosphorus is not None else None
        if self.model in ("MZCER", "MZIXM", "SWCER", "SGCER") and self._ceres is not None:
            return self._ceres.state.pceres.pp
        return None

    @property
    def mzcer(self) -> mzcer.Mzcer | None:
        """The model of ``MZ_CERES``, when this is a season of maize or of sweet corn."""
        return self.ceres if self.model in ("MZCER", "MZIXM", "SWCER") else None

    def _ceres_layers(self) -> SoilLayers:
        """Return today's properties of the soil layers for CERES."""
        soilprop = self.soilprop
        return SoilLayers(
            dlayr=soilprop.layers("dlayr"),
            ds=soilprop.layers("ds"),
            ll=soilprop.layers("ll"),
            dul=soilprop.layers("dul"),
            sat=soilprop.layers("sat"),
            shf=soilprop.layers("wr"),
            kg2ppm=soilprop.layers("kg2ppm"),
        )

    def _ceres_environment(self, day: PlantDay) -> Environment:
        nlayr = self.soilprop.nlayr
        weather = day.weather
        # Only RICE receives the live FLOODN object. Its uptake is applied in
        # the next RATE phase of FLOOD_CHEM, separately from the soil uptake.
        if self.model == "RICER":
            from cropsimpy.crops.ricer import Environment as RiceEnvironment

            environment = RiceEnvironment
            extra = {
                "st": day.st[1 : nlayr + 1],
                "flood": day.flood,
                "bunded": day.bunded,
                "floodn": day.floodn,
            }
        elif self.model == "PTSUB":
            from cropsimpy.crops.ptsub import Environment as PotatoEnvironment

            environment = PotatoEnvironment
            extra = {"st": day.st[1 : nlayr + 1]}
        else:
            environment = Environment
            extra = {}
        return environment(
            **extra,
            yrdoy=day.yrdoy,
            das=day.das,
            srad=weather.srad,
            tmax=weather.tmax,
            tmin=weather.tmin,
            rain=weather.rain,
            co2=weather.co2,
            ozon7=weather.ozon7,
            hourly=weather if self.model == "MZIXM" else None,
            dayl=weather.dayl,
            twilen=weather.twilen,
            snow=day.snow,
            sw=day.sw[1 : nlayr + 1],
            no3=day.no3[1 : nlayr + 1],
            nh4=day.nh4[1 : nlayr + 1],
            eo=day.eo,
            eop=day.eop,
            ep=day.ep,
            et=day.et,
            evap=day.evap,
            trwup=day.trwup,
            yrend=day.yrend,
            spi_avail=day.spi_avail[1 : nlayr + 1] if day.spi_avail is not None else (),
            ski_avail=day.ski_avail[1 : nlayr + 1] if day.ski_avail is not None else (),
        )

    def set_yrplt(self, yrplt: int) -> None:
        """Tell the crop its planting date, as the management module knows it today.

        With automatic planting it is not a day of the simulation until the crop is planted.
        """
        self.yrplt = yrplt
        if self.ceres is not None:
            self.ceres.state.yrplt = yrplt
        if self.crgro is not None:
            self.crgro.state.yrplt = yrplt
            # RSTAGES and VSTAGES take YRPLT in every call: the planting stage, and the
            # transplanting, are those of the day on which the crop is planted
            self.crgro.phenology.stages.yrplt = yrplt

    def set_mdate(self, mdate: int) -> None:
        """Set the maturity date, as the planting module does when the crop is not planted.

        ``MDATE`` is a variable that the management module and the crop model share.
        """
        self.mdate = mdate
        if self.ceres is not None:
            self.ceres.state.mdate = mdate
        if self.crgro is not None:
            self.crgro.state.mdate = mdate

    @property
    def stgdoy(self) -> list[int]:
        """The dates of the growth stages of the crop, as its model numbers them."""
        if self.cscer is not None:
            return self.cscer.state.stgdoy
        if self.ceres is not None:
            return self.ceres.state.stgdoy
        if self.crgro is not None:
            return self.crgro.state.stgdoy
        return [9999999] * 21

    def carry_canopy_height(self, old: "Plant") -> None:
        """Keep the pending default of the canopy height (``FixCanht``) of the run before.

        PLANT keeps the flag (``SAVE``) and clears it only when it sets the height, on the
        first day with leaves: a crop that never had any leaves it to the next one, whatever
        its model and its method of evapotranspiration. The later seasons of a seasonal run
        have no ``RUNINIT`` that sets it again: only the first crop gets the default height.
        """
        self.fixcanht = self.fixcanht or old.fixcanht

    def seasinit(self) -> None:
        """Give the other modules what they need before the first day (``SEASINIT``)."""
        self.canht = 0.0
        if self.whaps is not None:
            self.ktrans = self.ksevap = self.whaps.kep
            self.pormin = self.whaps.pormin
            self.rwumx = self.whaps.rwumx
        elif self.cscer is not None:
            if isinstance(self.cscer, cscrp.Cscrp):
                self.cscer.start_season()
            # The extinction coefficient of the crop partitions the potential
            # evapotranspiration.
            state = self.cscer.state
            self.ktrans = state.kep
            self.ksevap = state.kep
            self.pormin = state.rwupm
            self.rwumx = state.rwumx
            self.xlai = state.lai
            self.xhlai = self.xlai
        elif self._ceres is not None:
            # SOILDYN sets the layers again at the start of every season, and PLANT comes after
            # it: the roots start with them, not with those that the season before left.
            self._ceres.update_soil(self._ceres_layers())
            self._ceres.start_roots()
            if self.model in ("SGCER", "RICER"):
                self.ceres.seasinit()
            state = self.ceres.state
            # RICER and PTSUB keep the defaults from PLANT. SG_CERES and MZ_CERES set KEP.
            if self.model not in ("RICER", "PTSUB"):
                self.ktrans = state.kep
                self.ksevap = state.kep
            self.pormin = state.pormin
            self.rwumx = state.rwumx
            self.xlai = state.xlai
            self.xhlai = state.xhlai if self.mzcer is not None else state.xlai
            self.rlv = state.rlv
        elif self.crgro is not None:
            if self.crgro.phosphorus is not None:
                self.crgro.phosphorus.seasinit(self.crgro.state)
            self._crgro_canopy()

    def _crgro_canopy(self) -> None:
        """Transfer the canopy and root properties shared with SPAM and the soil."""
        state = self.crgro.state
        self.eoratio = state.eoratio
        self.ktrans = state.ktrans
        self.ksevap = state.ksevap
        self.pormin = state.pormin
        self.rwumx = state.rwumx
        self.xlai = state.xlai
        self.xhlai = state.xhlai
        self.canht = state.canht
        self.rlv = state.rlv

    def limit_leaf_area(self, xhlai: float) -> None:
        """Take the healthy leaf area index as the evapotranspiration leaves it.

        The FAO-56 method (``PETPEN``) limits ``XHLAI`` to 6 in the variable that `LAND` shares
        with the crop, and the canopy photosynthesis of CROPGRO reads it before ``GROW`` sets it
        again.
        """
        self.xhlai = xhlai
        if self.crgro is not None:
            self.crgro.state.xhlai = xhlai
        elif self.whaps is not None:
            self.whaps.growth.xhlai = xhlai

    def rate(self, day: PlantDay) -> None:
        """Compute today's rates (the ``RATE`` phase). Called every day."""
        if self.fallow or day.yrdoy < self.yrplt or self.yrplt == -99:
            # Before planting, and in a fallow, there is no crop.
            self.canht = 0.0
            self.rlv = [0.0] * (NL + 1)
            self.xhlai = 0.0
            self.xlai = 0.0
            return

        # The soil has taken yesterday's senesced matter.
        self.senesce = [0.0] * (NL + 1)
        self.senesce_n = [0.0] * (NL + 1)
        self.senesce_lig = [0.0] * (NL + 1)
        self.senesce_p = [0.0] * (NL + 1)
        if self.cscer is not None:
            nlayr = self.soilprop.nlayr
            weather = day.weather
            if self.iswwat == "Y":
                self.cscer.update_soil(self._cscer_layers())
            if self.model == "CSCRP":
                s = self.cscer.state
                s.clouds, s.tdew, s.windsp = map(
                    single, (weather.clouds, weather.tdew, weather.windsp)
                )
                # plant.for gives CSCRP the evaporation from the soil alone (ES), without that
                # of the mulch and of the flood water
                s.es = single(day.es)
                s.albedos = single(self.soilprop.msalb)
            self.cscer.rate(
                cscer.Environment(
                    yeardoy=day.yrdoy,
                    srad=weather.srad,
                    tmax=weather.tmax,
                    tmin=weather.tmin,
                    rain=weather.rain,
                    co2=weather.co2,
                    daylt=weather.twilen,
                    snow=day.snow,
                    sw=day.sw[1 : nlayr + 1],
                    st=day.st[1 : nlayr + 1],
                    no3=day.no3[1 : nlayr + 1],
                    nh4=day.nh4[1 : nlayr + 1],
                    eo=day.eo,
                    eop=day.eop,
                    ep=day.ep,
                    trwup=day.trwup,
                    yrplt=self.yrplt,
                )
            )
            if self.iswnit == "Y":
                self.unh4 = list(self.cscer.state.unh4alg)
                self.uno3 = list(self.cscer.state.uno3alg)
        elif self._ceres is not None:
            # The CERES models compute growth during INTEGR.
            self._pest_layers(self.ceres.pest)
            self.ceres.rate()
        elif self.crgro is not None:
            self.crgro.rate(day)
        elif self.whaps is not None:
            self._pest_layers(self.whaps.pest)
            self.whaps.rate(day)

    def _whaps_canopy(self) -> None:
        """Transfer the leaf area of NWheat, which ``WH_GROSUB`` sets where it ends."""
        self.xlai, self.xhlai = self.whaps.growth.lai, self.whaps.growth.xhlai

    def _pest_layers(self, pest) -> None:
        """Give ``PEST`` the soil layers of the RATE phase (`cropsimpy.crops.pest.Pest`)."""
        if pest is not None:
            pest.rate_layers(one_based(map(single, self.soilprop.layers("dlayr"))))

    def integr(self, day: PlantDay) -> None:
        """Update the crop with today's rates (the ``INTEGR`` phase). From planting on.

        The crop sees the soil water, the nitrogen and the evapotranspiration as the soil and
        the soil-plant-atmosphere modules have just updated them.
        """
        nlayr = self.soilprop.nlayr
        if self.cscer is not None:
            if self.iswwat == "Y":
                self.cscer.update_soil(self._cscer_layers())
                if isinstance(self.cscer, cscrp.Cscrp):
                    self.cscer.state.albedos = single(self.soilprop.msalb)
                self.cscer.integrate(sw=day.sw[1 : nlayr + 1], et=day.et)
            else:
                self.cscer.integrate()
            state = self.cscer.state
            self.xlai = state.caid if isinstance(self.cscer, cscrp.Cscrp) else state.lai
            self.xhlai = self.xlai
            self.rlv = state.rlv
            # CSCERES_Interface.for converts carbon to dry matter with a
            # REAL divisor. The last bit carries into CENTURY's surface
            # mulch, soil evaporation and the water available to the next crop.
            f = single
            cfrac = f(0.40)
            for layer in range(nlayr + 1):
                self.senesce[layer] = f(f(state.sencalg[layer] + state.rescalg[layer]) / cfrac)
                self.senesce_n[layer] = f(state.sennalg[layer] + state.resnalg[layer])
                self.senesce_lig[layer] = f(state.senlgalg[layer] + state.reslgalg[layer])
            if self.cscer.harvested or day.yrend == day.yrdoy:
                # CSCERES_Interface and CSCRP_Interface, with YREND = YRDOY: on the last day
                # of the season what the crop leaves is its harvest residue, which is not
                # added to the soil of this season. The last day is the harvest of the crop
                # model, or the day on which the weather or the management ended the season.
                self.harvres = self.senesce
                self.harvres_n = self.senesce_n
                self.harvres_lig = self.senesce_lig
                self.senesce = [0.0] * (NL + 1)
                self.senesce_n = [0.0] * (NL + 1)
                self.senesce_lig = [0.0] * (NL + 1)
                self.harvested = self.cscer.harvested
        elif self._ceres is not None:
            self.ceres.update_soil(self._ceres_layers())
            self.ceres.integrate(self._ceres_environment(day))
            state = self.ceres.state
            self.xlai = state.xlai
            self.xhlai = state.xhlai if self.mzcer is not None else state.xlai
            self.rlv = state.rlv
            self.unh4 = list(state.unh4)
            self.uno3 = list(state.uno3)
            self.puptake = list(state.puptake)
            self.kuptake = list(state.kuptake)
            # Roots that senesced today, and their nitrogen and phosphorus
            self.senesce = list(state.senesce_reswt)
            self.senesce_n = list(state.senesce_rese)
            self.senesce_lig = list(state.senesce_reslig)
            self.senesce_p = list(state.senesce_resp)
            self.mdate = state.mdate
            self.cropstatus = state.crop_status if self.model == "RICER" else state.cropstatus
        elif self.crgro is not None:
            self.crgro.integr(day)
            self._crgro_canopy()
            state = self.crgro.state
            if self.crgro.phosphorus is not None:
                self.puptake = list(self.crgro.phosphorus.pp.puptake)
                self.senesce_p = list(self.crgro.phosphorus.senesce_p)
            self.unh4 = list(state.unh4)
            self.uno3 = list(state.uno3)
            self.senesce = list(state.senesce_reswt)
            self.senesce_n = list(state.senesce_rese)
            self.senesce_lig = list(state.senesce_reslig)
            self.mdate = state.mdate
            self.cropstatus = state.cropstatus

        elif self.whaps is not None:
            state = self.whaps
            state.integr(day)
            growth = state.growth
            if 1 <= state.phen.istage <= 6:  # WH_GROSUB is not called in the other stages
                self._whaps_canopy()
            end = state.n + 1
            self.rlv[1:end] = growth.roots.rlv
            self.uh2o[1:end] = growth.roots.uptake
            self.unh4[1:end] = growth.nitrogen.unh4
            self.uno3[1:end] = growth.nitrogen.uno3
            self.mdate = state.phen.mdate
            self.cropstatus = state.phen.status

        # The canopy height is a variable that PLANT and the crop model share. With the
        # dynamic Penman-Monteith method PLANT sets it to 0.5 on the first day with leaves,
        # and the crop model goes on from that value.
        if self.fixcanht and (self.xlai > 0.0 or self.xhlai > 0.0):
            state.canht = 0.5
            self.fixcanht = False
        self.canht = state.canht

    def output(
        self, day: PlantDay, frop: int = 1
    ) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Return today's values of ``PlantGro.OUT`` and ``PlantN.OUT`` (``OUTPUT`` phase).

        Call every day from planting so CROPGRO can accumulate stress between reports.
        The records are ``None`` on days the crop model skips. CROPGRO takes ``FROPT``
        from its season setup, CSCER and CERES-Maize from ``frop``.
        """
        if self.cscer is not None:
            if not self.cscer.prints_today(frop):
                return None, None
            return self.cscer.daily_output(), self.cscer.daily_output_n()
        if self.crgro is not None:
            return self.crgro.output(day)
        if self.whaps is not None:
            records = self.whaps.output(day, frop)
            # WH_APSIM calls WH_GROSUB here in every stage. On the planting day it gives back
            # the leaf area of the end of the crop before, if it ended with leaves, which
            # INTEGR did not see: SPAM has it the next day.
            self._whaps_canopy()
            return records
        assert self.ceres is not None
        return self.ceres.output(self._ceres_environment(day), frop)

    def output_before_planting(self, day: PlantDay) -> None:
        """Let the crop model see a day before its planting day (``OUTPUT`` phase).

        LAND calls the crop model for its outputs every day; CERES-Sorghum sums the
        environment of those days in the phase that its last season left
        (`cropsimpy.crops.sgcer.model.Sgcer.before_planting`).
        """
        if self.model == "SGCER" and self.ceres is not None:
            self.ceres.before_planting(self._ceres_environment(day))
        elif self.crgro is not None:
            self.crgro.before_planting(day)

    @property
    def sees_days_before_planting(self) -> bool:
        """Whether the outputs of the crop model use the days before its planting day."""
        return self.model == "SGCER" or (self.crgro is not None and self.crgro.state.crop == "CB")

    def seasend(
        self, yrdoy: int, totir_crop: float, totir: float, cep: float, cumnit: float
    ) -> Summary:
        """Return the end-of-season results of the crop (the ``SEASEND`` phase).

        ``yrdoy`` is the last day of the season. ``totir`` is the irrigation applied (mm) and
        ``totir_crop`` what of it CSCER knows, which lacks that of the last day; ``cep`` is
        the transpiration (mm) and ``cumnit`` the fertilizer N applied (kg/ha).
        """
        # The by-product harvested as the crop model sends it to OPSUM, in tenths of what
        # Summary.OUT prints, before OPSUM replaces a value below -1 with its default
        # (``SumDat % BWAH``, which MgmtEvent.OUT prints times 10). None if nothing is sent.
        self.bwah_sent = None
        evaluate_inputs = self.evaluate_inputs
        if not self.compares_measured:
            # READA is not called: no note about a FileA without the treatment
            evaluate_inputs = {**evaluate_inputs, "observed": ()}
        if self.fallow:
            self.bwah_sent = 0.0
            self.evaluation = _fallow_evaluation(
                evaluate_inputs.get("observed", ()),
                evaluate_inputs.get("trtnum", 1),
                evaluate_inputs.get("iplti", "R"),
                self.yrsim,
                evaluate_inputs.get("first_weather_date", -99),
            )
            return _fallow_summary(yrdoy)
        if self.cscer is not None:
            if not self.cscer.planted and self.model != "CSCRP":
                # A crop that was never planted: CSCER sends nothing to Summary.OUT. CSCRP
                # does, as for any season that ends before its harvest (CRP_Output:582).
                return Summary()
            if self.model == "CSCRP" and not self.cscer.reported:
                # ... but for the seasons of a seasonal run after the first, in which CSCRP
                # does not call CRP_Output at the end of a season (`writes_season_end`).
                return Summary()
            summary = self.cscer.summary(totir_crop, self.harvested)
            self.bwah_sent = self.cscer.bwah_sent
            return summary
        if self.whaps is not None:
            summary = self.whaps.summary(yrdoy, totir, cep, cumnit, **evaluate_inputs)
            self.evaluation = self.whaps.evaluation
            if self.whaps.setup.rnmode in ("Q", "F"):
                state = self.whaps.residues()
                self.harvres = list(state.harvres_reswt)
                self.harvres_n = list(state.harvres_rese)
                self.harvres_lig = list(state.harvres_reslig)
                self.harvres_p = list(state.harvres_resp)
            self.bwah_sent = summary["BWAH"]
            return summary
        if self.crgro is not None:
            from cropsimpy.crops.crgro.evaluate import evaluate

            if self.crgro.phosphorus is not None:
                self.crgro.phosphorus.seasend(self.crgro.state)
            self.evaluation = evaluate(
                self.crgro.state, **self.evaluate_inputs, note=self.crgro.compares_measured
            )
            summary = self.crgro.summary(yrdoy, totir, cep, cumnit)
            self.bwah_sent = summary["BWAH"] / 10.0
            if self.control is not None and self.control.sequence:
                from cropsimpy.crops.crgro.harvest import hres_cgro

                state = self.crgro.state
                hres_cgro(state, self.crgro.setup.harvfrac, self.crgro.phosphorus)
                self.harvres = list(state.harvres_reswt)
                self.harvres_n = list(state.harvres_rese)
                self.harvres_lig = list(state.harvres_reslig)
                self.harvres_p = list(state.harvres_resp)
            return summary
        assert self.ceres is not None
        summary = self.ceres.summary(yrdoy, totir, cep, cumnit, **evaluate_inputs)
        self.evaluation = self.ceres.evaluation
        state = self.ceres.state
        self.bwah_sent = state.bwah if self.model == "PTSUB" else summary["BWAH"] / 10.0
        self.harvres = list(state.harvres_reswt)
        self.harvres_n = list(state.harvres_rese)
        self.harvres_lig = list(state.harvres_reslig)
        self.harvres_p = list(state.harvres_resp)
        return summary


def _fallow_summary(yrdoy: int) -> Summary:
    """Return the end-of-season results of a fallow: no crop, and the day it ended.

    They are what CROPGRO, which DSSAT-CSM calls for a fallow at the end of the season, sends
    to ``Summary.OUT`` (``OPHARV`` of ``Plant/CROPGRO/OPHARV.for``), and what the routines of
    the environment and the productivity leave missing for it (``OPSTRESS``).
    """
    values: dict[str, float] = {
        "PDAT": -99,
        "EDAT": -99,
        "ADAT": -99,
        "MDAT": -99,
        "HDAT": yrdoy,
        "DWAP": 0.0,
        "CWAM": 0.0,
        "HWAM": 0.0,
        "HWAH": 0.0,
        "BWAH": 0.0,
        "PWAM": 0.0,
        "HWUM": 0.0,
        "H#AM": 0.0,
        "H#UM": 0.0,
        "HIAM": 0.0,
        "LAIX": 0.0,
        "EYLDH": -99.0,
        "NFXM": 0.0,
        "NUCM": 0.0,
        "CNAM": 0.0,
        "GNAM": 0.0,
    }
    for code in ("DMPPM", "DMPEM", "DMPTM", "DMPIM", "YPPM", "YPEM", "YPTM", "YPIM"):
        values[code] = -99.0
    for code in ("DPNAM", "DPNUM", "YPNAM", "YPNUM"):
        values[code] = -99.0
    return Summary(values)


# The headings of the FileA that CROPGRO reads, from index 1 (OLAB of Plant/CROPGRO/OPHARV.for)
_CROPGRO_OLAB = (
    "", "EDAT", "ADAT", "PD1T", "PDFT", "MDAT", "R8AT", "HWAM", "EYLDH", "LINTP", "PWAM",
    "CWAA", "CWAM", "BWAM", "H#AM", "HWUM", "H#UM", "HIAM", "THAM", "LAIX", "L#SM", "CHTA",
    "CNAA", "CNAM", "SNAM", "GNAM", "GN%M", "GL%M",
)  # fmt: skip


def _fallow_evaluation(
    observed, trtnum: int, iplti: str, yrsim: int, first_weather_date: int = -99
):
    """Return the simulated and measured values of a fallow (``OPHARV`` of CROPGRO).

    A fallow goes with CROPGRO, which sends ``OPSUM`` the values of a crop that is not there:
    zeros, missing dates, and the measurements of the treatment in the FileA, if it has them.
    """
    from cropsimpy.core.dates import timdif
    from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt
    from cropsimpy.crops.mzcer.opharv import Evaluation, reada_dates
    from cropsimpy.io.observed import reada

    x = reada(observed, _CROPGRO_OLAB, trtnum)
    yrplt = -99  # CROPGRO's planting date of a fallow
    olap = list(_CROPGRO_OLAB)
    measured = [""] * len(olap)
    for index, code in ((2, "ADAP"), (3, "PD1P"), (4, "PDFP"), (5, "MDAP"), (6, "R8AP")):
        idat = reada_dates(x[index], yrsim, first_weather_date)
        olap[index] = code
        days = timdif(yrplt, idat) if idat > 0 and iplti == "R" else -99
        measured[index] = i_fmt(days, 8)
    idat = reada_dates(x[1], yrsim, first_weather_date)
    olap[1] = "EDAP"
    measured[1] = i_fmt(timdif(yrplt, idat) if idat > 0 and iplti == "R" else -99, 8)
    for index in range(7, len(olap)):
        measured[index] = a_fmt(x[index].rstrip(), 8)
    simulated = [""] + [i_fmt(-99, 8)] * 6
    simulated += [i_fmt(0, 8), f_fmt(-99.0, 8, 3), i_fmt(-99, 8)]  # HWAM, EYLDH, LINTP
    simulated += [i_fmt(0, 8)] * 5  # PWAM, CWAA, CWAM, BWAM, H#AM
    simulated += [f_fmt(0.0, 8, 4), f_fmt(0.0, 8, 2), f_fmt(0.0, 8, 3)]  # HWUM, H#UM, HIAM
    simulated += [f_fmt(0.0, 8, 2)] * 4  # THAM, LAIX, L#SM, CHTA
    simulated += [i_fmt(0, 8)] * 4  # CNAA, CNAM, SNAM, GNAM
    simulated += [f_fmt(0.0, 8, 2)] * 2  # GN%M, GL%M
    return Evaluation(olap=olap, descrip=[""] * len(olap), simulated=simulated, measured=measured)
