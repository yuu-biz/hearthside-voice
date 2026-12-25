// The real client core (src/core/api.mjs: the PC app's calls) on a real server over real HTTP (docs/testing.md, the through test). The Python
// side (server/tests/layers/test_through.py) starts a server on fake parts and runs this; this calls every path of the contract that the server
// serves, once or more, and prints what went over the line as one JSON: [{method, path, status}]. An answer that is not 2xx throws (exit 1).
//   node test/through-client.mjs <server url> <a WAV of speech>
import { readFileSync } from "node:fs";
import { Server, events } from "../src/core/api.mjs";

const [url, wavPath] = process.argv.slice(2);
if (!url || !wavPath) { console.error("usage: through-client.mjs <url> <wav>"); process.exit(2); }
const wav = new Uint8Array(readFileSync(wavPath));

const calls = [];
const watched = async (u, init) => {
  const r = await fetch(u, init);
  calls.push({ method: init.method || "GET", path: new URL(u).pathname, status: r.status });
  return r;
};
// the PC app with a token without private voices, one with them, the owner's own screen, who carries the errands out, and the owner's
// own PC app (its token marked answers: it answers what an errand asks, T3)
const pc = new Server({ url, token: "good", fetch: watched });
const mine = new Server({ url, token: "good-answers", fetch: watched });
const own = new Server({ url, token: "good-private", fetch: watched });
const owner = new Server({ url, token: "good-owner", fetch: watched });
const worker = new Server({ url, token: "good-worker", fetch: watched });
const sse = async (r) => { const out = []; for await (const e of events(r.body)) if (e) out.push(e); return out; };
const ended = (evs, what) => { if (!evs.some((e) => e.type === "done")) throw new Error(what + " did not end with done: " + JSON.stringify(evs.slice(-3))); return evs; };

const view = await pc.view();                                       // GET  /device
if (view.answers !== false || (await mine.view()).answers !== true) throw new Error("the device does not say which PC may answer");
await pc.character(view.profile);                                   // PUT  /character (the one it has)
const heard = await pc.wake(wav);                                   // POST /device/wake (a line that is no call)
if (heard.wake !== false) throw new Error("a line without the call woke it: " + JSON.stringify(heard));
const declared = await pc.declareParts([]);                         // POST /device/parts (this one runs no part of its own)
if (JSON.stringify(declared.at_client) !== "{}") throw new Error("roles at a client that runs none: " + JSON.stringify(declared));
if ((await pc.wakeText("今日はいい天気だね", 1.5)).wake !== false) throw new Error("a written line without the call woke it");  // POST /device/heard
await pc.summon("3分のタイマーをかけて");                            // POST /device/summon (answered at once, no GPU: starts a timer)
let timers = await own.get("/timers");                              // GET  /timers
if (!timers.timers?.length) throw new Error("no timer was started: " + JSON.stringify(timers));
for (let k = 0; k < 50 && !timers.timers[0].audio; k++) {           // the voice says the words of the timer, in the background
  await new Promise((r) => setTimeout(r, 100));
  timers = await own.get("/timers");
}
const id = timers.timers[0].id;
await own.clip(`timers/${id}/audio`);                               // GET  /timers/{id}/audio (private voices only)
await pc.timer(id, "rung");                                         // POST /timers/{id}
const settings = await pc.get("/settings");                         // GET  /settings
await pc.times({ follow_seconds: settings.follow_seconds });        // PUT  /settings
await owner.put("/settings/place", { place: "" });                  // PUT  /settings/place (the owner's screen only)
await pc.record({ limit: 5 });                                      // GET  /memory/record
const cleared = await pc.clearRecord(view.profile);                 // POST /memory/record/clear (the test wrote one exchange)
if (!cleared.kept) throw new Error("nothing was put aside: " + JSON.stringify(cleared));
const kept = await pc.kept();                                       // GET  /memory/kept
if (kept.kept?.[0]?.id !== cleared.kept) throw new Error("the one put aside is not listed: " + JSON.stringify(kept));
await pc.restore(cleared.kept, view.profile);                       // POST /memory/kept/{id}/restore
if ((await pc.record({ limit: 5 })).turns?.length !== 1) throw new Error("the exchange did not come back");
const line = (await own.view()).clips.ack?.[0];                     // a fixed line the server has made (the test made one)
if (!line) throw new Error("the server told of no fixed line");
await own.clip(`device/clips/${line.url.split("/").pop()}`);        // GET  /device/clips/{name}
{
  const stop = new AbortController();                               // GET  /events: the first thing it tells, then hang up
  const r = await pc.call("GET", "/events", { signal: stop.signal, timeout: 0 });
  for await (const e of events(r.body)) if (e) { if (e.type !== "state") throw new Error("the first event is " + e.type); break; }
  stop.abort();
}
await pc.rest(true);                                                // POST /device/rest

// ----- the conversation's own paths (hearthside.api) -----
await owner.get("/conversation");                                   // GET  /conversation
await owner.get("/characters");                                     // GET  /characters
await owner.get("/voices");                                         // GET  /voices
await owner.put("/voice", { name: "" });                            // PUT  /voice (the character's own)
await owner.post("/conversation/start", {});                        // POST /conversation/start (fake parts: no GPU)
for (let k = 0; (await owner.get("/conversation")).state !== "ready"; k++) {
  if (k > 300) throw new Error("the companion did not get ready");
  await new Promise((r) => setTimeout(r, 100));
}
const said = [];
for await (const e of own.stream("chat", { text: "こんにちは" })) said.push(e);   // POST /conversation/chat
ended(said, "chat");
const clip = said.find((e) => e.type === "audio");
if (!clip) throw new Error("the reply had no clip: " + JSON.stringify(said.map((e) => e.type)));
await own.clip(`conversation/audio/${clip.url.split("?")[0].split("/").pop()}`);  // GET  /conversation/audio/{name} (the server still hands out the path before A6)
await own.over(["こんにちは。"]);                                     // POST /conversation/over
await own.reacted("うん。", "late");                                 // POST /conversation/reacted
await own.listen(wav);                                              // POST /conversation/listen
const written = await own.heardText("こんにちは、今日はいい天気だね。", 1.8); // POST /conversation/heard (the client's own ears)
if (written.action !== "send") throw new Error("a written line was not passed on: " + JSON.stringify(written));
ended(await sse(await owner.call("POST", "/conversation/talk?to=speak", { body: wav, type: "audio/wav", timeout: 60000 })), "talk");  // POST /conversation/talk
const read = [];
for await (const e of own.stream("speak", { text: "読み上げます。" })) read.push(e);   // POST /conversation/speak
ended(read, "speak");
// the errand the test wrote: taken, asked about, allowed, done, told, taken off the list
const list = await worker.get("/errands");                          // GET  /errands
const errand = list.errands.find((e) => e.state === "written");
if (!errand) throw new Error("no errand to carry out: " + JSON.stringify(list));
const path = `/errands/${errand.id}`;
let taken = await worker.post(path, { state: "running" });          // POST /errands/{tid}
const asked = await worker.post(path, { state: "asking", claim: taken.claim, ask: "下書きを保存してよい？" });
await mine.answer(errand.id, asked.ask.id, true);                   // POST /errands/{tid}/answer (the PC app with the mark)
taken = await worker.post(path, { state: "running" });
const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
const put = await (await worker.call("POST", `${path}/files?name=logo.png&claim=${taken.claim}`, { body: png, type: "application/octet-stream" })).json();  // POST /errands/{tid}/files
const got = new Uint8Array(await (await pc.call("GET", "/" + put.url)).arrayBuffer());   // GET  /errands/{tid}/files/{n} (a url of `files`)
if (got.length !== png.length || got.some((b, i) => b !== png[i])) throw new Error("the file came back otherwise");
await worker.post(path, { state: "done", claim: taken.claim, summary: "下書きを保存したよ。" });
const told = [];
for await (const e of own.stream("tell", {})) told.push(e);         // POST /errands/news/tell
ended(told, "tell");
await owner.call("DELETE", path);                                   // DELETE /errands/{tid}
const parts = await pc.parts();                                     // GET  /parts
if (!parts.chosen?.tts) throw new Error("the parts table has no voice: " + JSON.stringify(parts));
const moved = await pc.useParts({ use: { tts: [parts.chosen.tts] } }); // PUT  /parts/use (the same part: nothing moves)
if (moved.chosen.tts !== parts.chosen.tts) throw new Error("the voice moved: " + JSON.stringify(moved));
await owner.post("/conversation/reset", {});                        // POST /conversation/reset
await owner.post("/conversation/stop", {});                         // POST /conversation/stop

console.log(JSON.stringify(calls));
