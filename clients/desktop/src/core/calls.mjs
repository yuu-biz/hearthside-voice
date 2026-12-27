// The one table of what the window may ask of the main process: name -> most arguments.
// remote.mjs (the window's side) and rules.mjs (the main process's check) are both made from it; api.mjs's Server must have each name
// as a method. Adding a call = one line here + a method on Server (test/bridge.test.mjs fails otherwise).
export const CALLS = { view: 0, wake: 2, listen: 2, summon: 1, rest: 1, over: 1, reacted: 2, timer: 2, clip: 1, times: 1, character: 1, record: 1, clearRecord: 1, kept: 0, restore: 2, answer: 3, parts: 0, useParts: 1 };
export const NAMES = Object.keys(CALLS);

// where those calls go: [method, path below /api/v1/, what is sent]. `*` is one part of letters, digits, `_ . -`. sound: a recording, else JSON or
// nothing. The Tauri version's Rust side lets the window ask for these and nothing else (clients/desktop-tauri/rules); the paths under
// companion/ are the ones an older server hands over with a clip or a file. test/contract.test.mjs holds the table to api.mjs, both ways.
export const PATHS = [
  ["GET", "device"], ["POST", "device/wake", "sound"], ["POST", "device/summon"], ["POST", "device/rest"], ["POST", "device/parts"], ["POST", "device/heard"], ["GET", "device/clips/*"],
  ["GET", "events"], ["PUT", "settings"], ["PUT", "character"], ["GET", "parts"], ["PUT", "parts/use"], ["POST", "timers/*"], ["GET", "timers/*/audio"],
  ["GET", "memory/record"], ["POST", "memory/record/clear"], ["GET", "memory/kept"], ["POST", "memory/kept/*/restore"],
  ["POST", "conversation/listen", "sound"], ["POST", "conversation/heard"], ["POST", "conversation/over"], ["POST", "conversation/reacted"], ["POST", "conversation/chat"], ["POST", "conversation/speak"], ["GET", "conversation/audio/*"],
  ["POST", "errands/*/answer"], ["POST", "errands/news/tell"], ["GET", "errands/*/files/*"],
  ["GET", "companion/audio/*"], ["GET", "companion/desk/clips/*"], ["GET", "companion/desk/timers/*/audio"], ["GET", "companion/timers/*/audio"], ["GET", "companion/errands/*/files/*"],
];

// what the window may tell the main process (bridge.tell(kind, value)); main.mjs answers each, and nothing else
export const TELLS = ["up", "face", "notice", "count", "waited", "seen", "muted", "mic", "speaker", "finish", "pcsound", "login", "look"];
