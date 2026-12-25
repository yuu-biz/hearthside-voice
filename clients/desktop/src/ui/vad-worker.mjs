// Silero VAD in the app (speech.cpp's WebAssembly build, put in vad/ by scripts/build.mjs): the last second of 16 kHz audio in,
// the regions of speech out. Nothing leaves the PC here.
const ready = (async () => {
  const { openSpeech } = await import("./vad/speech.mjs");
  const speech = await openSpeech();
  return speech.load(await (await fetch("vad/silero-vad.gguf")).blob());
})();
ready.then(() => postMessage({ ready: true }), (e) => postMessage({ broken: String(e?.message || e) }));
onmessage = async ({ data }) => {
  try {
    const model = await ready;
    postMessage({ id: data.id, regions: model.detect(data.samples, 16000, { threshold: data.threshold, min_speech_duration_ms: 90, min_silence_duration_ms: 100, speech_pad_ms: 0 }) });
  } catch (e) { postMessage({ id: data.id, broken: String(e?.message || e) }); }
};
