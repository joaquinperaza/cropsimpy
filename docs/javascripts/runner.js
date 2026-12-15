/*
 * Live examples: turns every ```pyrun code block into an editor with a Run button.
 *
 * The code runs in the reader's browser, in a web worker that loads Python (Pyodide) and the
 * real cropsimpy package from this site. See website/runtime/worker.js.
 */
(() => {
  const RUNTIME = new URL("../_runtime/", document.currentScript.src);

  let worker = null;
  let editorReady = null;
  let nextId = 1;
  const cells = new Map(); // Run id -> cell waiting for its result.

  function loadScript(path) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = new URL(path, RUNTIME).href;
      script.onload = resolve;
      script.onerror = () => reject(new Error(`Could not load ${path}`));
      document.head.append(script);
    });
  }

  /* Load the code editor once, the first time a page has a live example. */
  function loadEditor() {
    editorReady ??= (async () => {
      const style = document.createElement("link");
      style.rel = "stylesheet";
      style.href = new URL("codemirror/lib/codemirror.css", RUNTIME).href;
      document.head.prepend(style); // Before the site's styles, so that they win.
      await loadScript("codemirror/lib/codemirror.js");
      await loadScript("codemirror/mode/python/python.js");
      return window.CodeMirror;
    })().catch(() => null); // Without the editor a plain text area is used.
    return editorReady;
  }

  function startWorker() {
    worker = new Worker(new URL("worker.js?v=2", RUNTIME), { type: "module" });
    worker.onmessage = ({ data }) => {
      if (data.type === "status") {
        for (const cell of cells.values()) {
          cell.status(data.text);
        }
        return;
      }
      const cell = cells.get(data.id);
      if (!cell) {
        return;
      }
      if (data.type === "output") {
        cell.write(data.text, data.stream);
      } else if (data.type === "figure") {
        cell.figure(data.png);
      } else if (data.type === "table") {
        cell.table(data.table);
      } else {
        cells.delete(data.id);
        if (data.type === "error") {
          cell.write(data.text, "error");
          cell.finish("Stopped with an error");
        } else {
          cell.finish(`Ran in ${data.seconds.toFixed(data.seconds < 10 ? 2 : 0)} s`);
        }
      }
    };
    worker.onerror = (event) => {
      for (const cell of cells.values()) {
        cell.write(`${event.message ?? "The Python worker failed to start."}\n`, "error");
        cell.finish("Could not run");
      }
      cells.clear();
      worker = null;
    };
  }

  function stopWorker() {
    worker?.terminate();
    worker = null;
    for (const cell of cells.values()) {
      cell.finish("Stopped");
    }
    cells.clear();
  }

  /* A table sent by display(): built with text nodes only, never as HTML. */
  function renderTable({ title, columns, rows, total_rows: totalRows }) {
    const wrapper = document.createElement("div");
    wrapper.className = "pyrun-table";
    if (title) {
      const caption = document.createElement("div");
      caption.className = "pyrun-table-title";
      caption.textContent = title;
      wrapper.append(caption);
    }
    const table = document.createElement("table");
    const head = table.createTHead().insertRow();
    for (const column of columns) {
      const cell = document.createElement("th");
      cell.textContent = column;
      head.append(cell);
    }
    const body = table.createTBody();
    for (const row of rows) {
      const line = body.insertRow();
      for (const value of row) {
        line.insertCell().textContent = value;
      }
    }
    wrapper.append(table);
    if (totalRows > rows.length) {
      const note = document.createElement("div");
      note.className = "pyrun-table-note";
      note.textContent = `First ${rows.length} of ${totalRows} rows`;
      wrapper.append(note);
    }
    return wrapper;
  }

  function button(label, title, className) {
    const element = document.createElement("button");
    element.type = "button";
    element.className = `pyrun-button ${className}`;
    element.textContent = label;
    element.title = title;
    return element;
  }

  // The Web IDE gets the code in the address, as base64url of its UTF-8 bytes.
  function toBase64Url(text) {
    let binary = "";
    for (const byte of new TextEncoder().encode(text)) {
      binary += String.fromCharCode(byte);
    }
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function openInIde(code, number) {
    const page = location.pathname.split("/").filter(Boolean).pop() || "home";
    const parameters = new URLSearchParams({ name: `${page}_${number}`, source: location.href.split("#")[0] });
    const address = new URL("../ide/", RUNTIME);
    address.hash = `code=${toBase64Url(code)}&${parameters}`;
    window.open(address.href, "_blank");
  }

  async function enhance(block, number) {
    const original = block.textContent.replace(/\n$/, "");

    const cell = document.createElement("div");
    cell.className = "pyrun-cell";
    const editorHost = document.createElement("div");
    editorHost.className = "pyrun-editor";
    const toolbar = document.createElement("div");
    toolbar.className = "pyrun-toolbar";
    const run = button("▶ Run", "Run this code here (Ctrl+Enter)", "pyrun-run");
    const stop = button("■ Stop", "Stop the run", "pyrun-stop");
    const reset = button("Reset", "Put back the original code", "pyrun-reset");
    const statusLine = document.createElement("span");
    statusLine.className = "pyrun-status";
    statusLine.setAttribute("role", "status");
    statusLine.textContent = "Edit the code and press Run. It runs in your browser.";
    stop.hidden = true;
    toolbar.append(run, stop, reset, statusLine);
    const output = document.createElement("pre");
    output.className = "pyrun-output";
    output.hidden = true;
    const visuals = document.createElement("div");
    visuals.className = "pyrun-visuals";
    visuals.hidden = true;
    cell.append(editorHost, toolbar, output, visuals);
    block.replaceWith(cell);

    let getCode;
    let setCode;
    const CodeMirror = await loadEditor();
    if (CodeMirror) {
      const editor = CodeMirror(editorHost, {
        value: original,
        mode: "python",
        indentUnit: 4,
        tabSize: 4,
        lineWrapping: false,
        viewportMargin: Infinity,
        extraKeys: {
          "Ctrl-Enter": () => execute(),
          "Cmd-Enter": () => execute(),
          Tab: (cm) => cm.execCommand(cm.somethingSelected() ? "indentMore" : "insertSoftTab"),
          "Shift-Tab": (cm) => cm.execCommand("indentLess"),
        },
      });
      getCode = () => editor.getValue();
      setCode = (code) => editor.setValue(code);
    } else {
      const area = document.createElement("textarea");
      area.value = original;
      area.spellcheck = false;
      area.rows = original.split("\n").length + 1;
      editorHost.append(area);
      getCode = () => area.value;
      setCode = (code) => {
        area.value = code;
      };
    }

    const handle = {
      status(text) {
        statusLine.textContent = text;
      },
      write(text, stream) {
        const piece = document.createElement("span");
        if (stream !== "stdout") {
          piece.className = "pyrun-error";
        }
        piece.textContent = text;
        output.append(piece);
        output.hidden = false;
      },
      figure(png) {
        const image = document.createElement("img");
        image.className = "pyrun-figure";
        image.alt = "Figure drawn by the example";
        image.src = URL.createObjectURL(new Blob([png], { type: "image/png" }));
        visuals.append(image);
        visuals.hidden = false;
      },
      table(table) {
        visuals.append(renderTable(table));
        visuals.hidden = false;
      },
      finish(text) {
        statusLine.textContent = text;
        run.disabled = false;
        stop.hidden = true;
      },
    };

    function execute() {
      if (run.disabled) {
        return;
      }
      if (!worker) {
        startWorker();
      }
      output.replaceChildren();
      visuals.replaceChildren();
      visuals.hidden = true;
      output.hidden = true;
      run.disabled = true;
      stop.hidden = false;
      statusLine.textContent = "Starting…";
      const id = nextId++;
      cells.set(id, handle);
      worker.postMessage({ id, code: getCode() });
    }

    run.addEventListener("click", execute);
    if (!block.classList.contains("inline-only")) {
      const ide = button("Run on the Web IDE ↗", "Open this code in the Web IDE and run it there", "pyrun-ide");
      ide.addEventListener("click", () => openInIde(getCode(), number));
      toolbar.prepend(ide);
    }
    stop.addEventListener("click", stopWorker);
    reset.addEventListener("click", () => {
      setCode(original);
      output.replaceChildren();
      visuals.replaceChildren();
      visuals.hidden = true;
      output.hidden = true;
      statusLine.textContent = "Original code restored.";
    });
  }

  function enhanceAll() {
    document.querySelectorAll("pre.pyrun").forEach((block, index) => enhance(block, index + 1));
  }

  // With instant navigation the page changes without a reload: the theme's document$
  // observable announces every new page.
  if (window.document$) {
    window.document$.subscribe(enhanceAll);
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", enhanceAll);
  } else {
    enhanceAll();
  }
})();
