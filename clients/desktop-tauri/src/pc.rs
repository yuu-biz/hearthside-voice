//! What Windows does and is asked: lock, sleep and the end of the session, starting with Windows, notices, where a file is saved.
use crate::{APP_ID, Core, NAME, show_window, tell};
use hearthside_rules::Entry;
use serde_json::json;
use std::{path::Path, sync::OnceLock};
use tauri::{AppHandle, Manager, WebviewWindow, ipc::{InvokeBody, Request}};
use windows::{Win32::{Foundation::*, Storage::EnhancedStorage::PKEY_AppUserModel_ID, System::{Com::{StructuredStorage::PROPVARIANT, *}, LibraryLoader::GetModuleHandleW, Power::RegisterSuspendResumeNotification, ProcessStatus::*, RemoteDesktop::*, Threading::GetCurrentProcess}, UI::{Shell::{PropertiesSystem::IPropertyStore, *}, WindowsAndMessaging::*}}, core::{HSTRING, Interface, PWSTR, w}};
use windows_registry::CURRENT_USER;

static APP: OnceLock<AppHandle> = OnceLock::new();

pub fn locked() -> bool {
    unsafe {
        let (mut p, mut n) = (PWSTR::null(), 0u32);
        if WTSQuerySessionInformationW(None, WTS_CURRENT_SESSION, WTSSessionInfoEx, &mut p, &mut n).is_err() || p.is_null() { return false; }
        let info = &*(p.0 as *const WTSINFOEXW);
        let locked = info.Level == 1 && info.Data.WTSInfoExLevel1.SessionFlags == 0;  // WTS_SESSIONSTATE_LOCK
        WTSFreeMemory(p.0 as _);
        locked
    }
}

unsafe extern "system" fn heard(h: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    // written here, in the words of the Electron version's log, so that it is there whatever the page does
    let say = |what: &str, words: &str| if let Some(app) = APP.get() { app.state::<Core>().log.write("power", words); tell(app, json!({ "power": what })); };
    match (msg, w.0 as u32) {
        (WM_WTSSESSION_CHANGE, WTS_SESSION_LOCK) => say("lock", "lock-screen"),
        (WM_WTSSESSION_CHANGE, WTS_SESSION_UNLOCK) => say("unlock", "unlock-screen"),
        (WM_POWERBROADCAST, PBT_APMSUSPEND) => say("suspend", "suspend"),
        (WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC) => say("resume", "resume"),
        (WM_ENDSESSION, 1) => if let Some(app) = APP.get() { app.state::<Core>().log.write("session-end", "Windows is ending the session"); },
        _ => {}
    }
    unsafe { DefWindowProcW(h, msg, w, l) }
}

/// a window of its own that nobody sees: a message-only window does not get what Windows sends to all
pub fn watch(app: AppHandle) {
    let _ = APP.set(app);
    std::thread::spawn(|| unsafe {
        let me = HINSTANCE(GetModuleHandleW(None).map(|m| m.0).unwrap_or_default());
        let class = w!("hearthside-power");
        RegisterClassW(&WNDCLASSW { lpfnWndProc: Some(heard), hInstance: me, lpszClassName: class, ..Default::default() });
        let made = CreateWindowExW(WINDOW_EX_STYLE(0), class, w!(""), WINDOW_STYLE(0), 0, 0, 0, 0, None, None, Some(me), None);
        let log = |what: &str| if let Some(app) = APP.get() { app.state::<Core>().log.write("power-watch", what); };
        let Ok(h) = made else { log("no window"); return };
        if let Err(e) = WTSRegisterSessionNotification(h, NOTIFY_FOR_THIS_SESSION) { log(&e.message()); }
        if let Err(e) = RegisterSuspendResumeNotification(HANDLE(h.0), DEVICE_NOTIFY_WINDOW_HANDLE) { log(&e.message()); }
        let mut m = MSG::default();
        while GetMessageW(&mut m, None, 0, 0).as_bool() { DispatchMessageW(&m); }
    });
}

// ----- starting with Windows: one value in HKCU's Run; what was switched off in Windows' own list is in StartupApproved (an odd first byte) -----

const RUN: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
const APPROVED: &str = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";
const TRIAL: &str = "hearthside-tauri";  // the value of the trial (0.0.x). The Electron version's has the name this app uses too

fn value(name: &str) -> Option<Entry> {
    let command = CURRENT_USER.open(RUN).and_then(|k| k.get_string(name)).ok()?;
    let off = CURRENT_USER.open(APPROVED).and_then(|k| k.get_value(name)).is_ok_and(|v| v.first().is_some_and(|b| b & 1 == 1));
    Some(Entry { name: name.into(), command, on: !off })
}
fn command() -> String { format!("\"{}\" --hidden", std::env::current_exe().unwrap_or_default().display()) }
fn drop_value(name: &str) {
    for k in [RUN, APPROVED] { if let Ok(k) = CURRENT_USER.create(k) { let _ = k.remove_value(name); } }
}
/// there, and switched on; or there, and off in Windows' own list (as the owner left it)
fn set_value(on: bool) -> windows_registry::Result<()> {
    CURRENT_USER.create(RUN)?.set_string(APP_ID, command())?;
    let k = CURRENT_USER.create(APPROVED)?;
    if on { let _ = k.remove_value(APP_ID); Ok(()) } else { k.set_bytes(APP_ID, windows_registry::Type::Bytes, &[3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]) }
}

pub fn login_is() -> bool { value(APP_ID).is_some_and(|e| e.on) }

#[tauri::command]
pub fn login(on: bool) -> Result<(), String> {
    if on { set_value(true).map_err(|e| e.message()) } else { drop_value(APP_ID); Ok(()) }
}

/// at the start: the value that starts hearthside with Windows is one, and starts this version; the shortcut in the start menu opens this version
pub fn follow(app: AppHandle) {
    let core = app.state::<Core>();
    let names = [APP_ID, TRIAL].into_iter().map(str::to_string).chain(core.house.before.iter().map(|b| b.0.clone()));
    let plan = hearthside_rules::login(&names.filter_map(|n| value(&n)).collect::<Vec<_>>(), APP_ID, &command());
    if let Some(on) = plan.set { core.log.write("login", &set_value(on).map(|_| format!("starts this version with Windows: {on}")).unwrap_or_else(|e| e.message())); }
    for n in &plan.remove { drop_value(n); core.log.write("login", &format!("removed the value {n}")); }
    std::thread::spawn(move || {
        let core = app.state::<Core>();
        let ids: Vec<&str> = std::iter::once(APP_ID).chain(core.house.before.iter().map(|b| b.0.as_str())).collect();
        if let Err(e) = shortcuts(&ids) { core.log.write("shortcut", &e.message()); }
    });
}

// ----- the start menu: one shortcut, named and marked as the Electron version's was -----

const NAMES_BEFORE: [&str; 2] = ["コンパニオン", "Electron"];  // startup.mjs, defaults.mjs APP.namesBefore

fn read_link(file: &Path) -> Option<(String, String)> {
    unsafe {
        let l: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).ok()?;
        l.cast::<IPersistFile>().ok()?.Load(&HSTRING::from(file), STGM_READ).ok()?;
        let mut to = [0u16; 1024];
        l.GetPath(&mut to, std::ptr::null_mut(), SLGP_RAWPATH.0 as u32).ok()?;
        let id = l.cast::<IPropertyStore>().ok()?.GetValue(&PKEY_AppUserModel_ID).ok()?.to_string();
        Some((String::from_utf16_lossy(&to[..to.iter().position(|c| *c == 0).unwrap_or(to.len())]), id))
    }
}

fn shortcuts(ids: &[&str]) -> windows::core::Result<()> {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
        let p = SHGetKnownFolderPath(&FOLDERID_Programs, KF_FLAG_DEFAULT, None)?;
        let dir = std::path::PathBuf::from(p.to_string().unwrap_or_default());
        CoTaskMemFree(Some(p.0 as _));
        let (file, exe) = (dir.join(format!("{NAME}.lnk")), std::env::current_exe().unwrap_or_default());
        if !read_link(&file).is_some_and(|(to, id)| to.eq_ignore_ascii_case(&exe.to_string_lossy()) && id == APP_ID) {
            let (l, to): (IShellLinkW, _) = (CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER)?, HSTRING::from(exe.as_path()));
            l.SetPath(&to)?;
            l.SetWorkingDirectory(&HSTRING::from(exe.parent().unwrap_or(&exe)))?;
            l.SetDescription(&HSTRING::from(NAME))?;
            l.SetIconLocation(&to, 0)?;
            let marks: IPropertyStore = l.cast()?;
            marks.SetValue(&PKEY_AppUserModel_ID, &PROPVARIANT::from(APP_ID))?;
            marks.Commit()?;
            l.cast::<IPersistFile>()?.Save(&HSTRING::from(file.as_path()), true)?;
        }
        for old in NAMES_BEFORE.map(|n| dir.join(format!("{n}.lnk"))) {
            if read_link(&old).is_some_and(|(_, id)| ids.contains(&id.as_str())) { let _ = std::fs::remove_file(old); }
        }
        Ok(())
    }
}

// ----- what is said without a window, and the browser -----

fn message(text: &str, kind: MESSAGEBOX_STYLE) -> MESSAGEBOX_RESULT {
    unsafe { MessageBoxW(None, &HSTRING::from(text), &HSTRING::from(NAME), kind | MB_SETFOREGROUND) }
}
pub fn say(text: &str) { message(text, MB_OK | MB_ICONINFORMATION); }

/// this PC has no WebView2: what is missing and where it is, in a window of Windows' own
pub fn ask_for_webview() {
    const AT: &str = "https://developer.microsoft.com/microsoft-edge/webview2/";
    let text = format!("この PC には、hearthside の画面を表示するための「Microsoft Edge WebView2 ランタイム」がありません。\n\n次のページの「エバーグリーン ブートストラップ」をインストールしてから、もう一度起動してください (無料)。\n{AT}\n\nこのページをブラウザーで開きますか?");
    if message(&text, MB_YESNO | MB_ICONWARNING) == IDYES { browse(AT); }
}

pub fn browse(url: &str) {
    if !url.starts_with("https://") && !url.starts_with("http://") { return; }
    unsafe { ShellExecuteW(None, w!("open"), &HSTRING::from(url), None, None, SW_SHOWNORMAL); }
}

/// what this process itself holds, MB
pub fn memory() -> usize {
    let mut m = PROCESS_MEMORY_COUNTERS::default();
    unsafe { let _ = GetProcessMemoryInfo(GetCurrentProcess(), &mut m, size_of::<PROCESS_MEMORY_COUNTERS>() as u32); }
    m.WorkingSetSize >> 20
}

// ----- notices: Windows shows them for an app whose id it knows (here by the registry; no shortcut in the start menu is needed) -----

pub fn name_it() {
    unsafe { let _ = SetCurrentProcessExplicitAppUserModelID(&HSTRING::from(APP_ID)); }
    if let Ok(k) = CURRENT_USER.create(format!(r"Software\Classes\AppUserModelId\{APP_ID}")) { let _ = k.set_string("DisplayName", NAME); }
}

#[tauri::command]
pub fn notice(app: AppHandle, title: String, body: String, silent: bool) -> Result<(), String> {
    use tauri_winrt_notification::{Sound, Toast};
    let toast = Toast::new(APP_ID).title(&title).text1(&body).sound(if silent { None } else { Some(Sound::Default) });
    toast.on_activated(move |_| { show_window(&app); Ok(()) }).show().map_err(|e| e.to_string())
}

// ----- 「保存」: where it goes is the owner's choice; nothing is written without it -----

fn choose(owner: isize, name: &str) -> windows::core::Result<Option<String>> {
    // the tests cannot press in Windows' dialog: they say the answer in a file (empty: 「キャンセル」). Only in an exe built for them
    #[cfg(feature = "test-hooks")]
    if let Ok(to) = std::fs::read_to_string(std::path::PathBuf::from(std::env::var_os("APPDATA").unwrap_or_default()).join("test-save-to")) { return Ok(Some(to).filter(|t| !t.is_empty())); }
    unsafe {
        let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
        let d: IFileSaveDialog = CoCreateInstance(&FileSaveDialog, None, CLSCTX_INPROC_SERVER)?;
        d.SetTitle(w!("ファイルを保存"))?;
        d.SetFileName(&HSTRING::from(name))?;
        if let Ok(to) = SHGetKnownFolderItem::<IShellItem>(&FOLDERID_Downloads, KF_FLAG_DEFAULT, None) { d.SetFolder(&to)?; }
        if let Err(e) = d.Show(Some(HWND(owner as _))) { return if e.code() == ERROR_CANCELLED.to_hresult() { Ok(None) } else { Err(e) }; }
        let p = d.GetResult()?.GetDisplayName(SIGDN_FILESYSPATH)?;
        let path = p.to_string().unwrap_or_default();
        CoTaskMemFree(Some(p.0 as _));
        Ok(Some(path))
    }
}

#[tauri::command]
pub async fn save_file(request: Request<'_>, win: WebviewWindow) -> Result<Option<String>, String> {
    let InvokeBody::Raw(bytes) = request.body().clone() else { return Err("the body must be bytes".into()) };
    let name = request.headers().get("x-name").and_then(|v| v.to_str().ok()).unwrap_or("file").to_string();
    let name = percent(&name);
    let owner = win.hwnd().map_err(|e| e.to_string())?.0 as isize;
    let (tx, rx) = tokio::sync::oneshot::channel();
    std::thread::spawn(move || {
        let r = choose(owner, &name).map_err(|e| e.message()).and_then(|to| match to {
            None => Ok(None),
            Some(p) => std::fs::write(&p, &bytes).map(|_| std::path::Path::new(&p).file_name().map(|f| f.to_string_lossy().into_owned())).map_err(|e| e.to_string()),
        });
        let _ = tx.send(r);
    });
    rx.await.map_err(|e| e.to_string())?
}

/// encodeURIComponent, back
pub fn percent(s: &str) -> String {
    let (b, mut out, mut i) = (s.as_bytes(), Vec::new(), 0);
    while i < b.len() {
        match (b[i], b.get(i + 1..i + 3).and_then(|h| std::str::from_utf8(h).ok()).and_then(|h| u8::from_str_radix(h, 16).ok())) {
            (b'%', Some(v)) => { out.push(v); i += 3; }
            (c, _) => { out.push(c); i += 1; }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}
