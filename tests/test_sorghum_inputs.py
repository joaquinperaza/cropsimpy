"""CERES-Sorghum input handling and model selection, DSSAT-CSM 4.8.6.4."""

from datetime import date

import pytest
from conftest import INPUTS

from cropsimpy.core.control import Control
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.precision import crop_real, land_precision
from cropsimpy.core.simulation import model_name, simulate
from cropsimpy.crops import sgcer
from cropsimpy.crops.genotype import Cultivar, Ecotype
from cropsimpy.crops.plant import crop_model
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather


@pytest.mark.parametrize(
    ("name", "count"),
    [
        ("ITHY8001.SGX", 3),
        ("CSKU8201.SGX", 3),
        ("ITSA1415.SGX", 16),
        ("ITHY7501.SNX", 3),
    ],
)
def test_sorghum_treatment_inputs(name, count):
    experiment = Experiment.from_filex(INPUTS / name)
    assert len(experiment.treatments) == count
    for trt in experiment.treatments:
        inputs = sgcer.inputs_from_experiment(experiment, trt.n, genotype_dir=INPUTS)
        assert inputs.cultivar.id == experiment.cultivar(trt.cu).ingeno
        assert inputs.ecotype.id == inputs.cultivar.eco
        state = sgcer.initialize(inputs)
        assert state.yrplt == inputs.yrplt
        assert state.pltpop > 0


def test_all_sorghum_cultivars_and_ecotypes():
    path = INPUTS / "SGCER048.CUL"
    ids = [
        row[:6]
        for row in path.read_text(encoding="latin-1").splitlines()
        if row.strip() and row[0] not in "!*$@ "
    ]
    assert len(set(ids)) == 57
    for identifier in ids:
        cultivar = Cultivar.from_cul(path, identifier)
        assert len(cultivar.coefficients) == 11
        assert {"PBASE", "PSAT"}.isdisjoint(cultivar.coefficients)
        values = sgcer.cultivar_as_read(cultivar)
        assert values["PBASE"] == values["PSAT"] == -99
    for code in ("IB0001", "IB0002", "DFAULT"):
        assert Ecotype.from_eco(path.with_suffix(".ECO"), code).coefficients["PLAM"] == 6000


def test_ecotype_validation_stops_at_requested_row(tmp_path):
    source = (INPUTS / "SGCER048.ECO").read_text(encoding="latin-1")
    path = tmp_path / "custom.ECO"
    row = next(line for line in source.splitlines() if line.startswith("IB0002"))
    path.write_text(source.replace(row, row[:-5] + "    0"))
    assert Ecotype.from_eco(path, "IB0001").coefficients["PLAM"] == 6000
    with pytest.raises(ValueError, match="IB0002.*PLAM"):
        Ecotype.from_eco(path, "DFAULT")
    with pytest.raises(KeyError, match="ZZ9999"):
        Ecotype.from_eco(INPUTS / "SGCER048.ECO", "ZZ9999")


def test_empty_cell_and_isolated_psat(tmp_path):
    path = tmp_path / "test.CUL"
    original = (INPUTS / "SGCER048.CUL").read_text(encoding="latin-1")
    row = next(line for line in original.splitlines() if line.startswith("IB0026"))
    path.write_text(original.replace(row, row[:42] + "      " + row[48:102] + "       11.00"))
    cultivar = Cultivar.from_cul(path, "IB0026")
    assert cultivar.coefficients["P2"] == 0
    assert cultivar.coefficients["P2O"] == 13.6
    assert "PBASE" not in cultivar.coefficients
    assert cultivar.coefficients["PSAT"] == 11
    assert sgcer.cultivar_as_read(cultivar)["PSAT"] == -99


def test_modeln_fallback_preserves_explicit_alternative_models():
    assert model_name("SG", None) == "SGCER048"
    log = MessageLog(Control())
    with collect(log):
        assert crop_model("SG", "MZCER048", warn=True) == "SGCER"
        assert model_name("SG", "MZCER048") == "SGCER048"
    assert [message.errkey for message in log.messages] == ["MODELN"]
    assert crop_model("MZ", "MZIXM048") == "MZIXM"
    with pytest.raises(NotImplementedError, match="MLCER"):
        crop_model("ML", "MLCER048")


def test_growth_requires_the_sorghum_ecotype():
    experiment = Experiment.from_filex(INPUTS / "ITHY8001.SGX")
    inputs = sgcer.inputs_from_experiment(experiment, 1, genotype_dir=INPUTS)
    kwargs = {
        "soil": Soil.from_sol(INPUTS / "CERES-SG.SOL", "IBSG910085"),
        "weather": Weather.from_wth(INPUTS / "ITHY8001.WTH"),
        "cultivar": inputs.cultivar,
        "species": inputs.species,
    }
    with pytest.raises(ValueError, match="SGCER requires an ecotype"):
        simulate(experiment, 1, **kwargs)
    result = simulate(experiment, 1, ecotype=inputs.ecotype, **kwargs)
    assert round(result.summary["HWAM"]) == 5465


def test_treatment_checks_switches_before_loading_genotypes():
    exp = Experiment.from_filex(INPUTS / "ITHY8001.SGX")
    controls = exp.simulation_control(exp.treatment(1).sm)

    def load():
        return sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)

    controls.options.potas = "Y"
    with pytest.raises(ValueError, match="potassium"):
        load()
    controls.options.potas = "N"
    controls.options.phosp = "Y"
    controls.options.water = "N"
    assert load().iswnit == "N"
    assert controls.options.phosp == "Y"
    controls.options.water = "Y"
    controls.options.nitro = "N"
    assert load().iswpho == "N"
    controls.options.water = "X"
    with pytest.raises(ValueError, match="WATER"):
        load()
    controls.options = None
    with pytest.raises(ValueError, match="controls"):
        load()


def test_land_restores_precision_on_failure():
    class Land:
        @land_precision
        def __init__(self, experiment, treatment):
            self.crop_code = "SG"
            assert crop_real()

        @land_precision
        def daily(self):
            assert crop_real()
            raise RuntimeError("stop")

    assert not crop_real()
    land = Land(Experiment.from_filex(INPUTS / "ITHY8001.SGX"), 1)
    assert not crop_real()
    with pytest.raises(RuntimeError, match="stop"):
        land.daily()
    assert not crop_real()


@pytest.mark.parametrize(
    "method,weight,field", [("X", 5, "PLME"), ("T", None, "PLWT"), ("T", -1, "PLWT")]
)
def test_planting_validation(method, weight, field):
    exp = Experiment.from_filex(INPUTS / "ITHY8001.SGX")
    planting = exp.planting(exp.treatment(1).mp)
    planting.plme, planting.plwt = method, weight
    with pytest.raises(ValueError, match=field):
        sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)


@pytest.mark.parametrize("azimuth", [-1, 100000])
def test_rejects_invalid_row_direction(azimuth):
    exp = Experiment.from_filex(INPUTS / "ITHY8001.SGX")
    exp.planting(exp.treatment(1).mp).plrd = azimuth
    with pytest.raises(ValueError, match="PLRD"):
        sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)


def test_automatic_planting_has_no_date_before_the_simulation_finds_it():
    # ITHY8001.SGX with PLANT = A: its window starts before the simulation (DSSAT-CSM stops:
    # cell plant_a_window_before_start of the matrix). From the day after the start, the
    # input module has no date to give (AUTPLT finds it), and the potential helper asks for one.
    exp = Experiment.from_filex(INPUTS / "ITHY8001.SGX")
    controls = exp.simulation_control(1)
    controls.management.plant = "A"
    with pytest.raises(ValueError, match="window starts before the simulation"):
        sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)
    controls.planting.pfrst = date(1980, 6, 14)
    # The window is compared with SDATE, not with a start on the initial conditions (START = I)
    controls.general.start = "I"
    exp.initial_condition(exp.treatment(1).ic).icdat = date(1980, 6, 20)
    assert sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS).yrplt == -99
    controls.general.start = "S"
    inputs = sgcer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)
    assert inputs.yrplt == -99
    inputs.iswwat = inputs.iswnit = "N"
    with pytest.raises(ValueError, match="fixed planting date"):
        sgcer.potential_phenology(inputs, Weather.from_wth(INPUTS / "ITHY8001.WTH"))
