//! Vixana desktop (Linux, Windows): a window on the Studio, a local training backend, Google sign-in.
//!
//! Start-up: show the splash page, start `python -m backend.serve` on a free port, wait for `/healthz`, then
//! point the window at the backend. The Studio calls the `google_sign_in` command (window.__TAURI__) to sign in;
//! the ID token goes to the backend, which sets the session cookie. The backend stops with the app.

mod backend;
mod google;

use std::fs;
use std::process::Child;
use std::sync::Mutex;
use std::time::Duration;
use tauri::{Manager, RunEvent};

struct AppState {
    backend: Mutex<Option<Child>>,
    client: Option<google::Client>,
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

pub fn run() {
    let app = tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![google_sign_in])
        .setup(|app| {
            let resources = app.path().resource_dir().ok();
            let config = backend::config_dir();
            let client = google_client(&config, resources.as_deref());
            app.manage(AppState { backend: Mutex::new(None), client: client.clone() });
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let started = (|| -> Result<u16, String> {
                    let paths = backend::resolve(resources)?;
                    backend::ensure_runtime(&paths, &|m| show_status(&handle, m))?;
                    let port = backend::free_port()?;
                    let mut child = backend::spawn(&paths, port, client.as_ref().map(|c| c.client_id.as_str()))?;
                    let ready = backend::wait_ready(&mut child, port, Duration::from_secs(240));
                    *handle.state::<AppState>().backend.lock().unwrap() = Some(child);
                    ready.map_err(|e| format!("{e}. Log: {}", backend::log_path(&paths).display()))?;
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

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(mut child) = handle.state::<AppState>().backend.lock().unwrap().take() {
                backend::terminate(&mut child);
            }
        }
    });
}
