// The narrow bridge: these calls and no others. No Node, no ipcRenderer, no token in the window.
const { contextBridge, ipcRenderer: ipc } = require("electron");
contextBridge.exposeInMainWorld("hearthside", {
  start: () => ipc.invoke("start"),
  call: (id, name, args) => ipc.invoke("call", id, name, args),
  stream: (id, kind, body) => ipc.send("stream", id, kind, body),
  cancel: (id) => ipc.send("cancel", id),
  onStream: (f) => { ipc.on("stream", (_, m) => f(m)); },
  onEvent: (f) => { ipc.on("event", (_, m) => f(m)); },
  tell: (kind, value) => ipc.send("tell", kind, value),
  save: (v) => ipc.invoke("save", v),
  hide: () => ipc.send("hide"),
  page: (where) => ipc.send("page", where),
  mode: (m) => ipc.invoke("mode", m),
  keepFile: (url, name) => ipc.invoke("keep-file", url, name),  // an errand's file, to where the owner says
});
