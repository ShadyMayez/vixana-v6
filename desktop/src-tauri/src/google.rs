//! Google sign-in for an installed app: authorization code + PKCE (RFC 7636) with a loopback redirect
//! (RFC 8252 §7.3), the flow Google documents for desktop apps. The same pattern as tauri-plugin-oauth
//! (MIT/Apache-2.0) and google-auth-oauthlib's InstalledAppFlow (Apache-2.0): a one-shot HTTP listener on
//! 127.0.0.1 with a random port catches Google's redirect, then the code is exchanged for tokens.
//!
//! Only the ID token is returned to the Studio, which sends it to the local backend; the backend checks its
//! signature, issuer, audience and email before it creates a session. No Google token is stored.

use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine as _};
use rand::RngCore;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::time::{Duration, Instant};

const AUTH_ENDPOINT: &str = "https://accounts.google.com/o/oauth2/v2/auth";
const TOKEN_ENDPOINT: &str = "https://oauth2.googleapis.com/token";
const TIMEOUT: Duration = Duration::from_secs(300);

#[derive(Clone, Debug, Deserialize)]
pub struct Client {
    pub client_id: String,
    #[serde(default)]
    pub client_secret: String,
}

#[derive(Serialize)]
pub struct SignInResult {
    pub id_token: String,
}

fn random_url_safe(bytes: usize) -> String {
    let mut buf = vec![0u8; bytes];
    rand::thread_rng().fill_bytes(&mut buf);
    URL_SAFE_NO_PAD.encode(buf)
}

pub fn pkce_pair() -> (String, String) {
    let verifier = random_url_safe(64); // 86 characters, inside RFC 7636's 43..128
    let challenge = URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()));
    (verifier, challenge)
}

pub fn authorization_url(client: &Client, redirect: &str, state: &str, challenge: &str) -> String {
    let mut url = url::Url::parse(AUTH_ENDPOINT).expect("static URL");
    url.query_pairs_mut()
        .append_pair("client_id", &client.client_id)
        .append_pair("redirect_uri", redirect)
        .append_pair("response_type", "code")
        .append_pair("scope", "openid email profile")
        .append_pair("code_challenge", challenge)
        .append_pair("code_challenge_method", "S256")
        .append_pair("state", state)
        .append_pair("prompt", "select_account");
    url.into()
}

/// Parses `GET /?code=..&state=.. HTTP/1.1`; None for other requests (a browser may ask for /favicon.ico).
pub fn parse_redirect(request_line: &str) -> Option<Vec<(String, String)>> {
    let target = request_line.split_whitespace().nth(1)?;
    let url = url::Url::parse(&format!("http://127.0.0.1{target}")).ok()?;
    if url.path() != "/" {
        return None;
    }
    Some(url.query_pairs().map(|(k, v)| (k.into_owned(), v.into_owned())).collect())
}

fn respond(stream: &mut TcpStream, ok: bool) {
    let (title, text) = if ok {
        ("Signed in", "You are signed in to Vixana. You can close this tab and go back to the app.")
    } else {
        ("Sign-in failed", "Vixana could not finish signing in. Go back to the app and try again.")
    };
    let body = format!(
        "<!doctype html><meta charset=utf-8><title>{title}</title>\
         <body style=\"font-family:system-ui;background:#0f1117;color:#e6e6e6;display:grid;place-items:center;height:100vh;margin:0\">\
         <div style=\"text-align:center\"><h2>{title}</h2><p>{text}</p></div>"
    );
    let _ = write!(
        stream,
        "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
        body.len(),
        body
    );
}

fn wait_for_code(listener: TcpListener, state: &str) -> Result<String, String> {
    listener.set_nonblocking(true).map_err(|e| e.to_string())?;
    let deadline = Instant::now() + TIMEOUT;
    while Instant::now() < deadline {
        match listener.accept() {
            Ok((mut stream, _)) => {
                stream.set_nonblocking(false).ok();
                stream.set_read_timeout(Some(Duration::from_secs(10))).ok();
                let mut line = String::new();
                if BufReader::new(&stream).read_line(&mut line).is_err() {
                    continue;
                }
                let Some(params) = parse_redirect(&line) else {
                    let _ = stream.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                    continue;
                };
                let get = |k: &str| params.iter().find(|(key, _)| key == k).map(|(_, v)| v.clone());
                if let Some(error) = get("error") {
                    respond(&mut stream, false);
                    return Err(if error == "access_denied" { "Sign-in was cancelled.".into() } else { format!("Google said: {error}") });
                }
                if get("state").as_deref() != Some(state) {
                    respond(&mut stream, false);
                    return Err("Sign-in answer did not match this request; please try again.".into());
                }
                let code = get("code").ok_or("Google sent no sign-in code")?;
                respond(&mut stream, true);
                return Ok(code);
            }
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => std::thread::sleep(Duration::from_millis(100)),
            Err(e) => return Err(e.to_string()),
        }
    }
    Err("Sign-in timed out after 5 minutes.".into())
}

#[derive(Deserialize)]
struct TokenResponse {
    id_token: Option<String>,
    error: Option<String>,
    error_description: Option<String>,
}

fn exchange(client: &Client, code: &str, verifier: &str, redirect: &str) -> Result<String, String> {
    let resp = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| e.to_string())?
        .post(TOKEN_ENDPOINT)
        .form(&[
            ("client_id", client.client_id.as_str()),
            ("client_secret", client.client_secret.as_str()),
            ("code", code),
            ("code_verifier", verifier),
            ("grant_type", "authorization_code"),
            ("redirect_uri", redirect),
        ])
        .send()
        .map_err(|e| format!("Cannot reach Google: {e}"))?;
    let body: TokenResponse = resp.json().map_err(|e| e.to_string())?;
    match (body.id_token, body.error) {
        (Some(token), _) => Ok(token),
        (None, Some(err)) => Err(format!("Google refused the sign-in: {}", body.error_description.unwrap_or(err))),
        (None, None) => Err("Google returned no ID token".into()),
    }
}

/// Runs the whole flow (blocking; call it off the UI thread).
pub fn sign_in(client: &Client) -> Result<SignInResult, String> {
    let listener = TcpListener::bind("127.0.0.1:0").map_err(|e| e.to_string())?;
    let port = listener.local_addr().map_err(|e| e.to_string())?.port();
    let redirect = format!("http://127.0.0.1:{port}");
    let (verifier, challenge) = pkce_pair();
    let state = random_url_safe(24);
    open::that_detached(authorization_url(client, &redirect, &state, &challenge))
        .map_err(|e| format!("Cannot open the browser: {e}"))?;
    let code = wait_for_code(listener, &state)?;
    Ok(SignInResult { id_token: exchange(client, &code, &verifier, &redirect)? })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pkce_matches_rfc7636() {
        let (v, c) = pkce_pair();
        assert!((43..=128).contains(&v.len()));
        assert_eq!(c, URL_SAFE_NO_PAD.encode(Sha256::digest(v.as_bytes())));
    }

    #[test]
    fn redirect_parsing() {
        let p = parse_redirect("GET /?state=abc&code=4%2F0x HTTP/1.1").unwrap();
        assert!(p.contains(&("code".into(), "4/0x".into())));
        assert!(parse_redirect("GET /favicon.ico HTTP/1.1").is_none());
    }

    #[test]
    fn url_has_pkce_and_loopback() {
        let c = Client { client_id: "id".into(), client_secret: String::new() };
        let u = authorization_url(&c, "http://127.0.0.1:5000", "st", "ch");
        assert!(u.contains("code_challenge_method=S256") && u.contains("redirect_uri=http%3A%2F%2F127.0.0.1%3A5000"));
    }

    #[test]
    fn state_mismatch_is_rejected() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let t = std::thread::spawn(move || wait_for_code(listener, "expected"));
        let mut s = TcpStream::connect(("127.0.0.1", port)).unwrap();
        s.write_all(b"GET /?state=other&code=x HTTP/1.1\r\n\r\n").unwrap();
        assert!(t.join().unwrap().unwrap_err().contains("did not match"));
    }
}
