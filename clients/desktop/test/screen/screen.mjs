// 4 層（docs/testing.md）: 画面を起こして押す試験。本物の Electron（Linux、仮の画面 xvfb）で PC アプリを起こし、flow.mjs の操作と確認をする。
// 橋（preload）と画面の間の抜け、押したことがサーバーとこの PC の設定に届くか、を見る。GPU もモデルも使わない。Windows の実機でしか分からない物は見ない。
//
//   xvfb-run -a node test/screen/screen.mjs          ELECTRON=<electron の実行ファイル>（無ければ node_modules/electron の物）
//
// 通れば 0、外れがあれば 1。外れは全部数えてから終わる。
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { bad, made, run } from "./flow.mjs";

const HERE = dirname(fileURLToPath(import.meta.url)), APP = join(HERE, "..", ".."), require = createRequire(import.meta.url);
const { _electron } = require("playwright-core");
const ELECTRON = process.env.ELECTRON || join(APP, "node_modules", "electron", "dist", "electron");
if (!existsSync(ELECTRON)) { console.error(`no Electron at ${ELECTRON} (ELECTRON=... or: node node_modules/electron/install.js)`); process.exit(2); }

const data = mkdtempSync(join(tmpdir(), "hearthside-screen-"));
const { WAYLAND_DISPLAY: _, ...ENV } = process.env;  // the picture is xvfb's (X), whatever the desktop this is run from has
const launch = () => _electron.launch({ executablePath: ELECTRON, args: [APP, "--no-sandbox", "--disable-gpu", "--ozone-platform=x11", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  env: { ...ENV, ELECTRON_RUN_AS_NODE: "", DBUS_SESSION_BUS_ADDRESS: "unix:path=/nonexistent"  /* no keyring to ask: a CI machine has none */, COMPANION_TEST: "1", COMPANION_PLAIN: "1", COMPANION_DATA: data } });
let app = null;
const electron = {
  dir: data, login: false, ends: ["before-quit", "will-quit", "quit", "exit"],
  async start() { app = await launch(); return app.firstWindow(); },
  async stop() { await app.close(); app = null; },
  logText: () => readFileSync(join(data, "hearthside.log"), "utf8"),
  tray: () => app.evaluate(() => globalThis.test.menuItems().map((x) => ({ label: x.label, sub: (x.submenu || []).map((y) => [y.label, y.checked]) }))),
  fromTray: (what) => app.evaluate((_, w) => globalThis.test.pc(w), what),
  visible: () => app.evaluate(() => globalThis.test.win.isVisible()),
  saveTo: (path) => app.evaluate((_, p) => globalThis.test.saveTo(p), path),
};
try { await run(electron); } catch (e) {
  bad.push("exception"); console.log("NG   exception:", e?.stack || e);
} finally {
  try { await app?.close(); } catch { /* gone */ }
  made.close();
  rmSync(data, { recursive: true, force: true });
}
console.log(bad.length ? `\n${bad.length} NG: ${bad.join(" / ")}` : "\nall ok");
process.exit(bad.length ? 1 : 0);
