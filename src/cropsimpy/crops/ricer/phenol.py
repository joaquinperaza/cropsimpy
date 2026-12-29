"""Rice establishment and thermal time from Plant/CERES-Rice/RI_Phenol.for."""

from cropsimpy.core import overview
from cropsimpy.core.dates import incyd_run
from cropsimpy.core.fortran import single as r
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.utils import layer_water
from cropsimpy.weather._real import sinf


def rice_init(s: State, yrdoy: int) -> None:
    """Select the establishment method and adjust sowing and transplant dates (RiceInit)."""
    if s.plme == "S" and 0.0 < s.tage < 5.0:
        s.plme = "P"
    if s.plme == "S":
        s.itrans, s.tf_gro, s.field = 1, True, True
        return
    if s.plme == "N" and yrdoy != s.yrsim:
        s.presow = False
    specified = s.yrplt > 0
    if not specified and s.yrsow > 0:
        s.yrplt = incyd_run(s.yrsow, int(s.tage))
    if s.plme in ("N", "P"):
        if specified:
            s.yrsow = incyd_run(s.yrplt, -int(s.tage))
        s.itrans = 2 if s.plme == "N" else 4
        s.tf_gro = True
        s.field = s.itrans == 4 and not specified
    else:
        # T and CASE DEFAULT, including the ratoon code R.
        s.itrans, s.field, s.tf_gro = 3, True, False
        s.yrsow = s.yrplt


def soil_temperatures(tmax: float, tmin: float, srad: float) -> tuple[float, float]:
    """Return the soil temperatures used through leaf 10 and at panicle initiation."""
    acoef = r(r(r(0.01061) * srad) + r(0.5902))
    tdsoil = r(r(acoef * tmax) + r(r(1.0 - acoef) * tmin))
    tnsoil = r(r(r(0.36354) * tmax) + r(r(0.63646) * tmin))
    if tdsoil >= 9.0 and tnsoil > 28.0:
        tnsoil = r(28.0 - r(tnsoil - 28.0))
    return tdsoil, tnsoil


def thermal_time(
    *,
    tmax: float,
    tmin: float,
    srad: float,
    dayl: float,
    leafno: int,
    istage: int,
    phefac: float = 1.0,
    bunded: bool = False,
) -> float:
    """Return DTT for a growing crop. DAYL is in hours and SRAD in MJ/m²/day."""
    tmax, tmin, srad, dayl, phefac = map(r, (tmax, tmin, srad, dayl, phefac))
    tbase, topt, toptmx, tdelaymx = 9.0, 28.0, 36.0, 46.0
    if tmax < tbase:
        dtt = 0.0
    elif leafno <= 10:
        tdsoil, tnsoil = soil_temperatures(tmax, tmin, srad)
        if tdsoil < tbase:
            dtt = 0.0
        else:
            # The two soil temperatures have different upper limits in RI_PHENOL.
            if tdsoil <= 40.0:
                tdsoil = min(tdsoil, topt)
            else:
                tdsoil = r(topt - r(tdsoil - 40.0))
            tmsoil = r(r(tdsoil * r(dayl / 24.0)) + r(tnsoil * r(r(24.0 - dayl) / 24.0)))
            if tmsoil < tbase:
                dtt = r(r(r(tbase + tdsoil) / 2.0) - tbase)
            elif tmsoil > tdelaymx:
                dtt = 0.0
            elif tmsoil > toptmx:
                dtt = r(r(topt - r(tmsoil - topt)) - tbase)
            else:
                dtt = r(min(tmsoil, topt) - tbase)
            dtt = min(dtt, toptmx - tbase)
    elif tmin < tbase or tmax > topt:
        dtt = 0.0
        for i in range(1, 25):
            th = r(
                r(r(tmax + tmin) / 2.0)
                + r(r(r(tmax - tmin) / 2.0) * sinf(r(r(r(3.14) / 12.0) * i)))
            )
            if th < tbase or th > tdelaymx:
                th = tbase
            if th > toptmx:
                th = r(topt - r(th - topt))
            elif th > topt:
                th = topt
            dtt = r(dtt + r(r(th - tbase) / 24.0))
    else:
        dtt = r(r(r(tmax + tmin) / 2.0) - tbase)
    if phefac < 1.0 and bunded:
        # Despite the comment in RI_PHENOL this requires bunds. In stages 4 and 5
        # it can accelerate development instead of delaying it.
        if istage in (1, 2):
            dtt = min(r(dtt * phefac), dtt)
        elif istage == 3:
            dtt = min(r(dtt * pow_real(phefac, r(1.33))), dtt)
        elif istage in (4, 5):
            dtt = max(r(dtt * min(1.5, r(1.5 - phefac))), dtt)
    return dtt


def seedling(
    s: State,
    yrdoy: int,
    *,
    tmax: float,
    tmin: float,
    srad: float,
    dayl: float,
    dlayr: list[float] | None = None,
    sw: list[float] | None = None,
    ll: list[float] | None = None,
) -> None:
    """Advance RI_PHENOL through sowing, germination and emergence, stages 7 to 9.

    Soil arrays start at index 1. The caller supplies today's soil water when enabled.
    The transplant branch is handled separately by the transplant routines.
    """
    if s.istage not in (7, 8, 9):
        raise NotImplementedError("rice phenology after seedling establishment")
    if s.itrans == 2 and yrdoy == s.yrplt and not s.ltrans:
        raise ValueError("apply the nursery transplant before advancing phenology")
    s.new_phase = False
    if yrdoy == s.yrplt:
        s.field = True
        if s.itrans == 1:
            s.stgdoy[7] = yrdoy
        elif s.itrans == 4:
            s.stgdoy[10] = yrdoy
            s.phase_init()
            s.istage = 9
            s.p9 = r(r(10.0 * s.sdepth) + 20.0)
            s.sumdtt = r(s.sumdtt - s.p8)
    if s.tf_gro:
        s.dtt = thermal_time(tmax=tmax, tmin=tmin, srad=srad, dayl=dayl, leafno=0, istage=s.istage)
        s.sumdtt = r(s.sumdtt + s.dtt)
        s.cumdtt = r(s.cumdtt + s.dtt)
    if s.istage == 7:
        s.stgdoy[7] = yrdoy
        if s.itrans in (2, 4):
            s.tf_gro = True
        s.phase_init()
        s.istage = 8
        tempm = r(r(r(tmax) + r(tmin)) * 0.5)
        s.p8 = max(28.0, min(r(150.0 * exp_real(r(r(-0.055) * tempm))), 85.0))
        s.sumdtt = s.cumdtt = 0.0
        s.ndas = 0
        s.l0 = 1
        if s.iswwat == "Y":
            if not dlayr:
                raise ValueError("rice sowing with WATER=Y requires layer thicknesses")
            cumdep = 0.0
            # A seed below the profile is in the layer after the last (the DO loop ended)
            nlayr = s.nlayr or len(dlayr) - 1
            for layer in range(1, nlayr + 1):
                cumdep = r(cumdep + r(dlayr[layer]))
                if s.sdepth < cumdep:
                    s.l0 = layer
                    break
            else:
                s.l0 = nlayr + 1
        return
    if s.istage == 8:
        swsd = 1.0
        if s.iswwat != "N":
            if sw is None or ll is None:
                raise ValueError("rice germination with WATER=Y requires SW and LL")
            nlayr = s.nlayr or len(sw) - 1
            sw0, ll0 = layer_water(sw, ll, s.l0, nlayr)
            if s.iswwat == "Y" or sw0 <= ll0:
                sw1, ll1 = layer_water(sw, ll, s.l0 + 1, nlayr)
                swsd = r(r(r(r(sw0) - r(ll0)) * r(0.65)) + r(r(r(sw1) - r(ll1)) * r(0.35)))
        s.ndas += 1
        if s.ndas < 40:
            if s.itrans == 2:
                swsd = 1.0
            if swsd < r(0.02):
                s.sumdtt = 0.0
                return
            if s.sumdtt < s.p8:
                return
            s.stgdoy[8] = yrdoy
            s.istage = 9
            s.p9 = r(r(10.0 * s.sdepth) + 20.0)
            s.sumdtt = r(s.sumdtt - s.p8)
        else:
            s.plants = 0.0
            s.harvmat = s.sumdtt
            s.istage = 6
        s.phase_init()
        return
    s.rtdep = r(s.rtdep + r(r(0.15) * s.dtt))
    if s.sumdtt < s.p9:
        return
    s.stgdoy[9] = yrdoy
    s.phase_init()
    s.istage = 1
    s.sumdtt = r(s.sumdtt - s.p9)
    if s.p9 > 150.0 and s.presow:
        message = "Seed ran out of metabolite due to deep planting."
        warning("RIPHEN", [message])
        overview.write(f"{message:<78}")  # WRITE (NOUTDO,'(A78)') MSG(1)
