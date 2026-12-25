"""The voice worker's chunked codec decode (companion_tts.chunk_decode): the seams, with a small fake codec in plain
Python. No torch, no model, no GPU: the two modules chunk_decode imports are stand-ins.

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v
"""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hearthside.voice_worker.companion_tts import chunk_decode  # noqa: E402

FPS, HOP = 25, 4  # latent frames a second (the stand-in's), samples a frame
STEP, PAD = 2 * FPS, FPS  # a chunk and its context on each side, in frames


class Row:
    """As much of a tensor as chunk_decode touches: the last axis (time) of a batch of one."""

    def __init__(self, data):
        self.data = data

    @property
    def shape(self):
        return (1, len(self.data))

    def __getitem__(self, key):
        return Row(self.data[key[-1]])

    def cpu(self):
        return self


class Codec:
    """Each frame becomes HOP samples that depend on the frames up to PAD away, as a convolutional decoder's do: a chunk
    decoded with too little context, or cut off at the wrong place, gives other numbers than the whole."""

    def __init__(self):
        self.seen = []

    def decode_latent(self, latent):
        x = latent.data
        self.seen.append(len(x))
        return Row([sum(x[max(0, i - PAD):i + PAD + 1]) * HOP + k for i in range(len(x)) for k in range(HOP)])


class ChunkedDecode(unittest.TestCase):
    def setUp(self):
        torch = types.ModuleType("torch")
        torch.cat = lambda rows, dim: Row([v for r in rows for v in r.data])
        runtime = types.ModuleType("irodori_tts.inference_runtime")
        runtime.FRAMES_PER_SECOND = FPS
        p = mock.patch.dict(sys.modules, {"torch": torch, "irodori_tts": types.ModuleType("irodori_tts"),
                                          "irodori_tts.inference_runtime": runtime})
        p.start()
        self.addCleanup(p.stop)

    def check(self, frames):
        latent = Row([(i * 7919) % 1009 for i in range(frames)])
        whole = Codec().decode_latent(latent).data
        codec = Codec()
        chunk_decode(codec)
        out = codec.decode_latent(latent).data
        self.assertEqual(len(out), frames * HOP, f"{frames} frames: length")
        self.assertEqual(out, whole, f"{frames} frames: samples")
        self.assertEqual(len(codec.seen), -(-frames // STEP), f"{frames} frames: chunks")
        self.assertLessEqual(max(codec.seen), STEP + 2 * PAD, f"{frames} frames: the longest decode")

    def test_a_last_chunk_that_is_not_full(self):
        for frames in (STEP + 1, 2 * STEP - 1, 2 * STEP + 7, 7 * STEP + PAD + 3):
            self.check(frames)

    def test_whole_chunks(self):
        for frames in (STEP, 3 * STEP):
            self.check(frames)

    def test_very_short_sentences(self):
        for frames in (1, 2, PAD - 1, PAD + 1, STEP - 1):
            self.check(frames)


if __name__ == "__main__":
    unittest.main()
