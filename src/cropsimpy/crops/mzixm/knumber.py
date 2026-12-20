"""Kernel number and ear density from growth around silking.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_KNUMBER.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp
from cropsimpy.crops.mzcer.state import State


def knumber_seasinit(s: State) -> None:
    s.plf = 0
    s.cumcarb = 0.0
    s.cumipar = 0.0
    s.cumstress = 0.0
    s.ear1 = 0.0
    s.ear2 = 0.0
    s.ears = 0.0
    s.gpp = 0.0
    s.gpp1 = 0.0
    s.gpp2 = 0.0
    s.gpsm = 0.0
    s.grstress = 0.0
    s.kncarb = 0.0
    s.kndur = 0
    s.knipar = 0.0
    s.pp4 = 0.0


def knumber(s: State) -> None:
    s.pp4 = f(s.p3 - s.bsgdd)
    if s.istage == 3 and s.sumdtt >= s.pp4 or s.istage == 4 and s.sumdtt <= s.asgdd:
        s.cumcarb = f(s.cumcarb + s.shcarb)
        s.cumipar = f(s.cumipar + s.ipar)
        s.kndur = s.kndur + 1
    elif s.istage == 4 and s.sumdtt > s.asgdd:
        if s.knipar == 0.0:
            s.kncarb = f(s.cumcarb / f(s.kndur))
            s.knipar = f(s.cumipar / f(s.kndur))
    elif s.istage == 5 and s.icsdur == 1:
        s.gpp1 = f(s.g2 * f(1.0 - exp(f(-f(0.3473) * f(s.kncarb - 0.0)))))
        s.gpp2 = f(f(f(1.8) * s.g2) * f(1.0 - exp(f(-f(0.895) * f(s.kncarb - 3.0)))))
        s.ear1 = f(1.0 - exp(f(-1.0 * f(s.kncarb - 0.0))))
        s.ear2 = f(2.0 * f(1.0 - exp(f(-0.875 * f(s.kncarb - f(2.8))))))
        if s.plf == 0:
            s.gpp2 = 0.0
            s.ear2 = 0.0
        s.gpp = max(s.gpp1, s.gpp2, 0.0)
    s.ears = f(s.pltpop * max(s.ear1, s.ear2, 0.0))
    s.gpsm = f(s.pltpop * s.gpp)
