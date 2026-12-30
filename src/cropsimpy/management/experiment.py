"""The experiment: its treatments and the management levels that they combine.

An `Experiment` holds what a DSSAT experiment file (FileX, e.g. ``KSAS8101.WHX``) holds.
Each section of the file is a list of records, one per level, and a `Treatment` gives the
level of each section that it uses (0 is "not used"). Field names are the DSSAT header codes in
lowercase (they are described in ``Data/DETAIL.CDE`` and ``Data/SIMULATION.CDE`` of DSSAT-CSM),
a value that is missing in the file (``-99``) is ``None`` and so is a column that the file does
not have.

Dates are `datetime.date`. The dates of the irrigations, fertilizer applications, residue
applications and harvests may be given in the file as days after planting instead (management
options ``D`` of the simulation controls): such a value is kept in the field next to the date
(``iday``, ``fday``, ``rday``, ``hday``) and the date is ``None``. A blank forecast date is
the number zero (``foday``), as DSSAT-CSM reads it, and not a missing date.

The file format is handled by `cropsimpy.io.filex`.
"""

from dataclasses import dataclass, field
from datetime import date
from os import PathLike

from cropsimpy.io.serialization import JsonMixin


@dataclass
class Treatment(JsonMixin):
    """A treatment: the level of each section that it uses. Level 0 is "not used"."""

    n: int  # treatment number
    r: int = 0  # rotation component, number
    o: int = 0  # rotation component, option
    c: int = 0  # crop component number
    tname: str = ""  # treatment name
    cu: int = 0  # cultivar level
    fl: int = 0  # field level
    sa: int = 0  # soil analysis level
    ic: int = 0  # initial conditions level
    mp: int = 0  # planting level
    mi: int = 0  # irrigation level
    mf: int = 0  # fertilizer level
    mr: int = 0  # residue level
    mc: int = 0  # chemical applications level
    mt: int = 0  # tillage level
    me: int = 0  # environment modifications level
    mh: int = 0  # harvest level
    sm: int = 0  # simulation controls level


@dataclass
class CultivarEntry(JsonMixin):
    """A cultivar level: the crop and the cultivar of the genotype files."""

    level: int
    cr: str | None = None  # crop code
    ingeno: str | None = None  # cultivar identifier
    cname: str | None = None  # cultivar name


@dataclass
class Field(JsonMixin):
    """A field level: where the experiment is, its weather station and its soil."""

    level: int
    id_field: str | None = None  # field id (institute + site + field)
    wsta: str | None = None  # weather station code (institute + site), or weather file name
    flsa: float | None = None  # slope, degrees from horizontal
    flob: float | None = None  # obstruction to sun, degrees
    fldt: str | None = None  # drainage type, code
    fldd: float | None = None  # drain depth, cm
    flds: float | None = None  # drain spacing, m
    flst: str | None = None  # surface stones (abundance, % + size)
    sltx: str | None = None  # soil texture
    sldp: float | None = None  # soil depth, cm
    id_soil: str | None = None  # soil id (institute + site + year + soil)
    flname: str | None = None  # field name
    xcrd: float | None = None  # x coordinate (longitude, decimal degrees)
    ycrd: float | None = None  # y coordinate (latitude, decimal degrees)
    elev: float | None = None  # elevation, m
    area: float | None = None  # area, m2
    slen: float | None = None  # slope length, m
    flwr: float | None = None  # length to width ratio
    slas: float | None = None  # slope aspect, degrees clockwise from north
    flhst: str | None = None  # field history, code
    fhdur: int | None = None  # duration of the field history, years
    pmalb: float | None = None  # albedo of the plastic mulch (a third line of the section)
    pmwd: float | None = None  # width of the plastic mulch, cm


@dataclass
class SoilAnalysisLayer(JsonMixin):
    """The analysis of one soil layer."""

    sabl: float | None = None  # depth of the layer's base, cm
    sadm: float | None = None  # bulk density, g/cm3
    saoc: float | None = None  # organic carbon, %
    sani: float | None = None  # total nitrogen, %
    saphw: float | None = None  # pH in water
    saphb: float | None = None  # pH in buffer
    sapx: float | None = None  # extractable phosphorus, mg/kg
    sake: float | None = None  # exchangeable potassium, cmol/kg
    sasc: float | None = None  # stable organic carbon, %
    saea: float | None = None  # alternative electron acceptors, mol Ceq/m3


@dataclass
class SoilAnalysis(JsonMixin):
    """A soil analysis level: properties that replace those of the soil profile.

    With the nitrogen balance, the values of the analysis replace those of the soil file in
    the layers that it covers.
    """

    level: int
    sadat: date | None = None  # date of the analysis
    smhb: str | None = None  # method of the pH in buffer, code
    smpx: str | None = None  # method of the extractable phosphorus, code
    smke: str | None = None  # method of the exchangeable potassium, code
    saname: str | None = None  # name of the level
    layers: list[SoilAnalysisLayer] = field(default_factory=list)


@dataclass
class InitialLayer(JsonMixin):
    """The initial conditions of one soil layer."""

    icbl: float | None = None  # depth of the layer's base, cm
    sh2o: float | None = None  # water, cm3/cm3
    snh4: float | None = None  # ammonium, g elemental N per Mg of soil
    sno3: float | None = None  # nitrate, g elemental N per Mg of soil


@dataclass
class InitialConditions(JsonMixin):
    """An initial conditions level: the residues of the previous crop and the soil layers."""

    level: int
    pcr: str | None = None  # previous crop code
    icdat: date | None = None  # measurement date
    icrt: float | None = None  # root weight from the previous crop, kg/ha
    icnd: float | None = None  # nodule weight from the previous crop, kg/ha
    icrn: float | None = None  # rhizobia number, 0 to 1
    icre: float | None = None  # rhizobia effectiveness, 0 to 1
    icwd: float | None = None  # water table depth, cm
    icres: float | None = None  # surface residue, kg/ha
    icren: float | None = None  # N content of the surface residue, %
    icrep: float | None = None  # P content of the surface residue, %
    icrip: float | None = None  # incorporated part of the surface residue, %
    icrid: float | None = None  # incorporation depth of the surface residue, cm
    icname: str | None = None  # name of the level
    layers: list[InitialLayer] = field(default_factory=list)


@dataclass
class Planting(JsonMixin):
    """A planting level."""

    level: int
    pdate: date | None = None  # planting date
    edate: date | None = None  # emergence date
    ppop: float | None = None  # plant population at seeding, plants/m2
    ppoe: float | None = None  # plant population at emergence, plants/m2
    plme: str | None = None  # planting method, code
    plds: str | None = None  # planting distribution: row R, broadcast B, hill H
    plrs: float | None = None  # row spacing, cm
    plrd: float | None = None  # row direction, degrees from north
    pldp: float | None = None  # planting depth, cm
    plwt: float | None = None  # planting material dry weight, kg/ha
    page: float | None = None  # transplant age, days
    penv: float | None = None  # transplant environment, deg C
    plph: float | None = None  # plants per hill
    sprl: float | None = None  # sprout length, cm
    plname: str | None = None  # name of the level


@dataclass
class IrrigationEvent(JsonMixin):
    """One irrigation, or one change of bund height, water table or flood depth."""

    idate: date | None = None  # date
    iday: int | None = None  # days after planting, if the file gives them instead of a date
    irop: str | None = None  # irrigation operation, code
    irval: float | None = None  # amount of water, or depth, mm
    iirv: int | None = None  # old rice files: 6, 7 or 8, a single, permanent or continuous flood


@dataclass
class Irrigation(JsonMixin):
    """An irrigation level: how water is managed and the irrigation events."""

    level: int
    efir: float | None = None  # irrigation efficiency, fraction
    idep: float | None = None  # management depth for automatic applications, cm
    ithr: float | None = None  # threshold for automatic applications, % of maximum available
    iept: float | None = None  # end point of automatic applications, % of maximum available
    ioff: str | None = None  # end of automatic applications, growth stage code
    iame: str | None = None  # method of automatic applications, code
    iamt: float | None = None  # amount of an automatic irrigation, if fixed, mm
    irname: str | None = None  # name of the level
    events: list[IrrigationEvent] = field(default_factory=list)


@dataclass
class FertilizerApplication(JsonMixin):
    """One application of inorganic fertilizer."""

    fdate: date | None = None  # date
    fday: int | None = None  # days after planting, if the file gives them instead of a date
    fmcd: str | None = None  # fertilizer material, code
    facd: str | None = None  # application method, code
    fdep: float | None = None  # application depth, cm
    famn: float | None = None  # N applied, kg/ha
    famp: float | None = None  # P applied, kg/ha
    famk: float | None = None  # K applied, kg/ha
    famc: float | None = None  # Ca applied, kg/ha
    famo: float | None = None  # other elements applied, kg/ha
    focd: str | None = None  # code of the other elements
    fername: str | None = None  # name of the level


@dataclass
class Fertilizer(JsonMixin):
    """A fertilizer level: its applications."""

    level: int
    applications: list[FertilizerApplication] = field(default_factory=list)


@dataclass
class ResidueApplication(JsonMixin):
    """One application of residues or organic fertilizer."""

    rdate: date | None = None  # date
    rday: int | None = None  # days after planting, if the file gives them instead of a date
    rcod: str | None = None  # residue material, code
    ramt: float | None = None  # amount, kg/ha
    resn: float | None = None  # N concentration, %
    resp: float | None = None  # P concentration, %
    resk: float | None = None  # K concentration, %
    rinp: float | None = None  # incorporated part, %
    rdep: float | None = None  # incorporation depth, cm
    rmet: str | None = None  # application method, code
    rename: str | None = None  # name of the level


@dataclass
class Residue(JsonMixin):
    """A residue level: its applications."""

    level: int
    applications: list[ResidueApplication] = field(default_factory=list)


@dataclass
class TillageEvent(JsonMixin):
    """One tillage operation."""

    tdate: date | None = None  # date
    timpl: str | None = None  # tillage implement, code
    tdep: float | None = None  # tillage depth, cm
    tname: str | None = None  # name of the level


@dataclass
class Tillage(JsonMixin):
    """A tillage level: its tillage operations."""

    level: int
    events: list[TillageEvent] = field(default_factory=list)


@dataclass
class ChemicalApplication(JsonMixin):
    """One application of a chemical (a pesticide, for example)."""

    cdate: date | None = None  # date
    chcod: str | None = None  # chemical material, code
    chamt: float | None = None  # amount, kg/ha
    chme: str | None = None  # application method, code
    chdep: float | None = None  # application depth, cm
    cht: str | None = None  # targets, code
    chname: str | None = None  # name of the level


@dataclass
class Chemicals(JsonMixin):
    """A level of chemical applications."""

    level: int
    applications: list[ChemicalApplication] = field(default_factory=list)


@dataclass
class EnvironmentModification(JsonMixin):
    """A change of the daily weather, in force from its date until that of the next one.

    Each variable has an amount and a code that says what is done with it: ``A``, it is added
    to the value of the weather file; ``S``, subtracted from it; ``M``, the value is
    multiplied by it; ``R``, the value is replaced with it.
    """

    odate: date | None = None  # date from which the modification applies
    edayc: str | None = None  # day length: code of the adjustment (A, S, M or R)
    eday: float | None = None  # day length: amount, h
    eradc: str | None = None  # solar radiation: code of the adjustment
    erad: float | None = None  # solar radiation: amount, MJ m-2 d-1
    emaxc: str | None = None  # maximum temperature: code of the adjustment
    emax: float | None = None  # maximum temperature: amount, deg C
    eminc: str | None = None  # minimum temperature: code of the adjustment
    emin: float | None = None  # minimum temperature: amount, deg C
    erainc: str | None = None  # precipitation: code of the adjustment
    erain: float | None = None  # precipitation: amount, mm
    eco2c: str | None = None  # CO2 concentration: code of the adjustment
    eco2: float | None = None  # CO2 concentration: amount, vpm
    edewc: str | None = None  # dew point: code of the adjustment
    edew: float | None = None  # dew point: amount, deg C
    ewindc: str | None = None  # wind run: code of the adjustment
    ewind: float | None = None  # wind run: amount, km d-1
    envname: str | None = None  # name of the level


@dataclass
class EnvironmentModifications(JsonMixin):
    """A level of environmental modifications: its dated changes of the weather."""

    level: int
    modifications: list[EnvironmentModification] = field(default_factory=list)


@dataclass
class HarvestEvent(JsonMixin):
    """One harvest."""

    hdate: date | None = None  # date
    hday: int | None = None  # days after planting, if the file gives them instead of a date
    hstg: str | None = None  # growth stage at harvest, code
    hcom: str | None = None  # harvested component, code
    hsize: str | None = None  # size group, code
    hpc: float | None = None  # harvested part of the product, %
    hbpc: float | None = None  # harvested part of the by-product, %
    hname: str | None = None  # name of the level


@dataclass
class Harvest(JsonMixin):
    """A harvest level: its harvests."""

    level: int
    events: list[HarvestEvent] = field(default_factory=list)


@dataclass
class SimulationGeneral(JsonMixin):
    """Simulation controls, line ``GENERAL``."""

    nyers: int | None = None  # number of years
    nreps: int | None = None  # number of replications
    start: str | None = None  # start of the simulation, code (S: on the date SDATE)
    sdate: date | None = None  # start date of the simulation
    rseed: int | None = None  # seed of the random numbers
    sname: str | None = None  # title of the level
    smodel: str | None = None  # crop model, e.g. "CSCER"


@dataclass
class SimulationOptions(JsonMixin):
    """Simulation controls, line ``OPTIONS``: the processes that are simulated."""

    water: str | None = None  # water balance
    nitro: str | None = None  # nitrogen balance
    symbi: str | None = None  # symbiosis (N fixation)
    phosp: str | None = None  # phosphorus balance
    potas: str | None = None  # potassium balance
    dises: str | None = None  # diseases and pests
    chem: str | None = None  # chemical applications
    till: str | None = None  # tillage
    co2: str | None = None  # source of the CO2 concentration (M, W or D)


@dataclass
class SimulationMethods(JsonMixin):
    """Simulation controls, line ``METHODS``."""

    wther: str | None = None  # weather
    incon: str | None = None  # initial soil conditions
    light: str | None = None  # light interception
    evapo: str | None = None  # evapotranspiration
    infil: str | None = None  # infiltration
    photo: str | None = None  # photosynthesis
    hydro: str | None = None  # hydrology
    nswit: int | None = None  # nitrogen processes switch
    mesom: str | None = None  # soil organic matter
    mesev: str | None = None  # soil evaporation
    mesol: str | None = None  # soil layer distribution
    metmp: str | None = None  # soil temperature: D (DSSAT, Kimball) or E (EPIC)
    meghg: str | None = None  # denitrification and N2O: 0 (DSSAT) or 1 (DayCent)


@dataclass
class SimulationManagement(JsonMixin):
    """Simulation controls, line ``MANAGEMENT``: how each operation is decided."""

    plant: str | None = None  # planting
    irrig: str | None = None  # irrigation
    ferti: str | None = None  # fertilization
    resid: str | None = None  # residue applications
    harvs: str | None = None  # harvest


@dataclass
class SimulationOutputs(JsonMixin):
    """Simulation controls, line ``OUTPUTS``: the output files to write."""

    fname: str | None = None  # name the output files after the experiment
    ovvew: str | None = None  # overview
    sumry: str | None = None  # summary
    fropt: int | None = None  # frequency of the daily outputs, days
    grout: str | None = None  # growth
    caout: str | None = None  # carbon
    waout: str | None = None  # water
    niout: str | None = None  # nitrogen
    miout: str | None = None  # minerals (phosphorus and potassium)
    diout: str | None = None  # diseases and pests
    vbose: str | None = None  # level of detail (header LONG in old files)
    chout: str | None = None  # chemicals
    opout: str | None = None  # operations
    fmopt: str | None = None  # format: A for text, C for CSV


@dataclass
class AutomaticPlanting(JsonMixin):
    """Simulation controls, line ``PLANTING``: the conditions of automatic planting."""

    pfrst: date | None = None  # earliest planting date
    plast: date | None = None  # latest planting date
    ph2ol: float | None = None  # lowest soil water, % of maximum available
    ph2ou: float | None = None  # highest soil water, % of maximum available
    ph2od: float | None = None  # depth of the soil whose water is checked, cm
    pstmx: float | None = None  # highest soil temperature, deg C
    pstmn: float | None = None  # lowest soil temperature, deg C


@dataclass
class AutomaticIrrigation(JsonMixin):
    """Simulation controls, line ``IRRIGATION``: automatic irrigation."""

    imdep: float | None = None  # management depth, cm
    ithrl: float | None = None  # threshold that triggers an irrigation, % of maximum available
    ithru: float | None = None  # end point of an irrigation, % of maximum available
    iroff: str | None = None  # end of the applications, growth stage code
    imeth: str | None = None  # irrigation method, code
    iramt: float | None = None  # amount of an irrigation, if fixed, mm
    ireff: float | None = None  # irrigation efficiency, fraction
    avwat: float | None = None  # water available for irrigation, mm (missing: no limit)
    ifreq: float | None = None  # shortest time between two irrigations, days


@dataclass
class AutomaticNitrogen(JsonMixin):
    """Simulation controls, line ``NITROGEN``: automatic nitrogen fertilization."""

    nmdep: float | None = None  # application depth, cm
    nmthr: float | None = None  # threshold, N stress factor, %
    namnt: float | None = None  # amount of an application, kg N/ha
    ncode: str | None = None  # fertilizer material, code
    naoff: str | None = None  # end of the applications, growth stage code


@dataclass
class AutomaticResidues(JsonMixin):
    """Simulation controls, line ``RESIDUES``: automatic residue incorporation."""

    ripcn: float | None = None  # incorporated part, %
    rtime: int | None = None  # time of the incorporation, days after harvest
    ridep: float | None = None  # incorporation depth, cm


@dataclass
class AutomaticHarvest(JsonMixin):
    """Simulation controls, line ``HARVEST``: automatic harvest."""

    hfrst: int | None = None  # earliest harvest, days after maturity
    hlast: date | None = None  # latest harvest date
    hpcnp: float | None = None  # harvested part of the product, %
    hpcnr: float | None = None  # harvested part of the residue, %
    hmfrq: int | None = None  # automatic mowing of forages: days between two mowings
    hmgdd: int | None = None  # automatic mowing: growing degree days between two mowings
    hmcut: float | None = None  # automatic mowing: cutting height, m
    hmmow: int | None = None  # automatic mowing: stubble mass left, kg/ha
    hrspl: int | None = None  # automatic mowing: leaf part of the stubble, %
    hmvs: int | None = None  # automatic mowing: vegetative stage left (0 to 80); old header AMVS


@dataclass
class SimulationDates(JsonMixin):
    """Simulation controls, line ``SIMDATES``: the dates of a yield forecast (run mode ``Y``).

    DSSAT-CSM 4.8 reads only the forecast date; the other columns are for future use.
    """

    endat: date | None = None  # end of the simulation
    sdur: int | None = None  # longest duration of a season, days
    fodat: date | None = None  # forecast date: the day after the last weather record
    foday: int | None = None  # a number that is not a date in its place: zero from a blank
    fstryr: int | None = None  # first year of the ensemble
    fendyr: int | None = None  # last year of the ensemble
    fwfile: str | None = None  # weather file of a short-term forecast
    foname: str | None = None  # name of the forecast


@dataclass
class SimulationControls(JsonMixin):
    """A simulation controls level. A line that the file does not have is ``None``."""

    level: int
    general: SimulationGeneral | None = None
    options: SimulationOptions | None = None
    methods: SimulationMethods | None = None
    management: SimulationManagement | None = None
    outputs: SimulationOutputs | None = None
    # Automatic management
    planting: AutomaticPlanting | None = None
    irrigation: AutomaticIrrigation | None = None
    nitrogen: AutomaticNitrogen | None = None
    residues: AutomaticResidues | None = None
    harvest: AutomaticHarvest | None = None
    # Further lines of automatic irrigation, each used from the growth stage of its IROFF on
    irrigation_stages: list[AutomaticIrrigation] = field(default_factory=list)
    simdates: SimulationDates | None = None  # the line after the automatic management


@dataclass
class General(JsonMixin):
    """The section ``*GENERAL``: the people, the site, the plots and notes.

    DSSAT-CSM does not read it. A text of several lines has them separated by ``"\\n"``.
    """

    people: str | None = None  # names of the scientists
    address: str | None = None  # contact address of the principal scientist
    site: str | None = None  # site
    parea: float | None = None  # gross plot area per replication, m2
    prno: int | None = None  # rows per plot
    plen: float | None = None  # plot length, m
    pldr: float | None = None  # plots relative to drains, degrees
    plsp: float | None = None  # plot spacing, cm
    play: str | None = None  # plot layout
    harea: float | None = None  # harvest area, m2
    hrno: int | None = None  # harvest row number
    hlen: float | None = None  # harvest row length, m
    harm: str | None = None  # harvest method
    notes: str | None = None  # notes


@dataclass
class Experiment(JsonMixin):
    """An experiment: the contents of a DSSAT experiment file (FileX).

    A treatment is a combination of levels: which cultivar, which field, which planting, which
    fertilizer... Each accessor (`planting`, `fertilizer`, `irrigation`...) takes a level number
    and returns that record, or `None` for level 0, which means "not used".

    Examples:
        List the treatments of an experiment with what each one received. Press **Run**: the
        code runs in your browser.

        ```pyrun
        from cropsimpy.management import Experiment

        experiment = Experiment.from_filex("KSAS8101.WHX")
        print(experiment.name, "-", experiment.description)

        for treatment in experiment.treatments:
            fertilizer = experiment.fertilizer(treatment.mf)
            irrigation = experiment.irrigation(treatment.mi)
            nitrogen = sum(a.famn for a in fertilizer.applications) if fertilizer else 0
            water = sum(event.irval for event in irrigation.events) if irrigation else 0
            name = f"{treatment.n}  {treatment.tname:27s}"
            print(f"{name} N {nitrogen:4.0f} kg/ha  irrigation {water:4.0f} mm")
        ```

        The records can be changed before a simulation, and the whole experiment can be saved
        as JSON.

        ```pyrun
        from datetime import timedelta

        from cropsimpy.management import Experiment

        experiment = Experiment.from_filex("KSAS8101.WHX")

        planting = experiment.planting(1)
        print("Planted on", planting.pdate, "with", planting.ppop, "plants/m2")
        planting.pdate += timedelta(days=14)  # two weeks later
        planting.ppop = 250
        print("Now on    ", planting.pdate, "with", planting.ppop, "plants/m2")

        print(experiment.planting(1).to_json())
        ```
    """

    name: str  # experiment code and crop, e.g. "KSAS8101WH"
    description: str = ""
    treatments: list[Treatment] = field(default_factory=list)
    cultivars: list[CultivarEntry] = field(default_factory=list)
    fields: list[Field] = field(default_factory=list)
    soil_analyses: list[SoilAnalysis] = field(default_factory=list)
    initial_conditions: list[InitialConditions] = field(default_factory=list)
    plantings: list[Planting] = field(default_factory=list)
    irrigations: list[Irrigation] = field(default_factory=list)
    fertilizers: list[Fertilizer] = field(default_factory=list)
    residues: list[Residue] = field(default_factory=list)
    chemicals: list[Chemicals] = field(default_factory=list)
    tillages: list[Tillage] = field(default_factory=list)
    environments: list[EnvironmentModifications] = field(default_factory=list)
    harvests: list[Harvest] = field(default_factory=list)
    simulation_controls: list[SimulationControls] = field(default_factory=list)
    general: General | None = None  # the section *GENERAL, which DSSAT-CSM does not read

    @classmethod
    def from_filex(cls, path: str | PathLike[str]) -> "Experiment":
        """Read a DSSAT experiment file (FileX)."""
        from cropsimpy.io.filex import read_filex  # not at the top: that module imports this one

        return read_filex(path)

    def to_filex(self, path: str | PathLike[str] | None = None) -> str:
        """Return the experiment as the text of a FileX, and write it to ``path`` if given."""
        from cropsimpy.io.filex import write_filex  # not at the top: that module imports this one

        return write_filex(self, path)

    def treatment(self, number: int) -> Treatment:
        """Return the treatment of a number. Raises ``KeyError`` if there is none.

        Of the rotation components that share a number in a sequence file, it is the first.
        """
        for treatment in self.treatments:
            if treatment.n == number:
                return treatment
        raise KeyError(number)

    # The accessors of the sections take a level, as a treatment gives it. They return ``None``
    # for level 0 ("not used") and raise ``KeyError`` for a level that the experiment lacks.

    def cultivar(self, level: int) -> CultivarEntry | None:
        """Return the cultivar of a level."""
        return _of_level(self.cultivars, level)

    def field(self, level: int) -> Field | None:
        """Return the field of a level."""
        return _of_level(self.fields, level)

    def soil_analysis(self, level: int) -> SoilAnalysis | None:
        """Return the soil analysis of a level."""
        return _of_level(self.soil_analyses, level)

    def initial_condition(self, level: int) -> InitialConditions | None:
        """Return the initial conditions of a level."""
        return _of_level(self.initial_conditions, level)

    def planting(self, level: int) -> Planting | None:
        """Return the planting of a level."""
        return _of_level(self.plantings, level)

    def irrigation(self, level: int) -> Irrigation | None:
        """Return the irrigation of a level."""
        return _of_level(self.irrigations, level)

    def fertilizer(self, level: int) -> Fertilizer | None:
        """Return the fertilizer applications of a level."""
        return _of_level(self.fertilizers, level)

    def residue(self, level: int) -> Residue | None:
        """Return the residue applications of a level."""
        return _of_level(self.residues, level)

    def chemical(self, level: int) -> Chemicals | None:
        """Return the chemical applications of a level."""
        return _of_level(self.chemicals, level)

    def tillage(self, level: int) -> Tillage | None:
        """Return the tillage operations of a level."""
        return _of_level(self.tillages, level)

    def environment(self, level: int) -> EnvironmentModifications | None:
        """Return the environmental modifications of a level."""
        return _of_level(self.environments, level)

    def harvest(self, level: int) -> Harvest | None:
        """Return the harvests of a level."""
        return _of_level(self.harvests, level)

    def simulation_control(self, level: int) -> SimulationControls | None:
        """Return the simulation controls of a level."""
        return _of_level(self.simulation_controls, level)


def _of_level(records: list, level: int):
    if level == 0:
        return None
    for record in records:
        if record.level == level:
            return record
    raise KeyError(level)
