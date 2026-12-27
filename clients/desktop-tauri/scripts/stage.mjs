// Puts together what goes into the exe, out of clients/desktop as it is (nothing there is changed, and no copy is kept in git):
//   stage/site/ui, core, main   the window and the logic of clients/desktop/src
//   stage/site/host             host/ (what Electron's main process and preload.cjs did, on the window's side)
//   stage/site/tray, icon.ico   the pictures of src/main/icons.mjs
//   stage/api.json, house.json  the calls the window may make (core/calls.mjs PATHS) and the app's own values (main/defaults.mjs), for the Rust side
//   node scripts/stage.mjs      first, in clients/desktop: npm ci --ignore-scripts && node scripts/build.mjs --release --fetch --vad-only
// Every change made on the way is in this file, and each must find what it looks for, or the staging stops.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { PATHS } from "../../desktop/src/core/calls.mjs";
import { APP, CONNECT, PAGES, PARTS } from "../../desktop/src/main/defaults.mjs";
import { ico, png } from "../../desktop/src/main/icons.mjs";

const HERE = dirname(dirname(fileURLToPath(import.meta.url))), SRC = join(HERE, "../desktop/src"), OUT = join(HERE, "stage"), SITE = join(OUT, "site");
if (!existsSync(join(SRC, "ui/vad/libspeech.wasm"))) throw new Error("clients/desktop/src/ui/vad is not there: node scripts/build.mjs --release --fetch --vad-only in clients/desktop first");
rmSync(OUT, { recursive: true, force: true }); mkdirSync(join(SITE, "main"), { recursive: true }); mkdirSync(join(SITE, "tray"));
for (const d of ["ui", "core"]) cpSync(join(SRC, d), join(SITE, d), { recursive: true });
cpSync(join(HERE, "host"), join(SITE, "host"), { recursive: true });

function change(file, from, to) {
  const p = join(SITE, file), text = readFileSync(p, "utf8");
  if (text.split(from).length !== 2) throw new Error(`${file}: "${from}" is not there exactly once`);
  writeFileSync(p, text.replace(from, () => to));
}
// the window's own rules let it reach itself only: its calls to the Rust side go to Tauri's address for them
change("ui/index.html", "connect-src 'self'", "connect-src 'self' ipc: http://ipc.localhost https://ipc.localhost");
writeFileSync(join(SITE, "ui/host.mjs"), 'import "../host/host.mjs";\n');  // the place the window keeps for it
writeFileSync(join(OUT, "api.json"), JSON.stringify(PATHS));
writeFileSync(join(OUT, "house.json"), JSON.stringify({ connect: CONNECT, pages: PAGES, app: { before: APP.before }, parts: PARTS }));

// the logic of the main process that needs no Electron: what it takes from Node is not called on the paths used here, and says so when it is
const names = new Set();
for (const f of ["log", "rules"]) {
  const text = readFileSync(join(SRC, "main", f + ".mjs"), "utf8").replace(/import \{([^}]*)\} from "node:\w+";/g, (_, list) => {
    for (const n of list.split(",")) names.add(n.trim());
    return `import {${list}} from "./no-node.mjs";`;
  });
  if (/from "node:/.test(text)) throw new Error(`main/${f}.mjs: an import of Node in a form not known here`);
  writeFileSync(join(SITE, "main", f + ".mjs"), text);
}
writeFileSync(join(SITE, "main/no-node.mjs"), [...names].sort().map((n) => `export const ${n} = () => { throw new Error("no Node here: ${n}"); };`).join("\n") + "\n");

// the tray's pictures: every face, with and without the mark, at the sizes Windows asks for (100 % to 300 %)
export const SIZES = [16, 20, 24, 32, 48];
const faces = ["waiting", "busy", "listening", "hearing", "waking", "thinking", "speaking", "muted", "nomic", "setup", "offline", "locked"];
for (const f of faces) for (const s of SIZES) for (const m of [0, 1]) writeFileSync(join(SITE, "tray", `${f}-${m}-${s}.png`), png(f, s, !!m));
writeFileSync(join(OUT, "icon.ico"), ico());
console.log("stage/ is ready");
