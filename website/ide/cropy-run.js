// A public agent may propose Python, including code from an imported workspace.
// Approval is for one exact source string, filename and set of workspace inputs.
import { element } from "./util.js";

export function runGuard(workspace, tabs, filename, code) {
  // Saving replaces the entry. Holding references also works for large linked files.
  const entries = new Map(workspace.entries);
  const versions = new Map(tabs.filter(t => t.model).map(t => [t, t.model.getVersionId()]));
  return () => {
    if (entries.size !== workspace.entries.size) return false;
    for (const [path, entry] of entries) if (workspace.entries.get(path) !== entry) return false;
    for (const [tab, version] of versions) {
      if (!tabs.includes(tab) || !tab.model || tab.model.isDisposed() ||
          tab.model.getVersionId() !== version || tab.dirty || tab.form?.dirty || tab.form?.saving) return false;
      if (tab.path === filename && tab.model.getValue() !== code) return false;
    }
    return !entries.has(filename) || workspace.readText(filename).replace(/\r\n?/g, "\n") === code.replace(/\r\n?/g, "\n");
  };
}

export async function reviewPython(filename, code, signal) {
  signal.throwIfAborted();
  // Bidirectional overrides can make reviewed code look different from its source.
  if (/[\u202a-\u202e\u2066-\u2069]/i.test(filename + code)) {
    throw new Error("Remove bidirectional control characters before running this code.");
  }
  const dialog = element("dialog", { class: "cropy-run", "aria-labelledby": "cropy-run-title" },
    element("strong", { id: "cropy-run-title", text: "Run this Python code?" }),
    element("p", { text: "Only run code you trust. It can read workspace files, use the network and send results to Cropy." }),
    element("bdi", { text: filename }),
    element("pre", { text: code, tabindex: 0, dir: "ltr" }),
    element("div", { class: "dialog-buttons" },
      element("button", { type: "button", text: "Cancel", autofocus: true, onclick: () => dialog.close() }),
      element("button", { type: "button", text: "Run once", onclick: () => dialog.close("allow") })));
  // Keep global IDE shortcuts (including Run) from handling this dialog's keys.
  dialog.onkeydown = event => event.stopPropagation();
  const cancel = () => dialog.close();
  try {
    document.body.append(dialog);
    signal.addEventListener("abort", cancel, { once: true });
    await new Promise(resolve => {
      dialog.onclose = resolve;
      dialog.showModal();
    });
    signal.throwIfAborted();
    return dialog.returnValue === "allow";
  } finally {
    signal.removeEventListener("abort", cancel);
    dialog.remove();
  }
}
