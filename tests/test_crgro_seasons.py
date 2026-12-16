"""Run all 189 unmodified CROPGRO soybean treatments without PHENOL traces."""

import gzip
from collections import defaultdict
from functools import cache

import pytest
from conftest import DATA, INPUTS, read_summary

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

REFERENCES = DATA / "soybean"
DRIVERS = INPUTS / "soybean"
PROFILES = {
    line[1:11].strip(): path
    for path in (DRIVERS / "Soil").glob("*.SOL")
    for line in path.read_text(encoding="latin-1").splitlines()
    if line.startswith("*") and not line.upper().startswith("*SOILS")
}


@cache
def weather(station, year):
    folder = DRIVERS / "Weather"
    single = folder / f"{station}.WTH"
    if single.exists():
        return Weather.from_wth(single)
    paths = [folder / f"{station}{y % 100:02d}01.WTH" for y in (year, year + 1)]
    return Weather.from_wth(*(p for p in paths if p.exists()))


@cache
def genotype(code):
    cul = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", code)
    eco = Ecotype.from_eco(INPUTS / "SBGRO048.ECO", cul.eco)
    return cul, eco, Species.from_spe(INPUTS / "SBGRO048.SPE")


@cache
def soil(code):
    return Soil.from_sol(PROFILES[code], code)


def inventory():
    for filex in sorted(REFERENCES.glob("*/*.SBX")):
        experiment = Experiment.from_filex(filex)
        for run, trt in enumerate(experiment.treatments):
            controls = experiment.simulation_control(trt.sm)
            yield filex, experiment, trt, controls, run


def growth():
    """DSSAT prints at the requested frequency as well as at season end."""
    records = defaultdict(list)
    with gzip.open(REFERENCES / "growth.txt.gz", "rt", encoding="ascii") as stream:
        next(stream)
        for line in stream:
            name, trno, *record = line.split()
            records[name, int(trno)].append(tuple(map(int, record)))
    return records


SEASONS = list(inventory())
GROWTH = growth()


def test_soybean_input_coverage():
    assert set(GROWTH) == {(x.stem, trt.n) for x, _, trt, _, _ in SEASONS}
    assert sum(map(len, GROWTH.values())) == 18129
    assert len(PROFILES) == 21
    assert len(SEASONS) == 189
    assert len({s[0] for s in SEASONS}) == 36
    assert sum(s[3].methods.mesom == "P" for s in SEASONS) == 34
    assert sum(s[3].options.dises == "Y" for s in SEASONS) == 6


@pytest.mark.parametrize(
    "case", SEASONS, ids=[f"{path.stem}-{t.n}" for path, _, t, _, _ in SEASONS]
)
def test_soybean_season(case):
    filex, experiment, trt, controls, run = case
    field = experiment.field(trt.fl)
    c, e, s = genotype(experiment.cultivar(trt.cu).ingeno)
    inputs = {
        "experiment": experiment,
        "treatment": trt.n,
        "soil": soil(field.id_soil),
        "weather": weather(field.wsta, controls.general.sdate.year),
        "cultivar": c,
        "ecotype": e,
        "species": s,
    }
    result = simulate(**inputs)
    ref = read_summary(filex.parent / "Summary.OUT", run)
    assert int(ref["TRNO"]) == trt.n
    for key in ("PDAT", "EDAT", "ADAT", "MDAT", "HDAT", "CRST"):
        assert result.summary[key] == int(ref[key]), key
    for key in (
        "CWAM",
        "HWAM",
        "HWAH",
        "PWAM",
        "BWAH",
        "HWUM",
        "H#AM",
        "H#UM",
        "LAIX",
        "HIAM",
        "CNAM",
        "GNAM",
        "NFXM",
        "NUCM",
    ):
        value = result.summary[key]
        text = ref[key]
        # Compare in DSSAT's units, down to its printed precision. A reported
        # zero or missing value requires an exact match at that precision.
        shown = round(value, len(text.partition(".")[2]))
        reference = float(text)
        if reference in (-99.0, 0.0):
            assert shown == reference, key
        else:
            assert abs(shown - reference) / abs(reference) <= 0.05, (key, shown, reference)
    assert result.daily and result.plant_c and result.plant_n
    assert result.daily[-1]["CWAD"] == int(result.summary["CWAM"] + 0.5)
    assert result.daily[-1]["GWAD"] == int(result.summary["HWAM"] + 0.5)
    for record, (year, doy, das, cwad, gwad) in zip(
        result.daily, GROWTH[filex.stem, trt.n], strict=True
    ):
        assert (record["YEAR"], record["DOY"], record["DAS"]) == (year, doy, das)
        for key, expected in (("CWAD", cwad), ("GWAD", gwad)):
            assert abs(record[key] - expected) <= 0.05 * abs(expected), (
                key,
                year,
                doy,
                record[key],
                expected,
            )
    assert bool(result.pest) == (controls.options.dises == "Y")


def test_soybean_report_intervals_preserve_daily_growth_and_stress():
    """OPGROW and OPETPHOT print the end points of this season, OPPEST skips both."""
    experiment = Experiment.from_filex(REFERENCES / "UFGA7802" / "UFGA7802.SBX")
    treatment = experiment.treatment(1)
    field = experiment.field(treatment.fl)
    control = experiment.simulation_control(treatment.sm)
    cultivar, ecotype, species = genotype(experiment.cultivar(treatment.cu).ingeno)

    def run():
        return simulate(
            experiment,
            treatment.n,
            soil=soil(field.id_soil),
            weather=weather(field.wsta, control.general.sdate.year),
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
        )

    assert control.outputs.fropt == 3
    interval = run()
    control.outputs.fropt = 1
    daily = run()
    assert len(daily.daily) == 127
    assert len(interval.daily) == 44
    assert len(interval.pest) == 42
    for name in ("plant_n", "plant_c", "etphot", "pest"):
        assert getattr(interval, name) == [
            row
            for row in getattr(daily, name)
            if row["DAS"] % 3 == 0 or (name != "pest" and row["DAS"] in (1, 127))
        ]
    previous = 0
    for row in interval.daily:
        days = daily.daily[previous : row["DAS"]]
        for key in ("WSPD", "WSGD", "NSTD", "EWSD"):
            assert row[key] == pytest.approx(sum(day[key] for day in days) / len(days))
        previous = row["DAS"]
    for key in ("CWAM", "HWAM", "MDAT", "NFXM"):
        assert interval.summary[key] == daily.summary[key]
