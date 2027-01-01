"""Which output files a simulation produces, and which ones DSSAT-CSM writes.

Every output file of DSSAT-CSM that cropsimpy reproduces is a field of
`cropsimpy.core.simulation.SimulationResult`: a list of daily records, a dictionary of
end-of-season values or a text. `OUTPUT_FILES` maps the name of each file to that field.

DSSAT decides which files to write from the output switches of the simulation controls of the
experiment file (``*SIMULATION CONTROLS``, line ``OUTPUTS``): `OutputSwitches` holds them as
the input module sets them (``IPSIM``), with the defaults and the verbosity rules of
``VBOSE``. `dssat_outputs` gives the files that DSSAT writes for a treatment.

cropsimpy does not have to produce them all. A simulation produces the files that it is asked
for (the ``outputs`` argument of `cropsimpy.core.simulation.simulate`); by default, those of
`default_outputs`: the daily files of the crop, the soil water, the soil nitrogen, the weather
and the management, and every file that is written once a season. Files that cost time every
day and that few users need (the detailed outputs of ``VBOSE = D``) are produced only when they
are asked for.

The daily files hold the lines that DSSAT writes: every ``FROPT`` days of the output switches
(`OutputSwitches.frop`), with the first and the last day as each routine decides
(`OutputDays`), and, in the files that print means over the days between two lines, those
means.

With the output format ``FMOPT = C`` DSSAT writes comma-separated files (``plantgro.csv``,
``et.csv``, ``summary.csv``...) instead of the text files of the same routines, and
``Version.OUT`` instead of ``Summary.OUT``; the wheat and barley model writes both. They are
registered too, not produced by default: asked for, a simulation produces the records of their
text file (`CSV_SOURCES`) and what only they hold (``SimulationResult.csv_values``), from
which `cropsimpy.io.csvout.write_csv` writes them.

Fortran source: ``InputModule/IPSIM.for`` (the output switches, and ``FILL_ISWITCH``), and the
output routine of each file.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cropsimpy.crops.codes import CRGRO_CROPS

if TYPE_CHECKING:
    from cropsimpy.management.experiment import SimulationOutputs


@dataclass
class OutputSwitches:
    """The output switches of a treatment, as the input module sets them (``ISWITCH``)."""

    fname: str = "N"  # name the output files after the experiment (IOX)
    ideto: str = "Y"  # overview (OVERVIEW.OUT); E: Evaluate.OUT only
    idets: str = "Y"  # summary (Summary.OUT); A: all of the end-of-season files
    frop: int = 1  # frequency of the daily outputs, days
    idetg: str = "Y"  # growth
    idetc: str = "N"  # carbon
    idetw: str = "Y"  # water
    idetn: str = "Y"  # nitrogen
    idetp: str = "N"  # phosphorus and potassium
    idetd: str = "N"  # diseases and pests
    idetl: str = "N"  # verbosity: 0, N, Y, D or A (VBOSE)
    ideth: str = "N"  # chemicals
    idetr: str = "Y"  # management operations
    fmopt: str = "A"  # format: A for text, C for comma-separated values

    @classmethod
    def from_controls(
        cls, outputs: "SimulationOutputs | None", rnmode: str = "C"
    ) -> "OutputSwitches":
        """Return the switches of a level of the simulation controls (``IPSIM``).

        A missing line of outputs gives the defaults of ``IPSIM``; ``rnmode`` is the run mode,
        which changes what ``VBOSE = 0`` leaves.
        """
        if outputs is None:
            # IPSIM without the line: the defaults of its first block
            switches = cls(
                ideto="Y", idets="Y", frop=3, idetg="Y", idetn="N", idetc="N", idetw="N",
                idetp="N", idetd="N", idetl="N", ideth="N", idetr="Y",
            )  # fmt: skip
        else:

            def flag(value: str | None, default: str = " ") -> str:
                return (value or default)[:1].upper() if value else default

            switches = cls(
                fname=flag(outputs.fname, "N"),
                ideto=flag(outputs.ovvew),
                idets=flag(outputs.sumry),
                frop=outputs.fropt if outputs.fropt is not None else 0,
                idetg=flag(outputs.grout),
                idetc=flag(outputs.caout),
                idetw=flag(outputs.waout),
                idetn=flag(outputs.niout),
                idetp=flag(outputs.miout),
                idetd=flag(outputs.diout),
                idetl=flag(outputs.vbose),
                ideth=flag(outputs.chout),
                idetr=flag(outputs.opout),
                fmopt=flag(outputs.fmopt),
            )
        # IPSIM, line 5 of the outputs
        if switches.fmopt not in ("C", "A"):
            switches.fmopt = "A"
        if switches.idetl == " ":
            switches.idetl = "N"
        if switches.ideth == " ":
            switches.ideth = "N"
        if switches.idetr == " ":
            switches.idetr = "Y"
        if switches.idetl == "0":
            # VBOSE = 0: only Summary.OUT and Evaluate.OUT
            switches.idets = "Y"
            for name in ("idetg", "idetc", "idetw", "idetn", "idetp", "idetd", "ideth", "idetr"):
                setattr(switches, name, "N")
            # Seasonal, spatial and yield forecast runs do not get Evaluate.OUT either.
            switches.ideto = "N" if rnmode in ("S", "N", "Y") else "E"
        elif switches.idetl in ("A", "D"):
            switches.idets = "A"
            for name in ("ideto", "idetg", "idetc", "idetw", "idetn", "idetp", "idetd", "ideth"):
                setattr(switches, name, "Y")
            switches.idetr = "Y"
            switches.frop = 1
        if switches.frop <= 0:
            switches.frop = 10
        return switches


@dataclass(frozen=True)
class OutputDays:
    """The days on which a daily output routine of DSSAT-CSM writes a line (``FROPT``).

    DSSAT writes its daily files every ``FROPT`` days (`OutputSwitches.frop`): in its
    ``OUTPUT`` phase a routine writes when the days after the start of the run (``DAS``) are a
    multiple of the frequency, ``MOD(DAS, FROP) == 0``. Some routines also write on the first
    day of the run (``DAS == 1``), and some write the last day once more in their ``SEASEND``
    phase if their ``OUTPUT`` phase left it out (``MOD(DAS, FROP) /= 0``), so that the file
    ends with the end of the season. With a frequency of 1 every day is written, and only a
    season that ends on its first day gets a line at ``SEASEND`` (from the routines of
    `EVERY_FROP_FIRST_AND_LAST_DAY`, which write that day twice).

    | Rule                            | Routines (files)                                         |
    | ------------------------------- | -------------------------------------------------------- |
    | `EVERY_FROP`                    | `OPPEST` (`Pest.OUT`), `OPSOILNI` (`SoilNi.OUT`), `OpN2O` (`N2O.OUT`), `OpGHG` (`GHG.OUT`), `OPSWBL` (`SoilWater.OUT`), `SOILCBAL` (`SoilCBal.OUT`), `OPSOILDYN` (`SoilDyn.OUT`, also on the days a layer settles after tillage) |
    | `EVERY_FROP_AND_FIRST_DAY`      | `OPFLOODN` (`FloodN.OUT`), `OpMgmt` (`MgmtOps.OUT`)       |
    | `EVERY_FROP_AND_LAST_DAY`       | `OPWBAL` (`SoilWat.OUT`), `OpFlood` (`FloodW.OUT`), `OPMULCH` (`Mulch.OUT`), `OpSoilOrg` (`SoilOrg.OUT`), `OPSOMLIT_C` (`SOMLITC.OUT`, `SOMLITN.OUT`) |
    | `EVERY_FROP_FIRST_AND_LAST_DAY` | `OPETPHOT` (`ETPhot.OUT`), `OPWEATH` (`Weather.OUT`), `OPSPAM` (`ET.OUT`), `OpStemp` (`SoilTemp.OUT`) |

    The crop models have rules of their own: ``CER_Output`` (wheat and barley) writes every
    ``FROPT`` days of its own count of days, on the sowing day and on the harvest day, and
    also when it is called at the end of a season; ``MZ_OPGROW`` and ``MZ_OPNIT``
    (CERES-Maize) and ``OPGROW`` (CROPGRO) every ``FROPT`` days, on the planting day and on the day of maturity.
    CROPGRO accumulates stress on intervening days and writes the interval means.
    ``OpMethane`` writes every day, but only with ``VBOSE = D``, which sets the frequency to 1.
    The line of the initial conditions that some files start with (``DAS`` 0, in the
    ``SEASINIT`` phase, only in the first run of a sequence) is not decided by the frequency.

    Most files print the values of the day. ``ET.OUT`` prints the means of the evaporation,
    the transpiration and the weather over the days since its last line (`OPSPAM`),
    ``SoilWat.OUT`` the mean depth of the water table (`OPWBAL`), and ``PlantGro.OUT`` of
    CERES-Maize the stresses of the day divided by the days since its last line
    (``MZ_OPGROW``): their modules keep the sums only when the frequency is above 1.

    A routine asks `output` in its ``OUTPUT`` phase and `season_end` in its ``SEASEND``
    phase, with the ``DAS`` of the run (each run of a sequence counts them from its own
    start, as DSSAT's ``CONTROL % DAS``) and the frequency of the run.
    """

    first_day: bool = False  # also writes on the first day of the run (DAS = 1)
    last_day: bool = False  # writes the last day at SEASEND if OUTPUT left it out

    def output(self, das: int, frop: int) -> bool:
        """Whether the routine writes today's line in its ``OUTPUT`` phase."""
        return das % frop == 0 or (self.first_day and das == 1)

    def season_end(self, das: int, frop: int) -> bool:
        """Whether the routine writes a line for the last day in its ``SEASEND`` phase."""
        return self.last_day and (das % frop != 0 or (self.first_day and das == 1))


EVERY_FROP = OutputDays()
EVERY_FROP_AND_FIRST_DAY = OutputDays(first_day=True)
EVERY_FROP_AND_LAST_DAY = OutputDays(last_day=True)
EVERY_FROP_FIRST_AND_LAST_DAY = OutputDays(first_day=True, last_day=True)


@dataclass(frozen=True)
class OutputFile:
    """An output file of DSSAT-CSM and where a simulation result keeps it."""

    name: str  # the file name, as DSSAT writes it
    attribute: str  # the field of SimulationResult that holds it
    default: bool  # produced unless the simulation is asked for other files
    # Whether DSSAT writes the file in a run (the run's Land, with its switches and options)
    written: Callable[[Any], bool] | None = None


OUTPUT_FILES: dict[str, OutputFile] = {}


def register(
    name: str, attribute: str, default: bool, written: Callable[[Any], bool] | None = None
) -> None:
    """Add an output file to `OUTPUT_FILES`."""
    OUTPUT_FILES[name] = OutputFile(name, attribute, default, written)


# The daily files produced before the output switches were reproduced, and the messages. They
# are produced by default. Their rules are those of the routines that write them.


def _water(land: Any) -> bool:
    return land.iswwat == "Y"


def _nitrogen(land: Any) -> bool:
    return land.iswwat == "Y" and land.iswnit == "Y"


def _plantgro_written(land: Any) -> bool:
    # CER_Output (IDETG not N, VBOSE not 0), MZ_OPGROW and those like it (IDETG not N) and
    # RI_OPGROW and PT_OPGROW (IDETG Y); none in a fallow.
    s = land.switches
    if land.fallow:
        return False
    if land.model == "CSCRP":
        # CRP_Output opens its files on the sowing day
        return land.plant.cscer.planted and ((s.idetg != "N" and s.idetl != "0") or s.idetl == "A")
    if land.model == "CSCER":
        # CER_Output opens its files on the sowing day
        return _cscer_sown(land) and s.idetg != "N" and s.idetl != "0"
    if land.model in ("RICER", "PTSUB"):
        return s.idetg == "Y"
    return s.idetg != "N"


def _plantn_written(land: Any) -> bool:
    # CER_Output with the N balance; MZ_OPNIT (IDETG and IDETN not N), with or without it;
    # RI_OPGROW and PT_OPGROW with the N balance, whatever the switch of the N outputs.
    s = land.switches
    if land.fallow:
        return False
    if land.model in ("CSCRP", "CSCER", "RICER", "PTSUB"):
        return _plantgro_written(land) and land.iswnit == "Y"
    if land.crop_code in CRGRO_CROPS:
        return s.idetg != "N"  # OPGROW writes PlantGro, PlantC and PlantN together.
    return s.idetg != "N" and s.idetn != "N"


def _freshwt_written(land: Any) -> bool:
    # FRESHWT opens the file when the season starts, for a species with the fresh weight switch.
    # A fallow has the switch of the last crop of CROPGRO in the session: its table is empty.
    # SW_FreshWt has the switch of its own species file and asks for the growth outputs (GROUT),
    # whatever VBOSE says.
    if land.model == "SWCER":
        ceres = land.plant.mzcer
        return ceres is not None and ceres.state.iswfwt == "Y" and land.switches.idetg != "N"
    crgro = land._last_crgro if land.fallow else getattr(land.plant, "crgro", None)
    return (
        crgro is not None
        and crgro.state.pods.iswfwt == "Y"
        and land.switches.idetl not in ("N", "0")
    )


def _soilwat_written(land: Any) -> bool:  # OPWBAL
    s = land.switches
    return _water(land) and s.idetw != "N" and s.idetl != "0"


def _et_written(land: Any) -> bool:  # OPSPAM
    return _water(land) and land.switches.idetw == "Y"


def _soiltemp_written(land: Any) -> bool:  # OpStemp
    s = land.switches
    return _water(land) and s.idetw != "N" and s.idetl != "0"


def _weather_written(land: Any) -> bool:  # OPWEATH
    # WEATHR calls it to open the file, unless the season ended for want of weather to start with
    s = land.switches
    return s.idetg == "Y" and s.idetl != "0" and land.weathr.started


def _weather_csv_written(land: Any) -> bool:
    # OPWEATH opens no unit for weather.csv: a season without a date of start that runs a day
    # (`cropsimpy.core.dates.Undated`) is in it, though its lines of Weather.OUT are not (they go
    # to a file that gfortran names after the unit, fort.52).
    s = land.switches
    return s.idetg == "Y" and s.idetl != "0" and (land.weathr.started or land.das > 0)


def _soilni_written(land: Any) -> bool:  # OPSOILNI, OpN2O and OpGHG
    return _nitrogen(land) and land.switches.idetn == "Y"


def _mulch_written(land: Any) -> bool:  # OPMULCH, with the effects of the mulch on
    s = land.switches
    return _water(land) and land.mulch_effects and s.idetw == "Y" and s.idetl != "0"


def _nbalsum_written(land: Any) -> bool:  # SoilNBalSum
    s = land.switches
    return land.iswnit == "Y" and s.idetn != "N" and s.idetl not in ("0", "N")


def _mgmt_written(land: Any) -> bool:  # OpMgmt: MgmtEvent.OUT
    return land.switches.idetr == "Y"


def _mgmtops_written(land: Any) -> bool:  # OpMgmt: MgmtOps.OUT
    # The daily file is opened only when an option of irrigation, fertilizer, residues,
    # tillage or chemicals is on (DPRINT).
    return land.switches.idetr == "Y" and land.opmgmt.dprint


def _methane_written(land: Any) -> bool:  # OpMethane
    s = land.switches
    return _nitrogen(land) and s.idetl == "D" and s.idetn == "Y"


def _floodw_written(land: Any) -> bool:  # OpFlood
    return _water(land) and land.switches.idetw != "N" and land.floodwat.nbund > 0


def _floodn_written(land: Any) -> bool:  # OPFLOODN
    s = land.switches
    return land.iswnit != "N" and s.idetn != "N" and land.floodwat.nbund > 0


def _summary_written(land: Any) -> bool:  # OPSUM
    return land.switches.idets in ("A", "D", "Y")


def _warning_written(land: Any) -> bool:  # WARNING
    return land.switches.idetl != "0"


def _info_written(land: Any) -> bool:  # INFO
    return land.switches.idetl not in ("0", "N")


for _name, _attribute, _rule in (
    ("PlantGro.OUT", "daily", _plantgro_written),
    ("PlantN.OUT", "plant_n", _plantn_written),
    (
        "PlantC.OUT",
        "plant_c",
        lambda land: land.crop_code in CRGRO_CROPS and _plantgro_written(land),
    ),
    (
        "PlantNBal.OUT",
        "plant_n_balance",
        lambda land: land.crop_code in CRGRO_CROPS and _nbalsum_written(land),
    ),
    # SPAM only calls OPETPHOT with leaf photosynthesis (PHOTO = L).
    ("ETPhot.OUT", "etphot", lambda land: _etphot_written(land)),
    # CSCER reports the requested DISES switch in OVERVIEW but never calls OPPEST.
    (
        "Pest.OUT",
        "pest",
        lambda land: (
            land.model in ("CRGRO", "MZCER", "MZIXM", "SWCER", "SGCER", "WHAPS")
            and land.iswdis == "Y"
            and land.switches.idetd == "Y"
        ),
    ),
    ("FreshWt.OUT", "fresh_weight", _freshwt_written),
    ("SoilWat.OUT", "soil_water", _soilwat_written),
    ("ET.OUT", "et", _et_written),
    ("SoilTemp.OUT", "soil_temperature", _soiltemp_written),
    ("Weather.OUT", "weather", _weather_written),
    ("SoilNi.OUT", "soil_n", _soilni_written),
    ("N2O.OUT", "n2o", _soilni_written),
    ("Mulch.OUT", "mulch", _mulch_written),
    ("SoilNBalSum.OUT", "n_balance", _nbalsum_written),
    ("MgmtOps.OUT", "management", _mgmtops_written),
    ("MgmtEvent.OUT", "management_events", _mgmt_written),
    ("GHG.OUT", "ghg", _soilni_written),
    ("Methane.OUT", "methane", _methane_written),
    ("FloodW.OUT", "flood", _floodw_written),
    ("FloodN.OUT", "flood_n", _floodn_written),
    ("Summary.OUT", "summary", _summary_written),
    ("WARNING.OUT", "messages", _warning_written),
    ("INFO.OUT", "messages", _info_written),
):
    register(_name, _attribute, True, _rule)

# ----------------------------------------------------------------------------------------------
# The reports of the run (cropsimpy.core.reports): OVERVIEW.OUT, Evaluate.OUT, EnvSum.OUT and
# OUTPUT.LST. The crop model writes its part of them: CSCER writes OVERVIEW.OUT and
# Evaluate.OUT itself (CER_Output); the CERES models of OPVIEW and OPSUM, such as CERES-Maize,
# through those routines.

# The models that write Evaluate.OUT themselves (OPSUM leaves them out)
_OWN_EVALUATE = ("CSCER", "CSCRP", "CSCAS", "CSYCA")


def _overview_written(land: Any) -> bool:
    """OVERVIEW.OUT: OPVIEW opens it for IDETO = Y (not for a fallow); CER_Output also for
    VBOSE = A."""
    if land.model == "CSCRP":
        # CRP_Output, with its line of Evaluate.OUT but for IDETO = E, for a crop that was
        # never planted too
        return land.switches.ideto != "E" and _cscrp_evaluates(land)
    if land.model == "CSCER":
        return cscer_overview_written(land)  # of the CSCER block below
    return land.switches.ideto == "Y" and not land.fallow


def _opsum_model(land: Any) -> str:
    """The crop model by which OPSUM knows whether it writes the evaluation of a run.

    That of the run if it writes Summary.OUT (SUMRY = Y, A or D). OPSUM notes the model there:
    without it (SUMRY = N), that of the last run of the session with a summary, or none
    (`cropsimpy.crops.summary.Opsum`).
    """
    if land.switches.idets in ("A", "D", "Y"):
        return land.model
    return land.opsum.model[:5]


def opsum_evaluates(land: Any) -> bool:
    """Whether OPSUM writes the evaluation of a run, in the format of its outputs."""
    return land.switches.ideto in ("Y", "E") and _opsum_model(land) not in _OWN_EVALUATE


def opsum_env_summary(land: Any) -> bool:
    """Whether OPSUM writes the environmental summary of a run, in the format of its outputs:
    not for the models that do not use OPSTRESS (CSCER among them) nor for a fallow."""
    return opsum_evaluates(land) and _opsum_model(land) != "PRFRM" and not land.fallow


def _cscrp_evaluates(land: Any) -> bool:
    # CRP_Output:590 reads the measurements and writes them, with the overview, for any IDETO
    # but N; and for VBOSE = 0, which in a seasonal run leaves IDETO = N.
    return land.switches.ideto != "N" or land.switches.idetl == "0"


def _evaluate_written(land: Any) -> bool:
    """Evaluate.OUT: OPSUM writes it for IDETO = Y or E in text format; CER_Output for any
    IDETO but N, or VBOSE = A, and CRP_Output for any IDETO but N, or VBOSE = 0, in both
    formats."""
    if opsum_evaluates(land) and land.switches.fmopt == "A":
        return True
    if land.model == "CSCER":
        return cscer_evaluate_written(land)  # of the CSCER block below
    return land.model == "CSCRP" and _cscrp_evaluates(land)


def _env_summary_written(land: Any) -> bool:
    """EnvSum.OUT: OPSUM writes it for IDETO = Y or E in text format."""
    return opsum_env_summary(land) and land.switches.fmopt == "A"


def _output_list_written(land: Any) -> bool:
    """OUTPUT.LST: OPNAMES writes it at the end of the session, and deletes it for VBOSE = 0
    or N."""
    return land.switches.idetl not in ("0", "N")


register("OVERVIEW.OUT", "overview", True, _overview_written)
register("Evaluate.OUT", "evaluate", True, _evaluate_written)
register("EnvSum.OUT", "env_summary", True, _env_summary_written)
register("OUTPUT.LST", "output_list", True, _output_list_written)


# The list of the runs of a session (Utilities/RunList.for): one line per run, written when the
# run starts, whatever its switches. DSSAT deletes the file at the end of a session whose last
# run has VBOSE = 0 or N, and INFO.OUT with it.
def _run_list_written(land: Any) -> bool:
    return land.switches.idetl not in ("0", "N")


register("RunList.OUT", "run_list", True, _run_list_written)


# The reports of the soil modules (cropsimpy.soil.reports): SoilWatBal.OUT, SWBalSum.OUT,
# SoilWater.OUT, SoilNiBal.OUT, SoilNoBal.OUT, SoilCBal.OUT, SoilCBalSum.OUT, SoilOrg.OUT and
# SoilDyn.OUT. The rules are those of WBAL, OPSWBL, SoilNiBal, SoilNoPoBal, SOILCBAL,
# OpSoilOrg and OPSOILDYN. The files with a daily table are produced only when they are asked
# for; the seasonal summaries by default.
def _water_balance_written(land: Any) -> bool:
    # WBAL: no output without the water balance or without the water outputs (WAOUT).
    return land.iswwat == "Y" and land.switches.idetw != "N"


def _soil_water_written(land: Any) -> bool:
    # OPSWBL, in text format (with FMOPT = C DSSAT writes a CSV file instead).
    s = land.switches
    return land.iswwat == "Y" and s.idetw != "N" and s.idetl != "0" and s.fmopt in ("A", " ")


def _nitrogen_balance_written(land: Any) -> bool:
    # SoilNiBal and SoilNoPoBal: the N balance, the N outputs (NIOUT) and a verbosity other
    # than 0 and N.
    s = land.switches
    return land.iswnit == "Y" and s.idetn != "N" and s.idetl not in ("N", "0")


def _century_off(land: Any) -> bool:
    # CENTURY without the water balance returns at once: it calls neither SOILCBAL nor OpSoilOrg.
    return getattr(land, "mesom", "G") == "P" and land.iswwat != "Y"


def _carbon_balance_written(land: Any) -> bool:
    # SOILCBAL: the carbon outputs (CAOUT), with or without the water and N balances.
    s = land.switches
    return s.idetc != "N" and s.idetl != "0" and not _century_off(land)


def _soil_organic_written(land: Any) -> bool:
    # OpSoilOrg, in text format.
    s = land.switches
    return s.idetc == "Y" and s.fmopt in ("A", " ") and not _century_off(land)


def _soil_organic_csv_written(land: Any) -> bool:
    # OpSoilOrg, in comma-separated format (soilorg.csv)
    return land.switches.idetc == "Y" and not _century_off(land)


def _soil_dynamics_written(land: Any) -> bool:
    # OPSOILDYN: a verbosity of A or D and the water outputs; SOILDYN returns without the
    # water balance.
    s = land.switches
    return land.iswwat == "Y" and s.idetl in ("A", "D") and s.idetw == "Y"


register("SoilWatBal.OUT", "soil_water_balance", False, _water_balance_written)
register("SWBalSum.OUT", "water_balance_summary", True, _water_balance_written)
register("SoilWater.OUT", "soil_water_layers", False, _soil_water_written)
register("SoilNiBal.OUT", "inorganic_n_balance", False, _nitrogen_balance_written)
register("SoilNoBal.OUT", "organic_n_balance", False, _nitrogen_balance_written)
register("SoilCBal.OUT", "carbon_balance", False, _carbon_balance_written)
register("SoilCBalSum.OUT", "carbon_balance_summary", True, _carbon_balance_written)
register("SoilOrg.OUT", "soil_organic", False, _soil_organic_written)
register("SoilDyn.OUT", "soil_dynamics", False, _soil_dynamics_written)


# The files of the wheat and barley model, CSCER (cropsimpy.crops.cscer.output): PlantGr2.OUT,
# PlantGrf.OUT, Plantsum.OUT, Leaves.OUT, Measured.OUT, Plantres.OUT, Plantrem.OUT,
# Plantera.OUT and Plantert.OUT. The rules are those of CER_Output; it writes nothing for a
# crop that is never sown. The two daily files are produced only when they are asked for.
def _cscer_sown(land: Any) -> bool:
    cscer = getattr(land.plant, "cscer", None) if land.model == "CSCER" else None
    return cscer is not None and cscer.planted


def _cscer_daily_written(land: Any) -> bool:
    # PlantGr2.OUT and PlantGrf.OUT, opened on the sowing day with PlantGro.OUT
    if land.model == "CSCRP":
        return land.plant.cscer.planted and _plantgro_written(land)
    return land.model == "CSCER" and _plantgro_written(land)


def _cscer_plantsum_written(land: Any) -> bool:
    s = land.switches
    # CRP_Output writes its end-of-season files for a crop that was never planted too.
    sown = land.model == "CSCRP" or _cscer_sown(land)
    return sown and ((s.idets != "N" and s.idetl != "0") or s.idetl == "A")


def _cscrp_phases_written(land: Any) -> bool:
    return land.model == "CSCRP" and land.switches.idetl in ("Y", "D", "A")


def _cscer_leaves_written(land: Any) -> bool:
    if land.model == "CSCRP":
        return _cscrp_phases_written(land)
    return _cscer_sown(land) and land.switches.idetl in ("Y", "A")


def _cscer_measured_written(land: Any) -> bool:
    # Its title is written in the first run of a session, its lines when there is a FileT.
    s = land.switches
    switched = (s.idetg != "N" and s.idetl != "0") or s.idetl in ("D", "A")
    if land.model == "CSCRP":
        switched = (s.idetg != "N" or s.idetl == "A") and _cscrp_evaluates(land)
        return switched and (land.control.run == 1 or land.has_observed_daily)
    return _cscer_sown(land) and switched and (land.control.run == 1 or bool(land.observed_daily))


def _cscer_responses_written(land: Any) -> bool:
    # Plantres.OUT and Plantrem.OUT
    if land.model == "CSCRP":
        s = land.switches
        return s.idetl == "A" or (s.idetl == "D" and s.ideto != "N")
    return _cscer_sown(land) and land.switches.idetl in ("D", "A")


def _measured_responses_written(land: Any) -> bool:
    if land.model == "CSCRP" and not (
        land.observed or (land.switches.idetl == "A" and land.observed_daily)
    ):
        return False
    return _cscer_responses_written(land)


def _cscer_errors_a_written(land: Any) -> bool:
    if land.model == "CSCRP":
        return _measured_responses_written(land) and land.switches.idetl == "A"
    return _cscer_sown(land) and land.switches.idetl == "A"


def _cscer_errors_t_written(land: Any) -> bool:
    # Its heading, in the first run of a session with a FileT; never a line (see
    # cropsimpy.crops.cscer.output).
    return _cscer_errors_a_written(land) and bool(land.observed_daily) and land.control.run == 1


def dssat_deletes(land: Any) -> frozenset[str]:
    """Return the files of the runs before of a session that the run of ``land`` deletes.

    CSCER and CSCRP delete the files that their switches do not ask for, which in a session are
    those that the runs before wrote, also those of other crop models: ``CER_Output`` the daily
    files of the plant on the sowing day (``PlantN.OUT`` also without the nitrogen balance) and
    ``Leaves.OUT`` at the end of the season; ``CRP_Output`` its daily files on its first output
    day, and any other of its files at the end of the season.

    These are the files of a system whose file names tell capitals from small letters, as that
    of the official image. ``CER_Output`` also asks for ``EVALUATE.OUT``, ``MEASURED.OUT``,
    ``Plantsum.out``, ``Plantres.out``, ``Plantrem.out``, ``Plantera.out`` and ``Plantert.out``
    to be deleted, which are other files there (on Windows they are the files that DSSAT-CSM
    writes as ``Evaluate.OUT``, ``Measured.OUT``, ``Plantsum.OUT``...); and for
    ``OVERVIEW,OUT``, with a comma, which is no file of DSSAT-CSM.
    """
    cscer = getattr(land.plant, "cscer", None)
    if cscer is None:
        return frozenset()
    s = land.switches
    deleted: list[str] = []
    if cscer.planted and not _plantgro_written(land):
        deleted += ["PlantGro.OUT", "PlantN.OUT", "PlantGr2.OUT", "PlantGrf.OUT"]
    if land.model == "CSCER":
        if cscer.planted and land.iswnit != "Y":
            deleted.append("PlantN.OUT")
        if cscer.planted and s.idetl not in ("Y", "A"):
            deleted.append("Leaves.OUT")
    elif cscer.reported:
        if not _cscrp_evaluates(land):
            deleted += ["Measured.OUT", "Evaluate.OUT", "OVERVIEW.OUT"]
        elif s.ideto == "E":
            deleted.append("OVERVIEW.OUT")
        if s.idetg == "N" and s.idetl != "A":
            deleted.append("Measured.OUT")
        if not _cscer_plantsum_written(land):
            deleted.append("Plantsum.OUT")
        if not _cscrp_phases_written(land):
            deleted += ["Leaves.OUT", "Phases.OUT"]
        if not _cscer_responses_written(land):
            deleted += ["Phenols.OUT", "Plantres.OUT"]
        if not _measured_responses_written(land):
            deleted += ["Phenolm.OUT", "Plantrem.OUT"]
        if not _cscer_errors_a_written(land):
            deleted.append("Plantera.OUT")
        if not (s.idetl == "A" and land.has_observed_daily and cscer.state.fropadj <= 1):
            deleted.append("Plantert.OUT")
    return frozenset(deleted)


def session_files(land: Any, before: Collection[str]) -> frozenset[str]:
    """Return the files that exist in a session of DSSAT-CSM when the run of ``land`` ends.

    ``before`` are those that existed when it started: the run adds the files that it writes
    (`dssat_outputs`) and may delete others (`dssat_deletes`).
    """
    files = (set(before) - dssat_deletes(land)) | dssat_outputs(land)
    if land.model == "CSCRP" and land.control.run == 1 and not land.plant.cscer.planted:
        # CRP_RunInit makes the files of the session with their titles, and CRP_Output deletes
        # those of the plant that are not asked for only on its first output day.
        files |= {"PlantGro.OUT", "PlantGr2.OUT", "PlantGrf.OUT"}
        if land.iswnit != "N":
            files.add("PlantN.OUT")
    if _soilpobal_written(land) and not _century(land):
        # SoilNoPoBal calls SoilNBalSum for the phosphorus alone too (NIOUT = N), which makes its
        # file with the title before it sees that there is no line to write.
        files.add("SoilNBalSum.OUT")
    return frozenset(files)


def cscer_overview_written(land: Any) -> bool:
    """Whether CSCER writes its part of ``OVERVIEW.OUT`` (``OVVEW = Y``, or ``VBOSE = A``).

    ``CER_Output`` makes the file in the first run of a session. In a run after it opens the
    file if it exists, and without it writes to a unit that no file is open on: its lines are
    not in ``OVERVIEW.OUT``, which that run does not make. The same happens if the file is open,
    as CSCRP leaves it after a crop without maturity nor harvest: ``CER_Output`` then takes its
    own unit for that of the file.
    """
    s = land.switches
    if not (_cscer_sown(land) and (s.ideto == "Y" or s.idetl == "A")):
        return False
    if land.control.run == 1:
        return True
    return getattr(land, "overview_exists", False) and not getattr(land, "overview_open", False)


def cscer_evaluate_written(land: Any) -> bool:
    """Whether CSCER writes its line of ``Evaluate.OUT`` (``OVVEW`` not N, or ``VBOSE = A``)."""
    s = land.switches
    return _cscer_sown(land) and (s.ideto != "N" or s.idetl == "A")


# The files of the CENTURY organic matter model (cropsimpy.soil.century.outputs): SOMLITC.OUT,
# SOMLITN.OUT (OPSOMLIT_C) and SOMLIT1.OUT (SOMLITPRINT_C). CENTURY does nothing without the
# water balance. Its organic N balance is SoilNoBal.OUT, of the soil reports above.
def _century(land: Any) -> bool:
    return getattr(land, "mesom", "G") == "P" and land.iswwat == "Y"


def _somlitc_written(land: Any) -> bool:
    s = land.switches
    return _century(land) and s.idetl not in ("N", "0") and s.idetc == "Y" and s.fmopt in "A "


def _somlitn_written(land: Any) -> bool:
    s = land.switches
    return (
        _century(land)
        and s.idetl not in ("N", "0")
        and s.idetn == "Y"
        and land.iswnit == "Y"
        and s.fmopt in "A "
    )


def _somlit1_written(land: Any) -> bool:
    return _century(land) and land.switches.idetl in ("A", "D")


def _somlit_csv_written(land: Any) -> bool:
    s = land.switches
    return _century(land) and s.idetl not in ("N", "0") and s.idetn == "Y" and land.iswnit == "Y"


register("SOMLITC.OUT", "som_carbon", False, _somlitc_written)
register("SOMLITN.OUT", "som_nitrogen", False, _somlitn_written)
register("SOMLIT1.OUT", "som_layers", False, _somlit1_written)


# The files of the phosphorus model (cropsimpy.crops.plantp, cropsimpy.soil.soilpi,
# cropsimpy.soil.pbalance, cropsimpy.soil.nbalance, cropsimpy.soil.century.outputs). The
# rules are those of OpPlantP, OpSoilPi, SoilPiBal, SoilPBalSum, SoilNoPoBal, SoilPoBal_C and
# OPSOMLIT_C; DSSAT writes none of them without the phosphorus model. The potassium model
# writes SoilKi.OUT and SoilKBal.OUT, which DSSAT-CSM v4.8.6.4 never writes: it stops every
# run that asks for potassium.
def _phosphorus(land: Any) -> bool:
    return getattr(land, "iswpho", "N") != "N"


def _plantp_written(land: Any) -> bool:
    # OpPlantP: not for a fallow, with the mineral outputs (MIOUT) and a verbosity other than
    # 0 and N. PlantP.OUT in text format; PlantPBal.OUT in either.
    s = land.switches
    return _phosphorus(land) and not land.fallow and s.idetp != "N" and s.idetl not in "N0"


def _plantp_csv_written(land: Any) -> bool:
    # CsvOutPlantP adds its lines from the planting day on, and ListtofilePlantP writes no file
    # without lines: none for a crop that was never sown, whose PlantP.OUT has the heading
    return _plantp_written(land) and land.planted


def _soilpi_written(land: Any) -> bool:
    # OpSoilPi: MIOUT = Y and a verbosity other than 0. SoilPi does not call it to open the file
    # in a season without weather to start with (`Land._soilpi_seasinit`).
    s = land.switches
    return _phosphorus(land) and s.idetp == "Y" and s.idetl != "0" and land.soilpi_started


def _soilpibal_written(land: Any) -> bool:
    # SoilPiBal, which calls SoilPBalSum: MIOUT not N, a verbosity other than 0 and N
    s = land.switches
    return _phosphorus(land) and s.idetp != "N" and s.idetl not in "N0"


def _soilpobal_written(land: Any) -> bool:
    # SoilNoPoBal (the CERES organic matter, with the N balance: N_ELEMS 2), or SoilPoBal_C
    # (CENTURY), with the same switches
    return _soilpibal_written(land) and getattr(land, "n_elems", 0) > 1


def _somlitp_written(land: Any) -> bool:
    # OPSOMLIT_C, with phosphorus (N_ELEMS 2): in text also with FMOPT = C, which has no
    # comma-separated file of the organic P
    s = land.switches
    return (
        _century(land)
        and getattr(land, "n_elems", 0) > 1
        and s.idetl not in ("N", "0")
        and s.idetp == "Y"
    )


register("PlantP.OUT", "plant_p", True, lambda land: _plantp_written(land) and not _csv(land))
register("PlantPBal.OUT", "plant_p_balance", False, _plantp_written)
register("SoilPi.OUT", "soil_p", True, lambda land: _soilpi_written(land) and not _csv(land))
register(
    "SoilPiBal.OUT",
    "inorganic_p_balance",
    False,
    lambda land: _soilpibal_written(land) and land.soilpi_started,
)
register("SoilPBalSum.OUT", "p_balance_summary", True, _soilpibal_written)
register("SoilPoBal.OUT", "organic_p_balance", False, _soilpobal_written)
register("SOMLITP.OUT", "som_phosphorus", False, _somlitp_written)

register("PlantGr2.OUT", "plant_gr2", False, _cscer_daily_written)
register("PlantGrf.OUT", "plant_grf", False, _cscer_daily_written)
register("Plantsum.OUT", "plant_sum", True, _cscer_plantsum_written)
register("Leaves.OUT", "leaves", True, _cscer_leaves_written)
register("Phases.OUT", "phases", True, _cscrp_phases_written)
register("Measured.OUT", "measured", True, _cscer_measured_written)
register("Plantres.OUT", "plant_res", True, _cscer_responses_written)
register("Plantrem.OUT", "plant_rem", True, _measured_responses_written)
register(
    "Phenols.OUT",
    "phenology_simulated",
    True,
    lambda land: land.model == "CSCRP" and _cscer_responses_written(land),
)
register(
    "Phenolm.OUT",
    "phenology_measured",
    True,
    lambda land: land.model == "CSCRP" and _measured_responses_written(land),
)
register("Plantera.OUT", "plant_errors_a", True, _cscer_errors_a_written)
register("Plantert.OUT", "plant_errors_t", True, _cscer_errors_t_written)


# ----------------------------------------------------------------------------------------------
# The comma-separated files (FMOPT = C; cropsimpy.io.csvout). DSSAT writes them instead of the
# text files of the same routines (CSCER writes both), and Version.OUT instead of Summary.OUT.
# A result holds what a file is made of: the records of its text file (`CSV_SOURCES`, which a
# simulation produces when the file is asked for) and the values that only the
# comma-separated file holds (SimulationResult.csv_values), which a simulation computes only
# when the file is asked for. The rules are those of the routines that write them, with the
# format of the switches; DSSAT writes a file at the end of the session, from the lines of
# every run, and the files of the crop for the crop model of the last run only.


def _csv(land: Any) -> bool:
    return land.switches.fmopt == "C"


# The comma-separated files of the crop. The routine that writes a text file of the crop adds
# the lines of its run to a list of its own (csvoutput.f90), and CsvOutputs writes, when the
# session ends, the lists of the crop model of its last run: those that have a line. IXIM runs
# in MZ_CERES, so its lines go with those of CERES-Maize (MZ_OPGROW, MZ_OPNIT), as those of
# CERES-Sorghum do, and OPSUM keeps the evaluation of every model that does not write its
# own. CsvOutputs has no lists for IXIM, CSCRP and NWheat, and of CERES-Rice only its
# plantgro.csv (the calls for its plantn.csv and its evaluate.csv are commented out). So a run
# of IXIM writes no file of the crop, and a session of IXIM and then CERES-Maize has the
# lines of both in its plantgro.csv, and the evaluation of both in its evaluate.csv.
CSV_CROP_FILES = (
    "plantgro.csv",
    "plantn.csv",
    "plantc.csv",
    "plantgr2.csv",
    "plantgrf.csv",
    "evaluate.csv",
)
# The comma-separated files that SUBSTOR-Potato writes by itself, day by day, and not through a
# list: PT_OPGROW opens them when a season starts and writes a header for each one. On a file
# system that tells capitals from small letters they are other files than the plantgro.csv and
# the plantn.csv of CsvOutputs, which has a list for PTSUB that no routine adds a line to.
# OUTPUT.LST does not name them, because OUTPUT.CDE does not.
POTATO_CSV_FILES = ("PlantGro.csv", "PlantN.csv")
# The list that the routines of a crop model add their lines to: file -> crop model -> list
# (evaluate.csv: `csv_crop_list`)
CSV_LIST_OF_MODEL: dict[str, dict[str, str]] = {
    "plantgro.csv": {
        "CRGRO": "CRGRO",
        "CSCER": "CSCER",
        "MZCER": "MZCER",
        "SGCER": "MZCER",
        "MZIXM": "MZCER",
        "SWCER": "MZCER",
        "RICER": "RICER",
    },
    "plantn.csv": {
        "CRGRO": "CRGRO",
        "CSCER": "CSCER",
        "MZCER": "MZCER",
        "SGCER": "MZCER",
        "MZIXM": "MZCER",
        "SWCER": "MZCER",
    },
    "plantc.csv": {"CRGRO": "CRGRO"},
    "plantgr2.csv": {"CSCER": "CSCER"},
    "plantgrf.csv": {"CSCER": "CSCER"},
}
# The lists that CsvOutputs writes for the crop model of the last run of the session:
# crop model -> file -> list
CSV_CROP_LISTS: dict[str, dict[str, str]] = {
    "CRGRO": {
        "plantgro.csv": "CRGRO",
        "plantn.csv": "CRGRO",
        "plantc.csv": "CRGRO",
        "evaluate.csv": "OPSUM",
    },
    "CSCER": {
        "plantgro.csv": "CSCER",
        "plantn.csv": "CSCER",
        "plantgr2.csv": "CSCER",
        "plantgrf.csv": "CSCER",
        "evaluate.csv": "CSCER",
    },
    "MZCER": {"plantgro.csv": "MZCER", "plantn.csv": "MZCER", "evaluate.csv": "OPSUM"},
    "SGCER": {"plantgro.csv": "MZCER", "plantn.csv": "MZCER", "evaluate.csv": "OPSUM"},
    "RICER": {"plantgro.csv": "RICER"},
}


def csv_crop_list(land: Any, name: str) -> frozenset[str]:
    """Return the lists that the run of ``land`` adds its lines of a file of the crop to.

    ``name`` is one of `CSV_CROP_FILES`. None: the run adds no line (its output switches, or a
    crop model whose routines have no such file). Two: a run of CSCER without summary, whose
    evaluation CSCER and OPSUM both write (`cropsimpy.crops.summary.Opsum`).
    """
    if not _csv(land):
        return frozenset()
    model, s = land.model, land.switches
    if name == "evaluate.csv":
        # CER_Output (CsvOutEvalCsCer), and OPSUM (CsvOutEvOpsum) for the models whose
        # Evaluate.OUT it writes; the other models that write theirs (CSCRP) have no list
        own = model == "CSCER" and cscer_evaluate_written(land)
        lists = {"CSCER": own, "OPSUM": opsum_evaluates(land)}
        return frozenset(fed for fed, written in lists.items() if written)
    fed = CSV_LIST_OF_MODEL[name].get(model)
    if fed is None:
        return frozenset()
    if model == "CSCER":
        # CER_Output: CsvOut, CsvOutPlGr2, CsvOutPlGrf, and CsvOutPlNCsCer with the N balance
        written = _cscer_daily_written(land) and (name != "plantn.csv" or land.iswnit == "Y")
    elif not land.plant_tables:
        # A crop that was never sown: its text files have a heading, and the lists no line
        written = False
    elif name == "plantc.csv":  # OPGROW of CROPGRO (CsvOutPlCCrGro)
        written = land.crop_code in CRGRO_CROPS and _plantgro_written(land)
    elif name == "plantn.csv" and land.crop_code not in CRGRO_CROPS:  # MZ_OPNIT (CsvOutPlNMzCer)
        written = "plant_n" in land.plant_tables and s.idetg != "N" and s.idetn != "N"
    else:
        # MZ_OPGROW (CsvOut_mzcer), RI_OPGROW (CsvOut_RICER), and OPGROW of CROPGRO (CsvOut and,
        # with its plantgro.csv, CsvOutPlNCrGro), which writes none for a fallow
        written = _plantgro_written(land)
    return frozenset({fed}) if written else frozenset()


def _csv_crop_rule(name: str) -> Callable[[Any], bool]:
    """The rule of a file of the crop: the run adds lines to a list that CsvOutputs writes for
    its crop model (the file of a session that ends with this run: `csv_crop_files`)."""

    def written(land: Any) -> bool:
        return CSV_CROP_LISTS.get(land.model, {}).get(name) in csv_crop_list(land, name)

    return written


def _etphot_written(land: Any) -> bool:
    # SPAM calls ETPHOT, which calls OPETPHOT, only for the leaf photosynthesis.
    return (
        land.crop_code in CRGRO_CROPS
        and land.switches.idetc == "Y"
        and getattr(land, "etphot", None) is not None
    )


def _csv_env_summary_written(land: Any) -> bool:  # OPSUM (CsvOutEnvSum)
    return _csv(land) and opsum_env_summary(land)


def _csv_rule(rule: Callable[[Any], bool]) -> Callable[[Any], bool]:
    """The rule of a comma-separated file that its routine writes instead of a text file."""

    def written(land: Any) -> bool:
        return _csv(land) and rule(land)

    return written


def _csv_potato_rule(rule: Callable[[Any], bool]) -> Callable[[Any], bool]:
    """The rule of one of `POTATO_CSV_FILES`, which PT_OPGROW writes."""
    return _csv_rule(lambda land: land.model == "PTSUB" and rule(land))


def _text_rule(
    rule: Callable[[Any], bool], cscer: bool = False, rice: bool = False
) -> Callable[[Any], bool]:
    """The rule of a text file that its routine writes only in text format (``FMOPT = A``).

    ``cscer``: CSCER, CSCRP and WHAPS keep the text reports in CSV mode. ``rice``: CERES-Rice
    keeps this one (``RI_OPGROW`` writes ``PlantN.OUT`` whatever the format).
    """

    def written(land: Any) -> bool:
        return rule(land) and (
            not _csv(land)
            or (cscer and land.model in ("CSCER", "WHAPS", "CSCRP"))
            or (rice and land.model == "RICER")
        )

    return written


for _name, _attribute, _rule in (
    ("plantgro.csv", "daily", _csv_crop_rule("plantgro.csv")),
    ("plantn.csv", "plant_n", _csv_crop_rule("plantn.csv")),
    ("PlantGro.csv", "daily", _csv_potato_rule(_plantgro_written)),
    ("PlantN.csv", "plant_n", _csv_potato_rule(_plantn_written)),
    ("plantgr2.csv", "plant_gr2", _csv_crop_rule("plantgr2.csv")),
    ("plantgrf.csv", "plant_grf", _csv_crop_rule("plantgrf.csv")),
    ("evaluate.csv", "evaluate", _csv_crop_rule("evaluate.csv")),
    ("soilwat.csv", "soil_water", _csv_rule(_soilwat_written)),
    ("soiltemp.csv", "soil_temperature", _csv_rule(_soiltemp_written)),
    ("et.csv", "et", _csv_rule(_et_written)),
    ("soilni.csv", "soil_n", _csv_rule(_soilni_written)),
    ("weather.csv", "weather", _csv_rule(_weather_csv_written)),
    ("summary.csv", "summary", _csv_rule(_summary_written)),
    ("EnvSum.csv", "env_summary", _csv_env_summary_written),
    ("soilorg.csv", "soil_organic", _csv_rule(_soil_organic_csv_written)),
    ("mulch.csv", "mulch", _csv_rule(_mulch_written)),
    ("n2o.csv", "n2o", _csv_rule(_soilni_written)),
    # OPSOMLIT_C writes both files with its N file, whatever the carbon outputs (CAOUT)
    ("somlitc.csv", "som_carbon", _csv_rule(_somlit_csv_written)),
    ("somlitn.csv", "som_nitrogen", _csv_rule(_somlit_csv_written)),
    # OpPlantP and OpSoilPi (CsvOutPlantP, CsvOutSoilPi)
    ("plantp.csv", "plant_p", _csv_rule(_plantp_csv_written)),
    ("soilpi.csv", "soil_p", _csv_rule(_soilpi_written)),
    # OPGROW of CROPGRO (CsvOutPlCCrGro) and OPETPHOT (CsvOutETPhot)
    ("plantc.csv", "plant_c", _csv_crop_rule("plantc.csv")),
    # (which a fallow with leaf photosynthesis also calls, on its last day)
    (
        "etphot.csv",
        "etphot",
        lambda land: _csv(land) and (_etphot_written(land) or land.leaf_fallow_line),
    ),
    # OPSUM writes the version and the date of the run there instead of Summary.OUT's header.
    ("Version.OUT", "summary", _csv_rule(_summary_written)),
):
    register(_name, _attribute, False, _rule)
# The text files that their routines write only in text format
for _name in (
    "SoilWat.OUT", "ET.OUT", "SoilTemp.OUT", "Weather.OUT", "SoilNi.OUT", "N2O.OUT", "Mulch.OUT",
    "Summary.OUT",
):  # fmt: skip
    _file = OUTPUT_FILES[_name]
    if _file.written is not None:
        register(_name, _file.attribute, _file.default, _text_rule(_file.written))
for _name in ("PlantC.OUT", "ETPhot.OUT"):  # OPGROW of CROPGRO and OPETPHOT
    _file = OUTPUT_FILES[_name]
    if _file.written is not None:
        register(_name, _file.attribute, _file.default, _text_rule(_file.written))
for _name in ("PlantGro.OUT", "PlantN.OUT"):  # MZ_OPGROW and MZ_OPNIT; CER_Output writes both
    _file = OUTPUT_FILES[_name]
    if _file.written is not None:
        _rice = _name == "PlantN.OUT"
        _kept = _text_rule(_file.written, cscer=True, rice=_rice)
        register(_name, _file.attribute, _file.default, _kept)

# The text file whose records a comma-separated file is made of
CSV_SOURCES = {
    "plantgro.csv": "PlantGro.OUT",
    "plantn.csv": "PlantN.OUT",
    "PlantGro.csv": "PlantGro.OUT",
    "PlantN.csv": "PlantN.OUT",
    "plantgr2.csv": "PlantGr2.OUT",
    "plantgrf.csv": "PlantGrf.OUT",
    "evaluate.csv": "Evaluate.OUT",
    "soilwat.csv": "SoilWat.OUT",
    "soiltemp.csv": "SoilTemp.OUT",
    "et.csv": "ET.OUT",
    "soilni.csv": "SoilNi.OUT",
    "weather.csv": "Weather.OUT",
    "summary.csv": "Summary.OUT",
    "EnvSum.csv": "EnvSum.OUT",
    "soilorg.csv": "SoilOrg.OUT",
    "mulch.csv": "Mulch.OUT",
    "n2o.csv": "N2O.OUT",
    "somlitc.csv": "SOMLITC.OUT",
    "somlitn.csv": "SOMLITN.OUT",
    "plantp.csv": "PlantP.OUT",
    "soilpi.csv": "SoilPi.OUT",
    "plantc.csv": "PlantC.OUT",
    "etphot.csv": "ETPhot.OUT",
}


def with_csv_sources(outputs: frozenset[str]) -> frozenset[str]:
    """Add to the files to produce the text files whose records the comma-separated ones need."""
    sources = [CSV_SOURCES[name] for name in outputs if name in CSV_SOURCES]
    return outputs | frozenset(sources) if sources else outputs


def wants_csv(outputs: Collection[str]) -> bool:
    """Whether the files to produce include a comma-separated one."""
    return any(name in CSV_SOURCES for name in outputs)


def default_outputs() -> frozenset[str]:
    """Return the files that a simulation produces when it is not asked for others."""
    return frozenset(name for name, file in OUTPUT_FILES.items() if file.default)


def selected(outputs: Collection[str] | None) -> frozenset[str]:
    """Return the files to produce: those named, or the default ones for ``None``.

    A comma-separated file brings the text file whose records it is made of
    (`CSV_SOURCES`). Raises ``ValueError`` for a name that is not an output file of
    `OUTPUT_FILES`.
    """
    if outputs is None:
        return default_outputs()
    if isinstance(outputs, str):
        outputs = [outputs]
    unknown = [name for name in outputs if name not in OUTPUT_FILES]
    if unknown:
        raise ValueError(f"not an output file that cropsimpy produces: {', '.join(unknown)}")
    return with_csv_sources(frozenset(outputs))


def dssat_outputs(land: Any) -> frozenset[str]:
    """Return the files that DSSAT-CSM writes for the run of ``land``, by its output switches.

    ``land`` is a `cropsimpy.core.simulation.Land`. Files whose rule is not known are left out.
    """
    return frozenset(
        name
        for name, file in OUTPUT_FILES.items()
        if file.written is not None and file.written(land)
    )


def csv_crop_files(land: Any, lists: set[tuple[str, str]]) -> frozenset[str]:
    """Return the comma-separated files of the crop of a session that ends with a run.

    ``land`` is the `cropsimpy.core.simulation.Land` of that run and ``lists`` the lists that
    got a line in the runs of the session before it (file, list: `csv_crop_list`), to which
    those of this run are added. DSSAT-CSM writes these files when the session ends, from the
    lists of the crop model of the last run (`CSV_CROP_LISTS`): a session of maize that ends
    with a fallow (CROPGRO) has an ``evaluate.csv``, with the lines of the maize, and no
    ``plantgro.csv``; one of wheat and then soybean has the ``plantgro.csv`` of the soybean
    and no ``plantgr2.csv``; one of IXIM and then CERES-Maize has the lines of both in its
    ``plantgro.csv``, and ends with IXIM it has no file of the crop. ``LAND`` calls
    ``CsvOutputs`` only when the last run has ``FMOPT = C``: a session that ends with a run
    of text files has none, and the lists keep their lines for a later run that has it.
    """
    for name in CSV_CROP_FILES:
        lists.update((name, fed) for fed in csv_crop_list(land, name))
    if not _csv(land):
        return frozenset()
    return frozenset(
        name for name, fed in CSV_CROP_LISTS.get(land.model, {}).items() if (name, fed) in lists
    )
