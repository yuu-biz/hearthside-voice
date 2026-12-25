"""One way to write an `eq`: the character's file and the voice's file say a band the same, whichever of the
two names they use for its frequency and gain; the limits are each one's own, in one table (eq_check.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hearthside.voice_worker import eq_check, latent_ref  # noqa: E402

LONG = [{"type": "peak", "freq": 4000, "gain_db": -4, "q": 1.0}, {"type": "highshelf", "freq": 8000, "gain_db": 4, "q": 1.0}]
SHORT = [{"type": "peak", "f": 4000, "g": -4}, {"type": "highshelf", "f": 8000, "g": 4}]  # as the voices' files wrote it (a band without q: 1.0 there)


class Eq(unittest.TestCase):
    def test_a_band_means_the_same_in_either_spelling(self):
        want = [("peak", 4000.0, -4.0, 1.0), ("highshelf", 8000.0, 4.0, 1.0)]
        self.assertEqual(eq_check.check_eq(LONG), want)
        self.assertEqual(eq_check.check_eq(SHORT, **eq_check.VOICE), want)
        self.assertEqual(eq_check.check_eq([{"type": "peak", "f": 4000, "gain_db": -4, "q": 1.0}]), want[:1])  # even half and half
        # the filter ffmpeg gets: the same for the character's list and the voice's
        self.assertEqual(latent_ref.eq_filter(latent_ref.check_eq(LONG)), latent_ref.eq_filter(latent_ref.check_eq(SHORT)))
        self.assertEqual(latent_ref.eq_filter(latent_ref.check_eq(SHORT)), ["equalizer=f=4000:t=q:w=1:g=-4", "highshelf=f=8000:t=q:w=1:g=4"])

    def test_the_width_a_band_leaves_out_is_the_one_of_where_it_is_written(self):
        self.assertEqual(eq_check.check_eq([{"type": "peak", "freq": 1000, "gain_db": 1}]), [("peak", 1000.0, 1.0, 0.7)])  # the character's
        self.assertEqual(latent_ref.check_eq([{"type": "peak", "freq": 1000, "gain_db": 1}]), [{"type": "peak", "f": 1000.0, "g": 1.0, "q": 1.0}])  # the voice's (what its clips are kept under)

    def test_what_is_not_a_band_is_refused_in_both(self):
        for bad in ("x", {"type": "peak"}, [{"type": "lowpass", "freq": 1000, "gain_db": 1}], [{"type": "peak", "freq": 1000, "gain_db": 1, "af": "x"}],
                    [{"type": "peak", "freq": 1000, "f": 1000, "gain_db": 1}],  # the same name twice
                    [{"type": "peak", "freq": "1000;", "gain_db": 1}], [{"type": "peak", "freq": 10, "gain_db": 1}], [{"type": "peak", "freq": 1000, "gain_db": 1, "q": 11}],
                    [{"type": "peak", "freq": float("nan"), "gain_db": 1}], [{"type": "peak", "freq": True, "gain_db": 1}], [1]):
            for check in (eq_check.check_eq, latent_ref.check_eq):
                with self.subTest(bad=bad, check=check.__module__):
                    with self.assertRaises(ValueError):
                        check(bad)

    def test_the_limits_are_each_ones_own(self):
        wide = {"type": "peak", "freq": 1000, "gain_db": 20}
        self.assertEqual(len(eq_check.check_eq([wide])), 1)  # a character's own voice: up to 24 dB, 8 bands
        with self.assertRaises(ValueError):
            latent_ref.check_eq([wide])  # a voice others' speech jobs use: 12 dB, 4 bands
        self.assertEqual(len(eq_check.check_eq(LONG * 4)), 8)
        with self.assertRaises(ValueError):
            latent_ref.check_eq(LONG * 3)
        self.assertEqual([latent_ref.check_eq(None), eq_check.check_eq(None), latent_ref.check_eq([]), eq_check.check_eq([])], [[], [], [], []])


if __name__ == "__main__":
    unittest.main()
