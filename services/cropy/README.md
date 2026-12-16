# Cropy with Qwen in a private IDE preview

This preview keeps the existing public site and installers unchanged. Run it
on a trusted development machine. Python and the 13 workspace tools execute in
the IDE. The GPU host receives bounded context, pasted images and tool results.
It never gets a workspace mount, a Python executor or a URL to fetch.

## Start a private session

Use a built Web IDE `_runtime` that contains the wheel, the matching reference
index in `runtime.json`, Pyodide, the web worker and the bundled inputs. Generate
the trusted tool schemas and model instructions from that same checkout, then
start a foreground session from the root of this repository.

```sh
RUNTIME=/path/to/_runtime
node services/cropy/export-profile.mjs > "$RUNTIME/cropy-profile.json"
python3 -B services/cropy/preview.py "$RUNTIME" --ssh your-ssh-alias --open
```

Use an existing SSH login with a verified host key. The launcher copies the four
service modules and trusted profile into a private versioned cache in the SSH
account. Its SQLite database is in `~/.cache/cropsimpy/qwen-preview/preview.sqlite3`.
Stop the session with Ctrl+C. There is no system service, startup task or external
listener. A lost tunnel closes the model lease. The launcher's SSH mode requires
OpenSSH and Python 3.9+ on the client and Python 3.11+ on Debian.

The local page is at `http://127.0.0.1:18765/ide/`. Its runtime manifest points
to `http://127.0.0.1:18766/v1/chat` over the SSH tunnel. With the same tunnel
active, run `npm start -- --qwen-preview` in `desktop/` after preparing the desktop
build. This option opens a temporary desktop profile and is disabled in packaged
apps. Check that the panel identifies Qwen before using it. There is no Gemini
fallback or personal-key prompt in this mode.

The reference index is rebuilt from the package source, signatures, examples,
field descriptions and documented Fortran references. It does not contain the
complete DSSAT Fortran sources. The IDE searches this index locally and returns
short excerpts. A new IDE release does not require retraining or replacing Qwen.
Regenerate the profile when changing the IDE's tool schemas or instructions.

## Resource and data boundaries

- The Debian host needs `nvidia-smi` and the existing `docker-model-runner`
  container with the Qwen 3.6 27B GGUF and its vision projector specified in
  `gpu.py`. Only the private llama.cpp process started by this gateway is stopped.
  The model uses a Unix socket, a 16,384-token context and one inference slot.
- Before every cold load, reserve GPU 0, require 23 GiB of free VRAM, check that
  there are no other compute clients and require utilization at or below 1%.
  Unload after 30 seconds without inference. A long Python step may release
  the model and start it again after the results arrive. A failed inference
  retry never re-executes Python.
- The caller supplies an allowed subset of tool names. The gateway takes
  instructions and schemas only from the trusted local profile. Continuations
  expire after 20 minutes, are bound to the client address and match pending
  tool calls. The server keeps at most 12 interrupted tasks in memory.
- A task has at most 40 model rounds and 80 tool calls. The preview caps new
  tasks at 20/minute and 120/hour per address, and 60/minute in total. These
  defaults are for testing. Eleven clearly unrelated questions in a rolling
  hour block the address for one hour. HTTP 429 includes `Retry-After`. Tool
  continuations do not count as questions. SSH forwarding shares a single
  loopback address, so it cannot distinguish multiple public clients.
- The database stores keyed address and build digests, counters, expiry times
  and identifiers for reviewed tips. A tip requires a matching failed script,
  relevant edit and successful rerun. Raw user code, prompts, images and paths
  are not saved to the database. Treat messages and excerpts as sensitive.
- A user must turn on Agent to run Python. Use only trusted workspaces. Native
  Python runs with the local account's permissions. The IDE's file conflict and
  deletion checks do not sandbox native code or block all Python network access.

## Verification

```sh
(cd services/cropy && python3 -B -m unittest discover -v)
node --test website/test_qwen.mjs website/test_cropy_reference.mjs
CROPSIMPY_TEST_RUNTIME="$RUNTIME" node --test website/test_linked_files.mjs
PYTHONPATH=src python3 -B website/test_weather_stream.py
```

With an active private preview, a local installation of Playwright and Chrome,
the following checks use real Qwen. Omit `--large` to use seven stations.
The large test generates 299,686,801 synthetic bytes and checks all 160,089
station-days in both formats. Run the tests serially on the single GPU slot.

```sh
BROWSER_CHANNEL=chrome node website/test_qwen_browser.mjs stop chat image wheat csv --large
(cd desktop && npm start -- --smoke-test --qwen-preview)
```

## Before public access

Keep the raw Docker Model Runner, Docker daemon and gateway ports off the
public Internet. This standard-library HTTP server is for the private preview.
A public service needs a hardened HTTPS entry point, an isolated execution
account, authentication or signed sessions, abuse controls and measured capacity
limits. Verify firewall rules and the handling of client addresses. A trusted
proxy must overwrite the client address and Host headers and be the only
caller able to reach its upstream. Origins and a topic classifier cannot
authenticate clients. Review how public users consent to excerpts, images
and generated code execution before enabling Agent.
