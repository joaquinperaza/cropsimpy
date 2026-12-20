"""Reproductive and vegetative development of CROPGRO.

Fortran sources: ``Plant/CROPGRO/RStages.for`` (RSTAGES) and
``Plant/CROPGRO/PHENOL.for`` (VSTAGES).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import anint, single

# STNAMES in Plant/CROPGRO/OPHARV.for, soybean and canola branch. OPVIEW uses 1-based
# CHARACTER*10 labels. Two stages can coincide on a day.
STNAME = (
    "", "Emergence ", "Unifoliate", "End Juven.", "Flower Ind", "First Flwr",
    "First Pod ", "First Pod ", "First Seed", "End Pod   ", "Phys. Mat ",
    "Harv. Mat ", "End Msnode", "End Leaf  ", "Start Sim ", "Sowing    ",
    "Harvest   ", "          ", "          ", "          ", "          ",
)  # fmt: skip
TRANSPLANT_STNAME = (*STNAME[:15], "Transplant", *STNAME[16:])

# The names of the stages 1 to 13 of the crops that STNAMES tells apart from soybean
_STAGES_BY_CROP = {
    ("SU", "SF"): {5: "Star burst", 6: "1st thalam", 7: "1st thalam", 8: "1st Flw/Sd",
                   9: "End Sd-add"},
    ("QU",): {5: "Repr. bud ", 6: "1st inflor", 7: "1st inflor", 8: "1st Flw/Sd",
              9: "End Sd-add"},
    ("BG", "PN"): {6: "First Peg "},
    ("CB",): {4: "          ", 5: "          ", 6: "First Head", 7: "Full Head ",
              8: "          ", 9: "          "},
    ("BM", "BH", "BR", "NP", "CV"): {2: "First Leaf", 5: "Flowering ", 6: "          ",
                                     7: "          ", 8: "          ", 9: "          "},
    ("CO",): {2: "First Leaf", 5: "Flowering ", 6: "Boll > 6mm", 7: "End Flower",
              9: "Bolls>.5sz", 10: "Cracked Bl", 11: "90%Open Bl"},
}  # fmt: skip
# The crops with the names of soybean
_SOYBEAN_STAGES = (
    "AM", "BC", "BN", "CH", "CI", "CM", "CN", "CP", "CU", "FB", "FX", "GB", "GY", "HM", "LT",
    "ON", "PE", "PP", "PR", "RD", "SB", "SR", "TM", "VB",
)  # fmt: skip


def stnames(crop: str, plme: str = "S") -> tuple[str, ...]:
    """Return the names of the growth stages of a CROPGRO crop (``STNAMES`` in OPHARV.for).

    Index 0 is not used. A crop that ``STNAMES`` does not list has blank names; a
    transplanted crop is "Transplant"ed instead of sown.
    """
    names = ["          "] * 21
    names[0] = ""
    if crop == "FA":
        names[14] = "Start Sim "
        names[16] = "End Sim   "
    else:
        special = next((v for crops, v in _STAGES_BY_CROP.items() if crop in crops), None)
        if special is not None or crop in _SOYBEAN_STAGES:
            names[:17] = STNAME[:17]
            for stage, name in (special or {}).items():
                names[stage] = name
    if plme == "T":
        names[15] = "Transplant"
    return tuple(names)


NVALP0 = 10000  # A stage whose day of simulation has not been assigned.
NOT_REACHED = 9999999  # A stage whose calendar date has not been assigned.


class Stages:
    """CROPGRO phase accumulators and stage dates for one season.

    Dates are year and day of year (YYYYDDD). The phase arrays use DSSAT's indices:
    phase j ends at stage j + 1, on day nvalph[j + 1], recorded in stgdoy[j].
    Several phases can start at the same stage as specified by nprior.
    """

    def __init__(
        self,
        yrsim: int,
        yrplt: int,
        phthrs: Sequence[float],
        nprior: Sequence[int],
        sdepth: float,
        isimi: str = "S",
        plme: str = "S",
    ) -> None:
        self.yrsim = yrsim
        self.yrplt = yrplt
        self.phthrs = phthrs
        self.nprior = nprior
        self.sdepth = sdepth
        self.isimi = isimi
        self.plme = plme

        self.phzacc = [0.0] * 21
        self.nvalph = [NVALP0] * 21
        self.stgdoy = [NOT_REACHED] * 21
        self.nvalph[1] = 1
        self.stgdoy[14] = yrsim
        self.stgdoy[15] = yrplt
        self.nveg0 = self.nveg1 = self.jpend = NVALP0
        self.nr0 = self.nr1 = self.nr2 = self.nr3 = self.nr5 = self.nr7 = NVALP0
        self.ndleaf = self.ndvst = self.ndset = NVALP0
        self.yrnr1 = self.yrnr2 = self.yrnr3 = self.yrnr5 = self.yrnr7 = -99
        self.mdate = self.yremrg = self.cropstatus = -99
        self.rstage = 0
        self.seedfrac = 0.0
        self.vegfrac = 0.0
        self.vegtime = single(single(single(phthrs[3] + phthrs[4]) + phthrs[5]) + phthrs[8])
        self.vstage = 0.0
        self.rvstge = 0.0
        self.vstged = 0.0
        self.vstagp = 0.0

    def rate(self, das: int) -> None:
        """Set the node appearance rate used by canopy growth (VSTAGES, RATE)."""
        self.rvstge = 0.0
        if self.nveg0 <= das <= self.ndvst + anint(self.vstged):
            if das > self.ndvst and self.vstged > 0.001:
                self.rvstge = single(1.0 / self.vstged)
            else:
                self.rvstge = single(self.vstage - self.vstagp)

    def _transplant(self, das: int, yrdoy: int) -> None:
        # Transplants arrive with PHZACC(2) already set by PHENOL. RSTAGES carries
        # the excess to later phases without filling the corresponding STGDOY entries.
        self.nveg0 = self.nvalph[2] = das
        self.yremrg = yrdoy
        for j in range(2, 6):
            excess = single(self.phzacc[j] - self.phthrs[j])
            if excess <= -1.0e-6:
                break
            self.nvalph[j + 1] = das
            self.phzacc[j + 1] = excess
            if j == 2:
                self.nveg1 = das
            elif j == 3:
                self.jpend = das
            elif j == 4:
                self.nr0 = das
                self.rstage = 0
            else:
                self.nr1 = das
                self.yrnr1 = yrdoy
                self.rstage = 1

    def _end_phase(self, j: int, das: int, yrdoy: int) -> None:
        self.stgdoy[j] = yrdoy
        self.nvalph[j + 1] = das
        if j == 1:
            self.nveg0 = das
            self.yremrg = yrdoy
        elif j == 2:
            self.nveg1 = das
        elif j == 3:
            self.jpend = das
        elif j == 4:
            self.nr0 = das
            self.rstage = 0
        elif j == 5:
            self.nr1 = das
            self.yrnr1 = yrdoy
            self.rstage = 1
        elif j == 6:
            self.nr2 = das
            self.yrnr2 = yrdoy
            self.rstage = 2
        elif j == 7:
            self.nr3 = das
            self.yrnr3 = yrdoy
            self.rstage = 3
            # A common R2 and R3 date is printed only once.
            if self.stgdoy[7] == self.stgdoy[6]:
                self.stgdoy[7] = NOT_REACHED
        elif j == 8:
            self.nr5 = das
            self.yrnr5 = yrdoy
            self.rstage = 5
        elif j == 9:
            self.ndset = das
        elif j == 10:
            self.nr7 = das
            self.yrnr7 = yrdoy
            self.rstage = 7
        elif j == 11:
            self.mdate = yrdoy
            self.cropstatus = 1
            self.rstage = 8
        elif j == 12:
            self.ndvst = das
        elif j == 13:
            self.ndleaf = das

    def rstages(
        self,
        das: int,
        yrdoy: int,
        ft: Sequence[float],
        fuday: Sequence[float],
        fsw: Sequence[float],
        fnstr: Sequence[float],
        fpstr: Sequence[float],
    ) -> None:
        """Integrate thermal and photothermal time and record today's stage changes."""
        if yrdoy == self.yrplt:
            self.stgdoy[15] = self.yrplt
            if self.plme == "T":
                self._transplant(das, yrdoy)

        # Keep the REAL accumulators and the fraction of the day left at each
        # transition in single precision: a rounding tie can shift a stage by a day.
        rem = [1.0] * 21
        p = self.phthrs
        for j in range(1, 14):
            prior = self.nprior[j]
            if j != 1 and das < self.nvalph[prior]:
                continue
            if j == 11:
                if self.mdate > self.yrsim:
                    continue
            elif self.nvalph[j + 1] < NVALP0:
                continue

            # Stress can accelerate the two phases that start at first seed.
            limiting = max if j in (9, 10) else min
            stress = limiting(fsw[j], fnstr[j], fpstr[j])
            prog = single(single(ft[j] * fuday[j]) * stress)
            if j != 1:
                prog = single(prog * rem[prior])
            self.phzacc[j] = acc = single(self.phzacc[j] + prog)

            if j == 3:
                self.vegfrac = single(acc / self.vegtime) if self.vegtime > 0 else 0.0
            elif j == 4:
                self.vegfrac = single(single(p[3] + acc) / self.vegtime)
            elif j == 5:
                self.vegfrac = single(single(single(p[3] + p[4]) + acc) / self.vegtime)
            elif j == 8:
                total = single(single(single(p[3] + p[4]) + p[5]) + acc)
                self.vegfrac = single(total / self.vegtime)
            elif j == 10:
                self.seedfrac = single(acc / p[10])

            threshold = p[j]
            if j == 1:
                threshold = single(p[1] + single(self.sdepth * single(0.6)))
            excess = single(acc - threshold)
            # Floral induction, harvest maturity and last node use the opposite
            # sign for the threshold tolerance in RSTAGES.
            tolerance = 1.0e-6 if j in (4, 11, 12) else -1.0e-6
            reported_emergence = j == 1 and self.isimi == "E"
            if excess > tolerance or reported_emergence:
                self._end_phase(j, das, yrdoy)
                if not reported_emergence:
                    rem[j + 1] = single(excess / single(prog + single(0.00001)))

    def vstages(
        self,
        das: int,
        yrdoy: int,
        dtx: float,
        evmodc: float,
        trifol: float,
        turfac: float,
        xpod: float,
    ) -> None:
        """Integrate the number of main stem nodes (VSTAGES, INTEGR)."""
        self.vstged = single(1.0 / self.rvstge) if self.rvstge > 1.0e-6 else 0.0
        self.vstagp = self.vstage
        mnemv1 = self.phthrs[2]
        if self.plme == "T" and self.yrplt == yrdoy:
            self.vstage = single(1.0 + single(single(self.phzacc[2] - mnemv1) * trifol))
        if not self.nveg0 <= das <= self.ndvst:
            return
        if das < self.nveg1:
            self.vstage = single(self.phzacc[2] / mnemv1)
            return

        evmod = 1.0
        if self.vstage < abs(evmodc) and abs(evmodc) > 0.0001:
            evmod = single(1.0 + single(single(abs(evmodc) - self.vstage) / evmodc))
            evmod = max(0.0, min(2.0, evmod))
        increment = single(single(dtx * trifol) * evmod)
        increment = single(single(increment * turfac) * single(1.0 - xpod))
        self.vstage = single(self.vstage + increment)
