"""The reports of the management operations (DSSAT-CSM ``OpMgmt``).

DSSAT-CSM writes two files about the management of a season:

- ``MgmtOps.OUT``, one line a day with the operations to date: the irrigations, the tillage
  operations and the bulk density they leave, the fertilizer and the residue applications. Its
  columns depend on the options of the simulation that are on.
- ``MgmtEvent.OUT``, one line per event: the start of the simulation and the growth stages
  that the crop model reports, planting, every fertilizer, residue and irrigation application
  and every tillage operation, with their amounts, and at the end the share of the yield and
  of the by-product that was harvested.

`OpMgmt` gives the values of both: `OpMgmt.daily` the record of a day of ``MgmtOps.OUT`` and
`OpMgmt.events` the events of a day of ``MgmtEvent.OUT``, as dictionaries;
`format_event` writes an event as DSSAT-CSM writes its line.

Fortran source: ``OpMgmt`` in ``Management/MgmtOps.for``, the stage that ``OPVIEW``
(``Utilities/OPVIEW.for``) stores for it, and ``NAILUJ`` of ``Utilities/DATES.for``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import nint, single
from cropsimpy.core.precision import rounded, total

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def nailuj(juld: int, yr: int) -> tuple[str, int]:
    """Return the month (three capital letters) and the day of a day of the year (``NAILUJ``).

    Day 0 is returned as DSSAT-CSM returns it: day 0 of January.
    """
    leap = yr % 4 == 0 and (yr % 100 != 0 or yr % 400 == 0)
    days = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    nsum = 0
    for jcount in range(12):
        ndif = juld - nsum
        if ndif <= days[jcount]:
            return MONTHS[jcount], ndif
        nsum = nsum + days[jcount]
    # NAILUJ would leave the month and the day of its previous call.
    raise ValueError(f"day {juld} is not a day of year {yr}")


@dataclass
class EventDay:
    """What the events of a day are reported with: the date as DSSAT-CSM keeps it in ``OpMgmt``."""

    run: int  # Run number
    date: str  # "MMM DD, YYYY"
    doy: int  # Day of the year
    das: int  # Days after the start of the simulation
    dap: int  # Days after planting
    crop: str  # Crop code


def _event(day: EventDay, operation: str, **values) -> dict:
    return {
        "RUN": day.run,
        "DATE": day.date,
        "DOY": day.doy,
        "DAS": day.das,
        "DAP": day.dap,
        "CR": day.crop,
        "STAGE": None,
        "STNAME": "",
        "OPERATION": operation,
        **values,
    }


class OpMgmt:
    """The report of the management operations: one method per output of a day.

    ``iirri``, ``iferi``, ``iresi``, ``iswtil`` and ``iswche`` are the options of irrigation,
    fertilizer, residues, tillage and chemicals; ``iswnit``, ``iswpho`` and ``iswpot`` the
    switches of nitrogen, phosphorus and potassium; ``crop`` the code of the crop; ``idetr``
    the switch of the two reports (``OPOUT``).
    """

    def __init__(
        self,
        iirri: str,
        iferi: str,
        iresi: str,
        iswtil: str,
        iswche: str,
        iswnit: str,
        crop: str,
        iswpho: str = "N",
        iswpot: str = "N",
        run: int = 1,
        idetr: str = "Y",
    ) -> None:
        self.iirri = iirri
        self.iferi = iferi
        self.iresi = iresi
        self.iswtil = iswtil
        self.iswche = iswche
        self.iswnit = iswnit
        self.iswpho = iswpho
        self.iswpot = iswpot
        self.crop = crop
        self.run = run
        self.idetr = idetr
        # The daily file reports an option of irrigation, fertilizer, residues, tillage or
        # chemicals that is on
        self.irrigation = iirri != " " and iirri in "AFPWRDET"
        self.fertilizer = iferi != " " and iferi in "ARFD"
        self.residues = iresi != " " and iresi in "ANRFD"
        self.tillage = iswtil in ("Y", "R")
        self.operations = (
            self.irrigation
            or (iferi != " " and iferi in "AFRFD")
            or (iresi != " " and iresi in "ARFD")
            or self.tillage
            or iswche == "Y"
        )
        # Whether DSSAT-CSM writes the daily file (DPRINT)
        self.dprint = self.operations and idetr == "Y"
        # OpMgmt computes the date and the days after planting only when it writes the daily
        # file. These SAVE variables start at zero in the first run.
        self.year = 0
        self.doy = 0
        self.dap = 0
        # The growth stage that OPVIEW stored last: its number, date and name.
        self.istage = 0
        self.istgdoy = 0
        self.istname = ""
        self.date_txt = " " * 12  # The date of the events, "MMM DD, YYYY"
        self.unwritten: EventDay | None = None  # The last day of a run without the reports

    def keep_stage(self, previous: "OpMgmt") -> None:
        """Carry OPVIEW's last stage and the saved OpMgmt report date.

        A fallow can report the preceding harvest if it reaches that date again.
        OpMgmt refreshes YEAR, DOY and DAP only with DPRINT. Without daily
        operations, events use the previous report date and the current DAS. A run without
        the reports (``idetr`` N) refreshes none of them either.
        This affects neither the simulation clock nor the crop's state.
        """
        self.year = previous.year
        self.doy = previous.doy
        self.dap = previous.dap
        self.date_txt = previous.date_txt
        self.istage = previous.istage
        self.istgdoy = previous.istgdoy
        self.istname = previous.istname

    def opview(self, yrdoy: int, stgdoy: Sequence[int], stname: Sequence[str]) -> None:
        """Store the growth stage reached today, as ``OPVIEW`` does for the crop models it serves.

        ``stgdoy`` and ``stname`` are the dates and the names of the stages (index 0 not used).
        Of the stages of a day, the one with the highest number is kept.
        """
        for i in range(1, 21):
            if yrdoy == stgdoy[i] and stname[i].strip():
                self.istage = i
                self.istgdoy = stgdoy[i]
                self.istname = stname[i]

    def _day(self, yrdoy: int, das: int, yrplt: int) -> EventDay:
        if self.idetr != "Y":
            # DSSAT-CSM writes no report and what OpMgmt keeps does not change: the events that
            # cropsimpy gives all the same have their own date
            year, doy = yr_doy(yrdoy)
            rmon, nday = nailuj(doy, year)
            dap = max(0, timdif(yrplt, yrdoy)) if yrplt > 0 else 0
            date = f"{rmon}{nday:3d}, {year:4d}"
            self.unwritten = EventDay(self.run, date, doy, das, dap, self.crop)
            return self.unwritten
        if self.dprint:
            self.dap = max(0, timdif(yrplt, yrdoy)) if yrplt > 0 else 0
            self.year, self.doy = yr_doy(yrdoy)
        rmon, nday = nailuj(self.doy, self.year)
        self.date_txt = f"{rmon}{nday:3d}, {self.year:4d}"
        return EventDay(self.run, self.date_txt, self.doy, das, self.dap, self.crop)

    def daily(
        self,
        yrdoy: int,
        das: int,
        yrplt: int,
        nap: int,
        totir: float,
        tillno: int,
        tildate: int,
        tildep: float,
        nlayr: int,
        bd: Sequence[float],
        dlayr: Sequence[float],
        napfer: int,
        amtfer: float,
        napres: int,
        cumresn: float,
        cumresp: float,
        napfer_p: int = 0,
        amtfer_p: float = 0.0,
        napfer_k: int = 0,
        amtfer_k: float = 0.0,
    ) -> dict[str, float] | None:
        """Return the values that DSSAT writes to ``MgmtOps.OUT`` today, ``None`` if it writes none.

        The columns are those of the options that are on: the irrigations (number and amount
        to date), the tillage (number of operations, depth of today's, the depth of the top
        three layers and their mean bulk density, in which a layer that the soil does not have
        counts with its values of -99), the fertilizer (number and N to date, when
        N is simulated; P and K the same when they are) and the residues (number, and their N
        and P to date).
        """
        if not self.operations:
            return None
        dap = max(0, timdif(yrplt, yrdoy)) if yrplt > 0 else 0
        year, doy = yr_doy(yrdoy)
        record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": das, "DAP": dap}
        if self.irrigation:
            record["IR#C"] = nap
            record["IRRC"] = nint(totir)
        if self.tillage:
            depth = tildep if yrdoy == tildate else 0.0
            # The bulk density of the top three layers, as tillage leaves it
            bdavg3 = 0.0
            cumdep = 0.0
            for layer in range(1, 4):
                density, thickness = -99.0, -99.0  # Of a layer below the soil (SOILDYN)
                if layer <= nlayr:
                    density, thickness = rounded(bd[layer]), rounded(dlayr[layer])
                # In REAL (for the crops simulated so): 1.3995 prints as 1.400 or 1.399.
                bdavg3 = rounded(bdavg3 + rounded(density * thickness))
                cumdep = rounded(cumdep + thickness)
            bdavg3 = rounded(bdavg3 / cumdep)
            record["TL#C"] = tillno
            record["TLDD"] = nint(depth)
            record["DLYR3"] = nint(cumdep)
            record["TLBD"] = bdavg3
        if self.fertilizer and self.iswnit == "Y":
            record["NAPC"] = napfer
            record["NICM"] = nint(amtfer)
        if self.fertilizer and self.iswpho != "N":
            record["PAPC"] = napfer_p
            record["PICM"] = nint(amtfer_p)
        if self.fertilizer and self.iswpot == "Y":
            record["KAPC"] = napfer_k
            record["KICM"] = nint(amtfer_k)
        if self.residues:
            record["R#AC"] = napres
            record["RESNC"] = nint(cumresn)
            record["RESPC"] = nint(cumresp)
        return record

    def events(
        self,
        yrdoy: int,
        das: int,
        yrplt: int,
        fertday: int,
        fert_n: float,
        resdat: int,
        reswt: float,
        tildate: int,
        tildep: float,
        irramt: float,
        depir: float,
        fert_p: float = 0.0,
        fert_k: float = 0.0,
        ish_date: int = -99,
        ish_wt: float = -99.0,
    ) -> list[dict]:
        """Return the events of a day of ``MgmtEvent.OUT``.

        ``ish_date`` and ``ish_wt`` are the date and the weight of the last in-season harvest
        (``MHARVEST`` of ModuleData, which the fresh weight routine of CROPGRO sets).

        ``fertday`` is the date of today's fertilizer application, if any, and ``fert_n``,
        ``fert_p`` and ``fert_k`` the N, P and K it added to the soil (kg/ha); the event gives
        those of the elements that are simulated. ``resdat`` the date of the last residue
        application and
        ``reswt`` its dry matter (kg/ha); ``tildate`` and ``tildep`` the date and the depth of
        the last tillage operation; ``irramt`` the irrigation that reached the soil today and
        ``depir`` the water applied (mm).
        """
        day = self._day(yrdoy, das, yrplt)
        found = []
        if yrdoy == yrplt and self.crop != "FA":
            found.append(_event(day, "Planting"))
        if yrdoy == self.istgdoy:
            found.append(_event(day, "", STAGE=self.istage, STNAME=self.istname))
        if yrdoy == fertday:
            values: dict = {}
            if self.iswnit == "Y":
                values = {"QUANTITY": fert_n, "UNIT": "kg[N]/ha"}
            if self.iswpho != "N":
                values["QUANTITY_P"] = fert_p
            if self.iswpot == "Y":
                values["QUANTITY_K"] = fert_k
            found.append(_event(day, "Fertilizer", **values))
        if yrdoy == resdat:
            found.append(_event(day, "Organic matter", QUANTITY=reswt, UNIT="kg[DM]/ha"))
        if yrdoy == tildate:
            found.append(_event(day, "Tillage", QUANTITY=tildep, UNIT="cm"))
        if irramt > 1.0e-6:
            found.append(_event(day, "Irrigation", QUANTITY=depir, UNIT="mm"))
        if yrdoy == ish_date:
            # In-season harvest or mow operation
            found.append(_event(day, "Harvest", QUANTITY=ish_wt, UNIT="kg/ha"))
        return found

    def seasend(
        self,
        das: int,
        harvfrac: Sequence[float],
        hwah: float,
        bwah: float,
        harvres: Sequence[float] = (),
        yrdoy: int = 0,
        ish_date: int = -99,
        ish_wt: float = -99.0,
    ) -> list[dict]:
        """Return the events of the end of the season: the end of the simulation and the harvest.

        ``harvfrac`` holds the fractions of the yield and of the by-product harvested, ``hwah``
        the yield harvested and ``bwah`` the by-product harvested, kg/ha, as ``OPSUM`` has them
        (the by-product in tenths, which the line prints times 10). In sequence and
        farm runs, ``harvres`` holds the residues in kg/ha at the surface and by layer.
        """
        # The date of the last daily output, as OpMgmt keeps it: blank if there was none.
        day = EventDay(self.run, self.date_txt, self.doy, das, self.dap, self.crop)
        if self.unwritten is not None:
            day = replace(self.unwritten, das=das)
        found = []
        if yrdoy == ish_date:
            # An in-season harvest on the last day, which the daily output did not report
            found.append(_event(day, "Harvest", QUANTITY=ish_wt, UNIT="kg/ha"))
        found.append(_event(day, "End simulation"))
        end = found[-1]
        if self.crop != "FA":
            end["HARVESTED"] = [
                {
                    "PERCENT": single(harvfrac[0] * 100.0),
                    "TEXT": " % yield harvested",
                    "AMOUNT": hwah,
                },
                {
                    "PERCENT": single(harvfrac[1] * 100.0),
                    "TEXT": " % by-product harv",
                    "AMOUNT": rounded(bwah * 10.0),
                },
            ]
            if harvres:
                # OpMgmt sums the entire profile before subtracting layer zero.
                surface = harvres[0]
                roots = rounded(total(harvres) - surface)
                for name, amount in (("Surface", surface), ("Root", roots)):
                    if amount > 0:
                        end.setdefault("CARRYOVER", []).append(
                            {"TEXT": name + " residue carryover", "AMOUNT": amount}
                        )
        return found


def _f(value: float, width: int, decimals: int) -> str:
    """Write a number as gfortran's ``Fw.d`` does (``*`` when it does not fit).

    Both round to the nearest, ties to even, from the exact binary value; with no decimals
    gfortran ends the number with a point.
    """
    if decimals == 0:
        text = f"{value:{width - 1}.0f}."
    else:
        text = f"{value:{width}.{decimals}f}"
    if len(text) > width:
        return "*" * width
    return text


def _head(event: dict) -> str:
    return (
        f"{event['RUN']:4d} {event['DATE']:12s}  {event['DOY']:03d} {event['DAS']:6d} "
        f"{event['DAP']:6d}  {event['CR']:2s}"
    )


def format_event(event: dict) -> list[str]:
    """Return the lines that DSSAT-CSM writes to ``MgmtEvent.OUT`` for an event."""
    head = _head(event)
    operation = event["OPERATION"]
    if event["STAGE"] is not None:
        return [f"{head}  {event['STAGE']:02d} {event['STNAME']}"]
    text = f"{head:56s}{operation:15s}"
    if operation == "Fertilizer":
        if "QUANTITY" in event:
            text = text + _f(event["QUANTITY"], 7, 0) + " kg[N]/ha"
        if "QUANTITY_P" in event:
            text = text + ";" + _f(event["QUANTITY_P"], 7, 0) + " kg[P]/ha"
        if "QUANTITY_K" in event:
            text = text + ";" + _f(event["QUANTITY_K"], 7, 0) + " kg[K]/ha"
        return [text + " "]
    if operation == "Organic matter":
        return [f"{text}{nint(event['QUANTITY']):7d} kg[DM]/ha"]
    if operation in ("Tillage", "Irrigation"):
        return [f"{text}{_f(event['QUANTITY'], 7, 1)} {event['UNIT']}"]
    if operation == "Harvest":
        return [f"{text}{_f(event['QUANTITY'], 7, 0)} {event['UNIT']}"]
    lines = [text]
    for harvested in event.get("HARVESTED", []):
        line = f"{'':44s}{_f(harvested['PERCENT'], 6, 1)}{harvested['TEXT']}"
        lines.append(f"{line:71s}{_f(harvested['AMOUNT'], 7, 0)} kg/ha")
    for residue in event.get("CARRYOVER", []):
        lines.append(f"{'':45s}{residue['TEXT']:26s}{_f(residue['AMOUNT'], 7, 0)} kg/ha")
    return lines
