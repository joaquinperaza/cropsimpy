"""Extract daily RTDEP, NFIXN, WRDOTN and WTNFX in a disposable DSSAT-CSM container.

Run in dssat-csm-ref:4.8.6.4 with dssat-csm-data mounted at /data read-only.
Send this script to python3 on stdin and direct stdout to processes.txt.gz.
The extra WRITE follows the end of the growth conditional, so the trace
includes all days, even when FROP skips a day or emergence has yet to occur.
"""

import gzip
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path("/src/Plant/CROPGRO/CROPGRO.for")
EXE = Path("/opt/dssat/dscsm048")
DATA = Path("/data/Soybean")


def instrument():
    text = SOURCE.read_text(encoding="latin-1")
    label = "!     End of DAS > NVEG0 if construct"
    if text.count(label) != 1:
        raise ValueError("Unrecognized CROPGRO.for")
    end = text.index("      ENDIF", text.index(label)) + len("      ENDIF")
    write = "\n      WRITE(981,*) RUN,DAS,YRDOY,RTDEP,NFIXN,WRDOTN,WTNFX"
    SOURCE.write_text(text[:end] + write + text[end:], encoding="latin-1")
    subprocess.run(["cmake", "--build", "/src/build", "-j4"], stdout=sys.stderr, check=True)
    shutil.copyfile(next(Path("/src/build").rglob(EXE.name)), EXE)


def simulate(filex):
    work = Path("/work") / filex.stem
    work.mkdir()
    for path in DATA.glob(filex.stem + ".SB?"):
        shutil.copyfile(path, work / path.name)
    shutil.copyfile(EXE.parent / "DSSATPRO.L48", work / "DSSATPRO.L48")
    subprocess.run(
        [EXE, "SBGRO048", "A", filex.name],
        cwd=work,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    if (work / "ERROR.OUT").exists():
        raise RuntimeError(filex.name)
    for row in (work / "fort.981").read_text().splitlines():
        yield " ".join([filex.stem, *row.split()])


def main():
    instrument()
    rows = ["experiment run das yrdoy rtdep nfixn wrdotn wtnfx"]
    for filex in sorted(DATA.glob("*.SBX")):
        rows.extend(simulate(filex))
    if len(rows) != 23074 or len({tuple(r.split()[:2]) for r in rows[1:]}) != 189:
        raise ValueError("Incomplete mode-A trace")
    sys.stdout.buffer.write(gzip.compress(("\n".join(rows) + "\n").encode("ascii"), mtime=0))


if __name__ == "__main__":
    main()
