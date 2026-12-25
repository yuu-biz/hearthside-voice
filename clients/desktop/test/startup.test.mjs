// Started with Windows (--hidden) the app shows no window (0.3.12). There is no Electron to start here, so the decisions are made in startup.mjs
// and tried as they are, and main.mjs is read for where it shows the window: each place is one of a short list, and the ones that could show it
// unasked (its own start, a second start) ask startup.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { ARGS, placeOnMode, quiet, RELOAD_WITHIN, reloadAfter, showAtStart, showForSecond } from "../src/main/startup.mjs";

const EXE = ["C:\\Apps\\hearthside\\companion.exe"];
const main = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "src", "main", "main.mjs"), "utf8");

test("--hidden is what Windows' value starts it with, and the window does not show for it: not at its start, not for a second start", () => {
  assert.deepEqual(ARGS, ["--hidden"]);
  assert.equal(quiet([...EXE, "--hidden"]), true);
  assert.equal(quiet(EXE), false);
  assert.equal(quiet(undefined), false);
  assert.equal(showAtStart({ argv: [...EXE, "--hidden"] }), false, "started with Windows: only the tray, with a token or without one");
  assert.equal(showAtStart({ argv: EXE }), true, "started by hand: the window shows, as it has since 0.3.3 (without a token it asks for one)");
  assert.equal(showForSecond([...EXE, "--hidden"]), false, "Windows' value starts it while it runs: nothing to show");
  assert.equal(showForSecond(EXE), true, "the exe opened again by hand: the window comes");
});

test("a window that only said its size at its start is not shown; a window that is shown is placed again", () => {
  assert.equal(placeOnMode(false), false);
  assert.equal(placeOnMode(true), true);
  assert.equal(placeOnMode(undefined), false);
});

test("main.mjs shows the window in these places and no other, and asks startup.mjs at the three that could show it unasked", () => {
  const places = main.split("\n").map((l, i) => [i + 1, l.trim()]).filter(([, l]) => /(?<![\w.])show\(\)|\bshape\(settings\b/.test(l) && !/^function (show|shape)\b/.test(l) && !l.startsWith("//"));
  const kinds = places.map(([, l]) =>
    /showForSecond\(argv\)\) show\(\)/.test(l) ? "second start, asked" :
    /showAtStart\(/.test(l) ? "its start, asked" :
    /shape\(settings, placeOnMode\(win\.isVisible\(\)\)\)/.test(l) ? "size, placed when shown" :
    /^if \(place\) show\(\);/.test(l) ? "the size's own" :
    /shape\(settings, false\)/.test(l) ? "size at start, not shown" :
    /click: \(\) => show\(\)/.test(l) ? "tray menu: open" :
    /click: \(\) => \{ show\(\); pc\("(settings|setup)"\)/.test(l) ? "tray menu: settings, token" :
    /win\.isVisible\(\) \? win\.hide\(\) : show\(\)/.test(l) ? "tray click" :
    /x\.on\("click", \(\) => \{ notices\.delete\(x\); show\(\); \}\)/.test(l) ? "a notice clicked" : `UNKNOWN: ${l}`);
  assert.deepEqual(kinds.filter((k) => k.startsWith("UNKNOWN")), []);
  assert.deepEqual([...new Set(kinds)].sort(), ["a notice clicked", "its start, asked", "second start, asked", "size at start, not shown", "size, placed when shown", "the size's own",
    "tray click", "tray menu: open", "tray menu: settings, token"].sort());
  assert.ok(!/process\.argv\.includes\("--hidden"\)/.test(main), "--hidden is read in startup.mjs only");
});

test("the window's page that went away is loaded again, for ever: quickly at first, a minute apart when it keeps going", () => {
  let times = [], delays = [];
  for (let i = 0; i < 8; i++) { const r = reloadAfter(times, 1000 + i * 1000); times = r.times; delays.push(r.delay); }
  assert.deepEqual(delays, [1000, 2000, 3000, 4000, 5000, 60000, 60000, 60000]);
  // days later: the old ones do not count (before 0.4.0 the sixth one in all was the last, and the window stayed dead)
  const later = reloadAfter(times, 1000 + 3 * 24 * 3600 * 1000);
  assert.deepEqual(later, { delay: 1000, times: [1000 + 3 * 24 * 3600 * 1000] });
  assert.equal(RELOAD_WITHIN, 600000);
});

test("main.mjs says in the log each thing that ends or changes a run (log.mjs): the list is read here, so a hook taken out is a failing test", () => {
  for (const what of ["uncaughtException", "unhandledRejection", "render-process-gone", "child-process-gone", "before-quit", "will-quit", '"quit"', "session-end", '"suspend"', '"resume"', '"lock-screen"', '"unlock-screen"', "SIGTERM", "second-instance", "no-lock", "link-failed", "window-unresponsive", '"alive"'])
    assert.ok(main.includes(what), what);
  assert.doesNotMatch(main, /\+\+crashes <= 5/, "the window is not given up on after the sixth time");
  assert.match(main, /process\.on\("exit"/);
});
