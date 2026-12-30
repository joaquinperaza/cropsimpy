---
exact_title: true
title: cropsimpy IDE for the web, macOS, Windows and Linux
description: Run cropsimpy in your browser or download the desktop IDE for macOS, Windows or Linux. Move Python scripts, crop data and results between editions with a workspace ZIP.
---

# cropsimpy IDE

Try a crop simulation in your browser, or download the latest desktop preview to run Python
locally. Both editions let you edit scripts, load DSSAT files and inspect the results.

<div class="ide-editions">
  <a class="ide-edition ide-edition--web" href="/ide/" target="_blank" rel="noopener">
    <strong>Open the Web IDE</strong>
    <span>In your browser · No installation</span>
  </a>
  <a class="ide-edition" href="https://github.com/joaquinperaza/cropsimpy/releases/download/desktop-preview/cropsimpy-ide-macos-arm64.dmg">
    <strong>Download for macOS</strong>
    <span>Apple silicon · ARM64 · DMG</span>
  </a>
  <a class="ide-edition" href="https://github.com/joaquinperaza/cropsimpy/releases/download/desktop-preview/cropsimpy-ide-windows-x64.exe">
    <strong>Download for Windows</strong>
    <span>64-bit Intel or AMD · EXE</span>
  </a>
  <a class="ide-edition" href="https://github.com/joaquinperaza/cropsimpy/releases/download/desktop-preview/cropsimpy-ide-linux-amd64.deb">
    <strong>Download for Linux</strong>
    <span>Ubuntu or Debian · AMD64 · DEB</span>
  </a>
</div>

For the installers that match the Python package release, see
[Desktop IDE 0.0.3](https://github.com/joaquinperaza/cropsimpy/releases/tag/v0.0.3).
The preview buttons above include newer IDE fixes.

**These installers have no verified publisher signature.** macOS and Windows may
display a warning. You can compare your download with the
[SHA-256 checksums](https://github.com/joaquinperaza/cropsimpy/releases/download/desktop-preview/desktop-sha256.txt). Only run scripts you trust. Desktop Python can access local files
with your user account’s permissions.

## Which edition should I use?

**Web IDE** is a good starting point for examples and short experiments. Python runs in
your browser through Pyodide, and the browser keeps your files on this device. You can
share a workspace through Google Drive.

**Desktop IDE** runs your scripts in a separate native CPython 3.13 process. The app
includes cropsimpy, NumPy, pandas, SciPy, Matplotlib, Jedi and tqdm. You can run simulations
offline without a separate Python installation. Electron displays the editor. Use ZIP
files to exchange workspaces. Google Drive sharing is available in the Web IDE only.

### How long does a batch take in the browser?

Large batches can take several minutes. In a local Web IDE test in Chrome on one Mac,
72 rotations covering 3,744 seasons at La Estanzuela took about **4 minutes 40 seconds**
in sequence. A workspace written to split those rotations among eight browser workers
took **43 seconds** on the same Mac. The standard **Run** button does not automatically
parallelize a script. Both measurements include the plots. They describe one browser
test, and times will vary with your computer and workload.

## Install the desktop IDE

- **macOS with Apple silicon** — Open the DMG and drag cropsimpy IDE into Applications.
  The app uses an ad hoc signature and has not been notarized by Apple.
- **Windows x64** — Open the EXE installer and choose the installation folder.
- **Ubuntu or Debian on AMD64** — From your download folder, run
  `sudo apt install ./cropsimpy-ide-linux-amd64.deb`.

Open `main.py` and press **Run** to try the wheat simulation. To see which interpreter
runs your code, run this in a new Python file.

```python
import sys

print(sys.implementation.name, sys.version)
print(sys.platform, sys.executable)
```

On desktop, the executable path points to the bundled Python installation. In the
Web IDE, the platform is `emscripten`.

## Move a workspace between editions

1. In the original IDE, choose **File › Download the workspace (.zip)**.
2. In the other edition, choose **File › Import a workspace (.zip)…** and select the ZIP.
3. Back up any work you want to keep before replacing the current workspace. Open your
   Python script, check its input paths and press **Run**.

The ZIP carries your scripts, data and saved output files. Variables in a running Python
session stay behind. Both editions understand `%pip install`. Before moving to desktop,
replace browser-specific imports such as `micropip`, `js` and `pyodide` with local Python code.

## Using the editor

- **The bar on the left** opens **Files**, **Examples**, **Inputs**, **Help** and **About**.
- **Run** runs the file open in the editor. **Stop** interrupts it and may restart Python.
- In the **Web IDE**, **Share** saves a copy on your Google Drive and copies a link to the workspace.
- **The bottom panel** shows **Console**, **Plots** and **Tables**. It hides on Home,
  Inputs and forms. The IDE remembers whether you had it open in the text editor.

## Edit simulation inputs

Open **Inputs** and select a file under **Workspace inputs**, or start from sample
data. **New soil**, **New weather** and **New experiment** accept the suggested
DSSAT extension or `.json`. For an experiment, pick a crop first. The **Cultivar
Editor** offers cultivar (`.CUL`) and ecotype (`.ECO`) files for wheat, barley,
maize, soybean and canola. Choose a crop and file type, then click **New file**.

In a text tab, **Form** appears when the IDE recognizes a valid soil (`.SOL`),
weather (`.WTH`), experiment (FileX, such as `.WHX`), cultivar (`.CUL`), ecotype
(`.ECO`) or cropsimpy JSON file.
Edit soil layers, import daily weather or adjust planting, irrigation and fertilizer.
If treatments share a level, choose **Make a copy** to change it for just one treatment.

### Import weather from a CSV

In the Weather Editor, open **Import CSV or pasted rows** and choose a file or paste rows
from a spreadsheet. The file can have any columns, in any order, with notes or units above
the records. The editor suggests a DSSAT variable for each column, and a unit or date format.
Correct any of them, or choose **Do not import**. Pick **Other format…** to write a date
format such as `DD.MM.YYYY`. The separator, decimal sign, row of names and first record can be
changed too.

The preview shows the first days in DSSAT units, and lists missing days, values out of range
and units that the file does not name. A file with several readings a day becomes daily highs,
lows, totals and means. It needs the time of each reading, in the date or in a column of its
own. Without it, choose whether to keep the first row of each date or combine them. Mean
radiation is left empty on days whose readings do not cover the 24 hours. If numbers such as
`1,250` can be read in two ways, the import waits for you to choose the decimal sign. **Add and update days** keeps what the file does not have, so you can
bring in one variable at a time. **Replace all days** starts over. Nothing is written until
you click **Save**. Check the station code, coordinates and annual temperatures yourself:
the import does not change them.

**Save** checks the draft and updates the file. **Revert** discards unsaved edits.
**Text** saves and returns to the source, where you can edit fields the form omits.
DSSAT columns have fixed widths, so some values may need fewer digits.

The form and the simulation use the same genotype reader. You can also open
CROPGRO catalogs from your workspace. The form checks that the headings match
the positions DSSAT reads. For example, a five-character field after a skipped
space accepts `2.345`. Entering `12.345` there would lose the leading digit in
Fortran, so the editor rejects the edit. Comments and untouched cells keep
their original text.

The catalogs of DSSAT models that cropsimpy does not simulate yet open too:
CERES-Sorghum (`SGCER048`), CERES-Rice (`RICER048`, which has no ecotype file),
NWheat (`WHAPS048`) and IXIM (`MZIXM048`). The editor reads them by the positions
of each model and knows the model from the file name, or from the title line of
a renamed file. Some of their cells may be left empty, because the model has a
default for them; an empty cell is saved blank. The two optional photoperiod
cells of sorghum, `PBASE` and `PSAT`, can be filled independently. The alternate
photoperiod method requires both values. In IXIM the same five columns hold
`PEAR` and the integer `CDAY`. The editor preserves these columns when editing
other fields and rejects independent changes to `PEAR`.

### Compare and duplicate cultivars

Open a catalog such as `data/WHCER048.CUL`. Select a cultivar, then use
**Compare with** to see another entry from the same file. The editable column
shows the selected cultivar’s coefficients. The **Δ** column shows its value
minus the comparison value. Descriptions and units are those of the model that
reads the file: the same code can mean different things in two models (`G2` is
kernels per plant in maize and a grain weight in rice). Coefficients without a
description for that model keep their original codes.

**Duplicate** creates an independent copy in the same catalog and selects it
for editing. The original stays visible for comparison. Give the copy a unique
ID of up to six characters, edit its name and coefficients, then **Save**.
The same controls work for ecotypes. To use the new cultivar in a simulation,
select its ID in your experiment and load the edited catalog in your script.
Changing an ID here leaves other files unchanged.

## Ask Cropy

Open **Cropy** on the right. Leave **Agent** off for chat, or turn it on to
work with files. The information button beside **Cropy** opens **Cropy permissions
and privacy**. Close it to leave more room for the conversation.

- **Chat** answers questions without running Python or changing files on its own.
  Use **Include** to share selected text or a form record. Attach up to two other
  files with **+ Reference file…**. Check **Preview context** before sending.
  For a large table, select the rows you want to discuss.
- **Agent** can read and edit workspace files, copy examples, create inputs and
  run Python. In the Web IDE, it can also look up the installed cropsimpy API
  and sample a large CSV. Review the proposed script before each run and choose
  **Run once** or **Cancel**. Cancelling leaves any edits already saved in place.

**Paste an image in the Web IDE.** Click the message box and press ++ctrl+v++ (Mac ++cmd+v++) to
attach a screenshot, plot or photo. You can add up to three images. Check the
thumbnails and use **×** to remove an image before sending. For example, paste
a chart and ask “What do these axes mean?” or ask **Agent** to fix an error
shown in a screenshot. Sending an image by itself asks for an explanation.

The IDE resizes large images on your device and sends them to the selected model when you
press **Send**. Images stay out of the workspace and its ZIP. Paste an image
again if you want Cropy to inspect it in a later message.

To change an example, open its script and ask **Agent** to edit this file.
Cropy saves the change before running the script. Click a filename under
**Saved in workspace** to open it. If the task stops before saving anything,
the chat shows **No workspace files changed**.

For example, open a wheat experiment with two treatments and ask **Agent** to
“Run treatments 1 and 2, plot grain yield in kg/ha and save the results as a CSV.”
Check **Console**, **Plots** and **Tables** for the results. **Stop** interrupts
the task. Changes already made remain in the workspace.

**Use Agent only with trusted files.** Back up important work first. Python can
change files, and desktop scripts run with your computer account’s permissions.
Check inputs, units and results before using them for field decisions.

### Cropy in the Web IDE

The [Web IDE](https://cropsimpy.agronomia.uy/ide/) connects to the Cropy service
through Cloudflare. You can ask a question without an account or a personal API key.
Complete the Cloudflare Turnstile check if prompted. A verified session lasts
30 minutes. Your browser may ask you to verify again.

Cropy uses Google ADK to coordinate the conversation and sends requests to
Google Gemini. Routine tasks use Flash-Lite. For more complex analyses, such
as finding a threshold across a full historical series, Cropy can select Flash
for the task. API keys stay on the server. The IDE runs Python in your browser.

In **Agent**, Cropy can search the Python API that ships with your IDE.
Expand **Search SDK** in the chat to see the matching classes and functions.
**Inspect SDK** shows how to import a specific item, which arguments it
accepts and what it returns. Cropy can look up an example separately when
it helps with your request.

For a new analysis, Cropy checks the available inputs, plans the work and
saves a Python script. Review the code before each run. The IDE checks for
some incorrect field names and silently ignored errors. After execution,
Cropy compares the output with your request and can try to correct mistakes.
If Cropy cannot verify the result, inspect the saved file and the console.
Check the units, assumptions and results before making a management decision.

When you ask about a particular location or season, check the selected weather
station, dates, soil profile and cultivar. An experiment from another site may
supply a starting point for management settings. Adapting those settings
does not establish that the model has been calibrated for your site.
A weather file's first and last dates alone cannot establish daily coverage.

#### What Cropy receives and saves

Cropy receives your question, recent messages, pasted images and selected
excerpts. **Agent** can also send filenames, station coordinates and date ranges,
soil profile identifiers, experiment metadata, data samples, tool results and
errors. It can inspect a sample of a large CSV and use Python in your browser
to process the full file. Python can access the network.

Google may use free-tier Gemini requests and replies to improve its products.
Human reviewers may read them. Keep confidential information out of messages,
images and the files you share with Cropy.

For troubleshooting, the Cropy server keeps questions, answers, task outcomes
and tool names and statuses for up to 30 days. **New chat** starts a separate
conversation and leaves earlier records intact. The chat log excludes account
details, IP addresses, attachments, tool arguments and tool output. Details
you paste or that Cropy quotes in its reply can remain in the text. This
retention period applies to Cropy’s own chat log.

The server keeps an active task in memory for up to 20 minutes between steps.
On servers with shared SDK memory, Cropy can reuse API details across chats.
When a script fails, Cropy edits it and the next run succeeds, Cropy checks
the change against the public API for that version. For up to 90 days after
a successful repair, a related chat can receive the relevant import, field
or argument from the SDK reference. This shared memory excludes chat text,
code, file names, data and results. A successful run alone cannot establish
that the simulation makes agronomic sense.

#### Queue and limits

Each verified session can send **5 new questions per minute and 40 per hour**.
Across all sessions, Cropy accepts 60 new questions per minute. Tool calls
within a task do not count as new questions. An eleventh unrelated question
within an hour pauses only that session for one hour.

Cropy processes one request at a time. Up to 10 more requests can wait in
arrival order for up to 60 seconds. The chat shows your place in line.
**#1** means you are next. **Processing** means Cropy has started your turn.
Use **Stop** to leave the queue. If the queue is full or the wait expires,
try again in a moment. Each task has up to 210 seconds of model time across
all its steps. Waiting in the queue and running Python locally do not use that
budget. The service can also reach a shared provider quota. If Cropy asks
you to wait, try again after the indicated delay.

### Desktop previews with Gemini

On desktop, Agent can run Python without a separate prompt for each script.
The official desktop preview sends questions, recent chat and excerpts
directly to Google Gemini. Agent may also send file names, tool results and errors.
Google may use free-tier requests and replies to improve its products, and
human reviewers may read them.

Send a question to try the shared access included in the desktop preview. If
the IDE asks for a key, try again later or [get a Gemini API key](https://aistudio.google.com/apikey).
Paste it and select **Use key & send**. The app uses your operating system’s
key store when available. Otherwise, the key lasts for the current session.
Select **Forget key** to remove a saved key. The IDE keeps this key and chat
history out of workspace ZIPs.

A personal key uses your Google project’s quota. Check [Google’s terms](https://ai.google.dev/gemini-api/terms)
and [regional availability](https://ai.google.dev/gemini-api/docs/available-regions)
before using Gemini.

## Examples

The **Examples** page includes **CROPSIM and CERES wheat** for a comparison of Newton
wheat in Kansas and **CROPSIM barley in Syria** for water and nitrogen stress. Use the
`WHCRP048` or `BACRP048` genotype files with `model="CSCRP048"`. Check the treatment's
model field before comparing models. A valid FileX selection takes precedence over the
model argument.

The **Examples** page has scripts for wheat, barley, maize, soybean and canola. Explore a first
simulation, treatments, sowing dates, nitrogen and irrigation, weather scenarios, 26 seasons at La
Estanzuela (Uruguay), the calibration of a cultivar, the validation against observed data and
plots of the crop and the soil over the season. Opening one copies it to the `examples` folder
of your files: change it and run it as you like.

Select **Soybean** to explore the Evans cultivar at Morris, Minnesota, in 1985 (CLMO8501).
In **First simulation: soybean**, change `TREATMENT` from `1` (irrigated) to `2` (rainfed)
and press **Run** to see the growth curves. **Soybean nitrogen sources** compares nitrogen
fixation, uptake from soil and seed yield for both treatments. Plant density and row spacing
also differ between the two treatments. To compare simulated growth with field measurements,
set `CROP = "soybean"` in **Simulated against observed during the season**.

Select **Canola** and open **Canola response to nitrogen** to compare seed yield and
above-ground biomass at maturity for four treatments in West Nipissing, Ontario, in 2012
(NOTH1201). The plot includes the starter fertilizer of 4 kg N/ha, so the four totals are
4, 54, 104 and 154 kg N/ha.

Examples in the API reference have a **Run on the Web IDE** button. It opens the code
in the Web IDE, as a file in the `docs` folder, and runs it there.

## Files and local storage

The desktop app and each browser keep separate workspaces on your computer. Text edits are
saved automatically in the current workspace. **File › Download the workspace** saves
a local ZIP. **File › Import a workspace** replaces the current workspace with the files
in the ZIP. Opening a Google Drive link in the Web IDE does the same. The IDE adds no starter files when you reopen it.
If the ZIP contains its own `main.py` or `data/` files, the IDE keeps them as saved.

Choose **Backup ZIP & Open** to download your current files before replacing them, or
**Discard & Open** to continue without a backup. Press **Escape** or click outside the
dialog to keep the current workspace. To add files to it, use **Upload**.

- **Upload** your own files (weather, soil, cultivars, experiments, CSV) with the **Upload**
  button, or by dropping them on the list of files.
- **The starter workspace** includes a `data` folder with DSSAT experiments, weather, soils and
  cultivars, and the weather of La Estanzuela with 69 Uruguayan soil profiles.
  **File › Restore the example data** puts them back if you delete or change them.
- **The working folder** of the code is the root of your files: open a file by its path from
  there, such as `data/KSAS8101.WTH`. The files your code writes (to `output/`, for example)
  appear in the list.

### Convert a large weather CSV

In the Web IDE, use **Upload** or drop a CSV or TSV into the explorer. The
IDE links files of 8 MiB or more under `linked/` for the current session. Python can read the complete
file with `open("linked/observations.csv")`. The preview shows a short sample.
Select the original file again after a reload. Linked inputs stay out of ZIP backups
and Drive shares. Saved scripts and generated outputs are included.

Enable **Agent** and ask “Convert the linked file to WTH and cropsimpy JSON.
Save and run a script. Tell me how many stations and days it contains.”
Specify the units, time zone and whether rainfall is cumulative or per interval.
Cropy can inspect samples from the start and end of the file. Before selecting
**Run once**, check the column mapping, unit conversions and any network calls.
Python reads the full file locally. Samples and script output may reach Cropy.

The bundled `weather_stream.py` helper supports daily records and fixed local days
with 24 complete hourly intervals. Sort by station, date and hour. It checks for
missing or repeated intervals, converts units and reads each output back before
publishing the directory. Pick a new output directory for another run. To load
one JSON file, use `Weather.from_json("weather/ABCD2401.json")` after
`from cropsimpy.weather import Weather`.

## Share from the Web IDE through Google Drive

Review **all files** in the explorer first, including data and generated outputs. Remove
passwords, credentials and private data. **Anyone with the link can read the whole ZIP.**

1. Select **Share** or **File › Save & share link (Google Drive)…**. Enter a ZIP filename and
   a folder name, or keep the defaults `cropsimpy-workspace.zip` and `cropsimpy`. The IDE adds
   `.zip` if needed. Select **Save & share** and choose your Google account. The IDE reuses an
   accessible folder in My Drive or creates one. It grants link access only to the ZIP.
2. Paste the copied link wherever you want to share it. If the browser blocks clipboard
   access, copy the link from the dialog. Recipients can open it without a Google account.
3. Press **Share** again in the same tab to update the same link. You can rename the ZIP
   or change the folder and select **Update link**. Local saves alone do not change the
   shared ZIP. To stop sharing, restrict access to the ZIP in Drive or delete it.

When you open someone else's link and share your edits, the IDE creates a new file in
your Drive with its own link.

The IDE accepts shared ZIPs up to 50 MiB and 5,000 entries, with up to 100 MiB of extracted
data. If your organization blocks public links, the file stays in your Drive. Only share
data you have permission to distribute.

## Plots and tables

Figures made with matplotlib, or with the `.plot()` of pandas, appear in **Plots** when the
code calls `plt.show()` and when it ends. `display(table)` shows a pandas DataFrame, a list of
dictionaries (such as `result.daily`) or a dictionary in **Tables**, where it can be
downloaded as a CSV file. For a script that also runs in a regular Python terminal, use `print`.

## Install Python packages

Put the install command on its own line before the first import. In either IDE,
the package stays available across runs until Python restarts. Keep the command
in your script so the IDE can install it again in a new session.

```python
%pip install humanize
import humanize
print(humanize.intcomma(3744))
```

### Desktop IDE

The desktop IDE includes `tqdm==4.67.1`, so `from tqdm import tqdm`
works offline. Other packages install from PyPI into a temporary environment
separate from your system Python and workspace. To work offline, include a compatible
wheel and its dependencies in your ZIP. For example, if your workspace contains
the following wheel, run this line before importing the package.

```python
%pip install --no-index packages/humanize-4.12.3-py3-none-any.whl
```

Install only packages you trust. If you use multiprocessing in a script with
`%pip` or top-level `await`, put worker functions in a separate Python file and
import them in the script.

### Progress bars

The Web IDE (0.0.15+) and desktop IDE include `tqdm`. For a batch of simulations
or an analysis with several stages, wrap the iterable in `tqdm` so the console
shows how much work is complete. Cropy also uses this pattern when writing
multi-step scripts.

```python
from tqdm import tqdm

for treatment in tqdm(treatments, desc="Simulating treatments"):
    results.append(run_treatment(treatment))
```

Here `treatments`, `results` and `run_treatment` stand for your own list of
treatments, output list and simulation function. The console updates one line
as the loop runs. Use the default output stream or `file=sys.stdout`. A custom writer that calls
`print()` for every update adds a new line each time. In **About**, check the desktop
IDE version separately from the cropsimpy package version.

### Web IDE

Besides the standard library and cropsimpy, the code can import NumPy, pandas, Matplotlib,
SciPy and tqdm. A package is downloaded from this site the first time a file imports it, which takes a
few seconds.

- **What can be installed:** packages written only in Python, from PyPI, and the packages that
  Pyodide compiles for the browser, such as scikit-learn, statsmodels, xarray, sympy, shapely
  or geopandas. A package with compiled code that Pyodide does not provide cannot be
  installed.
- Reloading the browser tab also clears packages installed during the session.
- **From other sites.** The IDE downloads the extra packages you request from PyPI
  (pypi.org) and Pyodide's server (cdn.jsdelivr.net).
- The browser ignores pip options such as `-q`. For a standard Python script outside
  the IDE, use `python -m pip install` in a terminal and omit the `%pip` line.

## Download a file in the Web IDE

The code can download a file from a web address with `pyfetch` and save it among your files.
For example, the weather of La Estanzuela in 1970 from the DSSAT repository:

```python
from pyodide.http import pyfetch

url = "https://raw.githubusercontent.com/DSSAT/dssat-csm-data/v4.8.6.0/Weather/UYLE7001.WTH"
response = await pyfetch(url)
with open("data/UYLE7001.WTH", "wb") as file:
    file.write(await response.bytes())
```

The file appears in the `data` folder, and the code can read it like any other.

- **Only sites that allow it.** The browser downloads only from sites that let other sites
  read their files (CORS). GitHub's raw files allow it, and so do many data services; many
  ordinary web pages do not, and then `pyfetch` fails with a network error. Download those
  to your computer and upload them.
- **`pyfetch`, not `requests` or `urllib`.** In the browser, Python cannot open connections
  itself: `requests` is not available and `urllib` does not work. `pyfetch` asks the browser
  to download.
- **`await`** is needed before `pyfetch(...)` and `response.bytes()`. It works at the top
  level of the file; inside a function, make the function `async def`.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| ++ctrl+enter++ (++cmd+enter++ on a Mac) or ++f5++ | Run the file |
| ++shift+enter++ | Run the selection, or the line, keeping the variables of the last run |
| ++ctrl+s++ | Save the file or form (text edits also save as you type) |
| ++ctrl+o++ | Open a file from your computer |
| ++ctrl+shift+s++ | Download the file |
| ++alt+n++ | New file |
| ++ctrl+b++ / ++ctrl+j++ | Show or hide the list of files / the panel |
| ++ctrl+space++ | Suggestions, and show or hide their documentation. Hover over a name to read its documentation |

## Browser limits

- **A recent browser.** Chrome, Edge, Firefox and Safari of the last two years. Older Safari
  versions cannot run Pyodide.
- **The computer's memory.** Long runs or many seasons use the memory of the browser tab;
  for very large jobs, consider the desktop IDE or a local Python environment.
- **One browser, one copy.** The files of another browser or computer are a different
  workspace: move them with **Download the workspace** and **Import a workspace**.
