"""Daily phenology of CROPGRO soybean and canola.

Fortran sources: Plant/CROPGRO/PHENOL.for (PHENOL) and Utilities/UTILS.for (CURV).
One day consists of a rate calculation and an integration. The other plant and soil
processes supply canopy temperatures, soil conditions and stress factors.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from os import PathLike
from pathlib import Path
from typing import Self

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.parameters import PhenologyParameters, ipphenol
from cropsimpy.crops.crgro.stages import Stages
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.utils import curv
from cropsimpy.management import Experiment


@dataclass(frozen=True)
class SeedbedLayer:
    """Soil conditions in one layer of the top 10 cm, from the surface down."""

    dlayr: float  # Thickness (cm)
    ll: float  # Lower limit (cm3/cm3)
    dul: float  # Drained upper limit (cm3/cm3)
    sat: float  # Saturation (cm3/cm3)
    st: float  # Soil temperature (degrees C)
    sw: float  # Volumetric water content (cm3/cm3)


def _temperature(kind: str, tb: float, to1: float, to2: float, tm: float, x: float) -> float:
    # Round the subtractions and division as REAL inside CURV. A last-bit change
    # in the 24 hourly responses can affect node appearance and pod growth.
    if kind.upper() == "LIN":
        if tb < x < to1:
            return single(single(x - tb) / single(to1 - tb))
        if to2 < x < tm:
            return single(1.0 - single(single(x - to2) / single(tm - to2)))
    return single(curv(kind, tb, to1, to2, tm, x))


def _daylength(kind: str, csd: float, cld: float, minimum: float, dayl: float) -> float:
    if kind.upper() == "LON":
        # For long-day crops the critical day lengths are reversed. Retain
        # CURV's REAL intermediates before accumulating photothermal days.
        if dayl < cld:
            return minimum
        if dayl >= csd:
            return 1.0
        fraction = single(single(csd - dayl) / single(csd - cld))
        return single(1.0 - single(single(1.0 - minimum) * fraction))
    if kind.upper() != "INL":
        return single(curv(kind, 1.0, csd, cld, minimum, dayl))
    if dayl >= cld:
        return minimum
    if dayl <= csd:
        return 1.0
    fraction = single(single(dayl - csd) / single(cld - csd))
    return single(1.0 - single(single(1.0 - minimum) * fraction))


def _stress(factor: float, sensitivity: float) -> float:
    return single(1.0 + single(single(1.0 - factor) * sensitivity))


class Phenology:
    """Phenological development of a single CROPGRO crop, initialized at planting.

    Use YYYYDDD dates and the simulator's day counter (DAS). The caller supplies
    one day of rate inputs at a time, then calls `integrate`. Stage dates are
    available on `stages`, including emergence (yremrg), first flower (yrnr1),
    first seed (yrnr5), physiological maturity (yrnr7) and harvest maturity (mdate).
    """

    def __init__(
        self,
        parameters: PhenologyParameters,
        yrsim: int,
        yrplt: int,
        *,
        isimi: str = "S",
        iswwat: str = "Y",
    ) -> None:
        self.p = p = parameters
        self.stages = Stages(yrsim, yrplt, p.phthrs, p.nprior, p.sdepth, isimi, p.plme)
        self.iswwat = iswwat
        self.ft = [0.0] * 21
        self.fuday = [0.0] * 21
        self.fsw = [1.0] * 21
        self.fnstr = [1.0] * 21
        self.fpstr = [1.0] * 21
        self.drpp = self.dtx = self.dxr57 = self.fracdn = 0.0
        self.tdumx = self.tdumx2 = 0.0

    @classmethod
    def from_experiment(
        cls, experiment: Experiment, number: int, *, genotype_dir: str | PathLike[str]
    ) -> Self:
        """Initialize from a soybean or canola FileX treatment with fixed start and planting dates."""
        trt = experiment.treatment(number)
        entry = experiment.cultivar(trt.cu)
        planting = experiment.planting(trt.mp)
        controls = experiment.simulation_control(trt.sm)
        if entry is None or entry.cr not in ("SB", "CN") or not entry.ingeno:
            raise ValueError("a soybean or canola cultivar is required")
        if not controls or not planting or not planting.pdate or not controls.general.sdate:
            raise ValueError("a simulation start date and planting date are required")
        if controls.general.start != "S" or controls.management.plant != "R":
            raise NotImplementedError("use explicit season dates for automatic planting")
        if planting.pldp is None:
            raise ValueError("the planting depth is required")
        directory = Path(genotype_dir)
        stem = f"{entry.cr}GRO048"
        cultivar = Cultivar.from_cul(directory / f"{stem}.CUL", entry.ingeno)
        ecotype = Ecotype.from_eco(directory / f"{stem}.ECO", cultivar.eco)
        species = Species.from_spe(directory / f"{stem}.SPE")
        parameters = ipphenol(
            cultivar,
            ecotype,
            species,
            sdepth=planting.pldp,
            crop=entry.cr,
            plme=planting.plme or "S",
            sdage=planting.page if planting.page is not None else -99.0,
            atemp=planting.penv if planting.penv is not None else -99.0,
        )
        return cls(
            parameters,
            to_yrdoy(controls.general.sdate),
            to_yrdoy(planting.pdate),
            isimi=controls.general.start,
            iswwat=controls.options.water or "Y",
        )

    def _emergence(self, layers: Sequence[SeedbedLayer]) -> None:
        p = self.p
        xdep = tsdep = swfem = 0.0
        for layer in layers:
            if layer.dlayr <= 0:
                raise ValueError("seedbed layers must have positive thickness")
            dtry = min(single(layer.dlayr), single(10.0 - xdep))
            if self.iswwat == "Y":
                sw, ll, dul, sat = map(single, (layer.sw, layer.ll, layer.dul, layer.sat))
                if sw <= dul:
                    water = max(single(sw - ll), 0.0)
                    capacity = single(dul - ll)
                else:
                    water = max(single(sat - sw), 0.0)
                    capacity = single(sat - dul)
                if capacity <= 0:
                    raise ValueError("invalid water limits for this seedbed layer")
                swfem = single(swfem + single(single(dtry * water) / capacity))
            tsdep = single(tsdep + single(dtry * single(layer.st)))
            xdep = single(xdep + single(layer.dlayr))
            if xdep >= 10.0:
                break
        if xdep < 10.0:
            raise ValueError("seedbed conditions must cover the top 10 cm until emergence")
        k = p.tselc[1]
        self.ft[1] = _temperature(
            p.ctmp[1], p.tb[k], p.to1[k], p.to2[k], p.tm[k], single(tsdep / 10.0)
        )
        self.fuday[1] = 1.0
        if self.iswwat == "Y":
            percent = single(single(swfem / 10.0) * 100.0)
            response = _temperature("LIN", 0.0, 20.0, 100.0, 1000.0, percent)
            self.fsw[1] = _stress(response, p.wsenp[1])

    def rate(
        self,
        das: int,
        yrdoy: int,
        *,
        dayl: float,
        tmin: float,
        tgro: Sequence[float],
        layers: Sequence[SeedbedLayer] = (),
        swfac: float = 1.0,
        nstres: float = 1.0,
        pstres2: float = 1.0,
    ) -> None:
        """Calculate today's development rates before crop growth.

        Supply 24 hourly canopy temperatures in degrees C, day length in hours and
        layers covering the top 10 cm up to emergence. Stress factors of 1 mean
        unrestricted growth.
        """
        if len(tgro) != 24:
            raise ValueError("CROPGRO requires 24 hourly canopy temperatures")
        tgro = [single(t) for t in tgro]
        dayl, tmin, swfac, nstres, pstres2 = map(single, (dayl, tmin, swfac, nstres, pstres2))
        p = self.p
        if self.stages.nveg0 > das:
            self._emergence(layers)
        csd, cld = (p.csdvar, p.cldvar) if das < self.stages.nr1 else (p.csdvrr, p.cldvrr)
        # Phases that share a temperature curve use the same hourly integral.
        thermal = {}
        for j in range(2, 14):
            k = p.tselc[j]
            key = p.ctmp[j], k
            if key not in thermal:
                ft = 0.0
                for temperature in tgro:
                    fthr = _temperature(
                        p.ctmp[j], p.tb[k], p.to1[k], p.to2[k], p.tm[k], temperature
                    )
                    ft = single(ft + single(fthr / 24.0))
                thermal[key] = ft
            self.ft[j] = thermal[key]
            self.fuday[j] = _daylength(p.dltyp[j], csd, cld, p.thvar, dayl)
            self.fsw[j] = _stress(swfac, p.wsenp[j])
            self.fnstr[j] = _stress(nstres, p.nsenp[j])
            self.fpstr[j] = _stress(pstres2, p.psenp[j])

        if p.plme == "T" and yrdoy == self.stages.yrplt:
            k = p.tselc[2]
            self.ft[2] = _temperature(p.ctmp[2], p.tb[k], p.to1[k], p.to2[k], p.tm[k], p.atemp)
            self.stages.phzacc[2] = single(self.ft[2] * p.sdage)

        if tmin < p.optbi:
            zmodte = single(1.0 - single(p.slobi * single(p.optbi - tmin)))
            zmodte = min(1.0, max(0.0, zmodte))
            self.ft[4] = single(self.ft[4] * zmodte)
            self.ft[5] = single(self.ft[5] * zmodte)
        self.dtx = self.ft[2]
        self.drpp = self.fuday[6]
        self.tdumx = single(self.ft[6] * self.drpp)
        self.tdumx2 = single(self.ft[10] * self.fuday[10])
        self.stages.rate(das)

    def integrate(self, das: int, yrdoy: int, *, turfac: float = 1.0, xpod: float = 0.0) -> None:
        """Advance reproductive stages and main stem nodes with today's growth factors."""
        s = self.stages
        p = self.p
        s.rstages(das, yrdoy, self.ft, self.fuday, self.fsw, self.fnstr, self.fpstr)
        if das >= s.nr1:
            self.fracdn = min(1.0, single(s.phzacc[13] / p.phthrs[13]))
        if das > s.nr5:
            self.dxr57 = min(1.0, single(s.phzacc[10] / p.phthrs[10]))
        s.vstages(das, yrdoy, self.dtx, p.evmodc, p.trifol, single(turfac), single(xpod))
