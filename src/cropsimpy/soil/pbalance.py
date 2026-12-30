"""The balances of the phosphorus of the soil (DSSAT-CSM ``SoilPiBal`` and ``SoilPBalSum``).

``SoilPiBal`` writes the balance of the inorganic P of the soil (``SoilPiBal.OUT``): with the
verbosity of the outputs (``VBOSE``) ``A`` or ``D``, a daily table of the stable, active and
labile P, of what was added (fertilizer, mineralization) and removed (uptake by the plant,
immobilization) and of the balance of the day and its sum; at the end of the season the
seasonal balance. DSSAT-CSM writes it with the phosphorus model, the outputs of the
minerals (``MIOUT``) and a verbosity that is not ``0`` or ``N``.

``SoilPBalSum`` writes a line a run to ``SoilPBalSum.OUT`` with the P of the soil: the organic
P that the CENTURY model reports (``SoilPoBal_C``, `cropsimpy.soil.century.outputs`) and the
inorganic P that ``SoilPiBal`` reports. The routine writes a line when it has been called
twice in a phase, once by each: in the first run of a session the initial state too (``INIT``).
With the CERES organic matter only ``SoilPiBal`` calls it, and a line is written at the end
of the season, with the inorganic P alone.

The balance of the P of the plant is in `cropsimpy.crops.plantp` (``PlantPBal.OUT``) and that
of the organic P of the CERES model in `cropsimpy.soil.nbalance` (``SoilPoBal.OUT``).

Fortran source: ``Soil/Inorganic_P/SoilPiBal.for`` and ``Soil/SoilUtilities/SoilPBalSum.for``.
"""

from collections.abc import Sequence
from typing import Any

from cropsimpy.core.dates import incdat, yr_doy
from cropsimpy.core.fortran import f_fmt, i_fmt, tab
from cropsimpy.core.precision import add as real_sum
from cropsimpy.core.precision import rounded as r32
from cropsimpy.soil.formats import filex_name, report_text


class SoilPBalSum:
    """The seasonal P balance of the soil, a line a run (``SoilPBalSum.OUT``).

    What the routine keeps from one call to the next (its state, its additions and its
    count of calls) goes on from one run of a session to the next, as in DSSAT-CSM. Each run
    takes the lines written during it from `lines`.
    """

    def __init__(self) -> None:
        self.state = [0.0] * 6  # SP0D, S1PTD, S23PTD, LPTD, PIAD (index 0 not used)
        self.add = [0.0] * 5  # HRPH, RESPC, PICM, SNPTC
        self.sub = 0.0  # PUPC
        self.miner = [0.0] * 3  # PMNC, PIMC
        self.bal = [0.0] * 3  # The balances of the organic and of the inorganic P
        self.count = 0
        self.lines: list[dict[str, Any]] = []

    def call(
        self,
        phase: str,
        control: Any,
        *,
        amtfer: float | None = None,
        balance: float | None = None,
        cumimmob: float | None = None,
        cumminer: float | None = None,
        cumpuptake: float | None = None,
        cumresp: float | None = None,
        cumsenp: float | None = None,
        harvresp: float | None = None,
        surface: float | None = None,
        spiprof: tuple[float, float, float] | None = None,
        tlitp: float | None = None,
        tsom1p: float | None = None,
        tsom23p: float | None = None,
    ) -> None:
        """Take what a routine reports (``phase`` ``SEASINIT`` or ``SEASEND``).

        The arguments are the optional ones of the routine: ``surface`` is the P of the litter
        and of the microbes on the surface (``LITE(0,P) + SOM1E(0,P)``) and ``spiprof`` the
        active, labile and stable inorganic P of the profile. ``control`` is the control
        variable of the run.
        """
        if surface is not None:
            self.state[1] = surface
            if balance is not None:
                self.bal[1] = balance
        if tsom1p is not None:
            self.state[2] = tsom1p
        if tsom23p is not None:
            self.state[3] = tsom23p
        if tlitp is not None:
            self.state[4] = tlitp
        if harvresp is not None:
            self.add[1] = harvresp
        if cumresp is not None:
            self.add[2] = cumresp
        if cumsenp is not None:
            self.add[4] = cumsenp
        if spiprof is not None:
            self.state[5] = r32(r32(spiprof[0] + spiprof[1]) + spiprof[2])
            if balance is not None:
                self.bal[2] = balance
        if amtfer is not None:
            self.add[3] = amtfer
        if cumpuptake is not None:
            self.sub = cumpuptake
        if cumminer is not None:
            self.miner[1] = cumminer
        if cumimmob is not None:
            self.miner[2] = cumimmob

        if phase == "SEASINIT":
            if control.run == 1:
                self.count = self.count + 1
                if self.count == 2:
                    self.lines.append(self._row(control, "INIT", final=False))
                    self.count = 0
        elif phase == "SEASEND":
            self.count = self.count + 1
            if self.count == 2:
                self.lines.append(self._row(control, control.trtnum, final=True))
                self.count = 0

    def _row(self, control: Any, tn: Any, final: bool) -> dict[str, Any]:
        row: dict[str, Any] = {
            "Run": control.run,
            "FILEX": filex_name(control.filex),
            "TN": tn,
            "SP0D": self.state[1],
            "S1PTD": self.state[2],
            "S23PTD": self.state[3],
            "LPTD": self.state[4],
            "PIAD": self.state[5],
        }
        if final:
            row.update(
                {
                    "HRPH": self.add[1],
                    "RESPC": self.add[2],
                    "PICM": self.add[3],
                    "SNPTC": self.add[4],
                    "PUPC": self.sub,
                    "PMNC": self.miner[1],
                    "PIMC": self.miner[2],
                    "SEASBAL": r32(self.bal[1] + self.bal[2]),
                }
            )
        return row


class SoilPiBal:
    """The balance of the inorganic P of the soil (``SoilPiBal.OUT``): one method per phase.

    ``daily`` is true when DSSAT-CSM writes the daily table (``VBOSE`` ``A`` or ``D``).
    ``summary`` is the `SoilPBalSum` of the session, which the routine reports to.
    """

    def __init__(self, daily: bool, summary: SoilPBalSum | None) -> None:
        self.daily_table = daily
        self.summary = summary
        self.daily: list[dict[str, float]] = []
        self.spiactprof_i = self.spilabprof_i = self.spistaprof_i = 0.0
        self.tsoilp_i = 0.0
        self.tminer = self.timmob = 0.0
        self.cumpuptake = 0.0
        self.cumminer = self.cumimmob = 0.0
        self.cumbal = self.daybal = 0.0
        self.amtfery = 0.0
        self.wpupyest = 0.0
        self.tsoilpy = 0.0
        self.amtfertoday = 0.0
        self.wtpuptoday = 0.0

    def seasinit(self, pi: Any, yrdoy: int, control: Any) -> None:
        """Start the season, after the integration of ``SoilPi`` (``SEASINIT``).

        ``pi`` is the `cropsimpy.soil.soilpi.SoilPi`; ``yrdoy`` the date of the control
        variable then (the start of the run).
        """
        self.spiactprof_i = pi.spiactprof
        self.spilabprof_i = pi.spilabprof
        self.spistaprof_i = pi.spistaprof
        self.tsoilp_i = r32(r32(pi.spiactprof + pi.spilabprof) + pi.spistaprof)
        self.tminer = 0.0
        self.timmob = 0.0
        self.cumpuptake = 0.0
        self.cumminer = 0.0
        self.cumimmob = 0.0
        self.cumbal = 0.0
        self.daily = []
        if self.daily_table:
            self.amtfery = 0.0
            self.wpupyest = 0.0
            self.tsoilpy = self.tsoilp_i
            self.amtfertoday = 0.0
            self.wtpuptoday = 0.0
            self.cumbal = 0.0
            self.daybal = 0.0
            # The initial conditions are dated the day before the season starts.
            year, doy = yr_doy(incdat(yrdoy, -1))
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": 0,
                    "PSTAD": pi.spistaprof,
                    "PACTD": pi.spiactprof,
                    "PLABD": pi.spilabprof,
                    "PAPD": self.amtfertoday,
                    "PMND": self.tminer,
                    "PUPD": self.wtpuptoday,
                    "PIMD": self.timmob,
                    "DBAL": self.daybal,
                    "CBAL": self.cumbal,
                }
            )
        if self.summary is not None:
            self.summary.call(
                "SEASINIT",
                control,
                spiprof=(pi.spiactprof, pi.spilabprof, pi.spistaprof),
            )

    def output(
        self,
        pi: Any,
        amtfer: float,
        puptake: Sequence[float],
        imm_p: Sequence[float],
        mnr_p: Sequence[float],
        yrdoy: int,
        das: int,
    ) -> None:
        """Add today's values (``OUTPUT``): the P uptake, mineralization and immobilization."""
        nlayr = pi.soilprop.nlayr
        self.wtpuptoday = 0.0
        for layer in range(1, nlayr + 1):
            self.wtpuptoday = r32(self.wtpuptoday + puptake[layer])
        self.cumpuptake = r32(self.cumpuptake + self.wtpuptoday)
        self.tminer = mnr_p[0]
        self.timmob = imm_p[0]
        for layer in range(1, nlayr + 1):
            self.tminer = r32(self.tminer + mnr_p[layer])
            self.timmob = r32(self.timmob + imm_p[layer])
        self.cumminer = r32(self.cumminer + self.tminer)
        self.cumimmob = r32(self.cumimmob + self.timmob)
        if self.daily_table:
            self.amtfertoday = r32(amtfer - self.amtfery)
            addtoday = r32(self.amtfertoday + self.tminer)
            subtoday = r32(self.wpupyest + self.timmob)
            tsoilp = r32(r32(pi.spiactprof + pi.spilabprof) + pi.spistaprof)
            self.daybal = real_sum(tsoilp, -self.tsoilpy, -addtoday, subtoday)
            self.cumbal = r32(self.cumbal + self.daybal)
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "PSTAD": pi.spistaprof,
                    "PACTD": pi.spiactprof,
                    "PLABD": pi.spilabprof,
                    "PAPD": self.amtfertoday,
                    "PMND": self.tminer,
                    "PUPD": self.wtpuptoday,
                    "PIMD": self.timmob,
                    "DBAL": self.daybal,
                    "CBAL": self.cumbal,
                }
            )
            self.amtfery = amtfer
            self.tsoilpy = tsoilp
            self.wpupyest = self.wtpuptoday

    def seasend(self, pi: Any, amtfer: float, yrsim: int, yrdoy: int, control: Any) -> str:
        """Return the seasonal report of ``SoilPiBal.OUT`` (``SEASEND``).

        The uptake of the last day is not in the balance: the soil has not lost it yet.
        """
        tallpi = r32(r32(self.tsoilp_i + amtfer) + self.cumminer)
        self.cumpuptake = r32(self.cumpuptake - self.wtpuptoday)
        tallp = real_sum(
            pi.spiactprof, pi.spilabprof, pi.spistaprof, self.cumpuptake, self.cumimmob
        )
        yr1, doy1 = yr_doy(yrsim)
        yr2, doy2 = yr_doy(yrdoy)

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!   " + label, 48) + f_fmt(initial, 10, 3), 68) + f_fmt(final, 10, 3)

        def initial_only(label: str, value: float) -> str:
            return tab("!   " + label, 48) + f_fmt(value, 10, 3)

        def final_only(label: str, value: float) -> str:
            return tab("!   " + label, 68) + f_fmt(value, 10, 3)

        rule = tab(tab("!   ", 48) + "  --------", 68) + "  --------"
        initial_total = r32(r32(self.spistaprof_i + self.spiactprof_i) + self.spilabprof_i)
        final_total = r32(r32(pi.spistaprof + pi.spiactprof) + pi.spilabprof)
        balance = r32(tallp - tallpi)
        lines = [
            "",
            "",
            tab(tab("!", 42) + "INITIAL Year/Doy", 64) + "FINAL Year/Doy",
            tab(tab("!", 49) + i_fmt(yr1, 5) + "/" + i_fmt(doy1, 3, 3), 69)
            + i_fmt(yr2, 5)
            + "/"
            + i_fmt(doy2, 3, 3),
            tab("!SOIL P BALANCE", 49) + "-----------kg P/ha-----------",
            "",
            "",
            "!  SOIL INORGANIC P",
            both("Stable soil P", self.spistaprof_i, pi.spistaprof),
            both("Active soil P", self.spiactprof_i, pi.spiactprof),
            both("Labile soil P", self.spilabprof_i, pi.spilabprof),
            rule,
            both("Total Inorganic P in Soil", initial_total, final_total),
            "",
            "!  ADDITIONS AND REMOVALS:",
            initial_only("Fertilizer P", amtfer),
            initial_only("Mineralized P", self.cumminer),
            final_only("Immobilized P", self.cumimmob),
            final_only("P Uptake From Soil", self.cumpuptake),
            rule,
            tab(tab("!  TOTAL soil inorganic P BALANCE", 48) + f_fmt(tallpi, 10, 3), 68)
            + f_fmt(tallp, 10, 3),
            tab("!      Difference:", 68) + f_fmt(balance, 10, 3),
        ]
        if self.summary is not None:
            self.summary.call(
                "SEASEND",
                control,
                amtfer=amtfer,
                balance=balance,
                cumpuptake=self.cumpuptake,
                spiprof=(pi.spiactprof, pi.spilabprof, pi.spistaprof),
            )
        return report_text(lines)
