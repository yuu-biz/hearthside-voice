"""The companion's errands (頼みごと, docs/worker.md): what the owner asks for in the conversation that takes
work outside it. The companion's model hears it and answers in its own words. What only reads (look up, sum up, draft) it
takes on at once (「〇〇を調べてくるね」, TAKEN) and for 3 minutes a word takes it back; what sends, buys, books, deletes or
changes settings it asks about first (「進めておこうか？」, OFFER) and a yes writes it down. The errand's wording is the model's
(request, read); whoever carries it out takes it and writes the state and the result back through the API (scope tasks),
and the companion tells the result at a pause of the conversation (news). Nothing here carries anything out.

A token takes an errand (written -> running) and gets its claim, which every later write needs: two runs of the same
worker cannot both work on it. What needs the owner's yes (send, publish, delete, buy, book, settings) stops in
`asking` with one sentence; only the owner's page answers (answer), never a token and never the voice."""
import json
import os
import re
import secrets
import threading
import time
import uuid

from .errand_files import FILE_MAX_BYTES, FILE_TYPES, FILES_MAX, ErrandFiles, file_name, file_type  # noqa: F401 - re-exported
from .errand_rules import (  # noqa: F401 - re-exported for callers/tests
    ALARM,
    ALIKE_S,
    ASKS_HOW,
    KINDS,
    RESULTS,
    NEWS_LATE_S,
    NO,
    NO_ALARM,
    NOTE_ASKED,
    NOTE_AWAY,
    NOTE_BARE,
    NOTE_CAN_LOOK,
    NOTE_FRESH,
    NOTE_GO,
    NOTE_HERE,
    NOTE_KNOW,
    NOTE_RISKY,
    NOTE_WAIT,
    NOTE_WHERE,
    OFFER,
    REQUEST,
    RISKY,
    STATE_JA,
    TAKEN,
    THANKS,
    WHICH,
    house_errands,
    house_others,
    kind_of,
    alike,
    same_errand,
    same_request,
    read_same,
    answer_of,
    by_ask,
    classify_note,
    context_of,
    fresh,
    heard_right,
    is_take_back,
    plain,
    read,
    read_rewrite,
    request,
    rewrite_request,
    said_already,
    wanted,
)
from .errand_taken import decide

STATES = ("written", "running", "asking", "handed", "done", "failed", "cancelled")
LIVE = ("written", "running", "asking", "handed")
JUDGED_MAX = 2  # so many of the newest nearly the same ones are asked about (put)
MOVES = {"written": {"running"}, "running": {"running", "asking", "handed", "done", "failed"}, "handed": {"running", "asking", "done", "failed"}}  # a token's
# T4: a handed errand may ask too (what the one it was handed to asks back). The owner's answer puts it back as handed (はい) or ends
# it (中止), marked `back`: the worker is woken (watch.py) to pass the answer on, and takes it (POST the same state, no claim) first.
NEWS = ("done", "failed", "asking", "handed")  # told at a pause of the conversation
STALE_S = 1800  # running and not heard of for this long: whoever took it is gone
TRIES = 3  # taken this many times and never finished: given up
KEEP = 200
SAY_S = 90  # what the back stage has to say about an errand (its second bubble) is said within this, or not at all: later it is out of place
PENDING_S = 180  # 「進めておこうか？」 waits this long for its answer, and what was taken on at once can be taken back by a word
WORKER_S = 180  # someone with the scope asked for errands this lately: they do move


def written(t, worker):
    """After the yes to 「進めておこうか？」."""
    return "うん、用意を進めておくね。最後は画面で確かめてもらうから、そのとき知らせるね。" if worker else "うん、書き留めておくね。今は進める係が止まってるから、動いたら始めるね。"


def confirmed(p, worker):
    """After the yes to the back stage's 「〇〇のことだよね？」."""
    return "うん、じゃあ調べてくるね。" if worker else "うん、書き留めておくね。今は進める係が止まってるから、動いたら始めるね。"


SCREEN_ONLY = "これは声では決められないんだ。画面の「はい」か「中止」を押してね。"
VOICE_YES = "分かった、そのまま進めてもらうね。終わったら知らせるね。"
VOICE_NO = "分かった、やめておくね。"


def light(t):
    """Is what it asks light (ask.kind light, T5): answered by a spoken yes or no once told."""
    return (t.get("ask") or {}).get("kind") == "light"


def ask_text(t):
    return (t.get("ask") or {}).get("text", "").strip().rstrip("。")


def news_line(t, now=None, asked_of=None):
    """asked_of: the name of the character it was asked of, when another one tells it (「ソラに頼んでた〇〇、終わったって。」);
    None: the one telling is the one it was asked of."""
    what, res = t["text"], (t.get("summary") or "").strip()
    if asked_of:
        head = f"{asked_of}に頼んでた「{what}」"
        if t["state"] == "asking":
            if light(t):
                return f"{head}だけど、確かめたいことがあるんだって。「{ask_text(t)}」、進めていい？"
            return f"{head}だけど、画面で確かめてほしいことがあるんだって。「はい」か「中止」を押してね。"
        if t["state"] == "handed":
            return f"{head}だけど、{res or '別の担当に渡したって。'}"
        if t["state"] == "failed":
            return f"{head}だけど、うまくいかなかったみたい。{res}"
        return f"{head}、終わったって。{res}" + ("" if res else "くわしくは一覧を見てね。")
    created = t.get("created")
    late = created is not None and ((now if now is not None else time.time()) - created) >= NEWS_LATE_S
    if t["state"] == "asking":
        head = f"そうだ、頼まれてた「{what}」だけど、" if late else f"さっきの「{what}」だけど、"
        if light(t):
            return f"{head}確かめたいことがあるんだ。「{ask_text(t)}」、進めていい？"
        return f"{head}画面で確かめてほしいことがあるんだ。「はい」か「中止」を押してね。"
    if t["state"] == "handed":
        head = f"そうだ、頼まれてた「{what}」だけど、" if late else f"さっきの「{what}」だけど、"
        return f"{head}{res or '別の担当に渡したよ。'}"
    if t["state"] == "failed":
        head = f"そうだ、頼まれてた「{what}」だけど、" if late else f"ごめんね、さっきの「{what}」だけど、"
        return f"{head}うまくいかなかったみたい。{res}"
    if late:
        return f"そうだ、頼まれてた「{what}」、終わったよ。{res}" + ("" if res else "くわしくは一覧を見てね。")
    return f"さっきの「{what}」、終わったよ。{res}" + ("" if res else "くわしくは一覧を見てね。")


LABEL = {"written": "書き留めた", "running": "進行中", "asking": "確かめ待ち", "handed": "渡した", "done": "終わった", "failed": "うまくいかなかった", "cancelled": "取りやめ"}
ASK_NOTE = "今は確かめるところまでです。「はい」でも、送る・買うなどは自動では行いません。"


def origin_of(t):
    """The id of the character it was asked of, or None (not known: shown in the activity only)."""
    return (t.get("origin") or {}).get("character") or None


def public(t, names=None):
    """An errand as the API gives it: without the claim, with what a screen shows (a screen decides nothing itself).
    names: {character id: name}: asked_of and told_name, the names of who it was asked of and who told it."""
    v = {k: x for k, x in t.items() if k != "claim"}
    v.update(label=LABEL[t["state"]], live=t["state"] in LIVE)
    if names is not None:
        v.update(asked_of=names.get(origin_of(t)) if origin_of(t) else None, told_name=names.get(t.get("told_by")) if t.get("told_by") else None)
    if t["state"] == "asking":
        v["ask"] = {**t["ask"], "note": ASK_NOTE}
    v["files"] = [{**f, "url": f"errands/{t['id']}/files/{f['n']}"} for f in t.get("files") or []]
    return v


class Errands(ErrandFiles):
    """<data>/companion/shared/errands.json (600): [{id, text, heard, context, origin, state, summary, result, by, claim, tries, ask,
    created, updated, told, told_at, told_by}] (context: the talk just before it, short: what 「それ」 or 「ニュース」 meant;
    origin: {character, turn, voice}, the line it was asked in; told_by: the character that told its news).
    The errands are the house's, the same whoever is talked with; the talk that asked for one is the character's:
    its context goes to no other character's model, and what is waiting for a
    yes or may be taken back by a word belongs to the conversation it was said in (forget_talk)."""

    def __init__(self, d, words=None):
        self.path = os.path.join(d, "errands.json")
        # {the notes' own wording: the house's}: how this house says what the notes say of who does the errands (the setting errand_words)
        self.words = sorted((words or {}).items(), key=lambda kv: -len(kv[0]))
        self.lock = threading.RLock()  # moved() reads how they stand while one is written
        self._pending = None  # asked about, waits for a yes: {text, heard, reply, t, read: Event, lines}
        self._taken = None  # taken on at once: the same, with the errand's id once it is written down (put)
        self.asked = False  # the model's last reply asked 「進めておこうか？」
        self.dropped = ""
        self.worker_at = 0.0
        self.wanted = False  # the line just heard asks for something by its own words (errand_rules.wanted)
        self.short = False  # the back stage says again what was taken on (the setting rewrite): the reply takes it on in a few words
        self.can = KINDS  # what the house's worker does (the settings worker and worker_can); () when there is none
        self.results = RESULTS  # where its results are seen, as the notes say it (worker_results)
        self.followups = []  # what the back stage has to say about an errand, at the next pause: [{id, state: "say", text, task, t, offer}]
        self.me = None  # the character talked with now (the companion sets it)
        self.names = {}  # {character id: name}
        self.moved = lambda: None  # called when an errand was written, moved or ended: what waiting() says may be another (session)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.items = json.load(f)
        except (OSError, ValueError):
            self.items = []
        self._sweep_files()

    @property
    def pending(self):
        p = self._pending
        return p if p and time.time() - p["t"] < PENDING_S else None

    @pending.setter
    def pending(self, v):
        self._pending = v

    def _save(self):
        fd = os.open(self.path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)
        os.replace(self.path + ".tmp", self.path)
        self.moved()

    def accept(self, wait=3):
        p, self._pending = self._pending, None
        if p.get("read"):
            p["read"].wait(wait)  # its wording is still being read
        with self.lock:
            return self._add(p)

    def _add(self, p):
        now = time.time()
        t = {"id": uuid.uuid4().hex[:8], "text": p["text"], "heard": p["heard"], "state": "written", "summary": "", "result": "",
             "by": "", "created": now, "updated": now, "told": False, "context": p.get("context") or "", "origin": dict(p.get("origin") or {})}
        self.items = (self.items + [t])[-KEEP:]
        self._save()
        self._sweep_files()  # the files of the errands no longer kept
        return dict(t)

    def forget_talk(self):
        """Another character is talked with now: what the last one asked about (「進めておこうか？」) waits for no yes from
        this one, and what it just took on is not this one's to take back by a word. Written errands stay as they are."""
        self._pending, self._taken, self.asked, self.dropped = None, None, False, ""
        self.followups = []

    def say(self, text, p=None, ask=False):
        """What to say about the errand `p` at the next pause (the second bubble), as one more item of the news. ask: it is the
        back stage's question (「〇〇のことだよね？」): `p` waits for a yes from now on, and is not written down before.
        p None: about nothing taken on (「何を調べようか？」)."""
        p = {"text": ""} if p is None else p
        with self.lock:
            if p.get("off"):
                return
            if ask:
                if self._taken is p:
                    self._taken = None
                p.update(t=time.time(), lines=0, confirm=True)
                self._pending = p
            self.followups = [f for f in self.followups if time.time() - f["t"] < SAY_S] + [
                {"id": "say-" + uuid.uuid4().hex[:6], "state": "say", "text": text, "task": p["text"], "t": time.time(), "offer": p, "ask": ask}]

    def drop(self, p):
        """What was taken on at once is not an errand after all (the back stage found nothing to look up): nothing is written."""
        with self.lock:
            p["off"] = True
            if self._taken is p:
                self._taken = None

    def _said(self):
        """The followups still to say (not too old, and their errand not taken back)."""
        now = time.time()
        return [f for f in self.followups if now - f["t"] < SAY_S and not f["offer"].get("off")]

    def backfill(self, guess, told_guess=None):
        """Errands written before they had an origin (before 0.3.10): the character it was asked of, guessed from when it
        was written (guess(created) -> a character id or None), and the one that told it (told_guess(told_at), else the
        one it was asked of). Done once: what has an origin is left as it is. Returns how many were given one."""
        with self.lock:
            n = 0
            for t in self.items:
                if "origin" in t:
                    continue
                who = guess(t.get("created"))
                t["origin"] = {"character": who, "guessed": True}
                if t.get("told") and not t.get("told_by"):
                    t["told_by"] = (told_guess(t["told_at"]) if told_guess and t.get("told_at") else None) or who
                n += 1
            if n:
                self._save()
            return n

    @property
    def taken(self):
        p = self._taken
        return p if p and not p.get("off") and time.time() - p["t"] < PENDING_S else None

    def put(self, p, judge=None):
        """Write down what was taken on at once (its wording is there now), unless it was taken back meanwhile or it is a live
        one said again (same_errand). judge(old, new) -> bool: asked, outside the lock, when the words alone do not tell; without
        it, or when it does not know, both stay (one told twice is better than one lost)."""
        def live(t):
            return t["state"] in LIVE and (t["text"] == p["text"] or time.time() - t["created"] < ALIKE_S)
        with self.lock:
            unsure = [(t["id"], t["text"]) for t in reversed(self.items) if live(t) and same_errand(t["text"], p["text"]) is None]
            if judge is None or p.get("off") or any(live(t) and same_errand(t["text"], p["text"]) for t in self.items):
                unsure = []
        judged = next((i for i, text in unsure[:JUDGED_MAX] if judge(text, p["text"])), None)
        with self.lock:
            if p.get("off"):
                return
            same = next((t for t in self.items if live(t) and (t["id"] == judged or same_errand(t["text"], p["text"]))), None)
            p["id"] = (same or self._add(p))["id"]

    def take_back(self):
        """What was just taken on is not wanted (any more): its text, or None when it is too late for that."""
        p = self.taken
        if not p:
            return None
        with self.lock:
            t = next((x for x in self.items if x["id"] == p.get("id")), None)
            if p.get("id") and (not t or t["state"] not in ("written", "running", "asking")):
                return None
            p["off"] = True
            if t:
                t.update(state="cancelled", updated=time.time(), claim="")
                self._save()
            return p["text"]

    def unsay(self, line):
        """The line was only half of what was said: what came of it goes, the whole line is answered now."""
        if self._pending and self._pending["heard"] == line:
            self._pending = None
        if self._taken and self._taken["heard"] == line:
            self.take_back()

    def takes_back(self, line):
        p = self.taken
        return bool(p and is_take_back(line, p["lines"]))

    def answers(self, line):
        """A fixed reply follows (nothing to be said while it is thought about)."""
        return bool(self.pending or ALARM.search(line) or self.takes_back(line))

    def reply(self, line):
        """The fixed reply to the answer to 「進めておこうか？」, to a word that takes back what was taken on, and to an alarm; else None (the model answers)."""
        self.dropped = ""
        if r := self.screen_only(line):
            return r
        if (p := self.pending) and p.get("confirm") and not p.get("asked_at"):
            p = None  # the back stage's question has not been said yet: a yes now is to something else
        if p:
            a = answer_of(line)
            if a == "yes":
                return (confirmed if p.get("confirm") else written)(self.accept(), self.worker_near())
            if a == "no" and p.get("confirm") and len(plain(line)) > 10:  # 「違う、〇〇のほうだよ」: the model goes on with what is meant
                self._pending, self.followups = None, [f for f in self.followups if f["offer"] is not p]
                return None
            if a == "no":
                self._pending, self.followups = None, [f for f in self.followups if f["offer"] is not p]
                return "わかった、やめておくね。"
            p["lines"] = p.get("lines", 0) + 1
            if p["lines"] >= 2:  # a question about it may come between (「どこに残るの？」), not more
                self._pending = None
                if p.get("confirm") and p.get("go"):  # she had said 「やっておくね」, and nobody said it was another one: it is written
                    self.put(p)
        elif self.taken:
            if self.takes_back(line):
                what = self.take_back()
                if not what:
                    return "ごめん、それはもう先に進んじゃってるんだ。頼みごとの一覧で見てみてね。"
                if len(plain(line)) <= 14 or not (REQUEST.search(line) or "じゃな" in line):
                    return "わかった、さっきの頼みごとは取りやめるね。"
                self.dropped = what  # 「違う、水曜じゃなくて木曜」: the model goes on with what is meant
            elif THANKS.match(plain(line)) and not self._taken["lines"]:  # the model, asked again, made up a result (2026-12-16)
                self._taken["lines"] += 1
                return "うん、任せてね。"
            else:
                self._taken["lines"] += 1
        return NO_ALARM if ALARM.search(line) else None

    def list(self, state=None):
        with self.lock:
            self._drop_stale()
            return [public(t, self.names) for t in reversed(self.items) if not state or t["state"] == state]

    def note(self, text, last_reply=""):
        """What the model should know with this line: how to take it, when it asks for something, and all of the newest errands, when it asks
        about them. How the ones under way stand is waiting(), which stands before it (read ahead: session.prime)."""
        self.wanted = wanted(text, last_reply) and self.can_take(text)
        out, with_status = classify_note(
            text, last_reply, worker_near=self.worker_near(), asked=self.asked,
            has_taken=bool(self.taken), dropped=self.dropped, short=self.short, can=self.can,
        )
        return self._words(out + (self._all() if with_status and ASKS_HOW.search(text or "") else ""))

    def _words(self, out):
        if self.results != RESULTS:
            out = out.replace(RESULTS, self.results)
        for a, b in self.words:
            out = out.replace(a, b)
        return out

    def waiting(self, text=""):
        """The errands still under way (not only the one just taken on: 「調べられた？」 may come any time), for every line but one that
        asks about them (note says all of it then); "" when there are none. The same words whatever the line is, so that they are
        read ahead: read with the line, they made the first word 1.1 s later as long as an errand was under way (2026-12-24)."""
        if text and ASKS_HOW.search(text):
            return ""
        with self.lock:
            live = [t for t in reversed(self.items) if t["state"] in LIVE][:3]
        return self._words(NOTE_WAIT.format("、".join(f"「{t['text']}」（{self._whose(t, '、')}{self._ja()[t['state']]}）" for t in live))) if live else ""

    def _ja(self):
        return {**STATE_JA, **({"written": "引き受けて、もうすぐ始まる"} if self.worker_near() else {})}

    def _all(self):
        with self.lock:
            ts = [t for t in reversed(self.items) if t["state"] != "cancelled"][:4]
        ja = self._ja()
        live = any(t["state"] in LIVE for t in ts)
        return "（頼みごと: " + ("、".join(f"「{t['text']}」{self._whose(t, '', '（', '）')}は{ja[t['state']]}" + (f"（{t['summary'][:60]}）" if t["summary"] else "") for t in ts)
                             or "まだ何も書き留めていない") + ("。まだ終わっていないものは、終わっていないと言い、「調べてきたよ」と言ったり結果を作ったりしない" if live else "") + "。この一覧にないことは調べていない。調べていないことを「調べた」と言わず、結果にないことは作らない）"

    def _whose(self, t, end="", a="", b=""):
        """「ソラに頼んだもの」 for what was asked of another character (its title and state are for everyone; the talk it came from is not)."""
        o = origin_of(t)
        return f"{a}{self.names[o]}に頼んだもの{end}{b}" if o and self.me and o != self.me and self.names.get(o) else ""

    def offered(self, line, messages, forced=False):
        """What the model's reply did with the line (errand_taken.decide, the one place that says so): took something on (it goes to
        `taken`, and put writes it down once its wording is read), or asked whether to (`pending`: a yes writes it down). Returns
        that, or None. `text` is the line itself until `read` is set (companion.errand_offered)."""
        self.asked = False
        if len(messages) < 2 or messages[-1]["role"] != "assistant" or messages[-2]["content"] != line:
            return None
        reply = messages[-1]["content"]
        live_taken = bool(self.taken and not (self.taken.get("id") and next((x["state"] not in LIVE for x in self.items if x["id"] == self.taken["id"]), False)))
        kind = decide(line, reply, live_taken=live_taken, pending=bool(self.pending))
        if not kind and forced and self.wanted and not live_taken:  # the line asked for it, though the reply asked back what: the back stage reads what it is about
            kind = "forced"
        if not kind:
            return None
        q = re.sub(r"[\s。]+$", "", line)[-60:]
        p = {"text": f"「{q}」に応える", "heard": line, "reply": reply, "t": time.time(), "read": threading.Event(), "lines": 0, "go": kind != "ask", "forced": kind == "forced",
             "maybe": kind == "maybe", "before": messages[-6:-2], "context": context_of(messages[-6:-2]), "talk": messages[-14:-2]}
        if kind == "ask":
            self._pending, self.asked = p, True
        else:
            self._pending, self._taken = None, p
        return p

    def can_take(self, text):
        """The house's worker does what this line asks for (or the line asks for none of the KINDS: an answer, a yes)."""
        if not self.can:
            return False
        k = kind_of(text)
        return k is None or k in self.can

    def worker_near(self):
        return time.time() - self.worker_at < WORKER_S

    def _find(self, tid):
        t = next((x for x in self.items if x["id"] == tid), None)
        if not t:
            raise KeyError(tid)
        return t

    def _drop_stale(self):
        """Taken and not heard of for STALE_S (the worker died): back on the list, or given up after TRIES."""
        now, changed = time.time(), False
        for t in self.items:
            if t["state"] == "running" and now - t["updated"] >= STALE_S:
                over = t.get("tries", 1) >= TRIES
                t.update(state="failed" if over else "written", updated=now, claim="", told=False)
                if over:
                    t["summary"] = "途中で何度か止まってしまって、最後まで進められなかったんだ。"
                changed = True
        if changed:
            self._save()

    def update(self, tid, state, summary, result, by, claim=None, owner=False, ask=None, ask_kind=None):
        """Write back. Returns the errand, with its claim when it was just taken; KeyError (no such id), ValueError
        (that change is not possible). owner: the owner's page, which needs no claim. An answer that came back to a handed
        errand (`back`) is taken as an errand is: its state again, without a claim (handed: a claim to go on with). ask_kind:
        light (T5: what can be undone; a spoken yes or no answers it once told) or heavy (the default: the page only)."""
        with self.lock:
            t = self._find(tid)
            if t.get("back") and state == t["state"] and not owner and not claim:
                del t["back"]
                t.update(updated=time.time(), by=by, **({"claim": secrets.token_hex(4)} if state == "handed" else {}))
                self._save()
                return {**public(t), **({"claim": t["claim"]} if state == "handed" else {})}
            if state not in (("running", "done", "failed", "cancelled") if owner and t["state"] in LIVE else MOVES.get(t["state"], ())):
                raise ValueError(f"{t['state']} -> {state}")
            taken = t["state"] == "written" and state == "running"
            if not taken and not owner and not (claim and secrets.compare_digest(claim.encode(), t.get("claim", "").encode())):
                raise ValueError("not yours: taken by another run")
            if state == "asking" and not (ask or "").strip():
                raise ValueError("asking needs the sentence to ask")
            now = time.time()
            if taken:
                t.update(claim=secrets.token_hex(4), tries=t.get("tries", 0) + 1, taken=now)
            if state == "asking":
                t["ask"] = {"id": secrets.token_hex(4), "text": ask.strip(), "asked": now, "answer": None, "kind": "light" if ask_kind == "light" else "heavy",
                            **({"from": "handed"} if t["state"] == "handed" else {})}
            if state in NEWS:
                t["told"] = False
            t.update(state=state, updated=now, by=by)
            if summary is not None:
                t["summary"] = summary
            if result is not None:
                t["result"] = result
            self._save()
            return {**public(t), **({"claim": t["claim"]} if taken else {})}

    def answer(self, tid, ask_id, yes, by=""):
        """The owner's answer to what is asked (the owner's page, or a client with the mark). Yes puts the errand back on the
        list, with the answer in `ask`, for the worker to go on from; no ends it. Asked of a handed errand (ask.from): back as
        handed, or ended, and marked `back`, for the worker to pass the answer on (the news was the ask: nothing more to tell)."""
        with self.lock:
            t = self._find(tid)
            if t["state"] != "asking" or t["ask"]["id"] != ask_id:
                raise ValueError("this is not being asked (any more)")
            now = time.time()
            t["ask"].update(answer="yes" if yes else "no", answered=now, **({"by": str(by)[:64]} if by else {}))
            if t["ask"].get("from") == "handed":
                t.update(state="handed" if yes else "cancelled", updated=now, claim="", back=True, told=True)
            else:
                t.update(state="written" if yes else "cancelled", updated=now, claim="", tries=0)
            self._save()
            return public(t)

    def news(self):
        """What is to be told at a pause: what the back stage has to say about an errand just taken on first (state "say"), then
        the errands' news (done, failed, asking, handed) nobody has heard yet."""
        if (p := self._pending) and p.get("confirm") and p.get("go") and time.time() - p["t"] >= PENDING_S:  # asked 「〇〇のことだよね？」, and no answer came
            self._pending = None
            self.put(p)  # she had said she would: written as she understood it
        with self.lock:
            return [{k: v for k, v in f.items() if k != "offer"} for f in self._said()] + [dict(t) for t in self.items if t["state"] in NEWS and not t["told"]]

    def screen_only(self, line):
        """The fixed reply when a yes or no is said to an ask told in the last PENDING_S (the newest told): a light one (T5) takes
        it as the owner's answer (a long no, 「違う、〇〇のほうだよ」, is no answer: the model goes on); any other waits for a
        press on the page, and the voice decides nothing. None: not an answer to an ask."""
        if self.pending or not (a := answer_of(line)):
            return None
        with self.lock:
            told = [t for t in self.items if t["state"] == "asking" and time.time() - t.get("told_at", 0) < PENDING_S]
        if not told:
            return None
        t = max(told, key=lambda t: t["told_at"])
        if not light(t):
            return SCREEN_ONLY
        if a == "no" and len(plain(line)) > 10:
            return None
        try:
            self.answer(t["id"], t["ask"]["id"], a == "yes", by="voice")
        except (KeyError, ValueError):  # answered on a page meanwhile
            return None
        return VOICE_YES if a == "yes" else VOICE_NO

    def told(self, tid, by=None):
        """by: the character that told it (its news is in that one's conversation)."""
        with self.lock:
            if tid.startswith("say-"):
                for f in self.followups:
                    if f["id"] == tid and f["ask"]:
                        f["offer"].update(asked_at=time.time(), t=time.time())  # from now on its yes is waited for
                self.followups = [f for f in self.followups if f["id"] != tid]
                return
            for t in self.items:
                if t["id"] == tid:
                    t.update(told=True, told_at=time.time(), **({"told_by": by} if by else {}))
            self._save()

    def remove(self, tid):
        with self.lock:
            n = len(self.items)
            self.items = [t for t in self.items if t["id"] != tid]
            if len(self.items) == n:
                raise KeyError(tid)
            self._save()
        self._drop_files(tid)
