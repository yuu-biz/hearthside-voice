// What to do with Windows' own records of this app, which carry its id: the value that starts it with Windows (HKCU's Run) and the
// start menu's shortcut (notices are shown only for an app whose shortcut has its id). Decided here, without Electron, so that it can
// be tested; main.mjs does what is decided. `app` is defaults.mjs APP; `exe` is the exe that runs now.

export const ARGS = ["--hidden"];
const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();

// When the window is shown without anybody asking for it. Started with Windows (--hidden) the app is the tray alone: no window at its
// start, and none when Windows' value (or the exe, with --hidden) starts it a second time while it runs. Started any other way (the exe
// opened by hand), the window shows, as it has since 0.3.3 (with a token or without one: without, it asks for one); and a second start is
// somebody opening it again.
export const quiet = (argv) => ARGS.every((a) => (argv || []).includes(a));
export const showAtStart = ({ argv }) => !quiet(argv);
export const showForSecond = (argv) => !quiet(argv);
// The window's size changed (compact <-> full, and once at its start, to the size it had): placed above the tray, and shown, only when it is shown now
export const placeOnMode = (visible) => !!visible;

// launchItems: app.getLoginItemSettings().launchItems. -> [{ set: { name, path, args, enabled } } | { remove: { name, path, args } }]
// The value of the id before is moved to the new id (what was switched off in Windows' own list stays off) and removed; the value of
// the id now is only made to point here when the folder moved.
export function loginPlan(launchItems, app, exe) {
  const mine = (launchItems || []).filter((x) => x.scope === "user");
  const now = mine.find((x) => x.name === app.id);
  const before = mine.filter((x) => app.before.some((b) => b.id === x.name));
  const plan = [];
  if (before.length && !now) plan.push({ set: { name: app.id, path: exe, args: ARGS, enabled: before[0].enabled } });
  for (const x of before) plan.push({ remove: { name: x.name, path: x.path, args: x.args } });
  if (now && (!same(now.path, exe) || !ARGS.every((a) => now.args?.includes(a)))) plan.push({ set: { name: app.id, path: exe, args: ARGS, enabled: now.enabled } });
  return plan;
}

// own, old: what shell.readShortcutLink gave for <name>.lnk and for the shortcut of a name before (null: not there or not readable).
// -> { removeOld, write } (write: false, or the link to write: replace it when `own` is there)
export function shortcutPlan(own, old, app, exe) {
  const ids = [app.id, ...app.before.map((b) => b.id)];
  return {
    removeOld: !!old && ids.includes(old.appUserModelId),
    write: !own || !same(own.target ?? "", exe) || own.appUserModelId !== app.id,
  };
}

// The window's page went away (render-process-gone): when to load it again. It never gives up (0.4.0): up to 5 times in 10 minutes it
// is 1 s, 2 s ... 5 s after the one before; more than that, a minute. Before, the sixth time in all (over days) was the last: the tray
// stayed, the window was dead, and the line to the server with it, and nothing said so.
// times: when it went away, before now -> { delay (ms), times (the ones that still count, with now) }
export const RELOAD_WITHIN = 10 * 60 * 1000;
export function reloadAfter(times, now) {
  const recent = [...times.filter((t) => now - t < RELOAD_WITHIN), now];
  return { delay: recent.length <= 5 ? 1000 * recent.length : 60000, times: recent };
}
