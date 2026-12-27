// The zip of the Windows app: compiled, put together with the licenses, looked through, and written so that the same commit gives the same zip.
//   node scripts/stage.mjs && node scripts/build.mjs [--release | --house house.json] [--out DIR] [--test-exe FILE]      (Windows; Rust of rust-toolchain.toml, MSVC build tools)
// --release: the zip that may be given away: only what is committed, no house.json. --house: a zip for one's own house (not to be given away).
// Then, on any machine: scripts/public-check.sh --zip FILE (the workflow desktop-tauri does it).
// The same zip needs the same tools too: rustc is held by rust-toolchain.toml; the linker and the Windows SDK are the machine's, and are named in what this prints.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { settle } from "../../desktop/src/main/house.mjs";
import { zip } from "./zip.mjs";

const HERE = dirname(dirname(fileURLToPath(import.meta.url))), ROOT = join(HERE, "../.."), DESKTOP = join(HERE, "../desktop"), TARGET = "x86_64-pc-windows-msvc";
const arg = (n) => { const i = process.argv.indexOf(n); return i < 0 ? null : process.argv[i + 1]; }, RELEASE = process.argv.includes("--release"), HOUSE = arg("--house"), OUT = resolve(arg("--out") || join(HERE, "out"));
const run = (cmd, args, o = {}) => execFileSync(cmd, args, { cwd: HERE, encoding: "utf8", maxBuffer: 1 << 28, ...o }), git = (...a) => run("git", a, { cwd: ROOT }).trim();
const VERSION = /^version = "(.*)"/m.exec(readFileSync(join(HERE, "Cargo.toml"), "utf8"))[1], NAME = `hearthside-${VERSION}-win-x64`;
if (RELEASE && HOUSE) throw new Error("--release has no house.json in it");
if (!existsSync(join(HERE, "stage/site"))) throw new Error("no stage/: node scripts/stage.mjs first");
if (RELEASE) {
  const other = git("status", "--porcelain", "--", "clients", "LICENSE");
  if (other) throw new Error("--release takes only what is committed:\n" + other);
}

// ----- the exe: no path of this machine in it, no time, no test's way in -----
const cargoHome = process.env.CARGO_HOME || join(homedir(), ".cargo"), flags = [`--remap-path-prefix=${cargoHome}=cargo`, `--remap-path-prefix=${HERE}=hearthside`, "-Clink-arg=/Brepro"];
const build = (...more) => { run("cargo", ["build", "--release", "--locked", ...more], { stdio: "inherit", env: { ...process.env, CARGO_ENCODED_RUSTFLAGS: flags.join("\x1f") } }); return readFileSync(join(HERE, "target/release/hearthside.exe")); };
if (arg("--test-exe")) { const b = build("--features", "test-hooks"), to = resolve(arg("--test-exe")); mkdirSync(dirname(to), { recursive: true }); writeFileSync(to, b); }  // the same app with the tests' ways in (test/): not to be given away
const exe = build();
for (const way of ["HEARTHSIDE_TEST_ARGS", "--test-quit", "test-save-to"]) if (exe.includes(way)) throw new Error(`built with test-hooks (${way}): not to be given away`);

// ----- the licenses. Texts have \n alone, whatever git made of them here -----
const files = new Map(), text = (p) => readFileSync(p, "utf8").replaceAll("\r\n", "\n"), add = (name, data) => files.set(`hearthside/${name}`, Buffer.from(data));
add("hearthside.exe", exe);
add("licenses/LICENSE.txt", text(join(ROOT, "LICENSE")));
for (const f of readdirSync(join(HERE, "licenses")).sort().filter((f) => f.endsWith(".txt"))) add(`licenses/${f}`, text(join(HERE, "licenses", f)));
const SHARED = ["speech.cpp", "silero-vad", "ggml", "yarn", "emscripten", "musl", "llvm-compiler-rt", "llvm-libc", "llvm-libcxx", "llvm-libcxxabi", "llvm-libunwind"];  // of the voice detection, as in the Electron version
for (const f of SHARED) add(`licenses/${f}.txt`, text(join(DESKTOP, "licenses", f + ".txt")));

// what is linked in (not what only builds it): name, version, license, and the license's text as the crate carries it; for a crate without one, licenses/crates/
const WITHOUT = { "alloc-stdlib": "alloc-stdlib", selectors: "mpl-2.0", "webview2-com": "webview2-com", "webview2-com-macros": "webview2-com", "webview2-com-sys": "webview2-com" };
const used = new Set(run("cargo", ["tree", "--locked", "-e", "normal", "--target", TARGET, "--prefix", "none", "--format", "{p}"]).split("\n").map((l) => l.trim().split(" ").slice(0, 2).join(" ")));
const all = JSON.parse(run("cargo", ["metadata", "--locked", "--format-version", "1", "--filter-platform", TARGET])).packages.filter((p) => p.source && used.has(`${p.name} v${p.version}`)).sort((a, b) => (a.name + " " + a.version < b.name + " " + b.version ? -1 : 1));
const OK = /^[\s()]*(?:(?:MIT|MIT-0|Apache-2\.0|Apache-2\.0 WITH LLVM-exception|MPL-2\.0|BSD-2-Clause|BSD-3-Clause|ISC|Zlib|BSL-1\.0|CC0-1\.0|0BSD|Unlicense|Unicode-3\.0)(?:[\s()]*(?:OR|AND|\/)[\s()]*|[\s()]*$))+$/, unread = all.filter((p) => !OK.test(p.license || ""));
if (unread.length) throw new Error("a license not looked at yet: " + unread.map((p) => `${p.name} ${p.license}`).join(", "));
const kinds = {}, parts = [];
for (const p of all) {
  (kinds[p.license] ||= []).push(p.name);
  const root = dirname(p.manifest_path), own = readdirSync(root).filter((f) => /^(licen[cs]e|copying|notice|unlicense)/i.test(f) && statSync(join(root, f)).isFile()).sort();
  if (!own.length && !WITHOUT[p.name]) throw new Error(`${p.name} ${p.version} (${p.license}): no text of its license in the crate: put one in licenses/crates/ and name it here`);
  for (const [f, at] of own.length ? own.map((f) => [f, join(root, f)]) : [[`${p.license} (from ${p.repository})`, join(HERE, "licenses/crates", WITHOUT[p.name] + ".txt")]]) parts.push(`\n\n===== ${p.name} ${p.version}: ${f} =====\n\n${text(at)}`);
}
add("licenses/rust-crates.txt", `hearthside.exe に入っている Rust のライブラリ (${all.length} 個) と、そのライセンスの全文\n\n${all.map((p) => `${p.name} ${p.version}  ${p.license}  ${p.repository || `https://crates.io/crates/${p.name}`}`).join("\n")}\n${parts.join("")}`);
if (HOUSE) { const v = JSON.parse(readFileSync(HOUSE, "utf8")); settle(v); const { build: _, ...forApp } = v; add("house.json", JSON.stringify(forApp, null, 1)); }

// ----- the zip: one time for all, that of the commit -----
let when = Number(process.env.SOURCE_DATE_EPOCH) || 0;
if (!when) when = Number(git("log", "-1", "--format=%ct"));
const data = zip([...files].map(([name, data]) => ({ name, data })), when), digest = (b) => createHash("sha256").update(b).digest("hex"), mb = (n) => (n / 1e6).toFixed(2) + " MB";
rmSync(join(OUT, NAME), { recursive: true, force: true });
for (const [name, b] of files) { const p = join(OUT, NAME, name); mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, b); }  // the same, laid out, to run it from here
writeFileSync(join(OUT, NAME + ".zip"), data); writeFileSync(join(OUT, NAME + ".zip.sha256"), `${digest(data)}  ${NAME}.zip\n`);
console.log(`ライブラリ ${all.length} 個`); for (const [k, v] of Object.entries(kinds).sort((a, b) => b[1].length - a[1].length)) console.log(`  ${k}: ${v.length}`);
console.log(`${run("rustc", ["--version"]).trim()}\nlinker ${exe.readUInt8(exe.readUInt32LE(0x3c) + 26)}.${exe.readUInt8(exe.readUInt32LE(0x3c) + 27)}\nexe ${mb(exe.length)} sha256 ${digest(exe)}\n${join(OUT, NAME + ".zip")}\nzip ${mb(data.length)}\nversion ${VERSION}\nsha256 ${digest(data)}`);
