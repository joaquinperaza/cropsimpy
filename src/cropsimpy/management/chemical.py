"""Chemical applications (DSSAT-CSM ``Chemical``).

With the chemical option of the simulation controls (``CHEM = Y``) the input module checks the
chemical applications of the treatment and the management module reads them. They change
nothing: DSSAT-CSM v4.8.6.4 has no chemical module, only a routine that reads the
applications ("Dummy chemical application routine ... Will be replaced by a functioning module
in upcoming versions"). This module does the same: it checks the applications as the input
module does and keeps the first ten, which is what ``Chemical`` reads.

Fortran source: ``Management/CHEMICAL.for`` (``Chemical``), its calls in
``Management/MgmtOps.for`` and, for what the input module does with the chemical level of the
experiment, ``InputModule/IPCHEM.for``. The date shifts of seasonal and sequence runs are not
translated.
"""

from dataclasses import dataclass

from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, to_yrdoy, weather_century
from cropsimpy.management.experiment import Chemicals

NCHEM_READ = 10  # Applications that Chemical reads


@dataclass
class ChemicalApplication:
    """An application as ``Chemical`` keeps it."""

    cdate: int  # Date, YRDOY
    chcod: str  # Chemical material, code
    chamt: float  # Amount, kg/ha
    chmet: str  # Application method, code
    chdep: float  # Depth, cm
    cht: str  # Targets, code


class Chemical:
    """The chemical applications of a run (the ``SEASINIT`` phase)."""

    def __init__(
        self,
        level: Chemicals | None,
        iswche: str,
        yrsim: int,
        section: bool,
        first_weather_date: int = -99,
    ) -> None:
        """Check and keep the applications of the treatment.

        ``level`` is the chemical level of the treatment, if it has one, ``iswche`` the
        chemical option, ``yrsim`` the start of the simulation and ``section`` whether the
        experiment has a section of chemical applications at all: with the option on, the
        input module stops when it has none, whatever the level. ``first_weather_date`` gives
        the century of the dates (`cropsimpy.core.dates.weather_century`).
        """
        self.applications: list[ChemicalApplication] = []
        self.iswche = iswche
        if iswche != "Y":
            return
        if not section:
            raise ValueError(
                "the chemical option (CHEM = Y) needs a section of chemical applications"
            )
        for application in level.applications if level is not None else []:
            # IPCHEM
            if application.cdate is None:
                raise ValueError("a chemical application has no date")
            cdate = weather_century(to_yrdoy(application.cdate), first_weather_date)
            if cdate < yrsim:
                raise ValueError("a chemical application is dated before the simulation starts")
            chamt = -99.0 if application.chamt is None else application.chamt
            if chamt < 0.0 or chamt > 9999999.0:
                raise ValueError(f"the amount of a chemical application is not valid: {chamt}")
            chcod = (application.chcod or "").strip()
            try:
                ichcod = int(chcod[2:5])
            except ValueError:
                ichcod = 0
            if ichcod <= 0 or ichcod >= 999:
                raise ValueError(f"chemical code {chcod!r} is not valid")
            self.applications.append(
                ChemicalApplication(
                    cdate,
                    chcod,
                    chamt,
                    (application.chme or "").strip(),
                    0.0 if application.chdep is None else application.chdep,
                    (application.cht or "").strip(),
                )
            )
        # Chemical reads at most ten of them.
        del self.applications[NCHEM_READ:]

    def move_dates(self, control: Control) -> None:
        """Move the dates to a run of a sequence or to the season of a seasonal run.

        ``Chemical``'s ``SEASINIT`` phase: by the years of the sequence (``CONTROL % YRDIF``)
        in a sequence run, and by a year a season in the seasons after the first of a seasonal
        run. DSSAT-CSM moves them, and does nothing else with them.
        """
        for application in self.applications:
            if control.rnmode == "Q":
                application.cdate = add_years(application.cdate, control.yrdif)
            if control.multi > 1:
                application.cdate = add_years(application.cdate, control.multi - 1)

    @property
    def nchem(self) -> int:
        """Number of applications read."""
        return len(self.applications)
