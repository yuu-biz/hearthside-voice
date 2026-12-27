"""The light voice: chibi-tts (4.5 M parameters, on the CPU) with chibi-yomi for the readings: the same lines on stdin and stdout as
companion_tts.py (docs/plugins.md), so a voice of [companion] light_voices, or [companion] tts_worker, can be it.

Run with a Python that has chibi-tts, chibi-yomi, scipy and soundfile (server/requirements-chibi.txt), never the server's:
  python companion_tts_chibi.py VOICE.json SETTINGS.json
VOICE.json: {"model": the folder of a chibi-tts checkpoint, "yomi": the folder of chibi-yomi (its words.tsv too), "voice": a voice of the
model ("": its only one), "words": {"word": "カタカナ', the pitch falls after '"}, "threads": 2}. SETTINGS.json is not needed (the voice is in
the model): it is there for the protocol. Everything is read from these folders; nothing is fetched.

One voice, one way of speaking: ref, reading, num_steps and the captions of a request are taken and do nothing. The marks for
feelings ([warm], <emphasis>) are not read aloud (chibi_text.py). duration_scale (>1 slower) and eq work as they do elsewhere."""
import json
import os
import sys
import time


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        v = json.load(f)
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)  # what a library prints goes to the log, never into the protocol

    def send(d):
        proto.write(json.dumps(d, ensure_ascii=False) + "\n")
        proto.flush()

    send({"holding": True})
    line = sys.stdin.readline()
    if not line or json.loads(line).get("cmd") != "load":
        return
    t0 = time.time()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import chibi_tts
    import numpy as np
    import soundfile as sf
    import torch
    from chibi_text import clean, people
    from chibi_tts.infer import NothingToSay
    from chibi_tts.text import reader as reader_of
    from clip_tidy import tidy
    torch.set_num_threads(max(1, int(v.get("threads") or 2)))
    model = chibi_tts.load(v["model"], "cpu")
    rate, names = model.config.sample_rate, model.config.voices
    name = v.get("voice") or (names[0] if len(names) == 1 else "")
    if name not in names:
        print(f"the model has no voice {name!r} (there are: {', '.join(names)})", file=sys.stderr)
        sys.exit(1)
    reader = reader_of(v["yomi"], os.path.join(v["yomi"], "words.tsv"), "cpu")
    words = []
    for word, kana in (v.get("words") or {}).items():
        try:
            reader.add_word(word, kana)
            words.append(word)
        except ValueError as e:  # one bad line of the settings does not take the voice away
            print(f"words: {word!r} is left out: {e}", file=sys.stderr)

    def synth(text, out, seed, scale=1.0, eq=None):
        try:
            x, _ = chibi_tts.speak(model, reader, people(clean(text), words), name, speed=min(4.0, max(0.25, 1.0 / scale)), seed=seed)
            x = tidy(x.numpy(), rate, eq)
        except NothingToSay:  # marks only: a short silence, so the reply goes on
            x = np.zeros(rate // 10, dtype=np.float32)
        sf.write(out + ".tmp.wav", x, rate, subtype="PCM_16")
        os.replace(out + ".tmp.wav", out)
        return len(x) / rate

    warm = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), f".warm-{os.getpid()}.wav")
    for t in ("はい。", "今日はいい天気だね、少し歩こうか。"):  # the first lines are slow ones
        synth(t, warm, 1)
    os.unlink(warm)
    send({"ready": True, "load_s": round(time.time() - t0, 2), "voice_s": None, "device": "cpu"})
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if m.get("cmd") == "character":
            send({"ok": True, "voice_s": None})
            continue
        if m.get("cmd") != "speak":
            continue
        t1 = time.time()
        try:
            sec = synth(m["text"], m["out"], int(m.get("seed", 1)), float(m.get("duration_scale") or 1.0), m.get("eq"))
            send({"ok": True, "out": m["out"], "seconds": round(sec, 2), "synth_s": round(time.time() - t1, 3)})
        except Exception as e:  # noqa: BLE001 - this clip only
            send({"ok": False, "out": m.get("out"), "error": f"{type(e).__name__}: {str(e)[:300]}"})


if __name__ == "__main__":
    main()
