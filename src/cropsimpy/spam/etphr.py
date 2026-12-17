"""Hourly photosynthesis of soybean leaves and integration over the canopy.

Fortran source: ``SPAM/ETPHR.for`` (ETPHR, CANOPG, PGLFEQ and PGLEAF) with
``SPAM/ETPHOT.for`` (PGINP). This is the C3 path with daily evapotranspiration.
Both sunlit and shaded leaves are at air temperature. SPAM supplies the water
stress that the daily ETPHOT routine applies to the integrated photosynthesis.
"""

from dataclasses import dataclass

from cropsimpy.core.fortran import as_written, one_based
from cropsimpy.core.fortran import single as f32
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.utils import curv_real, tabex_real
from cropsimpy.spam.radabs import Absorption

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
    cco2lf = max(f32(pglf / f32(co2hr - cint)), 0.0)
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
) -> CanopyHour:
    """Integrate three sunlit leaf orientations and one shaded leaf class (CANOPG)."""
    laisl, laish = light.laisl, light.laish
    xlai = f32(laisl + laish)
    if xlai <= 0.0:
        return CanopyHour()
    slw = f32(1.0 / slaad)
    slwsl = f32(slw + f32(0.5 * p.slwslo * laish))
    slwsh = f32(slw - f32(0.5 * p.slwslo * laisl))
    pcnlsl = f32(rnitp + f32(0.5 * p.nslope * laish))
    pcnlsh = f32(rnitp - f32(0.5 * p.nslope * laisl))
    agmxsh, lfmxsh, qeffsh = pglfeq(p, co2hr, pcnlsh, slwsh, tairhr, tmin, betamx)
    agmxsl, lfmxsl, qeffsl = pglfeq(p, co2hr, pcnlsl, slwsl, tairhr, tmin, betamx)
    pgsum = consum = 0.0
    for i in range(1, 4):
        consun, pgsun = pgleaf(co2hr, lfmxsl, light.parsun[i], qeffsl, tairhr)
        if i == 2:
            pgsun = f32(pgsun * f32(1.6))
            consun = f32(consun * f32(1.6))
        pgsum = f32(pgsum + pgsun)
        consum = f32(consum + consun)
    pgsl = f32(pgsum / f32(3.6))
    condsl = f32(consum / f32(3.6))
    condsh, pgsh = pgleaf(co2hr, lfmxsh, light.parsh, qeffsh, tairhr)
    pghr = f32(f32(pgsl * laisl) + f32(pgsh * laish))
    agefac = f32(f32(f32(laisl * agmxsl) + f32(laish * agmxsh)) / xlai)
    # ETPHR clips the hourly canopy total after CANOPG, not each leaf rate.
    return CanopyHour(
        max(pghr, 0.0), agefac, lfmxsl, lfmxsh, pcnlsl, pcnlsh, slwsl, slwsh, condsl, condsh
    )
