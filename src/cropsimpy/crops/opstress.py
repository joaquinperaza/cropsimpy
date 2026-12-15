"""Environment and stress of the crop from planting to harvest, and resource productivity.

The crop models of the CERES and CROPGRO families report, at the end of the season, the mean
weather and the water used between planting and harvest, and the dry matter and the yield
produced per unit of rain, evapotranspiration, transpiration, irrigation and nitrogen. (The
CROPSIM models, CSCER among them, compute these themselves.)

Only the period from planting to harvest (stage 0 of ``OPSTRESS``) is kept: the values of
each development phase go to ``OVERVIEW.OUT`` and ``EnvSum.OUT``, which cropsimpy does not
write.

Fortran source: ``Utilities/OPSTRESS.for`` (``OPSTRESS``).
"""

from cropsimpy.core.fortran import nint


class OpStress:
    """Sums of the daily weather and water use while the crop is in the field."""

    def __init__(self) -> None:
        self.seasinit()

    def seasinit(self) -> None:
        self.nnr = 0  # Days
        self.tmaxr = 0.0
        self.tminr = 0.0
        self.rainr = 0.0
        self.daylr = 0.0
        self.radr = 0.0
        self.co2r = 0.0
        self.cetr = 0.0
        self.cepr = 0.0
        self.cevapr = 0.0
        self.ceor = 0.0

    def output(
        self,
        active: bool,
        tmax: float,
        tmin: float,
        rain: float,
        dayl: float,
        srad: float,
        co2: float,
        et: float,
        ep: float,
        eo: float,
        evap: float,
    ) -> None:
        """Add today's values if the crop is in the field (the ``OUTPUT`` phase)."""
        if active:
            self.nnr = self.nnr + 1
            self.tmaxr = self.tmaxr + tmax
            self.tminr = self.tminr + tmin
            self.rainr = self.rainr + rain
            self.daylr = self.daylr + dayl
            self.radr = self.radr + srad
            self.co2r = self.co2r + co2
            self.cetr = self.cetr + et
            self.cepr = self.cepr + ep
            self.cevapr = self.cevapr + evap
            self.ceor = self.ceor + eo

    def seasend(
        self,
        yield_: float,
        biomas: float,
        totir: float,
        cep: float,
        cumnit: float,
        nucm: float,
        iswnit: str,
    ) -> dict[str, float]:
        """Return the values that go to ``Summary.OUT``, by column code.

        ``yield_`` and ``biomas`` are the yield and the dry matter of the tops (kg/ha),
        ``totir`` the irrigation applied (mm), ``cep`` the transpiration of the whole
        simulation (mm), ``cumnit`` the N applied (kg/ha) and ``nucm`` the N taken up by the
        crop (kg/ha).
        """
        missing = -99.0
        dmp_rain = grp_rain = dmp_et = grp_et = dmp_ep = grp_ep = missing
        dmp_irr = grp_irr = dmp_napp = grp_napp = dmp_nupt = grp_nupt = missing
        ndch = tmina = tmaxa = srada = dayla = co2a = prcp = etcp = escp = epcp = missing

        if self.nnr > 0:
            self.tmaxr = self.tmaxr / self.nnr
            self.tminr = self.tminr / self.nnr
            self.daylr = self.daylr / self.nnr
            self.radr = self.radr / self.nnr
            self.co2r = self.co2r / self.nnr

            # The yield enters as a whole number of kg/ha, and so does the N taken up.
            yield_ = nint(yield_)
            if self.rainr > 1.0e-3:
                dmp_rain = biomas / self.rainr
                grp_rain = yield_ / self.rainr
            if totir > 1.0e-3:
                dmp_irr = biomas / totir
                grp_irr = yield_ / totir
            if self.cetr > 1.0e-3:
                dmp_et = biomas / self.cetr
                grp_et = yield_ / self.cetr
            # The transpiration is that of the whole simulation, not from planting.
            self.cepr = cep
            if self.cepr > 1.0e-3:
                dmp_ep = biomas / self.cepr
                grp_ep = yield_ / self.cepr

            ndch = self.nnr
            tmina = self.tminr
            tmaxa = self.tmaxr
            srada = self.radr
            dayla = self.daylr
            co2a = self.co2r
            prcp = self.rainr
            etcp = self.cetr
            escp = self.cevapr
            epcp = self.cepr

            if iswnit == "Y":
                if cumnit > 1.0e-3:
                    dmp_napp = biomas / cumnit
                    grp_napp = yield_ / cumnit
                nucm = nint(nucm)
                if nucm > 1.0e-3:
                    dmp_nupt = biomas / float(nucm)
                    grp_nupt = yield_ / float(nucm)

        # Summary.OUT shows -99 for a value that is not positive (``PrintText`` of ``OPSUM``),
        # but for the mean temperatures.
        def shown(value: float) -> float:
            return value if value > 0.0 else missing

        return {
            "DMPPM": shown(dmp_rain),
            "YPPM": shown(grp_rain),
            "DMPEM": shown(dmp_et),
            "YPEM": shown(grp_et),
            "DMPTM": shown(dmp_ep),
            "YPTM": shown(grp_ep),
            "DMPIM": shown(dmp_irr),
            "YPIM": shown(grp_irr),
            "DPNAM": shown(dmp_napp),
            "YPNAM": shown(grp_napp),
            "DPNUM": shown(dmp_nupt),
            "YPNUM": shown(grp_nupt),
            "NDCH": ndch,
            "TMINA": tmina,
            "TMAXA": tmaxa,
            "SRADA": shown(srada),
            "DAYLA": shown(dayla),
            "CO2A": shown(co2a),
            "PRCP": shown(prcp),
            "ETCP": shown(etcp),
            "ESCP": shown(escp),
            "EPCP": shown(epcp),
        }
