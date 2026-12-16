"""The outputs of the CENTURY model: ``SOMLITC.OUT``, ``SOMLITN.OUT``, ``SOMLIT1.OUT``, the organic
N balance (``SoilNoBal.OUT``) and its part of ``SoilNBalSum.OUT``.

- ``SOMLITC.OUT`` and ``SOMLITN.OUT`` (``OPSOMLIT_C``): the carbon and the N of every pool, on
  the surface, in the profile and in the top five layers (the fifth one holding the rest of the
  profile), and in the top 20 and 40 cm, every ``FROPT`` days. DSSAT writes them with a verbosity
  (``VBOSE``) other than ``0`` and ``N``: the carbon file with the carbon outputs (``CAOUT``), the
  N file with the N outputs (``NIOUT``) and the nitrogen balance.
- ``SOMLITP.OUT`` and ``SoilPoBal.OUT`` report organic phosphorus and its balance when enabled.
- ``SOMLIT1.OUT`` (``SOMLITPRINT_C``): the pools of every layer at the start of the season and
  on every day, as text, with a verbosity of ``A`` or ``D``.
- ``SoilNoBal.OUT`` (``SoilNoBal_C``): the organic N balance of the soil and the surface, with a
  daily table (verbosity ``A`` or ``D``) and a seasonal report, and the organic terms of the
  seasonal N balance of ``SoilNBalSum.OUT``.

Fortran source: ``Soil/CENTURY_OrganicMatter/OPSOMLIT_C.for``, ``SOMLITPRINT_C.for`` and
``SoilNoBal_C.for``, and ``Soil/SoilUtilities/SoilNBalSum.for``.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from cropsimpy.core.dates import incyd, yr_doy
from cropsimpy.core.fortran import NL, a_fmt, f_fmt, i_fmt, nint, single, tab
from cropsimpy.core.precision import crop_real
from cropsimpy.soil.formats import report_text
from cropsimpy.soil.nbalance import SoilNBalSum

if TYPE_CHECKING:
    from cropsimpy.soil.century.century import Century
    from cropsimpy.soil.mulch import Mulch
    from cropsimpy.soil.pbalance import SoilPBalSum
    from cropsimpy.soil.soilni import SoilNi

SRFC = 0
SOIL = 1

# The columns of SOMLITC.OUT and SOMLITN.OUT
_LAYERS5 = ("1", "2", "3", "4", "5+")
SOMLITC_CODES = (
    ["SCS20D", "SC%20D", "SCS40D", "SC%40D", "SLC20D", "SL%20D", "SLC40D", "SL%40D"]
    + ["SOCD", "SC0D", "SCTD"]
    + [f"SC{k}D" for k in _LAYERS5]
    + ["S1C0D", "S1CTD"]
    + [f"S1C{k}D" for k in _LAYERS5]
    + ["S2CTD"]
    + [f"S2C{k}D" for k in _LAYERS5]
    + ["S3CTD"]
    + [f"S3C{k}D" for k in _LAYERS5]
    + ["LC0D", "LCTD"]
    + [f"LC{k}D" for k in _LAYERS5]
    + ["MEC0D", "MECTD"]
    + [f"MEC{k}D" for k in _LAYERS5]
    + ["STC0D", "STCTD"]
    + [f"STC{k}D" for k in _LAYERS5]
    + ["RESC", "CO20C", "CO2SC"]
)
SOMLITN_CODES = (
    ["SNS20D", "SN%20D", "SNS40D", "SN%40D"]
    + ["SOND", "SN0D", "SNTD"]
    + [f"SN{k}D" for k in _LAYERS5]
    + ["S1N0D", "S1NTD"]
    + [f"S1N{k}D" for k in _LAYERS5]
    + ["S2NTD"]
    + [f"S2N{k}D" for k in _LAYERS5]
    + ["S3NTD"]
    + [f"S3N{k}D" for k in _LAYERS5]
    + ["LN0D", "LNTD"]
    + [f"LN{k}D" for k in _LAYERS5]
    + ["MEN0D", "MENTD"]
    + [f"MEN{k}D" for k in _LAYERS5]
    + ["STN0D", "STNTD"]
    + [f"STN{k}D" for k in _LAYERS5]
    + ["RESNC"]
)


def _by5(values: Sequence[float], nlayr: int) -> list[float]:
    """The values of layers 1 to 4, and the sum of the rest in the fifth (``CASE(6:)``).

    The sum is in single precision, as DSSAT adds up its ``REAL`` values.
    """
    out = [0.0] * 6
    for layer in range(1, nlayr + 1):
        if layer <= 5:
            out[layer] = values[layer]
        else:
            out[5] = single(out[5] + values[layer])
    return out


def _ssum(*terms: float) -> float:
    """A sum of ``REAL`` values, from left to right in single precision."""
    total = terms[0]
    for term in terms[1:]:
        total = single(total + term)
    return total


def _top_layers(c: "Century") -> dict[str, float]:
    """The organic C and N of the top 20 cm and of 20 to 40 cm (``OPSOMLIT_C``).

    The top 20 cm count the microbial pool of the surface, and the litter of the top layer only
    in the litter totals. In single precision, operation by operation.
    """
    f = single
    s = c.soilprop
    nlayr = s.nlayr
    bd, ds, dlayr = s.bd, s.ds, s.dlayr
    som1c, som2c, som3c, litc = c.som1c, c.som2c, c.som3c, c.litc
    som1e, som2e, som3e = c.som1e, c.som2e, c.som3e

    def soil_mass(layer: int, frac: float = 1.0) -> float:
        # FRAC * DLAYR(L) * BD(L) * 1.E5, or DLAYR(L) * BD(L) * 1.E5
        mass = f(f(dlayr[layer]) * f(bd[layer]))
        if frac != 1.0:
            mass = f(f(frac * f(dlayr[layer])) * f(bd[layer]))
        return f(mass * 1.0e5)

    soc_20cm = _ssum(som1c[0], som1c[1], som2c[1], som3c[1])
    slc_20cm = f(soc_20cm + litc[1])
    son_20cm = _ssum(som1e[0], som1e[1], som2e[1], som3e[1])
    sop_20cm = _ssum(c.som1e_p[0], c.som1e_p[1], c.som23e_p[1])
    sop_40cm = 0.0
    soil_20cm = soil_mass(1)

    soc_40cm = 0.0
    slc_40cm = 0.0
    son_40cm = 0.0
    soil_40cm = 0.0

    for layer in range(2, nlayr + 1):
        somc = _ssum(som1c[layer], som2c[layer], som3c[layer])
        slc = f(somc + litc[layer])
        some = _ssum(som1e[layer], som2e[layer], som3e[layer])
        if ds[layer] <= 20.0:
            # Entire layer is in top 20 cm
            soc_20cm = _ssum(soc_20cm, som1c[layer], som2c[layer], som3c[layer])
            slc_20cm = _ssum(slc_20cm, som1c[layer], som2c[layer], som3c[layer], litc[layer])
            son_20cm = _ssum(son_20cm, som1e[layer], som2e[layer], som3e[layer])
            sop_20cm = _ssum(sop_20cm, c.som1e_p[layer], c.som23e_p[layer])
            soil_20cm = f(soil_20cm + soil_mass(layer))
        elif ds[layer - 1] < 20.0:
            # A portion (FRAC) of layer is in top 20 cm
            frac = f(f(20.0 - ds[layer - 1]) / f(dlayr[layer]))
            soc_20cm = f(soc_20cm + f(frac * somc))
            slc_20cm = f(slc_20cm + f(frac * slc))
            son_20cm = f(son_20cm + f(frac * some))
            sop_20cm = f(sop_20cm + f(frac * c.ssome_p[layer]))
            soil_20cm = f(soil_20cm + soil_mass(layer, frac))
            if ds[layer] < 40.0:
                # The remaining portion (1 - FRAC) is between 20-40cm
                rest = f(1.0 - frac)
                soc_40cm = f(rest * somc)
                slc_40cm = f(rest * slc)
                son_40cm = f(rest * some)
                sop_40cm = f(rest * c.ssome_p[layer])
                soil_40cm = soil_mass(layer, rest)
            else:
                # Part of the remaining portion is between 20-40 cm
                frac = f(20.0 / f(dlayr[layer]))
                soc_40cm = f(frac * somc)
                slc_40cm = f(frac * slc)
                son_40cm = f(frac * some)
                sop_40cm = f(frac * c.ssome_p[layer])
                soil_40cm = soil_mass(layer, frac)
        elif ds[layer] <= 40.0:
            # The entire layer is between 20-40 cm
            soc_40cm = _ssum(soc_40cm, som1c[layer], som2c[layer], som3c[layer])
            slc_40cm = _ssum(slc_40cm, som1c[layer], som2c[layer], som3c[layer], litc[layer])
            son_40cm = _ssum(son_40cm, som1e[layer], som2e[layer], som3e[layer])
            sop_40cm = _ssum(sop_40cm, c.som1e_p[layer], c.som23e_p[layer])
            soil_40cm = f(soil_40cm + soil_mass(layer))
        elif ds[layer - 1] < 40.0:
            # A portion (FRAC) of layer is between 20-40 cm
            frac = f(f(40.0 - ds[layer - 1]) / f(dlayr[layer]))
            soc_40cm = f(soc_40cm + f(frac * somc))
            slc_40cm = f(slc_40cm + f(frac * slc))
            son_40cm = f(son_40cm + f(frac * some))
            sop_40cm = f(sop_40cm + f(frac * c.ssome_p[layer]))
            soil_40cm = f(soil_40cm + soil_mass(layer, frac))

    soc_20cm_p = f(f(soc_20cm / soil_20cm) * 100.0)
    slc_20cm_p = f(f(slc_20cm / soil_20cm) * 100.0)
    son_20cm_p = f(f(son_20cm / soil_20cm) * 100.0)
    if soil_40cm > 0.0:
        soc_40cm_p = f(f(soc_40cm / soil_40cm) * 100.0)
        slc_40cm_p = f(f(slc_40cm / soil_40cm) * 100.0)
        son_40cm_p = f(f(son_40cm / soil_40cm) * 100.0)
    else:
        soc_40cm_p = 0.0
        slc_40cm_p = 0.0
        son_40cm_p = 0.0
    return {
        "soc_20cm": soc_20cm,
        "soc_20cm_p": soc_20cm_p,
        "soc_40cm": soc_40cm,
        "soc_40cm_p": soc_40cm_p,
        "slc_20cm": slc_20cm,
        "slc_20cm_p": slc_20cm_p,
        "slc_40cm": slc_40cm,
        "slc_40cm_p": slc_40cm_p,
        "son_20cm": son_20cm,
        "son_20cm_p": son_20cm_p,
        "son_40cm": son_40cm,
        "son_40cm_p": son_40cm_p,
        "sop_20cm": sop_20cm,
        "sop_20cm_p": f(f(sop_20cm / soil_20cm) * 100.0),
        "sop_40cm": sop_40cm,
        "sop_40cm_p": f(f(sop_40cm / soil_40cm) * 100.0) if soil_40cm > 0.0 else 0.0,
    }


def somlitc_line(c: "Century", cumreswt: float, yrdoy: int, das: int) -> dict[str, float]:
    """Return a line of ``SOMLITC.OUT`` (``OPSOMLIT_C``): the carbon of the pools, kg/ha.

    ``cumreswt`` is the dry matter of the residues applied since the start of the season, and
    ``yrdoy`` and ``das`` the date of the line.
    """
    nlayr = c.soilprop.nlayr
    top = _top_layers(c)
    cumresc = single(0.40 * single(cumreswt))
    tctd = _ssum(c.somlitc[0], c.tsomc, c.tlitc)
    tc0d = c.somlitc[0]
    tcsd = single(c.tsomc + c.tlitc)
    tc = _by5(c.somlitc, nlayr)
    s1c = _by5(c.som1c, nlayr)
    s2c = _by5(c.som2c, nlayr)
    s3c = _by5(c.som3c, nlayr)
    lit = _by5(c.litc, nlayr)
    met = _by5(c.metabc, nlayr)
    stru = _by5(c.strucc, nlayr)
    values = [
        nint(top["soc_20cm"]),
        top["soc_20cm_p"],
        nint(top["soc_40cm"]),
        top["soc_40cm_p"],
        nint(top["slc_20cm"]),
        top["slc_20cm_p"],
        nint(top["slc_40cm"]),
        top["slc_40cm_p"],
        nint(tctd),
        nint(tc0d),
        nint(tcsd),
        *(nint(tc[k]) for k in range(1, 6)),
        nint(c.som1c[0]),
        nint(c.tsom1c),
        *(nint(s1c[k]) for k in range(1, 6)),
        nint(c.tsom2c),
        *(nint(s2c[k]) for k in range(1, 6)),
        nint(c.tsom3c),
        *(nint(s3c[k]) for k in range(1, 6)),
        nint(c.litc[0]),
        nint(c.tlitc),
        *(nint(lit[k]) for k in range(1, 6)),
        nint(c.metabc[0]),
        nint(c.tmetabc),
        *(nint(met[k]) for k in range(1, 6)),
        nint(c.strucc[0]),
        nint(c.tstrucc),
        *(nint(stru[k]) for k in range(1, 6)),
        nint(cumresc),
        nint(c.accco2[SRFC]),
        nint(c.accco2[SOIL]),
    ]
    year, doy = yr_doy(yrdoy)
    return {"YEAR": year, "DOY": doy, "DAS": das, **dict(zip(SOMLITC_CODES, values, strict=True))}


def somlitc_reals(c: "Century") -> list[float]:
    """Return the values that ``somlitc.csv`` writes as reals and ``SOMLITC.OUT`` rounds.

    They are the metabolic litter C of the top five layers, and the structural litter C of the
    profile and of the top five layers (``MET``, ``TSTRUCC`` and ``STR`` of ``OPSOMLIT_C``,
    which ``CsvOutSomC`` writes without ``NINT``).
    """
    nlayr = c.soilprop.nlayr
    met = _by5(c.metabc, nlayr)
    stru = _by5(c.strucc, nlayr)
    return [*(met[k] for k in range(1, 6)), c.tstrucc, *(stru[k] for k in range(1, 6))]


def somlitn_line(c: "Century", cumresn: float, yrdoy: int, das: int) -> dict[str, float]:
    """Return a line of ``SOMLITN.OUT`` (``OPSOMLIT_C``): the N of the pools, kg/ha.

    ``cumresn`` is the N of the residues applied since the start of the season.
    """
    nlayr = c.soilprop.nlayr
    top = _top_layers(c)
    tn = _by5(c.somlite, nlayr)
    s1n = _by5(c.som1e, nlayr)
    s2n = _by5(c.som2e, nlayr)
    s3n = _by5(c.som3e, nlayr)
    lin = _by5(c.lite, nlayr)
    men = _by5(c.metabe, nlayr)
    stn = _by5(c.struce, nlayr)
    tntd = _ssum(c.somlite[0], c.tsome, c.tlite)
    tn0d = c.somlite[0]
    tnsd = single(c.tsome + c.tlite)
    values = [
        nint(top["son_20cm"]),
        top["son_20cm_p"],
        nint(top["son_40cm"]),
        top["son_40cm_p"],
        nint(tntd),
        nint(tn0d),
        nint(tnsd),
        *(nint(tn[k]) for k in range(1, 6)),
        nint(c.som1e[0]),
        nint(c.tsom1e),
        *(nint(s1n[k]) for k in range(1, 6)),
        nint(c.tsom2e),
        *(nint(s2n[k]) for k in range(1, 6)),
        nint(c.tsom3e),
        *(nint(s3n[k]) for k in range(1, 6)),
        c.lite[0],
        c.tlite,
        *(lin[k] for k in range(1, 6)),
        c.metabe[0],
        c.tmetabe,
        *(men[k] for k in range(1, 6)),
        c.struce[0],
        c.tstruce,
        *(stn[k] for k in range(1, 6)),
        nint(cumresn),
    ]
    year, doy = yr_doy(yrdoy)
    return {"YEAR": year, "DOY": doy, "DAS": das, **dict(zip(SOMLITN_CODES, values, strict=True))}


# ----------------------------------------------------------------------------------------------
def somlitp_line(c: "Century", cumresp: float, yrdoy: int, das: int) -> dict[str, float]:
    """Organic P in SOM and litter (OPSOMLIT_C, kg/ha except for the two percentages)."""
    top = _top_layers(c)
    year, doy = yr_doy(yrdoy)
    row = {
        "YEAR": year,
        "DOY": doy,
        "DAS": das,
        "SPS20D": nint(top["sop_20cm"]),
        "SP%20D": top["sop_20cm_p"],
        "SPS40D": nint(top["sop_40cm"]),
        "SP%40D": top["sop_40cm_p"],
        "SOPD": _ssum(c.somlite_p[0], c.tsome_p, c.tlite_p),
    }
    for prefix, pool, total in (
        ("SP", c.somlite_p, single(c.tsome_p + c.tlite_p)),
        ("S1P", c.som1e_p, c.tsom1e_p),
        ("S23P", c.som23e_p, c.tsom23e_p),
        ("LP", c.lite_p, c.tlite_p),
        ("MEP", c.metabe_p, c.tmetabe_p),
        ("STP", c.struce_p, c.tstruce_p),
    ):
        if prefix != "S23P":
            row[prefix + "0D"] = pool[0]
        row[prefix + "TD"] = total
        for k, amount in zip(_LAYERS5, _by5(pool, c.soilprop.nlayr)[1:], strict=True):
            # The stable pool's last heading is S23P+D (eight-character field).
            key = "S23P+D" if prefix == "S23P" and k == "5+" else prefix + k + "D"
            row[key] = amount
    row["RESPC"] = cumresp
    return row


# SOMLIT1.OUT (SOMLITPRINT_C)

_STARS = "*" * 101
_HEADER_N = [
    "SSOMC", "SOM1C", "SOM2C", "SOM3C", "LITC", "STRUCC", "METABC",
    "SSOME(N)", "SOM1E(N)", "SOM2E(N)", "SOM3E(N)", "LITE(N)", "STRUCE(N)", "METABE(N)",
]  # fmt: skip


def _somlit_block(c: "Century") -> list[str]:
    """The pools of the surface and of every layer (formats 100, 200, 300 and 400)."""
    lines: list[str] = []
    if not c.n_elems:
        return lines  # Without N (N_ELEMS = 0) DSSAT writes no line of the layers.
    s = c.soilprop
    nlayr = s.nlayr
    header = _HEADER_N
    if c.n_elems > 1:
        header = header + ["SSOME(P)", "SOM1E(P)", "SOM23E(P)", "LITE(P)", "STRUCE(P)", "METABE(P)"]
    # FORMAT (A2, 4X, A5, 2X, 14(A9, 2X))
    lines.append(
        a_fmt("L", 2) + " " * 4 + "DLAYR" + "  " + "".join(a_fmt(h, 9) + "  " for h in header)
    )
    # FORMAT (I2, 20X, F11.2, 22X, 3F11.2, 11X, F11.2, 22X, 3F11.2)
    lines.append(
        i_fmt(0, 2)
        + " " * 20
        + f_fmt(c.som1c[SRFC], 11, 2)
        + " " * 22
        + f_fmt(c.litc[SRFC], 11, 2)
        + f_fmt(c.strucc[SRFC], 11, 2)
        + f_fmt(c.metabc[SRFC], 11, 2)
        + " " * 11
        + f_fmt(c.som1e[SRFC], 11, 2)
        + " " * 22
        + f_fmt(c.lite[SRFC], 11, 2)
        + f_fmt(c.struce[SRFC], 11, 2)
        + f_fmt(c.metabe[SRFC], 11, 2)
    )
    if c.n_elems > 1:
        lines[-1] += (
            " " * 11
            + f_fmt(c.som1e_p[0], 11, 2)
            + " " * 11
            + f_fmt(c.lite_p[0], 11, 2)
            + f_fmt(c.struce_p[0], 11, 2)
            + f_fmt(c.metabe_p[0], 11, 2)
        )
    for layer in range(1, nlayr + 1):
        values = [
            c.ssomc[layer], c.som1c[layer], c.som2c[layer], c.som3c[layer], c.litc[layer],
            c.strucc[layer], c.metabc[layer], c.ssome[layer], c.som1e[layer], c.som2e[layer],
            c.som3e[layer], c.lite[layer], c.struce[layer], c.metabe[layer],
        ]  # fmt: skip
        if c.n_elems > 1:
            values.extend(
                (
                    c.ssome_p[layer],
                    c.som1e_p[layer],
                    c.som23e_p[layer],
                    c.lite_p[layer],
                    c.struce_p[layer],
                    c.metabe_p[layer],
                )
            )
        # FORMAT (I2, F9.0, 14(F11.2))
        lines.append(
            i_fmt(layer, 2) + f_fmt(s.dlayr[layer], 9, 0) + "".join(f_fmt(v, 11, 2) for v in values)
        )
    totals = [
        c.tsomc, c.tsom1c, c.tsom2c, c.tsom3c, c.tlitc, c.tstrucc, c.tmetabc,
        c.tsome, c.tsom1e, c.tsom2e, c.tsom3e, c.tlite, c.tstruce, c.tmetabe,
    ]  # fmt: skip
    if c.n_elems > 1:
        totals.extend((c.tsome_p, c.tsom1e_p, c.tsom23e_p, c.tlite_p, c.tstruce_p, c.tmetabe_p))
    # FORMAT ('Soil', 7X, 14(F11.2))
    lines.append("Soil" + " " * 7 + "".join(f_fmt(v, 11, 2) for v in totals))
    return lines


def somlitprint_seasinit(c: "Century") -> str:
    """The text that ``SOMLITPRINT_C`` writes when the season starts.

    ``CENTURY`` calls it twice when a season starts (the first time in the first run of a
    session only). The first time in the session the routine writes the initialization of the
    pools; afterwards the litter as the residues of the season leave it. In a run of a
    sequence after the first it writes nothing.
    """
    control = c.control
    if not (control.run == 1 or control.rnmode not in ("Q", "F")):
        return ""
    memory = c.memory
    lines: list[str] = []
    if memory.firsttime:
        lines += [_STARS, "SOM initialization.", _STARS]
        lines += _somlit_block(c)
        memory.firsttime = False
    else:
        lines += [
            "",
            _STARS,
            (
                "Litter initialization (for a sequential run, harvest residues of the previous "
                "season are added here)."
            ),
            "If the litter has been incorporated, then SOM1 of layer 0 will also be incorporated. *",
            _STARS,
        ]
        lines += _somlit_block(c)
    return "\n".join(lines)


def somlitprint_output(c: "Century", yrdoy: int) -> str:
    """The text that ``SOMLITPRINT_C`` writes each day: the date and the pools."""
    year, doy = yr_doy(yrdoy)
    lines = ["", "YEAR DOY = " + i_fmt(year, 4) + " " + i_fmt(doy, 3, 3)]
    lines += _somlit_block(c)
    return "\n".join(lines)


# ----------------------------------------------------------------------------------------------
# SoilNoBal.OUT (SoilNoBal_C) and the organic part of SoilNBalSum.OUT


class SoilNoBalC:
    """The organic N balance of the CENTURY model: one method per phase (``SoilNoBal_C``).

    The mineralization and the immobilization of the season, its balance and the organic
    terms of ``SoilNBalSum.OUT`` are worked out in every run with the nitrogen balance;
    ``daily`` is true when the daily table of ``SoilNoBal.OUT`` is produced (``VBOSE`` is ``A``
    or ``D``).
    """

    def __init__(
        self, daily: bool = False, memory: Any = None, soilcbal_runs: bool = False
    ) -> None:
        self.daily_table = daily
        # Whether SOILCBAL runs before it in the SEASINIT phase: outside a sequence it sets
        # HARVRES to zero, so that the routine sees the residues of the crop of the run
        # before only in a sequence, or when SOILCBAL does not run (no carbon outputs).
        self.soilcbal_runs = soilcbal_runs
        # What the routine keeps for the session: the organic N of its last line (TORGN)
        self.memory = memory
        self.daily: list[dict[str, float]] = []
        self.tsom1ei = self.tsom2ei = self.tsom3ei = self.tsomei = 0.0
        self.hresnsurf = self.hresnsoil = self.harvresn = 0.0
        self.liteis = 0.0  # LITEI(SRFC,N): litter N of the surface, without the harvest residue
        self.som1eis = 0.0  # SOM1EI(SRFC,N)
        self.tlitei = 0.0
        self.torgni = 0.0
        self.cumresny = self.cumsenny = self.cumbal = self.sennyest = 0.0
        self.torgny = 0.0
        self.cumminer = self.cumimmob = 0.0
        self.balance = 0.0

    def seasinit(self, c: "Century", yrdoy: int) -> None:
        """Start the season (``SEASINIT``) with the pools as the season starts them."""
        nlayr = c.soilprop.nlayr
        self.tsom1ei = c.tsom1e
        self.tsom2ei = c.tsom2e
        self.tsom3ei = c.tsom3e
        self.tsomei = c.tsome

        zeroed = self.soilcbal_runs and c.control.rnmode not in ("Q", "F")
        if c.control.run > 1 and not zeroed:
            # A run after the first: what HARVRES holds then (the residues that the crop of
            # the run before left), also when the run does not carry the soil over.
            self.hresnsurf = c.harvres.rese[SRFC]  # Surface residue N kg[N]/ha
            self.hresnsoil = 0.0  # Soil residue N kg[N]/ha
            for layer in range(1, nlayr + 1):
                self.hresnsoil = self.hresnsoil + c.harvres.rese[layer]
            self.harvresn = self.hresnsurf + self.hresnsoil
        else:
            self.hresnsurf = 0.0
            self.hresnsoil = 0.0
            self.harvresn = 0.0

        self.liteis = c.lite[SRFC] - self.hresnsurf
        self.som1eis = c.som1e[SRFC]
        self.tlitei = c.tlite - self.hresnsoil
        self.torgni = self.tsomei + self.tlitei + self.liteis + self.som1eis

        self.daily = []
        if self.daily_table:
            self.cumresny = 0.0
            self.cumsenny = 0.0
            self.cumbal = 0.0
            self.sennyest = 0.0
            self.torgny = self.torgni + self.harvresn
            year, doy = yr_doy(incyd(yrdoy, -1))
            # TORGN is not set yet in the first run: zero (a variable that DSSAT keeps)
            self.daily.append(
                {
                    "YEAR": year, "DOY": doy, "DAS": 0,
                    "SRFLIT": c.lite[SRFC], "SRFSOM1": c.som1e[SRFC], "TLITN": c.tlite,
                    "TSOMN": c.tsome, "SRFSOIL": self._torgn(),
                    "RESIDN": 0.0, "SENESN": 0.0, "IMMOB": 0.0, "TOTADD": 0.0,
                    "MINER": 0.0, "TOTSUB": 0.0, "DAYBAL": 0.0, "CUMBAL": 0.0,
                }
            )  # fmt: skip
        self.cumminer = 0.0
        self.cumimmob = 0.0

    def _torgn(self) -> float:
        """TORGN of the last call (``SAVE``), which the first line of a season shows."""
        return self.memory.torgn if self.memory is not None else 0.0

    def _keep_torgn(self, torgn: float) -> None:
        if self.memory is not None:
            self.memory.torgn = torgn

    def output(self, c: "Century", cumresn: float, yrdoy: int, das: int) -> None:
        """Add today's mineralization and immobilization, and today's line (``OUTPUT``).

        ``cumresn`` is the N of the residues applied since the start of the season, kg/ha.
        """
        nlayr = c.soilprop.nlayr
        mnr, imm = c.mnr, c.imm
        # SoilNoBal_C retains the surface term and sums layers before days.
        f = single if crop_real() else float
        tminer = f(mnr[0])
        timmob = f(imm[0])
        for layer in range(1, nlayr + 1):
            tminer = f(tminer + f(mnr[layer]))
            timmob = f(timmob + f(imm[layer]))
        self.cumminer = f(self.cumminer + tminer)
        self.cumimmob = f(self.cumimmob + timmob)

        if self.daily_table:
            cumsenn = c.cumsenn
            resntoday = cumresn - self.cumresny
            senntoday = cumsenn - self.cumsenny
            torgn = c.tsome + c.tlite + c.lite[SRFC] + c.som1e[SRFC]
            addtoday = resntoday + self.sennyest + timmob
            subtoday = tminer
            daybal = torgn - self.torgny - addtoday + subtoday
            self.cumbal = self.cumbal + daybal
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year, "DOY": doy, "DAS": das,
                    "SRFLIT": c.lite[SRFC], "SRFSOM1": c.som1e[SRFC], "TLITN": c.tlite,
                    "TSOMN": c.tsome, "SRFSOIL": torgn, "RESIDN": resntoday,
                    "SENESN": senntoday, "IMMOB": timmob, "TOTADD": addtoday, "MINER": tminer,
                    "TOTSUB": subtoday, "DAYBAL": daybal, "CUMBAL": self.cumbal,
                }
            )  # fmt: skip
            self.cumresny = cumresn
            self.cumsenny = cumsenn
            self.torgny = torgn
            self._keep_torgn(torgn)
            self.sennyest = senntoday

    def seasend(
        self, c: "Century", cumresn: float, senesce_n: Sequence[float], yrsim: int, yrdoy: int
    ) -> str:
        """Work out the balance of the season and return the report of ``SoilNoBal.OUT``.

        ``senesce_n`` is the N that the crop shed on the last day (index 0 the surface): the
        soil has not taken it, and the balance takes it out of the additions.
        """
        torgn = c.tsome + c.tlite + c.lite[SRFC] + c.som1e[SRFC]
        self._keep_torgn(torgn)
        cumsenn = c.cumsenn
        tallni = self.torgni + cumresn + cumsenn + self.cumimmob + self.harvresn
        totlastsenes = 0.0
        for layer in range(NL + 1):
            totlastsenes = totlastsenes + senesce_n[layer]
        tallni = tallni - totlastsenes
        talln = torgn + self.cumminer
        self.balance = talln - tallni

        yr1, doy1 = yr_doy(yrsim)
        yr2, doy2 = yr_doy(yrdoy)

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!   " + label, 48) + f_fmt(initial, 10, 2), 68) + f_fmt(final, 10, 2)

        def initial_only(label: str, value: float) -> str:
            return tab("!   " + label, 48) + f_fmt(value, 10, 2)

        lines = [
            "",
            "",
            tab(tab("!", 42) + "INITIAL Year/Doy", 64) + "FINAL Year/Doy",
            tab(tab("!", 49) + i_fmt(yr1, 5) + "/" + i_fmt(doy1, 3, 3), 69)
            + i_fmt(yr2, 5)
            + "/"
            + i_fmt(doy2, 3, 3),
            tab("! SOIL N BALANCE", 49) + "-----------kg N/ha-----------",
            "!  SOIL & SURFACE ORGANIC MATTER N",
            both("Active (= microbial) SOM N", self.tsom1ei, c.tsom1e),
            both("Intermediate SOM N", self.tsom2ei, c.tsom2e),
            both("Passive SOM N", self.tsom3ei, c.tsom3e),
            both("Soil Litter N", self.tlitei, c.tlite),
            both("N in Litter on Top of the Soil", self.liteis, c.lite[SRFC]),
            both("N in Microbes on Top of the Soil", self.som1eis, c.som1e[SRFC]),
            tab(tab("!", 48) + "  --------", 68) + "  --------",
            both("Total Organic N in Soil and Surface Layers", self.torgni, torgn),
            "",
            "!  ADDITIONS AND REMOVALS:",
            initial_only("N in Harvest Residues from Previous Crop", self.harvresn),
            initial_only("N from Organic Applications", cumresn),
            initial_only("N in returned senesced material", cumsenn),
            initial_only("N immobilized", self.cumimmob),
            tab("!   N mineralized", 68) + f_fmt(self.cumminer, 10, 2),
            tab(tab("!", 48) + "  --------", 68) + "  --------",
            both("  TOTAL N BALANCE", tallni, talln),
            tab("!   Balance", 68) + f_fmt(self.balance, 10, 2),
        ]
        return report_text(lines)


class CenturyNBalSum(SoilNBalSum):
    """The seasonal N balance of ``SoilNBalSum.OUT`` with the CENTURY model.

    The organic terms come from ``SoilNoBal_C``: the N of the surface (litter and microbial
    pool), of the three soil organic matter pools and of the soil litter, the harvest residues
    of the crop of the run before, and the mineralization, immobilization and balance of the
    season worked out by `SoilNoBalC`; the inorganic terms from ``SoilNiBal`` as with the CERES
    model.
    """

    def __init__(self, nobal: SoilNoBalC) -> None:
        super().__init__()
        self.nobal = nobal

    def seasinit(self, soilorg: Any, soilni: "SoilNi", mulch: "Mulch") -> None:
        nobal = self.nobal
        inorganic = SoilNBalSum._state(soilorg, soilni, mulch)["NIAD"]
        self.state_init = {
            "SN0D": nobal.liteis + soilorg.som1e[SRFC],
            "S1NTD": soilorg.tsom1e,
            "S2NTD": soilorg.tsom2e,
            "S3NTD": soilorg.tsom3e,
            "LNTD": nobal.tlitei,
            "NIAD": inorganic,
        }

    def seasend(
        self,
        soilorg: Any,
        soilni: "SoilNi",
        mulch: "Mulch",
        amtfer: float,
        cumresn: float = 0.0,
        unreleasedn: float = 0.0,
        lastsenes: float = 0.0,
    ) -> dict[str, float]:
        nobal = self.nobal
        base = super().seasend(soilorg, soilni, mulch, amtfer, cumresn, unreleasedn, lastsenes)
        state_init = self.state_init
        state = {
            "SN0D": soilorg.lite[SRFC] + soilorg.som1e[SRFC],
            "S1NTD": soilorg.tsom1e,
            "S2NTD": soilorg.tsom2e,
            "S3NTD": soilorg.tsom3e,
            "LNTD": soilorg.tlite,
            "NIAD": base["NIAD"],
        }
        add = {"HRNH": nobal.harvresn, "RESNC": cumresn, "NICM": amtfer, "SNNTC": soilorg.cumsenn}
        sub = {code: base[code] for code in ("NLCM", "TDFC", "NUCM", "NGasC", "RNRO")}
        miner = {"NMNC": nobal.cumminer, "NIMC": nobal.cumimmob}
        f = single if crop_real() else float

        def total(*values: float) -> float:
            amount = 0.0
            for value in values:
                amount = f(amount + f(value))
            return amount

        # SoilNBalSum sums all six pools before subtracting inorganic N.
        # Changing this order loses REAL rounding at the scale of the passive pool.
        bal_inorganic = total(
            state["NIAD"],
            -state_init["NIAD"],
            -total(add["NICM"], miner["NMNC"]),
            total(*sub.values(), miner["NIMC"]),
        )
        bal_organic = total(
            total(*state.values(), -state["NIAD"]),
            -total(*state_init.values(), -state_init["NIAD"]),
            -total(add["HRNH"], add["RESNC"], add["SNNTC"], miner["NIMC"]),
            miner["NMNC"],
        )
        # The balance of SoilNiBal, the inorganic part of SNBAL (see SoilNBalSum)
        inorganic_balance = base["InNBal"]
        return {
            **{f"{code}i": value for code, value in state_init.items()},
            **state,
            **add,
            **sub,
            **miner,
            "InNBal": bal_inorganic,
            "OrgNBal": bal_organic,
            "SNBAL": nobal.balance + inorganic_balance,
        }


class SoilPoBalC:
    """Daily and seasonal organic P balances (SoilPoBal_C) and their SoilPBalSum terms."""

    def __init__(self, daily: bool, pbal: "SoilPBalSum", soilcbal_runs: bool = False) -> None:
        self.daily_table = daily
        self.pbal = pbal
        self.soilcbal_runs = soilcbal_runs
        self.daily: list[dict[str, float]] = []
        self.balance = 0.0

    def _summary(self, c: "Century", phase: str, **terms: float) -> None:
        self.pbal.call(
            phase,
            c.control,
            surface=c.somlite_p[0],
            tlitp=c.tlite_p,
            tsom1p=c.tsom1e_p,
            tsom23p=c.tsom23e_p,
            **terms,
        )

    def seasinit(self, c: "Century", yrdoy: int) -> None:
        """Store initial stocks separately from residues carried from the previous harvest."""
        surface = soil = 0.0
        zeroed = self.soilcbal_runs and c.control.rnmode not in ("Q", "F")
        if c.control.run > 1 and not zeroed:
            surface = c.harvres_p[0]
            soil = _ssum(0.0, *c.harvres_p[1 : c.soilprop.nlayr + 1])
        self.harvresp = single(surface + soil)
        self.tsom1i = c.tsom1e_p
        self.tsom23i = c.tsom23e_p
        self.litei = single(c.lite_p[0] - surface)
        self.som1i = c.som1e_p[0]
        self.tlitei = single(c.tlite_p - soil)
        self.initial = _ssum(c.tsome_p, self.tlitei, self.litei, self.som1i)
        self.previous = single(self.initial + self.harvresp)
        self.cumresp = self.cumsenp = self.cumbal = self.senyest = 0.0
        self.cumminer = self.cumimmob = 0.0
        self.daily = []
        self._summary(c, "SEASINIT")
        self.output(c, 0.0, incyd(yrdoy, -1), 0)

    def output(
        self,
        c: "Century",
        cumresp: float,
        yrdoy: int,
        das: int,
        cumsenp: float | None = None,
    ) -> None:
        """Add daily exchanges with labile P. The daily table reports yesterday's senescence."""
        if cumsenp is None:
            cumsenp = c.cumsenp
        end = c.soilprop.nlayr + 1
        mineralized = _ssum(*c.mnr_p[:end])
        immobilized = _ssum(*c.imm_p[:end])
        self.cumminer = single(self.cumminer + mineralized)
        self.cumimmob = single(self.cumimmob + immobilized)
        if self.daily_table:
            residue = single(cumresp - self.cumresp)
            added = _ssum(residue, self.senyest, immobilized)
            total = _ssum(c.tsome_p, c.tlite_p, c.lite_p[0], c.som1e_p[0])
            difference = _ssum(total, -self.previous, -added, mineralized)
            self.cumbal = single(self.cumbal + difference)
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "SRFLIT": c.lite_p[0],
                    "SRFSOM1": c.som1e_p[0],
                    "TLITP": c.tlite_p,
                    "TSOMP": c.tsome_p,
                    "SRFSOIL": total,
                    "ResP": residue,
                    "SENESP": self.senyest,
                    "IMMOB": immobilized,
                    "TOTADD": added,
                    "MINER": mineralized,
                    "TOTSUB": mineralized,
                    "DAILY": difference,
                    "CUMUL.": self.cumbal,
                }
            )
            self.senyest = single(cumsenp - self.cumsenp)
            self.cumresp, self.cumsenp = cumresp, cumsenp
            self.previous = total

    def seasend(
        self,
        c: "Century",
        cumresp: float,
        senesce_p: Sequence[float],
        yrsim: int,
        yrdoy: int,
        cumsenp: float | None = None,
    ) -> str:
        """Close the organic P budget, excluding senescence still on the plant at season end."""
        total = _ssum(c.tsome_p, c.tlite_p, c.lite_p[0], c.som1e_p[0])
        if cumsenp is None:
            cumsenp = c.cumsenp
        initial = _ssum(self.initial, cumresp, cumsenp, self.cumimmob, self.harvresp)
        initial = single(initial - _ssum(0.0, *senesce_p))
        final = single(total + self.cumminer)
        self.balance = single(final - initial)
        self._summary(
            c,
            "SEASEND",
            balance=self.balance,
            cumimmob=self.cumimmob,
            cumminer=self.cumminer,
            cumresp=cumresp,
            cumsenp=cumsenp,
            harvresp=self.harvresp,
        )
        yr1, doy1 = yr_doy(yrsim)
        yr2, doy2 = yr_doy(yrdoy)

        def both(label: str, left: float, right: float, digits: int = 3) -> str:
            return tab(tab(label, 48) + f_fmt(left, 10, digits), 68) + f_fmt(right, 10, digits)

        def left(label: str, amount: float) -> str:
            return tab("   " + label, 48) + f_fmt(amount, 10, 3)

        rule = tab(tab("", 48) + "  --------", 68) + "  --------"
        return report_text(
            [
                tab(tab("", 42) + "INITIAL Year/Doy", 64) + "FINAL Year/Doy",
                tab(tab("", 49) + i_fmt(yr1, 5) + "/" + i_fmt(doy1, 3, 3), 69)
                + i_fmt(yr2, 5)
                + "/"
                + i_fmt(doy2, 3, 3),
                tab("SOIL ORGANIC P BALANCE", 49) + "-----------kg P/ha-----------",
                "  SOIL & SURFACE ORGANIC MATTER P",
                both("   Active (= microbial) SOM P", self.tsom1i, c.tsom1e_p),
                both("   Intermediate & passive SOM P", self.tsom23i, c.tsom23e_p),
                both("   Soil Litter P", self.tlitei, c.tlite_p),
                both("   P in Litter on Top of the Soil", self.litei, c.lite_p[0]),
                both("   P in Microbes on Top of the Soil", self.som1i, c.som1e_p[0]),
                rule,
                both("   Total Organic P in Soil and Surface Layers", self.initial, total, 2),
                "",
                "  ADDITIONS AND REMOVALS:",
                "   P in Harvest Residues from Previous Crop",
                left("  (sequential runs only)", self.harvresp),
                left("P from Organic Applications", cumresp),
                left("P in returned senesced material", cumsenp),
                left("P immobilized", self.cumimmob),
                tab("   P mineralized", 68) + f_fmt(self.cumminer, 10, 3),
                rule,
                both("  TOTAL P BALANCE", initial, final),
                tab("   Balance", 68) + f_fmt(self.balance, 10, 3),
            ]
        )
