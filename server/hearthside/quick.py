"""What the companion answers at once, by rule and without the LLM (docs/architecture.md 「その場の答え」):
the time and the date (the server's clock), timers, the weather (weather.py). Found by word lists first; a line they do not
fit goes to the conversation as before. The rules, the timers and their state are here; a client only rings."""
import datetime as dt
import json
import os
import re
import threading
import time
import unicodedata
import uuid

from . import errands, weather

ASK_S = 90  # 「どこの天気？」「何分？」 wait this long for their answer
PLACE_S = 600  # the place asked about last stays meant for this long
FOLLOW_S = 300  # the questions after a line about the weather are given the same forecast for this long
LATE_S = 60  # a timer nobody rang for this long after its time was missed
TIMER_MIN, TIMER_MAX, TIMERS = 5, 12 * 3600, 10
PHONE = "ごめんね、決まった時刻のアラームや目覚ましは鳴らせないんだ。大事な時間は、スマホでかけておいてね。"
RINGS = "画面かアプリを開いている間だけ鳴るから、そのままにしておいてね。"  # true from the page and from the PC app (desk.py)
WEEK = "月火水木金土日"
# what a line begins with that is no part of the asking: a call, a greeting, an answer to what was just said (「了解、明日の天気ってわかる？」,
# 「もしもし、明日の天気は？」: not places). The short ones that could begin a name (よしだ, はいじま) count only with a mark after them.
OPENER = r"了解(?:です|しました)?|りょうかい|もしもし|おはよう(?:ございます)?|こんにちは|こんばんは|ありがとう(?:ございます)?|ごめん(?:ね|なさい)?|すみません|すいません|お願い(?:します)?|おねがい(?:します)?|オッケー|わかった|分かった|なるほど|そっか|あのさ|ねえねえ|お疲れ(?:様|さま)?|おつかれ(?:さま)?|お待たせ"
OPENER_MARKED = r"はい|うん|ええ|よし|さて|そうだ|ちょっと|教えて|聞いて|OK|ok"
LEAD = re.compile(rf"^(?:(?:ねえ?|あの|えっと|えーと|じゃあ|それと|ところで|ちなみに|(?:{OPENER})|(?:{OPENER_MARKED})(?=[、。！!ー]))[、。！!ー\s]*)+")
PAST = re.compile(r"昨日|きのう|一昨日|おととい|先週|先月|去年|この前|こないだ|さっき|だった|でした|かった|してた|見た")

NOW = re.compile(r"^(?:(?:今|いま|現在)(?:は|って|の)?、?)?(?:何時(?:何分)?|時間|時刻)(?:は|を)?(?:教えて|分かる|わかる|です|なの|なん|だ|か|かな|っけ|になった|になる|ね)*(?:くれる|ください)?[。？?！]*$")
DAY_ASK = re.compile(r"(?:何月何日|何日|何曜日?|日付)(?:は|を|に|って)?(?:教えて|分かる|わかる|です|なの|なん|だ|か|かな|っけ|なる|ね)*(?:くれる|ください)?[。？?！]*$")

N = r"(\d+)"
LONG = re.compile(rf"(?:{N}時間(半)?)?(?:と)?(?:{N}分(半)?)?(?:と)?(?:{N}秒)?")
TIMER_DO = re.compile(r"^(?:間|で|を|ほど|くらい|ぐらい|だけ|、|の)*(?:(?:測|計|量|図|はか)って(?:$|[。？?！ね]|くれ|ほしい|欲しい|もらえ|ちょうだい|おいて|よ|ください)|タイマー(?!が|は))"
                      r"|^(?:後|たったら|経ったら|したら)(?:に)?、?(?:教えて|呼んで|知らせて|声(?:を)?かけて|鳴らして)")
TIMER_BARE = re.compile(r"タイマー(?:を|、)?(?:かけ|セット|お願い|測|計|使い|始め|スタート|して)")
TIMER_OFF = re.compile(r"タイマー[^。]*(?:止め|とめ|やめ|消し|キャンセル|取り消|いらない|終わりに)")
TIMER_LEFT = re.compile(r"(?:タイマー[^。]*(?:あと|残り|何分|何秒|どれ|どの)|^(?:あと|残り)(?:は)?(?:何分|何秒|どれ(?:くらい|ぐらい)|どのくらい))")

SKY = re.compile(r"天気|気温|降水確率|(?:何度まで|最高|最低)(?:上が|下が|気温)")
SKY_NOT = re.compile(r"天気の子|能天気|天気図|天気予報士|お天気屋|天気(?:が|も)?(?:いい|良い|よい|悪い)(?:から|し|と|ので|日|ね|よ|の)|いい(?:お)?天気(?:だ|で|ね|。|！|$)|(?:当た|外れ|はずれ|好き|嫌い|苦手|左右|関係|思う|思って|使える|使え|できる|でき|聞ける|答えられ)")
FALLS = re.compile(r"傘(?:は|って|を|、)?(?:いる|要る|必要|持って|もって)|(?:雨|雪)(?:は|が|って|、)?(?:降る|ふる|降り|ふり)|晴れる|晴れそう|(?:雨|雪|晴れ)(?:かな|なの|？|\?)")
ASKING = re.compile(r"[？?]$|(?:教えて|調べて|見て|確認して)(?:おいて|といて|くれる|ほしい|ください|もらえる|ね|よ)*[。！]*$|調べ(?:といて|とい)[。！]*$"
                    r"|(?:かなあ?|かなぁ|どう(?:かな|だろう|なの|ですか|だ)?|どんな感じ|何度|なに|何|(?:なん|何|だっ|でし)?だ?っけ|だろう|でしょう(?:か)?|わかる|分かる|わかります|分かります|知ってる|しってる)[。！]*$"
                    r"|(?:天気|気温|予報|降水確率)(?:は|って)?[。！]*$")
DAY_WORD = re.compile(r"今日|今夜|今晩|明日|あした|あす|明後日|あさって|明々後日|しあさって|\d+日|曜|週末|今週|来週|再来週|来月|これから|午後|夕方|夜|朝|クリスマス|大晦日|元日|正月|連休")
DAY_ONLY = re.compile(r"(?:(?:来週|今週|今度|次)の)?[月火水木金土日]曜日?|今日|今夜|明日|あした|明後日|あさって|しあさって|\d+日後?|(?:来|今)?週末|来週|今週")
FAR = re.compile(r"再来週|来月|再来月|来年|\d+(?:か|ヶ|カ)月後|\d+週間後|夏|連休|ゴールデンウィーク")

# Lines for the model that a forecast helps with (Quick.note), wider than the ones a rule answers.
FEEL = re.compile(r"寒[いくさそか]|さむ[いくそ]|暑[いくさそか]|暖か|あったか|あたたか|涼し|冷え|傘|天気|気温|予報|雨|雪|晴れ")
WEAR = re.compile(r"何(?:を)?着|着て(?:い[くけこっ]|行)|服装|厚着|薄着|どんな(?:服|格好)|服(?:は|って)?(?:どう|何|なに)|(?:(?<!テニス)コート|上着|マフラー|手袋|ダウン|セーター|長袖|半袖)(?:は|って|も|を|、)?(?:い[るら]|要[るら]|必要|着|持って|なし|で(?:いい|大丈夫|平気))")
OUTSIDE = re.compile(r"洗濯(?!機)|布団(?:を)?干|外で|外(?:を)?(?:走|歩)|走(?:ろう|りに|る|って)|ランニング|ジョギング|散歩|ピクニック|花見|キャンプ|ハイキング|登山|山に登|サイクリング|自転車|バーベキュー|洗車|釣り")
PLAN = re.compile(r"[おこそとのもろよ]う(?:と思|か(?!ら)|って|かな)|たい(?:な|ん|と|けど|。|$)|つもり|予定|出張|旅行|行く|出かけ|干[すしそ]|明日|あした|明後日|あさって|来週|今度|週末|曜")
WONDER = re.compile(r"かな|かなあ|だろう|でしょう|そう(?:だ|か|な|で|？|\?|。|$)|心配|大丈夫|どう(?:する|しよ|だ|な|思)|いつ|何時")
OTHER = re.compile(r"当た(?:る|ら)|外れ|天気(?:が|も)?悪いと|天気の子|能天気|天気図|予報士|好き|嫌い|苦手|歌|映画|小説|漫画|アニメ|ゲーム|部屋|室内|冷房|暖房|エアコン|風呂|飲み物|スープ|タイマー|何年|(?:いい|良い|よい)(?:お)?天気(?!.*(?:かな|になる|になり))|天気(?:が|も)?(?:いい|良い|よい)(?:ね|よ|から|し|な)")
GOING = re.compile(r"出張|旅行|遊びに|(?:に|へ)(?:行く|行って|行こう|行き|帰る|帰省|来て(?:る|い)|着い|引っ越)")

# the questions after one about the weather that go on with it, without a word of it
FOLLOW = re.compile(r"何時|いつ|時間|朝|昼|夕方|夜|持(?:って|ち物)|どっち|ほうが|どうし(?:よ|たら)|大丈夫|いい(?:かな|[？?]|と思う|の[？?])|やめ|^(?:[^。]{0,8})(?:市|区|町|県|都|府|だよ|です|の(?:話|こと))[。]?$")
OWN = re.compile(r"食べ|飲[みむも]|ご飯|仕事|会議|寝|起き")  # about something else, whatever else is in it
PLACE_LIKE = re.compile(r"[市区町村県都府郡島山川湖駅港岬岳原野浜崎沢谷]$|^[ァ-ヶー]{3,}$")  # 「ほげ、明日の天気は？」: a word before a comma is no place unless it looks like one
KANJI = re.compile(r"[一-龠々ァ-ヶー]+")  # a name heard wrong is looked at only when written so: kana is too often a word
NODS = re.compile(r"^(?:(?:うん|ううん|はい|ああ|あー|えー?|そっか|そう(?:なん?だ|だね|なの|か|だよね)?|へえ?|ふーん|なるほど|ありがとう?|了解|わかった|分かった|オッケー|OK|いいね|よかった|やった|ほんと|本当|助かる|助かった|じゃあ|ね|よ|だ)[、。！!？?ー]*)+$")
ABOUT = r"(?:の(?:ほう|方|あたり|辺り|近く)|あたり|周辺|駅)"
# how a line about a place may end: 「大阪梅田かな」「天王寺区だよ」「大阪かも」 (「大阪梅田かな」 was looked up whole and not found).
# Taken off only when the line without it names a place: a name may end in か, な, よ or ね itself (ふくおか, とよね).
# 「ここ」「この辺」「近く」「家の周り」: the owner's own place, the usual one (「この周辺の天気」 was looked up as 「周辺」)
HERE = re.compile(r"(?:ここ|こっち|この(?=辺|へん|あたり|辺り|周辺|周り|まわり|近く|付近)|近所|地元|(?:家|うち|自宅)(?=の?(?:周り|まわり|周辺|近く|あたり|辺り|付近)))"
                  r"(?:の)?(?:周辺|周り|まわり|あたり|辺り|近く|付近|辺|へん)?(?:の|は|って|で|、)?|^近く(?:の|は|って|で|、)?")
# 「大阪梅田に住んでる」「ここは大阪梅田」「家は天王寺区だよ」: where the owner lives, said in the conversation. Not about someone else, not the past.
LIVES = re.compile(r"(?:^|[、。])(?:(?:今|いま)は?、?|私は|僕は|俺は|わたしは|ぼくは|おれは)?(?P<a>[^、。はがにで]{2,16}?)(?:の(?:近く|あたり|辺り|方|ほう))?(?:に|で)住んで(?:いる|る|います|ます|おり)"
                   r"|(?:住んでる|住んでいる|住んでいるの|住んでるの|住まい|家|うち|自宅|ここ)(?:の(?:場所|所|ところ))?(?:は|って)、?(?P<b>[^、。はがにで]{2,16}?)(?:の(?:近く|あたり|辺り|方|ほう))?(?:だ|です|なんだ|なんです|$|[、。よね])")
PLACE_WORD = re.compile(r"[一-龠々ヶ][一-龠々ァ-ヶーの]*[一-龠々ァ-ヶー]|[ァ-ヶー]{3,}")  # 大阪梅田, 大阪市天王寺区, 天王寺区, ニセコ (not 「寒い」「田舎」 in kana)
NOT_MINE = re.compile(r"(?:友達|友だち|友人|妹|弟|兄|姉|母|父|親|彼氏|彼女|娘|息子|子ども|子供|家族|祖父|祖母|じいちゃん|ばあちゃん|おじ|おば|同僚|上司|知り合い|先輩|後輩|みんな|人|誰|どこ|昔|前は|以前|住んでた|住んでいた|住みたい|住もう|住むなら|住んだら|引っ越)")
TAIL = re.compile(r"(?:(?:だ|です|でしょう?|だろう?|じゃない|かなあ?|かなぁ|かも(?:しれない)?|だと思う|と思う|なんだ(?:けど)?|なんです(?:けど)?|のこと|の話)(?:よ|ね|よね|な|けど)?|よ|ね|よね|か)[。、？?！!ー〜…]*$")


def past(t):
    return bool(PAST.search(re.sub(r"[かだ]ったら|昨日より|さっきの", "", t)) or re.search(r"(?:行っ|走っ|歩い|干し|し|降っ|着)(?:てき)?た(?![いらりほ方])", t))


def about_weather(t):
    """Is a forecast of use for this line? Small talk (「今日はいい天気だね」「寒いね」) and what is over are not."""
    if OTHER.search(t) or past(t):
        return False
    ahead = bool(PLAN.search(t))
    return bool(FEEL.search(t) and (ahead or ASKING.search(t) or WONDER.search(t)) or WEAR.search(t) and (ahead or ASKING.search(t) or WONDER.search(t)) or OUTSIDE.search(t) and ahead)


def digits(text):
    """NFKC, and kanji numbers before a unit of time as digits: 三分 -> 3分, 二十五日 -> 25日."""
    def num(m):
        s, total, cur = m.group(1), 0, 0
        for ch in s:
            if ch == "十":
                total, cur = total + (cur or 1) * 10, 0
            elif ch == "百":
                total, cur = total + (cur or 1) * 100, 0
            else:
                cur = cur * 10 + "〇一二三四五六七八九".index(ch)
        return str(total + cur)
    return re.sub(r"([〇一二三四五六七八九十百]+)(?=時間|時|分|秒|日(?!本|曜)|月(?!曜)|週間)", num, unicodedata.normalize("NFKC", text or ""))


def degrees(n):
    return f"マイナス{-n}度" if n < 0 else f"{n}度"


def span_ja(s):
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return (f"{h}時間" if h else "") + (f"{m}分" if m else "") + (f"{x}秒" if x or not s else "")


def length(t):
    """(seconds, what follows) of the first length of time in the text, or None."""
    for m in LONG.finditer(t):
        if m.group(0).strip("と"):
            h, hh, mi, mh, s = m.groups()
            return int(h or 0) * 3600 + (1800 if hh else 0) + int(mi or 0) * 60 + (30 if mh else 0) + int(s or 0), t[m.end():]
    return None


def day_ja(d, today):
    k = (d - today).days
    near = {0: "今日", 1: "明日", 2: "明後日", -1: "昨日"}.get(k)
    return near or (f"{d.day}日の{WEEK[d.weekday()]}曜" if abs(k) < 28 else f"{d.month}月{d.day}日")


def dates(t, today):
    """(what was said, [dates]) | ("…", None) for a time no forecast reaches | None when no day is named."""
    if m := FAR.search(t):
        return m.group(0), None
    monday = today - dt.timedelta(today.weekday())
    after = lambda n: [today + dt.timedelta(n)]  # noqa: E731
    try:
        if m := re.search(r"(\d+)月(\d+)日", t):
            d = dt.date(today.year, int(m[1]), int(m[2]))
            return m[0], [d if d >= today else d.replace(year=today.year + 1)]
        for w, mo, da in (("クリスマスイブ", 12, 24), ("クリスマス", 12, 25), ("大晦日", 12, 31), ("元日", 1, 1), ("元旦", 1, 1), ("正月", 1, 1)):
            if w in t:
                d = dt.date(today.year, mo, da)
                return w, [d if d >= today else d.replace(year=today.year + 1)]
        if m := re.search(r"(\d+)日後", t):
            return m[0], after(int(m[1]))
        if m := re.search(r"(\d+)日(?!間)", t):
            d = dt.date(today.year + (today.month == 12 and int(m[1]) < today.day), today.month % 12 + 1 if int(m[1]) < today.day else today.month, int(m[1]))
            return m[0], [d]
    except (ValueError, OverflowError):
        return "その日", None
    if m := re.search(r"(今週|来週|次|今度)?の?([月火水木金土日])曜", t):
        i = WEEK.index(m[2])
        d = monday + dt.timedelta(i + (7 if m[1] == "来週" else 0))
        return (f"来週の{m[2]}曜" if m[1] == "来週" else f"{m[2]}曜"), [d if d >= today else d + dt.timedelta(7)]
    if "来週末" in t or "来週の週末" in t:
        return "来週末", [monday + dt.timedelta(12), monday + dt.timedelta(13)]
    if "週末" in t:
        return "週末", [d for d in (monday + dt.timedelta(5), monday + dt.timedelta(6)) if d >= today]
    if "来週" in t:
        return "来週", [monday + dt.timedelta(7 + i) for i in range(7)]
    if re.search(r"今週|週間|1週間", t):
        return "これから1週間", [today + dt.timedelta(i) for i in range(7)]
    for w, k in (("しあさって", 3), ("明々後日", 3), ("明後日", 2), ("あさって", 2), ("明日", 1), ("あした", 1), ("あす", 1), ("今日", 0), ("今夜", 0), ("今晩", 0)):
        if w in t:
            return day_ja(after(k)[0], today), after(k)
    return None


def asks_sky(t):
    falls = FALLS.search(t)
    return bool((SKY.search(t) or falls and DAY_WORD.search(t) or falls and "傘" in t) and ASKING.search(t) and not SKY_NOT.search(t) and not PAST.search(t))


class Quick:
    """<dir>/quick.json (600): {"place": the usual place, "home": where the owner said they live (in the conversation, kept until
    the usual place is set or they say no), "timers": [{id, seconds, set, due, state, audio}]}"""

    def __init__(self, d, w=None, now=time.time, status=None):
        """status: the house's Status port (companion_ports.Status): what of the server's own state may be answered, or None for none."""
        self.path, self.now, self.status = os.path.join(d, "quick.json"), now, status
        self.weather = w or weather.Weather(os.path.join(d, "weather"))
        self.lock = threading.RLock()
        self.asked = None  # {"what": "place" | "timer", "t", ...}: what the next line may answer
        self.last_place = (0.0, None)
        self.talk = {"t": 0.0, "place": None, "day": None, "on": False}  # what the weather in the conversation is about (note)
        try:
            with open(self.path, encoding="utf-8") as f:
                s = json.load(f)
        except (OSError, ValueError):
            s = {}
        self.place, self.home, self._timers = s.get("place") or "", s.get("home") or "", s.get("timers") or []

    def _save(self):
        fd = os.open(self.path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"place": self.place, **({"home": self.home} if self.home else {}), "timers": self._timers}, f, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)

    # ----- what is said -----

    def reply(self, text):
        """The answer in one or two spoken sentences, or None: the line is for the conversation."""
        asked, self.asked = self.asked, None
        if asked and self.now() - asked["t"] > ASK_S:
            asked = None
        answer = self._reply(text, asked)
        if answer is None and not self._still_weather(re.sub(r"\s+", "", digits(text))):
            self.talk["on"] = False  # the talk has moved on: a bare 「大阪は？」 is not about the weather any more
        return answer

    def _reply(self, text, asked):
        if asked and asked["what"] == "home":  # 「うん、お願い」 is all openers: the answer is the whole line
            if r := self._home_answer(asked, re.sub(r"\s+", "", text)):
                return r
            asked = None
        for line in re.split(r"(?<=[。？?！])", digits(text).strip()):
            t = LEAD.sub("", re.sub(r"\s+", "", line))
            if t:
                if r := (self._answer_to(asked, t) if asked else None) or self._goes_on(t):
                    return r
                if r := self._clock(t) or self._timer(t) or self._server(t) or self._lives(t):
                    self.talk["on"] = False
                    return r
                if r := self._sky(t):
                    return r
        return None

    def takes(self, text):
        """Is this one of the lines reply() answers? (By the words alone, nothing is set or fetched: no sound of listening
        is wanted before an answer that is there at once.)"""
        if self.asked and self.now() - self.asked["t"] <= ASK_S:
            return True
        for line in re.split(r"(?<=[。？?！])", digits(text).strip()):
            t = LEAD.sub("", re.sub(r"\s+", "", line))
            n = length(t)
            if t and (self._more(t) or NOW.search(t) or DAY_ASK.search(t) or TIMER_OFF.search(t) or TIMER_LEFT.search(t) or n and TIMER_DO.search(n[1]) or asks_sky(t) or self._lives_said(t) or self.status and self.status.kind(t)):
                return True
        return False

    def _answer_to(self, asked, t):
        if asked["what"] == "timer":
            n = length(t)
            return self._set(n[0]) if n and len(n[1]) <= 8 else None
        if len(t) > 20 or errands.NO.search(t):
            return None
        if asked.get("options"):  # 東京の府中？ 広島の府中？ 大阪市？ 大阪梅田？
            opts = asked["options"]
            name = lambda o: re.sub(r"(?<=.{2})[市区町村]$", "", o[0].removesuffix("のあたり"))  # noqa: E731
            pick = sorted((o for o in opts if name(o) in t and len({o[0] for o in opts}) > 1), key=lambda o: -len(name(o)))  # 大阪難波 before 大阪
            pick = pick or [o for o in opts if re.sub(r"(?<=.{2})[都府県]$", "", self._office(o)) in t and len({o[1] for o in opts}) > 1]
            return self._forecast(pick[0], asked["day"], asked["umbrella"]) if pick else None
        found = self._place_in(t)
        if found is None:
            return self.NO_LINE
        if not found and asks_sky(t):  # 「明日の天気を教えて」 again: the question once more, not a place 
            return None
        said = TAIL.sub("", t) or t
        return self._for(found, asked["day"], asked["umbrella"]) if found else f"「{said.rstrip('。？?！')}」がどこか、分からなかった。市や町の名前で言ってみて。" if len(t) <= 10 else None

    def _still_weather(self, t):
        return bool(not OWN.search(t) and (FEEL.search(t) or WEAR.search(t) or OUTSIDE.search(t) or FOLLOW.search(t)) or NODS.search(t) or about_weather(t)) and not re.search(r"タイマー|天気の子", t)

    def _more(self, t):
        """(places, day) of a short question that goes on with the weather just spoken of: 「大阪は？」「じゃあおおさか？」
        「あさっては？」; a place, a day or both, and nothing else in it. None when it is not one, or it is too late."""
        if not self.talk["on"] or not self.talk["place"] or self.now() - self.talk["t"] > FOLLOW_S or not self.weather.ready():
            return None
        core = re.sub(r"(?:だと|なら|だったら|って|とか|は|も)?、?(?:どう|どうかな|どうなの|どうなる|どうだろう)?(?:です(?:か)?)?[。？?！]*$", "", t)
        core = re.sub(r"^(?:じゃ、?|で、|それなら|それじゃあ?、?|そしたら|なら)", "", core)
        day = dates(core, dt.date.fromtimestamp(self.now()))
        if day:
            core = DAY_ONLY.sub("", core) if day[1] and DAY_ONLY.search(core) else core.replace(day[0], "")
        core = re.sub(ABOUT + "$", "", re.sub(r"^[はの、]+|[はの、]+$", "", core))
        if not core:
            return ([], day) if day else None
        places = self.weather.places()
        found = places.exact(core)
        if not found and "の" in core and all(places.exact(x) for x in core.split("の")):  # 東京の府中
            found = places.find(core)
        return (found, day) if found else None

    def _goes_on(self, t):
        talk = self.talk
        if more := self._more(t):
            found, day = more
            return self._for(found or [talk["place"]], day or self._same_day(talk), False)
        if talk["on"] and talk["place"] and talk.get("rule") and self.now() - talk["t"] <= ASK_S and "傘" in t and FALLS.search(t) and ASKING.search(t) and not self._place_in(t):
            return self._forecast(talk["place"], dates(t, dt.date.fromtimestamp(self.now())) or talk["day"], True)
        return None

    def _same_day(self, talk):
        """The day the weather was spoken of for. The model was given today and tomorrow when none was said: in the evening it
        is tomorrow that is meant."""
        now = dt.datetime.fromtimestamp(self.now())
        return talk["day"] or (None if talk.get("rule") or now.hour < 17 else ("明日", [now.date() + dt.timedelta(1)]))

    def _place_in(self, t):
        """The place named in a line: [] for none, None when the list cannot be had."""
        try:
            return self._named(self.weather.places(), t)
        except weather.Unavailable:
            return None

    def _named(self, places, t):
        """The place named in a line (_named_as), with the end of a spoken line taken off (「大阪梅田かな」) when that is
        what kept it from being found, and with a name heard one letter wrong (「大阪梅波」 for 大阪梅田) taken for a place the
        owner speaks of (the usual one, the last one) or offered with the others it could be."""
        cut = TAIL.sub("", t)
        for s in (t, cut) if cut and cut != t else (t,):
            found = self._named_as(places, s)
            near = self._near(places, s, found)
            if near is not None:
                return near
            if found:
                return found
        return []

    def _near(self, places, t, found):
        """A word of the line that no name is, with one that is a letter apart: those places (the owner's own first), else
        None. 「大阪梅波」: 大阪市 (a city) is in it, 大阪梅田 and 大阪難波 (stations) are a letter apart: all three are offered."""
        words = [w for w in re.split(r"から|より|って|だよ|です|[はのにでへも、。？?！]", re.sub(ABOUT, "の", t)) if len(w) >= 3]
        mine = [p for p in (self._usual(places), [self.last_place[1]] if self.last_place[1] else [], [self.talk["place"]] if self.talk.get("place") else []) for p in p]
        for w in words:
            w = DAY_ONLY.sub("", w)
            if len(w) < 3 or not KANJI.fullmatch(w) or places.exact(w):
                continue
            one = lambda n: len(n) == len(w) and sum(a != b for a, b in zip(n, w)) == 1  # noqa: E731
            own = [p for p in mine if one(p[0].removesuffix("のあたり")) or one(re.sub(r"[市区町村]$", "", p[0]))]
            if own:
                return own[:1]
            if not found or not any(n in w and n != w for n in self._said(found)):
                continue  # nothing of it was taken for a place: no guessing
            close = [n for table in (places.names, places.stations) for n in table if one(n)]
            if 0 < len(close) <= 3:
                out = list(found)
                for n in close:
                    out += [x for x in places.exact(n) if x not in out]
                return out[:4]
        return None

    @staticmethod
    def _said(found):
        """The names a place found may have been said as: 大阪市 -> 大阪市, 大阪."""
        return {n for o in found for n in (o[0].removesuffix("のあたり"), re.sub(r"(?<=.{2})[市区町村]$", "", o[0].removesuffix("のあたり")))}

    def _usual(self, places):
        """The usual place: a city's, a ward's or a station's name (大阪梅田). [] for none."""
        name = self.place or self.home  # nothing set on the screen: where the owner said they live
        if not name:
            return []
        return places.exact(name) or places.find(name)

    @staticmethod
    def _named_as(places, t):
        """A station, or a place as it is read, only where a particle or the end of the line sets it off (天王寺は, おおさかの)."""
        words = [re.sub(ABOUT + "$", "", w) for w in re.split(r"から|より|って|だよ|です|[はのにでへも、。？?！]", re.sub(ABOUT, "の", t))]
        known = [w for w in words if len(w) >= 2 and w in places.names]
        if not known:
            for w in reversed(words):  # 東京から大阪に
                if len(w := DAY_ONLY.sub("", w)) >= 2 and w in places.stations:
                    return places.exact(w)
            for s in reversed(re.split(r"から|より|[、。]", t)):  # kana has は and の in it: the longest name the piece begins with
                s = re.sub(rf"^(?:(?:{DAY_ONLY.pattern})[はの]?)+", "", s)
                for k in range(min(len(s), 16), 3, -1):
                    if s[:k] in places.kana and re.match(rf"{ABOUT}|って|だ|です|[はのにでへも？?！]|$", s[k:]):
                        return places.exact(s[:k])
        cut = re.split(r"から|より", t)[-1]
        found = places.find(cut) or places.find(t)
        if found and len(words) > 1:  # 東京の大久保
            here = {o[1] for w in known for o in places.exact(w)} if all(w in places.prefs for w in known) else set()
            for w in words:
                if here and w not in places.names and (near := [s for s in places.exact(w, 4) if s[1] in here]):
                    return near
        return found

    # ----- what goes to the model with a line no rule answered -----

    def note(self, text):
        """JMA's own forecast for a line about the weather (寒いかな, 何着ていけばいい, 外で走ろうと思う) and for the questions right
        after one; else "do not make one up" where the model would , else ""."""
        t = re.sub(r"\s+", "", digits(text))
        now, talk = self.now(), self.talk
        if now - talk["t"] > PLACE_S:
            talk = self.talk = {"t": 0.0, "place": None, "day": None, "on": False}
        about = about_weather(t)
        on = about or talk["on"] and now - talk["t"] < FOLLOW_S and not OTHER.search(t) and not OWN.search(t) and not past(t) and bool(not talk["place"] or FOLLOW.search(t) and (ASKING.search(t) or WONDER.search(t)))
        if on or GOING.search(t):
            day = dates(t, dt.date.fromtimestamp(now))
            got = self._in_time(lambda: self._look(t, talk, day, on))
            if not on:  # 「来週、大阪に出張なんだ」: what 「寒いかな」 will be about
                if got and len(got["found"]) == 1 and got["named"]:
                    self.talk = {"t": now, "place": got["found"][0], "day": day, "on": False}
            elif about or talk["place"] or got and got["named"] or FOLLOW.search(t) and (ASKING.search(t) or WONDER.search(t)):
                return self._forecast_note(got, talk, day, about)
        if now - self.last_place[0] < PLACE_S or re.search(r"天気|気温|予報|傘|タイマー|(?:雨|雪)(?:は|が)?(?:降|ふ)", t):
            return "（予報・気温・タイマーは、決まった処理だけが答えられる。あなたは知らないので、数字や空模様を作らない。聞かれていたら「〇〇の明日の天気は？」のように言い直してもらう。聞かれていなければ、これには触れずふつうに話す）"
        return ""

    @staticmethod
    def _in_time(look):
        """look() within weather.TIMEOUT in all, or None. What comes later is kept for the next line."""
        got = []

        def run():
            try:
                got.append(look())
            except weather.Unavailable:
                pass
        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(weather.TIMEOUT)
        return got[0] if got else None

    def _look(self, t, talk, day, fetch):
        """{"found": places, "named": in the line itself, "days"}: the line's place, the one just spoken of, the usual one."""
        places = self.weather.places()
        here = bool(HERE.search(t))
        found = self._named(places, HERE.sub("", t) if here else t)
        named = bool(found)
        if not found and here:
            found = self._usual(places)
        if not found:
            last = talk["place"] or (self.last_place[1] if self.now() - self.last_place[0] < PLACE_S else None)
            found = [last] if last else self._usual(places)
        far = day and not day[1]
        return {"found": found, "named": named, "days": self.weather.days(*found[0][1:], soon=True) if fetch and len(found) == 1 and not far else {}}

    def _forecast_note(self, got, talk, day, about):
        now = self.now()
        today = dt.date.fromtimestamp(now)
        since = now if about else talk["t"]  # the questions after it do not keep it going
        if got is None:
            return "（予報: 今は調べられなかった。天気や気温を聞かれていたら、今は予報を見られなかったと正直に言う。数字や空模様は作らない）"
        if len(got["found"]) != 1:
            self.talk = {"t": now, "place": None, "day": day or talk["day"], "on": True}
            which = "、".join(self._names(got["found"]))
            return ("（予報: " + ((f"同じ名前の所が{which}にある。どちらの話かを短く聞き返す。" if len({o[0] for o in got["found"]}) == 1 else f"どこの話か、{which}のどれかが考えられる。どれの話かを短く聞き返す。") if which else "場所が分からないので、まだ見られない。どこの話かを「どこの？」のように短く聞き返す。")
                    + "分からないと言って終わりにしない。頼みごとの話もしない。数字や空模様は作らない）")
        place, fs = got["found"][0], got["days"]
        label, until = place[0], f"今出ているのは{day_ja(max(got['days']), today)}まで。" if got["days"] else ""
        near = [today, today + dt.timedelta(1)]
        if day:
            ds = day[1] or []
        else:  # the days spoken of stay meant
            ds = sorted(set(near + (talk["day"][1] if talk["day"] and talk["day"][1] else []))) if about else talk.get("days") or (talk["day"] or ("", near))[1] or near
        have, gone = [d for d in ds if d in fs], [day_ja(d, today) for d in ds if d not in fs]
        if not day and talk["day"] and not talk["day"][1]:
            gone.append(talk["day"][0])  # 来月
        self.talk = {"t": since, "place": place, "day": day or talk["day"], "days": ds, "on": True}
        if not have:
            return f"（予報: {label}の{day[0] if day else 'その日'}の分は、まだ出ていない。{until}聞かれていたら、まだ出ていないので、日が近くなったらまた聞いてほしいと言う。頼みごとの話はしない。数字や空模様は作らない）"
        self.last_place = (now, place)

        def line(d):
            f = fs[d]
            name = day_ja(d, today)
            if f.get("max") is None:
                heat = "気温は出ていない"
            else:
                heat = f"最高{degrees(f['max'])}" + (f"、最低{degrees(f['min'])}" if f.get("min") is not None else "")
                heat += "" if f["at"] in label or label[:2] in f["at"] else f"（{f['at']}の気温）"
            return f"{name}は{f['text']}、{heat}" + (f"、雨の確率{f['pop']}パーセント" if f.get("pop") is not None else "")
        return (f"（予報: 気象庁、{label}。" + "。".join(line(d) for d in have) + "。"
                + (f"{'、'.join(gone[:3])}の分はまだ出ていない。{until}" if gone else "")
                + "天気、寒さ、服、外に出る話なら、分からないと言わず、頼みごとにもせず、この予報をもとに役に立つことを言う。数字は要るときだけ、ここにあるものをそのまま 1 つか 2 つ、どの日のものかを取り違えずに言う（今日の気温を明日の話に使わない）。"
                "時刻ごとの天気と気温は無いので、何時に何度とは言わない（冷えるのは明け方、あたたかいのは昼すぎ、とは言ってよい）。"
                f"{label}以外の場所や、ここに無い日のことは知らない。天気と関係のない話なら、予報には触れない）")

    def warm(self):
        """The tables, and the usual place's forecast, before anyone asks (the first fetch takes 2 s)."""
        try:
            found = self._usual(self.weather.places())
            self.weather.tables()
            if len(found) == 1:
                self.weather.days(*found[0][1:])
        except weather.Unavailable:
            pass

    def _clock(self, t):
        now = dt.datetime.fromtimestamp(self.now())
        if NOW.search(t):
            return f"今は、{'午前' if now.hour < 12 else '午後'}{now.hour % 12}時{f'{now.minute}分' if now.minute else 'ちょうど'}だよ。"
        if (m := DAY_ASK.search(t)) and not re.search(r"誕生日|予定|締め?切|まで|から|会議|何日(?:間|後|前)", t):
            head, day = t[:m.start()], dates(t[:m.start()], now.date())
            if "昨日" in head:
                day = ("昨日", [now.date() - dt.timedelta(1)])
            rest = re.sub(r"今日|明日|明後日|昨日|あさって|あした|しあさって|今|\d+月|\d+日後?|(?:来週|今週|今度)?の?[月火水木金土日]曜日?|クリスマス|大晦日|元日|は|って|の|、", "", head)
            if not rest and (not head or not day or day[1]):
                d = day[1][0] if day else now.date()
                said = day[0] if day else "今日"
                return f"{said}は、" + ("" if said == f"{d.month}月{d.day}日" else f"{d.month}月{d.day}日、") + f"{WEEK[d.weekday()]}曜日だよ。"
        return None

    # ----- the server's own state -----

    def _server(self, t):
        """What the line asks of the server's own state (the disk, the memory, the GPU...), answered from the status the house already has (read only)."""
        kind = self.status.kind(t) if self.status else None
        if not kind:
            return None
        got = []

        def read():
            try:
                got.append(self.status())
            except Exception:  # noqa: BLE001 - said as not read, not as a failure
                pass
        th = threading.Thread(target=read, daemon=True)
        th.start()
        th.join(5)
        return self.status.answer(kind, got[0]) if got and got[0] else "ごめんね、今はサーバーの様子を読めなかった。少したってから、もう一度聞いてね。"

    # ----- timers -----

    def _timer(self, t):
        on = self._on()
        if TIMER_OFF.search(t):
            if not on:
                return "今、動いているタイマーはないよ。"
            n = length(t)
            off = [x for x in on if n and x["seconds"] == n[0]] or on
            for x in off:
                self.end_timer(x["id"], "cancelled")
            return f"{span_ja(off[0]['seconds'])}のタイマー、止めたよ。" if len(off) == 1 else f"タイマーを{len(off)}つ、止めたよ。"
        if TIMER_LEFT.search(t) and (on or "タイマー" in t):
            return "、".join(f"{span_ja(x['seconds'])}のタイマーは、あと{span_ja(max(1, round(x['due'] - self.now())))}" for x in on[:3]) + "だよ。" if on else "今、動いているタイマーはないよ。"
        if PAST.search(t):
            return None
        n = length(t)
        if n and re.search(r"起こして(?:$|[。？?]|くれ|ほしい|ね|よ|もらえ|ください)", t):
            return PHONE
        if n and (TIMER_DO.search(n[1]) or t.startswith("タイマー") and len(n[1]) <= 10):
            return self._set(n[0])
        if errands.ALARM.search(t) or re.search(r"\d+時(?:半|\d+分)?(?:になったら|に)[^。]{0,6}(?:教えて|呼んで|知らせて|鳴らして)", t):
            if TIMER_BARE.search(t) and not re.search(r"\d|アラーム|目覚まし", t):
                self.asked = {"what": "timer", "t": self.now()}
                return "何分のタイマーにする？"
            return PHONE
        return None

    def _set(self, s):
        if s < TIMER_MIN or s > TIMER_MAX:
            return f"タイマーは、{TIMER_MIN}秒から{TIMER_MAX // 3600}時間までなんだ。長い時間は、スマホでかけておいてね。"
        with self.lock:
            if len(self._on()) >= TIMERS:
                return f"タイマーは、一度に{TIMERS}個までなんだ。"
            now = self.now()
            self._timers = [x for x in self._timers if x["state"] == "on"] + [{"id": uuid.uuid4().hex[:8], "seconds": s, "set": now, "due": now + s, "state": "on", "audio": None}]
            self._save()
        more = "長いから、大事ならスマホでもかけておいてね。" if s >= 3600 else ""
        return f"{span_ja(s)}だね、測るよ。{RINGS}{more}"

    def _on(self):
        with self.lock:
            return sorted((x for x in self._timers if x["state"] == "on" and x["due"] > self.now() - LATE_S), key=lambda x: x["due"])

    @staticmethod
    def ring_text(x):
        return f"{span_ja(x['seconds'])}たったよ。"

    def timers(self):
        """For a client: those to ring (`left` seconds from now), and those nobody rang in time (state missed)."""
        with self.lock:
            now = self.now()
            return [{"id": x["id"], "seconds": x["seconds"], "label": span_ja(x["seconds"]), "due": x["due"], "left": round(x["due"] - now, 2), "text": self.ring_text(x),
                     "state": "on" if x["due"] > now - LATE_S else "missed", "audio": f"companion/timers/{x['id']}/audio" if x["audio"] else None}
                    for x in sorted(self._timers, key=lambda x: x["due"]) if x["state"] == "on"]

    def unspoken(self):
        with self.lock:
            return [dict(x) for x in self._on() if not x["audio"]]

    def spoken(self, tid, path):
        with self.lock:
            for x in self._timers:
                if x["id"] == tid:
                    x["audio"] = path
            self._save()

    def audio(self, tid):
        with self.lock:
            return next((x["audio"] for x in self._timers if x["id"] == tid and x["audio"] and os.path.exists(x["audio"])), None)

    def end_timer(self, tid, state):
        """rung (a client rang it, or showed that it was missed) or cancelled. The timer, or KeyError."""
        with self.lock:
            x = next((x for x in self._timers if x["id"] == tid), None)
            if not x:
                raise KeyError(tid)
            if x["state"] == "on":
                x["state"] = state
                self._save()
            return dict(x)

    # ----- weather -----

    NO_LINE = "ごめんね、今は天気を調べられなかった。少したってから、もう一度聞いてね。"

    def _place_usual(self):
        try:
            return self._usual(self.weather.places())
        except weather.Unavailable:
            return []

    def _find(self, t):
        """[] no such place, None when the list of places cannot be had."""
        try:
            return self.weather.places().find(t)
        except weather.Unavailable:
            return None

    def _office(self, o):
        return self.weather.places().office_name[o[1]]

    def _names(self, found):
        return [self._office(o) if len({o[0] for o in found}) == 1 else o[0].removesuffix("のあたり") for o in found[:3]]

    def _sky(self, t):
        if not asks_sky(t):
            return None
        day, umbrella = dates(t, dt.date.fromtimestamp(self.now())), "傘" in t
        here = bool(HERE.search(t))
        if here:  # 「この周辺の天気は？」: the owner's own place (the usual one, or where they said they live), never the last one spoken of
            t = HERE.sub("", t)
        said = re.search(r"(?:^|[はの、])([^はの、]{2,12})(の|は|って|で|、)(?:[^は、]{0,8}(?:の|は|、))?(?:天気|気温|降水|予報|雨|雪|晴れ|傘)", t)
        if not said or DAY_WORD.search(said[1]):  # 明日の〇〇の天気は: an unknown place is not to be taken for the usual one
            said = re.search(r"(?:^|[はの、])([^はの、]{2,12})(の|は)(?:天気|気温|降水|予報|雨|雪|晴れ|傘)", re.sub(rf"(?:{DAY_ONLY.pattern}|これから|午前|午後|夕方|朝|昼|夜)[はの、]*", "", t))
        found = self._place_in(t)
        if found is None:
            return self.NO_LINE
        if not found and here:
            found = self._place_usual()
            if not found:
                self.asked = {"what": "place", "t": self.now(), "day": day, "umbrella": umbrella}
                return "「ここ」がどこか、まだ知らないんだ。市や町の名前か、駅の名前で教えてね。"
        if not found:
            if said and not DAY_WORD.search(said[1]) and not re.search(r"^(?:ここ|外|今|そっち|こっち|天気|予報|最高|最低|そこ|気象庁)|\d", said[1]) and not (said[2] == "、" and not PLACE_LIKE.search(said[1])):
                return f"「{said[1]}」の予報は、見つからなかった。日本の市や町の名前で聞いてみて。"
            if self.place or self.home:
                found = self._place_usual()
            elif self.now() - self.last_place[0] < PLACE_S:
                found = [self.last_place[1]]
        if not found:
            self.asked = {"what": "place", "t": self.now(), "day": day, "umbrella": umbrella}
            return "どこの天気？ 市や町の名前で教えてね。"
        return self._for(found, day, umbrella)

    def _for(self, found, day, umbrella):
        if len(found) > 1:
            self.asked = {"what": "place", "t": self.now(), "day": day, "umbrella": umbrella, "options": found}
            return f"{found[0][0].removesuffix('のあたり')}は、" + "と".join(self._names(found)) + "にあるよ。どっちかな？" if len({o[0] for o in found}) == 1 else "と".join(self._names(found)) + "、どっちかな？"
        return self._forecast(found[0], day, umbrella)

    def _forecast(self, place, day, umbrella):
        label, office, c10 = place
        try:
            fs = self.weather.days(office, c10)
        except weather.Unavailable:
            return self.NO_LINE
        self.last_place = (self.now(), place)
        self.talk = {"t": self.now(), "place": place, "day": day, "on": True, "rule": True}
        today = dt.date.fromtimestamp(self.now())
        said, ds = day or ("今日", [today])
        last = max(fs, default=today)
        until = f"今出ているのは、{day_ja(last, today)}までだよ。"
        have = [d for d in ds or [] if d in fs]
        if not have:
            return f"{said}の予報は、まだ出ていないんだ。{until}"
        if len(have) == 1 and len(ds) == 1:
            f = fs[have[0]]
            out = f"{said}{'、' if 'の' in said else 'の'}{label}は、{f['text']}。"
            if f.get("max") is not None:
                at = "" if f["at"] in label or label[:2] in f["at"] else f"{f['at']}で、"
                out += f"気温は{at}最高{degrees(f['max'])}" + (f"、最低{degrees(f['min'])}" if f.get("min") is not None else "") + "。"
            p = f.get("pop")
            if umbrella and p is not None:
                return out + f"雨の確率は{p}パーセント、" + ("傘はあったほうがいいよ。" if p >= 50 else "折りたたみがあると安心かな。" if p >= 30 else "傘はなくてもよさそう。")
            return out + (f"雨の確率は{p}パーセントだよ。" if p is not None else "")
        runs = []  # days with the same sky together
        for d in have:
            name = day_ja(d, today) if len(have) < 3 else f"{WEEK[d.weekday()]}曜"
            if runs and runs[-1][2] == fs[d]["text"]:
                runs[-1][1] = name
            else:
                runs.append([name, None, fs[d]["text"]])
        out = f"{said}{'、' if 'の' in said else 'の'}{label}は、" + "、".join(f"{a}{f'から{b}' if b else ''}が{t}" for a, b, t in runs) + "だよ。"
        return out + ("その先は、まだ出ていないんだ。" if len(have) < len(ds) else "")

    def _usual_of(self, name):
        places = self.weather.places()
        return places.exact(name) or places.find(name)

    def view(self):
        return {"place": self.place, "home": self.home, "source": weather.SOURCE, "timers": self.timers()}

    def set_place(self, name):
        """The usual place ("" for none): ValueError when it is not one place. What is kept is the name."""
        name = unicodedata.normalize("NFKC", name or "").strip()
        if name:
            try:
                found = self._usual_of(name)
            except weather.Unavailable:
                found = None
            if found is None:
                raise ValueError("今は場所の一覧を取れません。少したってから、もう一度入れてください")
            if len(found) != 1:
                raise ValueError("同じ名前の所がいくつかあります。「東京の府中」のように県も入れてください" if found else "見つかりません。日本の市区町村の名前を入れてください")
        with self.lock:
            self.place = name
            self.home = ""  # what was said in the conversation gives way to what is set (and clearing the place forgets both)
            self._save()
        return self.view()

    # ----- where the owner lives, said in the conversation (「大阪梅田に住んでる」 got a 「分かった」 and nothing was kept) -----

    @staticmethod
    def _lives_said(t):
        """The name in 「〇〇に住んでる」「ここは〇〇」, by the words alone, or None."""
        if NOT_MINE.search(t) or ASKING.search(t) and re.search(r"[？?]$|どこ", t):
            return None
        m = LIVES.search(t)
        name = m and TAIL.sub("", (m["a"] or m["b"] or "").strip())
        return name if name and PLACE_WORD.fullmatch(name) else None

    def _lives(self, t):
        """「大阪梅田に住んでる」: kept as where the owner lives (the weather of 「ここ」 when no usual place is set), and asked
        whether it should be the usual place (the screen's 「天気の場所」). None when it names no one place."""
        name = self._lives_said(t)
        if not name:
            return None
        try:
            places = self.weather.places()
        except weather.Unavailable:
            return None
        found = places.exact(name) or places.find(name)
        if len(found) != 1:
            return None
        label = found[0][0].removesuffix("のあたり")
        if self.place and self._usual(places) == found:
            return f"うん、{label}だよね。天気の場所も{label}になってるから、「ここの天気」で{label}の天気を答えるね。"
        with self.lock:
            self.home = name
            self._save()
        self.asked = {"what": "home", "t": self.now(), "name": name}
        return f"{label}に住んでるんだね。天気の場所を{label}にしておこうか？"

    def _home_answer(self, asked, t):
        a = errands.answer_of(t)
        if a == "yes":
            try:
                self.set_place(asked["name"])
            except ValueError:
                return None
            label = asked["name"]
            return f"天気の場所を{label}にしたよ。「ここの天気」って聞かれたら、{label}の天気を答えるね。"
        if a == "no":
            with self.lock:
                self.home = ""
                self._save()
            return "わかった、天気の場所はそのままにしておくね。"
        return None  # something else: what was said stays kept, the line goes on as any other
