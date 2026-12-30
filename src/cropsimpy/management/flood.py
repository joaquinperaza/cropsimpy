"""Flooded fields: bunds, the flood water and its irrigation (DSSAT-CSM ``FLOOD_IRRIG``,
``PADDY_MGMT``).

A field with bunds holds the water that the soil does not take: rain and irrigation that do not
infiltrate stay on it as flood water, up to the height of the bunds, and what goes over them
runs off. The operations of the irrigation level of the experiment (``IROP``) that act on a
flooded field are:

| Code    | Operation                                                                    |
| ------- | ---------------------------------------------------------------------------- |
| ``IR006`` | An irrigation to a flood depth (mm): the water that fills the soil to saturation, keeps it there for the day and leaves the flood at that depth. |
| ``IR008`` | The percolation rate of a puddled field, mm/d.                             |
| ``IR009`` | The height of the bunds (mm). Its presence makes the field a flooded one.  |
| ``IR010`` | Puddling: the soil is saturated and drains only at the percolation rate, from the start of the season until 30 days without flood water after planting. |
| ``IR011`` | A flood depth (mm) kept day after day, until the next operation of this kind (0 ends it). It needs puddling and bunds. |

The irrigations ``IR001`` to ``IR005`` apply their amount as in an upland field. In a field with
bunds the operations are applied on their dates (on days after planting with the irrigation
option ``D``) whatever the irrigation option of the simulation controls, and the automatic
options apply no irrigation of their own; with ``N`` the irrigation module applies nothing,
and the bunds keep a height of 0 mm.

`FloodWat` is what the modules share about the flood (DSSAT-CSM's ``FloodWatType``); the
irrigation module (`cropsimpy.management.irrigation`) works out the irrigation of a flooded
field with `FloodIrrig`, and `PaddyMgmt` follows the depth of the flood water from day to day and
gives the values of ``FloodW.OUT``.

Fortran source: ``Management/Flood_Irrig.for`` (``FLOOD_IRRIG``, ``SW_DEF``),
``Management/Paddy_Mgmt.for`` (``PADDY_MGMT``) and ``Management/OpFlood.for`` (``OpFlood``,
the daily values of ``FloodW.OUT``); ``FloodWatType`` of ``Utilities/ModuleDefs.for``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from cropsimpy.core.dates import incyd_run, yr_doy
from cropsimpy.core.precision import rounded as r32


@dataclass
class FloodWat:
    """The water of a flooded field, as the modules share it (``FloodWatType``)."""

    # From the irrigation module
    bunded: bool = False  # The field has bunds today
    nbund: int = 0  # Number of bund heights of the irrigation level: a flooded field
    abund: float = 0.0  # Height of the bunds, mm
    pudperc: float = 0.0  # Percolation of a puddled field today, mm
    perc: float = 0.0  # Percolation rate, cm/d
    plowpan: float = 0.0  # Depth of the plow pan, m (ORYZA only)
    puddled: bool = False  # The soil is puddled
    # From PADDY_MGMT
    yrdry: int = -99  # The day after the flood water dried up
    yrwet: int = -99  # The day after the field was flooded
    flood: float = 0.0  # Depth of the flood water, mm
    frunoff: float = 0.0  # Water over the bunds today, mm
    totbundro: float = 0.0  # Water over the bunds since the start of the season, mm
    # From the soil-plant-atmosphere module (and PADDY_MGMT)
    cef: float = 0.0  # Evaporation of the flood water since the start of the season, mm
    ef: float = 0.0  # Evaporation of the flood water today, mm
    # From the water balance
    infilt: float = 0.0  # Infiltration today, mm
    runoff: float = 0.0  # Runoff today, mm


def sw_def(dlayr: Sequence[float], nlayr: int, sw: Sequence[float], sat: Sequence[float]) -> float:
    """Return the water that would bring every layer to saturation, mm (``SW_DEF``)."""
    tdsw = 0.0
    for layer in range(1, nlayr + 1):
        deficit = r32(r32(sat[layer]) - r32(sw[layer]))
        tdsw = r32(tdsw + r32(r32(deficit * r32(dlayr[layer])) * 10.0))
    return tdsw


@dataclass
class FloodDates:
    """The dates of the operations that ``FLOOD_IRRIG`` looks at, which it saves.

    It writes them on the first day on which the planting date is known. Until then it compares
    the day with those of the last season that had bunds, of this run or of one before it in the
    session: a run whose crop is planted automatically applies, before the planting, the
    irrigations that share a date with those of the run before. A season with fewer operations
    leaves the last dates of the one before, which it does not look at.
    """

    percdat: list[int] = field(default_factory=list)  # The percolation rates
    bunddat: list[int] = field(default_factory=list)  # The bund heights
    irrdat: list[int] = field(default_factory=list)  # The irrigations

    def copy(self) -> "FloodDates":
        return FloodDates(list(self.percdat), list(self.bunddat), list(self.irrdat))


class FloodIrrig:
    """The irrigation of a field with bunds (``FLOOD_IRRIG``).

    The operations are those that the irrigation module sorted: the dates (``YRDOY``, or days
    after planting with ``iirri`` = ``D``) and values of the bund heights (``ibdat``, ``bund``,
    mm), of the percolation rates (``ipdat``, ``iperc``, cm/d) and of the irrigations
    (``condat``, ``iirrcv``, the number of their operation, and ``cond``, their amounts or
    flood depths, mm). ``dates`` holds the dates that the season before left.

    The dates of the puddling are not among them. ``FLOOD_IRRIG`` was to puddle the soil again
    on its day, but it does not receive their number (its ``NPUD`` is a variable of its own that
    nothing sets, zero), so that a puddling undone by a dry spell is not done again.
    """

    def __init__(
        self,
        iirri: str,
        ibdat: Sequence[int],
        bund: Sequence[float],
        ipdat: Sequence[int],
        iperc: Sequence[float],
        condat: Sequence[int],
        iirrcv: Sequence[int],
        cond: Sequence[float],
        dates: FloodDates | None = None,
    ) -> None:
        self.iirri = iirri
        self.ibdat = list(ibdat)
        self.bund = list(bund)
        self.ipdat = list(ipdat)
        self.iperc = list(iperc)
        self.condat = list(condat)
        self.iirrcv = list(iirrcv)
        self.cond = list(cond)
        self.dates = dates if dates is not None else FloodDates()
        self.seasinit()

    def seasinit(self) -> None:
        self.bunded = False
        self.apwat = 0.0
        self.abund = 0.0
        self.perc = 0.0
        self.permw = 0.0  # The flood depth to keep, mm (0: none)
        self.pudperc = 0.0
        self.converted = False  # The dates are those of this season

    def rate(
        self,
        yrdoy: int,
        yrplt: int,
        rain: float,
        floodwat: FloodWat,
        dlayr: Sequence[float],
        nlayr: int,
        sw: Sequence[float],
        sat: Sequence[float],
    ) -> float:
        """Return the water applied today, mm (``DEPIR``).

        ``floodwat`` holds the flood water at the start of the day, with yesterday's
        infiltration and evaporation of the flood water.
        """
        flood = r32(floodwat.flood)
        infilt = r32(floodwat.infilt)
        ef = r32(floodwat.ef)
        depir = 0.0

        # If the operations are given as days after planting, convert them to dates. Only
        # once, when the planting date is known.
        if not self.converted and 0 < yrplt < 9999999:
            for saved, given in (
                (self.dates.percdat, self.ipdat),
                (self.dates.bunddat, self.ibdat),
                (self.dates.irrdat, self.condat),
            ):
                daily = self.iirri == "D"
                saved[: len(given)] = [incyd_run(yrplt, day) if daily else day for day in given]
            self.converted = True

        # Today's percolation rate
        for day, rate in zip(self.dates.percdat, self.iperc):
            if yrdoy == day:
                self.perc = r32(rate)

        if flood > 0.0:
            self.pudperc = r32(r32(self.perc) * 10.0)
            self.pudperc = min(self.pudperc, flood)
        else:
            self.pudperc = 0.0

        # The height of the bunds
        for day, height in zip(self.dates.bunddat, self.bund):
            if yrdoy == day:
                self.permw = 0.0
                self.abund = r32(height)  # mm
                self.bunded = self.abund > 0.0

        # Today's irrigations
        for day, code, value in zip(self.dates.irrdat, self.iirrcv, self.cond):
            if yrdoy != day:
                continue
            self.permw = 0.0
            if code == 6:
                # A single irrigation to a flood depth (mm) at the end of the day
                tdsw = sw_def(dlayr, nlayr, sw, sat)
                depir = r32(r32(r32(r32(value) + tdsw) - flood) - r32(rain))
                # Add the drainage: today's percolation of a puddled field, or yesterday's
                # infiltration
                if floodwat.puddled:
                    depir = r32(depir + self.pudperc)
                else:
                    depir = r32(depir + infilt)
                # Add yesterday's evaporation of the flood water
                depir = r32(depir + ef)
            elif 1 <= code <= 5:
                # An amount, as in the field schedule
                depir = r32(value)
            elif code == 11:
                # A flood depth kept day after day
                self.permw = max(0.0, r32(value))

        # Every day the permanent flood depth is kept, if there is one.
        if self.permw > 0.0:
            if not floodwat.puddled:
                # DSSAT-CSM stops: "Must set puddling and bund height to maintain a permanent
                # flood pool. IROP 11 must also include IROP 9 & 10."
                year, doy = yr_doy(yrdoy)
                raise ValueError(
                    f"{year} {doy:03d}: a constant flood depth (irrigation operation IR011) "
                    "needs puddling (IR010) and bunds (IR009)"
                )
            tdsw = sw_def(dlayr, nlayr, sw, sat)
            depir = r32(r32(r32(self.permw + tdsw) - flood) - r32(rain))
            if floodwat.puddled:
                depir = r32(depir + self.pudperc)
            else:
                depir = r32(depir + infilt)
            depir = r32(depir + ef)

        depir = max(0.0, depir)

        floodwat.bunded = self.bunded
        floodwat.abund = self.abund
        floodwat.pudperc = self.pudperc
        floodwat.perc = self.perc
        return depir


class PaddyMgmt:
    """The depth of the flood water from day to day (``PADDY_MGMT``).

    Its rate section, which undoes the puddling of a rice field that has been dry for 12 days
    after transplanting, is never called by the management module (``MGMTOPS``).
    """

    def __init__(self) -> None:
        self.ndry = 0  # Dry days after transplanting (rice)

    def seasinit(self, floodwat: FloodWat) -> None:
        """Every season the flood water starts at zero (sequences too)."""
        floodwat.cef = 0.0
        floodwat.ef = 0.0
        floodwat.flood = 0.0
        floodwat.frunoff = 0.0
        floodwat.totbundro = 0.0
        floodwat.yrdry = -99  # Day on which dry conditions exist after flooded
        floodwat.yrwet = -99  # Day on which flooded conditions exist after dry
        self.ndry = 0

    def integr(self, floodwat: FloodWat, yrdoy: int, rain: float, irramt: float) -> None:
        """Today's depth of the flood water and the water that runs over the bunds."""
        flood = r32(floodwat.flood)
        ef = r32(floodwat.ef)
        infilt = r32(floodwat.infilt)
        # PADDY_MGMT adds rain and irrigation before subtracting infiltration
        # and evaporation. Its REAL result is tomorrow's initial flood depth.
        after_infiltration = r32(r32(r32(flood + r32(rain)) + r32(irramt)) - infilt)
        if flood > 0.0:
            # Flooded at the beginning of the day
            flood = r32(after_infiltration - ef)
            if flood <= r32(0.001):
                # Not enough flood water: the evaporation is what there was.
                fl_deficit = -flood
                flood = 0.0
                ef = max(0.0, r32(ef - fl_deficit))
                # The drying processes start tomorrow, in the rates of the soil.
                floodwat.yrdry = incyd_run(yrdoy, 1)
        else:
            # Dry at the beginning of the day
            flood = max(0.0, after_infiltration)
            if flood > r32(0.001):
                # A new flood event: its processes start tomorrow.
                floodwat.yrwet = incyd_run(yrdoy, 1)
            else:
                flood = 0.0

        if flood > floodwat.abund:
            # Water over the bunds
            frunoff = r32(flood - floodwat.abund)
            flood = floodwat.abund
        else:
            frunoff = 0.0

        floodwat.totbundro = r32(floodwat.totbundro + frunoff)
        floodwat.cef = r32(floodwat.cef + ef)
        floodwat.ef = ef
        floodwat.flood = flood
        floodwat.frunoff = frunoff

    @staticmethod
    def daily_output(floodwat: FloodWat, rain: float, irramt: float) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``FloodW.OUT`` (``OpFlood``)."""
        return {
            "ABUND": floodwat.abund,
            "FLOD": floodwat.flood,
            "PRED": rain,
            "IRRD": irramt,
            "ROFD": floodwat.runoff,
            "EFAD": floodwat.ef,
            "INFD": floodwat.infilt,
            "FROD": floodwat.frunoff,
        }
