"""The water balance of the season and its reports (DSSAT-CSM ``Wbal``).

DSSAT-CSM checks its soil water balance in two files. ``SoilWatBal.OUT`` has, when the
verbosity of the outputs (``VBOSE``) is ``A`` or ``D``, a table of the water of the soil, of
the flood, of the snow and of the mulch every day, with what came in (irrigation, rain, the
water of new residues, lateral flow) and what went out (mulch and soil evaporation, drainage,
runoff, water over the bunds, transpiration, evaporation of the flood water, tile drainage),
and the balance of the day and its sum. At the end of the season it adds a report of the
seasonal balance. ``SWBalSum.OUT`` holds the seasonal balance on one line.

The balances are residuals of sums that DSSAT-CSM computes in single precision: they are
zero but for the rounding of those sums.

Fortran source: ``Soil/SoilWater/WBAL.for`` (``Wbal``), which ``Soil/SoilWater/WATBAL.for``
calls in its ``SEASINIT``, ``OUTPUT`` and ``SEASEND`` phases.
"""

from cropsimpy.core.dates import incdat, yr_doy
from cropsimpy.core.fortran import f_fmt, i_fmt, single, tab
from cropsimpy.core.precision import crop_real, rounded
from cropsimpy.soil.formats import filex_name, report_text


def _balance(*terms: float) -> float:
    """Accumulate WBAL's signed terms in source order, including storage changes."""
    f = single if crop_real() else float
    result = 0.0
    for term in terms:
        result = f(result + f(term))
    return result


class Wbal:
    """The reports of the soil water balance: one method per phase.

    ``daily`` is true when DSSAT-CSM writes the daily table of ``SoilWatBal.OUT`` (``VBOSE``,
    ``IDETL``, is ``A`` or ``D``); ``meinf`` is the infiltration method, with which the mulch
    holds water (``R``, ``S`` or ``M``).
    """

    def __init__(self, daily: bool, meinf: str) -> None:
        self.daily_table = daily
        self.meinf = meinf
        self.daily: list[dict[str, float]] = []  # The daily table of SoilWatBal.OUT
        self.tswini = 0.0  # Water in the profile when the season starts, cm
        self.tswy = 0.0  # ... yesterday
        self.floodi = 0.0  # Flood water when the season starts, mm
        self.floody = 0.0
        self.snowi = 0.0  # Snow when the season starts, mm
        self.snowy = 0.0
        self.mwi = 0.0  # Water in the mulch when the season starts, mm
        self.mwy = 0.0
        self.cumwbal = 0.0  # Sum of the daily balances, mm
        self.cumreswatadd = 0.0  # Water that came with new residues, mm
        self.cummulevap = 0.0  # Evaporation from the mulch, mm
        self.cumnetlatflow = 0.0  # Lateral flow into the profile, mm

    def seasinit(
        self,
        yrdoy: int,
        das: int,
        tsw: float,
        flood: float,
        snow: float,
        mulchwat: float,
        mulchevap: float,
    ) -> None:
        """Start a season (``SEASINIT``).

        ``tsw`` is the water in the profile (cm), ``flood`` the depth of the flood water,
        ``snow`` the snow on the ground and ``mulchwat`` the water held by the mulch (mm), as
        the water balance has them when the season starts; ``mulchevap`` is the evaporation
        from the mulch that the mulch holds (mm).
        """
        flood = max(flood, 0.0)
        self.tswini = tsw
        self.tswy = self.tswini
        self.floodi = flood
        self.floody = flood
        self.snowi = snow
        self.snowy = snow
        self.mwi = mulchwat
        self.mwy = mulchwat
        self.cumwbal = 0.0
        self.cumreswatadd = 0.0
        self.cummulevap = 0.0
        self.cumnetlatflow = 0.0
        self.daily = []
        if self.daily_table:
            # The initial conditions are dated the day before the season starts.
            year, doy = yr_doy(incdat(yrdoy, -1))
            record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": das}
            record.update(
                {
                    "SWTD": rounded(self.tswini * 10.0),
                    "FWTD": flood,
                    "SNOWD": snow,
                    "MWTD": mulchwat,
                    "IRRD": 0.0,
                    "PRED": 0.0,
                    "RESAD": 0.0,
                    "LFLOD": 0.0,
                    "MEVAP": mulchevap,
                }
            )
            for code in ("DRND", "ROFD", "FROD", "ESAD", "EPAD", "EFAD", "TDFD", "WBAL"):
                record[code] = 0.0
            record["CUMWBAL"] = 0.0
            self.daily.append(record)

    def output(
        self,
        yrdoy: int,
        das: int,
        tsw: float,
        flood: float,
        snow: float,
        mulchwat: float,
        mulchevap: float,
        reswatadd: float,
        irramt: float,
        rain: float,
        netlatflow: float,
        drain: float,
        runoff: float,
        frunoff: float,
        es: float,
        ep: float,
        ef: float,
        tdfd: float,
    ) -> None:
        """Add today's values (``OUTPUT``).

        ``reswatadd`` is the water that came with today's new residues, ``irramt`` the
        irrigation that reached the soil, ``netlatflow`` the lateral flow into the profile,
        ``frunoff`` the water that went over the bunds, ``es``, ``ep`` and ``ef`` the soil
        evaporation, the transpiration and the evaporation of the flood water (all mm), and
        ``tdfd`` the flow through the tile drains (cm).
        """
        flood = max(flood, 0.0)
        if self.daily_table:
            # Change in storage = inflows - outflows; balance = inflows - outflows - change
            wbalan = _balance(
                irramt,
                rain,
                reswatadd,
                netlatflow,
                -mulchevap,
                -drain,
                -runoff,
                -frunoff,
                -es,
                -ep,
                -ef,
                -tdfd * 10.0,
                -tsw * 10.0,
                self.tswy * 10.0,
                -flood,
                self.floody,
                -snow,
                self.snowy,
                -mulchwat,
                self.mwy,
            )
            self.cumwbal = _balance(self.cumwbal, wbalan)
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "SWTD": rounded(tsw * 10.0),
                    "FWTD": flood,
                    "SNOWD": snow,
                    "MWTD": mulchwat,
                    "IRRD": irramt,
                    "PRED": rain,
                    "RESAD": reswatadd,
                    "LFLOD": netlatflow,
                    "MEVAP": mulchevap,
                    "DRND": drain,
                    "ROFD": runoff,
                    "FROD": frunoff,
                    "ESAD": es,
                    "EPAD": ep,
                    "EFAD": ef,
                    "TDFD": rounded(tdfd * 10.0),
                    "WBAL": wbalan,
                    "CUMWBAL": self.cumwbal,
                }
            )
            # Save values for comparison tomorrow
            self.tswy = tsw
            self.floody = flood
            self.snowy = snow
            self.mwy = mulchwat

        f = single if crop_real() else float
        self.cummulevap = f(self.cummulevap + f(mulchevap))
        self.cumreswatadd = f(self.cumreswatadd + f(reswatadd))
        self.cumnetlatflow = f(self.cumnetlatflow + f(netlatflow))

    def seasend(
        self,
        yrsim: int,
        yrdoy: int,
        tsw: float,
        flood: float,
        snow: float,
        mulchwat: float,
        toteffirr: float,
        crain: float,
        tdrain: float,
        tdfc: float,
        trunof: float,
        ces: float,
        cep: float,
        ceo: float,
        nbund: int,
        cef: float,
        totbundro: float,
    ) -> tuple[str, float]:
        """Return the seasonal report of ``SoilWatBal.OUT`` and the seasonal balance (mm).

        ``toteffirr`` is the irrigation that reached the soil in the season, ``ces``, ``cep``
        and ``ceo`` the soil evaporation, the transpiration and the potential
        evapotranspiration of the season, ``cef`` the evaporation of the flood water and
        ``totbundro`` the water that went over the bunds (all mm); ``tdfc`` is the flow through
        the tile drains (cm).
        """
        flood = max(flood, 0.0)
        yr1, dy1 = yr_doy(yrsim)
        yr2, dy2 = yr_doy(yrdoy)
        lines = [
            "",
            "!     WATER BALANCE PARAMETERS",
            tab("!     ========================", 48) + "--mm--",
            "",
        ]

        def labelled(label: str, value: float, column: int = 44, width: int = 10) -> str:
            return tab("!     " + label, column) + f_fmt(value, width, 2)

        def dated(label: str, year: int, doy: int, value: float) -> str:
            text = "!     " + label + i_fmt(year, 5) + "/" + i_fmt(doy, 3, 3)
            return tab(text, 44) + f_fmt(value, 10, 2)

        # WBAL evaluates the unit conversions and CES + CEP as REAL before
        # the F10.2 edit descriptor rounds the result to hundredths of a mm.
        lines += [
            dated("Soil H20 (start) on Year/day", yr1, dy1, rounded(self.tswini * 10)),
            dated("Soil H20 (final) on Year/day", yr2, dy2, rounded(tsw * 10)),
            labelled("Effective Irrigation", toteffirr),
            labelled("Precipitation", crain),
            labelled("Water added with new mulch", self.cumreswatadd),
            labelled("Net lateral flow", self.cumnetlatflow),
            labelled("Drainage", tdrain),
            labelled("Tiledrain flow", rounded(tdfc * 10.0)),
            labelled("Runoff", trunof),
            labelled("Mulch evaporation", self.cummulevap),
            labelled("Soil Evaporation", ces),
            labelled("Transpiration", cep),
            labelled("Total evapotranspiration", rounded(ces + cep)),
            labelled("Total potential evapotranspiration", ceo),
        ]

        # The seasonal report recomputes the balance from accumulated fluxes.
        # Its residual is not the sum of the daily balances.
        wbalan = _balance(
            self.tswini * 10.0,
            -tsw * 10.0,
            toteffirr,
            crain,
            self.cumreswatadd,
            self.cumnetlatflow,
            -self.cummulevap,
            -tdrain,
            -trunof,
            -ces,
            -cep,
            -tdfc * 10.0,
        )

        if snow > 0.0 or self.snowi > 0.0:
            lines += [
                "",
                labelled("Initial snow accumulation ", self.snowi),
                labelled("Final snow accumulation ", snow),
            ]
            wbalan = _balance(wbalan, -snow, self.snowi)

        if self.meinf in ("R", "S", "M"):
            lines += [
                "",
                labelled("Initial mulch water content ", self.mwi),
                labelled("Final mulch water content ", mulchwat),
            ]
            wbalan = _balance(wbalan, -mulchwat, self.mwi)

        if nbund > 0:
            lines += [
                "",
                labelled("Initial flood depth     ", self.floodi),
                labelled("Final flood depth       ", flood),
                labelled("Flood pool evaporation  ", cef),
                labelled("Runoff over bund        ", totbundro),
            ]
            wbalan = _balance(wbalan, -flood, self.floodi, -cef, -totbundro)

        lines += ["", tab("!     Final Balance ", 42) + f_fmt(wbalan, 12, 3), ""]
        return report_text(lines), wbalan

    def summary(
        self,
        run: int,
        filex: str,
        trtnum: int,
        crop: str,
        tsw: float,
        mulchwat: float,
        flood: float,
        snow: float,
        crain: float,
        toteffirr: float,
        cevap: float,
        cep: float,
        trunof: float,
        tdrain: float,
        tdfc: float,
        wbalan: float,
    ) -> dict[str, float | int | str]:
        """Return the line of ``SWBalSum.OUT``, by its column codes.

        ``cevap`` is the evaporation of the season from the soil, the mulch and the flood water
        (mm) and ``wbalan`` the seasonal balance that `seasend` returns.
        """
        return {
            "Run": run,
            "FILEX": filex_name(filex),
            "TN": trtnum,
            "CR": crop,
            "SWTDi": rounded(self.tswini * 10),
            "MWTDi": self.mwi,
            "FWTDi": self.floodi,
            "SNOWDi": self.snowi,
            "SWTD": rounded(tsw * 10),
            "MWTD": mulchwat,
            "FWTD": max(flood, 0.0),
            "SNOWD": snow,
            "PRCM": crain,
            "IRRC": toteffirr,
            "LATFC": self.cumnetlatflow,
            "RESAC": self.cumreswatadd,
            "ESCM": cevap,
            "EPCM": cep,
            "ROCM": trunof,
            "DRCM": tdrain,
            "TDFC": rounded(tdfc * 10.0),
            "CUMWBAL": wbalan,
        }
