// A small log in the app's data folder (hearthside.log), for the day the app ends and says nothing: why it started, what the line to the
// server did, what Windows did (sleep, lock, the end of a session), what Electron said went wrong, and how it ended. One line each,
// written at once (appendFileSync: a line is there even if the next moment is a crash), and the file does not grow: at `max` bytes it
// becomes hearthside.log.1 (the one before is replaced), so the two together are at most twice `max`.
// Never in it: the token, what was said, what was answered. Lines are cut to one short line of text, a `Bearer ...`, a long run of
// token-like characters, and any secret given to hide() are replaced. Nothing here throws: a log that cannot be written is no reason to stop.
import { appendFileSync, closeSync, existsSync, fstatSync, mkdirSync, openSync, readSync, renameSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";

export const NAME = "hearthside.log";
const WIDTH = 300;
const stamp = (d) => {
  const p = (n, w = 2) => String(n).padStart(w, "0"), o = -d.getTimezoneOffset(), a = Math.abs(o);
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}${o < 0 ? "-" : "+"}${p(a / 60 | 0)}:${p(a % 60)}`;
};

// what went wrong, as a short text: the name and message, and the first lines of where (the stack names the app's files, not what was said).
// A place is its file's name alone: the folders before it would be a long run that clean() hides, and on Windows they name the user
export function describe(e, lines = 4) {
  if (e instanceof Error) return [`${e.name}: ${e.message}`, ...String(e.stack || "").split("\n").slice(1, 1 + lines).map((l) => l.trim().replace(/[^\s()]*[\\/]/g, ""))].join(" | ");
  try { return typeof e === "string" ? e : JSON.stringify(e); } catch { return String(e); }
}

// the last line of a log file (null when there is none), reading only its end
function lastLine(file) {
  let fd;
  try {
    fd = openSync(file, "r");
    const size = fstatSync(fd).size, n = Math.min(size, 4096), b = Buffer.alloc(n);
    readSync(fd, b, 0, n, size - n);
    return b.toString("utf8").split("\n").filter(Boolean).pop() ?? null;
  } catch { return null; } finally { if (fd !== undefined) try { closeSync(fd); } catch { /* nothing */ } }
}

export class Log {
  constructor(dir, { max = 128 * 1024, now = () => new Date(), pid = process.pid } = {}) {
    this.file = join(dir, NAME); this.old = this.file + ".1"; this.max = max; this.now = now; this.pid = pid; this.secrets = new Set();
    try { mkdirSync(dir, { recursive: true }); } catch { /* the write says it */ }
    // how the run before ended: the last line it wrote (its end is a line `exit` or `quit`)
    this.before = lastLine(this.file) ?? (existsSync(this.old) ? lastLine(this.old) : null);
  }

  hide(secret) { if (typeof secret === "string" && secret.length >= 8) this.secrets.add(secret); }

  clean(text) {
    let t = String(text ?? "");
    for (const s of this.secrets) t = t.split(s).join("[secret]");
    return t.replace(/\s+/g, " ").replace(/\bBearer\s+\S+/gi, "Bearer [secret]").replace(/[\w.~+/=-]{40,}/g, "[long]").trim().slice(0, WIDTH);
  }

  // "the run before ended without a line `exit`": what is known of it, for the first lines of this one
  previous() {
    if (this.before === null) return "none (no log before)";
    if (["exit", "quit"].includes(this.before.split(" ")[2])) return "ended with exit";  // Electron says `exit` and then `quit`, or the other way: either is the end it chose
    return `no exit line; its last line: ${this.clean(this.before)}`;
  }

  write(event, detail = "") {
    try {
      const line = `${stamp(this.now())} ${this.pid} ${event} ${this.clean(detail)}`.trimEnd() + "\n";
      let size = 0;
      try { size = statSync(this.file).size; } catch { /* not there yet */ }
      if (size + Buffer.byteLength(line) > this.max) { rmSync(this.old, { force: true }); renameSync(this.file, this.old); }  // bytes, not characters (Japanese is 3 bytes each)
      appendFileSync(this.file, line, { mode: 0o600 });
    } catch { /* see above */ }
  }
}

// What the line to the server did, as lines worth keeping: when it goes down and comes back, not every try of a server that stays
// down (a try each 30 s for hours would be the whole log). feed({ up, error, refused }) -> a text, or null when it is nothing new.
export class LinkNote {
  constructor(now = Date.now) { this.now = now; this.up = null; this.tries = 0; this.since = 0; this.error = ""; }
  feed(e) {
    const at = this.now();
    if (e.up) {
      const was = this.up, tries = this.tries, since = this.since;
      this.up = true; this.tries = 0; this.error = "";
      if (was === true) return null;
      return was === false ? `up again after ${Math.round((at - since) / 1000)} s and ${tries} tries` : "up";
    }
    const error = String(e.error ?? "") + (e.refused ? " (refused)" : "");
    if (this.up !== false) { this.up = false; this.since = at; this.tries = 1; this.error = error; return `down: ${error}`; }
    this.tries++;
    const changed = error !== this.error; this.error = error;
    if (changed) return `still down, now: ${error} (try ${this.tries})`;
    return /^10+$/.test(String(this.tries)) ? `still down (try ${this.tries}, ${Math.round((at - this.since) / 1000)} s)` : null;
  }
}
