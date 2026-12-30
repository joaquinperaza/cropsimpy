"""NWheat mode A against DSSAT-CSM 4.8.6.4, including soil feedback.

The input files in the reference archive are the FileX passed to DSSAT.
No model state, weather, water content or nutrient supply comes from a
reference output. Treatments share one session, in the original order.
"""

from copy import deepcopy
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments

from cropsimpy.core.fortran import nint, single
from cropsimpy.core.outputs import default_outputs, dssat_outputs
from cropsimpy.core.session import simulate_sequence, simulate_treatments
from cropsimpy.core.simulation import Land, simulate
from cropsimpy.crops.genotype import Species
from cropsimpy.crops.whaps.phenology import Phenology, level
from cropsimpy.io.csvout import write_csv
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_balance_report, read_out_text, read_summary_text
from cropsimpy.soil.soildyn import read_soil
from cropsimpy.weather import Weather

SITES = {
    "KSAS8101": ("KSAS8101.WTH", "KSAS8201.WTH"),
    "RORO7401": ("RORO7401.WTH", "RORO7501.WTH"),
    "SWSW7501": ("SWSW7501.WTH",),
}

DAILY = {
    "Pest": "pest",
    "PlantGro": "daily",
    "PlantN": "plant_n",
    "SoilWat": "soil_water",
    "SoilWater": "soil_water_layers",
    "SoilTemp": "soil_temperature",
    "SoilNi": "soil_n",
    "Mulch": "mulch",
    "GHG": "ghg",
    "N2O": "n2o",
    "ET": "et",
    "Weather": "weather",
}
BALANCES = {
    "SoilNiBal.OUT": "inorganic_n_balance",
    "SoilNoBal.OUT": "organic_n_balance",
    "SoilWatBal.OUT": "soil_water_balance",
}


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    root = tmp_path_factory.mktemp("whaps")
    with ZipFile(DATA / "whaps.zip") as archive:
        archive.extractall(root)
    return root


def check_daily(path, attr, runs, *, sequence=False):
    tables = read_out_text(path)
    groups = [(r.run, getattr(r, attr)) for r in runs]
    if sequence and len(tables) == 1:
        # In Q the soil and weather tables run continuously across harvests.
        groups = [(runs[0].run, [row for _, rows in groups for row in rows])]
    for (run_number, actual), (run, _, columns, expected) in zip(groups, tables, strict=True):
        assert run == run_number
        assert len(actual) == len(expected)
        assert list(actual[0]) == columns
        for i, (row, simulated) in enumerate(zip(expected, actual, strict=True)):
            for code, value in row.items():
                digits = len(value.partition(".")[2])
                number = simulated[code]
                # OPSWBL and OpGHG call NINT, which rounds .5 away from zero.
                if (
                    code
                    in (
                        "PREC",
                        "SWTD",
                        "CO2END",
                        "CO2ENC",
                        "CO2GED",
                        "CO2EC",
                        "CCEQC",
                        "NCEQC",
                        "MCEQC",
                        "TCEQC",
                    )
                    and "." not in value
                ):
                    number = nint(number)
                if float(f"{number:.{digits}f}") != float(value):
                    pytest.fail(f"{path.name} run {run}, row {i + 1} {code}: {number} != {value}")


def check_reports(folder, runs):
    for filename, attr in (
        ("SWBalSum.OUT", "water_balance_summary"),
        ("SoilNBalSum.OUT", "n_balance"),
    ):
        if not (folder / filename).is_file():
            continue
        lines = (folder / filename).read_text(encoding="latin-1").splitlines()
        header = next(line[1:].split() for line in lines if line.startswith("@"))
        rows = [line.split() for line in lines if line.strip() and line.split()[0].isdigit()]
        for run, values in zip(runs, rows, strict=True):
            actual = getattr(run, attr)
            for key, value in zip(header[4:], values[4:], strict=True):
                digits = len(value.partition(".")[2])
                assert float(f"{actual[key]:.{digits}f}") == float(value), (
                    run.run,
                    key,
                    actual[key],
                    value,
                )
    for report, attr in BALANCES.items():
        path = folder / report
        if not path.exists():
            continue
        for run, expected in zip(runs, read_balance_report(path), strict=True):
            actual = getattr(run, attr)
            assert expected.run == run.run
            assert actual["season"].split() == " ".join(expected.season).split()
    for file, attr in (("Evaluate", "evaluate"), ("EnvSum", "env_summary")):
        lines = (folder / (file + ".OUT")).read_text(encoding="latin-1").splitlines()
        data = [line for line in lines if line.strip() and line.startswith(" ")]
        # In a rotation CSCER writes Evaluate in its own column order, and no EnvSum.
        written = [r for r in runs if file != "EnvSum" or r.summary["MODEL"] == "WHAPS048"]
        for run, expected in zip(written, data, strict=True):
            record = getattr(run, attr)
            if run.summary["MODEL"] == "CSCER048":
                values = [v for k, v in record.items() if k != "HEADER"]
                for actual, value in zip(values, expected.split(), strict=True):
                    if isinstance(actual, str):
                        assert actual == value
                    else:
                        digits = len(value.partition(".")[2])
                        assert float(f"{actual:.{digits}f}") == float(value)
                continue
            actual = record["TEXT"]
            # FileA may spell a measurement as 45.00 where read_observed returns 45.
            for ours, theirs in zip(actual.split(), expected.split(), strict=True):
                if ours != theirs:
                    assert float(ours) == float(theirs), (run.run, file, ours, theirs)
    for result, row in zip(runs, read_summary_text(folder / "Summary.OUT"), strict=True):
        for code, value in row.items():
            actual = result.summary[code]
            if isinstance(actual, str):
                assert actual == value, (code, actual, value)
            else:
                digits = len(value.partition(".")[2])
                printed = nint(actual) if "." not in value else float(f"{actual:.{digits}f}")
                assert printed == float(value), (result.run, code, actual, value)


@pytest.mark.parametrize(
    ("site", "variant"),
    [(site, v) for site in SITES for v in ("stock", "water", "potential")]
    + [("KSAS8101", v) for v in ("pest", "frop", "frost", "snow", "ozone")],
)
def test_all_treatments(site, variant, reference):
    folder = reference / (site + "-" + variant)
    args = arguments(folder / (site + ".WHX"), 1, SITES[site], "SOIL.SOL", "WHAPS048")
    if variant in ("snow", "frost"):
        args["species"] = Species.from_spe(folder / "WHAPS048.SPE")
    if variant == "ozone":
        args["weather"] = Weather.from_wth(*(folder / name for name in SITES[site]))
    # OPTEMPY2K rounds the genotype as it writes its intermediate file.
    inp = (folder / "DSSAT48.INP").read_text(encoding="latin-1").splitlines()
    assert inp[2].split() == ["MODEL", "WHAPS048"]
    cul = inp[-1]
    assert cul[:6] == args["cultivar"].id
    assert cul[24:30].strip() == args["cultivar"].eco
    p = season(site, 1, variant)[0]
    assert list(p.cul.values()) == [single(float(v)) for v in cul[30:].split()]
    runs = simulate_treatments(
        args["experiment"],
        weather=args["weather"],
        soil=args["soil"],
        genotypes={("WH", "WHAPS"): (args["cultivar"], args["ecotype"], args["species"])},
        model="WHAPS048",
        observed=read_observed(INPUTS / (site + ".WHA")),
        outputs=default_outputs()
        | set(BALANCES)
        | {"SoilWater.OUT", "SWBalSum.OUT", "SoilNBalSum.OUT"},
    )
    assert len(runs) == {"KSAS8101": 6, "RORO7401": 8, "SWSW7501": 14}[site]
    assert all(len(r.daily[0]) == (52 if site == "RORO7401" else 51) for r in runs)
    for file, attr in DAILY.items():
        path = folder / (file + ".OUT")
        if path.is_file():
            check_daily(path, attr, runs)
    check_reports(folder, runs)


def season(site, treatment, variant):
    inputs = arguments(INPUTS / f"{site}.WHX", treatment, SITES[site], "SOIL.SOL", "WHAPS048")
    experiment = inputs["experiment"]
    entry = experiment.treatment(treatment)
    planting = experiment.planting(entry.mp)
    methods = experiment.simulation_control(entry.sm).methods
    water = variant != "potential"
    profile, sw = read_soil(
        inputs["soil"],
        methods.mesol,
        "Y" if water else "N",
        experiment.initial_condition(entry.ic),
        "Y" if variant == "stock" else "N",
        experiment.soil_analysis(entry.sa),
    )
    model = Phenology(
        inputs["cultivar"],
        inputs["ecotype"],
        inputs["species"],
        planting.pldp,
        profile.layers("dlayr"),
        profile.layers("ll"),
        water,
    )
    return model, inputs["weather"], planting.pdate, sw[1 : profile.nlayr + 1]


def test_no_germination_below_lower_limit():
    model, _, _, _ = season("KSAS8101", 1, "stock")
    for day in range(1, 23):
        model.step(1981000 + day, 20, 10, 12.0, model.ll)
        if day < 22:
            assert model.istage == 8
            assert model.mdate == -99
    assert (model.status, model.mdate, model.istage) == (12, 1981022, 6)


def test_sowing_depth_and_extraction_depth_are_in_different_units():
    model, _, _, _ = season("KSAS8101", 1, "stock")
    assert model.sdepth == 5.5
    # The layer that WH_temp checks is found each day, with the layers of that day.
    assert (level(model.sdepth, model.width), model.l0) == (0, 1)
    assert model.cul["VSEN"] == 1.25
    assert model.pgdd[9] == 73.0
    # WH_temp checks the top layer using DLAYR * 10. At 5.5 cm planting
    # depth the separate WH_PHENOL check is in the second layer.
    sw = [model.ll[0], 0.3, 0.3]
    for day in (1, 2, 3):
        model.step(1981000 + day, 20, 10, 12.0, sw)
        assert model.istage == 8
    sw[0] += 0.01
    model.step(1981004, 20, 10, 12.0, sw)
    assert model.istage == 9


def test_nwheat_state_survives_an_intervening_ceres_run():
    """DSSAT-CSM 4.8.6.4 mode A, KSAS8101, SMODEL WHAPS / CSCER / WHAPS."""
    site = INPUTS / "KSAS8101.WHX"
    whaps = arguments(site, 1, SITES["KSAS8101"], "SOIL.SOL", "WHAPS048")
    ceres = arguments(site, 2, SITES["KSAS8101"], "SOIL.SOL", "WHCER048")
    exp = whaps["experiment"]
    original = exp.simulation_control(1)
    original.general.smodel = "WHAPS"
    other = deepcopy(original)
    other.level = 2
    other.general.smodel = "CSCER"
    exp.simulation_controls.append(other)
    exp.treatment(2).sm = 2
    runs = simulate_treatments(
        exp,
        treatments=(1, 2, 3),
        weather=whaps["weather"],
        soil=whaps["soil"],
        genotypes={
            ("WH", model): (args["cultivar"], args["ecotype"], args["species"])
            for model, args in (("WHAPS", whaps), ("CSCER", ceres))
        },
        outputs={"PlantGro.OUT", "Weather.OUT", "ET.OUT", "SoilWater.OUT", "Summary.OUT"},
    )
    assert [round(r.summary["HWAM"]) for r in runs] == [2070, 3485, 3444]
    third = runs[2]
    # Saved NWheat AREAH affects evaporation on day 1, then soil water and tillers.
    assert f"{third.weather[0]['VPDF']:.2f}" == "0.37"
    assert f"{third.weather[0]['VPD']:.2f}" == "1.61"
    assert f"{third.et[0]['EOAA']:.3f}" == "3.604"
    assert f"{third.soil_water_layers[0]['SW1D']:.4f}" == "0.1329"
    assert f"{third.daily[186]['TPSM']:.1f}" == "320.5"


def test_nwheat_csv_keeps_the_two_plant_text_files():
    """The reports of KSAS8101 with FMOPT=C, as written by WH_OPGROW."""
    args = arguments(INPUTS / "KSAS8101.WHX", 1, SITES["KSAS8101"], "SOIL.SOL", "WHAPS048")
    args["experiment"].simulation_control(1).outputs.fmopt = "C"
    files = dssat_outputs(Land(**args, model="WHAPS"))
    assert {"PlantGro.OUT", "PlantN.OUT", "summary.csv", "weather.csv"} <= files
    omitted = {"plantgro.csv", "plantn.csv", "evaluate.csv"}
    assert not omitted & files
    result = simulate(**args, model="WHAPS", outputs=omitted | {"summary.csv"})
    assert write_csv(result, "summary.csv")
    assert all(write_csv(result, name) is None for name in omitted)


@pytest.mark.parametrize("variant", ["sequence", "century"])
def test_nwheat_ceres_rotation(tmp_path, variant):
    """DSSAT Q with a real soil, weather and N, including transfers at harvest."""
    with ZipFile(DATA / f"whaps-{variant}.zip") as archive:
        archive.extractall(tmp_path)
    site = tmp_path / "KSAS9601.SQX"
    whaps = arguments(site, 1, ("GAGR9626.WTH",), "SOIL.SOL", "WHAPS048")
    ceres = arguments(site, 1, ("GAGR9626.WTH",), "SOIL.SOL", "WHCER048")
    runs = simulate_sequence(
        whaps["experiment"],
        weather=whaps["weather"],
        soil=whaps["soil"],
        genotypes={
            ("WH", model): (args["cultivar"], args["ecotype"], args["species"])
            for model, args in (("WHAPS", whaps), ("CSCER", ceres))
        },
        outputs=default_outputs()
        | set(BALANCES)
        | {"SoilWater.OUT", "SWBalSum.OUT", "SoilNBalSum.OUT", "SOMLITN.OUT"},
    )
    assert [r.summary["MODEL"] for r in runs] == [
        "WHAPS048",
        "CSCER048",
        "WHAPS048",
        "CSCER048",
        "WHAPS048",
    ]
    for name, attr in DAILY.items():
        if name not in ("Pest", "Mulch"):
            check_daily(tmp_path / (name + ".OUT"), attr, runs, sequence=True)
    if variant == "century":
        check_daily(tmp_path / "Mulch.OUT", "mulch", runs, sequence=True)
        check_daily(tmp_path / "SOMLITN.OUT", "som_nitrogen", runs, sequence=True)
    check_reports(tmp_path, runs)
