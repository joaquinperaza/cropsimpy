"""Hourly photosynthesis of the leaves, integration over the canopy and energy balance.

Fortran source: ``SPAM/ETPHR.for`` (ETPHR, CANOPG, PGLFEQ, PGLEAF, CANPET, ETRES, RESBLR,
ETSOLV, GAUSSJ, RADB and HSOILT) with ``SPAM/ETPHOT.for`` (PGINP). This is the C3 path.

With daily evapotranspiration both sunlit and shaded leaves are at air temperature, and SPAM
supplies the water stress that the daily ETPHOT routine applies to the integrated
photosynthesis (`canopg`).

With the hourly energy balance (``EVAPO = Z``, `etphr`) three zones exchange heat and vapor
with the air of the canopy: the sunlit leaves, the shaded leaves and the soil surface. Each
hour ETPHR solves their temperatures, the transpiration and the soil evaporation, with the
conductance of the leaves that their photosynthesis gives, and lowers that conductance when
the roots cannot supply the transpiration. The arithmetic is that of DSSAT-CSM: every
operation in single precision, in the order of the Fortran source, with the errors of the
source that change a result (they are told where they are).
"""

from dataclasses import dataclass, field
from math import isfinite, sqrt

from cropsimpy.core.fortran import as_written, one_based
from cropsimpy.core.fortran import single as f32
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.crops.crgro._power import pow_real
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.utils import curv_real, tabex_real
from cropsimpy.spam._optics import atanf, logf
from cropsimpy.spam.radabs import Absorption
from cropsimpy.weather._real import vpsat_real, vpslop_real

# The hourly contributions accumulate into the carbon available to growing pods.
# A change in the last bit can move a cohort across the seed-filling threshold.
RGAS = f32(8.314)
CICA = f32(0.7)
AGEQE_REF = f32(f32(0.0094) + f32(1.0 - f32(exp(-2.0))))


class LeafParameters:
    """Cultivar and species coefficients for leaf photosynthesis (PGINP)."""

    def __init__(self, cultivar: Cultivar, species: Species) -> None:
        spe = species.coefficients
        self.lmxref = f32(as_written(cultivar.coefficients["LFMAX"], 3))
        self.fnpgl = one_based(map(f32, spe["FNPGL"]), size=4)
        self.fnpgn = one_based(map(f32, spe["FNPGN"]), size=4)
        self.typpgl = species.selectors["TYPPGL"][0]
        self.typpgn = species.selectors["TYPPGN"][0]
        self.xlmaxt = one_based(map(f32, spe["XLMAXT"]), size=6)
        self.ylmaxt = one_based(map(f32, spe["YLMAXT"]), size=6)
        self.qeref = f32(spe["QEREF"][0])
        self.slwref = f32(spe["SLWREF"][0])
        self.slwslo = f32(spe["SLWSLO"][0])
        self.nslope = f32(spe["NSLOPE"][0])
        self.lnref = f32(spe["LNREF"][0])
        self.scvp = f32(spe["SCVP"][0])
        lfangb = f32(spe["LFANGB"][0])
        # The three fractions are the differences of the cumulative probabilities
        # at 0, 30, 60 and 90 degrees of an ellipsoidal leaf-angle distribution.
        e30 = f32(exp(f32(f32(-0.719) * lfangb)))
        e60 = f32(exp(f32(f32(-1.037) * lfangb)))
        f30 = f32(f32(0.936) * f32(f32(1.0 - f32(f32(0.630) * e30)) ** f32(4.950)))
        f60 = f32(f32(0.974) * f32(f32(1.0 - f32(f32(1.109) * e60)) ** f32(1.408)))
        self.lfangd = [0.0, f30, f32(f60 - f30), f32(1.0 - f60)]
        # The reference denominators of PGLFEQ are constant for a run.
        self.lxref = f32(f32(self.lmxref * 1000.0) / 44.0)
        self.tref = tabex_real(self.ylmaxt, self.xlmaxt, 30.0, 6)
        self.nref = curv_real(self.typpgn, *self.fnpgn[1:], self.lnref)


@dataclass(slots=True)
class CanopyHour:
    """Gross assimilation, leaf properties and stomatal conductances for one hour."""

    pghr: float = 0.0
    agefac: float = 1.0
    lfmxsl: float = 0.0
    lfmxsh: float = 0.0
    pcnlsl: float = 0.0
    pcnlsh: float = 0.0
    slwsl: float = 0.0
    slwsh: float = 0.0
    condsl: float = 0.0
    condsh: float = 0.0


def pglfeq(
    p: LeafParameters,
    co2hr: float,
    rnitp: float,
    slw: float,
    temphr: float,
    tmin: float,
    betamx: float,
) -> tuple[float, float, float]:
    """Return the age factor, maximum leaf photosynthesis and quantum efficiency."""
    tk = f32(temphr + 273.0)
    rt = f32(RGAS * tk)
    if rt > 1000.0:
        tau = f32(exp(f32(f32(-3.949) + f32(28990.0 / rt))))
        gamst = f32(0.5 * 210000.0 / tau)
    else:
        gamst = 0.0
    slwmax = f32(slw / p.slwref)
    cint = f32(f32(CICA * co2hr) + f32((1.0 - CICA) * gamst))
    cint = max(cint, gamst)
    co2max = f32(f32(f32(7.179) * f32(cint - gamst)) / f32(4.0 * cint + 8.0 * gamst))
    tempmx = f32(tabex_real(p.ylmaxt, p.xlmaxt, temphr, 6) / p.tref)
    chill = curv_real(p.typpgl, *p.fnpgl[1:], tmin)
    agemxl = f32(curv_real(p.typpgn, *p.fnpgn[1:], rnitp) / p.nref)
    cint = max(co2hr, gamst)
    co2qe = f32(f32(f32(6.225) * f32(cint - gamst)) / f32(4.0 * cint + 8.0 * gamst))
    ageqe = f32(f32(0.0094) + f32(1.0 - f32(exp(-2.0 * agemxl))))
    ageqe = min(max(f32(ageqe / AGEQE_REF), 0.0), 1.0)
    qeff = f32(f32(f32(p.qeref * co2qe) * ageqe) * betamx)
    lfmax = f32(f32(f32(p.lxref * slwmax) * tempmx) * agemxl)
    lfmax = f32(f32(f32(lfmax * co2max) * chill) * betamx)
    return agemxl, lfmax, qeff


def pgleaf(
    co2hr: float, lfmax: float, parlf: float, qeff: float, temphr: float
) -> tuple[float, float]:
    """Return stomatal conductance and gross CO₂ assimilation of one leaf."""
    rt = f32(RGAS * f32(temphr + 273.0))
    pglf = max(lfmax, 0.0)
    if lfmax > 0.0:
        ratio = f32(f32(qeff * parlf) / lfmax)
        if -20.0 < ratio < 20.0:
            pglf = f32(lfmax * f32(1.0 - f32(exp(-ratio))))
    if rt > 1000.0:
        # PGLEAF and PGLFEQ use slightly different constants for TAU.
        tau = f32(exp(f32(f32(-3.9489) + f32(28990.0 / rt))))
        gamst = f32(105000.0 / tau)
    else:
        gamst = 0.0
    cint = f32(f32(CICA * co2hr) + f32((1.0 - CICA) * gamst))
    cco2lf = max(f32(pglf / f32(co2hr - cint)), 0.0) + 0.0  # MAX gives 0.0 for -0.0
    condlf = f32(f32(f32(f32(1.6) * cco2lf) * rt) / 101300.0)
    return condlf, pglf


def canopg(
    p: LeafParameters,
    light: Absorption,
    co2hr: float,
    rnitp: float,
    slaad: float,
    tairhr: float,
    tmin: float,
    betamx: float = 1.0,
    *,
    tempsh: float | None = None,
    stress: tuple[float, float] | None = None,
    clip: bool = True,
) -> CanopyHour:
    """Integrate three sunlit leaf orientations and one shaded leaf class (CANOPG).

    ``tairhr`` is the temperature of the sunlit leaves and ``tempsh`` that of the shaded ones
    (the same when it is not given): the air temperature with daily evapotranspiration, and
    those that the energy balance solved (``TSURF``) with ``EVAPO = Z``. ``stress`` holds the
    conductances of the sunlit and the shaded leaves that the soil water allows (``CSLSTR``,
    ``CSHSTR``): the photosynthesis of each class is then reduced by their ratio to the
    conductance without stress. ``clip`` is false for the energy balance, where ETPHR clips
    the total after its last call.
    """
    laisl, laish = light.laisl, light.laish
    xlai = f32(laisl + laish)
    if xlai <= 0.0 and clip:
        return CanopyHour()
    tempsl = tairhr
    if tempsh is None:
        tempsh = tairhr
    slw = f32(1.0 / slaad)
    slwsl = f32(slw + f32(0.5 * p.slwslo * laish))
    slwsh = f32(slw - f32(0.5 * p.slwslo * laisl))
    pcnlsl = f32(rnitp + f32(0.5 * p.nslope * laish))
    pcnlsh = f32(rnitp - f32(0.5 * p.nslope * laisl))
    agmxsh, lfmxsh, qeffsh = pglfeq(p, co2hr, pcnlsh, slwsh, tempsh, tmin, betamx)
    agmxsl, lfmxsl, qeffsl = pglfeq(p, co2hr, pcnlsl, slwsl, tempsl, tmin, betamx)
    pgsum = consum = 0.0
    for i in range(1, 4):
        consun, pgsun = pgleaf(co2hr, lfmxsl, light.parsun[i], qeffsl, tempsl)
        if i == 2:
            pgsun = f32(pgsun * f32(1.6))
            consun = f32(consun * f32(1.6))
        pgsum = f32(pgsum + pgsun)
        consum = f32(consum + consun)
    pgsl = f32(pgsum / f32(3.6))
    condsl = f32(consum / f32(3.6))
    condsh, pgsh = pgleaf(co2hr, lfmxsh, light.parsh, qeffsh, tempsh)
    if stress is not None:
        cslstr, cshstr = stress
        pgsl = f32(f32(pgsl * cslstr) / condsl) if condsl > 0.0 else 0.0
        pgsh = f32(f32(pgsh * cshstr) / condsh) if condsh > 0.0 else 0.0
    pghr = f32(f32(pgsl * laisl) + f32(pgsh * laish))
    if clip or xlai > 0.0:
        agefac = f32(f32(f32(laisl * agmxsl) + f32(laish * agmxsh)) / xlai)
    else:
        agefac = 0.0
    if clip:
        # ETPHR clips the hourly canopy total after CANOPG, not each leaf rate.
        pghr = max(pghr, 0.0)
    return CanopyHour(pghr, agefac, lfmxsl, lfmxsh, pcnlsl, pcnlsh, slwsl, slwsh, condsl, condsh)


# --- Hourly energy balance (EVAPO = Z) ---------------------------------------------------

ERRBND = f32(0.01)
EMAXTC = f32(ERRBND * 30.0)  # Tolerance of the canopy temperature, deg C
EMAXTR = f32(ERRBND * 1.0)  # Tolerance of the transpiration, mm/h
RMAX = 1.0e4  # Largest resistance, s/m
ZERO = f32(1.0e-6)
PI = f32(3.14159)
HALF_PI = f32(PI / 2.0)
MWATER = f32(0.01802)
MAIR = f32(0.02897)
PATM = 101300.0
SHAIRD = 1005.0
SBZCON = f32(5.675e-8)
EMISL = f32(0.97)
EMISS = f32(f32(0.9) + f32(0.07))
ETAK = 2.0
ETAW = 3.0
ZS0M = f32(0.03)
ZS0H = f32(ZS0M / 5.0)
VON_KARMAN = f32(0.4)
GRAVITY_TERM = f32(VON_KARMAN * f32(9.81))
SEVENTH = f32(1.0 / 7.0)
EXP_ETAK = exp(ETAK)  # RESBLR
SECONDS = 3600.0  # HSOILT: TINCR, the seconds of an hourly step


def _trap(value: float) -> float:
    """Return a REAL, or stop as DSSAT-CSM does when an operation overflows or is invalid.

    DSSAT-CSM is compiled to stop on a division by zero, an invalid operation or an overflow
    (``-ffpe-trap``); Python stops by itself on a division by zero, and here on the result of
    the others, before a ``MIN`` or a ``MAX`` hides it.
    """
    if not isfinite(value):
        raise FloatingPointError("overflow or invalid operation in the hourly energy balance")
    return value


def _log(value: float) -> float:
    """``LOG`` of a REAL: DSSAT-CSM stops on a number that is not positive."""
    if value <= 0.0:
        raise FloatingPointError("logarithm of a number that is not positive (RESBLR)")
    return logf(value)


def _checked_exp(value: float) -> float:
    """``EXP`` of a REAL: DSSAT-CSM stops when it overflows."""
    return _trap(exp(value))


@dataclass(slots=True)
class Zones:
    """What ETPHOT keeps of the three zones and the soil from one hour to the next.

    ``tshr`` is the temperature of the layers of the soil (with the two top layers made 10 cm
    thick, see ``SOIL10``), ``swe`` the water of the evaporation zone (mm) and ``cen`` how far
    it is from the drained upper limit (%), which sets the resistance of the soil surface.
    ``tsurf`` holds the temperatures of the sunlit leaves, the shaded leaves and the soil
    surface, in elements 1 to 3.
    """

    tshr: list[float]
    swe: float = 0.0
    cen: float = 0.0
    tsurf: list[float] = field(default_factory=lambda: [0.0] * 4)


@dataclass(slots=True)
class Canopy:
    """The canopy, the soil and the air of one hour, as ETPHOT gives them to ETPHR."""

    canht: float  # Height of the canopy, m
    cec: float  # CEN below which the soil surface has no resistance, %
    clouds: float  # Relative cloudiness, 0-1
    dlayr2: list[float]  # Thickness of the transformed layers, cm
    dule: float  # Water of the evaporation zone at the drained upper limit, mm
    lle: float  # ... and at the lower limit, mm
    lwidth: float  # Width of the leaves, m
    nlayr: int
    rcutic: float  # Cuticular resistance, s/m
    refht: float  # Height of the weather measurements, m
    shcap: list[float]  # Heat capacity of the layers, J/m3/K
    stcond: list[float]  # Thermal conductivity of the layers, W/m/K
    ta: float  # Temperature of the bottom of the profile, deg C
    rhumhr: float = 0.0  # Relative humidity, %
    tairhr: float = 0.0  # Air temperature, deg C
    windhr: float = 0.0  # Wind speed, m/s


@dataclass(slots=True)
class EnergyHour:
    """Photosynthesis, evapotranspiration and temperatures of one hour (ETPHR)."""

    leaves: CanopyHour
    pghr: float  # Gross photosynthesis, umol CO2/m2/s
    agefac: float
    ehr: float  # Soil evaporation, mm/h
    thr: float  # Transpiration, mm/h
    t0hr: float  # Transpiration without the limit of the root water uptake, mm/h
    tcan: float  # Temperature of the air in the canopy, deg C


def gaussj(amat: list[list[float]]) -> list[list[float]]:
    """Invert a 3 x 3 matrix by Gauss-Jordan elimination with full pivoting (GAUSSJ).

    The order of the search of the pivot and of the operations is that of the routine: the
    inverse of a REAL matrix depends on it in its last bits.
    """
    n = 3
    a = [row[:] for row in amat]
    ipiv = [0] * n
    indxr = [0] * n
    indxc = [0] * n
    irow = icol = 0
    for i in range(n):
        big = 0.0
        for j in range(n):
            if ipiv[j] != 1:
                row = a[j]
                for k in range(n):
                    if ipiv[k] == 0:
                        if abs(row[k]) >= big:
                            big = abs(row[k])
                            irow, icol = j, k
                    elif ipiv[k] > 1:
                        warning("GAUSSJ", ["SINGULAR MATRIX IN GAUSSJ."])
        ipiv[icol] += 1
        if irow != icol:
            a[irow], a[icol] = a[icol], a[irow]
        indxr[i], indxc[i] = irow, icol
        pivot = a[icol]
        if abs(pivot[icol]) <= ZERO:
            warning("GAUSSJ", ["SINGULAR MATRIX IN GAUSSJ."])
        pivinv = _trap(f32(1.0 / pivot[icol]))
        pivot[icol] = 1.0
        for col in range(n):
            pivot[col] = f32(pivot[col] * pivinv)
        for ll in range(n):
            if ll != icol:
                row = a[ll]
                dum = row[icol]
                row[icol] = 0.0
                for col in range(n):
                    row[col] = f32(row[col] - f32(pivot[col] * dum))
    for col in range(n - 1, -1, -1):
        if indxr[col] != indxc[col]:
            r, c = indxr[col], indxc[col]
            for row in a:
                row[r], row[c] = row[c], row[r]
    return a


def _matvec(a: list[list[float]], v: list[float]) -> list[float]:
    """Product of a 3 x 3 matrix and a column (MATPRO), summed in REAL from the left."""
    out = []
    for row in a:
        total = f32(0.0 + f32(row[0] * v[0]))  # SUM = 0.0: a product of -0.0 gives 0.0
        total = f32(total + f32(row[1] * v[1]))
        out.append(f32(total + f32(row[2] * v[2])))
    return out


def etsolv(
    dlayr1: float,
    psycon: float,
    rl: list[list[float]],
    rnet: list[float],
    rs: list[list[float]],
    stcnd1: float,
    tairhr: float,
    tshr1: float,
    vhcair: float,
    vpd: list[float],
) -> tuple[float, list[float], float, list[float]]:
    """Solve the three-zone model (ETSOLV): latent heat, canopy and surface temperatures.

    Returns the latent heat of the three zones together (``LH``, W/m2) and of each one
    (``LHEAT``), the temperature of the air in the canopy (``TCAN``) and those of the zones
    (``TSURF``). The lists of the zones are zero-based here: sunlit, shaded, soil.
    """
    vsp = f32(f32(vhcair * vpslop_real(tairhr)) / psycon)
    vp = f32(vhcair / psycon)
    dz1 = f32(dlayr1 / 2.0)
    irl = gaussj(rl)
    irs = gaussj(rs)
    vspirl = [[f32(vsp * x) for x in row] for row in irl]
    vhairs = [[f32(vhcair * x) for x in row] for row in irs]
    xmat = [[f32(vhairs[i][j] + vspirl[i][j]) for j in range(3)] for i in range(3)]
    gsoil = f32(stcnd1 / dz1)
    xmat[2][2] = f32(xmat[2][2] + gsoil)
    rsl = gaussj(xmat)

    ymat = _matvec(irl, vpd)
    vpirld = [f32(vp * y) for y in ymat]
    hold = vpirld[2]
    vpirld[2] = f32(hold - f32(gsoil * f32(tshr1 - tairhr)))
    cmat = _matvec(rsl, vpirld)
    vpirld[2] = hold

    rslrn = _matvec(rsl, rnet)
    tdiff = [f32(rslrn[i] - cmat[i]) for i in range(3)]
    tsurf = [f32(tairhr + t) for t in tdiff]

    sheat = _matvec(vhairs, tdiff)
    ymat = _matvec(vspirl, tdiff)
    lheat = [f32(ymat[i] + vpirld[i]) for i in range(3)]
    lh = f32(f32(lheat[0] + lheat[1]) + lheat[2])
    sh = f32(f32(sheat[0] + sheat[1]) + sheat[2])
    # RBLCN is any element of RS off its diagonal: the aerodynamic resistance
    tcan = f32(f32(f32(sh * rs[0][1]) / vhcair) + tairhr)
    return lh, lheat, tcan, tsurf


def radb(
    clouds: float, eairhr: float, frshv: float, laishv: float, laislv: float, tairhr: float,
    tcan: float,
) -> list[float]:  # fmt: skip
    """Net loss of long-wave radiation of the three zones, W/m2 of land (RADB)."""
    xlai = f32(laislv + laishv)
    tkair = f32(tairhr + 273.0)
    tkcan = f32(tcan + 273.0)
    tk2can = f32(tkcan * tkcan)
    tk4can = f32(tk2can * tk2can)
    try:
        emisa0 = f32(f32(1.24) * pow_real(f32(f32(eairhr / 100.0) / tkair), SEVENTH))
    except ValueError as error:
        raise FloatingPointError("power of a negative vapor pressure (RADB)") from error
    cloudy = f32(f32(f32(f32(1.0 - emisa0) * 4.0) * 11.0) / tkair)  # (1-EMISA0)*4*DELT/TKAIR
    emisa = f32(f32(clouds * f32(1.0 - cloudy)) + f32(f32(1.0 - clouds) * emisa0))
    tk2air = f32(tkair * tkair)
    tk4sky = f32(emisa * f32(tk2air * tk2air))
    emisav = f32(f32(frshv * EMISL) + f32(f32(1.0 - frshv) * EMISS))
    rback = f32(f32(emisav * SBZCON) * f32(tk4can - tk4sky))
    if xlai > 0.0:
        rbklf = f32(frshv * rback)
        return [f32(f32(0.7) * rbklf), f32(f32(0.3) * rbklf), f32(f32(1.0 - frshv) * rback)]
    return [0.0, 0.0, f32(f32(1.0 - frshv) * rback)]


def resblr(
    canht: float, fracsh: float, frshv: float, kdirbl: float, laish: float, laisl: float,
    lwidth: float, refht: float, tairhr: float, tcan: float, windhr: float, ra: float,
    ustar: float,
) -> tuple[float, list[float], float]:  # fmt: skip
    """Aerodynamic resistance and boundary-layer resistances of the three zones (RESBLR).

    ``ra`` and ``ustar`` are those of the call before in the hour: they are set again only
    while the canopy is at the temperature of the air, and the correction for stability starts
    from them. The resistance of the shaded leaves is the product of the shaded fraction and
    that of the *sunlit* leaves, already multiplied by the fraction (``RBSH = FRSHV * RBSL``
    after ``RBSL = FRSHV * RBSL``), as in the source.
    """
    xlai = f32(laish + laisl)
    windsp = max(windhr, f32(0.1))
    h = canht
    z0m = max(ZS0M, f32(f32(0.13) * h))
    if 0.0 < frshv < 1.0:
        z0m = f32(4.0 * z0m)
    d = f32(f32(0.77) * h)
    z0h = f32(z0m / 5.0)
    hmd = f32(h - d)
    zmd = f32(refht - d)
    lzz0m = _log(f32(zmd / z0m))
    lzz0h = _log(f32(zmd / z0h))
    tkair = f32(tairhr + 273.0)
    dt = f32(tcan - tairhr)
    if abs(dt) <= ZERO:
        ustar = f32(f32(VON_KARMAN * windsp) / lzz0m)
        ra = f32(lzz0h / f32(VON_KARMAN * ustar))

    # Correction of RA for the stability of the air (Choudhury et al., 1986)
    ustar3 = f32(f32(ustar * ustar) * ustar)
    mo = _trap(f32(-f32(f32(GRAVITY_TERM * dt) * zmd) / f32(f32(ra * tkair) * ustar3)))
    psim = psih = 0.0
    if abs(mo) <= ZERO:
        pass
    elif mo > ZERO:  # Stable
        psim = max(_trap(f32(-5.0 * mo)), -5.0)
        psih = psim
    else:  # Unstable
        x = pow_real(f32(1.0 - f32(16.0 * mo)), 0.25)
        half = f32(f32(1.0 + x) / 2.0)
        a = f32(half * half)
        b = f32(f32(1.0 + f32(x * x)) / 2.0)
        psim = f32(f32(_log(f32(a * b)) - f32(2.0 * atanf(x))) + HALF_PI)
        psih = f32(2.0 * _log(b))
        ratio = _trap(f32(psih / psim))
        psim = min(psim, f32(lzz0m - f32(0.1)))
        psih = f32(ratio * psim)

    ustar = _trap(f32(f32(VON_KARMAN * windsp) / f32(lzz0m - psim)))
    ra = _trap(f32(f32(lzz0h - psih) / f32(VON_KARMAN * ustar)))

    if xlai > 0.0:
        # Wind at the top of the canopy, and resistances of the leaves and of the soil below
        # them (extension of Choudhury and Monteith, 1988)
        lhz0m = _log(f32(hmd / z0m))
        windh = max(f32(f32(windsp * lhz0m) / lzz0m), f32(0.1))
        root = f32(sqrt(f32(lwidth / windh)))
        k1 = _trap(f32(f32(ETAW / 2.0) + f32(f32(kdirbl * xlai) / fracsh)))
        rbsl = f32(f32(root * k1) / f32(f32(f32(0.01) * xlai) * f32(1.0 - exp(-k1))))
        rbsl = min(_trap(rbsl), RMAX)
        # The source computes here the resistance of all the leaves (RBLF) and, from it, that
        # of the shaded ones, RBSH = 1.0 / (1.0/RBLF - 1.0/RBSL), which the next assignment
        # of RBSH overwrites: the compiler leaves those statements out, and with them the
        # division by zero of a canopy without sunlit leaves (RBLF = RBSL).
        rbsl = f32(frshv * rbsl)
        rbsh = f32(frshv * rbsl)
        kh = f32(f32(f32(f32(0.16) * windsp) * hmd) / lzz0m)
        k2 = f32(exp(f32(f32(-ETAK * ZS0H) / h)) - exp(f32(f32(-ETAK * f32(d + z0h)) / h)))
        rbss = _trap(f32(f32(f32(h * EXP_ETAK) * k2) / f32(ETAK * kh)))
        rbss = f32(frshv * rbss)
    else:
        rbsl = rbsh = RMAX
        rbss = 0.0
    return ra, [rbsl, rbsh, rbss], ustar


def etres(
    canopy: Canopy, cen: float, condsh: float, condsl: float, light: Absorption, tcan: float,
    ra: float, ustar: float,
) -> tuple[float, list[list[float]], list[list[float]], float]:  # fmt: skip
    """Resistances to sensible and to latent heat of the three zones (ETRES).

    Returns ``RA``, the matrices ``RL`` and ``RS`` of ETSOLV, and ``USTAR``. As in the source,
    leaves that are shaded and closed take the cuticular resistance over the area of the
    *sunlit* leaves (``RSSH = RCUTIC / LAISL``).
    """
    laish, laisl = light.laish, light.laisl
    xlai = f32(laish + laisl)
    ra, rb, ustar = resblr(
        canopy.canht, light.fracsh, light.frshv, light.kdirbl, laish, laisl, canopy.lwidth,
        canopy.refht, canopy.tairhr, tcan, canopy.windhr, ra, ustar,
    )  # fmt: skip
    if xlai > 0.0:
        if condsl > 0.0:
            rssl = max(f32(_trap(f32(1.0 / f32(condsl * laisl))) - rb[0]), 1.0)
        else:
            rssl = _trap(f32(canopy.rcutic / laisl))
        if condsh > 0.0:
            rssh = max(f32(_trap(f32(1.0 / f32(condsh * laish))) - rb[1]), 1.0)
        else:
            rssh = _trap(f32(canopy.rcutic / laisl))
    else:
        # RESBLR gives the largest resistance to the leaves of a bare soil.
        rssl = rssh = 0.0
    # Resistance of the soil surface, which grows as the evaporation zone dries
    if cen <= canopy.cec:
        rsss = 0.0
    else:
        power = pow_real(f32(cen - canopy.cec), f32(1.37))
        growth = f32(_checked_exp(f32(f32(0.0117) * power)) - 1.0)
        # The product overflows before EXP does (CEN - CEC from 651 to 679)
        rsss = f32(100.0 + _trap(f32(154.0 * growth)))
    rsurf = [min(rssl, RMAX), min(rssh, RMAX), min(rsss, RMAX)]
    rs = [[ra] * 3 for _ in range(3)]
    rl = [[ra] * 3 for _ in range(3)]
    for i in range(3):
        rs[i][i] = f32(ra + rb[i])
        rl[i][i] = f32(f32(ra + rb[i]) + rsurf[i])
    return ra, rl, rs, ustar


class _Air:
    """Properties of the air of the hour, which CANPET computes from its temperature and
    humidity: they are the same in every call of the hour."""

    __slots__ = ("eairhr", "lhvap", "psycon", "vhcair", "vpd")

    def __init__(self, tairhr: float, rhumhr: float) -> None:
        esathr = vpsat_real(tairhr)  # Pa
        eairhr = f32(f32(esathr * rhumhr) / 100.0)  # Pa
        tk = f32(tairhr + 273.0)
        rt = f32(f32(8.314) * tk)
        dvapor = f32(f32(MWATER * eairhr) / rt)  # kg/m3
        daird = f32(f32(MAIR * f32(PATM - eairhr)) / rt)
        dair = f32(dvapor + daird)
        q = f32(dvapor / dair)
        shair = f32(SHAIRD * f32(1.0 + f32(f32(0.84) * q)))  # J/kg/K
        self.eairhr = eairhr
        self.vhcair = f32(dair * shair)  # J/m3/K
        self.lhvap = f32(f32(2501.0 - f32(f32(2.373) * tairhr)) * 1000.0)  # J/kg
        self.psycon = f32(f32(shair * PATM) / f32(f32(0.622) * self.lhvap))  # Pa/K
        deficit = f32(esathr - eairhr)
        self.vpd = [deficit, deficit, deficit]


def canpet(
    canopy: Canopy, air: _Air, zones: Zones, light: Absorption, condsh: float, condsl: float,
    tcan: float, ra: float, ustar: float,
) -> tuple[float, float, float, float, float]:  # fmt: skip
    """Evapotranspiration of the canopy and temperatures of the zones (CANPET).

    Returns the soil evaporation and the transpiration (mm/h), the temperature of the air in
    the canopy and the ``RA`` and ``USTAR`` of RESBLR; the temperatures of the zones are left
    in ``zones.tsurf``.
    """
    xlai = f32(light.laish + light.laisl)
    dlayr1 = f32(canopy.dlayr2[1] / 100.0)
    ra, rl, rs, ustar = etres(canopy, zones.cen, condsh, condsl, light, tcan, ra, ustar)
    radbk = radb(
        canopy.clouds, air.eairhr, light.frshv, light.laishv, light.laislv, canopy.tairhr, tcan
    )
    rabs = light.rabs
    rnet = [f32(rabs[1] - radbk[0]), f32(rabs[2] - radbk[1]), f32(rabs[3] - radbk[2])]
    lh, lheat, tcan, tsurf = etsolv(
        dlayr1, air.psycon, rl, rnet, rs, canopy.stcond[1], canopy.tairhr, zones.tshr[1],
        air.vhcair, air.vpd,
    )  # fmt: skip
    ethr = _trap(f32(f32(lh / air.lhvap) * 3600.0))
    ehr = _trap(f32(f32(lheat[2] / air.lhvap) * 3600.0))
    _trap(tcan)
    zones.tsurf[1:4] = tsurf
    if xlai > 0.0:
        thr = f32(ethr - ehr)
    else:
        zones.tsurf[1] = zones.tsurf[2] = 0.0
        thr = 0.0
        ehr = ethr
    return ehr, thr, tcan, ra, ustar


def hsoilt(canopy: Canopy, tempss: float, tshr: list[float]) -> None:
    """Update the temperature of the layers with the heat that flows between them in the hour
    (HSOILT), from the temperature of the soil surface, ``tempss``. The bottom of the profile
    exchanges heat with a boundary at the normal temperature of the day (``TA``)."""
    nlayr, dlayr2, shcap, stcond = canopy.nlayr, canopy.dlayr2, canopy.shcap, canopy.stcond
    vhcap = [0.0] * (nlayr + 1)
    for i in range(1, nlayr + 1):
        vhcap[i] = f32(f32(f32(tshr[i] * shcap[i]) * dlayr2[i]) / 100.0)
    outflo = 0.0
    for i in range(1, nlayr + 1):
        if i == 1:
            dz = f32(f32(0.5 * dlayr2[1]) / 100.0)
            inflow = f32(f32(f32(tempss - tshr[1]) / dz) * stcond[1])
        else:
            inflow = outflo
        if i == nlayr:
            dz = f32(f32(0.5 * dlayr2[i]) / 100.0)
            outflo = f32(f32(f32(tshr[i] - canopy.ta) / dz) * stcond[i])
        else:
            dz = f32(f32(0.5 * f32(dlayr2[i] + dlayr2[i + 1])) / 100.0)
            scond = f32(0.5 * f32(stcond[i] + stcond[i + 1]))
            outflo = f32(f32(f32(tshr[i] - tshr[i + 1]) / dz) * scond)
        vhcap[i] = f32(vhcap[i] + f32(f32(inflow - outflo) * SECONDS))
    for i in range(1, nlayr + 1):
        tshr[i] = _trap(f32(vhcap[i] / f32(f32(dlayr2[i] / 100.0) * shcap[i])))


def etphr(
    p: LeafParameters,
    canopy: Canopy,
    zones: Zones,
    light: Absorption,
    daytim: bool,
    xlai: float,
    co2hr: float,
    rnitp: float,
    slaad: float,
    tmin: float,
    rwuh: float,
    betamx: float = 1.0,
    leaf: bool = True,
) -> EnergyHour:
    """Evapotranspiration, photosynthesis and temperatures of one hour (ETPHR, ``EVAPO = Z``).

    ``rwuh`` is the water that the roots can take up in the hour (mm). The temperature of the
    air in the canopy is iterated, at most five times, until it changes less than 0.3 deg C.
    When the transpiration exceeds ``rwuh`` the conductances of the leaves are lowered, by
    interpolation between the last two, at most five times and until the transpiration is
    within 0.01 mm of the uptake or the temperature of the canopy changes less than 0.3 deg C;
    the photosynthesis is reduced by the same ratio. At the end the layers of the soil take the
    heat of the hour and the evaporation zone loses the water evaporated (``zones``).

    Without the leaf-level photosynthesis (``leaf`` false: a run of a sequence with
    ``PHOTO = C`` that keeps the energy balance of the first one) the daylight hours of a
    canopy have no energy balance: CANOPG is called, with the parameters ``p`` that the last
    run with ``PHOTO = L`` left, and nothing evaporates or transpires at the temperature of
    the air.
    """
    tairhr = canopy.tairhr
    air = _Air(tairhr, canopy.rhumhr)
    tcan = tairhr
    ehr = thr = t0hr = 0.0
    ra = ustar = 0.0
    zones.tsurf[1] = zones.tsurf[2] = zones.tsurf[3] = tairhr
    leaves = CanopyHour()
    tsurf = zones.tsurf

    def photosynthesis(stress: tuple[float, float] | None = None) -> CanopyHour:
        return canopg(
            p, light, co2hr, rnitp, slaad, tsurf[1], tmin, betamx, tempsh=tsurf[2],
            stress=stress, clip=False,
        )  # fmt: skip

    if daytim and xlai > 0.0 and not leaf:
        leaves = photosynthesis()
    elif daytim and xlai > 0.0:
        # Loop until the evapotranspiration and the photosynthesis are stable.
        repeat, iteration = True, 1
        condsh = condsl = 0.0
        while repeat and iteration <= 5:
            tcprev = tcan
            leaves = photosynthesis()
            condsh, condsl = leaves.condsh, leaves.condsl
            ehr, thr, tcan, ra, ustar = canpet(
                canopy, air, zones, light, condsh, condsl, tcan, ra, ustar
            )
            tcan = f32(f32(tcan + tcprev) / 2.0)
            repeat = abs(f32(tcan - tcprev)) > EMAXTC
            iteration += 1
        t0hr = thr

        # The soil water limits the transpiration: the conductances of the leaves are lowered,
        # and the photosynthesis is computed again.
        if thr > rwuh:
            floor = f32(1.0 / canopy.rcutic)
            cslprv = condsl
            condsl = f32(f32(condsl * rwuh) / thr)
            cshprv = condsh
            condsh = f32(f32(condsh * rwuh) / thr)
            repeat, iteration = True, 1
            while repeat and iteration <= 5:
                tcprev = tcan
                tprev = thr
                ehr, thr, tcan, ra, ustar = canpet(
                    canopy, air, zones, light, condsh, condsl, tcan, ra, ustar
                )
                tcan = f32(f32(tcan + tcprev) / 2.0)
                errtc = abs(f32(tcan - tcprev))
                errtr = abs(f32(thr - rwuh))
                step = f32(thr - tprev)
                reach = f32(rwuh - tprev)
                hold = _trap(f32(cslprv + f32(f32(f32(condsl - cslprv) / step) * reach)))
                cslprv = condsl
                condsl = max(floor, hold)
                hold = _trap(f32(cshprv + f32(f32(f32(condsh - cshprv) / step) * reach)))
                cshprv = condsh
                condsh = max(floor, hold)
                repeat = errtr > EMAXTR and errtc > EMAXTC
                iteration += 1
            leaves = photosynthesis((condsl, condsh))
    else:
        # Night, or bare soil: the leaves are closed.
        repeat, iteration = True, 1
        while repeat and iteration <= 5:
            tcprev = tcan
            ehr, thr, tcan, ra, ustar = canpet(canopy, air, zones, light, 0.0, 0.0, tcan, ra, ustar)
            tcan = f32(f32(tcan + tcprev) / 2.0)
            repeat = abs(f32(tcan - tcprev)) > EMAXTC
            iteration += 1
        t0hr = thr
    pghr = leaves.pghr = max(leaves.pghr, 0.0)
    t0hr = max(t0hr, 0.0)
    thr = max(thr, 0.0)
    ehr = max(ehr, 0.0)

    # The soil takes the heat of the hour, and the evaporation zone loses its water.
    hsoilt(canopy, tsurf[3], zones.tshr)
    zones.swe = max(f32(zones.swe - ehr), 0.0)
    zones.cen = _trap(
        f32(f32(f32(canopy.dule - zones.swe) / f32(canopy.dule - canopy.lle)) * 100.0)
    )
    return EnergyHour(leaves, pghr, leaves.agefac, ehr, thr, t0hr, tcan)
