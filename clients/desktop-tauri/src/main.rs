//! hearthside's Windows app on Tauri: the window is clients/desktop/src/ui as it is, and this side holds what a page may not have:
//! the token and the line to the server (http.rs, secret.rs), the tray and the window, Windows' own events (pc.rs), the PC's sound (sound.rs).
#![windows_subsystem = "windows"]

mod carry;
mod http;
mod log;
mod others;
mod pc;
mod secret;
mod sound;

use http::Access;
use hearthside_rules::{House, errand_file, reload_after, token_ok};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, path::{Path, PathBuf}, sync::{LazyLock, Mutex, atomic::{AtomicBool, Ordering}}, time::{Duration, Instant}};
use tauri::{
    AppHandle, LogicalSize, Manager, PhysicalPosition, RunEvent, State, WebviewUrl, WebviewWindowBuilder, WindowEvent,
    http::{Response, StatusCode},
    image::Image,
    menu::{CheckMenuItem, IsMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::{NewWindowResponse, PermissionKind, PermissionResponse},
};
use windows::Win32::{
    Foundation::{HWND, LPARAM, POINT, WPARAM},
    UI::{Input::KeyboardAndMouse::ReleaseCapture, WindowsAndMessaging::{GetCursorPos, GetSystemMetrics, HTTOP, HTTOPLEFT, HTTOPRIGHT, PostMessageW, SM_CXSMICON, WM_NCLBUTTONDOWN}},
};

/// what Windows knows the app by (notices, the shortcut, the value that starts it): the Electron version's, so that there is one of each
pub const APP_ID: &str = "hearthside";
pub const NAME: &str = "hearthside";
/// the folder under %APPDATA% and %LOCALAPPDATA%: not the Electron version's (hearthside) nor the trial's (hearthside-tauri), which stay as they are
const FOLDER: &str = "hearthside-app";
/// the app's own values for house.json, from clients/desktop/src/main/defaults.mjs (scripts/stage.mjs)
static TABLE: LazyLock<Value> = LazyLock::new(|| serde_json::from_str(include_str!("../stage/house.json")).expect("stage/house.json"));
static STARTED: LazyLock<Instant> = LazyLock::new(Instant::now);

pub struct Core {
    dir: PathBuf,
    pub log: log::Log,
    pub house: House,
    pub parts: Vec<(String, Access)>,
    settings: Mutex<Value>,
    pub live: Mutex<Option<Access>>,
    pub trial: Mutex<Option<Access>>,
    pub client: reqwest::Client,
    why: Mutex<String>,
    greeted: AtomicBool,
}

pub fn read(dir: &Path, name: &str) -> Value {
    fs::read(dir.join(name)).ok().and_then(|b| serde_json::from_slice(&b).ok()).filter(Value::is_object).unwrap_or_else(|| json!({}))
}
pub fn write(dir: &Path, name: &str, v: &Value) -> Result<(), String> {
    let (p, t) = (dir.join(name), dir.join(format!("{name}.tmp")));
    fs::write(&t, serde_json::to_vec_pretty(v).map_err(|e| e.to_string())?).and_then(|_| fs::rename(&t, &p)).map_err(|e| e.to_string())
}

fn data() -> PathBuf { PathBuf::from(std::env::var_os("APPDATA").expect("APPDATA")) }

/// house.json beside the exe (docs: clients/desktop/README.md); none, or one that cannot be taken: the app's own values
fn house(log: &log::Log) -> House {
    let file = std::env::current_exe().ok().and_then(|e| Some(e.parent()?.join("house.json")));
    let own = || House::settle(&TABLE, &json!({})).expect("the app's own values");
    let Some(b) = file.and_then(|f| fs::read(f).ok()) else { return own() };
    let b = b.strip_prefix(b"\xef\xbb\xbf").unwrap_or(&b);  // Notepad's mark
    serde_json::from_slice(b).map_err(|e| format!("house.json: {e}")).and_then(|v| House::settle(&TABLE, &v)).unwrap_or_else(|e| { log.write("house", &e); own() })
}

/// the parts this PC runs itself, each with the token of its file; a file that cannot be read leaves that part out
fn parts(house: &House, log: &log::Log) -> Vec<(String, Access)> {
    house.parts.iter().filter_map(|p| {
        if p.token_file.is_empty() { return Some((p.name.clone(), Access { url: p.url.clone(), token: String::new() })); }
        let file = match p.token_file.strip_prefix('~') { Some(rest) => PathBuf::from(format!("{}{rest}", std::env::var("USERPROFILE").unwrap_or_default())), None => PathBuf::from(&p.token_file) };
        match fs::read_to_string(file) {
            Ok(t) => { let t = Some(t.trim().to_string()).filter(|t| token_ok(t)).unwrap_or_default(); if !t.is_empty() { log.hide(&t); } Some((p.name.clone(), Access { url: p.url.clone(), token: t })) }
            Err(e) => { log.write("near-token", &format!("{}: {}", p.name, e.kind())); None }
        }
    }).collect()
}

impl Core {
    fn new() -> Self {
        let dir = data().join(FOLDER);
        let _ = fs::create_dir_all(&dir);
        let log = log::Log::new(&dir);
        log.write("start", &format!("{APP_ID} {} tauri {} webview2 {} {}", env!("CARGO_PKG_VERSION"), tauri::VERSION, tauri::webview_version().unwrap_or_else(|e| format!("none: {e}")), if quiet(std::env::args()) { "--hidden" } else { "by hand" }));
        log.write("previous", &log.previous);
        let house = house(&log);
        let mut why = carry::over(&data(), &dir, &house, &log);
        let mut settings = read(&dir, "settings.json");
        if let Some(to) = settings["url"].as_str().and_then(|u| house.moved(u)) {  // the house moved: set once to where it is now
            log.write("moved", &format!("{} -> {to}", settings["url"].as_str().unwrap_or("")));
            settings["url"] = to.into();
            if let Err(e) = write(&dir, "settings.json", &settings) { log.write("keep-failed", &e); }
        }
        let url = settings["url"].as_str().and_then(|u| house.address(u)).or_else(|| house.address(&house.url));
        let live = match (url, settings["secret"].as_str()) {
            (Some(url), Some(s)) => match secret::unseal(s) {
                Ok(token) if token_ok(&token) => Some(Access { url, token }),
                r => { log.write("token", &r.err().unwrap_or_else(|| "not the form of a token".into())); why = "保存したトークンを読み取れませんでした。もう一度入力してください。".into(); None }
            },
            _ => None,
        };
        if let Some(a) = &live { log.hide(&a.token); }
        let parts = parts(&house, &log);
        Core { dir, log, house, parts, settings: Mutex::new(settings), live: Mutex::new(live), trial: Mutex::default(), client: http::client(), why: Mutex::new(why), greeted: AtomicBool::new(false) }
    }

    /// where the server is now
    fn url(&self) -> String { self.live.lock().unwrap().as_ref().map(|a| a.url.clone()).or_else(|| self.settings.lock().unwrap()["url"].as_str().and_then(|u| self.house.address(u))).unwrap_or_else(|| self.house.url.clone()) }
}

fn quiet(mut args: impl Iterator<Item = String>) -> bool { args.any(|a| a == "--hidden") }

// ----- what the window asks (host/host.mjs) -----

#[tauri::command]
fn boot(app: AppHandle, core: State<'_, Core>, opened: State<'_, http::Opened>, sound: State<'_, sound::Sound>) -> Value {
    sound.end();
    opened.end();  // those of a page that is gone
    if !core.greeted.swap(true, Ordering::Relaxed) && !quiet(std::env::args()) { show_window(&app); }
    let mut s = core.settings.lock().unwrap().clone();
    if let Some(o) = s.as_object_mut() { o.remove("secret"); }
    json!({ "settings": s, "counts": read(&core.dir, "counts.json"), "ready": core.live.lock().unwrap().is_some(), "url": core.url(), "house": core.house.shown(&core.parts.iter().map(|p| p.0.clone()).collect::<Vec<_>>()), "why": *core.why.lock().unwrap(),
        "locked": pc::locked(), "login": pc::login_is(), "seen": app.get_webview_window("main").is_some_and(|w| w.is_visible().unwrap_or(true)), "version": env!("CARGO_PKG_VERSION") })
}

/// settings.json and counts.json, whole. The address and the sealed token are this side's: what the window says of them is not taken
#[tauri::command]
fn keep(name: String, mut value: Value, core: State<'_, Core>) -> Result<(), String> {
    if name == "counts.json" { return write(&core.dir, &name, &value); }
    if name != "settings.json" { return Err("no such file".into()); }
    let mut now = core.settings.lock().unwrap();
    let o = value.as_object_mut().ok_or("not an object")?;
    for k in ["url", "secret"] { match now.get(k) { Some(v) => o.insert(k.into(), v.clone()), None => o.remove(k) }; }
    *now = value;
    write(&core.dir, &name, &now)
}

#[tauri::command]
fn note(event: String, detail: String, core: State<'_, Core>) {
    if event.len() <= 40 && event.bytes().all(|b| b.is_ascii_lowercase() || b == b'-') { core.log.write(&event, &detail); }
}

/// an address and a token to try (http with x-trial), and, when the server took them, to keep
#[tauri::command]
fn trial(url: String, token: String, core: State<'_, Core>) -> Result<(), String> {
    let url = core.house.address(&url).ok_or_else(|| core.house.hint.clone())?;
    if !token_ok(&token) { return Err("not the form of a token".into()); }
    core.log.hide(&token);
    *core.trial.lock().unwrap() = Some(Access { url, token });
    Ok(())
}
#[tauri::command]
fn adopt(core: State<'_, Core>) -> Result<(), String> {
    let a = core.trial.lock().unwrap().take().ok_or("nothing was tried")?;
    let sealed = secret::seal(&a.token)?;
    let mut s = core.settings.lock().unwrap();
    s["url"] = a.url.clone().into();
    s["secret"] = sealed.into();
    write(&core.dir, "settings.json", &s)?;
    *core.live.lock().unwrap() = Some(a);
    core.why.lock().unwrap().clear();
    Ok(())
}

/// a page of the house, in the browser: the ones of house.json only
#[tauri::command]
fn page(name: String, core: State<'_, Core>) {
    let of = |n: &str| core.house.pages.iter().find(|p| p.0 == n).map(|p| p.1.clone());
    let (path, url) = (of(&name).or_else(|| of("talk")), core.url());
    if let Some(path) = path && !url.is_empty() { pc::browse(&format!("{url}{path}")); }
}

// ----- the window -----

/// above the tray, at the edge of the work area of the screen the pointer is on
pub fn show_window(app: &AppHandle) {
    let Some(w) = app.get_webview_window("main") else { return };
    let at = app.cursor_position().ok().and_then(|p| app.monitor_from_point(p.x, p.y).ok().flatten()).or_else(|| app.primary_monitor().ok().flatten());
    if let (Some(m), Ok(size)) = (at, w.outer_size()) {
        let (a, gap) = (m.work_area(), (12.0 * m.scale_factor()) as i32);
        let _ = w.set_position(PhysicalPosition::new(a.position.x + a.size.width as i32 - size.width as i32 - gap, a.position.y + a.size.height as i32 - size.height as i32 - gap));
    }
    let _ = w.unminimize();
    let _ = w.show();
    let _ = w.set_focus();
    tell(app, json!({ "seen": true }));
}

#[tauri::command]
fn show(app: AppHandle) { show_window(&app); }
#[tauri::command]
fn hide(app: AppHandle) {
    if let Some(w) = app.get_webview_window("main") { let _ = w.hide(); }
    tell(&app, json!({ "seen": false }));
}

/// the window's edge was taken hold of inside the page (host.mjs): Windows goes on with it, as with an edge of its own
#[tauri::command]
fn resize(window: tauri::WebviewWindow, edge: String) -> Result<(), String> {
    let part = match edge.as_str() { "n" => HTTOP, "nw" => HTTOPLEFT, "ne" => HTTOPRIGHT, _ => return Err("no such edge".into()) };
    let h = window.hwnd().map_err(|e| e.to_string())?.0 as isize;
    window.run_on_main_thread(move || unsafe {
        let mut p = POINT::default();
        let _ = GetCursorPos(&mut p);
        let _ = ReleaseCapture();
        let _ = PostMessageW(Some(HWND(h as _)), WM_NCLBUTTONDOWN, WPARAM(part as usize), LPARAM(((p.y as u16 as isize) << 16) | p.x as u16 as isize));
    }).map_err(|e| e.to_string())
}

#[tauri::command]
fn shape(app: AppHandle, width: f64, height: f64, min: [f64; 2], resizable: bool, taskbar: bool) -> tauri::Result<()> {
    let Some(w) = app.get_webview_window("main") else { return Ok(()) };
    let (mut width, mut height) = (width, height);
    if let Some(m) = w.current_monitor()? {
        let a = m.work_area().size.to_logical::<f64>(m.scale_factor());
        (width, height) = (width.min(a.width - 24.0), height.min(a.height - 24.0));
    }
    w.set_resizable(true)?;
    w.set_min_size(Some(LogicalSize::new(min[0], min[1])))?;
    w.set_size(LogicalSize::new(width.max(min[0]), height.max(min[1])))?;
    w.set_resizable(resizable)?;
    w.set_skip_taskbar(!taskbar)?;
    if w.is_visible()? { show_window(&app); }
    Ok(())
}

/// something for the window to hear (window.__hearthside in host.mjs)
pub fn tell(app: &AppHandle, what: Value) {
    if let Some(w) = app.get_webview_window("main") { let _ = w.eval(format!("window.__hearthside?.({what})")); }
}

// ----- the tray: its lines are the window's, 「開く」 and 「終わる」 work without it -----

#[derive(Deserialize)]
struct Line { id: Option<String>, #[serde(default)] label: String, enabled: Option<bool>, checked: Option<bool>, #[serde(default)] items: Vec<Line> }

fn lines(app: &AppHandle, from: &[Line]) -> tauri::Result<Vec<Box<dyn IsMenuItem<tauri::Wry>>>> {
    from.iter().map(|l| -> tauri::Result<Box<dyn IsMenuItem<tauri::Wry>>> {
        let on = l.enabled.unwrap_or(true);
        Ok(match (&l.id, l.checked) {
            (None, _) => Box::new(PredefinedMenuItem::separator(app)?),
            (Some(id), _) if !l.items.is_empty() => {
                let inside = lines(app, &l.items)?;
                Box::new(Submenu::with_id_and_items(app, id.as_str(), &l.label, on, &inside.iter().map(|b| b.as_ref()).collect::<Vec<_>>())?)
            }
            (Some(id), Some(c)) => Box::new(CheckMenuItem::with_id(app, id.as_str(), &l.label, on, c, None::<&str>)?),
            (Some(id), None) => Box::new(MenuItem::with_id(app, id.as_str(), &l.label, on, None::<&str>)?),
        })
    }).collect()
}

pub fn picture(app: &AppHandle, face: &str, mark: bool) -> Option<Image<'static>> {
    let want = unsafe { GetSystemMetrics(SM_CXSMICON) };
    let size = [16, 20, 24, 32, 48].into_iter().find(|s| *s >= want).unwrap_or(48);
    let file = app.asset_resolver().get(format!("tray/{face}-{}-{size}.png", mark as u8))?;
    Image::from_bytes(&file.bytes).ok()
}

#[tauri::command]
fn tray(app: AppHandle, items: Vec<Line>, face: String, mark: bool, tip: String) -> tauri::Result<()> {
    let Some(t) = app.tray_by_id("main") else { return Ok(()) };
    let inside = lines(&app, &items)?;
    t.set_menu(Some(Menu::with_items(&app, &inside.iter().map(|b| b.as_ref()).collect::<Vec<_>>())?))?;
    if let Some(p) = picture(&app, &face, mark) { t.set_icon(Some(p))?; }
    t.set_tooltip(Some(tip))
}

fn quit(app: &AppHandle) {
    app.state::<Core>().log.write("before-quit", "");
    app.exit(0);
}

// ----- the files of the window, and the pictures with an errand's result (fetched here with the token; images only) -----

fn answer(status: u16, kind: &str, body: Vec<u8>) -> Response<Vec<u8>> {
    let mut r = Response::new(body);
    *r.status_mut() = StatusCode::from_u16(status).unwrap_or(StatusCode::BAD_GATEWAY);
    for (k, v) in [("content-type", kind), ("cache-control", "no-store"), ("x-content-type-options", "nosniff")] { if let Ok(v) = v.parse() { r.headers_mut().insert(k, v); } }
    r
}

async fn serve(app: AppHandle, method: String, path: String) -> Response<Vec<u8>> {
    if method != "GET" { return answer(404, "text/plain", vec![]); }
    if let Some(p) = path.strip_prefix("/files/") {
        let core = app.state::<Core>();
        let access = core.live.lock().unwrap().clone();
        let (true, Some(access)) = (errand_file(p), access) else { return answer(404, "text/plain", vec![]) };
        return match http::ask(&core, &access, "GET", &format!("/api/v1/{p}"), "", vec![]).await {
            Err(_) => answer(502, "text/plain", vec![]),
            Ok(r) => {
                let kind = r.headers().get("content-type").and_then(|v| v.to_str().ok()).unwrap_or("").split(';').next().unwrap_or("").trim().to_ascii_lowercase();
                let status = r.status().as_u16();
                if status != 200 { return answer(status, "text/plain", vec![]); }
                if !["image/png", "image/jpeg", "image/gif", "image/webp"].contains(&kind.as_str()) { return answer(415, "text/plain", vec![]); }
                match r.bytes().await { Ok(b) => answer(200, &kind, b.to_vec()), Err(_) => answer(502, "text/plain", vec![]) }
            }
        };
    }
    match app.asset_resolver().get(path) { Some(a) => answer(200, &a.mime_type.clone(), a.bytes), None => answer(404, "text/plain", vec![]) }
}

const INDEX: &str = "app://localhost/ui/index.html";
fn own(url: &reqwest::Url) -> bool { url.scheme() == "app" || url.host_str() == Some("app.localhost") }

fn open_window(app: &AppHandle) -> tauri::Result<()> {
    let local = PathBuf::from(std::env::var_os("LOCALAPPDATA").unwrap_or_default()).join(FOLDER);
    let start = WebviewWindowBuilder::new(app, "main", WebviewUrl::CustomProtocol(INDEX.parse().expect("a URL")));
    // the tests need a debugging port and a made-up microphone: only in an exe built for them, never in the one that is given away (Cargo.toml)
    #[cfg(feature = "test-hooks")]
    let start = start.additional_browser_args(&format!("--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --autoplay-policy=no-user-gesture-required {}", std::env::var("HEARTHSIDE_TEST_ARGS").unwrap_or_default()));
    let w = start
        .title(NAME).inner_size(344.0, 430.0).visible(false).decorations(false).resizable(false).maximizable(false).skip_taskbar(true)
        .use_https_scheme(true).data_directory(local)
        .browser_accelerator_keys(false).devtools(false).general_autofill_enabled(false).disable_drag_drop_handler()
        .on_navigation(own).on_new_window(|_, _| NewWindowResponse::Deny).on_download(|_, _| false)
        .on_permission_request(|_, kind| if matches!(kind, PermissionKind::Microphone) { PermissionResponse::Allow } else { PermissionResponse::Deny })
        .build()?;
    let a = app.clone();
    w.on_window_event(move |e| if let WindowEvent::CloseRequested { api, .. } = e { api.prevent_close(); hide(a.clone()); });
    // the page's process went away: load it again; WebView2 itself did: the app starts again.
    // And the microphone is allowed before the page asks: until then WebView2 names no device, and what was chosen looks unplugged (host.mjs waits for this)
    let (a, l, crashes) = (app.clone(), app.clone(), Mutex::new(Vec::new()));
    w.with_webview(move |v| {
        use webview2_com::{Microsoft::Web::WebView2::Win32::*, ProcessFailedEventHandler, SetPermissionStateCompletedHandler};
        use windows::core::{Interface, w};
        let gone = ProcessFailedEventHandler::create(Box::new(move |_, args| {
            let (mut kind, mut reason, mut code) = (COREWEBVIEW2_PROCESS_FAILED_KIND::default(), COREWEBVIEW2_PROCESS_FAILED_REASON::default(), 0);
            if let Some(args) = args { unsafe {
                args.ProcessFailedKind(&mut kind)?;
                if let Ok(more) = args.cast::<ICoreWebView2ProcessFailedEventArgs2>() { let _ = more.Reason(&mut reason); let _ = more.ExitCode(&mut code); }
            } }
            let core = a.state::<Core>();
            let (what, browser, page) = match kind {
                COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED => ("webview2-gone", true, false),
                COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED => ("render-process-gone", false, true),
                COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_UNRESPONSIVE => ("window-unresponsive", false, false),
                _ => ("child-process-gone", false, false),
            };
            core.log.write(what, &format!("kind {}, reason {}, exit code {code}", kind.0, reason.0));
            if !browser && !page { return Ok(()); }
            a.state::<http::Opened>().end();
            a.state::<sound::Sound>().end();
            if let Some(t) = a.tray_by_id("main") { let _ = t.set_icon(picture(&a, "offline", false)); let _ = t.set_tooltip(Some(format!("{NAME} — つながっていません"))); }
            // it never gives up, and does not turn in circles
            let wait = if browser { Duration::from_secs(if STARTED.elapsed() < Duration::from_secs(60) { 10 } else { 1 }) } else { reload_after(&mut crashes.lock().unwrap(), STARTED.elapsed()) };
            core.log.write("window-reload", &format!("in {} s", wait.as_secs()));
            let a = a.clone();
            std::thread::spawn(move || {
                std::thread::sleep(wait);
                if browser { a.restart(); }
                if let Some(Err(e)) = a.get_webview_window("main").map(|w| w.reload()) { a.state::<Core>().log.write("window-reload-failed", &e.to_string()); }
            });
            Ok(())
        }));
        let allowed = SetPermissionStateCompletedHandler::create(Box::new(|done| done));
        let set = || unsafe {
            let mut token = Default::default();
            let view = v.controller().CoreWebView2()?;
            view.add_ProcessFailed(&gone, &mut token)?;
            view.cast::<ICoreWebView2_13>()?.Profile()?.cast::<ICoreWebView2Profile4>()?
                .SetPermissionState(COREWEBVIEW2_PERMISSION_KIND_MICROPHONE, w!("https://app.localhost"), COREWEBVIEW2_PERMISSION_STATE_ALLOW, &allowed)
        };
        if let Err(e) = set() { l.state::<Core>().log.write("webview-set", &e.to_string()); }
    })?;
    Ok(())
}

/// One thread for everything that waits, the server's line among it. With tokio's usual many, the thread that reads a socket and the one that hears
/// Windows say "ready" can undo each other's marks and turn in circles for ten seconds and more, on Windows alone (tokio issue 8054, open in 1.55;
/// seen here with test/compare.mjs). On one thread the two take turns. What takes long goes to a thread of its own (pc.rs, sound.rs)
fn one_thread() {
    let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().expect("tokio");
    tauri::async_runtime::set(rt.handle().clone());
    std::thread::Builder::new().name("async".into()).spawn(move || rt.block_on(std::future::pending::<()>())).expect("a thread");
}

/// what has to be so before there is a window: WebView2 on this PC, and no other version running. False: this start ends here
fn may_start() -> bool {
    let hidden = quiet(std::env::args());
    let end = |why: &str| {
        let dir = data().join(FOLDER);
        let _ = fs::create_dir_all(&dir);
        let log = log::Log::new(&dir);
        log.write("not-started", why);
        log.write("exit", "code 0");
        false
    };
    if let Err(e) = tauri::webview_version() {
        let no = end(&format!("no WebView2: {e}"));
        pc::ask_for_webview();
        return no;
    }
    if let Some(other) = others::running() {
        let no = end(&format!("{other} is running"));
        if !hidden { pc::say("前のバージョンの hearthside が起動しています。\n\n画面右下のトレイにある hearthside のアイコンを右クリックし、「終わる」を選んでから、もう一度起動してください。"); }
        return no;
    }
    true
}

fn main() {
    let _ = *STARTED;
    pc::name_it();
    if !may_start() { return; }
    one_thread();
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            #[cfg(feature = "test-hooks")]
            if args.iter().any(|a| a == "--test-quit") { return quit(app); }
            let hidden = quiet(args.into_iter());
            if let Some(core) = app.try_state::<Core>() { core.log.write("second-instance", if hidden { "--hidden" } else { "by hand" }); }
            if !hidden { show_window(app); }
        }))
        .manage(http::Opened::default())
        .manage(sound::Sound::default())
        .register_asynchronous_uri_scheme_protocol("app", |ctx, request, responder| {
            let (app, method, path) = (ctx.app_handle().clone(), request.method().to_string(), request.uri().path().to_string());
            tauri::async_runtime::spawn(async move { responder.respond(serve(app, method, path).await) });
        })
        .invoke_handler(tauri::generate_handler![boot, keep, note, trial, adopt, page, show, hide, resize, shape, tray, http::http, http::http_read, http::http_cancel, sound::pc_sound_open, sound::pc_sound_close, pc::login, pc::notice, pc::save_file])
        .setup(|app| {
            let h = app.handle();
            app.manage(Core::new());  // after the plugin above: a second start ends before it writes anything
            if !others::claim(h.clone()) { h.state::<Core>().log.write("no-lock", "the Electron version is running: this one ends"); h.exit(0); return Ok(()); }
            let menu = Menu::with_items(h, &[&MenuItem::with_id(h, "open", "開く", true, None::<&str>)?, &MenuItem::with_id(h, "quit", "終わる", true, None::<&str>)?])?;
            let mut t = TrayIconBuilder::with_id("main").tooltip(NAME).menu(&menu).show_menu_on_left_click(false)
                .on_menu_event(|app, e| match e.id().as_ref() { "open" => show_window(app), "quit" => quit(app), id => tell(app, json!({ "menu": id })) })
                .on_tray_icon_event(|t, e| if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = e {
                    let app = t.app_handle();
                    if app.get_webview_window("main").is_some_and(|w| w.is_visible().unwrap_or(false)) { hide(app.clone()) } else { show_window(app) }
                });
            if let Some(p) = picture(h, "offline", false) { t = t.icon(p); }
            t.build(h)?;
            open_window(h)?;
            pc::watch(h.clone());
            pc::follow(h.clone());
            let a = h.clone();
            std::thread::spawn(move || loop {
                std::thread::sleep(Duration::from_secs(600));
                let shown = match a.get_webview_window("main").map(|w| w.is_visible()) { None => "gone", Some(Ok(false)) => "hidden", _ => "shown" };
                a.state::<Core>().log.write("alive", &format!("rss {} MB, window {shown}", pc::memory()));
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("tauri");
    app.run(|app, e| match e {
        RunEvent::ExitRequested { api, code: None, .. } => api.prevent_exit(),  // stays in the tray
        RunEvent::Exit => app.state::<Core>().log.write("exit", "code 0"),
        _ => {}
    });
}
