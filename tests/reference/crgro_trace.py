"""Collect daily inputs and independent plant outputs in a disposable DSSAT Docker image.

Run this script on stdin inside dssat-csm-ref:4.8.6.4, with the data mounted at
/data read-only. The output is a tar archive of compressed text traces and the
three normal reports used to verify that instrumentation did not affect them.
"""

import gzip
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

SOURCE = Path("/src/Plant/CROPGRO")
EXE = Path("/opt/dssat/dscsm048")


def insert(code, marker, block, *, after=False):
    if code.count(marker) != 1:
        raise ValueError(f"Expected one DSSAT 4.8.6.4 marker {marker!r}")
    return code.replace(marker, marker + block if after else block + marker)


def instrument():
    path = SOURCE / "CROPGRO.for"
    code = path.read_text("latin1")
    code = insert(code, "      INTEGER DAS, DYNAMIC, RUN, CropStatus", "      INTEGER EXL\n")
    code = insert(
        code,
        "      ELSE IF (DYNAMIC .EQ. RATE) THEN",
        """
      WRITE(967,*) 'R',RUN,DAS,YRDOY,NLAYR,EOP,TRWUP,
     & (DLAYR(EXL),LL(EXL),DUL(EXL),SAT(EXL),ST(EXL),SW(EXL),
     &  EXL=1,NLAYR)
""",
        after=True,
    )
    code = insert(
        code,
        "      IF (DAS .EQ. NVEG0) THEN",
        """      WRITE(967,*) 'I',RUN,DAS,YRDOY,NLAYR,DAYL,TMIN,TAVG,TDAY,
     & PAR,CO2,OZON7,TGROAV,PG,AGEFAC,TGRO,
     & (DLAYR(EXL),DUL(EXL),LL(EXL),SAT(EXL),WR(EXL),KG2PPM(EXL),
     & SW(EXL),ST(EXL),NH4(EXL),NO3(EXL),DS(EXL),SPI_AVAIL(EXL),
     & EXL=1,NLAYR)
""",
    )
    marker = "!     End of DAS > NVEG0 if construct"
    end = code.index("      ENDIF", code.index(marker)) + len("      ENDIF")
    code = (
        code[:end]
        + """
      WRITE(967,*) 'F',RUN,DAS,YRDOY,NVEG0,NR1,NR2,
     & DTX,TDUMX,VSTAGE,DRPP,SWFAC,TURFAC,WTNEW,RNITP,
     & SDNPL,POTCAR,POTLIP,WCRLF,WCRST,WCRRT,WCRSH,
     & WNRLF,WNRST,WNRRT,WNRSH,WTNLF,WTNST,WTNRT,WTNSH,WTNSD,
     & RTDEP,NFIXN,WRDOTN,WTNFX,TRNU,CTONOD,NDMREP,NGRSD,NGRSH,
     & DWNOD,XLAI,TOPWT,SDWT,SEEDNO,PODNO,AGRSD2
"""
        + code[end:]
    )
    path.write_text(code, "latin1")
    path = SOURCE / "PODS.for"
    code = insert(
        path.read_text("latin1"),
        "      ENDIF             !End of section for YRDOY>YRNR1",
        """        WRITE(967,*) 'P',CONTROL%RUN,DAS,YRDOY,NR1TIM,NR2TIM,
     &   PGNPOD,NAVPOD,(PNTIM(NPP),FLWN(NPP),NPP=1,NR1TIM+1),
     &   (PHTIM(NPP),SHELN(NPP),SDNO(NPP),WTSHE(NPP),WTSD(NPP),
     &    SUPDE(NPP),AVTEM(NPP),NPP=1,NR2TIM+1)
""",
    )
    path.write_text(code, "latin1")
    subprocess.run(["cmake", "--build", "/src/build", "-j4"], check=True, stdout=sys.stderr)
    shutil.copyfile(next(Path("/src/build").rglob(EXE.name)), EXE)


def simulate(filex, model, archive):
    work = Path("/work") / filex.stem
    work.mkdir()
    for item in filex.parent.glob(filex.stem + filex.suffix[:3] + "?"):
        shutil.copyfile(item, work / item.name)
    shutil.copyfile(EXE.parent / "DSSATPRO.L48", work / "DSSATPRO.L48")
    subprocess.run(
        [EXE, model, "A", filex.name],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    if (work / "ERROR.OUT").exists():
        raise RuntimeError(filex.name)
    data = work / "interface.txt.gz"
    with (
        (work / "fort.967").open("rb") as raw,
        data.open("wb") as out,
        gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as stream,
    ):
        for line in raw:
            stream.write(b" ".join(line.split()) + b"\n")
    for name in (data.name, "Summary.OUT", "PlantGro.OUT", "PlantN.OUT"):
        archive.add(work / name, arcname=filex.stem + "/" + name)


if __name__ == "__main__":
    instrument()
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
        for folder, suffix, model in (
            ("Soybean", "SBX", "SBGRO048"),
            ("Canola", "CNX", "CRGRO048"),
        ):
            for filex in sorted((Path("/data") / folder).glob("*." + suffix)):
                simulate(filex, model, archive)
                print(filex.stem, file=sys.stderr)
