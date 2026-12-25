"""The quick answers (quick.py, weather.py) on a JMA of fakes: a small list of places and a forecast in the form of JMA's JSON, at
a fixed time; no network. For the tests of hearthside (server/tests/test_quick.py) and of a house's own quick answers."""
import datetime as dt
import os
import tempfile

from hearthside import quick, weather

NOW = dt.datetime(2026, 12, 15, 21, 35)  # a Tuesday


def area(**v):
    return {"name": "", "children": [""], "parent": "", **v}


AREA = {"offices": {"130000": area(name="東京都", children=["130010"]), "140000": area(name="福岡県", children=["140010", "140020"]), "340000": area(name="広島県", children=["340010"]),
                    "020000": area(name="富山県", children=["020030"])},
        "class10s": {"130010": area(name="東京地方", parent="130000"), "140010": area(name="東部", parent="140000"), "140020": area(name="西部", parent="140000"), "340010": area(name="南部", parent="340000"),
                     "020030": area(name="新川", parent="020000")},
        "class15s": {"t": area(parent="130010"), "y": area(parent="140010"), "h": area(parent="140020"), "f": area(parent="340010"), "a": area(parent="020030")},
        "class20s": {"1": area(name="府中市", parent="t"), "2": area(name="府中市", parent="f"), "3": area(name="福岡市北部", kana="ふくおかしほくぶ", parent="y"), "4": area(name="軽井沢町", parent="h"), "5": area(name="福岡町", parent="a"),
                     "6": area(name="広島市", parent="f"), "7": area(name="いの町", parent="f"), "1410011": area(name="福岡市北部", kana="ふくおかしほくぶ", parent="y"), "2710000": area(name="大阪市", kana="おおさかし", parent="f")}}


def forecast():
    d = lambda n, h=0: (dt.datetime(2026, 12, 15, h) + dt.timedelta(n)).strftime("%Y-%m-%dT%H:%M:%S+09:00")  # noqa: E731
    two = lambda **k: [{"area": {"code": c, "name": c}, **k} for c in ("140010", "140020")]  # noqa: E731
    return [{"timeSeries": [{"timeDefines": [d(0, 17), d(1), d(2)], "areas": two(weatherCodes=["200", "202", "203"])},
                            {"timeDefines": [d(0, 18), d(1), d(1, 6), d(1, 12)], "areas": two(pops=["20", "20", "60", "10"])},
                            {"timeDefines": [d(1), d(1, 9)], "areas": [{"area": {"code": "46106", "name": "福岡"}, "temps": ["6", "10"]}, {"area": {"code": "46166", "name": "佐久"}, "temps": ["4", "11"]}]}]},
            {"timeSeries": [{"timeDefines": [d(i) for i in range(1, 8)], "areas": [{"area": {"code": "140000", "name": "福岡県"}, "weatherCodes": ["200", "203", "101", "101", "201", "111", "224"], "pops": ["", "80", "20", "40", "60", "40", "40"]}]},
                            {"timeDefines": [d(i) for i in range(1, 8)], "areas": [{"area": {"code": "46106", "name": "福岡"}, "tempsMin": ["", "6", "9", "8", "6", "5", "5"], "tempsMax": ["", "11", "16", "13", "9", "10", "12"]}]}]}]


class QuickHouse:
    """A mixin for unittest.TestCase: self.q, a Quick on a fake JMA (self.got: what was asked of it; self.down: it does not answer) at NOW."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.got, self.down = [], False

        def get(path):
            self.got.append(path)
            if self.down:
                raise OSError("down")
            return (AREA if path.endswith("/area.json") else {"140020": ["140000"], "140010": ["140000"]} if "week_area05" in path
                    else {"140000": [{"class10": "140010", "amedas": ["46106"]}, {"class10": "140020", "amedas": ["46166"]}]} if "forecast_area" in path else forecast())
        self.t = NOW.timestamp()
        self.w = weather.Weather(os.path.join(self.tmp.name, "weather"), get)
        self.q = self.new()

    def new(self):
        return quick.Quick(self.tmp.name, self.w, lambda: self.t)
