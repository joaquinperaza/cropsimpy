# cropsimpy Desktop IDE

The desktop preview uses the same local editor and ZIP format as the Web IDE. Each
installer bundles a private CPython 3.13 distribution, the repository's cropsimpy
wheel and pinned scientific packages. Electron displays the editor. A separate
native Python process runs scripts, generates plots and answers Jedi requests.

Only run trusted scripts. They have the permissions of the signed-in user. The
temporary folder used to mirror editor files is not a security boundary. The app
does not accept URL commands, load the Google sign-in script or open a local
HTTP server. Use a ZIP to move a workspace to or from the Web IDE. Browser-only
modules such as js and micropip are unavailable on desktop.

Desktop includes tqdm 4.67.1. A line such as `%pip install humanize` or
`%pip install packages/example-1.0-py3-none-any.whl` runs the bundled pip in a
private virtual environment. It can use the app's packages. Extra packages
survive repeated runs until Python restarts and stay outside the workspace ZIP.
For multiprocessing with top-level await or installation commands, put the
worker functions in a separate importable Python module.

## Build locally

Use the target operating system, Python 3.13, uv 0.13.15, Node.js 24 and npm.
Only contributors building the application need these tools. In this folder run

    npm ci
    node node_modules/electron/install.js
    python prepare.py
    npm start -- --smoke-test
    npm run dist

Run the app with npm start. The packaged installers are in dist/. On Linux, use
an X session or xvfb-run for the smoke test. Use the bundled interpreter to run
test_runner.py. Run prepare.py --site-only to refresh the editor and runner after
changes that do not affect the Python installation. The list in examples.txt
maps test fixtures into the starter workspace alongside website/data.

## GitHub Actions

Build native IDE uses separate macOS ARM64, Windows x64 and Ubuntu amd64 runners.
It tests the Python process, runs a wheat simulation in the editor and verifies a
plot, a table and an output file. It checks the packaged interpreter from a new
directory and stores each installer as an artifact.

Pull requests build without publishing. Relevant pushes to main update the
desktop-preview prerelease only after all three builds pass. A manual run on
main can update the same downloads by selecting Publish. Published versioned
releases receive their own installers. The preview release is created by the
workflow token and does not trigger the separate PyPI workflow. No publisher
certificates or notarization credentials are configured. The macOS preview
uses an ad hoc signature for Apple silicon.

## Cropy

Use **Chat** for advice about selected text or input fields. **Agent** can use
local MCP tools to search examples, inspect workspace files, create or edit
inputs and scripts, run Python and check results. One request can trigger several
actions without a prompt for each step. **Stop** interrupts the task and leaves
changes already made in place.

Only use Agent with trusted files. Back up important work first. Native Python
runs with your account’s permissions and can access files outside the workspace.
In a private preview, `npm start -- --qwen-preview` opens an isolated test profile
connected through the [Cropy SSH tunnel](../services/cropy/README.md). The private
preview uses the service instead of a key on your device.
Linked CSV and TSV inputs of at least 8 MiB stay out of backups.
Allow enough space to stage a temporary copy for native Python on each run.

In Gemini builds, Cropy sends your request, recent chat and selected excerpts directly to Google
Gemini. Agent can also send file names, excerpts, output and errors. Keep
credentials and confidential data out of the chat and Agent workspace.

The official desktop preview starts with shared access. If Cropy prompts you for a
personal Gemini key, you can wait or enter one. The IDE automatically remembers
your personal key on this device. **Forget key** restores the preview defaults.
Desktop uses Electron’s `safeStorage` with the operating system’s key store where available.
If protected storage is unavailable, the key lasts only for the session.
Chat history and keys stay out of workspace ZIPs and Drive shares.

### Preview builds

For a web-only deployment, include `[web-only]` in the head commit message
on main to skip the desktop workflow. The public Web IDE connects to Cropy through
Cloudflare and verifies sessions with Turnstile. When the service uses Gemini,
the provider key stays on the server. The web build needs only the public widget sitekey for Cropy.

Official 0.x desktop previews built on main include the shared keys from
`GEMINI_APIKEYS` in the installers. Anyone can read and
reuse them, including from previous downloads. Only use credentials intended
for public distribution. Removing a key from a later build does not revoke it.
Source builds and pull requests start without shared credentials.
