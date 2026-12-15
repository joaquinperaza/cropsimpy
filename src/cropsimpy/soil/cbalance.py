"""The carbon balance of the soil and of the surface residues (DSSAT-CSM ``SOILCBAL``).

DSSAT-CSM checks the carbon of the soil organic matter, of the fresh residues of the soil and
of the surface and of the methane stored in the soil against what was added to them (organic
matter applied, plant matter senesced, the harvest residues of a previous crop) and what left
them (CO2 and methane emitted, methane leached and consumed). ``SoilCBal.OUT`` has, with a
verbosity of the outputs (``VBOSE``) of ``D``, a daily table of the state of yesterday and of
today, of what came and went and of the balance of the day and its sum, and at the end of the
season a report of the seasonal balance. ``SoilCBalSum.OUT`` holds the seasonal balance on one
line. DSSAT-CSM writes both with the carbon outputs (``CAOUT``) and a verbosity that is not
``0``, with or without the water and nitrogen balances.

The balance is the residual of single-precision sums of some 80 000 kg C/ha: it is zero but
for their rounding. Without the nitrogen balance the methane module is not simulated: its
values are -99 on the first day and zero afterwards, but for the methane emitted, which stays
-99, and the balances are off by them, as in DSSAT-CSM.

Fortran source: ``Soil/SoilUtilities/SoilCBal.for`` (``SOILCBAL``), which
``Soil/CERES_OrganicMatter/SoilOrg.for`` calls before the methane module in its ``SEASINIT``,
``OUTPUT`` and ``SEASEND`` phases.
"""

from collections.abc import Sequence
from typing import Any

from cropsimpy.core.control import Control
from cropsimpy.core.dates import incyd, yr_doy
from cropsimpy.core.fortran import NL, f_fmt, i_fmt, tab
from cropsimpy.soil.formats import filex_name, report_text
from cropsimpy.soil.methane import Methane
from cropsimpy.soil.organic import SoilOrg

_CH4_NAMES = (
    "co2emission",
    "ch4emission",
    "ch4leaching",
    "ch4consumption",
    "ch4stored",
    "cumco2emission",
    "cumch4emission",
    "cumch4leaching",
    "cumch4consumpt",
)


class SoilCBal:
    """The reports of the soil carbon balance: one method per phase.

    ``daily`` is true when DSSAT-CSM writes the daily table of ``SoilCBal.OUT`` (``VBOSE``,
    ``IDETL``, is ``D``) and ``frop`` is the frequency of the daily outputs, days.
    """

    def __init__(self, daily: bool, frop: int = 1, methane_first: bool = False) -> None:
        self.daily_table = daily
        self.frop = frop
        # The methane module writes its variables before SOILCBAL (CENTURY), not after
        # (the CERES organic matter module)
        self.methane_first = methane_first
        self.daily: list[dict[str, float]] = []  # The daily table of SoilCBal.OUT
        self.yr = self.doy = 0  # The last date the daily part worked out
        self.initialyr = self.initialdoy = 0
        self.sncldy = self.sncsdy = 0.0  # Senesced C of yesterday, surface and soil, kg/ha
        self.ch4stored_init = self.ch4stored_y = 0.0
        self.harvctot = 0.0  # C of the harvest residues of the previous crop, kg/ha
        self.thrc0d = self.thrc1d = 0.0  # ... on the surface and in the soil
        self.somc0t_init = self.somct_init = 0.0  # Humus C, surface and soil, kg/ha
        self.lc0d_init = self.lctd_init = 0.0  # Fresh organic C, surface and soil, kg/ha
        self.totalc_init = 0.0
        self.somc0t_y = self.somct_y = self.lc0d_y = self.lctd_y = 0.0
        self.totalcy = 0.0
        self.totalc = 0.0  # Organic C of the soil and the surface, kg/ha
        self.cumbal = 0.0  # Sum of the daily balances, kg C/ha
        self.outputs = 0  # Days written by the methane module since the season started

    def _ch4(self, methane: Methane) -> dict[str, float]:
        """Return the values of the methane module that SOILCBAL sees (``CH4_data``).

        Without the nitrogen balance the methane module sets them to -99 when the season
        starts, and its output phase, which comes after SOILCBAL, sets them from variables of
        its own that it never computes: zero, but for the methane emitted, which it set to
        -99 too.
        """
        values = {name: getattr(methane, name) for name in _CH4_NAMES}
        if methane.iswnit == "N" and (self.outputs > 0 or self.methane_first):
            values = dict.fromkeys(_CH4_NAMES, 0.0)
            values["cumch4emission"] = -99.0
        return values

    def seasinit(
        self,
        soilorg: SoilOrg,
        methane: Methane,
        yrdoy: int,
        control: Control | None = None,
        harvres: Sequence[float] = (),
    ) -> None:
        """Start a season (``SEASINIT``), with the organic matter as it is initialized.

        In a run of a sequence after its first the soil holds the harvest residues of the
        previous crop (``harvres``, kg/ha, index 0 the surface) and the methane stored.
        """
        control = control if control is not None else Control()
        self.sncldy = 0.0
        self.sncsdy = 0.0
        self.outputs = 0
        if control.run == 1 or not control.sequence:
            # A single season has no harvest residue.
            harvres = [0.0] * (NL + 1)
            self.ch4stored_init = 0.0
            self.ch4stored_y = 0.0
        else:
            self.ch4stored_init = methane.ch4stored
            self.ch4stored_y = methane.ch4stored
        # The harvest residue of the previous crop is already in the soil: it is reported
        # apart from the initial values.
        harvctot = 0.0
        for value in harvres:
            harvctot = harvctot + value
        self.harvctot = harvctot * 0.4
        self.thrc0d = harvres[0] * 0.4  # Surface
        self.thrc1d = self.harvctot - self.thrc0d  # Soil

        ssomc0 = soilorg.ssomc[0]
        litc0 = soilorg.litc[0]
        self.somc0t_init = ssomc0
        self.somct_init = soilorg.tsomc
        self.lc0d_init = litc0 - self.thrc0d
        self.lctd_init = soilorg.tlitc - self.thrc1d
        self.totalc_init = (
            ssomc0 + soilorg.tsomc + litc0 + soilorg.tlitc + self.ch4stored_init - self.harvctot
        )
        self.somc0t_y = self.somc0t_init
        self.somct_y = self.somct_init
        self.lc0d_y = self.lc0d_init
        self.lctd_y = self.lctd_init
        self.totalcy = self.totalc_init
        self.cumbal = 0.0
        self.yr, self.doy = yr_doy(incyd(yrdoy, -1))
        self.initialyr = self.yr
        self.initialdoy = self.doy
        self.daily = []

    def output(
        self,
        soilorg: SoilOrg,
        methane: Methane,
        reswt: Sequence[float],
        senesce: Sequence[float],
        yrdoy: int,
        das: int,
    ) -> None:
        """Add today's balance (``OUTPUT``), and today's line when DSSAT-CSM writes one.

        ``reswt`` is the organic matter applied today and ``senesce`` the plant matter
        senesced today, kg/ha (index 0 the surface).
        """
        ch4 = self._ch4(methane)
        total = 0.0
        for value in reswt:
            total = total + value
        resc0d = reswt[0] * 0.4
        resc1d = total * 0.4 - resc0d
        total = 0.0
        for value in senesce:
            total = total + value
        sncld = senesce[0] * 0.4
        sncsd = total * 0.4 - sncld

        ssomc0 = soilorg.ssomc[0]
        litc0 = soilorg.litc[0]
        self.totalc = ssomc0 + soilorg.tsomc + litc0 + soilorg.tlitc + ch4["ch4stored"]
        totaladd = resc0d + resc1d + self.sncldy + self.sncsdy + self.thrc0d + self.thrc1d
        totalsub = (
            ch4["co2emission"] + ch4["ch4emission"] + ch4["ch4leaching"] + ch4["ch4consumption"]
        )
        daybal = self.totalc - self.totalcy - totaladd + totalsub
        self.cumbal = self.cumbal + daybal

        if self.daily_table:
            self.yr, self.doy = yr_doy(yrdoy)
            if das % self.frop == 0:
                self.daily.append(
                    {
                        "YEAR": self.yr,
                        "DOY": self.doy,
                        "DAS": das,
                        "SOMC0Ti": self.somc0t_y,
                        "SOMCTi": self.somct_y,
                        "LC0Di": self.lc0d_y,
                        "LCTDi": self.lctd_y,
                        "CH4STDi": self.ch4stored_y,
                        "SOMC0T": ssomc0,
                        "SOMCT": soilorg.tsomc,
                        "LC0D": litc0,
                        "LCTD": soilorg.tlitc,
                        "CH4STD": ch4["ch4stored"],
                        "RESC0D": resc0d,
                        "RESC1D": resc1d,
                        "SNCLD": sncld,
                        "SNCSD": sncsd,
                        "THRC0D": self.thrc0d,
                        "THRC1D": self.thrc1d,
                        "CO2ED": ch4["co2emission"],
                        "CH4ED": ch4["ch4emission"],
                        "CH4LCD": ch4["ch4leaching"],
                        "CH4COD": ch4["ch4consumption"],
                        "DAYBAL": daybal,
                        "CUMBAL": self.cumbal,
                    }
                )

        self.somc0t_y = ssomc0
        self.somct_y = soilorg.tsomc
        self.lc0d_y = litc0
        self.lctd_y = soilorg.tlitc
        self.totalcy = self.totalc
        self.sncldy = sncld
        self.sncsdy = sncsd
        self.ch4stored_y = ch4["ch4stored"]
        # The harvest residue goes to the soil on the first day only.
        self.thrc0d = 0.0
        self.thrc1d = 0.0
        # The methane module writes its variables after SOILCBAL every day.
        self.outputs = self.outputs + 1

    def seasend(
        self,
        soilorg: SoilOrg,
        methane: Methane,
        cumreswt: float,
        control: Control | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Return the seasonal report of ``SoilCBal.OUT`` and the line of ``SoilCBalSum.OUT``.

        ``cumreswt`` is the organic matter applied in the season, kg/ha. The final date of the
        report is the last day that the daily part worked out: with a verbosity other than
        ``D`` it is the initial date, as in DSSAT-CSM.
        """
        control = control if control is not None else Control()
        ch4 = self._ch4(methane)
        cumresc = cumreswt * 0.4
        # The senescence of the last day is not in the balance: it goes to the harvest residue.
        cumsenc = soilorg.cumsenwt * 0.4
        totaladd = cumresc + cumsenc + self.harvctot
        totalsub = (
            ch4["cumco2emission"]
            + ch4["cumch4emission"]
            + ch4["cumch4leaching"]
            + ch4["cumch4consumpt"]
        )
        totbal = self.totalc - self.totalc_init - totaladd + totalsub
        ssomc0 = soilorg.ssomc[0]
        litc0 = soilorg.litc[0]

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!" + label, 40) + f_fmt(initial, 18, 2), 60) + f_fmt(final, 18, 2)

        def addition(label: str, value: float) -> str:
            return tab("!" + label, 40) + f_fmt(value, 18, 2)

        def removal(label: str, value: float) -> str:
            return tab("!" + label, 60) + f_fmt(value, 18, 2)

        lines = [
            "",
            tab(tab("! SOIL C BALANCE", 50) + " Initial", 70) + "   Final",
            tab(tab("! all units in kg[C]/ha", 50) + "Year/DOY", 70) + "Year/DOY",
            tab(
                tab("!", 50) + i_fmt(self.initialyr, 4) + "-" + i_fmt(self.initialdoy, 3, 3),
                70,
            )
            + i_fmt(self.yr, 4)
            + "-"
            + i_fmt(self.doy, 3, 3),
            "! SOIL & SURFACE ORGANIC C",
            both("   Soil Organic C", self.somct_init, soilorg.tsomc),
            both("   Surface Organic C ", self.somc0t_init, ssomc0),
            both("   Soil Litter C", self.lctd_init, soilorg.tlitc),
            both("   Surface Litter C", self.lc0d_init, litc0),
            both("   Soil methane C stored", self.ch4stored_init, ch4["ch4stored"]),
            tab(tab("!", 50) + "--------", 70) + "--------",
            both(" TOTAL C in Soil and Surface Layers", self.totalc_init, self.totalc),
            "",
            tab(tab("! ADDITIONS & REMOVALS:", 49) + "Additions", 70) + "Removals",
            addition("   Harvest residues from prev crop", self.harvctot),
            addition("   Organic matter applications", cumresc),
            addition("   Senesced plant tissue", cumsenc),
            removal("   CO2-C losses", ch4["cumco2emission"]),
            removal(
                "   CH4-C losses",
                ch4["cumch4emission"] + ch4["cumch4leaching"] + ch4["cumch4consumpt"],
            ),
            "",
            "! SOIL C BALANCE",
            "!   =      FinalC -    InitialC - Additions +  Removals",
            tab(
                "!   ="
                + f_fmt(self.totalc, 12, 2)
                + " -"
                + f_fmt(self.totalc_init, 12, 2)
                + " -"
                + f_fmt(totaladd, 10, 2)
                + " +"
                + f_fmt(totalsub, 10, 2)
                + " =",
                60,
            )
            + f_fmt(totbal, 18, 3),
            "",
        ]
        num = control.rotnum if control.rnmode == "Q" else control.trtnum
        summary: dict[str, Any] = {
            "Run": control.run,
            "FILEX": filex_name(control.filex),
            "TN": num,
            "CR": control.crop,
            "SC0Di": self.somc0t_init,
            "SOMCTi": self.somct_init,
            "LC0Di": self.lc0d_init,
            "LCTDi": self.lctd_init,
            "CH4STDi": self.ch4stored_init,
            "SC0D": ssomc0,
            "SOMCT": soilorg.tsomc,
            "LC0D": litc0,
            "LCTD": soilorg.tlitc,
            "CH4STD": ch4["ch4stored"],
            "OMAC": cumresc,
            "SENCC": cumsenc,
            "HRCH": self.harvctot,
            "CO2EC": ch4["cumco2emission"],
            "CH4EC": ch4["cumch4emission"],
            "CH4LCC": ch4["cumch4leaching"],
            "CH4COC": ch4["cumch4consumpt"],
            "CUMBAL": self.cumbal,
        }
        # The initial amount of carbon for the next season of a sequence.
        self.somc0t_init = ssomc0
        self.somct_init = soilorg.tsomc
        self.lc0d_init = litc0
        self.lctd_init = soilorg.tlitc
        self.totalc_init = ssomc0 + soilorg.tsomc + litc0 + soilorg.tlitc
        self.totalcy = self.totalc_init
        self.cumbal = 0.0
        return report_text(lines), summary
