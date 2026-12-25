// Which microphone and speaker to use: the one chosen, if it is plugged in, else the usual one of Windows, and back when it is
// plugged in again. choice: { id, label } or null (the usual one). list: [{ id, label }] of what is there now.
export function pick(choice, list) {
  if (!choice?.id) return { id: "", missing: null };
  const d = list.find((x) => x.id === choice.id) || (choice.label && list.find((x) => x.label === choice.label));  // the id can change, e.g. at another USB port
  return d ? { id: d.id, missing: null } : { id: "", missing: choice.label || "選んだ機器" };
}

// Are the microphone and the speaker in use two different things (a webcam and a monitor)? all: enumerateDevices(); the ids in
// use, "" for the usual one. null when Windows does not tell.
export function apart(all, mic, speaker) {
  const group = (kind, id) => all.find((d) => d.kind === kind && d.deviceId === (id || "default"))?.groupId;
  const m = group("audioinput", mic), s = group("audiooutput", speaker);
  return m && s ? m !== s : null;
}

// what settings.json holds (0.1.0 kept the bare id) -> a choice
export function choice(v) {
  if (typeof v === "string") return v ? { id: v, label: "" } : null;
  return v && typeof v.id === "string" && v.id ? { id: v.id.slice(0, 200), label: String(v.label || "").slice(0, 200) } : null;
}
