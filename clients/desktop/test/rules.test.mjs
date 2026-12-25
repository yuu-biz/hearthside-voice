import test from "node:test";
import assert from "node:assert/strict";
import { inflateSync } from "node:zlib";
import { callOk, houseUrl, IMAGES, mayUse, moved, page, presetItems, saveName, shownFile, theme, token } from "../src/main/rules.mjs";
import { settle } from "../src/main/house.mjs";
import { ico, png } from "../src/main/icons.mjs";

// a house's rule of where the app may connect (house.json connect; the real one of this repository is tested beside it)
const RULE = settle({ connect: { url: "https://home.example.net:8190", https: [".example.net"], http: [], hint: "x" } }).connect;

test("the house's address: https inside its own domain only", () => {
  assert.equal(houseUrl("https://home.example.net:8190/", RULE), "https://home.example.net:8190");
  for (const u of ["http://home.example.net:8190", "https://example.com", "https://evil.com/.example.net", "https://a.example.net.evil.com", "https://u:p@a.example.net", "https://a.example.net/x", "file:///etc/passwd", "", null, "http://127.0.0.1:1"]) assert.equal(houseUrl(u, RULE), null, String(u));
  assert.equal(houseUrl("http://127.0.0.1:8123", RULE, true), "http://127.0.0.1:8123");
});

test("the window's files: ui and core, nothing above them", () => {
  assert.deepEqual(page("app://panel/ui/index.html"), { path: "ui/index.html", type: "text/html; charset=utf-8" });
  for (const u of ["app://panel/main/main.mjs", "app://panel/ui/../main/main.mjs", "app://panel/ui/%2e%2e/main/main.mjs", "app://panel/ui/..%2fmain/main.mjs", "app://other/ui/index.html", "file:///ui/index.html", "app://panel/ui/x.exe"]) assert.equal(page(u), null, u);
});

test("permissions: the microphone and the PC's own sound, for its own page", () => {
  const me = "app://panel/ui/index.html";
  assert.equal(mayUse("media", me, { mediaTypes: ["audio"] }), true);
  assert.equal(mayUse("media", me, { mediaType: "audio" }), true);
  for (const d of [{ mediaTypes: ["audio", "video"] }, { mediaTypes: [] }, {}]) assert.equal(mayUse("media", me, d), false);
  assert.equal(mayUse("media", "https://example.com", { mediaTypes: ["audio"] }), false);
  for (const p of ["geolocation", "notifications", "clipboard-read", "openExternal"]) assert.equal(mayUse(p, me), false);
  assert.equal(mayUse("display-capture", me), true);  // the PC's own sound: main.mjs says what is handed over
  assert.equal(mayUse("display-capture", "https://example.com"), false);
});

test("calls: only the listed ones, of a sane size", () => {
  assert.equal(callOk("summon", ["今何時？"]), true); assert.equal(callOk("wake", [new Uint8Array(10), { early: true }]), true);
  assert.equal(callOk("record", [{ before: 5, limit: 40 }]), true); assert.equal(callOk("record", [{}, 1]), false);
  for (const [n, a] of [["constructor", []], ["call", ["GET", "/jobs"]], ["follow", []], ["summon", ["a", "b"]], ["wake", ["x"]], ["wake", [new Uint8Array(3 << 20)]], ["summon", ["あ".repeat(30000)]], ["rest", null]]) assert.equal(callOk(n, a), false, n);
  assert.equal(token("abcdefghijklmnopqrstuvwxyz012345"), "abcdefghijklmnopqrstuvwxyz012345");
  for (const t of ["short", "has space in it 0123456789", "x\r\nHost: evil 0123456789", null]) assert.equal(token(t), null);
});

test("tray pictures: one for each look, readable", () => {
  const seen = new Set();
  for (const f of ["waiting", "listening", "waking", "thinking", "speaking", "muted", "offline", "locked", "busy"]) {
    const b = png(f, 16), len = b.readUInt32BE(33), raw = inflateSync(b.subarray(41, 41 + len));
    assert.equal(raw.length, 16 * 65); seen.add(raw.toString("hex"));
  }
  assert.equal(seen.size, 9);
  assert.equal(ico().readUInt16LE(4), 6);
});

test("the look: light or dark as the web page has it, and a set of soft colours; anything else is the default", () => {
  assert.deepEqual(theme({ theme: "dark", palette: "sakura" }), { theme: "dark", palette: "sakura" });
  assert.deepEqual(theme({ theme: "light", palette: "sora" }), { theme: "light", palette: "sora" });
  assert.deepEqual(theme(undefined), { theme: "system", palette: "midori" });
  assert.deepEqual(theme({ theme: "<b>", palette: "red; x" }), { theme: "system", palette: "midori" });
});

test("an errand's file in the window: app://panel/files/ + the address the record gave, nothing else", () => {
  assert.equal(shownFile("app://panel/files/errands/e1.ab/files/2"), "errands/e1.ab/files/2");
  assert.equal(shownFile("app://panel/files/companion/errands/e1/files/10"), "companion/errands/e1/files/10");
  for (const u of ["app://panel/files/errands/../x/files/1", "app://panel/files/errands/e1/files/1?x=1", "app://panel/files/errands/e1/files/1#a", "app://panel/files/errands/e1/files/a",
    "app://panel/files/settings", "app://panel/ui/index.html", "app://other/files/errands/e1/files/1", "https://panel/files/errands/e1/files/1", "app://panel/files/errands/e1/files/1/x", "", null]) assert.equal(shownFile(u), null, String(u));
  assert.deepEqual(IMAGES, ["image/png", "image/jpeg", "image/gif", "image/webp"]);  // drawn as pictures; pdf and text are only saved
});

test("the name to save a file under: the last part, without the signs Windows refuses", () => {
  assert.equal(saveName("報告.md"), "報告.md");
  assert.equal(saveName("C:\\Users\\x\\a.png"), "a.png");
  assert.equal(saveName("../../a.png"), "a.png");
  assert.equal(saveName('a<b>:"c"|?*.txt'), "a_b___c____.txt");
  assert.equal(saveName("x. "), "x");
  assert.equal(saveName("con.txt"), "file_con.txt");
  assert.equal(saveName(""), "file");
  assert.equal(saveName(null), "file");
  assert.ok(saveName("a".repeat(300)).length <= 120);
});

test("a house that moved: an app set to an address it moved from is set to where it is now, once; another address stays", () => {
  const c = settle({ connect: { url: "https://home.example.net:8395", https: [".example.net"], http: [], moved_from: ["https://home.example.net:8190", "https://old.example.net/"] } }).connect;
  assert.equal(moved("https://home.example.net:8190", c), "https://home.example.net:8395");
  assert.equal(moved("https://old.example.net", c), "https://home.example.net:8395");
  assert.equal(moved("https://home.example.net:8395", c), null, "already there");
  assert.equal(moved("https://mine.example.net:8190", c), null, "the owner's own choice");
  for (const x of [undefined, "", "not a url"]) assert.equal(moved(x, c), null, String(x));
  assert.equal(moved("https://home.example.net:8190", settle().connect), null, "a house that says nothing");
  // where it moves to must pass the house's own rule
  assert.equal(moved("https://a.example.net", { ...c, url: "http://evil.example", moved_from: ["https://a.example.net"] }), null);
});

test("the tray's presets of the parts: shown only when there are some to choose, the one in use checked", () => {
  assert.deepEqual(presetItems(null, () => {}), []);  // an older server: no parts table
  assert.deepEqual(presetItems({ presets: {}, preset: "home" }, () => {}), []);
  const chose = [];
  const [item] = presetItems({ presets: { home: {}, game: { tts: ["a"] } }, preset: "game" }, (n) => chose.push(n));
  assert.equal(item.label, "部品の組み合わせ");
  assert.deepEqual(item.submenu.map((x) => [x.label, x.checked]), [["いつもの", false], ["game", true]]);
  item.submenu[0].click();
  assert.deepEqual(chose, ["home"]);
});
