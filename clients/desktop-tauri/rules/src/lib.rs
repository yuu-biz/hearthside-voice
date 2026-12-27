//! What the app allows and decides, without Windows and without Tauri: `cargo test -p hearthside-rules` runs on any machine.
//! The same rules as clients/desktop/src/main (house.mjs, rules.mjs, startup.mjs); both answer the cases of clients/desktop/test/cases.json.
//! They are here, and not in the window's JavaScript, because the window is what they hold back.
use serde_json::{Value, json};
use std::time::{Duration, SystemTime};
pub use url::Url;

type Res<T> = Result<T, String>;

// ----- house.json: a house's values over the app's own (stage/house.json, made from defaults.mjs) -----

#[derive(Clone, Debug, PartialEq)]
pub struct Part { pub name: String, pub url: String, pub token_file: String }

#[derive(Clone, Debug, Default)]
pub struct House {
    pub url: String,
    pub https: Vec<String>,
    pub http: Vec<String>,
    pub hint: String,
    pub moved_from: Vec<String>,
    pub pages: Vec<(String, String)>,
    /// (id, folder) of the versions this house shipped before
    pub before: Vec<(String, String)>,
    pub parts: Vec<Part>,
}

fn name_ok(s: &str) -> bool { !s.is_empty() && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b)) }

fn text(v: &Value, name: &str) -> Res<String> { v.as_str().map(str::to_string).ok_or(format!("house.json: {name} must be a string")) }

fn hosts(v: &Value, name: &str) -> Res<Vec<String>> {
    let all = v.as_array().map(|a| a.iter().map(|x| x.as_str().filter(|s| !s.is_empty() && !s.contains(|c: char| c == '/' || c.is_whitespace())).map(str::to_string)).collect::<Option<Vec<_>>>());
    all.flatten().ok_or(format!("house.json: {name} must be a list of host names"))
}

/// a part of this PC, never another machine's
fn local(url: &str) -> bool {
    ["http://127.0.0.1:", "http://localhost:", "http://[::1]:"].iter().find_map(|h| url.strip_prefix(h)).is_some_and(|p| (2..=5).contains(&p.len()) && p.bytes().all(|b| b.is_ascii_digit()))
}

impl House {
    pub fn settle(table: &Value, house: &Value) -> Res<House> {
        if !house.is_object() { return Err("house.json: must be an object".into()); }
        let of = |group: &str, key: &str| house[group].get(key).unwrap_or(&table[group][key]);
        let http = hosts(of("connect", "http"), "connect.http")?;
        if http.iter().any(|h| h == "*" || h.starts_with('.')) { return Err("house.json: connect.http names hosts exactly".into()); }
        let list = |v: &Value, name: &str| v.as_array().cloned().ok_or(format!("house.json: {name} must be a list"));
        let moved_from = list(of("connect", "moved_from"), "connect.moved_from")?.iter().map(|x| text(x, "connect.moved_from")).collect::<Res<Vec<_>>>()?;
        let url = text(of("connect", "url"), "connect.url")?;
        if !moved_from.is_empty() && url.is_empty() { return Err("house.json: connect.moved_from needs connect.url".into()); }
        let mut pages: Vec<(String, String)> = vec![];
        for (k, v) in [&table["pages"], &house["pages"]].into_iter().filter_map(Value::as_object).flatten() {
            let path = v.as_str().filter(|p| p.starts_with('/') && p.bytes().all(|b| b.is_ascii_alphanumeric() || b"_#./?=&-".contains(&b))).ok_or(format!("house.json: pages.{k} must be a path of the house's address"))?;
            pages.retain(|(n, _)| n != k);
            pages.push((k.clone(), path.into()));
        }
        let before = list(of("app", "before"), "app.before")?.iter().map(|x| match (x["id"].as_str(), x["dataDir"].as_str()) {
            (Some(id), Some(dir)) if !id.is_empty() && name_ok(dir) && !dir.bytes().all(|b| b == b'.') => Ok((id.to_string(), dir.to_string())),
            _ => Err("house.json: app.before must be a list of { id, dataDir }".to_string()),
        }).collect::<Res<Vec<_>>>()?;
        let mut parts: Vec<Part> = vec![];
        for p in list(house.get("parts").unwrap_or(&table["parts"]), "parts")? {
            let (name, url) = (p["name"].as_str().unwrap_or(""), p["url"].as_str().unwrap_or(""));
            if !name_ok(name) || name.len() > 64 || p["kind"] != "stt" || !local(url) || parts.iter().any(|x| x.name == name) { return Err(format!("house.json: parts: {name:?} must have a name of its own, the kind \"stt\", and a url http://127.0.0.1:<port>")); }
            parts.push(Part { name: name.into(), url: url.into(), token_file: p.get("token_file").map_or(Ok(String::new()), |v| text(v, "parts.token_file"))? });
        }
        Ok(House { url, https: hosts(of("connect", "https"), "connect.https")?, http, hint: text(of("connect", "hint"), "connect.hint")?, moved_from, pages, before, parts })
    }

    /// where the house may be, as its origin: https for the hosts it names (a name with a dot in front is a domain, "*" is any), http for those it names exactly
    pub fn address(&self, text: &str) -> Option<String> {
        let u = Url::parse(text).ok()?;
        if !u.username().is_empty() || u.password().is_some() || u.query().is_some_and(|q| !q.is_empty()) || u.fragment().is_some_and(|f| !f.is_empty()) || u.path() != "/" { return None; }
        let host = u.host_str()?;
        let ok = match u.scheme() {
            "https" => self.https.iter().any(|h| h == "*" || if h.starts_with('.') { host.ends_with(h.as_str()) } else { host == h }),
            "http" => self.http.iter().any(|h| h == host),
            _ => false,
        };
        ok.then(|| u.origin().ascii_serialization())
    }

    /// where an app set to `saved` is to be set now, when the house moved from there
    pub fn moved(&self, saved: &str) -> Option<String> {
        let origin = |x: &str| Url::parse(x).ok().map(|u| u.origin()).filter(|o| o.is_tuple()).map(|o| o.ascii_serialization());
        let (from, to) = (origin(saved)?, self.address(&self.url)?);
        (to != from && self.moved_from.iter().any(|x| origin(x).as_ref() == Some(&from))).then_some(to)
    }

    /// what the window is told of it
    pub fn shown(&self, parts: &[String]) -> Value {
        json!({ "connect": { "url": self.url, "https": self.https, "http": self.http, "hint": self.hint, "moved_from": self.moved_from },
            "pages": self.pages.iter().map(|(k, v)| (k.clone(), json!(v))).collect::<serde_json::Map<_, _>>(), "parts": parts })
    }
}

pub fn token_ok(t: &str) -> bool { (16..=200).contains(&t.len()) && t.bytes().all(|b| b.is_ascii_alphanumeric() || b"_.~+/=-".contains(&b)) }

// ----- what the window may ask of the server: the table of clients/desktop/src/core/calls.mjs (stage/api.json) -----

pub const MAX_SOUND: usize = 2 << 20;
pub const MAX_JSON: usize = 64 << 10;

/// `path` as the window gives it: /api/v1/... with a query or without one
pub fn asked_ok(table: &Value, method: &str, path: &str, kind: &str, size: usize) -> bool {
    let Some(rest) = path.strip_prefix("/api/v1/") else { return false };
    let (path, query) = rest.split_once('?').unwrap_or((rest, ""));
    if path.contains("..") || !query.bytes().all(|b| b.is_ascii_graphic() && !b"#\\".contains(&b)) { return false; }
    let have: Vec<&str> = path.split('/').collect();
    table.as_array().into_iter().flatten().any(|row| {
        let want: Vec<&str> = row[1].as_str().unwrap_or("?").split('/').collect();
        let sent = if row[2] == "sound" { kind == "audio/wav" && size <= MAX_SOUND } else { ["", "application/json"].contains(&kind) && size <= MAX_JSON };
        row[0] == method && sent && want.len() == have.len() && want.iter().zip(&have).all(|(w, h)| if *w == "*" { name_ok(h) } else { w == h })
    })
}

/// the file of an errand's result that the window draws (/files/<this>)
pub fn errand_file(p: &str) -> bool {
    let p = p.strip_prefix("companion/").unwrap_or(p);
    matches!(p.split('/').collect::<Vec<_>>()[..], ["errands", id, "files", n] if name_ok(id) && !id.contains("..") && (1..=3).contains(&n.len()) && n.bytes().all(|b| b.is_ascii_digit()))
}

// ----- the start: from which folder to carry over, and Windows' own record of what starts with it -----

/// the folders of the versions before, the one used last first (`used`: when its files were last written; none: no such folder)
pub fn by_use<T>(mut found: Vec<(T, Option<SystemTime>)>) -> Vec<T> {
    found.retain(|(_, used)| used.is_some());
    found.sort_by_key(|(_, used)| std::cmp::Reverse(*used));
    found.into_iter().map(|(x, _)| x).collect()
}

/// a value of HKCU's Run: what it starts, and whether Windows' own list has it switched on
#[derive(Clone, Debug, PartialEq)]
pub struct Entry { pub name: String, pub command: String, pub on: bool }
#[derive(Debug, PartialEq)]
pub struct Login { pub set: Option<bool>, pub remove: Vec<String> }

/// One value for all versions, named `id`. It is there when any version's was, it starts this exe, and it is on when any of them was on (what the
/// owner sees today: hearthside starts with Windows, or does not). The values of the other names go.
pub fn login(found: &[Entry], id: &str, command: &str) -> Login {
    let on = found.iter().any(|e| e.on);
    let same = found.iter().any(|e| e.name == id && e.command.eq_ignore_ascii_case(command) && e.on == on);
    Login { set: (!found.is_empty() && !same).then_some(on), remove: found.iter().filter(|e| e.name != id).map(|e| e.name.clone()).collect() }
}

/// The page went away: up to 5 times in 10 minutes it is loaded again 1 s, 2 s ... 5 s later; more than that, a minute. It never gives up (startup.mjs reloadAfter)
pub fn reload_after(times: &mut Vec<Duration>, now: Duration) -> Duration {
    times.retain(|t| now.saturating_sub(*t) < Duration::from_secs(600));
    times.push(now);
    Duration::from_secs(if times.len() <= 5 { times.len() as u64 } else { 60 })
}

#[cfg(test)]
mod tests {
    use super::*;
    const TABLE: &str = include_str!("../../stage/house.json");
    const API: &str = include_str!("../../stage/api.json");
    const CASES: &str = include_str!("../../../desktop/test/cases.json");
    fn read(s: &str) -> Value { serde_json::from_str(s).unwrap() }
    fn house(v: &Value) -> Res<House> { House::settle(&read(TABLE), v) }

    #[test]
    fn as_the_electron_version_answers() {
        let c = read(CASES);
        for x in c["addresses"].as_array().unwrap() { assert_eq!(house(&x["house"]).unwrap().address(x["url"].as_str().unwrap()).as_deref(), x["is"].as_str(), "{x}"); }
        for x in c["moves"].as_array().unwrap() { assert_eq!(house(&x["house"]).unwrap().moved(x["saved"].as_str().unwrap()).as_deref(), x["to"].as_str(), "{x}"); }
        for x in c["houses"].as_array().unwrap() { assert_eq!(house(&x["house"]).is_ok(), x["ok"].as_bool().unwrap(), "{x}"); }
    }

    #[test]
    fn the_window_asks_for_what_is_in_the_table_only() {
        let t = read(API);
        let ok = |m: &str, p: &str, k: &str, n: usize| asked_ok(&t, m, p, k, n);
        for (m, p) in [("GET", "device"), ("GET", "events"), ("GET", "memory/record?limit=40&before=1797340000.5"), ("PUT", "settings"), ("POST", "timers/t1"), ("POST", "errands/e1.ab/answer"), ("GET", "device/clips/a?v=2"), ("GET", "companion/errands/e1.ab/files/1")] {
            assert!(ok(m, &format!("/api/v1/{p}"), "", 0), "{m} {p}");
        }
        assert!(ok("POST", "/api/v1/device/wake?early=true", "audio/wav", MAX_SOUND));
        assert!(ok("POST", "/api/v1/conversation/chat", "application/json", 500));
        for (m, p, k, n) in [("DELETE", "/api/v1/device", "", 0), ("GET", "/api/v1/jobs", "", 0), ("POST", "/api/v1/jobs", "application/json", 2), ("GET", "/other", "", 0), ("GET", "/api/v1/device/../jobs", "", 0), ("GET", "/api/v1/errands/../files/1", "", 0),
            ("GET", "/api/v1/device/clips/%2e%2e", "", 0), ("GET", "/api/v1/device/clips/", "", 0), ("GET", "/api/v1/device?a=\\x", "", 0), ("GET", "/api/v1/device#x", "", 0), ("GET", "//example.org/api/v1/device", "", 0),
            ("POST", "/api/v1/device/wake", "audio/wav", MAX_SOUND + 1), ("POST", "/api/v1/device/wake", "application/json", 10), ("POST", "/api/v1/conversation/chat", "application/json", MAX_JSON + 1), ("POST", "/api/v1/conversation/chat", "text/html", 10)] {
            assert!(!ok(m, p, k, n), "{m} {p} {k} {n}");
        }
    }

    #[test]
    fn a_picture_of_an_errand_and_nothing_else() {
        for p in ["errands/e1.ab/files/1", "companion/errands/e1/files/12"] { assert!(errand_file(p), "{p}"); }
        for p in ["errands/../files/1", "errands/e1/files/", "errands/e1/files/1234", "errands/e1/files/a", "errands/e1", "settings", "errands/e1/files/1/2"] { assert!(!errand_file(p), "{p}"); }
    }

    #[test]
    fn a_token_has_the_form_of_one() {
        assert!(token_ok("abcdefghijklmnopqrstuvwxyz012345"));
        for t in ["short", "has space in it 0123456789", "x\r\nHost: evil 0123456789", ""] { assert!(!token_ok(t)); }
    }

    #[test]
    fn carried_over_from_the_one_used_last() {
        let at = |s| Some(SystemTime::UNIX_EPOCH + Duration::from_secs(s));
        assert_eq!(by_use(vec![("electron", at(10)), ("trial", at(20)), ("old", None)]), ["trial", "electron"]);
        assert_eq!(by_use(vec![("electron", at(30)), ("trial", at(20))]), ["electron", "trial"]);
        assert!(by_use(vec![("electron", None)]).is_empty());
    }

    #[test]
    fn one_value_starts_it_with_windows() {
        let e = |name: &str, command: &str, on| Entry { name: name.into(), command: command.into(), on };
        let me = r#""C:\new\hearthside.exe" --hidden"#;
        assert_eq!(login(&[], "hearthside", me), Login { set: None, remove: vec![] });
        assert_eq!(login(&[e("hearthside", me, true)], "hearthside", me), Login { set: None, remove: vec![] });
        assert_eq!(login(&[e("hearthside", r"C:\old\companion.exe --hidden", true)], "hearthside", me), Login { set: Some(true), remove: vec![] });
        assert_eq!(login(&[e("hearthside", r"C:\old\companion.exe --hidden", false)], "hearthside", me), Login { set: Some(false), remove: vec![] });
        assert_eq!(login(&[e("hearthside-tauri", "x", true)], "hearthside", me), Login { set: Some(true), remove: vec!["hearthside-tauri".into()] });
        assert_eq!(login(&[e("hearthside", "x", false), e("hearthside-tauri", "x", true)], "hearthside", me), Login { set: Some(true), remove: vec!["hearthside-tauri".into()] });
        assert_eq!(login(&[e("hearthside", me, false), e("hearthside-tauri", "x", false)], "hearthside", me), Login { set: None, remove: vec!["hearthside-tauri".into()] });
    }

    #[test]
    fn loaded_again_and_again_but_not_at_once() {
        let mut t = vec![];
        let s = Duration::from_secs;
        assert_eq!((0..7).map(|i| reload_after(&mut t, s(i))).collect::<Vec<_>>(), [s(1), s(2), s(3), s(4), s(5), s(60), s(60)]);
        assert_eq!(reload_after(&mut t, s(700)), s(1));
    }
}
