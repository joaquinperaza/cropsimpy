# cropsimpy

Python port of the DSSAT Cropping System Model (DSSAT-CSM,
https://github.com/DSSAT/dssat-csm-os, BSD 3-Clause). Authors: Joaquín Peraza and Gonzalo Rizzo.

`README.md` says what works today. The reference version is DSSAT-CSM **v4.8.6.4**: keep a
checkout of that tag next to this repository to read the Fortran.

## Rules

- **Port, not wrapper.** The model is written in Python and never calls the DSSAT executable.
- **Equations live in Python.** Every process can be changed by editing Python alone. The
  optional compiled extension (`native/_cast.c`) only speeds up what the Python code also
  does: rounding and arithmetic in single precision, sums, exponentials, powers and table
  interpolation. It also repeats two soil formulas, the nutrient flow of CENTURY and the gas
  diffusivity of DayCent: change those in both places. Do not add model equations to the
  extension, and keep every function in it paired with a Python equivalent that the portable
  wheel runs. `CROPSIMPY_DISABLE_NATIVE=1` makes Python the only engine.
- **Follow DSSAT-CSM's structure.** Respect its module boundaries (see the package table in
  `README.md`) and its `DYNAMIC` phase protocol (`cropsimpy.core.phases.Phase`).
- **Name the source.** Every translated module names the Fortran source file(s) it comes from in
  its docstring.
- **Validate against DSSAT-CSM.** Results are checked against the official DSSAT-CSM outputs.
  Reference outputs live in `tests/data/`.
- **stdlib first.** The package has no required dependencies. Reach for the standard library
  before proposing a new one.
- **Minimum Python is 3.11.** Code must run on it (`requires-python` and ruff's `target-version`
  in `pyproject.toml`).
- **English only.** Code, comments, docstrings, documentation and commit messages are in English.
- **Copyright notices.** `NOTICE` carries DSSAT-CSM's copyright notice and lists the files copied
  from it. Add to that list when you copy another DSSAT file into the repository.

## Translating Fortran

`src/cropsimpy/crops/cscer/` and `src/cropsimpy/crops/mzcer/` are the models to follow.

- **Translate literally.** The Fortran is the specification. Keep its variable names, in
  lowercase, and the order of its statements, so the Python can be read beside the original.
- **Keep Fortran's array indices** in translated routines: an array declared `X(20)` is a list of
  21 values whose index 0 is not used.
- **Reproduce DSSAT's quirks, do not fix them.** If the Fortran does something odd (a variable
  that is not reset, values rounded on their way between modules), do the same and say so in a
  comment. A "fix" makes the results differ from DSSAT's.
- **Do not approximate.** An option or branch that is not ported raises `NotImplementedError`.
- **-99 means missing** inside translated routines, as in DSSAT. In the data classes a missing
  value is `None`.
- **Fortran behaviours** that a result depends on (`NINT`, single precision, the rounding of a
  formatted `WRITE`, 1-based arrays) are in `cropsimpy.core.fortran`. Use those helpers.
- **Single precision.** DSSAT computes in single precision, cropsimpy in double. It matters at
  knife-edges: `INT()` of a value that is whole in DSSAT but a hair below in double, or a value
  DSSAT rounds between modules. Where a local `single()` reproduces DSSAT faithfully, use it and
  say why in a comment.
- **Add with a loop, not with `sum()`**, in translated numeric code. From Python 3.12 `sum()`
  compensates rounding errors, so its result differs between Python versions and from Fortran's.

## Validation

- A reference run is a folder under `tests/data/` with the experiment file that was run and the
  outputs DSSAT-CSM produced. `tests/data/README.md` records where every file comes from and how
  to regenerate the outputs.
- A validation test runs the same experiment in cropsimpy and compares every day and every
  column with the DSSAT output, at the precision DSSAT printed (`tests/conftest.py`).
- Do not loosen a tolerance to make a test pass. Find the day and the variable where the two
  first differ: that points at the bug.
- A difference that cannot be removed (single against double precision at a print tie) is listed
  in the test by run, day and variable, and explained in `tests/data/README.md`.

## Data model and file formats

- Legacy DSSAT files (FileX, `.WTH`, `.SOL`, `.CUL`, `.ECO`, `.SPE`, outputs) are read into
  classes: `.SOL` becomes `Soil(...)`, `.WTH` becomes `Weather(...)`, and so on.
- Field names are DSSAT's header codes in lowercase.
- Each class can export itself to JSON (`to_json()`, from `cropsimpy.io.serialization.JsonMixin`)
  and to its legacy format (for example `to_wth()`). JSON is the preferred format; the legacy
  formats exist to exchange files with DSSAT.
- The data classes live in the package of their subject (`cropsimpy.weather.Weather`); the code
  that reads and writes the legacy formats lives in `cropsimpy.io`.

## Documentation and Web IDE

The site, https://cropsimpy.agronomia.uy, comes from the docstrings: Zensical with mkdocstrings
generates the whole API reference (`zensical.toml`). `docs/index.md`, which includes parts of
`README.md`, and `docs/web-ide.md`, the guide to the Web IDE, are the only pages written by
hand. Keep it that way: document the package in the docstrings.
The Web IDE (`website/ide/`, served at `/ide/`) is a static app: Monaco as the editor, the
workspace in the browser's IndexedDB, and the same Python session as the documentation
(`website/runtime/session.mjs`, `webrun.py`). Its examples are `website/ide/examples/*.py`,
listed in `examples.json`.

- Docstrings are Markdown in Google style. Do not use Sphinx roles (``:class:`Name` ``): write
  `` `Name` `` or a cross-reference, `[Name][package.module.Name]`.
- The description of a data class field is the comment at the end of its line. The site
  collects those comments into a table (`website/griffe_comments.py`).
- A live example is a `pyrun` code block in a docstring. It runs in the reader's browser with
  the real package (Pyodide), so it must be complete: its own imports, input files taken from
  the example inputs that `website/Dockerfile` copies, results shown with `print` or plotted
  with matplotlib (`plt.show()`). Keep it short and fast, and make the thing a reader would
  change (a dose, a factor) a named value at the top. Its "Run on the Web IDE" button opens it
  in the IDE as `docs/<page>_<n>.py`, with its input file names changed to `data/<name>`.
- The browser can import numpy, pandas, matplotlib and scipy (`PYTHON_PACKAGES` in
  `website/Dockerfile`), served by the site itself. The package itself still depends on
  nothing: those are for examples and for the IDE.
- The site is a Docker image (`cropsimpy-docs`). Its build runs every example, of the
  documentation and of the IDE, with the browser's Python, and fails if one fails:
  `docker compose up -d --build docs` serves it on `127.0.0.1:8101`.
- The site loads nothing from other sites: Python, the editor and the example files are served
  from the image. Do not add a font, script or style from a CDN. The one exception is what the
  user asks for: a `%pip install` line in their code installs packages with micropip from PyPI
  and from Pyodide's server, for that session only (`website/runtime/session.mjs`,
  `webrun.pip_install`). An import alone never downloads from another site.

## Scope and release

- First crops: wheat, barley, maize and soybean. Wheat and barley (one model, `CSCER`) and
  maize (`MZCER`) are validated in potential production, with the water balance and with the
  nitrogen balance. Soybean is next.
- Do not publish 0.0.1 until the examples and tests of the Fortran DSSAT-CSM have been migrated
  and cropsimpy's results compared with them.

## Commands

```bash
pip install -e ".[dev]"   # inside a virtual environment
pytest
ruff check
ruff format
```
