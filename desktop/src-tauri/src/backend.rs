//! The local training backend: `python -m backend.serve` on 127.0.0.1 (port 47321 when free), started with the
//! app and stopped when it closes. Training runs on this computer; the Studio is served by the backend itself.

use std::fs::{self, OpenOptions};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

pub struct Paths {
    pub python: PathBuf,
    pub app_root: PathBuf,
    pub studio: PathBuf,
    pub home: PathBuf,
    pub bundled: Option<PathBuf>,
}

fn first_existing(candidates: impl IntoIterator<Item = PathBuf>) -> Option<PathBuf> {
    candidates.into_iter().find(|p| p.exists())
}

fn venv_python(dir: &Path) -> PathBuf {
    if cfg!(windows) { dir.join("Scripts").join("python.exe") } else { dir.join("bin").join("python") }
}

fn bundled_python(dir: &Path) -> PathBuf {
    // python-build-standalone "install_only" layout
    if cfg!(windows) { dir.join("python.exe") } else { dir.join("bin").join("python3") }
}

pub fn vixana_home() -> PathBuf {
    if let Ok(h) = std::env::var("VIXANA_HOME") {
        return PathBuf::from(h);
    }
    if cfg!(windows) {
        dirs::data_local_dir().unwrap_or_default().join("Vixana")
    } else {
        dirs::home_dir().unwrap_or_default().join(".local").join("share").join("vixana")
    }
}

pub fn config_dir() -> PathBuf {
    if let Ok(d) = std::env::var("VIXANA_CONFIG_DIR") {
        return PathBuf::from(d);
    }
    dirs::config_dir().unwrap_or_default().join(if cfg!(windows) { "Vixana" } else { "vixana" })
}

/// Bundled files first (installed app), then a development checkout (the repository this was built from).
pub fn resolve(resources: Option<PathBuf>) -> Result<Paths, String> {
    let dev_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
    let res = resources.unwrap_or_default();
    let app_root = std::env::var("VIXANA_APP_ROOT").map(PathBuf::from).ok()
        .or_else(|| first_existing([res.join("app"), dev_root.clone()].into_iter().filter(|p| p.join("backend").join("serve.py").exists())))
        .ok_or("Vixana backend files not found (set VIXANA_APP_ROOT)")?;
    let home = vixana_home();
    let bundled = bundled_python(&res.join("python"));
    // Installed app: the per-user venv made from the bundled Python on first run (see `ensure_runtime`).
    // Development checkout: the system Python, which has the backend's packages.
    let python = std::env::var("VIXANA_PYTHON").map(PathBuf::from).ok()
        .unwrap_or_else(|| if bundled.exists() { venv_python(&app_venv(&home)) }
                           else { PathBuf::from(if cfg!(windows) { "python" } else { "python3" }) });
    let studio = first_existing([res.join("studio"), app_root.join("vixana").join("dist")]
        .into_iter().filter(|p| p.join("index.html").exists()))
        .ok_or("Studio build not found (run npm run build in vixana/)")?;
    Ok(Paths { python, app_root, studio, home, bundled: bundled.exists().then_some(bundled) })
}

pub fn app_venv(home: &Path) -> PathBuf {
    home.join("venvs").join("app")
}

const RUNTIME_MARK: &str = concat!(".ready-", env!("CARGO_PKG_VERSION"));

/// First run of an installed app: a venv from the bundled Python with the engine's packages (CPU torch).
/// `say` reports progress for the splash page. Does nothing when the venv for this version is ready.
pub fn ensure_runtime(paths: &Paths, say: &dyn Fn(&str)) -> Result<(), String> {
    let Some(bundled) = &paths.bundled else { return Ok(()) };
    if std::env::var("VIXANA_PYTHON").is_ok() {
        return Ok(());
    }
    let venv = app_venv(&paths.home);
    if venv.join(RUNTIME_MARK).exists() {
        return Ok(());
    }
    let log = log_path(paths);
    fs::create_dir_all(log.parent().unwrap()).map_err(|e| e.to_string())?;
    let run = |what: &str, cmd: &mut Command| -> Result<(), String> {
        say(what);
        let out = OpenOptions::new().create(true).append(true).open(&log).map_err(|e| e.to_string())?;
        let err = out.try_clone().map_err(|e| e.to_string())?;
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000);
        }
        let status = cmd.stdout(Stdio::from(out)).stderr(Stdio::from(err)).status().map_err(|e| e.to_string())?;
        if status.success() { Ok(()) } else { Err(format!("{what} failed ({status}); log: {}", log.display())) }
    };
    // An AppImage's launcher points PYTHONHOME and PYTHONPATH at its own folder; any Python started from here must
    // not see them, or it cannot find its standard library ("No module named 'encodings'").
    let python = |exe: &Path| {
        let mut c = Command::new(exe);
        c.env_remove("PYTHONHOME").env_remove("PYTHONPATH");
        c
    };
    run("Preparing Python (first start only)…", python(bundled).args(["-m", "venv", "--clear"]).arg(&venv))?;
    let req = paths.app_root.join("requirements").join("requirements-server.txt");
    run("Installing the training engine (first start only, a few minutes)…",
        python(&venv_python(&venv)).args(["-m", "pip", "install", "--disable-pip-version-check", "--extra-index-url",
            "https://download.pytorch.org/whl/cpu", "-r"]).arg(&req))?;
    fs::write(venv.join(RUNTIME_MARK), b"ok").map_err(|e| e.to_string())
}

/// The backend's port: the same one every start when it is free (`VIXANA_DESKTOP_PORT`, default 47321), so an
/// automation's webhook address stays the same; any free port otherwise.
pub const PREFERRED_PORT: u16 = 47321;

pub fn free_port() -> Result<u16, String> {
    let preferred = std::env::var("VIXANA_DESKTOP_PORT").ok().and_then(|p| p.parse::<u16>().ok()).unwrap_or(PREFERRED_PORT);
    if preferred != 0 && TcpListener::bind(("127.0.0.1", preferred)).is_ok() {
        return Ok(preferred);
    }
    let l = TcpListener::bind("127.0.0.1:0").map_err(|e| e.to_string())?;
    Ok(l.local_addr().map_err(|e| e.to_string())?.port())
}

pub fn log_path(paths: &Paths) -> PathBuf {
    paths.home.join("logs").join("desktop-backend.log")
}

pub fn spawn(paths: &Paths, port: u16, google_client_id: Option<&str>) -> Result<Child, String> {
    let log = log_path(paths);
    fs::create_dir_all(log.parent().unwrap()).map_err(|e| e.to_string())?;
    let out = OpenOptions::new().create(true).append(true).open(&log).map_err(|e| e.to_string())?;
    let err = out.try_clone().map_err(|e| e.to_string())?;
    let origin = format!("http://127.0.0.1:{port}");
    let mut cmd = Command::new(&paths.python);
    cmd.env_remove("PYTHONHOME"); // see ensure_runtime: an AppImage launcher sets it
    cmd.args(["-m", "backend.serve", "--host", "127.0.0.1", "--port", &port.to_string()])
        .current_dir(&paths.app_root)
        .env("PYTHONPATH", &paths.app_root)
        .env("PYTHONUNBUFFERED", "1")
        .env("VIXANA_PARENT_PID", std::process::id().to_string())
        .env("VIXANA_HOME", &paths.home)
        .env("VIXANA_STUDIO_DIST", &paths.studio)
        .env("VIXANA_ALLOWED_ORIGINS", &origin)
        .env("VIXANA_PUBLIC_URL", &origin)
        .env("VIXANA_AUTH_DB", paths.home.join("auth.sqlite3"))
        .env("VIXANA_AUTH_MODE", if google_client_id.is_some() { "google" } else { "dev" })
        .env("VIXANA_AUTOMATIONS", "1") // desktop only: workflows run on this computer (backend/automations)
        .env("VIXANA_APP_VERSION", env!("CARGO_PKG_VERSION"))
        .env("VIXANA_APP_EXE", app_exe())
        .stdin(Stdio::null())
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err));
    if let Some(id) = google_client_id {
        cmd.env("VIXANA_GOOGLE_CLIENT_IDS", id);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0); // its own group, so stopping the app also stops training workers
    }
    cmd.spawn().map_err(|e| format!("Cannot start Python ({}): {e}", paths.python.display()))
}

/// The program to start at login: the AppImage file itself when run from one, else this executable.
pub fn app_exe() -> String {
    if let Some(image) = std::env::var("APPIMAGE").ok().filter(|p| !p.is_empty()) {
        return image;
    }
    let Ok(exe) = std::env::current_exe() else { return String::new() };
    // an unpacked AppImage: its AppRun sets up the bundled libraries, so start that
    exe.ancestors().skip(1).take(3).map(|d| d.join("AppRun")).find(|p| p.is_file()).unwrap_or(exe).display().to_string()
}

/// The user's choice: keep the backend (and its automations) running when the window closes. On by default.
pub fn keep_running(home: &Path) -> bool {
    fs::read_to_string(home.join("desktop.json")).ok()
        .and_then(|t| serde_json::from_str::<serde_json::Value>(&t).ok())
        .and_then(|v| v.get("keep_running").and_then(|k| k.as_bool()))
        .unwrap_or(true)
}

pub struct Running {
    pub port: u16,
    pub token: String,
    pub version: String,
}

fn healthy(port: u16) -> bool {
    let Ok(http) = reqwest::blocking::Client::builder().timeout(Duration::from_secs(2)).build() else { return false };
    http.get(format!("http://127.0.0.1:{port}/healthz")).send().map(|r| r.status().is_success()).unwrap_or(false)
}

/// A backend already running for this user (left in the background when the window closed), if it answers.
pub fn running_backend(home: &Path) -> Option<Running> {
    let text = fs::read_to_string(home.join("backend.json")).ok()?;
    let v: serde_json::Value = serde_json::from_str(&text).ok()?;
    let port = u16::try_from(v.get("port")?.as_u64()?).ok()?;
    if !healthy(port) {
        return None;
    }
    Some(Running {
        port,
        token: v.get("token").and_then(|t| t.as_str()).unwrap_or_default().to_string(),
        version: v.get("version").and_then(|t| t.as_str()).unwrap_or_default().to_string(),
    })
}

/// Stops a backend left running by an older version (after an update), and waits until its port is free.
pub fn stop_running(r: &Running) {
    if let Ok(http) = reqwest::blocking::Client::builder().timeout(Duration::from_secs(5)).build() {
        let _ = http.post(format!("http://127.0.0.1:{}/api/studio/desktop/shutdown", r.port))
            .header("X-Vixana-Desktop-Token", &r.token).send();
    }
    for _ in 0..60 {
        if !healthy(r.port) {
            return;
        }
        std::thread::sleep(Duration::from_millis(300));
    }
}

/// Run from an AppImage, the app's files disappear when its process exits. A backend that keeps running in the
/// background needs its own copy: the Python sources and the Studio (small) go to `<home>/runtime/<version>`.
pub fn detach_from_appimage(paths: Paths) -> Paths {
    if std::env::var("APPIMAGE").map(|p| p.is_empty()).unwrap_or(true) {
        return paths;
    }
    let base = paths.home.join("runtime").join(env!("CARGO_PKG_VERSION"));
    let (app, studio) = (base.join("app"), base.join("studio"));
    let done = base.join(".copied");
    if !done.exists() {
        let _ = fs::remove_dir_all(&base);
        if copy_dir(&paths.app_root, &app).and_then(|_| copy_dir(&paths.studio, &studio)).is_err() {
            return paths;
        }
        let _ = fs::write(&done, b"ok");
    }
    Paths { app_root: app, studio, ..paths }
}

fn copy_dir(from: &Path, to: &Path) -> std::io::Result<()> {
    fs::create_dir_all(to)?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        let target = to.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            copy_dir(&entry.path(), &target)?;
        } else {
            fs::copy(entry.path(), &target)?;
        }
    }
    Ok(())
}

/// The backend to use: one already running (same version) is reused; an older one is stopped; else a new one starts.
/// Returns the port, and the child when this call started it.
pub fn start_or_reuse(paths: &Paths, client_id: Option<&str>) -> Result<(u16, Option<Child>), String> {
    if let Some(r) = running_backend(&paths.home) {
        if r.version == env!("CARGO_PKG_VERSION") {
            return Ok((r.port, None));
        }
        stop_running(&r);
    }
    let port = free_port()?;
    let mut child = spawn(paths, port, client_id)?;
    wait_ready(&mut child, port, Duration::from_secs(240))
        .map_err(|e| format!("{e}. Log: {}", log_path(paths).display()))?;
    Ok((port, Some(child)))
}

/// `vixana --background` (start at login): start the backend with no window, then exit; the backend stays.
pub fn run_background(resources: Option<PathBuf>, client_id: Option<&str>) -> Result<(), String> {
    let paths = resolve(resources)?;
    ensure_runtime(&paths, &|_| {})?;
    let paths = detach_from_appimage(paths);
    let (_, child) = start_or_reuse(&paths, client_id)?;
    if let Some(c) = child {
        std::mem::forget(c); // leave it running
    }
    Ok(())
}

/// Polls `/healthz` until the backend answers, the process dies, or the time is up.
pub fn wait_ready(child: &mut Child, port: u16, limit: Duration) -> Result<(), String> {
    let url = format!("http://127.0.0.1:{port}/healthz");
    let http = reqwest::blocking::Client::builder().timeout(Duration::from_secs(2)).build().map_err(|e| e.to_string())?;
    let deadline = Instant::now() + limit;
    while Instant::now() < deadline {
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!("the backend stopped ({status})"));
        }
        if http.get(&url).send().map(|r| r.status().is_success()).unwrap_or(false) {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(400));
    }
    Err(format!("the backend did not start within {} s", limit.as_secs()))
}

/// Stops the backend and everything it started (training workers, JupyterLab).
pub fn terminate(child: &mut Child) {
    let pid = child.id().to_string();
    #[cfg(unix)]
    {
        let group = format!("-{pid}");
        let _ = Command::new("kill").args(["-TERM", "--", &group]).status();
        for _ in 0..30 {
            if let Ok(Some(_)) = child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let _ = Command::new("kill").args(["-KILL", "--", &group]).status();
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill").args(["/PID", &pid, "/T", "/F"]).creation_flags(0x0800_0000).status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn port_is_the_preferred_one_unless_taken() {
        let free = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
        std::env::set_var("VIXANA_DESKTOP_PORT", free.to_string());
        assert_eq!(free_port().unwrap(), free);
        let hold = TcpListener::bind(("127.0.0.1", free)).unwrap();
        let other = free_port().unwrap();
        assert_ne!(other, free);
        drop(hold);
        std::env::remove_var("VIXANA_DESKTOP_PORT");
    }
}
