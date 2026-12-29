"""Options of CROPGRO that no example experiment of DSSAT-CSM exercises alone.

Each case is a controlled variant of an example, run with the unmodified DSSAT-CSM 4.8.6.4
(`tests/data/README.md` says how): every numeric report must agree at the printed precision.
"""

import re
import shutil
import zipfile
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS
from reference.phosphorus import BALANCES, check_balance, check_session
from reference.validate_soybean import (
    DAILY,
    Inputs,
    compare_daily,
    difference,
    open_reports,
    read_reference,
    validate,
)

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.phases import Phase
from cropsimpy.core.session import Session
from cropsimpy.core.simulation import Land
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather

CASES = DATA / "crgro_options"
# Case: crop, inputs, treatments and numeric fields compared
OPTIONS = {
    # PHOTO = R: IPSIM accepts any letter, and CROPGRO assimilates only with C or L.
    "photo_r": ("SB", "soybean", 2, 88_376),
    # DETACH = Y in the species file of peanut: pod detachment (PODDET).
    "detach": ("PN", "crgro", 9, 490_509),
    # The phosphorus experiments of peanut without their pests (DISES = N).
    "phosphorus": ("PN", "crgro", 16, 1_215_152),
    # DISES = O: the ozone of the weather file lowers the photosynthesis of an ecotype that
    # is sensitive to it and sheds its leaves, with the leaf photosynthesis (ETPHOT) and
    # with the canopy photosynthesis (PHOTO).
    "ozone": ("SB", "soybean", 2, 98_888),
    "ozone_canopy": ("SB", "soybean", 2, 94_360),
    # The insect damage of UFGA7802.SBX with phosphorus (a synthetic soil analysis).
    "pests_phosphorus": ("SB", "soybean", 4, 72_304),
    # EVAPO = Z: the hourly energy balance of ETPHOT (the temperatures of the canopy, at which
    # the crop grows, and of the soil, the transpiration and the soil evaporation), with the
    # water balance and without it (WATER = N), and with the daily files written every seven
    # days (FROPT = 7), with the line that the end of the season adds for a day not printed.
    "energy_balance": ("BN", "crgro", 12, 540_510),
    "energy_balance_dry": ("BN", "crgro", 12, 2_100_624),
    "energy_balance_frequency": ("BN", "crgro", 12, 83_400),
}
# Where DSSAT-CSM stops with the hourly energy balance. Case: experiment, crop, inputs, the
# treatments that end before the one that stops, the day and the phase of the stop, the error
# of cropsimpy and the whole of its message (a regular expression), the last day of the daily
# files that DSSAT left of that run and the numeric fields compared. The two cases that end
# with a floating point exception were run with unbuffered output
# (GFORTRAN_UNBUFFERED_ALL=1), without which DSSAT loses the lines that its buffers held.
ENERGY_STOPS = {
    # UFGA7801.SBX: the evaporation dries the top layer below zero on the 26th day
    # (WATBAL: "Soil water less than zero. Model will stop.", error 99).
    "energy_balance_stop": (
        "UFGA7801", "SB", "soybean", 0, 1978191, Phase.INTEGR, ArithmeticError,
        "soil water less than zero in layer 1", ("1978", "190"), 9_821,
    ),
    # UFGA8601.BNX: the first treatment (irrigated every day) ends and the second one (every
    # fourth day) stops so.
    "energy_balance_stop_later": (
        "UFGA8601", "BN", "crgro", 1, 1986168, Phase.INTEGR, ArithmeticError,
        "soil water less than zero in layer 1", ("1986", "167"), 67_100,
    ),
    # OHWO8801.SBX: a floating point exception in the energy balance of the third day.
    "energy_balance_fpe": (
        "OHWO8801", "SB", "soybean", 0, 1988124, Phase.RATE, FloatingPointError,
        "overflow or invalid operation in the hourly energy balance", ("1988", "123"), 936,
    ),
    # UAFD0801.SUX, its second treatment alone, with CENTURY: the energy balance leaves a soil
    # layer between -49.7 and -46 degrees, and the exponential of the temperature factor of the
    # decomposition (DECRAT_C) overflows the next day, before the energy balance of that day.
    "energy_balance_century": (
        "UAFD0801", "SU", "crgro", 0, 2008125, Phase.RATE, FloatingPointError,
        "DECRAT_C: the temperature factor of the decomposition overflows .*",
        ("2008", "124"), 37_874,
    ),
    # UFMA8301.PNX: the weather of July 3, 1983 has more photosynthetically active radiation
    # (48.8 mol/m2) than its solar radiation (3.9 MJ/m2) holds. RADABS writes a warning and
    # stops (a STOP statement: the files closed, the exit status 0 and no ERROR.OUT).
    "energy_balance_radiation": (
        "UFMA8301", "PN", "crgro", 0, 1983184, Phase.RATE, ArithmeticError,
        r"Error in RADHR or PARHR for hour  6\. DSSAT-CSM stops: .*", ("1983", "183"), 25_032,
    ),
}  # fmt: skip


PHOSPHORUS_REPORTS = {
    "PlantP.OUT", "SoilPi.OUT", "PlantPBal.OUT", "SoilPBalSum.OUT", "SoilPiBal.OUT",
    "SoilPoBal.OUT",
}  # fmt: skip


class OzoneInputs(Inputs):
    """The inputs of the ozone runs: the weather file with an ozone column."""

    def weather(self, station, year, last=None):
        return Weather.from_wth(CASES / "ozone" / "UFOZ7801.WTH")


@pytest.mark.parametrize("name", sorted(OPTIONS))
def test_option_agrees_with_dssat(name, tmp_path):
    crop, drivers, treatments, fields = OPTIONS[name]
    folder = CASES / name
    genotypes = INPUTS
    if name == "detach":
        # The species file with the switch on, beside the cultivars and ecotypes as distributed
        genotypes = tmp_path / "genotype"
        genotypes.mkdir()
        for suffix in ("CUL", "ECO"):
            shutil.copyfile(INPUTS / f"PNGRO048.{suffix}", genotypes / f"PNGRO048.{suffix}")
        shutil.copyfile(folder / "PNGRO048.SPE", genotypes / "PNGRO048.SPE")
    if name.startswith("ozone"):
        # The ecotype file with an ecotype sensitive to ozone, beside the other two files
        genotypes = tmp_path / "genotype"
        genotypes.mkdir()
        for suffix in ("CUL", "SPE"):
            shutil.copyfile(INPUTS / f"SBGRO048.{suffix}", genotypes / f"SBGRO048.{suffix}")
        shutil.copyfile(CASES / "ozone" / "SBGRO048.ECO", genotypes / "SBGRO048.ECO")
    kind = OzoneInputs if name.startswith("ozone") else Inputs
    inputs = kind(INPUTS / drivers, genotypes, crop)
    args = SimpleNamespace(reference=folder, only=None, quiet=True, crop=crop)
    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(
            args, open_reports(stack, tmp_path), reports=zipfile.Path(archive), inputs=inputs
        )
    assert len(runs) == treatments
    for run in runs:
        assert run["status"] == "completed", (run["experiment"], run["treatment"], run["error"])
    for report, counts in totals.items():
        for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
            assert not counts[kind], (name, report, kind, counts[kind])
    assert sum(counts["compared"] for counts in totals.values()) == fields


def test_pod_detachment_removes_pods():
    """The reference of the detachment case does lose pods (PWDD of PlantGro.OUT)."""
    with zipfile.ZipFile(CASES / "detach" / "reports.zip") as archive:
        text = archive.read("UFGA7901/PlantGro.OUT").decode("latin-1")
    header = next(line for line in text.splitlines() if line.startswith("@YEAR"))
    column = header.split().index("PWDD")
    rows = [line.split() for line in text.splitlines() if line[:3] == " 19"]
    assert max(int(row[column]) for row in rows) == 378


@pytest.mark.parametrize("name", ["ozone", "ozone_canopy"])
def test_ozone_lowers_the_yield(name):
    """The references of the ozone cases do lose yield (HWAM of Summary.OUT)."""
    clean = read_summary_text(DATA / "soybean" / "UFGA7801" / "Summary.OUT")
    ozone = read_summary_text(CASES / name / "UFGA7801" / "Summary.OUT")
    assert len(clean) == len(ozone) == 2
    for without, damaged in zip(clean, ozone):
        assert int(damaged["HWAM"]) < 0.8 * int(without["HWAM"])


def test_pod_detachment_stops_on_the_first_day_of_the_next_year(tmp_path, monkeypatch):
    """PODDET leaves its arrays after the year of the stage R2, and DSSAT-CSM stops.

    GHWA0305.PNX without pests, sown on October 1, with the pod detachment on: the first peg
    (R2) is on November 3, and on January 1 DSSAT stops with "Index '301' of dimension 1 of array
    'wtshe' above upper bound of 300" (PODDET.for, line 170). It leaves the daily files of
    the first treatment up to December 31, which must agree, and no summary.
    """
    folder = CASES / "detach_year_end"
    genotypes = tmp_path / "genotype"
    genotypes.mkdir()
    for suffix in ("CUL", "ECO"):
        shutil.copyfile(INPUTS / f"PNGRO048.{suffix}", genotypes / f"PNGRO048.{suffix}")
    shutil.copyfile(CASES / "detach" / "PNGRO048.SPE", genotypes / "PNGRO048.SPE")
    filex = folder / "GHWA0305" / "GHWA0305.PNX"
    inputs = Inputs(INPUTS / "crgro", genotypes, "PN")
    inputs.start_experiment(filex)
    reached = {}
    run = Land.run

    def recording(land, phase, result):
        reached.update(result=result, yrdoy=land.yrdoy, phase=phase)
        return run(land, phase, result)

    monkeypatch.setattr(Land, "run", recording)
    with pytest.raises(IndexError, match="on 2004001, with the stage R2 on 2003307"):
        inputs.run(Experiment.from_filex(filex), 1)
    assert (reached["yrdoy"], reached["phase"]) == (2004001, Phase.INTEGR)

    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        tables = read_reference(folder / "GHWA0305", zipfile.Path(archive) / "GHWA0305")[1]
        writers = open_reports(stack, tmp_path)
        assert "Summary" not in tables and len(tables) == 17
        compared = 0
        for table, expected in tables.items():
            assert (expected[-1]["YEAR"], expected[-1]["DOY"]) == ("2003", "365"), table
            simulated = getattr(reached["result"], DAILY[table])
            totals = compare_daily(writers, ("GHWA0305", 1, 1, table), expected, simulated)
            for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
                assert not totals[kind], (table, kind, totals[kind])
            compared += totals["compared"]
    assert compared == 95_529


@pytest.mark.parametrize("name", sorted(ENERGY_STOPS))
def test_energy_balance_stops_where_dssat_does(name, tmp_path, monkeypatch):
    """The runs with ``EVAPO = Z`` that DSSAT-CSM does not end stop on the same day.

    The daily files that DSSAT left of the run have every day before the stop, which must
    agree, and no other: DSSAT closes its files where the soil water falls below zero or the
    radiation of an hour is not possible, and writes each line at once, with unbuffered
    output, where it ends with a floating point exception (``tests/data/README.md``).
    """
    experiment, crop, drivers, ended, day, phase, error, message, last, fields = ENERGY_STOPS[name]
    folder = CASES / name
    filex = folder / experiment / f"{experiment}.{crop}X"
    first = Experiment.from_filex(filex).treatments[0].n
    inputs = Inputs(INPUTS / drivers, INPUTS, crop)
    inputs.start_experiment(filex)
    reached = {}
    run = Land.run

    def recording(land, phase, result):
        reached.update(result=result, yrdoy=land.yrdoy, phase=phase)
        return run(land, phase, result)

    monkeypatch.setattr(Land, "run", recording)
    loaded = Experiment.from_filex(filex)
    results = [inputs.run(loaded, number) for number in range(first, first + ended)]
    with pytest.raises(error) as raised:
        inputs.run(loaded, first + ended)
    assert type(raised.value) is error
    assert re.fullmatch(message, str(raised.value), re.DOTALL), raised.value
    assert (reached["yrdoy"], reached["phase"]) == (day, phase)
    results.append(reached["result"])
    if error is ArithmeticError:
        # A stop of DSSAT's own: the routine says why in WARNING.OUT before it stops
        warnings = [m for m in reached["result"].messages if m.kind == "WARNING"]
        assert warnings[-1].errkey == ("RADABS" if "RADHR" in message else "WATBAL")
        assert warnings[-1].yrdoy == day

    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        reference = read_reference(folder / experiment, zipfile.Path(archive) / experiment)
        writers = open_reports(stack, tmp_path)
        assert sorted(reference) == list(range(1, ended + 2))
        compared = 0
        for number, tables in reference.items():
            assert ("Summary" in tables) == (number <= ended)
            if number > ended:
                # Every daily report of the run that stopped (two more with CENTURY)
                assert len(set(tables) & set(DAILY)) == (16 if "century" in name else 14)
            for table, expected in tables.items():
                if table not in DAILY:
                    continue
                if number > ended:
                    assert (expected[-1]["YEAR"], expected[-1]["DOY"]) == last, table
                simulated = getattr(results[number - 1], DAILY[table])
                key = (experiment, first + number - 1, number, table)
                totals = compare_daily(writers, key, expected, simulated)
                for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
                    assert not totals[kind], (table, kind, totals[kind])
                compared += totals["compared"]
    assert compared == fields


@pytest.mark.parametrize("photo", ["C", None])
def test_energy_balance_needs_the_leaf_photosynthesis(photo):
    """IPSIM: "Impossible combination--for MEEVP='Z', MEPHO must be 'L'" (DSSAT-CSM stops).

    The message is the third of IPSIM in ``MODEL.ERR``; a blank ``PHOTO`` is not ``L`` either.
    """
    filex = CASES / "energy_balance" / "CCPA8629" / "CCPA8629.BNX"
    inputs = Inputs(INPUTS / "crgro", INPUTS, "BN")
    inputs.start_experiment(filex)
    experiment = Experiment.from_filex(filex)
    for controls in experiment.simulation_controls:
        controls.methods.photo = photo
    with pytest.raises(ValueError, match="EVAPO = Z .* needs the leaf-level photosynthesis"):
        inputs.run(experiment, 1)


def test_the_references_of_the_energy_balance_differ_from_the_usual_ones():
    """The references of the energy balance do differ from those of Priestley-Taylor's method.

    The mean temperature of growth of Weather.OUT (TGAD) is that of the canopy, not that of
    the air (TAVD), on most days, and the yield of every treatment changes.
    """
    with zipfile.ZipFile(CASES / "energy_balance" / "reports.zip") as archive:
        text = archive.read("CCPA8629/Weather.OUT").decode("latin-1")
    header = next(line for line in text.splitlines() if line.startswith("@YEAR")).split()
    rows = [line.split() for line in text.splitlines() if line[:3] == " 19"]
    air, canopy = header.index("TAVD"), header.index("TGAD")
    assert sum(row[air] != row[canopy] for row in rows) > 0.9 * len(rows)
    usual = read_summary_text(DATA / "crgro" / "BN" / "CCPA8629" / "Summary.OUT")
    zonal = read_summary_text(CASES / "energy_balance" / "CCPA8629" / "Summary.OUT")
    assert len(usual) == len(zonal) == 12
    assert all(a["HWAM"] != b["HWAM"] for a, b in zip(usual, zonal))


def test_phosphorus_reports_of_soybean_with_pests(tmp_path):
    """The P of a soybean crop that insects eat: every P report of the four treatments.

    UFGA7802.SBX (leaf and seed damage of corn earworm in treatments 3 and 4) with the
    phosphorus model on. The reports that every case compares are those of
    `test_option_agrees_with_dssat`; these are the daily plant and soil P, the three P
    balances and the summary of the soil P balance, which DSSAT writes for the first and
    the third run only.
    """
    folder = CASES / "pests_phosphorus"
    with zipfile.ZipFile(folder / "phosphorus.zip") as archive:
        archive.extractall(tmp_path)
    ref = tmp_path / "UFGA7802"
    filex = folder / "UFGA7802" / "UFGA7802.SBX"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(INPUTS / "soybean", INPUTS, "SB")
    inputs.start_experiment(filex)
    inputs.session = Session("A", outputs=default_outputs() | PHOSPHORUS_REPORTS)
    results = [inputs.run(experiment, treatment.n) for treatment in experiment.treatments]
    assert len(results) == 4
    compared = 0
    for name, attribute in (("PlantP.OUT", "plant_p"), ("SoilPi.OUT", "soil_p")):
        tables = read_out_text(ref / name)
        for n, (table, result) in enumerate(zip(tables, results, strict=True), 1):
            run, _, _, rows = table
            assert n == run and rows
            for expected, actual in zip(rows, getattr(result, attribute), strict=True):
                for key, text in expected.items():
                    if key not in actual:
                        # OpSoilPi leaves the labile P of the layers out of its last line
                        assert text in ("", None) and key.startswith("PLAB"), (name, n, key)
                        continue
                    compared += 1
                    assert difference(text, actual[key], key)[0] == "match", (name, n, key, text)
    assert compared == 11_030
    assert max(row["PST1A"] for result in results for row in result.plant_p) > 0.1
    for name in BALANCES:
        check_balance(ref, results, name)
    assert [len(result.p_balance_summary) for result in results] == [1, 0, 1, 0]
    check_session(ref, results, count=2)


def _soybean(outputs, **changes):
    """Run treatment 1 of UFGA7801.SBX, with options of its simulation controls changed."""
    filex = DATA / "soybean" / "UFGA7801" / "UFGA7801.SBX"
    experiment = Experiment.from_filex(filex)
    for section, values in changes.items():
        for controls in experiment.simulation_controls:
            for code, value in values.items():
                setattr(getattr(controls, section), code, value)
    inputs = Inputs(INPUTS / "soybean", INPUTS, "SB")
    inputs.start_experiment(filex)
    inputs.session = Session("A", outputs=outputs)
    return inputs.run(experiment, 1)


@pytest.mark.parametrize("photo", ["L", "C", "R"])
def test_only_leaf_photosynthesis_writes_and_lists_etphot(photo):
    """CAOUT = Y requests carbon outputs, but only PHOTO = L calls OPETPHOT."""
    result = _soybean({"ETPhot.OUT", "OUTPUT.LST"}, methods={"photo": photo})
    assert "PlantC.OUT" in result.output_list
    assert bool(result.etphot) == ("ETPhot.OUT" in result.output_list) == (photo == "L")
