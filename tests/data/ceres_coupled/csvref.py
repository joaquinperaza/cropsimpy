"""Record compact file fingerprints from the unmodified reference executable in CSV mode.

Run from the project root with the path to the folders <experiment>_base, each
generated in mode A with FMOPT=C and the matching FileA and FileT files.
"""

import json
import sys
from hashlib import sha256
from pathlib import Path

root = Path(sys.argv[1])
files = {}
for folder in sorted(root.glob("*_base")):
    reports = {}
    for source in sorted(folder.glob("*.csv")):
        lines = source.read_text(encoding="latin-1").splitlines()
        reports[source.name] = [len(lines), sha256("\n".join(lines).encode("latin-1")).hexdigest()]
    if reports:
        files[folder.name.removesuffix("_base")] = reports
if not files:
    raise ValueError("No reference CSV files found")
Path(__file__).with_name("csv.json").write_text(json.dumps(files, indent=2) + "\n")
