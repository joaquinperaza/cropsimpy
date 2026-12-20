"""Compare unformatted REAL values across the WH_APSIM / SPAM boundary.

tests/reference/whaps-water-trace.sh prints all nine layers in the first
water-only Kansas treatment in hexadecimal, preserving the binary32 bits.
"""

import gzip
from struct import pack
from zipfile import ZipFile

from conftest import DATA, arguments
from test_whaps import SITES

from cropsimpy.core.simulation import Land, simulate
from cropsimpy.crops.whaps.model import Whaps


def test_uptake_used_by_xtract_the_following_day(monkeypatch, tmp_path):
    with ZipFile(DATA / "whaps.zip") as ref:
        ref.extract("KSAS8101-water/KSAS8101.WHX", tmp_path)
    args = arguments(
        tmp_path / "KSAS8101-water/KSAS8101.WHX", 1, SITES["KSAS8101"], "SOIL.SOL", "WHAPS048"
    )
    rate, integr = Land._rate, Whaps.integr
    trace = []
    extraction = []
    uptake = {}

    def words(values):
        return " ".join(pack(">f", v).hex().upper() for v in values)

    def capture_spam(land):
        rate(land)
        end = land.soilprop.nlayr + 1
        source, actual = land.plant.uh2o[1:end], land.spam.rwu[1:end]
        extraction.append((source, actual))
        trace.append("SPAM " + words(source + actual))

    def capture_plant(model, day):
        integr(model, day)
        if 1 <= model.phen.istage <= 6 and day.yrdoy != model.phen.mdate:
            layers = list(model.growth.roots.uptake)
            uptake[day.das] = layers
            trace.append(f"CROP {day.yrdoy} " + words(layers))

    monkeypatch.setattr(Land, "_rate", capture_spam)
    monkeypatch.setattr(Whaps, "integr", capture_plant)
    simulate(**args, model="WHAPS")
    with gzip.open(DATA / "whaps-water-trace.txt.gz", "rt") as source:
        assert trace == source.read().splitlines()
    assert len(extraction) == 261 and len(uptake) == 241
    # No uptake supplied at emergence. SPAM uses its own positive extraction.
    assert sum(extraction[20][0]) == 0.0 and sum(extraction[20][1]) > 0.0
    # The largest demand change exceeds 4 mm. XTRACT receives it one day later.
    assert sum(uptake[214]) - sum(uptake[213]) > 4.0
    assert extraction[214][0] == uptake[214]
