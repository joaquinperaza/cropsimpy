"""Texture class of a soil layer and the residual water content that goes with it.

Fortran source: ``Soil/SoilUtilities/TextureClass.for`` (``TEXTURECLASS``) and the residual
water content of ``calBrokCryPara`` in ``Soil/SoilWater/RETC_VG.for``.
"""

from cropsimpy.core.fortran import single

# Ratio of the residual water content to the lower limit, by texture class.
_WCR_WCPWP = {
    "Sand": 0.606,
    "LoamySand": 0.636,
    "SandyLoam": 0.4316,
    "Loam": 0.2308,
    "SiltyLoam": 0.1128,
    "SandClayLoam": 0.459,
    "ClayLoam": 0.3807,
    "SiltClayLoam": 0.1923,
    "SandyClay": 0.4561,
    "SiltyClay": 0.224,
    "Clay": 0.3309,
}


def textureclass(clay: float, sand: float, silt: float) -> tuple[str, bool]:
    """Return the USDA texture class of a soil and whether it counts as coarse."""
    # In REAL: a soil on the border of two classes takes the one DSSAT-CSM gives it
    clay15 = single(silt + single(1.5 * clay))
    clay20 = single(silt + single(2.0 * clay))
    if sand >= 85.0 and clay15 <= 15.0:
        return "Sand", True
    if (sand >= 85.0 and sand < 90.0 and clay15 >= 15.0) or (
        sand >= 70.0 and sand < 85.0 and clay20 <= 30.0
    ):
        return "LoamySand", True
    if (clay <= 20.0 and sand >= 52.0 and clay20 > 30.0) or (
        clay < 7.0 and silt < 50.0 and sand > 43.0 and sand < 52.0
    ):
        return "SandyLoam", True
    if (
        clay >= 7.0
        and clay <= 27.0
        and silt >= 28.0
        and silt < 50.0
        and sand >= 23.0
        and sand < 52.0
    ):
        return "Loam", False
    if (silt >= 50.0 and silt <= 88.0 and clay >= 12.0 and clay <= 27.0) or (
        silt >= 50.0 and silt < 80.0 and clay >= 0.0 and clay < 12.0
    ):
        return "SiltyLoam", False
    if silt >= 80.0 and clay < 12.0:
        return "Silt", False
    if clay >= 20.0 and clay < 35.0 and silt >= 0.0 and silt < 28.0 and sand >= 45.0:
        return "SandClayLoam", False
    if clay >= 27.0 and clay < 40.0 and sand >= 20.0 and sand < 45.0:
        return "ClayLoam", False
    if clay >= 27.0 and clay < 40.0 and sand >= 0.0 and sand < 20.0:
        return "SiltClayLoam", False
    if clay >= 35.0 and sand >= 45.0:
        return "SandyClay", False
    if clay >= 40.0 and silt >= 40.0:
        return "SiltyClay", False
    if clay >= 40.0 and sand < 45.0 and silt < 40.0:
        return "Clay", False
    raise ValueError(f"unknown soil texture: clay {clay}, silt {silt}, sand {sand}")


def residual_water(texture: str, ll: float) -> float:
    """Return the residual water content of a layer (``wcr`` of ``calBrokCryPara``)."""
    return _WCR_WCPWP.get(texture, 0.3) * ll
