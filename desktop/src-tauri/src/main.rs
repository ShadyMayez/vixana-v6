// No console window on Windows release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    if std::env::args().any(|a| a == "--background") {
        vixana_desktop_lib::run_background(); // started at login: keep automations running, no window
        return;
    }
    vixana_desktop_lib::run()
}
