"""CERES-IXIM maize (MZIXM), sharing the CERES driver, root growth, pests and outputs.

The IXIM routines in DSSAT-CSM 4.8.6.4 calculate leaf expansion and senescence by
leaf number, sunlit and shaded photosynthesis by hour, growth and maintenance respiration,
and kernel set from ear growth. The genotype files must all be those of IXIM.
The example uses the corrected ecotype file bundled in the IDE. The stock decimal PEAR
cannot be read by the overlapping CDAY integer field in MZ_IX_PHENOL.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

cultivar = Cultivar.from_cul("MZIXM048.CUL", "IB0035")
result = simulate(
    Experiment.from_filex("UFGA8201.MZX"), 1, model="MZIXM",
    soil=Soil.from_sol("MZ.SOL", "IBMZ910014"),
    weather=Weather.from_wth("UFGA8201.WTH"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("MZIXM048.ECO", cultivar.eco),
    species=Species.from_spe("MZIXM048.SPE"),
)
print(f"Grain yield {result.summary['HWAM']:.0f} kg/ha")
```
"""

from cropsimpy.core.fortran import as_written
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.mzcer.init import Inputs
from cropsimpy.crops.mzcer.state import State
from cropsimpy.io.genotype_table import real

_LEAF_ARRAYS = [
    "apk",
    "asat",
    "assat",
    "cvty",
    "cvxty",
    "gla",
    "insl",
    "intslp",
    "kk",
    "la",
    "lad",
    "lap",
    "leafng",
    "leafns",
    "leaftt",
    "leaftt_leafarea",
    "leafwt",
    "leafwtg",
    "leafwtgy",
    "lfan",
    "lfcn",
    "lfcn_leafarea",
    "lfl",
    "lfwt_leafarea",
    "lfwtd",
    "lsla",
    "parsh",
    "parsun",
    "pgsh",
    "pgsl",
    "plaish",
    "plaisl",
    "sen",
    "ssla",
    "xzero",
    "xzeros",
    "yx",
]


def leaf_parameters(coefficients: dict[str, float]) -> tuple[int, float, float]:
    """IPVAR defaults and OPTEMPY2K format 1801, before MZ_IX_GROSUB."""
    p1, phint = f(coefficients["P1"]), f(coefficients["PHINT"])
    lfn = int(f(f(f(f(f(1.4) * p1) / f(0.5 * phint)) + f(10.55)) - f(f(0.0216) * p1)))
    ax = f(coefficients.get("AX", 0.0))
    lx = f(coefficients.get("ALL", 0.0))
    if ax == 0.0:
        ax = f(1000.0 * exp_real(f(-f(1.17) + f(f(0.047) * lfn))))
    if lx == 0.0:
        lx = f(f(1.1138) * ax)
    return lfn, f(as_written(ax, 1)), f(as_written(lx, 1))


def init_ixim(s: State, inputs: Inputs) -> None:
    """Read the additional cultivar, ecotype and species fields of IXIM."""
    s.lfn, s.ax, s.lx = leaf_parameters(inputs.cultivar.coefficients)
    s.azir = f(as_written(inputs.plrd, 2))
    eco = inputs.ecotype
    if not {"PSTM", "PEAR"} <= eco.coefficients.keys():
        raise ValueError("MZIXM requires the IXIM ecotype coefficients PSTM and PEAR")
    s.pstm = f(eco.coefficients["PSTM"])
    s.pear = f(eco.coefficients["PEAR"])
    # MZ_IX_PHENOL formats 3100, F5.0 and I5 overlap. A decimal PEAR is
    # valid under F5.2 but makes DSSAT abort when it reads CDAY as I5.
    fields = getattr(eco, "_ixim_fields", None)
    if fields is not None:
        temp, days = fields
        s.tsen = f(real(temp)) if temp.strip() else 6.0
        try:
            s.cday = int(days.replace(" ", "")) if days.strip() else 15
            if s.cday < 0:
                s.cday = 15
            if s.tsen < 1.0e-6:
                s.tsen = 6.0
        except ValueError:
            raise ValueError(
                f"MZ_IX_PHENOL: invalid integer CDAY at columns 86-90 of {eco.id}: {days!r}. "
                "The MZIXM048.ECO PEAR field must also be readable with I5."
            ) from None
    else:
        s.tsen = f(eco.coefficients.get("TSEN", s.pstm))
        s.cday = int(eco.coefficients.get("CDAY", round(100 * s.pear)))
    s.tmnco = s.tmnc
    # SALB is a saved local in MZ_IX_GROSUB, never assigned from the soil.
    s.salb = 0.0
    species = inputs.species.coefficients
    for key in [
        "ASMAX",
        "XC",
        "CANH",
        "A3",
        "A4",
        "AK",
        "YK",
        "YLL",
        "SLAX",
        "SLAMX",
        "SLAMN",
        "ASGDD",
        "BSGDD",
        "RES30C",
        "R30C2",
    ]:
        setattr(s, key.lower(), f(species[key][0]))
    for part in ("LF", "ST", "RT", "EA", "SD"):
        for compound in ("PCAR", "PPRO", "PLIP", "PLIG", "POA", "PMIN"):
            key = compound + part
            source = "IXIM_" + key if compound == "PLIG" else key
            setattr(s, key.lower(), f(species[source][0]))
    for name in _LEAF_ARRAYS:
        setattr(s, name, [0.0] * 51)
