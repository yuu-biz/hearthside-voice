"""Shared voiced_ms parity tests against server/tests/voiced_cases.json."""
import array
import json
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hearthside.voiced import voiced_ms  # noqa: E402

CASES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voiced_cases.json")


def synthesize_int16(case, rate=16000):
    n = case["length"]
    kind = case["kind"]
    samples = []
    if kind == "silence":
        samples = [0] * n
    elif kind == "sine":
        hz, amp = case["hz"], case["amp"]
        samples = [int(round(32767 * amp * math.sin(2 * math.pi * hz * i / rate))) for i in range(n)]
    elif kind == "vowel":
        hz, amp = case["hz"], case["amp"]
        for i in range(n):
            t = i / rate
            v = amp * sum(math.sin(2 * math.pi * hz * k * t) / k for k in (1, 2, 3, 4, 5))
            samples.append(max(-32768, min(32767, int(round(32767 * v)))))
    elif kind == "burst_vowel":
        hz, amp, start, end = case["hz"], case["amp"], case["start"], case["end"]
        for i in range(n):
            if start <= i < end:
                t = i / rate
                v = amp * sum(math.sin(2 * math.pi * hz * k * t) / k for k in (1, 2, 3, 4, 5))
                samples.append(max(-32768, min(32767, int(round(32767 * v)))))
            else:
                samples.append(0)
    elif kind == "keys":
        seed, amp = case["seed"], case["amp"]
        for i in range(n):
            seed = (seed * 16807) % 2147483647
            noise = seed / 1073741824 - 1
            v = amp * noise * math.exp(-(i % 2400) / 160)
            samples.append(max(-32768, min(32767, int(round(32767 * v)))))
    elif kind == "noise":
        seed, amp = case["seed"], case["amp"]
        for _ in range(n):
            seed = (seed * 16807) % 2147483647
            noise = seed / 1073741824 - 1
            samples.append(max(-32768, min(32767, int(round(32767 * amp * noise)))))
    else:
        raise ValueError(f"unknown kind: {kind}")
    return array.array("h", samples).tobytes()


class VoicedParity(unittest.TestCase):
    def test_shared_voiced_cases(self):
        with open(CASES_PATH, encoding="utf-8") as f:
            spec = json.load(f)
        rate = spec["sample_rate"]
        for case in spec["cases"]:
            with self.subTest(case=case["name"]):
                pcm = synthesize_int16(case, rate)
                self.assertEqual(voiced_ms(pcm), case["expected_ms"], case["name"])


if __name__ == "__main__":
    unittest.main()
