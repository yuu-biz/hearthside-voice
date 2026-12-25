"""Parts for testing hearthside, and a house of it, without a GPU or a model: the port contracts every implementation of a
port passes (contracts.py), a JMA of fakes for the quick answers (quick.py), and stand-ins for the workers (run as files:
SILENT the voice, EARS the recognizer, VAD the voice activity). talk_eval.py speaks with SILENT, so that what is measured is
the head's. Nothing here reads the house it runs in."""
import os

from .fake_companion_tts import WAV  # noqa: F401 - the silent clip SILENT writes

HERE = os.path.dirname(os.path.abspath(__file__))
SILENT = os.path.join(HERE, "fake_companion_tts.py")
EARS = os.path.join(HERE, "fake_stt_worker.py")
VAD = os.path.join(HERE, "fake_vad.py")
