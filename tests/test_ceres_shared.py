"""The routines that the CERES models share (`cropsimpy.crops.ceres`), and DSSAT-CSM v4.8.6.4.

CERES-Maize is the only model that uses them today: every maize reference of this folder
runs through them. These tests cover what the stock maize inputs do not reach: the lignin
fractions that ``SenLig_Ceres`` takes when the species file gives none, with its note in
``INFO.OUT`` (``SGCER048.SPE`` has no such section), and the divisor in which ``SG_NUPTAK``
differs from ``MZ_NUPTAK``. See "The routines that the CERES models share" in
``tests/data/README.md``.
"""

from types import SimpleNamespace

import pytest
import test_century as century
from conftest import DATA, INPUTS, Case, load

from cropsimpy.core.control import Control
from cropsimpy.core.fortran import NL, single
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.session import simulate_sequence
from cropsimpy.core.simulation import Land
from cropsimpy.crops.ceres import SenLig, hres_ceres, kuptak, nuptak, opgrow, opnit, senlig_ceres
from cropsimpy.crops.ceres.lignin import DEFAULTS, PARTS
from cropsimpy.crops.genotype import Species
from cropsimpy.crops.mzcer import model as maize_model
from cropsimpy.crops.mzcer.state import State
from cropsimpy.io.out import read_messages

NOTE = ["Default values used for plant lignin fractions."]
SEQUENCE = century.BY_FOLDER["ufga8201_century_sequence"]


def notes(function):
    """Run a function and return the messages it writes: (kind, routine, lines)."""
    log = MessageLog(Control())
    with collect(log):
        function()
    return [(m.kind, m.errkey, m.lines) for m in log.messages]


# ----------------------------------------------------------------------------------------------
# SenLig_Ceres


def test_lignin_comes_from_the_species_file_and_from_the_defaults_without_it():
    species = Species.from_spe(INPUTS / "MZCER048.SPE").coefficients
    memory = SenLig()
    written = notes(lambda: senlig_ceres(memory, "MZ", species, *PARTS))
    assert written == []
    assert memory.file == {part: single(value) for part, value in DEFAULTS.items()}

    # A species file without the section: the defaults, and one note for the crop.
    bare = {code: values for code, values in species.items() if code not in PARTS}
    memory = SenLig()
    lignin = {}
    written = notes(lambda: lignin.update(senlig_ceres(memory, "SG", bare, "PLIGLF", "PLIGRT")))
    assert lignin == {"PLIGLF": single(0.07), "PLIGRT": single(0.07)}
    assert written == [("INFO", "SENLIG", NOTE)]
    # The same crop again, in the same session: no second note, whatever it asks for.
    assert notes(lambda: senlig_ceres(memory, "SG", bare, *PARTS)) == []
    assert senlig_ceres(memory, "SG", bare, *PARTS) == {
        "PLIGLF": single(0.07), "PLIGST": single(0.07), "PLIGRT": single(0.07),
        "PLIGSH": single(0.28), "PLIGSD": single(0.02),
    }  # fmt: skip


def test_the_note_is_for_the_parts_asked_for_and_once_per_crop():
    # Only the parts that the call asks for count: a file with the lignin of leaves and roots
    # is complete for MZ_GROSUB and incomplete for HRes_Ceres.
    partial = {"PLIGLF": [0.11], "PLIGRT": [0.12], "PLIGSD": [0.0], "PLIGSH": [-1.0]}
    memory = SenLig()
    lignin = {}
    assert (
        notes(lambda: lignin.update(senlig_ceres(memory, "MZ", partial, "PLIGLF", "PLIGRT"))) == []
    )
    assert lignin == {"PLIGLF": single(0.11), "PLIGRT": single(0.12)}
    written = notes(lambda: lignin.update(senlig_ceres(memory, "MZ", partial, *PARTS)))
    assert written == [("INFO", "SENLIG", NOTE)]
    # A value that is not positive is a missing one.
    assert lignin["PLIGSD"] == single(0.02) and lignin["PLIGSH"] == single(0.28)
    assert lignin["PLIGST"] == single(0.07)

    # Another crop gets its own note; a fallow gets nothing; the first crop is not noted again.
    assert notes(lambda: senlig_ceres(memory, "SG", {}, "PLIGLF")) == [("INFO", "SENLIG", NOTE)]
    assert notes(lambda: senlig_ceres(memory, "FA", {}, *PARTS)) == []
    assert senlig_ceres(memory, "FA", {}, *PARTS) == {}
    assert notes(lambda: senlig_ceres(memory, "MZ", partial, *PARTS)) == []
    assert memory.missing_crops == "SGMZ"


def test_senlig_keeps_what_the_fortran_saves_between_runs():
    # PREV_CROP: the species file is read when the crop changes, not at every call.
    memory = SenLig()
    assert senlig_ceres(memory, "MZ", {"PLIGLF": [0.11]}, "PLIGLF") == {"PLIGLF": single(0.11)}
    assert senlig_ceres(memory, "MZ", {"PLIGLF": [0.33]}, "PLIGLF") == {"PLIGLF": single(0.11)}
    assert senlig_ceres(memory, "SG", {"PLIGLF": [0.33]}, "PLIGLF") == {"PLIGLF": single(0.33)}
    assert senlig_ceres(memory, "MZ", {"PLIGLF": [0.22]}, "PLIGLF") == {"PLIGLF": single(0.22)}
    # MissingCrops is a string searched with INDEX: after sorghum and maize ("MZSG" here, the
    # last one first), the code "ZS" is found in it and gets no note.
    memory = SenLig()
    for crop in ("SG", "MZ"):
        assert notes(lambda crop=crop: senlig_ceres(memory, crop, {}, "PLIGLF")) != []
    assert memory.missing_crops == "MZSG"
    assert notes(lambda: senlig_ceres(memory, "ZS", {}, "PLIGLF")) == []
    assert notes(lambda: senlig_ceres(memory, "RI", {}, "PLIGLF")) == [("INFO", "SENLIG", NOTE)]


def sequence(edit):
    """The maize sequence with CENTURY, with the lignin of its species file edited."""
    values = century.inputs(SEQUENCE)

    def genotype(entry):
        cultivar, ecotype, species = century.genotype(entry)
        edit(species.coefficients)
        return cultivar, ecotype, species

    return simulate_sequence(
        values["experiment"], 1, weather=values["weather"],
        soil=next(iter(values["soils"].values())), genotypes=genotype, outputs=century.FILES,
    )  # fmt: skip


def without(*parts):
    def edit(coefficients):
        for part in parts:
            del coefficients[part]

    return edit


@pytest.mark.parametrize(
    ("folder", "missing", "yrdoy"),
    [
        # MZCER048.SPE without its section *PLANT COMPOSITION VALUES: MZ_GROSUB notes it when
        # the first run starts.
        ("none", PARTS, 1982056),
        # With the lignin of leaves and roots only: HRes_Ceres, which asks for every part at
        # the end of a season of a sequence, notes it on the last day of the first run.
        ("leaf_root", ("PLIGST", "PLIGSH", "PLIGSD"), 1982185),
    ],
)
def test_a_maize_species_without_lignin_runs_as_in_dssat(monkeypatch, folder, missing, yrdoy):
    # DSSAT-CSM ran `ufga8201_century_sequence` with these two species files: but for
    # INFO.OUT, every output file is that of the stock run, byte for byte (the defaults are
    # the values of MZCER048.SPE). So are cropsimpy's, against the stored outputs of the stock
    # run: maize, a fallow, maize and maize, with the residues that HRes_Ceres leaves.
    runs = sequence(without(*missing))
    monkeypatch.setattr(century, "results", lambda reference: runs)
    assert century.summary_differences(SEQUENCE) == []
    for name in ("SOMLITC.OUT", "SOMLITN.OUT", "SoilOrg.OUT", "PlantGro.OUT", "Mulch.OUT"):
        assert century.daily_differences(SEQUENCE, name) == [], name

    # The note: once in the session of four runs, on DSSAT's day, between DSSAT's notes.
    expected = read_messages(DATA / "ufga8201_century_sequence_senlig" / folder / "INFO.OUT")
    produced = [m for result in runs for m in result.messages if m.kind == "INFO"]
    assert [(m.run, m.yrdoy, m.lines) for m in produced if m.errkey == "SENLIG"] == [
        (1, yrdoy, NOTE)
    ]
    assert [(m.run, m.yrdoy, [line.rstrip() for line in m.lines]) for m in expected
            if m.errkey == "SENLIG"] == [(1, yrdoy, NOTE)]  # fmt: skip
    ours = {m.errkey for m in produced}
    assert [(m.errkey, m.run, m.yrdoy) for m in produced] == [
        (m.errkey, m.run, m.yrdoy) for m in expected if m.errkey in ours
    ]


def test_the_stock_maize_species_writes_no_note():
    species = Species.from_spe(INPUTS / "MZCER048.SPE")
    assert {part: species.coefficients[part] for part in PARTS} == {
        part: [value] for part, value in DEFAULTS.items()
    }
    runs = century.results(SEQUENCE)
    assert not [m for result in runs for m in result.messages if m.errkey == "SENLIG"]


# ----------------------------------------------------------------------------------------------
# HRes_Ceres, MZ_NUPTAK and SG_NUPTAK, MZ_KUPTAK, MZ_OPGROW and MZ_OPNIT


def crop_state() -> State:
    """A maize crop in the middle of its growth, with roots in three layers."""
    s = State()
    s.crop, s.iswnit, s.iswpho, s.iswpot = "MZ", "Y", "N", "N"
    s.nlayr = 3
    for name, values in {
        "dlayr": [5.0, 10.0, 15.0], "rlv": [0.8, 0.5, 0.2], "kg2ppm": [1.54, 0.77, 0.48],
        "no3": [12.0, 8.0, 3.0], "nh4": [2.0, 1.5, 0.8], "sw": [0.08, 0.07, 0.07],
        "ll": [0.026, 0.025, 0.025], "sat": [0.23, 0.23, 0.23], "shf": [1.0, 1.0, 0.7],
    }.items():  # fmt: skip
        setattr(s, name, [0.0, *map(single, values), *([0.0] * (NL - 3))])
    for name, value in {
        "pltpop": 7.2, "rtwt": 12.0, "rootn": 0.12, "stovwt": 60.0, "stovn": 1.2, "pdwi": 1.5,
        "tcnp": 0.03, "rcnp": 0.0106, "xstage": 2.5, "pgrort": 0.4, "ptf": 0.7, "pligrt": 0.07,
        "grnwt": 20.0, "podwt": 180.0, "wtnsd": 1.0,
    }.items():  # fmt: skip
        setattr(s, name, single(value))
    return s


def test_sorghum_divides_the_nitrogen_lost_with_the_roots_by_ten_times_the_population():
    maize, default, sorghum = crop_state(), crop_state(), crop_state()
    nuptak(maize, 1.0)
    nuptak(default)
    nuptak(sorghum, 10.0)
    assert vars(default) == vars(maize)  # MZ_NUPTAK is the default
    # Only the nitrogen of tops and roots, and the concentrations computed from it, differ.
    changed = {name for name in vars(maize) if getattr(maize, name) != getattr(sorghum, name)}
    assert changed == {"stovn", "rootn", "tanc", "ranc"}
    # TRNLOS is a tenth of the N of the senesced roots (kg/ha). Maize takes PTF*TRNLOS/PLTPOP
    # off the tops and sorghum PTF*TRNLOS/(PLTPOP*10): nine tenths of it stay in the plant.
    trnlos = 0.0
    for layer in range(1, 4):
        assert maize.senesce_rese[layer] > 0.0
        trnlos = trnlos + maize.senesce_rese[layer] / 10.0
    kept = 0.9 * trnlos / maize.pltpop
    assert sorghum.stovn - maize.stovn == pytest.approx(maize.ptf * kept, rel=1e-4)
    assert sorghum.rootn - maize.rootn == pytest.approx((1.0 - maize.ptf) * kept, rel=1e-4)
    # The REAL divisor, as the Fortran computes it
    assert single(maize.pltpop * 10.0) != maize.pltpop * 10.0


def test_potassium_uptake_follows_the_nitrogen_taken_up():
    s = crop_state()
    nuptak(s)
    kuptak(s)  # Without the potassium model: no uptake, no stress
    assert s.kstres == 1.0 and not any(s.kuptake)
    s.iswpot = "Y"
    s.ski_avail = [0.0, 100.0, 0.0, 100.0, *([0.0] * (NL - 3))]
    kuptak(s)
    taken = [single(s.unh4[layer] + s.uno3[layer]) for layer in range(4)]
    assert s.kuptake[:4] == [0.0, taken[1], 0.0, taken[3]]
    assert 0.0 < s.kstres < 1.0


def test_harvest_residues_take_the_lignin_of_every_part_in_a_sequence_only():
    species = {"PLIGLF": [0.07], "PLIGST": [0.07], "PLIGRT": [0.07], "PLIGSH": [0.28]}
    asked = []

    def state(coefficients):
        s = crop_state()
        s.harvfrac = [0.0, single(1.0), single(0.0)]
        s.pceres = SimpleNamespace(pp=SimpleNamespace(pconc_root=0.0))  # Without phosphorus
        memory = SenLig()

        def senlig(*parts):
            asked.append(parts)
            return senlig_ceres(memory, "MZ", coefficients, *parts)

        s.senlig = senlig
        return s

    s = state(species)
    assert notes(lambda: hres_ceres(s, "C")) == []  # Not a sequence: no residues, no call
    assert asked == [] and not any(s.harvres_reswt)
    written = notes(lambda: hres_ceres(s, "Q"))
    assert asked == [PARTS]
    assert written == [("INFO", "SENLIG", NOTE)]  # The seed has no lignin in this file
    # The stover on the surface with the lignin of leaves, the cob with that of shells
    topres = single(single(single(s.stovwt * s.pltpop) * 10.0) * single(1.0))
    cobres = single(single(s.podwt - single(s.grnwt * s.pltpop)) * 10.0)
    assert s.harvres_reswt[0] == single(single(topres + 0.0) + cobres)
    assert s.harvres_reslig[0] == single(
        single(single(topres * single(0.07)) + 0.0) + single(cobres * single(0.28))
    )
    assert s.harvres_reslig[1] == single(s.harvres_reswt[1] * single(0.07))

    other = state({**species, "PLIGRT": [0.15], "PLIGSH": [0.10]})
    hres_ceres(other, "F")
    assert other.harvres_reswt == s.harvres_reswt
    assert other.harvres_reslig[1] == single(other.harvres_reswt[1] * single(0.15))
    assert other.harvres_reslig[0] < s.harvres_reslig[0]


def test_the_maize_model_uses_the_shared_routines():
    # Mzcer has no copies of its own: the driver reaches the CERES model through Plant.ceres.
    assert maize_model.opgrow is opgrow and maize_model.opnit is opnit
    assert maize_model.hres_ceres is hres_ceres
    for name in ("_opgrow", "_opnit", "_hres_ceres"):
        assert not hasattr(maize_model.Mzcer, name)
    runs = century.results(SEQUENCE)
    assert [bool(result.daily) for result in runs] == [True, False, True, True]


def test_plant_gives_the_ceres_model_of_the_run():
    def land(folder, experiment, weather, soil_file, genotype):
        case = Case(folder, experiment, 1, weather, soil_file, genotype, 0, 0, 0)
        values = load(DATA / folder, case)
        return Land(values.pop("experiment"), values.pop("treatment"), **values)

    maize = land("ufga8201_potential", "UFGA8201.MZX", ("UFGA8201.WTH",), "MZ.SOL", "MZCER048")
    assert maize.plant.ceres is maize.plant.mzcer is maize.crop
    assert isinstance(maize.plant.ceres, maize_model.Mzcer)
    assert maize.plant.ceres.state.senlig("PLIGLF") == {"PLIGLF": single(0.07)}
    wheat = land(
        "ksas8101_potential",
        "KSAS8101.WHX",
        ("KSAS8101.WTH", "KSAS8201.WTH"),
        "SOIL.SOL",
        "WHCER048",
    )
    assert wheat.plant.ceres is None and wheat.plant.cscer is wheat.crop


def test_lignin_uses_last_positive_fixed_field_in_first_plant_section(tmp_path):
    original = (INPUTS / "MZCER048.SPE").read_text(encoding="latin-1")
    path = tmp_path / "MZCER048.SPE"
    path.write_text(original.replace("  PLIGRT  0.070", "  PLIGRT  0.350\n  PLIGRT  0.070"))
    values = Species.from_spe(path).coefficients
    assert values["PLIGRT"] == [0.07]
    runs = sequence(lambda data: data.update(values))
    # DSSAT-CSM 4.8.6.4, MZCER048 Q BATCH.v48, UFGA8201 with the duplicate above.
    assert next(row["MECTD"] for row in runs[0].som_carbon if row["DOY"] == 84) == 155
    assert [round(run.summary["HWAM"]) for run in runs] == [11853, 0, 3955, 10060]

    path.write_text(
        original.replace(
            "  PLIGRT  0.070",
            "  PLIGRT  0.235\n  PLIGRT -1\n  PLIGRT   0\n  PLIGRT     abc\n PLIGRT  0.9",
        )
        + "\n*OTHER\n  PLIGRT  0.400\n*PLANT\n  PLIGRT  0.800\n"
    )
    assert Species.from_spe(path).coefficients["PLIGRT"] == [0.235]


@pytest.mark.parametrize("mode", ["Q", "F"])
def test_fallow_zeros_residues_without_accessing_plant_or_phosphorus(mode):
    s = crop_state()
    s.crop = "FA"
    s.pceres = None
    s.senlig = lambda *parts: pytest.fail("Fallow cannot ask for lignin")
    hres_ceres(s, mode)
    for values in (s.harvres_reswt, s.harvres_reslig, s.harvres_rese, s.harvres_resp):
        assert values == [0.0] * (NL + 1)
