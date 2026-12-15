"""What every module knows about the run being simulated (``ControlType``).

DSSAT-CSM keeps the run mode, the number of the run and of the season, the start of the
simulation and the day being simulated in a constructed variable that every module reads
(``CONTROL``, put and got through ``ModuleData``). Many modules look at it to decide what a new
season or a new run re-initializes: a sequence (run mode ``Q``) carries the soil from one crop
to the next, a seasonal run (``NYERS`` > 1) shifts the dates of the operations by a year each
season. `Control` is that variable.

Fortran source: ``Utilities/ModuleDefs.for`` (``ControlType``) and ``CSM_Main/CSM.for``, which
sets it.
"""

from dataclasses import dataclass

# Run modes (CSM_Main/CSM.for):
#   A  all the treatments of an experiment file, one after the other
#   B  batch: the treatments a batch file lists
#   C  command line: one treatment
#   E  sensitivity analysis (a batch file)
#   G  GENCALC, the genetic coefficient calculator, from the command line
#   I  interactive
#   L  gene-based model (locus), from a batch file
#   N  seasonal analysis: the treatments of a batch file, over several years
#   Q  sequence analysis: the rotation of a batch file
#   S  spatial analysis (a batch file)
#   T  GENCALC from a batch file
#   Y  yield forecast
RUN_MODES = "ABCDEFGILNQSTY"


@dataclass
class Control:
    """The control variable of DSSAT-CSM: the run, the season and the day being simulated.

    The driver updates it as the simulation goes; the modules read it.
    """

    rnmode: str = "C"  # run mode (see RUN_MODES)
    run: int = 1  # number of the run in the session, from 1; each season of a seasonal run is one
    repno: int = 1  # replication of a sequence, or member of the ensemble of a yield forecast
    rotnum: int = 0  # rotation component of a sequence (the R column of the treatments)
    trtnum: int = 1  # treatment number
    multi: int = 1  # season of a seasonal run: 1 for the first or a single season (0 in Y)
    nyrs: int = 1  # number of seasons, or of members of a forecast (NYERS)
    endyrs: int = 1  # seasons (members of a forecast) done, counting the current one
    yrdif: int = 0  # years that the dates of the operations of a sequence are moved by
    yrsim: int = -99  # start of the simulation, YYYYDDD
    yrdoy: int = 0  # day being simulated, YYYYDDD
    das: int = 0  # days after the start of the simulation
    crop: str = ""  # crop code of the run, e.g. "WH"
    model: str = ""  # crop model of the run, e.g. "CSCER048"
    filex: str = ""  # name of the experiment file
    errcode: int = 0  # error code: a run that DSSAT ends early
    cropstatus: int = -99  # status of the crop at the end of the season
    fodat: int = 0  # forecast date of a yield forecast (FODAT), YYYYDDD; -99 if missing

    @property
    def sequence(self) -> bool:
        """True in a sequence or farm run (``INDEX('FQ', RNMODE) > 0``)."""
        return self.rnmode in ("F", "Q")

    @property
    def carries_over(self) -> bool:
        """True in a run of a sequence after its first: the soil goes on from the run before.

        That is DSSAT's ``INDEX('FQ', RNMODE) > 0 .AND. RUN > 1``.
        """
        return self.rnmode in ("F", "Q") and self.run > 1
