"""Capture full-precision inputs and outputs around RI_PHENOL in a local DSSAT-CSM build.

Usage: python trace.py <v4.8.6.4 source> <CMake build> <DTSP8502 run directory>
"""

import gzip
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BEFORE = """
          OPEN(987,FILE='phenol.trace',POSITION='APPEND')
          WRITE(987,*) YRDOY,AGEFAC,BIOMAS,DAYL,LEAFNO,NSTRES,PHEFAC,
     &        SRAD,SWFAC,TGROGRN,TILNO,TMAX,TMIN,TWILEN,TURFAC,
     &        FLOODWAT % BUNDED,LAI,PLANTS,EOP,TRWUP,FLOOD,
     &        SOILPROP % DLAYR(1:NLAYR),SOILPROP % LL(1:NLAYR),SW(1:NLAYR)
"""
AFTER = """
          WRITE(987,*) ISTAGE,NDAT,NEW_PHASE,DTT,SUMDTT,CUMDTT,P1,
     &        XSTAGE,SEEDFRAC,VEGFRAC,STGDOY,SI3,WSTRES,
     &        P3,P4,STRCOLD,STRHEAT,STRESSW,FERTILE,TSGRWT,EMAT,MDATE
          CLOSE(987)
"""


def trace(source, build, experiment):
    # CMake's Unix Makefiles generator, as used by the reference build.
    project = build / "CMakeFiles/dscsm048.dir"
    flags = shlex.split(
        (project / "flags.make").read_text().split("Fortran_FLAGS =")[1].splitlines()[0]
    )
    link = shlex.split((project / "link.txt").read_text())
    rice = (source / "Plant/CERES-Rice/RICE.for").read_text(encoding="latin1")
    begin = rice.index("          CALL RI_PHENOL", rice.index("IF (YRPLT .NE. 9999999)"))
    end = rice.index("\n", rice.index("SeedFrac, VegFrac, CropStatus)", begin))
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        work = Path(tmp)
        env = dict(os.environ, TMPDIR=tmp)
        (work / "RICE.for").write_text(
            rice[:begin] + BEFORE + rice[begin:end] + AFTER + rice[end:], encoding="latin1"
        )
        flags = [flag for flag in flags if not flag.startswith("-J")]
        subprocess.run(
            [link[0], *flags, "-I", str(build / "mod"), "-c", "RICE.for"],
            cwd=work,
            env=env,
            check=True,
        )
        link = [str(build / f) if f.startswith("CMakeFiles/") else f for f in link]
        link[link.index(str(project / "Plant/CERES-Rice/RICE.for.o"))] = "RICE.o"
        link[link.index("-o") + 1] = "dscsm048"
        subprocess.run(link, cwd=work, env=env, check=True)
        home = Path(os.environ["DSSAT_HOME"])
        for pattern in ("*.CDE", "*.ERR", "*.CTR"):
            for path in home.glob(pattern):
                shutil.copyfile(path, work / path.name)
        for name in ("DTSP8502.RIX", "DTSP8502.RIA", "DTSP8502.RIT", "DSSATPRO.L48"):
            shutil.copyfile(experiment / name, work / name)
        for variant in ("phenol", "temperature", "dry", "seed", "pregerminated", "nursery"):
            if variant == "temperature":
                # Raise the two cold thresholds and reduce the heat threshold.
                cul = (home / "Genotype/RICER048.CUL").read_text(encoding="latin1")
                rows = [
                    row[:84] + "  26.0  29.0  24.0" + row[102:]
                    if row.startswith("IB0020 ")
                    else row
                    for row in cul.splitlines()
                ]
                (work / "RICER048.CUL").write_text("\n".join(rows) + "\n", encoding="latin1")
            if variant == "dry":
                (work / "RICER048.CUL").unlink()
                weather = (home / "Weather/DTSP8501.WTH").read_text(encoding="latin1")
                rows = [
                    row[:23] + "   0.0" if "85275" <= row[:5] <= "85304" else row
                    for row in weather.splitlines()
                ]
                (work / "DTSP8501.WTH").write_text("\n".join(rows) + "\n", encoding="latin1")
            if variant in ("seed", "pregerminated", "nursery"):
                (work / "DTSP8501.WTH").unlink(missing_ok=True)
                method = {"seed": "S", "pregerminated": "P", "nursery": "N"}[variant]
                rix = (experiment / "DTSP8502.RIX").read_text()
                assert rix.count("    25     T     H") == 1
                (work / "DTSP8502.RIX").write_text(
                    rix.replace("    25     T     H", f"    25     {method}     H")
                )
            subprocess.run(
                ["./dscsm048", "RICER048", "C", "DTSP8502.RIX", "4"], cwd=work, env=env, check=True
            )
            logfile = work / "phenol.trace"
            rows = logfile.read_text().splitlines()
            logfile.unlink()
            assert rows and len(rows) % 2 == 0 and rows[-1].split()[0] == "20"
            data = "".join(" ".join(row.split()) + "\n" for row in rows)
            (HERE / f"{variant}.txt.gz").write_bytes(gzip.compress(data.encode("ascii"), mtime=0))


if __name__ == "__main__":
    trace(*(Path(arg).resolve() for arg in sys.argv[1:]))
