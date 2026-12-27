// The versions side by side, on Windows: what is carried over from the Electron version and from the trial (0.0.x), that two never run at once, what starts
// with Windows, house.json, a PC without WebView2, and that the exe which is given away has none of the tests' ways in.
//   node test/versions.mjs --exe FILE --plain FILE --electron electron.exe --app companion.exe
// --exe: built with --features test-hooks. --plain: the one that is given away. --app: the Electron version as published. Changes HKCU and %APPDATA%\hearthside: for a CI machine.
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createServer as secure } from "node:https";
import { connect } from "node:net";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

if (process.env.CI !== "true") { console.error("for a CI machine: it changes what starts with Windows and %APPDATA%\\hearthside"); process.exit(2); }
const HERE = dirname(dirname(fileURLToPath(import.meta.url))), { chromium } = createRequire(join(HERE, "../desktop/package.json"))("playwright-core");
const arg = (n) => { const i = process.argv.indexOf(n); return i < 0 ? null : process.argv[i + 1]; }, EXE = arg("--exe"), PLAIN = arg("--plain"), ELECTRON = arg("--electron"), APP = arg("--app");
const OF = { electron: "electron-token-0123456789", trial: "trial-token-0123456789", ears: "ears-token-0123456789" }, sleep = (ms) => new Promise((r) => setTimeout(r, ms));  // made up
const bad = [], check = (name, ok, more = "") => { if (!ok) bad.push(name); console.log(ok ? "ok  " : "NG  ", name, ok ? "" : more); };
const until = async (f, ms = 20000) => { const t = Date.now(); for (;;) { try { if (await f()) return true; } catch { /* not yet */ } if (Date.now() - t > ms) return false; await sleep(200); } };
const ps = (s) => execFileSync("powershell", ["-NoProfile", "-EncodedCommand", Buffer.from("$ProgressPreference = 'SilentlyContinue'; " + s, "utf16le").toString("base64")], { encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] }).trim();

// ----- the server, made up: which token the line has, and what was heard -----
const live = new Set(), heard = [], stt = [];
const answer = (q, r) => {
  const got = [], who = Object.keys(OF).find((k) => q.headers.authorization === "Bearer " + OF[k]);
  q.on("data", (c) => got.push(c));
  q.on("end", () => {
    const json = (v, status = 200) => { r.writeHead(status, { "Content-Type": "application/json" }); r.end(JSON.stringify(v)); }, body = () => JSON.parse(Buffer.concat(got).toString() || "{}");
    if (q.url === "/v1/stt/transcribe") { stt.push(who); return json({ text: "聞こえた" }); }
    if (!who) return json({}, 401);
    if (/\/events$/.test(q.url)) { live.add(who); r.writeHead(200, { "Content-Type": "text/event-stream" }); r.write('data: {"type":"state","state":"stopped"}\n\n'); const t = setInterval(() => r.write(":\n\n"), 5000); r.on("close", () => { clearInterval(t); live.delete(who); }); return; }
    if (/\/device\/parts$/.test(q.url)) return json({ parts: body().parts, at_client: { stt: "app-ears" }, ears: { language: "ja" } });
    if (/\/device\/heard$/.test(q.url)) { heard.push(body().text); return json({ wake: false, rest: "", ending: "" }); }
    json({ name: "ルナ", names: ["ルナ"], state: "stopped", vad: {}, gaps_ms: {}, follow_seconds: 45, idle_minutes: 5, limits: { follow_seconds: [10, 300], idle_minutes: [1, 30] }, clips: {} }, /\/device$/.test(q.url) ? 200 : 404);
  });
};
const server = createServer(answer); await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const url = `http://127.0.0.1:${server.address().port}`;

// ----- folders as the versions leave them -----
const kids = [], RUN = "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run", FAKE = "--use-fake-device-for-media-stream";
function electronFolder(roaming, form, text = OF.electron) {
  const dir = join(roaming, "hearthside"), script = mkdtempSync(join(tmpdir(), "hearthside-seal-"));
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(script, "package.json"), '{"name":"seal","main":"main.js"}');
  writeFileSync(join(script, "main.js"), `const { app, safeStorage: s } = require("electron"), fs = require("fs"), path = require("path"); app.setPath("userData", ${JSON.stringify(dir)});
app.whenReady().then(async () => { const v = ${form === "secret" ? "await s.encryptStringAsync" : "s.encryptString"}(${JSON.stringify(text)});
fs.writeFileSync(path.join(${JSON.stringify(dir)}, "settings.json"), JSON.stringify({ url: ${JSON.stringify(url)}, ${form}: v.toString("base64"), look: { theme: "dark", palette: "sakura" }, finish: ["またあした"] })); app.quit(); });`);
  execFileSync(ELECTRON, [script], { stdio: "ignore", timeout: 60000 });
  writeFileSync(join(dir, "counts.json"), '{"2026-12-01":{"woke":3}}');
  return dir;
}
function trialFolder(roaming) {
  const dir = join(roaming, "hearthside-tauri"); mkdirSync(dir, { recursive: true });
  const sealed = ps(`Add-Type -AssemblyName System.Security; [Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes('${OF.trial}'), $null, 'CurrentUser'))`);
  writeFileSync(join(dir, "settings.json"), JSON.stringify({ url, secret: "dpapi:" + sealed, look: { theme: "light", palette: "momo" } }));
  writeFileSync(join(dir, "counts.json"), '{"2026-12-02":{"woke":5}}');
  return dir;
}
const lastUsed = (dir, hoursAgo) => { writeFileSync(join(dir, "hearthside.log"), "2026-12-27T10:00:00.000+09:00 1 exit code 0\n"); for (const f of ["hearthside.log", "settings.json", "counts.json"]) { const t = Date.now() / 1000 - hoursAgo * 3600; utimesSync(join(dir, f), t, t); } };
const picture = (dir) => JSON.stringify(["settings.json", "counts.json", "hearthside.log"].map((f) => readFileSync(join(dir, f), "utf8")).concat(readdirSync(dir).sort()));
const fresh = () => { const base = mkdtempSync(join(tmpdir(), "hearthside-versions-")); mkdirSync(join(base, "roaming")); mkdirSync(join(base, "local")); return base; };
const logOf = (base) => { try { return readFileSync(join(base, "roaming/hearthside-app/hearthside.log"), "utf8"); } catch { return ""; } };
const launch = (exe, base, args, port, more = {}) => { const k = spawn(exe, args, { env: { ...process.env, APPDATA: join(base, "roaming"), LOCALAPPDATA: join(base, "local"), HEARTHSIDE_TEST_ARGS: `--remote-debugging-port=${port} ${FAKE}`, ...more }, stdio: "ignore" }); kids.push(k); return k; };
const stop = async (k) => { try { execFileSync("taskkill", ["/T", "/F", "/PID", String(k.pid)], { stdio: "ignore" }); } catch { /* ended */ } await sleep(700); };
const ended = (k, ms = 20000) => new Promise((r) => { if (k.exitCode !== null) return r(k.exitCode); k.on("exit", r); setTimeout(() => r("まだ動いている"), ms); });
const run = (name) => { try { return ps(`(Get-ItemProperty '${RUN}').'${name}'`); } catch { return ""; } };
// a message of Windows' own (class #32770) with this app's name: its text, and an answer to it
const DIALOG = `Add-Type -Namespace U -Name D -MemberDefinition '[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetDlgItemTextW(IntPtr h, int id, System.Text.StringBuilder s, int n); [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);'; $h = [U.D]::FindWindowW('#32770', 'hearthside');`;
async function dialog(button) {
  let text = "";
  await until(() => { text = ps(`${DIALOG} if ($h -ne [IntPtr]::Zero) { $s = New-Object Text.StringBuilder 2000; [void][U.D]::GetDlgItemTextW($h, 65535, $s, 2000); [Console]::OutputEncoding = [Text.Encoding]::UTF8; $s.ToString() }`); return text; });
  ps(`${DIALOG} [void][U.D]::PostMessageW($h, 0x111, [IntPtr]${button}, [IntPtr]0)`);
  return text;
}

async function part(name, f) { console.log(`\n----- ${name}`); try { await f(); } catch (e) { bad.push(name); console.log("NG   exception:", e?.stack || e); } for (const k of kids.splice(0)) if (k.exitCode === null) await stop(k); }

await part("引き継ぎ", async () => {
  for (const [what, form, electronAge, trialAge, want] of [["Electron 版を後に使った", "secret", 1, 5, "electron"], ["試作を後に使った", "secret", 5, 1, "trial"], ["Electron 版だけ (0.1.0 の形のトークン)", "token", 1, null, "electron"], ["後に使った Electron 版のトークンが読み取れない", "broken", 1, 5, "trial"]]) {
    const base = fresh(), old = electronFolder(join(base, "roaming"), form === "broken" ? "secret" : form), trial = trialAge === null ? null : trialFolder(join(base, "roaming"));
    if (form === "broken") writeFileSync(join(old, "Local State"), "{}");
    lastUsed(old, electronAge); if (trial) lastUsed(trial, trialAge);
    ps(`Set-ItemProperty '${RUN}' hearthside '"C:\\old\\companion.exe" --hidden'; Set-ItemProperty '${RUN}' hearthside-tauri '"C:\\old\\hearthside-tauri.exe" --hidden'`);
    const was = picture(old), wasTrial = trial && picture(trial), k = launch(EXE, base, ["--hidden"], 9341);
    check(`${what}: そのトークンで接続する`, await until(() => live.has(want)) && live.size === 1, logOf(base));
    const now = JSON.parse(readFileSync(join(base, "roaming/hearthside-app/settings.json"), "utf8")), counts = readFileSync(join(base, "roaming/hearthside-app/counts.json"), "utf8");
    check(`${what}: 設定と回数も引き継ぎ、トークンは DPAPI で保存する`, now.look.palette === { electron: "sakura", trial: "momo" }[want] && /^dpapi:/.test(now.secret) && !now.token && counts.includes({ electron: "2026-12-01", trial: "2026-12-02" }[want]), JSON.stringify({ ...now, secret: "" }) + counts);
    check(`${what}: 元のフォルダーは変わらない`, picture(old) === was && (!trial || picture(trial) === wasTrial));
    check(`${what}: Windows と一緒に起動する設定は 1 つになり、この版を指す`, await until(() => /hearthside\.exe" --hidden$/.test(run("hearthside")) && run("hearthside-tauri") === ""), `${run("hearthside")} / ${run("hearthside-tauri")}`);
    // a second start goes on with its own settings
    await stop(k); writeFileSync(join(old, "settings.json"), "{}"); if (trial) writeFileSync(join(trial, "settings.json"), "{}");
    await until(() => live.size === 0); launch(EXE, base, ["--hidden"], 9341);
    check(`${what}: 次の起動では、もう引き継がない`, await until(() => live.has(want)) && logOf(base).match(/ carry-over from /g)?.length === 1, logOf(base));
    for (const x of kids.splice(0)) if (x.exitCode === null) await stop(x);
    await until(() => live.size === 0);
  }
  ps(`Remove-ItemProperty '${RUN}' hearthside`);
});

await part("house.json", async () => {
  const base = fresh(), dir = join(base, "app"), token = join(base, "ears.token"); mkdirSync(dir);
  copyFileSync(EXE, join(dir, "hearthside.exe")); writeFileSync(token, OF.ears + "\n");
  writeFileSync(join(dir, "house.json"), JSON.stringify({ connect: { url, http: ["127.0.0.1"], https: [".example.net"], hint: "この家の接続先だけ", moved_from: ["http://127.0.0.1:9"] }, pages: { talk: "/#talk", record: "/#record" }, app: { before: [{ id: "sample.companion", dataDir: "sample-companion" }] }, parts: [{ name: "app-ears", kind: "stt", url, token_file: token }] }));
  const old = trialFolder(join(base, "roaming")); writeFileSync(join(old, "settings.json"), readFileSync(join(old, "settings.json"), "utf8").replace(url, "http://127.0.0.1:9"));
  mkdirSync(join(base, "roaming/sample-companion")); cpSync(old, join(base, "roaming/sample-companion"), { recursive: true }); rmSync(old, { recursive: true });
  launch(join(dir, "hearthside.exe"), base, ["--hidden"], 9343);
  check("以前のフォルダー (app.before) から引き継ぎ、移転先 (moved_from) に接続する", await until(() => live.has("trial")) && / moved http:\/\/127\.0\.0\.1:9 -> /.test(logOf(base)), logOf(base));
  const b = await chromium.connectOverCDP("http://127.0.0.1:9343"), page = b.contexts()[0].pages()[0];
  await until(() => / near stt: app-ears/.test(logOf(base)));
  await page.evaluate(() => { const w = new Uint8Array(44 + 32000), v = new DataView(w.buffer), put = (o, s) => [...s].forEach((c, i) => { w[o + i] = c.charCodeAt(0); }); put(0, "RIFF"); put(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint32(24, 16000, true); put(36, "data"); v.setUint32(40, 32000, true); return window.hearthside.call(9002, "wake", [w, {}]); });
  check("この PC の音声認識 (parts) に、そのトークンで録音が届き、サーバーには文だけが届く", stt.length > 0 && stt.every((x) => x === "ears") && heard.includes("聞こえた"), JSON.stringify([stt, heard]));
  check("家のページのボタンが出る", await page.evaluate(() => document.querySelector("#to-record").hidden === false));
  const save = await page.evaluate((t) => window.hearthside.save({ url: "https://example.org", token: t }), OF.trial);
  check("家の決まりの外の接続先は、その家の説明で拒否する", save.error === "この家の接続先だけ", JSON.stringify(save));
  check("トークンはログにない", !Object.values(OF).some((t) => logOf(base).includes(t)));
  await b.close();
});

await part("証明書", async () => {
  const base = fresh(); electronFolder(join(base, "roaming"), "secret"); launch(EXE, base, ["--hidden"], 9341); await until(() => live.has("electron"));
  const pfx = join(base, "own.pfx"), print = ps(`$c = New-SelfSignedCertificate -DnsName localhost -CertStoreLocation Cert:\\CurrentUser\\My; $w = ConvertTo-SecureString 'x' -AsPlainText -Force; Export-PfxCertificate -Cert $c -FilePath '${pfx}' -Password $w | Out-Null; $c.Thumbprint`);
  const tls = secure({ pfx: readFileSync(pfx), passphrase: "x" }, answer); await new Promise((ok) => tls.listen(0, "localhost", ok));
  const b = await chromium.connectOverCDP("http://127.0.0.1:9341"), page = b.contexts()[0].pages()[0];
  const save = () => page.evaluate((v) => window.hearthside.save(v), { url: `https://localhost:${tls.address().port}`, token: OF.electron });
  const first = await save(); check("自己署名の https は、そのままでは拒否する", !!first.error, JSON.stringify(first));
  ps(`$s = New-Object System.Security.Cryptography.X509Certificates.X509Store 'Root','LocalMachine'; $s.Open('ReadWrite'); $s.Add((Get-Item Cert:\\CurrentUser\\My\\${print})); $s.Close()`);
  const second = await save(); check("Windows が信頼した証明書なら、自己署名でも接続する", second.ok === true, JSON.stringify(second));
  await b.close(); tls.closeAllConnections(); tls.close();
});

await part("二重起動", async () => {
  const base = fresh(), real = join(ps("[Environment]::GetFolderPath('ApplicationData')"), "hearthside");  // Electron asks Windows for this folder, not the environment
  if (existsSync(real)) throw new Error(real + " is there already");
  electronFolder(join(base, "roaming"), "secret"); cpSync(join(base, "roaming/hearthside"), real, { recursive: true });
  const mine = launch(EXE, base, ["--hidden"], 9341); await until(() => live.has("electron"));
  const late = launch(APP, base, [FAKE], 9342), code = await ended(late);
  check("この版が動いているとき、後から起動した Electron 版は終わり、この版のウィンドウが出る", code === 0 && await until(() => / second-instance the Electron version, by hand/.test(logOf(base))), `${code} ${logOf(base)}`);
  await stop(mine); await until(() => live.size === 0);

  const first = launch(APP, base, ["--hidden", FAKE], 9342);
  check("Electron 版だけなら、今までどおり起動する", await until(() => live.has("electron"), 40000));
  check("Electron 版が動いているとき、この版は (Windows と一緒の起動では) 黙って終わる", (await ended(launch(EXE, base, ["--hidden"], 9341))) === 0 && / not-started the Electron version is running/.test(logOf(base)), logOf(base));
  const byHand = launch(EXE, base, [], 9341), text = await dialog(2);
  check("手で起動したときは、先に終わらせる方法を表示して終わる", /トレイ[^]*終わる/.test(text) && (await ended(byHand)) === 0, text);
  await stop(first); await until(() => live.size === 0);

  // the trial, as far as the lock goes: the plugin's mutex and window under its identifier
  const holder = spawn("powershell", ["-NoProfile", "-Command", `Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition 'using System; using System.Runtime.InteropServices; public class T { [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct C { public uint s; public IntPtr p; public int a, b; public IntPtr i, n, u, g; public string m, c; } delegate IntPtr P(IntPtr h, uint m, IntPtr w, IntPtr l); [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern ushort RegisterClassW(ref C c); [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr CreateWindowExW(uint e, string c, string t, uint s, int x, int y, int w, int h, IntPtr p, IntPtr m, IntPtr i, IntPtr l); [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr DefWindowProcW(IntPtr h, uint m, IntPtr w, IntPtr l); static P keep = DefWindowProcW; public static void Go() { var m = new System.Threading.Mutex(true, "hearthside-tauri-sim"); var c = new C { p = Marshal.GetFunctionPointerForDelegate(keep), c = "hearthside-tauri-sic" }; RegisterClassW(ref c); CreateWindowExW(0, "hearthside-tauri-sic", "hearthside-tauri-siw", 0, 0, 0, 0, 0, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero); Console.WriteLine("ready"); System.Windows.Forms.Application.Run(); GC.KeepAlive(m); } }'; [T]::Go()`], { stdio: ["ignore", "pipe", "inherit"] });
  kids.push(holder); await new Promise((r) => { holder.stdout.once("data", r); setTimeout(r, 20000); });
  check("試作が動いているとき、この版は終わる", (await ended(launch(EXE, base, ["--hidden"], 9341))) === 0 && / not-started the trial version is running/.test(logOf(base)), logOf(base));
  rmSync(real, { recursive: true, force: true });
});

await part("WebView2 がない PC", async () => {
  const base = fresh(), k = launch(PLAIN, base, [], 9341, { WEBVIEW2_BROWSER_EXECUTABLE_FOLDER: join(base, "nothing") }), text = await dialog(7);
  check("足りない物と入手先を表示して終わる", /WebView2 ランタイム/.test(text) && /https:\/\/developer\.microsoft\.com\//.test(text) && (await ended(k)) === 0 && / not-started no WebView2/.test(logOf(base)), text + logOf(base));
});

await part("WebView2 の異常終了", async () => {
  const base = fresh(), old = electronFolder(join(base, "roaming"), "secret"); lastUsed(old, 1);
  const k = launch(EXE, base, ["--hidden"], 9341); await until(() => live.has("electron"));
  ps(`Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe' and ParentProcessId = ${k.pid}" | % { Stop-Process -Id $_.ProcessId -Force }`);
  await until(() => live.size === 0);
  check("WebView2 が落ちたら、アプリが自分で起動し直し、再接続する", (await ended(k, 30000)) !== "まだ動いている" && await until(() => live.has("electron"), 40000) && / webview2-gone [^]*window-reload in 10 s[^]* start hearthside /.test(logOf(base)), logOf(base));
  ps("Get-Process hearthside -ErrorAction SilentlyContinue | Stop-Process -Force"); await until(() => live.size === 0);
});

await part("配布する exe", async () => {
  const base = fresh(), old = electronFolder(join(base, "roaming"), "secret"); lastUsed(old, 1);
  const k = launch(PLAIN, base, ["--hidden"], 9355);
  check("起動して接続する", await until(() => live.has("electron")), logOf(base));
  const open = await new Promise((r) => { const s = connect(9355, "127.0.0.1", () => { s.destroy(); r(true); }); s.on("error", () => r(false)); });
  check("試験用の環境変数でデバッグ用のポートを開けない", !open);
  await ended(launch(PLAIN, base, ["--test-quit"], 9355)); await sleep(1000);
  check("試験用の引数で終わらない", k.exitCode === null && live.has("electron"));
  const v = ps(`$v = (Get-Item '${PLAIN}').VersionInfo; $v.ProductName, $v.FileDescription, $v.CompanyName, $v.ProductVersion -join '|'`);
  check("exe の名前とバージョンの情報", /^hearthside\|hearthside\|hearthside\|0\.\d+\.\d+/.test(v), v);
});

server.closeAllConnections(); server.close();
console.log(bad.length ? `\n${bad.length} NG: ${bad.join(" / ")}` : "\nall ok");
process.exit(bad.length ? 1 : 0);
