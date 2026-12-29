"""State of the CERES-Maize model.

In the Fortran code every routine keeps its own saved variables and exchanges the others with
``MZ_CERES`` through its arguments. `State` holds them all: the attribute names are the Fortran
names in lowercase, and arrays keep their Fortran indices (a Fortran array declared ``X(20)``
is a list of 21 values whose index 0 is not used). Where two routines have unrelated variables
of the same name, the name of the routine is added (``dummy_phenol``).

Fortran source: the declarations of ``Plant/CERES-Maize/MZ_CERES.for``, ``MZ_PHENOL.for``,
``MZ_GROSUB.for``, ``MZ_ROOTS.for``, ``MZ_NFACTO.for``, ``MZ_NUPTAK.for``, ``MZ_OPGROW.for``,
``MZ_OPNIT.for`` and ``MZ_OPHARV.for``.
"""

from typing import TYPE_CHECKING, Any

from cropsimpy.core.fortran import NL

NOT_REACHED = 9999999  # Placeholder date of a stage that has not been reached.


def _names(text: str) -> list[str]:
    """Return the variable names listed in a text, separated by blanks."""
    return text.split()


# Coefficients of the genotype and values of the run, set by ``init``.
_COEFFICIENTS = _names(
    """
    p1 p2 p5 g2 g3 phint tbase topt ropt p2o djti gdde dsgft rue kcan tsen foz1 sfoz1 obase
    dsgt dget swcg parsr fslfw fslfn fslfp sdsz rsgr rsgrt carbot stmwte rtwte lfwte seedrve
    leafnoe plae tmnc tance rcnp rance ctcnp1 ctcnp2 pormin rwumx rlwr rwuep1 pliglf pligrt
    pltpop rowspc sdepth slpf
"""
)

# What the other modules tell the crop every day.
_ENVIRONMENT = _names("co2 dayl srad tmax tmin twilen snow eop trwup ozon7")

# Variables of MZ_CERES and saved variables of its routines.
_REALS = _names(
    """
    agefac aptnup arealf asgdd asmdot biomas bsgdd bwah canht canht_pot cannaa canwaa canwh
    carbo cnsd1 cnsd2 cpsd1 cpsd2 csd1 csd2 cumdep cumdtt cumdtteg cumleafsenes cumleafsenesy
    cumlfnsenes cumph depmax dtt dummy_grosub dummy_phenol ears earwt ep1 gnp gnup gpp gpsm
    grainn grf grnwt groear grogrn grolf grort grostm hi hip ipar kep kstres lai laidot lfwt
    lifac maxlai maxlai_opharv ndef3 nfac npool npool1 npool2 nsdr nsink nstres p3 p9 par pc
    pcarb pcngrn pcnl pcnrt pcnsd pcnst pcnveg pco2 pdtt pdwi pgrort pla plag plas podno podwt
    ppltd prft psker pstres1 pstres2 ptf ranc ratein rgfill rmnc rnlab rnout rootn rtdep rtwt
    rtwto satfac sdwt sdwtah seedfrac seedno seedrv senla sfac shelpc sind skerwt sla slan slfc
    slfn slfp slft slfw stem2ear stg2cls stmwt stmwto stover stovn stovwt sumdtt sumdtt_2 sumex
    sump sumrl swdf swfac swidot swmax swmin swsd tanc tavgd tcnp tempm tfac ti tlno tnlab
    topwt totnup trnu turfac vanc vegfrac vmnc vstage wlidot wridot wsidot wtco wtlf wtlo
    wtncan wtnlf wtnsd wtnst wtnup wtnveg wtso xanc xgnp xhlai xlai xlfwt xn xnf xnti xstage
    yield_ yieldb rlnew rnfac rnlf trldf cumsensurf cumsensoil cumsensurfn cumsensoiln
"""
)

_INTEGERS = _names(
    """
    cday cmat das emat icold icsdur idurp isdate l0 leafno ndas nlayr nwsd rstage yrdoy yrend
    yrplt yrsim
"""
)

# Variables with a value for each soil layer.
_LAYERS = _names(
    """
    dlayr ds dul ll sat shf kg2ppm sw nh4 no3 rlv esw rldf tss unh4 uno3 kuptake puptake
    fracrts ski_avail spi_avail
"""
)


class State:
    """All the variables of the model: coefficients, state, rates and work variables."""

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...

    def __init__(self) -> None:
        for name in _COEFFICIENTS + _ENVIRONMENT + _REALS:
            setattr(self, name, 0.0)
        for name in _INTEGERS:
            setattr(self, name, 0)
        self.crop = "  "
        self.iswwat = "N"
        self.iswnit = "N"
        self.iswpho = "N"
        self.iswpot = "N"
        self.iswdis = "N"
        self.istage = 7  # Growth stage: 7 sowing, 8 germination, 9 emergence, 1 to 6
        self.mdate = -99  # Maturity date
        self.yremrg = -99  # Emergence date
        self.cropstatus = -99  # How the crop ended: 1 matured, 12, 13, 32, 33 failed
        self.stgdoy: list[int] = [NOT_REACHED] * 21  # Dates of the growth stages
        self.harvfrac: list[float] = [0.0, 1.0, 0.0]  # Harvested: product and by-product
        self.prftc: list[float] = [0.0] * 5  # Temperature response of photosynthesis
        self.rgfil: list[float] = [0.0] * 5  # Temperature response of grain filling
        self.co2x: list[float] = [0.0] * 11  # CO2 concentrations of the response curve
        self.co2y: list[float] = [0.0] * 11  # Relative photosynthesis at those concentrations
        self.si1: list[float] = [0.0] * 7  # Mean stresses of each growth stage
        self.si2: list[float] = [0.0] * 7
        self.si3: list[float] = [0.0] * 7
        self.si4: list[float] = [0.0] * 7
        self.si5: list[float] = [0.0] * 7
        self.si6: list[float] = [0.0] * 7
        for name in _LAYERS:
            setattr(self, name, [0.0] * (NL + 1))
        # Senesced matter of the day: on the surface (index 0) and in each layer, kg/ha
        self.senesce_reswt: list[float] = [0.0] * (NL + 1)
        self.senesce_reslig: list[float] = [0.0] * (NL + 1)
        self.senesce_rese: list[float] = [0.0] * (NL + 1)  # Its nitrogen
        self.senesce_resp: list[float] = [0.0] * (NL + 1)  # Its phosphorus
        # Residues left at harvest
        self.harvres_reswt: list[float] = [0.0] * (NL + 1)
        self.harvres_reslig: list[float] = [0.0] * (NL + 1)
        self.harvres_rese: list[float] = [0.0] * (NL + 1)
        self.harvres_resp: list[float] = [0.0] * (NL + 1)  # Their phosphorus
        # The plant phosphorus model (P_Ceres, cropsimpy.crops.plantp.PCeres), set by Mzcer
        self.pceres: Any = None
        # SenLig_Ceres for the crop and the species of the run: called with the labels of plant
        # parts, it returns their lignin fractions (cropsimpy.crops.ceres.lignin), set by init
        self.senlig: Any = None
