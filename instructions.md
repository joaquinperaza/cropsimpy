# cropsimpy — Shared Agent Instructions

This file is the **single source of truth** for every AI agent working on `cropsimpy`
(Astra/Codex, Fable, and Opus), whether invoked from Claude Code, Codex UI, or Antigravity.

Python port of the DSSAT Cropping System Model (DSSAT-CSM,
https://github.com/DSSAT/dssat-csm-os, BSD 3-Clause). Authors: Joaquín Peraza and Gonzalo Rizzo.
Reference version: **DSSAT-CSM v4.8.6.4** (`25c93b9`) and **dssat-csm-data v4.8.6.0** (`6f83f1f`).

Read `README.md` for what works today and `agents_planning.md` (generated from
`orchestration/state.json`) for current tasks, PR links, reviews, dependencies, and overlaps.

---

## 0. Mandatory Execution Rule: Docker Only (No System Python)

- **Never use host/system Python** (`python`, `python3`, `pip`, `pytest`, `ruff`, or global venvs)
  for tests, linting, validation, scripts, or `orchestration/board.py`.
- **All Python runs inside Docker** using the `dev` profile service (`Dockerfile.dev` +
  `compose.yaml`):
  ```bash
  docker compose --profile dev build dev
  docker compose --profile dev run --rm dev python -m pip install --no-build-isolation --no-deps -e .
  docker compose --profile dev run --rm dev pytest
  docker compose --profile dev run --rm dev env CROPSIMPY_DISABLE_NATIVE=1 pytest
  docker compose --profile dev run --rm dev ruff check
  docker compose --profile dev run --rm dev ruff format --check
  docker compose --profile dev run --rm dev python orchestration/board.py check
  ```
- **All DSSAT Fortran validation runs inside Docker** (`dssat-csm-ref:4.8.6.4`) on
  `jperaza@192.168.0.174`.
- If a workstation does not have Docker installed locally, run the Docker commands on
  `jperaza@192.168.0.174` over SSH (or via a configured Docker context). Do **not** fall back
  to system Python.
- `git` and `gh` CLI may run directly on the host.

---

## 1. Multi-Agent Orchestration & Roles

Three models collaborate on this repository:

| Key | Model | Typical Tool | Cross-Model Reviewer Rule |
| --- | --- | --- | --- |
| `astra` | Astra (Codex) | Codex UI | Must request review from **`fable`** |
| `fable` | Fable (Claude) | Claude Code | Must request review from **`astra`** |
| `opus` | Opus (Claude) | Claude Code | Must request review from **`fable`** or **`astra`** (pick the less loaded reviewer) |

### Ownership & Merge Rules

- **No self-reviews.** An agent may never review, approve, or clear its own PR.
- **Owner merges only.** Agents may open PRs, comment, request changes, refuse a PR, approve with
  fixes, or give full approval. **Only the project owner merges PRs into `main`.**
- **Work in isolated branches/clones.** Never touch another agent's branch or local checkout.
- **One task = one complete model or complete system.** Never open a PR for a partial slice (e.g.,
  "sorghum yield and biomass only" without nutrients, roots, emissions, pests, run modes, or
  secondary output files).
- **Working plans stay out of `main`.** `PLAN-*.md` files guide branch work during `planning` /
  `plan_review` / `in_progress`, and **must be deleted before final approval/merge**. Whatever
  remains true goes into docstrings, `README.md`, and `tests/data/README.md`.

### Task Lifecycle & PR Statuses

Every task in `orchestration/state.json` uses one of these statuses:

| Status | Meaning | Required Before Entering |
| --- | --- | --- |
| `backlog` | Proposed full-scope task, unclaimed | Complete model/system scope written down |
| `planning` | Claimed; writing `PLAN-*.md` and running exploratory Fortran references | Dependencies satisfied or explicitly coordinated |
| `plan_review` | Plan PR open on GitHub, awaiting cross-model review before coding | `pr_number`, `pr_url`, reviewer assigned, plan PR comment posted |
| `in_progress` | Plan reviewed (or shared refactor), implementing & validating | Branch cut cleanly from latest `main` |
| `pr_open` | Full implementation PR open, ready for cross-model review | All DoD checks met, `pr_number`, `pr_url`, local + Fortran validation passed |
| `changes_requested` | Reviewer found bugs, missing modules, failed parity, or conflicts | GitHub PR review comment posted with concrete repros/file:line |
| `reviewer_refused` | Reviewer rejected the PR (partial port, loosened tolerance, wrong design) | GitHub PR review comment explaining why it cannot be merged |
| `approved_with_fixes` | Approved pending minor non-blocking fixes (docs, cleanup, comments) | GitHub PR review comment listing the minor follow-ups |
| `approved` | Full cross-model approval; waiting for project owner to merge | Full DoD complete, `PLAN-*.md` removed, GitHub PR approval comment posted |
| `merged` | Merged into `main` by the project owner | Merge commit landed on `main` |
| `blocked` | Waiting on dependency, shared refactor, or owner decision | Blocker clearly documented in `notes` |

### Step-by-Step Workflow (When You Receive This Prompt)

1. **Sync context**:
   - Pull latest `main` and check `agents_planning.md` + `orchestration/state.json`.
   - Run `docker compose --profile dev run --rm dev python orchestration/board.py check` (and use
     `gh pr list` / `sync-gh` where `gh` is available; `sync-gh` invokes `gh` CLI, so if the `dev`
     container lacks `gh`, update `orchestration/state.json` using the `gh` output from the host
     and re-render inside Docker).
   - Open `orchestration/dashboard.html` in a browser (optional) to inspect the board visually.
2. **Pick the highest-priority actionable work** for your model:
   - **Priority 1 — Address review feedback on your own PR** (`changes_requested`,
     `approved_with_fixes`, or `reviewer_refused`).
   - **Priority 2 — Review a PR assigned to your model** (`plan_review` or `pr_open`) using real
     GitHub comments (`gh pr review` / `gh pr comment`).
   - **Priority 3 — Continue an `in_progress` or `planning` task** you already own.
   - **Priority 4 — Claim the highest-priority unblocked task** from `backlog` (or coordinate a
     shared prerequisite refactor before starting parallel crop branches).
   - **If backlog is running low**, propose new **full-model / full-system** tasks using
     `docker compose --profile dev run --rm dev python orchestration/board.py add-task ...`. Never
     propose partial crop slices.
3. **Update the board immediately when claiming or changing status** (use `board.py` inside
   Docker; never hand-edit `agents_planning.md` or `orchestration/dashboard.html`):
   ```bash
   docker compose --profile dev run --rm dev python orchestration/board.py claim <task-id> \
     --model <astra|fable|opus> --branch <branch>
   docker compose --profile dev run --rm dev python orchestration/board.py set-status <task-id> \
     --status <status> --model <model> \
     --pr-number <N> --pr-url https://github.com/joaquinperaza/cropsimpy/pull/<N> \
     --note "Short status update"
   ```
   Run `docker compose --profile dev run --rm dev python orchestration/board.py render` whenever
   you edit `orchestration/state.json` directly (e.g., checking off `scope_checklist` items or
   updating `validation` counts). Commands in `board.py` automatically re-render both
   `agents_planning.md` and `orchestration/dashboard.html`.
4. **Always coordinate shared files BEFORE moving code**.
   Before modifying any shared module, check the **Overlap Matrix** in `agents_planning.md`:
   - `src/cropsimpy/crops/plant.py` and `src/cropsimpy/crops/codes.py`
   - `src/cropsimpy/core/simulation.py`, `core/outputs.py`, `core/session.py`
   - `src/cropsimpy/crops/mzcer/*` / any shared `crops/ceres` extraction
   - `src/cropsimpy/io/genotype.py`, `src/cropsimpy/io/genotype_table.py`, `io/csvout.py`
   - `src/cropsimpy/crops/opstress.py`, `opview.py`, `spam/spam.py`
   - `website/ide/cultivar-coefficients.js` and `website/runtime/webrun_inputs.py`
   Land shared refactors in one small prerequisite PR (or agree on one owner) before parallel
   branches touch the same files.

---

## 2. GitHub PR & Review Comment Protocol (Mandatory)

**Every feature/task tracked in the system must carry its real GitHub PR link.**
**Every review, refusal, fix request, approval, or resolution must be posted as a GitHub PR
comment and recorded in `orchestration/state.json` with the comment URL.**

### Creating / Linking a PR

```bash
gh pr create --repo joaquinperaza/cropsimpy --base main --head <branch> \
  --title "<concise English title>" --body "<summary, validation proof, checklist>"
docker compose --profile dev run --rm dev python orchestration/board.py set-status <task-id> \
  --status <plan_review|pr_open> --model <model> --pr-number <N> --pr-url <url> \
  --note "Opened PR for <reviewer> review"
```

### Posting a Review Comment

Note: Because all models may commit under the same GitHub account, GitHub may block
`--approve` / `--request-changes` on your own account's PR. Always include the explicit
machine-readable header tag in the review body so status is unambiguous even when posted via
`gh pr review --comment` or `gh pr comment`:

```markdown
[REVIEW: <astra|fable|opus>] Status: <approved|approved_with_fixes|changes_requested|reviewer_refused>
Task: <task-id>
Author: <author-model>

### Summary
<What was verified: Fortran runs, Python tests, native & portable engines, shared files.>

### Findings
- [BLOCKING|MINOR|INFO] <file:line or DSSAT run/day/variable> — <concrete issue & fix>

### Checklist Verification
- [x] Full Fortran routine parity (no deferred modules / stray `NotImplementedError`)
- [x] All outputs match DSSAT-CSM v4.8.6.4 (daily, summary, balances, nutrients, roots, emissions, pests, events, CSV, messages)
- [x] Native and portable (`CROPSIMPY_DISABLE_NATIVE=1`) engines match
- [x] Multi-run sessions / sequences / forecasts checked (`SAVE`d state isolation)
- [x] No loosened tolerances in `tests/conftest.py`
- [x] Shared-file overlap checked against open PRs
- [x] Docs / Web IDE / Cropy / examples updated (or justified as N/A for this PR)
- [x] Working `PLAN-*.md` deleted before final approval (or kept only while in `plan_review`)
```

After posting the GitHub comment, record it on the board immediately with its exact URL:

```bash
docker compose --profile dev run --rm dev python orchestration/board.py review <task-id> \
  --model <astra|fable|opus> \
  --status <approved|approved_with_fixes|changes_requested|reviewer_refused> \
  --github-url <comment-or-review-url> \
  --summary "One-line summary of the review outcome"
```

When an author resolves review items, reply on the GitHub PR (`gh pr comment <N> --body ...`)
listing which commit fixed each finding, and update the task back to `pr_open` or `plan_review`
via `board.py set-status`.

---

## 3. Hard Definition of Done (No Partial PRs)

A **crop model port** (or full-feature task) may only enter `pr_open` / `approved` when **all**
applicable items are complete:

1. **Complete Fortran scope**: Every routine and branch of the DSSAT-CSM module is translated.
   Do **not** leave `NotImplementedError` on any supported model path, and do **not** split off
   nutrients, pests/diseases, emissions, roots, or secondary output files into "follow-up PRs".
2. **All variables match DSSAT-CSM v4.8.6.4**: Not just yield and biomass — **every** variable
   and **every** output file DSSAT writes for that model (plant growth, roots/RLV/depth, N/P/K
   uptake & balances, water balance, soil C/SOM, GHG/N2O/NO/CH4 emissions, pests/diseases,
   `MgmtEvent.OUT`, `OVERVIEW.OUT`, `Evaluate.OUT`, `EnvSum.OUT`, `Summary.OUT`, `WARNING.OUT`,
   `INFO.OUT`, and CSV equivalents with `FMOPT = C`).
3. **All run modes & options**: Potential production, water, nitrogen, phosphorus (where DSSAT
   supports it), pests/diseases, management options, planting/harvest rules, automatic switches,
   single runs, multi-treatment sessions (mode `A`/`C`), seasonal runs (`SNX`), crop sequences
   (`SQX`), and forecasts (`FCX`).
4. **Both execution engines match**: Default (with `native/_cast.c` if built) AND portable Python
   (`CROPSIMPY_DISABLE_NATIVE=1`).
5. **No regressions anywhere**: Full relevant pytest suite + `ruff check` + `ruff format --check`
   pass; existing validated crops (wheat/barley `CSCER`, maize `MZCER`, all `CRGRO` crops, pests,
   phosphorus, rotations) remain exact.
6. **Docs / Web IDE / Desktop IDE / Cropy / Examples (when applicable)**:
   - Always update module docstrings, `README.md`, `tests/data/README.md`, and `NOTICE` (for any
     copied DSSAT file).
   - For user-facing crops/features, wire up the SDK, CLI, Web IDE (including Cultivar Editor
     selectors), desktop IDE, and Cropy index.
   - Add live `pyrun` docstring examples and `website/ide/examples/*.py` when appropriate for the
     PR (some refactors or internal PRs do not need new IDE examples — state explicitly in the PR
     description whether docs/IDE examples were added or why they are N/A).
   - If you touch `website/` or docs examples, ensure the Docker docs build passes (`docker compose
     up -d --build docs` runs every example under Pyodide and fails if one fails).
7. **Clean merge state**: Working `PLAN-*.md` file is deleted before final `approved` status.

---

## 4. Lessons Learned — Do Not Repeat Past Errors

These rules come directly from real failures and PR reviews (#11–#19) in `cropsimpy`:

1. **No partial-module PRs**: Previously, models finished yield/biomass while missing pest files,
   phosphorus coupling, secondary outputs, or `OVERVIEW.OUT` stress records. Treat the entire
   DSSAT module as one unit of work.
2. **Coordinate shared extraction names early**: PR #18 (`PLAN-SORGHUM.md`) planned a
   `crops/ceres/` package while PR #19 (`PLAN-RICE.md`) planned `crops/ceres.py` — the same
   import name! Always check open PRs and agree on **one** shared layout and extract once.
3. **Avoid Cultivar Editor selector collisions**: Both `RICER048.CUL` and `SGCER048.CUL` contain
   `P2R`. Selectors in the Cultivar Editor must be unambiguous (e.g., `TCLDP`/`TCLDF` for rice,
   `PANTH` for sorghum), and handle models without an ecotype file.
4. **Watch positional vs header-named genotype reads**: DSSAT Fortran often reads genotype files
   by fixed column position (`FORMAT`) rather than header names, and sometimes has bugs in the
   stock files (e.g. `MZIXM048.ECO` reads `TSEN` and `CDAY` from `PSTM`/`PEAR` columns). Share
   positional decoding via `src/cropsimpy/io/genotype_table.py`.
5. **Reproduce Fortran call-order lags — do not "fix" them**:
   - In `WHAPS`, `WH_GROSUB` computes `UH2O` in `INTEGR`, while SPAM's `XTRACT` reads it in the
     **next day's** `RATE` divided by 10 (mm → cm).
   - In `SGCER`, `OUTPUT` updates per-m² masses so `P_Ceres` sees the previous day's masses in
     `INTEGR`.
   Always check `LAND.for` / `PLANT.for` / `SPAM.for` execution order before translating.
6. **Hunt `SAVE`d state between runs immediately**: Single-treatment runs can pass while
   multi-treatment sessions (`mode A` vs `mode C`), seasonal runs, or sequences fail because
   DSSAT Fortran keeps `SAVE`d variables across runs. Test multi-run sessions early.
7. **Single precision (`REAL`) knife-edges matter**: Use `cropsimpy.core.fortran` helpers and
   local `single()` where Fortran rounds or truncates (`INT()`, `NINT()`, stage thresholds on
   `SUMDTT`, `TURFAC`, `RLV`). Never loosen `printed_tolerance` in `tests/conftest.py`.
8. **Sum with a loop, never `sum()`**: From Python 3.12+, `sum()` uses compensated summation,
   which diverges from Fortran and across Python versions.
9. **Check `DSSAT48.INP` and switch-handling boundaries**: Verify how `IPSIM.for` handles invalid
   or unsupported switches/models (e.g., `SMODEL` fallback warning `MODELN` vs `NotImplementedError`,
   `WHAPS`/`MZIXM` stopping on P/K, `CSCRP` disease crashes). Do not guess — run the Fortran
   reference container.
10. **Stock DSSAT crashes require explicit provenance**: Retain stock failures as regression
    tests. If the project owner approves a corrected input file (like `MZIXM048.ECO`), keep it
    separate from stock inputs and document its provenance in `tests/data/README.md` and the PR.
11. **Variable output widths**: Check exact column counts (e.g. `WHAPS` `PlantGro.OUT` prints
    `MIN(10, MAX(4, NLAYR))` root-density columns) and exact CSV headers/identifiers.
12. **Verify native & portable parity**: Never place model equations in `native/_cast.c`. Every
    native helper must have an exact Python equivalent, and tests must pass with
    `CROPSIMPY_DISABLE_NATIVE=1`.

---

## 5. DSSAT Fortran Validation via SSH Docker

All models validate against the **unmodified Fortran DSSAT-CSM v4.8.6.4** Docker image hosted
on the owner's SSH validation machine:

- **SSH host**: `jperaza@192.168.0.174`
- **Docker image**: `dssat-csm-ref:4.8.6.4`
- **Executable inside image**: `/opt/dssat/dscsm048`
- **Reference versions**: `dssat-csm-os` v4.8.6.4 (`25c93b9`), `dssat-csm-data` v4.8.6.0 (`6f83f1f`)

### Standard Run Pattern (on `jperaza@192.168.0.174`)

Connect over SSH (do not modify shared source checkouts or existing reference directories; always
use a fresh scratch directory per experiment):

```bash
ssh jperaza@192.168.0.174
# Locate the data checkout if unsure: ls ~/development /data
REFERENCE=$(mktemp -d)
mkdir "$REFERENCE/<EXP>"
cp "$DATA"/<Crop>/<EXP>.* "$REFERENCE/<EXP>/"
docker run --rm --network none --user "$(id -u):$(id -g)" \
    -v "$DATA:/data:ro" -v "$REFERENCE/<EXP>:/work" \
    dssat-csm-ref:4.8.6.4 /opt/dssat/dscsm048 <MODEL048> <MODE> "<EXP>.<EXT>"
```

### Mandatory Comparison Scope

- Run every distributed experiment and treatment, **plus** synthetic/option runs covering every
  switch (potential, water, N, P, pests/diseases, management, auto-planting/harvest, GHG/emissions,
  tillage, drains, water table, weather generator, `FMOPT = C` CSV, `SNX`/`SQX`/`FCX`, modes `A`/`C`).
- Compare **every day, every column, and every output file** at the precision DSSAT prints
  (`tests/conftest.py`). Never compare only yield and biomass.
- Specifically verify:
  - Growth & development (dates, stages, LAI, biomass, yield, components)
  - Roots (depth, mass, length density `RLV` per layer, senescence)
  - Water (runoff, drainage, ET, soil water per layer, water table, flood depth, `UH2O`)
  - Nutrients (plant & soil N, P, K pools, uptake, fixation, leaching, mineralization, balances)
  - Carbon & organic matter (`SOMLIT*.OUT`, `SoilOrg.OUT`, `SoilCBal*.OUT`)
  - Emissions / GHG (`GHG.OUT` N2O/NO, `Methane.OUT` CH4)
  - Pests & diseases (`Pest.OUT`, concurrent damage, coupling points)
  - Reports & diagnostics (`Summary.OUT`, `OVERVIEW.OUT`, `Evaluate.OUT`, `EnvSum.OUT`,
    `MgmtEvent.OUT`, `WARNING.OUT`, `INFO.OUT`, `OUTPUT.LST`, CSVs)
- Record exact provenance, regeneration commands, and any unavoidable REAL-vs-double print ties
  (by run, day, and variable) in `tests/data/README.md`.
- Do **not** loosen tolerances in `tests/conftest.py`. Find the first day and variable where
  outputs diverge — that pinpoints the bug.

---

## 6. Technical & Repository Conventions

- **Port, not wrapper**: Never invoke the DSSAT executable from `cropsimpy`.
- **Equations live in Python**: `native/_cast.c` only speeds up shared numeric helpers and the
  two duplicated soil formulas (CENTURY nutrient flow & DayCent gas diffusivity — update both if
  changed). Keep `CROPSIMPY_DISABLE_NATIVE=1` exact.
- **Follow DSSAT-CSM structure**: Module boundaries per `README.md`; `DYNAMIC` phases via
  `cropsimpy.core.phases.Phase`.
- **Name the Fortran source**: Every translated module names its Fortran source file(s) in its
  module docstring.
- **Translate literally**: Lowercase Fortran variable names, original statement order, 1-based
  arrays (`X(20)` → list of length 21, index 0 unused). Reproduce DSSAT's quirks with a comment.
- **Missing values**: `-99` inside translated routines, `None` in data classes.
- **stdlib first & Python >= 3.11**: Zero required runtime dependencies for `cropsimpy`.
  (Note: `orchestration/board.py` stays Python 3.9+ compatible so it runs with macOS system Python.)
- **English only**: Code, comments, docstrings, documentation, PRs, and commit messages in English.
- **Copyright notices**: Add copied DSSAT files to `NOTICE`.
- **Data classes & formats**: Header codes in lowercase; `JsonMixin` (`to_json()`) + legacy
  exporters (e.g., `to_wth()`). Data classes in subject packages; parsers/writers in `cropsimpy.io`.
- **Docs & Web IDE**:
  - Zensical + mkdocstrings (`zensical.toml`) builds the API site from Google-style Markdown
    docstrings (no Sphinx roles; use `` `Name` `` or `[Name][pkg.mod.Name]`).
  - Field descriptions are end-of-line comments (`website/griffe_comments.py`).
  - Only `docs/index.md` and `docs/web-ide.md` are hand-written pages.
  - Web IDE (`website/ide/`) is static & self-hosted — no external CDNs, fonts, scripts, or styles.
  - Browser examples may use `numpy`, `pandas`, `matplotlib`, `scipy` (`PYTHON_PACKAGES` in
    `website/Dockerfile`); the `cropsimpy` package itself has zero required dependencies.
- **Local verification commands (Docker only — never system Python)**:
  ```bash
  docker compose --profile dev build dev
  docker compose --profile dev run --rm dev pytest
  docker compose --profile dev run --rm dev env CROPSIMPY_DISABLE_NATIVE=1 pytest
  docker compose --profile dev run --rm dev ruff check
  docker compose --profile dev run --rm dev ruff format --check
  docker compose --profile dev run --rm dev python orchestration/board.py check
  ```
