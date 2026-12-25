"""The companion's voice by Irodori v5 MF (4 steps) in speech.cpp: the same lines on stdin and stdout as companion_tts.py,
so that [companion] tts_worker can choose it (docs/house-config.md 「部品の差し替え」).

Run inside the house's gate with a Python that has numpy and soundfile (Irodori v5's own .venv):
  python companion_tts_mf.py /path/to/speech /path/to/Irodori-TTS-1.3B-MF-v5-Q8_0.gguf SETTINGS.json
MF takes no description of a voice (voice_caption): the reference is a recording, `ref` of a request or lock_file (the
character's voice, made once by companion_tts.py). style_caption goes along as `instructions`. The speech worker's path to
the model is a file, so it never fetches anything.
"""
import base64
import json
import os
import subprocess
import sys
import time


def main():
    exe, model, settings = sys.argv[1:4]
    with open(settings, encoding="utf-8") as f:
        st = json.load(f)
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)

    def send(d):
        proto.write(json.dumps(d, ensure_ascii=False) + "\n")
        proto.flush()

    send({"holding": True})
    line = sys.stdin.readline()
    if not line or json.loads(line).get("cmd") != "load":
        return
    t0 = time.time()
    import numpy as np
    from clip_tidy import tidy
    import soundfile as sf
    p = subprocess.Popen([exe, "worker", model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1,
                         env=dict(os.environ, SPEECH_NO_UPDATE_CHECK="1"))
    m = json.loads(p.stdout.readline() or "{}")
    if m.get("type") != "ready":
        print(f"speech worker did not start: {m}", file=sys.stderr)
        sys.exit(1)
    rate, n, voices = int(m["model"].get("sample_rate") or 48000), [0], {}

    def ask(req):
        n[0] += 1
        rid = str(n[0])
        p.stdin.write(json.dumps({**req, "id": rid}, ensure_ascii=False) + "\n")
        p.stdin.flush()
        pcm = []
        while True:
            line = p.stdout.readline()
            if not line:
                raise RuntimeError("the speech worker stopped")
            a = json.loads(line)
            if a.get("id") not in (rid, None):
                continue
            if a["type"] == "chunk":
                pcm.append(base64.b64decode(a["pcm"]))
            elif a["type"] == "end":
                return b"".join(pcm)
            elif a["type"] in ("error", "cancelled"):
                raise RuntimeError((a.get("error") or {}).get("message", a["type"]))

    def voice(path):
        key = (path, os.stat(path).st_mtime_ns)
        if key not in voices:
            name = f"v{len(voices)}"
            ask({"type": "add_voice", "name": name, "path": path})
            voices[key] = name
        return voices[key]

    def synth(text, out, seed, ref, steps=None):
        req = {"type": "synthesize", "text": text, "voice": voice(ref), "seed": seed}
        if st.get("style_caption"):
            req["instructions"] = st["style_caption"]
        x = np.frombuffer(ask(req), dtype="<i2").astype(np.float32) / 32768
        x = tidy(x, rate)
        sf.write(out + ".tmp.wav", x, rate, subtype="PCM_16")
        os.replace(out + ".tmp.wav", out)
        return len(x) / rate

    lock = st.get("lock_file")
    own = lock if lock and os.path.exists(lock) else None
    if own:
        warm = os.path.join(os.path.dirname(lock), ".warm.wav")
        try:
            synth("はい。", warm, 1, own)
            os.unlink(warm)
        except Exception as e:  # noqa: BLE001
            print(f"warm-up failed: {e}", file=sys.stderr)
    send({"ready": True, "load_s": round(time.time() - t0, 2), "voice_s": None, "device": "speech.cpp"})
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if m.get("cmd") != "speak":
            continue
        t1 = time.time()
        try:
            ref = m.get("ref") or own
            if not ref or not os.path.isfile(ref):
                raise FileNotFoundError("Irodori v5 MF needs a reference voice (choose one, or make the character's voice with Irodori v5 first)")
            if ref.lower().endswith(".pt"):
                raise ValueError("Irodori v5 MF (speech.cpp) takes a WAV as its reference, not a latent (.pt)")
            sec = synth(m["text"], m["out"], int(m.get("seed", st.get("seed", 1))), ref)
            send({"ok": True, "out": m["out"], "seconds": round(sec, 2), "synth_s": round(time.time() - t1, 3)})
        except Exception as e:  # noqa: BLE001
            send({"ok": False, "out": m.get("out"), "error": f"{type(e).__name__}: {str(e)[:300]}"})
    p.stdin.close()
    p.wait(timeout=20)


if __name__ == "__main__":
    main()
