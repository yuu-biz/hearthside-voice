"""Weather for the companion (docs/architecture.md 「その場の答え」): the forecasts on the Japan Meteorological Agency's site
(https://www.jma.go.jp/bosai/forecast/, 公共データ利用規約 1.0; reworded here). No key. A place is looked up in JMA's
own list kept on disk, so what leaves the server is only the number of a prefecture-sized office (e.g. 140000).
The JSON is what the site itself reads, not a promised interface: whatever does not fit ends in Unavailable."""
import datetime as dt
import json
import os
import re
import threading
import time
import urllib.request

BASE = "https://www.jma.go.jp/bosai/"
SOURCE = "気象庁ホームページの天気予報（https://www.jma.go.jp/bosai/forecast/）を加工して作成"
FRESH_S = 1200  # JMA writes new ones at 5, 11 and 17 o'clock
WORDS = {"いの", "あま", "おおい", "みどり", "さくら", "四日", "中間", "中央", "本部"}  # 「寒いのかな」 is not いの町: such a name counts only with its 町 or 市
STATIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stations.tsv")  # scripts/station-table.py
WARDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wards.tsv")  # scripts/ward-table.py: 天王寺区 -> 大阪市
PREF_KANA = {"北海道": "ほっかいどう", "東京": "とうきょう", "神奈川": "かながわ", "石川": "いしかわ", "愛知": "あいち", "三重": "みえ", "兵庫": "ひょうご", "島根": "しまね", "香川": "かがわ", "愛媛": "えひめ", "群馬": "ぐんま", "滋賀": "しが", "茨城": "いばらき",
             "宮城": "みやぎ", "埼玉": "さいたま", "高知": "こうち", "沖縄": "おきなわ", "岩手": "いわて"}
NOT_READ = set("そう はい うん なに どこ いま ここ そこ あす いや いい あさ ひる よる ゆき あき なか あと きみ いえ うち もう まあ さくら みどり".split())  # words, said alone
STALE_S = 6 * 3600  # an older one still does for the conversation, while a new one is fetched (days, soon)
CONST_S = 30 * 86400
TIMEOUT = 2.5
FILE_OF = {"014030": "014100", "460040": "460100"}  # these offices' forecasts are in the neighbour's file
TELOPS = {x[:3]: x[3:] for x in (
    "100晴 101晴時々曇 102晴一時雨 103晴時々雨 104晴一時雪 105晴時々雪 106晴一時雨か雪 107晴時々雨か雪 108晴一時雨か雷雨 110晴後時々曇 "
    "111晴後曇 112晴後一時雨 113晴後時々雨 114晴後雨 115晴後一時雪 116晴後時々雪 117晴後雪 118晴後雨か雪 119晴後雨か雷雨 120晴朝夕一時雨 "
    "121晴朝の内一時雨 122晴夕方一時雨 123晴山沿い雷雨 124晴山沿い雪 125晴午後は雷雨 126晴昼頃から雨 127晴夕方から雨 128晴夜は雨 130朝の内霧後晴 "
    "131晴明け方霧 132晴朝夕曇 140晴時々雨で雷を伴う 160晴一時雪か雨 170晴時々雪か雨 181晴後雪か雨 200曇 201曇時々晴 202曇一時雨 203曇時々雨 "
    "204曇一時雪 205曇時々雪 206曇一時雨か雪 207曇時々雨か雪 208曇一時雨か雷雨 209霧 210曇後時々晴 211曇後晴 212曇後一時雨 213曇後時々雨 "
    "214曇後雨 215曇後一時雪 216曇後時々雪 217曇後雪 218曇後雨か雪 219曇後雨か雷雨 220曇朝夕一時雨 221曇朝の内一時雨 222曇夕方一時雨 "
    "223曇日中時々晴 224曇昼頃から雨 225曇夕方から雨 226曇夜は雨 228曇昼頃から雪 229曇夕方から雪 230曇夜は雪 231曇海上海岸は霧か霧雨 "
    "240曇時々雨で雷を伴う 250曇時々雪で雷を伴う 260曇一時雪か雨 270曇時々雪か雨 281曇後雪か雨 300雨 301雨時々晴 302雨時々止む 303雨時々雪 "
    "304雨か雪 306大雨 308雨で暴風を伴う 309雨一時雪 311雨後晴 313雨後曇 314雨後時々雪 315雨後雪 316雨か雪後晴 317雨か雪後曇 320朝の内雨後晴 "
    "321朝の内雨後曇 322雨朝晩一時雪 323雨昼頃から晴 324雨夕方から晴 325雨夜は晴 326雨夕方から雪 327雨夜は雪 328雨一時強く降る 329雨一時みぞれ "
    "340雪か雨 350雨で雷を伴う 361雪か雨後晴 371雪か雨後曇 400雪 401雪時々晴 402雪時々止む 403雪時々雨 405大雪 406風雪強い 407暴風雪 "
    "409雪一時雨 411雪後晴 413雪後曇 414雪後雨 420朝の内雪後晴 421朝の内雪後曇 422雪昼頃から雨 423雪夕方から雨 425雪一時強く降る 426雪後みぞれ "
    "427雪一時みぞれ 450雪で雷を伴う "
).split()}


class Unavailable(Exception):
    pass


def spoken(code):
    t = TELOPS.get(str(code))
    if not t:
        raise Unavailable(f"code {code}")
    t = t.replace("午後は", "昼からは").replace("後", "のち")
    t = re.sub(r"晴(?!れ)", "晴れ", t).replace("曇", "くもり").replace("朝の内", "朝のうち")
    return re.sub(r"(?<=[れり雨雪])(?=夕方|夜|昼|朝|明け方|日中|山沿い|海上)", "、", t)


def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0 (personal use)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.load(r)


def _table(path):
    """(name, reading, [JMA class20 codes]) of a table scripts/ make; none when it is not there."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                n, _, rest = line.rstrip("\n").partition("\t")
                y, _, codes = rest.partition("\t")
                yield n, y, [c for c in codes.split(",") if c]
    except FileNotFoundError:
        return


class Places:
    """JMA's list of cities, towns and villages -> the area a forecast is made for."""

    def __init__(self, area):
        self.kana = {}  # as it is read -> the same; only for a word that stands alone
        self.names, self.prefs = {}, {}  # a name as it is said -> [(rank, label, office, class10)]
        for code, a in area["offices"].items():
            label, first = a["name"], a["children"][0]
            for n in {label, re.sub(r"(?<=.{2})(?:都|府|県|地方)$", "", label)}:
                self.prefs[n] = code
                self._add(n, 0.5, label, code, first)
        for a in area["class20s"].values():
            c15 = area["class15s"][a["parent"]]
            c10 = c15["parent"]
            office = area["class10s"][c10]["parent"]
            full = re.sub(r"(?<=市).{1,4}$", "", a["name"])  # 大阪市北部
            rank = {"町": 1, "村": 2}.get(full[-1], 0)
            for n in {full, re.sub(r"(?<=.{2})[市区町村]$", "", full)}:
                if n not in WORDS:
                    self._add(n, rank, full, office, c10)
            y = re.sub(r"(?:し|く|ちょう|まち|むら|そん)$", "", re.sub(r"(?<=し)(?:とうぶ|せいぶ|なんぶ|ほくぶ|ちゅう.+|.{1,9}く)$", "", a.get("kana", "")) if full != a["name"] else a.get("kana", ""))
            self._read_as(y, rank, full, office, c10)
        for n, y in PREF_KANA.items():
            for r in self.names.get(n, [])[:1]:
                self._read_as(y, *r)
        for n, y, codes in _table(WARDS):  # a designated city's ward: after a town of that name (Tokyo's 北区 before 札幌's)
            for code in codes:
                if a := area["class20s"].get(code):
                    c10 = area["class15s"][a["parent"]]["parent"]
                    city = re.sub(r"(?<=市).{1,4}$", "", a["name"])  # 大阪市北部
                    x = (1.5, f"{city}{n}", area["class10s"][c10]["parent"], c10)
                    self._add(n, *x)
                    self._read_as(y, *x)
        self.stations = {}  # 天王寺 -> [(rank, label, office, class10)], of the city it is in
        for n, y, codes in _table(STATIONS):
            for code in codes:
                if a := area["class20s"].get(code):
                    c10 = area["class15s"][a["parent"]]["parent"]
                    x = (3, f"{n}のあたり", area["class10s"][c10]["parent"], c10)
                    self.stations.setdefault(n, []).append(x)
                    self._read_as(y, *x)
        self.longest = max(map(len, self.names))
        self.office_name = {k: v["name"] for k, v in area["offices"].items()}

    def _add(self, name, rank, label, office, c10):
        if len(name) >= 2:
            self.names.setdefault(name, []).append((rank, label, office, c10))

    def _read_as(self, y, *x):
        if len(y) >= 2 and y not in NOT_READ:
            self.kana.setdefault(y, []).append(x)

    def exact(self, word, kana=2):
        """[(label, office, class10)] for a word that is the name of a place, all of it: a city's, then as it is read
        (おおさか; from `kana` letters up), then a station's. [] when it is none."""
        for table in (self.names, self.kana if len(word) >= kana else {}, self.stations):
            if cs := table.get(word):
                best, by_office = min(c[0] for c in cs), {}
                for c in cs:
                    if c[0] == best:
                        by_office.setdefault(c[2], c[1:])
                return list(by_office.values())
        return []

    def find(self, text):
        """[(label, office, class10)]: the place named in the text; several when the name is shared, [] when none."""
        found, i = [], 0
        while i < len(text):
            n = next((text[i:i + k] for k in range(min(self.longest, len(text) - i), 1, -1) if text[i:i + k] in self.names), None)
            if n:
                found.append(n)
            i += len(n) if n else 1
        offices = {self.prefs[n] for n in found if n in self.prefs}
        for n in sorted((n for n in found), key=lambda n: n in self.prefs and all(r == 0.5 for r, *_ in self.names[n])):
            cs = self.names[n]
            if len(found) > 1 and any(c[2] in offices for c in cs if c[0] != 0.5):  # 東京の府中
                cs = [c for c in cs if c[2] in offices and c[0] != 0.5]
            best = min(c[0] for c in cs)
            by_office = {}
            for c in cs:
                if c[0] == best:
                    by_office.setdefault(c[2], c[1:])
            return list(by_office.values())
        return []


class Weather:
    def __init__(self, d, get=fetch):
        self.dir, self.get, self.lock = d, get, threading.Lock()
        self._places, self._cache = None, {}

    def _const(self, path):
        """JMA's tables, kept on disk for a month (an old copy does when they cannot be fetched)."""
        p = os.path.join(self.dir, os.path.basename(path))
        old = os.path.exists(p)
        if not old or time.time() - os.path.getmtime(p) > CONST_S:
            try:
                v = self.get(path)
                os.makedirs(self.dir, exist_ok=True)
                with open(p + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(v, f, ensure_ascii=False)
                os.replace(p + ".tmp", p)
                return v
            except (OSError, ValueError) as e:
                if not old:
                    raise Unavailable(type(e).__name__) from None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def ready(self):
        return self._places is not None

    def places(self):
        if self._places:
            return self._places
        with self.lock:
            if not self._places:
                self._places = Places(self._const("common/const/area.json"))
            return self._places

    def tables(self):
        return self._const("forecast/const/week_area05.json"), self._const("forecast/const/forecast_area.json")

    def days(self, office, class10, soon=False):
        """{date: {"text", "max", "min", "pop", "at"}}: what is forecast for the area, day by day. `at`: the temperatures' town.
        soon: one fetched up to STALE_S ago does, and a newer one is fetched behind it."""
        try:
            t, raw = self._cache.get(office, (0, None))
            if soon and FRESH_S < time.time() - t < STALE_S:
                threading.Thread(target=self._again, args=(office, class10), daemon=True).start()
                return self._read(raw, office, class10)
            with self.lock:
                t, raw = self._cache.get(office, (0, None))
                if time.time() - t > FRESH_S:
                    raw = self.get(f"forecast/data/forecast/{FILE_OF.get(office, office)}.json")
                    self._cache[office] = (time.time(), raw)
            return self._read(raw, office, class10)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            raise Unavailable(type(e).__name__) from None

    def _read(self, raw, office, class10):
        week05, near = self.tables()
        return read(raw, class10, week05.get(class10, []), next((x["amedas"] for x in near.get(office, []) if x["class10"] == class10), []))

    def _again(self, office, class10):
        try:
            self.days(office, class10)
        except Unavailable:
            pass


def _area(areas, codes):
    return next((a for c in codes for a in areas if a["area"]["code"] == c), areas[0])


def read(raw, class10, weeks, stations):
    out = {}

    def rows(ts, codes, *keys):
        a = _area(ts["areas"], codes)
        for i, t in enumerate(ts["timeDefines"]):
            yield dt.datetime.fromisoformat(t), a, [a.get(k, [""] * (i + 1))[i] for k in keys]
    if len(raw) > 1:  # the week; the next days are written over it below
        sky, temp = raw[1]["timeSeries"][:2]
        for t, _, (code, pop) in rows(sky, weeks + [class10], "weatherCodes", "pops"):
            out[t.date()] = {"text": spoken(code), "pop": int(pop) if pop else None}
        for t, a, (lo, hi) in rows(temp, stations, "tempsMin", "tempsMax"):
            if t.date() in out and hi:
                out[t.date()].update(max=int(hi), min=int(lo) if lo else None, at=a["area"]["name"])
    sky, pops, temp = raw[0]["timeSeries"][:3]
    for t, _, (code,) in rows(sky, [class10], "weatherCodes"):
        out.setdefault(t.date(), {}).update(text=spoken(code))
    near = {}
    for t, _, (pop,) in rows(pops, [class10], "pops"):
        near.setdefault(t.date(), []).append(int(pop))
    for d, v in near.items():
        out.setdefault(d, {})["pop"] = max(v)
    near = {}
    for t, a, (x,) in rows(temp, stations, "temps"):
        near.setdefault(t.date(), []).append((int(x), a["area"]["name"]))
    for d, v in near.items():
        xs = [x for x, _ in v]
        out.setdefault(d, {}).update(max=max(xs), min=min(xs) if len(set(xs)) > 1 else None, at=v[0][1])
    return {d: v for d, v in sorted(out.items()) if "text" in v}
