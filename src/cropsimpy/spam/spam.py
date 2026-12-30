"""The soil-plant-atmosphere module (DSSAT-CSM ``SPAM``).

Every day the module computes the potential evapotranspiration and divides it between the
soil, the mulch and the crop; then it works out how much the soil actually evaporates and how
much water the roots can take up and do take up. It also computes the temperature of the soil.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

The potential evapotranspiration is computed by the method of the simulation option ``EVAPO``
(see `cropsimpy.spam.pet`). With the ASCE methods (S and T) it comes with a dual crop
coefficient that also gives the potential evaporation of the soil and the potential
transpiration; with the others these come from the leaf area index of the crop.

The evaporation from the soil is computed by one of two methods (simulation option ``MESEV``):
R, the two-stage method of Ritchie, which takes it from the top layer, or S, the method of
Suleiman and Ritchie, which takes it from every layer. The mulch evaporates first, unless the
option ``INFIL`` leaves its effects out (any value but R, S and M).

In a field with bunds the flood water evaporates before the soil (`cropsimpy.spam.pet.flood_evap`,
less what the canopy intercepts); the soil evaporates only what the flood water could not
give, and the albedo of a flooded surface is 0.05.

The temperature of the soil is computed by the method of the simulation option ``METMP``: D,
DSSAT's (the improved method of Kimball, the default) or R, the earlier method of DSSAT (both
`cropsimpy.spam.stemp`), or E, EPIC's (`cropsimpy.spam.stemp_epic`).

Fortran source: ``SPAM/SPAM.for`` (``SPAM``, ``FLOOD_EVAP``) and the daily values that
``OPSPAM`` of ``SPAM/SPSUBS.for`` writes to ``ET.OUT``.
"""

from collections.abc import Sequence
from typing import Any

from cropsimpy.core.control import Control
from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded
from cropsimpy.soil.mulch import Mulch, mulch_evap
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.esr_soilevap import esr_soilevap
from cropsimpy.spam.pet import PetState, flood_evap, pet, pse
from cropsimpy.spam.rootwu import RootWu
from cropsimpy.spam.soilev import SoilEv
from cropsimpy.spam.spsubs import xtract
from cropsimpy.spam.stemp import Stemp
from cropsimpy.spam.stemp_epic import SoiltEpicMemory, StempEpic
from cropsimpy.spam.trans import trans
from cropsimpy.weather.weathr import WeatherVars


class Spam:
    """The soil-plant-atmosphere module: one method per phase."""

    def __init__(
        self,
        soilprop: SoilProp,
        crop: str,
        iswwat: str,
        meevp: str = "R",
        meinf: str = "S",
        mesev: str = "R",
        metmp: str = "D",
        control: Control | None = None,
        epic_memory: SoiltEpicMemory | None = None,
    ) -> None:
        """``control`` is the control variable of the run, which the EPIC soil temperature
        reads when the season starts, and ``epic_memory`` what ``SOILT_EPIC`` kept from the
        runs before in the session (a new one in the first)."""
        self.soilprop = soilprop
        self.crop = crop
        self.iswwat = iswwat
        self.meevp = meevp
        self.meinf = meinf
        self.mesev = mesev
        self.metmp = metmp
        self.control = control if control is not None else Control()
        # The crop coefficients of the ASCE methods (-99 with the others) and what the
        # evapotranspiration routines keep from day to day. ``petstate.skc`` and
        # ``petstate.kcbmax`` are the coefficients of the species, which the crop module reads.
        self.petstate = PetState()
        self.yrsim = 0  # First day of the simulation
        # What SOILT_EPIC keeps from one run of the session to the next
        self.epic_memory = epic_memory if epic_memory is not None else SoiltEpicMemory()
        self.stemp: Stemp | StempEpic
        if metmp == "E":
            self.stemp = StempEpic(soilprop, iswwat, self.epic_memory)
        else:
            self.stemp = Stemp(soilprop, iswwat, metmp)
        self.rootwu = RootWu()
        self.soilev = SoilEv()
        self.eo = 0.0  # Potential evapotranspiration, mm/d
        self.eop = 0.0  # Potential transpiration, mm/d
        self.eos = 0.0  # Potential soil evaporation, mm/d
        self.ep = 0.0  # Transpiration, mm/d
        self.es = 0.0  # Evaporation from the soil, mm/d
        self.em = 0.0  # Evaporation from the mulch, mm/d
        self.ef = 0.0  # Evaporation from the flood water, mm/d
        self.et = 0.0  # Evapotranspiration, mm/d
        self.evap = 0.0  # Evaporation from the soil, the mulch and the flood water, mm/d
        self.trwu = 0.0  # Root water uptake, cm/d
        self.trwup = 0.0  # Potential root water uptake, cm/d
        self.rwu: list[float] = [0.0] * (NL + 1)  # Root water uptake by layer, cm/d
        self.swdeltx: list[float] = [0.0] * (NL + 1)  # Change of water content with uptake
        self.es_lyr: list[float] = [0.0] * (NL + 1)  # Evaporation from each layer, mm/d
        # Upward flow from each layer with the evaporation of the Suleiman-Ritchie method, cm/d
        self.upflow: list[float] = [0.0] * (NL + 1)
        self.ceo = self.cep = self.ces = self.cet = self.cem = self.cef = self.cevap = 0.0
        # OPSPAM's sums of the values of ET.OUT since its last line, kept only when the daily
        # files are written every FROPT > 1 days (`keep_means`)
        self.et_means: EtMeans | None = None

    def keep_means(self, keep: bool) -> None:
        """Keep the sums of the means of ``ET.OUT`` (see `EtMeans`), or not.

        DSSAT writes ``ET.OUT`` every ``FROPT`` days with the means of the days since its line
        before; with a frequency of 1 they are the values of the day, and nothing is summed.
        """
        self.et_means = EtMeans() if keep else None

    def add_to_means(self, srad: float, tmax: float, tmin: float) -> None:
        """Add today's values to the sums of the means of ``ET.OUT`` (``OPSPAM``, ``INTEGR``).

        Call it once a day after `integr`, with the solar radiation and the temperatures of
        the day, when `keep_means` is on.
        """
        m = self.et_means
        assert m is not None
        refet = self.petstate.refet
        m.navwb = m.navwb + 1
        # OPSPAM adds in REAL (for the crops simulated so): a mean such as 2.0705 falls on
        # either side of its last printed digit.
        r = rounded
        m.efaa = r(m.efaa + r(self.ef))
        m.emaa = r(m.emaa + r(self.em))
        m.epaa = r(m.epaa + r(self.ep))
        m.esaa = r(m.esaa + r(self.es))
        m.etaa = r(m.etaa + r(self.et))
        m.eoaa = r(m.eoaa + r(self.eo))
        m.eopa = r(m.eopa + r(self.eop))
        m.eosa = r(m.eosa + r(self.eos))
        m.avtmx = r(m.avtmx + r(tmax))
        m.avtmn = r(m.avtmn + r(tmin))
        m.avsrad = r(m.avsrad + r(srad))
        m.keaa = r(m.keaa + r(r(r(r(self.es) + r(self.em)) + r(self.ef)) / r(refet)))
        m.kbsa = r(m.kbsa + r(r(self.ep) / r(refet)))
        m.kcaa = r(m.kcaa + r(r(self.et) / r(refet)))
        m.refa = r(m.refa + r(refet))
        m.avrwup = r(m.avrwup + r(self.trwup))
        m.avrwu = r(m.avrwu + r(self.trwu))

    @property
    def st(self) -> list[float]:
        return self.stemp.st

    def seasinit(
        self,
        sw: Sequence[float],
        weather: WeatherVars,
        doy: int,
        carry: bool = False,
        swi: Sequence[float] | None = None,
        mulchmass: float = 0.0,
    ) -> None:
        """Start a season. ``carry``: a run of a sequence after the first, whose soil
        temperature goes on from the run before (STEMP initializes it only in the first).

        The EPIC soil temperature reads the initial water content of the layers, ``swi`` (that
        which the water balance read; ``sw`` if not given), and the mass of the mulch when the
        season starts, ``mulchmass`` (kg/ha), and decides itself from the control variable
        what a run of a sequence initializes.
        """
        s = self.soilprop
        self.ef = self.cef = 0.0
        self.em = self.cem = 0.0
        self.eo = self.ceo = 0.0
        self.ep = self.eop = self.cep = 0.0
        self.es = self.eos = self.ces = 0.0
        self.et = self.cet = 0.0
        self.evap = self.cevap = 0.0
        self.swdeltx = [0.0] * (NL + 1)
        self.trwu = 0.0
        kept = self.trwup
        self.trwup = 0.0
        self.rwu = [0.0] * (NL + 1)
        self.es_lyr = [0.0] * (NL + 1)
        self.upflow = [0.0] * (NL + 1)
        self.petstate.et0 = [0.0] * len(self.petstate.et0)
        # CONTROL % YRSIM: the weather of a season without a date of start is that of a day of
        # the run before
        self.yrsim = self.control.yrsim if self.control.yrsim > 0 else weather.yrdoy
        if self.et_means is not None:
            self.et_means.reset()  # OPSPAM, SEASINIT

        if self.meevp == "Z":
            # The hourly energy balance (ETPHOT) computes the soil temperature, the root water
            # uptake and the evaporation: SPAM starts none of their routines, and the soil
            # temperature stays that of the run before until ETPHOT sets it. Nor is the
            # potential root water uptake set to zero, but by ETPHOT when it starts a crop
            # with a water balance: in a fallow it stays that of the last day of the run
            # before (TWUPD of ET.OUT).
            self.trwup = kept
            return
        stemp = self.stemp
        if isinstance(stemp, StempEpic):
            stemp.seasinit(
                self.control.run, self.control.rnmode, sw if swi is None else swi,
                weather.tavg, weather.tmax, weather.tmin, weather.tav, mulchmass,
            )  # fmt: skip
        elif not carry:
            stemp.seasinit(
                doy, weather.srad, sw, weather.tavg, weather.tmax, weather.xlat, weather.tav,
                weather.tamp, weather.tairhr,
            )  # fmt: skip
        self.rootwu.seasinit()
        if self.mesev == "R":
            self.soilev.seasinit(s.dlayr, s.dul, s.ll, sw, s.u, s.pmfraction)

    def rate(
        self,
        yrdoy: int,
        ksevap: float,
        ktrans: float,
        mulch: Mulch,
        pormin: float,
        rlv: Sequence[float],
        rwumx: float,
        sw: Sequence[float],
        swdelts: Sequence[float],
        swdeltu: list[float],
        uh2o: Sequence[float],
        weather: WeatherVars,
        winf: float,
        xhlai: float,
        xlai: float,
        plant: bool = True,
        canht: float = 0.0,
        eoratio: float = 1.0,
        flood: float = 0.0,
        snow: float = 0.0,
        depir: float = 0.0,
        biomas: float = 0.0,
    ) -> None:
        """Compute today's evapotranspiration, root water uptake and soil temperature.

        ``sw`` is the water content of the layers at the start of the day, and ``swdelts`` and
        ``swdeltu`` the changes that the water balance has computed for today. With the
        Suleiman-Ritchie method the evaporation changes the water content of every layer:
        ``swdeltu`` is then filled in here, for the water balance to integrate. ``plant`` is
        false for a fallow. ``canht`` is the height of the canopy and ``eoratio`` the increase
        of the potential evapotranspiration of the crop with its leaf area, as the crop model
        gives them: some methods of evapotranspiration use them. ``flood`` is the depth of
        the flood water (mm), which evaporates first and lowers the albedo of the surface.
        ``snow`` (mm), ``depir`` (mm) and ``biomas`` (kg/ha) are the snow, the irrigation and
        the dry matter of the tops of the crop as DSSAT's ``ModuleData`` holds them, which
        the EPIC soil temperature reads with the mass of ``mulch`` (see
        `cropsimpy.spam.stemp_epic`).
        """
        s = self.soilprop
        doy = yr_doy(yrdoy)[1]
        nlayr = s.nlayr
        self.xhlai = xhlai
        self.swdeltx = [0.0] * (NL + 1)

        stemp = self.stemp
        if isinstance(stemp, StempEpic):
            stemp.rate(
                sw, weather.tavg, weather.tmax, weather.tmin, weather.tav, weather.rain, depir,
                biomas, mulch.mulchmass, snow,
            )  # fmt: skip
        else:
            stemp.rate(
                doy, weather.srad, sw, weather.tavg, weather.tmax, weather.tav, weather.tamp,
                weather.tairhr,
            )  # fmt: skip

        if self.iswwat != "Y":
            return

        sw_avail = [0.0] * (NL + 1)
        for layer in range(1, nlayr + 1):
            sw_avail[layer] = max(0.0, sw[layer] + swdelts[layer] + swdeltu[layer])

        # Potential root water uptake
        if xhlai > 0.0:
            self.rwu, self.trwup = self.rootwu.rate(
                s.dlayr, s.ll, nlayr, pormin, rlv, rwumx, s.sat, sw
            )
        else:
            self.rwu = [0.0] * (NL + 1)
            self.trwup = 0.0

        # Potential evapotranspiration and potential soil evaporation. Under flood water the
        # albedo is 0.05.
        et_alb = 0.05 if flood > 0.0 else s.msalb
        # The FAO-56 method limits the leaf area index to 6, and in DSSAT-CSM it does so in
        # the variable of its callers: the rest of this routine goes on with the limited
        # value, and so does the photosynthesis of CROPGRO, before the crop sets it again.
        petstate = self.petstate
        self.eo, xhlai = pet(
            self.meevp, et_alb, xhlai, weather, eoratio, canht, petstate, self.crop, self.yrsim,
            yrdoy,
        )  # fmt: skip
        self.xhlai = xhlai
        self.eos = pse(self.eo, ksevap, xlai, petstate.ke, petstate.refet)

        self.es = 0.0
        self.em = 0.0
        self.ef = 0.0
        self.evap = 0.0
        self.upflow = [0.0] * (NL + 1)
        self.es_lyr = [0.0] * (NL + 1)

        # The evaporative demand is met first from the flood water.
        if flood > 1.0e-4:
            self.ef = flood_evap(xlai, self.eo)
            if self.ef > flood:
                # Not enough flood water: the soil evaporates the rest.
                eos_soil = min(self.ef - flood, self.eos)
                self.ef = flood
            else:
                eos_soil = 0.0
        else:
            eos_soil = self.eos

        # Evaporation from the mulch. MULCH_EVAP already takes it off what is left for the
        # soil, and SPAM subtracts it again.
        if eos_soil > 1.0e-6 and self.meinf in ("R", "S", "M"):
            self.em, eos_soil = mulch_evap(mulch, eos_soil)
            if eos_soil > self.em:
                eos_soil = eos_soil - self.em
            else:
                eos_soil = 0.0

        # Evaporation from the soil
        if eos_soil > 1.0e-6:
            if self.mesev == "S":
                # Suleiman-Ritchie. Unlike the other method, it computes the upward flow.
                self.es, self.es_lyr, swdeltu[:], self.upflow = esr_soilevap(
                    eos_soil, s, sw, swdelts
                )
            else:
                for layer in range(1, nlayr + 1):
                    sw_avail[layer] = max(0.0, sw[layer] + swdelts[layer] + swdeltu[layer])
                self.es = self.soilev.rate(s.dlayr, eos_soil, s.ll, sw, sw_avail[1], s.u, winf)

        # Total evaporation from the soil, the mulch and the flood
        self.evap = self.es + self.em + self.ef

        # Potential transpiration
        if xhlai > 1.0e-6:
            self.eop = trans(
                weather.co2, self.crop, self.eo, self.evap, ktrans, weather.tavg, weather.windsp,
                xhlai, self.meevp, petstate.kcb, petstate.refet,
            )  # fmt: skip
        else:
            self.eop = 0.0

        # Transpiration: the smaller of the demand and what the roots can take up
        if xhlai > 1.0e-4 and self.eop > 1.0e-4:
            self.ep = min(self.eop, self.trwup * 10.0)
        else:
            self.ep = 0.0

        if plant:
            # Take the evaporation off the water that the roots can extract: from the top
            # layer, or from every layer with the Suleiman-Ritchie method.
            if self.mesev == "R":
                sw_avail[1] = max(0.0, sw_avail[1] - 0.1 * self.es / s.dlayr[1])
            else:
                for layer in range(1, nlayr + 1):
                    sw_avail[layer] = max(
                        0.0, sw_avail[layer] - 0.1 * self.es_lyr[layer] / s.dlayr[layer]
                    )
            self.ep, self.swdeltx, self.trwu = xtract(
                nlayr, s.dlayr, s.ll, sw, sw_avail, self.trwup, uh2o, self.ep, self.rwu
            )

    def integr(self) -> None:
        if self.iswwat == "Y":
            self.et = self.evap + self.ep
            self.cef = self.cef + self.ef
            self.cem = self.cem + self.em
            self.ceo = self.ceo + self.eo
            self.cep = self.cep + self.ep
            self.ces = self.ces + self.es
            self.cevap = self.cevap + self.evap
            self.cet = self.cet + self.et

    def season_end_output(self, yrdoy: int, das: int, cef: float | None = None) -> dict[str, float]:
        """Return the line that ``OPSPAM`` adds to ``ET.OUT`` when a season ends on its first day.

        At the end of the season OPSPAM writes again when the day is the first of the
        simulation: the means of the day, which it has just written and set back to zero, are
        zero; the cumulative values are those of the day.
        """
        record = self.daily_output(yrdoy, das, 0.0, 0.0, 0.0, cef)
        for code in ("REFA", "EOAA", "EOPA", "EOSA", "ETAA", "EPAA", "ESAA", "EFAA", "EMAA"):
            record[code] = 0.0
        for code in ("KCAA", "KBSA", "KEAA", "TRWUD", "TWUPD"):
            if code in record:
                record[code] = 0.0
        return record

    def daily_output(
        self,
        yrdoy: int,
        das: int,
        srad: float,
        tmax: float,
        tmin: float,
        cef: float | None = None,
    ) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``ET.OUT``.

        The file holds means over the days between two outputs; with daily output they are the
        values of the day, and otherwise the means of `EtMeans` (with `keep_means` on), which
        start again. The evaporation of the flood water since the start of the season,
        ``cef``, is that of the flood module (which keeps the flood water from evaporating more
        than there was); without it, that of this module.
        """
        year, doy = yr_doy(yrdoy)
        # With the ASCE methods, the reference evapotranspiration and the crop coefficients
        # that the day ended with: evapotranspiration, transpiration and evaporation over the
        # reference.
        refet = self.petstate.refet
        if refet < 0.0:
            refa = kcaa = kbsa = keaa = -99.0
        else:
            refa = refet
            # In REAL (OPSPAM): 0.6245 falls on either side of its last printed digit
            r = rounded
            kcaa = r(r(self.et) / r(refet))
            kbsa = r(r(self.ep) / r(refet))
            keaa = r(r(r(r(self.es) + r(self.em)) + r(self.ef)) / r(refet))
        record = {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "SRAA": srad,
            # OPSPAM adds the temperatures of the day to a sum that starts at zero: a -0.0 of the
            # weather file is written 0.0
            "TMAXA": 0.0 + tmax,
            "TMINA": 0.0 + tmin,
            "REFA": refa,
            "EOAA": self.eo,
            "EOPA": self.eop,
            "EOSA": self.eos,
            "ETAA": self.et,
            "EPAA": self.ep,
            "ESAA": self.es,
            "EFAA": self.ef,
            "EMAA": self.em,
            "EOAC": self.ceo,
            "ETAC": self.cet,
            "EPAC": self.cep,
            "ESAC": self.ces,
            "EFAC": self.cef if cef is None else cef,
            "EMAC": self.cem,
            "KCAA": kcaa,
            "KBSA": kbsa,
            "KEAA": keaa,
        }
        if self.mesev == "S":
            # With the Suleiman-Ritchie method, the evaporation of the first layers (at least
            # 4 and at most 10, the tenth with that of the layers below it) and the root water
            # uptake, actual and potential, in cm.
            nlayr = self.soilprop.nlayr
            n_lyr = min(10, max(4, nlayr))
            if nlayr < 11:
                for layer in range(1, n_lyr + 1):
                    record[f"ES{layer}D"] = self.es_lyr[layer]
            else:
                for layer in range(1, 10):
                    record[f"ES{layer}D"] = self.es_lyr[layer]
                es10 = 0.0
                for layer in range(10, nlayr + 1):
                    es10 = rounded(es10 + self.es_lyr[layer])
                record["ES10D"] = es10
            record["TRWUD"] = self.trwu
            record["TWUPD"] = self.trwup
        if self.et_means is not None:
            self.et_means.means(record)
        return record

    def csv_output(self, yrdoy: int, das: int) -> dict[str, Any]:
        """Return today's values that only ``et.csv`` holds (``OPSPAM``, ``CsvOutET``).

        The comma-separated file has the root water uptake, actual and potential (``TRWUD``,
        ``TWUPD``, cm), and the evaporation of every layer (``ES``: the layers, or the first
        nine and the sum of the others when there are more than ten), also with the method of
        Ritchie (``MESEV = R``), which evaporates the soil without the layers (zeros); and
        its crop coefficients are the ratios to the reference evapotranspiration also when
        there is none (-99 with the methods that are not ASCE's), which ``ET.OUT`` writes as
        -99. These are the values of the day: `cropsimpy.io.csvout` takes the means over the
        days of a line, as ``OPSPAM`` does.
        """
        refet = self.petstate.refet
        nlayr = self.soilprop.nlayr
        if nlayr < 11:
            es = [self.es_lyr[layer] for layer in range(1, nlayr + 1)]
        else:
            es = [self.es_lyr[layer] for layer in range(1, 10)]
            es10 = 0.0
            for layer in range(10, nlayr + 1):
                es10 = rounded(es10 + self.es_lyr[layer])
            es.append(es10)
        return {
            "YEAR": yr_doy(yrdoy)[0],
            "DOY": yr_doy(yrdoy)[1],
            "DAS": das,
            "KCAA": _ieee_ratio(self.et, refet),
            "KBSA": _ieee_ratio(self.ep, refet),
            # (ES+EM+EF)/REFET: the sum is REAL before the division
            "KEAA": _ieee_ratio(
                rounded(rounded(rounded(self.es) + rounded(self.em)) + rounded(self.ef)), refet
            ),
            "TRWUD": self.trwu,
            "TWUPD": self.trwup,
            "ES": es,
        }


def _ieee_ratio(numerator: float, denominator: float) -> float:
    """A division as the processor makes it: an infinity, or not a number, for a zero divisor."""
    if denominator != 0.0:
        return numerator / denominator
    if numerator == 0.0:
        return float("nan")
    return float("inf") if numerator > 0.0 else float("-inf")


class EtMeans:
    """The sums of the daily values of ``ET.OUT`` since its last line (``OPSPAM``).

    When the daily files are written every ``FROPT`` > 1 days, ``ET.OUT`` prints the means of
    the solar radiation and the temperatures, the potential and actual evaporation and
    transpiration, the reference evapotranspiration and the crop coefficients, and the root
    water uptake over the days since its line before: ``OPSPAM`` adds the values of each day
    in its ``INTEGR`` phase (`Spam.add_to_means`) and divides the sums by the number of days
    when it writes, then starts again; it also starts again every season. The cumulative
    values and the evaporation of each layer are those of the day.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Start the sums again."""
        self.navwb = 0  # Days added
        self.efaa = 0.0
        self.emaa = 0.0
        self.epaa = 0.0
        self.esaa = 0.0
        self.etaa = 0.0
        self.eoaa = 0.0
        self.eopa = 0.0
        self.eosa = 0.0
        self.avtmx = 0.0
        self.avtmn = 0.0
        self.avsrad = 0.0
        self.keaa = 0.0
        self.kbsa = 0.0
        self.kcaa = 0.0
        self.refa = 0.0
        self.avrwup = 0.0
        self.avrwu = 0.0

    def means(self, record: dict[str, float]) -> None:
        """Put the means into a line of ``ET.OUT`` and start the sums again (``OPSPAM``)."""
        navwb = max(1, self.navwb)
        refa = rounded(self.refa / navwb)
        record["SRAA"] = rounded(self.avsrad / navwb)
        record["TMAXA"] = rounded(self.avtmx / navwb)
        record["TMINA"] = rounded(self.avtmn / navwb)
        record["REFA"] = refa
        record["EOAA"] = rounded(self.eoaa / navwb)
        record["EOPA"] = rounded(self.eopa / navwb)
        record["EOSA"] = rounded(self.eosa / navwb)
        record["ETAA"] = rounded(self.etaa / navwb)
        record["EPAA"] = rounded(self.epaa / navwb)
        record["ESAA"] = rounded(self.esaa / navwb)
        record["EFAA"] = rounded(self.efaa / navwb)
        record["EMAA"] = rounded(self.emaa / navwb)
        if refa < 0.0:
            # Without the ASCE methods the reference evapotranspiration is -99.
            record["KCAA"] = record["KBSA"] = record["KEAA"] = -99.0
        else:
            record["KCAA"] = rounded(self.kcaa / navwb)
            record["KBSA"] = rounded(self.kbsa / navwb)
            record["KEAA"] = rounded(self.keaa / navwb)
        if "TRWUD" in record:
            record["TRWUD"] = rounded(self.avrwu / navwb)
            record["TWUPD"] = rounded(self.avrwup / navwb)
        self.reset()
