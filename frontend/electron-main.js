const { app, BrowserWindow, ipcMain } = require("electron");
const { spawn } = require("child_process");
const path = require("path");

let backendProcess = null;

function startBackend() {
  const repoRoot = path.join(__dirname, "..");
  const uvicorn = path.join(repoRoot, "backend", ".venv312", "bin", "uvicorn");
  backendProcess = spawn(uvicorn, ["backend.main:app", "--port", "8765"], {
    cwd: repoRoot,
    stdio: "inherit",
    shell: false,
  });
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 1100,
    minHeight: 720,
    title: "Vixana",
    frame: false,
    backgroundColor: "#0b0b0c",
    webPreferences: {
      contextIsolation: true,
      preload: path.join(__dirname, "electron-preload.js"),
    },
  });

  if (!app.isPackaged && process.env.VIXANA_UI_URL) {
    win.loadURL(process.env.VIXANA_UI_URL);
    return;
  }

  win.loadFile(path.join(__dirname, "..", "vixana", "dist", "index.html"));
}

ipcMain.on("vixana:window", (event, action) => {
  const window = BrowserWindow.fromWebContents(event.sender);
  if (!window) return;

  if (action === "minimize") window.minimize();
  if (action === "toggle-maximize") {
    if (window.isMaximized()) window.unmaximize();
    else window.maximize();
  }
  if (action === "close") window.close();
});

app.whenReady().then(() => {
  startBackend();
  createWindow();
});

app.on("window-all-closed", () => {
  if (backendProcess) {
    backendProcess.kill();
  }
  if (process.platform !== "darwin") {
    app.quit();
  }
});
