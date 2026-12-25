// Shared voicedMs parity tests against server/tests/voiced_cases.json.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { voicedMs } from "../src/core/voiced.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CASES_PATH = path.resolve(HERE, "../../../server/tests/voiced_cases.json");

function synthesizeFloat32(c, rate) {
  const n = c.length;
  const out = new Float32Array(n);
  const quant = (v) => Math.max(-32768, Math.min(32767, Math.round(32767 * v))) / 32768;
  if (c.kind === "silence") {
    return out;
  }
  if (c.kind === "sine") {
    for (let i = 0; i < n; i++) out[i] = quant(c.amp * Math.sin((2 * Math.PI * c.hz * i) / rate));
    return out;
  }
  if (c.kind === "vowel") {
    for (let i = 0; i < n; i++) {
      const t = i / rate;
      let v = 0;
      for (let k = 1; k <= 5; k++) v += Math.sin(2 * Math.PI * c.hz * k * t) / k;
      out[i] = quant(c.amp * v);
    }
    return out;
  }
  if (c.kind === "burst_vowel") {
    for (let i = c.start; i < c.end; i++) {
      const t = i / rate;
      let v = 0;
      for (let k = 1; k <= 5; k++) v += Math.sin(2 * Math.PI * c.hz * k * t) / k;
      out[i] = quant(c.amp * v);
    }
    return out;
  }
  if (c.kind === "keys") {
    let seed = c.seed;
    for (let i = 0; i < n; i++) {
      seed = (seed * 16807) % 2147483647;
      const noise = seed / 1073741824 - 1;
      out[i] = quant(c.amp * noise * Math.exp(-(i % 2400) / 160));
    }
    return out;
  }
  if (c.kind === "noise") {
    let seed = c.seed;
    for (let i = 0; i < n; i++) {
      seed = (seed * 16807) % 2147483647;
      const noise = seed / 1073741824 - 1;
      out[i] = quant(c.amp * noise);
    }
    return out;
  }
  throw new Error(`unknown kind: ${c.kind}`);
}

test("voicedMs matches server/hearthside/voiced.py on all shared cases", () => {
  const spec = JSON.parse(fs.readFileSync(CASES_PATH, "utf8"));
  for (const c of spec.cases) {
    const samples = synthesizeFloat32(c, spec.sample_rate);
    assert.equal(voicedMs(samples), c.expected_ms, c.name);
  }
});
