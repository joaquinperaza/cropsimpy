"""APSIM-NWheat in DSSAT-CSM 4.8.6.4 forecast mode Y.

This is a synthetic model test. The distributed CAPE2002.FCX cultivar KZ0001
is only in WHCER048.CUL. WHAPS048 stops in IPVAR if run on that cultivar.
Use the spring wheat MANITOU from WHAPS048.CUL, without changing management,
weather, CENTURY, the forecast dates or the 36 historical years per forecast.

Reproduce tests/data/whaps-forecast.OSU.gz from the repository root. Start
with an empty working directory in the dssat-csm-ref:4.8.6.4 container and
mount tests/data at /data. Run the following inside that container::

    src=/data/cape2002_forecast
    cp "$src/BATCH.v48" "$src/KZ.SOL" .
    gzip -dc "$src/CAPE8437.WTH.gz" > CAPE8437.WTH
    sed 's/KZ0001 North KAZAK1/IB1500 MANITOU/' "$src/CAPE2002.FCX" > CAPE2002.FCX
    /opt/dssat/dscsm048 WHAPS048 Y BATCH.v48
    gzip -n -9 -c CAPE2002.OSU > whaps-forecast.OSU.gz

FNAME=Y makes CAPE2002.OSU the summary. No daily reports are requested.
"""

import gzip

from conftest import DATA, INPUTS

from cropsimpy.core.fortran import nint
from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_summary_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather import Weather


def test_whaps_forecast_all_three_dates(tmp_path):
    source = DATA / "cape2002_forecast"
    filex = tmp_path / "CAPE2002.FCX"
    original = (source / filex.name).read_bytes()
    assert original.count(b"KZ0001 North KAZAK1") == 1
    filex.write_bytes(original.replace(b"KZ0001 North KAZAK1", b"IB1500 MANITOU"))
    experiment = Experiment.from_filex(filex)
    weather = tmp_path / "CAPE8437.WTH"
    weather.write_bytes(gzip.decompress((source / "CAPE8437.WTH.gz").read_bytes()))
    cultivar = Cultivar.from_cul(INPUTS / "WHAPS048.CUL", experiment.cultivar(1).ingeno)
    inputs = {
        "weather": Weather.from_wth(weather),
        "soil": Soil.from_sol(source / "KZ.SOL", "KZ01826030"),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / "WHAPS048.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / "WHAPS048.SPE"),
        "model": "WHAPS048",
    }
    summary = tmp_path / "CAPE2002.OSU"
    summary.write_bytes(gzip.decompress((DATA / "whaps-forecast.OSU.gz").read_bytes()))
    reference = read_summary_text(summary)
    assert len(reference) == 108
    # One Y batch. Saved state passes between consecutive members and forecasts.
    session = Session("Y", ["Summary.OUT"])
    for treatment in (1, 2, 3):
        members = session.run(experiment, treatment, **inputs)
        assert len(members) == 36
        for member, result in enumerate(members, 1):
            run = (treatment - 1) * 36 + member
            row = reference[run - 1]
            assert (result.run, result.trtnum, result.repno) == (run, treatment, member)
            assert len(row) == 99
            for code, text in row.items():
                value = result.summary[code]
                if isinstance(value, str):
                    assert value == text, (run, code, value, text)
                else:
                    # SUMVALS (Utilities/OPSUM.for) uses NINT for integer fields.
                    # PRCM, OCTAM and ONTAM have exact half ties in this ensemble.
                    digits = len(text.partition(".")[2])
                    printed = nint(value) if "." not in text else float(f"{value:.{digits}f}")
                    assert printed == float(text), (run, code, value, text)
