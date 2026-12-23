"""Expansion, longevity and senescence of individual maize leaves.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_LEAFAREA.for.
"""

from cropsimpy.core.fortran import nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp
from cropsimpy.crops.mzcer.state import State


def leafarea_seasinit(s: State) -> None:
    s.crll = 0.0
    s.gr = 0.0
    i = 0
    s.igdd = 0
    s.ii = 0.0
    s.jgdd = 0
    s.jj = 0.0
    s.kgdd = 0
    s.lagr = 0.0
    s.latot = 0.0
    s.lflgv = 0.0
    s.lfnold = 50
    s.llx = 0.0
    s.lm = 0.0
    s.lnexp = 0
    s.pgrolf = 0.0
    s.plag = 0.0
    s.popint = 0.0
    s.popslp = 0.0
    s.pred = 0.0
    s.rll = 0.0
    s.sengr = 0.0
    s.sgr = 0.0
    s.slasl = f(9.0 - f(f(0.275) * s.pltpop))
    s.slaint = 0.0
    s.slal = 0.0
    s.senla = 0.0
    s.slaslp = 0.0
    s.sred = 1.0
    s.tred = 1.0
    s.wk = 0.0
    s.wll = 0.0
    s.xck = 1.0
    s.ygddae = 1.0
    s.yx1 = 0.0
    for i in range(1, 50 + 1):
        s.kk[i] = 0.0
        s.gla[i] = 0.0
        s.la[i] = 0.0
        s.lad[i] = 0.0
        s.lap[i] = 0.0
        s.leaftt_leafarea[i] = 0.0
        s.lfcn_leafarea[i] = 0.0
        s.lfl[i] = 0.0
        s.lfwt_leafarea[i] = 0.0
        s.lfwtd[i] = 0.0
        s.lsla[i] = 0.0
        s.sen[i] = 0.0
        s.xzero[i] = 0.0
        s.xzeros[i] = 0.0
        s.yx[i] = 0.0
    s.la[1] = s.plae


def leafarea(s: State) -> None:
    if s.tlno != 0.0 and s.lfnold == 50:
        s.lfnold = s.lfn
        s.lfn = nint(s.tlno)
    s.lm = f(f(0.67) * s.lfn)
    s.wk = f(s.lfn / f(8.18))
    s.igdd = nint(s.ygddae)
    s.jgdd = nint(s.gddae)
    if s.jgdd == 0:
        s.jgdd = 1
        s.crll = 0.0
    if s.istage <= 3:
        if s.tempm > 32.0:
            s.tred = f(f(4.8) - f(f(0.118) * s.tempm))
        else:
            s.tred = f(f(1.15) * f(1.0 - exp(f(-f(0.2) * f(s.tempm - f(9.8))))))
        s.tred = min(s.tred, 1.0)
        s.tred = max(s.tred, f(1e-08))
        s.sred = min(s.turfac, f(1 - s.satfac), s.agefac, s.pstres2)
        s.sred = max(s.sred, f(1e-08))
        s.latot = 0.0
        s.plag = 0.0
        for i in range(1, s.lfn + 1):
            s.ii = f(i)
            # The integer exponent in the leaf-size curve is evaluated as two
            # REAL products. A double-precision cube changes subsequent senescence.
            rank = f(f(s.ii - s.lm) / f(s.lm - 1))
            square = f(rank * rank)
            shape = f(f(s.a3 * square) + f(s.a4 * f(square * rank)))
            s.yx[i] = f(f(f(1.016) * s.ax) * exp(shape))
            if s.pltpop <= 5.0:
                if s.ii > s.lm:
                    s.pred = f(
                        1.0
                        + f(
                            f(0.115)
                            * exp(
                                f(
                                    -0.5
                                    * f(
                                        f(f(f(s.ii / f(s.lfn)) - f(0.876)) / f(0.06))
                                        * f(f(f(s.ii / f(s.lfn)) - f(0.876)) / f(0.06))
                                    )
                                )
                            )
                        )
                    )
                else:
                    s.pred = 1.0
            else:
                if s.ii < s.lm:
                    s.popint = f(f(0.968) + f(f(0.0005) * s.pltpop))
                    s.popslp = f(-f(0.044) + f(f(0.013) * s.pltpop))
                else:
                    s.popint = f(
                        f(f(0.772) + f(f(0.047) * s.pltpop)) - f(f(0.0009) * f(s.pltpop * s.pltpop))
                    )
                    s.popslp = f(
                        f(-f(0.4044) + f(f(0.098) * s.pltpop))
                        - f(f(0.0016) * f(s.pltpop * s.pltpop))
                    )
                s.pred = f(s.popint - f(s.popslp * f(s.ii / f(s.lfn))))
                s.pred = min(s.pred, 1.0)
            s.yx[i] = f(s.yx[i] * s.pred)
            s.kk[i] = f(
                f(
                    s.yk
                    + f(
                        s.ak
                        * exp(f(-f(f(s.ii - s.xck) * f(s.ii - s.xck)) / f(2.0 * f(s.wk * s.wk))))
                    )
                )
                + f(f(0.031) / f(1.0 + exp(f(-f(2.141) * f(f(s.ii - s.lfn) + 0.5)))))
            )
            if i <= 2:
                s.xzero[i] = f(f(2.0 * f(s.ii - 1.0)) * 10.0)
            else:
                s.xzero[i] = f(f(f(f(s.ii - 2.0) * s.phint) + 8.0) + f(f(2.197) / s.kk[i]))
            if s.lap[i] < s.yx[i]:
                s.lagr = 0.0
                for j in range(s.igdd, s.jgdd + 1):
                    s.jj = f(j)
                    s.exponent = f(-s.kk[i] * f(s.jj - s.xzero[i]))
                    if s.exponent > -40.0 and s.exponent < 40.0:
                        s.gr = f(
                            f(s.yx[i] * s.kk[i])
                            * f(
                                exp(s.exponent)
                                / f(f(1.0 + exp(s.exponent)) * f(1.0 + exp(s.exponent)))
                            )
                        )
                    else:
                        s.gr = 0.0
                    if i == 1 and j == 1:
                        s.gr = f(f(0.6) * s.yx[i])
                    s.lagr = f(s.lagr + s.gr)
                if f(s.lap[i] + s.lagr) > s.yx[i]:
                    s.lagr = f(s.yx[i] - s.lap[i])
            else:
                s.lagr = 0.0
            if i <= 5:
                s.lad[i] = f(s.lagr * s.sred)
            else:
                s.lad[i] = f(s.lagr * min(s.sred, s.tred))
            s.la[i] = f(s.la[i] + s.lad[i])
            s.plag = f(s.plag + s.lad[i])
            s.lap[i] = f(s.lap[i] + s.lagr)
            s.latot = f(s.latot + s.la[i])
            if s.istage < 3 and s.lap[i] == s.yx[i] and s.lnexp < i:
                s.lnexp = i
        if s.jgdd == 1:
            s.grolf = f(s.plag / s.slax)
        s.slal = f(f(0.44) + f(f(f(1.9) - f(0.46)) * exp(f(-f(0.165) * s.par))))
        s.pgrolf = 0.0
        for i in range(1, s.lfn + 1):
            s.lsla[i] = f(
                s.slal
                * f(s.slamn + f(f(s.slamx - s.slamn) * exp(f(-s.slasl * f(f(i) / f(s.lfn))))))
            )
            if s.lsla[i] - s.lsla[i] != 0.0:  # an infinity
                # DSSAT-CSM is compiled to stop on a floating-point exception. SLASL, 9 less
                # 0.275 times the population, is the exponent of this area: in a stand of
                # some 330 plants per m2 that of the top leaves does not fit in a REAL (with
                # the SLAMX and SLAMN of the species file), before AMIN1 bounds it.
                raise FloatingPointError(
                    f"IXIM: the specific leaf area of leaf {i} does not fit in single "
                    f"precision with {s.pltpop:g} plants per m2. DSSAT-CSM stops here with "
                    f"a floating-point exception, on day {s.yrdoy}"
                )
            s.lsla[i] = min(s.lsla[i], s.slax)
            if s.tempm < 32.0:
                s.slaint = f(
                    f(f(f(0.0003) * f(s.tempm * s.tempm)) - f(f(0.0095) * s.tempm)) + f(1.0696)
                )
                s.slaslp = f(f(f(0.0222) * s.tempm) - f(0.8313))
                s.lsla[i] = f(s.lsla[i] * f(s.slaint + f(s.slaslp * f(f(i) / f(s.lfn)))))
            if s.lad[i] > f(1e-09):
                s.lfwtd[i] = f(s.lad[i] / s.lsla[i])
                s.lfwt_leafarea[i] = f(s.lfwt_leafarea[i] + s.lfwtd[i])
            else:
                s.lfwtd[i] = 0.0
            if i <= 5:
                s.pgrolf = f(s.pgrolf + f(s.lfwtd[i] / s.sred))
            else:
                s.pgrolf = f(s.pgrolf + f(s.lfwtd[i] / min(s.sred, s.tred)))
    else:
        s.plag = 0.0
        s.pgrolf = 0.0
    s.llx = f(f(3.6) + f(f(0.52) * s.lfn))
    s.wll = f(f(0.35) * s.lfn)
    if s.xstage <= 3.0:
        s.rll = f(f(1.0 - min(s.swfac, f(1 - s.satfac), s.nstres, s.pstres2)) * f(0.7))
    elif s.xstage <= 4.5:
        s.rll = f(f(1.0 - min(max(s.swfac, 0.5), f(1 - s.satfac), s.nstres, s.pstres2)) * 0.5)
    elif s.xstage <= 5.5:
        s.rll = f(f(1.0 - min(max(s.swfac, 0.5), f(1 - s.satfac), s.nstres, s.pstres2)) * 0.25)
    else:
        s.rll = f(f(1.0 - min(max(s.swfac, 0.5), f(1 - s.satfac), s.nstres, s.pstres2)) * f(0.01))
    for i in range(1, s.lfn + 1):
        s.ii = f(i)
        s.lflgv = f(
            s.yll
            + f(s.lx * exp(f(-f(f(s.ii - s.llx) * f(s.ii - s.llx)) / f(2.0 * f(s.wll * s.wll)))))
        )
        if s.lfl[i] == 0.0 and s.sen[1] == 0.0:
            s.lfl[i] = s.lflgv
        if s.lfl[i] == 0.0 and s.lfnold < 50:
            s.lfl[i] = s.lflgv
        if s.gddae > s.xzero[i]:
            s.lfl[i] = f(s.lfl[i] - f(s.yll * s.rll))
            s.lfl[i] = max(s.lfl[i], 0.0)
    if s.rll > f(0.1):
        s.crll = f(s.crll + s.rll)
    elif s.crll > 0.0 and s.istage > 3:
        for i in range(1, s.lfn + 1):
            if s.gla[i] > 0.0:
                s.lfl[i] = f(s.lfl[i] + f(f(s.yll * s.crll) * f(0.6)))
        s.crll = 0.0
    s.senla = 0.0
    for i in range(1, s.lfn + 1):
        s.yx1 = s.la[i]
        s.xzeros[i] = f(s.xzero[i] + s.lfl[i])
        s.kgdd = s.igdd - nint(f(s.yll * s.rll))
        if s.sen[i] < s.la[i]:
            s.sengr = 0.0
            for j in range(s.kgdd, s.jgdd + 1):
                s.jj = f(j)
                s.exponent = f(-s.kk[i] * f(s.jj - s.xzeros[i]))
                if s.exponent > -40.0 and s.exponent < 40.0:
                    s.sgr = f(
                        f(s.yx1 * s.kk[i])
                        * f(
                            exp(s.exponent) / f(f(1.0 + exp(s.exponent)) * f(1.0 + exp(s.exponent)))
                        )
                    )
                else:
                    s.sgr = 0.0
                s.sengr = f(s.sengr + s.sgr)
            if f(s.sen[i] + s.sengr) > s.la[i]:
                s.sengr = f(s.la[i] - s.sen[i])
        else:
            s.sengr = 0.0
        s.sen[i] = f(s.sen[i] + s.sengr)
        s.senla = f(s.senla + s.sen[i])
        s.gla[i] = f(s.la[i] - s.sen[i])
    s.senla = min(s.senla, s.latot)
    s.ygddae = s.gddae
