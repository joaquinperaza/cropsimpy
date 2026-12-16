const { contextBridge, ipcRenderer } = require("electron");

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
      postMessage: (message) => ipcRenderer.send("python:message", channel, message),
      terminate() {
        ipcRenderer.removeListener("python:reply", receive);
        ipcRenderer.send("python:message", channel, { type: "stop" });
      },
    };
  },
});
