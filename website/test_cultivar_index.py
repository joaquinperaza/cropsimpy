"""Run with PYTHONPATH=src python website/test_cultivar_index.py."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from build_reference import ROOT, build, example_cultivars
from cropsimpy.crops.genotype import Cultivar, Ecotype

INPUTS = ROOT / "tests/data/inputs"


class CultivarIndexTests(unittest.TestCase):
    def test_examples_match_their_bundled_genotypes(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            index = output / build(output)
            data = json.loads(index.read_text(encoding="utf-8"))
        desktop = (ROOT / "desktop/examples.txt").read_text(encoding="utf-8").splitlines()
        bundled = {Path(line.split()[-1]).name: ROOT / line.split()[0] for line in desktop if line.strip()}
        crops = set()
        catalogs = {}
        for example in data["entries"]:
            if "setup" not in example:
                self.assertNotIn("cultivars", example)
                continue
            records = example["cultivars"]
            self.assertTrue(1 <= len(records) <= 6)
            self.assertEqual(len({r["name"].casefold() for r in records}), len(records))
            crops.add(example["crop"])
            files = re.findall(r"data/([\w.-]+\.(?:CUL|ECO))", example["setup"])
            if example["crop"] == "rice":
                self.assertEqual(files, ["RICER048.CUL"])
                self.assertIn("ecotype = None", example["setup"])
                self.assertIn("tests/data/inputs/RICER048.CUL", desktop)
                for record in records:
                    variety = Cultivar.from_cul(INPUTS / files[0], record["id"])
                    self.assertEqual(record, dict(id=variety.id, name=variety.name, eco=None))
                continue
            cul, eco = (bundled[name] for name in files)
            # One crop may have several model-specific catalogs and ecotypes.
            self.assertEqual(catalogs.setdefault(cul.name, records), records)
            for path in (cul, eco):
                self.assertIn(path.relative_to(ROOT).as_posix(), desktop)
            for record in records:
                variety = Cultivar.from_cul(cul, record["id"])
                ecotype = Ecotype.from_eco(eco, variety.eco)
                self.assertEqual(record, dict(id=variety.id, name=variety.name, eco=variety.eco))
                self.assertEqual(ecotype.id, variety.eco)
                self.assertNotEqual(ecotype.id, "DFAULT")
                self.assertTrue(variety.coefficients and ecotype.coefficients)
        self.assertEqual(set(crops), {"wheat", "barley", "maize", "soybean", "canola", "sorghum", "rice", "potato"})
        self.assertEqual([r["name"] for r in catalogs["MZCER048.CUL"][:3]], ["CORNL281", "CP170", "LG11"])
        self.assertEqual([r["name"] for r in catalogs["CNGRO048.CUL"]], ["KABEL (11)", "Invigor5440"])
        self.assertFalse(any("GROUP" in r["name"] for r in catalogs["SBGRO048.CUL"]))

    def test_missing_cropgro_ecotype_does_not_advertise_a_fallback(self):
        cul = INPUTS / "CNGRO048.CUL"
        eco = cul.with_suffix(".ECO")
        lines = eco.read_text(encoding="latin-1").splitlines()
        with tempfile.TemporaryDirectory() as folder:
            reduced = Path(folder) / eco.name
            # Keep the header and the SDK fallback, but remove every named ecotype.
            reduced.write_text("\n".join(line for line in lines if line.startswith(
                ("!", "*", "@", "DFAULT"))), encoding="latin-1")
            self.assertEqual(Ecotype.from_eco(reduced, "ABSENT").id, "DFAULT")
            self.assertEqual(example_cultivars(cul, reduced), [])


if __name__ == "__main__":
    unittest.main()
