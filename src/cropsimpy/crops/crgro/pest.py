"""Pest and disease damage of a CROPGRO crop: the calls of ``PEST`` in ``CROPGRO``.

Fortran sources: ``Plant/CROPGRO/CROPGRO.for`` (the calls of ``PEST`` and what they pass) and
``Plant/Generic-Pest`` (`cropsimpy.crops.pest`, which holds the routines themselves).

CROPGRO calls ``PEST`` with its own variables, so the state of the crop is the argument list:
the generic module reads the canopy, the roots and the cohorts of seeds and shells from it and
leaves there the damage that the other routines of CROPGRO take: ``GROW`` the losses of leaf,
stem, root, shell and seed mass, of diseased leaf area and of plants (``WLIDOT``, ``WSIDOT``,
``WRIDOT``, ``WSHIDT``, ``SWIDOT``, ``DISLA``, ``NPLTD``, ``PPLTD``), ``PODS`` and ``DEMAND``
the seeds eaten out of their shells (``SDDES``), ``CROPGRO`` itself the loss of assimilate
(``ASMDOT``), the leaf photosynthesis of ``ETPHOT`` the diseased leaf area (``PDLA``,
``BETALS``). ``PEST`` itself lowers the root length density (``RLV``), the seeds and shells of
each cohort (``WTSD``, ``SDNO``, ``WTSHE``, ``SHELN``) and the number of nodes (``VSTAGE``).

Any CROPGRO crop has pests as soon as its pest coefficient file exists: ``PNGRO048.PST`` for
peanut, and so on (`cropsimpy.crops.pest.pest_file`). DSSAT-CSM has no such file for canola
and stops when pests are asked for; so does cropsimpy.
"""

from os import PathLike
from pathlib import Path
from typing import Any

from cropsimpy.crops import pest as generic
from cropsimpy.crops.pest import pest_file

from .state import State


class Pest(generic.Pest):
    """The pests of one season of a CROPGRO crop.

    Call `seasinit` once, `rate` once per day from planting, after the phenology, and
    `integrate` where CROPGRO integrates the pests, after the maintenance respiration.
    ``stages`` is where the phenology keeps the number of nodes (``VSTAGE``), which pests may
    lower: CROPGRO and ``PHENOL`` share that variable.
    """

    def __init__(
        self,
        path_t: str | PathLike[str] | None,
        treatment_number: int,
        yrplt: int,
        *,
        path_p: str | PathLike[str] | None = None,
        crop: str = "SB",
        model: str = "CRGRO",
        experiment_dir: Path | None = None,
        multi: int = 1,
        rnmode: str = "B",
        yrdif: int = 0,
        first_weather_date: int = -99,
        stages: Any = None,
        pid: list[str] | None = None,
    ) -> None:
        if path_p is None:
            folder = Path(path_t).parent if path_t is not None else None
            path_p = pest_file(crop, model, folder, experiment_dir=experiment_dir)
        super().__init__(
            path_p, path_t, treatment_number, yrplt, multi=multi, rnmode=rnmode, yrdif=yrdif,
            first_weather_date=first_weather_date, pid=pid,
        )  # fmt: skip
        self.stages = stages

    def seasinit(self, s: State) -> None:
        """Read the FileT of the season and zero the damage."""
        # IPPEST reads PHTHRS8 from the cultivar line, where IPPHENOL reads PHTHRS(8).
        self.phthrs8 = s.phthrs[8]
        super().seasinit(s)

    def integrate(self, s: State) -> None:
        """Integrate the damage. ``GROW`` subtracts the daily rates from the plant mass."""
        self.integr(s)
        if self.stages is not None:
            # VSTAGES adds tomorrow's nodes to the number that the pests left.
            self.stages.vstage = s.vstage

    def output(self, s: State, yrdoy: int | None = None, das: int | None = None) -> dict:
        """Return the line of ``Pest.OUT`` of a day, by default the day of the state."""
        return super().output(s, s.yrdoy if yrdoy is None else yrdoy, s.das if das is None else das)
