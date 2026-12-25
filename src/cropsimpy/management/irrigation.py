"""Irrigation (DSSAT-CSM ``IRRIG``).

The irrigation option of the simulation controls (``IRRIG``) says when water is applied and
how much:

| Value | Irrigation                                                                         |
| ----- | ---------------------------------------------------------------------------------- |
| ``R`` | The amounts reported in the irrigation level, on their dates.                      |
| ``D`` | The reported amounts, on the reported days after planting.                         |
| ``A`` | Automatic: when the available water of the management depth falls to the threshold, the amount that refills it to the end point, plus 5 mm for the losses of the day. |
| ``F`` | Automatic, with the same trigger and a fixed amount.                               |
| ``E`` | Automatic: when the potential transpiration and the evaporation that have accumulated since the last irrigation, less the rain that infiltrated, exceed a threshold (given as the management depth, mm), a percentage of that sum (given as the end point). |
| ``T`` | Automatic, with the trigger of ``E`` and a fixed amount.                           |
| ``P`` | As reported until the last reported irrigation, then automatic as ``A``.           |
| ``W`` | As reported until the last reported irrigation, then automatic as ``F``.           |
| ``N`` | None. Any other value gives none either.                                           |

The part of the water applied that the irrigation efficiency gives reaches the soil. The
automatic management of ``A``, ``F``, ``E`` and ``T`` may have several lines, each one applied
from a growth stage of the crop on, and a limit of water for the season or for each stage.

Of the irrigation operations, ``IR001`` to ``IR006`` apply water (only ``IR005``, drip, does
not settle a tilled soil as rain does) and ``IR007`` sets the depth of the water table, which
the water balance keeps from that day on. A bund height (``IR009``) makes the field a
flooded one: its irrigation is then that of `cropsimpy.management.flood.FloodIrrig`, which also
uses the percolation rates (``IR008``), the puddling (``IR010``), the flood depths (``IR006``)
and the constant flood depths (``IR011``) of the level, whatever the irrigation option (as
long as it is one with which the module runs). Without bunds these do nothing, but ``IR006``,
whose amount is then applied as an irrigation. Old experiment files of rice give a fourth value
to a bund or flood event (``IIRV``), which the input module turns into flood depths.

Fortran source: ``Management/IRRIG.for`` (``IRRIG``, ``SWDEFICIT``), its calls in
``Management/MgmtOps.for`` and, for what the input module does with the irrigation level and
the automatic management of the experiment, ``IPIRR`` in ``InputModule/IPMAN.for``,
``InputModule/IPSIM.for`` and the formats of ``InputModule/optempy2k.for``. The date shifts of
seasonal and sequence runs are not translated.
"""

from collections.abc import Sequence

from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, timdif, to_yrdoy, weather_century
from cropsimpy.core.fortran import as_written
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import rounded as r32
from cropsimpy.management.experiment import AutomaticIrrigation, Irrigation
from cropsimpy.management.flood import FloodDates, FloodIrrig, FloodWat

VERYLARGENUMBER = 99999999.0
# Irrigation options with which the module is called every day (MgmtOps).
ACTIVE = "AFRDPWET"


def swdeficit(
    dsoil: float,
    dlayr: Sequence[float],
    dul: Sequence[float],
    ll: Sequence[float],
    nlayr: int,
    sw: Sequence[float],
    thetau: float,
) -> tuple[float, float]:
    """Return the available water of the management depth and its deficit (``SWDEFICIT``).

    The first is a fraction of the maximum available water; the second, in cm, is what is
    needed to bring the water up to ``thetau`` percent of that maximum.
    """
    wet1 = 0.0
    depmax = 0.0
    tswtop = 0.0
    for layer in range(1, nlayr + 1):
        if r32(depmax) < r32(dsoil):
            xdepl = depmax
            depmax = r32(r32(depmax) + r32(dlayr[layer]))
            if r32(depmax) > r32(dsoil):
                xdep = r32(r32(dsoil) - r32(xdepl))
            else:
                xdep = dlayr[layer]
            wet1 = r32(r32(wet1) + r32(r32(r32(dul[layer]) - r32(ll[layer])) * r32(xdep)))
            tswtop = r32(r32(tswtop) + r32(r32(r32(sw[layer]) - r32(ll[layer])) * r32(xdep)))
    atheta = r32(r32(tswtop) / r32(wet1))
    swdef = r32(max(0.0, r32(r32(r32(r32(wet1) * r32(thetau)) * r32(0.01)) - r32(tswtop))))
    return atheta, swdef


class Irrig:
    """The irrigation module: one method per phase."""

    def __init__(
        self,
        level: Irrigation | None,
        iirri: str,
        iswwat: str,
        yrsim: int,
        automatic: Sequence[AutomaticIrrigation] = (),
        dlayr: Sequence[float] = (),
        before: "Irrig | None" = None,
        first_weather_date: int = -99,
        yrsim_checked: int | None = None,
    ) -> None:
        """Read the irrigations of the experiment (the ``SEASINIT`` phase).

        ``level`` is the irrigation level of the treatment, if it has one, ``iirri`` the
        irrigation option of the simulation controls and ``yrsim`` the start of the simulation.
        ``automatic`` holds the lines of the automatic irrigation of the simulation controls,
        the first one and those of the later growth stages, and ``dlayr`` the thickness of the
        soil layers. ``before`` is the irrigation of the season before, or of the run before in
        the session, which left the dates of the operations of its flooded field.
        ``first_weather_date`` gives the century of the dates
        (`cropsimpy.core.dates.weather_century`). The input module checks the dates against
        ``yrsim_checked``: ``SDATE``, when the simulation starts on the earlier date of the
        initial conditions; ``yrsim`` by default.
        """
        self.iirri = iirri
        self.iswwat = iswwat
        self.yrsim = yrsim
        self.julapl: list[int] = []  # Dates of the applications: YRDOY, or days after planting
        self.amir: list[float] = []  # Amounts, mm
        self.irrcod: list[int] = []  # Operation of every event of the level, by its number
        self.julwtb: list[int] = []  # Dates of the changes of the water table
        self.wtabl: list[float] = []  # Its depths, cm
        self.nbund = 0  # Number of bund heights: a flooded field
        # The operations of a flooded field: the irrigations (dates, operations and amounts
        # or flood depths), the percolation rates (cm/d) and the bund heights (mm).
        self.condat: list[int] = []
        self.iirrcv: list[int] = []
        self.cond: list[float] = []
        self.ipdat: list[int] = []
        self.iperc: list[float] = []
        self.ibdat: list[int] = []
        self.bund: list[float] = []
        self.puddled = False  # The irrigation level has a puddling operation
        self.ndays_dry = 0  # Days without flood water after planting
        self.flood_irrig: FloodIrrig | None = None
        self.flood_dates = before.flood_dates.copy() if before is not None else FloodDates()
        self.effirr = 0.0  # Irrigation efficiency, fraction
        self.depir = 0.0  # Water applied today, mm
        self.irramt = 0.0  # Water that reaches the soil today, mm
        self.til_irr = 0.0  # Water applied today that settles a tilled soil as rain does, mm
        self.totir = 0.0  # Water applied since the start of the season, mm
        self.toteffirr = 0.0  # Water that reached the soil since the start of the season, mm
        self.nap = 0  # Number of applications
        self.gswatused = 0.0  # Water applied in the current growth stage, mm
        self.dayssinceirrig = 999
        self.accum_et = 0.0  # Evapotranspiration less infiltration since the last irrigation
        self.mgmtwtd: float | None = None  # Water table depth set today, cm (None: no change)
        self.dsoil = 0.0  # Management depth, cm
        self.thetac = 0.0  # Threshold, % of the maximum available water
        self.thetau = 0.0  # End point, % of the maximum available water
        self.airamt = 0.0  # Fixed amount, mm
        self.airrcod = 0  # Method of the automatic irrigations, number of its code
        self.irinc = 1  # Line of the automatic management in use

        checked = yrsim if yrsim_checked is None else yrsim_checked
        records = _read_events(level, iirri, checked, first_weather_date)
        if iswwat != "Y":
            return

        lines = list(automatic)
        if iirri in "AFPWET":
            # The first line of the automatic management, as the temporary file of the
            # input module holds it (FORMAT 940 of OPTEMPY2K).
            if not lines:
                raise ValueError(
                    f"irrigation option IRRIG = {iirri} needs the automatic irrigation line "
                    "of the simulation controls"
                )
            first = lines[0]
            self.dsoil = as_written(_or_missing(first.imdep), 0)
            self.thetac = as_written(_or_missing(first.ithrl), 0)
            self.thetau = as_written(_or_missing(first.ithru), 0)
            self.airamt = as_written(_or_missing(first.iramt), 1)
            self.effirr = as_written(_or_missing(first.ireff), 3)
            try:
                self.airrcod = int((first.imeth or "").strip()[3:5])
            except ValueError:
                raise ValueError(f"irrigation method {first.imeth!r} is not valid") from None

        # Input module (IPIRR): the efficiency defaults to 1, and the values are written
        # with the decimals of FORMAT 75 of OPTEMPY2K.
        effirx = 1.00
        dsoilx = 0.0
        thetcx = 0.0
        airamx = 0.0
        if level is not None:
            effirx = _or_missing(level.efir)
            dsoilx = _or_missing(level.idep)
            thetcx = _or_missing(level.ithr)
            airamx = _or_missing(level.iamt)
            airamx = max(airamx, 0.0)
            if effirx <= 0.0:
                effirx = 1.0
            if dsoilx <= 0.0:
                dsoilx = 30.0
            if thetcx <= 0.0:
                thetcx = 75.0
            msg = ["Irrigation data issues:"]
            for idlapl, irrcod, amt in records:
                self.irrcod.append(irrcod)
                # Sort the records into irrigations, changes of the water table and the
                # operations of a flooded field.
                if irrcod <= 6:
                    if amt < -1.0e-6:
                        # Irrigation amount below zero: no irrigation is applied.
                        msg.append("Irrigation amount < zero. Zero irrigation applied.")
                        continue
                    self.condat.append(idlapl)
                    self.iirrcv.append(irrcod)
                    self.cond.append(amt)
                    # Regular irrigation of upland fields
                    self.julapl.append(idlapl)
                    self.amir.append(amt)
                elif irrcod == 7:
                    if amt < -1.0e-6:
                        # Depth below zero: no change to the water table depth.
                        msg.append("Depth to water table < zero. No change to water table depth.")
                        continue
                    self.julwtb.append(idlapl)
                    self.wtabl.append(amt)
                elif irrcod == 8:
                    if amt < -1.0e-6:
                        # Percolation rate below zero: DSSAT-CSM says it is set to 2 mm/d,
                        # but skips the record.
                        msg.append("Percolation rate < zero; set to 2 mm/d.")
                        continue
                    self.ipdat.append(idlapl)
                    self.iperc.append(amt / 10.0)  # cm/d
                elif irrcod == 9:
                    if amt < -1.0e-6:
                        # Bund height below zero: no change to the bund height.
                        msg.append("Bund height < zero. No change to bund height.")
                        continue
                    self.nbund = self.nbund + 1
                    self.ibdat.append(idlapl)
                    self.bund.append(amt)
                elif irrcod == 10:
                    # Puddling. The field is puddled from the start. FLOOD_IRRIG was to puddle
                    # it again on the day of the record, but it does not receive the dates.
                    self.puddled = True
                else:
                    if amt < -1.0e-6:
                        # Constant flood depth below zero: the record is skipped.
                        msg.append("Constant flood depth value < zero; No change to flood depth.")
                        continue
                    self.condat.append(idlapl)
                    self.iirrcv.append(irrcod)
                    self.cond.append(amt)
            if len(msg) > 1:
                warning("IRRIG", msg)
        effirx = as_written(effirx, 3)
        dsoilx = as_written(dsoilx, 0)
        thetcx = as_written(thetcx, 0)
        airamx = as_written(airamx, 1)

        # The lines of the automatic management, one per growth stage, as the input module
        # read them from the experiment file.
        self.imdep = [_or_missing(line.imdep) for line in lines]
        self.ithrl = [_or_missing(line.ithrl) for line in lines]
        self.ithru = [_or_missing(line.ithru) for line in lines]
        self.iron: list[int] = []  # Growth stage from which each line is used
        for line in lines:
            try:
                self.iron.append(int((line.iroff or "").strip()[3:5]))
            except ValueError:
                self.iron.append(-99)
        self.iramt = [_or_missing(line.iramt) for line in lines]
        self.ireff = [_or_missing(line.ireff) for line in lines]
        # Water available for irrigation, mm: no limit if it is not given.
        self.avwati = [_or_missing(line.avwat) for line in lines]
        self.ifreq = [0 if line.ifreq is None else int(line.ifreq + 0.5) for line in lines]
        self.ngsirrigs = max(len(lines), 1)

        nwaterlimits = 0
        for i in range(len(lines)):
            if abs(self.avwati[i] - -99.0) < 1.0e-3:
                self.avwati[i] = VERYLARGENUMBER
            else:
                nwaterlimits = nwaterlimits + 1
        # A single limit, in the first line, is that of the season.
        self.seasonalwl = False
        self.avwat = 0.0
        if nwaterlimits == 1 and lines and self.avwati[0] < VERYLARGENUMBER - 1:
            self.seasonalwl = True
            self.avwat = self.avwati[0]

        # Set the irrigation management.
        if iirri in ("R", "D"):
            if effirx > 0:
                self.effirr = effirx
            if thetcx > 0:
                self.thetac = thetcx
            if dsoilx > 0:
                self.dsoil = dsoilx
            if airamx > 0:
                self.airamt = airamx
        if self.effirr < 1.0e-3:
            self.effirr = 1.0
        # The management depth is in cm and the thresholds in %.
        if self.dsoil <= 0.0 and len(dlayr) > 3:
            self.dsoil = dlayr[1] + dlayr[2] + dlayr[3]

        # The percolation rates: a puddled field keeps the first one. In a soil of 20 cm or
        # less they are 20 times faster, and a rate that is not positive takes the first one.
        if self.puddled:
            del self.ipdat[1:]
            del self.iperc[1:]
        depth = 0.0  # DS(NLAYR)
        for thickness in dlayr[1:]:
            depth = depth + thickness
        for i in range(len(self.iperc)):
            if depth <= 20.0 and self.iperc[i] > 0.0:
                self.iperc[i] = self.iperc[i] * 20.0
            if self.iperc[i] <= 0.0:
                self.iperc[i] = self.iperc[0] * 20.0 if depth <= 20.0 else self.iperc[0]
        self.flood_irrig = FloodIrrig(
            iirri,
            self.ibdat,
            self.bund,
            self.ipdat,
            self.iperc,
            self.condat,
            self.iirrcv,
            self.cond,
            self.flood_dates,
        )

    def move_dates(self, control: Control) -> None:
        """Move the dates to the season of a seasonal run or to a run of a sequence.

        ``IRRIG``'s ``SEASINIT`` phase: in the seasons after the first of a seasonal run, the
        dates of each kind of operation move by a year a season if the first of them is before
        the start of the season; in a sequence run, by the years of the sequence
        (``CONTROL % YRDIF``) if the first is before the start of the run. Days after planting
        (option ``D``) do not move.
        """
        if self.iswwat != "Y":
            return
        yrsim = control.yrsim
        kinds = (self.julapl, self.julwtb, self.ipdat, self.ibdat, self.condat)
        if control.multi > 1 and self.irrcod and self.iirri != "D":
            for dates in kinds:
                if dates and dates[0] < yrsim:
                    dates[:] = [add_years(day, control.multi - 1) for day in dates]
        if control.rnmode == "Q" and self.iirri != "D":
            for dates in kinds:
                if dates and dates[0] < yrsim:
                    dates[:] = [add_years(day, control.yrdif) for day in dates]
        self.flood_irrig = FloodIrrig(
            self.iirri,
            self.ibdat,
            self.bund,
            self.ipdat,
            self.iperc,
            self.condat,
            self.iirrcv,
            self.cond,
            self.flood_dates,
        )

    def rate(
        self,
        yrdoy: int,
        yrplt: int = -99,
        mdate: int = -99,
        stgdoy: Sequence[int] = (),
        rain: float = 0.0,
        dlayr: Sequence[float] = (),
        dul: Sequence[float] = (),
        ll: Sequence[float] = (),
        nlayr: int = 0,
        sw: Sequence[float] = (),
        eop: float = 0.0,
        evap: float = 0.0,
        runoff: float = 0.0,
        floodwat: FloodWat | None = None,
        sat: Sequence[float] = (),
    ) -> float:
        """Return the irrigation that reaches the soil today, mm.

        ``yrplt`` is the planting date, ``mdate`` the maturity date (-99 before maturity) and
        ``stgdoy`` the dates of the growth stages of the crop. The automatic options look at
        the water content of the layers at the start of the day, ``sw``, or at the potential
        transpiration, the evaporation and the runoff of the day before (``eop``, ``evap``,
        ``runoff``) and at today's ``rain``. In a field with bunds the irrigation is that of the
        flood (`FloodIrrig`), from the flood water of ``floodwat`` and the saturation of the
        layers, ``sat``.
        """
        self.depir = 0.0
        self.irramt = 0.0
        irrapl = 0.0
        # Irrigation that affects the soil properties after a tillage event, mm.
        self.til_irr = 0.0
        self.mgmtwtd = None
        iirri = self.iirri
        if r32(iirri) not in r32(ACTIVE) or r32(self.iswwat) != "Y":
            return self.irramt

        if r32(self.nbund) > 0:
            # A field with bunds: the irrigation of the flood, whatever the option.
            assert r32(self.flood_irrig) is not None and r32(floodwat) is not None
            self.depir = self.flood_irrig.rate(yrdoy, yrplt, rain, floodwat, dlayr, nlayr, sw, sat)
            if r32(self.depir) > r32(0.001):
                self.nap = r32(r32(self.nap) + 1)
            if r32(floodwat.flood) <= 0.0 and r32(yrdoy) > r32(yrplt):
                # The puddling is undone after 30 days without flood water.
                self.ndays_dry = r32(r32(self.ndays_dry) + 1)
                if r32(self.ndays_dry) > 29:
                    floodwat.puddled = False
            else:
                self.ndays_dry = 0

        elif r32(iirri) == "R":
            # As reported, on the reported dates
            for i, (date, amount) in enumerate(zip(self.julapl, self.amir)):
                if r32(date) == r32(yrdoy):
                    self.depir = r32(r32(self.depir) + r32(amount))
                    # The method is looked up with the position of the irrigation among
                    # those that apply water, in the list of all the events of the level,
                    # as in DSSAT-CSM.
                    if r32(self.irrcod[i]) in (1, 2, 3, 4, 6):
                        self.til_irr = r32(r32(self.til_irr) + r32(amount))
                    self.nap = r32(r32(self.nap) + 1)
                elif r32(date) > r32(yrdoy):
                    break

        elif r32(iirri) == "D":
            # As reported, on the reported days after planting
            dap = _dap(yrplt, yrdoy)
            for i, (day, amount) in enumerate(zip(self.julapl, self.amir)):
                if r32(day) == r32(dap):
                    self.depir = r32(r32(self.depir) + r32(amount))
                    if r32(self.irrcod[i]) in (1, 2, 3, 4, 6):
                        self.til_irr = r32(r32(self.til_irr) + r32(amount))
                    self.nap = r32(r32(self.nap) + 1)
                elif r32(day) > r32(dap):
                    break

        elif r32(iirri) in ("A", "F", "E", "T"):
            # Automatic: by the water content of the soil (A and F) or by the
            # evapotranspiration (E and T); a fixed amount with F and T.
            # The line of the growth stage that the crop has reached:
            if r32(self.irinc) < r32(self.ngsirrigs):
                stage = self.iron[self.irinc]  # Of the next line
                if r32(stage) < 1 or r32(stage) >= len(stgdoy):
                    raise ValueError(
                        f"automatic irrigation: the growth stage of line {r32(r32(self.irinc) + 1)} (IROFF) is not a stage of the crop"
                    )
                if r32(yrdoy) >= r32(stgdoy[stage]):
                    self.irinc = r32(r32(self.irinc) + 1)
                    # The water used in the growth stage starts again.
                    self.gswatused = 0.0
            self.irinc = r32(min(r32(self.irinc), r32(self.ngsirrigs)))

            k = r32(r32(self.irinc) - 1)
            dsoil = self.imdep[k]
            thetac = self.ithrl[k]
            thetau = self.ithru[k]
            airamt = self.iramt[k]
            self.effirr = self.ireff[k]
            irrfreq = self.ifreq[k]

            if r32(dsoil) < 1:
                dsoil = 30.0
            # With E and T the threshold is not used, but it must be below the end point.
            if r32(iirri) in ("E", "T"):
                thetac = 1.0
            elif r32(thetac) < 1:
                thetac = 50.0
            if r32(thetau) < r32(thetac):
                thetau = 100.0
            if r32(airamt) < 0:
                airamt = 0.0
            if r32(self.effirr) < 0:
                self.effirr = 1.0
            # With E and T the management depth is the accumulated evapotranspiration that
            # triggers an irrigation.
            et_thresh = dsoil

            # Water available today
            if self.seasonalwl:
                # The limit of the season less what was used in it
                avwatt = r32(r32(self.avwat) - r32(self.totir))
            else:
                # The limit of the growth stage less what was used in it
                avwatt = r32(r32(self.avwati[k]) - r32(self.gswatused))

            if r32(avwatt) < r32(1e-05) or r32(self.dayssinceirrig) < r32(irrfreq):
                self.irramt = 0.0
                self.depir = 0.0
            elif (
                r32(yrdoy) >= r32(self.yrsim)
                and r32(yrdoy) <= r32(mdate)
                or (r32(yrdoy) >= r32(self.yrsim) and r32(mdate) <= r32(-99))
            ):
                # There is water available: is it needed?
                if r32(iirri) in ("A", "F"):
                    # The soil water content determines the demand.
                    atheta, swdef = swdeficit(dsoil, dlayr, dul, ll, nlayr, sw, thetau)
                    if r32(atheta) <= r32(r32(thetac) * r32(0.01)):
                        # A soil water deficit exists: automatic irrigation today.
                        if r32(iirri) == "A":
                            # Refill, and compensate for the water that evaporation and
                            # transpiration will take today: 5 mm on average.
                            irrapl = r32(r32(r32(swdef) * 10) + 5.0)
                            irrapl = r32(max(0.0, r32(irrapl)))
                        else:
                            irrapl = airamt
                else:
                    # Potential transpiration plus soil evaporation less infiltration
                    # (rainfall less runoff), accumulated.
                    self.accum_et = r32(
                        r32(r32(self.accum_et) + r32(r32(eop) + r32(evap)))
                        - r32(r32(rain) - r32(runoff))
                    )
                    self.accum_et = r32(max(0.0, r32(self.accum_et)))
                    if r32(self.accum_et) > r32(et_thresh):
                        if r32(iirri) == "E":
                            irrapl = r32(r32(r32(self.accum_et) * r32(thetau)) / 100.0)
                            irrapl = r32(max(0.0, r32(irrapl)))
                        else:
                            irrapl = r32(max(0.0, r32(airamt)))

                irrapl = r32(min(r32(irrapl), r32(avwatt)))

                if r32(self.airrcod) in (1, 2, 3, 4, 6):
                    self.til_irr = r32(r32(self.til_irr) + r32(irrapl))

                self.depir = r32(r32(self.depir) + r32(irrapl))
                if r32(self.depir) > r32(0.0001):
                    self.nap = r32(r32(self.nap) + 1)

        elif r32(iirri) in ("P", "W"):
            # As reported through the last reported day, then automatic: to refill the
            # profile (P) or with a fixed amount (W).
            if not self.julapl:
                # DSSAT-CSM would read the date of the last irrigation outside its array.
                raise ValueError(
                    f"irrigation option IRRIG = {iirri} needs at least one reported irrigation"
                )
            for date, amount in zip(self.julapl, self.amir):
                if r32(date) == r32(yrdoy):
                    self.depir = r32(r32(self.depir) + r32(amount))
                    self.nap = r32(r32(self.nap) + 1)
                elif r32(date) > r32(yrdoy):
                    break

            if r32(yrdoy) > r32(self.julapl[-1]) and (
                r32(yrdoy) >= r32(yrplt)
                and r32(yrdoy) <= r32(mdate)
                or (r32(yrdoy) >= r32(yrplt) and r32(mdate) <= r32(-99))
            ):
                # Past the end of the records: automatic irrigation.
                atheta, swdef = swdeficit(self.dsoil, dlayr, dul, ll, nlayr, sw, self.thetau)
                if r32(atheta) <= r32(r32(self.thetac) * r32(0.01)):
                    if r32(iirri) == "P":
                        irrapl = r32(r32(r32(swdef) * 10) + 5.0)
                        irrapl = r32(max(0.0, r32(irrapl)))
                    else:
                        irrapl = self.airamt
                    self.depir = r32(r32(self.depir) + r32(irrapl))
                    self.nap = r32(r32(self.nap) + 1)

        # Water table management
        if self.julwtb:
            dap = _dap(yrplt, yrdoy)
            for date, depth in zip(self.julwtb, self.wtabl):
                if (
                    r32(iirri) in ("R", "A")
                    and r32(yrdoy) == r32(date)
                    or (r32(iirri) == "D" and r32(dap) == r32(date))
                ):
                    self.mgmtwtd = depth
                    break

        # Irrigate
        if r32(self.effirr) > 0.0:
            self.irramt = r32(r32(self.depir) * r32(self.effirr))
        else:
            self.irramt = self.depir
        return self.irramt

    def integr(self) -> None:
        if r32(self.iirri) not in r32(ACTIVE) or r32(self.iswwat) != "Y":
            return
        if r32(self.depir) > r32(1e-05):
            self.totir = r32(r32(self.totir) + r32(self.depir))
            self.toteffirr = r32(r32(self.toteffirr) + r32(self.irramt))
            self.gswatused = r32(r32(self.gswatused) + r32(self.depir))
            self.dayssinceirrig = 1
            self.accum_et = 0.0
        else:
            # Keep track of the number of days since the last irrigation.
            self.dayssinceirrig = r32(r32(self.dayssinceirrig) + 1)


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


def _dap(yrplt: int, yrdoy: int) -> int:
    """Return the days after planting as ``MAX(0, TIMDIF(YRPLT, YRDOY))`` gives them."""
    return max(0, timdif(yrplt, yrdoy))


def check_level_order(levels: Sequence[Irrigation], level: int) -> None:
    """Stop, as ``IPIRR`` does, if the level that follows the one of the run has a lower number.

    ``IPIRR`` reads the irrigations of its level until a line of a higher one (``LN > LNIR``).
    It takes the lines of a lower level for irrigations of its own, starting with the line of
    the efficiency, whose third column is not the code of an operation: DSSAT-CSM stops ("Error
    in irrigation code"). The input routines of the other operations skip every other level.
    """
    numbers = [other.level for other in levels]
    if level in numbers:
        after = numbers[numbers.index(level) + 1 :]
        if after and after[0] < level:
            raise ValueError(
                f"the irrigation level {after[0]} comes after the level {level}, which the run "
                "uses: DSSAT-CSM reads its first line as an irrigation without a valid operation"
            )


def _read_events(
    level: Irrigation | None, iirri: str, yrsim: int, first_weather_date: int = -99
) -> list[list]:
    """Return the date, the operation and the amount of every event of the level (``IPIRR``).

    The input module reads and checks them whether the water balance is simulated or not: a
    wrong code or date, or a reported irrigation before the start of the simulation, stops
    DSSAT-CSM with ``WATER = N`` too. ``first_weather_date`` gives the century of the dates
    (`cropsimpy.core.dates.weather_century`).
    """
    records: list[list] = []
    for event in level.events if level is not None else []:
        code = (event.irop or "").strip()
        try:
            irrcod = int(code[2:5])
        except ValueError:
            raise ValueError(f"irrigation operation {code!r} is not valid") from None
        if irrcod < 1 or irrcod > 11:
            raise ValueError(f"irrigation operation {code!r} is not valid")
        if iirri == "D":
            # The reported value is a number of days after planting.
            if event.iday is None and event.idate is None:
                raise ValueError("an irrigation has no day")
            idlapl = event.iday if event.iday is not None else to_yrdoy(event.idate) % 100000
        elif event.idate is not None:
            idlapl = weather_century(to_yrdoy(event.idate), first_weather_date)
        elif event.iday is not None:
            # Even a short IDATE denotes a date: 21 is the day 21 of 2000 (Y4K_DOY)
            if iirri == "R" and event.iday % 1000 > 366:
                raise ValueError(f"invalid irrigation date (IDATE = {event.iday})")
            idlapl = weather_century(event.iday, first_weather_date)
        elif event.irval == 0.0 and irrcod <= 6:
            continue
        else:
            raise ValueError("an irrigation has no date")
        if iirri == "R" and idlapl < yrsim:
            raise ValueError("an irrigation is dated before the start of simulation")
        amt = as_written(_or_missing(event.irval), 1)
        records.append([idlapl, irrcod, amt])
        _old_rice_codes(records, event.iirv)
    return records


def _old_rice_codes(records: list[list], iirv: int | None) -> None:
    """Convert the old codes of the rice irrigations, as the input module does (``IPIRR``).

    In old experiment files a bund (``IR009``) or flood (``IR003``) record had in a fourth
    column (``IIRV``) 6 for a single flood irrigation or 7 or 8 for a permanent or continuous
    flood; the irrigations of that date are then flood irrigations to a depth (``IR006``) or
    constant flood depths (``IR011``). ``records`` holds the date, the operation and the
    amount of the events read so far, the last one being the record of ``iirv``.
    """
    idlapl, irrcd, _ = records[-1]
    perm = 0
    if irrcd in (3, 9) and iirv is not None and iirv > 0:
        perm = {6: 1, 7: 2, 8: 3}.get(iirv, 0)
        if perm > 0 and len(records) > 1:
            # The irrigation events read before for this date (some files have the
            # irrigation record before the bund record)
            for record in reversed(records[:-1]):
                if record[0] == idlapl and record[1] not in (7, 8, 9, 10):
                    record[1] = 6 if perm == 1 else 11
    if irrcd not in (7, 8, 9, 10) and perm > 0:
        records[-1][1] = 6 if perm == 1 else 11
