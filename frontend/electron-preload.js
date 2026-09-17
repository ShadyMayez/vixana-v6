const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("vixanaDesktop", {
  minimize: () => ipcRenderer.send("vixana:window", "minimize"),
  toggleMaximize: () => ipcRenderer.send("vixana:window", "toggle-maximize"),
  close: () => ipcRenderer.send("vixana:window", "close"),
});
