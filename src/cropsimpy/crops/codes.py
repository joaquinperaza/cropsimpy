"""Crop codes of DSSAT-CSM and the crops of each crop model.

From ``Data/SIMULATION.CDE`` (the crops assigned to each model), ``Data/DETAIL.CDE`` (the crop
names that ``GET_CROPD`` returns) and ``Data/DSSATPRO.L48`` (the model that simulates a crop when
the experiment names none). `DSSAT_MODEL_CROPS` and `DSSAT_DEFAULT_MODELS` are DSSAT-CSM's
registry, whole; `PORTED_MODEL_CROPS` is what cropsimpy simulates. This module imports nothing,
so every package can use it.
"""

# The crops that SIMULATION.CDE assigns to CROPGRO (CRGRO), fallow apart. Napier grass (NP) and
# pea (PE) are assigned and have no species file in version 4.8.6.4.
CRGRO_CROPS = (
    "SB", "CN", "AM", "BC", "BG", "BH", "BN", "BR", "CB", "CH", "CI", "CO", "CP", "FB", "FX",
    "GB", "GY", "HM", "LT", "NP", "PE", "PN", "PP", "PR", "QU", "SF", "SR", "SU", "TM", "VB",
)  # fmt: skip
# The crops that DSSATPRO.L48 gives to the FORAGE model (PRFRM) when the experiment names no
# model. Bahia and brachiaria run on CROPGRO only when the experiment asks for it (SMODEL).
FORAGE_DEFAULT_CROPS = ("AL", "BH", "BM", "BR", "GG", "PO")

# DSSAT-CSM's registry of crop models: the crops that each model simulates, from the section
# "*Simulation/Crop Models" of SIMULATION.CDE, which ValidModel reads (the fallow that it
# assigns to CRGRO apart). It says what DSSAT accepts, not what cropsimpy has ported.
DSSAT_MODEL_CROPS = {
    "BSCER": ("BS",),
    "CRGRO": CRGRO_CROPS,
    "CSCAS": ("CS",),
    "CSCER": ("BA", "RY", "WH"),
    "CSCRP": ("BA", "WH"),
    "CSYCA": ("CS",),
    "MLCER": ("ML",),
    "MZCER": ("MZ",),
    "MZIXM": ("MZ",),
    "PIALO": ("PI",),
    "PRFRM": ("PO", "BM", "BR", "BH", "AL", "GG"),
    "PTSUB": ("PT",),
    "RICER": ("RI",),
    "SCCAN": ("SC",),
    "SCCSP": ("SC",),
    "SCSAM": ("SC",),
    "SGCER": ("SG",),
    "SUOIL": ("SU",),
    "SWCER": ("SW",),
    "TFAPS": ("TF",),
    "TFCER": ("TF",),
    "TNARO": ("TN",),
    "TRARO": ("TR",),
    "WHAPS": ("WH",),
}
# The model that simulates each crop when neither the experiment nor the caller names a valid
# one: the lines "M" + crop code of DSSATPRO.L48 (MODEL_NAME). Every crop of the registry has
# one.
DSSAT_DEFAULT_MODELS = {
    **dict.fromkeys(CRGRO_CROPS, "CRGRO"),
    **dict.fromkeys(FORAGE_DEFAULT_CROPS, "PRFRM"),
    "BA": "CSCER",
    "BS": "BSCER",
    "CS": "CSYCA",
    "ML": "MLCER",
    "MZ": "MZCER",
    "PI": "PIALO",
    "PT": "PTSUB",
    "RI": "RICER",
    "RY": "CSCER",
    "SC": "SCCAN",
    "SG": "SGCER",
    "SW": "SWCER",
    "TF": "TFAPS",
    "TN": "TNARO",
    "TR": "TRARO",
    "WH": "CSCER",
}
# The models that cropsimpy has ported, each with the crops validated on it. A crop PR adds its
# model here and nowhere else: `cropsimpy.crops.plant.crop_model` refuses a valid pair that is
# not listed, and `cropsimpy.core.precision` runs the soil of every listed crop in REAL.
PORTED_MODEL_CROPS = {
    "SGCER": ("SG",),
    "RICER": ("RI",),
    "WHAPS": ("WH",),
    "CSCER": ("WH", "BA"),
    "CSCRP": ("WH", "BA"),
    "MZCER": ("MZ",),
    "MZIXM": ("MZ",),
    "SWCER": ("SW",),
    "PTSUB": ("PT",),
    "CRGRO": CRGRO_CROPS,
}

# The models without an ecotype file: Data/Genotype has a .CUL and no .ECO for them, and the
# cultivars of some name an ecotype (IB0001 in RICER048.CUL) that no file defines.
MODELS_WITHOUT_ECOTYPE = ("PIALO", "RICER", "TFCER", "TNARO", "TRARO")


def crop_is_ported(crop: str) -> bool:
    """Whether a ported model simulates the crop."""
    return any(crop in crops for crops in PORTED_MODEL_CROPS.values())


def genotype_model(code: str) -> str | None:
    """Return the model that reads a genotype file, from the five letters that name it.

    The cultivar, ecotype and species files are named with the crop code and the last three
    letters of the model (``SGCER048.CUL``, ``WHCRP048.ECO`` for wheat on ``CSCRP``); their
    title line names either that code or the model (``CRGRO048``). ``None`` if no model of the
    registry matches.
    """
    code = code.upper()[:5]
    if code in DSSAT_MODEL_CROPS:
        return code
    for model, crops in DSSAT_MODEL_CROPS.items():
        if model[2:] == code[2:] and code[:2] in crops:
            return model
    return None


# The crops for which IPSIM keeps the symbiosis switch of the experiment (the others get N)
NFIX_CROPS = (
    "BN", "SB", "PN", "PE", "CH", "PP", "GY", "VB", "CP", "CB", "FB", "GB", "LT", "AL", "CV", "BG",
)  # fmt: skip
# Crop names, from DETAIL.CDE (GET_CROPD)
CROP_NAMES = {
    "AL": "Alfalfa",
    "AM": "Amaranth",
    "BA": "Barley",
    "BC": "Carinata",
    "BG": "Bambara groundnut",
    "BH": "Bahia grass",
    "BM": "Bermudagrass",
    "BN": "Dry bean",
    "BR": "Brachiaria",
    "BS": "Sugar beet",
    "CB": "Cabbage",
    "CH": "Chickpea",
    "CI": "Chia",
    "CN": "Canola",
    "CO": "Cotton",
    "CP": "Cowpea",
    "CS": "Cassava",
    "FA": "Fallow",
    "FB": "Faba bean",
    "FX": "Flax",
    "GB": "Green bean",
    "GG": "Guinea grass",
    "GY": "Guar",
    "HM": "Hemp",
    "LT": "Lentil",
    "ML": "Pearl millet",
    "MZ": "Maize",
    "NP": "Napier grass",
    "PE": "Pea",
    "PI": "Pineapple",
    "PN": "Peanut",
    "PO": "Perennial peanut",
    "PP": "Pigeon pea",
    "PR": "Bell pepper",
    "PT": "Potato",
    "QU": "Quinoa",
    "RI": "Rice",
    "RY": "Rye",
    "SB": "Soybean",
    "SC": "Sugarcane",
    "SF": "Safflower",
    "SG": "Sorghum",
    "SR": "Strawberry",
    "SS": "Sesame",
    "SU": "Sunflower",
    "SW": "Sweet corn",
    "TF": "Teff",
    "TM": "Tomato",
    "TN": "Tanier",
    "TR": "Taro",
    "VB": "Velvet bean",
    "WH": "Wheat",
}
