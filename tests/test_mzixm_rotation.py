"""IXIM in N and Q mode, including the CENTURY pools after harvest.

Reference files are the original DSSAT-CSM 4.8.6.4 reports selected below. Run
the FileX files in ufga8201_seasons_n3_fropt3 and ufga8201_century_sequence
with model MZIXM and the corrected MZIXM048.ECO used by test_mzixm, using the
BATCH.v48 in each archive directory. The Q session has four runs because
the first maize is repeated after the fallow and the second maize.
"""

from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import DAILY, SEASONAL, difference, read_reference
from test_century import BY_FOLDER, genotype
from test_century import inputs as sequence_inputs
from test_mzixm import CORRECTED, inputs

from cropsimpy.core.session import Session, simulate_sequence
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather


def _genotype(entry):
    if entry.cr != "MZ":
        return genotype(entry)
    cultivar = Cultivar.from_cul(INPUTS / "MZIXM048.CUL", entry.ingeno)
    return (
        cultivar,
        Ecotype.from_eco(CORRECTED, cultivar.eco),
        Species.from_spe(INPUTS / "MZIXM048.SPE"),
    )


def _runs(mode, outputs):
    if mode == "N":
        args = inputs("UFGA8201", 1)
        args.pop("observed", None)
        args["experiment"] = Experiment.from_filex(
            DATA / "ufga8201_seasons_n3_fropt3" / "UFGA8201.MZX"
        )
        args["weather"] = Weather.from_wth(
            INPUTS / "UFGA8201.WTH",
            *(DATA / "ufga8201_seasons_n6" / f"UFGA{year}01.WTH" for year in (83, 84, 85)),
        )
        return Session("N", outputs=outputs).run(**args)
    args = sequence_inputs(BY_FOLDER["ufga8201_century_sequence"])
    return simulate_sequence(
        args["experiment"],
        1,
        weather=args["weather"],
        soil=next(iter(args["soils"].values())),
        genotypes=_genotype,
        outputs=outputs,
        model="MZIXM",
    )


@pytest.mark.parametrize("mode, count", [("N", 3), ("Q", 4)])
def test_seasonal_and_sequence_balances(mode, count):
    reports = {"Summary", "SoilNBalSum", "SoilCBalSum", "SWBalSum", "SoilNi"}
    if mode == "Q":
        reports |= {"SOMLITC", "SOMLITN"}
    with ZipFile(DATA / "mzixm_rotation.zip") as archive:
        tables = read_reference(ZipPath(archive) / mode)
    assert len(tables) == count and set(tables[1]) == reports
    runs = _runs(mode, {f"{name}.OUT" for name in reports})
    assert len(runs) == count
    for result in runs:
        for name, table in tables[result.run].items():
            if name in DAILY:
                # Q writes one continuous report for the entire sequence.
                phases = runs if mode == "Q" else [result]
                actual = [row for phase in phases for row in getattr(phase, DAILY[name])]
            else:
                record = getattr(result, SEASONAL[name])
                if name == "SoilNBalSum":
                    record = {
                        "Run": result.run,
                        # In Q, SoilNBalSum and SoilCBalSum identify the rotation component.
                        "TN": result.summary["R#"] if mode == "Q" else result.trtnum,
                        "CR": result.summary["CR"],
                        "FILEX": "UFGA8201.SQX" if mode == "Q" else "UFGA8201.MZX",
                        **record,
                    }
                actual, table = [record], [table]
            for day, (expected, row) in enumerate(zip(table, actual, strict=True)):
                for code, text in expected.items():
                    assert difference(text, row[code], code)[0] == "match", (
                        mode,
                        result.run,
                        name,
                        day,
                        code,
                        text,
                        row[code],
                    )
