//! hearthside.log, as clients/desktop/src/main/log.mjs writes it: one line at once, 128 KB and one before it, never a token.
use std::{fs, io::Write, path::PathBuf, sync::Mutex};
use windows::Win32::System::SystemInformation::{GetLocalTime, GetSystemTime};

const MAX: u64 = 128 * 1024;

pub struct Log {
    file: PathBuf,
    secrets: Mutex<Vec<String>>,
    pub previous: String,
}

fn stamp() -> String {
    let (l, u) = unsafe { (GetLocalTime(), GetSystemTime()) };
    let mut off = (l.wHour as i32 * 60 + l.wMinute as i32) - (u.wHour as i32 * 60 + u.wMinute as i32);
    if off > 14 * 60 { off -= 1440 } else if off < -12 * 60 { off += 1440 }
    format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:03}{}{:02}:{:02}", l.wYear, l.wMonth, l.wDay, l.wHour, l.wMinute, l.wSecond, l.wMilliseconds,
        if off < 0 { '-' } else { '+' }, off.abs() / 60, off.abs() % 60)
}

impl Log {
    pub fn new(dir: &std::path::Path) -> Self {
        let file = dir.join("hearthside.log");
        let mut log = Log { file, secrets: Mutex::default(), previous: String::new() };
        let last = |p: &std::path::Path| fs::read(p).ok().and_then(|b| String::from_utf8_lossy(&b).lines().rfind(|l| !l.is_empty()).map(str::to_string));
        log.previous = match last(&log.file).or_else(|| last(&log.file.with_extension("log.1"))) {
            None => "none (no log before)".into(),
            Some(l) if l.split(' ').nth(2) == Some("exit") => "ended with exit".into(),
            Some(l) => format!("no exit line; its last line: {}", log.clean(&l)),
        };
        log
    }

    pub fn hide(&self, secret: &str) {
        self.secrets.lock().unwrap().push(secret.to_string());
    }

    fn clean(&self, text: &str) -> String {
        let mut t = text.to_string();
        for s in self.secrets.lock().unwrap().iter() { t = t.replace(s.as_str(), "[secret]"); }
        let token = |c: char| c.is_ascii_alphanumeric() || "_.~+/=-".contains(c);
        let mut after_bearer = false;
        let words: Vec<String> = t.split_whitespace().map(|w| {
            let hide = std::mem::replace(&mut after_bearer, w.eq_ignore_ascii_case("bearer"));
            if hide { return "[secret]".to_string(); }
            let mut out = String::new();
            let mut run = String::new();
            for c in w.chars().chain(['\0']) {
                if token(c) { run.push(c); continue; }
                out.push_str(if run.len() >= 40 { "[long]" } else { &run });
                run.clear();
                if c != '\0' { out.push(c); }
            }
            out
        }).collect();
        words.join(" ").chars().take(300).collect()
    }

    pub fn write(&self, event: &str, detail: &str) {
        let line = format!("{}\n", format!("{} {} {} {}", stamp(), std::process::id(), event, self.clean(detail)).trim_end());
        if fs::metadata(&self.file).map(|m| m.len()).unwrap_or(0) + line.len() as u64 > MAX {
            let _ = fs::rename(&self.file, self.file.with_extension("log.1"));
        }
        if let Ok(mut f) = fs::OpenOptions::new().create(true).append(true).open(&self.file) { let _ = f.write_all(line.as_bytes()); }
    }
}
