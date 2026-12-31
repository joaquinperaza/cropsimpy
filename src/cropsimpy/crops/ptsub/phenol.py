"""Phenology of SUBSTOR-Potato, from planting to the end of the tuber growth.

| `istage` | Phase                                                          |
| -------- | -------------------------------------------------------------- |
| 5        | Before planting, and after the end of the growth               |
| 6        | Planting to germination (only a seed without sprouts)          |
| 7        | Germination to emergence                                       |
| 1        | Emergence to the beginning of the tuber growth                 |
| 2        | Tuber growth                                                   |

Fortran sources: ``Plant/SUBSTOR-Potato/PT_PHENOL.for``, ``PT_PHASEI.for`` and
``PT_THTIME.for``. Every operation is rounded to ``REAL``.
"""

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.ptsub.state import State
from cropsimpy.crops.utils import layer_water


def sprout_factor(sprlap: float) -> float:
    """Return SPGROF, the relative growth of sprouts with a length of ``sprlap`` at planting.

    PT_PHENOL takes the SPRL of the file as it is and says nothing about its unit, which is cm in
    the models of cassava of DSSAT-CSM.
    """
    decay = exp_real(f(f(-0.065) * sprlap))
    return f(f(f(0.167) * f(1.0 - f(f(0.82) * decay))) / f(0.0344))


def thermal_time(istage: int, tmax: float, tmin: float, st: float) -> tuple[float, float]:
    """Return DTT, of the air for the leaves, and STT, of the soil for the sprout (PT_THTIME).

    ``st`` is the temperature of the soil layer where the seed is.
    """
    dtt = stt = 0.0
    xtemp = f(f(tmax + tmin) / 2.0)
    if istage <= 4:
        if xtemp <= 2.0:
            dtt = 0.0
        elif xtemp <= 17.0:
            dtt = f(f(0.0667) * f(xtemp - 2.0))
        elif xtemp <= 24.0:
            dtt = 1.0
        elif xtemp <= 35.0:
            dtt = f(1.0 - f(f(0.0909) * f(xtemp - 24.0)))
    if istage >= 6 or istage <= 2:
        if 2.0 <= st < 15.0:
            stt = f(f(0.0769) * f(st - 2.0))
        elif 15.0 <= st < 23.0:
            stt = 1.0
        elif 23.0 <= st < 33.0:
            stt = f(1.0 - f(f(0.1) * f(st - 23.0)))
    return dtt, stt


def _tuber_temperature(s: State) -> float:
    """Return RTF, the effect of the temperature on the induction of the tubers."""
    temp = f(f(s.tmin * 0.75) + f(s.tmax * 0.25))
    if temp <= 4.0:
        return 0.0
    if temp <= 10.0:
        gap = f(10.0 - temp)
        return max(f(1.0 - f(f(1.0 / 36.0) * f(gap * gap))), 0.0)
    if temp <= s.tc:
        return 1.0
    if temp <= f(s.tc + 8.0):
        gap = f(temp - s.tc)
        return max(f(1.0 - f(f(1.0 / 64.0) * f(gap * gap))), 0.0)
    return 0.0


def next_phase(s: State) -> None:
    """Go to the phase after the present one (PT_PHASEI)."""
    if s.istage == 1:
        s.istage = 2
        s.xdtt = s.cumdtt
    elif s.istage == 2:
        s.ctii = 0.0
        s.istage = 5
    elif s.istage == 5:
        s.istage = 7 if s.sprlap > 0.0 else 6
        s.cumdtt = 0.0
        s.cumstt = 0.0
    elif s.istage == 6:
        s.istage = 7
        s.cumdtt = 0.0
    else:
        s.istage = 1
        s.ctii = 0.0
        s.cumdtt = 0.0
        s.cumstt = 0.0
        s.maxlai = 0.0


def _plant(s: State) -> None:
    """Stage 5, on the planting date: plant the seed and find its layer."""
    s.sprlth = 0.0
    s.ndas = 0
    xdepth = 0.0
    s.l0 = s.nlayr + 1  # The DO loop of a seed below the profile runs out
    for layer in range(1, s.nlayr + 1):
        xdepth = f(xdepth + s.dlayr[layer])
        if s.sdepth < xdepth:
            s.l0 = layer
            break
    s.stgdoy[5] = s.yrdoy
    next_phase(s)


def _germinate(s: State) -> None:
    """Stage 6: wait for a warm and moist soil, for 30 days at the most."""
    cond = True
    s.ndas += 1
    if s.ndas >= 30:
        cond = False
        s.istage = 2
        s.stgdoy[2] = s.yrdoy
        next_phase(s)
    if s.iswwat == "Y":
        sw, ll = layer_water(s.sw, s.ll, s.l0, s.nlayr)
        if sw > ll:
            below_sw, below_ll = layer_water(s.sw, s.ll, s.l0 + 1, s.nlayr)
            swsd = f(f(f(sw - ll) * f(0.65)) + f(f(below_sw - below_ll) * f(0.35)))
            if swsd < f(0.02):
                cond = False
    if cond and s.cumstt >= f(7.35):
        s.stgdoy[6] = s.yrdoy
        next_phase(s)


def _emerge(s: State) -> None:
    """Stage 7: the sprout and its roots grow with the reserve of the seed piece."""
    s.ndas += 1
    if s.sprlap == 0.0:
        grospr = f(f(28.4) * s.stt)
    else:
        grospr = f(f(f(0.284) * s.stt) * s.spgrof)
    sprwt = f(f(grospr * f(0.0272)) * s.stt)
    s.grort = sprwt
    seedav = f(s.stt * 1.5)
    used = f(s.grort + sprwt)
    if used <= seedav:
        s.seedrv = f(s.seedrv - used)
    else:
        # PT_PHENOL reduces the growth without taking it from the reserve of the seed. The
        # weight of the sprout, which nothing else reads, is reduced twice.
        grf = f(seedav / used)
        s.grort = f(grf * s.grort)
        grospr = f(grf * grospr)
    s.sprlth = f(s.sprlth + grospr)
    s.rtwt = f(s.rtwt + s.grort)

    if s.iemrg == -99:
        emerged = s.sprlth >= s.sdepth
    else:
        emerged = yr_doy(s.yrdoy)[1] == s.iemrg
    if emerged:
        s.stgdoy[7] = s.yrdoy
        s.xstage = 1.0
        s.dtt = s.stt
        next_phase(s)


def _induce(s: State) -> None:
    """Stage 1: accumulate the induction of the tubers until it reaches 20 (CTII)."""
    s.maxlai = max(s.maxlai, s.xlai)
    s.ndas += 1
    if s.twilen <= 12.0:
        rdlf = 1.0
    else:
        night = f(24.0 - s.twilen)
        rdlf = f(f(1.0 - s.p2) + f(f(s.p2 / 144.0) * f(night * night)))
        rdlf = max(rdlf, 0.0)
    stress = f(0.5 * f(1.0 - min(s.swfac, s.nstres)))
    s.ctii = f(s.ctii + f(f(rdlf * s.rtf) + stress))
    s.xstage = f(1.0 + f(s.ctii / 20.0))
    if s.ctii >= 20.0:
        s.stgdoy[1] = s.yrdoy
        s.isdate = s.yrdoy
        next_phase(s)


def _bulk(s: State) -> None:
    """Stage 2: the tubers grow until the canopy has gone."""
    s.xstage = f(2.0 + f(f(s.cumdtt - s.xdtt) / 100.0))
    s.ndas += 1
    s.maxlai = max(s.maxlai, s.xlai)
    s.gnup = f(f(s.grainn * s.pltpop) * 10.0)
    if s.xlai < f(f(0.01) * s.maxlai) or s.yrdoy == s.mdate:
        s.stgdoy[2] = s.yrdoy
        next_phase(s)


def phenol(s: State) -> None:
    """Advance the thermal times and the phase of the crop by one day (PT_PHENOL, RATE)."""
    # The nitrogen of the tops of the day before, with the plants at planting
    s.aptnup = f(f(s.topsn * 10.0) * s.plants)
    s.totnup = s.aptnup
    if s.istage != 5:
        s.dtt, s.stt = thermal_time(s.istage, s.tmax, s.tmin, s.st[s.l0])
        s.cumdtt = f(s.cumdtt + s.dtt)
        s.cumstt = f(s.cumstt + s.stt)
    if s.istage < 3:
        s.rtf = _tuber_temperature(s)
    {5: _plant, 6: _germinate, 7: _emerge, 1: _induce, 2: _bulk}[s.istage](s)
