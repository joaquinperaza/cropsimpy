"""Write the inputs of the CERES-Sorghum option runs: one folder per cell of the matrix.

The sorghum experiments distributed with DSSAT use few of the options that DSSAT-CSM accepts
with ``SGCER048``. Each cell of `CELLS` is a variant of one of them (``ITHY8001.SGX``,
``CSKU8201.SGX``, ``ITSA1415.SGX``, ``ITHY7501.SNX``) with one switch, method, management
rule or output control changed. This script writes the inputs of every cell:

    python tests/reference/sgcer_variants.py OUT [CELL ...]

writes ``OUT/<cell>/`` with the FileX, its FileA and FileT, the batch file of the modes that
take one, and the files that DSSAT-CSM reads from the folder in which it runs (a cultivar
file, a weather file). ``OUT/<cell>/COMMAND`` holds the arguments of ``dscsm048`` for the
cell. ``tests/data/README.md`` (section CERES-Sorghum) says how to run DSSAT-CSM in the
folders and how the references are packed; ``tests/reference/sgcer_matrix.py`` compares
cropsimpy with every output file of such a folder.
"""

import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

INPUTS = Path(__file__).resolve().parents[1] / "data" / "inputs"
CONTROLS = "*SIMULATION CONTROLS"


def put(text, section, code, value, level=None, row=None):
    """Write ``value`` under the header ``code`` in the data lines of a section of a FileX.

    The value is right-justified in the field that ends where the header code ends, as the
    fixed-column reads of the input module expect. ``level`` restricts the change to the lines
    of one level number, ``row`` to the n-th data line under each header.
    """
    lines = text.split("\n")
    inside = False
    span = None
    count = done = 0
    for i, line in enumerate(lines):
        if line.startswith("*"):
            inside = line.upper().startswith(section.upper())
            span = None
            continue
        if not inside:
            continue
        if line.startswith("@"):
            tokens = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", line)]
            span = None
            for k, (_, end, token) in enumerate(tokens):
                if token.lstrip("@").rstrip(".") == code:
                    span = (tokens[k - 1][1] if k else 0, end)
            count = 0
            continue
        if span and line.strip():
            if level is not None and int(line[:2]) != level:
                continue
            count += 1
            if row is not None and count != row:
                continue
            start, end = span
            line = line.ljust(end)
            lines[i] = line[:start] + str(value).rjust(end - start) + line[end:]
            done += 1
    if not done:
        raise ValueError(f"{section} {code}: no line to change")
    return "\n".join(lines)


def section(text, title, body):
    """Replace the section that starts with ``title`` (or add it before the controls)."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if line.startswith(title)), None)
    block = body.strip("\n").split("\n") + [""]
    if start is None:
        start = next(i for i, line in enumerate(lines) if line.startswith(CONTROLS))
        return "\n".join(lines[:start] + block + lines[start:])
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("*"))
    return "\n".join(lines[:start] + block + lines[end:])


@dataclass
class Cell:
    """One reference run: a base experiment, the changes, and the command of DSSAT-CSM."""

    base: str = "ITHY8001.SGX"
    edits: tuple = ()  # (section, code, value[, level[, row]]) or ("section", title, body)
    mode: str = "C"
    treatment: int = 1
    model: str = "SGCER048"
    batch: tuple = ()  # (treatment, rotation) lines of the batch file, for the batch modes
    files: dict = field(default_factory=dict)  # other files of the folder, by name
    name: str | None = None  # name of the FileX written, when it is not that of the base
    note: str = ""

    @property
    def filex(self):
        return self.name or self.base

    @property
    def command(self):
        if self.batch:
            return f"{self.model} {self.mode} BATCH.v48"
        if self.mode == "C":
            return f"{self.model} C {self.filex} {self.treatment}"
        return f"{self.model} {self.mode} {self.filex}"


def controls(**codes):
    """Edits of the simulation controls, by code (every level)."""
    return tuple((CONTROLS, code.upper(), value) for code, value in codes.items())


def factor(code, level, treatment=1):
    return ("*TREATMENTS", code, level, treatment)


CELLS: dict[str, Cell] = {}


def build(cell):
    text = (INPUTS / cell.base).read_text(encoding="latin-1").replace("\r\n", "\n")
    text = text.replace("\x1a", "")
    for edit in cell.edits:
        if edit[0] == "section":
            text = section(text, edit[1], edit[2])
        elif edit[0] == "call":
            text = edit[1](text)
        elif edit[0] == "*TREATMENTS":
            _, code, value, treatment = edit
            text = put(text, "*TREATMENTS", code, value, level=treatment)
        elif edit[1] == "WSTA":
            # The station is left-justified in its eight columns.
            text = put(text, edit[0], "WSTA", edit[2])
        else:
            text = put(text, *edit)
    return text


def write(out, name, cell):
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / cell.filex).write_text(build(cell), encoding="latin-1")
    for letter in "AT":
        source = INPUTS / (cell.base[:-1] + letter)
        if source.is_file() and (cell.filex[:-1] + letter) not in cell.files:
            (folder / (cell.filex[:-1] + letter)).write_bytes(source.read_bytes())
    for filename, content in cell.files.items():
        if content is not None:
            (folder / filename).write_text(content, encoding="latin-1")
    if cell.batch:
        kind = {"N": "SEASONAL", "Q": "SEQUENCE", "Y": "FORECAST"}.get(cell.mode, "BATCH")
        lines = [f"$BATCH({kind})", "", "@FILEX" + " " * 88 + "TRTNO     RP     SQ     OP     CO"]
        for treatment, rotation in cell.batch:
            lines.append(f"{cell.filex:<92s}{treatment:7d}{1:7d}{rotation:7d}{1:7d}{0:7d}")
        (folder / "BATCH.v48").write_text("\n".join(lines) + "\n")
    (folder / "COMMAND").write_text(cell.command + "\n")


def main():
    out = Path(sys.argv[1])
    names = sys.argv[2:] or list(CELLS)
    for name in names:
        write(out, name, CELLS[name])
    print(f"{len(names)} cells written to {out}")


# --- Simulation switches -------------------------------------------------------------------
CELLS["potential"] = Cell(edits=controls(water="N", nitro="N"))
CELLS["water_only"] = Cell(edits=controls(nitro="N"))
CELLS["potential_csku"] = Cell("CSKU8201.SGX", controls(water="N", nitro="N"), treatment=2)
CELLS["potential_itsa"] = Cell("ITSA1415.SGX", controls(water="N", nitro="N"), mode="A")
CELLS["water_only_csku_rainfed"] = Cell("CSKU8201.SGX", controls(nitro="N", irrig="N"))
CELLS["symbi_y"] = Cell(edits=controls(symbi="Y"))
CELLS["phosp_y_no_soil_p"] = Cell(edits=controls(phosp="Y"))
CELLS["potas_y"] = Cell(edits=controls(potas="Y"))
CELLS["co2_d"] = Cell(edits=controls(co2="D"))
CELLS["co2_w"] = Cell(edits=controls(co2="W"))

# --- Methods ----------------------------------------------------------------------------------
for _code in "FPSTDMHZ":
    CELLS[f"evapo_{_code.lower()}"] = Cell(edits=controls(evapo=_code))
CELLS["infil_r"] = Cell(edits=controls(infil="R"))
CELLS["infil_n"] = Cell(edits=controls(infil="N"))
CELLS["photo_l"] = Cell(edits=controls(photo="L"))
CELLS["photo_r"] = Cell(edits=controls(photo="R"))
CELLS["mesom_g"] = Cell(edits=controls(mesom="G"))
CELLS["mesev_s"] = Cell(edits=controls(mesev="S"))
CELLS["mesol_1"] = Cell(edits=controls(mesol="1"))
CELLS["mesol_3"] = Cell(edits=controls(mesol="3"))
CELLS["nswit_0"] = Cell(edits=controls(nswit="0"))
CELLS["nswit_8"] = Cell(edits=controls(nswit="8"))


# --- Planting ---------------------------------------------------------------------------------
OPS = controls(opout="Y")
AUTO = "*SIMULATION CONTROLS"


def auto(code, value):
    return (AUTO, code, value)


_WINDOW = (auto("PFRST", 80166),)
CELLS["plant_a"] = Cell(edits=OPS + controls(plant="A") + _WINDOW)
CELLS["plant_a_window_before_start"] = Cell(edits=OPS + controls(plant="A"))
CELLS["plant_a_fail"] = Cell(
    edits=OPS + controls(plant="A") + _WINDOW + (auto("PH2OL", 99), auto("PH2OU", 100))
)
CELLS["plant_f"] = Cell(
    edits=OPS + controls(plant="F") + _WINDOW + (auto("PH2OL", 99), auto("PH2OU", 100))
)
CELLS["plant_a_cold"] = Cell(edits=OPS + controls(plant="A") + _WINDOW + (auto("PSTMX", 20),))
CELLS["plant_a_dry_top"] = Cell(
    edits=OPS + controls(plant="A") + _WINDOW + (auto("PH2OL", 60), auto("PH2OD", 10))
)
CELLS["potential_plant_a"] = Cell(edits=OPS + controls(water="N", nitro="N", plant="A") + _WINDOW)
CELLS["potential_plant_f"] = Cell(
    edits=OPS + controls(water="N", nitro="N", plant="F") + _WINDOW + (auto("PSTMX", 20),)
)
for _code in "TPNRCBHIV":
    CELLS[f"plme_{_code.lower()}"] = Cell(
        edits=(
            ("*PLANTING", "PLME", _code),
            ("*PLANTING", "PLWT", 5),
            ("*PLANTING", "PAGE", 15),
            ("*PLANTING", "PENV", 25),
            ("*PLANTING", "PLPH", 2),
            ("*PLANTING", "SPRL", 3),
        )
    )
# What IPPLNT refuses: DSSAT-CSM stops before the run starts.
CELLS["plme_t_no_weight"] = Cell(edits=(("*PLANTING", "PLME", "T"),))
CELLS["plme_invalid"] = Cell(edits=(("*PLANTING", "PLME", "X"),))
CELLS["pldp_zero"] = Cell(edits=(("*PLANTING", "PLDP", 0),))
CELLS["pldp_over_100"] = Cell(edits=(("*PLANTING", "PLDP", 101),))
CELLS["plrd_negative"] = Cell(edits=(("*PLANTING", "PLRD", -45),))
CELLS["plrd_minus_90"] = Cell(edits=(("*PLANTING", "PLRD", -90),))
CELLS["population_missing"] = Cell(edits=(("*PLANTING", "PPOP", -99), ("*PLANTING", "PPOE", -99)))
CELLS["pdate_missing"] = Cell(edits=(("*PLANTING", "PDATE", -99),))
CELLS["plds_h"] = Cell(edits=(("*PLANTING", "PLDS", "H"),))
CELLS["plds_u"] = Cell(edits=(("*PLANTING", "PLDS", "U"),))
CELLS["plrs_missing"] = Cell(edits=(("*PLANTING", "PLRS", -99),))
CELLS["plrd_45"] = Cell(edits=(("*PLANTING", "PLRD", 45),))
CELLS["ppoe_missing"] = Cell(edits=(("*PLANTING", "PPOE", -99),))
CELLS["ppop_missing"] = Cell(edits=(("*PLANTING", "PPOP", -99),))
CELLS["start_p"] = Cell(edits=controls(start="P"))
CELLS["start_e"] = Cell(edits=controls(start="E") + (("*PLANTING", "EDATE", 80174),))
CELLS["edate_given"] = Cell(edits=(("*PLANTING", "EDATE", 80176),))
CELLS["deep_sowing"] = Cell(edits=(("*PLANTING", "PLDP", 20),))

# --- Irrigation ----------------------------------------------------------------------------
CSKU = "CSKU8201.SGX"
for _code in "AFETPWN":
    CELLS[f"irrig_{_code.lower()}"] = Cell(CSKU, OPS + controls(irrig=_code))
CELLS["irrig_a_eff"] = Cell(
    CSKU,
    OPS
    + controls(irrig="A")
    + (
        auto("IMDEP", 40),
        auto("ITHRL", 60),
        auto("ITHRU", 90),
        auto("IMETH", "IR004"),
        auto("IREFF", ".75"),
    ),
)
CELLS["irrig_f_amount"] = Cell(
    CSKU, OPS + controls(irrig="F") + (auto("IRAMT", 25), auto("IREFF", ".8"), auto("ITHRL", 70))
)
_STAGES = """\
@N IRRIGATION  IMDEP ITHRL ITHRU IROFF IMETH IRAMT IREFF AVWAT IFREQ
 1 IR             20    40    90 GS000 IR001    10   .95    60     3
 1 IR             40    60   100 GS003 IR004    10    .9    80     2
 1 IR             60    50    80 GS005 IR001    10   .85    40     4"""


def stages(text, body=_STAGES):
    lines = text.split("\n")
    i = next(k for k, line in enumerate(lines) if line.startswith("@N IRRIGATION"))
    return "\n".join(lines[:i] + body.split("\n") + lines[i + 2 :])


CELLS["irrig_a_stages"] = Cell(CSKU, OPS + controls(irrig="A") + (("call", stages),))
CELLS["irrig_f_avwat"] = Cell(
    CSKU,
    OPS
    + controls(irrig="F")
    + (
        (
            "call",
            lambda text: stages(
                text,
                """\
@N IRRIGATION  IMDEP ITHRL ITHRU IROFF IMETH IRAMT IREFF AVWAT IFREQ
 1 IR             30    60   100 GS000 IR001    20     1   150     5
 1 IR             30    70   100 GS004 IR001    15     1   -99     2""",
            ),
        ),
    ),
)
_IRRIGATION = "*IRRIGATION AND WATER MANAGEMENT"
CELLS["irrig_d"] = Cell(
    CSKU,
    OPS
    + controls(irrig="D")
    + (
        (
            "section",
            _IRRIGATION,
            """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1    .9   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1    10 IR001    50
 1    25 IR004    40
 1    45 IR003    60
 1    60 IR002    45
 1    75 IR005    30
 1    90 IR001    50""",
        ),
    ),
)
CELLS["irrig_r_methods"] = Cell(
    CSKU,
    OPS
    + (
        (
            "section",
            _IRRIGATION,
            """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1   .75   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1 82156 IR001    50
 1 82166 IR002    50
 1 82177 IR003    50
 1 82189 IR004    50
 1 82200 IR005    50
 1 82211 IR001    50
 1 82221 IR004    50
 1 82230 IR005    20
 1 82239 IR003    50
 1 82248 IR002    50""",
        ),
    ),
)
CELLS["irrig_drip_depth"] = Cell(
    CSKU,
    OPS
    + (
        (
            "section",
            _IRRIGATION,
            """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL  IRLN IRSPC IROFS IRDEP
 1 82156 IR005    30     1    75     0    10
 1 82166 IR005    30     1    75     0    10
 1 82177 IR005    30     1    75     0    10
 1 82189 IR005    30     1    75     0    10
 1 82200 IR005    30     1    75     0    10
 1 82211 IR005    30     1    75     0    10
 1 82221 IR005    30     1    75     0    10
 1 82230 IR005    30     1    75     0    10""",
        ),
    ),
)
_FLOOD = """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1 82146 IR008     2
 1 82146 IR009   100
 1 82146 IR010     0
 1 82156 IR001    50
 1 82170 IR011    30
 1 82200 IR011     0
 1 82230 IR006    40"""
FULL = controls(vbose="D")
CELLS["flood"] = Cell(CSKU, FULL + (("section", _IRRIGATION, _FLOOD),))
CELLS["flood_puddled"] = Cell(
    CSKU, FULL + (("section", _IRRIGATION, _FLOOD.replace("IR010     0", "IR010     1")),)
)
CELLS["bund"] = Cell(
    CSKU,
    FULL
    + (
        (
            "section",
            _IRRIGATION,
            """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1 82146 IR009    60
 1 82156 IR001    50
 1 82166 IR001    50
 1 82177 IR006    50
 1 82189 IR001    50
 1 82200 IR001    50
 1 82211 IR006    50
 1 82221 IR001    50
 1 82230 IR001    50""",
        ),
    ),
)
CELLS["water_table"] = Cell(CSKU, FULL + (("*INITIAL", "ICWD", 100),))
CELLS["water_table_ir007"] = Cell(
    CSKU,
    FULL
    + (
        ("*INITIAL", "ICWD", 120),
        (
            "section",
            _IRRIGATION,
            """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1 82156 IR001    50
 1 82160 IR007   110
 1 82180 IR007    60
 1 82200 IR007   140
 1 82220 IR007   999
 1 82240 IR007   100""",
        ),
    ),
)
CELLS["drains"] = Cell(
    CSKU, FULL + (("*FIELDS", "FLDT", "DR002"), ("*FIELDS", "FLDD", 60), ("*FIELDS", "FLDS", 20))
)
CELLS["drains_water_table"] = Cell(
    CSKU,
    FULL
    + (
        ("*FIELDS", "FLDT", "DR002"),
        ("*FIELDS", "FLDD", 60),
        ("*FIELDS", "FLDS", 20),
        ("*INITIAL", "ICWD", 90),
    ),
)

# --- Fertilizer --------------------------------------------------------------------------------
_FERT = "*FERTILIZERS"
_HEAD = "*FERTILIZERS (INORGANIC)\n@F FDATE  FMCD  FACD  FDEP  FAMN  FAMP  FAMK  FAMC  FAMO  FOCD FERNAME\n"


def fert(rows):
    """A fertilizer section with level 1: (date, material, method, depth, N[, P[, K]])."""
    lines = []
    for date, material, method, depth, n, *more in rows:
        phosphorus = more[0] if more else 0
        potassium = more[1] if len(more) > 1 else 0
        lines.append(
            f" 1 {date:>5} {material} {method} {depth:>5} {n:>5} {phosphorus:>5} {potassium:>5}"
            "     0     0   -99 variant"
        )
    return ("section", _FERT, _HEAD + "\n".join(lines))


CELLS["ferti_n"] = Cell(edits=OPS + controls(ferti="N"), treatment=2)
CELLS["ferti_a"] = Cell(edits=OPS + controls(ferti="A"), treatment=2)
CELLS["ferti_f"] = Cell(edits=OPS + controls(ferti="F"), treatment=2)
CELLS["ferti_d"] = Cell(
    edits=OPS
    + controls(ferti="D")
    + (fert([(0, "FE005", "AP002", 5, 40), (29, "FE005", "AP002", 5, 40)]),)
)
CELLS["fert_types"] = Cell(
    edits=OPS
    + (
        fert(
            [
                ("80166", "FE002", "AP002", 10, 20),
                ("80166", "FE006", "AP002", 10, 15, 20),
                ("80170", "FE004", "AP009", 12, 25),
                ("80180", "FE010", "AP001", 0, 15),
                ("80185", "FE013", "AP002", 5, 0, 25),
                ("80185", "FE016", "AP002", 5, 0, 0, 30),
                ("80195", "FE017", "AP002", 8, 20, 0, 50),
                ("80200", "FE027", "AP004", 10, 20, 10, 10),
                ("80205", "FE008", "AP002", 10, 20),
                ("80210", "FE023", "AP003", 0, 20),
                ("80215", "FE050", "AP002", 10, 10),
                ("80220", "FE209", "AP002", 10, 10),
                ("80225", "FE003", "AP002", 10, 10),
                ("80230", "FE001", "AP002", 10, 10),
                ("80235", "FE007", "AP002", 10, 10),
                ("80240", "FE009", "AP002", 10, 10),
                ("80245", "FE011", "AP002", 10, 10),
                ("80250", "FE012", "AP002", 10, 10),
            ]
        ),
    )
)
CELLS["fert_methods"] = Cell(
    edits=OPS
    + (
        fert(
            [
                ("80166", "FE001", "AP001", 0, 10),
                ("80166", "FE001", "AP004", 20, 10),
                ("80170", "FE001", "AP005", 10, 10),
                ("80175", "FE001", "AP006", 0, 10),
                ("80180", "FE001", "AP007", 25, 10),
                ("80185", "FE005", "AP008", 5, 10),
                ("80190", "FE001", "AP010", 10, 10),
                ("80195", "FE005", "AP011", 0, 10),
                ("80200", "FE005", "AP012", 10, 10),
                ("80205", "FE005", "AP013", 20, 10),
                ("80210", "FE005", "AP014", 8, 10),
                ("80215", "FE005", "AP015", 15, 10),
                ("80220", "FE005", "AP016", 30, 10),
                ("80225", "FE005", "AP017", 12, 10),
                ("80230", "FE005", "AP018", 5, 10),
                ("80235", "FE019", "AP019", 3, 10),
                ("80240", "FE019", "AP020", 10, 10),
                ("80245", "FE001", "AP021", 10, 10),
                ("80250", "FE001", "AP009", 2, 10),
            ]
        ),
    )
)
CELLS["fert_slow_release"] = Cell(
    edits=OPS
    + (
        fert(
            [
                ("80166", "FE201", "AP002", 15, 40),
                ("80175", "FE206", "AP001", 0, 30),
                ("80190", "FE903", "AP004", 10, 30),
                ("80200", "FE001", "AP002", 15, 20),
                ("80210", "FE904", "AP002", 20, 30),
                ("80225", "FE909", "AP002", 10, 30),
            ]
        ),
    )
)
CELLS["fert_inhibitors"] = Cell(
    edits=OPS
    + (
        fert(
            [
                ("80166", "FE202", "AP001", 0, 40),
                ("80175", "FE203", "AP002", 20, 30),
                ("80190", "FE205", "AP002", 10, 30),
                ("80200", "FE204", "AP001", 0, 30),
                ("80215", "FE906", "AP002", 5, 20),
                ("80220", "FE908", "AP002", 30, 20),
            ]
        ),
    )
)
CELLS["fert_depths"] = Cell(
    edits=OPS
    + (
        fert(
            [
                ("80166", "FE005", "AP002", 0, 20),
                ("80170", "FE005", "AP002", 1, 20),
                ("80180", "FE005", "AP002", 40, 20),
                ("80190", "FE005", "AP002", 100, 20),
                ("80200", "FE005", "AP002", 300, 20),
            ]
        ),
    )
)
CELLS["fert_depth_missing"] = Cell(
    edits=OPS + (fert([("80166", "FE005", "AP002", 5, 20), ("80210", "FE005", "AP002", -99, 20)]),)
)
CELLS["fert_amount_missing"] = Cell(
    edits=OPS + (fert([("80166", "FE005", "AP002", 5, 20), ("80210", "FE005", "AP002", 5, -99)]),)
)

# --- Residue, tillage, chemicals, environment ---------------------------------------------
_RESIDUE = """\
*RESIDUES AND ORGANIC FERTILIZER
@R RDATE  RCOD  RAMT  RESN  RESP  RESK  RINP  RDEP  RMET RENAME
 1 80166 RE205  3000   .80   -99   -99    50    15 AP001 -99
 1 80166 RE003  1500   -99   -99   -99   -99    10 AP001 -99
 1 80180 RE001  2000  1.40   -99   -99   -99   -99 AP001 -99
 1 80210 RE002  1000  3.50   -99   -99    80     0 AP001 -99
 1 80240 RE111   800   -99   -99   -99    30    25 AP001 -99"""
_RESIDUE_DAP = (
    _RESIDUE.replace("80166", "    0")
    .replace("80180", "   11")
    .replace("80210", "   41")
    .replace("80240", "   71")
)
CELLS["resid_r"] = Cell(
    edits=FULL + controls(resid="R") + (("section", "*RESIDUES", _RESIDUE), factor("MR", 1))
)
CELLS["resid_d"] = Cell(
    edits=FULL + controls(resid="D") + (("section", "*RESIDUES", _RESIDUE_DAP), factor("MR", 1))
)
CELLS["resid_a"] = Cell(
    edits=FULL + controls(resid="A") + (("section", "*RESIDUES", _RESIDUE), factor("MR", 1))
)
CELLS["resid_n"] = Cell(
    edits=FULL + controls(resid="N") + (("section", "*RESIDUES", _RESIDUE), factor("MR", 1))
)
_TILLAGE = """\
*TILLAGE AND ROTATIONS
@T TDATE TIMPL  TDEP TNAME
 1 80166 TI003    20 Moldboard plow
 1 80167 TI009     8 Tandem disk
 1 80167 TI024     4 Roller packer, the same day
 1 80169 TI025     3 Drill
 1 80200 TI012    10 Row cultivator
 1 80230 TI014   2.5 Spike harrow"""
CELLS["till_y"] = Cell(
    edits=FULL + controls(till="Y") + (("section", "*TILLAGE", _TILLAGE), factor("MT", 1))
)
CELLS["till_n"] = Cell(
    edits=FULL + controls(till="N") + (("section", "*TILLAGE", _TILLAGE), factor("MT", 1))
)
CELLS["till_resid"] = Cell(
    edits=FULL
    + controls(till="Y", resid="R")
    + (
        ("section", "*TILLAGE", _TILLAGE),
        factor("MT", 1),
        ("section", "*RESIDUES", _RESIDUE),
        factor("MR", 1),
    )
)
CELLS["till_deep"] = Cell(
    edits=FULL
    + controls(till="Y")
    + (("section", "*TILLAGE", _TILLAGE.replace("TI003    20", "TI003   250")), factor("MT", 1))
)
CELLS["potential_till"] = Cell(
    edits=OPS
    + controls(till="Y", water="N", nitro="N")
    + (("section", "*TILLAGE", _TILLAGE), factor("MT", 1))
)
_CHEMICALS = """\
*CHEMICAL APPLICATIONS
@C CDATE CHCOD CHAMT  CHME CHDEP   CHT..CHNAME
 1 80167 CH001   1.5 AP002     5   -99  Herbicide before emergence
 1 80200 CH021   .75 AP001     0 PE007  Insecticide"""
CELLS["chem_y"] = Cell(
    edits=FULL
    + controls(chem="Y", chout="Y")
    + (("section", "*CHEMICAL", _CHEMICALS), factor("MC", 1))
)
_ENVIRONMENT = """\
*ENVIRONMENT MODIFICATIONS
@E ODATE EDAY  ERAD  EMAX  EMIN  ERAIN ECO2  EDEW  EWIND ENVNAME
 1 80170 A 0.5 M0.90 A 1.5 S 1.0 M1.25 A 100 S 1.0 M1.50 Start: add, subtract and multiply
 1 80200 S 0.5 A 2.0 S 2.0 A 0.5 A 2.0 M 1.5 A 2.0 S 9.0 CO2 multiplier truncated to 1
 1 80230 M1.05 R20.5 R  33 R  21 R 3.0 R 600 R  18 R  90 Replace every variable
 1 80250 R  13 A   0 M   1 A   0 S   0 A   0 A   0 A   0 Day length only"""
_ENVIRONMENT_OK = _ENVIRONMENT.replace(
    "S 0.5 A 2.0 S 2.0 A 0.5 A 2.0 M 1.5 A 2.0 S 9.0 CO2 multiplier truncated to 1",
    "S 0.5 A 2.0 A 2.0 S 0.5 A 2.0 M 1.5 A 2.0 S 9.0 CO2 multiplier truncated to 1",
)
CELLS["environment"] = Cell(
    edits=FULL + (("section", "*ENVIRONMENT", _ENVIRONMENT_OK), factor("ME", 1))
)
for _code in "FPSTDM":
    CELLS[f"environment_evapo_{_code.lower()}"] = Cell(
        edits=controls(evapo=_code)
        + (("section", "*ENVIRONMENT", _ENVIRONMENT_OK), factor("ME", 1))
    )
# The modified maximum temperature falls below the modified minimum on day 216 of 1980:
# DSSAT-CSM ends the season with error code 76.
CELLS["environment_abort"] = Cell(
    edits=FULL + (("section", "*ENVIRONMENT", _ENVIRONMENT), factor("ME", 1))
)

# --- Harvest -------------------------------------------------------------------------------------


def harvest(date, stage="GS000", hpc=-99, hbpc=-99):
    return (
        (
            "section",
            "*HARVEST",
            (
                "*HARVEST DETAILS\n@H HDATE  HSTG  HCOM HSIZE   HPC  HBPC HNAME\n"
                f" 1 {date:>5} {stage}   -99   -99 {hpc:>5} {hbpc:>5} -99"
            ),
        ),
        factor("MH", 1),
    )


CELLS["harvs_r_late"] = Cell(edits=OPS + controls(harvs="R") + harvest("80300", hpc=95, hbpc=50))
CELLS["harvs_r_grain_fill"] = Cell(edits=OPS + controls(harvs="R") + harvest("80259"))
CELLS["harvs_r_vegetative"] = Cell(edits=OPS + controls(harvs="R") + harvest("80229"))
CELLS["harvs_d_140"] = Cell(edits=OPS + controls(harvs="D") + harvest("140"))
CELLS["harvs_d_90"] = Cell(edits=OPS + controls(harvs="D") + harvest("90"))
CELLS["harvs_d_60"] = Cell(edits=OPS + controls(harvs="D") + harvest("60", hpc=80, hbpc=30))
for _stage in range(1, 7):
    CELLS[f"harvs_g_{_stage}"] = Cell(
        edits=OPS + controls(harvs="G") + harvest("80300", stage=f"GS00{_stage}")
    )
CELLS["harvs_x"] = Cell(edits=OPS + controls(harvs="X") + harvest("80259"))
CELLS["harvs_a"] = Cell(
    edits=OPS
    + controls(harvs="A")
    + (auto("HFRST", 5), auto("HLAST", 80330), auto("HPCNP", 80), auto("HPCNR", 20))
)
CELLS["harvs_a_late"] = Cell(
    edits=OPS + controls(harvs="A") + (auto("HFRST", 40), auto("HLAST", 80330))
)
CELLS["harvs_a_wet"] = Cell(
    edits=OPS
    + controls(harvs="A")
    + (auto("HFRST", 0), auto("HLAST", 80300), auto("PH2OL", 99), auto("PH2OU", 100))
)
CELLS["harvs_a_window_before"] = Cell(
    edits=OPS + controls(harvs="A") + (auto("HFRST", 0), auto("HLAST", 80250))
)
CELLS["harvs_m_fractions"] = Cell(edits=OPS + (auto("HPCNP", 75), auto("HPCNR", 40)))


# --- Output controls ---------------------------------------------------------------------------
for _code, _value in (
    ("ovvew", "N"), ("ovvew", "E"), ("sumry", "N"), ("grout", "N"), ("caout", "Y"),
    ("waout", "N"), ("niout", "N"), ("miout", "Y"), ("diout", "Y"), ("chout", "Y"),
    ("opout", "Y"), ("fname", "Y"),
):  # fmt: skip
    CELLS[f"{_code}_{_value.lower()}"] = Cell(edits=controls(**{_code: _value}))
for _value in "0NYDA":
    CELLS[f"vbose_{_value.lower()}"] = Cell(edits=controls(vbose=_value))
    CELLS[f"vbose_{_value.lower()}_itsa"] = Cell(
        "ITSA1415.SGX", controls(vbose=_value), treatment=6
    )
for _value in (0, 2, 5, 10, 50):
    CELLS[f"fropt_{_value}"] = Cell(edits=controls(fropt=_value, opout="Y"))
CELLS["fropt_7_itsa"] = Cell("ITSA1415.SGX", controls(fropt=7), treatment=6)
CELLS["fropt_3_vbose_d"] = Cell(edits=controls(fropt=3, vbose="D"))
CELLS["fmopt_c"] = Cell(edits=controls(fmopt="C"))
CELLS["fmopt_c_vbose_d"] = Cell(edits=controls(fmopt="C", vbose="D"))
CELLS["fmopt_c_itsa"] = Cell("ITSA1415.SGX", controls(fmopt="C", vbose="D"), treatment=6)
CELLS["fmopt_c_fropt_4"] = Cell(edits=controls(fmopt="C", fropt=4))
CELLS["fmopt_c_potential"] = Cell(edits=controls(fmopt="C", water="N", nitro="N"))
CELLS["all_outputs_off"] = Cell(
    edits=controls(
        ovvew="N",
        sumry="N",
        grout="N",
        caout="N",
        waout="N",
        niout="N",
        miout="N",
        diout="N",
        chout="N",
        opout="N",
    )
)
CELLS["niout_n_itsa"] = Cell("ITSA1415.SGX", controls(niout="N"), treatment=6)
CELLS["miout_n_itsa"] = Cell("ITSA1415.SGX", controls(miout="N"), treatment=6)
CELLS["grout_n_itsa"] = Cell("ITSA1415.SGX", controls(grout="N"), treatment=6)
CELLS["waout_n_itsa"] = Cell("ITSA1415.SGX", controls(waout="N"), treatment=6)

# --- Run modes ----------------------------------------------------------------------------------
CELLS["mode_a_ithy"] = Cell(mode="A", edits=FULL)
CELLS["mode_a_csku"] = Cell(CSKU, FULL, mode="A")
CELLS["mode_a_itsa"] = Cell("ITSA1415.SGX", FULL, mode="A")
CELLS["mode_b_one_treatment"] = Cell(mode="B", batch=((2, 0),), edits=OPS)
CELLS["mode_b_reversed"] = Cell(mode="B", batch=((3, 0), (1, 0), (2, 0)), edits=OPS)
CELLS["mode_c_trt3"] = Cell(treatment=3, edits=FULL)


# --- Genotype files -------------------------------------------------------------------------------


def _genotype(name):
    return (INPUTS / name).read_text(encoding="latin-1").replace("\r\n", "\n")


def cultivar(ident="IB0026", **changes):
    """``SGCER048.CUL`` with coefficients of one entry changed (format 800 of ``IPVAR``)."""
    codes = [
        "P1",
        "P2",
        "P2O",
        "P2R",
        "PANTH",
        "P3",
        "P4",
        "P5",
        "PHINT",
        "G1",
        "G2",
        "PBASE",
        "PSAT",
    ]
    lines = _genotype("SGCER048.CUL").split("\n")
    for i, line in enumerate(lines):
        if line.startswith(ident):
            line = line.rstrip().ljust(36 + 6 * 11)
            for code, value in changes.items():
                start = 36 + 6 * codes.index(code)
                line = line.ljust(start + 6)
                line = line[:start] + f"{value:>6}" + line[start + 6 :]
            lines[i] = line.rstrip()
    return "\n".join(lines)


def ecotype(ident="IB0001", **changes):
    """``SGCER048.ECO`` with coefficients of one entry changed."""
    codes = ["TBASE", "TOPT", "ROPT", "GDDE", "RUE", "KCAN", "STPC", "RTPC", "TILFC", "PLAM"]
    lines = _genotype("SGCER048.ECO").split("\n")
    for i, line in enumerate(lines):
        if line.startswith(ident):
            for code, value in changes.items():
                start = 24 + 6 * codes.index(code)
                line = line.ljust(start + 6)
                line = line[:start] + f"{value:>6}" + line[start + 6 :]
            lines[i] = line.rstrip()
    return "\n".join(lines)


def station(text, code="SGTS"):
    """Edits that move the field to a weather station with one year of weather."""
    return (("*FIELDS", "WSTA", f"{code:<8s}"),)


# One year of weather under a station code of its own: the weather ends on the last day of
# 1980 and DSSAT-CSM finds no file for 1981.
ONE_YEAR = {"SGTS8001.WTH": _genotype("ITHY8001.WTH")}
SHORT = station(None)

CELLS["pbase_ends_stage_2"] = Cell(
    files={"SGCER048.CUL": cultivar(PBASE="12.00", PSAT="11.00")}, edits=OPS
)
CELLS["pbase_never_ends_stage_2"] = Cell(
    files={"SGCER048.CUL": cultivar(PBASE="16.00", PSAT="12.50")} | ONE_YEAR, edits=OPS + SHORT
)
CELLS["pbase_psat_above"] = Cell(
    files={"SGCER048.CUL": cultivar(PBASE="11.00", PSAT="12.00")} | ONE_YEAR, edits=OPS + SHORT
)
CELLS["pbase_alone"] = Cell(files={"SGCER048.CUL": cultivar(PBASE="12.00")})
CELLS["psat_alone"] = Cell(files={"SGCER048.CUL": cultivar(PSAT="11.00")})
CELLS["pbase_potential"] = Cell(
    files={"SGCER048.CUL": cultivar(PBASE="12.00", PSAT="11.00")},
    edits=controls(water="N", nitro="N"),
)
for _g2 in ("5.954", "5.98", "5.95"):
    CELLS[f"g2_{_g2.replace('.', '')}"] = Cell(files={"SGCER048.CUL": cultivar(G2=_g2)})
CELLS["p3_blank"] = Cell(files={"SGCER048.CUL": cultivar(P3="")})
CELLS["p5_zero"] = Cell(files={"SGCER048.CUL": cultivar(P5="0.0")})
CELLS["phint_zero"] = Cell(files={"SGCER048.CUL": cultivar(PHINT="0.0")})
CELLS["g1_large_tillers"] = Cell(
    files={"SGCER048.CUL": cultivar(G1="15.0"), "SGCER048.ECO": ecotype(TILFC="1.0")}
)
CELLS["ecotype_missing"] = Cell(
    files={
        "SGCER048.CUL": _genotype("SGCER048.CUL").replace(
            "IB0026 CSH-1                . IB0001", "IB0026 CSH-1                . IB0009"
        )
    }
)
CELLS["ecotype_plam_zero"] = Cell(files={"SGCER048.ECO": ecotype(PLAM="0.")})
CELLS["ecotype_plam_zero_other"] = Cell(
    "ITSA1415.SGX", files={"SGCER048.ECO": ecotype(PLAM="0.")}, treatment=1
)
CELLS["ecotype_tbase_topt"] = Cell(
    files={"SGCER048.ECO": ecotype(TBASE="10.0", TOPT="30.0", ROPT="32.0", GDDE="8.0")}
)
CELLS["ecotype_rue_kcan"] = Cell(
    files={"SGCER048.ECO": ecotype(RUE="4.0", KCAN="0.60", STPC="0.200", RTPC="0.300")}
)
CELLS["cultivar_missing"] = Cell(edits=(("*CULTIVARS", "INGENO", "ZZ9999"),))

# --- Ends of the season that the examples never reach -----------------------------------------
CELLS["weather_ends_before_stage"] = Cell(
    files=ONE_YEAR, edits=OPS + SHORT + controls(harvs="G") + harvest("80300", stage="GS005")
)
CELLS["dry_seed"] = Cell(
    CSKU,
    OPS + controls(irrig="N") + (("*INITIAL", "SH2O", ".100"), ("*FIELDS", "WSTA", "SGTS    ")),
    files={
        "SGTS8201.WTH": "\n".join(
            line[:6] + "  0.0" + line[11:] if False else line
            for line in _genotype("CSKU8201.WTH").split("\n")
        )
    },
)


def weather(name, changes):
    """A weather file with days changed: {yyddd: (srad, tmax, tmin, rain)}."""
    lines = _genotype(name).split("\n")
    for i, line in enumerate(lines):
        day = line[:5]
        if day in changes:
            srad, tmax, tmin, rain = changes[day]
            lines[i] = f"{day}{srad:6.1f}{tmax:6.1f}{tmin:6.1f}{rain:6.1f}" + line[29:]
    return "\n".join(lines)


CELLS["cold_day_grain_filling"] = Cell(
    edits=OPS + SHORT + controls(water="N", nitro="N"),
    files={"SGTS8001.WTH": weather("ITHY8001.WTH", {"80250": (10.0, 7.0, 2.0, 0.0)})},
)
CELLS["cold_day_grain_filling_water"] = Cell(
    edits=OPS + SHORT,
    files={"SGTS8001.WTH": weather("ITHY8001.WTH", {"80250": (10.0, 7.0, 2.0, 0.0)})},
)

# --- Pests ---------------------------------------------------------------------------------------
PESTS = controls(dises="Y", diout="Y", opout="Y")


def file_t(codes, rows, treatments=(1,)):
    """A FileT with pest observations: rows of (yyddd, value...) for every treatment."""
    lines = ["*EXP.DATA (T): ITHY8001SG pest damage to sorghum", ""]
    lines.append("@TRNO   DATE" + "".join(f"{code:>6s}" for code in codes))
    for treatment in treatments:
        for date, *values in rows:
            lines.append(f"{treatment:6d} {date:>5}" + "".join(f"{value:6g}" for value in values))
    return "\n".join(lines) + "\n"


_DATES = ("80180", "80195", "80210", "80225", "80240", "80255", "80270")
CELLS["pest_leaf_stem"] = Cell(
    edits=PESTS,
    files={
        "ITHY8001.SGT": file_t(
            ["ALMD", "ALAD", "PLMD", "PLAD", "ASMD", "PSMD"],
            [(d, 1 + k % 3, 100 * (k % 2), 2, 1.5, 0.5 * k, 1) for k, d in enumerate(_DATES)],
        )
    },
)
CELLS["pest_root_seed_plants"] = Cell(
    edits=PESTS,
    files={
        "ITHY8001.SGT": file_t(
            ["ARTD", "PRTD", "ASDD", "PSDD", "NWPD", "PWPD"],
            [(d, 0.5, 2, 0.4 * k, 1.5, 0.2, 1) for k, d in enumerate(_DATES)],
        )
    },
)
CELLS["pest_assimilate"] = Cell(
    edits=PESTS,
    files={"ITHY8001.SGT": file_t(["PASM"], [(d, 10 + 5 * k) for k, d in enumerate(_DATES)])},
)
for _pest in [
    "ALMD",
    "ALAD",
    "PLMD",
    "PLAD",
    "ASMD",
    "PSMD",
    "ARTD",
    "PRTD",
    "ASDD",
    "PSDD",
    "NWPD",
    "PWPD",
    "PASM",
]:
    _rate = 30 if _pest == "PASM" else 5 if _pest[0] == "P" else 300 if _pest == "ALAD" else 2
    CELLS[f"pest_{_pest.lower()}"] = Cell(
        edits=PESTS,
        files={
            "ITHY8001.SGT": file_t(
                [_pest], [(d, _rate if k % 3 else 0) for k, d in enumerate(_DATES)]
            )
        },
    )
CELLS["pest_session"] = Cell(
    mode="A",
    edits=PESTS,
    files={
        "ITHY8001.SGT": file_t(
            ["PLMD", "PSMD", "PRTD", "PSDD", "PWPD", "PASM"],
            [(d, 2, 1, 1, 2, 3, 15) for d in _DATES],
            treatments=(1, 2, 3),
        )
    },
)
CELLS["pest_potential"] = Cell(
    edits=PESTS + controls(water="N", nitro="N"),
    files={
        "ITHY8001.SGT": file_t(
            ["PLMD", "PSMD", "PRTD", "PSDD", "PWPD", "PASM"],
            [(d, 2, 1, 1, 2, 3, 15) for d in _DATES],
        )
    },
)
CELLS["pest_no_file_t"] = Cell(edits=PESTS, files={"ITHY8001.SGT": None})
CELLS["pest_file_t_without_pests"] = Cell(edits=PESTS)
CELLS["pest_phosphorus"] = Cell(
    "ITSA1415.SGX",
    PESTS,
    treatment=6,
    files={
        "ITSA1415.SGT": file_t(
            ["PLMD", "PSMD", "PRTD", "PSDD", "PWPD", "PASM"],
            [(d, 2, 1, 1, 2, 3, 15) for d in ("14190", "14210", "14230", "14250", "14270")],
            treatments=(6,),
        )
    },
)
CELLS["pest_day_301"] = Cell(
    edits=PESTS
    + controls(sdate="80001")
    + (("*PLANTING", "PDATE", "80230"), ("*INITIAL", "ICDAT", "80001")),
    files={"ITHY8001.SGT": file_t(["PLMD"], [("80250", 2), ("80300", 2)])},
)

# --- Weather sources --------------------------------------------------------------------------
CELLS["wther_w"] = Cell(edits=OPS + controls(wther="W"))
CELLS["wther_s"] = Cell(edits=OPS + controls(wther="S"))
CELLS["wther_g"] = Cell(
    edits=OPS + controls(wther="G"), files={"ITHY8001.WTG": _genotype("ITHY8001.WTH")}
)
CELLS["wther_w_csku"] = Cell(CSKU, OPS + controls(wther="W"))


# Milder pests, which the crop survives to maturity
CELLS["pest_almd_mild"] = Cell(
    edits=PESTS,
    files={"ITHY8001.SGT": file_t(["ALMD"], [(d, 0.3) for d in _DATES[2:]])},
)
CELLS["pest_artd_mild"] = Cell(
    edits=PESTS,
    files={"ITHY8001.SGT": file_t(["ARTD"], [(d, 0.2) for d in _DATES[2:]])},
)
CELLS["pest_nwpd_mild"] = Cell(
    edits=PESTS,
    files={"ITHY8001.SGT": file_t(["NWPD"], [(d, 0.05) for d in _DATES[2:]])},
)
CELLS["pest_all_six_a"] = Cell(
    edits=PESTS + FULL,
    files={
        "ITHY8001.SGT": file_t(
            ["ALMD", "ALAD", "PLMD", "PLAD", "ASMD", "PSMD"],
            [(d, 0.2, 20, 1, 1.5, 0.1, 1) for d in _DATES[2:]],
        )
    },
)
CELLS["pest_all_six_b"] = Cell(
    edits=PESTS + FULL,
    files={
        "ITHY8001.SGT": file_t(
            ["ARTD", "PRTD", "ASDD", "PSDD", "NWPD", "PWPD"],
            [(d, 0.1, 2, 0.2, 1.5, 0.05, 1) for d in _DATES[2:]],
        )
    },
)

# --- Seasonal runs (mode N) -------------------------------------------------------------------
SNX = "ITHY7501.SNX"
DAILY_OUTPUTS = controls(
    fname="N", ovvew="Y", grout="Y", waout="Y", niout="Y", vbose="Y", opout="Y"
)
CELLS["seasonal_distributed"] = Cell(SNX, mode="N", batch=((1, 0), (2, 0), (3, 0)))
CELLS["seasonal_daily"] = Cell(
    SNX, DAILY_OUTPUTS + controls(nyers=4), mode="N", batch=((1, 0), (3, 0))
)
CELLS["seasonal_century"] = Cell(
    SNX, DAILY_OUTPUTS + controls(nyers=3, mesom="P", vbose="D"), mode="N", batch=((2, 0),)
)
CELLS["seasonal_plant_a"] = Cell(
    SNX,
    DAILY_OUTPUTS + controls(nyers=5, plant="A") + (auto("PFRST", 75166), auto("PLAST", 75200)),
    mode="N",
    batch=((2, 0),),
)
CELLS["seasonal_harvest_a_irrig_a"] = Cell(
    SNX,
    DAILY_OUTPUTS
    + controls(nyers=3, plant="A", harvs="A", irrig="A", resid="A")
    + (auto("PFRST", 75166), auto("PLAST", 75200), auto("HFRST", 0), auto("HLAST", 75330)),
    mode="N",
    batch=((3, 0),),
)
CELLS["seasonal_wgen"] = Cell(
    SNX, DAILY_OUTPUTS + controls(nyers=3, wther="W"), mode="N", batch=((1, 0), (2, 0))
)
CELLS["seasonal_simmeteo"] = Cell(
    SNX, DAILY_OUTPUTS + controls(nyers=3, wther="S"), mode="N", batch=((2, 0),)
)
CELLS["seasonal_pests_destroy_plants"] = Cell(
    SNX,
    DAILY_OUTPUTS + controls(nyers=3, dises="Y", diout="Y"),
    mode="N",
    batch=((1, 0),),
    files={"ITHY7501.SNT": file_t(["PWPD"], [("75200", 5), ("75210", 5), ("75220", 0)])},
)
CELLS["seasonal_mode_c"] = Cell(SNX, DAILY_OUTPUTS + controls(nyers=3), treatment=2)
CELLS["seasonal_harvest_before_maturity"] = Cell(
    SNX,
    DAILY_OUTPUTS + controls(nyers=3, harvs="D") + harvest("60"),
    mode="N",
    batch=((1, 0),),
)
CELLS["seasonal_deep_sowing"] = Cell(
    SNX,
    DAILY_OUTPUTS + controls(nyers=2) + (("*PLANTING", "PLDP", 20),),
    mode="N",
    batch=((1, 0),),
)
CELLS["seasonal_pests_all_plants"] = Cell(
    SNX,
    DAILY_OUTPUTS + controls(nyers=2, dises="Y", diout="Y"),
    mode="N",
    batch=((1, 0),),
    files={"ITHY7501.SNT": file_t(["PWPD"], [("75200", 100), ("75203", 100), ("75204", 0)])},
)


def all_treatments(code, level):
    return tuple(factor(code, level, treatment) for treatment in (1, 2, 3))


CELLS["session_harvest_60"] = Cell(
    mode="A",
    edits=FULL + controls(harvs="D") + harvest("60") + all_treatments("MH", 1),
)
CELLS["session_harvest_90"] = Cell(
    mode="A",
    edits=OPS + controls(harvs="D") + harvest("90") + all_treatments("MH", 1),
)
CELLS["session_deep_sowing_then_normal"] = Cell(
    mode="A",
    edits=OPS
    + (
        (
            "section",
            "*PLANTING",
            """\
*PLANTING DETAILS
@P PDATE EDATE  PPOP  PPOE  PLME  PLDS  PLRS  PLRD  PLDP  PLWT  PAGE  PENV  PLPH  SPRL                        PLNAME
 1 80169   -99    18    18     S     R    45     0    20   -99   -99   -99   -99     0                        -99
 2 80169   -99    18    18     S     R    45     0     5   -99   -99   -99   -99     0                        -99""",
        ),
        factor("MP", 2, 2),
        factor("MP", 2, 3),
    ),
)

# --- Yield forecast (mode Y) ------------------------------------------------------------------


def forecast(date, year=85, years=4, **more):
    """ITHY8001.SGX moved to another year, with a forecast date and an ensemble."""

    def move(text):
        text = text.replace("80165", f"{year}165").replace("80169", f"{year}169")
        text = text.replace("80185", f"{year}185").replace("80198", f"{year}198")
        text = text.replace("80162", f"{year}162").replace("80176", f"{year}176")
        text = text.replace("81168", f"{year + 1}168")
        lines = text.split("\n")
        out = []
        for line in lines:
            out.append(line)
            if line.startswith(" 1 HA "):
                out.append(
                    "@N SIMDATES    ENDAT    SDUR   FODAT  FSTRYR  FENDYR FWFILE           FONAME"
                )
                out.append(f" 1 SI                        {date:>7}")
        return "\n".join(out)

    return controls(nyers=years, opout="Y", **more) + (("call", move),)


CELLS["forecast"] = Cell(edits=forecast(1985220), mode="Y", batch=((1, 0), (2, 0)))
# A line of dates with a blank forecast date: DSSAT-CSM reads a date of zero and stops.
CELLS["forecast_blank_date"] = Cell(edits=forecast(""), mode="Y", batch=((2, 0),))
CELLS["forecast_at_start"] = Cell(edits=forecast(1985165), mode="Y", batch=((2, 0),))
CELLS["forecast_century_full"] = Cell(
    edits=forecast(1985200, years=3, vbose="D"), mode="Y", batch=((3, 0),)
)
CELLS["forecast_godwin"] = Cell(
    edits=forecast(1985230, years=3, mesom="G"), mode="Y", batch=((1, 0),)
)
CELLS["forecast_wgen"] = Cell(
    edits=forecast(1985220, years=3, wther="W"), mode="Y", batch=((2, 0),)
)
CELLS["forecast_plant_a"] = Cell(
    edits=forecast(1985190, years=3, plant="A") + (auto("PFRST", 85166), auto("PLAST", 85200)),
    mode="Y",
    batch=((2, 0),),
)


def harvests(*days):
    """A harvest section with a level for each treatment: its days after planting."""
    lines = ["*HARVEST DETAILS", "@H HDATE  HSTG  HCOM HSIZE   HPC  HBPC HNAME"]
    lines += [f"{n:2d} {day:>5} GS000   -99   -99   -99   -99 -99" for n, day in enumerate(days, 1)]
    return (("section", "*HARVEST", "\n".join(lines)),) + tuple(
        factor("MH", n, n) for n in range(1, len(days) + 1)
    )


# A crop that is harvested before maturity leaves its stage, its thermal time and other saved
# values to the next run of the session.
CELLS["session_mature_early_mature"] = Cell(
    mode="A", edits=FULL + controls(harvs="D") + harvests(140, 60, 140)
)
CELLS["session_early_stages"] = Cell(
    mode="A", edits=OPS + controls(harvs="D") + harvests(20, 40, 75)
)
CELLS["session_grain_fill_then_seedling"] = Cell(
    mode="A", edits=OPS + controls(harvs="D") + harvests(95, 3, 100)
)
CELLS["session_early_potential"] = Cell(
    mode="A", edits=OPS + controls(harvs="D", water="N", nitro="N") + harvests(60, 90, 140)
)
CELLS["session_early_water_only"] = Cell(
    mode="A", edits=OPS + controls(harvs="D", nitro="N") + harvests(60, 90, 140)
)
CELLS["session_early_phosphorus"] = Cell(
    "ITSA1415.SGX",
    FULL
    + controls(harvs="D")
    + (
        (
            "section",
            "*HARVEST",
            "*HARVEST DETAILS\n@H HDATE  HSTG  HCOM HSIZE   HPC  HBPC HNAME\n 1    70 GS000   -99   -99   -99   -99 -99",
        ),
    )
    + tuple(factor("MH", 1, n) for n in range(1, 17)),
    mode="A",
)
CELLS["session_mature_then_not_planted"] = Cell(
    mode="B",
    batch=((1, 0), (2, 0), (3, 0)),
    edits=OPS
    + (
        (
            "call",
            lambda text: text.replace(
                " 2 1 0 0 80 kg Urea-N Incorporated  1  1  0  2  1  0  2  0  0  0  0  0  1",
                " 2 1 0 0 80 kg Urea-N Incorporated  1  1  0  2  1  0  2  0  0  0  0  0  2",
            ),
        ),
        ("call", lambda text: _second_level(text)),
    ),
)


def _second_level(text):
    """Add a second level of simulation controls with a planting window that fails."""
    start = text.index("@N GENERAL")
    block = text[start:].rstrip("\n")
    second = "\n".join(
        (" 2" + line[2:]) if line[:2] == " 1" else line for line in block.split("\n")
    )
    second = put("*SIMULATION CONTROLS\n" + second, CONTROLS, "PLANT", "A")
    second = put(second, CONTROLS, "PFRST", 80166)
    second = put(second, CONTROLS, "PH2OL", 99)
    second = put(second, CONTROLS, "PH2OU", 100)
    second = second.split("\n", 1)[1]
    return text[:start] + block + "\n\n" + second + "\n"


CELLS["session_early_then_not_planted"] = Cell(
    mode="B",
    batch=((1, 0), (2, 0), (3, 0)),
    edits=OPS
    + controls(harvs="D")
    + harvests(60, 60, 60)
    + (
        (
            "call",
            lambda text: text.replace(
                " 2 1 0 0 80 kg Urea-N Incorporated  1  1  0  2  1  0  2  0  0  0  0  2  1",
                " 2 1 0 0 80 kg Urea-N Incorporated  1  1  0  2  1  0  2  0  0  0  0  2  2",
            ),
        ),
        ("call", lambda text: _second_level(text)),
    ),
)
CELLS["session_pests_early"] = Cell(
    mode="A",
    edits=PESTS + controls(harvs="D") + harvests(60, 90, 140),
    files={
        "ITHY8001.SGT": file_t(
            ["PLMD", "PSMD", "PRTD", "PSDD", "PWPD", "PASM"],
            [(d, 2, 1, 1, 2, 3, 15) for d in _DATES],
            treatments=(1, 2, 3),
        )
    },
)


def by_treatment(code, letters):
    """Give each treatment a level of simulation controls of its own, with one of ``letters``."""

    def change(text):
        start = text.index("@N GENERAL")
        block = text[start:].rstrip("\n").split("\n")
        levels = [
            "\n".join(f"{n:2d}{line[2:]}" if line[:2] == " 1" else line for line in block)
            for n in range(1, len(letters) + 1)
        ]
        text = text[:start] + "\n\n".join(levels) + "\n"
        for n, letter in enumerate(letters, 1):
            text = put(text, "*TREATMENTS", "SM", n, level=n)
            text = put(text, CONTROLS, code, letter, level=n)
        return text

    return (("call", change),)


# A switch that is off in some runs of a session: what the run before left stays
for _name, _switch, _letters in (
    ("session_nitro_nyn", "NITRO", "NYN"),
    ("session_water_nyn", "WATER", "NYN"),
    ("session_pests_yny", "DISES", "YNY"),
):
    _base = CELLS["session_pests_early" if _switch == "DISES" else "session_mature_early_mature"]
    CELLS[_name] = replace(_base, edits=_base.edits + by_treatment(_switch, _letters))


# --- Sequences (mode Q) ---------------------------------------------------------------------------
_SEQUENCE = """\
*EXP.DETAILS: ITHY7501SQ MAIZE-SORGHUM-SOYBEAN-SORGHUM ROTATION AT PATANCHERU

*GENERAL
@PEOPLE
 cropsimpy
@ADDRESS
 -99
@SITE
 PATANCHERU
@NOTES
 Hypothetical rotation for the CERES-Sorghum reference runs

*TREATMENTS                        -------------FACTOR LEVELS------------
@N R O C TNAME.................... CU FL SA IC MP MI MF MR MC MT ME MH SM
 1 1 0 0 MAIZE                      1  1  0  1  1  0  1  0  0  0  0  0  1
 1 2 0 0 SORGHUM AFTER MAIZE        2  1  0  0  2  0  2  0  0  0  0  0  2
 1 3 0 0 SOYBEAN                    3  1  0  0  3  0  0  0  0  0  0  0  3
 1 4 0 0 SORGHUM AFTER SOYBEAN      4  1  0  0  4  0  2  0  0  0  0  0  4

*CULTIVARS
@C CR INGENO CNAME
 1 MZ IB0035 McCurdy 84aa
 2 SG IB0026 CSH-1
 3 SB IB0051 PK-472
 4 SG IB0040 RS610

*FIELDS
@L ID_FIELD WSTA....  FLSA  FLOB  FLDT  FLDD  FLDS  FLST SLTX  SLDP  ID_SOIL    FLNAME
 1 ITHY0001 ITHY       -99     0 DR000     0     0 00000 -99    172  IBSG910085 -99
@L ...........XCRD ...........YCRD .....ELEV .............AREA .SLEN .FLWR .SLAS FLHST FHDUR
 1               0               0         0                 0     0     0     0 FH101   -99

*INITIAL CONDITIONS
@C   PCR ICDAT  ICRT  ICND  ICRN  ICRE  ICWD ICRES ICREN ICREP ICRIP ICRID ICNAME
 1    SG 75152   500     0     1     1   -99  1300    .5     0   100    10 -99
@C  ICBL  SH2O  SNH4  SNO3
 1    10   .08   4.5   2.8
 1    22   .09   3.5   4.8
 1    52  .135     3   4.5
 1    82   .16   3.5     5
 1   112  .175     2     2
 1   142    .2     1    .7
 1   172    .2     1    .6

*PLANTING DETAILS
@P PDATE EDATE  PPOP  PPOE  PLME  PLDS  PLRS  PLRD  PLDP  PLWT  PAGE  PENV  PLPH  SPRL                        PLNAME
 1 75176   -99     7     7     S     R    75     0     5   -99   -99   -99   -99     0                        -99
 2 75300   -99    18    18     S     R    45     0     5   -99   -99   -99   -99     0                        -99
 3 76176   -99    30    30     S     R    30     0     4   -99   -99   -99   -99     0                        -99
 4 76300   -99    18    18     S     R    45     0     5   -99   -99   -99   -99     0                        -99

*FERTILIZERS (INORGANIC)
@F FDATE  FMCD  FACD  FDEP  FAMN  FAMP  FAMK  FAMC  FAMO  FOCD FERNAME
 1 75176 FE005 AP002     5    60   -99   -99   -99   -99   -99 -99
 2 75300 FE005 AP002     5    40   -99   -99   -99   -99   -99 -99

*SIMULATION CONTROLS
"""
_SEQUENCE_CONTROLS = """\
@N GENERAL     NYERS NREPS START SDATE RSEED SNAME.................... SMODEL
 {n} GE          {nyers:>5} {nreps:>5}     S 75152  2150 {name:<25s}
@N OPTIONS     WATER NITRO SYMBI PHOSP POTAS DISES  CHEM  TILL   CO2
 {n} OP              Y     Y     {symbi}     N     N     N     N     N     M
@N METHODS     WTHER INCON LIGHT EVAPO INFIL PHOTO HYDRO NSWIT MESOM MESEV MESOL
 {n} ME              M     M     E     R     S     {photo}     R     1     {mesom}     R     2
@N MANAGEMENT  PLANT IRRIG FERTI RESID HARVS
 {n} MA              R     N     R     N     M
@N OUTPUTS     FNAME OVVEW SUMRY FROPT GROUT CAOUT WAOUT NIOUT MIOUT DIOUT VBOSE CHOUT OPOUT FMOPT
 {n} OU              N     Y     Y     1     Y     {caout}     Y     Y     N     N     {vbose}     N     Y     A

@  AUTOMATIC MANAGEMENT
@N PLANTING    PFRST PLAST PH2OL PH2OU PH2OD PSTMX PSTMN
 {n} PL          75169 75183    40   100    30    40    10
@N IRRIGATION  IMDEP ITHRL ITHRU IROFF IMETH IRAMT IREFF
 {n} IR             30    50   100 GS000 IR001    10     1
@N NITROGEN    NMDEP NMTHR NAMNT NCODE NAOFF
 {n} NI             30    50    25 FE001 GS000
@N RESIDUES    RIPCN RTIME RIDEP
 {n} RE            100     1    20
@N HARVEST     HFRST HLAST HPCNP HPCNR
 {n} HA              0 96176   100     0

"""


def sequence(mesom, nyers=3, nreps=1, vbose="Y", caout="N"):
    """A rotation of maize, sorghum, soybean and sorghum on the soil and weather of ITHY8001."""
    text = _SEQUENCE
    for n, (name, photo, symbi) in enumerate(
        (
            ("MAIZE", "C", "N"),
            ("SORGHUM 1", "C", "N"),
            ("SOYBEAN", "L", "Y"),
            ("SORGHUM 2", "C", "N"),
        ),
        1,
    ):
        text += _SEQUENCE_CONTROLS.format(
            n=n,
            name=name,
            photo=photo,
            symbi=symbi,
            mesom=mesom,
            nyers=nyers,
            nreps=nreps,
            vbose=vbose,
            caout=caout,
        )
    return text


def _sequence_cell(mesom, edits=(), **more):
    return Cell(
        "ITHY8001.SGX",
        (("call", lambda _text: sequence(mesom, **more)), *edits),
        mode="Q",
        batch=((1, 1), (1, 2), (1, 3), (1, 4)),
        name="ITHY7501.SQX",
        files={"ITHY7501.SQA": None, "ITHY7501.SQT": None},
    )


CELLS["sequence_century"] = _sequence_cell("P", vbose="D", caout="Y")
CELLS["sequence_godwin"] = _sequence_cell("G", vbose="D", caout="Y")
CELLS["sequence_century_replicated"] = _sequence_cell("P", nyers=2, nreps=2)
CELLS["sequence_godwin_replicated"] = _sequence_cell("G", nyers=2, nreps=2)
# Phosphorus without nitrogen or water: which switches the header of a run shows
CELLS["sequence_nitro_n_phosp_y"] = _sequence_cell(
    "P", controls(nitro="N", phosp="Y"), vbose="D", caout="Y"
)
CELLS["sequence_nitro_n_first"] = _sequence_cell(
    "P", ((CONTROLS, "NITRO", "N", 1), (CONTROLS, "PHOSP", "Y", 1)), vbose="D", caout="Y"
)
CELLS["sequence_water_n_first"] = _sequence_cell(
    "P", ((CONTROLS, "WATER", "N", 1), (CONTROLS, "PHOSP", "Y", 1)), vbose="D", caout="Y"
)

# The water table of the initial conditions, which the first run alone has: the second has none
# until an irrigation operation brings one, and neither has the third.
_WATER_TABLE = """\
*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 1     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 1 75320 IR007   110
 1 75340 IR007   150"""
_SECOND_IRRIGATED = "MAIZE        2  1  0  0  2  1"  # MI of the second component
CELLS["sequence_water_table"] = _sequence_cell(
    "G",
    (
        ("*INITIAL", "ICWD", 90),
        ("section", "*IRRIGATION", _WATER_TABLE),
        ("call", lambda text: text.replace("MAIZE        2  1  0  0  2  0", _SECOND_IRRIGATED)),
        (CONTROLS, "IRRIG", "R", 2),
    ),
    nyers=1,
    vbose="D",
)


# --- Phosphorus methods -------------------------------------------------------------------------
_HEDLEY = """\
*HEDLEY
! Hypothetical Hedley fractions for the reference runs of the low-P field of ITSA1415
@ SLLB PIRES PIBIC PINAO PINAS PIHCL PIHCH PRESI POBIC PONAO PONAS POHCH PFUMI
    20   1.5   3.0   9.0   4.0  12.0   6.0  40.0   2.0  14.0   5.0   4.0   1.0
    70   1.0   2.0   7.0   3.0  10.0   5.0  35.0   1.5  10.0   4.0   3.0   0.5
   120   0.5   1.5   6.0   3.0   9.0   5.0  30.0   1.0   8.0   3.0   2.0   0.5
"""
CELLS["phosp_godwin"] = Cell("ITSA1415.SGX", FULL + controls(mesom="G"), treatment=6)
CELLS["phosp_godwin_session"] = Cell("ITSA1415.SGX", controls(mesom="G"), mode="A")
CELLS["phosp_h"] = Cell(
    "ITSA1415.SGX", FULL + controls(phosp="H"), treatment=6, files={"ITSA1415.SGH": _HEDLEY}
)
CELLS["phosp_h_godwin"] = Cell(
    "ITSA1415.SGX",
    FULL + controls(phosp="H", mesom="G"),
    treatment=6,
    files={"ITSA1415.SGH": _HEDLEY},
)
CELLS["phosp_h_no_file"] = Cell("ITSA1415.SGX", FULL + controls(phosp="H"), treatment=6)
CELLS["phosp_n"] = Cell("ITSA1415.SGX", FULL + controls(phosp="N"), treatment=6)


# --- Soil temperature and gas methods, plastic mulch, initial conditions -----------------


def methods(metmp="D", meghg="0"):
    """Add the METMP and MEGHG columns to the lines of methods."""

    def change(text):
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line.startswith("@N METHODS"):
                lines[i] = line.rstrip() + " METMP MEGHG"
                lines[i + 1] = (
                    lines[i + 1].rstrip().ljust(len(line.rstrip())) + f"     {metmp}     {meghg}"
                )
        return "\n".join(lines)

    return (("call", change),)


def plastic(albedo, width):
    def change(text):
        lines = text.split("\n")
        i = next(k for k, line in enumerate(lines) if line.startswith("@L ...........XCRD"))
        lines[i + 2 : i + 2] = ["@L  PMALB  PMWD", f" 1 {albedo:>6} {width:>5}"]
        return "\n".join(lines)

    return (("call", change),)


CELLS["metmp_e"] = Cell(edits=FULL + methods(metmp="E"))
CELLS["meghg_1"] = Cell(edits=FULL + methods(meghg="1"))
CELLS["metmp_e_meghg_1"] = Cell(edits=FULL + methods("E", "1"))
CELLS["metmp_e_godwin"] = Cell(edits=FULL + controls(mesom="G") + methods(metmp="E"))
CELLS["meghg_1_csku"] = Cell(CSKU, FULL + methods(meghg="1"), treatment=3)
CELLS["metmp_e_potential"] = Cell(edits=OPS + controls(water="N", nitro="N") + methods(metmp="E"))
CELLS["seasonal_metmp_e"] = replace(
    CELLS["seasonal_daily"], edits=CELLS["seasonal_daily"].edits + methods(metmp="E")
)
CELLS["sequence_godwin_metmp_e"] = _sequence_cell("G", methods(metmp="E"), vbose="D", caout="Y")
CELLS["plastic_mulch"] = Cell(edits=FULL + plastic(".5", 30))
# Under the mulch the seed never germinates: the run lasts as long as the weather (one year).
CELLS["plastic_mulch_mesev_s"] = Cell(
    edits=FULL + SHORT + controls(mesev="S") + plastic(".6", 45), files=ONE_YEAR
)
CELLS["no_initial_conditions"] = Cell(edits=OPS + (factor("IC", 0),))
CELLS["initial_residue"] = Cell(
    edits=FULL
    + (
        ("*INITIAL", "ICRES", 3000, 1, 1),
        ("*INITIAL", "ICREN", "1.2", 1, 1),
        ("*INITIAL", "ICRIP", 50, 1, 1),
        ("*INITIAL", "ICRID", 20, 1, 1),
        ("*INITIAL", "PCR", "MZ", 1, 1),
        ("*INITIAL", "ICRT", 1500, 1, 1),
        ("*INITIAL", "ICND", 5, 1, 1),
    )
)
CELLS["initial_conditions_later"] = Cell(edits=OPS + (("*INITIAL", "ICDAT", "80168", 1, 1),))

if __name__ == "__main__":
    main()
