"""The methods of potential evapotranspiration and the infiltration options, against DSSAT-CSM.

No wheat, barley or maize experiment distributed with DSSAT uses another method of potential
evapotranspiration than Priestley-Taylor (``EVAPO = R``) or leaves out the effects of the mulch
(``INFIL = N``). The reference runs are variants of those experiments with one option changed,
run by DSSAT-CSM v4.8.6.4 with the water and nitrogen balances. Every day and every column of
``ET.OUT`` is compared at the precision DSSAT printed, and the end-of-season results. See
``tests/data/README_pet.md``.
"""

from dataclasses import dataclass, field

import pytest
from conftest import DATA, INPUTS, Case, as_written, check, load, printed_tolerance, read_summary

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.crops.genotype import Species
from cropsimpy.crops.plant import read_asce_kt
from cropsimpy.io.out import read_out_text
from cropsimpy.weather.weathr import calc_tdew

UFGA = {"soil_file": "MZ.SOL", "genotype": "MZCER048", "layers": 9}
KSAS = {
    "weather": ("KSAS8101.WTH", "KSAS8201.WTH"),
    "soil_file": "SOIL.SOL",
    "genotype": "WHCER048",
    "days": 261,
    "crop_days": 251,
    "layers": 9,
}


@dataclass
class PetCase(Case):
    """A reference run of this file: the option it changes and the files kept besides ET.OUT."""

    evapo: str = "R"  # Method of potential evapotranspiration of the run
    values: int = 83  # Values of Summary.OUT that cropsimpy computes: all
    # Other daily files kept: the attribute of the result, its rows and its columns.
    others: dict[str, tuple[str, int, int]] = field(default_factory=dict)


def ufga(method: str, **more) -> PetCase:
    """Treatment 4 of UFGA8201.MZX (maize, irrigated, 401 kg N/ha) with its own weather.

    The weather file has neither wind nor dew point: the methods take their defaults, a wind
    run of 86.4 km/d (2 m/s for the ASCE methods) and a dew point equal to the minimum
    temperature (2 degrees below it for the ASCE methods).
    """
    return PetCase(
        folder=f"ufga8201_evapo_{method.lower()}_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("UFGA8201.WTH",),
        days=130,
        crop_days=129,
        evapo=method,
        **UFGA,
        **more,
    )


def emsc(method: str, **more) -> PetCase:
    """The same treatment moved to 2018 with the weather of EMSC1801.WTH (Sao Carlos, Brazil).

    That file has the dew point, the wind run and the relative humidity of every day.
    """
    return PetCase(
        folder=f"ufga8201_emsc_evapo_{method.lower()}_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("EMSC1801.WTH",),
        days=145,
        crop_days=144,
        evapo=method,
        **UFGA,
        **more,
    )


def irlb(method: str, **more) -> PetCase:
    """The same treatment moved to 1992 with the weather of IRLB9201.WTH (Los Banos).

    That file has the vapor pressure, the relative humidity and the wind run, and no dew
    point: the methods that take a measured vapor pressure (F, S, T) use it, and the dew point
    comes from the relative humidity.
    """
    return PetCase(
        folder=f"ufga8201_irlb_evapo_{method.lower()}_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("IRLB9201.WTH",),
        days=104,
        crop_days=103,
        evapo=method,
        **UFGA,
        **more,
    )


def ksas(method: str, **more) -> PetCase:
    """Treatment 6 of KSAS8101.WHX (wheat, irrigated, 180 kg N/ha): no wind, no dew point."""
    return PetCase(
        folder=f"ksas8101_evapo_{method.lower()}_trt6",
        experiment="KSAS8101.WHX",
        treatment=6,
        evapo=method,
        values=83,
        **KSAS,
        **more,
    )


def swif(method: str, **more) -> PetCase:
    """Treatment 14 of SWSW7501.WHX (wheat, irrigated, 164 kg N/ha) moved to 2021.

    The weather is that of SWIF2101.WTH (Swift Current): the wind run, measured at 10 m, and
    the relative humidity, without dew point. The leaf area index goes above 6.
    """
    return PetCase(
        folder=f"swsw7501_swif_evapo_{method.lower()}_trt14",
        experiment="SWSW7501.WHX",
        treatment=14,
        weather=("SWIF2101.WTH",),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=102,
        crop_days=89,
        layers=9,
        evapo=method,
        values=83,
        **more,
    )


CASES = [
    # FAO-56 Penman-Monteith
    ufga("F"),
    ksas("F"),
    emsc("F", others={"Weather.OUT": ("weather", 145, 23)}),
    irlb("F", others={"Weather.OUT": ("weather", 104, 23)}),
    swif("F", others={"Weather.OUT": ("weather", 102, 23)}),
    # ASCE standardized reference with the dual crop coefficient: short and tall reference
    ksas("S"),
    emsc("S"),
    irlb("S"),
    swif("S"),
    ufga("T"),
    emsc("T"),
    # Dynamic Penman-Monteith
    ufga("D", others={"PlantGro.OUT": ("daily", 129, 49)}),
    emsc("D"),
    # FAO-24 Penman
    ksas("P"),
    emsc("P"),
    # Meyer
    ufga("M"),
    emsc("M"),
    # No effects of the mulch on runoff, evaporation and the water balance: 70% of the
    # residues of the previous crop are left on the surface (4550 kg/ha).
    PetCase(
        folder="ksas8101_infil_n_trt6",
        experiment="KSAS8101.WHX",
        treatment=6,
        values=83,
        others={"SoilWat.OUT": ("soil_water", 262, 27)},
        **KSAS,
    ),
]


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[PetCase, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_the_run_is_that_of_the_folder(case_and_result):
    # The experiment file of each folder is the one DSSAT ran: it asks for the option.
    case, _ = case_and_result
    values = load(DATA / case.folder, case)
    methods = values["experiment"].simulation_control(1).methods
    options = values["experiment"].simulation_control(1).options
    assert (options.water, options.nitro) == ("Y", "Y")
    if "infil" in case.folder:
        assert (methods.evapo, methods.infil) == ("R", "N")
    else:
        assert (methods.evapo, methods.infil) == (case.evapo, "S")


def test_evapotranspiration_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "ET.OUT", result.et, case.days, 24)
    assert len(codes) == 24  # Every column of ET.OUT
    assert {"EOAA", "EOPA", "EOSA", "ETAA", "EPAA", "ESAA", "EMAA", "EOAC", "ETAC"} <= set(codes)
    assert {"REFA", "KCAA", "KBSA", "KEAA"} <= set(codes)


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    # Every value of Summary.OUT that cropsimpy computes.
    codes = [code for code in expected if code in result.summary.values]
    assert len(codes) == case.values
    assert {"HWAM", "CWAM", "ETCM", "EPCM", "ESCM", "ROCM", "DRCM", "NUCM", "NLCM"} <= set(codes)
    for code in codes:
        printed = expected[code]
        assert result.summary.values[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


def test_the_other_files_kept_match_dssat_at_the_printed_precision(case_and_result):
    # Weather.OUT has the dew point and the wind at 2 m as the methods receive them,
    # PlantGro.OUT the canopy height and SoilWat.OUT the runoff and the water in the mulch.
    case, result = case_and_result
    for file, (attribute, days, columns) in case.others.items():
        check(case, file, getattr(result, attribute), days, columns)


def test_the_evapotranspiration_is_written_with_the_digits_of_dssat(case_and_result):
    """Every method computes in single precision, as DSSAT-CSM does.

    `printed_tolerance` allows one part in ten thousand more than the digits printed. The
    FAO-24 Penman method (``EVAPO = P``) and that of Meyer (``M``) computed in double precision
    were within it, with one to four values a season that ended in another digit.
    """
    case, result = case_and_result
    files = {"ET.OUT": "et"} | {file: other[0] for file, other in case.others.items()}
    for file, attribute in files.items():
        ((_, _, _, expected),) = read_out_text(DATA / case.folder / file)
        different = [
            (line["DOY"], code, line[code], value)
            for line, row in zip(expected, getattr(result, attribute), strict=True)
            for code, value in row.items()
            if not as_written(line[code], value)
        ]
        assert different == [], (file, len(different), different[:5])


def test_the_asce_methods_give_the_reference_and_the_crop_coefficients(case_and_result):
    case, result = case_and_result
    if case.evapo not in ("S", "T"):
        # No reference evapotranspiration: DSSAT writes -99.
        assert all(
            day["REFA"] == day["KCAA"] == day["KBSA"] == day["KEAA"] == -99 for day in result.et
        )
        return
    for day in result.et:
        assert day["REFA"] >= 0.0001
        # Evapotranspiration, transpiration and evaporation over that of the reference.
        assert day["KCAA"] == pytest.approx(day["ETAA"] / day["REFA"])
        assert day["KBSA"] == pytest.approx(day["EPAA"] / day["REFA"])
        assert day["KEAA"] == pytest.approx((day["ESAA"] + day["EMAA"]) / day["REFA"])
        assert day["KCAA"] == pytest.approx(day["KBSA"] + day["KEAA"])
        # The potential transpiration and evaporation add up to the potential
        # evapotranspiration: both are the reference times a coefficient.
        assert day["EOPA"] + day["EOSA"] == pytest.approx(day["EOAA"], abs=1.0e-4)


def last_row(folder: str, file: str = "ET.OUT") -> dict[str, str]:
    ((_, _, _, rows),) = read_out_text(DATA / folder / file)
    return rows[-1]


def test_each_method_changes_the_results_of_dssat():
    # Potential evapotranspiration of the season (mm) in DSSAT's runs of treatment 4 of
    # UFGA8201 with each method and the same weather, and with Priestley-Taylor.
    season = {
        method: float(last_row(folder)["EOAC"])
        for method, folder in [
            ("R", "ufga8201_trt4"),
            ("F", "ufga8201_evapo_f_trt4"),
            ("T", "ufga8201_evapo_t_trt4"),
            ("D", "ufga8201_evapo_d_trt4"),
            ("M", "ufga8201_evapo_m_trt4"),
        ]
    }
    assert season == {"R": 564.94, "F": 511.16, "T": 791.23, "D": 538.81, "M": 592.65}
    # And of treatment 6 of KSAS8101.
    season = {
        method: float(last_row(folder)["EOAC"])
        for method, folder in [
            ("R", "ksas8101_trt6"),
            ("F", "ksas8101_evapo_f_trt6"),
            ("S", "ksas8101_evapo_s_trt6"),
            ("P", "ksas8101_evapo_p_trt6"),
        ]
    }
    assert season == {"R": 570.29, "F": 503.51, "S": 765.76, "P": 633.31}


# ----------------------------------------------------------------------------------------------
# What each method takes from the weather and from the crop.


def land_of(case: Case, **changes: str) -> Land:
    """Return the land of a case, with some of its simulation methods changed."""
    values = load(DATA / case.folder, case)
    methods = values["experiment"].simulation_control(1).methods
    for name, value in changes.items():
        setattr(methods, name, value)
    return Land(values.pop("experiment"), values.pop("treatment"), **values)


def run_until_it_stops(land: Land) -> tuple[SimulationResult, Exception | None]:
    """Run a season day by day and return what it produced and the error that stopped it."""
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    try:
        while not land.ended:
            land.next_day()
            land.run(Phase.RATE, result)
            land.run(Phase.INTEGR, result)
            land.run(Phase.OUTPUT, result)
    except ValueError as error:
        return result, error
    return result, None


def test_without_wind_or_dew_point_the_weather_module_gives_defaults():
    land = land_of(CASES[0])
    land.run(Phase.SEASINIT, SimulationResult())
    land.next_day()
    land.run(Phase.RATE, SimulationResult())
    weather = land.wvars
    assert (weather.nowind, weather.notdew) == (True, True)
    assert weather.windsp == single(86.4)  # km/d: 1 m/s
    assert weather.windrun == -99.0
    assert weather.tdew == weather.tmin
    assert (weather.rhum, weather.vapr) == (-99.0, -99.0)
    assert (weather.windht, weather.refht, weather.xelev) == (3.0, 2.0, 10.0)


def test_the_wind_is_brought_to_two_metres_and_the_dew_point_comes_from_the_humidity():
    case = next(case for case in CASES if case.folder == "swsw7501_swif_evapo_f_trt14")
    land = land_of(case)
    land.run(Phase.SEASINIT, SimulationResult())
    land.next_day()
    land.run(Phase.RATE, SimulationResult())
    weather = land.wvars
    # 12 May 2021 in SWIF2101.WTH: wind run 339 km/d at 10 m, relative humidity 42%.
    assert (weather.nowind, weather.notdew) == (False, True)
    assert (weather.windrun, weather.windht, weather.rhum) == (339.0, 10.0, 42.0)
    assert weather.windsp == pytest.approx(339.0 * (2.0 / 10.0) ** 0.2)
    assert weather.tdew == pytest.approx(calc_tdew(weather.tmin, 42.0))
    assert weather.xelev == 817.0


def test_a_measured_dew_point_is_used_as_it_is():
    case = next(case for case in CASES if case.folder == "ufga8201_emsc_evapo_f_trt4")
    land = land_of(case)
    land.run(Phase.SEASINIT, SimulationResult())
    land.next_day()
    land.run(Phase.RATE, SimulationResult())
    weather = land.wvars
    # 25 February 2018 in EMSC1801.WTH: dew point 18.5, wind run 205.5 km/d; no height given
    # for the wind, so it is taken as measured at 2 m.
    assert (weather.nowind, weather.notdew) == (False, False)
    assert (weather.tdew, weather.windsp, weather.windht) == (18.5, 205.5, 2.0)
    assert weather.rhum == single(75.6)


def test_the_fao56_method_limits_the_leaf_area_index_to_six(case_and_result):
    # The routine of DSSAT limits the leaf area index in the variable of its caller, so the
    # potential transpiration of the day is computed with 6 too. The run of SWSW7501 ends two
    # days with more than 6 (6.18 and 6.07 in DSSAT's PlantGro.OUT): without the limit the
    # transpiration of the days after them (199 and 200) would not agree with DSSAT's.
    case, result = case_and_result
    if case.folder != "swsw7501_swif_evapo_f_trt14":
        return
    assert [(day["DOY"], day["LAID"]) for day in result.daily if day["LAID"] > 6.0] == [
        (198, pytest.approx(6.18, abs=0.005)),
        (199, pytest.approx(6.07, abs=0.005)),
    ]
    by_day = {day["DOY"]: day for day in result.et}
    assert by_day[199]["EOPA"] == pytest.approx(4.894, abs=0.0005)  # 4.903 without the limit
    assert by_day[200]["EOPA"] == pytest.approx(2.282, abs=0.0005)  # 2.283 without the limit


def test_the_dynamic_method_gets_a_default_height_when_the_crop_gets_leaves(case_and_result):
    # PLANT takes the canopy height as not computed by the crop model: on the first day with
    # leaves it sets it to 0.5 m. CERES-Maize computes its own from the next day on.
    case, result = case_and_result
    if case.folder != "ufga8201_evapo_d_trt4":
        return
    heights = [day["CHTD"] for day in result.daily]
    assert heights[:14] == [0.0] * 11 + [0.5] + [pytest.approx(0.0018, abs=1e-4)] + [
        pytest.approx(0.0031, abs=1e-4)
    ]
    assert max(heights[12:]) < 1.61


def test_the_dynamic_method_stops_when_wheat_is_taller_than_it_can_take():
    # CSCER gives its height in cm and PLANT passes it on to a routine that takes metres. Above
    # 13.33 the routine asks for the logarithm of a negative number: DSSAT-CSM stops with a
    # floating point exception. A DSSAT-CSM built with a WRITE statement in PET.for stopped on
    # day 86 of 1982, with a height of 13.3460.
    land = land_of(ksas("F"), evapo="D")
    result, error = run_until_it_stops(land)
    assert isinstance(error, ValueError)
    assert "EVAPO = D" in str(error)
    assert "floating point exception" in str(error)
    assert land.yrdoy == 1982086
    assert land.plant.canht == pytest.approx(13.3460, abs=5.0e-5)
    assert len(result.et) == 172  # The days before, which agree with what DSSAT wrote.


def test_the_hourly_method_runs_until_the_crop_has_leaves():
    # The hourly Priestley-Taylor method reduces the transpiration with the vapor pressure
    # deficit, with two parameters that only the cassava model gives. With maize DSSAT-CSM
    # stops on the first day with leaves, day 69 of 1982: "VPD sensitivity parameter PHSV
    # missing for EVAPO method H". The 13 days before, of bare soil, are in its ET.OUT.
    case = PetCase(
        folder="ufga8201_evapo_h_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("UFGA8201.WTH",),
        days=13,
        crop_days=12,
        **UFGA,
    )
    land = land_of(case)
    assert land.spam.meevp == "H"
    result, error = run_until_it_stops(land)
    assert isinstance(error, ValueError)
    assert "PHSV" in str(error)
    assert land.yrdoy == 1982069
    check(case, "ET.OUT", result.et, 13, 24)
    # The potential evapotranspiration is the sum of that of the 24 hours.
    hours = land.spam.petstate.et0
    assert len(hours) == 25
    assert land.spam.eo == pytest.approx(sum(hours[1:]))
    assert hours[12] > hours[9] > 0.0 == hours[1] == hours[24]
    # It is not that of the daily method: in DSSAT's runs, 0.788 mm against 0.759 mm on the
    # second day, and 37.12 mm against 35.59 mm in the 13 days.
    ((_, _, _, daily),) = read_out_text(DATA / "ufga8201_trt4" / "ET.OUT")
    assert (daily[1]["EOAA"], daily[12]["EOAC"]) == ("0.759", "35.59")
    assert (result.et[1]["EOAA"], result.et[12]["EOAC"]) == (
        pytest.approx(0.788, abs=0.0005),
        pytest.approx(37.12, abs=0.005),
    )


def test_the_energy_balance_method_and_unknown_methods_are_refused():
    with pytest.raises(NotImplementedError, match="EVAPO = Z"):
        land_of(CASES[0], evapo="Z")
    # DSSAT-CSM stops on the first day: "Undefined EVAPO parameter in FileX."
    with pytest.raises(ValueError, match="EVAPO = 'X'"):
        land_of(CASES[0], evapo="X")
    with pytest.raises(ValueError, match="EVAPO = ' '"):
        land_of(CASES[0], evapo=None)
    # The input module of DSSAT reads the methods in upper case.
    assert land_of(CASES[0], evapo="f").spam.meevp == "F"


def test_the_species_files_give_the_crop_coefficients_of_the_asce_methods():
    # The section "!*EVAPOTRANSPIRATION" of the species files, read as READ_ASCE_KT does.
    expected = {
        "WHCER048": ((0.50, 1.10), (0.50, 1.03)),
        "BACER048": ((0.50, 1.10), (0.50, 1.03)),
        "MZCER048": ((0.50, 1.15), (0.50, 0.96)),
    }
    for name, (short, tall) in expected.items():
        species = Species.from_spe(INPUTS / f"{name}.SPE")
        assert read_asce_kt(species, "S") == short
        assert read_asce_kt(species, "T") == tall
        assert read_asce_kt(species, "F") == (0.0, 0.0)  # Not read with the other methods
        # A fallow gets the lowest values that DSSAT accepts.
        assert read_asce_kt(species, "S", "FA") == read_asce_kt(species, "T", "FA") == (0.30, 0.25)

    # DSSAT-CSM stops if the section is missing or a value is out of range.
    species = Species.from_spe(INPUTS / "MZCER048.SPE")
    species.coefficients["SKCBMAX"] = [1.6]
    with pytest.raises(ValueError, match="SKCBMAX"):
        read_asce_kt(species, "S")
    assert read_asce_kt(species, "T") == (0.50, 0.96)
    species.coefficients["TSKC"] = [0.2]
    with pytest.raises(ValueError, match="TSKC"):
        read_asce_kt(species, "T")
    del species.coefficients["SSKC"]
    with pytest.raises(ValueError, match="EVAPOTRANSPIRATION"):
        read_asce_kt(species, "T")


def test_a_species_file_without_the_evapotranspiration_section_has_no_coefficients(tmp_path):
    text = (INPUTS / "MZCER048.SPE").read_text(encoding="latin-1")
    start = text.index("!*EVAPOTRANSPIRATION")
    path = tmp_path / "MZCER048.SPE"
    path.write_text(text[:start], encoding="latin-1")
    species = Species.from_spe(path)
    assert "SSKC" not in species.coefficients
    whole = Species.from_spe(INPUTS / "MZCER048.SPE")
    assert {code: whole.coefficients[code] for code in ("SSKC", "SKCBMAX", "TSKC", "TKCBMAX")} == {
        "SSKC": [0.5],
        "SKCBMAX": [1.15],
        "TSKC": [0.5],
        "TKCBMAX": [0.96],
    }
    # The rest of the file is read as before.
    del whole.coefficients["SSKC"], whole.coefficients["SKCBMAX"]
    del whole.coefficients["TSKC"], whole.coefficients["TKCBMAX"]
    assert whole.coefficients == species.coefficients


# ----------------------------------------------------------------------------------------------
# Infiltration options: the effects of the mulch.

MULCH = next(case for case in CASES if case.folder == "ksas8101_infil_n_trt6")


def test_without_mulch_effects_there_is_no_mulch_output_and_no_water_in_the_mulch(
    case_and_result,
):
    case, result = case_and_result
    if case is not MULCH:
        assert len(result.mulch) == case.days + 1
        return
    # DSSAT writes no Mulch.OUT, and the mulch holds no water.
    assert result.mulch == []
    assert not (DATA / case.folder / "Mulch.OUT").exists()
    assert all(day["MWTD"] == 0.0 for day in result.soil_water)
    assert all(day["EMAA"] == 0.0 for day in result.et)


def test_the_mulch_changes_the_results_with_the_other_infiltration_options():
    # DSSAT-CSM, with the mulch effects (INFIL = S): 306 mm of evapotranspiration and 2200
    # kg/ha of grain, against 461 mm and 3048 kg/ha without them.
    values = load(DATA / MULCH.folder, MULCH)
    assert values["experiment"].initial_condition(1).icrip == 30
    without = simulate(**values).summary
    assert (round(without["ETCM"]), round(without["HWAM"])) == (461, 3048)

    results = {}
    for infil in ("S", "M", "R", "X", None, "n"):
        values = load(DATA / MULCH.folder, MULCH)
        values["experiment"].simulation_control(1).methods.infil = infil
        result = simulate(**values)
        results[infil] = result.summary.values
        assert (len(result.mulch) > 0) == (infil in ("S", "M", "R"))
    assert (round(results["S"]["ETCM"]), round(results["S"]["HWAM"])) == (306, 2200)
    # R and M model the mulch as S does; any other value leaves it out, as N does.
    assert results["M"] == results["R"] == results["S"]
    assert results["X"] == results[None] == results["n"] == without.values
