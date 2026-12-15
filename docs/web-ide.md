---
exact_title: true
title: Run cropsimpy examples in your browser
description: Learn how to run cropsimpy examples in the Web IDE, load your own files, and view simulation results as plots and tables.
---

# Web IDE

The [Web IDE](/ide/){ target="_blank" } is a place to work with cropsimpy without installing
anything: write Python files, upload your own data, run the models and see the console, the
plots and the tables. Python and cropsimpy run in your browser (Pyodide, Python compiled to
WebAssembly). The IDE keeps your workspace in the browser unless you choose to share it.

[Open the Web IDE](/ide/){ .md-button .md-button--primary target="_blank" }

## The screen

- **The bar on the left** opens your files (**Files**), the examples (**Examples**), the help
  (**Help**) and the information about cropsimpy (**About**).
- **Run** runs the file open in the editor. **Stop** interrupts it and may restart Python.
- **Share** saves a copy on your Google Drive and copies a link to the workspace.
- **The panel at the bottom** shows what the code prints (**Console**), its figures (**Plots**)
  and its tables (**Tables**).

## Examples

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

Every example of this documentation has a **Run on the Web IDE** button too. It opens the code
in the Web IDE, as a file in the `docs` folder, and runs it there.

## Your files

The files are kept in the browser, in the storage of this site: they are still there when you
come back on the same computer and the same browser. **File › Download the workspace** saves
a local ZIP. **File › Import a workspace** and Google Drive links replace the current
workspace with the files in the ZIP. The IDE adds no starter files when you reopen it.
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

## Share a workspace through Google Drive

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
downloaded as a CSV file. `display` exists only in the Web IDE: in your own Python, use `print`.

## Packages

Besides the standard library and cropsimpy, the code can import numpy, pandas, matplotlib and
scipy. A package is downloaded from this site the first time a file imports it, which takes a
few seconds.

### Installing other packages

A line `%pip install` in the code installs other packages, as in a Jupyter notebook:

```python
%pip install tqdm statsmodels

import statsmodels.api as sm
```

- **What can be installed:** packages written only in Python, from PyPI, and the packages that
  Pyodide compiles for the browser, such as scikit-learn, statsmodels, xarray, sympy, shapely
  or geopandas. A package with compiled code that Pyodide does not provide cannot be
  installed.
- **Only for this session.** The packages are installed in the memory of the browser tab: they
  are gone when Python restarts (**Run › Restart Python**) or the page is reloaded. Leave the
  `%pip install` line at the top of the file, and it installs them again when needed; when they
  are already installed, it does nothing.
- **From other sites.** The IDE downloads the extra packages you request from PyPI
  (pypi.org) and Pyodide's server (cdn.jsdelivr.net).
- Options of pip (words that start with `-`) are ignored. In Python code that is not run in
  the Web IDE, `%pip` is not valid: install the packages with pip instead.

## Downloading a file from the internet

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

## Keyboard

| Keys | Action |
| --- | --- |
| ++ctrl+enter++ (++cmd+enter++ on a Mac) or ++f5++ | Run the file |
| ++shift+enter++ | Run the selection, or the line, keeping the variables of the last run |
| ++ctrl+s++ | Save (files are also saved as you type) |
| ++ctrl+o++ | Open a file from your computer |
| ++ctrl+shift+s++ | Download the file |
| ++alt+n++ | New file |
| ++ctrl+b++ / ++ctrl+j++ | Show or hide the list of files / the panel |
| ++ctrl+space++ | Suggestions; hover a name to read its documentation |

## Limits

- **A recent browser.** Chrome, Edge, Firefox and Safari of the last two years. Older Safari
  versions cannot run Pyodide.
- **The computer's memory.** Long runs or many seasons use the memory of the browser tab;
  very large jobs are better run with cropsimpy installed on your computer.
- **One browser, one copy.** The files of another browser or computer are a different
  workspace: move them with **Download the workspace** and **Import a workspace**.
