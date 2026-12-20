"""Leaf photosynthesis and its temperature and leaf-age response.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_PLANTG.for.
"""

from math import copysign, sqrt

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp, power
from cropsimpy.crops.mzcer.state import State


def psleaf(parlf: float, ast: float, isp: float, cvt: float) -> float:
    """MZ_IX_PSLEAF: lower root of the nonrectangular hyperbola."""
    b = f(f(isp * parlf) + ast)
    c = f(f(isp * parlf) * ast)
    if ast > 0.0 and cvt > 0.0:
        return f(f(b - f(sqrt(f(f(b * b) - f(f(4.0 * cvt) * c))))) / f(2.0 * cvt))
    return 0.0


def plantg_seasinit(s: State) -> None:
    i = 1
    s.pghr = 0.0
    s.pgsum = 0.0
    s.pgsun = 0.0
    for i in range(1, 50 + 1):
        s.pgsh[i] = 0.0
        s.pgsl[i] = 0.0
    psparam_seasinit(s)


def plantg(s: State, h: int) -> None:
    psparam(s, h)
    s.pghr = 0.0
    for i in range(1, s.lfn + 1):
        if s.gla[i] > f(f(0.05) * s.yx[i]):
            s.pgsum = 0.0
            s.pgsun = psleaf(s.parsun[i], s.assat[i], s.intslp[i], s.cvxty[i])
            s.pgsl[i] = s.pgsun
            s.pgsh[i] = psleaf(s.parsh[i], s.assat[i], s.intslp[i], s.cvxty[i])
            s.pghr = f(f(s.pghr + f(s.pgsl[i] * s.plaisl[i])) + f(s.pgsh[i] * s.plaish[i]))


def psparam_seasinit(s: State) -> None:
    s.asf = 0.0
    s.ak_psparam = 0.0
    s.axx = 0.0
    s.axz = 0.0
    s.ayz = 0.0
    s.ck = 0.0
    s.cx = 0.0
    s.cxf = 0.0
    s.cxz = 0.0
    i = 1
    s.isf = 0.0
    s.xx = 0.0
    for i in range(1, s.lfn + 1):
        s.apk[i] = 0.0
        s.asat[i] = 0.0
        s.assat[i] = 0.0
        s.cvty[i] = 0.0
        s.cvxty[i] = 0.0
        s.insl[i] = 0.0
        s.intslp[i] = 0.0


def psparam(s: State, h: int) -> None:
    if s.light:
        s.light = False
        for i in range(1, s.lfn + 1):
            s.asat[i] = 0.0
            s.cvty[i] = 0.0
            s.insl[i] = 0.0
            if s.gla[i] > 0.0:
                if s.yx[i] > 0.0:
                    s.xx = f(s.lap[i] / s.yx[i])
                else:
                    s.xx = 0.0
                if s.xx < f(0.99):
                    s.ayz = f(0.66)
                    s.axx = f(0.34)
                    s.ak_psparam = 10.0
                    s.axz = 0.5
                    s.cx = f(0.95)
                    s.ck = f(3.55)
                    s.cxz = f(0.186)
                    s.insl[i] = f(0.06)
                else:
                    if s.apk[i] < 1.0:
                        s.apk[i] = s.gddae
                    if s.lfl[i] > f(1e-10):
                        s.xx = f(f(s.gddae - s.apk[i]) / s.lfl[i])
                    else:
                        s.xx = 1.0
                    s.ayz = f(0.18)
                    s.axx = f(0.85)
                    s.ak_psparam = -7.0
                    s.axz = f(0.47)
                    s.cx = f(0.95)
                    s.ck = -f(16.7)
                    s.cxz = f(0.88)
                    s.exponent = f(8.0 * f(s.xx - 0.75))
                    if s.exponent < -40.0:
                        s.insl[i] = f(0.06)
                    elif s.exponent > 40.0:
                        s.insl[i] = f(0.04)
                    else:
                        s.insl[i] = f(f(0.04) + f(f(0.02) / f(1.0 + exp(s.exponent))))
                s.exponent = f(-s.ak_psparam * f(s.xx - s.axz))
                if s.exponent < -40.0:
                    s.asat[i] = f(s.asmax * f(s.ayz + s.axx))
                elif s.exponent > 40.0:
                    s.asat[i] = f(s.asmax * s.ayz)
                else:
                    s.asat[i] = f(s.asmax * f(s.ayz + f(s.axx / f(1.0 + exp(s.exponent)))))
                s.exponent = f(-s.ck * f(s.xx - s.cxz))
                if s.exponent < -40.0:
                    s.cvty[i] = s.cx
                elif s.exponent > 40.0:
                    s.cvty[i] = 0.0
                else:
                    s.cvty[i] = f(s.cx / f(1.0 + exp(s.exponent)))
                if s.apk[i] > 1.0 and s.xx < 0.25:
                    s.cx = f(0.9)
                    s.ck = f(0.2)
                    s.cvty[i] = f(s.cx + f(s.ck * s.xx))
    # TAIRH ** 3.0 is a REAL power, also when the air is below freezing.
    cube = copysign(power(abs(s.tairhr[h]), 3.0), s.tairhr[h])
    s.asf = f(
        f(f(f(0.0886) - f(f(0.00867) * s.tairhr[h])) + f(f(0.00284) * f(s.tairhr[h] * s.tairhr[h])))
        - f(f(5.07e-05) * cube)
    )
    s.isf = f(
        f(f(f(0.6783) + f(f(0.0291) * s.tairhr[h])) - f(f(0.000756) * f(s.tairhr[h] * s.tairhr[h])))
        + f(f(5.13e-06) * cube)
    )
    s.cxf = f(
        f(f(f(1.0108) - f(f(0.0005) * s.tairhr[h])) - f(f(f(1e-05) * s.tairhr[h]) * 2.0))
        + f(f(5e-07) * cube)
    )
    for i in range(1, s.lfn + 1):
        s.assat[i] = f(f(s.asat[i] * s.asf) * 1.0)
        s.intslp[i] = f(f(s.insl[i] * s.isf) * 1.0)
        s.cvxty[i] = f(f(s.cvty[i] * s.cxf) * 1.0)
