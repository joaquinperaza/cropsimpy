"""Management and environment options, against DSSAT-CSM v4.8.6.4.

The automatic management (planting, irrigation, fertilizer, residues, harvest), the options of
the irrigations, the fertilizers and their application methods, residue applications,
tillage deeper than the soil and drip irrigation of a tilled soil, environmental
modifications, the sources of the CO2 concentration, ozone, soil analyses, chemical
applications, fallow and a plastic mulch. Few of them are used by the wheat, barley and maize
experiments distributed with DSSAT, so most reference runs are variants of those experiments.
DSSAT-CSM ran each of them, and every day and every column of the daily output files that the
folder keeps is compared at the precision DSSAT printed, with the end-of-season results. See the
section "Management and environment options" of ``tests/data/README.md``.
"""

from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path

import pytest
from conftest import (
    DATA,
    INPUTS,
    differences,
    event_differences,
    printed_tolerance,
    read_inp,
    read_summary,
)

from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.utils import curv
from cropsimpy.io.out import read_mgmtevent, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.management.opmgmt import format_event
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather, WeatherDay

# Daily output files of DSSAT and the lists of records that cropsimpy gives for them
ATTRIBUTES = {
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "SoilNi.OUT": "soil_n",
    "SoilWat.OUT": "soil_water",
    "ET.OUT": "et",
    "Mulch.OUT": "mulch",
    "Weather.OUT": "weather",
    "MgmtOps.OUT": "management",
    "SoilTemp.OUT": "soil_temperature",
    "N2O.OUT": "n2o",
}
# The value of Summary.OUT that is not compared: the treatment number, which identifies the
# line.
NOT_COMPUTED = {"TRNO"}


@dataclass
class Run:
    """A reference run: a treatment of an experiment file in its folder under tests/data."""

    folder: str
    filex: str
    treatment: int
    # Values that do not agree with DSSAT, by output file: "year-day code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)

    @property
    def path(self) -> Path:
        return DATA / self.folder


def wheat(folder: str, treatment: int = 3, **more) -> Run:
    """A variant of ``KSAS8101.WHX``: wheat, Ashland, Kansas, 1981-82."""
    return Run(folder, "KSAS8101.WHX", treatment, **more)


def maize(folder: str, treatment: int = 1, **more) -> Run:
    """A variant of ``UFGA8201.MZX``: maize, Gainesville, Florida, 1982."""
    return Run(folder, "UFGA8201.MZX", treatment, **more)


RUNS = [
    # Fertilizer: the automatic options apply nothing (DSSAT-CSM has the automatic
    # fertilization commented out), D on days after planting, every kind of material and every
    # application method, slow release, urease and nitrification inhibitors.
    wheat("ksas8101_ferti_a_trt3"),
    wheat("ksas8101_ferti_d_trt3"),
    wheat("ksas8101_fert_types_trt3"),
    wheat("ksas8101_fert_methods_trt3"),
    wheat("ksas8101_fert_sr_trt3"),
    wheat("ksas8101_fert_inhib_trt3"),
    # Residue applications: on dates, on days after planting, automatic.
    wheat(
        "ksas8101_resid_r_trt3",
        # The water content of a layer rounded to the other side than in DSSAT (see the
        # README): with DSSAT's water contents every value agrees.
        known={"SoilNi.OUT": ["1981-329 NH9D"]},  # DSSAT 0.01, cropsimpy 0.0150
    ),
    wheat("ksas8101_resid_d_trt3"),
    wheat("ksas8101_resid_a_trt3"),
    # Irrigation: automatic by the soil water (A, F), by the evapotranspiration (E, T), as
    # reported and then automatic (P, W), on days after planting (D); lines of automatic
    # irrigation by growth stage, with limits of water and of frequency.
    wheat("ksas8101_irrig_a_trt3"),
    wheat("ksas8101_irrig_f_trt3"),
    wheat("ksas8101_irrig_e_trt3"),
    wheat("ksas8101_irrig_t_trt3"),
    wheat("ksas8101_irrig_p_trt6", 6),
    wheat("ksas8101_irrig_w_trt6", 6),
    wheat("ksas8101_irrig_d_trt6", 6),
    maize("ufga8201_irrig_gs_trt1"),
    maize("ufga8201_irrig_avwat_trt1"),
    # Planting: automatic, forced, a window in which the crop cannot be planted, automatic
    # without a water balance (by the soil temperature alone).
    maize("ufga8201_plant_a_trt1"),
    maize("ufga8201_plant_f_trt1"),
    maize("ufga8201_plant_a_fail_trt1"),
    maize("ufga8201_potential_plant_a"),
    wheat("ksas8101_plant_a_trt3"),
    wheat("ksas8101_plant_a_fail_trt3"),
    wheat("ksas8101_potential_plant_f"),
    # Harvest: automatic, automatic after its window, on days after planting, at a growth
    # stage, and the mowing option X, which harvests on the reported date.
    maize("ufga8201_harvs_a_trt1"),
    maize("ufga8201_harvs_a_late_trt1"),
    maize("ufga8201_harvs_d_trt1"),
    maize("ufga8201_harvs_g_trt1"),
    maize("ufga8201_harvs_x_trt1"),
    wheat("ksas8101_harvs_a_trt3"),
    wheat("ksas8101_harvs_d_trt3"),
    wheat("ksas8101_harvs_g_trt3"),
    wheat("ksas8101_harvs_r_trt3"),
    # Tillage: drip irrigation of a tilled soil, tillage deeper than the soil, and tillage
    # without a water balance.
    wheat("ksas8101_till_drip_trt6", 6),
    wheat("ksas8101_till_deep_trt6", 6),
    wheat("ksas8101_potential_till_trt6", 6),
    # Experiments of DSSAT: maize after a green manure (residues), fallow with the CERES
    # organic matter module, and growth chambers (environmental modifications).
    Run("ebpl8501_trt2", "EBPL8501.MZX", 2),
    Run("ebpl8501_fallow_g_trt4", "EBPL8501.MZX", 4),
    Run("gagr0201_trt2", "GAGR0201.MZX", 2),
    # Environmental modifications with every operator on every variable.
    maize(
        "ufga8201_emsc_env_trt4",
        4,
        # Soil evaporation, the water left in the top layer (see the README).
        known={"ET.OUT": ["2018-072 ESAA"]},  # DSSAT 0.140, cropsimpy 0.13945
    ),
    # CO2: from the weather file (its station, its days) and the default concentration.
    wheat("ksas8101_co2_w_trt3"),
    wheat("ksas8101_co2_wd_trt3"),
    wheat("ksas8101_co2_d_trt3"),
    # Ozone damage of CERES-Maize (DISES = O).
    maize("ufga8201_ozone_trt4", 4),
    # Soil analyses, and chemical applications (which change nothing).
    wheat("ksas8101_sa_trt3"),
    maize("ufga8201_sa_trt4", 4),
    maize("ufga8201_chem_trt4", 4),
    # The report of the management events without the water and nitrogen balances (the
    # fertilizer is applied, without its N), and with no option of the daily report of the
    # operations on: OpMgmt then writes every event with the date its variables start with.
    wheat("ksas8101_potential_opout", 1),
    maize("ufga8201_potential_opout"),
    maize("ufga8201_potential_noops"),
    # Weather files with missing or wrong records near the start and in the season: the
    # weather that starts the season comes from the last record of the file when the day
    # before the start is missing, or from the record after it when it has errors; a day
    # without a record, or with errors, ends the season that day.
    maize("ufga8201_wx_gap_before_trt1"),
    maize("ufga8201_wx_bad_before_trt1"),
    maize("ufga8201_wx_late_start_trt1"),
    maize("ufga8201_wx_gap_mid_trt1"),
    maize("ufga8201_wx_bad_last_trt1"),
    # A plastic mulch (PMALB and PMWD of the field): part of the surface covered, which runs
    # off all its rain and does not evaporate, with both methods of soil evaporation; and the
    # whole surface covered, which takes the albedo of the plastic.
    maize("ufga8201_pmulch_part_trt4", 4),
    maize("ufga8201_pmulch_mesev_s_trt4", 4),
    wheat("ksas8101_pmulch_part_trt3"),
    wheat(
        "ksas8101_pmulch_full_irrig_a_trt3",
        # A soil temperature at a print tie: DSSAT 8.1, cropsimpy 8.151 (see the README)
        known={"SoilTemp.OUT": ["1982-025 TS9D"]},
    ),
]
BY_FOLDER = {run.folder: run for run in RUNS}


def first_of(folder: Path, name: str) -> Path:
    """Return the file of a run folder, or of tests/data/inputs if the folder lacks it."""
    return folder / name if (folder / name).exists() else INPUTS / name


def weather_files(folder: Path, wsta: str, year: int) -> list[Path]:
    """Return the weather files of a field, by the names that DSSAT-CSM gives them."""
    wsta = wsta.strip()
    if len(wsta) == 8:  # A file name: the next years follow it.
        names = [f"{wsta[:4]}{(int(wsta[4:6]) + k) % 100:02d}{wsta[6:]}.WTH" for k in range(3)]
    else:
        names = [f"{wsta[:4]}{(year + k) % 100:02d}01.WTH" for k in range(3)]
    return [path for name in names if (path := first_of(folder, name)).exists()]


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    experiment = Experiment.from_filex(run.path / run.filex)
    treatment = experiment.treatment(run.treatment)
    entry = experiment.cultivar(treatment.cu)
    field_ = experiment.field(treatment.fl)
    sdate = experiment.simulation_control(treatment.sm).general.sdate
    genotype = "WHCER048" if run.filex.endswith("WHX") else "MZCER048"
    # A fallow takes the genotype of the maize of its experiment, which it does not use.
    ingeno = entry.ingeno if entry.cr != "FA" else experiment.cultivar(1).ingeno
    cultivar = Cultivar.from_cul(first_of(run.path, f"{genotype}.CUL"), ingeno)
    soil_file = first_of(run.path, "SOIL.SOL" if genotype == "WHCER048" else "MZ.SOL")
    if not (run.path / "SOIL.SOL").exists() and genotype == "MZCER048":
        soil_file = INPUTS / "MZ.SOL"
    return {
        "experiment": experiment,
        "treatment": run.treatment,
        "weather": Weather.from_wth(*weather_files(run.path, field_.wsta, sdate.year)),
        "soil": Soil.from_sol(soil_file, field_.id_soil),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(first_of(run.path, f"{genotype}.ECO"), cultivar.eco),
        "species": Species.from_spe(first_of(run.path, f"{genotype}.SPE")),
    }


@cache
def result(folder: str) -> SimulationResult:
    return simulate(**arguments(BY_FOLDER[folder]))


def daily_files():
    """The pairs of a run and a daily file of DSSAT that its folder keeps."""
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in RUNS
        for name in ATTRIBUTES
        if (run.path / name).exists()
    ]


@pytest.mark.parametrize(("run", "name"), daily_files())
def test_every_day_and_column_of_the_daily_files_matches_dssat(run, name):
    ((_, _, codes, expected),) = read_out_text(run.path / name)
    simulated = getattr(result(run.folder), ATTRIBUTES[name])
    assert len(simulated) == len(expected)
    # The columns that the options turn on in DSSAT, and no others, in its order.
    assert list(simulated[0]) == codes
    found = differences(expected, simulated, codes)
    assert [line.partition(":")[0] for line in found] == run.known.get(name, []), (
        f"{len(found)} differences:\n" + "\n".join(found[:20])
    )


@pytest.mark.parametrize(
    "run",
    [run for run in RUNS if (run.path / "MgmtEvent.OUT").exists()],
    ids=lambda run: run.folder,
)
def test_the_management_events_match_dssat(run):
    # MgmtEvent.OUT: planting, the growth stages of CERES-Maize, every operation with its
    # amount, the end of the season and the share of the yield and by-product harvested.
    (expected,) = read_mgmtevent(run.path / "MgmtEvent.OUT")
    assert event_differences(expected, result(run.folder).management_events) == []


def test_the_management_events_are_written_as_dssat_writes_them():
    # The lines that format_event writes are those of the file, but for the values that differ
    # in their last printed digit (none in this run).
    run = BY_FOLDER["ufga8201_irrig_gs_trt1"]
    lines = (run.path / "MgmtEvent.OUT").read_text(encoding="latin-1").splitlines()
    start = next(number for number, line in enumerate(lines) if line.startswith("@RUN")) + 2
    written = [line for e in result(run.folder).management_events for line in format_event(e)]
    assert written == [line for line in lines[start:] if line.strip()]


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_season_results_match_dssat_summary(run):
    expected = read_summary(run.path / "Summary.OUT")
    summary = result(run.folder).summary
    missing = [code for code in expected if code not in summary and code not in NOT_COMPUTED]
    assert missing == []
    for code in expected:
        if code in summary:
            printed = expected[code]
            assert summary[code] == pytest.approx(float(printed), abs=printed_tolerance(printed)), (
                code
            )


@pytest.mark.parametrize(
    "run", [run for run in RUNS if (run.path / "SoilNBalSum.OUT").exists()], ids=str
)
def test_nitrogen_balance_of_the_soil_matches_dssat(run):
    lines = (run.path / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))
    balance = result(run.folder).n_balance
    assert len(expected) == len(balance) == 26
    for code, printed in expected.items():
        assert balance[code] == pytest.approx(float(printed), abs=printed_tolerance(printed)), code


# ----------------------------------------------------------------------------------------------
# What the runs show


def summary_of(folder: str) -> dict[str, str]:
    return read_summary(DATA / folder / "Summary.OUT")


def test_the_automatic_fertilization_applies_nothing():
    # FERTI = A: the automatic fertilization of Fert_Place is commented out in DSSAT-CSM.
    summary = summary_of("ksas8101_ferti_a_trt3")
    assert (summary["NI#M"], summary["NICM"]) == ("0", "0")
    assert result("ksas8101_ferti_a_trt3").summary["NICM"] == 0.0


def test_fertilizer_on_days_after_planting_is_that_of_the_reported_dates():
    # The two applications of KSAS8101 treatment 3 given as days 0 and 132 after planting.
    assert summary_of("ksas8101_ferti_d_trt3")["HWAM"] == "4848"
    assert result("ksas8101_ferti_d_trt3").summary["NICM"] == 180.0


@pytest.mark.parametrize(
    ("folder", "status", "harvest"),
    [
        # Automatic, within the window and the day after it: the status is that of the crop
        # at maturity, which PLANT prefers to that of the harvest.
        ("ufga8201_harvs_a_trt1", 1, 1982194),
        ("ufga8201_harvs_a_late_trt1", 1, 1982201),
        ("ufga8201_harvs_d_trt1", 2, 1982167),  # 110 days after planting
        ("ufga8201_harvs_g_trt1", 3, 1982144),  # At growth stage 4 (beginning of grain fill)
        ("ufga8201_harvs_x_trt1", 2, 1982160),  # Mowing option: on the reported date
        ("ksas8101_harvs_r_trt3", -99, 1982160),  # CSCER harvests: the status is not set
    ],
)
def test_the_harvest_options_end_the_season_as_in_dssat(folder, status, harvest):
    summary = summary_of(folder)
    assert (int(summary["CRST"]), int(summary["HDAT"])) == (status, harvest)
    simulated = result(folder).summary
    assert (simulated["CRST"], simulated["HDAT"]) == (status, harvest)


def test_a_crop_that_could_not_be_planted():
    # The window closes on day 70 with the soil too dry: the season ends that day. The
    # harvest at maturity then reports status 1, as in DSSAT-CSM.
    summary = result("ufga8201_plant_a_fail_trt1").summary
    assert (summary["PDAT"], summary["MDAT"], summary["HDAT"]) == (-99, 1982070, 1982070)
    assert summary["CRST"] == 1
    # CSCER sends nothing to Summary.OUT for a crop it never planted.
    summary = result("ksas8101_plant_a_fail_trt3").summary
    assert (summary["PDAT"], summary["HWAM"], summary["HDAT"]) == (-99, -99, 1981290)


def test_soil_analysis_replaces_the_properties_of_the_profile():
    # DSSAT48.INP holds the soil as the input module passes it on, after the analysis has
    # replaced the bulk density, the organic carbon, the total N and the pH of its layers.
    for run in (BY_FOLDER["ksas8101_sa_trt3"], BY_FOLDER["ufga8201_sa_trt4"]):
        values = arguments(run)
        land = Land(**values)
        soilprop = land.soilprop
        layers = [line for line in read_inp(run.path / "DSSAT48.INP")["*SOIL"][3:]]
        layers = [line for line in layers if line.strip()][: soilprop.nlayr]
        assert len(layers) == soilprop.nlayr
        for number, line in enumerate(layers, start=1):
            bd, oc = float(line[42:48]), float(line[48:54])
            totn, ph, phkcl = float(line[72:78]), float(line[78:84]), float(line[84:90])
            assert (soilprop.bd[number], soilprop.oc[number]) == (bd, oc)
            assert (soilprop.totn[number], soilprop.ph[number]) == (totn, ph)
            assert soilprop.phkcl[number] == phkcl


def test_chemical_applications_change_nothing():
    # DSSAT-CSM v4.8.6.4 only reads them: the run is that of UFGA8201 treatment 4.
    with_chemicals = result("ufga8201_chem_trt4").summary.values
    values = arguments(BY_FOLDER["ufga8201_chem_trt4"])
    values["experiment"].simulation_control(1).options.chem = "N"
    without = simulate(**values).summary.values
    assert with_chemicals == without
    land = Land(**arguments(BY_FOLDER["ufga8201_chem_trt4"]))
    assert land.chemical.nchem == 2
    assert [a.chcod for a in land.chemical.applications] == ["CH001", "CH021"]


def test_a_chemical_application_that_dssat_refuses():
    values = arguments(BY_FOLDER["ufga8201_chem_trt4"])
    values["experiment"].chemical(1).applications[0].chamt = None  # -99: not valid
    with pytest.raises(ValueError, match="amount of a chemical application"):
        Land(**values)


def test_the_curve_types_of_curv_match_the_fortran_function():
    # CURV of Utilities/UTILS.for, compiled with gfortran and evaluated on a grid of every
    # curve type (tests/data/curv/main.for): single-precision values, eight digits.
    lines = (DATA / "curv" / "CURV.txt").read_text().splitlines()
    types = set()
    for line in lines:
        ctype, *numbers = line.split()
        xb, x1, x2, xm, x, expected = (float(number) for number in numbers)
        assert curv(ctype, xb, x1, x2, xm, x) == pytest.approx(expected, rel=2e-6, abs=2e-6)
        types.add(ctype)
    assert len(types) == 15


def test_the_weather_that_starts_the_season():
    # The day before the start (day 55 of 1982) is missing: IPWTH takes the last record it
    # read, that of day 365 of the file of the start year (2.0 MJ/m2, 16.7 and 12.8 degrees).
    values = arguments(BY_FOLDER["ufga8201_wx_gap_before_trt1"])
    land = Land(**values)
    land.run(Phase.SEASINIT, SimulationResult())
    weather = land.wvars
    assert (weather.srad, weather.tmax, weather.tmin) == (2.0, 16.7, 12.8)
    # With the file of the next year after it, the record is still that of the file of the
    # start year; as one file, it is the last record of the series.
    more = Weather.from_wth(BY_FOLDER["ufga8201_wx_gap_before_trt1"].path / "UFGA8201.WTH")
    more.days.append(WeatherDay(date=date(1983, 1, 1), srad=9.0, tmax=20.0, tmin=10.0, rain=0))
    for ends, expected in (([date(1982, 12, 31), date(1983, 1, 1)], 2.0), ([], 9.0)):
        more.ends = ends
        values["weather"] = more
        land = Land(**values)
        land.run(Phase.SEASINIT, SimulationResult())
        assert land.wvars.srad == expected


@pytest.mark.parametrize(
    ("folder", "end", "days"),
    [
        ("ufga8201_wx_late_start_trt1", 1982056, 1),  # No record for the start date
        ("ufga8201_wx_gap_mid_trt1", 1982100, 45),  # No record for day 100
        ("ufga8201_wx_bad_last_trt1", 1982056, 0),  # No good record to start the season with
    ],
)
def test_a_day_without_weather_ends_the_season(folder, end, days):
    simulated = result(folder)
    assert simulated.summary["HDAT"] == end
    assert len([day for day in simulated.soil_water if day["DAS"] > 0]) == days
