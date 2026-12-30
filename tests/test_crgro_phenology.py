"""CROPGRO soybean phenology against DSSAT-CSM 4.8.6.4, from planting through harvest.

The trace supplies the inputs from the other DSSAT modules. Each day starts with a
RATE record, followed by seedbed layers until emergence and the outputs of INTEGR.
See tests/data/README.md for the source and format of the reference runs.
"""

import gzip
from collections.abc import Iterator

import pytest
from conftest import DATA, INPUTS, read_summary

from cropsimpy.core.dates import incyd, timdif
from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.phenol import Phenology, SeedbedLayer
from cropsimpy.management import Experiment

SOYBEAN = DATA / "soybean"

# Treatments and total days in PHENOL for each of the distributed experiments.
# Keep the inventory independent of the files so missing runs cannot pass unnoticed.
CASES = {
    "CLMO8501": (2, 254),
    "GAGR0201": (6, 270),
    "IUAM8801": (2, 262),
    "IUAM9001": (2, 282),
    "IUAM9701": (3, 450),
    "IUAM9702": (3, 459),
    "IUCA7901": (4, 528),
    "LQBR1905": (26, 3146),
    "LQPI1602": (8, 872),
    "LUGO9102": (6, 767),
    "LUGO9301": (2, 260),
    "LUGO9302": (2, 258),
    "LUGO9501": (12, 1471),
    "LUGO9502": (2, 226),
    "LUGO9801": (4, 479),
    "LUGO9802": (4, 446),
    "NCCL8801": (18, 2492),
    "NCRM8701": (24, 3117),
    "OHWO8801": (1, 155),
    "OHWO9001": (1, 158),
    "PARA1801": (23, 2378),
    "UCEA7701": (3, 378),
    "UCEA7801": (3, 374),
    "UFGA7601": (1, 156),
    "UFGA7801": (2, 245),
    "UFGA7802": (4, 490),
    "UFGA7901": (2, 256),
    "UFGA7902": (4, 425),
    "UFGA8101": (3, 391),
    "UFGA8401": (2, 261),
    "UFGA8501": (2, 261),
    "UFGA8701": (2, 292),
    "UFGW8801": (1, 133),
    "UFGW8901": (2, 297),
    "UFQU7901": (1, 128),
    "UFQU7902": (2, 256),
}

INTEGERS = [
    "rstage",
    "nveg0",
    "nr1",
    "nr2",
    "nr5",
    "nr7",
    "ndleaf",
    "ndset",
    "yremrg",
    "yrnr1",
    "yrnr2",
    "yrnr3",
    "yrnr5",
    "yrnr7",
    "mdate",
]
DATES = [f"stgdoy({j})" for j in range(1, 14)]
REALS = [
    "drpp",
    "dtx",
    "dxr57",
    "fracdn",
    "rvstge",
    "seedfrac",
    "tdumx",
    "tdumx2",
    "vegfrac",
    "vstage",
]


def test_all_soybean_experiments_are_present():
    assert {path.name for path in SOYBEAN.iterdir() if path.is_dir()} == set(CASES)
    assert len(CASES) == 36
    assert sum(runs for runs, _ in CASES.values()) == 189
    assert sum(days for _, days in CASES.values()) == 23073
    assert len(INTEGERS + DATES + REALS) == 38


def real(text: str) -> float:
    """Recover the original REAL from gfortran's list-directed output."""
    return single(float(text))


def check_day(model: Phenology, trace: Iterator[str], run: int, yrdoy: int, das: int) -> None:
    stage = model.stages
    rate = next(trace).split()
    assert rate[0] == "R"
    assert list(map(int, rate[1:6])) == [run, stage.yrsim, stage.yrplt, yrdoy, das]
    assert rate[6:8] == [stage.isimi, model.iswwat]
    dayl, tmin, swfac, nstres, pstres2, turfac, xpod, *tgro = map(real, rate[8:])
    layers = []
    row = next(trace).split()
    while row[0] == "S":
        layers.append(SeedbedLayer(*map(real, row[1:])))
        row = next(trace).split()
    assert row[:3] == ["O", str(run), str(yrdoy)]

    model.rate(
        das,
        yrdoy,
        dayl=dayl,
        tmin=tmin,
        tgro=tgro,
        layers=layers,
        swfac=swfac,
        nstres=nstres,
        pstres2=pstres2,
    )
    model.integrate(das, yrdoy, turfac=turfac, xpod=xpod)

    split = 3 + len(INTEGERS) + len(DATES)
    expected = [*map(int, row[3:split]), *map(real, row[split:])]
    actual = [getattr(stage, key) for key in INTEGERS] + stage.stgdoy[1:14]
    actual.extend(getattr(model if hasattr(model, key) else stage, key) for key in REALS)
    for key, value, reference in zip(INTEGERS + DATES + REALS, actual, expected, strict=True):
        assert value == reference, f"treatment {run}, {yrdoy}, {key}"


@pytest.mark.parametrize("name", CASES)
def test_daily_phenology_and_summary_dates_match_dssat(name):
    folder = SOYBEAN / name
    experiment = Experiment.from_filex(folder / f"{name}.SBX")
    runs, days = CASES[name]
    assert len(experiment.treatments) == runs
    checked = 0
    with gzip.open(folder / "PHENOL.txt.gz", "rt", encoding="ascii") as trace:
        for run in range(1, runs + 1):
            summary = read_summary(folder / "Summary.OUT", run - 1)
            assert int(summary["TRNO"]) == run
            model = Phenology.from_experiment(experiment, run, genotype_dir=INPUTS)
            stage = model.stages
            assert stage.yrsim == int(summary["SDAT"])
            assert stage.yrplt == int(summary["PDAT"])
            harvest = int(summary["HDAT"])
            first_das = timdif(stage.yrsim, stage.yrplt) + 1
            for dap in range(timdif(stage.yrplt, harvest) + 1):
                check_day(model, trace, run, incyd(stage.yrplt, dap), first_das + dap)
                checked += 1
            assert stage.yremrg == int(summary["EDAT"]), run
            assert stage.yrnr1 == int(summary["ADAT"]), run
            assert stage.yrnr7 == int(summary["MDAT"]), run
        assert next(trace, None) is None
    assert checked == days


def test_the_time_from_first_seed_is_zero_while_the_day_is_not_after_it():
    """PHENOL.for:335-340: ``DXR57`` is zero when ``DAS`` is not after ``NR5``.

    After day 10000 of a season, which is the value of a stage that was not reached (``NVALP0``),
    RSTAGES sets ``NR5`` to the day again every day, and ``DXR57`` goes back to zero. A cotton
    of DSSAT with ``EVAPO = Z`` and ``WATER = N`` (AZMC8901.COX) gets there in 2016.
    """
    experiment = Experiment.from_filex(SOYBEAN / "UFGA7801" / "UFGA7801.SBX")
    model = Phenology.from_experiment(experiment, 1, genotype_dir=INPUTS)
    stage = model.stages
    stage.rstages = stage.vstages = lambda *args, **kwargs: None
    stage.phzacc[10] = single(0.5 * model.p.phthrs[10])
    stage.nr5 = 10012
    model.integrate(10013, 2016251)
    assert model.dxr57 == 0.5
    stage.nr5 = 10014
    model.integrate(10014, 2016252)
    assert model.dxr57 == 0.0
