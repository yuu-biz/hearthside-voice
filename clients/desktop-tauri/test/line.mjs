// What the exe's own process costs while a server answers or hangs up in ways that are not tidy: a recording is sent over and over, and in no case
// may the process turn in circles.   node test/line.mjs --exe FILE   (Windows)
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { createServer } from "node:net";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(dirname(fileURLToPath(import.meta.url))), { chromium } = createRequire(join(HERE, "../desktop/package.json"))("playwright-core");
const EXE = process.argv[process.argv.indexOf("--exe") + 1], TOKEN = "line-test-token-0123456789", sleep = (ms) => new Promise((r) => setTimeout(r, ms));  // made up
const until = async (f, ms = 30000) => { const t = Date.now(); for (;;) { try { const v = await f(); if (v) return v; } catch { /* not yet */ } if (Date.now() - t > ms) return false; await sleep(200); } };
const bad = [];
const json = (v, more = "") => { const b = Buffer.from(JSON.stringify(v)); return Buffer.concat([Buffer.from(`HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${b.length}\r\n${more}\r\n`), b]); };
const NO = json({ wake: false, rest: "", ending: "" }), DEVICE = json({ name: "ルナ", names: ["ルナ"], state: "stopped", vad: {}, gaps_ms: {}, follow_seconds: 45, idle_minutes: 5, limits: { follow_seconds: [10, 300], idle_minutes: [1, 30] }, clips: {} });

// what the server does with a recording: told when its head is there (head) and when all of it is (whole)
const WAYS = {
  "全部読んでから返す": { whole: (s) => s.write(NO) },
  "読み終える前に返す": { head: (s) => s.write(NO) },
  "返して、残りを読まない": { head: (s) => { s.write(NO); s.pause(); } },
  "返して、すぐ片側を閉じる": { head: (s) => s.end(NO) },
  "返して、残りを読まずに片側を閉じる": { head: (s) => { s.end(NO); s.pause(); } },
  "返さずに片側を閉じる": { head: (s) => s.end() },
  "返さず、読まずに片側を閉じる": { head: (s) => { s.end(); s.pause(); } },
  "次の要求が来たら片側を閉じる": { whole: (s) => { if (s.used) s.end(); else { s.used = true; s.write(NO); } } },
  "返した後、少しして閉じる": { whole: (s) => { s.write(NO); setTimeout(() => s.end(), 300); } },
  "切る (RST)": { head: (s) => s.resetAndDestroy() },
};
let way = WAYS["全部読んでから返す"], socks = new Set();
const server = createServer({ allowHalfOpen: true }, (s) => {
  let got = Buffer.alloc(0), left = 0;
  socks.add(s); s.on("close", () => socks.delete(s)); s.on("error", () => {});
  s.on("data", (d) => {
    if (left) { left -= Math.min(left, d.length); if (!left) way.whole?.(s); return; }
    got = Buffer.concat([got, d]);
    const at = got.indexOf("\r\n\r\n"); if (at < 0) return;
    const head = got.subarray(0, at).toString(), size = +(/content-length: (\d+)/i.exec(head)?.[1] || 0), rest = got.length - at - 4; got = Buffer.alloc(0);
    if (/^POST \S+\/device\/wake/.test(head)) { left = size - rest; way.head?.(s); if (!left) way.whole?.(s); return; }
    if (/^GET \S+\/events/.test(head)) return s.write('HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\ndata: {"type":"state","state":"stopped"}\n\n');
    s.write(/\/device /.test(head) ? DEVICE : json({}));
  });
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));

const base = mkdtempSync(join(tmpdir(), "hearthside-line-")); mkdirSync(join(base, "roaming")); mkdirSync(join(base, "local"));
const kid = spawn(EXE, ["--hidden"], { env: { ...process.env, APPDATA: join(base, "roaming"), LOCALAPPDATA: join(base, "local"), HEARTHSIDE_TEST_ARGS: "--remote-debugging-port=9361 --use-fake-device-for-media-stream" }, stdio: "ignore" });
const cpu = () => +execFileSync("powershell", ["-NoProfile", "-Command", `(Get-Process -Id ${kid.pid}).TotalProcessorTime.TotalMilliseconds`], { encoding: "utf8" });
try {
  let browser, page;
  if (!await until(async () => { browser = await chromium.connectOverCDP("http://127.0.0.1:9361"); page = browser.contexts()[0].pages()[0]; return page && await page.evaluate(() => !!window.app?.brain); })) throw new Error("no window to talk to");
  const r = await page.evaluate((v) => window.hearthside.save(v), { url: `http://127.0.0.1:${server.address().port}`, token: TOKEN });
  if (!r.ok) throw new Error(JSON.stringify(r));
  await page.evaluate(() => window.app.brain.mute(true));
  for (const size of [32000, 160000]) for (const [name, w] of Object.entries(WAYS)) {
    way = w; await sleep(300);
    const t = Date.now(), a = cpu();
    const ends = await page.evaluate(async (size) => {
      const said = {};
      for (let i = 0; i < 4; i++) {
        const r = await Promise.race([window.hearthside.call(9100 + i, "wake", [new Uint8Array(size), {}]), new Promise((ok) => { setTimeout(ok, 700, { slow: 1 }); })]);
        const k = r.slow ? "返事なし" : r.error ? "失敗" : "成功"; said[k] = (said[k] || 0) + 1;
        await new Promise((ok) => { setTimeout(ok, 100); });
      }
      return said;
    }, size);
    await sleep(2000);
    const used = (cpu() - a) / (Date.now() - t) * 100, fine = used < 25;
    if (!fine) bad.push(name);
    console.log(fine ? "ok  " : "NG  ", `${name} (${size / 1000} kB): 本体の CPU ${used.toFixed(1)} %`, JSON.stringify(ends));
    socks.forEach((s) => s.destroy()); await sleep(200);
  }
  await browser.close();
} catch (e) { bad.push("exception"); console.log("NG   exception:", e?.stack || e); }
try { execFileSync("taskkill", ["/T", "/F", "/PID", String(kid.pid)], { stdio: "ignore" }); } catch { /* ended */ }
console.log("----- hearthside.log\n" + readFileSync(join(base, "roaming/hearthside-app/hearthside.log"), "utf8").split("\n").slice(-12).join("\n"));
console.log(bad.length ? `\n${bad.length} NG: ${bad.join(" / ")}` : "\nall ok");
process.exit(bad.length ? 1 : 0);
