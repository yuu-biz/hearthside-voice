"""A voice kept as Irodori's own latent (.pt) instead of a WAV: what may be in the file, and how it may be read
(companion_tts.py). No torch at import: the tests and the server do without it."""
import math
import os

if __package__:  # hearthside.voice_worker: the server and the house read it
    from . import eq_check
else:  # a file beside companion_tts.py, which the voice's own python runs
    import eq_check

FRAMES_PER_SECOND = 25
WIDTH = 32  # numbers in a frame
MAX_SECONDS = 120  # what Irodori v5 takes
MAX_BYTES = 2 << 20  # 120 s of float32 is 0.4 MB
MODES = ("independent", "alternating")


def is_latent(path):
    return str(path or "").lower().endswith(".pt")


def check_reading(d):
    """How a latent voice is read, {"cfg_guidance_mode", "rescale_k", "rescale_sigma"} (all optional, the two rescale_*
    together), as Irodori takes it. ValueError for anything else: a voice is not read differently in silence."""
    if d is None:
        return {}
    if not isinstance(d, dict) or set(d) - {"cfg_guidance_mode", "rescale_k", "rescale_sigma"}:
        raise ValueError("reading takes cfg_guidance_mode, rescale_k and rescale_sigma only")
    out = {}
    if "cfg_guidance_mode" in d:
        if d["cfg_guidance_mode"] not in MODES:
            raise ValueError(f"cfg_guidance_mode must be one of {', '.join(MODES)}")
        out["cfg_guidance_mode"] = d["cfg_guidance_mode"]
    if ("rescale_k" in d) != ("rescale_sigma" in d):
        raise ValueError("rescale_k and rescale_sigma go together")
    for k in ("rescale_k", "rescale_sigma"):
        if k in d:
            v = d[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= 100:
                raise ValueError(f"{k} must be a number above 0")
            out[k] = float(v)
    return out


EQ_TYPES = {"peak": "equalizer", "highshelf": "highshelf", "lowshelf": "lowshelf"}


def check_eq(d):
    """The EQ a voice is finished with, as a list of plain numbers [{"type", "f", "g", "q"}] (up to 4 bands). Said as a character's is
    (eq_check.py: freq, gain_db; the short f and g of the voices' files are read as the same). ValueError for anything else: nothing
    from the file reaches ffmpeg as text. (The names f and g stay in what is kept: they are in the key of a clip made with the voice.)"""
    return [{"type": t, "f": f, "g": g, "q": q} for t, f, g, q in eq_check.check_eq(d, **eq_check.VOICE)]


def eq_filter(eq):
    """ffmpeg's audio filters for check_eq's bands (a list of strings; no text of the file in them)."""
    return [f"{EQ_TYPES[b['type']]}=f={b['f']:g}:t=q:w={b['q']:g}:g={b['g']:g}" for b in eq]


def check_speech(d):
    """What a voice the speech jobs may use brings ({"style": default Style caption, "speed": 0.8-1.3, "eq": bands}); ValueError for the rest."""
    if d is None or d is False:
        return None
    if d is True:
        d = {}
    if not isinstance(d, dict) or set(d) - {"style", "speed", "eq"}:
        raise ValueError("speech takes style, speed and eq only")
    style = d.get("style", "")
    if not isinstance(style, str) or len(style) > 100:
        raise ValueError("style is a short text")
    speed = d.get("speed", 1.0)
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.8 <= speed <= 1.3:
        raise ValueError("speed must be a number from 0.8 to 1.3")
    return {"style": style, "speed": float(speed), "eq": check_eq(d.get("eq"))}


def load(path, seconds=0):
    """The latent in the file, (frames, 32) float32 on the CPU, its first `seconds` (0 = all). Read with weights_only
    (no code in it runs), and it must be one plain tensor of that shape: no dict, no list, no model. ValueError if not."""
    import torch
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("not a voice's latent: the file is too large")
    try:
        x = torch.load(path, map_location="cpu", weights_only=True)
    except Exception as e:  # noqa: BLE001 - a pickle of something else, a broken file
        raise ValueError(f"not a voice's latent: {type(e).__name__}") from None
    if type(x) is not torch.Tensor or x.layout != torch.strided or not x.is_floating_point():
        raise ValueError("not a voice's latent: the file must hold one tensor of floating-point numbers and nothing else")
    if x.ndim != 2 or x.shape[1] != WIDTH or not 1 <= x.shape[0] <= MAX_SECONDS * FRAMES_PER_SECOND:
        raise ValueError(f"not a voice's latent: its shape is {tuple(x.shape)}, not (frames, {WIDTH})")
    if seconds > 0:
        x = x[:max(1, int(seconds * FRAMES_PER_SECOND))]
    x = x.detach().to(torch.float32).clone()
    if not bool(torch.isfinite(x).all()):
        raise ValueError("not a voice's latent: it holds numbers that are not finite")
    return x
