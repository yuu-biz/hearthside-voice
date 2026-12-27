// A zip that depends on its files alone: names in order, one time for all, the same compression everywhere (zlib of Node; Windows and Linux give the same bytes).
import { crc32, deflateRawSync } from "node:zlib";

// files: [{ name, data }]; when: seconds since 1970 (UTC), for every file
export function zip(files, when) {
  const d = new Date(when * 1000), year = Math.max(1980, d.getUTCFullYear());
  const time = (d.getUTCHours() << 11) | (d.getUTCMinutes() << 5) | (d.getUTCSeconds() >> 1), day = ((year - 1980) << 9) | ((d.getUTCMonth() + 1) << 5) | d.getUTCDate();
  const out = [], list = [];
  let at = 0;
  for (const { name, data } of [...files].sort((a, b) => (a.name < b.name ? -1 : 1))) {
    const n = Buffer.from(name, "utf8"), body = deflateRawSync(data, { level: 9 }), h = Buffer.alloc(26);
    h.writeUInt16LE(20, 0); h.writeUInt16LE(0x800, 2); h.writeUInt16LE(8, 4); h.writeUInt16LE(time, 6); h.writeUInt16LE(day, 8);  // version, UTF-8 names, deflate
    h.writeUInt32LE(crc32(data), 10); h.writeUInt32LE(body.length, 14); h.writeUInt32LE(data.length, 18); h.writeUInt16LE(n.length, 22);
    const tail = Buffer.alloc(14); tail.writeUInt32LE(0x81a4 * 0x10000, 6); tail.writeUInt32LE(at, 10);  // -rw-r--r--, where it is
    out.push(Buffer.from("PK\x03\x04", "latin1"), h, n, body);
    list.push(Buffer.from("PK\x01\x02\x14\x03", "latin1"), h, tail, n);
    at += 30 + n.length + body.length;
  }
  const dir = Buffer.concat(list), end = Buffer.alloc(22);
  end.write("PK\x05\x06", "latin1"); end.writeUInt16LE(files.length, 8); end.writeUInt16LE(files.length, 10); end.writeUInt32LE(dir.length, 12); end.writeUInt32LE(at, 16);
  return Buffer.concat([...out, dir, end]);
}
