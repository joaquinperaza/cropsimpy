# Plan: port CERES-IXIM-Maize (`MZIXM`)

> **Working file. Delete it before this branch is merged.** What remains true after the
> port belongs in the docstrings, `README.md` and `tests/data/README.md`.

Branch `claude/maiz-ixim`, cut from `main` at `adb3f86` (after PR 12, the cultivar editor).
Reference: DSSAT-CSM v4.8.6.4 (`~/development/dssat-csm-os`) and dssat-csm-data v4.8.6.0
(`~/development/dssat-csm-data`).

## Goal and definition of done

IXIM is the maize model of Lizaso et al. (2003, 2011): CERES-Maize with leaf-by-leaf
expansion and senescence, hourly photosynthesis of sunlit and shaded leaf area, kernel set
from ear growth around silking, and explicit growth and maintenance respiration.

Following the project rule, nothing of `MZIXM` is out of scope. The port is done when:

- every branch of the nine Fortran files below is translated; an option not yet ported
  raises `NotImplementedError` only as an interim state, listed in this plan as pending;
- every maize example experiment of dssat-csm-data runs with `MZIXM` and matches DSSAT-CSM
  day by day and column by column at printed precision (`tests/conftest.py`), in potential
  production, with water, with nitrogen, with phosphorus, with pests and in the reports;
- inputs, outputs, documentation, Web IDE and Cropy know the model.

## How DSSAT runs IXIM

There is no separate driver. `Plant/CERES-Maize/MZ_CERES.for` serves `MZCER`, `MZIXM` and
`SWCER` and branches on `MODEL(1:5)`:

- phenology: `MZ_PHENOL` (MZCER) or `MZ_IX_PHENOL` (MZIXM), in RUNINIT, SEASINIT and INTEGR;
- growth: `MZ_GROSUB` or `MZ_IX_GROSUB` (`SELECT CASE`), in every phase;
- everything else is shared: `MZ_ROOTGR`, `MZ_OPGROW`, `MZ_OPNIT`, `MZ_OPHARV`, the pest
  coupling, `HRes_Ceres`, `SenLig_Ceres`. Inside the IXIM growth routine, `MZ_NFACTO` and
  `P_Ceres` are also the CERES ones.

The arguments differ: `MZ_IX_PHENOL` returns `PEAR`, `PSTM`, `GDDAE` and `Z2STAGE` and does
not return `EARS` or take `SUMP`; `MZ_IX_GROSUB` takes `AMTRH`, `DUL`, `GDDAE`, `PEAR`,
`PSTM`, `WEATHER` (the hourly arrays) and `Z2STAGE`, but not ozone (`OZON7`, `FOZ1`, `SFOZ1`,
`OBASE`) nor potassium (`SKi_Avail`, `KUptake`, `KSTRES`).

### Fortran inventory

| File (`Plant/CERES-IXIM-Maize/`) | Lines | Routines | Python module (proposed) |
| --- | ---: | --- | --- |
| `MZ_IX_PHENOL.for` | 1030 | `MZ_IX_PHENOL` (calls `DAYLEN`) | `crops/mzixm/phenol.py` |
| `MZ_IX_GROSUB.for` | 2509 | `MZ_IX_GROSUB` | `crops/mzixm/grosub.py` |
| `MZ_IX_LEAFAREA.for` | 519 | `MZ_IX_LEAFAREA` | `crops/mzixm/leafarea.py` |
| `MZ_IX_PHOTSYNT.for` | 429 | `MZ_IX_PHOTSYNT` | `crops/mzixm/photsynt.py` |
| `MZ_IX_RADABS.for` | 802 | `MZ_IX_RADABS`, `MZ_IX_SHADOW`, `MZ_IX_LFEXTN`, `MZ_IX_CANABS` | `crops/mzixm/radabs.py` |
| `MZ_IX_PLANTG.for` | 363 | `MZ_IX_PLANTG`, `MZ_IX_PSPARAM`, `MZ_IX_PSLEAF` | `crops/mzixm/plantg.py` |
| `MZ_IX_RESPIR.for` | 179 | `MZ_IX_RESPIR` | `crops/mzixm/respir.py` |
| `MZ_IX_KNUMBER.for` | 184 | `MZ_IX_KNUMBER` | `crops/mzixm/knumber.py` |
| `MZ_IX_NUPTAK.for` | 505 | `MZ_IX_NUPTAK` | `crops/mzixm/nuptak.py` |

Against CERES-Maize, `diff` counts 380 changed lines in phenology, 241 in N uptake and 1625
in growth. Translate each IXIM file whole and literally; do not patch the MZCER Python
modules with `if model == ...` branches, because the Fortran files are separate.

The radiation and photosynthesis routines are "adapted from" `ETPHOT`, `RADABS` and
`CANOPG` of CROPGRO/SPAM. `cropsimpy.spam.radabs` and `etphot` show how those were
translated (hourly loops, single precision, sun geometry), but the IXIM code is its own: per
leaf (arrays of 50), with row direction. Reuse helpers only where the Fortran calls the same
routine.

### Shared code to reuse, not duplicate

- `crops/mzcer/model.py` is `MZ_CERES`. Add the `MZIXM` branches there, as the Fortran
  does, and keep one driver. `crops/mzcer/state.py` holds the shared saved variables; IXIM's
  own saved variables (leaf arrays, ear, respiration) go in `crops/mzixm/state.py`.
- `crops/mzcer/roots.py` (`MZ_ROOTGR`), `nitrogen.py` (`MZ_NFACTO` only; `MZ_NUPTAK` is
  replaced by `MZ_IX_NUPTAK`), `opharv.py`, `pest.py`, and `crops/plantp.py` (`P_Ceres`).
- Hourly weather: `MZ_IX_PHOTSYNT` reads `WEATHER % AZZON, BETA, FRDIFP, PARHR, SNDN, SNUP,
  TAIRHR` and `AMTRH`. `cropsimpy.weather.weathr` already computes them for SPAM; check
  they are filled on every day of a MZIXM run, not only when `MEPHO = L`.

## Inputs

### Genotype files (`dssat-csm-os/Data/Genotype/MZIXM048.*`, `Data/Pest/MZIXM048.PST`)

- **CUL**: `P1 P2 P5 G2 G3 PHINT AX ALL`, read by `IPVAR` with format 800,
  `(A6,1X,A16,7X,A6,21F6.0)`: fixed columns, so a blank cell reads as 0. 117 of the 134
  cultivars leave `AX` and `ALL` blank (among those the examples use, `IB0035` and
  `IB0171` give both). `IPVAR` then computes
  `LFN = 1.4*P1/(0.5*PHINT) + 10.55 - 0.0216*P1`, `AX = 1000*EXP(-1.17 + 0.047*LFN)` and
  `LX = 1.1138*AX` (the column is `ALL`, the variable is `LX`). Put these defaults where
  DSSAT computes them (IPVAR, then written to the run's input file by `optempy2k` as
  `AX, LX, LFN`), in single precision. `Cultivar.from_cul` splits on blanks today: for those
  rows it returns the six other coefficients, which is right only because no row leaves
  just one of the two blank. Read MZIXM rows by column, as format 800 does.
- **ECO**: `TBASE TOPT ROPT P20 DJTI GDDE DSGFT RUE KCAN PSTM PEAR TSEN CDAY`, read by
  `MZ_IX_PHENOL` with format 3100, `(A6,1X,A16,1X,9(1X,F5.1),2(1X,F5.2))`. No ozone
  columns and no `DFAULT` entry. The four ecotypes, `IB0001` to `IB0004`, all leave `TSEN`
  and `CDAY` blank: DSSAT then uses `TSEN = 6.0` (columns 80-84) and `CDAY = 15`
  (columns 86-90), and also when the value is not valid. `Ecotype.from_eco` already reads
  the first eleven values and leaves the two blank ones out.
- **SPE**: the MZCER sections plus `ASMAX`, `XC`, `CANH` (photosynthesis), `*LEAF AREA
  PARAMETERS` (`A3 A4 AK`, `YK YLL`, `SLAX SLAMX SLAMN`), `*KERNEL NUMBER PARAMETERS`
  (`ASGDD BSGDD`), `*RESPIRATION PARAMETERS` (`RES30C R30C2`) and a composition table
  (`PCAR*`, `PPRO*`, `PLIP*`, `PLIG*`, `POA*`, `PMIN*` for leaf, stem, root, ear and seed).
  These lines put the numbers first and the names last, so `_read_spe_ceres` cannot read
  them: read them by position, with the formats of the `READ` statements in each IX
  routine. `RGFIL` differs from MZCER. The phosphorus section differs too (the last line is
  `FracPUptake`, not `ROOTRAD`): check which `P_Ceres` reads and how.
- **PST**: `MZIXM048.PST`, for the pest coupling (`DISES = Y`).
- Copy the four files to `tests/data/inputs/` and list them in `NOTICE`.

### Experiment

`MZ_IX_GROSUB` reads `PLTPOP`, `ROWSPC` and `AZIR` (row direction, FileX `PLRD`) from the
planting section. `Planting.plrd` already exists; check that it reaches the plant and that a
missing value behaves as DSSAT's (`-99` read into the run's input file).

## Choosing the model

DSSAT picks the model in `IPSIM` in this order: external control file, FileX `SMODEL`,
command-line argument (`dscsm048 MZIXM048 A UFGA8201.MZX`), DSSATPRO. All 12 maize
experiments in dssat-csm-data leave `SMODEL` blank, so their IXIM references come from the
command-line argument.

cropsimpy follows only `SMODEL` today (`crops/plant.py`, `crop_model`). Add the
command-line equivalent: a `model` argument to `simulate` and to the session and batch
entry points, used only when `SMODEL` is blank or not valid for the crop, as `IPSIM` does.
`DEFAULT_MODELS["MZ"]` stays `MZCER`. Then:

- `MODEL_CROPS["MZIXM"] = ("MZ",)`;
- `model_name` and every report header write `MZIXM048`; `OPHEAD` writes the cultivar
  lines `P1 P2 P5 AX` and `G2 G3 PHINT LX` for IXIM;
- review each place that tests `"MZCER"` outside the package. On `adb3f86` these are
  `crops/plant.py` (363), `core/simulation.py` (1804, 1897, `_P_MODELS`, `_K_MODELS`),
  `core/overview.py` (642) and `io/csvout.py` (PlantGro and PlantN layouts). Decide each
  from the Fortran, not by adding `MZIXM` everywhere.
- Potassium: `MZ_IX_GROSUB` has no K uptake. Run DSSAT with `POTAS = Y` and IXIM to learn
  whether it stops as it does for MZCER, and do the same.

## Phases and order of work

Each phase ends with its reference runs passing at printed precision. Translate in the
order of the Fortran statements and keep the Fortran names in lowercase, 1-based arrays,
`f` (REAL) at every operation, loops instead of `sum()`.

1. **Inputs and selection.** Genotype readers and defaults, `model` argument, model checks
   and headers. `MZIXM` runs raise `NotImplementedError("MZIXM growth")` until phase 2.
   Tests: reading every entry of the four files; the run's input values (`AX`, `LX`, `LFN`)
   against those DSSAT writes to `DSSAT48.INP`/`INH` (generate them with the reference image).
2. **Potential production** (`WATER = N`, `NITRO = N`): `MZ_IX_PHENOL`, `MZ_IX_LEAFAREA`,
   `MZ_IX_PHOTSYNT` with `RADABS`, `PLANTG`, `RESPIR`, `MZ_IX_KNUMBER` and the growth of
   `MZ_IX_GROSUB`. References: the potential set used for MZCER (`UFGA8201` 1,
   `IBWA8301` 4, `SIAZ9501` 1).
3. **Water**: the water stress paths of the IX routines with SPAM. References: the MZCER
   water set (`UFGA8201` 1 and 4, `SIAZ9501` 3, `BRPI0202` 1).
4. **Nitrogen**: `MZ_IX_NUPTAK`, the N paths of `MZ_IX_GROSUB` with `MZ_NFACTO`.
   References: `UFGA8201` 1 to 4, `SIAZ9501` 1, `IUAF9901` 4.
5. **Everything else the examples use**: every treatment of the 12 maize experiments,
   whole-experiment runs (`A` mode, saved variables carried between runs), phosphorus
   (`GHWA0401` variants, with the `P_Ceres` reading of the IXIM SPE), pests and damage
   (`IUAF9902`, `IUAF9903` with `MZIXM048.PST`), CENTURY and fallow (`EBPL8501`), growth
   chambers (`GAGR0201`), the evapotranspiration methods and mulch variants already used
   for MZCER, crop failures (cold, water stress, harvest before maturity), automatic
   planting and harvest, and `MEPHO = L` if DSSAT accepts it for IXIM.
6. **Reports**: `PlantGro.OUT`, `PlantN.OUT`, `PlantP.OUT`, `Summary.OUT`, `OVERVIEW.OUT`,
   `Evaluate.OUT`, `Pest.OUT`, the CSV outputs, and messages and warnings in `WARNING.OUT`.
7. **Documentation, IDE and Cropy** (below).

`GHWA0401.MZX` uses cultivar `GH0010`, which is not in `MZIXM048.CUL`. Record what DSSAT
does (expected: it stops on the missing cultivar) and make cropsimpy do the same, then use
a variant with a cultivar that exists for the phosphorus references.

## Reference runs

Generate them with the existing image `dssat-csm-ref:4.8.6.4`, one clean directory per
run, as the MZCER references were:

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" \
    -v "$DATA:/data:ro" -v "$REFERENCE/$exp:/work" \
    dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 MZIXM048 A "$exp.MZX"
```

Keep them in `tests/data/mzixm_<experiment>_<variant>/` with the FileX that was run, and
document source, command and variants in a new `tests/data/README.md` section, "Maize
(CERES-IXIM-Maize, model `MZIXM048`)". Write the tests as `tests/test_mzixm_*.py` on the
model of the MZCER tests. Do not loosen a tolerance: find the first day and variable that
differ. A difference that cannot be removed is listed by run, day and variable and
explained in the README.

Single precision matters most in the hourly loops (sun angles, exponentials of leaf
extinction, sums over 24 hours and 50 leaves). Use `cropsimpy.core.fortran` helpers and
the existing `single()` patterns; the compiled extension only speeds up what the Python
already does and must not gain model equations.

## Documentation, Web IDE and Cropy

- `crops/mzixm/__init__.py`: module docstring with the Fortran sources and a short `pyrun`
  example (an experiment run with `model="MZIXM"`); field comments on the new data.
- `README.md` package table, `crops/plant.py` model table, and the scope section of
  `CLAUDE.md` once validated.
- Web IDE: add the `MZIXM048` files to the bundled inputs (`website/Dockerfile`,
  `desktop/examples.txt`) and to the cultivar templates. The cultivar editor of PR 12 must
  describe `AX`, `ALL`, `PSTM` and `PEAR` (`website/ide/cultivar-coefficients.js`). Its
  parser in `website/runtime/webrun_inputs.py` refuses both files today (checked on
  `adb3f86`): `MZIXM048.CUL` with "Expected 8 separate coefficients on line 43" (rows
  without `AX` and `ALL`) and `MZIXM048.ECO` with "Check TSEN on line 27" (blank `TSEN`).
  Accept the blank optional cells that DSSAT accepts, show the default it would use, and
  test the round trip of both files.
- Cropy: once the package documents the model, refresh the shared service profile so the
  assistant offers it.

## Coordination

`claude/cropgro-completo` is not merged yet and changes files this port also touches:
`crops/plant.py` (`DEFAULT_MODELS`, `MODEL_CROPS`), `io/genotype.py` (CROPGRO readers by
position), `io/csvout.py`, `weather/weathr.py`, `spam/spam.py` and `tests/data/README.md`.
Rebase this branch on `main` as soon as that branch is merged, before phase 1 edits those
files. Work in a fresh clone or worktree; the other checkouts under `~/development` hold other
sessions' uncommitted work. Run everything in containers (`python:3.13-slim` with the
project mounted at its own path).

## Open questions to settle from the Fortran or DSSAT runs

- Does DSSAT accept `MEPHO = L` with IXIM, and does SPAM use IXIM's canopy?
- What happens with `POTAS = Y`, with ozone in the weather file, and with `DISES = O`?
- Which `P_Ceres` reading applies to the IXIM SPE phosphorus section?
- Which IXIM saved variables carry between runs of a sequence or an `A`-mode experiment
  without being reset (reproduce them; do not fix them)?
