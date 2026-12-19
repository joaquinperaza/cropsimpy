"""CROPGRO growth inputs and tissue construction costs, DSSAT-CSM 4.8.6.4.

Fortran sources: `Plant/CROPGRO/IPPLNT.for`, `INCOMP.for` and the input routines of
`GROW.for`, `DEMAND.for`, `PODS.for`, `PODDET.for`, `PHOTO.for`, `CANOPY.for`,
`VEGGR.for`, `NFIX.for`, `NUPTAK.for`, `ROOTS.for`, `SENES.for`. The planting,
cultivar and inoculation records pass through `InputModule/ipexp.for`, `IPVAR.for`,
`IPSLIN.for` and `optempy2k.for` (formats 61, 70–73 and 1500).
"""

from math import sqrt
from typing import Any

from cropsimpy.core.fortran import as_written, nint, one_based, single
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import InitialConditions, Planting

# The first part of a table is read into the corresponding Fortran array.
# The other arrays have the same length as the table.
_ARRAY_SIZES = {
    "XLEAF": 25,
    "YLEAF": 25,
    "YSTEM": 25,
    "XSLATM": 10,
    "YSLATM": 10,
    "XXFTEM": 10,
    "YXFTEM": 10,
    "XTRFAC": 10,
    "YTRFAC": 10,
    "XSWFAC": 10,
    "YSWFAC": 10,
    "XSWBAR": 10,
    "YSWBAR": 10,
    "XPGSLW": 15,
    "YPGSLW": 15,
    "XVSHT": 15,
    "YVSHT": 15,
    "YVSWH": 15,
    "XHWTEM": 10,
    "YHWTEM": 10,
    "XHWPAR": 10,
    "YHWPAR": 10,
    "TB": 5,
    "TO1": 5,
    "TO2": 5,
    "TM": 5,
}

# The five rows of plant composition common to IPGROW and INCOMP.
_COMPOSITION = """
    PCARLF PCARST PCARRT PCARSH PCARSD PCARNO
    PLIPLF PLIPST PLIPRT PLIPSH PLIPNO
    PLIGLF PLIGST PLIGRT PLIGSH PLIGSD PLIGNO
    POALF  POAST  POART  POASH  POASD  POANO
    PMINLF PMINST PMINRT PMINSH PMINSD PMINNO
"""


def _species_inputs(species: Species, names: str) -> dict[str, Any]:
    """Select the records read by one routine, with its own copies of the REAL arrays."""
    values: dict[str, Any] = {}
    for code in names.split():
        key = code.lower()
        if code in species.selectors:
            values[key] = species.selectors[code][0]
        else:
            row = species.coefficients[code]
            if len(row) == 1:
                values[key] = single(row[0])
            else:
                values[key] = one_based(map(single, row), size=_ARRAY_SIZES.get(code, len(row)))
    return values


def _written(value: float | None, decimals: int) -> float:
    return single(as_written(-99.0 if value is None else value, decimals))


def planting_inputs(planting: Planting) -> dict[str, Any]:
    """Return IPPLNT_Inp planting data as read by IPGROW and ETphot, with spacing in cm."""
    plants = single(planting.ppop or 0.0)
    pltpop = single(planting.ppoe or 0.0)
    if pltpop <= 0.0 and plants > 0.0:
        pltpop = plants
    if pltpop <= 0.0:
        raise ValueError("CROPGRO planting requires a positive plant population")
    rowspc = single(planting.plrs or 0.0)
    if rowspc <= 0.0:
        rowspc = single(single(1.0 / single(sqrt(pltpop))) * 100.0)
    azir = _written(planting.plrd, 0)
    sdwtpl = single(planting.plwt if planting.plwt is not None else -99.0)
    return {
        "pltpop": _written(pltpop, 1) if plants <= 9999.0 else single(nint(pltpop)),
        "plme": planting.plme or "S",
        "rowspc": _written(rowspc, 0),
        "azir": azir,
        "sdwtpl": _written(sdwtpl, 0) if sdwtpl <= 9999.0 else single(nint(sdwtpl)),
    }


def ipplnt(ecotype: Ecotype, species: Species, *, crop: str = "SB") -> dict[str, Any]:
    """Read the common crop coefficients supplied by IPPLNT to CROPGRO and WATBAL."""
    values = _species_inputs(
        species,
        """
        KCAN KC_SLOPE RES30C R30C2 RNO3C RNH4C RPRO RFIXN RCH2O RLIP RLIG ROA RMIN PCH2O
        PROLFI PROSTI PRORTI PROSHI PCARSH PLIPSH PLIGSH PLIGSD POASH POASD PMINSH PMINSD
        CMOBMX CADPR1 TTFIX FRCNOD FREEZ1 FREEZ2 RWUEP1 RWUMX PORMIN DETACH KEP EORATIO
        """,
    )
    if values["kc_slope"] < single(1.0e-6):
        values["kc_slope"] = single(0.1)
    values["detach"] = values["detach"].upper()
    values.update(crop=crop, econo=ecotype.id)
    for name in ("FOZ1", "SFOZ1", "OBASE"):
        values[name.lower()] = single(ecotype.coefficients.get(name, 0.0))
    return values


def growth_inputs(
    cultivar: Cultivar,
    ecotype: Ecotype,
    species: Species,
    *,
    crop: str = "SB",
    planting: Planting | None = None,
    initial: InitialConditions | None = None,
) -> dict[str, dict[str, Any]]:
    """Return the inputs read at RUNINIT, grouped by the CROPGRO routine that keeps them.

    Species and ecotype records are read directly. The cultivar, planting and initial
    conditions are rounded by the formatted intermediate file. Omit `planting` to
    read only the genotype and inoculation inputs. IPGROW returns spacing in cm,
    PHOTIP in metres. IPPHENOL is handled separately in `crgro.parameters`.
    """

    def cul(code: str, decimals: int) -> float:
        return _written(cultivar.coefficients[code], decimals)

    def eco(code: str) -> float:
        # A blank numeric field (e.g. XFPHT and XFINT in SBGRO048.ECO) reads as zero.
        return single(ecotype.coefficients.get(code, 0.0))

    def spe(names: str) -> dict[str, Any]:
        return _species_inputs(species, names)

    for code in ("LFMAX", "SLAVR", "SIZLF", "XFRT", "WTPSD", "SDPDV", "SFDUR", "PODUR", "THRSH"):
        if cultivar.coefficients[code] <= 0.0:
            raise ValueError(f"CROPGRO cultivar coefficient {code} must be positive")
    sdpro = cul("SDPRO", 3)
    sdlip = cul("SDLIP", 3)
    wtpsd = cul("WTPSD", 3)
    thresh = cul("THRSH", 1)

    composition = spe(
        "RNO3C RCH2O RLIP RLIG ROA RMIN PROLFI PROSTI PRORTI PROSHI SDPROS" + _COMPOSITION
    )
    composition.update(sdpro=sdpro, sdlip=sdlip)

    grow = spe(
        "RMIN PROLFI PROLFF PROSTI PROSTF PRORTI PRORTF PROSHF PRONOD "
        "XPODF ALPHL ALPHS ALPHR ALPHSH WTFSD" + _COMPOSITION
    )
    grow.update(crop=crop, wtpsd=wtpsd, sdpro=sdpro, sdlip=sdlip, xpodf=grow["xpodf"].upper())
    if crop == "CO":
        # LTGROW, run initialization: the lint percentage of the ecotype, in the columns of
        # XMAGE, and the lint section of the species file
        if "XLTTM" not in species.coefficients:
            raise ValueError("the cotton species file has no *LINT section: DSSAT-CSM stops")
        if "PCTLT" not in ecotype.coefficients and "XMAGE" not in ecotype.coefficients:
            raise ValueError("the cotton ecotype has no lint percentage (PCTLT): DSSAT-CSM stops")
        pctlt = single(ecotype.coefficients.get("PCTLT", ecotype.coefficients.get("XMAGE")))
        if pctlt < 25 or pctlt > 60:
            raise ValueError("the lint percentage of the ecotype (PCTLT) is not between 25 and 60")
        grow.update(spe("XLTTM YLTTM XLSWFAC YLSWFAC XLNFAC YLNFAC"), pctlt=pctlt)

    photo = spe(
        "PARMAX PHTMAX CCMP CCMAX CCEFF FNPGN TYPPGN FNPGT TYPPGT LNREF PGREF XPGSLW YPGSLW"
    )
    photo.update(phthrs10=cul("SD-PM", 2), lmxstd=cul("LFMAX", 3))
    if planting is not None:
        plant = planting_inputs(planting)
        grow.update({name: plant[name] for name in ("pltpop", "plme", "rowspc", "sdwtpl")})
        photo["rowspc"] = single(plant["rowspc"] / 100.0)

    demand = spe(
        """
        RNO3C RPRO RCH2O RLIP RLIG ROA RMIN PROLFI PROLFF PROSTI PROSTF PRORTI PRORTF
        PLIGSD POASD PMINSD LIPTB LIPOPT SLOSUM CARMIN NMOBMX NVSMOB NRCVR
        XLEAF YLEAF YSTEM FRSTMF FRLFF FRLFMX FINREF SLAREF SIZREF VSSINK
        SLAMAX SLAMIN SLAPAR TURSLA NSLA XVGROW YVREF XSLATM YSLATM SRMAX XFRMAX
        SHLAG FNSDT TYPSDT XXFTEM YXFTEM XTRFAC YTRFAC
        """
    )
    demand.update(
        slavar=cul("SLAVR", 1),
        sizelf=cul("SIZLF", 1),
        xfruit=cul("XFRT", 2),
        thresh=thresh,
        sdpro=sdpro,
        sdlip=sdlip,
        slosum=single(demand["slosum"] / 100.0),
        lngsh=eco("LNGSH"),
        xfpht=eco("XFPHT"),
        xfint=eco("XFINT"),
    )
    if demand["xfpht"] < 0.0:
        raise ValueError("XFPHT must be nonnegative")
    if not 0.0 <= demand["xfint"] <= 1.0:
        raise ValueError("XFINT must be in [0, 1]")

    pods = spe(
        "PROLFF PROSHI PROSHF SETMAX RFLWAB XMPAGE DSWBAR SHLAG FNPDT TYPPDT "
        "XSWFAC YSWFAC XSWBAR YSWBAR ISWFWT"
    )
    pods.update(
        crop=crop,
        econo=ecotype.id,
        wtpsd=wtpsd,
        sfdur=cul("SFDUR", 2),
        sdpdvr=cul("SDPDV", 2),
        podur=cul("PODUR", 2),
        thresh=thresh,
        lngsh=eco("LNGSH"),
        xmage=eco("XMAGE") if pods["iswfwt"] == "Y" else 0.0,
    )

    nfix = spe(
        "RFIXN PRONOD SNACTM NODRGM DWNODI NDTHMX CNODCR "
        "FNNGT TYPNGT FNFXT TYPFXT FNFXD TYPFXD FNFXW TYPFXW FNFXA TYPFXA"
    )
    efinoc = _written(initial.icrn if initial else None, 2)
    efnfix = _written(initial.icre if initial else None, 2)
    nfix.update(efinoc=efinoc if efinoc > 0.0 else 1.0, efnfix=efnfix if efnfix > 0.0 else 1.0)

    canopy = spe("XVSHT YVSHT YVSWH XHWTEM YHWTEM XHWPAR YHWPAR NHGT")
    canopy.update(rwidth=eco("RWDTH"), rhght=eco("RHGHT"))

    return {
        "ipplnt": ipplnt(ecotype, species, crop=crop),
        "incomp": composition,
        "grow": grow,
        "demand": demand,
        "photo": photo,
        "pods": pods,
        "podcomp": spe("RCH2O RLIP RLIG ROA RMIN PROMIN PROMAX THETA PLIGSD POASD PMINSD"),
        "poddet": spe("DWC PR1DET PR2DET XP1DET XP2DET TB TO1 TO2 TM"),
        "nfix": nfix,
        "nuptak": spe("RTNO3 RTNH4"),
        "roots": spe("RTDEPI RFAC1 RTSEN RLDSM RTSDF XRTFAC YRTFAC PORMIN RTEXF RTWTMIN"),
        "canopy": canopy,
        "veggr": spe("PROLFI PROLFG PROSTI PROSTG PRORTI PRORTG CMOBMX CADSTF NSTFAC ATOP"),
        "senes": spe("PORPT SENRTE SENRT2 SENDAY ICMP TCMP XSTAGE XSENMX SENPOR SENMAX"),
    }


def incomp(values: dict[str, float], frlf: float, frrt: float, frstm: float) -> dict[str, float]:
    """Calculate the SEASINIT costs of growth, in g CH₂O per g tissue, as in INCOMP."""

    # These REAL products and sums set the carbon cost of every subsequent day's growth.
    def tissue_cost(organ: str) -> float:
        cost = single(values["plip" + organ] * values["rlip"])
        cost = single(cost + single(values["plig" + organ] * values["rlig"]))
        cost = single(cost + single(values["poa" + organ] * values["roa"]))
        cost = single(cost + single(values["pmin" + organ] * values["rmin"]))
        return single(cost + single(values["pcar" + organ] * values["rch2o"]))

    agrlf = tissue_cost("lf")
    agrstm = tissue_cost("st")
    agrrt = tissue_cost("rt")
    agrnod = tissue_cost("no")

    frlf, frrt, frstm = single(frlf), single(frrt), single(frstm)
    agrvg = single(single(agrlf * frlf) + single(agrrt * frrt))
    agrvg = single(agrvg + single(agrstm * frstm))
    protein = single(single(frlf * values["prolfi"]) + single(frrt * values["prorti"]))
    protein = single(protein + single(frstm * values["prosti"]))
    agrvg2 = single(agrvg + single(protein * values["rno3c"]))

    agrsh1 = tissue_cost("sh")
    agrsh2 = single(agrsh1 + single(values["proshi"] * values["rno3c"]))

    sdpror = single(
        single(values["sdpro"] - values["sdpros"]) / single(values["sdlip"] + values["pcarsd"])
    )
    agrsd1 = single(
        single(values["pminsd"] * values["rmin"]) + single(values["pligsd"] * values["rlig"])
    )
    agrsd1 = single(agrsd1 + single(values["poasd"] * values["roa"]))
    reserves = single(
        single(values["sdlip"] * values["rlip"]) + single(values["pcarsd"] * values["rch2o"])
    )
    agrsd1 = single(agrsd1 + single(reserves * single(1.0 - sdpror)))
    agrsd2 = single(agrsd1 + single(values["sdpro"] * values["rno3c"]))
    return {
        "agrlf": agrlf,
        "agrnod": agrnod,
        "agrrt": agrrt,
        "agrsd1": agrsd1,
        "agrsd2": agrsd2,
        "agrsh1": agrsh1,
        "agrsh2": agrsh2,
        "agrstm": agrstm,
        "agrvg": agrvg,
        "agrvg2": agrvg2,
        "sdpror": sdpror,
    }
