//! One hearthside at a time, whichever version: two would both open the microphone and both answer.
//! - The trial (0.0.x) has the lock of tauri-plugin-single-instance under the identifier "hearthside-tauri". This app keeps that identifier (tauri.conf.json),
//!   so the plugin itself hands a second start over, of this app or of the trial.
//! - The Electron version looks for a window named by its data folder before it starts (Chromium's ProcessSingleton). This app has such a window:
//!   the Electron version then hands its start over to it and ends.
//! - When one of them was there first, this app says so and does not start.
use crate::{Core, show_window};
use std::sync::OnceLock;
use tauri::{AppHandle, Manager};
use windows::{Win32::{Foundation::*, System::{DataExchange::COPYDATASTRUCT, LibraryLoader::GetModuleHandleW, Threading::*}, UI::{Shell::{FOLDERID_RoamingAppData, KF_FLAG_DEFAULT, SHGetKnownFolderPath}, WindowsAndMessaging::*}}, core::{HSTRING, PCWSTR, w}};

const MINE: PCWSTR = w!("hearthside-app-running");  // tells this app from the trial, which has the same lock
const CHROME: PCWSTR = w!("Chrome_MessageWindow");
static APP: OnceLock<AppHandle> = OnceLock::new();

/// the name Chromium gives the window: the data folder as Windows (not the environment) says it
fn folder() -> HSTRING {
    unsafe {
        let Ok(p) = SHGetKnownFolderPath(&FOLDERID_RoamingAppData, KF_FLAG_DEFAULT, None) else { return HSTRING::new() };
        let s = format!("{}\\hearthside", p.to_string().unwrap_or_default());
        windows::Win32::System::Com::CoTaskMemFree(Some(p.0 as _));
        HSTRING::from(s)
    }
}

/// the Electron version's window, not the one this app made
fn electron() -> bool {
    let (name, mut last) = (folder(), None);
    unsafe {
        while let Ok(h) = FindWindowExW(Some(HWND_MESSAGE), last, CHROME, &name) {
            let mut pid = 0;
            GetWindowThreadProcessId(h, Some(&mut pid));
            if pid != std::process::id() { return true; }
            last = Some(h);
        }
    }
    false
}

/// which other version runs. Nothing is said of this app itself: the plugin sees to that
pub fn running() -> Option<&'static str> {
    unsafe {
        if let Ok(h) = OpenMutexW(SYNCHRONIZATION_SYNCHRONIZE, false, MINE) { let _ = CloseHandle(h); return None; }
        if electron() { return Some("the Electron version"); }
        FindWindowW(w!("hearthside-tauri-sic"), w!("hearthside-tauri-siw")).is_ok().then_some("the trial version")
    }
}

unsafe extern "system" fn heard(h: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    if msg != WM_COPYDATA { return unsafe { DefWindowProcW(h, msg, w, l) }; }
    let data = unsafe { &*(l.0 as *const COPYDATASTRUCT) };
    // the command line of the other one, in UTF-16: is "--hidden" in it
    let text: Vec<u8> = if data.lpData.is_null() { vec![] } else { unsafe { std::slice::from_raw_parts(data.lpData as *const u8, data.cbData as usize) }.iter().copied().filter(|b| *b != 0).collect() };
    let hidden = String::from_utf8_lossy(&text).contains("--hidden");
    if let Some(app) = APP.get() {
        app.state::<Core>().log.write("second-instance", if hidden { "the Electron version, --hidden" } else { "the Electron version, by hand" });
        if !hidden { show_window(app); }
    }
    LRESULT(1)  // taken: the other one ends
}

/// this app is the one that runs, from here on. False when the Electron version came first after all
pub fn claim(app: AppHandle) -> bool {
    let _ = APP.set(app);
    let (said, made) = std::sync::mpsc::channel();
    std::thread::spawn(move || unsafe {
        let _ = CreateMutexW(None, false, MINE);  // kept until the process ends
        let me = HINSTANCE(GetModuleHandleW(None).map(|m| m.0).unwrap_or_default());
        RegisterClassW(&WNDCLASSW { lpfnWndProc: Some(heard), hInstance: me, lpszClassName: CHROME, ..Default::default() });
        let there = CreateWindowExW(WINDOW_EX_STYLE(0), CHROME, &folder(), WINDOW_STYLE(0), 0, 0, 0, 0, Some(HWND_MESSAGE), None, Some(me), None);
        if let (Err(e), Some(app)) = (&there, APP.get()) { app.state::<Core>().log.write("others", &e.message()); }
        let _ = said.send(());
        let mut m = MSG::default();
        while GetMessageW(&mut m, None, 0, 0).as_bool() { DispatchMessageW(&m); }
    });
    let _ = made.recv();
    // looked at for a while: when this app has started itself again (WebView2 went away), the process before may still be ending
    (0..10).any(|i| { if i > 0 { std::thread::sleep(std::time::Duration::from_millis(200)); } !electron() })
}
