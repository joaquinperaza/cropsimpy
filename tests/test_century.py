"""The CENTURY soil organic matter model (``MESOM = P``) against DSSAT-CSM v4.8.6.4.

The reference runs are DSSAT's examples that ask for CENTURY with the crops of cropsimpy, and
variants of the wheat of Kansas, the maize of Gainesville, the barley of Bruchsal and the maize
of Planaltina with ``MESOM = P``: each FileX in one session of mode ``A`` (every treatment one
after the other, so that what CENTURY keeps from one run to the next is carried as in DSSAT),
with the N balance, with the water balance alone, in potential production, with residues and
tillage, in a flooded field, with the daily files every five days, and the sequences of
``Sequence/QUKY110*.SQX`` (wheat, fallow and maize) and of a maize-fallow-maize rotation of
Gainesville with residues and tillage, and the seasonal runs of ``ClimateChange/CAPE840*.SNX``.
Every value of ``Summary.OUT``, every day and every column of the daily files kept
(``SOMLITC.OUT``, ``SOMLITN.OUT``, ``SoilOrg.OUT`` and the files of the crop and the soil that
CENTURY changes), the reports of the organic N and of the carbon, their seasonal summaries,
the pools of every layer (``SOMLIT1.OUT``) and the messages are compared at the precision
DSSAT printed. See the section "The CENTURY organic matter" of ``tests/data/README.md``.
"""

import gzip
import re
import tempfile
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, printed_tolerance
from test_forecast import _file_name

from cropsimpy.core.outputs import OUTPUT_FILES, dssat_outputs
from cropsimpy.core.session import Session, simulate_sequence, simulate_treatments
from cropsimpy.core.simulation import Land, SimulationResult
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import (
    read_balance_report,
    read_messages,
    read_out_text,
    read_summary_text,
)
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

GENOTYPES = {"WH": "WHCER048", "BA": "BACER048", "MZ": "MZCER048"}

# The daily files, the reports and the seasonal summaries that this test compares
DAILY = [
    "SOMLITC.OUT", "SOMLITN.OUT", "SoilOrg.OUT", "PlantGro.OUT", "SoilWat.OUT", "SoilNi.OUT",
    "Mulch.OUT", "GHG.OUT", "Methane.OUT", "MgmtOps.OUT",
]  # fmt: skip
REPORTS = ["SoilNoBal.OUT", "SoilCBal.OUT"]
SUMMARIES = ["SoilNBalSum.OUT", "SoilCBalSum.OUT"]
FILES = {*DAILY, *REPORTS, *SUMMARIES, "Summary.OUT", "SOMLIT1.OUT", "WARNING.OUT", "INFO.OUT"}

# The names of the files of a run with FNAME = Y: the experiment and these extensions
RENAMED = {
    "Summary.OUT": "OSU",
    "PlantGro.OUT": "OPG",
    "SoilNi.OUT": "OSN",
    "SOMLITC.OUT": "OLC",
    "SOMLITN.OUT": "OLN",
    "SoilOrg.OUT": "OSC",
}

# The balances are residuals of DSSAT's single-precision sums: zero but for their rounding.
# They are compared within these bounds (kg N/ha, kg C/ha), as in test_soil_outputs.py.
BALANCES = {"CBAL", "DAYBAL", "CUMBAL", "SNBAL", "OrgNBal", "InNBal"}
BOUND = {"SoilNoBal.OUT": 0.01, "SoilCBal.OUT": 0.05, "SoilNBalSum.OUT": 0.01,
         "SoilCBalSum.OUT": 0.05}  # fmt: skip
BALANCE_LINES = ("!     Final Balance", "!   Balance", "!   =")


def humus(run: int | None, *days: str) -> list[str]:
    """The days on which CO2END of GHG.OUT differs: the daily change of the carbon of the soil
    organic matter, in g/ha, which follows the last bit of a single-precision total of about
    80 000 kg/ha (see the README)."""
    prefix = f"run {run} " if run is not None else ""
    return [f"{prefix}{day} CO2END" for day in days]


@dataclass(frozen=True)
class Reference:
    """A reference folder: the runs of a FileX in one session, or a sequence."""

    folder: str
    filex: str
    weather: tuple[str, ...]
    soil_file: str
    sequence: bool = False
    # The treatments that DSSAT ran (mode C), or the treatment of the sequence; all of them by
    # default (mode A)
    treatments: tuple[int, ...] | None = None
    # The run and the first day on which the methane of a flooded field leaves DSSAT's (see
    # "Flooded fields and methane" in the README): the values of the methane module of that
    # run from that day on are not compared.
    methane_from: tuple[int, str] | None = field(default=None, hash=False, compare=False)

    @property
    def path(self) -> Path:
        return DATA / self.folder

    def __str__(self) -> str:
        return self.folder


KSAS = ("KSAS8101.WTH", "KSAS8201.WTH")
UFGA = ("UFGA8201.WTH", "ufga8201_seasons_n6/UFGA8301.WTH", "ufga8201_seasons_n6/UFGA8401.WTH")
QUKY = ("quky1101_century/QDKY1101.WTH.gz", "quky1101_century/QDKY1201.WTH.gz")

REFERENCES = [
    # The maize of Planaltina after a green manure, every treatment with CENTURY: maize after
    # the mucuna applied as residue, and the fallow.
    Reference("ebpl8501_century", "EBPL8501.MZX", ("EBCH8401.WTH", "EBCH8501.WTH"), "MZ.SOL"),
    # The six treatments of the wheat of Kansas with the N balance
    Reference("ksas8101_century", "KSAS8101.WHX", KSAS, "SOIL.SOL"),
    # Without the N balance, and in potential production (CENTURY does nothing)
    Reference("ksas8101_century_water", "KSAS8101.WHX", KSAS, "SOIL.SOL"),
    Reference("ksas8101_century_potential", "KSAS8101.WHX", KSAS, "SOIL.SOL"),
    # Tillage and residues applied on the surface and incorporated
    Reference("ksas8101_century_till", "KSAS8101.WHX", KSAS, "SOIL.SOL"),
    # A flooded field (treatment 3): CENTURY calls the methane module
    Reference(
        "ksas8101_century_flood", "KSAS8101.WHX", KSAS, "SOIL.SOL", methane_from=(3, "1981-312")
    ),
    # Treatment 3 with the daily files every five days, and the pools of every layer
    Reference("ksas8101_century_fropt5", "KSAS8101.WHX", KSAS, "SOIL.SOL", treatments=(3,)),
    # The maize of Gainesville and the barley of Bruchsal
    Reference("ufga8201_century", "UFGA8201.MZX", UFGA[:1], "MZ.SOL"),
    Reference("iebr8201_century", "IEBR8201.BAX", ("IEBR8201.WTH", "IEBR8301.WTH"), "IB.SOL"),
    # DSSAT's maize of Wa, Ghana, without the phosphorus that it asks for
    Reference(
        "ghwa0401_century",
        "GHWA0401.MZX",
        ("ghwa0401_century/GHWA0301.WTH.gz", "ghwa0401_century/GHWA0401.WTH.gz"),
        "GH.SOL",
    ),
    # Maize, a fallow with residues and tillage, maize, and the maize of the first year again
    Reference("ufga8201_century_sequence", "UFGA8201.SQX", UFGA, "MZ.SOL", sequence=True),
    # DSSAT's sequences of wheat, fallow and maize of Kingaroy, with the photosynthesis of the
    # fallow changed to C (see the README)
    *(
        Reference(
            f"quky110{n}_century",
            f"QUKY110{n}.SQX",
            QUKY,
            "quky1101_century/QU.SOL",
            sequence=True,
            treatments=(n,),
        )
        for n in (1, 2, 3)
    ),
]
BY_FOLDER = {reference.folder: reference for reference in REFERENCES}

# The values that do not agree with DSSAT at the printed precision, by reference and file:
# "run R YYYY-DDD CODE" ("YYYY-DDD CODE" in a sequence, whose runs are one table), "run R
# CODE" for Summary.OUT. See the section "The CENTURY organic matter" of the README.
KNOWN: dict[str, dict[str, list]] = {
    # Print ties of the integers of SOMLITC.OUT (NINT of single-precision sums), and the
    # water stress of the grain growth on a day of run 1 at a print tie (WSGD).
    "ebpl8501_century": {
        "SOMLITC.OUT": [
            "run 1 1985-143 CO2SC", "run 2 1985-133 CO2SC", "run 2 1985-145 CO2SC",
            "run 4 1985-154 CO2SC", "run 4 1985-171 S1CTD",
        ],
        "PlantGro.OUT": ["run 1 1985-047 WSGD"],
    },
    # Print ties of SOMLITC.OUT; the CO2 of the decomposition on day 20 of 1982 (CO2GED), when
    # the mineral N of the top layer (AMINRL, 0.1017 kg/ha) is just above the 0.1 kg/ha that
    # limits the immobilization, which multiplies a difference in its last digits by 60; and the
    # daily change of the carbon of the humus (CO2END, see humus).
    "ksas8101_century": {
        "SOMLITC.OUT": [
            "run 2 1982-095 MECTD", "run 2 1982-102 MEC2D", "run 3 1982-027 STC2D",
            "run 3 1982-053 LC2D", "run 3 1982-133 STC2D", "run 4 1982-115 S1C2D",
            "run 5 1982-095 MECTD", "run 5 1982-150 LC1D", "run 6 1982-027 STC2D",
            "run 6 1982-053 LC2D",
        ],
        "GHG.OUT": ["run 1 1982-020 CO2GED", "run 4 1982-020 CO2GED"]
        + humus(
            1,
            "1982-023", "1982-024", "1982-047", "1982-048", "1982-058", "1982-060", "1982-085",
            "1982-086", "1982-096", "1982-098", "1982-099", "1982-100", "1982-140", "1982-141",
            "1982-143", "1982-144", "1982-145", "1982-146",
        )
        + humus(2, "1982-057", "1982-058", "1982-118", "1982-119")
        + humus(
            3,
            "1982-035", "1982-036", "1982-093", "1982-094", "1982-095", "1982-096", "1982-108",
            "1982-109", "1982-114", "1982-115", "1982-116", "1982-117", "1982-118", "1982-120",
            "1982-121", "1982-122", "1982-126", "1982-128", "1982-132", "1982-133", "1982-148",
            "1982-149", "1982-153", "1982-154", "1982-170", "1982-171", "1982-173",
        )
        + humus(
            4,
            "1982-023", "1982-024", "1982-047", "1982-048", "1982-058", "1982-060", "1982-085",
            "1982-086", "1982-096", "1982-097", "1982-098", "1982-099", "1982-133", "1982-134",
            "1982-165", "1982-166",
        )
        + humus(5, "1982-057", "1982-058")
        + humus(
            6,
            "1982-035", "1982-036", "1982-093", "1982-094", "1982-095", "1982-096", "1982-103",
            "1982-104", "1982-107", "1982-108", "1982-154", "1982-155", "1982-169", "1982-170",
            "1982-174",
        ),
    },
    # A print tie of the metabolic litter C of layer 2 on day 84 of 1982, in every run (the six
    # runs do the same without the N balance).
    "ksas8101_century_water": {
        "SOMLITC.OUT": [
            "run 1 1982-084 MEC2D", "run 2 1982-084 MEC2D", "run 3 1982-084 MEC2D",
            "run 4 1982-084 MEC2D", "run 5 1982-084 MEC2D", "run 6 1982-084 MEC2D",
        ],
    },
    # Print ties of SOMLITC.OUT, SOMLITN.OUT and SoilOrg.OUT.
    "ksas8101_century_till": {
        "SOMLITC.OUT": [
            "run 2 1982-088 LC2D", "run 2 1982-130 SC0D", "run 3 1982-097 STC0D",
            "run 4 1982-103 CO2SC", "run 5 1982-088 LC2D", "run 6 1982-034 S1C3D",
        ],
        "SOMLITN.OUT": ["run 6 1981-335 SNS20D"],
        "SoilOrg.OUT": ["run 2 1982-130 SC0D"],
    },
    # The methane of the flooded run (CH4EM, see methane_from), print ties of SOMLITC.OUT, the
    # nitrate of the top layer of the flooded run in five days near the end of the flood (a
    # hundredth of kg/ha), and the CO2 of day 20 of 1982 (see ksas8101_century).
    "ksas8101_century_flood": {
        "Summary.OUT": ["run 3 CH4EM"],
        "SOMLITC.OUT": [
            "run 2 1982-095 MECTD", "run 2 1982-102 MEC2D", "run 4 1982-115 S1C2D",
            "run 5 1982-095 MECTD", "run 5 1982-150 LC1D", "run 6 1982-027 STC2D",
            "run 6 1982-053 LC2D",
        ],
        "SoilNi.OUT": [
            "run 3 1982-120 NI1D", "run 3 1982-123 NT1D", "run 3 1982-124 NI1D",
            "run 3 1982-124 NT1D", "run 3 1982-126 NI1D",
        ],
        "Methane.OUT": [
            "run 1 1982-020 CO2TD", "run 1 1982-020 CO2ED", "run 4 1982-020 CO2TD",
            "run 4 1982-020 CO2ED",
        ],
    },
    # Print ties of SOMLITC.OUT (those of run 3 of ksas8101_century).
    "ksas8101_century_fropt5": {
        # The lines of SOMLIT1.OUT with a value at a print tie of its two decimals
        "SOMLIT1.OUT": [
            559, 731, 883, 964, 1040, 1348, 1417, 1492, 1560, 1637, 1688, 2170, 2275, 2440, 2557,
            2740, 2769, 2885, 3069, 3272, 3362, 3364,
        ],
        "SOMLITC.OUT": ["run 1 1982-027 STC2D", "run 1 1982-053 LC2D", "run 1 1982-133 STC2D"],
    },
    # A print tie of SOMLITC.OUT.
    "ufga8201_century": {
        "SOMLITC.OUT": ["run 2 1982-107 CO2SC"],
    },
    # Print ties of SOMLITC.OUT, and the daily change of the carbon of the humus.
    "iebr8201_century": {
        "SOMLITC.OUT": ["run 1 1983-112 LC0D", "run 3 1983-038 LC3D"],
        "GHG.OUT": humus(1, "1983-036", "1983-037", "1983-102", "1983-103")
        + humus(2, "1983-069", "1983-070")
        + humus(
            3,
            "1983-034", "1983-035", "1983-097", "1983-099", "1983-118", "1983-119", "1983-120",
            "1983-121", "1983-123", "1983-124", "1983-131",
        )
        + humus(4, "1983-061", "1983-062"),
    },
    # Print ties of SOMLITC.OUT.
    "ghwa0401_century": {
        "SOMLITC.OUT": [
            "run 1 2004-062 S2CTD", "run 2 2004-104 S2C1D", "run 3 2004-104 S2C1D",
            "run 4 2003-307 MECTD", "run 4 2003-340 CO20C", "run 5 2004-243 LCTD",
            "run 6 2004-248 CO20C", "run 7 2004-009 CO20C", "run 7 2004-098 CO2SC",
            "run 7 2004-139 CO2SC", "run 7 2004-200 CO20C", "run 7 2004-273 CO2SC",
            "run 8 2004-102 LCTD", "run 8 2004-249 CO20C", "run 9 2003-359 MEC0D",
            "run 9 2004-222 SC3D",
        ],
    },
    # Print ties of SOMLITC.OUT and of the mulch.
    "ufga8201_century_sequence": {
        "SOMLITC.OUT": [
            "1983-155 LC1D", "1983-211 STCTD", "1983-229 LCTD", "1983-280 LC2D", "1983-309 CO2SC",
            "1983-324 STC0D", "1983-325 STC0D", "1983-326 STC0D", "1984-047 LC5+D",
            "1984-047 STC3D", "1984-080 CO2SC", "1984-100 CO2SC", "1984-107 CO2SC",
            "1984-130 CO2SC", "1984-153 CO2SC",
        ],
        "Mulch.OUT": ["1983-331 MWAD"],
    },
    # A print tie of SOMLITC.OUT.
    "quky1101_century": {
        "SOMLITC.OUT": ["2012-108 LC1D"],
    },
    # The water content of layer 3 is 0.190001 in DSSAT and 0.19 in cropsimpy on day 329 of
    # 2011, its lower limit (single against double precision, rounded to six decimals): DSSAT"s
    # wheat takes water from the layer on day 330, cropsimpy"s does not (the water stress of
    # that day). The wheat leaves 0.01% more residue on the surface at harvest in DSSAT (4098.08
    # kg/ha against 4097.65): the carbon of the surface pools in the fallow and the maize is at
    # a print tie of its integers on many days. The N mineralized and immobilized in the soil at
    # a print tie (NNMNC, NIMC) and the nitrate of the top layer on day 342 of 2011.
    "quky1102_century": {
        "SOMLITC.OUT": [
            "2011-238 S1CTD", "2011-278 MEC0D", "2011-333 LC0D", "2011-335 MEC0D", "2011-336 LC0D",
            "2011-337 MEC0D", "2011-337 STC0D", "2011-338 LC0D", "2011-340 SC0D", "2011-340 MEC0D",
            "2011-342 LC0D", "2011-342 STC0D", "2011-343 SC0D", "2011-344 SC0D", "2011-350 LC0D",
            "2011-351 SC0D", "2011-352 MEC0D", "2011-355 MEC0D", "2011-357 LC0D", "2011-360 LC0D",
            "2011-362 LC0D", "2011-363 LC0D", "2011-364 SC0D", "2011-364 LC0D", "2012-001 STC0D",
            "2012-004 MEC0D", "2012-005 SC0D", "2012-006 SC0D", "2012-012 SC0D", "2012-012 CO2SC",
            "2012-014 CO20C", "2012-017 S1C0D", "2012-017 LC0D", "2012-019 LC0D", "2012-019 STC0D",
            "2012-021 CO20C", "2012-022 S1C0D", "2012-023 SC0D", "2012-025 LC0D", "2012-030 MEC0D",
            "2012-031 S2C1D", "2012-032 LC0D", "2012-033 LC0D", "2012-037 SC0D", "2012-041 CO20C",
            "2012-042 SC0D", "2012-042 CO20C", "2012-044 SC0D", "2012-047 STC0D", "2012-047 CO20C",
            "2012-048 S1C0D", "2012-048 STC0D", "2012-064 S1C0D", "2012-073 LC0D", "2012-081 SC0D",
            "2012-082 SC0D", "2012-084 LC0D", "2012-085 CO20C", "2012-087 STC0D", "2012-090 STC0D",
            "2012-091 LC0D", "2012-094 S1C0D", "2012-096 LC0D", "2012-097 SC0D", "2012-101 CO2SC",
            "2012-103 STC0D", "2012-104 SC0D", "2012-104 STC0D", "2012-106 LC0D", "2012-108 CO20C",
            "2012-109 S1C0D", "2012-110 MEC0D", "2012-118 CO20C", "2012-119 CO20C",
            "2012-120 SC0D", "2012-121 SC0D", "2012-128 CO20C", "2012-132 S2C2D", "2012-135 S1C0D",
            "2012-135 CO20C", "2012-136 CO20C", "2012-138 STC0D", "2012-139 S2C1D",
            "2012-139 STC0D", "2012-143 LC0D", "2012-146 SC0D", "2012-150 LC0D", "2012-157 SC0D",
            "2012-159 SC0D", "2012-160 SC0D", "2012-161 SC0D", "2012-165 S1C0D", "2012-165 LC0D",
            "2012-166 CO2SC", "2012-171 CO20C",
        ],
        "SOMLITN.OUT": ["2012-039 S1N0D"],
        "SoilOrg.OUT": [
            "2011-340 SC0D", "2011-343 SC0D", "2011-344 SC0D", "2011-351 SC0D", "2011-364 SC0D",
            "2012-005 SC0D", "2012-006 SC0D", "2012-012 SC0D", "2012-023 SC0D", "2012-037 SC0D",
            "2012-042 SC0D", "2012-044 SC0D", "2012-081 SC0D", "2012-082 SC0D", "2012-097 SC0D",
            "2012-104 SC0D", "2012-120 SC0D", "2012-121 SC0D", "2012-146 SC0D", "2012-157 SC0D",
            "2012-159 SC0D", "2012-160 SC0D", "2012-161 SC0D",
        ],
        "PlantGro.OUT": [
            "2011-330 PARUD", "2011-330 AWAD", "2011-330 WUPRD", "2011-330 WFPD", "2011-330 WFGD",
            "2011-333 RSWAD",
        ],
        "SoilNi.OUT": [
            "2011-342 NI1D", "2011-342 NT1D", "2012-010 NNMNC", "2012-014 NNMNC", "2012-027 NNMNC",
            "2012-028 NNMNC", "2012-032 NNMNC", "2012-034 NIMC", "2012-045 NIMC", "2012-046 NIMC",
            "2012-077 NIMC", "2012-086 NIMC",
        ],
    },
    # Print ties of SOMLITC.OUT and SOMLITN.OUT, of the water stress of grain growth and of the
    # N of the top layer.
    "quky1103_century": {
        "SOMLITC.OUT": [
            "2011-238 S1CTD", "2011-333 SC0D", "2011-347 STC0D", "2012-002 CO20C",
            "2012-106 CO20C",
        ],
        "SOMLITN.OUT": ["2012-153 S2NTD"],
        "PlantGro.OUT": ["2012-094 WSGD"],
        "SoilNi.OUT": ["2012-153 NH1D", "2012-164 NI1D"],
    },
}  # fmt: skip


def known(reference: Reference, name: str) -> list | dict:
    """The values of a file that do not agree with DSSAT at the printed precision (`KNOWN`)."""
    default: list | dict = {} if name == "messages" else []
    return KNOWN.get(reference.folder, {}).get(name, default)


# ----------------------------------------------------------------------------------------------
# Inputs and outputs


def data_file(reference: Reference, name: str) -> Path:
    """A file of the folder, of another folder (``folder/name``) or of ``inputs``."""
    for path in (reference.path / name, DATA / name, INPUTS / name):
        if path.exists():
            return path
    raise FileNotFoundError(name)


def unpacked(path: Path) -> Path:
    """A file kept compressed (``.gz``), decompressed into a temporary folder."""
    if path.suffix != ".gz":
        return path
    plain = Path(tempfile.mkdtemp(prefix="cropsimpy_century_")) / path.name[:-3]
    plain.write_bytes(gzip.decompress(path.read_bytes()))
    return plain


def output(reference: Reference, name: str) -> Path | None:
    """DSSAT's output file of a folder, decompressed, or ``None`` if it was not kept."""
    names = [name]
    if name in RENAMED:
        names.append(f"{Path(reference.filex).stem}.{RENAMED[name]}")
    for candidate in names:
        for path in (reference.path / candidate, reference.path / f"{candidate}.gz"):
            if path.exists():
                return unpacked(path)
    return None


def genotype(entry) -> tuple[Cultivar, Ecotype, Species]:
    """The genotype of a cultivar entry; a fallow takes one that it does not use."""
    model = GENOTYPES.get(entry.cr, "MZCER048")
    cultivar = Cultivar.from_cul(INPUTS / f"{model}.CUL", entry.ingeno if entry.cr in GENOTYPES
                                 else "IB0001")  # fmt: skip
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / f"{model}.ECO", cultivar.eco),
        Species.from_spe(INPUTS / f"{model}.SPE"),
    )


def inputs(reference: Reference) -> dict:
    experiment = Experiment.from_filex(reference.path / reference.filex)
    weather = Weather.from_wth(
        *(unpacked(data_file(reference, name)) for name in reference.weather)
    )
    soil_path = data_file(reference, reference.soil_file)
    soils = {}
    for entry in experiment.treatments:
        identifier = experiment.field(entry.fl).id_soil
        soils[identifier] = Soil.from_sol(soil_path, identifier)
    return {"experiment": experiment, "weather": weather, "soils": soils}


def batch(reference: Reference) -> list[int] | None:
    """The treatments that DSSAT ran, or ``None``: all of them."""
    return list(reference.treatments) if reference.treatments else None


@cache
def results(reference: Reference) -> list[SimulationResult]:
    values = inputs(reference)
    experiment, weather, soils = values["experiment"], values["weather"], values["soils"]
    if reference.sequence:
        return simulate_sequence(
            experiment, (reference.treatments or (1,))[0], weather=weather,
            soil=next(iter(soils.values())),
            genotypes=genotype, outputs=FILES,
        )  # fmt: skip
    return simulate_treatments(
        experiment, batch(reference), weather=weather, soil=soils, genotypes=genotype,
        outputs=FILES,
    )  # fmt: skip


def kept(names: list[str]) -> list:
    return [
        pytest.param(reference, name, id=f"{reference.folder}-{name}")
        for reference in REFERENCES
        for name in names
        if output(reference, name) is not None
    ]


def after(day: str, first: str) -> bool:
    year, _, doy = day.partition("-")
    first_year, _, first_doy = first.partition("-")
    return (int(year), int(doy)) >= (int(first_year), int(first_doy))


# ----------------------------------------------------------------------------------------------
# The comparisons


def summary_differences(reference: Reference) -> list[str]:
    """Every value of Summary.OUT, run by run: "run R CODE"."""
    path = output(reference, "Summary.OUT")
    assert path is not None
    rows = {int(row["RUNNO"]): row for row in read_summary_text(path)}
    runs = results(reference)
    assert sorted(rows) == [result.run for result in runs]
    found = []
    for result in runs:
        row = rows[result.run]
        assert int(row["TRNO"]) == result.trtnum
        compared = 0
        for code, printed in row.items():
            if code not in result.summary.values:
                continue
            try:
                value = float(printed)
            except ValueError:
                continue
            compared += 1
            if abs(result.summary.values[code] - value) > printed_tolerance(printed):
                found.append(f"run {result.run} {code}")
        assert compared > 50
    return found


def daily_differences(reference: Reference, name: str) -> list[str]:
    """Every day and every column of a daily file: one table per run, or one per sequence."""
    attribute = OUTPUT_FILES[name].attribute
    path = output(reference, name)
    assert path is not None
    tables = read_out_text(path)
    runs = results(reference)
    # (the prefix of a difference, DSSAT's rows, cropsimpy's records, the codes)
    groups: list[tuple[str, list, list, list[str]]] = []
    if reference.sequence:
        # The runs of a sequence are one table, with the header of the first run, but for the
        # crop files, whose header each crop model writes (wheat, then maize): the rows of the
        # tables one after the other, each with the codes of its table.
        rows = [row for table in tables for row in table[3]]
        simulated = [record for result in runs for record in getattr(result, attribute)]
        assert len(simulated) == len(rows), name
        start = 0
        for table in tables:
            count = len(table[3])
            groups.append(("", table[3], simulated[start : start + count], table[2]))
            start += count
    else:
        by_run = {table[0]: table for table in tables}
        written = [result for result in runs if getattr(result, attribute)]
        assert sorted(by_run) == [result.run for result in written]
        for result in written:
            _, _, codes, rows = by_run[result.run]
            groups.append((f"run {result.run} ", rows, getattr(result, attribute), codes))
    found = []
    for prefix, rows, simulated, codes in groups:
        assert len(simulated) == len(rows), f"{prefix}{name}"
        assert [code for code in codes if code not in simulated[0]] == []
        for row, ours in zip(rows, simulated, strict=True):
            assert (int(row["YEAR"]), int(row["DOY"])) == (ours["YEAR"], ours["DOY"])
        for line in differences(rows, simulated, codes[3:]):
            key = line.partition(":")[0]
            if reference.methane_from and name in ("Methane.OUT", "GHG.OUT"):
                run, first = reference.methane_from
                if prefix == f"run {run} " and after(key.split()[0], first):
                    continue
            found.append(f"{prefix}{key}")
    return found


def number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def report_differences(reference: Reference, name: str) -> list[str]:
    """The daily table and the seasonal report of a balance, run by run."""
    path = output(reference, name)
    assert path is not None
    attribute = OUTPUT_FILES[name].attribute
    runs = {result.run: result for result in results(reference)}
    found = []
    for expected in read_balance_report(path):
        report = getattr(runs[expected.run], attribute)
        assert len(report["daily"]) == len(expected.rows)
        for row, ours in zip(expected.rows, report["daily"], strict=True):
            for code in expected.columns[3:]:
                value = number(row[code])
                if value is None:
                    continue
                tolerance = BOUND[name] if code in BALANCES else printed_tolerance(row[code])
                if abs(value - ours[code]) > tolerance:
                    found.append(f"run {expected.run} {row['YEAR']}-{row['DOY']} {code}")
        lines = report["season"].splitlines()
        season = list(expected.season)
        if season and season[-1].startswith("!====="):
            # The line that the routine writes at the start of the next run, when the file
            # exists, before the header of that run
            season = season[:-1]
            while season and not season[-1].strip():
                season.pop()
        assert len(lines) == len(season)
        for printed, line in zip(season, lines, strict=True):
            words, mine = printed.split(), line.split()
            assert len(words) == len(mine), (printed, line)
            for word, ours in zip(words, mine, strict=True):
                value, simulated = number(word), number(ours)
                if value is None or simulated is None:
                    assert word == ours, (printed, line)
                    continue
                bound = BOUND[name] if printed.startswith(BALANCE_LINES) else None
                if abs(value - simulated) > (bound or printed_tolerance(word)):
                    found.append(f"run {expected.run} {printed.strip()[:40]}")
            ends = [m.end() for m in re.finditer(r"\S+", printed)]
            assert [m.end() for m in re.finditer(r"\S+", line)] == ends, (printed, line)
    return found


def seasonal_summary_differences(reference: Reference, name: str) -> list[str]:
    """SoilNBalSum.OUT and SoilCBalSum.OUT: a line per run."""
    path = output(reference, name)
    assert path is not None
    attribute = OUTPUT_FILES[name].attribute
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    rows = [dict(zip(header, line.split(), strict=True)) for line in lines
            if re.match(r" +\d+ ", line)]  # fmt: skip
    runs = results(reference)
    assert [int(row["Run"]) for row in rows] == [result.run for result in runs]
    found = []
    for row, result in zip(rows, runs, strict=True):
        summary = getattr(result, attribute)
        for code in header[4:]:
            tolerance = BOUND[name] if code in BALANCES else printed_tolerance(row[code])
            if abs(float(row[code]) - summary[code]) > tolerance:
                found.append(f"run {result.run} {code}")
    return found


def message_differences(reference: Reference) -> dict:
    """The messages of WARNING.OUT and INFO.OUT, routine by routine, in their order: (kind,
    routine) and the number of messages of each, for the routines whose messages differ.

    The lines are compared without their trailing blanks (DSSAT writes each in a field of 78
    characters) and without the paths of the files they name.
    """
    found = {}
    for kind in ("WARNING", "INFO"):
        path = reference.path / f"{kind}.OUT"
        if not path.exists():
            continue

        def key(message):
            lines = [_file_name(line.rstrip()) for line in message.lines]
            return (message.yrdoy, message.run, lines)

        expected: dict[str, list] = {}
        simulated: dict[str, list] = {}
        for message in read_messages(path):
            expected.setdefault(message.errkey, []).append(key(message))
        for result in results(reference):
            for message in result.messages:
                if message.kind == kind:
                    simulated.setdefault(message.errkey, []).append(key(message))
        for errkey in sorted(set(expected) | set(simulated)):
            if expected.get(errkey) != simulated.get(errkey):
                found[(kind, errkey)] = (
                    len(expected.get(errkey, [])),
                    len(simulated.get(errkey, [])),
                )
    return found


# ----------------------------------------------------------------------------------------------
# The tests


@pytest.mark.parametrize("reference", REFERENCES, ids=str)
def test_every_value_of_the_summary_matches_dssat(reference):
    assert summary_differences(reference) == known(reference, "Summary.OUT")


@pytest.mark.parametrize(("reference", "name"), kept(DAILY))
def test_every_day_and_column_of_the_daily_files_matches_dssat(reference, name):
    found = daily_differences(reference, name)
    assert sorted(found) == sorted(known(reference, name)), found


@pytest.mark.parametrize(("reference", "name"), kept(REPORTS))
def test_the_reports_of_the_organic_n_and_the_carbon_match_dssat(reference, name):
    found = report_differences(reference, name)
    assert found == known(reference, name), found


@pytest.mark.parametrize(("reference", "name"), kept(SUMMARIES))
def test_the_seasonal_balances_match_dssat(reference, name):
    found = seasonal_summary_differences(reference, name)
    assert found == known(reference, name), found


@pytest.mark.parametrize("reference", REFERENCES, ids=str)
def test_the_messages_match_dssat(reference):
    # Every message of WARNING.OUT (and INFO.OUT where it is kept), routine by routine, in
    # their order: SOILDYN's on the texture that CENTURY needs (in the first run of a session
    # of seasons or of a sequence only), SOMINI's on the history of the field and the
    # fractions of the pools, SOILNI's on the N of the residues of the initial conditions,
    # NCHECK's on residues out of the usual ranges.
    assert message_differences(reference) == known(reference, "messages")


@pytest.mark.parametrize("reference", [r for r in REFERENCES if not r.sequence], ids=str)
def test_cropsimpy_knows_which_files_dssat_writes(reference):
    # written.txt lists the files that DSSAT wrote in the session. The CENTURY files need the
    # water balance (SOMLITN.OUT the N balance too); SoilOrg.OUT and the carbon balance are
    # those of OpSoilOrg and SOILCBAL, which CENTURY calls only with the water balance.
    written = set((reference.path / "written.txt").read_text().split())
    values = inputs(reference)
    experiment = values["experiment"]
    treatment = (batch(reference) or [experiment.treatments[0].n])[0]
    entry = experiment.treatment(treatment)
    cultivar, ecotype, species = genotype(experiment.cultivar(entry.cu))
    land = Land(
        experiment, treatment, weather=values["weather"],
        soil=values["soils"][experiment.field(entry.fl).id_soil], cultivar=cultivar,
        ecotype=ecotype, species=species,
    )  # fmt: skip
    files = {
        "SOMLITC.OUT",
        "SOMLITN.OUT",
        "SOMLIT1.OUT",
        "SoilOrg.OUT",
        "SoilCBal.OUT",
        "SoilCBalSum.OUT",
        "SoilNoBal.OUT",
        "SoilNBalSum.OUT",
        "GHG.OUT",
        "Methane.OUT",
    }
    assert dssat_outputs(land) & files == written & files


def test_the_pools_of_every_layer_match_dssat():
    # SOMLIT1.OUT (VBOSE = D): the pools of every layer on every day, whatever FROPT, with two
    # decimals; some values are at a print tie (the half of the last decimal printed).
    reference = BY_FOLDER["ksas8101_century_fropt5"]
    path = output(reference, "SOMLIT1.OUT")
    assert path is not None
    text = path.read_text(encoding="latin-1")
    expected = [line for line in text.splitlines() if line.strip()]
    (result,) = results(reference)
    produced = [line for line in result.som_layers.splitlines() if line.strip()]
    assert len(produced) == len(expected)
    found = []
    for number_, (printed, line) in enumerate(zip(expected, produced, strict=True), 1):
        words, ours = printed.split(), line.split()
        assert len(words) == len(ours), (printed, line)
        for word, mine in zip(words, ours, strict=True):
            value, simulated = number(word), number(mine)
            if value is None or simulated is None:
                assert word == mine, (printed, line)
            elif abs(value - simulated) > printed_tolerance(word):
                found.append(number_)
    assert sorted(set(found)) == known(reference, "SOMLIT1.OUT")


# ----------------------------------------------------------------------------------------------
# The sequences, the seasons and the sessions


def test_a_sequence_with_century_keeps_the_effects_of_the_mulch():
    # With the CERES organic matter the input module turns off the effects of the mulch in a
    # sequence (MEINF = N) and warns; with CENTURY it keeps them: Mulch.OUT is written in every
    # run, from its initial conditions.
    runs = results(BY_FOLDER["ufga8201_century_sequence"])
    assert all(result.mulch and result.mulch[0]["DAS"] == 0 for result in runs)
    assert not [m for result in runs for m in result.messages if m.errkey == "IPSIM"]


def test_dssat_sequences_of_kingaroy_stop_at_the_fallow():
    # QUKY1101.SQX as it is: the fallow keeps the leaf photosynthesis (PHOTO = L) of its
    # simulation controls, the species file of the wheat before it has no section !*PHOT and
    # the leaf angle of ETPHOT is zero: DSSAT-CSM stops with a floating point exception at
    # the initialization of the fallow. The wheat before it agrees with DSSAT, day by day.
    folder = DATA / "quky1101_crash"
    reference = Reference("quky1101_crash", "QUKY1101.SQX", QUKY, "quky1101_century/QU.SOL", True)
    values = inputs(reference)
    with pytest.raises(FloatingPointError, match="ETINP") as raised:
        simulate_sequence(
            values["experiment"], 1, weather=values["weather"],
            soil=next(iter(values["soils"].values())), genotypes=genotype, outputs=FILES,
        )  # fmt: skip
    (wheat,) = raised.value.results  # type: ignore[attr-defined]
    assert wheat.summary["HWAM"] == pytest.approx(3848, abs=0.5)
    for name in ("PlantGro.OUT", "SOMLITC.OUT"):
        ((_, _, codes, rows), *_) = read_out_text(unpacked(folder / f"{name}.gz"))
        simulated = getattr(wheat, OUTPUT_FILES[name].attribute)
        assert len(simulated) == len(rows)
        assert differences(rows, simulated, codes[3:]) == []


def test_a_fallow_with_leaf_photosynthesis_first_in_a_session_stops():
    # The fallow of EBPL8501.MZX with PHOTO = L, alone: ETPHOT reads the species file of the
    # input module, which has none for a fallow that comes first, and DSSAT-CSM stops
    # ("Treatment not found in input file", error key ETPINP).
    experiment = Experiment.from_filex(INPUTS / "EBPL8501.MZX")
    for controls in experiment.simulation_controls:
        controls.methods.photo = "L"
    cultivar, ecotype, species = genotype(experiment.cultivar(experiment.treatment(4).cu))
    with pytest.raises(ValueError, match="ETPINP"):
        Land(
            experiment, 4, weather=Weather.from_wth(INPUTS / "EBCH8401.WTH", INPUTS / "EBCH8501.WTH"),
            soil=Soil.from_sol(INPUTS / "MZ.SOL", experiment.field(1).id_soil),
            cultivar=cultivar, ecotype=ecotype, species=species,
        )  # fmt: skip


@pytest.mark.parametrize(("folder", "treatments"), [
    ("cape8404_n3", range(1, 11)),
    ("cape8405_n3", range(11, 15)),
])  # fmt: skip
def test_the_seasonal_examples_with_century_match_dssat(folder, treatments):
    # ClimateChange/CAPE8404.SNX (CO2 by two N levels) and CAPE8405.SNX (temperature
    # offsets), wheat of Petropavl with CENTURY, in mode N with three seasons instead of 36
    # (the 504 seasons of the examples agree but CO2EM of one, see the README).
    from test_forecast import cape_weather, wheat

    path = DATA / folder
    experiment = Experiment.from_filex(next(path.glob("*.SNX")))
    session = Session("N", ["Summary.OUT"])
    runs: list[SimulationResult] = []
    for treatment in treatments:
        runs += session.run(experiment, treatment, weather=cape_weather(), **wheat())
    rows = read_summary_text(next(path.glob("*.OSU")))
    assert len(rows) == len(runs) == 3 * len(treatments)
    found = []
    for row, result in zip(rows, runs, strict=True):
        assert (int(row["RUNNO"]), int(row["TRNO"])) == (result.run, result.trtnum)
        for code, printed in row.items():
            value = number(printed) if code in result.summary.values else None
            if value is not None and abs(result.summary.values[code] - value) > printed_tolerance(
                printed
            ):
                found.append(f"run {result.run} {code}")
    assert found == []
