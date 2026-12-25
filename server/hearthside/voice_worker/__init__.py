"""The bundled voice: the worker that keeps Irodori-TTS v5 loaded (companion_tts.py), the one on speech.cpp (companion_tts_mf.py)
and their helpers. The workers are files run by the voice's own python (Irodori's environment, not the server's): a house
gives TTS or TTS_MF as places.voice_worker()'s file. eq_check and latent_ref are read by the server too."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TTS = os.path.join(HERE, "companion_tts.py")
TTS_MF = os.path.join(HERE, "companion_tts_mf.py")
