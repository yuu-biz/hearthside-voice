// How tall the line of the panel stands for each look (0 flat to 1 full). While the microphone is open it follows its level,
// also in the waiting look: not as tall as while listening, but on the scale of the settings' meter (-60 dB to the end), so that
// a voice at the desk (about -30 dB) stands well clear of the line and a still room does not.
export const WAITING_MAX = 0.6;
const level = (db) => Math.max(0, Math.min(1, (db + 55) / 45));
const meter = (db) => Math.max(0, Math.min(1, (db + 60) / 40));
const MIC = new Set(["waiting", "busy", "listening", "hearing"]);  // the looks that show the microphone

// db: the microphone's level (dBFS); t: ms, for the slow look of the waking; random: for the speaking look
export function height(face, db, t = 0, random = Math.random) {
  if (face === "listening" || face === "hearing") return level(db);
  if (face === "waiting" || face === "busy") return WAITING_MAX * meter(db);
  if (face === "speaking") return 0.25 + 0.45 * random();
  if (face === "waking" || face === "thinking") return 0.12 + 0.1 * Math.sin(t / 260);
  return 0;
}

// For those who asked the system for less motion: the line neither moves nor scrolls, it stays straight, and the microphone's
// level shows as how thick it is (1.5 to 4.5 px). The looks that do not show the microphone stay as thin as ever.
export const thickness = (face, db) => 1.5 + (MIC.has(face) ? 3 * meter(db) : 0);
