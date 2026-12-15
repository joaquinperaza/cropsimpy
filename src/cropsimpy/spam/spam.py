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

Fortran source: ``SPAM/SPAM.for`` (``SPAM``) and the daily values that ``OPSPAM`` of
``SPAM/SPSUBS.for`` writes to ``ET.OUT``.
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL
from cropsimpy.soil.mulch import Mulch, mulch_evap
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.esr_soilevap import esr_soilevap
from cropsimpy.spam.pet import PetState, pet, pse
from cropsimpy.spam.rootwu import RootWu
from cropsimpy.spam.soilev import SoilEv
from cropsimpy.spam.spsubs import xtract
from cropsimpy.spam.stemp import Stemp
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
    ) -> None:
        self.soilprop = soilprop
        self.crop = crop
        self.iswwat = iswwat
        self.meevp = meevp
        self.meinf = meinf
        self.mesev = mesev
        # The crop coefficients of the ASCE methods (-99 with the others) and what the
        # evapotranspiration routines keep from day to day. ``petstate.skc`` and
        # ``petstate.kcbmax`` are the coefficients of the species, which the crop module reads.
        self.petstate = PetState()
        self.yrsim = 0  # First day of the simulation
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

    @property
    def st(self) -> list[float]:
        return self.stemp.st

    def seasinit(self, sw: Sequence[float], weather: WeatherVars, doy: int) -> None:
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
        self.trwup = 0.0
        self.rwu = [0.0] * (NL + 1)
        self.es_lyr = [0.0] * (NL + 1)
        self.upflow = [0.0] * (NL + 1)
        self.petstate.et0 = [0.0] * len(self.petstate.et0)
        self.yrsim = weather.yrdoy

        self.stemp.seasinit(
            doy, weather.srad, sw, weather.tavg, weather.tmax, weather.xlat, weather.tav,
            weather.tamp,
        )  # fmt: skip
        self.rootwu.seasinit()
        if self.mesev == "R":
            self.soilev.seasinit(s.dlayr, s.dul, s.ll, sw, s.u)

    def rate(
        self,
        doy: int,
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
    ) -> None:
        """Compute today's evapotranspiration, root water uptake and soil temperature.

        ``sw`` is the water content of the layers at the start of the day, and ``swdelts`` and
        ``swdeltu`` the changes that the water balance has computed for today. With the
        Suleiman-Ritchie method the evaporation changes the water content of every layer:
        ``swdeltu`` is then filled in here, for the water balance to integrate. ``plant`` is
        false for a fallow. ``canht`` is the height of the canopy and ``eoratio`` the increase
        of the potential evapotranspiration of the crop with its leaf area, as the crop model
        gives them: some methods of evapotranspiration use them.
        """
        s = self.soilprop
        nlayr = s.nlayr
        self.swdeltx = [0.0] * (NL + 1)

        self.stemp.rate(
            doy, weather.srad, sw, weather.tavg, weather.tmax, weather.tav, weather.tamp
        )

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

        # Potential evapotranspiration and potential soil evaporation
        et_alb = s.msalb
        # The FAO-56 method limits the leaf area index to 6, and in DSSAT-CSM it does so in
        # the variable of its callers: the rest of this routine goes on with the limited
        # value. (So would the other modules, but the crop sets it again before they read it.)
        petstate = self.petstate
        self.eo, xhlai = pet(
            self.meevp, et_alb, xhlai, weather, eoratio, canht, petstate, self.crop, self.yrsim
        )
        self.eos = pse(self.eo, ksevap, xlai, petstate.ke, petstate.refet)

        self.es = 0.0
        self.em = 0.0
        self.ef = 0.0
        self.evap = 0.0
        self.upflow = [0.0] * (NL + 1)
        self.es_lyr = [0.0] * (NL + 1)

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

    def daily_output(
        self, yrdoy: int, das: int, srad: float, tmax: float, tmin: float
    ) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``ET.OUT``.

        The file holds means over the days between two outputs; with daily output they are the
        values of the day.
        """
        year, doy = divmod(yrdoy, 1000)
        # With the ASCE methods, the reference evapotranspiration and the crop coefficients
        # that the day ended with: evapotranspiration, transpiration and evaporation over the
        # reference.
        refet = self.petstate.refet
        if refet < 0.0:
            refa = kcaa = kbsa = keaa = -99.0
        else:
            refa = refet
            kcaa = self.et / refet
            kbsa = self.ep / refet
            keaa = (self.es + self.em + self.ef) / refet
        record = {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "SRAA": srad,
            "TMAXA": tmax,
            "TMINA": tmin,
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
            "EFAC": self.cef,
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
                    es10 = es10 + self.es_lyr[layer]
                record["ES10D"] = es10
            record["TRWUD"] = self.trwu
            record["TWUPD"] = self.trwup
        return record
