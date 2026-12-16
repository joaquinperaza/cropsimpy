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

The IDE runs locally without a chat connection. Cropy uses the optional
[shared service](../assistant/README.md) when the public service URL is configured.
Shared keys stay on the server. Otherwise a user can supply a personal Gemini API
key for the current window. Personal keys go directly to Google on submission.
Neither credentials nor chat history are written to the workspace.
