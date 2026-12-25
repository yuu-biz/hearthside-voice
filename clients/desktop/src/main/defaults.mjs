// The app's defaults, in one table: its names, where it keeps its data, the rule for
// where it may connect, the pages of the house it opens in the browser, and how the zip is built. Nothing else in the app says
// a value for these. What a house decides (its address, its pages, where its files are) is in house.json beside the app (the
// build puts the file it was given there: --house), laid over this table by house.mjs; without one, the app runs on the table.

export const APP = {
  id: "hearthside",  // the AppUserModelID (notices, the start menu's shortcut) and the name of the value that starts it with Windows
  name: "hearthside",  // what the window, the tray, the shortcut and the exe's product are called
  namesBefore: ["コンパニオン"],  // what it was called up to 0.4.17: a start menu shortcut of that name with this app's id is taken away
  company: "hearthside",  // the exe's CompanyName
  dataDir: "hearthside",  // the folder of settings.json and counts.json under %APPDATA%
  // the ids and folders it had before, newest first: what is in the folder of the first one found is carried over once (carry.mjs),
  // the login value and the shortcut of that id are replaced by the new id's. Only a house knows what it shipped before: it says them in
  // house.json (app.before); the table has none.
  before: [],
};

// where it may connect: https for a host that one of `https` names (an entry that starts with a dot is a domain, "*" is any host),
// http only for a host that `http` names exactly. Nothing else: no user, path, query or fragment. `hint`: what the setup says when
// an address does not fit. `moved_from`: the addresses the house was at before (a house that moved says them): an app that was
// set to one of them is set to `url` once, when it starts, with the same token. A house tightens or opens this in house.json.
export const CONNECT = {
  url: "",  // the address it starts with (a house gives its own); empty: the setup asks
  https: ["*"],
  http: ["127.0.0.1"],
  hint: "接続先は、https で始まる URL にしてください。",
  moved_from: [],
};

// the pages of the house that the window may open in the browser, by what they are for: talk (where an answer is given), record
// (where what was said is kept). A path after the address. None: the window shows no button for them.
export const PAGES = {};

// the parts this PC runs itself (hearthside 0.4.23, src/core/near.mjs): [{ name, kind: "stt", url, token_file }]. name: the part's name in the
// house's [parts] (at = "client"); url: where it listens on this PC (http://127.0.0.1:<port> only); token_file: the file of its token on this
// PC (~ is the home), read when the app starts. None: every role is the server's, as before.
export const PARTS = [];

// the zip: `node scripts/build.mjs`. Files that are not in git (Electron's release, speech.cpp's and Silero's builds) are looked for
// below these; ~ is the home of whoever builds. The build is the one place that reads them.
export const BUILD = {
  electron: "45.7.0",  // the Electron release the app is made from
  cache: "~/.cache/hearthside",  // <cache>/electron/<electron>/ holds the release's zip; the zip is made in <cache>/desktop/
  speech: "",  // a folder with speech.cpp's WebAssembly build in wasm-<speechVersion>/ (the VAD in the window); empty: the published file that build.mjs --fetch gets
  speechVersion: "0.11.2",
  silero: "",  // a folder with Silero VAD's GGUF in a folder named by its SHA-256; empty: as above
};
