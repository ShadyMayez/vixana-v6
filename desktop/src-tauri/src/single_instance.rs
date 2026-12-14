//! Lightweight cross-platform single-instance guard (Linux, Windows, macOS) using a loopback TCP socket
//! and a token-authenticated lock file (`<vixana_home>/desktop-instance.json`).
//!
//! When Vixana is launched while already running (in a window or in the system tray), the second launch
//! signals the existing instance to reopen/focus its window and exits immediately instead of spawning
//! a duplicate tray icon or backend server.

use rand::RngCore;
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

const FILE_NAME: &str = "desktop-instance.json";

#[derive(serde::Serialize, serde::Deserialize)]
struct InstanceInfo {
    port: u16,
    token: String,
    pid: u32,
}

fn lock_path(home: &Path) -> PathBuf {
    home.join(FILE_NAME)
}

fn random_token() -> String {
    let mut bytes = [0u8; 16];
    rand::thread_rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Checks if another Vixana desktop instance is already running for this user.
/// If so, asks it to focus/reopen its main window and returns `true` once acknowledged.
pub fn try_activate_existing(home: &Path) -> bool {
    let Ok(text) = fs::read_to_string(lock_path(home)) else {
        return false;
    };
    let Ok(info) = serde_json::from_str::<InstanceInfo>(&text) else {
        return false;
    };
    if info.port == 0 || info.token.is_empty() {
        return false;
    }
    let addr: SocketAddr = ([127, 0, 0, 1], info.port).into();
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(400)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1200)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    if writeln!(stream, "SHOW {}", info.token).is_err() {
        return false;
    }
    let _ = stream.flush();
    let mut reply = String::new();
    let mut reader = BufReader::new(stream);
    if reader.read_line(&mut reply).is_ok() {
        return reply.trim() == "OK";
    }
    false
}

/// Bound listener waiting for activation signals from secondary launches.
pub struct InstanceGuard {
    listener: TcpListener,
    home: PathBuf,
    port: u16,
    token: String,
}

/// Handle kept in AppState so the lock file and listener stop cleanly on exit.
pub struct InstanceLock {
    home: PathBuf,
    port: u16,
    token: String,
    stop: Arc<AtomicBool>,
}

impl InstanceGuard {
    /// Binds a free loopback port and writes `<home>/desktop-instance.json` atomically.
    pub fn bind(home: &Path) -> Option<Self> {
        let _ = fs::create_dir_all(home);
        let listener = TcpListener::bind(("127.0.0.1", 0)).ok()?;
        let port = listener.local_addr().ok()?.port();
        let token = random_token();
        let info = InstanceInfo {
            port,
            token: token.clone(),
            pid: std::process::id(),
        };
        let body = serde_json::to_string(&info).ok()?;
        let target = lock_path(home);
        let tmp = home.join(format!("{FILE_NAME}.tmp.{}", std::process::id()));
        if fs::write(&tmp, body).is_ok() {
            let _ = fs::rename(&tmp, &target).or_else(|_| {
                let _ = fs::remove_file(&target);
                fs::rename(&tmp, &target)
            });
        }
        Some(Self {
            listener,
            home: home.to_path_buf(),
            port,
            token,
        })
    }

    /// Spawns the background IPC thread that invokes `on_show` whenever another launch asks to activate Vixana.
    pub fn start<F>(self, on_show: F) -> InstanceLock
    where
        F: Fn() + Send + 'static,
    {
        let stop = Arc::new(AtomicBool::new(false));
        let stop_bg = stop.clone();
        let token = self.token.clone();
        let listener = self.listener;

        std::thread::spawn(move || {
            for conn in listener.incoming() {
                if stop_bg.load(Ordering::SeqCst) {
                    break;
                }
                let Ok(mut stream) = conn else { continue };
                let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
                let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
                let mut line = String::new();
                {
                    let mut reader = BufReader::new(&stream);
                    if reader.read_line(&mut line).is_err() {
                        continue;
                    }
                }
                let cmd = line.trim();
                if cmd == format!("STOP {token}") {
                    let _ = writeln!(stream, "BYE");
                    break;
                }
                if cmd == format!("SHOW {token}") {
                    if !stop_bg.load(Ordering::SeqCst) {
                        on_show();
                        let _ = writeln!(stream, "OK");
                    }
                }
            }
        });

        InstanceLock {
            home: self.home,
            port: self.port,
            token: self.token,
            stop,
        }
    }
}

impl InstanceLock {
    /// Stops the listener and removes `desktop-instance.json` if it still belongs to this instance.
    pub fn release(&self) {
        if self.stop.swap(true, Ordering::SeqCst) {
            return;
        }
        let path = lock_path(&self.home);
        if let Ok(text) = fs::read_to_string(&path) {
            if let Ok(info) = serde_json::from_str::<InstanceInfo>(&text) {
                if info.token == self.token {
                    let _ = fs::remove_file(&path);
                }
            }
        }
        // Wake the blocking `accept()` so the background thread exits immediately.
        let addr: SocketAddr = ([127, 0, 0, 1], self.port).into();
        if let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_millis(200)) {
            let _ = writeln!(s, "STOP {}", self.token);
        }
    }
}

impl Drop for InstanceLock {
    fn drop(&mut self) {
        self.release();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;

    fn temp_home(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("vixana-si-test-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn activates_existing_instance_and_reuses_it() {
        let home = temp_home("activate");
        let guard = InstanceGuard::bind(&home).expect("bind guard");
        let hits = Arc::new(AtomicUsize::new(0));
        let hits_bg = hits.clone();
        let lock = guard.start(move || {
            hits_bg.fetch_add(1, Ordering::SeqCst);
        });

        assert!(try_activate_existing(&home));
        assert!(try_activate_existing(&home));
        assert_eq!(hits.load(Ordering::SeqCst), 2);

        lock.release();
        assert!(!lock_path(&home).exists());
        assert!(!try_activate_existing(&home));
        let _ = fs::remove_dir_all(&home);
    }

    #[test]
    fn stale_lock_file_is_ignored_and_replaced() {
        let home = temp_home("stale");
        fs::write(lock_path(&home), r#"{"port":1,"token":"dead","pid":999999}"#).unwrap();
        assert!(!try_activate_existing(&home));

        let guard = InstanceGuard::bind(&home).expect("replace stale");
        let lock = guard.start(|| {});
        assert!(try_activate_existing(&home));
        lock.release();
        let _ = fs::remove_dir_all(&home);
    }

    #[test]
    fn wrong_token_is_rejected() {
        let home = temp_home("token");
        let guard = InstanceGuard::bind(&home).expect("bind");
        let port = guard.port;
        let hits = Arc::new(AtomicUsize::new(0));
        let hits_bg = hits.clone();
        let lock = guard.start(move || {
            hits_bg.fetch_add(1, Ordering::SeqCst);
        });

        let mut s = TcpStream::connect(("127.0.0.1", port)).unwrap();
        writeln!(s, "SHOW wrongtoken").unwrap();
        let _ = s.flush();
        std::thread::sleep(Duration::from_millis(80));
        assert_eq!(hits.load(Ordering::SeqCst), 0);

        lock.release();
        let _ = fs::remove_dir_all(&home);
    }
}
