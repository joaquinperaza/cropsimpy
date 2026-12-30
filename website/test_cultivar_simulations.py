"""Run with PYTHONPATH=src python website/test_cultivar_simulations.py."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather
from runtime.webrun_inputs import edit

ROOT = Path(__file__).resolve().parents[1]
# FileX, soil file, genotype family, one independently effective edit per table.
CASES = (
    ("KSAS8101.WHX", "SOIL.SOL", "WHCER048", ("P5", 545), ("P1", 425)),
    ("KSAS8101.WHX", "SOIL.SOL", "WHAPS048", ("P5", 510), ("RUE1", 3.2)),
    ("IEBR8201.BAX", "IB.SOL", "BACER048", ("PHINT", 94), ("P1", 406)),
    ("KSAS8101.WHX", "SOIL.SOL", "WHCRP048", ("P1", 420), ("PARUE", 3.1)),
    ("IEBR8201.BAX", "IB.SOL", "BACRP048", ("P1", 370), ("PARUE", 3.1)),
    ("UFGA8201.MZX", "MZ.SOL", "MZCER048", ("P5", 987.1), ("TBASE", 9)),
    ("UFGA8201.MZX", "MZ.SOL", "MZIXM048", ("AX", 690), ("TBASE", 9)),
    ("CLMO8501.SBX", "SB.SOL", "SBGRO048", ("EM-FL", 18.8), ("PL-EM", 3.2)),
    ("NOTH1201.CNX", "NO.SOL", "CNGRO048", ("EM-FL", 30.5), ("PL-EM", 3.2)),
)


def bundled_files():
    files = {}
    for line in (ROOT / "desktop/examples.txt").read_text(encoding="utf-8").splitlines():
        if line.strip():
            source, *alias = line.split()
            files[alias[0] if alias else Path(source).name] = ROOT / source
    return files


def export(source, folder, identifier, change=None):
    text = source.read_bytes().decode("utf-8")
    parsed = edit(dict(action="parse", path=source.name, text=text))
    if change:
        key, value = change
        rows = parsed["data"]["records"]
        row = next(row for row in rows if row["id"] == identifier)
        row["coefficients"][key] = value
    saved = edit(dict(**parsed, action="format", path=source.name, text=text))
    path = folder / source.name
    path.write_bytes(saved["text"].encode("utf-8"))
    return path


class CultivarSimulationTests(unittest.TestCase):
    def test_ide_exports_match_isolated_sdk_edits(self):
        files = bundled_files()
        for filex, soil, family, cul_edit, eco_edit in CASES:
            with self.subTest(file=filex), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                exp = Experiment.from_filex(files[filex])
                t = exp.treatment(1)
                station = exp.field(t.fl).wsta
                weather = Weather.from_wth(*sorted(
                    path for name, path in files.items()
                    if name.startswith(station) and name.endswith(".WTH")
                ))
                inputs = dict(weather=weather, species=Species.from_spe(files[family + ".SPE"]),
                              soil=Soil.from_sol(files[soil], exp.field(t.fl).id_soil))

                if family == "MZIXM048":
                    inputs["model"] = "MZIXM"
                if family == "WHAPS048":
                    inputs["model"] = "WHAPS"
                if family.endswith("CRP048"):
                    inputs["model"] = "CSCRP048"

                def run(cultivar, ecotype):
                    return simulate(exp, t.n, cultivar=cultivar, ecotype=ecotype, **inputs).summary

                cul, eco = files[family + ".CUL"], files[family + ".ECO"]
                variety = Cultivar.from_cul(cul, exp.cultivar(t.cu).ingeno)
                ecotype = Ecotype.from_eco(eco, variety.eco)
                self.assertEqual(ecotype.id, variety.eco)
                baseline = run(variety, ecotype)
                self.assertGreater(baseline["HWAM"], 0)
                self.assertGreater(baseline["MDAP"], baseline["ADAP"])
                for change_cul, change_eco in ((None, None), (cul_edit, None), (None, eco_edit)):
                    with self.subTest(cultivar=change_cul, ecotype=change_eco):
                        path = export(cul, folder, variety.id, change_cul)
                        saved = Cultivar.from_cul(path, variety.id)
                        path = export(eco, folder, ecotype.id, change_eco)
                        actual = run(saved, Ecotype.from_eco(path, saved.eco))
                        expected = baseline
                        if change_cul or change_eco:
                            c, e = deepcopy((variety, ecotype))
                            key, value = change_cul or change_eco
                            (c if change_cul else e).coefficients[key] = value
                            expected = run(c, e)
                            self.assertNotEqual(expected["HWAM"], baseline["HWAM"])
                        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
