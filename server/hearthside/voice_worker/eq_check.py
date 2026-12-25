"""The one way an `eq` is read: a list of bands {type: peak | highshelf | lowshelf, freq: Hz, gain_db: dB, q: width}.
A character's file (clip_tidy.py applies it) and a voice's file (latent_ref.py hands it to ffmpeg) both say it so. The short
spelling the voices' files had before A6 ({type, f, g, q}) is read as the same band. No numpy here, so the server can read it too."""

TYPES = ("peak", "highshelf", "lowshelf")
SHORT = {"f": "freq", "g": "gain_db"}  # the voices' files, before A6
KEYS = {"type", "freq", "gain_db", "q"}
# how far each may go: a character's own voice (what clip_tidy.py applies) and the voice of a file that the speech jobs of others use (stricter)
CHARACTER = {"max_bands": 8, "max_gain": 24, "q": 0.7}  # q: the width of a band that does not say
VOICE = {"max_bands": 4, "max_gain": 12, "q": 1.0}


def band(b):
    """One band with the names of the one spelling; ValueError when it says a name twice (freq and f) or one that is not a band's."""
    if not isinstance(b, dict):
        raise ValueError("an eq band is {type: peak|highshelf|lowshelf, freq, gain_db, q}")
    out = {}
    for k, v in b.items():
        name = SHORT.get(k, k)
        if name not in KEYS or name in out:
            raise ValueError("an eq band is {type: peak|highshelf|lowshelf, freq, gain_db, q}")
        out[name] = v
    return out


def check_eq(bands, *, max_bands=CHARACTER["max_bands"], max_gain=CHARACTER["max_gain"], q=CHARACTER["q"]):
    """The `eq` (a list of up to max_bands bands) as the numbers it means: [(type, freq, gain_db, q)]. ValueError for anything else: a
    voice's sound is not changed by a typo. A band that leaves q out gets q."""
    if bands in (None, [], ()):
        return []
    if not isinstance(bands, (list, tuple)) or len(bands) > max_bands:
        raise ValueError(f"eq is a list of up to {max_bands} bands")
    out = []
    for raw in bands:
        b = band(raw)
        if b.get("type") not in TYPES:
            raise ValueError("an eq band is {type: peak|highshelf|lowshelf, freq, gain_db, q}")
        f, g, w = b.get("freq"), b.get("gain_db"), b.get("q", q)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (f, g, w)) or not (20 <= f <= 20000 and -max_gain <= g <= max_gain and 0.1 <= w <= 10):
            raise ValueError(f"an eq band takes freq 20-20000, gain_db -{max_gain}..{max_gain}, q 0.1-10")
        out.append((b["type"], float(f), float(g), float(w)))
    return out
