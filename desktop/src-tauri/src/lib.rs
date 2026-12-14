//! Vixana desktop (Linux, Windows, macOS): a window on the Studio, a local training backend, Google sign-in,
//! and a system tray indicator.
//!
//! Start-up: show the splash page, start `python -m backend.serve` on a free port, wait for `/healthz`, then
//! point the window at the backend.
//! Closing the window when background mode is enabled DESTROYS the WebView completely (zero DOM/canvas/model
//! rendering) while keeping the lightweight tray icon + local backend running for active notebooks, automations,
//! AI runs, and Code workspaces. Clicking the tray icon recreates the window immediately.

mod backend;
mod google;
mod single_instance;

use std::fs;
use std::process::Child;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct AppState {
    backend: Mutex<Option<Child>>,
    port: Mutex<Option<u16>>,
    quitting: AtomicBool,
    ready_to_exit: AtomicBool,
    instance: Mutex<Option<single_instance::InstanceLock>>,
    client: Option<google::Client>,
    home: std::path::PathBuf,
}

/// The "Desktop app" OAuth client: environment, then the user's config folder, then the one bundled at build time.
fn google_client(config: &std::path::Path, resources: Option<&std::path::Path>) -> Option<google::Client> {
    if let Ok(id) = std::env::var("VIXANA_GOOGLE_CLIENT_ID") {
        return Some(google::Client { client_id: id, client_secret: std::env::var("VIXANA_GOOGLE_CLIENT_SECRET").unwrap_or_default() });
    }
    let mut files = vec![config.join("google_client.json")];
    if let Some(r) = resources {
        files.push(r.join("google_client.json"));
    }
    for f in files {
        let Ok(text) = fs::read_to_string(&f) else { continue };
        let Ok(v) = serde_json::from_str::<serde_json::Value>(&text) else { continue };
        let entry = v.get("desktop").or_else(|| v.get("installed"));
        if let Some(c) = entry.and_then(|e| serde_json::from_value::<google::Client>(e.clone()).ok()) {
            if !c.client_id.is_empty() {
                return Some(c);
            }
        }
    }
    None
}

#[tauri::command]
async fn google_sign_in(app: tauri::AppHandle, state: tauri::State<'_, AppState>) -> Result<google::SignInResult, String> {
    let client = state.client.clone().ok_or("Google sign-in is not set up on this computer (see SETUP_GOOGLE_SIGNIN.md)")?;
    let result = tauri::async_runtime::spawn_blocking(move || google::sign_in(&client)).await.map_err(|e| e.to_string())?;
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
    result
}

fn show_status(app: &tauri::AppHandle, message: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let js = format!("window.vixanaStatus && window.vixanaStatus({})", serde_json::to_string(message).unwrap_or_default());
        let _ = w.eval(&js);
    }
}

fn show_error(app: &tauri::AppHandle, message: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let js = format!("window.vixanaStartupError && window.vixanaStartupError({})", serde_json::to_string(message).unwrap_or_default());
        let _ = w.eval(&js);
    }
}

/// Focuses the existing main window, or creates a fresh WebView window pointed at the already-running backend.
fn open_or_focus_main(app: &tauri::AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let port = *app.state::<AppState>().port.lock().unwrap();
    let url = match port {
        Some(p) => match format!("http://127.0.0.1:{p}/").parse() {
            Ok(u) => WebviewUrl::External(u),
            Err(_) => WebviewUrl::App("index.html".into()),
        },
        None => WebviewUrl::App("index.html".into()),
    };
    let mut builder = WebviewWindowBuilder::new(app, "main", url)
        .title("Vixana")
        .inner_size(1360.0, 860.0)
        .min_inner_size(900.0, 600.0)
        .center()
        .decorations(false);
    if let Some(icon) = app.default_window_icon().cloned() {
        builder = builder.icon(icon).expect("valid window icon");
    }
    if let Ok(w) = builder.build() {
        let _ = w.set_focus();
    }
}

/// Cleanly closes every Vixana window, removes the tray icon, releases the single-instance lock,
/// shuts down the local backend and all of its child services (n8n, Code, Jupyter kernels), and exits.
fn quit_everything(app: &tauri::AppHandle) {
    let state = app.state::<AppState>();
    if state.quitting.swap(true, Ordering::SeqCst) {
        return;
    }
    if let Some(lock) = state.instance.lock().unwrap().take() {
        lock.release();
    }
    for (_, w) in app.webview_windows() {
        let _ = w.destroy();
    }
    if let Some(tray) = app.remove_tray_by_id("vixana-tray") {
        drop(tray);
    }
    let home = state.home.clone();
    let child = state.backend.lock().unwrap().take();
    // Run graceful HTTP shutdown first (stops n8n, Code server, Jupyter kernels, and removes backend.json),
    // then hard-terminate the process group if any child process is still alive.
    let handle = app.clone();
    std::thread::spawn(move || {
        if let Some(running) = backend::running_backend(&home) {
            backend::stop_running(&running);
        }
        if let Some(mut c) = child {
            backend::terminate(&mut c);
        }
        let _ = fs::remove_file(home.join("backend.json"));
        handle.state::<AppState>().ready_to_exit.store(true, Ordering::SeqCst);
        handle.exit(0);
    });
}

/// Sets up the system tray indicator (top bar on Linux/macOS, taskbar notification area on Windows).
fn setup_tray(app: &tauri::App) -> tauri::Result<()> {
    let status = MenuItem::with_id(app, "status", "Vixana · Active", false, None::<&str>)?;
    let open = MenuItem::with_id(app, "open", "Open Vixana", true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Vixana", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&status, &sep, &open, &quit])?;

    let mut tray = TrayIconBuilder::with_id("vixana-tray")
        .tooltip("Vixana — Running")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => open_or_focus_main(app),
            "quit" => quit_everything(app),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                open_or_focus_main(tray.app_handle());
            }
        });

    if let Some(icon) = app.default_window_icon().cloned() {
        tray = tray.icon(icon);
    }
    let _ = tray.build(app)?;
    Ok(())
}

/// `vixana --background`: the backend only, no window (started at login to keep automations running).
pub fn run_background() {
    let exe = std::env::current_exe().unwrap_or_default();
    let dir = exe.parent().map(|p| p.to_path_buf()).unwrap_or_default();
    // installed layouts: <prefix>/bin/vixana-desktop with resources in <prefix>/lib/Vixana; on Windows, beside it
    let resources = [dir.join("..").join("lib").join("Vixana"), dir.clone()]
        .into_iter().find(|p| p.join("app").join("backend").exists());
    let client = google_client(&backend::config_dir(), resources.as_deref());
    if let Err(e) = backend::run_background(resources, client.as_ref().map(|c| c.client_id.as_str())) {
        eprintln!("Vixana background start failed: {e}");
        std::process::exit(1);
    }
}

pub fn run() {
    let home = backend::vixana_home();
    // Single-instance check: if Vixana is already running (window open or minimized to tray),
    // signal it to focus/reopen its window and exit immediately instead of adding another tray icon.
    if single_instance::try_activate_existing(&home) {
        return;
    }
    let instance_guard = single_instance::InstanceGuard::bind(&home);
    let instance_cell = Mutex::new(instance_guard);

    let app = tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![google_sign_in])
        .setup(move |app| {
            let resources = app.path().resource_dir().ok();
            let config = backend::config_dir();
            let client = google_client(&config, resources.as_deref());
            let show_handle = app.handle().clone();
            let instance_lock = instance_cell.lock().unwrap().take().map(|guard| {
                guard.start(move || {
                    let h = show_handle.clone();
                    let _ = show_handle.run_on_main_thread(move || open_or_focus_main(&h));
                })
            });
            app.manage(AppState {
                backend: Mutex::new(None),
                port: Mutex::new(None),
                quitting: AtomicBool::new(false),
                ready_to_exit: AtomicBool::new(false),
                instance: Mutex::new(instance_lock),
                client: client.clone(),
                home: home.clone(),
            });
            // Best-effort tray setup: never crash startup on minimal headless Linux environments without a tray host.
            if let Err(e) = setup_tray(app) {
                eprintln!("Vixana tray icon unavailable: {e}");
            }
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let started = (|| -> Result<u16, String> {
                    let paths = backend::resolve(resources)?;
                    backend::ensure_runtime(&paths, &|m| show_status(&handle, m))?;
                    let paths = backend::detach_from_appimage(paths);
                    // a backend left running in the background (automations) is reused, an older one replaced
                    let (port, child) = backend::start_or_reuse(&paths, client.as_ref().map(|c| c.client_id.as_str()))?;
                    *handle.state::<AppState>().port.lock().unwrap() = Some(port);
                    *handle.state::<AppState>().backend.lock().unwrap() = child;
                    Ok(port)
                })();
                match started {
                    Ok(port) => {
                        if let Some(w) = handle.get_webview_window("main") {
                            let url = format!("http://127.0.0.1:{port}/").parse().expect("valid URL");
                            let _ = w.navigate(url);
                        }
                    }
                    Err(e) => show_error(&handle, &e),
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the Vixana desktop app");

    app.run(|handle, event| match event {
        // When the user closes the window, Tauri destroys the WebView (stopping all UI/canvas rendering!).
        // If background mode is enabled and the user did not choose Quit from the tray, keep the tray + backend alive.
        RunEvent::ExitRequested { api, .. } => {
            let state = handle.state::<AppState>();
            if !state.ready_to_exit.load(Ordering::SeqCst)
                && (state.quitting.load(Ordering::SeqCst) || backend::keep_running(&state.home))
            {
                api.prevent_exit();
            }
        }
        RunEvent::Exit => {
            let state = handle.state::<AppState>();
            if let Some(lock) = state.instance.lock().unwrap().take() {
                lock.release();
            }
            let child = state.backend.lock().unwrap().take();
            if let Some(mut child) = child {
                if !state.quitting.load(Ordering::SeqCst) && backend::keep_running(&state.home) {
                    std::mem::forget(child); // stays in the background: active notebooks/automations/AI keep running
                } else {
                    backend::terminate(&mut child);
                }
            }
        }
        _ => {}
    });
}
