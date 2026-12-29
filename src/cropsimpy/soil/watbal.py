"""The soil water balance (DSSAT-CSM ``WATBAL``).

Every day the module works out how much of the rain, the snow melt and the irrigation runs off
and how much infiltrates, how the water drains through the profile and how it moves between
layers that are not equally wet. The evaporation from the soil and the uptake by the roots are
computed by the soil-plant-atmosphere module; all the changes are added to the water content
of the layers in the ``INTEGR`` phase. On the day of a tillage operation the water of the
tilled layers is mixed.

A field with bunds (`cropsimpy.management.flood`) has no runoff: the rain, the irrigation and
the flood water infiltrate as far as the soil takes them, and what it does not take stays in
the flood. A puddled field fills its layers to saturation from the top and drains only at the
percolation rate of the puddled soil; its runoff is not computed and keeps the value of the
last day that it was. Under flood water the water table is not kept (its lateral flow and its
changes of the layers stay those of the last day without a flood, and are added again every
day), and no water rises from below.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/WATBAL.for`` (``WATBAL``, ``SUMSW``), ``WBSUM`` and ``IPWBAL``
of ``Soil/SoilWater/WBSUBS.for``, the daily values that ``Soil/SoilWater/OPWBAL.for`` writes
to ``SoilWat.OUT`` and those that ``Soil/SoilWater/OPSWBL.for`` writes to ``SoilWater.OUT``.
The water table is in `cropsimpy.soil.watertable`, the tile drains in
`cropsimpy.soil.tiledrain` and the reports of the water balance (``Wbal``) in
`cropsimpy.soil.wbal`.
"""

from collections.abc import Sequence
from datetime import date

from cropsimpy.core.dates import to_yrdoy, yr_doy
from cropsimpy.core.fortran import NL, anint, as_written, f_fmt, single
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import crop_real, soil_kernel
from cropsimpy.core.precision import rounded as r32
from cropsimpy.management.flood import FloodWat
from cropsimpy.management.tillage import TillVals
from cropsimpy.soil.infil import infil
from cropsimpy.soil.mulch import Mulch, MulchWater
from cropsimpy.soil.rnoff import rnoff
from cropsimpy.soil.satflo import satflo
from cropsimpy.soil.snow import snowfall
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.soilmixing import soilmixing
from cropsimpy.soil.tiledrain import TileDrain
from cropsimpy.soil.watertable import WaterTable
from cropsimpy.soil.wbsubs import up_flow, wtdept


class Watbal:
    """The water balance module: one method per phase."""

    def __init__(
        self,
        soilprop: SoilProp,
        sw: Sequence[float],
        iswwat: str,
        meinf: str = "S",
        mesev: str = "R",
        meevp: str = "R",
        fldd: float = 0.0,
        icwd: float = -99.0,
        flds: float = -99.0,
        drains: TileDrain | None = None,
    ) -> None:
        """Set up the module (the ``RUNINIT`` phase).

        ``sw`` is the initial water content of the layers, ``fldd`` the depth of the tile drains
        of the field (cm), ``flds`` their spacing (m) and ``icwd`` the initial depth of the water
        table (cm). ``drains`` are the tile drains of the run before of the session.

        The water table stays at its initial depth unless the management changes it: the
        driver hands the managed depth of the day to the module through `mgmtwtd`.
        """
        self.soilprop = soilprop
        self.iswwat = iswwat
        self.meinf = meinf
        self.mesev = mesev
        self.meevp = meevp
        # The depths reach the module through the temporary file of the input module, with the
        # decimals of its formats (OPTEMPY2K): F5.1 and F5.0. IRRIG reads the initial one with
        # the water balance alone.
        self.icwd = as_written(icwd, 1) if iswwat == "Y" else -99.0
        if self.icwd >= 999.95:
            raise ValueError(
                f"initial water table depth ICWD = {icwd} cm does not fit the format in which "
                "DSSAT-CSM passes it to the model: use -99 for no water table"
            )
        # Managed depth of the water table, cm (``MgmtWTD``: what ``GET('MGMT','WATTAB')``
        # returns to ``WaterTable``). The management module sets it to the initial depth when
        # the season starts (`seasinit` does it here) and to the depth of an irrigation
        # operation ``IR007`` on its day: the driver assigns that value before `rate`. A value
        # that is not between 0 and 999 means that no water table is managed.
        self.mgmtwtd = self.icwd
        self.watertable = WaterTable(soilprop)
        self.tiledrain = TileDrain(
            as_written(fldd, 0), soilprop.nlayr, soilprop.dlayr, flds, drains
        )
        self.sw: list[float] = list(sw)  # Water content of the layers, cm3/cm3
        self.sw_init: list[float] = list(sw)
        # The initial water content as IPWBAL reads it: not limited to saturation, as SOILDYN
        # limits that of the first season (`reread`)
        self.sw_read: list[float] = list(getattr(soilprop, "sw_read", sw))
        self.snow = 0.0  # Snow on the ground, mm
        self.watavl = 0.0  # Water available for infiltration or runoff, mm
        self.mulchwater = MulchWater(meinf)
        # A run of a sequence after the first: the soil water goes on (see runinit_sequence)
        self.carry = False
        # A season after the first of a seasonal run, or a forecast: the water balance reads
        # the initial conditions again (set by the driver)
        self.reread = False

        self.swdelts: list[float] = [0.0] * (NL + 1)  # Change of water content with drainage
        self.swdeltu: list[float] = [0.0] * (NL + 1)  # ... with upward flow
        self.swdeltl: list[float] = [0.0] * (NL + 1)  # ... with the mixing of tillage
        self.swdeltw: list[float] = [0.0] * (NL + 1)  # ... with the water table
        self.netlatflow = 0.0  # Lateral flow that keeps the water table, mm/d (+ inflow)
        self.cumnetlatflow = 0.0  # ... since the start of the season, mm
        self.drn: list[float] = [0.0] * (NL + 1)  # Drainage out of each layer, cm
        self.upflow: list[float] = [0.0] * (NL + 1)  # Upward flow into each layer, cm
        self.dlayr_yest: list[float] = list(soilprop.dlayr)
        self.drain = 0.0  # Drainage out of the profile, mm/d
        self.runoff = 0.0  # mm/d
        self.excs = 0.0  # Water that the profile could not take, cm
        self.winf = 0.0  # Water that infiltrates, mm/d
        self.infilt = 0.0
        self.crain = 0.0  # Cumulative values since the start of the season, mm
        self.tdrain = 0.0
        self.trunof = 0.0
        self.tsw = 0.0  # Water in the profile, cm
        self.tswini = 0.0
        self.actwtd = 1000.0  # Depth of the water table: none
        self.adjwtd = 1000.0
        self.wtdep = 9999.0  # Depth to the saturated zone at the bottom of the profile, cm
        # Counters of the output routine
        self.nap = 0
        self.totir = 0.0
        self.irramt = 0.0
        # OPWBAL's sums of the depth of the water table since the last line of SoilWat.OUT,
        # kept when the daily files are written every FROPT > 1 days (see `daily_output`)
        self.means = False
        self.navwb = 0
        self.avwtd = 0.0
        self.avmwtd = 0.0

    def runinit_sequence(self, iswwat: str, meinf: str, mesev: str, meevp: str) -> None:
        """Start a run of a sequence after the first (``RUNINIT``, run mode ``Q`` or ``F``).

        The input module reads neither the initial conditions (``IPWBAL``) nor the field
        (``IPEXP``): the soil water is the one that the run before left, there is no managed
        water table, and the tile drains are those of the first run, whatever the field of the
        component. ``RUNINIT`` melts the snow, and the switches are those of the new run.
        """
        self.iswwat = iswwat
        self.meinf = meinf
        self.mesev = mesev
        self.meevp = meevp
        self.mulchwater.meinf = meinf
        self.sw_init = list(self.sw)
        self.sw_read = list(self.sw)
        self.snow = 0.0
        self.carry = True

    def seasinit(self, mulch: Mulch) -> dict[str, float] | None:
        """Start a season. Returns the first record of ``SoilWat.OUT``, if water is simulated."""
        s = self.soilprop
        nlayr = s.nlayr
        self.sw = list(self.sw_init)  # Set by SOILDYN
        if self.reread and self.iswwat == "Y" and not self.carry:
            # WATBAL calls IPWBAL again in a season after the first and in a forecast: the
            # water content of the initial conditions, above saturation too. The other soil
            # modules started the season before, with the water content of SOILDYN.
            self.sw = list(self.sw_read)
        self.actwtd = 1000.0
        self.adjwtd = 1000.0
        self.netlatflow = 0.0
        if self.iswwat == "Y":
            # The management module starts the season with the initial water table. IRRIG reads
            # it in the first run of a sequence alone: the runs after it have no water table
            # until an irrigation operation brings one.
            if self.carry:
                self.icwd = -99.0
            self.mgmtwtd = self.icwd
            # The initial water table and its capillary rise set the initial water content.
            # WaterTable takes the initial depth that the irrigation module put (ICWD of the
            # initial conditions). In the seasons after the first of a seasonal run (`reread`)
            # the water balance reads its own copy again (IPWBAL), in which a missing depth is
            # 9999 cm.
            icwd = self.icwd
            if self.reread and icwd < 0.0:
                icwd = 9999.0
            self.netlatflow, self.swdeltw = self.watertable.seasinit(self.sw, icwd)
            self.actwtd = self.watertable.actwtd
            self.adjwtd = self.watertable.adjwtd
            for layer in range(1, nlayr + 1):
                if self.swdeltw[layer] != 0.0:
                    # A sum of single-precision numbers, as the water table works them out.
                    self.sw[layer] = single(single(self.sw[layer]) + self.swdeltw[layer])

        self.wtdep = 9999.0
        if self.actwtd > s.ds[nlayr]:
            # Without the water balance too, for which IRRIG gives no water table: WTDEPT divides
            # by the difference of the saturation and the drained upper limit, and SOILDYN keeps
            # it above zero with the water balance alone.
            self.wtdep = wtdept(nlayr, s.dlayr, s.ds, s.dul, s.sat, self.sw, self.wtdep)

        # WBSUM
        self.crain = 0.0
        self.tdrain = 0.0
        self.trunof = 0.0
        self.tswini = self._profile_water(real=crop_real())
        self.tsw = self.tswini

        self.snow = 0.0
        self.mulchwater.seasinit(mulch, carry=self.carry)
        self.tiledrain.seasinit()

        record = None
        if self.iswwat == "Y":
            self.nap = 0
            self.totir = 0.0
            self.irramt = 0.0
            self.excs = 0.0
            self.cumnetlatflow = 0.0
            # The runoff (RUNOFF) goes on from the last day of the season or of the run before,
            # and a puddled field, whose runoff is not computed, has it every day; so does the
            # flow of the tile drains (TDFD) in a field without them. OPWBAL writes zero on the
            # line of the initial conditions.
            record = self._record(mulch) | {"ROFD": 0.0, "TDFD": 0.0}
            # The water that the initial water table added is the first lateral flow (OPWBAL),
            # a sum that it keeps in single precision.
            self.cumnetlatflow = r32(self.cumnetlatflow + r32(self.netlatflow))
            # OPWBAL starts the sums of the depth of the water table at the end of SEASINIT.
            self.navwb = 0
            self.avwtd = 0.0
            self.avmwtd = 0.0

        self.drain = 0.0
        self.drn = [0.0] * (NL + 1)
        self.upflow = [0.0] * (NL + 1)
        self.winf = 0.0
        self.swdelts = [0.0] * (NL + 1)
        self.swdeltu = [0.0] * (NL + 1)
        self.swdeltl = [0.0] * (NL + 1)
        self.swdeltw = [0.0] * (NL + 1)
        self.tiledrain.swdeltt = [0.0] * (NL + 1)
        self.dlayr_yest = list(s.dlayr)
        return record

    def _profile_water(self, *, real: bool) -> float:
        """WBSUM accumulates the layer water in cm, from the surface down."""
        s = self.soilprop
        return _profile_cm(s.nlayr, s.dlayr, self.sw, real=real)

    def initial_water_for_balance(self) -> float:
        """Return the starting profile water (cm) for the balance reports only.

        Called at SEASINIT, after the water table sets the initial contents. WBSUM
        accumulates the layers in REAL, and WBAL converts that sum to mm in REAL.
        Keep the double-precision stock unless this conversion alone differs by
        more than half a unit of SWBalSum.OUT's most precise field (CUMWBAL,
        F12.4 in mm). Neither the layer contents nor the simulated flows change.
        """
        if crop_real():
            return self.tswini
        stock = self._profile_water(real=True)
        stock_mm = single(stock * 10.0)
        if abs(stock_mm - self.tswini * 10.0) > 0.5 * 10.0**-4:
            return stock_mm / 10.0
        return self.tswini

    @soil_kernel
    def rate(
        self,
        rain: float,
        tmax: float,
        irramt: float,
        mulch: Mulch,
        yrdoy: int = 0,
        tillvals: TillVals | None = None,
        floodwat: FloodWat | None = None,
    ) -> None:
        """Compute today's runoff, infiltration, drainage and flow between layers.

        ``irramt`` is the irrigation that reaches the soil today, mm. ``tillvals`` holds
        today's tillage, if the soil is tilled on ``yrdoy``. ``floodwat`` holds the flood water
        of a field with bunds: its depth at the start of the day, and the infiltration and the
        runoff of today when the method returns.
        """
        s = self.soilprop
        nlayr = s.nlayr
        self.irramt = irramt
        if floodwat is None:
            floodwat = FloodWat()
        flood = floodwat.flood

        # Snow is tracked even without a water balance.
        self.snow, self.watavl = snowfall(self.snow, tmax, rain)
        if self.iswwat != "Y":
            return

        # Keep the water table at its managed depth, with its capillary rise. Not under flood
        # water: its lateral flow and its changes of the water content stay those of the last
        # day without it, and the integration adds them again.
        if r32(flood) < r32(1e-06):
            self.netlatflow, self.swdeltw = self.watertable.rate(self.sw, self.mgmtwtd)
            self.actwtd = self.watertable.actwtd
            self.adjwtd = self.watertable.adjwtd

        self.swdelts = [0.0] * (NL + 1)
        self.swdeltu = [0.0] * (NL + 1)
        self.swdeltl = [0.0] * (NL + 1)
        self.tiledrain.swdeltt = [0.0] * (NL + 1)
        self.winf = 0.0
        self.infilt = 0.0
        self.excs = 0.0
        self.drain = 0.0

        if floodwat.puddled:
            # A puddled field (rice): the soil fills to saturation, and drains only at the
            # percolation rate. The runoff is left as it was: it is not set in this case.
            self.winf = r32(
                max(0.0, r32(r32(r32(flood) + r32(irramt)) + r32(rain)))
            )  # Water available for infiltration
            self.infilt = 0.0
            for layer in range(1, nlayr + 1):
                self.swdelts[layer] = r32(r32(s.sat[layer]) - r32(self.sw[layer]))
                self.infilt = r32(
                    r32(self.infilt)
                    + r32(r32(r32(self.swdelts[layer]) * r32(s.dlayr[layer])) * 10.0)
                )  # mm
                if r32(self.infilt) > r32(self.winf):
                    self.swdelts[layer] = r32(
                        r32(self.swdelts[layer])
                        - r32(
                            r32(r32(r32(self.infilt) - r32(self.winf)) / r32(s.dlayr[layer])) / 10.0
                        )
                    )
                    self.infilt = self.winf
                    break
            # Drainage, if any, limited to the percolation of the puddled soil
            self.drain = r32(min(r32(floodwat.pudperc), r32(r32(self.winf) - r32(self.infilt))))
            self.infilt = r32(r32(self.infilt) + r32(self.drain))
            for layer in range(1, nlayr + 1):
                self.drn[layer] = self.drain  # For the movement of N with the water
        else:
            if floodwat.bunded:
                # The potential for flooding exists: no runoff from a field with bunds, and
                # the flood water is available for infiltration.
                self.runoff = 0.0
                self.winf = r32(max(0.0, r32(r32(r32(flood) + r32(irramt)) + r32(rain))))  # mm
            else:
                # Upland field. Water held by the mulch does not reach the soil.
                self.watavl = self.mulchwater.rate(self.watavl, mulch)
                self.runoff = rnoff(
                    s.cn, s.ll, self.meinf, mulch, s.sat, self.sw, self.watavl, s.pmfraction
                )
                # Potential infiltration: water available minus runoff, plus irrigation.
                self.winf = r32(r32(r32(self.watavl) - r32(self.runoff)) + r32(irramt))  # mm
            pinf = r32(r32(self.winf) * r32(0.1))  # cm

            if r32(pinf) > r32(0.0001):
                self.drain, self.drn, self.excs, self.swdelts = infil(
                    s.dlayr, s.ds, s.dul, nlayr, pinf, s.sat, self.sw, s.swcn, s.swcon,
                    self.actwtd,
                )  # fmt: skip
                self.infilt = 0.0
                for layer in range(1, nlayr + 1):
                    self.infilt = r32(
                        r32(self.infilt)
                        + r32(r32(r32(self.swdelts[layer]) * r32(s.dlayr[layer])) * 10.0)
                    )
                self.infilt = r32(r32(self.infilt) + r32(self.drain))
                # Water that the soil could not take runs off; with bunds it stays in the
                # flood water.
                if r32(self.excs) > 0 and (not floodwat.bunded):
                    self.runoff = r32(r32(self.runoff) + r32(r32(self.excs) * 10.0))
            else:
                self.drain, self.drn, self.swdelts = satflo(
                    s.dlayr, s.dul, nlayr, s.sat, self.sw, s.swcn, s.swcon
                )

            if r32(self.tiledrain.tdlno) > 0:
                self.tiledrain.rate(s.dlayr, s.dul, s.etdr, s.sat, self.sw, self.swdelts, self.drn)

        if r32(flood) <= 0.0 and self.mesev != "S":
            # Upward flow, with the water content after infiltration and drainage.
            sw_avail = [0.0] * (NL + 1)
            for layer in range(1, nlayr + 1):
                sw_avail[layer] = r32(max(0.0, r32(r32(self.sw[layer]) + r32(self.swdelts[layer]))))
            self.upflow, self.swdeltu = up_flow(
                nlayr, s.dlayr, s.dul, s.ll, s.sat, self.sw, sw_avail
            )

        # Tillage today: the water of the layers is mixed down to the tillage depth.
        if (
            tillvals is not None
            and r32(tillvals.ntil) > 0
            and (r32(yrdoy) == r32(tillvals.tildate))
        ):
            mixpct = tillvals.tilmix
            tdep = tillvals.tildep
            sw_unmix = [0.0] * (NL + 1)
            for layer in range(1, nlayr + 1):
                sw_unmix[layer] = r32(
                    r32(self.sw[layer]) * r32(s.dlayr[layer])
                )  # Depth of water, cm
            sw_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, sw_unmix, s.mixing)
            for layer in range(1, nlayr + 1):
                self.swdeltl[layer] = r32(
                    r32(r32(sw_mix[layer]) / r32(s.dlayr[layer])) - r32(self.sw[layer])
                )

        # The infiltration and the runoff of the day, for the flood water
        floodwat.infilt = self.infilt
        floodwat.runoff = self.runoff

    def integr(self, rain: float, es: float, swdeltx: Sequence[float], mulch: Mulch) -> None:
        """Update the water content of the layers.

        ``es`` is today's evaporation from the soil (mm) and ``swdeltx`` the change of water
        content of each layer with the uptake by the roots.
        """
        if self.iswwat != "Y":
            return
        s = self.soilprop
        nlayr = s.nlayr
        sw = self.sw

        # When CENTURY needs a separate REAL carbon stock, supply the matching
        # moisture series for DECRAT_C. Both profiles integrate the same fluxes.
        if s.stock_water is not None:
            if not s.stock_water:
                s.stock_water = sw.copy()
            self._integrate_profile(s.stock_water, es, swdeltx, real=True)
        real = crop_real()
        self._integrate_profile(sw, es, swdeltx, real=real)

        self.mulchwater.integr(mulch)

        # WBSUM
        f = single if real else float
        self.tsw = self._profile_water(real=real)
        self.crain = f(self.crain + f(rain))
        self.tdrain = f(self.tdrain + f(self.drain))
        self.trunof = f(self.trunof + f(self.runoff))

        if self.actwtd > s.ds[nlayr]:
            self.wtdep = wtdept(nlayr, s.dlayr, s.ds, s.dul, s.sat, sw, self.wtdep)

        self.dlayr_yest = list(s.dlayr)

    def _integrate_profile(
        self, sw: list[float], es: float, swdeltx: Sequence[float], *, real: bool
    ) -> None:
        """Apply one day's water fluxes to a profile, then round WATBAL's six decimals."""
        s = self.soilprop
        nlayr = s.nlayr
        # Tile drainage and capillary rise also need REAL at the six-decimal
        # rounding boundary, even for runs using double precision elsewhere.
        store_real = real and crop_real()
        for layer in range(1, nlayr + 1):
            in_single = real or self.tiledrain.swdeltt[layer] != 0.0 or self.swdeltw[layer] != 0.0
            thickness = self.dlayr_yest[layer]
            water = yesterday = sw[layer]
            evaporating = layer == 1 and (self.mesev != "S" or self.meevp == "Z")
            # Keep the order of WATBAL's fluxes even when layer thickness changes.
            if not in_single:
                if evaporating:
                    water -= 0.1 * es / thickness
                # Both the tile and capillary fluxes are zero on this path.
                water_mm = (
                    water * thickness * 10.0
                    + self.swdelts[layer] * thickness * 10.0
                    + self.swdeltu[layer] * thickness * 10.0
                    + self.swdeltl[layer] * thickness * 10.0
                    + swdeltx[layer] * thickness * 10.0
                )
                water = water_mm / s.dlayr[layer] / 10.0
                newsw = anint(water * 1.0e6) / 1.0e6
            else:
                f = single
                thickness = f(thickness)
                water = f(water)
                if evaporating:
                    water = f(water - f(f(f(0.1) * f(es)) / thickness))
                water_mm = f(f(water * thickness) * 10.0)
                for delta in (
                    self.swdelts[layer],
                    self.swdeltu[layer],
                    self.swdeltl[layer],
                    swdeltx[layer],
                    self.tiledrain.swdeltt[layer],
                    self.swdeltw[layer],
                ):
                    water_mm = f(water_mm + f(f(f(delta) * thickness) * 10.0))
                water = f(f(water_mm / f(s.dlayr[layer])) / 10.0)
                newsw = anint(f(water * 1.0e6)) / 1.0e6
            if water < 0.0:
                # DSSAT-CSM stops (error 99 of WATBAL), after these two messages. It happens
                # where the evaporation is not limited by the water of the layer, as that of
                # the hourly energy balance (EVAPO = Z) on a dry soil.
                fluxes = (
                    ("SW yesterday", yesterday),
                    ("SW today    ", water),
                    ("Drainage    ", self.swdelts[layer]),
                    ("Root uptake ", swdeltx[layer]),
                    ("Tillage     ", self.swdeltl[layer]),
                    ("Upflow      ", self.swdeltu[layer]),
                    ("Tiledrain   ", self.tiledrain.swdeltt[layer]),
                    ("Water table ", self.swdeltw[layer]),
                )
                warning(
                    "WATBAL",
                    [
                        "Soil water less than zero. Model will stop.",
                        f"Soil layer {layer:2d} Values below are mm3/mm3",
                        *(name + f_fmt(single(value), 10, 3) for name, value in fluxes),
                    ],
                )
                warning(
                    "WATBAL",
                    [
                        f"Unknown ERROR. Error number: {99:5d}",
                        "Error key: WATBAL",
                        "Simulations terminated.",
                    ],
                )
                raise ArithmeticError(f"soil water less than zero in layer {layer}")

            if abs(newsw) < 1.0e-4:
                newsw = 0.0
            sw[layer] = single(newsw) if store_real else newsw

    def pesw(self) -> float:
        """Return the plant-extractable water in the profile, cm."""
        s = self.soilprop
        tsw = sumsw(s.nlayr, s.dlayr, self.sw)
        return self._extractable(tsw)

    def _extractable(self, tsw: float) -> float:
        s = self.soilprop
        tll = sumsw(s.nlayr, s.dlayr, s.ll)
        return r32(max(0.0, r32(tsw - tll)) / 10.0)

    def daily_output(
        self, day: date, das: int, mulch: Mulch, prints: bool = True
    ) -> dict[str, float] | None:
        """Return today's values of the variables DSSAT writes to ``SoilWat.OUT`` (``OPWBAL``).

        Call it once a day, after `integr`: it counts the irrigations, and with `means` on it
        adds the depth of the water table to its sums. ``prints`` says whether DSSAT writes
        today's line (every ``FROPT`` days, `cropsimpy.core.outputs.EVERY_FROP_AND_LAST_DAY`);
        ``None`` is returned on the days it does not. The depth of the water table (``DTWT``,
        ``DTWTM``) is then the mean over the days since the line before on which there was
        one (deeper than 1e-6 cm).
        """
        # OPWBAL accumulates TOTIR as REAL, independently of the seasonal
        # balance. Preserve the unformatted total for the next day's addition.
        if r32(self.irramt) > r32(1.0e-4):
            self.totir = r32(self.totir + r32(self.irramt))
            self.nap = self.nap + 1
        self.cumnetlatflow = r32(self.cumnetlatflow + r32(self.netlatflow))
        if self.means:
            watertable = min(self.actwtd, self.wtdep)
            if watertable > 1.0e-6:
                self.navwb = self.navwb + 1
                self.avwtd = r32(self.avwtd + r32(watertable))
                self.avmwtd = r32(self.avmwtd + r32(self.adjwtd))
        if not prints:
            return None
        return self._line(day, das, mulch)

    def season_end_output(self, day: date, das: int, mulch: Mulch) -> dict[str, float]:
        """Return the line that ``OPWBAL`` writes at the end of the season (``SEASEND``).

        DSSAT writes it when the last day was left out of the daily lines (``MOD(DAS, FROP)
        /= 0``). ``OPWBAL`` adds the values of the day to its counters again before it writes:
        the irrigation of the last day (``IR#C``, ``IRRC``) and its lateral flow (``LATFC``)
        are counted twice, and so is the depth of the water table in its mean.
        """
        return self.daily_output(day, das, mulch)  # type: ignore[return-value]

    def _line(self, day: date, das: int, mulch: Mulch) -> dict[str, float]:
        record = self._record(mulch)
        if self.means:
            # The mean depth of the water table since the last line, or today's depth if
            # there was none (OPWBAL); the sums start again.
            if self.navwb > 0:
                record["DTWT"] = r32(self.avwtd / self.navwb)
                record["DTWTM"] = r32(self.avmwtd / self.navwb)
            self.navwb = 0
            self.avwtd = 0.0
            self.avmwtd = 0.0
        year, doy = yr_doy(to_yrdoy(day))
        return {"YEAR": year, "DOY": doy, "DAS": das, **record}

    def layer_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``SoilWater.OUT`` (``OPSWBL``).

        The water limits, the bulk density and the water content of every layer, as the soil
        has them today (tillage and the organic matter change the first four).
        """
        s = self.soilprop
        nlayr = s.nlayr
        year, doy = yr_doy(yrdoy)
        record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": das % 100000}
        for code, values in (("LL", s.ll), ("DUL", s.dul), ("SAT", s.sat), ("BD", s.bd)):
            for layer in range(1, nlayr + 1):
                record[f"{code}{layer}D"] = values[layer]
        for layer in range(1, nlayr + 1):
            record[f"SW{layer}D"] = self.sw[layer]
        return record

    def _record(self, mulch: Mulch) -> dict[str, float]:
        s = self.soilprop
        tsw = sumsw(s.nlayr, s.dlayr, self.sw)
        record = {
            "SWTD": tsw,
            "SWXD": r32(self._extractable(tsw) * 10.0),
            "ROFC": self.trunof,
            "DRNC": self.tdrain,
            "PREC": self.crain,
            "IR#C": self.nap,
            "IRRC": self.totir,
            "LATFC": self.cumnetlatflow,
            "DTWT": min(self.actwtd, self.wtdep),
            "DTWTM": self.adjwtd,
            "MWTD": mulch.mulchwat,
            "TDFD": r32(self.tiledrain.tdfd * 10.0),
            "TDFC": r32(self.tiledrain.tdfc * 10.0),
            "ROFD": self.runoff,
            "ROSD": self.excs,
        }
        for layer in range(1, s.nlayr + 1):
            record[f"SW{layer}D"] = self.sw[layer]
        return record


def _profile_cm(nlayr: int, dlayr: Sequence[float], sw: Sequence[float], *, real: bool) -> float:
    """Accumulate the layer products in the same order for WBSUM and SUMSW."""
    stock = 0.0
    if not real:
        for layer in range(1, nlayr + 1):
            stock += sw[layer] * dlayr[layer]
        return stock
    f = single
    for layer in range(1, nlayr + 1):
        water = f(f(sw[layer]) * f(dlayr[layer]))
        stock = f(stock + water)
    return stock


def sumsw(nlayr: int, dlayr: Sequence[float], sw: Sequence[float]) -> float:
    """Return the water in the profile, mm."""
    return r32(_profile_cm(nlayr, dlayr, sw, real=crop_real()) * 10.0)
