"""A stand-in for `speech vad silero-vad --format json ... FILE.wav` in tests: the speech is the whole file, except
that a file whose loudest sample is under 2000 (a faint knock in the tests) has none."""
import array
import json
import sys
import wave

path = sys.argv[-1]
with wave.open(path) as w:
    n, rate = w.getnframes(), w.getframerate()
    a = array.array("h", w.readframes(n))
regions = [{"start": 0.0, "end": round(n / rate, 3)}] if a and max(abs(x) for x in a) >= 2000 else []
print(json.dumps({"file": path, "regions": regions}))
