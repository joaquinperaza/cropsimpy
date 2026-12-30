"""The initial inorganic phosphorus of the soil (DSSAT-CSM ``SoilPi_init``).

The soil P model has three pools of inorganic P in each layer: labile (in equilibrium with
the soil solution, which the plants take up), active and stable. Their initial sizes come,
in this order of preference, from:

1. Hedley fractionation data (simulation option ``PHOSP = H``), from a file named after the
   experiment with the extension ending in ``H`` (`HedleyFractions`, ``IPHedley_inorg``): the
   labile P is the resin and the bicarbonate P, the active P half of the hydroxide P, the
   stable P the rest of the inorganic fractions and half of the residual P.
2. The extractable P of the soil analysis or of the soil profile, converted to labile P by an
   equation that depends on the type of the layer (calcareous, slightly or highly weathered,
   andisol or unknown, see `cropsimpy.soil.soildyn.soillayerclass`) and on the method of
   extraction (``SMPX``: ``SA001`` Olsen, ``SA002`` Bray No. 1...). DSSAT-CSM stops when a
   layer has no measured P, or when no equation covers its type and method.

The active P is in equilibrium with the labile P, at the rates of transformation between the
pools, which depend on the P availability index of the layer (Sharpley et al., 1984, 1989);
the stable P is four times the active P (Jones et al., 1984). The routine reports each layer
to ``INFO.OUT``.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/Inorganic_P/SoilPi_init.for`` and
``Soil/Inorganic_P/IPHedley_inorg.for`` (``IPHedley_inorg``).
"""

from dataclasses import dataclass, field
from typing import Any

from cropsimpy.core.fortran import NL, f_fmt, i_fmt, single
from cropsimpy.core.messages import info, warning
from cropsimpy.core.precision import add as real_sum
from cropsimpy.core.precision import exp, log10, power
from cropsimpy.core.precision import rounded as r32
from cropsimpy.io.serialization import JsonMixin
from cropsimpy.soil.layers import lmatch

ERRKEY = "SPINIT"


@dataclass
class HedleyLayer(JsonMixin):
    """The Hedley fractions of the phosphorus of a soil layer, mg/kg (-99: not measured)."""

    depth: float  # Depth of the base of the layer, cm
    pires: float | None = None  # PIRES: resin inorganic P
    pibic: float | None = None  # PIBIC: bicarbonate inorganic P
    pinao: float | None = None  # PINAO: hydroxide (NaOH) inorganic P
    pinas: float | None = None  # PINAS: hydroxide inorganic P after sonication
    pihcl: float | None = None  # PIHCL: acid (HCl) inorganic P
    pihch: float | None = None  # PIHCH: hot acid inorganic P
    presi: float | None = None  # PRESI: residual P
    ptotl: float | None = None  # PTOTL: total P
    pfumi: float | None = None  # PFUMI: microbial P (chloroform fumigation)
    pobic: float | None = None  # POBIC: bicarbonate organic P
    ponao: float | None = None  # PONAO: hydroxide (NaOH) organic P
    ponas: float | None = None  # PONAS: hydroxide organic P after sonication
    pohch: float | None = None  # POHCH: hot acid organic P


@dataclass
class HedleyFractions(JsonMixin):
    """The Hedley fractionation of the soil P of an experiment (the ``*HEDLEY`` section).

    DSSAT-CSM reads it, with the simulation option ``PHOSP = H``, from a file named after the
    experiment with the last letter of the extension changed to ``H`` (``GHWA0401.MZH``):
    `cropsimpy.io.hedley.read_hedley` reads it. The inorganic fractions initialize the
    inorganic P (``IPHedley_inorg``), the organic ones the organic P of the CENTURY model
    (``IPHedley_C``).
    """

    layers: list[HedleyLayer] = field(default_factory=list)
    unreadable: list[str] = field(
        default_factory=list
    )  # Codes of columns with a value DSSAT cannot read


def iphedley_inorg(
    hedley: HedleyFractions | None, ds: list[float], nlayr: int, filex: str
) -> tuple[list[float], list[float], list[float]] | None:
    """Return the labile, active and stable P of the layers from Hedley data, ppm.

    Returns ``None`` (``UseHedley`` false), with DSSAT-CSM's warning, when there is no data or
    a fraction that the estimate needs is missing in a layer.
    """
    pilabile = [0.0] * (NL + 1)
    piactive = [0.0] * (NL + 1)
    pistable = [0.0] * (NL + 1)
    ok = hedley is not None and bool(hedley.layers)
    # A value of a column that this routine reads, which DSSAT cannot read: no Hedley data
    inorganic = ("pires", "pibic", "pinao", "pinas", "pihcl", "pihch", "presi", "ptotl")
    if ok and any(code in inorganic for code in hedley.unreadable):
        ok = False
    if ok:
        assert hedley is not None
        depths = [layer.depth for layer in hedley.layers]

        def matched(name: str) -> list[float]:
            values = [getattr(layer, name) for layer in hedley.layers]
            given = [-99.0 if value is None else value for value in values]
            return [0.0, *lmatch(depths, given, ds[1 : nlayr + 1])]

        pi_resin = matched("pires")
        pi_bicarb = matched("pibic")
        pi_naoh = matched("pinao")
        pi_naohsonic = matched("pinas")
        pi_hcl = matched("pihcl")
        pi_hclhot = matched("pihch")
        p_residual = matched("presi")
        for layer in range(1, nlayr + 1):
            if pi_resin[layer] > -r32(1.0e-6) and pi_bicarb[layer] > -r32(1.0e-6):
                pilabile[layer] = r32(pi_resin[layer] + pi_bicarb[layer])
            else:
                ok = False
                break
            if pi_naoh[layer] > -r32(1.0e-6):
                piactive[layer] = r32(0.5 * pi_naoh[layer])
            else:
                ok = False
                break
            if (
                pi_naohsonic[layer] > -r32(1.0e-6)
                and pi_hcl[layer] > -r32(1.0e-6)
                and pi_hclhot[layer] > -r32(1.0e-6)
                and p_residual[layer] > -r32(1.0e-6)
            ):
                pistable[layer] = real_sum(
                    r32(0.5 * pi_naoh[layer]),
                    pi_naohsonic[layer],
                    pi_hcl[layer],
                    pi_hclhot[layer],
                    r32(0.5 * p_residual[layer]),
                )
            else:
                ok = False
                break
    if ok:
        return pilabile, piactive, pistable
    fileh = f"{filex[:11]}H"
    warning(
        "IPHEDL",
        [
            f"Error in Hedley fractionation data file, {fileh}.",
            "Use default P initialization methods.",
            "If P resin data are available, enter data in soil analysis ",
            "  section of experiment file, using P extraction method SA005.",
        ],
    )
    return None


@dataclass
class PiInit:
    """The initial inorganic P of the layers (ppm) and the rates of transformation (1/d)."""

    piactive: list[float]
    pilabile: list[float]
    pistable: list[float]
    k_act2lab: list[float]
    k_act2sta: list[float]
    k_lab2act: list[float]
    k_sta2act: list[float]


def _labile(soillayertype: str, method: str, layer: int, pmeasured: float, exk: float) -> float:
    """The labile P (ppm) from the measured P of a layer, by soil type and method, or -99.

    The equations are computed in single precision, operation by operation, as DSSAT-CSM
    computes them: the labile P that the routine reports to ``INFO.OUT`` with two decimals is
    then DSSAT's at a print tie (1.37 x 2.5 + 1.55 is 4.97 in single precision).
    """
    f = single
    pilabile = -99.0
    pmeasured = f(pmeasured)
    exk = f(exk)

    def line(slope: float, intercept: float) -> float:
        return f(f(f(slope) * pmeasured) + f(intercept))

    def line2(slope: float, kslope: float, intercept: float) -> float:
        return f(f(f(f(slope) * pmeasured) + f(f(kslope) * exk)) + f(intercept))

    def through_zero(pmin: float, slope: float, intercept: float) -> float:
        # Force the function to zero as the measured P approaches zero.
        if pmeasured < pmin:
            return f(f(f(f(f(slope) * pmin) + f(intercept)) * pmeasured) / pmin)
        return line(slope, intercept)

    if soillayertype == "CALCAREOUS       ":
        if method == "SA001":  # Olsen
            pilabile = through_zero(2.0, 0.85, 0.18)
        elif method == "SA002":  # Bray No. 1
            pilabile = through_zero(2.0, 1.81, 1.88)
        elif method == "SA009":  # Water
            pilabile = through_zero(0.1, 5.92, 0.09)
    elif soillayertype == "SLIGHTLYWEATHERED":
        if method == "SA001":  # Olsen
            pilabile = through_zero(2.0, 0.76, 0.53)
            if exk > 1.0e-6:
                pilabile = min(pilabile, line2(0.62, 10.09, 2.62))
        elif method == "SA002":  # Bray No. 1
            pilabile = through_zero(2.0, 1.37, 1.55)
            if exk > 1.0e-6:
                pilabile = min(pilabile, line2(1.09, 10.59, 2.71))
        elif method == "SA004":  # Mehlich I (double acid, 1:5)
            pilabile = through_zero(10.0, 0.13, 11.4)
            if exk > 1.0e-6:
                pilabile = min(pilabile, line2(2.16, 9.58, 2.42))
        elif method == "SA006":  # Truog
            pilabile = through_zero(2.0, 0.34, 1.35)
            if exk > 1.0e-6:
                pilabile = min(pilabile, line2(0.30, 5.85, 1.48))
        elif method == "SA014":  # Morgan's solution
            pilabile = through_zero(0.1, 187.3, 11.87)
    elif soillayertype == "HIGHLYWEATHERED  ":
        if method == "SA001":  # Olsen
            pilabile = max(0.0, line(1.50, -1.39))
        elif method == "SA002":  # Bray No. 1
            pmin = 1.0
            if pmeasured > f(6.29):
                pilabile = max(0.0, line(1.34, -0.30))  # IFDC (2008)
            elif pmeasured > pmin:
                pilabile = line(0.41, 5.55)  # Sharpley et al. (1989)
            else:
                # Through the origin
                pilabile = f(f(f(f(f(0.41) * pmin) + f(5.55)) * pmeasured) / pmin)
        elif method == "SA004":  # Mehlich I (double acid, 1:5)
            pmin = 10.0
            if pmeasured < pmin:
                pilabile = f(f(line(0.24, 2.9) * pmeasured) / pmin)
            else:
                pilabile = line(0.24, 2.9)
        elif method == "SA006":  # Truog
            pilabile = line(1.07, -1.49)
        elif method == "SA007":  # Mehlich I (double acid, 1:10)
            pilabile = through_zero(2.0, 0.64, 5.72)
        elif method == "SA008":  # Colwell
            pilabile = through_zero(2.0, 0.43, 4.21)
    elif soillayertype == "ANDISOL          ":
        if method == "SA001":  # Olsen
            pilabile = max(f(0.01), line(1.41, -2.56))
        elif method == "SA002":  # Bray No. 1
            pilabile = max(f(0.01), line(1.88, -2.11))
        elif method == "SA004":  # Mehlich I (double acid, 1:5)
            pilabile = through_zero(4.0, 4.52, 6.67)
        elif method == "SA006":  # Truog
            pilabile = max(0.0, line(0.27, -0.73))
    else:
        # Unknown soil type: a relationship for the top soil and another for the subsoil
        if layer < 3:
            if method == "SA001":  # Olsen
                pilabile = through_zero(5.0, 0.74, 1.39)
            elif method == "SA002":  # Bray No. 1
                pilabile = through_zero(5.0, 1.35, 1.02)
            elif method == "SA006":  # Truog
                pilabile = through_zero(4.0, 0.28, 0.62)
        else:
            if method == "SA001":  # Olsen
                pilabile = through_zero(0.5, 0.78, 1.11)
            elif method == "SA002":  # Bray No. 1
                pilabile = through_zero(0.5, 1.66, 0.73)
            elif method == "SA006":  # Truog
                pilabile = through_zero(2.0, 0.16, 0.38)
    return pilabile


def soilpi_init(
    iswpho: str, soilprop: Any, hedley: HedleyFractions | None = None, filex: str = ""
) -> PiInit:
    """Return the initial inorganic P of the soil and its rates of transformation.

    ``soilprop`` is the soil (`cropsimpy.soil.soildyn.SoilProp`), with its extractable P, the
    method of its extraction and the type of each layer; ``hedley`` the Hedley fractionation
    of the experiment, used with ``iswpho`` H, and ``filex`` the name of the experiment file,
    which the warning on missing Hedley data names. Raises ``ValueError`` where DSSAT-CSM
    stops: a layer without measured P, or without an equation for its type and method.
    """
    nlayr = soilprop.nlayr
    # The copies of SOILPROP that SoilPi_init makes are REAL arrays; ``soilprop`` holds the
    # decimal numbers of the temporary file.
    caco3 = [r32(value) for value in soilprop.caco3]
    clay = [r32(value) for value in soilprop.clay]
    exk = [r32(value) for value in soilprop.exk]
    ph = [r32(value) for value in soilprop.ph]
    totbas = [r32(value) for value in soilprop.totbas]
    soillayertype = soilprop.soillayertype

    piactive = [0.0] * (NL + 1)
    pistable = [0.0] * (NL + 1)
    pilabile = [-99.0] * (NL + 1)
    k_act2lab = [0.0] * (NL + 1)
    k_act2sta = [0.0] * (NL + 1)
    k_lab2act = [0.0] * (NL + 1)
    k_sta2act = [0.0] * (NL + 1)
    result = PiInit(piactive, pilabile, pistable, k_act2lab, k_act2sta, k_lab2act, k_sta2act)
    if iswpho == "N":
        return result

    usehedley = False
    if iswpho == "H":
        hedley_values = iphedley_inorg(hedley, soilprop.ds, nlayr, filex)
        if hedley_values is not None:
            usehedley = True
            for layer in range(1, nlayr + 1):
                pilabile[layer] = hedley_values[0][layer]
                piactive[layer] = hedley_values[1][layer]
                pistable[layer] = hedley_values[2][layer]
    if not usehedley:
        pmeasured = [r32(value) for value in soilprop.extp]  # Extractable P
        pmethod = soilprop.smpx  # Method of extraction

    p_availindex = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        msg: list[str] = []
        if not usehedley:
            method = pmethod
            pilabile[layer] = -99.0
            msg = [
                f"Soil layer: {i_fmt(layer, 2)}",
                f"Soil type: {soillayertype[layer].strip()}",
                f"P extraction method: {pmethod}",
            ]
            hedley_like = False
            if pmeasured[layer] < -r32(1.0e-5):
                # No measured P: the model must stop
                msg[2] = "Cannot run phosphorus model without some soil P measurement."
                warning(ERRKEY, msg)
                raise ValueError(
                    f"soil layer {layer} has no measured phosphorus: DSSAT-CSM cannot run its "
                    "phosphorus model and stops"
                )
            elif pmethod in ("SA005", "SA010"):
                # Labile P measured directly, with resin extraction or a Pi strip
                pilabile[layer] = pmeasured[layer]
                msg.append(f"Measured P ={f_fmt(pmeasured[layer], 8, 2)} ppm")
                msg.append(f"Labile P   ={f_fmt(pilabile[layer], 8, 2)} ppm")
                hedley_like = True
            if not hedley_like:
                # Check that the method suits the pH
                alkaline = ph[layer] >= 7.5 or soillayertype[layer] == "CALCAREOUS       "
                reported = f"  Reported pH = {f_fmt(ph[layer], 7, 2)}"
                if alkaline and method != "SA001":
                    msg.append("Olsen P extraction method is recommended for calcareous soils")
                    msg.extend(["  or for pH values above 7.5.", reported])
                    msg.append("Please double check your data.")
                    warning(ERRKEY, list(msg))
                elif not alkaline and ph[layer] <= 4.5 and method == "SA001":
                    msg.append("Olsen P extraction method is not valid for pH values below 4.5.")
                    msg.extend([reported, "Please double check your data."])
                    warning(ERRKEY, list(msg))
                pilabile[layer] = _labile(
                    soillayertype[layer], method, layer, pmeasured[layer], exk[layer]
                )
                if soillayertype[layer] == "SLIGHTLYWEATHERED" and exk[layer] >= r32(1.0e-6):
                    msg.append(f"Exch K     ={f_fmt(exk[layer], 8, 2)} ppm")
                # Check for uninitialized data
                if pilabile[layer] > -r32(1.0e-6):
                    msg.append(f"Measured P ={f_fmt(pmeasured[layer], 8, 2)} ppm")
                    msg.append(f"Labile P   ={f_fmt(pilabile[layer], 8, 2)} ppm")
                else:
                    msg.append("Initialization of soil P not possible with data provided.")
                    msg.append("Program will stop.")
                    warning(ERRKEY, msg)
                    raise ValueError(
                        f"the labile phosphorus of soil layer {layer} cannot be estimated from "
                        f"its type ({soillayertype[layer].strip()}) and the method of "
                        f"extraction {method!r}: DSSAT-CSM stops"
                    )
        else:
            msg = ["Hedley fractionation data used for inorganic P estimation."]

        # The P availability index (Sharpley et al., 1984, Table 4), by default for an
        # unknown soil type
        if pilabile[layer] < r32(0.2):
            p_availindex[layer] = r32(0.9)
        elif pilabile[layer] < 1.5:
            # Singh, 1985; Montage & Zapata, 2002 (IAEA), IFDC (2008)
            p_availindex[layer] = min(r32(0.75 + power(r32(0.00023), pilabile[layer])), r32(0.9))
        else:
            p_availindex[layer] = 0.75  # Should never get here!
        kind = soillayertype[layer]
        if kind == "CALCAREOUS       ":
            if caco3[layer] > -r32(1.0e-6):
                p_availindex[layer] = r32(r32(-r32(0.0058) * caco3[layer]) + r32(0.60))
        elif kind == "SLIGHTLYWEATHERED":
            if totbas[layer] > -r32(1.0e-6) and ph[layer] > 0.0 and pilabile[layer] > r32(1.0e-3):
                p_availindex[layer] = min(
                    r32(0.90),
                    real_sum(
                        r32(r32(0.0043) * totbas[layer]),
                        r32(r32(0.0034) * pilabile[layer]),
                        r32(r32(0.11) * ph[layer]),
                        -r32(0.7),
                    ),
                )
        elif kind == "HIGHLYWEATHERED  " and clay[layer] > r32(1.0e-6):  # Protection from LOG(0)
            p_availindex[layer] = r32(r32(-r32(0.30) * log10(clay[layer])) + r32(0.68))
        p_availindex[layer] = min(p_availindex[layer], r32(0.99))
        p_availindex[layer] = max(p_availindex[layer], r32(0.1))

        # Rate coefficients
        index = p_availindex[layer]
        k_lab2act[layer] = r32(power(r32((r32(1.0 - index)) / index), 0.5) * r32(0.03))
        k_act2lab[layer] = r32(r32(k_lab2act[layer] / 3.0) * index)
        k_act2sta[layer] = exp(r32(r32(-r32(1.77) * index) - r32(7.05)))
        k_sta2act[layer] = r32(0.0001)  # (independent of layer)

        # Active and stable P
        if not usehedley:
            # Estimated from the labile P and the availability index (Jones et al., 1984,
            # eq. 2), then as in equilibrium with the labile P
            pfunc = r32((r32(1.0 - index)) / index)
            piactive[layer] = r32(pilabile[layer] * pfunc)
            piactive[layer] = r32(r32(pilabile[layer] * k_lab2act[layer]) / k_act2lab[layer])
            # The stable pool is four times as large as the active pool (Jones et al., 1984).
            pistable[layer] = r32(4.0 * piactive[layer])

        msg.append(f"Active P   ={f_fmt(piactive[layer], 8, 2)} ppm")
        msg.append(f"Stable P   ={f_fmt(pistable[layer], 8, 2)} ppm")
        msg.append(f"P Avail Index   ={f_fmt(index, 8, 2)}")
        msg.append(f"Rate PLab->PAct ={f_fmt(k_lab2act[layer], 8, 5)}/d")
        msg.append(f"Rate PAct->PLab ={f_fmt(k_act2lab[layer], 8, 5)}/d")
        msg.append(f"Rate PAct->PSta ={f_fmt(k_act2sta[layer], 8, 5)}/d")
        msg.append(f"Rate PSta->PAct ={f_fmt(k_sta2act[layer], 8, 5)}/d")
        info(ERRKEY, msg)
    return result
