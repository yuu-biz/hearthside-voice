"""Is there a voice in it? The same rule as the PC app's (clients/desktop/src/core/voiced.mjs): the vowels of any word repeat
themselves 70 to 400 times a second; a key stroke, a click, a knock do not."""
import array
from operator import mul

R, RANGE_DB, FLOOR_DB, PRE = 0.6, 25, -60, 0.95  # how alike two pitch periods are; below the loudest; dBFS; the thump of the desk is low and slow: without it
W, HOP, LO, HI = 160, 80, 10, 57  # at 4 kHz: 40 ms windows every 20 ms, periods of 2.5 to 14 ms


def frames(pcm):
    """16 kHz 16-bit PCM -> [(likeness, power, power before PRE)] every 20 ms."""
    a = array.array("h")
    a.frombytes(pcm[:len(pcm) // 8 * 8])
    y = [(p + q + r + s) / 131072 for p, q, r, s in zip(a[::4], a[1::4], a[2::4], a[3::4])]
    z = [v - PRE * was for v, was in zip(y, [0.0, *y])]
    for s in range(0, len(y) - W - HI + 1, HOP):
        x = z[s:s + W + HI]
        m = sum(x) / len(x)
        x = [v - m for v in x]
        head = x[:W]
        e0, el, best = sum(map(mul, head, head)), sum(v * v for v in x[LO:LO + W]), 0.0
        for lag in range(LO, HI + 1):
            c = sum(map(mul, head, x[lag:lag + W]))
            if c > 0:
                best = max(best, c / (e0 * max(el, 0) + 1e-12) ** 0.5)
            if lag < HI:
                el += x[lag + W] ** 2 - x[lag] ** 2
        yield best, e0 / W, sum(v * v for v in y[s:s + W]) / W


def voiced_ms(pcm):
    """The voiced milliseconds in it."""
    f = list(frames(pcm))
    if not f:
        return 0
    floor, least = 10 ** (FLOOR_DB / 10), max(p for _, p, _ in f) * 10 ** (-RANGE_DB / 10)
    return 20 * sum(1 for r, p, loud in f if r >= R and p >= least and loud >= floor)
