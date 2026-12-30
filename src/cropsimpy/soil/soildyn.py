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

The module writes the warnings and notes of ``SOILDYN`` and of the soil part of the input
module (``IPSOIL``, ``IPSLIN``) to the messages of the simulation, and the daily
``SoilDyn.OUT``.

Fortran source: ``Soil/SoilUtilities/SOILDYN.for`` (``SOILDYN``, ``ALBEDO_avg``, ``SETPM``,
``PRINT_SOILPROP``, ``SoilLayerClass``, ``OPSOILDYN``, the parameters of ``calBrokCryPara`` in
``Soil/SoilWater/RETC_VG.for`` that its notes give), and for what
the input module does before it ``InputModule/IPSOIL_Inp.for``, ``InputModule/IPSLIN.for``
(``IPSLIN``, and ``IPSLAN`` for the soil analysis of the experiment),
``InputModule/INSOIL.for`` and the formats of ``InputModule/optempy2k.for``. The checks of the
initial soil water are those of ``IPWBAL`` in ``Soil/SoilWater/WBSUBS.for``.
"""

from collections.abc import Sequence

from cropsimpy.core import precision
from cropsimpy.core.control import Control
from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL, as_written, f_fmt, fit, i_fmt, nint, one_based, single
from cropsimpy.core.messages import current_control, info, warning
from cropsimpy.core.precision import crop_real, soil_kernel
from cropsimpy.core.precision import rounded as r32
from cropsimpy.io.sol import description_field, family_field
from cropsimpy.management.experiment import InitialConditions, SoilAnalysis
from cropsimpy.management.tillage import TillVals, tillevent
from cropsimpy.soil.layers import MISSING, lmatch, model_depths
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.retc_vg import brooks_corey, van_genuchten
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soilmixing import MixingMemory, soilmixing
from cropsimpy.soil.texture import residual_water, textureclass

ERRKEY = "SOILDYN"  # The routine that writes the messages of the module


class SoilProp:
    """The soil of the simulation (DSSAT-CSM's ``SoilType``)."""

    def __init__(self) -> None:
        self.nlayr = 0
        self.defaults_length = 0  # Saved LENGTH of the SOILDYN defaults message
        # What the soil mixing routine keeps between calls, which all its callers share
        self.mixing = MixingMemory()
        self.adcoef: list[float] = [0.0] * (NL + 1)  # Anion adsorption coefficient
        self.bd: list[float] = [0.0] * (NL + 1)  # Bulk density, g/cm3
        self.cec: list[float] = [0.0] * (NL + 1)  # Cation exchange capacity, cmol/kg
        self.clay: list[float] = [0.0] * (NL + 1)  # %
        self.dlayr: list[float] = [0.0] * (NL + 1)  # Thickness, cm
        self.ds: list[float] = [0.0] * (NL + 1)  # Depth of the base, cm
        # The same as the input module has it (no index 0): a layer divided in two can end at
        # 41.5 cm, which the temporary file rounds to 42
        self.input_depths: list[float] = []
        # Alternative electron acceptors, mol Ceq/m3 (methane production)
        self.saea: list[float] = [26.5] * (NL + 1)
        self.dul: list[float] = [0.0] * (NL + 1)  # Drained upper limit, cm3/cm3
        self.kg2ppm: list[float] = [0.0] * (NL + 1)  # Conversion from kg/ha to mg/kg
        self.ll: list[float] = [0.0] * (NL + 1)  # Lower limit, cm3/cm3
        self.oc: list[float] = [0.0] * (NL + 1)  # Organic carbon, %
        # The estimates as evaluated by SOILDYN in REAL, for the stock accounting.
        self.estimated_oc_real: dict[int, float] = {}
        # WATBAL's REAL water contents, only for a separate TSOMC calculation.
        self.stock_water: list[float] | None = None
        # Layers where HMET's REAL mean changes SOILT for the Godwin carbon stock.
        self.stock_temperature: dict[int, float] | None = None
        self.phkcl: list[float] = [0.0] * (NL + 1)  # pH in buffer
        self.ph: list[float] = [0.0] * (NL + 1)
        self.poros: list[float] = [0.0] * (NL + 1)  # Porosity, fraction
        self.sand: list[float] = [0.0] * (NL + 1)  # %
        self.sat: list[float] = [0.0] * (NL + 1)  # Saturation, cm3/cm3
        self.silt: list[float] = [0.0] * (NL + 1)  # %
        self.stones: list[float] = [0.0] * (NL + 1)  # %
        self.swcn: list[float] = [0.0] * (NL + 1)  # Saturated hydraulic conductivity, cm/h
        self.totn: list[float] = [0.0] * (NL + 1)  # Total N, %
        self.totorgn: list[float] = [0.0] * (NL + 1)  # Organic N, kg/ha (-99: not known)
        # Stable organic carbon of the soil analysis, % (-99: not known)
        self.sasc: list[float] = [-99.0] * (NL + 1)
        self.wr: list[float] = [0.0] * (NL + 1)  # Root growth factor, 0-1
        self.wcr: list[float] = [0.0] * (NL + 1)  # Residual water content, cm3/cm3
        # The second tier of the soil data, which the phosphorus model reads (-99: not known)
        self.caco3: list[float] = [-99.0] * (NL + 1)  # Calcium carbonate, %
        self.extp: list[float] = [-99.0] * (NL + 1)  # Extractable phosphorus, mg/kg
        self.totp: list[float] = [-99.0] * (NL + 1)  # Total phosphorus, mg/kg
        self.orgp: list[float] = [-99.0] * (NL + 1)  # Organic phosphorus, mg/kg
        self.totbas: list[float] = [-99.0] * (NL + 1)  # Base saturation, cmol/kg
        self.exk: list[float] = [-99.0] * (NL + 1)  # Exchangeable potassium, cmol/kg
        self.exna: list[float] = [-99.0] * (NL + 1)  # Exchangeable sodium, cmol/kg
        self.exca: list[float] = [-99.0] * (NL + 1)  # Exchangeable calcium, cmol/kg
        self.smpx = "-99  "  # Method of extraction of the phosphorus, code (SA001...)
        # Kind of each layer for the phosphorus model (SoilLayerClass): CALCAREOUS,
        # SLIGHTLYWEATHERED, HIGHLYWEATHERED, ANDISOL or UNKNOWN, in 17 characters
        self.soillayertype: list[str] = [" " * 17] * (NL + 1)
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
        # Fraction of the surface under a plastic mulch (PMFRACTION, which SETPM puts in
        # ModuleData for RNOFF, SOILEV and ESR_SoilEvap)
        self.pmfraction = 0.0
        self.swalb = MISSING  # Albedo of the soil with the effect of water
        self.slpf = 1.0  # Soil fertility (photosynthesis) factor
        self.swcon = MISSING  # Drainage rate, fraction per day
        self.u = MISSING  # Stage 1 evaporation limit, mm

    def _update_layer(self, layer: int, *, real: bool) -> None:
        """Derive KG2PPM and porosity from the current layer geometry."""
        if not real:
            density = self.bd[layer]
            self.kg2ppm[layer] = 10.0 / (density * self.dlayr[layer])
            porosity = 1.0 - density / 2.65
            self.poros[layer] = self.sat[layer] if porosity < self.dul[layer] else porosity
            return
        f = single
        density = f(self.bd[layer])
        self.kg2ppm[layer] = f(10.0 / f(density * f(self.dlayr[layer])))
        porosity = f(1.0 - f(density / f(2.65)))
        self.poros[layer] = f(self.sat[layer]) if porosity < f(self.dul[layer]) else porosity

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
    *,
    pmalb: float | None = None,
    pmwd: float | None = None,
    rowspc: float | None = None,
    century_note: bool = False,
    iswpho: str = "N",
    defaults_length: int = 0,
) -> tuple[SoilProp, list[float]]:
    """Return the soil of the simulation and its initial water content by layer.

    ``mesol`` is the soil layer distribution option, ``iswwat`` the water balance switch and
    ``iswnit`` the nitrogen balance switch. ``initial`` holds the initial conditions of the
    experiment, if it has them, and ``analysis`` its soil analysis: with the nitrogen balance,
    its values replace those of the soil file. ``pmalb`` and ``pmwd`` are the albedo and the
    width (cm) of a plastic mulch, from the field of the experiment, and ``rowspc`` the row
    spacing of the planting (cm). ``century_note`` asks for the warning of ``SOILDYN`` on the
    texture data that the CENTURY organic matter model needs (``MESOM = P``, in a run that is
    not of a seasonal, sequence or forecast analysis, or in the first run of one). ``iswpho``
    is the phosphorus switch, with which ``SoilLayerClass`` reports how it classifies the
    layers for the phosphorus model.

    Inside a simulation the warnings and notes of the input module (``IPSOIL``, ``IPSLIN``,
    written before the run is dated) and of ``SOILDYN`` (the defaults it gives, the fitted
    parameters of the water retention curve, the plastic mulch, the properties of the soil)
    go to its messages, as DSSAT-CSM writes them to ``WARNING.OUT`` and ``INFO.OUT``.
    """
    control = current_control() or Control()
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
        if iswnit != "N":
            _undated_warning(
                "IPSOIL", ["Invalid value for SLNF in soil file.", "Value changed to 1.0."]
            )

    if iswwat != "N":
        err = 0
        for j in range(nlayri):
            if dul[j] - sat[j] > 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SDUL is greater than SSAT")
            if ll[j] - dul[j] > 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SLLL is greater than SDUL")
            if dul[j] < 0.0:
                raise ValueError(f"soil {soil.id}, layer {j + 1}: SDUL is missing")
            if abs(sat[j] - dul[j]) <= 0.0:
                sat[j] = single(single(dul[j]) + single(0.01))
            if abs(dul[j] - ll[j]) <= 0.0:
                ll[j] = single(single(dul[j]) - single(0.01))
            if shf[j] < 0.0:
                raise ValueError(
                    f"soil {soil.id}, layer {j + 1}: the root growth factor is missing"
                )
            if swcn[j] < 0.0:
                swcn[j] = -99.0
                err = err + 1
        if err > 0:
            _undated_warning(
                "IPSOIL",
                [
                    "Saturated hydraulic conductivity equal to zero for one or more soil layers.",
                    "Data will be treated as missing.",
                ],
            )

    depths = model_depths(profile, mesol)
    nlayr = len(depths)
    # Check for top layer too thick (could happen for MESOL = 3)
    if depths[0] > 5:
        _undated_warning(
            "IPSOIL",
            ["Soil layer 1 thicker than 5 cm.", "Soil water algorithms may become unstable."],
        )

    def matched(values: Sequence[float]) -> list[float]:
        # LMATCH stores each weighted sum in REAL before the input file rounds it.
        return lmatch(profile, values, depths, real=crop_real())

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
    phkcl = matched(column("slhb"))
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
    if initial is not None and iswnit == "Y":
        icwd = _number(initial.icwd)
        if icwd >= 0.0:
            _undated_warning(
                "IPSLIN",
                [
                    f"Your initial water table depth is{f_fmt(icwd, 5, 0)} cm",
                    "Please check if this is correct",
                ],
            )

    # Input module: IPSLAN, the soil analysis of the experiment. With the nitrogen balance, its
    # values replace those of the profile in the layers it covers; a column whose first value
    # is missing is not used.
    saea = [MISSING] * nlayr  # Alternative electron acceptors, only from the soil analysis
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
            ("saphb", phkcl, 0.0),  # pH in buffer
        ):
            given = analysed(name)
            if given[0] > lowest:
                matched_values = lmatch(sabl, given, depths)
                for layer in range(nlayr):
                    if matched_values[layer] > lowest:
                        values[layer] = matched_values[layer]
        # The alternative electron acceptors have no counterpart in the soil profile. When the
        # first layer of the analysis lacks them, IPSLAN leaves its array on the layers of the
        # analysis, and the temporary file takes its values layer by layer.
        given = analysed("saea")
        if given[0] > -1.0e-6:
            saea = lmatch(sabl, given, depths)
        else:
            saea = (given + [MISSING] * nlayr)[:nlayr]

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
            if iswnit == "Y":
                # With the N balance the input module gives the bulk density and the pH their
                # defaults itself: SOILDYN does not list them among the defaults it gives.
                if bd[layer] <= 0.0:
                    bd[layer] = 1.2
                if ph[layer] <= 0.0:
                    ph[layer] = 7.0

    # ------------------------------------------------------------------------------------------
    # The temporary file: every value is written with a fixed number of decimals (OPTEMPY2K)
    # and read back by SOILDYN.
    def field(code: str, value: float, width: int, decimals: int) -> float:
        if "*" in f_fmt(value, width, decimals):
            # A missing bulk density (-99.00 in five columns), or a total P of 1000 ppm
            raise ValueError(
                f"soil {soil.id}: {code} = {value:g} does not fit in its field of the file that "
                f"the input module writes for the soil module (F{width}.{decimals}): DSSAT-CSM "
                "stops when it reads the asterisks"
            )
        return as_written(value, decimals)

    def written(code: str, values: Sequence[float], width: int, decimals: int) -> list[float]:
        return [field(code, value, width, decimals) for value in values]

    s = SoilProp()
    s.nlayr = nlayr
    s.salb = field("SALB", salb, 5, 2)
    s.u = field("SLU1", u, 5, 1)
    s.swcon = field("SLDR", swcon, 5, 2)
    s.cn = field("SLRO", cn2, 5, 0)
    s.dmod = field("SLNF", slnf, 5, 2)
    s.slpf = field("SLPF", slpf, 5, 2)
    s.ds = one_based(written("SLB", depths, 5, 0))
    s.input_depths = list(depths)
    s.ll = one_based(written("SLLL", ll, 5, 3))
    s.dul = one_based(written("SDUL", dul, 5, 3))
    s.sat = one_based(written("SSAT", sat, 5, 3))
    s.wr = one_based(written("SRGF", shf, 5, 3))
    s.swcn = one_based([field("SSKS", value, 5, _swcn_decimals(value)) for value in swcn])
    s.bd = one_based(written("SBDM", bd, 5, 2))
    s.oc = one_based([field("SLOC", v, 5, 3 if 0.0 < v < 9.99 else 1) for v in oc])
    s.clay = one_based(written("SLCL", clay, 5, 1))
    s.silt = one_based(written("SLSI", silt, 5, 1))
    s.stones = one_based(written("SLCF", stones, 5, 1))
    s.totn = one_based([field("SLNI", v, 6, 2 if v > 10.0 else 3 if v > 0.0 else 1) for v in totn])
    s.ph = one_based(written("SLHW", ph, 6, 2))
    s.phkcl = one_based(written("SLHB", phkcl, 6, 2))
    s.cec = one_based(written("SCEC", cec, 6, 2))
    s.adcoef = one_based(written("SADC", adcoef, 6, 2))
    # Written with one decimal when positive (OPTEMPY2K); SOILDYN gives 26.5 to the others.
    s.saea = one_based([as_written(v, 1) if v > 0 else 26.5 for v in saea], 26.5)
    sw = one_based(written("SH2O", swinit, 5, 3))
    # What SOILDYN reads of the second tier of the soil data, which only its messages use
    # (the phosphorus and potassium models will need them): the values of the soil file (or
    # of the soil analysis) on the model's layers, with the decimals of the temporary file.
    saea_file = one_based([as_written(v, 1) if v > 0 else -99.0 for v in saea], -99.0)
    caco = one_based(written("CACO3", matched(column("caco3")), 5, 1), -99.0)
    tier2 = {
        name: matched(column(code))
        for name, code in (
            ("extp", "slpx"),
            ("totp", "slpt"),
            ("orgp", "slpo"),
            ("totbas", "slbs"),
            ("exk", "slke"),
            ("exna", "slna"),
            ("exca", "slca"),
        )
    }
    # The columns that the model does not use have their fields too.
    for code, width in (("slal", 5), ("slfe", 5), ("slmn", 5), ("slpa", 5), ("slpb", 5),
                        ("slmg", 6), ("slsu", 6), ("slec", 6)):  # fmt: skip
        values = column(code)
        if max(values) > 999.0 or min(values) < -99.0:
            written(code.upper(), matched(values), width, 1)
    sasc = [-99.0] * (NL + 1)
    smpx = soil.smpx if soil.smpx else "-99"
    if iswnit == "Y" and analysis is not None and analysis.layers:
        # IPSLAN: the extractable P, the exchangeable K and the stable organic C of the soil
        # analysis replace those of the soil file.
        sabl = [_number(layer.sabl) for layer in analysis.layers]
        for name, code in (("extp", "sapx"), ("exk", "sake"), ("sasc", "sasc")):
            given = [_number(getattr(layer, code)) for layer in analysis.layers]
            if given[0] > -1.0e-6:
                values = lmatch(sabl, given, depths)
                if name == "sasc":
                    sasc = one_based(
                        [field("SASC", v, 6, 3) if v > 0 else -99.0 for v in values], -99.0
                    )
                    continue
                if name == "extp":
                    # The method of the analysis replaces that of the soil file, also a missing one
                    smpx = analysis.smpx or "  -99"
                target = tier2[name]
                for layer in range(nlayr):
                    if values[layer] > -1.0e-6:
                        target[layer] = values[layer]
            elif name == "sasc":
                # The soil file has no stable organic C. As with the electron acceptors, a
                # first layer without it leaves the array of IPSLAN on the layers of the
                # analysis, and the temporary file takes its values layer by layer.
                values = (given + [MISSING] * nlayr)[:nlayr]
                sasc = one_based(
                    [field("SASC", v, 6, 3) if v > 0 else -99.0 for v in values], -99.0
                )
    for name, width, decimals in (("extp", 6, 2), ("totp", 5, 1), ("orgp", 5, 1),
                                  ("totbas", 5, 1), ("exk", 6, 2), ("exna", 6, 1),
                                  ("exca", 6, 1)):  # fmt: skip
        tier2[name] = one_based(written(name.upper(), tier2[name], width, decimals), -99.0)

    # ------------------------------------------------------------------------------------------
    # SOILDYN, RUNINIT
    # Initial soil water below the lower limit or above saturation (also in IPWBAL).
    msg: list[str] = []
    for layer in range(1, nlayr + 1):
        if sw[layer] < s.ll[layer]:
            if not msg:
                msg = [
                    "Initial soil water content < LL.",
                    "",
                    "         FileX              SW @  Revised",
                    "Layer  Init SW       LL   AirDry  Init SW",
                ]
            if layer == 1:
                # The top layer can be as dry as air-dry soil: SWAD = 0.30 * LL(L), a REAL
                # product that is not always the nearest REAL to the decimal product.
                swad = r32(r32(0.30) * r32(s.ll[layer]))
                if sw[layer] < swad:
                    swnew = swad
                    msg.append(
                        i_fmt(layer, 5)
                        + "".join(f_fmt(v, 9, 3) for v in (sw[layer], s.ll[layer], swad, swnew))
                    )
                    sw[layer] = swnew
            else:
                swnew = s.ll[layer]
                msg.append(
                    i_fmt(layer, 5)
                    + f_fmt(sw[layer], 9, 3)
                    + f_fmt(s.ll[layer], 9, 3)
                    + " " * 9
                    + f_fmt(swnew, 9, 3)
                )
                sw[layer] = swnew
    if msg:
        warning(ERRKEY, msg)
    # IPWBAL reads the same values with the same lower limits and no limit at saturation:
    # the water balance takes them when it reads the initial conditions again (`Watbal`).
    s.sw_read = list(sw)
    msg = []
    for layer in range(1, nlayr + 1):
        if sw[layer] > s.sat[layer]:
            if not msg:
                msg = [
                    "Initial soil water content > SAT.",
                    "",
                    "         FileX           Revised",
                    "Layer  Init SW      SAT  Init SW",
                ]
            swnew = s.sat[layer]
            msg.append(
                i_fmt(layer, 5) + "".join(f_fmt(v, 9, 3) for v in (sw[layer], s.sat[layer], swnew))
            )
            sw[layer] = swnew
    if msg:
        warning(ERRKEY, msg)

    # Check validity of input values
    multi = control.multi
    if s.salb < 1.0e-4:
        s.salb = 0.15
        if multi < 2:
            warning(ERRKEY, [f"Soil albedo has been set to {f_fmt(s.salb, 5, 1)}."])
    if s.slpf < 1.0e-4:
        s.slpf = 1.0
    elif s.slpf < 0.9999:
        warning(
            ERRKEY,
            [
                f"Soil photosynthesis factor (SLPF) is{f_fmt(s.slpf, 5, 2)}",
                f"This will reduce your potential biomass by{f_fmt(s.slpf, 5, 2)}",
            ],
        )
    # Initialize curve number (according to J.T. Ritchie) 1-JUL-97 BDB
    if s.cn <= 25.0 or (s.cn > 98.0 and iswwat == "Y"):
        temp = s.cn
        if s.cn <= 0.0:
            s.cn = 80.0
        s.cn = min(s.cn, 98.0)
        s.cn = max(s.cn, 25.0)
        if multi < 2:
            text = f"{f_fmt(temp, 5, 1)} to {f_fmt(s.cn, 5, 1)}."
            warning(ERRKEY, ["Surface runoff curve number has been changed from " + text])
    if s.u < 1.0e-4:
        s.u = 6.0
        if multi < 2:
            warning(ERRKEY, [f"Stage 1 soil evaporation limit has been set to {f_fmt(s.u, 5, 1)}."])
    if s.swcon < 1.0e-4:
        s.swcon = 0.25
        if multi < 2:
            warning(
                ERRKEY,
                [
                    "A default soil water conductivity constant will be used:",
                    f"SWCON = {f_fmt(s.swcon, 5, 2)} (fraction/day).",
                ],
            )

    phflag = False
    # The variables given a default value. LENGTH is a variable of SOILDYN that only some of
    # the checks set: the check of the pH uses the value that the last of them left (zero at
    # the start of a DSSAT-CSM session), and starts the list afresh when it is below 2.
    defaults = " "
    length = defaults_length

    def add_default(name: str, recompute: bool = True) -> None:
        nonlocal defaults, length
        if recompute:
            length = len(defaults.rstrip())
        if length < 2:
            defaults = "  " + name if name != "SAEA" else "   " + name
        elif name not in defaults:
            defaults = defaults.rstrip() + ", " + name
        defaults = defaults[:78]

    for layer in range(1, nlayr + 1):
        if layer == 1:
            s.dlayr[1] = s.ds[1]
        else:
            s.dlayr[layer] = s.ds[layer] - s.ds[layer - 1]
        if s.wr[layer] < 0.0:
            raise ValueError(f"soil {soil.id}, layer {layer}: the root growth factor is missing")
        if s.bd[layer] < 0.001:
            # Set bulk density to an average value, if not given.
            s.bd[layer] = 1.2
            add_default("BD")
        if s.ph[layer] <= 1.0 or s.ph[layer] > 10.0:
            s.ph[layer] = 7.0
            add_default("pH", recompute=False)
            phflag = True
        if s.cec[layer] <= 0.0:
            s.cec[layer] = 15.5
            add_default("CEC")
        if s.stones[layer] > 100.0 or s.stones[layer] < 0.0:
            s.stones[layer] = 0.0
            add_default("STONES")
        if s.adcoef[layer] <= 0.0:
            s.adcoef[layer] = 0.0
            add_default("ADCOEF")
        if saea_file[layer] < 0.0:
            add_default("SAEA")

    s.defaults_length = length
    # Messages for non-sequenced runs or any first run
    if control.rnmode not in "QFNY" or (control.run == 1 and control.repno == 1):
        if len(defaults.rstrip()) > 1:
            info(
                ERRKEY,
                [
                    "The soil file has missing or invalid data.",
                    "Default values have been used for these variables:",
                    defaults,
                    "These defaults may or may not be important to your results.",
                ],
            )
        if phflag:
            warning(
                ERRKEY,
                [
                    "The pH of one or more soil layers at initialization",
                    "was outside the range pH=1-10, which is unlikely.",
                    "It was set by DSSAT to pH=7.",
                ],
            )

    # Texture also sets the active-pool turnover rate and respiration in CENTURY.
    real = crop_real()
    f = single if real else float
    notexture = False
    for layer in range(1, nlayr + 1):
        if f(f(f(s.clay[layer]) + f(s.silt[layer])) + f(s.sand[layer])) > f(100.001):
            s.clay[layer] = -99.0
            s.silt[layer] = -99.0
        if f(s.clay[layer]) <= f(-0.001) or f(s.clay[layer]) > f(100.001):
            s.clay[layer] = 30.0
            if f(s.clay[layer] + f(s.silt[layer])) > 100.0:
                s.clay[layer] = f(100.0 - f(s.silt[layer]))
            notexture = True
        if f(s.silt[layer]) <= f(-0.001) or f(s.silt[layer]) > f(100.001):
            s.silt[layer] = 30.0
            if f(f(s.clay[layer]) + s.silt[layer]) > 100.0:
                s.silt[layer] = f(100.0 - f(s.clay[layer]))
            notexture = True
        s.sand[layer] = f(f(100.0 - f(s.clay[layer])) - f(s.silt[layer]))
        s.sand[layer] = max(s.sand[layer], 0.0)
        # Calcium carbonate, from g/kg to %: the Fortran assigns the whole array in the loop
        # on the layers, so the last layer decides it for all of them.
        if caco[layer] < 1.0e-4:
            caco3 = [-99.0] * (NL + 1)
        else:
            caco3 = [single(single(value) / 10.0) for value in caco]
        s.texture[layer], s.coarse[layer] = textureclass(
            s.clay[layer], s.sand[layer], s.silt[layer]
        )

    # Organic carbon that is zero or missing is estimated from the texture.
    no_oc = False
    msg = []
    for layer in range(1, nlayr + 1):
        if s.oc[layer] < 1.0e-3 and iswwat == "Y":
            if not no_oc:
                # First layer with missing data: the general message and a header
                msg = [
                    "Organic C data in one or more soil layers are zero or missing.",
                    "A minimum value of OC in this layer  will be estimated using soil texture.",
                    "      Depth  Clay  Silt    OC",
                    "Layer  (cm)   (%)   (%)   (%)",
                ]
                for i in range(1, layer):
                    msg.append(
                        i_fmt(i, 5)
                        + i_fmt(nint(s.ds[i]), 6)
                        + f_fmt(single(s.clay[i]), 6, 1)
                        + f_fmt(single(s.silt[i]), 6, 1)
                        + f_fmt(single(s.oc[i]), 6, 2)
                    )
            s.oc[layer] = (0.15 * (s.clay[layer] + s.silt[layer]) + 0.69) / 10.0
            texture = single(single(s.clay[layer]) + single(s.silt[layer]))
            stable_c = single(single(0.15) * texture)
            s.estimated_oc_real[layer] = single(single(stable_c + single(0.69)) / 10.0)
            if crop_real():
                # The estimate is REAL in SOILDYN: 1.5090001 for 96% of clay and silt, not
                # the REAL nearest to 1.509. The stable organic carbon starts from it.
                s.oc[layer] = s.estimated_oc_real[layer]
            msg.append(
                i_fmt(layer, 5)
                + i_fmt(nint(s.ds[layer]), 6)
                + f_fmt(single(s.clay[layer]), 6, 1)
                + f_fmt(single(s.silt[layer]), 6, 1)
                + f_fmt(single(s.oc[layer]), 6, 2)
                + " (estimated)"
            )
            no_oc = True
        elif no_oc:
            msg.append(
                i_fmt(layer, 5)
                + i_fmt(nint(s.ds[layer]), 6)
                + f_fmt(single(s.clay[layer]), 6, 2)
                + f_fmt(single(s.silt[layer]), 6, 2)
                + f_fmt(single(s.oc[layer]), 6, 3)
            )
    if no_oc:
        warning(ERRKEY, msg)

    # The type of each soil layer, for the phosphorus model
    s.soillayertype = soillayerclass(
        iswpho,
        control.multi,
        s.ds,
        nlayr,
        description_field(soil),
        family_field(soil) or "-99",
        caco3,
        s.ph,
        s.cec,
        s.clay,
    )

    # The warning for the CENTURY model, after SoilLayerClass
    if century_note and notexture:
        warning(
            ERRKEY,
            [
                "The CENTURY-based soil-organic-matter module needs",
                "soil texture data, but the specified soil profile ",
                "does not have those for some layers. The model will",
                "run with the default 30% clay, 30% silt, 40% sand. ",
                "This may give incorrect results.",
            ],
        )

    # Initial ammonium and nitrate, read from the initial conditions of the temporary file to
    # work out the organic N of the layers whose total N is known.
    nh4, no3 = initial_nitrogen(initial, depths, iswwat, iswnit)
    for layer in range(1, nlayr + 1):
        s._update_layer(layer, real=real)
        if f(s.totn[layer]) > f(1.0e-5):
            no3[layer] = max(f(no3[layer]), f(0.01))  # ppm
            nh4[layer] = max(f(nh4[layer]), f(0.01))
            # Total N is a percentage. Subtract each inorganic pool in input order.
            available = f(f(f(s.totn[layer]) * 1.0e4) - no3[layer])
            s.totorgn[layer] = f(f(available - nh4[layer]) / s.kg2ppm[layer])
            s.totorgn[layer] = max(0.0, s.totorgn[layer])
        else:
            s.totorgn[layer] = -99.0
        s.wcr[layer] = residual_water(s.texture[layer], s.ll[layer])

    # Van Genuchten parameters of the water retention curve, for the capillary fringe above a
    # water table. The soil file may give them (its third tier of layer data); they reach
    # SOILDYN through the temporary file, with two decimals. If any of the three is missing in
    # any layer, all are fitted to the water limits of the layers (RETC_VG).
    alphavg, mvg, nvg, wcres = (
        one_based(written(code.upper(), matched(column(code)), 6, 2))
        for code in ("alfvg", "mvg", "nvg", "wcres")
    )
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

    # The parameters of the water retention curve, to INFO.OUT
    msg = [
        "Soil RETC parameters:",
        " LYR DS  SWCN   WCR    Hb Lambd  Alpha     m     n Texture",
    ]
    for layer in range(1, nlayr + 1):
        hb, lambda_ = brooks_corey(s.texture[layer], s.sat[layer], s.ll[layer], s.dul[layer])
        msg.append(
            i_fmt(layer, 3)
            + i_fmt(nint(s.ds[layer]), 4)
            + f_fmt(r32(s.swcn[layer]), 6, 2)
            + f_fmt(r32(s.wcr[layer]), 6, 3)
            + f_fmt(r32(hb), 6, 1)
            + f_fmt(r32(lambda_), 6, 3)
            + " "
            + "".join(f_fmt(r32(v), 6, 3) for v in (s.alphavg[layer], s.mvg[layer], s.nvg[layer]))
            + " "
            + s.texture[layer]
        )
    info("RETC", msg)

    s.msalb = s.salb
    s.cmsalb = s.salb
    setpm(s, pmalb, pmwd, rowspc)

    if iswwat != "N":
        _print_soilprop(soil, s, mesol, smpx, caco3, sasc, tier2)
    s.sasc = list(sasc)
    # SOILPROP: the second tier of the soil data, which the phosphorus model reads
    s.caco3 = list(caco3)
    for name in ("extp", "totp", "orgp", "totbas", "exk", "exna", "exca"):
        setattr(s, name, list(tier2[name]))
    s.smpx = fit(smpx, 5)
    return s, sw


def soillayerclass(
    iswpho: str,
    multi: int,
    ds: Sequence[float],
    nlayr: int,
    sldesc: str,
    taxon: str,
    caco3: Sequence[float],
    ph: Sequence[float],
    cec: Sequence[float],
    clay: Sequence[float],
) -> list[str]:
    """Return the type of each soil layer for the phosphorus model (``SoilLayerClass``).

    A layer is calcareous with more than 0.15% of calcium carbonate, an andisol if the name or
    the family of the soil says it is volcanic, slightly weathered if its cation exchange
    capacity per unit of clay is above 16 cmol/kg, highly weathered if not, and unknown
    without the data. With the phosphorus model on (``iswpho`` not N) the missing data are
    reported, and with ``iswpho`` Y the classification goes to ``INFO.OUT``. Each type is a
    text of 17 characters, as in the Fortran.
    """
    errkey = "SOILLay"  # ERRKEY = 'SOILLayerClass' in a CHARACTER*7
    ph, cec, clay = ([single(value) for value in values] for values in (ph, cec, clay))
    soillayertype = [" " * 17] * (NL + 1)
    # The name and the family of the soil, in capitals, each in its CHARACTER*50
    both = fit(sldesc, 50).upper() + fit(taxon, 50).upper()
    volcanic = any(word in both for word in ("ANDOSOL", "ANDISOL", "VOLCAN", "ANDEPT"))
    for layer in range(1, nlayr + 1):
        # First check for calcareous soil
        if caco3[layer] > single(0.15):
            soillayertype[layer] = "CALCAREOUS       "
            continue
        if caco3[layer] < 0.0 and ph[layer] > 7 and iswpho != "N" and multi < 2:
            # The second line is written over the first's continuation: two lines.
            warning(
                errkey,
                [
                    f"CaCO3 value missing for soil layer. {i_fmt(layer, 2)}",
                    f"pH ={f_fmt(ph[layer], 8, 1)} Possible calcareous soil type.",
                ],
            )
        # Next check for andisol
        if volcanic:
            soillayertype[layer] = "ANDISOL          "
            continue
        # Last classify by slightly or highly weathered (or unknown)
        if cec[layer] > 0.0 and clay[layer] > 0.0:
            if single(cec[layer] / single(clay[layer] / 100.0)) > 16.0:
                soillayertype[layer] = "SLIGHTLYWEATHERED"
            else:
                soillayertype[layer] = "HIGHLYWEATHERED  "
            continue
        soillayertype[layer] = "UNKNOWN          "
        if iswpho != "N" and multi < 2:
            info(
                errkey,
                [
                    f"Insufficient data available to classify soil layer {i_fmt(layer, 2)}",
                    "Default characteristics will be used.",
                    f"  CaCO3 ={f_fmt(caco3[layer], 8, 2)}%",
                    f"  CEC   ={f_fmt(cec[layer], 8, 2)} cmol/kg",
                    f"  pH    ={f_fmt(ph[layer], 8, 1)}",
                    f"  Clay  ={f_fmt(clay[layer], 8, 1)}%",
                    "This may affect results of soil phosphorus model.",
                ],
            )
    if iswpho == "Y":
        msg = [
            "Soil layer classifications (used for soil P model)",
            "Layer Depth Soil_Layer_Type   Backup_Data",
        ]
        for layer in range(1, nlayr + 1):
            head = f"{i_fmt(layer, 3)}{i_fmt(nint(ds[layer]), 7)}  {soillayertype[layer]}"
            if soillayertype[layer] == "CALCAREOUS       ":
                msg.append(f"{head} CaCO3:{f_fmt(caco3[layer], 6, 2)}%")
            elif soillayertype[layer] == "ANDISOL          ":
                desc = fit(sldesc, 50).upper().rstrip()
                family = fit(taxon, 50).upper().rstrip()
                len1 = min(39, len(desc))
                len2 = min(47 - len1, len(family))
                msg.append(f"{head} {desc[:len1]},{family[:len2]}")
            else:
                msg.append(
                    f"{head} CaCO3:{f_fmt(caco3[layer], 6, 2)}%; CEC:{f_fmt(cec[layer], 6, 1)}"
                    f" cmol/kg; CLAY:{f_fmt(clay[layer], 6, 1)}%"
                )
        info(errkey, [line[:78] for line in msg])
    return soillayertype


def setpm(s: SoilProp, pmalb: float | None, pmwd: float | None, rowspc: float | None) -> None:
    """The cover of a plastic mulch (``SETPM``), with its note to ``INFO.OUT``.

    ``pmalb`` and ``pmwd`` are the albedo and the width (cm) of the plastic mulch of the field
    and ``rowspc`` the row spacing (cm), as the temporary file of the input module passes them.
    A plastic mulch changes the albedo of the soil (``salb``, ``msalb``, ``cmsalb``) and covers
    a fraction of the surface (``pmfraction``), which the runoff (`cropsimpy.soil.rnoff`) and
    the soil evaporation (`cropsimpy.spam.soilev`, `cropsimpy.spam.esr_soilevap`) see.
    """
    pmalb_ = -99.0 if pmalb is None else single(as_written(pmalb, 2))
    if pmalb_ == 0.0:
        pmalb_ = -99.0
    pmwd_ = -99.0 if pmwd is None else single(as_written(pmwd, 1))
    rowspc_cm = -99.0 if rowspc is None else as_written(rowspc, 0)
    pmcover = False
    if pmalb_ > 0:
        if pmwd_ > 0 and pmwd_ >= rowspc_cm:
            pmwd_ = rowspc_cm
            pmcover = True
            msg = [
                f"Plastic mulch width (cm) = {f_fmt(pmwd_, 6, 1)}",
                f"Row spacing (cm)         = {f_fmt(rowspc_cm, 6, 1)}",
                "Simulating flat surface entirely covered by by plastic mulch.",
            ]
        elif pmwd_ > 0.0:
            pmcover = True
            msg = [
                f"Plastic mulch width (cm) = {f_fmt(pmwd_, 6, 1)}",
                f"Row spacing (cm)         = {f_fmt(rowspc_cm, 6, 1)}",
                "Simulating flat surface partially covered by plastic mulch.",
            ]
        else:
            msg = ["Missing mulch cover width.", "Simulating flat surface with no plastic mulch."]
    elif pmwd_ > 0:
        msg = [
            "Missing albedo for plastic mulch. ",
            "Simulating flat surface with no plastic mulch.",
        ]
    else:
        msg = ["Simulating flat surface with no plastic mulch."]
    info("SETPM", msg)

    # Default: no plastic mulch cover
    pmfraction = 0.0
    if pmcover:
        if pmwd_ >= rowspc_cm:
            s.salb = pmalb_
        pmfraction = single(pmwd_ / rowspc_cm)
        bare = single(single(s.salb) * single(1.0 - pmfraction))
        msalb = single(single(pmalb_ * pmfraction) + bare)
        s.msalb = msalb
        s.cmsalb = msalb
    s.pmfraction = pmfraction


def _print_soilprop(
    soil: Soil,
    s: SoilProp,
    mesol: str,
    smpx: str,
    caco3: Sequence[float],
    sasc: Sequence[float],
    tier2: dict[str, list[float]],
) -> None:
    """The properties of the soil, to ``INFO.OUT`` (``PRINT_SOILPROP``)."""
    nlayr = s.nlayr
    # The general data of the profile. The albedo is the last of the three that the routine
    # takes from the soil: that of the soil, the mulch and the canopy.
    msg = [
        f"Soil ID: {soil.id.strip()}",
        # SoilLayerClass has turned the name and the family of the soil to capitals.
        description_field(soil).rstrip().upper(),
        (family_field(soil) or "-99").rstrip().upper(),
        "  SALB SWCON    CN  DMOD  SLPF SMPX",
        f_fmt(s.cmsalb, 6, 2)
        + f_fmt(s.swcon, 6, 2)
        + f_fmt(s.cn, 6, 1)
        + f_fmt(s.dmod, 6, 2)
        + f_fmt(s.slpf, 6, 2)
        + " "
        + smpx.rstrip(),
        f"Soil layer distribution method: {mesol}",
        "     DS DLAYR    LL   DUL   SAT  Root    BD    OC  CLAY  SILT  SAND",
        "LYR  cm    cm  frac  frac  frac  Grow g/cm3     %     %     %     %    pH",
    ]
    for layer in range(1, nlayr + 1):
        msg.append(
            i_fmt(layer, 3)
            + i_fmt(nint(s.ds[layer]), 4)
            + i_fmt(nint(s.dlayr[layer]), 6)
            + "".join(
                f_fmt(r32(v), 6, 3) for v in (s.ll[layer], s.dul[layer], s.sat[layer], s.wr[layer])
            )
            # The values are REAL: an organic carbon read as 1.655 is written 1.65.
            + f_fmt(r32(s.bd[layer]), 6, 2)
            + f_fmt(r32(s.oc[layer]), 6, 2)
            + "".join(f_fmt(r32(v), 6, 1) for v in (s.clay[layer], s.silt[layer], s.sand[layer]))
            + f_fmt(single(s.ph[layer]), 6, 1)
        )
    info(ERRKEY, [line[:78] for line in msg])

    # The columns of data that are known in at least one layer: up to 8 of them
    columns = (
        ("  KSAT", "  cm/h", s.swcn, 6, 1),
        ("  SLCF", "     %", s.stones, 6, 1),
        ("  TOTN", "     %", s.totn, 6, 2),
        ("  OrgN", " kg/ha", s.totorgn, 6, -1),  # an integer
        (" CACO3", "     %", caco3, 6, 1),
        ("  SASC", "     %", sasc, 6, 2),
        ("  EXTP", " mg/kg", tier2["extp"], 6, 1),
        ("  TOTP", " mg/kg", tier2["totp"], 6, 1),
        ("  ORGP", " mg/kg", tier2["orgp"], 6, 0),
        ("  EXCA", " cmo/k", tier2["exca"], 6, 2),
        ("   EXK", " cmo/k", tier2["exk"], 6, 2),
        ("  EXNA", " cmo/k", tier2["exna"], 6, 2),
        ("  TBAS", " cmo/k", tier2["totbas"], 6, 1),
    )
    msg = ["Additional soil properties", "               Convert", "   Cation Adsrp  ppm /"]
    msg.append("  L  Exch  Coef  kg/ha")
    for layer in range(1, nlayr + 1):
        msg.append(
            i_fmt(layer, 3)
            # REAL values: an exchange capacity read as 25.45 is written 25.5
            + f_fmt(single(s.cec[layer]), 6, 1)
            + f_fmt(single(s.adcoef[layer]), 6, 1)
            + f_fmt(s.kg2ppm[layer], 7, 2)
        )
    count = 0
    for header, units, values, width, decimals in columns:
        if not any(values[layer] >= 0.0 for layer in range(1, nlayr + 1)):
            continue
        count = count + 1
        if count > 8:
            break
        msg[2] = msg[2].rstrip() + header
        msg[3] = msg[3].rstrip() + units
        for layer in range(1, nlayr + 1):
            if decimals < 0:
                text = i_fmt(nint(values[layer]), width)
            else:
                text = f_fmt(single(values[layer]), width, decimals)
            msg[3 + layer] = msg[3 + layer].rstrip() + text
    info(ERRKEY, [line[:78] for line in msg])


def _undated_warning(errkey: str, lines: list[str]) -> None:
    """A warning of the input module, which writes it before the run is dated (YRDOY 0)."""
    control = current_control()
    if control is None:
        return
    yrdoy = control.yrdoy
    control.yrdoy = 0
    try:
        warning(errkey, lines)
    finally:
        control.yrdoy = yrdoy


def initial_nitrogen(
    initial: InitialConditions | None,
    depths: Sequence[float],
    iswwat: str,
    iswnit: str,
) -> tuple[list[float], list[float]]:
    """Return the initial ammonium and nitrate of the model's layers, mg N per kg of soil.

    ``depths`` holds the depths of the bases of the model's layers, those of the input module
    (`SoilProp.input_depths`), not rounded yet. The values are those that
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


@soil_kernel
def albedo_avg(
    ktrans: float, meinf: str, mulch: Mulch, soilprop: SoilProp, sw1: float, xhlai: float
) -> None:
    """Set the albedo of the surface from the wetness of the soil, the mulch and the canopy."""
    # Soil water effect: wet soil reflects less.
    ff = r32(r32(r32(sw1) - r32(0.03)) / r32(r32(soilprop.dul[1]) - r32(0.03)))
    ff = r32(max(0.0, r32(min(2.0, r32(ff)))))
    swalb = r32(r32(soilprop.salb) * r32(1.0 - r32(r32(0.45) * r32(ff))))

    if meinf in ("R", "S", "M"):
        mulchcover = mulch.mulchcover
        mulchalb = mulch.mulchalb
        msalb = r32(
            r32(r32(mulchcover) * r32(mulchalb)) + r32(r32(1.0 - r32(mulchcover)) * r32(swalb))
        )
    else:
        msalb = swalb

    cancov = r32(1.0 - precision.exp(r32(r32(-ktrans) * r32(xhlai))))
    cmsalb = r32(r32(r32(cancov) * r32(0.23)) + r32(r32(1.0 - r32(cancov)) * r32(msalb)))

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
        self.totaw = 0.0  # Available water capacity of the profile, mm
        # A layer settled after tillage: SoilDyn.OUT prints the day whatever its frequency
        self.print_today = False

    def carry_over(self, old: "Soildyn") -> None:
        """Take the cover of the soil that ``SOILDYN`` keeps from the run before.

        It takes that of the mulch of the day only with an infiltration method that accounts
        for the mulch (``INFIL`` = R, S or M). With another one the soil has, all through the
        run, the cover of the last day of the last run that had it: ``SoilDyn.OUT`` prints it,
        and it protects a tilled soil from the rain.
        """
        self.mulchcover, self.soilcov = old.mulchcover, old.soilcov

    def seasinit(self, ntil: int = 0, iswtil: str | None = None, carry: bool = False) -> None:
        """Start a season. ``ntil`` is the number of tillage operations of the experiment.

        ``iswtil`` is the tillage option of the run, and ``carry`` tells a run of a sequence
        after the first: SOILDYN takes the tillage option and the number of operations of
        the run, then skips the rest of its initialization.
        """
        if self.iswwat == "N":
            return
        if iswtil is not None:
            self.iswtil = iswtil
        self.ntil = ntil
        if carry:
            return
        s = self.soilprop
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
        real = crop_real()
        for layer in range(1, s.nlayr + 1):
            s._update_layer(layer, real=real)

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
        # The unchanged density can still be the double-precision input value.
        as_input = single if crop_real() else float
        if self.first:
            # The initial organic matter is not known until the end of the initialization.
            self.somlit_init = list(somlit)
            for layer in range(1, s.nlayr + 1):
                self.som_pct[layer] = _som_pct(
                    as_input(somlit[layer]), f(s.bd[layer]), f(s.dlayr[layer])
                )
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
                        as_input(somlit[layer]), as_input(self.bd_som[layer]), self.dlayr_som[layer]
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
                        as_input(somlit[layer]), as_input(self.bd_som[layer]), self.dlayr_som[layer]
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
                s.sat, sat_base, s.swcn, sc_base, s.nlayr, tillvals, s.dlayr, real=crop_real(),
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
        real = crop_real()
        f = single if real else float

        def layer_carbon(layer: int) -> float:
            # OXLAYER uses this concentration before today's changes in density and depth.
            if not real:
                return somlitc[layer] * 1.0e-5 / (s.bd[layer] * s.dlayr[layer]) * 100.0
            mass = f(f(s.bd[layer]) * f(s.dlayr[layer]))
            return f(f(f(f(somlitc[layer]) * f(1.0e-5)) / mass) * 100.0)

        for layer in range(1, s.nlayr + 1):
            s.oc[layer] = layer_carbon(layer)

        # Fraction of the soil that is covered: by the mulch.
        self.soilcov = soilcov = self.mulchcover

        if tillvals is not None and ((self.iswtil in ("Y", "R") and self.ntil > 0) or self.tilled):
            tildate = tillvals.tildate
            til_irr = tillvals.til_irr
            self.crain = f(f(self.crain + f(rain)) + f(til_irr))

            def tilled_thickness(layer: int) -> float:
                # SOILDYN preserves layer mass when tillage or rainfall changes BD.
                mass = f(f(self.dlayr_som[layer]) * f(self.bd_som[layer]))
                return f(mass / f(s.bd[layer]))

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

                # Mixing of the sand, the clay and the silt. The season after this one starts
                # with the texture that the tillage leaves: SOILDYN does not set it again.
                mixpct = tillvals.tilmix
                tdep = tillvals.tildep

                sand_premix = [0.0] * (NL + 1)
                clay_premix = [0.0] * (NL + 1)
                silt_premix = [0.0] * (NL + 1)
                for layer in range(1, nlayr + 1):
                    # Depths of the soil components, cm
                    thickness = f(s.dlayr[layer])
                    sand_premix[layer] = f(f(f(s.sand[layer]) * thickness) / 100.0)
                    clay_premix[layer] = f(f(f(s.clay[layer]) * thickness) / 100.0)
                    silt_premix[layer] = f(f(f(s.silt[layer]) * thickness) / 100.0)

                sand_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, sand_premix, s.mixing)
                clay_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, clay_premix, s.mixing)
                silt_mix = soilmixing(s.dlayr, mixpct, nlayr, tdep, silt_premix, s.mixing)

                # Thickness of the layers that goes with the bulk density of the tilled soil
                for layer in range(1, nlayr + 1):
                    if abs(f(f(s.bd[layer]) - f(self.bd_som[layer]))) >= f(0.01):
                        s.dlayr[layer] = tilled_thickness(layer)
                    else:
                        s.dlayr[layer] = self.dlayr_som[layer]

                    # Depths to %
                    total = f(f(sand_mix[layer] + clay_mix[layer]) + silt_mix[layer])
                    s.sand[layer] = f(f(sand_mix[layer] * 100.0) / total)
                    s.clay[layer] = f(f(clay_mix[layer] * 100.0) / total)
                    s.silt[layer] = f(f(silt_mix[layer] * 100.0) / total)

                    # Organic C, %
                    s.oc[layer] = layer_carbon(layer)

            # The kinetic energy of the rain settles the soil: bulk density and hydraulic
            # conductivity go back towards their values before tillage.
            if (rain > 0.0 or til_irr > 0.0) and self.tilled:
                cumdep = 0.0
                self.tilled = False  # Set back to true in the loop on the layers

                # Only the soil cover of each day reduces the energy of that day's rain.
                water = f(self.crain - self.lcrain)
                if abs(water) <= f(1.0e-3):
                    # Rain or irrigation on the day of tillage
                    water = f(f(rain) + f(til_irr))
                energy = f(f(f(0.00217) * water) * f(1.0 - f(soilcov)))
                self.sumke = f(self.sumke + energy)
                self.lcrain = self.crain

                # Runoff curve number: the roughness of the surface decreases.
                a_s = f(f(0.205) * s.oc[1])
                srate = 30.0
                rstl = f(srate * f(1.0 - a_s))
                rstl = max(0.0, rstl)
                self.kechge[0] = precision.exp(f(-rstl * self.sumke))

                def settled(initial: float, tilled: float, fraction: float) -> float:
                    initial = f(initial)
                    return f(initial + f(f(f(tilled) - initial) * fraction))

                s.cn = settled(self.cn_init, self.cn_tilled, self.kechge[0])

                for layer in range(1, nlayr + 1):
                    mcumdep = f(cumdep + f(f(s.dlayr[layer]) / 2.0))
                    cumdep = f(cumdep + f(s.dlayr[layer]))

                    a_s = f(f(0.205) * s.oc[layer])
                    rstl = f(srate * f(1.0 - a_s))
                    rstl = max(0.0, rstl)
                    sumkel = f(self.sumke * precision.exp(f(f(-0.05) * mcumdep)))
                    self.kechge[layer] = kechge = precision.exp(f(-rstl * sumkel))

                    s.bd[layer] = settled(self.bd_som[layer], self.bd_tilled[layer], kechge)
                    s.swcn[layer] = settled(self.swcn_init[layer], self.sc_tilled[layer], kechge)
                    s.sat[layer] = settled(self.sat_init[layer], self.sat_tilled[layer], kechge)

                    # While the bulk density of a layer is not back to its value before
                    # tillage, the soil is still tilled.
                    if abs(f(f(s.bd[layer]) - f(self.bd_som[layer]))) >= f(0.01):
                        self.tilled = True
                        s.dlayr[layer] = tilled_thickness(layer)
                    else:
                        s.bd[layer] = self.bd_som[layer]
                        s.dlayr[layer] = self.dlayr_som[layer]
                        s.sat[layer] = self.sat_init[layer]
                        s.swcn[layer] = self.swcn_init[layer]
                        # SoilDyn.OUT prints today whatever its frequency.
                        self.print_today = True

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

        self.totaw = 0.0
        for layer in range(1, s.nlayr + 1):
            s._update_layer(layer, real=real)
            if layer == 1:
                s.ds[1] = f(s.dlayr[1])
            else:
                s.ds[layer] = f(s.ds[layer - 1] + f(s.dlayr[layer]))
            # SOILDYN accumulates each layer's available capacity in mm.
            available = f(f(s.dul[layer]) - f(s.ll[layer]))
            water_cm = f(available * f(s.dlayr[layer]))
            self.totaw = f(self.totaw + f(water_cm * 10.0))
            if s.dul[layer] - s.sat[layer] > 0.0:
                s.sat[layer] = f(s.dul[layer] + f(0.01))
                text = i_fmt(layer, 1)
                warning(
                    ERRKEY,
                    [
                        "DUL greater than SAT due to Soil Organic Matter",
                        f"Setting: SAT(Layer = {text}) = DUL(Layer = {text}) + 0.01",
                    ],
                )
            if s.ll[layer] - s.dul[layer] > 0.0:
                s.ll[layer] = f(s.dul[layer] - f(0.01))
                text = i_fmt(layer, 1)
                warning(
                    ERRKEY,
                    [
                        "LL greater than DUL due to Soil Organic Matter",
                        f"Setting: LL(Layer = {text}) = DUL(Layer = {text}) + 0.01",
                    ],
                )

    def daily_output(self, yrdoy: int, das: int, frop: int) -> dict[str, float] | None:
        """Return today's line of ``SoilDyn.OUT``, or None on a day DSSAT does not print.

        DSSAT-CSM prints every ``frop`` days and on the days a layer settles after tillage
        (``OPSOILDYN``): the rain since the last tillage, the cover of the soil, the kinetic
        energy of the rain, the curve number, the available water capacity, and for the top
        four layers what is left of the effect of tillage, the thickness, the bulk density
        (with and without tillage), the conductivity, the water limits and the available
        water. A layer that the soil does not have keeps the -99 of the start of the run.
        """
        if not (das % frop == 0 or self.print_today):
            return None
        s = self.soilprop
        record: dict[str, float] = {
            "YEAR": yr_doy(yrdoy)[0],
            "DOY": yr_doy(yrdoy)[1],
            "DAS": das,
            "CRAIN": self.crain,
            "SOLCOV": self.soilcov,
            "SUMKE": self.sumke,
            "ROCN": s.cn,
            "TOTAW": self.totaw,
        }
        for layer in range(1, 5):
            record[f"KECHG{layer}"] = r32(self.kechge[layer])
        for code, values in (
            ("DLAYR", s.dlayr),
            ("BD", s.bd),
            ("BDS", self.bd_som),
            ("SWCN", s.swcn),
            ("SAT", s.sat),
            ("DUL", s.dul),
            ("LL", s.ll),
        ):
            for layer in range(1, 5):
                record[f"{code}{layer}"] = r32(values[layer]) if layer <= s.nlayr else -99.0
        for layer in range(1, 5):
            record[f"DML{layer}"] = r32(record[f"DUL{layer}"] - record[f"LL{layer}"])
        self.print_today = False
        return record
