"""What depends on the crop model of a run: its genotype, its pest file and its arithmetic.

DSSAT-CSM names the genotype files and the pest coefficient file of a run after its crop and
its model, so a crop with several models has several of each, and the same cultivar identifier
is another cultivar in each of them. The choice of the model itself (``crop_model``) is tested
in ``tests/test_mzcer_potential.py``.
"""

from copy import deepcopy
from types import SimpleNamespace

import pytest
import test_century as century
from conftest import DATA, INPUTS, Case, load

from cropsimpy.core import precision
from cropsimpy.core.precision import crop_real, land_precision
from cropsimpy.core.session import _genotype, run_model, simulate_sequence, simulate_treatments
from cropsimpy.crops.codes import CRGRO_CROPS, PORTED_MODEL_CROPS, crop_is_ported
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.mzcer.pest import MaizePest
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.pest import pest_file
from cropsimpy.io.out import read_messages
from cropsimpy.management.experiment import Experiment

MAIZE = Case(
    folder="ufga8201_potential", experiment="UFGA8201.MZX", treatment=1,
    weather=("UFGA8201.WTH",), soil_file="MZ.SOL", genotype="MZCER048", days=130, crop_days=129,
    layers=9,
)  # fmt: skip


def two_models(experiment: Experiment, second: str) -> Experiment:
    """Give treatment 2 its own simulation controls, which name the model ``second``."""
    controls = deepcopy(experiment.simulation_control(experiment.treatment(1).sm))
    controls.level = 99
    controls.general.smodel = second
    experiment.simulation_controls.append(controls)
    experiment.treatment(2).sm = 99
    return experiment


# ----------------------------------------------------------------------------------------------
# The genotype of each run of a session


def wheat(family: str) -> tuple[Cultivar, Ecotype, Species]:
    cultivar = Cultivar.from_cul(INPUTS / f"{family}048.CUL", "IB0488")
    ecotype = Ecotype.from_eco(INPUTS / f"{family}048.ECO", cultivar.eco)
    return cultivar, ecotype, Species.from_spe(INPUTS / "WHCER048.SPE")


def test_two_treatments_of_one_cultivar_take_the_genotype_of_their_own_model(monkeypatch):
    # Wheat IB0488 (NEWTON) is in the cultivar files of three models, with other coefficients
    # and another ecotype in each: USWH01 for CERES, DFAULT for NWheat, US0001 for CROPSIM.
    ceres, nwheat, cropsim = wheat("WHCER"), wheat("WHAPS"), wheat("WHCRP")
    assert [g[0].eco for g in (ceres, nwheat, cropsim)] == ["USWH01", "DFAULT", "US0001"]
    assert ceres[0].coefficients.keys() != nwheat[0].coefficients.keys()
    genotypes = {"WH": ceres, ("WH", "WHAPS"): nwheat, ("WH", "CSCRP"): cropsim}

    # Treatments 1 and 2 of the wheat of Kansas: one cultivar level, two models.
    experiment = two_models(Experiment.from_filex(INPUTS / "KSAS8101.WHX"), "WHAPS048")
    first, second = experiment.treatment(1), experiment.treatment(2)
    assert first.cu == second.cu and experiment.cultivar(first.cu).ingeno == "IB0488"

    # The lookup itself, with NWheat and CROPSIM taken as ported (they are not yet).
    monkeypatch.setitem(PORTED_MODEL_CROPS, "WHAPS", ("WH",))
    monkeypatch.setitem(PORTED_MODEL_CROPS, "CSCRP", ("WH", "BA"))
    entry = experiment.cultivar(first.cu)
    assert run_model(experiment, first) == "CSCER"
    assert run_model(experiment, second) == "WHAPS"
    assert _genotype(genotypes, entry, run_model(experiment, first)) is ceres
    assert _genotype(genotypes, entry, run_model(experiment, second)) is nwheat
    # The model asked for counts where the experiment names none.
    assert run_model(experiment, first, "CSCRP048") == "CSCRP"
    assert run_model(experiment, second, "CSCRP048") == "WHAPS"
    assert _genotype(genotypes, entry, "CSCRP") is cropsim
    # Without the model, and for a model without an entry of its own: that of the crop.
    assert _genotype(genotypes, entry) is ceres
    assert _genotype({"WH": ceres}, entry, "WHAPS") is ceres
    assert _genotype({("WH", "WHAPS"): nwheat}, entry, "WHAPS") is nwheat
    # A function of the cultivar entry, and one that also asks for the model of the run
    assert _genotype(lambda e: (e.ingeno,), entry, "WHAPS") == ("IB0488",)
    assert _genotype(lambda e, default=ceres: default, entry, "WHAPS") is ceres
    assert _genotype(lambda e, model: (e.cr, model), entry, "WHAPS") == ("WH", "WHAPS")
    assert _genotype(genotypes, None, "WHAPS") == (None, None, None)


def test_a_session_asks_for_the_genotype_of_the_model_before_it_runs():
    # The same two treatments in a session. CERES runs treatment 1; treatment 2 names NWheat,
    # a model of DSSAT-CSM for wheat that is not ported: the session stops there, and never
    # runs it on CERES with the CERES cultivar.
    experiment = two_models(Experiment.from_filex(INPUTS / "KSAS8101.WHX"), "WHAPS048")
    values = load(INPUTS, Case("inputs", "KSAS8101.WHX", 1, ("KSAS8101.WTH", "KSAS8201.WTH"),
                               "SOIL.SOL", "WHCER048", 0, 0, 0))  # fmt: skip
    asked = []

    def genotypes(entry, model):
        asked.append((entry.cr, entry.ingeno, model))
        return wheat("WHCER")

    with pytest.raises(NotImplementedError, match="WHAPS") as stopped:
        simulate_treatments(
            experiment, [1, 2], weather=values["weather"], soil=values["soil"],
            genotypes=genotypes,
        )  # fmt: skip
    assert asked == [("WH", "IB0488", "CSCER")]
    assert [result.trtnum for result in stopped.value.results] == [1]
    assert stopped.value.results[0].summary.site["MODEL"] == "CSCER048"


def test_runs_of_one_crop_take_their_genotype_by_crop_and_model():
    # As close to two models of one crop as the ported models allow: maize whose second
    # treatment names CERES-Maize and whose first names nothing, with the genotype given for
    # the pair of crop and model only. Both runs are those of the genotype given by crop.
    values = load(DATA / MAIZE.folder, MAIZE)
    maize = (values["cultivar"], values["ecotype"], values["species"])
    experiment = two_models(values["experiment"], "MZCER048")
    inputs = {"weather": values["weather"], "soil": values["soil"]}
    by_model = simulate_treatments(experiment, [1, 2], genotypes={("MZ", "MZCER"): maize}, **inputs)
    by_crop = simulate_treatments(experiment, [1, 2], genotypes={"MZ": maize}, **inputs)
    assert [r.summary.values for r in by_model] == [r.summary.values for r in by_crop]
    assert [r.daily for r in by_model] == [r.daily for r in by_crop]
    assert by_model[0].summary["HWAM"] > 10000.0
    # A model asked for that does not simulate maize changes nothing but the warnings.
    other = simulate_treatments(
        experiment, [1, 2], genotypes={"MZ": maize}, model="SGCER", **inputs
    )
    assert [r.summary.values for r in other] == [r.summary.values for r in by_crop]
    warned = [[m.lines[1] for m in r.messages if m.errkey == "MODELN"] for r in other]
    assert warned == [["Crop: MZ; Model: SGCER048"], []]  # Treatment 2 names its model


def test_a_fallow_whose_controls_name_another_model_is_warned_of_as_in_dssat(monkeypatch):
    # `ufga8201_century_sequence` (maize, fallow, maize, maize) with SMODEL = MZCER in the
    # simulation controls of the fallow, run by DSSAT-CSM as `dscsm048 MZCER048 Q BATCH.v48`.
    # SIMULATION.CDE gives a fallow to CROPGRO alone: DSSAT warns (MODELN) in the run of the
    # fallow, names its model CRGRO048 and changes nothing else. The model of the command
    # line is not looked at for a fallow.
    folder = DATA / "ufga8201_century_sequence_modeln"
    reference = century.BY_FOLDER["ufga8201_century_sequence"]
    values = century.inputs(reference)
    experiment = Experiment.from_filex(folder / "UFGA8201.SQX")
    assert [c.general.smodel for c in experiment.simulation_controls] == [None, "MZCER"]
    runs = simulate_sequence(
        experiment, 1, weather=values["weather"], soil=next(iter(values["soils"].values())),
        genotypes=century.genotype, outputs=century.FILES, model="MZCER048",
    )  # fmt: skip
    expected = [
        (m.run, m.yrdoy, [line.rstrip() for line in m.lines])
        for m in read_messages(folder / "WARNING.OUT")
        if m.errkey == "MODELN"
    ]
    assert expected == [
        (2, 0, ["Invalid model specified.", "Crop: FA; Model: MZCER048",
                "Use default model from DSSATPRO."])
    ]  # fmt: skip
    warnings = [m for result in runs for m in result.messages if m.kind == "WARNING"]
    assert [(m.run, m.yrdoy, m.lines) for m in warnings if m.errkey == "MODELN"] == expected
    # It is the first warning of the run of the fallow, as in DSSAT's file.
    assert [m.errkey for m in warnings if m.run == 2][:1] == ["MODELN"]
    assert [result.summary.site["MODEL"] for result in runs] == [
        "MZCER048", "CRGRO048", "MZCER048", "MZCER048",
    ]  # fmt: skip
    # Every output of DSSAT but WARNING.OUT is that of the sequence without the name.
    monkeypatch.setattr(century, "results", lambda reference: runs)
    assert century.summary_differences(reference) == []
    for name in ("SOMLITC.OUT", "PlantGro.OUT", "SoilNi.OUT"):
        assert century.daily_differences(reference, name) == [], name


# ----------------------------------------------------------------------------------------------
# The pest coefficient file


def test_the_pest_file_is_that_of_the_crop_and_the_model_of_the_run(tmp_path):
    # Two tables beside the experiment that differ in the name of their first pest: IXIM must
    # not take the table of CERES-Maize, nor CERES-Maize that of IXIM.
    stock = pest_file("MZ", "MZCER").read_text()
    assert "\n01 ALMD " in stock
    (tmp_path / "MZCER048.PST").write_text(stock.replace("01 ALMD ", "01 CERD ", 1))
    (tmp_path / "MZIXM048.PST").write_text(stock.replace("01 ALMD ", "01 IXMD ", 1))
    assert pest_file("MZ", "MZCER", tmp_path) == tmp_path / "MZCER048.PST"
    assert pest_file("MZ", "MZIXM", tmp_path) == tmp_path / "MZIXM048.PST"
    assert pest_file("MZ", "MZIXM", experiment_dir=tmp_path) == tmp_path / "MZIXM048.PST"

    # The pest module of the maize models reads the table of the model of its run.
    file_t = DATA / "iuaf9902_experiment" / "IUAF9902.MZT"
    state = State()
    state.crop, state.yrplt = "MZ", 1999119
    first = {
        model: MaizePest(file_t, 1, state, experiment_dir=tmp_path, model=model).pid[1]
        for model in ("MZCER", "MZIXM")
    }
    assert first == {"MZCER": "CERD ", "MZIXM": "IXMD "}
    assert MaizePest(file_t, 1, state, experiment_dir=tmp_path).pid[1] == "CERD "
    # Without a table of its own beside the experiment, a model takes DSSAT's: there is none
    # for IXIM in the package yet.
    (tmp_path / "MZIXM048.PST").unlink()
    with pytest.raises(NotImplementedError, match="MZIXM048.PST"):
        MaizePest(file_t, 1, state, experiment_dir=tmp_path, model="MZIXM")


# ----------------------------------------------------------------------------------------------
# The arithmetic of the soil follows the registry of ported models


@land_precision
def phase(land, calculate=crop_real):
    return calculate()


def test_every_ported_crop_and_no_other_runs_the_soil_in_real():
    # The crops that the hand-kept list named before the registry decided
    ported = {crop for crop in ("MZ", "WH", "BA", "SG", *CRGRO_CROPS)}
    assert {crop for crops in PORTED_MODEL_CROPS.values() for crop in crops} == ported
    for crop in sorted(ported | {"FA"}):
        assert phase(SimpleNamespace(crop_code=crop)), crop
        assert not crop_real()
    for crop in ("RI", "ML", "RY", "", "ZZ"):
        assert not crop_is_ported(crop)
        assert not phase(SimpleNamespace(crop_code=crop)), crop


@pytest.mark.parametrize(("model", "crop"), [("MLCER", "ML"), ("PTSUB", "PT"), ("WHAPS", "WH")])
def test_a_crop_runs_in_real_as_soon_as_its_model_is_registered(monkeypatch, model, crop):
    monkeypatch.setitem(PORTED_MODEL_CROPS, model, (crop,))
    assert crop_is_ported(crop)
    assert phase(SimpleNamespace(crop_code=crop))
    assert not crop_real()

    # The construction of the run takes the crop from the experiment.
    @land_precision
    def __init__(land, experiment, treatment, rotation=0):
        return crop_real()

    experiment = Experiment.from_filex(DATA / MAIZE.folder / MAIZE.experiment)
    experiment.cultivar(experiment.treatment(1).cu).cr = crop
    assert __init__(None, experiment, 1)
    assert __init__(None, experiment=experiment, treatment=1)
    assert not crop_real()


def test_an_interleaved_run_restores_the_arithmetic_of_the_run_around_it(monkeypatch):
    monkeypatch.setitem(PORTED_MODEL_CROPS, "SGCER", ("SG",))
    sorghum, other = SimpleNamespace(crop_code="SG"), SimpleNamespace(crop_code="ZZ")
    seen = []

    def failing():
        seen.append(("other, failing", crop_real()))
        raise ArithmeticError

    def inside():
        seen.append(("sorghum", crop_real()))
        # A run of a crop that is not registered, in the middle of a phase of sorghum
        seen.append(("other", phase(other)))
        seen.append(("sorghum again", crop_real()))
        with pytest.raises(ArithmeticError):
            phase(other, failing)
        seen.append(("sorghum after an error", crop_real()))
        # And a phase of sorghum inside one of the other crop inside one of sorghum
        seen.append(("nested", phase(other, lambda: phase(sorghum))))
        return crop_real()

    assert phase(sorghum, inside)
    assert seen == [
        ("sorghum", True),
        ("other", False),
        ("sorghum again", True),
        ("other, failing", False),
        ("sorghum after an error", True),
        ("nested", True),
    ]
    assert not crop_real()
    assert precision.crop_real is crop_real


def test_filex_model_preserves_leading_blanks_and_falls_back_before_lookup(tmp_path, monkeypatch):
    # IPSIM format 55, UFGA8201 with MZIXM048 as the command-line model. With a
    # right-aligned FileX code DSSAT48.INP names IXIM, even if its stock ECO then fails.
    monkeypatch.setitem(PORTED_MODEL_CROPS, "MZIXM", ("MZ",))
    path = tmp_path / MAIZE.experiment
    rows = (DATA / MAIZE.folder / MAIZE.experiment).read_text().splitlines()
    for field, expected in [("MZCER   ", "MZCER"), ("   MZCER", "MZIXM")]:
        path.write_text(
            "\n".join(
                line[:71].ljust(71) + field if line.startswith(" 1 GE ") else line for line in rows
            )
            + "\n"
        )
        exp = Experiment.from_filex(path)
        entry = exp.treatment(1)
        assert exp.simulation_control(entry.sm).general.smodel == field.rstrip()
        model = run_model(exp, entry, "MZIXM048")
        assert model == expected
        assert _genotype({("MZ", expected): (1, 2, 3)}, exp.cultivar(entry.cu), model) == (1, 2, 3)
        path.write_text(exp.to_filex())
        assert run_model(Experiment.from_filex(path), entry, "MZIXM048") == expected


def test_unsupported_version_is_never_relabeled_as_048():
    from cropsimpy.core.simulation import simulate
    from cropsimpy.crops.plant import crop_model

    inputs = load(DATA / MAIZE.folder, MAIZE)
    exp = inputs["experiment"]
    with pytest.raises(NotImplementedError, match="MZCER047"):
        run_model(exp, exp.treatment(1), "MZCER047")
    with pytest.raises(NotImplementedError, match="MZCER047"):
        simulate(**inputs, model="MZCER047")
    assert crop_model("MZ", "WHAPS047", "MZCER048") == "MZCER"
    assert crop_model("MZ", "MZCER048", "MZCER047") == "MZCER"
