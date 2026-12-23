"""The part of OVERVIEW.OUT that CRP_Output.for writes after OPHEAD, lines 1633-1879."""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.cscer.output import (
    _DASHES,
    _STRESS_HEADER,
    _aw,
    _fw,
    _iw,
    _nint,
    _per_unit_line,
    _productivity_line,
    calendar,
    csopline,
    dapcalc,
)

from .output import stages


def _stage(s, index):
    """Show the accumulated biomass and N on the stage date, stress in the preceding phase."""
    if index <= s.psnum:
        yrdoy, name = s.stgyeardoy[index], s.psname[index]
        cwad, cnad = s.cwadstg[index], s.cnadstg[index]
        lai, leaves = s.laistg[index], s.lnumstg[index]
        water, nitrogen = s.wfppav[index - 1], s.nfppav[index - 1]
    else:
        yrdoy, name = s.yeardoy, "Harvest"
        cwad, cnad = s.cwad, s.cnad
        lai, leaves = s.lai, s.lnum
        water, nitrogen = s.wfpcav, s.nfpcav
    day, month = calendar(*divmod(yrdoy, 1000))
    dap = dapcalc(yrdoy, s.plyeardoy // 1000, s.plday)[0]
    concentration = f(f(cnad / cwad) * 100.0) if cwad > 0 else 0.0
    return (
        f"{_iw(yrdoy, 8)}{_iw(day, 4)} {month}{_iw(dap, 4)} {_iw(index, 1)} {_aw(name, 13)}"
        f"{_iw(_nint(cwad), 6)}{csopline(lai)}{_fw(leaves, 6, 1)}{_iw(_nint(cnad), 6)}"
        f"{_fw(concentration, 6, 2)}{_fw(1.0 - water, 6, 2)}{_fw(1.0 - nitrogen, 6, 2)}"
    )


def _variables(s, m, evaluated, harvest):
    """Formats 290 to 3053. A missing observation is -99, including unmeasured organs."""

    def pair(label, actual, measured=-99, digits=None):
        def formatted(x):
            if digits == "csopline":
                return " " + csopline(max(-99.0, x))
            if digits is None:
                return _iw(_nint(x), 7)
            return _fw(x, 7, digits)

        return f"      {label:34}{formatted(actual)}    {formatted(measured)}"

    yield pair("Germination  (dap)", max(-99, s.gdap), max(-99, m["GDAP"]))
    yield pair("Emergence    (dap)", max(-99, s.edap), max(-99, m["EDAP"]))
    for index, code in stages(s):
        if s.psdap[index] < -1:
            break
        yield pair(_aw(s.psname[index], 13) + "(dap)", s.psdap[index], m[code])
    if harvest:
        days = dapcalc(s.yeardoy, s.plyeardoy // 1000, s.plday)[0]
        yield pair(_aw(s.psname[s.mstg], 13) + "(dap)", days, days)

    yield pair("AboveGround (kg dm/ha)", s.cwam, m["CWAM"])
    yield pair("Roots+seed residue (kg dm/ha)", max(-99.0, f(s.rwam + s.sdwam)))
    yield pair("Senesced (kg dm/ha)", s.senwacm)
    yield pair("Product (kg dm/ha)", s.hwam, m["HWAM"])
    yield pair("AboveGroundVegetative (kg dm/ha)", s.vwam, m["VWAM"])
    yield pair("HarvestIndex (ratio)", s.hiam, m["HIAM"], 2)
    yield pair("Reserves (kg dm/ha)", s.rswam)
    if s.lwphc + s.swphc > 0:
        yield pair("Removed canopy (kg dm/ha)", s.cwahc, m["CWAC"])
        yield pair("Removed spikes (no/m2)", f(s.spnumhc * s.pltpop))
    yield pair("Product unit wt (g dm)", s.hwum, m["HWUM"], "csopline")
    yield pair("Product number (/m2)", s.hnumam, m["H#AM"])
    yield pair("Product number (/shoot)", s.hnumgm, m["H#UM"], 1)
    yield pair("Final shoot number (no/m2)", s.tnumam, m["T#AM"])
    yield pair("Maximum leaf area index", s.laix, m["LAIX"], 1)
    yield pair("Final leaf number (one axis)", s.lnumsm, m["L#SM"], 1)
    yield pair("Assimilated N (kg/ha)", s.nupac if s.iswnit != "N" else -99, digits=1)
    yield pair("AboveGround N (kg/ha)", evaluated["CNAMS"], m["CNAM"], 1)
    yield pair("Root N (kg/ha)", s.rnam if s.iswnit != "N" else -99, digits=1)
    yield pair("Senesced N (kg/ha)", s.sennatc, digits=1)
    yield pair("Product N (kg/ha)", evaluated["HNAMS"], m["HNAM"], 1)
    yield pair("AboveGroundVegetative N (kg/ha)", s.vnam, m["VNAM"], 1)
    yield pair("N HarvestIndex (ratio)", evaluated["HINMS"], m["HINM"], 2)
    yield pair("Product N (% dm)", evaluated["HN%MS"], m["HN%M"], 1)
    yield pair("AboveGroundVegetative N (% dm)", evaluated["VN%MS"], m["VN%M"], 1)
    if s.cwaa > 0:
        yield pair("Straw wt,anthesis (kg dm/ha)", s.cwaa, m["CWAA"])
        yield pair("Straw N,anthesis (kg/ha)", s.cnaa, m["CNAA"], 1)
        yield pair("Leaf wt,anthesis (kg dm/ha)", s.lfwaa)
        yield pair("Stem wt,anthesis (kg dm/ha)", s.stwaa)
        yield pair("Res. wt,anthesis (kg dm/ha)", s.rswaa)
        yield ""


def _phase(s, index=None):
    """Format 600. The final line spans the whole cycle, including germination."""
    if index is None:
        start = s.psname[1]
        # A constant of seven characters in a field of ten (A10) is written to the right
        stop = s.psname[s.mstg] if s.pdays[s.mstg] > 0 else "Harvest".rjust(10)
        days = s.cdays
        temps = s.tmaxcav, s.tmincav, s.sradcav
        daylength, rain, et = s.daylcav, s.raincc, s.etcc
        factors = s.wfpcav, s.wfgcav, s.nfpcav, s.nfgcav
    else:
        start, stop = s.psname[index], s.psname[index + 1]
        days = s.pdays[index]
        temps = s.tmaxpav[index], s.tminpav[index], s.sradpav[index]
        daylength, rain, et = s.daylpav[index], s.rainpc[index], s.etpc[index]
        factors = s.wfppav[index], s.wfgpav[index], s.nfppav[index], s.nfgpav[index]
    return (
        f" {_aw(start, 10)} - {_aw(stop, 10)}{_iw(days, 5)}"
        + "".join(_fw(x, 6, 1) for x in temps)
        + _fw(daylength, 7, 2)
        + _fw(rain, 7, 1)
        + _fw(et, 7, 1)
        + "".join(_fw(1.0 - x, 7, 3) for x in factors)
        + " -99.00 -99.00"
    )


def _resources(s):
    """CRP_Output uses grain at harvest moisture and the crop's own cumulative fluxes."""
    yield from [
        _DASHES,
        "",
        "",
        "*RESOURCE PRODUCTIVITY",
        "",
        f" Growing season length: {_iw(s.cdays, 3)} days ",
    ]
    for label, name, amount in [
        ("Precipitation during growth season", "rain", s.raincc),
        ("Evapotranspiration during growth season", "ET", s.etcc),
        ("Transpiration during growth season", "EP", s.epcc),
        ("Irrigation during growing season", "irrig", s.irramtc),
    ]:
        if name == "irrig" and amount <= f(1e-3):
            continue
        yield ""
        yield _productivity_line(" " + label, amount, f" mm[{name}]")
        for item, unit, kg in [("Dry Matter", "DM", s.cwam), ("Yield", "yield", s.hwam)]:
            value = f(kg / amount) if amount > f(1e-3) else -99.0
            mass = "grain yield" if unit == "yield" else unit
            yield _per_unit_line(
                f"   {item} Productivity",
                value,
                f" kg[{mass}]/m3[{name}]",
                f" kg[{unit}]/ha per mm[{name}]",
            )
    if s.iswnit != "N":
        for name, amount in [("N applied", s.amtnit), ("N uptake", s.nupac)]:
            if amount > f(1e-3):
                yield ""
                yield _productivity_line(
                    f" {name} during growing season", amount, f" kg[{name}]/ha"
                )
                yield _productivity_line(
                    "   Dry Matter Productivity", f(s.cwam / amount), f" kg[DM]/kg[{name}]"
                )
                yield _productivity_line(
                    "   Yield Productivity", f(s.hwam / amount), f" kg[yield]/kg[{name}]"
                )
    crop = "WHEAT" if s.crop == "WH" else "BARLEY"
    yield from [
        "",
        _DASHES,
        "",
        f"          {crop} YIELD : {_iw(_nint(s.hwam), 8)} kg/ha    [{_fw(s.gmpch, 4, 1)}%Moisture] ",
        "",
        "*" * 110,
    ]


def overview(s, run, measured, evaluated, seasend):
    """Build the four CROPSIM tables for a sown crop from its state and the A/T files."""
    lines = [
        "",
        "",
        "*SIMULATED CROP AND SOIL STATUS AT MAIN DEVELOPMENT STAGES",
        "  ",
        f" RUN NO.   {_iw(run, 4)}   {_aw(s.ename, 60)}",
    ]
    if seasend:
        lines += [
            "  ",
            " NB. RUN TERMINATED PREMATURELY (PROBABLY BECAUSE OF MISSING WEATHER DATA) ",
        ]
    lines += [
        "",
        " ...... DATE ....... GROWTH STAGE    BIOMASS   LEAF       CROP N      STRESS",
        " YEARDOY DOM MON DAP ................ kg/ha AREA NUMBER  kg/ha   %   H2O    N",
    ]
    for i in range(1, s.psnum + 1):
        if s.stgyeardoy[i] < 9999999 and i not in (10, 11):
            lines.append(_stage(s, i))
    harvest = s.yeardoyharf == s.yeardoy
    if harvest:
        lines.append(_stage(s, s.psnum + 1))
    if run == 1:
        lines += [
            "  ",
            " BIOMASS  = Above-ground dry weight (kg/ha)",
            " LEAF AREA  = Leaf area index (m2/m2)",
            " LEAF NUMBER  = Leaf number produced on main axis",
            " CROP N  = Above-ground N (kg/ha)",
            " CROP N%  = Above-ground N concentration (%)",
            " H2O STRESS = Photosynthesis stress, prior to stage (0-1,0=none)",
            " N STRESS = Photosynthesis stress, prior to stage(0-1,0=none)",
        ]
    lines += [
        "  ",
        "",
        "*MAIN GROWTH AND DEVELOPMENT VARIABLES",
        "",
        "@     VARIABLE                           SIMULATED   MEASURED",
        "      --------                           ---------   --------",
    ]
    lines.extend(_variables(s, measured, evaluated, harvest))
    lines.extend(_STRESS_HEADER)
    for i in range(1, s.mstg + 1):
        if s.pdays[i] > 0:
            lines.append(_phase(s, i))
    # CRP_Output:1800-1880 closes the file after the line of the whole cycle, the resource
    # productivity and the yield: a crop that did not reach maturity and was not harvested
    # today (one that was never planted) leaves it open for the runs that follow.
    s.overview_open = not (s.pdays[s.mstg] > 0 or harvest)
    if not s.overview_open:
        lines.extend(["  ", _phase(s)])
        lines.extend(_resources(s))
    return lines
