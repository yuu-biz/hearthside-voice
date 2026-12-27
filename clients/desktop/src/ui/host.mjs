// What puts window.hearthside there, before panel.mjs runs. In the Electron version preload.cjs has done it by now, and this file is empty;
// the Tauri version's build puts its own here (clients/desktop-tauri/host/host.mjs, by scripts/stage.mjs).
