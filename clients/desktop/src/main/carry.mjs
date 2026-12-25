// Once, from the folder the app had before its id changed (defaults.mjs APP.before) to the folder it has now: settings.json (the
// sealed token, the choices), counts.json, and Local State, where Windows keeps the key that seals the token. The folder of
// before is left as it is (going back to the old version finds everything), and a mark in the new one says it was done, so that
// nothing is carried a second time. Called before the app is ready, while nothing has been written to the new folder.
import { cpSync, existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export const MARK = "carried-over.json";
// what Chromium makes again by itself: not carried
const AGAIN = new Set(["Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache", "GrShaderCache", "ShaderCache", "Crashpad", "blob_storage", "lockfile"]);
const isDir = (p) => { try { return statSync(p).isDirectory(); } catch { return false; } };

// -> null when there is nothing to do (done before, or no folder of before), else { from, files }. Throws when the copy fails:
// there is then no mark, and the next start goes on from where this stopped (what is already there is not written over).
export function carryOver(appData, app) {
  const to = join(appData, app.dataDir);
  if (existsSync(join(to, MARK))) return null;
  const from = app.before.map((b) => join(appData, b.dataDir)).find((d) => d !== to && isDir(d));
  if (!from) return null;
  mkdirSync(to, { recursive: true });
  const files = readdirSync(from).filter((f) => !AGAIN.has(f) && !f.startsWith("Singleton"));
  for (const f of files) cpSync(join(from, f), join(to, f), { recursive: true, force: false, errorOnExist: false, filter: (src) => !AGAIN.has(src.split(/[\\/]/).pop()) });
  writeFileSync(join(to, MARK), JSON.stringify({ from, at: new Date().toISOString(), files }, null, 1));
  return { from, files };
}
