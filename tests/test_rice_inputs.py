"""CERES-Rice input handling and model selection, DSSAT-CSM 4.8.6.4."""

import pytest
from conftest import INPUTS

from cropsimpy.core.precision import crop_real, land_precision
from cropsimpy.core.simulation import model_name, simulate
from cropsimpy.crops import ricer
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather


@pytest.mark.parametrize(
    ("name", "count"),
    [
        ("DTSP8502.RIX", 6),
        ("IRMZ8601.RIX", 10),
        ("IRPI8001.RIX", 9),
        ("IRPL8501.RIX", 10),
        ("PULU0001.RIX", 4),
        ("UAFD0011.RIX", 15),
        ("UAFD0012.RIX", 15),
        ("UAFD7465.SNX", 52),
    ],
)
def test_rice_treatment_inputs(name, count):
    experiment = Experiment.from_filex(INPUTS / name)
    assert len(experiment.treatments) == count
    for trt in experiment.treatments:
        inputs = ricer.inputs_from_experiment(experiment, trt.n, genotype_dir=INPUTS)
        assert inputs.cultivar.id == experiment.cultivar(trt.cu).ingeno
        assert inputs.planting == experiment.planting(trt.mp)
        state = ricer.initialize(inputs)
        assert state.yrplt == inputs.yrplt
        assert state.itrans in (1, 3)
        assert state.pltpop > 0


def test_entire_rice_cultivar_table():
    path = INPUTS / "RICER048.CUL"
    ids = [
        row[:6]
        for row in path.read_text(encoding="latin-1").splitlines()
        if row.strip() and row[0] not in "!*$@ "
    ]
    assert len(set(ids)) == 57
    for identifier in ids:
        cultivar = Cultivar.from_cul(path, identifier)
        assert len(cultivar.coefficients) == 14
        assert Cultivar.from_json(cultivar.to_json()) == cultivar


def test_rice_characteristic_layout_and_assumed_decimals(tmp_path):
    path = INPUTS / "RICER048.SPE"
    species = Species.from_spe(path)
    assert species.coefficients["CO2Y"] == [0, 0.71, 1, 1.08, 1.17, 1.25, 1.32, 1.38, 1.43, 1.50]
    assert species.coefficients["TSKC"] == [0.50]
    assert "PHIN" not in species.coefficients
    assert Species.from_json(species.to_json()) == species
    custom = tmp_path / "custom.SPE"
    data = path.read_text(encoding="latin-1").replace("RWMX   0.03", "RWMX     17")
    custom.write_text(data, encoding="latin-1")
    assert Species.from_spe(custom).coefficients["RWMX"] == [0.17]
    custom.write_text(data.replace("RWMX", "XXXX"), encoding="latin-1")
    with pytest.raises(ValueError, match="RWMX"):
        Species.from_spe(custom)
    custom.write_text("*UNKNOWN\n@C X Y\nRI OPT   LOST      1\n")
    with pytest.raises(ValueError, match="missing rice species coefficients"):
        Species.from_spe(custom)


def test_rice_model_without_ecotype_and_ipsim_guard_order():
    assert model_name("RI", None) == model_name("RI", "RICER048") == "RICER048"
    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    inputs = ricer.inputs_from_experiment(experiment, 4, genotype_dir=INPUTS)
    options = experiment.simulation_control(experiment.treatment(4).sm).options

    def run():
        return simulate(
            experiment,
            4,
            weather=Weather.from_wth(INPUTS / "DTSP8501.WTH"),
            soil=Soil.from_sol(INPUTS / "CERES-RI.SOL", "IBRI910024"),
            cultivar=inputs.cultivar,
            species=inputs.species,
        )

    assert round(run().summary["HWAM"]) == 4695
    options.phosp = "Y"
    with pytest.raises(ValueError, match="phosphorus"):
        run()
    options.water = "N"
    assert round(run().summary["HWAM"]) == 5053
    options.potas = "Y"
    with pytest.raises(ValueError, match="potassium"):
        run()


def test_treatment_checks_switches_before_loading_genotypes():
    exp = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    controls = exp.simulation_control(exp.treatment(4).sm)

    def load():
        return ricer.inputs_from_experiment(exp, 4, genotype_dir=INPUTS)

    controls.options.potas = "Y"
    with pytest.raises(ValueError, match="potassium"):
        load()
    controls.options.potas = "N"
    controls.options.phosp = "Y"
    controls.options.water = "N"
    assert load().iswnit == "N"
    assert controls.options.phosp == "Y"
    controls.options.water = "Y"
    with pytest.raises(ValueError, match="phosphorus"):
        load()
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
            self.crop_code = "RI"
            assert crop_real()

        @land_precision
        def daily(self):
            assert crop_real()
            raise RuntimeError("stop")

    assert not crop_real()
    land = Land(Experiment.from_filex(INPUTS / "DTSP8502.RIX"), 4)
    assert not crop_real()
    with pytest.raises(RuntimeError, match="stop"):
        land.daily()
    assert not crop_real()


@pytest.mark.parametrize("azimuth", [-1, 100000])
def test_rejects_invalid_row_direction(azimuth):
    exp = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    exp.planting(exp.treatment(1).mp).plrd = azimuth
    with pytest.raises(ValueError, match="PLRD"):
        ricer.inputs_from_experiment(exp, 1, genotype_dir=INPUTS)
