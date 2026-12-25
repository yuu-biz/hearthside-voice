// Two small files in the app's folder: settings.json (the token only as Windows encrypted it for this account) and
// counts.json (numbers by day). Written whole, then renamed into place.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export class Store {
  constructor(dir) { this.dir = dir; mkdirSync(dir, { recursive: true }); }
  read(name) { try { return JSON.parse(readFileSync(join(this.dir, name), "utf8")); } catch { return {}; } }
  write(name, value) {
    const p = join(this.dir, name);
    writeFileSync(p + ".tmp", JSON.stringify(value, null, 1), { mode: 0o600 });
    renameSync(p + ".tmp", p);
  }
}
