"""Time thresholds, daylength and temperature responses for CROPGRO.

Fortran sources: `Plant/CROPGRO/Ipphenol.for` (IPPHENOL), `InputModule/optempy2k.for`
(formats 70–73 and 1500 of the temporary input file).
"""

from dataclasses import dataclass

from cropsimpy.core.fortran import as_written, one_based, single
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species


@dataclass
class PhenologyParameters:
    """Inputs to PHENOL for one run. Phase and temperature arrays start at index 1."""

    crop: str
    plme: str
    sdepth: float
    sdage: float
    atemp: float
    evmodc: float
    trifol: float
    optbi: float
    slobi: float
    thvar: float
    csdvar: float
    cldvar: float
    csdvrr: float
    cldvrr: float
    phthrs: list[float]
    nprior: list[int]
    dltyp: list[str]
    ctmp: list[str]
    tselc: list[int]
    wsenp: list[float]
    nsenp: list[float]
    psenp: list[float]
    tb: list[float]
    to1: list[float]
    to2: list[float]
    tm: list[float]


def ipphenol(
    cultivar: Cultivar,
    ecotype: Ecotype,
    species: Species,
    *,
    sdepth: float,
    crop: str = "SB",
    plme: str = "S",
    sdage: float = -99.0,
    atemp: float = -99.0,
) -> PhenologyParameters:
    """Initialize CROPGRO development from the genotype and planting details.

    The cultivar and planting data pass through the input module's formatted file.
    The crop reads the ecotype and species directly. Depth is in cm, seedling age
    in days, and transplant temperature in degrees Celsius.
    """
    if not 0.0 < sdepth <= 100.0:
        raise ValueError("CROPGRO planting depth must be in (0, 100] cm")

    # IPPHENOL reads REALs. Keep its single-precision intermediates, since a difference
    # in the last bit of a threshold can change the day a stage is reached.
    def cul(code: str, decimals: int = 2) -> float:
        return single(as_written(cultivar.coefficients[code], decimals))

    eco = {code: single(value) for code, value in ecotype.coefficients.items()}
    spe = species.coefficients
    phthrs = [0.0] * 21
    csdvar = cul("CSDL")
    ppsen = cul("PPSEN", 3)
    ph2t5 = cul("EM-FL")
    phthrs[6] = cul("FL-SH")
    phthrs[8] = cul("FL-SD")
    phthrs[10] = cul("SD-PM")
    phthrs[13] = cul("FL-LF")

    thvar = eco["THVAR"]
    phthrs[1] = eco["PL-EM"]
    phthrs[2] = eco["EM-V1"]
    phthrs[3] = eco["V1-JU"]
    phthrs[4] = eco["JU-R0"]
    phthrs[11] = eco["R7-R8"]
    phthrs[12] = eco["FL-VS"]
    phthrs[5] = max(0.0, single(single(ph2t5 - phthrs[3]) - phthrs[4]))
    offset = single(single(phthrs[8] - phthrs[6]) * eco["PM06"])
    phthrs[7] = single(phthrs[6] + max(0.0, offset))
    phthrs[9] = max(0.0, single(phthrs[10] * eco["PM09"]))

    if ppsen >= 0.0:
        slope = max(ppsen, single(0.000001))
    else:
        slope = min(ppsen, single(-0.000001))
    cldvar = single(csdvar + single(single(1.0 - thvar) / slope))

    return PhenologyParameters(
        crop=crop,
        plme=plme,
        sdepth=single(as_written(sdepth, 1)),
        sdage=single(as_written(sdage, 0)),
        atemp=single(as_written(atemp, 1)),
        evmodc=single(spe["EVMODC"][0]),
        trifol=eco["TRIFL"],
        optbi=eco["OPTBI"],
        slobi=eco["SLOBI"],
        thvar=thvar,
        csdvar=csdvar,
        cldvar=cldvar,
        csdvrr=single(csdvar - eco["R1PPO"]),
        cldvrr=single(cldvar - eco["R1PPO"]),
        phthrs=phthrs,
        nprior=one_based(map(int, spe["NPRIOR"]), fill=0, size=20),
        dltyp=one_based(species.selectors["DLTYP"], fill="", size=20),
        ctmp=one_based(species.selectors["CTMP"], fill="", size=20),
        tselc=one_based(map(int, spe["TSELC"]), fill=0, size=20),
        wsenp=one_based(map(single, spe["WSENP"]), size=20),
        nsenp=one_based(map(single, spe["NSENP"]), size=20),
        psenp=one_based(map(single, spe["PSENP"]), size=20),
        tb=one_based(map(single, spe["TB"]), size=5),
        to1=one_based(map(single, spe["TO1"]), size=5),
        to2=one_based(map(single, spe["TO2"]), size=5),
        tm=one_based(map(single, spe["TM"]), size=5),
    )
