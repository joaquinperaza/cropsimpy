"""Pod detachment of CROPGRO, from Plant/CROPGRO/PODDET.for.

A species whose file sets ``DETACH`` to Y (``!*POD LOSS PARAMETERS``) loses pods after the
first seed: each cohort accumulates thermal time while the canopy has little leaf for its
pods or loses leaf mass, or while the cohort gains no weight, and a fraction of its pods,
with their shells and seeds, falls with it. The mass detached leaves the plant in GROW with
the pest damage (``SWIDOT``, ``WSHIDT``) and is reported in ``PlantGro.OUT`` (``PWDD``).

No species file distributed with DSSAT-CSM 4.8.6.4 sets the switch.

``PODDET`` counts its cohorts with the difference of two dates, ``YRDOY - YRNR2``, which is a
number of days only within a year: on the first day of the year after that of the stage R2
(``YRNR2``, the first peg of peanut) the difference is 636 or more, the loops leave the arrays of 300 cohorts and DSSAT-CSM, which
is compiled to check the bounds of its arrays, stops ("Index '301' of dimension 1 of array
'wtshe' above upper bound of 300", at line 170 of PODDET.for). `poddet` raises ``IndexError``
on that day.
"""

from dataclasses import dataclass, field

from cropsimpy.core.fortran import single as f
from cropsimpy.core.phases import Phase
from cropsimpy.crops.utils import curv_real as curv

from ._power import exp_real as exp
from .state import EMERG, NCOHORTS, State

TS = 24


@dataclass
class PoddetState:
    """The variables that PODDET saves from one call to the next."""

    # Read at run initialization
    dwc: float = 0.0
    pr1det: float = 0.0
    pr2det: float = 0.0
    xp1det: float = 0.0
    xp2det: float = 0.0
    tb: list[float] = field(default_factory=lambda: [0.0] * 6)
    to1: list[float] = field(default_factory=lambda: [0.0] * 6)
    to2: list[float] = field(default_factory=lambda: [0.0] * 6)
    tm: list[float] = field(default_factory=lambda: [0.0] * 6)
    # The leaf mass of the last ten days: never set to zero, so a run after the first of a
    # session starts with that of the run before (`Crgro.carry_over`).
    tdlm: list[float] = field(default_factory=lambda: [0.0] * 21)
    wpody: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    pdet: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    days: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    msheln: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    dtc: list[float] = field(default_factory=lambda: [0.0] * (NCOHORTS + 1))
    ft: float = 0.0
    tpodm: float = 0.0
    rlmpm: float = 0.0
    sl10: float = 0.0
    xpd: float = 0.0
    sumsd: float = 0.0
    sumsh: float = 0.0


def poddet(s: State, phase: Phase | int) -> None:
    """PODDET: one phase of the pod detachment routine."""
    c: PoddetState = s.poddet
    if phase == Phase.RUNINIT:
        s.wshidt = 0.0
        s.wtsd = [0.0] * (NCOHORTS + 1)
        s.wtshe = [0.0] * (NCOHORTS + 1)
    elif phase == EMERG:
        for i in range(1, NCOHORTS + 1):
            c.dtc[i] = 0.0
            c.msheln[i] = 0.0
            c.wpody[i] = 0.0
            c.days[i] = 0.0
        s.podwtd = 0.0
    elif phase == Phase.INTEGR:
        # Thermal time from the hourly air temperature
        c.ft = 0.0
        for i in range(1, TS + 1):
            fthr = curv("LIN", c.tb[3], c.to1[3], c.to2[3], c.tm[3], s.tgro[i])
            c.ft = f(c.ft + f(fthr / TS))
        # Ratio of leaf mass to pod mass, g/g
        c.tpodm = 0.0
        c.rlmpm = 1.0
        # Leaf mass of the last ten days, and the slope of its curve
        for i in range(10, 1, -1):
            c.tdlm[i] = c.tdlm[i - 1]
        c.tdlm[1] = s.wtlf
        c.sl10 = f(f(c.tdlm[1] - c.tdlm[10]) / 10.0)

        if s.yrnr2 >= 0:
            # The cohorts are counted with the difference of the two dates (YRDOY - YRNR2),
            # which is the number of days only within a year. Past the end of the year of
            # the stage R2 (or 300 days after it) the first loop reads WTSHE(301): DSSAT-CSM
            # stops there, before it changes anything.
            last = s.yrdoy - s.yrnr2
            if last > NCOHORTS:
                raise IndexError(
                    f"pod detachment (DETACH = Y) on {s.yrdoy}, with the stage R2 on "
                    f"{s.yrnr2}: PODDET counts its cohorts with the difference of the two "
                    f"dates ({last}) and leaves its arrays of {NCOHORTS} cohorts. DSSAT-CSM "
                    "stops (index 301 of array WTSHE above its upper bound)"
                )
            for npp in range(1, last + 1):
                c.tpodm = f(f(c.tpodm + s.wtshe[npp]) + s.wtsd[npp])
            if c.tpodm > 10.0:
                c.rlmpm = f(s.wtlf / c.tpodm)
            # The largest number of shells of each cohort, and its days without carbohydrate
            for npp in range(1, last + 1):
                c.msheln[npp] = max(c.msheln[npp], s.sheln[npp])
                podwt = f(s.wtsd[npp] + s.wtshe[npp])
                if podwt >= f(0.01):
                    if podwt <= c.wpody[npp] and s.wtsd[npp] > 0.0:
                        c.days[npp] = f(c.days[npp] + 1.0)
                    if podwt > c.wpody[npp]:
                        c.days[npp] = 0.0
                    # The thermal time of detachment (DTC) accumulates with little leaf per
                    # pod and a falling leaf mass, or after days without carbon.
                    if c.rlmpm <= c.pr1det and c.sl10 <= c.pr2det:
                        if c.sl10 <= c.pr2det or c.days[npp] > c.dwc or s.wtlf <= 10.0:
                            c.dtc[npp] = f(c.dtc[npp] + c.ft)
                    elif c.days[npp] > c.dwc or s.wtlf <= 10.0:
                        c.dtc[npp] = f(c.dtc[npp] + c.ft)

            # Detachment of each cohort
            for npp in range(1, last + 1):
                if c.dtc[npp] > 0.0:
                    c.xpd = f(
                        c.msheln[npp]
                        * f(1.0 - f(f(c.xp1det * exp(f(c.xp2det * c.dtc[npp]))) / 100.0))
                    )
                    c.xpd = max(0.0, c.xpd)
                    if s.sheln[npp] > c.xpd and s.sheln[npp] >= f(0.01) and c.dtc[npp] <= 34.0:
                        c.pdet[npp] = f(s.sheln[npp] - c.xpd)
                        c.pdet[npp] = max(0.0, c.pdet[npp])
                        s.podwtd = f(
                            s.podwtd
                            + f(f(f(s.wtshe[npp] + s.wtsd[npp]) * c.pdet[npp]) / s.sheln[npp])
                        )

                        sddam = f(f(s.wtsd[npp] * c.pdet[npp]) / s.sheln[npp])
                        if sddam > s.wtsd[npp]:
                            s.swidot = f(s.swidot + s.wtsd[npp])
                        else:
                            s.swidot = f(s.swidot + sddam)

                        shdam = f(f(s.wtshe[npp] * c.pdet[npp]) / s.sheln[npp])
                        if shdam > s.wtshe[npp]:
                            s.wshidt = f(s.wshidt + s.wtshe[npp])
                        else:
                            s.wshidt = f(s.wshidt + shdam)

                        s.wtsd[npp] = f(s.wtsd[npp] * f(1.0 - f(c.pdet[npp] / s.sheln[npp])))
                        s.sdno[npp] = f(s.sdno[npp] * f(1.0 - f(c.pdet[npp] / s.sheln[npp])))
                        s.wtshe[npp] = f(s.wtshe[npp] * f(1.0 - f(c.pdet[npp] / s.sheln[npp])))
                        s.sheln[npp] = f(s.sheln[npp] * f(1.0 - f(c.pdet[npp] / s.sheln[npp])))

                        s.wtshe[npp] = max(0.0, s.wtshe[npp])
                        s.sheln[npp] = max(0.0, s.sheln[npp])
                        s.wtsd[npp] = max(0.0, s.wtsd[npp])
                        s.sdno[npp] = max(0.0, s.sdno[npp])
                c.wpody[npp] = f(s.wtsd[npp] + s.wtshe[npp])

            c.sumsd = 0.0
            c.sumsh = 0.0
            for npp in range(1, last + 1):
                c.sumsd = f(c.sumsd + s.wtsd[npp])
                c.sumsh = f(c.sumsh + s.wtshe[npp])
