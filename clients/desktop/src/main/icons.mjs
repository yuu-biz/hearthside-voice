// The tray's pictures, drawn here: shape and colour both tell the state (a ring waits, a disc listens, bars speak, a
// slash is muted). PNG and ICO without any library.
import { deflateSync, crc32 } from "node:zlib";

const GREY = [134, 150, 144], GREEN = [34, 150, 108], ORANGE = [222, 118, 48], RED = [205, 62, 82];
const KIND = { waiting: "ring", busy: "wait", listening: "disc", hearing: "disc", waking: "half", thinking: "dot", speaking: "bars", muted: "slash", nomic: "slash", setup: "dash", offline: "dash", locked: "small" };
const TINT = { waiting: GREY, busy: ORANGE, listening: GREEN, hearing: GREEN, waking: ORANGE, thinking: ORANGE, speaking: ORANGE, muted: RED, nomic: RED, setup: RED, offline: GREY, locked: GREY };

// is this point (−1..1 both ways) part of the picture?
function inside(kind, x, y) {
  const r = Math.hypot(x, y), ring = r <= 0.88 && r >= 0.62;
  if (kind === "ring") return ring;
  if (kind === "wait") return ring || (Math.abs(x) < 0.12 && y > -0.45 && y < 0.1) || (Math.abs(y - 0.02) < 0.12 && x > -0.12 && x < 0.38);  // a clock
  if (kind === "disc") return r <= 0.88;
  if (kind === "half") return ring || (r <= 0.88 && y > 0);
  if (kind === "dot") return ring || r < 0.3;
  if (kind === "small") return r <= 0.42;
  if (kind === "dash") return ring && (Math.atan2(y, x) / Math.PI * 4 + 8) % 1 < 0.58;
  if (kind === "slash") return (ring && Math.abs(x + y) > 0.3) || (Math.abs(x + y) < 0.16 && r <= 0.95);
  const bar = (cx, h) => Math.abs(x - cx) < 0.13 && Math.abs(y) < h;  // bars
  return bar(-0.66, 0.36) || bar(-0.22, 0.84) || bar(0.22, 0.56) || bar(0.66, 0.3);
}

export function png(face, size, mark = false) {
  const N = 5, row = size * 4 + 1, raw = Buffer.alloc(row * size), kind = KIND[face] || "dash", tint = TINT[face] || GREY;
  for (let py = 0; py < size; py++) for (let px = 0; px < size; px++) {
    let a = 0, m = 0, gap = 0;
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
      const x = ((px + (i + 0.5) / N) / size) * 2 - 1, y = ((py + (j + 0.5) / N) / size) * 2 - 1, d = Math.hypot(x - 0.62, y + 0.62);
      if (mark && d < 0.36) m++; else if (mark && d < 0.5) gap++; else if (inside(kind, x, y)) a++;
    }
    const o = py * row + 1 + px * 4, c = m > a ? ORANGE : tint;
    raw.set([...c, Math.round((Math.max(m, 0) + a) / (N * N) * 255)], o);
  }
  const chunk = (type, data) => { const b = Buffer.concat([Buffer.from(type), data]), out = Buffer.alloc(b.length + 8); out.writeUInt32BE(data.length, 0); b.copy(out, 4); out.writeUInt32BE(crc32(b), b.length + 4); return out; };
  const head = Buffer.alloc(13); head.writeUInt32BE(size, 0); head.writeUInt32BE(size, 4); head.set([8, 6, 0, 0, 0], 8);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", head), chunk("IDAT", deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}

export function ico(face = "listening", sizes = [16, 24, 32, 48, 64, 256]) {
  const pics = sizes.map((s) => png(face, s)), head = Buffer.alloc(6 + 16 * sizes.length);
  head.writeUInt16LE(1, 2); head.writeUInt16LE(sizes.length, 4);
  let at = head.length;
  sizes.forEach((s, i) => { const o = 6 + 16 * i; head[o] = head[o + 1] = s % 256; head.writeUInt16LE(1, o + 4); head.writeUInt16LE(32, o + 6); head.writeUInt32LE(pics[i].length, o + 8); head.writeUInt32LE(at, o + 12); at += pics[i].length; });
  return Buffer.concat([head, ...pics]);
}
