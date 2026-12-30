"""The reports of the soil modules that the simulation driver asks for.

The soil modules of DSSAT-CSM write, besides their daily files, the balances of the water, of
the inorganic and organic nitrogen and of the carbon of the soil, with their seasonal reports,
the daily water limits and bulk density of the layers, the soil organic matter and the soil
properties that tillage and the organic matter change. `SoilReports` gathers them for
`cropsimpy.core.simulation.Land`, which calls it in its ``SEASINIT``, ``OUTPUT`` and
``SEASEND`` phases; it works out only the files that the simulation is asked for.

| File              | Field of the result      | Routine       | Module                     |
| ----------------- | ------------------------ | ------------- | -------------------------- |
| `SoilWatBal.OUT`  | `soil_water_balance`     | `Wbal`        | `cropsimpy.soil.wbal`      |
| `SWBalSum.OUT`    | `water_balance_summary`  | `Wbal`        | `cropsimpy.soil.wbal`      |
| `SoilWater.OUT`   | `soil_water_layers`      | `OPSWBL`      | `cropsimpy.soil.watbal`    |
| `SoilNiBal.OUT`   | `inorganic_n_balance`    | `SoilNiBal`   | `cropsimpy.soil.nbalance`  |
| `SoilNoBal.OUT`   | `organic_n_balance`      | `SoilNoPoBal` | `cropsimpy.soil.nbalance`  |
| `SoilCBal.OUT`    | `carbon_balance`         | `SOILCBAL`    | `cropsimpy.soil.cbalance`  |
| `SoilCBalSum.OUT` | `carbon_balance_summary` | `SOILCBAL`    | `cropsimpy.soil.cbalance`  |
| `SoilOrg.OUT`     | `soil_organic`           | `OpSoilOrg`   | `cropsimpy.soil.organic`   |
| `SoilDyn.OUT`     | `soil_dynamics`          | `OPSOILDYN`   | `cropsimpy.soil.soildyn`   |
| `SOMLITC.OUT`     | `som_carbon`             | `OPSOMLIT_C`  | `cropsimpy.soil.century`   |
| `SOMLITN.OUT`     | `som_nitrogen`           | `OPSOMLIT_C`  | `cropsimpy.soil.century`   |
| `SOMLIT1.OUT`     | `som_layers`             | `SOMLITPRINT_C` | `cropsimpy.soil.century` |

With the CENTURY organic matter model (``MESOM = P``) ``SoilNoBal.OUT`` is the report of
``SoilNoBal_C`` (`cropsimpy.soil.century.outputs.SoilNoBalC`, whose daily table has other
columns), and the three files of CENTURY are added; without the water balance CENTURY does
nothing, and calls neither ``OpSoilOrg`` nor ``SOILCBAL``.

The balance reports (``SoilWatBal.OUT``, ``SoilNiBal.OUT``, ``SoilNoBal.OUT``,
``SoilCBal.OUT``) are dictionaries with the daily table (``"daily"``, a list of records keyed
by DSSAT's column codes; empty when the verbosity of the outputs, ``VBOSE``, leaves it out of
the file) and the seasonal report (``"season"``, its lines as DSSAT-CSM writes them, from the
first to the last that is not blank). The summaries (``SWBalSum.OUT``, ``SoilCBalSum.OUT``)
are the values of their line, keyed by its column codes.

Fortran source: the calls of the output routines in ``Soil/SoilWater/WATBAL.for``,
``Soil/CERES_OrganicMatter/SoilOrg.for``, ``Soil/CENTURY_OrganicMatter/CENTURY.for``,
``Soil/Inorganic_N/SOILNI.for`` and ``Soil/SoilUtilities/SOILDYN.for``.
"""

from typing import Any

from cropsimpy.core.dates import incdat
from cropsimpy.soil.cbalance import SoilCBal
from cropsimpy.soil.century.outputs import (
    somlitc_line,
    somlitc_reals,
    somlitn_line,
    somlitprint_output,
)
from cropsimpy.soil.nbalance import SoilNiBal, SoilNoPoBal, SoilPoBal
from cropsimpy.soil.pbalance import SoilPiBal
from cropsimpy.soil.wbal import Wbal


class SoilReports:
    """The reports of the soil modules of a season: one method per phase.

    Created in the ``SEASINIT`` phase of the driver, once the soil modules have started the
    season; ``land`` is the `cropsimpy.core.simulation.Land` and ``result`` its
    `cropsimpy.core.simulation.SimulationResult`.
    """

    def __init__(self, land: Any, result: Any) -> None:
        switches = land.switches
        idetl = switches.idetl
        self.frop = switches.frop
        daily = idetl in ("A", "D")
        water = land.iswwat == "Y"
        nitrogen = land.soilni is not None and land.soilorg is not None
        wants = land.wants
        self.watbal_report = wants("SoilWatBal.OUT")
        self.watbal_summary = wants("SWBalSum.OUT")
        self.wbal = Wbal(daily and self.watbal_report, land.watbal.meinf) if water else None
        if self.wbal is not None and not (self.watbal_report or self.watbal_summary):
            self.wbal = None
        self.soil_water_layers = water and wants("SoilWater.OUT")
        self.soilnibal = SoilNiBal(daily) if nitrogen and wants("SoilNiBal.OUT") else None
        century = getattr(land, "century", None)
        self.century = century
        # CENTURY's organic N balance is SoilNoBal_C, which the driver keeps (land.soilnobal_c)
        self.soilnobal_c = century is not None and nitrogen and wants("SoilNoBal.OUT")
        self.soilnobal = (
            SoilNoPoBal(daily) if nitrogen and century is None and wants("SoilNoBal.OUT") else None
        )
        # Without the water balance CENTURY returns at once: no SOILCBAL and no OpSoilOrg.
        century_off = century is not None and not water
        self.carbon_report = wants("SoilCBal.OUT") and not century_off
        self.carbon_summary = wants("SoilCBalSum.OUT") and not century_off
        self.soilcbal = (
            # CENTURY calls the methane module before SOILCBAL in its OUTPUT phase
            SoilCBal(
                idetl == "D" and self.carbon_report,
                self.frop,
                century is not None,
                land.soilcbal_totalc,
            )
            if self.carbon_report or self.carbon_summary
            else None
        )
        self.soil_organic = wants("SoilOrg.OUT") and not century_off
        self.som_carbon = century is not None and water and wants("SOMLITC.OUT")
        self.som_nitrogen = century is not None and nitrogen and wants("SOMLITN.OUT")
        # The real values of somlitc.csv that SOMLITC.OUT rounds (land.csv_values)
        self.som_carbon_csv = self.som_carbon and wants("somlitc.csv")
        self.som_layers = century is not None and water and wants("SOMLIT1.OUT")
        self.soil_dynamics = water and wants("SoilDyn.OUT")
        # The balances of the phosphorus: SoilPiBal (and the SoilPBalSum it reports to) and
        # the P part of SoilNoPoBal, with the phosphorus model, the outputs of the minerals
        # (MIOUT) and a verbosity other than 0 and N
        p_reports = land.iswpho != "N" and switches.idetp != "N" and idetl not in ("N", "0")
        self.p_summary = land.pbalsum_memory if p_reports and wants("SoilPBalSum.OUT") else None
        self.soilpibal_wanted = wants("SoilPiBal.OUT")
        self.soilpibal = (
            SoilPiBal(daily and self.soilpibal_wanted, self.p_summary)
            if p_reports and (self.soilpibal_wanted or self.p_summary is not None)
            else None
        )
        self.soilpobal = (
            SoilPoBal(daily)
            if p_reports and land.n_elems > 1 and century is None and wants("SoilPoBal.OUT")
            else None
        )
        self.som_phosphorus = century is not None and p_reports and wants("SOMLITP.OUT")
        self.soilpobal_c = None
        if (
            p_reports
            and century is not None
            and land.n_elems > 1
            and (wants("SoilPoBal.OUT") or self.p_summary is not None)
        ):
            from cropsimpy.soil.century.outputs import SoilPoBalC

            self.soilpobal_c = SoilPoBalC(
                daily and wants("SoilPoBal.OUT"),
                land.pbalsum_memory,
                # Match SoilNoBalC. HARVRES depends on the Fortran switches,
                # independently of which reports the Python caller requested.
                switches.idetc != "N" and idetl != "0",
            )
        self.p_summary_start = len(land.pbalsum_memory.lines)
        self._seasinit(land, result)

    def _seasinit(self, land: Any, result: Any) -> None:
        control = land.control
        yrsim = land.yrsim
        soilorg = land.soilorg
        mulch = land.mulch
        # HARVRES as the soil modules see it when the season starts: the residues that the
        # crop of the run before left (the organic matter module has them in a sequence).
        if self.century is not None:
            harvres, harvres_n = soilorg.harvres.reswt, soilorg.harvres.rese
        elif control.carries_over:
            harvres, harvres_n = soilorg.harvres, soilorg.harvres_n
        else:
            harvres, harvres_n = land.plant.harvres, land.plant.harvres_n
        if self.soilcbal is not None:
            self.soilcbal.seasinit(soilorg, land.methane, yrsim, control, harvres)
        if self.soil_organic and (not control.sequence or control.run == 1):
            # The initial conditions are dated the day before the season starts.
            result.soil_organic.append(
                soilorg.daily_output(
                    land.omplace.omadata.cumreswt,
                    land.omplace.omadata.cumresn,
                    incdat(yrsim, -1),
                    0,
                    land.omplace.omadata.cumresp,
                )
            )
        if self.soilnobal is not None:
            self.soilnobal.seasinit(soilorg, mulch, yrsim, 0, control.carries_over, harvres_n)
            result.organic_n_balance = {"daily": self.soilnobal.daily, "season": ""}
        if self.soilnobal_c:
            result.organic_n_balance = {"daily": land.soilnobal_c.daily, "season": ""}
        if self.soilpobal_c is not None:
            self.soilpobal_c.seasinit(soilorg, yrsim)
            if land.wants("SoilPoBal.OUT"):
                result.organic_p_balance = {"daily": self.soilpobal_c.daily, "season": ""}
        if self.soilpobal is not None:
            harvres_p = soilorg.harvres_p if control.carries_over else land.plant.harvres_p
            self.soilpobal.seasinit(soilorg, mulch, yrsim, 0, control.carries_over, harvres_p)
            result.organic_p_balance = {"daily": self.soilpobal.daily, "season": ""}
        if self.soilpibal is not None and land.soilpi_started:
            # SoilPiBal, which SoilPi calls at the end of its SEASINIT
            self.soilpibal.seasinit(land.soilpi, yrsim, control)
            land.soilpibal_memory = self.soilpibal
            if self.soilpibal_wanted:
                result.inorganic_p_balance = {"daily": self.soilpibal.daily, "season": ""}
        elif self.soilpibal is not None and land.soilpibal_memory is not None:
            # The season ended before SoilPi started: SoilPiBal still has the sums of the last
            # season that started it.
            self.soilpibal = land.soilpibal_memory
            self.soilpibal.summary = self.p_summary
        # OPSOMLIT_C: the initial conditions, dated the day before the season starts. The
        # routine sets DOPRINT to leave them out of the runs of a sequence after the first,
        # but does not look at it in that phase: they are in every run.
        self._somlit(land.soilorg, land.omplace.omadata, land.yrdoy, 0, result)
        if self.soilnibal is not None:
            self.soilnibal.seasinit(land.soilni, yrsim, 0)
            result.inorganic_n_balance = {"daily": self.soilnibal.daily, "season": ""}
        if self.wbal is not None:
            watbal = land.watbal
            self.wbal.seasinit(
                yrsim,
                0,
                watbal.initial_water_for_balance(),
                land.floodwat.flood,
                watbal.snow,
                mulch.mulchwat,
                mulch.mulchevap,
            )
            if self.watbal_report:
                result.soil_water_balance = {"daily": self.wbal.daily, "season": ""}
        if self.soilcbal is not None and self.carbon_report:
            result.carbon_balance = {"daily": self.soilcbal.daily, "season": ""}

    def output(self, land: Any, result: Any) -> None:
        """Add today's values (the ``OUTPUT`` phase of the soil modules)."""
        yrdoy, das = land.yrdoy, land.das
        if self.soil_dynamics:
            record = land.soildyn.daily_output(yrdoy, das, self.frop)
            if record is not None:
                result.soil_dynamics.append(record)
        if self.soil_water_layers and das % self.frop == 0:
            result.soil_water_layers.append(land.watbal.layer_output(yrdoy, das))
        if self.wbal is not None:
            watbal = land.watbal
            floodwat = land.floodwat
            mulch = land.mulch
            spam = land.spam
            self.wbal.output(
                yrdoy,
                das,
                watbal.tsw,
                floodwat.flood,
                watbal.snow,
                mulch.mulchwat,
                mulch.mulchevap,
                mulch.newmulchwat,
                land.irramt,
                land.weathr.rain_written,
                watbal.netlatflow,
                watbal.drain,
                watbal.runoff,
                floodwat.frunoff,
                spam.es,
                spam.ep,
                floodwat.ef,
                watbal.tiledrain.tdfd,
            )
        soilorg = land.soilorg
        omadata = land.omplace.omadata
        if self.soilpobal_c is not None:
            self.soilpobal_c.output(soilorg, omadata.cumresp, yrdoy, das, land.senesce_cumresp)
        if self.soilcbal is not None:
            self.soilcbal.output(
                soilorg, land.methane, omadata.reswt, land.plant.senesce, yrdoy, das
            )
        if self.soil_organic and das % self.frop == 0:
            result.soil_organic.append(
                soilorg.daily_output(omadata.cumreswt, omadata.cumresn, yrdoy, das, omadata.cumresp)
            )
        if self.som_layers:
            # SOMLITPRINT_C writes every day, whatever FROPT
            soilorg.somlit1.append(somlitprint_output(soilorg, yrdoy))
        if das % self.frop == 0:
            self._somlit(soilorg, omadata, yrdoy, das, result)
        if self.soilnobal is not None:
            self.soilnobal.output(soilorg, land.mulch, omadata.cumresn, yrdoy, das)
        if self.soilpobal is not None:
            self.soilpobal.output(
                soilorg, land.mulch, omadata.cumresp, land.senesce_cumresp, yrdoy, das
            )
        if self.soilnibal is not None:
            fertdata = land.fertdata
            self.soilnibal.output(land.soilni, fertdata.amtfer, fertdata.unreleasedn, yrdoy, das)
        if self.soilpibal is not None and land.opsoilpi is not None:
            self.soilpibal.output(
                land.soilpi, land.fertdata.amtfer_p, land.plant.puptake, soilorg.imm_p,
                soilorg.mnr_p, yrdoy, das,
            )  # fmt: skip

    def _somlit(self, soilorg: Any, omadata: Any, yrdoy: int, das: int, result: Any) -> None:
        """Add a line of ``SOMLITC.OUT`` and of ``SOMLITN.OUT`` (``OPSOMLIT_C``)."""
        if self.som_carbon:
            result.som_carbon.append(somlitc_line(soilorg, omadata.cumreswt, yrdoy, das))
        if self.som_carbon_csv:
            result.csv_values.setdefault("somlitc.csv", []).append(somlitc_reals(soilorg))
        if self.som_nitrogen:
            result.som_nitrogen.append(somlitn_line(soilorg, omadata.cumresn, yrdoy, das))
        if self.som_phosphorus:
            from cropsimpy.soil.century.outputs import somlitp_line

            result.som_phosphorus.append(somlitp_line(soilorg, omadata.cumresp, yrdoy, das))

    def seasend(self, land: Any, result: Any) -> None:
        """Write the seasonal reports (the ``SEASEND`` phase of the soil modules)."""
        control = land.control
        yrsim, yrdoy, das = land.yrsim, land.yrdoy, land.das
        soilorg = land.soilorg
        omadata = land.omplace.omadata
        if self.soilpobal_c is not None:
            text = self.soilpobal_c.seasend(
                soilorg, omadata.cumresp, land.plant.senesce_p, yrsim, yrdoy, land.senesce_cumresp
            )
            if land.wants("SoilPoBal.OUT"):
                result.organic_p_balance["season"] = text
        if self.soilcbal is not None:
            text, summary = self.soilcbal.seasend(soilorg, land.methane, omadata.cumreswt, control)
            land.soilcbal_totalc = self.soilcbal.totalc
            if self.carbon_report:
                result.carbon_balance["season"] = text
            if self.carbon_summary:
                result.carbon_balance_summary = summary
        if self.soil_organic and das % self.frop != 0:
            # The last day, if the frequency of the outputs left it out (OpSoilOrg)
            result.soil_organic.append(
                soilorg.daily_output(omadata.cumreswt, omadata.cumresn, yrdoy, das, omadata.cumresp)
            )
        if das % self.frop != 0:
            # OPSOMLIT_C: the last day, if the frequency of the outputs left it out
            self._somlit(soilorg, omadata, yrdoy, das, result)
        if self.som_layers:
            result.som_layers = "\n".join(soilorg.somlit1)
        if self.soilnobal_c:
            result.organic_n_balance["season"] = land.soilnobal_c_report
        if self.soilnobal is not None:
            result.organic_n_balance["season"] = self.soilnobal.seasend(
                soilorg, land.mulch, omadata.cumresn, land.plant.senesce_n, yrsim, yrdoy
            )
        if self.soilpobal is not None:
            result.organic_p_balance["season"] = self.soilpobal.seasend(
                soilorg, land.mulch, omadata.cumresp, land.senesce_cumresp,
                land.plant.senesce_p, yrsim, yrdoy,
            )  # fmt: skip
        if self.soilnibal is not None:
            fertdata = land.fertdata
            result.inorganic_n_balance["season"] = self.soilnibal.seasend(
                land.soilni, fertdata.amtfer, fertdata.unreleasedn, yrsim, yrdoy
            )
        if self.soilpibal is not None and land.opsoilpi is not None:
            text = self.soilpibal.seasend(
                land.soilpi, land.fertdata.amtfer_p, yrsim, yrdoy, control
            )
            if self.soilpibal_wanted and land.soilpi_started:
                # Without its SEASINIT the routine writes to a unit that it has closed: the
                # report does not reach SoilPiBal.OUT.
                result.inorganic_p_balance["season"] = text
        if self.p_summary is not None:
            result.p_balance_summary = self.p_summary.lines[self.p_summary_start :]
        if self.wbal is not None:
            watbal = land.watbal
            floodwat = land.floodwat
            spam = land.spam
            mulch = land.mulch
            text, wbalan = self.wbal.seasend(
                yrsim,
                yrdoy,
                watbal.tsw,
                floodwat.flood,
                watbal.snow,
                mulch.mulchwat,
                land.irrig.toteffirr,
                watbal.crain,
                watbal.tdrain,
                watbal.tiledrain.tdfc,
                watbal.trunof,
                spam.ces,
                spam.cep,
                spam.ceo,
                floodwat.nbund,
                floodwat.cef,
                floodwat.totbundro,
            )
            if self.watbal_report:
                result.soil_water_balance["season"] = text
            if self.watbal_summary:
                result.water_balance_summary = self.wbal.summary(
                    control.run,
                    control.filex,
                    control.trtnum,
                    control.crop,
                    watbal.tsw,
                    mulch.mulchwat,
                    floodwat.flood,
                    watbal.snow,
                    watbal.crain,
                    land.irrig.toteffirr,
                    spam.cevap,
                    spam.cep,
                    watbal.trunof,
                    watbal.tdrain,
                    watbal.tiledrain.tdfc,
                    wbalan,
                )
