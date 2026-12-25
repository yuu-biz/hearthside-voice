"""A stand-in for hearthside/voice_worker/companion_tts.py in tests: the same line protocol, a tiny silent WAV for every sentence
(FAKE_TTS_WAV in the environment: that file instead, e.g. real speech to try the hands-free listening against)."""
import json
import os
import struct
import sys

# a silent clip: 50 ms of 8 kHz, 16-bit mono
WAV = b"RIFF" + struct.pack("<I", 36 + 800) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16) + b"data" + struct.pack("<I", 800) + b"\0" * 800


def send(d):
    sys.stdout.write(json.dumps(d, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        st = json.load(f)
    send({"holding": True})
    line = sys.stdin.readline()
    if not line:
        return
    send({"ready": True, "load_s": 0.1, "voice_s": None, "device": "fake", "caption": st["voice_caption"]})
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("cmd") == "character":  # not sent to a stand-in (Voice.use); here to be safe
            send({"ok": True, "voice_s": None})
            continue
        with open(os.path.join(os.path.dirname(sys.argv[1]), "msgs.log"), "a") as f:  # what was asked of the worker (not the text)
            f.write(json.dumps({k: v for k, v in m.items() if k not in ("text", "out")}) + "\n")
        if "失敗" in m["text"]:
            send({"ok": False, "error": "fake failure"})
            continue
        with open(m["out"], "wb") as f:
            f.write(open(os.environ["FAKE_TTS_WAV"], "rb").read() if os.environ.get("FAKE_TTS_WAV") else WAV)
        with open(os.path.join(os.path.dirname(sys.argv[1]), "refs.log"), "a") as f:  # which voice each sentence used
            f.write((m.get("ref") or "") + "\n")
        send({"ok": True, "out": m["out"], "seconds": 0.05, "synth_s": 0.01})


if __name__ == "__main__":
    main()
