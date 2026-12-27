//! Once, from the versions before: the choices, the counts and the token. The Electron version (%APPDATA%\hearthside, or a folder a house shipped before)
//! and the trial (%APPDATA%\hearthside-tauri); of several, the one used last whose token can be read. Their folders are only read.
use crate::{log::Log, read, secret, write};
use hearthside_rules::{House, by_use, token_ok};
use serde_json::Value;
use std::{fs, path::{Path, PathBuf}, time::SystemTime};

/// when a version last ran: its log is written while it does
fn used(dir: &Path) -> Option<SystemTime> {
    if !dir.join("settings.json").exists() { return None; }
    ["hearthside.log", "settings.json", "counts.json"].iter().filter_map(|f| fs::metadata(dir.join(f)).ok()?.modified().ok()).max()
}

fn token(dir: &Path, s: &Value) -> Result<Option<String>, String> {
    let Some(saved) = ["secret", "token"].iter().find_map(|k| s[*k].as_str().filter(|x| !x.is_empty())) else { return Ok(None) };
    let t = if saved.starts_with("dpapi:") { secret::unseal(saved) } else { secret::from_electron(dir, saved) }?;
    if token_ok(&t) { Ok(Some(t)) } else { Err("not the form of a token".into()) }
}

/// into `dir`, when it has no settings yet. -> what the setup says when a token was there and could not be read
pub fn over(data: &Path, dir: &Path, house: &House, log: &Log) -> String {
    if dir.join("settings.json").exists() { return String::new(); }
    let names = ["hearthside", "hearthside-tauri"].into_iter().map(str::to_string).chain(house.before.iter().map(|b| b.1.clone()));
    let found = by_use(names.map(|n| data.join(n)).map(|d| { let u = used(&d); (d, u) }).collect::<Vec<(PathBuf, _)>>());
    let name = |d: &Path| d.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    let (mut from, mut unread) = (None, false);
    for d in &found {
        match token(d, &read(d, "settings.json")) {
            Ok(Some(t)) => { from = Some((d, Some(t))); break; }
            Ok(None) => log.write("carry-over", &format!("{}: no token", name(d))),
            Err(e) => { unread = true; log.write("carry-over", &format!("{}: the token could not be read: {e}", name(d))); }
        }
    }
    let Some((d, t)) = from.or_else(|| found.first().map(|d| (d, None))) else { return String::new() };
    let copy = || -> Result<(), String> {
        let mut s = read(d, "settings.json");
        let o = s.as_object_mut().ok_or("not an object")?;
        o.remove("token"); o.remove("secret");
        if let Some(t) = &t { o.insert("secret".into(), secret::seal(t)?.into()); }
        write(dir, "counts.json", &read(d, "counts.json"))?;
        write(dir, "settings.json", &s)  // last: with it, this is done
    };
    let with = if t.is_some() { "with the token" } else { "without a token" };
    log.write("carry-over", &copy().map(|_| format!("from {}, {with}", name(d))).unwrap_or_else(|e| format!("failed: {e}")));
    if t.is_none() && unread { "前のアプリのトークンを読み取れませんでした。もう一度入力してください。".into() } else { String::new() }
}
