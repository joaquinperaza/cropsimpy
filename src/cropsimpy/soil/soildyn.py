"""The properties of the soil as the model uses them (DSSAT-CSM ``SOILDYN``).

DSSAT-CSM prepares the soil in two steps. Its input module reads the profile, builds the
model's layers and writes the result to a temporary text file (``DSSAT48.INP``). ``SOILDYN``
then reads that file, fills in defaults for what is missing and derives a few more properties.
The values therefore reach the model rounded to the decimals of the temporary file, and this
module rounds them in the same way.

During the season ``SOILDYN`` updates the albedo of the surface (wet soil is darker, mulch and
canopy cover it) and the properties that change with tillage and with the organic matter of
the soil. A tillage operation (simulation option ``TILL``) changes the bulk density, the
thickness, the saturated water content and the saturated hydraulic conductivity of the layers
it reaches and the runoff curve number, and mixes their sand, silt and clay; the kinetic energy
of the rain and of the irrigation that follow brings the properties back to those of the
settled soil.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilUtilities/SOILDYN.for`` (``SOILDYN``, ``ALBEDO_avg``), and for what
the input module does before it ``InputModule/IPSOIL_Inp.for``, ``InputModule/IPSLIN.for``,
``InputModule/INSOIL.for`` and the formats of ``InputModule/optempy2k.for``. The checks of the
initial soil water are those of ``IPWBAL`` in ``Soil/SoilWater/WBSUBS.for``.
"""

from collections.abc import Sequence
from math import exp

from cropsimpy.core.fortran import NL, as_written, one_based, single
from cropsimpy.management.experiment import InitialConditions, SoilAnalysis
from cropsimpy.management.tillage import TillVals, tillevent
from cropsimpy.soil.layers import MISSING, lmatch, model_depths
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.retc_vg import van_genuchten
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soilmixing import soilmixing
from cropsimpy.soil.texture import residual_water, textureclass


class SoilProp:
    """The soil of the simulation (DSSAT-CSM's ``SoilType``)."""

    def __init__(self) -> None:
        self.nlayr = 0
        self.adcoef: list[float] = [0.0] * (NL + 1)  # Anion adsorption coefficient
        self.bd: list[float] = [0.0] * (NL + 1)  # Bulk density, g/cm3
        self.cec: list[float] = [0.0] * (NL + 1)  # Cation exchange capacity, cmol/kg
        self.clay: list[float] = [0.0] * (NL + 1)  # %
        self.dlayr: list[float] = [0.0] * (NL + 1)  # Thickness, cm
        self.ds: list[float] = [0.0] * (NL + 1)  # Depth of the base, cm
        self.dul: list[float] = [0.0] * (NL + 1)  # Drained upper limit, cm3/cm3
        self.kg2ppm: list[float] = [0.0] * (NL + 1)  # Conversion from kg/ha to mg/kg
        self.ll: list[float] = [0.0] * (NL + 1)  # Lower limit, cm3/cm3
        self.oc: list[float] = [0.0] * (NL + 1)  # Organic carbon, %
        self.ph: list[float] = [0.0] * (NL + 1)
        self.poros: list[float] = [0.0] * (NL + 1)  # Porosity, fraction
        self.sand: list[float] = [0.0] * (NL + 1)  # %
        self.sat: list[float] = [0.0] * (NL + 1)  # Saturation, cm3/cm3
        self.silt: list[float] = [0.0] * (NL + 1)  # %
        self.stones: list[float] = [0.0] * (NL + 1)  # %
        self.swcn: list[float] = [0.0] * (NL + 1)  # Saturated hydraulic conductivity, cm/h
        self.totn: list[float] = [0.0] * (NL + 1)  # Total N, %
        self.totorgn: list[float] = [0.0] * (NL + 1)  # Organic N, kg/ha (-99: not known)
        self.wr: list[float] = [0.0] * (NL + 1)  # Root growth factor, 0-1
        self.wcr: list[float] = [0.0] * (NL + 1)  # Residual water content, cm3/cm3
        # Van Genuchten parameters of the water retention curve (not a number: no fit)
        self.alphavg: list[float] = [0.0] * (NL + 1)  # 1/cm
        self.mvg: list[float] = [0.0] * (NL + 1)
        self.nvg: list[float] = [0.0] * (NL + 1)
        self.texture: list[str] = [""] * (NL + 1)
        self.coarse: list[bool] = [False] * (NL + 1)
        self.cn = MISSING  # Runoff curve number
        self.dmod = MISSING  # Factor of the mineralization of organic matter
        self.etdr = 0.2  # Tile drainage rate
        self.salb = MISSING  # Albedo of the bare, dry soil
        self.msalb = MISSING  # Albedo of the soil with the effects of water and mulch
        self.cmsalb = MISSING  # Albedo of the soil, the mulch and the canopy
        self.swalb = MISSING  # Albedo of the soil with the effect of water
        self.slpf = 1.0  # Soil fertility (photosynthesis) factor
        self.swcon = MISSING  # Drainage rate, fraction per day
        self.u = MISSING  # Stage 1 evaporation limit, mm

    def layers(self, name: str) -> list[float]:
        """Return a property of the layers as a plain list, top layer first."""
        return getattr(self, name)[1 : self.nlayr + 1]


def _number(value: float | None) -> float:
    return MISSING if value is None else value


# The REAL constants of the effects of the organic matter on the soil properties (SOILDYN)
_R0_01 = single(0.01)
_R1_E_5 = single(1.0e-5)
_R4_46E_5 = single(4.46e-5)
_R0_224 = single(0.224)
_R2_65 = single(2.65)
_R1_2 = single(1.2)
_R1_80 = single(1.80)
_R0_8 = single(0.8)
_R0_95 = single(0.95)
_R0_004966 = single(0.004966)
_R0_2423 = single(0.2423)
_R0_002208 = single(0.002208)
_R0_1434 = single(0.1434)
_R0_002228 = single(0.002228)
_R0_02671 = single(0.02671)


def _som_pct(somlit: float, bd: float, dlayr: float) -> float:
    """``SomLit * 1.E-5 / (BD * DLAYR) * 100.``: organic matter, %, in single precision."""
    f = single
    return f(f(f(somlit * _R1_E_5) / f(bd * dlayr)) * 100.0)


def _bd_calc(som_pct: float) -> float:
    """``100. / (SOM_PCT / 0.224 + (100. - SOM_PCT) / 2.65)``, in single precision."""
    f = single
    return f(100.0 / f(f(som_pct / _R0_224) + f(f(100.0 - som_pct) / _R2_65)))


def read_soil(
    soil: Soil,
    mesol: str,
    iswwat: str,
    initial: InitialConditions | None = None,
    iswnit: str = "N",
    analysis: SoilAnalysis | None = None,
) -> tuple[SoilProp, list[float]]:
    """Return the soil of the simulation and its initial water content by layer.

    ``mesol`` is the soil layer distribution option, ``iswwat`` the water balance switch and
    ``iswnit`` the nitrogen balance switch. ``initial`` holds the initial conditions of the
    experiment, if it has them. With nitrogen enabled, ``analysis`` replaces the soil profile
    data in the layers covered by the analysis.
    """
    # ------------------------------------------------------------------------------------------
    # Input module: IPSOIL_Inp
    profile = [layer.slb for layer in soil.layers]
    nlayri = len(profile)

    def column(name: str) -> list[float]:
        return [_number(getattr(layer, name)) for layer in soil.layers]

    ll = column("slll")
    dul = column("sdul")
    sat = column("ssat")
    shf = column("srgf")
    swcn = column("ssks")

    salb = _number(soil.salb)
    u = _number(soil.slu1)
    swcon = _number(soil.sldr)
    cn2 = _number(soil.slro)
    slnf = _number(soil.slnf)
    slpf = _number(soil.slpf)
    if swcon < 0.0:
        raise ValueError(f"soil {soil.id}: the drainage rate (SLDR) is missing")
    if cn2 <= 0.0:
        raise ValueError(f"soil {soil.id}: the runoff curve number (SLRO) is missing")
    if salb <= 0.0:
        raise ValueError(f"soil {soil.id}: the albedo (SALB) is missing")
    if slnf > 1.0 or slnf < 0.0:
        slnf = 1.0

    if iswwat != "N":
        for j in range(nlayri):
            if dul[j] - sat[j] > 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SDUL is greater than SSAT")
            if ll[j] - dul[j] > 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SLLL is greater than SDUL")
            if dul[j] < 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SDUL is missing")
            if abs(sat[j] - dul[j]) <= 0.0:
                sat[j] = dul[j] + 0.01
            if abs(dul[j] - ll[j]) <= 0.0:
                ll[j] = dul[j] - 0.01
            if shf[j] < 0.0:
                raise ValueError(
                    f"soil {soil.id}, layer {j + 1}: the root growth factor is missing"
                )
            if swcn[j] < 0.0:
                swcn[j] = -99.0

    depths = model_depths(profile, mesol)
    nlayr = len(depths)

    def matched(values: Sequence[float]) -> list[float]:
        return lmatch(profile, values, depths)

    ll = matched(ll)
    dul = matched(dul)
    sat = matched(sat)
    shf = matched(shf)
    swcn = matched(swcn)
    bd = matched(column("sbdm"))
    oc = matched(column("sloc"))
    clay = matched(column("slcl"))
    silt = matched(column("slsi"))
    stones = matched(column("slcf"))
    totn = matched(column("slni"))
    ph = matched(column("slhw"))
    cec = matched(column("scec"))
    adcoef = matched(column("sadc"))

    # Input module: IPSLIN, the initial soil water of the experiment on the model's layers.
    swinit = [MISSING] * nlayr
    if initial is not None and initial.layers:
        dlayri = [_number(layer.icbl) for layer in initial.layers]
        swinit = lmatch(dlayri, [_number(layer.sh2o) for layer in initial.layers], depths)
        for layer in range(nlayr):
            if iswwat != "N":
                if swinit[layer] > 0.75:
                    raise ValueError("initial soil water greater than 0.75 cm3/cm3")
                if swinit[layer] < 0.00:
                    swinit[layer] = dul[layer]

    # Input module: IPSLAN, the soil analysis of the experiment. With the nitrogen balance, its
    # values replace those of the profile in the layers it covers; a column whose first value
    # is missing is not used.
    if iswnit == "Y" and analysis is not None and analysis.layers:
        sabl = [_number(layer.sabl) for layer in analysis.layers]

        def analysed(name: str) -> list[float]:
            return [_number(getattr(layer, name)) for layer in analysis.layers]

        for name, limit in (("sadm", 10.0), ("saoc", 100.0), ("sani", 10.0)):
            if any(value > limit for value in analysed(name)):
                raise ValueError(f"soil analysis: {name.upper()} greater than {limit}")
        for name, values, lowest in (
            ("sadm", bd, 0.0),  # Bulk density
            ("saoc", oc, -1.0e-6),  # Organic carbon, %
            ("sani", totn, -1.0e-6),  # Total nitrogen, %
            ("saphw", ph, 0.0),  # pH in water
        ):
            given = analysed(name)
            if given[0] > lowest:
                matched_values = lmatch(sabl, given, depths)
                for layer in range(nlayr):
                    if matched_values[layer] > lowest:
                        values[layer] = matched_values[layer]

    # Input module: INSOIL
    if iswwat != "Y":
        swinit = list(dul)
    else:
        for layer in range(nlayr):
            if swinit[layer] <= 0:
                swinit[layer] = dul[layer]
            bd[layer] = max(0.0, bd[layer])
            ph[layer] = max(0.0, ph[layer])
            if oc[layer] <= 0.0:
                oc[layer] = -99.0
            totn[layer] = max(totn[layer], -9.0)

    # ------------------------------------------------------------------------------------------
    # The temporary file: every value is written with a fixed number of decimals (OPTEMPY2K)
    # and read back by SOILDYN.
    def written(values: Sequence[float], decimals: int) -> list[float]:
        return [as_written(value, decimals) for value in values]

    s = SoilProp()
    s.nlayr = nlayr
    s.salb = as_written(salb, 2)
    s.u = as_written(u, 1)
    s.swcon = as_written(swcon, 2)
    s.cn = as_written(cn2, 0)
    s.dmod = as_written(slnf, 2)
    s.slpf = as_written(slpf, 2)
    s.ds = one_based(written(depths, 0))
    s.ll = one_based(written(ll, 3))
    s.dul = one_based(written(dul, 3))
    s.sat = one_based(written(sat, 3))
    s.wr = one_based(written(shf, 3))
    s.swcn = one_based([as_written(value, _swcn_decimals(value)) for value in swcn])
    s.bd = one_based(written(bd, 2))
    s.oc = one_based([as_written(v, 3 if 0.0 < v < 9.99 else 1) for v in oc])
    s.clay = one_based(written(clay, 1))
    s.silt = one_based(written(silt, 1))
    s.stones = one_based(written(stones, 1))
    s.totn = one_based([as_written(v, 2 if v > 10.0 else 3 if v > 0.0 else 1) for v in totn])
    s.ph = one_based(written(ph, 2))
    s.cec = one_based(written(cec, 2))
    s.adcoef = one_based(written(adcoef, 2))
    sw = one_based(written(swinit, 3))

    # ------------------------------------------------------------------------------------------
    # SOILDYN, RUNINIT
    # Initial soil water below the lower limit or above saturation (also in IPWBAL).
    for layer in range(1, nlayr + 1):
        if sw[layer] < s.ll[layer]:
            if layer == 1:
                # The top layer can be as dry as air-dry soil.
                swad = 0.30 * s.ll[layer]
                sw[layer] = max(sw[layer], swad)
            else:
                sw[layer] = s.ll[layer]
    for layer in range(1, nlayr + 1):
        sw[layer] = min(sw[layer], s.sat[layer])

    if s.salb < 1.0e-4:
        s.salb = 0.15
    if s.slpf < 1.0e-4:
        s.slpf = 1.0
    if s.cn <= 25.0 or (s.cn > 98.0 and iswwat == "Y"):
        if s.cn <= 0.0:
            s.cn = 80.0
        s.cn = min(s.cn, 98.0)
        s.cn = max(s.cn, 25.0)
    if s.u < 1.0e-4:
        s.u = 6.0
    if s.swcon < 1.0e-4:
        s.swcon = 0.25

    for layer in range(1, nlayr + 1):
        if layer == 1:
            s.dlayr[1] = s.ds[1]
        else:
            s.dlayr[layer] = s.ds[layer] - s.ds[layer - 1]
        if s.wr[layer] < 0.0:
            raise ValueError(f"soil {soil.id}, layer {layer}: the root growth factor is missing")
        if s.bd[layer] < 0.001:
            s.bd[layer] = 1.2
        if s.ph[layer] <= 1.0 or s.ph[layer] > 10.0:
            s.ph[layer] = 7.0
        if s.cec[layer] <= 0.0:
            s.cec[layer] = 15.5
        if s.stones[layer] > 100.0 or s.stones[layer] < 0.0:
            s.stones[layer] = 0.0
        s.adcoef[layer] = max(0.0, s.adcoef[layer])

    # Texture
    for layer in range(1, nlayr + 1):
        if s.clay[layer] + s.silt[layer] + s.sand[layer] > 100.001:
            s.clay[layer] = -99.0
            s.silt[layer] = -99.0
        if s.clay[layer] <= -0.001 or s.clay[layer] > 100.001:
            s.clay[layer] = 30.0
            if s.clay[layer] + s.silt[layer] > 100.0:
                s.clay[layer] = 100.0 - s.silt[layer]
        if s.silt[layer] <= -0.001 or s.silt[layer] > 100.001:
            s.silt[layer] = 30.0
            if s.clay[layer] + s.silt[layer] > 100.0:
                s.silt[layer] = 100.0 - s.clay[layer]
        s.sand[layer] = 100.0 - s.clay[layer] - s.silt[layer]
        s.sand[layer] = max(s.sand[layer], 0.0)
        s.texture[layer], s.coarse[layer] = textureclass(
            s.clay[layer], s.sand[layer], s.silt[layer]
        )

    # Organic carbon that is zero or missing is estimated from the texture.
    for layer in range(1, nlayr + 1):
        if s.oc[layer] < 1.0e-3 and iswwat == "Y":
            s.oc[layer] = (0.15 * (s.clay[layer] + s.silt[layer]) + 0.69) / 10.0

    # Initial ammonium and nitrate, read from the initial conditions of the temporary file to
    # work out the organic N of the layers whose total N is known.
    nh4, no3 = initial_nitrogen(initial, depths, iswwat, iswnit)
    for layer in range(1, nlayr + 1):
        s.kg2ppm[layer] = 10.0 / (s.bd[layer] * s.dlayr[layer])
        s.poros[layer] = 1.0 - s.bd[layer] / 2.65
        if s.poros[layer] < s.dul[layer]:
            s.poros[layer] = s.sat[layer]
        if s.totn[layer] > 1.0e-5:
            no3[layer] = max(no3[layer], 0.01)  # ppm
            nh4[layer] = max(nh4[layer], 0.01)
            # Total N is a percentage.
            s.totorgn[layer] = (s.totn[layer] * 1.0e4 - no3[layer] - nh4[layer]) / s.kg2ppm[layer]
            s.totorgn[layer] = max(0.0, s.totorgn[layer])
        else:
            s.totorgn[layer] = -99.0
        s.wcr[layer] = residual_water(s.texture[layer], s.ll[layer])

    # Van Genuchten parameters of the water retention curve, for the capillary fringe above a
    # water table. The soil file may give them (its third tier of layer data); they reach
    # SOILDYN through the temporary file, with two decimals. If any of the three is missing in
    # any layer, all are fitted to the water limits of the layers (RETC_VG).
    alphavg = one_based(written(matched(column("alfvg")), 2))
    mvg = one_based(written(matched(column("mvg")), 2))
    nvg = one_based(written(matched(column("nvg")), 2))
    wcres = one_based(written(matched(column("wcres")), 2))
    vg_ok = True
    for layer in range(1, nlayr + 1):
        if alphavg[layer] < -1.0e-6:
            vg_ok = False
        if mvg[layer] < -90.0:  # Negative values are accepted
            vg_ok = False
        if nvg[layer] < -1.0e-6:
            vg_ok = False
    for layer in range(1, nlayr + 1):
        if wcres[layer] < -1.0e-6:
            # The residual water content as SOILDYN holds it: a single-precision number, the
            # product of a double-precision ratio and the single-precision lower limit.
            s.wcr[layer] = single(residual_water(s.texture[layer], single(s.ll[layer])))
        else:
            s.wcr[layer] = wcres[layer]
        if not vg_ok:
            s.alphavg[layer], s.mvg[layer], s.nvg[layer] = van_genuchten(
                s.texture[layer],
                s.swcn[layer],
                s.ll[layer],
                s.dul[layer],
                s.sat[layer],
                s.wcr[layer],
            )
        else:
            s.alphavg[layer] = single(alphavg[layer])
            s.mvg[layer] = single(mvg[layer])
            s.nvg[layer] = single(nvg[layer])

    s.msalb = s.salb
    s.cmsalb = s.salb
    return s, sw


def initial_nitrogen(
    initial: InitialConditions | None,
    depths: Sequence[float],
    iswwat: str,
    iswnit: str,
) -> tuple[list[float], list[float]]:
    """Return the initial ammonium and nitrate of the model's layers, mg N per kg of soil.

    ``depths`` holds the depths of the bases of the model's layers. The values are those that
    the modules read from the temporary file: the initial conditions of the experiment moved to
    the model's layers (``IPSLIN``), checked (``INSOIL``) and written with one to three
    decimals, depending on their size (``OPTEMPY2K``). The lists keep the Fortran indices.
    """
    nlayr = len(depths)
    inh4 = [MISSING] * nlayr
    ino3 = [MISSING] * nlayr
    if initial is not None and initial.layers:
        dlayri = [_number(layer.icbl) for layer in initial.layers]
        inh4 = lmatch(dlayri, [_number(layer.snh4) for layer in initial.layers], depths)
        ino3 = lmatch(dlayri, [_number(layer.sno3) for layer in initial.layers], depths)
        if iswnit == "Y":
            for layer in range(nlayr):
                if inh4[layer] < 0.0:
                    inh4[layer] = 0.01
                if inh4[layer] > 100.0:
                    raise ValueError("initial soil ammonium greater than 100 mg/kg")
                if ino3[layer] < 0.0:
                    ino3[layer] = 0.01
                if ino3[layer] > 100.0:
                    raise ValueError("initial soil nitrate greater than 100 mg/kg")

    # INSOIL
    if iswwat != "Y":
        inh4 = [0.0] * nlayr
        ino3 = [0.0] * nlayr
    else:
        for layer in range(nlayr):
            ino3[layer] = max(0.0, ino3[layer])
            inh4[layer] = max(0.0, inh4[layer])

    def written(value: float) -> float:
        value = single(value)
        if 0.0 < value < 1.0:
            return as_written(value, 3)
        if 0.0 < value < 10.0:
            return as_written(value, 2)
        return as_written(value, 1)

    return one_based(map(written, inh4)), one_based(map(written, ino3))


def _swcn_decimals(swcn: float) -> int:
    """Decimals with which the input module writes a saturated hydraulic conductivity."""
    if swcn < 1.0e-6:
        return 0
    if swcn < 0.1:
        return 4
    if swcn < 1.0:
        return 3
    if swcn < 10.0:
        return 2
    if swcn < 100.0:
        return 1
    return 0


def albedo_avg(
    ktrans: float, meinf: str, mulch: Mulch, soilprop: SoilProp, sw1: float, xhlai: float
) -> None:
    """Set the albedo of the surface from the wetness of the soil, the mulch and the canopy."""
    # Soil water effect: wet soil reflects less.
    ff = (sw1 - 0.03) / (soilprop.dul[1] - 0.03)
    ff = max(0.0, min(2.0, ff))
    swalb = soilprop.salb * (1.0 - 0.45 * ff)

    if meinf in ("R", "S", "M"):
        mulchcover = mulch.mulchcover
        mulchalb = mulch.mulchalb
        msalb = mulchcover * mulchalb + (1.0 - mulchcover) * swalb
    else:
        msalb = swalb

    cancov = 1.0 - exp(-ktrans * xhlai)
    cmsalb = cancov * 0.23 + (1.0 - cancov) * msalb

    soilprop.cmsalb = cmsalb
    soilprop.msalb = msalb
    soilprop.swalb = swalb


class Soildyn:
    """The soil properties through the season: one method per phase."""

    def __init__(self, soilprop: SoilProp, iswwat: str, meinf: str, iswtil: str = "N") -> None:
        self.soilprop = s = soilprop
        self.iswwat = iswwat
        self.meinf = meinf
        self.iswtil = iswtil  # Tillage option of the simulation controls
        self.first = True
        # RUNINIT: the properties to go back to at the start of each season.
        self.bd_init = list(s.bd)
        self.cn_init = s.cn
        self.dlayr_init = list(s.dlayr)
        self.ds_init = list(s.ds)
        self.dul_init = list(s.dul)
        self.ll_init = list(s.ll)
        self.oc_init = list(s.oc)
        self.sat_init = list(s.sat)
        self.swcn_init = list(s.swcn)
        # Properties as modified by changes in soil organic matter.
        self.bd_som = list(s.bd)
        self.dul_som = list(s.dul)
        self.ds_som = list(s.ds)
        self.ll_som = list(s.ll)
        self.dlayr_som = list(s.dlayr)
        self.somlit_init: list[float] = [0.0] * (NL + 1)
        self.som_pct: list[float] = [0.0] * (NL + 1)  # Organic matter, %
        self.som_pct_init: list[float] = [0.0] * (NL + 1)
        self.bd_calc: list[float] = [0.0] * (NL + 1)  # Bulk density from the organic matter
        self.bd_calc_init: list[float] = [0.0] * (NL + 1)
        # Tillage
        self.ntil = 0  # Number of tillage operations of the experiment
        self.tilled = False  # The soil has not settled since the last tillage
        self.crain = 0.0  # Rain and irrigation since the last tillage, mm
        self.lcrain = 0.0  # ... up to the last day with rain or irrigation, mm
        self.sumke = 0.0  # Kinetic energy of the rain since the last tillage
        self.kechge: list[float] = [0.0] * (NL + 1)  # What is left of the tillage effect, 0-1
        self.mulchcover = 0.0  # Fraction of the surface that the mulch covers
        self.soilcov = 0.0
        # Properties of the soil just after the last tillage
        self.cn_tilled = 0.0
        self.bd_tilled: list[float] = [0.0] * (NL + 1)
        self.dl_tilled: list[float] = [0.0] * (NL + 1)
        self.ds_tilled: list[float] = [0.0] * (NL + 1)
        self.sat_tilled: list[float] = [0.0] * (NL + 1)
        self.sc_tilled: list[float] = [0.0] * (NL + 1)

    def seasinit(self, ntil: int = 0) -> None:
        """Start a season. ``ntil`` is the number of tillage operations of the experiment."""
        if self.iswwat == "N":
            return
        s = self.soilprop
        self.ntil = ntil
        self.first = True
        self.tilled = False
        self.sumke = 0.0
        self.kechge = [0.0] * (NL + 1)
        self.crain = 0.0
        self.lcrain = 0.0
        s.bd = list(self.bd_init)
        s.cn = self.cn_init
        s.dlayr = list(self.dlayr_init)
        s.ds = list(self.ds_init)
        s.dul = list(self.dul_init)
        s.ll = list(self.ll_init)
        s.oc = list(self.oc_init)
        s.sat = list(self.sat_init)
        s.swcn = list(self.swcn_init)
        self.bd_som = list(s.bd)
        self.dul_som = list(s.dul)
        self.ds_som = list(s.ds)
        self.ll_som = list(s.ll)
        self.dlayr_som = list(s.dlayr)
        for layer in range(1, s.nlayr + 1):
            s.kg2ppm[layer] = 10.0 / (s.bd[layer] * s.dlayr[layer])
            s.poros[layer] = 1.0 - s.bd[layer] / 2.65
            if s.poros[layer] < s.dul[layer]:
                s.poros[layer] = s.sat[layer]

    def rate(
        self,
        ktrans: float,
        mulch: Mulch,
        somlit: Sequence[float],
        sw: Sequence[float],
        xhlai: float,
        yrdoy: int = 0,
        tillvals: TillVals | None = None,
    ) -> None:
        """Update the albedo and the properties that follow the organic matter of the soil.

        ``somlit`` is the organic matter of each layer (humus plus fresh residues), kg/ha.
        ``tillvals`` holds today's tillage operations, if the soil is tilled on ``yrdoy``: the
        properties of the tilled soil are worked out here and applied in `integr`.
        """
        if self.iswwat == "N":
            return
        s = self.soilprop
        # The changes of the soil properties with the organic matter are differences of
        # nearly equal numbers (a bulk density changes by its last digits): they are worked out
        # in single precision, operation by operation, as DSSAT-CSM does. The water limits of a
        # dry layer are compared with its water content: their last bit decides whether roots
        # take water from it.
        f = single
        if self.first:
            # The initial organic matter is not known until the end of the initialization.
            self.somlit_init = list(somlit)
            for layer in range(1, s.nlayr + 1):
                self.som_pct[layer] = _som_pct(somlit[layer], f(s.bd[layer]), f(s.dlayr[layer]))
                # A bulk density computed from the organic matter: its change scales the bulk
                # density that the user gave.
                self.bd_calc[layer] = _bd_calc(self.som_pct[layer])
            self.som_pct_init = list(self.som_pct)
            self.bd_calc_init = list(self.bd_calc)
            self.first = False

        albedo_avg(ktrans, self.meinf, mulch, s, sw[1], xhlai)

        if self.meinf in ("R", "S", "M"):
            self.mulchcover = mulch.mulchcover
            for layer in range(1, s.nlayr + 1):
                dsom = f(somlit[layer] - self.somlit_init[layer])  # kg[OM]/ha
                if dsom < _R0_01:
                    # No increase of organic matter: the properties are the initial ones.
                    self.bd_som[layer] = self.bd_init[layer]
                    self.dlayr_som[layer] = self.dlayr_init[layer]
                    self.ds_som[layer] = self.ds_init[layer]
                    self.dul_som[layer] = self.dul_init[layer]
                    self.ll_som[layer] = self.ll_init[layer]
                else:
                    # The layer thickens with the organic matter added: its mean bulk density
                    # is 0.224 g/cm3 (Adams, 1973).
                    # The REAL values of the input module (the soil, as written in its file)
                    bd_init = f(self.bd_init[layer])
                    dul_init = f(self.dul_init[layer])
                    ll_init = f(self.ll_init[layer])
                    ddlayr_som = f(dsom * _R4_46E_5)  # cm
                    self.dlayr_som[layer] = f(f(self.dlayr_init[layer]) + ddlayr_som)

                    # Organic matter as a percentage, with yesterday's bulk density.
                    self.som_pct[layer] = _som_pct(
                        somlit[layer], self.bd_som[layer], self.dlayr_som[layer]
                    )
                    self.bd_calc[layer] = _bd_calc(self.som_pct[layer])
                    self.bd_som[layer] = f(
                        f(self.bd_calc[layer] / self.bd_calc_init[layer]) * bd_init
                    )
                    # Limits of the bulk density
                    self.bd_som[layer] = min(self.bd_som[layer], f(bd_init * _R1_2), _R1_80)
                    self.bd_som[layer] = max(self.bd_som[layer], f(bd_init * _R0_8), _R0_95)
                    dbd_som = f(self.bd_som[layer] - bd_init)

                    if layer == 1:
                        self.ds_som[1] = self.dlayr_som[1]
                    else:
                        self.ds_som[layer] = f(f(s.ds[layer - 1]) + self.dlayr_som[layer])

                    self.som_pct[layer] = _som_pct(
                        somlit[layer], self.bd_som[layer], self.dlayr_som[layer]
                    )
                    doc = f(self.som_pct[layer] - self.som_pct_init[layer])

                    # The drained upper limit follows the texture (Gupta and Larson, 1979).
                    if s.coarse[layer]:
                        ddul_som = f(f(_R0_004966 * doc) - f(_R0_2423 * dbd_som))
                    else:
                        ddul_som = f(f(_R0_002208 * doc) - f(_R0_1434 * dbd_som))
                    if f(dul_init + ddul_som) < ll_init:
                        ddul_som = 0.0  # Unrealistic: the limit is left as it was yesterday.
                    else:
                        self.dul_som[layer] = f(dul_init + ddul_som)

                    # Lower limit
                    dll_som = f(f(_R0_002228 * doc) + f(_R0_02671 * dbd_som))
                    if f(ll_init + dll_som) < f(s.wcr[layer]):
                        dll_som = 0.0
                    else:
                        self.ll_som[layer] = f(ll_init + dll_som)

        # The effects of tillage are applied to the values modified by the organic matter.
        if (
            tillvals is not None
            and self.iswtil in ("Y", "R")
            and self.ntil > 0
            and yrdoy == tillvals.tildate
        ):
            bd_base = list(self.bd_som)
            cn_base = self.cn_init
            ds_base = list(self.ds_som)
            sat_base = list(self.sat_init)
            sc_base = list(self.swcn_init)
            dl_base = list(self.dlayr_init)

            self.crain = 0.0
            self.lcrain = 0.0

            # The effects of today's tillage on the soil properties: they are applied in the
            # integration.
            (
                self.bd_tilled,
                self.cn_tilled,
                self.dl_tilled,
                self.ds_tilled,
                self.sat_tilled,
                self.sc_tilled,
            ) = tillevent(
                s.bd, bd_base, s.cn, cn_base, dl_base, ds_base,
                s.sat, sat_base, s.swcn, sc_base, s.nlayr, tillvals,
            )  # fmt: skip

    def integr(
        self,
        somlitc: Sequence[float],
        rain: float = 0.0,
        yrdoy: int = 0,
        tillvals: TillVals | None = None,
    ) -> None:
        """Set today's soil properties. ``somlitc`` is the organic C of each layer, kg/ha.

        ``rain`` is today's rain (mm) and ``tillvals`` what the tillage module tells: whether
        the soil is tilled on ``yrdoy`` and the irrigation that settles a tilled soil.
        """
        if self.iswwat == "N":
            return
        s = self.soilprop
        nlayr = s.nlayr
        for layer in range(1, s.nlayr + 1):
            s.oc[layer] = somlitc[layer] * 1.0e-5 / (s.bd[layer] * s.dlayr[layer]) * 100.0

        # Fraction of the soil that is covered: by the mulch.
        self.soilcov = soilcov = self.mulchcover

        if tillvals is not None and ((self.iswtil in ("Y", "R") and self.ntil > 0) or self.tilled):
            tildate = tillvals.tildate
            til_irr = tillvals.til_irr
            self.crain = self.crain + rain + til_irr

            if yrdoy == tildate:
                # The properties of the tilled soil
                s.bd = list(self.bd_tilled)
                s.cn = self.cn_tilled
                s.dlayr = list(self.dl_tilled)
                s.ds = list(self.ds_tilled)
                s.sat = list(self.sat_tilled)
                s.swcn = list(self.sc_tilled)

                self.sumke = 0.0
                # Rain and irrigation up to the last day that had some
                self.lcrain = self.crain
                self.tilled = True

                # Mixing of the sand, the clay and the silt
                mixpct = tillvals.tilmix
                tdep = tillvals.tildep

                sand_premix = [0.0] * (NL + 1)
                clay_premix = [0.0] * (NL + 1)
                silt_premix = [0.0] * (NL + 1)
                for layer in range(1, nlayr + 1):
                    # Depths of the soil components, cm
                    sand_premix[layer] = s.sand[layer] * s.dlayr[layer] / 100.0
                    clay_premix[layer] = s.clay[layer] * s.dlayr[layer] / 100.0
                    silt_premix[layer] = s.silt[layer] * s.dlayr[layer] / 100.0

                sand_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, sand_premix)
                clay_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, clay_premix)
                silt_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, silt_premix)

                # Thickness of the layers that goes with the bulk density of the tilled soil
                for layer in range(1, nlayr + 1):
                    if abs(s.bd[layer] - self.bd_som[layer]) >= 0.01:
                        s.dlayr[layer] = self.dlayr_som[layer] * self.bd_som[layer] / s.bd[layer]
                    else:
                        s.dlayr[layer] = self.dlayr_som[layer]

                    # Depths to %
                    total = sand_mix[layer] + clay_mix[layer] + silt_mix[layer]
                    s.sand[layer] = sand_mix[layer] * 100.0 / total
                    s.clay[layer] = clay_mix[layer] * 100.0 / total
                    s.silt[layer] = silt_mix[layer] * 100.0 / total

                    # Organic C, %
                    s.oc[layer] = somlitc[layer] * 1.0e-5 / (s.bd[layer] * s.dlayr[layer]) * 100.0

            # The kinetic energy of the rain settles the soil: bulk density and hydraulic
            # conductivity go back towards their values before tillage.
            if (rain > 0.0 or til_irr > 0.0) and self.tilled:
                cumdep = 0.0
                self.tilled = False  # Set back to true in the loop on the layers

                # Only the soil cover of each day reduces the energy of that day's rain.
                if abs(self.crain - self.lcrain) > 1.0e-3:
                    self.sumke = self.sumke + 0.00217 * (self.crain - self.lcrain) * (1 - soilcov)
                else:
                    # Rain or irrigation on the day of tillage
                    self.sumke = self.sumke + 0.00217 * (rain + til_irr) * (1 - soilcov)
                self.lcrain = self.crain

                # Runoff curve number: the roughness of the surface decreases.
                a_s = 0.205 * s.oc[1]
                srate = 30.0
                rstl = srate * (1.0 - a_s)
                rstl = max(0.0, rstl)
                self.kechge[0] = exp(-rstl * self.sumke)
                s.cn = self.cn_init + (self.cn_tilled - self.cn_init) * self.kechge[0]

                for layer in range(1, nlayr + 1):
                    mcumdep = cumdep + s.dlayr[layer] / 2.0
                    cumdep = cumdep + s.dlayr[layer]

                    a_s = 0.205 * s.oc[layer]
                    rstl = srate * (1.0 - a_s)
                    rstl = max(0.0, rstl)
                    sumkel = self.sumke * exp(-0.05 * mcumdep)
                    self.kechge[layer] = kechge = exp(-rstl * sumkel)

                    s.bd[layer] = (
                        self.bd_som[layer] + (self.bd_tilled[layer] - self.bd_som[layer]) * kechge
                    )
                    s.swcn[layer] = (
                        self.swcn_init[layer]
                        + (self.sc_tilled[layer] - self.swcn_init[layer]) * kechge
                    )
                    s.sat[layer] = (
                        self.sat_init[layer]
                        + (self.sat_tilled[layer] - self.sat_init[layer]) * kechge
                    )

                    # While the bulk density of a layer is not back to its value before
                    # tillage, the soil is still tilled.
                    if abs(s.bd[layer] - self.bd_som[layer]) >= 0.01:
                        self.tilled = True
                        s.dlayr[layer] = self.dlayr_som[layer] * self.bd_som[layer] / s.bd[layer]
                    else:
                        s.bd[layer] = self.bd_som[layer]
                        s.dlayr[layer] = self.dlayr_som[layer]
                        s.sat[layer] = self.sat_init[layer]
                        s.swcn[layer] = self.swcn_init[layer]

            if not self.tilled:
                # The bulk density of every layer is back to its value before tillage: so
                # are the other properties.
                s.bd = list(self.bd_som)
                s.cn = self.cn_init
                s.dlayr = list(self.dlayr_som)
                s.sat = list(self.sat_init)
                s.swcn = list(self.swcn_init)
                self.sumke = 0.0
        else:
            # No tillage: the properties are those set by the organic matter.
            s.bd = list(self.bd_som)
            s.dlayr = list(self.dlayr_som)

        s.dul = list(self.dul_som)
        s.ll = list(self.ll_som)

        for layer in range(1, s.nlayr + 1):
            s.kg2ppm[layer] = 10.0 / (s.bd[layer] * s.dlayr[layer])
            if layer == 1:
                s.ds[1] = s.dlayr[1]
            else:
                s.ds[layer] = s.ds[layer - 1] + s.dlayr[layer]
            s.poros[layer] = 1.0 - s.bd[layer] / 2.65
            if s.poros[layer] < s.dul[layer]:
                s.poros[layer] = s.sat[layer]
            if s.dul[layer] - s.sat[layer] > 0.0:
                s.sat[layer] = s.dul[layer] + 0.01
            if s.ll[layer] - s.dul[layer] > 0.0:
                s.ll[layer] = s.dul[layer] - 0.01
