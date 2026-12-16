const { contextBridge, ipcRenderer, webUtils } = require("electron");

// Give the editor the same message interface as a Web Worker, without exposing
// Electron, filesystem APIs, raw IPC, or a command line to the page.
contextBridge.exposeInMainWorld("cropsimpyDesktop", {
  credentials: {
    load: () => ipcRenderer.invoke("cropy:credentials", "load"),
    save: value => ipcRenderer.invoke("cropy:credentials", "save", value),
    forget: () => ipcRenderer.invoke("cropy:credentials", "forget"),
  },
  connect(onMessage) {
    const channel = crypto.randomUUID();
    const receive = (_event, id, message) => {
      if (channel === id) onMessage(message);
    };
    ipcRenderer.on("python:reply", receive);
    return {
      postMessage(message) {
        // Only a real user-selected File can produce a path. Never take a path
        // string from the renderer, the chat, or an imported workspace.
        if (message.type === "run") {
          const linked = Array.from(message.linked || [], ({ name, data }) => {
            const source = webUtils.getPathForFile(data);
            if (!source) throw new Error("Select the local CSV again.");
            return { name, source, size: data.size, modified: data.lastModified };
          });
          message = { ...message, linked };
        }
        ipcRenderer.send("python:message", channel, message);
      },
      terminate() {
        ipcRenderer.removeListener("python:reply", receive);
        ipcRenderer.send("python:message", channel, { type: "stop" });
      },
    };
  },
});
