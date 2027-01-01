"""Sessions whose runs ask for different things, against DSSAT-CSM v4.8.6.4.

The treatments of an experiment of DSSAT share, nearly always, their simulation controls. In the
sessions here each treatment has its own ones: some runs have no nitrogen balance, or another
infiltration method, or another organic matter module, or write other files with another
verbosity. Other sessions have the treatments of several experiments, with their soils and their
weather, or run experiments of several crops and models in turns. What a module keeps from one run
to the next (``SAVE``) then shows, and so does which files each run writes, adds lines to or
deletes.

Each case is one call of ``dscsm048`` (``A``, or ``N``, ``B``, ``Q``, ``F`` or ``Y`` with a batch file), and ``reports.zip`` has
every file that it left: its names are part of the reference. What is compared:

- the files that the session leaves, and the lines of ``OUTPUT.LST``;
- which runs are in each report, and every value of them, as DSSAT writes it;
- the lines of ``Evaluate.OUT`` and ``EnvSum.OUT``, with their headings, the lines of
  ``OVERVIEW.OUT``, the messages, and the operations of ``MgmtEvent.OUT``;
- every line of the comma-separated files, whose numbers have all the digits of a REAL.

See "Sessions with several simulation controls" in ``tests/data/README.md``.
"""

import re
import tempfile
from dataclasses import replace
from functools import lru_cache
from itertools import chain, islice
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from conftest import DATA, event_differences
from reference.supplemental_reports import message_fields
from reference.validate_soybean import DAILY, SEASONAL, read_reference
from test_beyond_the_experiments import decimals, decoded, lines, same
from test_uncommon_options import field_weather, genotype_files, inputs

from cropsimpy.core.outputs import (
    CSV_CROP_FILES,
    CSV_CROP_LISTS,
    OUTPUT_FILES,
    POTATO_CSV_FILES,
    cscer_evaluate_written,
    csv_crop_list,
    dssat_deletes,
    dssat_outputs,
)
from cropsimpy.core.reports import Reports
from cropsimpy.core.session import Session, run_model, simulate_sequence
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.plant import crop_model
from cropsimpy.io.csvout import CSV_FILES, write_csv
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_balance_report, read_messages, read_mgmtevent
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CASES = DATA / "session_controls"
# case: experiment file, the name of its measurements, model, run mode
SESSIONS = {
    "soybean_without_operations": ("KALV2305.SBX", "KALV2305", "CRGRO048", "A"),
    "cotton_never_sown": ("KDLV5202.COX", "KDLV5202", "CRGRO048", "A"),
    "maize_in_batch": ("HGLV3205.MZX", "HGLV3205", "MZCER048", "N"),
    "ixim_in_batch": ("HDLV2204.MZX", "HDLV2204", "MZIXM048", "N"),
    "sorghum_in_batch": ("HELV4202.SGX", "HELV4202", "SGCER048", "N"),
    "sorghum_with_and_without_nitrogen": ("HELV5101.SGX", "HELV5101", "SGCER048", "A"),
    "nwheat_with_and_without_nitrogen": ("HALV5107.WHX", "HALV5107", "WHAPS048", "A"),
    "rice_with_and_without_mulch": ("HFLV5103.RIX", "HFLV5103", "RICER048", "A"),
    "rice_in_batch": ("HFLV4108.RIX", "HFLV4108", "RICER048", "N"),
    "wheat_never_sown": ("HHLV5103.WHX", "HHLV5103", "CSCER048", "A"),
    "wheat_with_and_without_overview": ("HHLV2501.WHX", "HHLV2501", "CSCER048", "A"),
    "cropsim_with_and_without_outputs": ("HBLV3104.WHX", "HBLV3104", "CSCRP048", "A"),
    "cropsim_in_batch": ("HBLV5305.WHX", "HBLV5305", "CSCRP048", "N"),
    "soybean_of_two_experiments": ("KAMG0203.SBX", "KAMG0203", "CRGRO048", "A"),
    "rice_of_two_experiments": ("HFMG0202.RIX", "HFMG0202", "RICER048", "A"),
    "barley_of_two_experiments": ("HIMG0305.BAX", "HIMG0305", "CSCER048", "A"),
    "cropsim_barley_of_two_experiments": ("HCMG0302.BAX", "HCMG0302", "CSCRP048", "A"),
    "cropsim_barley_not_always_sown": ("HCLV0201.BAX", "HCLV0201", "CSCRP048", "A"),
    # Of several experiments and models, which each FileX names (SMODEL) or takes by its crop
    "maize_soybean_and_tomato": ("BATCH.v48", "", "", "B"),
    "nwheat_sorghum_and_tomato": ("BATCH.v48", "", "", "N"),
    "beans_rice_barley_and_sorghum": ("BATCH.v48", "", "", "N"),
    "barley_after_wheat_never_sown": ("BATCH.v48", "", "", "N"),
    "canola_and_maize_in_shallow_soils": ("BATCH.v48", "", "", "B"),
    "soybean_and_maize_of_two_stations": ("BATCH.v48", "", "", "B"),
    "peanut_after_tomato": ("BATCH.v48", "", "", "B"),
    "flooded_rice_after_sorghum": ("BATCH.v48", "", "", "B"),
    "fallow_after_maize": ("BATCH.v48", "", "", "B"),
    "maize_without_drains_after_one_with_them": ("BATCH.v48", "", "", "N"),
    "barleys_after_a_wheat_never_sown": ("BATCH.v48", "", "", "N"),
    "barley_after_cropsim_without_harvest": ("BATCH.v48", "", "", "N"),
    # A fallow keeps the leaf angle, the fresh weights and the planting date of the crops before it
    "fallows_after_a_tomato_a_wheat_and_a_sorghum": ("BATCH.v48", "", "", "B"),
    # START = E or P, and the experiment does not give that date: DSSAT starts the season on -99
    # and ends it there, on a date before those of the calendar. The next seasons start on 901
    # and 1901, and run one day with the weather and the temperatures of the crop before
    "wheat_without_a_start_after_a_barley": ("BATCH.v48", "", "", "B"),
    # The run after it takes the weather file of the next year for one that it cannot open
    "ixim_after_a_maize_without_a_start": ("BATCH.v48", "", "", "N"),
    "fallow_without_a_start_after_a_sunflower": ("BATCH.v48", "", "", "N"),
    "sorghum_without_a_start": ("HEHO0109.SGX", "HEHO0109", "SGCER048", "A"),
    "peanut_without_a_start": ("KBHO0103.PNX", "KBHO0103", "CRGRO048", "A"),
    # A tilled soil that the irrigation of the run before goes on settling
    "rainfed_cotton_after_an_irrigated_one": ("KDTI0401.COX", "KDTI0401", "CRGRO048", "A"),
    "sunflower_evaluation_that_ends_blank": ("KHEV0501.SUX", "KHEV0501", "CRGRO048", "A"),
    "rice_without_nitrogen_after_a_flooded_one": ("HFCH0401.RIX", "HFCH0401", "RICER048", "A"),
    # The fraction of the grain harvested is a REAL: 1 - 0.9 is 0.10000002 of it left
    "rotation_with_partial_harvests": ("UYHF6901.SQX", "", "", "Q"),
    # The bottom of a tilled soil, which settles, rises above the roots of a wheat (NWheat)
    "rotation_on_a_soil_that_settles": ("UYTS7001.SQX", "", "", "Q"),
    # A rotation, whose runs have the field and the verbosity of its first component
    "rotation_of_two_fields_and_verbosities": ("UFVS8201.SQX", "", "", "Q"),
    # The first run asks for the phosphorus model, which goes on in the runs that do not
    "nwheat_after_soybean_with_phosphorus": ("UYPN6901.SQX", "", "", "Q"),
    # Its soil analysis does not start at the layers of the profile: pH, clay... have decimals
    "sorghum_and_wheat_with_phosphorus": ("UYPR6901.SQX", "", "", "Q"),
    # Methane is left in the soil at the end of the rice, with the organic matter of Godwin
    "flooded_wheat_after_a_flooded_rice": ("UYFR6601.SQX", "", "", "Q"),
    # The line of maxima of the cultivar file: its dead leaves do not fit in the five characters of
    # Csopline, and SNWLD is -99 from the day on which they pass 99999 kg/ha
    "barley_with_100_tonnes_of_dead_leaves": ("BATCH.v48", "", "", "B"),
    # START = I, before SDATE: DSSAT looks for the weather file UFGA**01.WTH, which does not exist
    "maize_started_on_its_initial_conditions": ("UFIM8201.MZX", "UFIM8201", "MZCER048", "A"),
    "cropsim_started_on_its_initial_conditions": ("KSIE8101.WHX", "KSIE8101", "CSCRP048", "A"),
    # ... and with generated weather, it checks the dates of the operations against SDATE
    "maize_with_a_harvest_before_its_start": ("UFIH8201.MZX", "UFIH8201", "MZCER048", "A"),
    # START = P in the year after SDATE, whose weather file is the one that MAKEFILEW looks at
    "wheat_started_on_its_planting_date": ("KSIP8101.WHX", "KSIP8101", "CSCER048", "A"),
    "maize_with_a_start_date_in_the_year_before": ("UFSD0201.MZX", "UFSD0201", "MZCER048", "A"),
    # A crop starts its second season with REAL numbers as it does the first
    "maize_with_phosphorus_two_years": ("HGPS0201.MZX", "HGPS0201", "MZCER048", "A"),
    # N2O.OUT prints four layers of a soil of three, and materials without the N or the P to apply
    "sorghum_with_phosphorus_in_two_soils": ("HEPS8201.SGX", "HEPS8201", "SGCER048", "A"),
    # SoilNoPoBal makes SoilNBalSum.OUT for the phosphorus alone, with its title and no line
    "sorghum_with_phosphorus_without_nitrogen_outputs": ("BATCH.v48", "", "", "B"),
    # Phosphorus measured by no known method, and carbon at half a hundredth, in the messages
    "sorghum_of_an_analysis_without_its_method": ("HEPS1401.SGX", "HEPS1401", "SGCER048", "A"),
    # The window of the automatic planting, which the experiment does not ask for, is of days
    # before the first one of the weather file, whose dates have seven digits
    "forecast_of_barley_with_a_window_it_does_not_use": (
        "HCLV0304.BAX",
        "HCLV0304",
        "CSCRP048",
        "Y",
    ),
    # Each yearly weather file has its own columns: a season that goes on in the next year reads
    # them where the header of the file that it started with has them
    "wheat_in_a_year_of_other_columns": ("HHLV0305.WHX", "HHLV0305", "CSCER048", "N"),
    # The dates of the second file have seven digits, and DSSAT reads five as in the first one:
    # the season ends on its first day, on which the soybean is sown
    "soybean_without_weather_on_its_first_day": ("KALV0304.SBX", "KALV0304", "CRGRO048", "N"),
    # The messages of the start of a run, which the members of a forecast do not repeat
    "forecast_of_cropsim_with_warnings": ("HBLV0305.WHX", "HBLV0305", "CSCRP048", "Y"),
    # The site of a forecast is that of its observed weather, whatever makes the ensemble
    "forecast_of_rice_with_the_generator": ("HFLV0302.RIX", "HFLV0302", "RICER048", "Y"),
    # DSSAT reads the date of the last record, 92115, with the first digit of its radiation:
    # 921151 is before the start, so that the forecast is a pre-season one
    "forecast_of_tomato_read_as_preseason": ("KELV0306.TMX", "KELV0306", "CRGRO048", "Y"),
    # A planting window that is missed is a line of the overview only with OVVEW = Y
    "forecast_of_barley_without_overview": ("HCLV2605.BAX", "HCLV2605", "CSCRP048", "Y"),
    # The second treatment goes on where the first one left the file of 1979, past the end of
    # that of 1980: the last day read is the weather of the whole observed season
    "forecast_of_rice_past_the_last_record": ("HFLV0304.RIX", "HFLV0304", "RICER048", "Y"),
    # The crop models read the planting details as the input module writes them: the direction of
    # the rows without decimals (IXIM), whole populations with more than 9999 seeds per m2
    # (CERES-Maize), and one decimal of the population at seeding, without that at emergence, and
    # of the depth (NWheat)
    "planting_details_with_more_decimals": ("BATCH.v48", "", "", "B"),
    # EPIC reads the dry matter of the tops that OPVIEW sent the day before, in every crop
    "soybean_after_rice_with_the_epic_soil_temperature": ("BATCH.v48", "", "", "B"),
    # CSCER does not read the inputs of the crop after one never sown, nor warns of them again
    "wheat_never_sown_with_a_population_that_does_not_fit": (
        "HHHO3508.WHX",
        "HHHO3508",
        "CSCER048",
        "A",
    ),
    # The first lines of soilpi.csv in a run after the first have the date of the last one of the
    # run before. Its first component has WATER, NITRO and MESOM in small letters
    "rotation_with_phosphorus_every_ten_days": ("UYPH6625.SQX", "", "", "Q"),
    # The four experiments of sweet corn that DSSAT distributes, whole
    "sweet_corn_of_2002": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    "sweet_corn_of_2003": ("UFCI0301.SWX", "UFCI0301", "SWCER048", "A"),
    "sweet_corn_of_2004": ("UFCI0401.SWX", "UFCI0401", "SWCER048", "A"),
    "sweet_corn_of_2005": ("UFCI0501.SWX", "UFCI0501", "SWCER048", "A"),
    # FMOPT C: CsvOutputs has no line for sweet corn, and there is no plantgro.csv
    "sweet_corn_in_csv_files": ("UFCI0401.SWX", "UFCI0401", "SWCER048", "A"),
    # GROUT N: SW_FreshWt asks for the growth outputs, and FreshWt.OUT is not written
    "sweet_corn_without_growth_outputs": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    # The spatial analysis (S), a line of the batch file each treatment, and the yield forecast
    # (Y) from April 10 over the three years before: the modes that all the crops share
    "sweet_corn_in_a_spatial_run": ("BATCH.v48", "", "", "S"),
    "forecast_of_sweet_corn": ("UFCI0501.SWX", "UFCI0501", "SWCER048", "Y"),
    # Drawn coefficients, over a wider range than those of SWCER048.CUL
    "sweet_corn_of_drawn_cultivars": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    # A damage to each part of the plant in SW_GROSUB, from before the emergence. DSSAT has no
    # coefficients of pests for sweet corn: those of CERES-Maize, renamed, are beside the FileX
    "sweet_corn_with_pests": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    # The same coefficients in the grain filling: less than one plant in 100 m2 is left, and with
    # few stems and leaves the grains take nitrogen from the roots
    "sweet_corn_damaged_in_the_filling": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    # The five ways in which SW_GROSUB ends the crop: grains that fill too slowly, days without
    # assimilates, CDAY cold days, no leaves in the cold and no leaves without water
    "sweet_corn_that_ends_early": ("UFCI0201.SWX", "UFCI0201", "SWCER048", "A"),
    # KSTD is the one that the maize left in the module of the plant, and FreshWt.OUT has the
    # lines of the sweet corn and those of the tomato, every ten days
    "sweet_corn_maize_and_tomato": ("BATCH.v48", "", "", "B"),
    # MZ_OPGROW counts the days since its last line from a sweet corn to an IXIM and a maize
    "rotation_of_sweet_corn_ixim_and_maize": ("UYSW6625.SQX", "", "", "Q"),
    # The farm model (F): CSCER counts the days of the second run from the day before its start,
    # and does not find the measurements of its treatment, as in a rotation
    "farm_of_a_soybean_and_a_wheat": ("UYPH6620.SQX", "", "", "F"),
    # The farm model with a sweet corn and then a maize, which starts after the sweet corn ended
    "farm_of_a_sweet_corn_and_a_maize": ("UYSW6625.SQX", "", "", "F"),
    # The ten experiments of potato that DSSAT distributes, whole: 55 treatments
    "potato_aucb7001": ("AUCB7001.PTX", "AUCB7001", "PTSUB048", "A"),
    "potato_cpsr1302": ("CPSR1302.PTX", "CPSR1302", "PTSUB048", "A"),
    "potato_dijy9001": ("DIJY9001.PTX", "DIJY9001", "PTSUB048", "A"),
    "potato_nycu8001": ("NYCU8001.PTX", "NYCU8001", "PTSUB048", "A"),
    "potato_osbo8801": ("OSBO8801.PTX", "OSBO8801", "PTSUB048", "A"),
    "potato_wabe0301": ("WABE0301.PTX", "WABE0301", "PTSUB048", "A"),
    "potato_wapa9202": ("WAPA9202.PTX", "WAPA9202", "PTSUB048", "A"),
    "potato_wapa9302": ("WAPA9302.PTX", "WAPA9302", "PTSUB048", "A"),
    "potato_wapa9402": ("WAPA9402.PTX", "WAPA9402", "PTSUB048", "A"),
    "potato_wapa9502": ("WAPA9502.PTX", "WAPA9502", "PTSUB048", "A"),
    # A crop that never emerges between two that do, one without water and nitrogen balances,
    # and populations, seed pieces and sprouts at the limits of their columns and beyond
    "potato_of_unusual_plantings": ("DIJL9001.PTX", "DIJL9001", "PTSUB048", "A"),
    # A treatment for each section of the experiment file, with numbers and codes of six characters,
    # of which DSSAT-CSM skips the first; and dates, of a crop that uses the year
    "potato_with_numbers_of_six_columns": ("DIJL9013.PTX", "DIJL9013", "PTSUB048", "A"),
    "wheat_with_dates_of_six_digits": ("KSAL8101.WHX", "KSAL8101", "CSCER048", "A"),
    # Frost, heat, days of 3 and of 24 hours, 1500 ppm of CO2, and no rain
    "potato_in_unusual_weather": ("DIJL9002.PTX", "DIJL9002", "PTSUB048", "A"),
    # The seed has to germinate, which it does in a warm and moist soil or not at all; from
    # 28 cm it emerges a day later if the seed piece limits the sprout
    "potato_without_sprouts": ("DIJL9010.PTX", "DIJL9010", "PTSUB048", "A"),
    # HARVS R, M, D and G, part of the tubers and of the haulm, before the emergence, never, and
    # before the planting
    "potato_harvested_in_every_way": ("DIJL9003.PTX", "DIJL9003", "PTSUB048", "A"),
    # Drawn coefficients and ecotypes, over a wider range than those of PTSUB048.CUL and .ECO
    "potato_of_drawn_cultivars": ("DIJL9004.PTX", "DIJL9004", "PTSUB048", "A"),
    # Codes twice, numbers without a decimal point
    "potato_of_another_species_file": ("DIJL9005.PTX", "DIJL9005", "PTSUB048", "A"),
    "potato_with_automatic_management": ("DIJL9009.PTX", "DIJL9009", "PTSUB048", "A"),
    # METMP E, whose third run, CENTURY without the water balance, finds the mulch of the one before
    "potato_with_the_epic_soil_temperature": ("DIJL9011.PTX", "DIJL9011", "PTSUB048", "A"),
    # No nitrogen for the roots, and roots that leave in the soil the nitrogen that it keeps
    "potato_in_a_sand_without_nitrogen": ("DIJL9012.PTX", "DIJL9012", "PTSUB048", "A"),
    "potato_in_a_spatial_run": ("DIJL9006.PTX", "DIJL9006", "PTSUB048", "S"),
    # The last treatment gives the emergence of the last run that read measurements (PT_OPHARV)
    "potato_of_three_seasons": ("DIJL9007.PTX", "DIJL9007", "PTSUB048", "N"),
    "forecast_of_potato": ("DIJL9008.PTX", "DIJL9008", "PTSUB048", "Y"),
    # KSTD of PlantGro.OUT is that of the last maize or sweet corn
    "potato_maize_wheat_and_sweet_corn": ("BATCH.v48", "", "", "B"),
    # FMOPT C, C, C, A, C and C: PT_OPGROW writes PlantGro.csv itself, and CsvOutputs writes the
    # plantgro.csv of the maize. The second run ends before its planting and leaves two headers.
    # The fifth has a soil of 30 cm, with three layers, and SW4D of soilwat.csv is that of the soil
    # before it. The last has no nitrogen balance and leaves nothing in PlantN.csv
    "potato_and_maize_in_csv_files": ("BATCH.v48", "", "", "B"),
    # What a potato leaves to the soil and to the next potato, with Godwin and with CENTURY
    "rotation_of_potatoes_and_a_maize": ("UYPT6613.SQX", "", "", "Q"),
    "rotation_of_a_soybean_potatoes_and_a_wheat": ("UYPT6614.SQX", "", "", "Q"),
    # The potato does not ask for the phosphorus model that the soybean before it started
    "rotation_of_a_potato_with_the_phosphorus_of_a_soybean": ("UYPT6901.SQX", "", "", "Q"),
    "farm_of_a_potato_and_a_maize": ("UYPT6615.SQX", "", "", "F"),
}
OWN_EVALUATE = ("CSCER", "CSCRP")  # The models that write Evaluate.OUT themselves
BALANCES = {
    "SoilWatBal.OUT": "soil_water_balance",
    "SoilNiBal.OUT": "inorganic_n_balance",
    "SoilNoBal.OUT": "organic_n_balance",
    "SoilCBal.OUT": "carbon_balance",
}


def rules_of(land) -> SimpleNamespace:
    """What a season that has just ended writes and deletes in DSSAT-CSM."""
    return SimpleNamespace(
        written=set(dssat_outputs(land)),
        deleted=set(dssat_deletes(land)),
        verbosity=land.switches.idetl,
        format=land.switches.fmopt,
        lists={name: csv_crop_list(land, name) for name in CSV_CROP_FILES},
        model=land.model,
        own_evaluate=land.model == "CSCRP" or cscer_evaluate_written(land),
    )


def runs_of(case: str) -> list[tuple[str, int, str, str, bool]]:
    """The runs of a case: experiment, treatment, measurements, model, whether it is asked for."""
    folder = CASES / case
    filex, measured, model, _ = SESSIONS[case]
    if filex != "BATCH.v48":
        treatments = Experiment.from_filex(folder / filex).treatments
        return [(filex, entry.n, measured, model, True) for entry in treatments]
    rows = []  # Of several models: that of each experiment (SMODEL), or the one of its crop
    for line in (folder / filex).read_text(encoding="latin-1").splitlines()[3:]:
        name, number = line[:12].strip(), int(line[92:99])
        experiment = Experiment.from_filex(folder / name)
        level = experiment.treatment(number)
        crop = experiment.cultivar(level.cu).cr
        if crop == "FA":  # A fallow takes the genotype of the crop of its experiment
            crop = name[9:11]
        model = crop_model(crop, experiment.simulation_control(level.sm).general.smodel)
        rows.append((name, number, name[:8], f"{model}048", False))
    return rows


def forecast_weather(folder: Path) -> dict[str, Weather]:
    """The observed and the generated weather of a forecast, with the years of its ensemble."""
    found = {}
    for argument, kind in (("weather", "WTH"), ("generated", "WTG")):
        files = sorted(folder.glob(f"*.{kind}"), key=lambda p: (int(p.name[4:6]) + 50) % 100)
        if files:
            found[argument] = Weather.from_wth(*files)
    return found


def genotypes_of(folder: Path):
    """The function that gives a rotation the genotype files of the model of each crop."""

    def genotypes(entry, model):
        if entry.cr == "FA":
            return None, None, None
        cultivars, ecotypes, species = genotype_files(f"{model[:5]}048", entry.cr, folder)
        cultivar = Cultivar.from_cul(cultivars, entry.ingeno)
        ecotype = Ecotype.from_eco(ecotypes, cultivar.eco) if ecotypes.is_file() else None
        return cultivar, ecotype, Species.from_spe(species)

    return genotypes


def rotation(folder: Path, filex: str, mode: str = "Q") -> list:
    """The runs of the rotation of a FileX, with the genotype files of the model of each crop."""
    experiment = Experiment.from_filex(folder / filex)
    first = experiment.treatments[0]
    soil = Soil.from_sol(folder / "SOIL.SOL", experiment.field(first.fl).id_soil)
    return simulate_sequence(
        experiment, weather=field_weather(folder, experiment, first), soil=soil,
        genotypes=genotypes_of(folder), outputs=[*OUTPUT_FILES], rnmode=mode,
    )  # fmt: skip


def farm(folder: Path, filex: str, process: Session) -> list:
    """The runs of a farm: the lines of its batch file, a treatment each."""
    experiment = Experiment.from_filex(folder / filex)
    first = experiment.treatments[0]
    weather = field_weather(folder, experiment, first)
    soil = Soil.from_sol(folder / "SOIL.SOL", experiment.field(first.fl).id_soil)
    runs = []
    for line in (folder / "BATCH.v48").read_text(encoding="latin-1").splitlines()[3:]:
        entry = experiment.treatment(int(line[92:99]))
        model = run_model(experiment, entry)
        cultivar, ecotype, species = genotypes_of(folder)(experiment.cultivar(entry.cu), model)
        measured = {}
        if model[:5] != "CRGRO":  # It finds its FileA beside the experiment
            for argument, letter in (("observed", "A"), ("observed_daily", "T")):
                measured[argument] = read_observed(folder / f"{filex[:-1]}{letter}")
        runs += process.run(
            experiment, entry.n, int(line[106:113]), weather=weather, soil=soil,
            cultivar=cultivar, ecotype=ecotype, species=species, **measured,
        )  # fmt: skip
    return runs


@lru_cache(maxsize=2)  # The tests go case by case (scope="module")
def session(case: str) -> SimpleNamespace:
    """The runs of a case in one process, and what DSSAT-CSM left for them."""
    mode = SESSIONS[case][-1]
    with ZipFile(CASES / case / "reports.zip") as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    process = Session(mode, outputs=[*OUTPUT_FILES])
    runs, rules, lands = [], [], []
    seasend = Reports.seasend

    def noting(self, result):
        """End the reports of a season, and note its rules: the next one has the same land."""
        seasend(self, result)
        rules.append(rules_of(self.land))
        lands.append(self.land)

    with patch.object(Reports, "seasend", noting):
        if mode == "Q":
            runs = rotation(CASES / case, SESSIONS[case][0])
        elif mode == "F":
            runs = farm(CASES / case, SESSIONS[case][0], process)
        for filex, treatment, measured, model, asked in runs_of(case) if mode not in "QF" else ():
            arguments = inputs(CASES / case, treatment, filex, measured, model)
            if not asked:
                arguments.pop("model", None)
            if mode == "Y":
                arguments |= forecast_weather(CASES / case)
            runs += process.run(**arguments)
    assert len(runs) == len(rules)
    texts = {name: decoded(data) for name, data in files.items()}
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for name, text in texts.items():
            # The messages with their degree signs, which DSSAT writes in two ways
            encoding = "utf8" if name in ("WARNING.OUT", "INFO.OUT") else "latin-1"
            (folder / name).write_text(text, encoding=encoding, errors="replace", newline="\n")
        tables = {
            report: read_reference(only(folder, report)).items()
            for report in [*DAILY, *SEASONAL]
            if report + ".OUT" in files and report not in ("Evaluate", "EnvSum")
        }
        reports = {
            report: {run: values[report] for run, values in table if report in values}
            for report, table in tables.items()
        }
        messages = {
            kind: [message_fields(m) for m in read_messages(folder / f"{kind}.OUT")]
            for kind in ("WARNING", "INFO")
            if f"{kind}.OUT" in files
        }
        balances = {name: read_balance_report(folder / name) for name in BALANCES if name in files}
        events = read_mgmtevent(folder / "MgmtEvent.OUT") if "MgmtEvent.OUT" in files else []
    return SimpleNamespace(
        runs=runs, rules=rules, left=set(lands[-1].files_written), texts=texts,
        reports=reports, messages=messages, balances=balances, events=events, mode=mode,
    )  # fmt: skip


def only(folder: Path, report: str) -> Path:
    """A folder with one of the reports, to read it alone."""
    alone = folder / f"only {report}"
    alone.mkdir()
    (alone / f"{report}.OUT").write_bytes((folder / f"{report}.OUT").read_bytes())
    return alone


def in_file(case: SimpleNamespace, name: str) -> list[int]:
    """The runs whose lines a file has: those that write it, but for the ones deleted later."""
    found: list[int] = []
    for number, rules in enumerate(case.rules, 1):
        if name in rules.deleted:
            found = []
        if name in rules.written:
            found.append(number)
    return found


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_the_session_leaves_the_files_of_dssat(case):
    done = session(case)
    last = done.rules[-1]
    left = done.left - {"RunList.OUT", "OUTPUT.LST"}
    if last.format != "C":  # The comma-separated files are written when the session ends
        left -= {name for name in left if name.endswith(".csv") and name not in POTATO_CSV_FILES}
    if last.verbosity not in ("0", "N"):
        left |= {"RunList.OUT", "OUTPUT.LST"}
    else:
        # RUNLIST deletes its lists, and INFO.OUT if the note of the end of a run did not close it
        notes = [m.errkey for run in done.runs for m in run.messages if m.kind == "INFO"]
        if notes and notes[-1] != "ENDRUN":
            left.discard("INFO.OUT")
    assert left & set(OUTPUT_FILES) == set(done.texts) & set(OUTPUT_FILES)
    if "OUTPUT.LST" in done.texts:
        listed = [line.rstrip() for line in done.texts["OUTPUT.LST"].splitlines()]
        assert [line.rstrip() for line in done.runs[-1].output_list.splitlines()] == listed
    if "RunList.OUT" in done.texts:
        listed = [line.rstrip() for line in done.texts["RunList.OUT"].splitlines()[1:]]
        mine = []  # A line for each treatment, whatever its seasons and its verbosity
        for record in (run.run_list for run in done.runs if run.run_list):
            numbers = "".join(f"{record[code]:5d}" for code in ("NREP", "EXP", "TRT", "NYR"))
            mine.append(f"{numbers} {record['FILEX']}")
        assert mine == [line for line in listed if line]


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_every_value_of_every_run_is_the_one_of_dssat(case):
    done = session(case)
    compared = 0
    for report, tables in done.reports.items():
        attribute = (DAILY | SEASONAL)[report]
        written = in_file(done, report + ".OUT")
        if report in DAILY:  # A run may write the headings alone
            written = [n for n in written if getattr(done.runs[n - 1], attribute)]
        if done.mode == "Q" and report in DAILY:  # The runs of a rotation go on in one table
            table = iter([line for number in sorted(tables) for line in tables[number]])
            sizes = {number: len(getattr(done.runs[number - 1], attribute)) for number in written}
            tables = {number: list(islice(table, size)) for number, size in sizes.items()}
            assert next(table, None) is None, report
        assert sorted(tables) == written, report
        for number, table in tables.items():
            mine = getattr(done.runs[number - 1], attribute)
            pairs, column = [(table, mine)], list(tables.values())
            if report in DAILY:
                assert len(mine) == len(table), (number, report)
                pairs, column = list(zip(table, mine)), table
            for line, row in pairs:
                for code, text in line.items():
                    if code in ("Run", "FILEX", "TN", "CR") or (text == "" and code not in row):
                        continue
                    digits = None
                    if set(text) == {"*"}:  # Maybe the whole column: the one of the top layer
                        digits = decimals(column, code)
                        if digits is None:
                            top = re.sub(r"\d+$", "1", code)
                            digits = decimals(column, top) if top in line else None
                        digits = digits or (3 if code == "TLBD" else 0)  # F7.3, all asterisks
                    where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                    assert same(text, row.get(code), code, digits), (*where, row.get(code))
                    compared += 1
    assert compared


def of_the_tables(text: str) -> list[str]:
    """The lines of Evaluate.OUT or EnvSum.OUT, without the title of the file."""
    return [line for line in text.splitlines() if line.strip() and line[:1] not in "*$"]


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_the_lines_of_the_evaluation_and_of_the_environment(case):
    done = session(case)
    own = {  # The runs whose crop model writes a line itself
        number
        for number, rules in enumerate(done.rules, 1)
        if rules.model in OWN_EVALUATE and rules.own_evaluate and done.runs[number - 1].evaluate
    }
    for name, attribute in (("Evaluate.OUT", "evaluate"), ("EnvSum.OUT", "env_summary")):
        mine: list[str] = []
        for number, (run, rules) in enumerate(zip(done.runs, done.rules, strict=True), 1):
            if name in rules.deleted:
                mine.clear()
            if name not in rules.written:
                continue
            record = getattr(run, attribute) or {}
            if rules.model in OWN_EVALUATE and name == "Evaluate.OUT":
                # The line of the model, which has other headings, by its number; that of OPSUM
                if number in own:
                    mine.append(f"own {number}")
                record = (run.evaluate_opsum or {}) if rules.format == "A" else {}
            between = "" if name == "EnvSum.OUT" else "\n"  # Its headings end their line
            text = f"{record.get('HEADER') or ''}{between}{record.get('TEXT') or ''}"
            mine += [line for line in text.split("\n") if line.strip()]
        expected: list[str] = []
        for line in of_the_tables(done.texts.get(name, "")):
            if name == "Evaluate.OUT" and line.startswith("@RUN EXCODE      TRNO"):
                continue
            if name == "Evaluate.OUT" and line[0] != "@" and int(line[:4]) in own:
                number = int(line[:4])  # Its line comes before that of OPSUM
                line = line if f"own {number}" in expected else f"own {number}"
            expected.append(line)
        assert mine == expected, name


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_the_overview_and_the_messages_are_those_of_dssat(case):
    done = session(case)
    written = in_file(done, "OVERVIEW.OUT")
    overview = "".join(done.runs[number - 1].overview for number in written)
    assert lines(overview) == lines(done.texts.get("OVERVIEW.OUT", ""))
    for kind in ("WARNING", "INFO"):
        if f"{kind}.OUT" not in done.texts:
            continue  # Which files are left is compared above
        mine = [message_fields(m) for run in done.runs for m in run.messages if m.kind == kind]
        for *_, message in done.messages[kind]:  # The batch file is no input of cropsimpy
            message[:] = [line if line[:6] != "FILEB " else "FILEB  =" for line in message]
        expected = done.messages[kind]
        different = [pair for pair in zip(expected, mine) if pair[0] != pair[1]]
        assert mine == expected, (kind, len(expected), len(mine), different[:1])


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_the_operations_and_the_balances_are_those_of_dssat(case):
    done = session(case)
    if done.events:
        events = [done.runs[n - 1].management_events for n in in_file(done, "MgmtEvent.OUT")]
        blocks = done.events
        if done.mode != "A":  # The runs of a seasonal analysis are in one block
            blocks, events = (
                [list(chain.from_iterable(blocks))],
                [list(chain.from_iterable(events))],
            )
        assert len(blocks) == len(events)
        for expected, mine in zip(blocks, events):
            assert event_differences(expected, mine) == []
    for name, reports in done.balances.items():
        written = in_file(done, name)
        assert len(reports) == len(written), name
        for number, report in zip(written, reports):
            mine = getattr(done.runs[number - 1], BALANCES[name])
            season = mine["season"].splitlines()
            for line, (expected, text) in enumerate(zip(report.season, season, strict=True), 1):
                assert text.split() == expected.split(), (number, name, line)
            assert len(mine["daily"]) == len(report.rows), (number, name)
            for expected, row in zip(report.rows, mine["daily"]):
                for code, text in expected.items():
                    where = (number, name, expected.get("YEAR"), expected.get("DOY"), code, text)
                    assert same(text, row[code], code, 0), (*where, row[code])


@pytest.mark.parametrize("case", SESSIONS, scope="module")
def test_the_comma_separated_files_are_those_of_dssat(case):
    done = session(case)
    names = {name.lower(): name for name in CSV_FILES if name not in POTATO_CSV_FILES}
    names |= {name: name for name in POTATO_CSV_FILES}  # Not the plantgro.csv of other crops
    files = {
        names.get(name, names.get(name.lower())): name
        for name in done.texts
        if name in names or name.lower() in names
    }
    if done.rules[-1].format != "C":  # Those of potato do not wait for the end of the session
        assert not set(files) - set(POTATO_CSV_FILES)
    of_the_crop = CSV_CROP_LISTS.get(done.rules[-1].model, {})  # Of the model of the last run
    for name, file in files.items():
        kept = {
            number
            for number, rules in enumerate(done.rules, 1)
            if (
                of_the_crop[name] in rules.lists[name]
                if name in of_the_crop
                else name in rules.written
            )
        }
        runs = done.runs
        if name == "evaluate.csv":  # Its headings are those of the last run that writes there
            silent = {"evaluate": {}, "evaluate_opsum": {}}
            runs = [run if run.run in kept else replace(run, **silent) for run in runs]
        heading, *mine = write_csv(runs, name).splitlines()
        if name in POTATO_CSV_FILES:  # A heading for each season, and no line if never sown
            written = [run for run in runs if run.run in kept]
            assert all(name in run.csv_values for run in written)
            heading, *mine = write_csv(written, name).splitlines()
        else:
            mine = [line for line in mine if int(re.match(r"\s*(\d+)", line)[1]) in kept]
        assert [heading, *mine] == done.texts[file].splitlines(), name


# What stops DSSAT-CSM in the rotation of sorghum_and_wheat_with_phosphorus: the lines of the
# FileX that change, and the message
STOPS = {
    # The run of the rice asks for no phosphorus, but it keeps the switch of the first one, and
    # RICER048.SPE has no coefficients of phosphorus
    "a_rice_after_a_crop_with_phosphorus": (
        [(" 2 WH IB0488 NEWTON", " 2 RI IB0012 IR 58"),
         (" 2 OP              N     Y     N     Y ", " 2 OP              N     Y     N     N ")],
        r"\*PHOSP",
    ),
    # The input module writes the year of the initial conditions into the name of the weather
    # file, as **, and a rotation does not go on without its file
    "initial_conditions_before_the_start": (
        [(" 1    WH 69290 ", " 1    WH 69280 "), ("     1     1     S 69290", "     1     1     I 69290")],
        "error 30 in the weather data",
    ),
}  # fmt: skip


@pytest.mark.parametrize("stop", STOPS)
def test_a_rotation_stops_where_dssat_does(stop, tmp_path):
    source = CASES / "sorghum_and_wheat_with_phosphorus"
    changes, message = STOPS[stop]
    for path in source.iterdir():
        if path.suffix in (".WTH", ".SOL"):
            (tmp_path / path.name).write_bytes(path.read_bytes())
    text = (source / "UYPR6901.SQX").read_text(encoding="latin-1")
    for old, new in changes:
        assert old in text, old
        text = text.replace(old, new)
    (tmp_path / "UYPR6901.SQX").write_text(text, encoding="latin-1", newline="\n")
    with pytest.raises(ValueError, match=message):
        rotation(tmp_path, "UYPR6901.SQX")


def test_a_tomato_after_a_cotton_without_outputs_stops_where_dssat_does():
    """FRESHWT asks for the number of FreshWt.OUT with the VBOSE of the crop of CROPGRO before.

    With VBOSE N or 0 in that crop it has none, and HEADER writes in the unit 0: DSSAT-CSM stops
    at the initialization of the tomato, out of the bounds of ``NOHEADER`` (OPHEAD.for). It does
    not after a tomato without outputs that comes first, because it had asked for it by then.
    """
    cotton = CASES / "rainfed_cotton_after_an_irrigated_one", 1, "KDTI0401.COX", "KDTI0401"
    tomato = CASES / "fallows_after_a_tomato_a_wheat_and_a_sorghum", 4, "KELV2506.TMX", "KELV2506"

    def run(process, case, verbosity):
        arguments = inputs(*case, "CRGRO048")
        for controls in arguments["experiment"].simulation_controls:
            controls.outputs.vbose = verbosity
        return process.run(**arguments)

    process = Session("B", outputs=["FreshWt.OUT"])
    run(process, cotton, "N")
    with pytest.raises(IndexError, match="FreshWt.OUT"):
        run(process, tomato, "Y")
    process = Session("B", outputs=["FreshWt.OUT"])
    run(process, tomato, "N")
    (second,) = run(process, tomato, "Y")
    assert second.fresh_weight


def test_a_fallow_finds_the_measurements_of_the_crop_of_its_experiment():
    """The FileA of a fallow is that of the FileX (HELV5201.SGA), which has none of its treatment.

    OPHARV notes in INFO.OUT that it does not use it, as DSSAT-CSM does in the session of these
    runs. A fallow without a FileA beside its experiment has no such message.
    """
    folder = CASES / "fallows_after_a_tomato_a_wheat_and_a_sorghum"
    process = Session("B", outputs=["INFO.OUT", "WARNING.OUT"])
    process.run(**inputs(folder, 4, "KELV2506.TMX", "KELV2506", "CRGRO048"))
    arguments = inputs(folder, 5, "HELV5201.SGX", "HELV5201", "SGCER048")
    for name in ("model", "observed", "observed_daily"):  # Those that the package finds by itself
        arguments.pop(name, None)
    (fallow,) = process.run(**arguments)
    notes = [message for message in fallow.messages if message.errkey.strip() == "READA"]
    assert len(notes) == 1
    assert "Error in FILEA-Measured data not used" in notes[0].lines[0]


def test_a_seasonal_fallow_without_evaluation_keeps_the_headings_of_the_sorghum():
    """OPHARV of CROPGRO, which a fallow calls too, sends OPSUM its evaluation in some runs only.

    It does with OVVEW = Y or E, or outside the modes N, Q, F and Y. The wheat with SUMRY = N
    writes the line of the crop model that OPSUM knows, the one of the fallow, with as many
    missing values as headings were sent last: the 23 of the sorghum, and not the 27 of CROPGRO.
    """
    folder = CASES / "fallows_after_a_tomato_a_wheat_and_a_sorghum"
    process = Session("N", outputs=["Evaluate.OUT", "Summary.OUT"])
    for filex, treatment, model in (
        ("KELV2506.TMX", 4, "CRGRO048"),
        ("HELV5201.SGX", 3, "SGCER048"),
        ("HELV5201.SGX", 5, "SGCER048"),
        ("HBLV2408.WHX", 4, "CSCRP048"),
    ):
        arguments = inputs(folder, treatment, filex, filex[:8], model)
        arguments.pop("model", None)  # That of SMODEL, or of the crop: CROPGRO in the fallow
        if model == "CSCRP048":
            for controls in arguments["experiment"].simulation_controls:
                controls.outputs.ovvew = "Y"
        (result,) = process.run(**arguments)
    assert result.evaluate_opsum["TEXT"] == "   4 HBLV2408WH     4  1 WH" + "     -99" * 46


def test_the_farm_model_runs_each_component_of_a_rotation_once(tmp_path):
    """In the farm model DSSAT-CSM reads a line of the batch file for each run, and ends with them.

    IPEXP looks for the rotation number of the line in the sequence mode only: both runs are the
    soybean of the first component. The values are those of ``dscsm048 F BATCH.v48``, which stops
    with the dates of the rotation: the second run starts again in 1966, and the weather file at
    hand is that of 1967, in which the first one ended.
    """
    source = CASES / "rotation_with_phosphorus_every_ten_days"
    with pytest.raises(ValueError, match="Weather record not found for YR DOY: 1966 291") as stop:
        rotation(source, "UYPH6625.SQX", "F")
    assert len(stop.value.results) == 1
    text = (source / "UYPH6625.SQX").read_text(encoding="latin-1")
    for old, new in (("66290", "67001"), ("66342", "67010"), ("67297", "67300")):
        text = text.replace(old, new)
    for path in source.iterdir():
        if path.suffix in (".WTH", ".SOL"):
            (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "UYPH6625.SQX").write_text(text, encoding="latin-1", newline="\n")
    runs = rotation(tmp_path, "UYPH6625.SQX", "F")
    assert [(run.run, run.trtnum, run.rotnum) for run in runs] == [(1, 1, 1), (2, 1, 2)]
    values = [[round(run.summary[code]) for code in ("SDAT", "CWAM", "HWAM")] for run in runs]
    assert values == [[1967001, 2388, 1540], [1967002, 2390, 1540]]
