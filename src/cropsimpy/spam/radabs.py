"""Light interception in a row crop and absorption by sunlit and shaded leaves.

Fortran source: ``SPAM/ETPHOT.for`` (RADABS, SHADOW, LFEXTN and CANABS).
This is the photosynthetically active radiation calculation used with PHOTO = L.
The radiation at sunlit leaves has three values for Gaussian integration.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt

from cropsimpy.core.fortran import single as f32
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.spam._optics import atanf as atan
from cropsimpy.spam._optics import logf as log
from cropsimpy.weather._real import cosf as cos
from cropsimpy.weather._real import sinf as sin
from cropsimpy.weather._real import tanf as tan

PI = f32(3.14159)
RAD = f32(PI / 180.0)
ZERO = f32(1.0e-6)
GAUSS = f32(sqrt(f32(0.15)))


@dataclass(slots=True)
class Absorption:
    """Leaf area and absorbed radiation of one hour (µmol photons per m² leaf per s)."""

    laish: float
    laisl: float
    parsh: float
    parsun: list[float]
    pcabsp: float
    pcintp: float


def shadow(
    azir: float,
    azzon: float,
    beta: float,
    betn: float,
    canht: float,
    canwh: float,
    rowspc: float,
) -> float:
    """Fraction of the ground shaded by the plants, allowing for overlapping shadows.

    The row and solar azimuths and solar elevation are in degrees. All distances
    are in metres, including the spacing between plants in a row (``betn``).
    """
    if canwh <= 0.0 or canht <= 0.0:
        return 0.0
    if canwh >= rowspc:
        return 1.0

    rbeta = min(max(f32(beta * RAD), ZERO), f32(PI / 2.0 - ZERO))
    azimd = f32(abs(f32(azzon - azir)) * RAD)
    if azimd > PI / 2.0:
        azimd = f32(PI - azimd)
    a = f32(f32(canwh / canht) ** 2)
    tanb = f32(tan(rbeta))
    gamma = f32(atan(f32(a * tanb)))
    c1 = f32(a * f32(tanb**2))
    c2 = f32(f32(a * tanb) ** 2)
    along = f32(f32(canht * f32(cos(f32(rbeta - gamma)))) / f32(sin(rbeta)))
    shlen = f32(along * f32(sqrt(f32(f32(1.0 + c2) / f32(1.0 + c1)))))
    shlen = max(0.0, shlen)

    if azimd <= ZERO:
        shlen = min(shlen, betn)
        shade = f32(f32(0.25 * PI * shlen) * canwh)
    else:
        b = f32(f32(shlen / canwh) ** 2)
        tana = f32(tan(azimd))
        c3 = f32(b * f32(tana**2))
        c4 = f32(f32(b * tana) ** 2)
        stouch = f32(shlen / f32(f32(cos(azimd)) * f32(sqrt(f32(1.0 + c3)))))
        eta = f32(atan(f32(1.0 / f32(b * tana))))
        across = f32(canwh * f32(sin(f32(azimd + eta))))
        shperp = f32(across * f32(sqrt(f32(f32(1.0 + c4) / f32(1.0 + c3)))))
        # The switch between separate and overlapping shadows is discontinuous.
        if stouch >= betn:
            shlen = min(shperp, rowspc)
            shade = f32(shlen * betn)
        else:
            if shperp > 0.0 and shperp > rowspc:
                shlen = f32(f32(shlen * rowspc) / shperp)
            shade = f32(f32(0.25 * PI * shlen) * canwh)
    if rowspc <= 0.0 or betn <= 0.0:
        raise ValueError("SHADOW requires positive row and plant spacing")
    return min(max(f32(shade / f32(rowspc * betn)), 0.0), 1.0)


def lfextn(
    beta: float, fracsh: float, lfangd: Sequence[float], xlai: float
) -> tuple[float, float, float, float, float]:
    """Compute diffuse and beam extinction, shaded and sunlit LAI and projection range."""
    sinb = f32(sin(f32(beta * RAD)))
    f15, f45, f75 = lfangd[1], lfangd[2], lfangd[3]
    o15 = max(f32(0.26), f32(f32(0.93) * sinb))
    o45 = max(f32(0.47), f32(f32(0.68) * sinb))
    o75 = f32(f32(1.0 - f32(f32(0.268) * o15)) - f32(f32(0.732) * o45))
    oav = f32(f32(f32(f15 * o15) + f32(f45 * o45)) + f32(f75 * o75))
    kdirbl = f32(oav / sinb) if sinb > 0.0 else 0.0
    # VARSIN is a difference of nearly equal terms at high elevations.
    intercept = f32(f32(f32(f32(0.06) * f15) + 0.25 * f45) + f32(f32(0.467) * f75))
    slope = f32(f32(f32(f32(0.81) * f15) + 0.25 * f45) - f32(f32(0.4) * f75))
    varsin = f32(f32(intercept + f32(slope * f32(sinb**2))) - f32(oav**2))
    rng = f32(sqrt(f32(12.0 * max(varsin, 0.0))))

    k15 = f32(f32(f15 + f32(f32(1.82) * f45)) + f32(f32(2.26) * f75))
    kbase = f32(f32(f32(0.93) * f15) + f32(f32(0.68) * f45))
    k45 = f32(kbase + f32(f32(0.67) * f75))
    k75 = f32(kbase + f32(f32(0.29) * f75))
    if xlai > 0.0:
        t15 = f32(exp(f32(-k15 * xlai)))
        t45 = f32(exp(f32(-k45 * xlai)))
        t75 = f32(exp(f32(-k75 * xlai)))
        transmission = f32(f32(0.25 * t15 + 0.5 * t45) + 0.25 * t75)
        kdifbl = f32(-f32(log(transmission)) / xlai)
    else:
        kdifbl = 0.0
    if kdirbl > 0.0 and fracsh > 0.0:
        frakdi = f32(fracsh / kdirbl)
        laisl = f32(frakdi * f32(1.0 - f32(exp(f32(-xlai / frakdi)))))
    else:
        laisl = 0.0
    laisl = min(laisl, xlai)
    laish = max(0.0, f32(xlai - laisl))
    return kdifbl, kdirbl, laish, laisl, rng


def _absorbed(cover: float, ref: float, flux: float, k: float, lai: float) -> float:
    """Apply the CANABS attenuation law over one part of the canopy."""
    incoming = f32(f32(cover * f32(1.0 - ref)) * flux)
    depth = f32(f32(k * lai) / cover)
    return f32(incoming * f32(1.0 - f32(exp(-depth))))


def _diffuse_cover(canwh: float, canht: float, spacing: float) -> float:
    """Effective cover across one open path between plants or rows."""
    if canwh >= spacing:
        return 1.0
    path = f32(spacing - canwh)
    diagonal = f32(sqrt(f32(f32(path**2) + f32(canht**2))))
    delw = f32(f32(path + canht) - diagonal)
    return min(f32(f32(canwh + delw) / spacing), 1.0)


def canabs(
    albedo: float,
    beta: float,
    betn: float,
    canht: float,
    canwh: float,
    fracsh: float,
    frdif: float,
    kdifbl: float,
    kdirbl: float,
    laish: float,
    laisl: float,
    radhr: float,
    rng: float,
    rowspc: float,
    scvr: float,
) -> Absorption:
    """Partition direct, scattered, diffuse and soil-reflected PAR between the leaves."""
    sqv = f32(sqrt(f32(1.0 - scvr)))
    sinb = f32(sin(f32(beta * RAD)))
    xlai = f32(laish + laisl)
    refh = f32(f32(1.0 - sqv) / f32(1.0 + sqv))
    refdr = f32(f32(2.0 * kdirbl / f32(1.0 + kdirbl)) * refh)
    refdf = refh
    raddif = f32(frdif * radhr)
    raddir = f32(radhr - raddif)

    if fracsh > 0.0:
        kdir = f32(kdirbl * sqv)
        adir = _absorbed(fracsh, refdr, raddir, kdir, xlai)
        addr = _absorbed(fracsh, scvr, raddir, kdirbl, xlai)
        addr = min(addr, adir)
        addf = max(0.0, f32(adir - addr))
        adirsl = _absorbed(fracsh, refdr, raddir, kdir, laisl)
        addrsl = _absorbed(fracsh, scvr, raddir, kdirbl, laisl)
        addrsl = min(addrsl, adirsl)
        addfsl = max(0.0, f32(adirsl - addrsl))
        addfsl = min(addfsl, addf)
        addfsh = max(0.0, f32(addf - addfsl))
    else:
        adir = addfsl = addfsh = 0.0

    difp = _diffuse_cover(canwh, canht, betn)
    difr = _diffuse_cover(canwh, canht, rowspc)
    difpr = min(max(f32(difp * difr), ZERO), 1.0)
    kdif = f32(kdifbl * sqv)
    adif = _absorbed(difpr, refdf, raddif, kdif, xlai)
    adifsl = _absorbed(difpr, refdf, raddif, kdif, laisl)
    adifsl = min(adifsl, adif)
    adifsh = max(0.0, f32(adif - adifsl))

    refdir = f32(f32(fracsh * refdr) * raddir)
    refdif = f32(f32(difpr * refdf) * raddif)
    intcan = f32(f32(f32(refdir + refdif) + adir) + adif)
    incsoi = f32(radhr - intcan)
    refsoi = f32(albedo * incsoi)
    aref = _absorbed(difpr, refdf, refsoi, kdif, xlai)
    arefsh = _absorbed(difpr, refdf, refsoi, kdif, laish)
    arefsh = min(arefsh, aref)
    arefsl = max(0.0, f32(aref - arefsh))
    atot = f32(f32(adir + adif) + aref)
    radsh = f32(f32(f32(addfsh + adifsh) + arefsh) / laish) if laish > 0.0 else 0.0
    rdifsl = f32(f32(f32(addfsl + adifsl) + arefsl) / laisl) if laisl > 0.0 else 0.0
    oav = f32(kdirbl * sinb)
    radsun = [0.0] * 4
    if sinb > 0.0:
        direct = f32(f32(1.0 - scvr) * raddir)
        for i in range(1, 4):
            projection = f32(oav + f32(GAUSS * rng) * (2 - i))
            radsun[i] = f32(rdifsl + f32(f32(direct * projection) / sinb))
    if radhr > 0.0:
        pctint = f32(f32(100.0 * intcan) / radhr)
        pctabs = f32(f32(100.0 * atot) / radhr)
    else:
        pctint = pctabs = 0.0
    return Absorption(laish, laisl, radsh, radsun, pctabs, pctint)


def radabs(
    azir: float,
    azzon: float,
    beta: float,
    betn: float,
    canht: float,
    canwh: float,
    frdifp: float,
    lfangd: Sequence[float],
    palb: float,
    parhr: float,
    rowspc: float,
    scvp: float,
    xlai: float,
) -> Absorption:
    """Compute PAR absorption for one daylight hour."""
    if xlai <= 0.0:
        return Absorption(0.0, 0.0, 0.0, [0.0] * 4, (1.0 - palb) * 100.0, 0.0)
    fracsh = shadow(azir, azzon, beta, betn, canht, canwh, rowspc)
    kdifbl, kdirbl, laish, laisl, rng = lfextn(beta, fracsh, lfangd, xlai)
    return canabs(
        palb,
        beta,
        betn,
        canht,
        canwh,
        fracsh,
        frdifp,
        kdifbl,
        kdirbl,
        laish,
        laisl,
        parhr,
        rng,
        rowspc,
        scvp,
    )
