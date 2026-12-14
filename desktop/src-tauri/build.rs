fn main() {
    // The app's own commands, so the capability (capabilities/default.json) can grant them to the window. Without
    // this, Tauri allows app commands only to local pages, and the Studio is served from the local backend over
    // http://127.0.0.1, which Tauri treats as a remote URL ("Command google_sign_in not allowed by ACL").
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&["google_sign_in"])),
    )
    .expect("failed to run tauri-build");
}
