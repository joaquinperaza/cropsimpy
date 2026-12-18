"""Crop codes of DSSAT-CSM and the crops of each crop model.

From ``Data/SIMULATION.CDE`` (the crops assigned to each model), ``Data/DETAIL.CDE`` (the crop
names that ``GET_CROPD`` returns) and ``Data/DSSATPRO.L48`` (the model that simulates a crop when
the experiment names none). This module imports nothing, so every package can use it.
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
