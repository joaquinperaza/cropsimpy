"""Hourly canopy photosynthesis, leaf rolling and respiration.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_PHOTSYNT.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp, power
from cropsimpy.crops.mzcer.state import State
from cropsimpy.weather._real import cosf

from .plantg import plantg, plantg_seasinit
from .radabs import radabs
from .respir import respir, respir_seasinit

RAD = f(f(3.141592654) / 180.0)


def photsynt_seasinit(s: State) -> None:
    s.pang = 64.0
    s.cans = 4.5
    s.scvp = f(0.2)
    s.insp = f(4.514)
    s.as_ = f(288.615)
    s.cvx = f(-75.774)
    s.tincr = 1.0
    s.amplt = 0.0
    s.betn = 0.0
    s.canht_photo = 0.0
    s.canw = 0.0
    s.canwh_photo = 0.0
    s.cvf = 0.0
    s.daytim = False
    s.froll = 0.0
    s.hlai = 0.0
    s.hs = 0.0
    s.lfln = 0.0
    s.lflp = 0.0
    s.light = True
    s.mainr = 0.0
    s.mult = 0.0
    s.palb = 0.0
    s.palbd = 0.0
    s.pg = 0.0
    s.pgday = 0.0
    s.pghr = 0.0
    s.rspc = 0.0
    s.sndn = 0.0
    s.snup = 0.0
    s.trsfac = 0.0
    plantg_seasinit(s)
    respir_seasinit(s)


def photsynt(s: State) -> None:
    if s.pcnl > 0.0:
        s.pprolf = f(f(s.pcnl * 6.25) / 100.0)
        s.pcarlf = f(1.0 - f(f(f(f(s.pprolf + s.pliplf) + s.pliglf) + s.poalf) + s.pminlf))
    if s.pcnst > 0.0:
        s.pprost = f(f(s.pcnst * 6.25) / 100.0)
        s.pcarst = f(1.0 - f(f(f(f(s.pprost + s.plipst) + s.pligst) + s.poast) + s.pminst))
    if s.pcnrt > 0.0:
        s.pprort = f(f(s.pcnrt * 6.25) / 100.0)
        s.pcarrt = f(1.0 - f(f(f(f(s.pprort + s.pliprt) + s.pligrt) + s.poart) + s.pminrt))
    if s.pcnsd > 0.0:
        s.pprosd = f(f(s.pcnsd * 6.25) / 100.0)
        s.pcarsd = f(1.0 - f(f(f(f(s.pprosd + s.plipsd) + s.pligsd) + s.poasd) + s.pminsd))
    s.rspc = f(s.rowspc / 100.0)
    if s.z2stage <= 1.0:
        s.canht_photo = f(f(f(1.85) * s.canh) / f(1 + exp(f(-s.cans * f(s.z2stage - f(0.95))))))
    s.hlai = 0.0
    for i in range(1, s.lfn + 1):
        s.gla[i] = max(s.gla[i], 0.0)
        s.hlai = f(s.hlai + f(f(s.gla[i] * s.pltpop) * f(0.0001)))
        if s.lap[i] >= f(f(0.8) * s.yx[i]):
            s.lfln = f(
                f(
                    f(f(s.insp * s.gla[i]) + s.as_)
                    - power(
                        f(
                            f(f(f(s.insp * s.gla[i]) + s.as_) * f(f(s.insp * s.gla[i]) + s.as_))
                            - f(f(f(f(4.0 * s.insp) * s.gla[i]) * s.as_) * s.cvx)
                        ),
                        0.5,
                    )
                )
                / f(2.0 * s.cvx)
            )
            s.lflp = f(s.lfln * cosf(f(s.pang * RAD)))
            s.canw = f(f(s.lflp * 2.0) / 100.0)
            s.canwh_photo = min(max(s.canwh_photo, s.canw), s.rspc)
    if s.canht_photo > 0.0 and s.canht_photo < f(0.01):
        s.canht_photo = f(0.01)
    if s.canht_photo > f(0.01) and s.canwh_photo < f(0.01):
        s.canwh_photo = f(0.01)
    if s.rspc > 0.0 and s.pltpop > 0.0:
        s.betn = f(1.0 / f(s.rspc * s.pltpop))
    else:
        s.betn = 0.0
    s.palb = f(f(0.6) * s.salb)
    if s.sw[1] < s.dul[1]:
        s.palbd = f(s.palb * 1.25)
        s.palb = f(s.palbd - f(f(f(s.palbd - s.palb) / s.dul[1]) * s.sw[1]))
    s.trsfac = 0.0
    s.pgday = 0.0
    s.light = True
    for h in range(1, 24 + 1):
        s.mult = f(5.0 - f(4.0 * s.turfac))
        s.amplt = f(f(25.0 + f(f(100.0 - 25.0) * exp(f(-3.5 * f(1.0 - s.amtrh[h]))))) * s.mult)
        s.froll = min(f(s.turfac + f(f(f(f(h) - 14.0) * f(f(h) - 14.0)) / s.amplt)), 1.0)
        s.hs = f(f(h) * s.tincr)
        if s.hs > s.snup and s.hs < s.sndn:
            s.daytim = True
        else:
            s.daytim = False
        radabs(s, h)
        plantg(s, h)
        s.pgday = f(s.pgday + f(f(f(s.tincr * s.pghr) * 44.0) * f(0.0036)))
    s.pg = f(f(s.pgday * 30.0) / 44.0)
    respir(s)
    s.mainr = min(s.mainr, s.pg)
