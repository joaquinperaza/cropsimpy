"""Generic pest coupling in CERES-Sorghum.

Fortran sources: Plant/CERES-Maize/MZ_CERES.for, Plant/CERES-Sorghum/SG_CERES.for
and Plant/Generic-Pest. The crop routines both pass the organ weights per unit area,
plant population, root length density and previous day's net assimilation. The generic
module lowers root length density, then each crop applies its own dry matter and N losses.
Neither crop supplies cohorts or the masses of leaf and stem ever grown.

Each run uses its own crop's coefficients (MZCER048.PST or SGCER048.PST)
and damage observations (FileT). Both drivers invoke RATE and INTEGR with
yesterday's crop, so damage() evaluates them together at the start of INTEGR.
"""

from pathlib import Path
from typing import Any

from cropsimpy.crops.pest import NCOHORTS, Pest, pest_file


class _Arguments:
    """The arguments of ``PEST`` as the two CERES crop drivers pass them."""

    def __init__(self) -> None:
        # These saved variables remain zero in both drivers.
        self.clw = self.csw = self.lagsd = self.lngpeg = 0.0
        self.sldot = self.ssdot = self.wlfdot = 0.0
        self.nr2 = 0
        # The cohorts stay at zero, and so does every term that SEEDDM computes from them
        self.phtim = self.wtsd = self.sdno = self.wtshe = self.sheln = None
        self.sddes = [0.0] * (NCOHORTS + 1)
        # Set by PEST
        self.swidot = self.wshidt = self.asmdot = self.disla = 0.0
        self.npltd = self.ppltd = self.wlidot = self.wridot = self.wsidot = 0.0
        self.pdla = self.betals = 0.0
        self.das = self.yrdoy = 0


class CeresPest(Pest):
    """The pests of one season of maize or sorghum."""

    def __init__(
        self,
        path_t: Path | None,
        treatment: int,
        s: Any,
        *,
        experiment_dir: Path | None = None,
        multi: int = 1,
        rnmode: str = "B",
        yrdif: int = 0,
        first_weather_date: int = -99,
        pid: list[str] | None = None,
    ) -> None:
        if path_t is None or not Path(path_t).is_file():
            if s.crop == "SG":
                raise ValueError("sorghum pest simulation requires a FileT (.SGT) observation file")
            raise ValueError("maize pest simulation requires a FileT (.MZT) observation file")
        # IPPEST reads PHTHRS8 from columns 55 to 60 of the cultivar line. SEEDDM compares the
        # age of the cohorts with it, and neither crop has any: its value has no effect.
        super().__init__(
            pest_file(s.crop, f"{s.crop}CER", Path(path_t).parent, experiment_dir=experiment_dir),
            path_t,
            treatment,
            s.yrplt,
            multi=multi,
            rnmode=rnmode,
            yrdif=yrdif,
            first_weather_date=first_weather_date,
            pid=pid,
        )
        self.a = a = _Arguments()
        self._take(s)
        self.seasinit(a)

    def _take(self, s: Any) -> None:
        a = self.a
        # Keep the RLV reference. Generic-Pest changes the crop's roots in place.
        a.yrdoy, a.das, a.yrplt = s.yrdoy, s.das, s.yrplt
        a.nlayr, a.dlayr, a.rlv = s.nlayr, s.dlayr, s.rlv
        a.arealf, a.sla, a.wtlf, a.topwt = s.arealf, s.sla, s.wtlf, s.topwt
        a.pgavl, a.rtwt, a.stmwt, a.sdwt = s.carbo, s.rtwto, s.stmwto, s.sdwt
        a.pltpop, a.vstage = s.pltpop, s.vstage

    def damage(self, s: Any) -> None:
        """Calculate the rates (RATE) and apply Generic-Pest's own updates (INTEGR).

        The crop state does not change between the two calls to ``PEST``.
        Both calls see yesterday's crop, before the new day's growth.
        """
        if self.pcn <= 0:
            return
        a = self.a
        self._take(s)
        self.rate(a)
        self.integr(a)
        s.swidot, s.asmdot, s.ppltd = a.swidot, a.asmdot, a.ppltd
        s.wlidot, s.wridot, s.wsidot = a.wlidot, a.wridot, a.wsidot
        s.vstage = a.vstage

    def output(self, s: Any, yrdoy: int, das: int) -> dict[str, float]:
        """Return the line of ``Pest.OUT`` of a day (``OPPEST``)."""
        # OPPEST sees today's YRPLT even before the first call to damage() and
        # when IPPROG found no pest columns. Automatic planting can change it.
        self.a.yrplt = s.yrplt
        return super().output(self.a, yrdoy, das)
