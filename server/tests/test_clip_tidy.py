import os
import sys
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@unittest.skipUnless(np is not None, "numpy and scipy: server/requirements-voice.txt (the voice worker runs in its own Python)")
class Tidy(unittest.TestCase):
    def test_clicks_after_the_voice_go_and_the_voice_stays(self):
        from hearthside.voice_worker.clip_tidy import tidy
        sr, t = 48000, np.arange(48000) / 48000
        x = np.zeros(int(sr * 1.8), dtype=np.float32)
        voice = (0.3 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
        x[4800:4800 + sr] = voice
        x[4800 + sr + 12000: 4800 + sr + 12040] = 0.05  # a click 250 ms after the voice
        y = tidy(x, sr)
        self.assertAlmostEqual(len(y) / sr, 1.0 + 0.04 + 0.05 + 0.02, delta=0.02)
        self.assertEqual(float(y[0]), 0.0)
        self.assertAlmostEqual(float(y[-1]), 0.0, places=6)
        mid = y[len(y) // 2 - 4800: len(y) // 2 + 4800]
        self.assertAlmostEqual(float(np.abs(mid).max()), 0.708, places=2)
        self.assertEqual(len(tidy(np.zeros(0, dtype=np.float32), sr)), 0)

    def test_eq_moves_the_bands_it_names_and_the_peak_stays(self):
        from hearthside.voice_worker.clip_tidy import equalize, tidy
        sr, t = 48000, np.arange(96000) / 48000
        eq = [{"type": "peak", "freq": 4000, "gain_db": -4, "q": 1.0}, {"type": "highshelf", "freq": 8000, "gain_db": 4, "q": 1.0}]

        def db(f, bands):
            x = (0.1 * np.sin(2 * np.pi * f * t)).astype(np.float32)
            y = equalize(x, sr, bands)
            return 20 * np.log10(np.sqrt(np.mean(y[sr // 2:] ** 2)) / np.sqrt(np.mean(x[sr // 2:] ** 2)))
        self.assertAlmostEqual(db(200, eq), 0, delta=0.5)  # the low and middle are left
        self.assertAlmostEqual(db(4000, eq), -4, delta=0.7)
        self.assertAlmostEqual(db(14000, eq), 4, delta=0.7)
        self.assertAlmostEqual(db(4000, []), 0, delta=1e-6)
        # a clip with a boost is levelled to the same peak (-3 dBFS) after it, not clipped
        x = (0.3 * np.sin(2 * np.pi * 12000 * t)).astype(np.float32)
        x[:4800] = 0
        self.assertAlmostEqual(float(np.abs(tidy(x, sr, eq)).max()), 0.708, places=2)
        with self.assertRaises(ValueError):
            tidy(x, sr, [{"type": "peak", "freq": 4000}])
