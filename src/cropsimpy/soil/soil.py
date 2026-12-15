"""The soil profile: its description, its surface properties and its layers.

The classes hold one profile of a DSSAT soil file (``.SOL``). Field names are the DSSAT header
codes in lowercase (they are described in ``Data/SOIL.CDE`` of DSSAT-CSM) and a value that is
missing in the file (``-99``) is ``None``.
"""

from dataclasses import dataclass, field
from os import PathLike

from cropsimpy.io.serialization import JsonMixin


@dataclass
class SoilLayer(JsonMixin):
    """One layer of a soil profile."""

    slb: float  # depth of the layer's base, cm
    slmh: str | None = None  # master horizon
    slll: float | None = None  # lower limit of plant-extractable water, cm3/cm3
    sdul: float | None = None  # drained upper limit, cm3/cm3
    ssat: float | None = None  # saturation, cm3/cm3
    srgf: float | None = None  # root growth factor, 0 to 1
    ssks: float | None = None  # saturated hydraulic conductivity, cm/h
    sbdm: float | None = None  # bulk density, g/cm3
    sloc: float | None = None  # organic carbon, %
    slcl: float | None = None  # clay (< 0.002 mm), %
    slsi: float | None = None  # silt (0.002 to 0.05 mm), %
    slcf: float | None = None  # coarse fraction (> 2 mm), %
    slni: float | None = None  # total nitrogen, %
    slhw: float | None = None  # pH in water
    slhb: float | None = None  # pH in buffer
    scec: float | None = None  # cation exchange capacity, cmol/kg
    sadc: float | None = None  # anion adsorption coefficient, cm3 (H2O)/g (soil)
    # Second tier of layer data
    slpx: float | None = None  # extractable phosphorus, mg/kg
    slpt: float | None = None  # total phosphorus, mg/kg
    slpo: float | None = None  # organic phosphorus, mg/kg
    caco3: float | None = None  # CaCO3 content, g/kg
    slal: float | None = None  # aluminum
    slfe: float | None = None  # iron
    slmn: float | None = None  # manganese
    slbs: float | None = None  # base saturation, cmol/kg
    slpa: float | None = None  # phosphorus isotherm A, mmol/kg
    slpb: float | None = None  # phosphorus isotherm B, mmol/l
    slke: float | None = None  # exchangeable potassium, cmol/kg
    slmg: float | None = None  # magnesium, cmol/kg
    slna: float | None = None  # sodium, cmol/kg
    slsu: float | None = None  # sulphur
    slec: float | None = None  # electric conductivity, siemens
    slca: float | None = None  # exchangeable calcium, cmol/kg
    # Third tier of layer data: the water retention curve (Van Genuchten)
    alfvg: float | None = None  # parameter alpha, 1/cm
    mvg: float | None = None  # parameter m
    nvg: float | None = None  # parameter n
    wcres: float | None = None  # residual water content, cm3/cm3


@dataclass
class Soil(JsonMixin):
    """A soil profile.

    Examples:
        Read a profile from a soil file that holds many, and work out how much water it can
        hold for the crop. Press **Run**: the code runs in your browser.

        ```pyrun
        from cropsimpy.soil import Soil

        soil = Soil.from_sol("SOIL.SOL", "IBWH980018")
        print(f"{soil.id}: {soil.description}, {soil.depth:.0f} cm deep")

        print(" Base  Lower  Upper   Sat.   Bulk  Available")
        print("   cm  limit  limit         dens.   water mm")
        top = 0.0
        total = 0.0
        for layer in soil.layers:
            available = (layer.sdul - layer.slll) * (layer.slb - top) * 10.0
            total += available
            print(
                f"{layer.slb:5.0f} {layer.slll:6.3f} {layer.sdul:6.3f} {layer.ssat:6.3f}"
                f" {layer.sbdm:6.2f} {available:10.1f}"
            )
            top = layer.slb
        print(f"Plant-available water in the profile: {total:.0f} mm")
        ```
    """

    id: str  # the 10-character profile id, e.g. "IBWH980018"
    source: str | None = None  # source of the data
    texture: str | None = None  # texture class code
    depth: float | None = None  # depth of the profile, cm
    description: str = ""  # name of the soil
    site: str | None = None
    country: str | None = None
    lat: float | None = None  # latitude, decimal degrees
    long: float | None = None  # longitude, decimal degrees
    family: str | None = None  # "SCS FAMILY": the taxonomic family
    scom: str | None = None  # moist color, Munsell hue
    salb: float | None = None  # albedo, fraction
    slu1: float | None = None  # stage 1 evaporation limit, mm
    sldr: float | None = None  # drainage rate, fraction/day
    slro: float | None = None  # runoff curve number (SCS)
    slnf: float | None = None  # mineralization factor, 0 to 1
    slpf: float | None = None  # soil fertility factor, 0 to 1
    smhb: str | None = None  # method code: pH in buffer
    smpx: str | None = None  # method code: extractable phosphorus
    smke: str | None = None  # method code: exchangeable potassium
    layers: list[SoilLayer] = field(default_factory=list)

    @classmethod
    def from_sol(cls, path: str | PathLike[str], soil_id: str) -> "Soil":
        """Read the profile ``soil_id`` from a DSSAT soil file; ``KeyError`` if it is absent."""
        from cropsimpy.io.sol import read_sol  # not at the top: that module imports this one

        return read_sol(path, soil_id)

    def to_sol(self, path: str | PathLike[str] | None = None) -> str:
        """Return the profile as a block of a DSSAT soil file, and write it to ``path`` if given."""
        from cropsimpy.io.sol import write_sol  # not at the top: that module imports this one

        return write_sol(self, path)
