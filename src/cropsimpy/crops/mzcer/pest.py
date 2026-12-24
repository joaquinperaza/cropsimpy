"""Pest and disease damage of CERES-Maize: the calls of ``PEST`` in ``MZ_CERES``.

Fortran sources: ``Plant/CERES-Maize/MZ_CERES.for`` (the calls of ``PEST`` and what they pass),
``MZ_GROSUB.for`` (which applies the damage) and ``Plant/Generic-Pest``
(`cropsimpy.crops.pest`, which holds the routines themselves).

``MZ_CERES`` calls the generic pest module with the weights of the crop per unit area (leaf,
stem, root, seed and top weight), the plants, the root length density and yesterday's net
assimilation (``CARBO``, where CROPGRO passes the carbohydrate available). ``MZ_GROSUB`` then
takes the losses of leaf, stem, root and seed mass, of assimilate and of plants (``WLIDOT``,
``WSIDOT``, ``WRIDOT``, ``SWIDOT``, ``ASMDOT``, ``PPLTD``) with the nitrogen that goes with the
organs; ``PEST`` itself lowers the root length density.

CERES-Maize has no cohorts of seeds and shells, no leaf senescence or freezing rates and no
record of the leaf and stem ever grown: the variables that ``MZ_CERES`` passes for them are
never set and stay at zero. The pests of ``MZCER048.PST`` do not need them. A pest file with
other pests has the effects that the Fortran gives them: a pest of seeds or shells by size
class damages nothing, and an observed percentage of defoliation or of stem damage (damage
type 2) removes all the leaf or the stem, because the leaf and stem "ever grown" are zero.
"""

from pathlib import Path

from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.pest import NCOHORTS, Pest, pest_file


class _Arguments:
    """The arguments of ``PEST`` as ``MZ_CERES`` passes them."""

    def __init__(self) -> None:
        # Never set by MZ_CERES, which saves its variables: zero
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


class MaizePest(Pest):
    """The pests of one season of maize."""

    def __init__(
        self,
        path_t: Path | None,
        treatment: int,
        s: State,
        *,
        experiment_dir: Path | None = None,
        multi: int = 1,
        rnmode: str = "B",
        yrdif: int = 0,
        first_weather_date: int = -99,
        model: str = "MZCER",
        pid: list[str] | None = None,
    ) -> None:
        """``model`` is the crop model of the run: it names the pest coefficient file (FILEP)."""
        if path_t is None or not Path(path_t).is_file():
            raise ValueError("maize pest simulation requires a FileT (.MZT) observation file")
        # IPPEST reads PHTHRS8 from columns 55 to 60 of the cultivar line. SEEDDM compares the
        # age of the cohorts with it, and CERES-Maize has none: its value has no effect.
        super().__init__(
            pest_file(s.crop, model, Path(path_t).parent, experiment_dir=experiment_dir),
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

    def _take(self, s: State) -> None:
        a = self.a
        a.yrdoy, a.das, a.yrplt = s.yrdoy, s.das, s.yrplt
        a.nlayr, a.dlayr, a.rlv = s.nlayr, s.dlayr, s.rlv
        a.arealf, a.sla, a.wtlf, a.topwt = s.arealf, s.sla, s.wtlf, s.topwt
        a.pgavl, a.rtwt, a.stmwt, a.sdwt = s.carbo, s.rtwto, s.stmwto, s.sdwt
        a.pltpop, a.vstage = s.pltpop, s.vstage

    def damage(self, s: State) -> None:
        """Calculate the rates (RATE) and apply Generic-Pest's own updates (INTEGR).

        ``MZ_CERES`` does nothing else in its RATE phase and calls ``PEST`` first in its INTEGR
        phase: both calls see yesterday's crop.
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

    def output(self, s: State, yrdoy: int, das: int) -> dict[str, float]:
        """Return the line of ``Pest.OUT`` of a day (``OPPEST``)."""
        # OPPEST sees today's YRPLT even before the first call to damage() and
        # when IPPROG found no pest columns. Automatic planting can change it.
        self.a.yrplt = s.yrplt
        return super().output(self.a, yrdoy, das)
