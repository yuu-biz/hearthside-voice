"""The companion's constants, errors and the reading of its settings (the defaults themselves: defaults.py)."""
import re

from .defaults import DEFAULTS, read  # noqa: F401 (DEFAULTS: kept here for what imports it from here)

FACTOR_EVERY = 10  # 会話中の印を更新する間隔（秒）
WAITER_IDLE_MIN = 5  # not talked to for this long while a GPU job stands in line: free gpu0
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
# <turn>-<i>.wav (chat), x<n>-<i>.wav (speak), r<n>-<i>.wav (relay), x<n>.m4a|mp3|ogg|wav (speak, the whole reply in one file)
AUDIO_RE = re.compile(r"^(?:(?:[0-9]{1,6}|[xr][0-9]{1,6})-[0-9]{1,3}\.wav|x[0-9]{1,6}\.(?:m4a|mp3|ogg|wav)|react-[0-9a-f]{12}\.wav)$")
FILE_FORMATS = {"m4a": ["-c:a", "aac", "-b:a", "96k"], "mp3": ["-c:a", "libmp3lame", "-b:a", "96k"], "ogg": ["-c:a", "libopus", "-b:a", "48k"], "wav": []}


class CompanionError(Exception):
    def __init__(self, code, message, status=409, **extra):
        super().__init__(message)
        self.code, self.status, self.extra = code, status, extra


class Stopped(Exception):
    pass


def settings(house):
    """The companion's settings: the table of defaults.py with what the house's settings of [companion] say laid over it."""
    return read(house.places, "companion")
