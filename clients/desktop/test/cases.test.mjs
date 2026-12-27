// The rules of where the app may connect and of house.json, by the same cases as the Tauri version's Rust side (test/cases.json).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { settle } from "../src/main/house.mjs";
import { houseUrl, moved } from "../src/main/rules.mjs";

const cases = JSON.parse(readFileSync(new URL("cases.json", import.meta.url), "utf8"));

test("where the app may connect", () => { for (const c of cases.addresses) assert.equal(houseUrl(c.url, settle(c.house).connect), c.is, JSON.stringify(c)); });
test("a house that moved", () => { for (const c of cases.moves) assert.equal(moved(c.saved, settle(c.house).connect), c.to, JSON.stringify(c)); });
test("house.json: taken, or refused", () => {
  for (const c of cases.houses) { if (c.ok) settle(c.house); else assert.throws(() => settle(c.house), /house\.json/, JSON.stringify(c)); }
});
