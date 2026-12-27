//! The line to the server: fetch() of the window (host/host.mjs), with the address and the token put on here. The window gives a method and a path
//! of the table the app's own calls are made from (core/calls.mjs PATHS) and gets the status and then the body in pieces; it can reach nothing else, and never
//! reads the token back. A part of this PC (house.json parts) is reached the same way, by its name.
use crate::Core;
use hearthside_rules::asked_ok;
use serde_json::{Value, json};
use std::{collections::HashMap, sync::{Arc, LazyLock, Mutex}, time::Duration};
use tauri::{State, ipc::{InvokeBody, Request, Response}};
use tokio::sync::{Mutex as Turn, watch};

#[derive(Clone)]
pub struct Access { pub url: String, pub token: String }

pub struct Open { stop: watch::Sender<bool>, body: Turn<Option<reqwest::Response>> }
#[derive(Default)]
pub struct Opened(pub Mutex<HashMap<String, Arc<Open>>>);
impl Opened {
    /// the page is gone: so is what it asked
    pub fn end(&self) { for (_, e) in self.0.lock().unwrap().drain() { let _ = e.stop.send(true); } }
}

static API: LazyLock<Value> = LazyLock::new(|| serde_json::from_str(include_str!("../stage/api.json")).expect("stage/api.json"));
const EARS: &str = "/v1/stt/transcribe";  // what a part of this PC is asked (core/near.mjs)
const MAX_EARS: usize = 4 << 20;

// a kept connection is let go before a server does it (5 s is usual): what is sent just then is lost, "forcibly closed"
pub fn client() -> reqwest::Client {
    reqwest::Client::builder().redirect(reqwest::redirect::Policy::none()).no_proxy().pool_idle_timeout(Duration::from_secs(3)).connect_timeout(Duration::from_secs(20)).build().expect("TLS of Windows")
}

pub async fn ask(core: &Core, access: &Access, method: &str, path: &str, kind: &str, body: Vec<u8>) -> Result<reqwest::Response, String> {
    let method = reqwest::Method::from_bytes(method.as_bytes()).map_err(|e| e.to_string())?;
    let mut q = core.client.request(method, format!("{}{path}", access.url.trim_end_matches('/')));
    if !access.token.is_empty() { q = q.bearer_auth(&access.token); }
    if !kind.is_empty() { q = q.header("content-type", kind); }
    if !body.is_empty() { q = q.body(body); }
    q.send().await.map_err(|e| {
        let mut why = e.to_string();
        let mut at: &dyn std::error::Error = &e;
        while let Some(s) = at.source() { why = s.to_string(); at = s; }
        core.log.write("http-failed", &why);  // the certificate, the name, the refusal: Electron's log had only "no link"
        why
    })
}

#[tauri::command]
pub async fn http(request: Request<'_>, core: State<'_, Core>, opened: State<'_, Opened>) -> Result<Value, String> {
    let head = |k: &str| request.headers().get(k).and_then(|v| v.to_str().ok()).unwrap_or("").to_string();
    let (id, trial, near, method, mut path, kind) = (head("x-id"), head("x-trial") == "1", head("x-near"), head("x-method"), head("x-path"), head("x-type"));
    let InvokeBody::Raw(body) = request.body() else { return Err("the body must be bytes".into()) };
    let access = if near.is_empty() {
        if !asked_ok(&API, &method, &path, &kind, body.len()) { core.log.write("refused", &format!("{method} {}", path.split('?').next().unwrap_or(""))); return Err("not a call of this app".into()); }
        (if trial { &core.trial } else { &core.live }).lock().unwrap().clone().ok_or("no server yet")?
    } else {
        if method != "POST" || kind != "application/json" || body.len() > MAX_EARS { return Err("not a call of this app".into()); }
        path = EARS.into();
        core.parts.iter().find(|p| p.0 == near).map(|p| p.1.clone()).ok_or("no such part")?
    };
    let (stop, mut stopped) = watch::channel(false);
    let entry = Arc::new(Open { stop, body: Turn::new(None) });
    opened.0.lock().unwrap().insert(id.clone(), entry.clone());
    let got = tokio::select! {
        r = ask(&core, &access, &method, &path, &kind, body.clone()) => r,
        _ = stopped.wait_for(|s| *s) => Err("stopped".into()),
    };
    match got {
        Ok(r) => {
            let kind = r.headers().get("content-type").and_then(|v| v.to_str().ok()).unwrap_or("application/octet-stream").to_string();
            let status = r.status().as_u16();
            *entry.body.lock().await = Some(r);
            Ok(json!({ "status": status, "type": kind }))
        }
        Err(e) => { opened.0.lock().unwrap().remove(&id); Err(e) }
    }
}

/// the next piece of the body; empty at its end
#[tauri::command]
pub async fn http_read(id: String, opened: State<'_, Opened>) -> Result<Response, String> {
    let entry = opened.0.lock().unwrap().get(&id).cloned().ok_or("not open")?;
    let mut stopped = entry.stop.subscribe();
    let mut body = entry.body.lock().await;
    let r = body.as_mut().ok_or("not open")?;
    let piece = tokio::select! {
        p = r.chunk() => p.map_err(|e| e.to_string()),
        _ = stopped.wait_for(|s| *s) => Err("stopped".into()),
    };
    match piece {
        Ok(Some(b)) => Ok(Response::new(b.to_vec())),
        Ok(None) => { opened.0.lock().unwrap().remove(&id); Ok(Response::new(Vec::<u8>::new())) }
        Err(e) => { opened.0.lock().unwrap().remove(&id); Err(e) }
    }
}

#[tauri::command]
pub fn http_cancel(id: String, opened: State<'_, Opened>) {
    if let Some(e) = opened.0.lock().unwrap().remove(&id) { let _ = e.stop.send(true); }
}
