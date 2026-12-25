// The app's folder and zip for Windows x64, out of files that others published (INPUTS below: each by its address and SHA-256). npm ci first
// (resedit: the name, the version and the picture of the exe).
//   node scripts/build.mjs [--release] [--fetch] [--vad-only] [--house FILE] [--electron DIR] [--out DIR]
//   --fetch    get the inputs that are not here yet (about 160 MB) into <cache>/inputs/ and <cache>/electron/<version>/; without it nothing is downloaded
//   --release  the zip that goes public: no house's file, only files of git, no file whose terms for passing it on are not met (LEFT_OUT),
//              the licenses, the source of ffmpeg.dll beside it, and scripts/public-check.sh over what is inside. The same commit gives the same zip
// Where things are is the table of src/main/defaults.mjs (BUILD) under the house's file (--house, else house.json beside package.json when
// there is one; it goes into the app as house.json: the address, the pages, what the app shipped before). A house may keep speech.cpp and Silero
// in folders of its own (build.speech, build.silero). The output goes to <cache>/desktop/ (not into git): the zip and its .sha256.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import * as ResEdit from "resedit";
import { APP } from "../src/main/defaults.mjs";
import { readHouse, settle } from "../src/main/house.mjs";
import { ico } from "../src/main/icons.mjs";

const HERE = dirname(dirname(fileURLToPath(import.meta.url))), EXE = "companion.exe";
const arg = (n, d) => { const i = process.argv.indexOf(n); return i < 0 ? d : process.argv[i + 1]; };
const sha = (p) => createHash("sha256").update(readFileSync(p)).digest("hex");
const { version, productName } = JSON.parse(readFileSync(join(HERE, "package.json"), "utf8"));
const home = (p) => p.replace(/^~(?=\/|$)/, homedir());
const RELEASE = process.argv.includes("--release"), FETCH = process.argv.includes("--fetch");
if (RELEASE && process.argv.includes("--house")) throw new Error("--release takes no house's file: what is in it is the house's own");
const HOUSE_FILE = arg("--house", join(HERE, "house.json")), house = RELEASE ? {} : readHouse(HOUSE_FILE), { build: B } = settle(house);
const ELECTRON = B.electron, CACHE = home(B.cache), HELD = join(CACHE, "inputs"), from = arg("--electron", join(CACHE, "electron", ELECTRON));
const run = (cmd, args, opt = {}) => execFileSync(cmd, args, { maxBuffer: 1 << 26, ...opt }).toString();

// ----- what the zip is made from, as published -----
const zip = `electron-v${ELECTRON}-win32-x64.zip`;
const INPUTS = {
  electron: { file: join(from, zip), url: `https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-win32-x64.zip`, sha256: "911cf1d9f6f0af55971f53a3e316b5c22706eaba6c54095f976446932c3cfd82" },
  speech: { file: join(HELD, "speech-0.11.2-wasm.zip"), url: "https://github.com/nyosegawa/speech.cpp/releases/download/v0.11.2/speech-0.11.2-wasm.zip", sha256: "7c78c4ce9e3f9eb8463c44fd3dbed40740a78a98ea00c23033b78120cd545248" },
  silero: { file: join(HELD, "silero-vad-309K-v6.2-F32.gguf"), url: "https://huggingface.co/sakasegawa/silero-vad-GGUF/resolve/7fcb7aa2a70c312f8579fc987b3e1cdecf9321ca/silero-vad-309K-v6.2-F32.gguf", sha256: "2fc312514e5fc4fa4ffd02b25c76a4853fa4130e8fb9777d01502183b01238cb" },
};
// The source of ffmpeg.dll (LGPL 2.1): Chromium's tree at the revision of this Electron's Chromium, and Electron's patches to it
const FFMPEG = { url: "https://chromium.googlesource.com/chromium/third_party/ffmpeg.git", commit: "9db86ce5b5b454dfc96c435f9f0723012980c37f", patches: "https://raw.githubusercontent.com/electron/electron/e3346b5878e1ca426eb1b5d3ea235584d8eb694c/patches/ffmpeg/" };
// Of Electron's zip, but not in the zip that goes public. d3dcompiler_47.dll (Microsoft): the Windows SDK's license asks whoever passes it on
// to have the users agree to terms like its own, which a zip under MIT does not do. Chromium loads the one of Windows when it is not beside the exe
const LEFT_OUT = ["d3dcompiler_47.dll"];
if (RELEASE && (B.electron !== "45.7.0" || B.speechVersion !== "0.11.2")) throw new Error("another Electron or speech.cpp: bring INPUTS, FFMPEG and licenses/README.txt up to it first");

async function input(name) {
  const { file, url, sha256 } = INPUTS[name];
  if (!existsSync(file)) {
    if (!FETCH) throw new Error(`${file}: not here (--fetch gets it from ${url})`);
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    const got = Buffer.from(await r.arrayBuffer());
    if (createHash("sha256").update(got).digest("hex") !== sha256) throw new Error(`${url}: its SHA-256 is not ${sha256}`);
    mkdirSync(dirname(file), { recursive: true }); writeFileSync(file + ".part", got); renameSync(file + ".part", file);
  }
  if (sha(file) !== sha256) throw new Error(`${file}: its SHA-256 is not ${sha256}`);
  return file;
}

// ----- speech.cpp's WebAssembly build and Silero VAD (both MIT), as the server serves them to its page -----
const VAD = join(HERE, "src/ui/vad"), VAD_FILES = ["speech.mjs", "libspeech.js", "libspeech.wasm"];
rmSync(VAD, { recursive: true, force: true }); mkdirSync(VAD, { recursive: true });
if (B.speech) for (const f of VAD_FILES) cpSync(join(home(B.speech), `wasm-${B.speechVersion}`, f), join(VAD, f));
else run("unzip", ["-q", "-j", await input("speech"), ...VAD_FILES, "-d", VAD]);
if (B.silero) {
  const dir = home(B.silero), [rev] = readdirSync(dir), [gguf] = readdirSync(join(dir, rev)).filter((f) => f.endsWith(".gguf"));
  if (sha(join(dir, rev, gguf)) !== rev) throw new Error("silero-vad.gguf is not the file its folder names");
  cpSync(join(dir, rev, gguf), join(VAD, "silero-vad.gguf"));
} else cpSync(await input("silero"), join(VAD, "silero-vad.gguf"));
cpSync(join(HERE, "licenses/speech.cpp.txt"), join(VAD, "LICENSE-speech.cpp.txt"));
cpSync(join(HERE, "licenses/silero-vad.txt"), join(VAD, "LICENSE-silero-vad.txt"));
writeFileSync(join(VAD, "README.txt"), `speech.mjs, libspeech.js, libspeech.wasm: speech.cpp ${B.speechVersion}, MIT (LICENSE-speech.cpp.txt)\nsilero-vad.gguf: Silero VAD v6.2 (https://github.com/snakers4/silero-vad), MIT (LICENSE-silero-vad.txt), converted for speech.cpp\n`);
if (process.argv.includes("--vad-only")) process.exit(0);

// ----- Electron, as released -----
const out = arg("--out", join(CACHE, "desktop"));
if (ELECTRON === "45.7.0") await input("electron");
else {  // a house's own choice: by the release's list beside it
  const want = readFileSync(join(from, "SHASUMS256.txt"), "utf8").split("\n").map((l) => l.trim().split(/\s+\*?/)).find((x) => x[1] === zip)?.[0];
  if (!want || sha(join(from, zip)) !== want) throw new Error(`${zip}: its SHA-256 is not the one in SHASUMS256.txt`);
}
// the folder has no version in its name: a new version takes the old one's place (README)
const name = `companion-${version}-win-x64`, work = join(out, name), dir = join(work, "companion");
rmSync(work, { recursive: true, force: true }); mkdirSync(dir, { recursive: true });
run("unzip", ["-q", join(from, zip), "-d", dir]);
for (const f of readdirSync(join(dir, "locales"))) if (!["ja.pak", "en-US.pak"].includes(f)) rmSync(join(dir, "locales", f));
rmSync(join(dir, "resources/default_app.asar"));
renameSync(join(dir, "LICENSE"), join(dir, "LICENSE-electron.txt"));
if (RELEASE) for (const f of LEFT_OUT) rmSync(join(dir, f));
cpSync(join(HERE, "licenses"), join(dir, "licenses"), { recursive: true });
cpSync(join(HERE, "../../LICENSE"), join(dir, "licenses/LICENSE.txt"));

// ----- the fuses: the exe runs this app and nothing else (no plain Node, no NODE_OPTIONS, no --inspect) -----
const exe = readFileSync(join(dir, "electron.exe")), mark = Buffer.from("dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX"), at = exe.indexOf(mark);  // Electron's fuse mark (public-check: not-secret)
if (at < 0 || exe.indexOf(mark, at + 1) >= 0 || exe[at + mark.length] !== 1) throw new Error("the fuses are not where they should be");
const fuse = at + mark.length + 2, n = exe[fuse - 1];
for (const [i, what] of [[0, "RunAsNode"], [2, "NodeOptions"], [3, "NodeCliInspect"], [7, "GrantFileProtocolExtraPrivileges"]]) {
  if (i >= n || ![0x30, 0x31].includes(exe[fuse + i])) throw new Error("no such fuse: " + what);
  exe[fuse + i] = 0x30;
}
// ----- what Windows shows of it: the name (also of the shortcut Electron makes), the version, the picture -----
const pe = ResEdit.NtExecutable.from(exe, { ignoreCert: true }), res = ResEdit.NtExecutableResource.from(pe), [v] = ResEdit.Resource.VersionInfo.fromEntries(res.entries), four = [...version.split("-")[0].split(".").map(Number), 0];  // 0.4.0-rc.1 is 0.4.0.0 for Windows; the text of the version stays as it is
v.setFileVersion(...four); v.setProductVersion(...four);
for (const l of v.getAllLanguagesForStringValues()) v.setStringValues(l, { ProductName: productName, FileDescription: productName, CompanyName: APP.company, LegalCopyright: "Electron: MIT (LICENSE-electron.txt)", FileVersion: version, ProductVersion: version, InternalName: "companion", OriginalFilename: EXE });
v.outputToResourceEntries(res.entries);
const icons = ResEdit.Data.IconFile.from(ico()).icons.map((i) => i.data);
for (const g of ResEdit.Resource.IconGroupEntry.fromEntries(res.entries)) ResEdit.Resource.IconGroupEntry.replaceIconsForResource(res.entries, g.id, g.lang, icons);
res.outputResource(pe);
writeFileSync(join(dir, EXE), Buffer.from(pe.generate())); rmSync(join(dir, "electron.exe"));

// ----- the app -----
const app = join(dir, "resources/app");
const git = (...a) => run("git", ["-C", HERE, ...a]).trim();
if (RELEASE) {  // what is copied below is what git holds, and nothing that lies beside it (src/ui/vad/ was made above)
  const other = git("status", "--porcelain", "--ignored", "--untracked-files=all", "--", "src", "package.json", "licenses", "../../LICENSE").split("\n").filter((l) => l && !l.endsWith("src/ui/vad/") && !l.includes("src/ui/vad/"));
  if (other.length) throw new Error("--release takes only what is committed:\n" + other.join("\n"));
}
mkdirSync(app, { recursive: true });
cpSync(join(HERE, "package.json"), join(app, "package.json")); cpSync(join(HERE, "src"), join(app, "src"), { recursive: true });
writeFileSync(join(dir, "resources/app/icon.ico"), ico());
const { build: _, ...forApp } = house;  // where this machine keeps its files is for the build alone
if (Object.keys(forApp).length) writeFileSync(join(dir, "resources/app/house.json"), JSON.stringify(forApp, null, 1));  // the house's values, over the table of defaults.mjs
const file = join(out, name + ".zip");
rmSync(file, { force: true });
// the same names, order, times and modes each time: the same commit gives the same zip
let when = Number(process.env.SOURCE_DATE_EPOCH) || 0;
if (!when) try { when = Number(git("log", "-1", "--format=%ct")); } catch { when = Math.floor(Date.now() / 1000); }
const all = ["companion", ...readdirSync(dir, { recursive: true }).map((f) => join("companion", f))].sort();
for (const f of all) { const p = join(work, f); chmodSync(p, statSync(p).isDirectory() ? 0o755 : 0o644); }
for (const f of all.toReversed()) utimesSync(join(work, f), when, when);
run("zip", ["-q", "-X", file, "-@"], { cwd: work, input: all.join("\n") + "\n", env: { ...process.env, TZ: "UTC" } });
if (!existsSync(file)) throw new Error("no zip");

// ----- what came out is what was meant: the version inside the zip, the house's file without `build`, the exe named, no file of the build machine -----
const inside = (f) => execFileSync("unzip", ["-p", file, `companion/${f}`], { maxBuffer: 1 << 20 });
if (JSON.parse(inside("resources/app/package.json")).version !== version) throw new Error("the version inside the zip is not " + version);
if (Object.keys(forApp).length && Object.hasOwn(JSON.parse(inside("resources/app/house.json")), "build")) throw new Error("house.json inside the zip has the build machine's paths");
const listed = execFileSync("unzip", ["-Z1", file], { maxBuffer: 1 << 26 }).toString().split("\n");
if (!listed.includes("companion/" + EXE) || listed.some((f) => /node_modules|\.token$|(^|\/)\.env/.test(f))) throw new Error("the zip does not hold what it should (or holds what it should not)");
if (RELEASE) {
  const gone = LEFT_OUT.filter((f) => listed.includes("companion/" + f)), lacks = ["LICENSE-electron.txt", "LICENSES.chromium.html", "licenses/LICENSE.txt", ...readdirSync(join(HERE, "licenses")).map((f) => "licenses/" + f)].filter((f) => !listed.includes("companion/" + f));
  if (gone.length || lacks.length || listed.includes("companion/resources/app/house.json")) throw new Error(`the zip is not one to give away: has ${gone}, lacks ${lacks}`);
  // the source of ffmpeg.dll, for the same release
  const src = join(out, `ffmpeg-electron-${ELECTRON}-source.tar.gz`);
  if (!existsSync(src)) {
    if (!FETCH) throw new Error(`${src}: not here (--fetch makes it from ${FFMPEG.url})`);
    const tree = mkdtempSync(join(tmpdir(), "ffmpeg-source-")), at = (...a) => run("git", ["-C", tree, ...a]);
    try {
      at("init", "-q"); at("fetch", "-q", "--depth", "1", FFMPEG.url, FFMPEG.commit); at("checkout", "-q", "FETCH_HEAD");
      const get = async (f) => { const r = await fetch(FFMPEG.patches + f); if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.text(); };
      const names = (await get(".patches")).split("\n").filter(Boolean);
      mkdirSync(join(tree, "electron-patches")); writeFileSync(join(tree, "electron-patches/.patches"), names.join("\n") + "\n");
      for (const f of names) writeFileSync(join(tree, "electron-patches", basename(f)), await get(f));
      writeFileSync(join(tree, "SOURCE-OF-FFMPEG-DLL.txt"), `The source of ffmpeg.dll of Electron ${ELECTRON} (Windows x64), LGPL 2.1 or later (COPYING.LGPLv2.1).\nThis tree: ${FFMPEG.url} at ${FFMPEG.commit}, unchanged.\nelectron-patches/: what Electron ${ELECTRON} applies to it, in the order of .patches.\nBuilt as a part of Electron (BUILD.gn here; https://github.com/electron/electron/blob/v${ELECTRON}/docs/development/build-instructions-gn.md).\n`);
      at("add", "-A", "-f");
      const day = at("log", "-1", "--format=%cI").trim(), who = { GIT_AUTHOR_NAME: "-", GIT_AUTHOR_EMAIL: "-", GIT_COMMITTER_NAME: "-", GIT_COMMITTER_EMAIL: "-", GIT_AUTHOR_DATE: day, GIT_COMMITTER_DATE: day };
      run("git", ["-C", tree, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "source"], { env: { ...process.env, ...who } });
      at("archive", "--format=tar.gz", `--prefix=ffmpeg-electron-${ELECTRON}/`, "-o", src, "HEAD");
    } finally { rmSync(tree, { recursive: true, force: true }); }
  }
  writeFileSync(src + ".sha256", `${sha(src)}  ${basename(src)}\n`);
  // nothing of whoever builds it, in the text or in the programs
  try { console.log(run(join(HERE, "../../scripts/public-check.sh"), ["--zip", file, ...Object.values(INPUTS).flatMap((x) => ["--known", x.file])]).trim()); }
  catch (e) { rmSync(file); throw new Error("the check before it goes public found something; no zip is left\n" + (e.stdout || e.message)); }
  console.log(`${src}\n${(statSync(src).size / 1e6).toFixed(0)} MB\nsha256 ${sha(src)}`);
}
const digest = sha(file);
writeFileSync(file + ".sha256", `${digest}  ${name}.zip\n`);
console.log(`${file}\n${(statSync(file).size / 1e6).toFixed(0)} MB\nversion ${version}\nsha256 ${digest}`);
