"""The ends and the pauses of a spoken clip, the same for both voices (companion_tts.py, companion_tts_mf.py): the quiet off,
the clicks between words down, the peak at -3 dBFS, soft edges.

In the silence after a word the models leave clicks of 1 ms (「プツッ」): Irodori v5 MF about twice as many as v5, most at the
end of a clip. Looked for sample by sample, the end takes such a click for the voice and keeps it, with
40 ms more. So the end is where the level over 20 ms falls, and where there is no voice a
sample standing out of the 12 ms around it comes down to them. Never inside the voice, nor in the 60 ms before it starts
(the burst of a 「か」 or a 「た」 is there)."""
import numpy as np

if __package__:  # hearthside.voice_worker (the tests)
    from .eq_check import check_eq
else:  # a file beside the voice's worker, which the voice's own python runs
    from eq_check import check_eq
from scipy.ndimage import binary_opening, median_filter, minimum_filter1d, uniform_filter1d
from scipy.signal import butter, sosfilt, sosfiltfilt

QUIET_DB, VOICE_DB = -42.0, -30.0  # of the loudest 20 ms: where the clip ends; what counts as voice
HEAD_S, TAIL_S, FADE_S = 0.04, 0.05, 0.015
BURST_S = 0.06
CLEAN = True  # False: only the ends


def _level(x, rate):
    n = int(rate * 0.02)
    e = np.concatenate([[0.0], np.cumsum(np.square(x, dtype=np.float64))])
    k = np.arange(len(x))
    return (e[np.minimum(len(x), k + n // 2)] - e[np.maximum(0, k - n // 2)]) / n


def _lasting(mask, rate):
    """Without the stretches under 25 ms: a click, however loud, raises the 20 ms level for 21 ms at most."""
    s = rate // 1000
    n = len(mask) // s
    m = binary_opening(np.pad(mask[: n * s].reshape(n, s).any(1), 1), np.ones(25))[1:-1]
    out = np.repeat(m, s)
    return np.pad(out, (0, len(mask) - len(out)))


def declick(x, rate, level):
    """The clicks outside the voice, in two bands (a click on a breath shows only above it)."""
    s = rate // 2000  # 0.5 ms
    n = len(x) // s
    if n < 60:
        return x
    v = _lasting(level > level.max() * 10 ** (VOICE_DB / 10), rate)[: n * s].reshape(n, s).any(1)
    near = np.convolve(v, np.ones(int(BURST_S * 2000) + 1), "full")[int(BURST_S * 2000):][:n] > 0  # voice now or within BURST_S
    hi = sosfiltfilt(butter(4, 1500, "high", fs=rate, output="sos"), x)
    out = np.zeros(len(x))
    for band in (hi, x - hi):
        p = np.abs(band[: n * s]).reshape(n, s).max(1) + 1e-7
        ref = median_filter(p, size=49, mode="nearest")
        g = np.where(near, 1.0, np.minimum(1.0, 2.0 * ref / p))
        g = uniform_filter1d(minimum_filter1d(g, 5), 3)
        out += band * np.interp(np.arange(len(x)), (np.arange(n) + 0.5) * s, g)
    return out.astype(np.float32)


def equalize(x, rate, bands):
    """x through the bands (RBJ biquads, in order). A band at or above the Nyquist frequency is left out."""
    bands = check_eq(bands) if not (bands and isinstance(bands[0], tuple)) else bands
    sos = []
    for kind, f, g, q in bands:
        if f >= rate / 2 * 0.98 or g == 0:
            continue
        a_, w = 10 ** (g / 40), 2 * np.pi * f / rate
        c, s_ = np.cos(w), np.sin(w)
        al = s_ / (2 * q)
        if kind == "peak":
            b, a = [1 + al * a_, -2 * c, 1 - al * a_], [1 + al / a_, -2 * c, 1 - al / a_]
        else:
            r = 2 * np.sqrt(a_) * al
            if kind == "highshelf":
                b = [a_ * ((a_ + 1) + (a_ - 1) * c + r), -2 * a_ * ((a_ - 1) + (a_ + 1) * c), a_ * ((a_ + 1) + (a_ - 1) * c - r)]
                a = [(a_ + 1) - (a_ - 1) * c + r, 2 * ((a_ - 1) - (a_ + 1) * c), (a_ + 1) - (a_ - 1) * c - r]
            else:
                b = [a_ * ((a_ + 1) - (a_ - 1) * c + r), 2 * a_ * ((a_ - 1) - (a_ + 1) * c), a_ * ((a_ + 1) - (a_ - 1) * c - r)]
                a = [(a_ + 1) + (a_ - 1) * c + r, -2 * ((a_ - 1) + (a_ + 1) * c), (a_ + 1) + (a_ - 1) * c - r]
        sos.append([b[0] / a[0], b[1] / a[0], b[2] / a[0], 1.0, a[1] / a[0], a[2] / a[0]])
    return sosfilt(np.array(sos), x).astype(np.float32) if sos else x


def tidy(x, rate, eq=None):
    """eq: the character's bands (check_eq), applied last but for the peak: a clip is levelled after them, so a boost never clips."""
    x = np.asarray(x, dtype=np.float32)
    if not len(x) or float(np.abs(x).max()) <= 0:
        return x
    level = _level(x, rate)
    if CLEAN:
        x = declick(x, rate, level)
        level = _level(x, rate)
    on = np.nonzero(_lasting(level > level.max() * 10 ** (QUIET_DB / 10), rate))[0]
    if not len(on):
        on = np.array([0, len(x) - 1])
    start, end = max(0, on[0] - int(rate * HEAD_S)), min(len(x), on[-1] + int(rate * TAIL_S))
    x = x[start:end].copy()
    f = min(len(x) // 4, int(rate * FADE_S))
    g = min(len(x) // 2, max(f, len(x) - (on[-1] - start)))  # from where the voice ends, to nothing
    if f:
        x[:f] *= np.linspace(0, 1, f, dtype=np.float32)
        x[-g:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, g, dtype=np.float32))) ** 2
    if eq:
        x = equalize(x, rate, eq)
    return x * (0.708 / float(np.abs(x).max()))
