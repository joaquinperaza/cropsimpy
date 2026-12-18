"""Write the inputs of the pest reference runs: FileT and pest files for every damage type.

DSSAT's own examples exercise a few pests. This script writes, for soybean (CROPGRO) and for
maize (CERES-Maize), variants with individual and simultaneous pests covering every
damage type (1 to 4) with every coupling point that ``PESTCP`` knows. A variant is a folder
with a FileT of at most six pest columns (the limit of ``IPPROG``) and, when DSSAT's own pest
file lacks the pests, a pest coefficient file with them, which DSSAT-CSM takes from the folder
in which it runs. The last treatment of each regular variant has all its pests at once.
The simultaneous variants have several pests in each treatment, on the same dates.

    python tests/reference/pest_variants.py OUT

writes ``OUT/soybean/<variant>/`` (``UFGA7802.SBX``, ``UFGA7802.SBT`` and maybe
``SBGRO048.PST``) and ``OUT/maize/<variant>/`` (``IUAF9902.MZX``, ``IUAF9902.MZT`` and maybe
``MZCER048.PST``). ``tests/data/README.md`` says how to run DSSAT-CSM in them.

The soybean experiment is ``UFGA7802.SBX`` with seven treatments like its first one, the
simulation started two weeks before planting and a line of output every day. The maize
experiment is ``IUAF9902.MZX`` as it is, with its seven treatments.

It also writes the inputs of the other pest runs (`sessions`): the soybean pests with the
canopy photosynthesis (``soybean/canopy``), with automatic planting (``soybean/autoplant``),
over two seasons (``soybean/seasonal``) and in a
sequence (``soybean/sequence``), and the maize pests in DSSAT's maize and fallow sequence
(``maize/sequence``) and with phosphorus (``maize/phosphorus``), these three with their batch
file.
"""

import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
PACKAGE = Path(__file__).resolve().parents[2] / "src" / "cropsimpy" / "data"

# Pests added to DSSAT's files: number, code, name, damage type and coupling points with
# their coefficients.
SOYBEAN_PESTS = [
    (24, "A1PD", "Abs. diseased area", 1, [("PDLA", 1.0)]),
    (25, "A1SM", "Abs. stem mass", 1, [("SMD", 1.0)]),
    (26, "A1RM", "Abs. root mass", 1, [("RMD", 1.0)]),
    (27, "A1RF", "Abs. root flux", 1, [("RLF", 1.0)]),
    (28, "A1VS", "Abs. nodes", 1, [("VSTG", 1.0)]),
    (29, "A1AS", "Abs. assimilate", 1, [("ASM", 1.0)]),
    (30, "A1WP", "Abs. whole plants", 1, [("WPD", 1.0)]),
    (31, "A1WM", "Abs. plants only", 1, [("WPDM", 1.0)]),
    (32, "A1WL", "Abs. weed leaf area", 1, [("WLA", 1.0)]),
    (33, "A1DN", "Abs. small seed no.", 1, [("SDNS", 1.0)]),
    (34, "A1DL", "Abs. large seed no.", 1, [("SDNL", 1.0)]),
    (35, "A1DM", "Abs. mature seed no.", 1, [("SDNM", 1.0)]),
    (36, "A1SD", "Abs. seed mass", 1, [("SDM", 1.0)]),
    (37, "A1MS", "Abs. small seed mass", 1, [("SDMS", 1.0)]),
    (38, "A1ML", "Abs. large seed mass", 1, [("SDML", 1.0)]),
    (39, "A1MM", "Abs. mature seed mas", 1, [("SDMM", 1.0)]),
    (40, "A1HS", "Abs. small shell no.", 1, [("SHNS", 1.0)]),
    (41, "A1HL", "Abs. large shell no.", 1, [("SHNL", 1.0)]),
    (42, "A1HM", "Abs. mature shell no", 1, [("SHNM", 1.0)]),
    (43, "A1XS", "Abs. small shell mas", 1, [("SHMS", 1.0)]),
    (44, "A1XL", "Abs. large shell mas", 1, [("SHML", 1.0)]),
    (45, "A1XM", "Abs. mature shell ma", 1, [("SHMM", 1.0)]),
    (46, "B2LM", "Obs.% leaf mass", 2, [("LMD", 1.0)]),
    (
        47,
        "A1CM",
        "Abs. six organs",
        1,
        [("LMD", 1.0), ("SMD", 0.5), ("RMD", 0.3), ("SDNL", 5.0), ("SHNL", 2.0), ("ASM", 0.5)],
    ),
    (48, "C3SM", "% stem mass", 3, [("SMD", 1.0)]),
    (49, "C3RV", "% root length vol.", 3, [("RLV", 1.0)]),
    (50, "C3RF", "% root length flux", 3, [("RLF", 1.0)]),
    (51, "C3SD", "% seed mass", 3, [("SDM", 1.0)]),
    (52, "C3MS", "% small seed mass", 3, [("SDMS", 1.0)]),
    (53, "C3ML", "% large seed mass", 3, [("SDML", 1.0)]),
    (54, "C3MM", "% mature seed mass", 3, [("SDMM", 1.0)]),
    (55, "C3XS", "% small shell mass", 3, [("SHMS", 1.0)]),
    (56, "C3XL", "% large shell mass", 3, [("SHML", 1.0)]),
    (57, "C3XM", "% mature shell mass", 3, [("SHMM", 1.0)]),
    (58, "C3VS", "% nodes", 3, [("VSTG", 1.0)]),
    (59, "C3PP", "% plants only", 3, [("PPLD", 1.0)]),
    (60, "C3WL", "% weed leaf area", 3, [("WLA", 1.0)]),
    (61, "C3PD", "% diseased, beta 4", 3, [("PDLA", 4.0)]),
    (62, "C3DS", "% small seed no.", 3, [("SDNS", 1.0)]),
    (63, "C3DL", "% large seed no.", 3, [("SDNL", 1.0)]),
    (64, "C3DM", "% mature seed no.", 3, [("SDNM", 1.0)]),
    (65, "C3HS", "% small shell no.", 3, [("SHNS", 1.0)]),
    (66, "C3HL", "% large shell no.", 3, [("SHNL", 1.0)]),
    (67, "C3HM", "% mature shell no.", 3, [("SHNM", 1.0)]),
    (
        68,
        "C3AL",
        "% six organs",
        3,
        [("LAD", 1.0), ("LMD", 0.5), ("SMD", 1.0), ("RMD", 1.0), ("VSTG", 1.0), ("ASM", 2.0)],
    ),
    (69, "C3MW", "Half mowing", 3, [("TOPWT", 0.5)]),
    (70, "D4LM", "Pref. leaf mass", 4, [("LMD", 1.0)]),
    (71, "D4SM", "Pref. stem mass", 4, [("SMD", 1.0)]),
    (72, "D4RM", "Pref. root mass", 4, [("RMD", 1.0)]),
    (73, "D4VS", "Pref. nodes", 4, [("VSTG", 0.02)]),
    (74, "D4CH", "Pref. leaf stem root", 4, [("LMD", 2.0), ("SMD", 1.0), ("RMD", 0.5)]),
    (75, "D4SH", "Pref. shell numbers", 4, [("SHNS", 5.0), ("SHNL", 5.0), ("SHNM", 5.0)]),
    (76, "D4SW", "Pref. seed masses", 4, [("SDMS", 1.0), ("SDML", 1.0), ("SDMM", 1.0)]),
    (77, "D4XW", "Pref. shell masses", 4, [("SHMS", 0.5), ("SHML", 0.5), ("SHMM", 0.5)]),
    (
        78,
        "D4NF",
        "Pref. no food source",
        4,
        [("LAD", 0.01), ("RLV", 1.0), ("ASM", 1.0), ("WPD", 1.0), ("LMD", 1.0)],
    ),
    (79, "D4VL", "Pref. nodes leaf", 4, [("VSTG", 0.05), ("LAD", 0.01)]),
    (80, "D4DN", "Pref. seed numbers", 4, [("SDNS", 10.0), ("SDNL", 10.0), ("SDNM", 10.0)]),
    (81, "E5XX", "Invalid type 5", 5, [("LMD", 1.0)]),
    (82, "E0XX", "Invalid type 0", 0, [("LMD", 1.0)]),
    (83, "D4XS", "Pref. small shell ma", 4, [("SHMS", 0.5)]),
    (84, "D4XL", "Pref. large shell ma", 4, [("SHML", 0.5)]),
]

MAIZE_PESTS = [
    (14, "A1PD", "Abs. diseased area", 1, [("PDLA", 1.0)]),
    (15, "A1RV", "Abs. root length vol", 1, [("RLV", 1.0)]),
    (16, "A1RF", "Abs. root flux", 1, [("RLF", 1.0)]),
    (17, "A1VS", "Abs. nodes", 1, [("VSTG", 1.0)]),
    (18, "A1AS", "Abs. assimilate", 1, [("ASM", 1.0)]),
    (19, "A1WP", "Abs. whole plants", 1, [("WPD", 1.0)]),
    (20, "A1WL", "Abs. weed leaf area", 1, [("WLA", 1.0)]),
    (21, "A1ML", "Abs. large seed mass", 1, [("SDML", 1.0)]),
    (22, "A1DL", "Abs. large seed no.", 1, [("SDNL", 1.0)]),
    (23, "A1XM", "Abs. mature shell ma", 1, [("SHMM", 1.0)]),
    (24, "B2LA", "Obs.% leaf area", 2, [("LAD", 1.0)]),
    (25, "B2SM", "Obs.% stem mass", 2, [("SMD", 1.0)]),
    (26, "C3RV", "% root length vol.", 3, [("RLV", 1.0)]),
    (27, "C3RF", "% root length flux", 3, [("RLF", 1.0)]),
    (28, "C3MM", "% mature seed mass", 3, [("SDMM", 1.0)]),
    (29, "C3VS", "% nodes", 3, [("VSTG", 1.0)]),
    (30, "C3WP", "% whole plants", 3, [("WPD", 1.0)]),
    (31, "C3PN", "% pods", 3, [("PPDN", 1.0)]),
    (32, "C3WL", "% weed leaf area", 3, [("WLA", 1.0)]),
    (33, "C3PD", "% diseased leaf area", 3, [("PDLA", 1.0)]),
    (34, "C3MW", "Mowing", 3, [("TOPWT", 1.0)]),
    (35, "D4LM", "Pref. leaf mass", 4, [("LMD", 1.0)]),
    (36, "D4LA", "Pref. leaf area", 4, [("LAD", 0.01)]),
    (37, "D4CH", "Pref. leaf stem root", 4, [("LMD", 2.0), ("SMD", 1.0), ("RMD", 0.5)]),
    (38, "D4VS", "Pref. nodes seeds", 4, [("VSTG", 0.05), ("SDNL", 1.0), ("SMD", 1.0)]),
    (39, "C3DS", "% small seed no.", 3, [("SDNS", 1.0)]),
    (40, "A1HS", "Abs. small shell no.", 1, [("SHNS", 1.0)]),
    (41, "A1WM", "Abs. plants only x2", 1, [("WPDM", 1.0), ("RMD", 0.5)]),
]

# Each variant: whether it needs the added pests, and its pest columns with their
# observations (days after planting and the text of the value, at most five characters).
SOYBEAN = {
    "standard_1": (
        False,
        [
            ("PCLA", [(40, "5.0"), (60, "20.0"), (60, "22.0"), (80, "35.0")]),
            ("PSTM", [(45, "5.0"), (70, "15.0"), (90, "25.0")]),
            ("FAW", [(40, "0.5"), (50, "1.5"), (60, "0.5")]),
            ("SL6", [(45, "30."), (60, "30.")]),
            ("RTWM", [(40, "0.002"), (55, "0.005")]),
            ("VBC5", [(80, "10.0"), (95, "6.0")]),
        ],
    ),
    "standard_2": (
        False,
        [
            ("PDLA", [(40, "5.0"), (55, "20.0"), (70, "10.0")]),
            ("PRP", [(50, "10.0"), (65, "30.0"), (80, "10.0")]),
            ("PLAI", [(40, "2.0"), (55, "2.0")]),
            ("PLM", [(60, "1.0"), (75, "3.0")]),
            ("PWP", [(70, "0.5"), (80, "1.0"), (90, "0.5")]),
            ("PRTM", [(40, "2.0"), (60, "2.0")]),
        ],
    ),
    "standard_3": (
        False,
        [
            ("PSDN", [(76, "2.0"), (100, "2.0")]),
            ("PSHN", [(76, "2.0"), (100, "2.0")]),
            ("PPDN", [(76, "1.0"), (88, "3.0"), (100, "1.0")]),
            ("MOW", [(60, "2500"), (85, "4000")]),
            ("SGSB", [(76, "2.0"), (105, "2.0")]),
            ("CCCC", [(80, "20.0"), (100, "20.0")]),
        ],
    ),
    "absolute_1": (
        True,
        [
            ("A1PD", [(40, "3000"), (70, "3000")]),
            ("A1SM", [(45, "1.5"), (60, "1.5")]),
            ("A1RM", [(40, "0.5"), (50, "1.5"), (60, "0.5")]),
            ("A1RF", [(40, "0.5"), (60, "0.5")]),
            ("A1VS", [(25, "0.05"), (45, "0.05")]),
            ("A1AS", [(50, "2.0"), (80, "2.0")]),
        ],
    ),
    "absolute_2": (
        True,
        [
            ("A1WP", [(70, "0.15"), (90, "0.15")]),
            ("A1WM", [(70, "0.15"), (90, "0.15")]),
            ("A1WL", [(40, "1.0"), (60, "1.0")]),
            ("A1DN", [(76, "10.0"), (90, "10.0")]),
            ("A1DL", [(82, "20.0"), (98, "20.0")]),
            ("A1DM", [(95, "20.0"), (110, "20.0")]),
        ],
    ),
    "absolute_3": (
        True,
        [
            ("A1SD", [(85, "1.0"), (105, "1.0")]),
            ("A1MS", [(76, "0.5"), (90, "0.5")]),
            ("A1ML", [(82, "1.0"), (98, "1.0")]),
            ("A1MM", [(95, "1.0"), (110, "1.0")]),
            ("A1HS", [(76, "5.0"), (90, "5.0")]),
            ("A1HL", [(82, "10.0"), (98, "10.0")]),
        ],
    ),
    "absolute_4": (
        True,
        [
            ("A1HM", [(95, "10.0"), (110, "10.0")]),
            ("A1XS", [(76, "0.3"), (90, "0.3")]),
            ("A1XL", [(89, "1.0"), (93, "1.0")]),
            ("D4XS", [(76, "2.0"), (86, "2.0")]),
            ("B2LM", [(40, "5.0"), (60, "15.0"), (80, "30.0")]),
            ("A1CM", [(84, "1.0"), (96, "1.0")]),
        ],
    ),
    "percent_1": (
        True,
        [
            ("C3SM", [(45, "2.0"), (60, "2.0")]),
            ("C3RV", [(40, "2.0"), (60, "2.0")]),
            ("C3RF", [(40, "2.0"), (60, "2.0")]),
            ("C3SD", [(85, "2.0"), (105, "2.0")]),
            ("C3MS", [(76, "2.0"), (90, "2.0")]),
            ("C3ML", [(82, "2.0"), (98, "2.0")]),
        ],
    ),
    "percent_2": (
        True,
        [
            ("C3MM", [(95, "2.0"), (110, "2.0")]),
            ("C3XS", [(76, "2.0"), (90, "2.0")]),
            ("C3XL", [(82, "2.0"), (98, "2.0")]),
            ("C3XM", [(95, "2.0"), (110, "2.0")]),
            ("C3VS", [(20, "2.0"), (40, "2.0")]),
            ("C3PP", [(30, "1.0"), (50, "1.0")]),
        ],
    ),
    "percent_3": (
        True,
        [
            ("C3WL", [(40, "2.0"), (60, "2.0")]),
            ("C3PD", [(40, "5.0"), (55, "20.0"), (70, "10.0")]),
            ("C3DS", [(76, "2.0"), (90, "2.0")]),
            ("C3DL", [(82, "2.0"), (98, "2.0")]),
            ("C3DM", [(95, "2.0"), (110, "2.0")]),
            ("C3HS", [(76, "2.0"), (90, "2.0")]),
        ],
    ),
    "percent_4": (
        True,
        [
            ("C3HL", [(82, "2.0"), (98, "2.0")]),
            ("C3HM", [(95, "2.0"), (110, "2.0")]),
            ("C3AL", [(50, "1.0"), (62, "1.0")]),
            ("C3MW", [(60, "2500"), (85, "4000")]),
            ("D4LM", [(40, "3.0"), (60, "3.0")]),
            ("D4SM", [(45, "3.0"), (65, "3.0")]),
        ],
    ),
    "preference_1": (
        True,
        [
            ("D4RM", [(40, "2.0"), (60, "2.0")]),
            ("D4VS", [(25, "5.0"), (45, "5.0")]),
            ("D4CH", [(45, "4.0"), (65, "4.0")]),
            ("D4SH", [(76, "4.0"), (105, "4.0")]),
            ("D4SW", [(76, "2.0"), (105, "2.0")]),
            ("D4XL", [(89, "2.0"), (93, "2.0")]),
        ],
    ),
    "preference_2": (
        True,
        [
            ("D4NF", [(45, "10.0"), (65, "10.0")]),
            ("D4VL", [(30, "5.0"), (50, "5.0")]),
            ("D4DN", [(76, "3.0"), (105, "3.0")]),
            ("E5XX", [(40, "5.0"), (60, "5.0")]),
            ("E0XX", [(40, "5.0"), (60, "5.0")]),
            # A level below 0.0001, which the preference of a pest of type 4 skips
            ("D4LM", [(40, "5.E-5"), (60, "5.E-5")]),
        ],
    ),
}

# Damage to the mass of shells divides by the shell mass of each cohort of the class, and the
# first cohort never has shells: DSSAT-CSM stops with a floating point exception as soon as
# that cohort is in the class. Each of these treatments is run on its own.
SOYBEAN_STOPS = [
    ("A1XL", [(82, "1.0"), (98, "1.0")]),
    ("A1XM", [(95, "1.0"), (110, "1.0")]),
    ("D4XW", [(76, "2.0"), (105, "2.0")]),
]

# A FileT that IPPROG reads in its own way. `LAI` and `FA` are not pests, but they are part
# of the codes PLAI and FAW: IPPROG takes them for those pests. The second table has two more
# pests, whose values IPPROG reads in the columns of the first two pests of the file (those
# of LAI and FA in the first table: here, PRTM takes the values under SL6 and SL6 those under
# CWAD). The values of the wide column are cut to five characters, so that its -99 is a
# blank, which is an observation of zero, as is the value that a short line lacks. A repeated
# header ends the reading: what follows it is not read.
SOYBEAN_LAYOUT = """\
*EXP. DATA (T): UFGA7802SB pest variant layout

! A comment
@TRNO   DATE  LAID   LAI    FA      PSTM
     1 78206   1.0   2.0   -99     5.125
     1 78221   2.0   2.0   -99    15.125
     1 78246   3.0   -99   -99    25.125
     2 78206   1.0   -99   0.5       -99
     2 78216   1.0   -99
     2 78226   1.0   -99   0.5       -99
     3 78206   1.0   -99   -99       -99

@TRNO   DATE  PRTM   SL6  CWAD
     3 78206   -99   2.0   -99
     3 78226   -99   2.0   -99
     4 78211   -99   -99  30.0
     4 78231   -99   -99  30.0
     5 78206   1.0   -99   -99

@TRNO   DATE  PRTM   SL6  CWAD
     5 78216   -99   2.0   -99
     5 78236   -99   2.0   -99
"""

MAIZE = {
    "added_1": (
        [
            ("A1PD", [(60, "3000"), (80, "3000")]),
            ("A1RV", [(50, "0.02"), (60, "0.02")]),
            ("A1RF", [(50, "0.5"), (60, "0.5")]),
            ("A1VS", [(20, "0.2"), (100, "0.2")]),
            ("A1AS", [(60, "5.0"), (80, "5.0")]),
            ("A1WP", [(55, "0.1"), (65, "0.1")]),
        ]
    ),
    "added_2": (
        [
            ("A1WL", [(50, "1.0"), (60, "1.0")]),
            ("A1ML", [(100, "2.0"), (110, "2.0")]),
            ("A1DL", [(100, "20.0"), (110, "20.0")]),
            ("A1XM", [(100, "2.0"), (110, "2.0")]),
            ("B2LA", [(60, "10.0"), (62, "30.0")]),
            ("B2SM", [(60, "10.0"), (62, "30.0")]),
        ]
    ),
    "added_3": (
        [
            ("C3RV", [(50, "5.0"), (60, "5.0")]),
            ("C3RF", [(50, "5.0"), (60, "5.0")]),
            ("C3MM", [(100, "2.0"), (110, "2.0")]),
            ("C3VS", [(20, "2.0"), (100, "2.0")]),
            ("C3WP", [(95, "1.0"), (105, "1.0")]),
            ("C3PN", [(100, "5.0"), (110, "5.0")]),
        ]
    ),
    "added_4": (
        [
            ("C3WL", [(50, "5.0"), (60, "5.0")]),
            ("C3PD", [(60, "10.0"), (80, "10.0")]),
            ("C3MW", [(60, "2500"), (90, "6000")]),
            ("D4LM", [(50, "5.0"), (70, "5.0")]),
            ("D4LA", [(50, "20.0"), (70, "20.0")]),
            ("D4CH", [(60, "10.0"), (80, "10.0")]),
        ]
    ),
    "added_5": (
        [
            ("D4VS", [(60, "5.0"), (110, "5.0")]),
            ("C3DS", [(100, "5.0"), (110, "5.0")]),
            ("A1HS", [(100, "5.0"), (110, "5.0")]),
            ("A1WM", [(55, "0.1"), (65, "0.1")]),
            ("PLMD", [(50, "1.0"), (50, "3.0"), (60, "-99"), (70, "2.0")]),
            ("PASM", [(40, "10.0"), (45, "20.0")]),
        ]
    ),
}


def pest_lines(pests) -> str:
    """Return the lines of a pest coefficient file for the added pests (IPPARM's FORMAT)."""
    lines = []
    for number, code, name, kind, points in pests:
        start = f"{number:02d} {code:<5s} {name:<20.20s} {kind:1d}"
        for point, coefficient in points:
            lines.append(f"{start} {point:<5s} {f'{coefficient:.8f}'[:10]}     0.0000")
            start = " " * 31
    return "\n".join(lines) + "\n"


def file_t(title: str, year: int, planting: int, columns, treatments: int) -> str:
    """Return a FileT: treatment ``k`` has the pest of column ``k``, the last one all of them."""
    lines = [
        f"*EXP. DATA (T): {title}",
        "",
        "@TRNO   DATE" + "".join(f"{c:>6s}" for c, _ in columns),
    ]
    for trt in range(1, treatments + 1):
        active = range(len(columns)) if trt > len(columns) else [trt - 1]
        rows = []
        for index in active:
            for dap, value in columns[index][1]:
                rows.append((dap, index, value))
        if trt > len(columns):
            rows.sort(key=lambda row: row[0])
        for dap, index, value in rows:
            values = ["-99"] * len(columns)
            values[index] = value
            date = f"{year % 100:02d}{planting + dap:03d}"
            lines.append(f"{trt:6d}{date:>6s}" + "".join(f"{v:>6s}" for v in values))
    return "\n".join(lines) + "\n"


def soybean_filex() -> str:
    """Return ``UFGA7802.SBX`` with seven treatments like its first and daily outputs."""
    text = (DATA / "soybean" / "UFGA7802" / "UFGA7802.SBX").read_text(encoding="latin-1")
    lines = text.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("@N R O C TNAME"))
    last = next(i for i in range(first, len(lines)) if not lines[i].strip())
    levels = "  1  1  0  1  1  1  0  1  0  0  0  0  1"
    treatments = [f"{n:2d} 1 0 0 {f'PEST COLUMN {n}':<25s}{levels}" for n in range(1, 7)]
    treatments.append(f" 7 1 0 0 {'ALL PEST COLUMNS':<25s}{levels}")
    lines[first + 1 : last] = treatments
    text = "\n".join(lines) + "\n"
    old = " 1 GE              1     1     S 78166  2150"
    assert old in text
    text = text.replace(old, " 1 GE              1     1     S 78152  2150")
    old = " 1 OU              N     Y     Y     3     Y"
    assert old in text
    return text.replace(old, " 1 OU              N     Y     Y     1     Y")


def simultaneous(out: Path) -> None:
    """Write two to six positive observations per treatment on the same dates."""
    folder = out / "soybean" / "simultaneous"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "UFGA7802.SBX").write_text(soybean_filex(), encoding="latin-1")
    codes = ("VBC5", "PSTM", "PRTM", "PRP", "SGSB", "CCCC")
    masks = ("110000", "101000", "001100", "100001", "000011", "010110", "111111")
    curves = (
        (70, ("4.0", "15.0", "0.4", "4.0", "0.5", "2.0")),
        (82, ("7.0", "21.0", "0.7", "10.0", "1.0", "3.0")),
        (94, ("3.0", "28.0", "0.3", "6.0", "0.6", "1.5")),
    )
    lines = [
        "*EXP. DATA (T): UFGA7802SB pest variant simultaneous",
        "",
        "@TRNO   DATE" + "".join(f"{code:>6}" for code in codes),
    ]
    for trt, mask in enumerate(masks, 1):
        for dap, values in curves:
            row = "".join(
                f"{(value if on == '1' else '-99'):>6}"
                for on, value in zip(mask, values, strict=True)
            )
            lines.append(f"{trt:6d}{78166 + dap:6d}{row}")
    (folder / "UFGA7802.SBT").write_text("\n".join(lines) + "\n")

    folder = out / "maize" / "simultaneous"
    folder.mkdir(parents=True, exist_ok=True)
    maize = DATA / "iuaf9902_experiment"
    filex = (maize / "IUAF9902.MZX").read_bytes()
    (folder / "IUAF9902.MZX").write_bytes(filex)
    codes = ("ALMD", "PLMD", "PSMD", "PRTD", "PSDD", "PASM")
    peaks = [
        (2, 3, 0, 0, 0, 0),
        (0, 4, 3, 0, 0, 0),
        (0, 3, 0, 4, 0, 0),
        (1, 0, 2, 4, 0, 0),
        (0, 0, 2, 0, 4, 0),
        (0, 3, 0, 0, 2, 25),
        (2, 3, 2, 3, 4, 20),
    ]
    lines = [
        "*EXP. DATA (T): IUAF9902MZ pest variant simultaneous",
        "",
        "@TRNO   DATE" + "".join(f"{code:>6}" for code in codes),
    ]
    for trt, peak in enumerate(peaks, 1):
        center = 195 + 8 * trt
        for day, factor in [(center - 3, 0), (center, 1), (center + 3, 0)]:
            levels = [v * factor if v else -99 for v in peak]
            lines.append(f"{trt:6d}{99000 + day:6d}" + "".join(f"{v:6d}" for v in levels))
    (folder / "IUAF9902.MZT").write_text("\n".join(lines) + "\n")


def main(out: Path) -> None:
    filex = soybean_filex()
    standard = (PACKAGE / "SBGRO048.PST").read_text(encoding="latin-1")
    for name, (added, columns) in SOYBEAN.items():
        folder = out / "soybean" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "UFGA7802.SBX").write_text(filex, encoding="latin-1")
        title = f"UFGA7802SB pest variant {name}"
        (folder / "UFGA7802.SBT").write_text(file_t(title, 1978, 166, columns, 7))
        if added:
            (folder / "SBGRO048.PST").write_text(
                standard.rstrip("\n") + "\n" + pest_lines(SOYBEAN_PESTS), encoding="latin-1"
            )
    folder = out / "soybean" / "stops"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "UFGA7802.SBX").write_text(filex, encoding="latin-1")
    title = "UFGA7802SB pest variant stops"
    (folder / "UFGA7802.SBT").write_text(file_t(title, 1978, 166, SOYBEAN_STOPS, 3))
    (folder / "SBGRO048.PST").write_text(
        standard.rstrip("\n") + "\n" + pest_lines(SOYBEAN_PESTS), encoding="latin-1"
    )
    folder = out / "soybean" / "layout"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "UFGA7802.SBX").write_text(filex, encoding="latin-1")
    (folder / "UFGA7802.SBT").write_text(SOYBEAN_LAYOUT)
    filex = (DATA / "iuaf9902_experiment" / "IUAF9902.MZX").read_text(encoding="latin-1")
    standard = (PACKAGE / "MZCER048.PST").read_text(encoding="latin-1")
    for name, columns in MAIZE.items():
        folder = out / "maize" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "IUAF9902.MZX").write_text(filex, encoding="latin-1")
        title = f"IUAF9902MZ pest variant {name}"
        (folder / "IUAF9902.MZT").write_text(file_t(title, 1999, 147, columns, 7))
        (folder / "MZCER048.PST").write_text(
            standard.rstrip("\n") + "\n" + pest_lines(MAIZE_PESTS), encoding="latin-1"
        )
    simultaneous(out)
    sessions(out)


BATCH = (
    "$BATCH({kind})\n@FILEX" + " " * 88 + "TRTNO     RP     SQ     OP     CO\n"
)  # A batch file of DSSAT-CSM: its lines follow


def batch(kind: str, *runs: tuple[str, int, int]) -> str:
    """Return a batch file: the FileX, the treatment and the sequence number of each run."""
    lines = [f"{filex:<92s}{trt:7d}      1{sq:7d}      0      0\n" for filex, trt, sq in runs]
    return BATCH.format(kind=kind) + "".join(lines)


def changed(text: str, *changes: tuple[str, str]) -> str:
    """Return a FileX with parts of its lines replaced, each of which must be there."""
    for old, new in changes:
        assert old in text, old
        text = text.replace(old, new)
    return text


def sessions(out: Path) -> None:
    """Write the runs over seasons, in sequences and with phosphorus."""
    filex = soybean_filex()
    # The canopy photosynthesis, with the pests of `standard_2`
    folder = out / "soybean" / "canopy"
    folder.mkdir(parents=True, exist_ok=True)
    photo = " 1 ME              M     M     E     R     S     {}     R"
    (folder / "UFGA7802.SBX").write_text(
        changed(filex, (photo.format("L"), photo.format("C"))), encoding="latin-1"
    )
    title = "UFGA7802SB pest variant standard_2"
    (folder / "UFGA7802.SBT").write_text(file_t(title, 1978, 166, SOYBEAN["standard_2"][1], 7))

    # Maize with automatic planting, with and without matching pest columns.
    maize = DATA / "iuaf9902_experiment"
    automatic = changed(
        (maize / "IUAF9902.MZX").read_text(encoding="latin-1"),
        (" 1 MA              R", " 1 MA              A"),
        ("00120 00200", "99119 99199"),
    )
    for name, observations in (
        ("autoplant", maize / "IUAF9902.MZT"),
        ("autonone", DATA / "inputs" / "UFGA8201.MZT"),
    ):
        folder = out / "maize" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "IUAF9902.MZX").write_text(
            "\n".join(line.rstrip() for line in automatic.split("\n")), encoding="latin-1"
        )
        (folder / "IUAF9902.MZT").write_bytes(observations.read_bytes())

    # Automatic planting, with the pests of `standard_2`
    folder = out / "soybean" / "autoplant"
    folder.mkdir(parents=True, exist_ok=True)
    plant = " 1 MA              {}     R     R     R     M"
    (folder / "UFGA7802.SBX").write_text(
        changed(filex, (plant.format("R"), plant.format("A"))), encoding="latin-1"
    )
    title = "UFGA7802SB pest variant standard_2"
    (folder / "UFGA7802.SBT").write_text(file_t(title, 1978, 166, SOYBEAN["standard_2"][1], 7))

    # Two seasons of treatment 7 of `standard_1` (mode N)
    folder = out / "soybean" / "seasonal"
    folder.mkdir(parents=True, exist_ok=True)
    start = " 1 GE              {}     1     S 78152  2150"
    (folder / "UFGA7802.SBX").write_text(
        changed(filex, (start.format(1), start.format(2))), encoding="latin-1"
    )
    title = "UFGA7802SB pest variant standard_1"
    (folder / "UFGA7802.SBT").write_text(file_t(title, 1978, 166, SOYBEAN["standard_1"][1], 7))
    (folder / "BATCH.v48").write_text(batch("SEASONAL", ("UFGA7802.SBX", 7, 0)))

    # A sequence of one crop (mode Q): the first treatment, with the lines of treatments 1
    # and 7 of `standard_3` as its pests (those of 7 after those of 1: not in order of date)
    folder = out / "soybean" / "sequence"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [
        line for line in filex.splitlines() if line[:9] not in [f" {n} 1 0 0 " for n in range(2, 8)]
    ]
    text = changed("\n".join(lines) + "\n", (" 1 1 0 0 PEST COLUMN 1", " 1 1 1 0 PEST COLUMN 1"))
    (folder / "UFGA7802.SQX").write_text(text, encoding="latin-1")
    title = "UFGA7802SB pest variant standard_3"
    rows = file_t(title, 1978, 166, SOYBEAN["standard_3"][1], 7).splitlines()
    rows = [
        row.replace("     7 ", "     1 ", 1)
        for row in rows
        if row[:7] not in [f"     {n} " for n in range(2, 7)]
    ]
    (folder / "UFGA7802.SQT").write_text("\n".join(rows) + "\n")
    (folder / "BATCH.v48").write_text(batch("SEQUENCE", ("UFGA7802.SQX", 1, 1)))

    # DSSAT's sequence of maize and fallow, three years, with pests in both components
    folder = out / "maize" / "sequence"
    folder.mkdir(parents=True, exist_ok=True)
    text = (DATA / "ebaf1101_sequence" / "EBAF1101.SQX").read_text(encoding="latin-1")
    options = " {} OP              Y     Y     Y     N     N     {}     N     Y     D"
    outputs = " {} OU              N     N     Y     1     Y     N     Y     Y     N     {}     Y"
    text = changed(
        text,
        (
            " 1 GE             12     2    S 11244  3517",
            " 1 GE              3     1    S 11244  3517",
        ),
        (
            " 2 GE             12     2     S 11244  2150",
            " 2 GE              3     1     S 11244  2150",
        ),
        *(
            (line.format(n, "N"), line.format(n, "Y"))
            for n in (1, 2)
            for line in (options, outputs)
        ),
    )
    (folder / "EBAF1101.SQX").write_text(text, encoding="latin-1")
    columns = [
        ("PLMD", [(30, "2.0"), (50, "2.0")]),
        ("PWPD", [(70, "1.0"), (80, "1.0")]),
        ("ARTD", [(90, "2.0"), (100, "2.0")]),
    ]
    # One treatment with the three pests: the lines of the "all pests" treatment, as the first
    rows = file_t("EBAF1101SQ pests in the maize of a sequence", 2011, 305, columns, 0)
    rows += "".join(
        f"     1 {2011 % 100 + (305 + dap > 365):02d}{(305 + dap - 1) % 365 + 1:03d}"
        + "".join(f"{value if k == index else '-99':>6s}" for k in range(3))
        + "\n"
        for index, (_, observations) in enumerate(columns)
        for dap, value in observations
    )
    (folder / "EBAF1101.SQT").write_text(rows)
    (folder / "BATCH.v48").write_text(
        batch("SEQUENCE", ("EBAF1101.SQX", 1, 1), ("EBAF1101.SQX", 1, 2))
    )

    # Maize with phosphorus (Wa, Ghana), started less than 300 days before its harvest
    folder = out / "maize" / "phosphorus"
    folder.mkdir(parents=True, exist_ok=True)
    text = (DATA / "ghwa0401_experiment" / "GHWA0401.MZX").read_text(encoding="latin-1")
    text = changed(
        text,
        (
            " 1 GE              1     1     S 03283  5242",
            " 1 GE              1     1     S 04100  5242",
        ),
        (
            " 1 OP              Y     Y     N     Y     N     N     N     N     M",
            " 1 OP              Y     Y     N     Y     N     Y     N     N     M",
        ),
        (
            " 1 OU              N     Y     Y     1     Y     Y     Y     Y     Y     N     Y",
            " 1 OU              N     Y     Y     1     Y     Y     Y     Y     Y     Y     Y",
        ),
    )
    (folder / "GHWA0401.MZX").write_text(text, encoding="latin-1")
    columns = [
        ("PLMD", [(30, "2.0"), (45, "2.0")]),
        ("ARTD", [(30, "1.0"), (40, "1.0")]),
        ("ASDD", [(80, "2.0"), (90, "2.0")]),
        ("PSMD", [(40, "2.0"), (50, "2.0")]),
        ("PWPD", [(50, "1.0"), (60, "1.0")]),
        ("PASM", [(60, "10.0"), (70, "10.0")]),
    ]
    rows = file_t("GHWA0401MZ pests with phosphorus", 2004, 169, columns, 0)
    rows += "".join(
        f"     1 04{169 + dap:03d}"
        + "".join(f"{value if k == index else '-99':>6s}" for k in range(6))
        + "\n"
        for index, (_, observations) in enumerate(columns)
        for dap, value in observations
    )
    (folder / "GHWA0401.MZT").write_text(rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
