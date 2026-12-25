// The through test of the ears on this PC (hearthside 0.4.23): the PC app's core (src/core/near.mjs, api.mjs) on a real server whose table has a
// part at the client, and a real hearthside-part stt (fake recognizer) on 127.0.0.1 as this PC's own ears. The Python side
// (server/tests/layers/test_through.py) starts both and runs this; it prints what went to the server and to the part as one JSON.
//   node test/through-near.mjs <server url> <part url> <part token> <a WAV of speech>
import { readFileSync } from "node:fs";
import { Server } from "../src/core/api.mjs";
import { Near } from "../src/core/near.mjs";

const [url, partUrl, partToken, wavPath] = process.argv.slice(2);
if (!wavPath) { console.error("usage: through-near.mjs <url> <part url> <part token> <wav>"); process.exit(2); }
const wav = new Uint8Array(readFileSync(wavPath));
const calls = [];
const watched = (to) => async (u, init) => {
  const r = await fetch(u, init);
  calls.push({ to, method: init.method || "GET", path: new URL(u).pathname, status: r.status });
  return r;
};
const pc = new Server({ url, token: "good", fetch: watched("server") });
const near = new Near([{ name: "app-ears", kind: "stt", url: partUrl, token: partToken }], { fetch: watched("part") });
const at = await near.declare(pc);
if (at.stt !== "app-ears") throw new Error("the ears are not here: " + JSON.stringify(at));
const woke = await near.hear(pc, "wake", wav, {});
const heard = await near.hear(pc, "listen", wav, {});
if (heard.action !== "send" || !heard.text) throw new Error("what this PC heard was not passed on: " + JSON.stringify(heard));
const down = new Near([{ name: "app-ears", kind: "stt", url: "http://127.0.0.1:9", token: "" }], { fetch: watched("part") });
await down.declare(pc);
const back = await down.hear(pc, "listen", wav, {});  // ears that cannot be reached: the server's own hear it
console.log(JSON.stringify({ calls, woke, heard: heard.text, back: back.text }));
