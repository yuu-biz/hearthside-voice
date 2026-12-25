import test from "node:test";
import assert from "node:assert/strict";
import { apart, choice, pick } from "../src/core/devices.mjs";

const usb = { id: "a", label: "会議用 スピーカーマイク" }, web = { id: "b", label: "Webcam" };
test("the chosen one; the usual one while it is unplugged; back when it is there again", () => {
  assert.deepEqual(pick(null, [usb, web]), { id: "", missing: null });
  assert.deepEqual(pick(usb, [usb, web]), { id: "a", missing: null });
  assert.deepEqual(pick(usb, [web]), { id: "", missing: "会議用 スピーカーマイク" });
  assert.deepEqual(pick(usb, [web, { id: "c", label: usb.label }]), { id: "c", missing: null });  // at another port
});
test("settings of 0.1.0, and nonsense", () => {
  assert.deepEqual(choice("abc"), { id: "abc", label: "" }); assert.equal(choice(""), null); assert.equal(choice(undefined), null); assert.equal(choice({ id: 3 }), null);
  assert.deepEqual(pick(choice("x"), [web]), { id: "", missing: "選んだ機器" });
});

test("two different things for hearing and speaking are told apart by their group", () => {
  const all = [["audioinput", "default", "g1"], ["audioinput", "m2", "g2"], ["audiooutput", "default", "g1"], ["audiooutput", "s2", "g2"]].map(([kind, deviceId, groupId]) => ({ kind, deviceId, groupId }));
  assert.equal(apart(all, "", ""), false); assert.equal(apart(all, "m2", ""), true); assert.equal(apart(all, "m2", "s2"), false);
  assert.equal(apart(all.map((d) => ({ ...d, groupId: "" })), "", ""), null);
});
