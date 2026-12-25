// The one table of what the window may ask of the main process: name -> most arguments.
// remote.mjs (the window's side) and rules.mjs (the main process's check) are both made from it; api.mjs's Server must have each name
// as a method. Adding a call = one line here + a method on Server (test/bridge.test.mjs fails otherwise).
export const CALLS = { view: 0, wake: 2, listen: 2, summon: 1, rest: 1, over: 1, reacted: 2, timer: 2, clip: 1, times: 1, character: 1, record: 1, clearRecord: 1, kept: 0, restore: 2, answer: 3, parts: 0, useParts: 1 };
export const NAMES = Object.keys(CALLS);

// what the window may tell the main process (bridge.tell(kind, value)); main.mjs answers each, and nothing else
export const TELLS = ["up", "face", "notice", "count", "waited", "seen", "muted", "mic", "speaker", "finish", "pcsound", "login", "look"];
