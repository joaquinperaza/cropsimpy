"""Regenerate the soybean fixtures in a disposable DSSAT-CSM reference container.

The normal pytest suite only needs the saved fixtures. This separate check replaces
the daily PHENOL calls with Python, feeding the results back into CROPGRO each day.
See tests/data/README.md for the image, data and command.
"""

import gzip
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from cropsimpy.crops.crgro import Phenology, SeedbedLayer
from cropsimpy.management import Experiment

ENGINE = Path("/opt/dssat")
SOURCE = Path("/src/Plant/CROPGRO/PHENOL.for")
CLOCK = re.compile(rb"[A-Z]{3} +[0-9]{1,2}, +[0-9]{4};? +[0-9]{1,2}:[0-9]{2}:[0-9]{2}")

# The reference build uses fixed-form Fortran. In trace mode, unit 917 records
# each call's external inputs and the results from the original routine. In
# Python mode unit 6 sends requests, and unit 5 reads back the new state.
HOOK = """
      INQUIRE(FILE='USE_PYTHON',EXIST=PYTHON_MODE)
      IF (PYTHON_MODE) THEN
        IF (DYNAMIC.EQ.RATE) THEN
          WRITE(6,*) '@SB_RATE ',CONTROL%RUN,YRDOY,DAS,
     &      DAYL,TMIN,SWFAC,NSTRES,PSTRES2,TGRO,
     &      (DLAYR(I),LL(I),DUL(I),SAT(I),ST(I),SW(I),I=1,NLAYR)
          FLUSH(6)
          READ(5,*) DRPP,DTX,TDUMX,TDUMX2,RVSTGE,PHTHRS(1:13)
          RETURN
        ELSE IF (DYNAMIC.EQ.INTEGR) THEN
          WRITE(6,*) '@SB_INT ',CONTROL%RUN,YRDOY,DAS,TURFAC,XPOD
          FLUSH(6)
          READ(5,*) RSTAGE,NVEG0,NR1,NR2,NR5,NR7,NDLEAF,NDSET,
     &      YREMRG,YRNR1,YRNR2,YRNR3,YRNR5,YRNR7,MDATE,
     &      STGDOY(1:13),DXR57,FRACDN,SEEDFRAC,VEGFRAC,VSTAGE
          IF (YRDOY.EQ.YRPLT) STGDOY(15)=YRPLT
          IF (MDATE.EQ.YRDOY) CropStatus=1
          RETURN
        ENDIF
      ELSE IF (DYNAMIC.EQ.RATE) THEN
        WRITE(917,*) 'R',CONTROL%RUN,YRSIM,YRPLT,YRDOY,DAS,
     &      ISIMI,' ',ISWWAT,DAYL,TMIN,SWFAC,NSTRES,PSTRES2,
     &      TURFAC,XPOD,TGRO
        IF (NVEG0.GT.DAS) THEN
          XDEP = 0.0
          DO I=1,NLAYR
            WRITE(917,*) 'S',DLAYR(I),LL(I),DUL(I),SAT(I),
     &        ST(I),SW(I)
            XDEP = XDEP + DLAYR(I)
            IF (XDEP.GE.10.) EXIT
          ENDDO
        ENDIF
      ENDIF
"""
TRACE = """
      IF (DYNAMIC.EQ.INTEGR) THEN
        WRITE(917,*) 'O',CONTROL%RUN,YRDOY,RSTAGE,NVEG0,
     &   NR1,NR2,NR5,NR7,NDLEAF,NDSET,YREMRG,YRNR1,YRNR2,
     &   YRNR3,YRNR5,YRNR7,MDATE,STGDOY(1:13),
     &   DRPP,DTX,DXR57,FRACDN,RVSTGE,SEEDFRAC,TDUMX,TDUMX2,
     &   VEGFRAC,VSTAGE
      ENDIF
"""


def build() -> Path:
    """Instrument only the container's copy of PHENOL. Keep the installed executable intact."""
    if not Path("/.dockerenv").is_file():
        raise RuntimeError("run in a fresh dssat-csm-ref container")
    original = SOURCE.read_bytes()
    text = original.decode("latin1").replace("\r\n", "\n")
    anchor = "      ISIMI  = ISWITCH % ISIMI"
    end = text.index("      END   !SUBROUTINE PHENOL")
    pos = text.rindex("      RETURN", 0, end)
    text = text[:pos] + TRACE + text[pos:]
    text = text.replace("      IMPLICIT NONE", "      IMPLICIT NONE\n      LOGICAL PYTHON_MODE", 1)
    if text.count(anchor) != 1:
        raise ValueError("unexpected DSSAT version")
    try:
        SOURCE.write_bytes(text.replace(anchor, anchor + "\n" + HOOK).encode("latin1"))
        subprocess.run(["cmake", "--build", "/src/build", "-j", "4"], stdout=sys.stderr, check=True)
    finally:
        SOURCE.write_bytes(original)
    # CSM looks for its control files beside the executable.
    binary = ENGINE / "sbcheck"
    shutil.copy2("/src/build/bin/dscsm048", binary)
    return binary


def rate(model, das, yrdoy, inputs):
    dayl, tmin, swfac, nstres, pstres2 = inputs[:5]
    layers = [SeedbedLayer(*inputs[i : i + 6]) for i in range(29, len(inputs), 6)]
    model.rate(
        das,
        yrdoy,
        dayl=dayl,
        tmin=tmin,
        tgro=inputs[5:29],
        layers=layers,
        swfac=swfac,
        nstres=nstres,
        pstres2=pstres2,
    )
    return (
        model.drpp,
        model.dtx,
        model.tdumx,
        model.tdumx2,
        model.stages.rvstge,
        *model.p.phthrs[1:14],
    )


def integrate(model, das, yrdoy, inputs):
    turfac, xpod = inputs
    model.integrate(das, yrdoy, turfac=turfac, xpod=xpod)
    s = model.stages
    return (
        s.rstage,
        s.nveg0,
        s.nr1,
        s.nr2,
        s.nr5,
        s.nr7,
        s.ndleaf,
        s.ndset,
        s.yremrg,
        s.yrnr1,
        s.yrnr2,
        s.yrnr3,
        s.yrnr5,
        s.yrnr7,
        s.mdate,
        *s.stgdoy[1:14],
        model.dxr57,
        model.fracdn,
        s.seedfrac,
        s.vegfrac,
        s.vstage,
    )


def run_with_python(command, folder, experiment):
    (folder / "USE_PYTHON").touch()
    runs = []
    days = 0
    pending = None
    with subprocess.Popen(
        command,
        cwd=folder,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="latin1",
    ) as proc:
        for line in proc.stdout:
            if "@SB_" not in line:
                continue
            phase, run, date, day, *fields = line.split("@SB_")[1].split()
            number, yrdoy, das = int(run), int(date), int(day)
            if phase == "RATE" and pending is None:
                if not runs or runs[-1] != number:
                    model = Phenology.from_experiment(
                        experiment, number, genotype_dir=ENGINE / "Genotype"
                    )
                    runs.append(number)
                values = rate(model, das, yrdoy, list(map(float, fields)))
                pending = number, yrdoy, das
            elif phase == "INT" and pending == (number, yrdoy, das):
                values = integrate(model, das, yrdoy, list(map(float, fields)))
                days += 1
                pending = None
            else:
                raise RuntimeError(f"unexpected PHENOL call: {line}")
            print(*values, file=proc.stdin, flush=True)
    if proc.returncode or pending or runs != [trt.n for trt in experiment.treatments]:
        raise RuntimeError(f"incomplete Python run in {folder}")
    return days


def simulate(case, folder, binary, experiment=None):
    folder.mkdir()
    for f in case.parent.glob(case.stem + ".SB?"):
        shutil.copyfile(f, folder / f.name)
    shutil.copyfile(ENGINE / "DSSATPRO.L48", folder / "DSSATPRO.L48")
    command = [binary, "A", case.name]
    if experiment is None:
        subprocess.run(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            check=True,
            timeout=90,
        )
        days = 0
    else:
        days = run_with_python(command, folder, experiment)
    if (folder / "ERROR.OUT").exists() or not (folder / "Summary.OUT").exists():
        raise RuntimeError(f"failed to run {case.name} in {folder}")
    return days


def outputs(folder):
    return {p.name for p in folder.iterdir() if p.suffix.upper() in {".OUT", ".CSV", ".LST"}}


def compare(reference, candidate):
    names = outputs(reference)
    missing = names ^ outputs(candidate)
    if missing:
        raise ValueError(f"{candidate}: unmatched files {missing}")
    for name in names:
        expected = CLOCK.sub(b"<clock>", (reference / name).read_bytes())
        actual = CLOCK.sub(b"<clock>", (candidate / name).read_bytes())
        if expected != actual:
            raise ValueError(f"{candidate / name} differs from the reference")
    return len(names)


def verify(case, binary, folder):
    """Check that tracing and substituting the Python routines both preserve every output."""
    experiment = Experiment.from_filex(case)
    reference = folder / "original"
    trace = folder / "trace"
    hybrid = folder / "hybrid"
    simulate(case, reference, ENGINE / "dscsm048")
    simulate(case, trace, binary)
    compare(reference, trace)
    days = simulate(case, hybrid, binary, experiment)
    count = compare(reference, hybrid)
    records = (trace / "fort.917").read_bytes().splitlines()
    compact = b"".join(b" ".join(line.split()) + b"\n" for line in records)
    if days != compact.count(b"O "):
        raise ValueError(f"{case}: incomplete daily trace")
    (reference / "PHENOL.txt.gz").write_bytes(gzip.compress(compact, mtime=0))
    print(case.stem, len(experiment.treatments), days, count, file=sys.stderr)
    return len(experiment.treatments), days, count


def main():
    binary = build()
    cases = sorted(Path("/data/Soybean").glob("*.SBX"))
    treatments = days = files = 0
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for case in cases:
            run = root / case.stem
            run.mkdir()
            n, d, f = verify(case, binary, run)
            treatments += n
            days += d
            files += f
        totals = len(cases), treatments, days, files
        if totals != (36, 189, 23073, 960):
            raise ValueError(f"unexpected reference inventory: {totals}")
        print("Verified experiments, treatments, days, files:", totals, file=sys.stderr)
        with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
            for case in cases:
                for name in [case.name, "Summary.OUT", "PHENOL.txt.gz"]:
                    archive.add(root / case.stem / "original" / name, arcname=f"{case.stem}/{name}")


if __name__ == "__main__":
    main()
