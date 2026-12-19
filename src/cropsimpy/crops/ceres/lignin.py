"""Lignin fractions of the plant parts of the CERES crops (``SenLig_Ceres``).

The crop models ask for the lignin of the parts they shed (``MZ_GROSUB`` and ``SG_GROSUB``
for leaves and roots) and ``HRes_Ceres`` for all five, for the residues left at harvest. The
fractions come from the section ``*PLANT COMPOSITION VALUES`` of the species file; a part
without a positive value there takes a default, and DSSAT-CSM notes it in ``INFO.OUT`` once
per crop in a session ("Default values used for plant lignin fractions."). ``MZCER048.SPE``
has the section; ``SGCER048.SPE`` has none, so sorghum runs on the defaults.

``SenLig_Ceres`` saves its variables between the runs of a session: `SenLig` holds them.

- It reads the species file only when the crop differs from that of its last call
  (``PREV_CROP``). A run of the same crop keeps the fractions read before, also when its
  species file is another one (two models of one crop in a session).
- It lists the crops already noted in a string (``MissingCrops``) and looks for the crop code
  in it with ``INDEX``: a code that straddles two entries ("GM" in "SGMZ") counts as noted.

Fortran source: ``Plant/CERES-SharedFiles/SLigCeres.for``.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from cropsimpy.core.fortran import single
from cropsimpy.core.messages import info

# The plant parts, by the label of their row in the species file: leaf, stem, root, shell, seed
PARTS = ("PLIGLF", "PLIGST", "PLIGRT", "PLIGSH", "PLIGSD")
# PLIGxx_default
DEFAULTS = {"PLIGLF": 0.070, "PLIGST": 0.070, "PLIGRT": 0.070, "PLIGSH": 0.280, "PLIGSD": 0.020}
_NOTE = "Default values used for plant lignin fractions."


def _not_read() -> dict[str, float]:
    return dict.fromkeys(PARTS, -99.0)


@dataclass
class SenLig:
    """What ``SenLig_Ceres`` keeps from one run of a session to the next (its ``SAVE``)."""

    prev_crop: str = "xx"  # Crop of the last call (PREV_CROP)
    file: dict[str, float] = field(default_factory=_not_read)  # PLIGxx_file; -99 if not given
    missing_crops: str = ""  # Crops whose note was written, the last one first (MissingCrops)


def senlig_ceres(
    memory: SenLig, crop: str, species: Mapping[str, Sequence[float]], *wanted: str
) -> dict[str, float]:
    """Return the lignin fractions of the plant parts in ``wanted`` (``SenLig_Ceres``).

    ``species`` holds the coefficients of the species file of the run
    (`cropsimpy.crops.genotype.Species.coefficients`) and ``wanted`` the labels of the parts
    (`PARTS`), which are the optional arguments present in the Fortran call. The values are
    Fortran ``REAL``. A fallow (``crop`` FA) gets none.
    """
    if crop == "FA":
        return {}

    # The first call for this crop reads the species file.
    if crop != memory.prev_crop:
        memory.file = _not_read()
        for label in PARTS:
            values = species.get(label)
            value = values[0] if values else -99.0
            if value > 0.0:
                memory.file[label] = single(value)
        memory.prev_crop = crop

    # Assign requested values
    lignin = {}
    missing = False
    for label in wanted:
        if memory.file[label] > 0.0:
            lignin[label] = memory.file[label]
        else:
            lignin[label] = single(DEFAULTS[label])
            missing = True

    # Write the message only once per crop. MissingCrops is CHARACTER*78.
    if missing and crop not in memory.missing_crops:
        memory.missing_crops = (crop + memory.missing_crops)[:78]
        info("SENLIG", [_NOTE])
    return lignin
