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
- every maize example experiment of dssat-csm-data ends with `MZIXM` as it does in DSSAT-CSM.
  With the files that DSSAT distributes, that means stopping where DSSAT stops (next
  section);
- the runs that DSSAT-CSM completes match it day by day and column by column at printed
  precision (`tests/conftest.py`), in potential production, with water, with nitrogen, with
  pests and in the reports. Phosphorus and potassium are not in that list: DSSAT-CSM stops
  in `IPSIM` when either is on with `MZIXM`;
- inputs, outputs, documentation, Web IDE and Cropy know the model.

## Reference: DSSAT-CSM 4.8.6.4 runs `MZIXM` only with a corrected ecotype file

**Decided by the project owner on 2026-12-18: the reference for IXIM is DSSAT-CSM 4.8.6.4
with the corrected ecotype file described below.** Phases 2 to 6 are no longer blocked. The
runs with the distributed files stay as regression cases of the failure.

### What the distributed files do

All 12 maize experiments were run unmodified on 2026-12-18 with
`dscsm048 MZIXM048 A <exp>.MZX` in `dssat-csm-ref:4.8.6.4`. None wrote a line of
`Summary.OUT`:

- **Eleven experiments** stop while `MZ_IX_PHENOL` reads the ecotype, after
  `DSSAT48.INP` is written. The console shows "Fortran runtime error: Bad value during
  integer read" at `ERROR.for:95`, and `ERROR.OUT` ends after the run header.
- **`GHWA0401`** stops earlier, in `IPSIM`: "Phosphorus model not enabled for this crop".

The ecotype failure is in `MZ_IX_PHENOL.for:292-315`. Format 3100,
`(A6,1X,A16,1X,9(1X,F5.1),2(1X,F5.2))`, puts `PSTM` in columns 80-84 and `PEAR` in columns
86-90. The optional `TSEN` and `CDAY` are then read from those same columns, not from the
columns under their headers:

- `TSEN` is read from columns 80-84 with `F5.0`. The field holds `PSTM`, so `TSEN` takes
  the value of `PSTM` (0.75, 0.10, 0.50 or 0.40), never the default of 6.0.
- `CDAY` is read from columns 86-90 with `I5`. The field holds `PEAR`, ` 0.15`, which is not
  an integer. The code sets `CDAY = 15` and still calls `ERROR('PHENOL',2,FILEE,LNUM)`,
  which stops the run. The integer-read error on the console comes from `ERROR.for` itself
  and is secondary.

The `develop` and `master` branches of `DSSAT/dssat-csm-os` had the same read and the same
ecotype file on 2026-12-18, so no newer DSSAT gives a stock reference either.

### The corrected file

The correction is the smallest one that lets the read succeed: in the four ecotype lines of
`MZIXM048.ECO` (`IB0001` to `IB0004`, lines 27 to 30), columns 86-90 hold the integer 15,
right-aligned (`   15`), in place of ` 0.15`. Nothing else in the file and no other
genotype file changes:

```bash
awk '/^IB000/{ $0 = sprintf("%-85s%5d", substr($0, 1, 85), 15) } { print }' \
    MZIXM048.ECO > corrected/MZIXM048.ECO
```

It changes no coefficient that the stock code computes before it stops. A standalone
gfortran program with the `READ` statements of `MZ_IX_PHENOL` gives, for each ecotype:

| File      | `PSTM`             | `PEAR` | `TSEN`      | `CDAY`                                   |
| --------- | ------------------ | ------ | ----------- | ---------------------------------------- |
| Stock     | 0.75/0.10/0.50/0.40 | 0.15  | = `PSTM`    | Read error: set to 15, then `ERROR` stops |
| Corrected | 0.75/0.10/0.50/0.40 | 0.15  | = `PSTM`    | 15                                       |

`PEAR` keeps its value only because `F5.2` reads a field without a decimal point with two
implied decimals: 15 is read as 0.15. Any other `CDAY` in those columns would change
`PEAR`, so 15 is the only value this correction allows.

With that file mounted over the image's genotype folder, 11 of the 12 experiments finish,
all of their 67 treatments (run on 2026-12-18): `BRPI0202` 8, `EBPL8501` 4, `FLSC8101` 2,
`GAGR0201` 6, `IBWA8301` 6, `IUAF9901` 4, `IUAF9902` 7, `IUAF9903` 7, `SIAZ9501` 8,
`SIAZ9601` 9 and `UFGA8201` 6. `GHWA0401` still stops in `IPSIM` on phosphorus.

### Rules for the port

- Keep the stock failures as regression cases. With the distributed `MZIXM048.ECO`,
  cropsimpy stops where DSSAT-CSM stops, with its message. It does not apply the defaults
  and go on.
- Every reference that validates growth or yield is run with the corrected file. Keep it
  in the repository as `MZIXM048.ECO` in a folder of its own, apart from the stock inputs
  (for example `tests/data/inputs/mzixm_corrected/`), and list it in `NOTICE` as a modified
  DSSAT file. Record in `tests/data/README.md` what was changed, why, the command above and
  the command of each run.
- The outputs of those runs are not outputs of an unmodified DSSAT-CSM. Say so wherever
  they are described: the tests, `tests/data/README.md`, the package docstring and
  `README.md`.
- Before comparing yields, confirm the four effective coefficients (`PSTM`, `PEAR`,
  `TSEN`, `CDAY`) of every ecotype in an instrumented Fortran run. The table above comes
  from a standalone read, not from DSSAT itself.
- Reproduce the column overlap: `TSEN` and `CDAY` come from the fields of `PSTM` and
  `PEAR`. Do not read them from the columns under their headers.
- Tell the user of the package what happens with a stock IXIM ecotype file and how the
  corrected one differs (package docstring).

Still open: whether to report the defect to the DSSAT developers. It does not hold up the
port.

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
  TAIRHR` and `AMTRH`. `cropsimpy.weather.weathr` computes the others for SPAM; check they
  are filled on every day of a MZIXM run, not only when `MEPHO = L`.

  `AMTRH` is not available. `HMET` exports it as an hourly array (`HMET.for:43-101`), but in
  cropsimpy it is a local scalar inside `fracd` (`weather/weathr.py`) and inside the REAL
  path (`weather/_real.py`), and the weather object does not carry it. IXIM needs the
  series: `MZ_IX_PHOTSYNT.for:365-388` computes the leaf rolling factor `FROLL` from
  `AMTRH(H)` and `TURFAC`, and `FROLL` changes the radiation that the canopy absorbs. Add
  the hourly series to both weather paths, with what `FRACD` leaves in it for the hours
  without sun. Compare `AMTRH` and `FROLL` hour by hour with a Fortran trace of a
  water-stressed day of a run with `MEPHO = C`. A potential-production test cannot show an
  error here, because `FROLL` is 1 without water stress.

## Inputs

### Genotype files (`dssat-csm-os/Data/Genotype/MZIXM048.*`, `Data/Pest/MZIXM048.PST`)

- **CUL**: `P1 P2 P5 G2 G3 PHINT AX ALL`, read by `IPVAR` with format 800,
  `(A6,1X,A16,7X,A6,21F6.0)`: fixed columns, so a blank cell reads as 0. 117 of the 134
  cultivars leave `AX` and `ALL` blank (among those the examples use, `IB0035` and
  `IB0171` give both). `IPVAR.for:254-260` then computes
  `LFN = 1.4*P1/(0.5*PHINT) + 10.55 - 0.0216*P1`, and `LFN` is an `INTEGER`
  (`COMGEN.blk:13`): the REAL expression is truncated on assignment, before `AX` is
  computed from it. Then `AX = 1000*EXP(-1.17 + 0.047*LFN)` if `AX` is zero, and
  `LX = 1.1138*AX` if `LX` is zero (the column is `ALL`, the variable is `LX`). The two are
  filled independently, so a row may give only one of them. Keeping `LFN` as a float through
  the exponential gives other defaults.

  Put these defaults where DSSAT computes them. `optempy2k` writes them to the run's input
  file with format 1801, `AX` and `LX` as `F6.1` and `LFN` as `I4`, and `MZ_IX_GROSUB` reads
  them back from there (`8F6.0,I4`): the model sees `AX` and `LX` rounded to one decimal.
  `Cultivar.from_cul` splits on blanks today: for the rows without `AX` and `ALL` it returns
  the six other coefficients, which is right only because no row of the file leaves just
  one of the two blank. Read MZIXM rows by column, as format 800 does.

  Tests: a cultivar whose `LFN` expression has a fractional part (truncated, not rounded), a
  row with only `AX`, a row with only `ALL`, and for each the `F6.1` and `I4` fields that
  DSSAT writes to `DSSAT48.INP`.
- **ECO**: `TBASE TOPT ROPT P20 DJTI GDDE DSGFT RUE KCAN PSTM PEAR TSEN CDAY`, read by
  `MZ_IX_PHENOL` with format 3100, `(A6,1X,A16,1X,9(1X,F5.1),2(1X,F5.2))`. No ozone
  columns and no `DFAULT` entry. The four ecotypes, `IB0001` to `IB0004`, leave the columns
  under the `TSEN` and `CDAY` headers blank, but `MZ_IX_PHENOL` does not read those columns:
  it reads `TSEN` from columns 80-84 and `CDAY` from columns 86-90, which hold `PSTM` and
  `PEAR`. With the distributed file that stops the run (see the reference section above).
  `Ecotype.from_eco` reads the first eleven values and leaves the two blank ones out; the
  model must take `TSEN` and `CDAY` from the text of the line, as the Fortran does.
- **SPE**: the MZCER sections plus `ASMAX`, `XC`, `CANH` (photosynthesis), `*LEAF AREA
  PARAMETERS` (`A3 A4 AK`, `YK YLL`, `SLAX SLAMX SLAMN`), `*KERNEL NUMBER PARAMETERS`
  (`ASGDD BSGDD`), `*RESPIRATION PARAMETERS` (`RES30C R30C2`) and a composition table
  (`PCAR*`, `PPRO*`, `PLIP*`, `PLIG*`, `POA*`, `PMIN*` for leaf, stem, root, ear and seed).
  These lines put the numbers first and the names last, so `_read_spe_ceres` cannot read
  them: read them by position, with the formats of the `READ` statements in each IX
  routine. `RGFIL` differs from MZCER. The phosphorus section differs too (the last line is
  `FracPUptake`, not `ROOTRAD`): check which `P_Ceres` reads and how.
- **PST**: `MZIXM048.PST`, for the pest coupling (`DISES = Y`). The pest code merged in
  PR 13 names the model itself: `crops/mzcer/pest.py` calls
  `pest_file("MZ", "MZCER", ...)`, so an IXIM run would take the CERES table. Pass the
  resolved model of the run into the shared pest code. Package `MZIXM048.PST` as runtime
  data in `src/cropsimpy/data/`, beside `MZCER048.PST`: a copy in the test inputs alone
  leaves an installed cropsimpy without it. Test the lookup with local `MZCER` and `MZIXM`
  tables that differ, so that taking the wrong one cannot pass.
- Copy the CUL, ECO and SPE files to `tests/data/inputs/` and list all four in `NOTICE`.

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
- Phosphorus and potassium: `IPSIM.for:899-989` enables phosphorus only for `CRGRO`,
  `MZCER` and `SGCER`, and potassium only for `MZCER` and `RICER`. With `MZIXM`, DSSAT stops
  in `IPSIM` with "Phosphorus model not enabled for this crop" (error 6, `GHWA0401`) or
  "Potassium model not enabled for this crop" (error 7, `UFGA8201` with `POTAS = Y`). Both
  were run on 2026-12-18. `_P_MODELS` and `_K_MODELS` in `core/simulation.py` already hold
  those lists: keep `MZIXM` out of both, and test that it stops with the same messages.

## Phases and order of work

Each phase ends with its reference runs passing at printed precision. Translate in the
order of the Fortran statements and keep the Fortran names in lowercase, 1-based arrays,
`f` (REAL) at every operation, loops instead of `sum()`.

1. **Inputs and selection.** Genotype readers and defaults, `model` argument, model checks
   and headers. `MZIXM` runs raise `NotImplementedError("MZIXM growth")` until phase 2.
   Tests: reading every entry of the four files; the run's input values (`AX`, `LX`, `LFN`)
   against those DSSAT writes to `DSSAT48.INP`/`INH` (generate them with the reference image).
   This phase also brings the stock failures as regression cases, each with the console and
   `ERROR.OUT` text of DSSAT: the ecotype stop of the eleven experiments, and the four
   outcomes of `GHWA0401` and the potassium stop listed after phase 7. They need no growth
   code. The phase also adds the corrected ecotype file of the reference section to the
   repository.

Phases 2 to 6 compare with DSSAT-CSM run with the corrected ecotype file (the reference
section).

2. **Potential production** (`WATER = N`, `NITRO = N`): `MZ_IX_PHENOL`, `MZ_IX_LEAFAREA`,
   `MZ_IX_PHOTSYNT` with `RADABS`, `PLANTG`, `RESPIR`, `MZ_IX_KNUMBER` and the growth of
   `MZ_IX_GROSUB`. References: the potential set used for MZCER (`UFGA8201` 1,
   `IBWA8301` 4, `SIAZ9501` 1).
3. **Water**: the water stress paths of the IX routines with SPAM. References: the MZCER
   water set (`UFGA8201` 1 and 4, `SIAZ9501` 3, `BRPI0202` 1).
4. **Nitrogen**: `MZ_IX_NUPTAK`, the N paths of `MZ_IX_GROSUB` with `MZ_NFACTO`.
   References: `UFGA8201` 1 to 4, `SIAZ9501` 1, `IUAF9901` 4.
5. **Everything else the examples use**: every treatment of the 12 maize experiments,
   whole-experiment runs (`A` mode, saved variables carried between runs), pests and damage
   (`IUAF9902`, `IUAF9903` with `MZIXM048.PST`), CENTURY and fallow (`EBPL8501`), growth
   chambers (`GAGR0201`), the evapotranspiration methods and mulch variants already used
   for MZCER, crop failures (cold, water stress, harvest before maturity), automatic
   planting and harvest, and `MEPHO = L` if DSSAT accepts it for IXIM.
6. **Reports**: `PlantGro.OUT`, `PlantN.OUT`, `Summary.OUT`, `OVERVIEW.OUT`,
   `Evaluate.OUT`, `Pest.OUT`, the CSV outputs, and messages and warnings in `WARNING.OUT`.
   No `PlantP.OUT` is expected, since no IXIM run has phosphorus on: confirm that DSSAT
   writes none.
7. **Documentation, IDE and Cropy** (below).

### `GHWA0401`, phosphorus and potassium: expected stops

`GHWA0401.MZX` has `PHOSP = Y` and cultivar `GH0010`, which is not in `MZIXM048.CUL`. DSSAT
checks them in this order (runs of 2026-12-18 with `MZIXM048` and the stock genotype files):

| Variant of `GHWA0401.MZX`             | DSSAT stops in | Message                                       |
| ------------------------------------- | -------------- | --------------------------------------------- |
| Original                              | `IPSIM`        | "Phosphorus model not enabled for this crop"  |
| Cultivar `GH0010` changed to `IB0035` | `IPSIM`        | The same: phosphorus is checked first         |
| `PHOSP = N`, cultivar `GH0010`        | `IPVAR`        | "Error in Cultivar entry", `MZIXM048.CUL`     |
| `PHOSP = N` and cultivar `IB0035`     | `MZ_IX_PHENOL` | The ecotype stop of the reference section     |

Each row is its own expected outcome, and so is `UFGA8201` with `POTAS = Y` (`IPSIM`,
"Potassium model not enabled for this crop"). A cultivar that exists does not give a
phosphorus reference: there is none for IXIM. The phosphorus code inside the IXIM routines
(`P_Ceres` called from `MZ_IX_GROSUB`, the phosphorus section of the SPE) is still
translated as the Fortran has it, but no run reaches it with phosphorus on. Keep any test
that calls it directly apart from the tests of what a run does.

## Reference runs

With the genotype files of the image, this command gives only the stock failures of the
reference section. A run that is meant to finish also mounts a genotype folder that holds
the corrected `MZIXM048.ECO` over the image's (`-v "$GENOTYPE:/opt/dssat/Genotype:ro"`).
That folder is a copy of `/opt/dssat/Genotype` from the image with that one file replaced.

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
  Both still fail on `main` at `5d712c7`. Accept the blank `AX` and `ALL` cells and show the
  defaults of `IPVAR`. For the ecotype, keep the blank cells under `TSEN` and `CDAY` blank
  and show no default: `MZ_IX_PHENOL` does not read those columns (the reference section).
  Test the round trip of both files, byte for byte when nothing is edited.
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

## Review of 2026-12-18

The review comments of PR 16 are worked into this plan: the ecotype read that stops the
stock model (the reference section), the order of the `GHWA0401` stops, the integer `LFN`,
the hourly `AMTRH` and the pest table. Reproduced in `dssat-csm-ref:4.8.6.4`: the twelve
stock runs, the four `GHWA0401` variants, `UFGA8201` with `POTAS = Y`, and all twelve
experiments with
15 in columns 86-90 of the ecotypes. The effective coefficients of that corrected file come
from a standalone gfortran read, not from an instrumented DSSAT. The `LFN`, `AMTRH` and pest
points were read from the Fortran and from cropsimpy on `main` (`5d712c7`), not run. The
macOS runs of the review were not repeated.

## Open questions to settle from the Fortran or DSSAT runs

- Does DSSAT accept `MEPHO = L` with IXIM, and does SPAM use IXIM's canopy?
- What happens with ozone in the weather file and with `DISES = O`? (`POTAS = Y` is
  settled: it stops in `IPSIM`.)
- Which `P_Ceres` reading applies to the IXIM SPE phosphorus section? No run uses it with
  phosphorus on, so this matters only for what is read at initialisation.
- Which hours does `FRACD` leave `AMTRH` untouched (it sets it only between sunrise and
  sunset), and what does `MZ_IX_PHOTSYNT` then read for them?
- Do the four effective ecotype coefficients of an instrumented DSSAT run agree with the
  standalone read of the reference section?
- Which IXIM saved variables carry between runs of a sequence or an `A`-mode experiment
  without being reset (reproduce them; do not fix them)?
