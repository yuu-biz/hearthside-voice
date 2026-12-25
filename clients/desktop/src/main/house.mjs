// A house's values over the table of defaults.mjs: house.json is { connect: { url, https, http, hint, moved_from }, pages: { talk, record },
// build: { cache, speech, silero, ... }, app: { before: [{ id, dataDir }] }, parts: [{ name, kind, url, token_file }] } (every part optional). settle() takes what was read and gives the whole; a part of a
// wrong kind is an error naming it (the build stops on it; the app, which cannot ask, runs on the table: see main.mjs).
import { readFileSync } from "node:fs";
import { APP, BUILD, CONNECT, PAGES, PARTS } from "./defaults.mjs";
import { LOCAL, NAME } from "../core/near.mjs";

const list = (v, name) => {
  if (!Array.isArray(v) || v.some((x) => typeof x !== "string" || !x || /[/\s]/.test(x))) throw new Error(`house.json: ${name} must be a list of host names`);
  return v;
};
const text = (v, name) => {
  if (typeof v !== "string") throw new Error(`house.json: ${name} must be a string`);
  return v;
};

export function settle(house = {}) {
  if (!house || typeof house !== "object" || Array.isArray(house)) throw new Error("house.json: must be an object");
  const c = house.connect ?? {}, pages = house.pages ?? {}, b = house.build ?? {};
  const connect = { ...CONNECT };
  if (c.url !== undefined) connect.url = text(c.url, "connect.url");
  if (c.https !== undefined) connect.https = list(c.https, "connect.https");
  if (c.http !== undefined) {
    connect.http = list(c.http, "connect.http");
    if (connect.http.some((h) => h === "*" || h.startsWith("."))) throw new Error("house.json: connect.http names hosts exactly (no \"*\", no domain): http is for an address the house means");
  }
  if (c.hint !== undefined) connect.hint = text(c.hint, "connect.hint");
  if (c.moved_from !== undefined) {
    if (!Array.isArray(c.moved_from)) throw new Error("house.json: connect.moved_from must be a list of addresses");
    connect.moved_from = c.moved_from.map((x, i) => text(x, `connect.moved_from[${i}]`));
    if (connect.moved_from.length && !connect.url) throw new Error("house.json: connect.moved_from needs connect.url (where the house is now)");
  }
  const out = { ...PAGES };
  for (const [k, v] of Object.entries(pages)) {
    if (typeof v !== "string" || !/^\/[\w#./?=&-]*$/.test(v)) throw new Error(`house.json: pages.${k} must be a path of the house's address`);
    out[k] = v;
  }
  const build = { ...BUILD };
  for (const [k, v] of Object.entries(b)) {
    if (!Object.hasOwn(BUILD, k)) throw new Error(`house.json: build.${k} is not a setting of the build`);
    build[k] = text(v, `build.${k}`);
  }
  const before = house.app?.before ?? APP.before;
  if (!Array.isArray(before) || before.some((x) => !x || typeof x.id !== "string" || !x.id || typeof x.dataDir !== "string" || !/^[\w.-]+$/.test(x.dataDir))) throw new Error("house.json: app.before must be a list of { id, dataDir } (dataDir is a folder's name)");
  const parts = house.parts ?? PARTS;
  if (!Array.isArray(parts)) throw new Error("house.json: parts must be a list of { name, kind, url, token_file }");
  parts.forEach((p, i) => {
    if (!p || typeof p !== "object" || !NAME.test(p.name ?? "")) throw new Error(`house.json: parts[${i}].name must be the name of a part of the house's [parts]`);
    if (p.kind !== "stt") throw new Error(`house.json: parts[${i}].kind must be "stt" (this app runs only its own ears)`);
    if (!LOCAL.test(p.url ?? "")) throw new Error(`house.json: parts[${i}].url must be http://127.0.0.1:<port> (a part of this PC)`);
    if (p.token_file !== undefined) text(p.token_file, `parts[${i}].token_file`);
  });
  if (new Set(parts.map((p) => p.name)).size !== parts.length) throw new Error("house.json: parts has a name twice");
  return { connect, pages: out, build, app: { before: before.map((x) => ({ id: x.id, dataDir: x.dataDir })) },
    parts: parts.map((p) => ({ name: p.name, kind: p.kind, url: p.url, token_file: p.token_file || "" })) };
}

// the file's content, or {} when it is not there; a file that is there and cannot be read is an error
export function readHouse(path) {
  let raw;
  try { raw = readFileSync(path, "utf8"); } catch (e) { if (e.code === "ENOENT") return {}; throw e; }
  try { return JSON.parse(raw); } catch (e) { throw new Error(`${path}: ${e.message}`); }
}
