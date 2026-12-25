"""A stand-in for `speech worker qwen3-asr-1.7b` (protocol 4) in tests: answers each transcription with the number of
samples it got, so the test can tell the audio arrived whole. Some lengths stand for a bad result: 0.5 s a garbled
one, 0.6 s nothing but a full stop, 0.7 s a single letter, 0.8 s fillers, 0.9 s an aizuchi, 1.3 s a short no, 1.4 s a short word the lists do not know, 1.2 s a long garbled one, 1.1 s the
recognizer's prompt (the hint words) back."""
import base64
import json
import sys


def send(d):
    sys.stdout.write(json.dumps(d, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    send({"type": "ready", "protocol": 4, "version": "fake", "defaults": {}, "model": {}})
    got = {}
    for line in sys.stdin:
        m = json.loads(line)
        if m["type"] == "chunk":
            got[m["id"]] = got.get(m["id"], 0) + len(base64.b64decode(m["pcm"])) // 2
        elif m["type"] == "transcribe":
            if m.get("language") != "ja":
                send({"type": "error", "id": m["id"], "error": {"code": "out_of_range", "option": "language", "message": "ja only"}})
                continue
            send({"type": "progress", "id": m["id"], "done": 0.5})
            n = got.pop(m["id"], 0)
            text = {8000: "ああああああああああああ", 9600: "。", 11200: "ん", 12800: "えーと、あの", 14400: "うん、うん。", 20800: "いや、違う。", 22400: "まじで",
                    19200: "@#$%&*+=<>|^@#$%&*+=<>|^"}.get(n, f"こんにちは、{n}サンプル。")
            if n == 17600:
                text = "prompt:" + m.get("prompt", "")
            send({"type": "end", "id": m["id"], "text": text, "stop": "complete", "languages": ["ja"]})


if __name__ == "__main__":
    main()
