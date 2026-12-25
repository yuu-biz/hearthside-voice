"""Conversation history, prompt assembly, and summary folding."""
import json
import os
import re
import time

VOICE_MARK = "（声）"
NOW_MARK = "（いま {now}）"
WEEK = "月火水木金土日"


def now_text(t=None):
    """12月15日 火曜日 16時40分"""
    d = time.localtime(t)
    return f"{d.tm_mon}月{d.tm_mday}日 {WEEK[d.tm_wday]}曜日 {d.tm_hour}時{d.tm_min}分"


VOICE_NOTE = """
# 声で話しているとき
- ユーザーの発言の頭の「（声）」は、マイクの声を機械で文字にしたしるし。「（いま …）」はそのときの日時、「（頼みごと: …）」は頼みごとの進み具合。どれも声に出された言葉ではなく、返事には書かない。
- 文字には聞き違いが混ざる（同じ音や近い音の別の言葉、数、単位）。話の流れに合う言葉に心の中で置きかえて、言いたかったほうに答える。直したことは言わない。
- 言葉が並ぶだけで意味が通らないときは、想像で話を作らず、「ごめん、もう一回言って？」「〇〇って言った？」と短く聞き返すだけにする。
- 自分の返事の終わりの「（ここでユーザーが話し始めたので…）」は、ユーザーの声が聞こえて、そこで話すのをやめたしるし。「言えなかった続き」は、まだユーザーに聞こえていない。ユーザーが戻ってきたり、先をうながしたりしたら、「うん、それでね、」のように受けて、その続きから話す。割り込みのことを聞かれたら、声が聞こえて途中でやめたと答える。ほかのことを言われたら、続きにはこだわらず、言われたことに答える。"""

KEPT = "kept"  # <character>/kept/<time>/: a record put aside (History.clear), with its KEPT_META
KEPT_META = "kept.json"
KEPT_RE = re.compile(r"^[0-9]{8}-[0-9]{6}(?:-[0-9]{1,4})?$")

CUT_MARK ="……（ここでユーザーが話し始めたので、続きは言っていない）"
CUT_REST = "……（ここでユーザーが話し始めたので、話すのをやめた。言えなかった続き: {rest}）"  # known, for 「続けて」


def estimate_tokens(text):
    """Rough token count for Japanese chat text on Gemma 4 (about 1.3 characters a token); used only when the server
    has not told us yet."""
    return int(len(text) / 1.3) + 1


def renamed(character, text):
    """What was said when the companion had another name (former_names), as it is told to the model now: with the name of
    today, or it goes on calling itself by the old one. The files keep what was said."""
    for old in character.get("former_names") or []:
        text = text.replace(old, character["name"])
    return text


def cut_mark(m):
    return CUT_REST.format(rest=m["rest"]) if m.get("rest") else CUT_MARK


class History:
    """state.json: {summary, messages: [{role, content, t}], context_tokens, turns, folded}; log.jsonl: every message
    (and every summary) in order. Both mode 600 in a 700 folder."""

    def __init__(self, base, char_id):
        self.dir = os.path.join(base, "companion", char_id)
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(self.dir, "audio"), mode=0o700, exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        self.log_path = os.path.join(self.dir, "log.jsonl")
        self.state = self._read()

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.setdefault("summary", "")
        d.setdefault("messages", [])
        d.setdefault("context_tokens", 0)
        d.setdefault("turns", 0)
        d.setdefault("folded", 0)
        return d

    def save(self):
        fd = os.open(self.path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)

    def log(self, rec):
        fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    slots = {}  # the house's slots of the text ([[errands]]: character_files.HOUSE_SLOTS), set by the session

    def system_prompt(self, character):
        s = re.sub(r"\[\[(\w+)\]\]", lambda m: self.slots.get(m.group(1), ""), character["system"]).rstrip()
        s = re.sub(r"\n{3,}", "\n\n", s)
        if self.state["summary"]:
            s += ("\n\n# これまでの会話のメモ（前の会話の要約。ユーザーには見せない。覚えていることとして自然に使う）\n"
                  + renamed(character, self.state["summary"].strip()))
        return s

    def messages(self, character, user_text=None, voice=False, now=None, note="", ms=None):
        """ms: these instead of the conversation's own (ahead). now: the time (now_text) to tell with the newest line; note: more of that kind (how the errands stand).
        Neither is kept in the older ones.
        The request's messages. The voice note is always in the system prompt and the turns that came from the
        microphone carry VOICE_MARK, so that the beginning of the prompt stays the same between typed and spoken
        turns (llama-server's prompt cache; switching the note on and off cost 3.8 s to the first token)."""
        m = [{"role": "system", "content": self.system_prompt(character) + "\n" + character.get("voice_note", VOICE_NOTE).rstrip()}]
        m += [{"role": x["role"], "content": (VOICE_MARK if x.get("voice") else "") + renamed(character, x["content"] + (cut_mark(x) if x.get("cut") else ""))}
              for x in (self.state["messages"] if ms is None else ms)]
        if user_text is not None:
            m.append({"role": "user", "content": (VOICE_MARK if voice else "") + (NOW_MARK.format(now=now) if now else "") + note + user_text})
        return m

    def estimate(self, character, user_text=""):
        return sum(estimate_tokens(x["content"]) + 4 for x in self.messages(character, user_text))

    def after_fold(self, character, n_messages, summary_chars, now=None):
        """About how many tokens the conversation would be after folding its oldest n_messages into a summary of
        summary_chars characters (at most). now: what the server counted for it now (the estimate is scaled to that)."""
        est = self.estimate(character)
        gone = sum(estimate_tokens(x["content"]) + 4 for x in self.state["messages"][:n_messages]) + estimate_tokens(self.state["summary"])
        after = est - gone + estimate_tokens("あ" * summary_chars)
        return int(after * (now / est if now and est else 1))

    def add_turn(self, user_text, reply, stats, voice=False, hidden=False):
        """hidden: the user's side is a note for the model (news of an errand), not something said: not shown."""
        now = time.time()
        self.state["turns"] += 1
        n = self.state["turns"]
        self.state["messages"] += [{"role": "user", "content": user_text, "t": now, **({"voice": True} if voice else {})},
                                   {"role": "assistant", "content": reply, "t": now}]
        if stats.get("prompt_tokens") and stats.get("completion_tokens"):
            self.state["context_tokens"] = stats["prompt_tokens"] + stats["completion_tokens"]
        self.save()
        self.log({"t": now, "turn": n, "role": "user", "content": user_text, **({"hidden": True} if hidden else {}), **({"voice": True} if voice else {})})
        self.log({"t": now, "turn": n, "role": "assistant", "content": reply, "stats": stats})
        return n

    def cut_last(self, spoken):
        """The last reply was read aloud only up to the sentences in spoken (the sentence events' texts, the last of
        them perhaps cut short): keep that much of it, marked (CUT_MARK), so the model knows what was not said.
        Nothing changes when the last message is not the reply these sentences came from. Returns True when cut."""
        cut = self.cut(self.state["messages"], spoken)
        if cut:
            self.save()
            self.log({"t": time.time(), "turn": self.state["turns"], "role": "assistant", "cut_at": cut[0], "of": cut[1]})
        return bool(cut)

    @staticmethod
    def cut(ms, spoken):
        """cut_last on a list of messages: (length kept, length before) or None."""
        if not ms or ms[-1]["role"] != "assistant" or ms[-1].get("cut"):
            return None
        content, pos = ms[-1]["content"], 0
        for x in spoken:
            x = (x or "").strip()
            if not x:
                continue
            k = content.find(x, pos)
            if k < 0 or (pos == 0 and k > 0 and content[:k].strip()):
                if pos == 0:
                    return None  # not this reply
                break
            pos = k + len(x)
        if content[pos:].strip() == "":
            return None  # all of it was read
        rest = " ".join(content[pos:].split())
        ms[-1]["content"], ms[-1]["cut"] = content[:pos].rstrip(), True
        ms[-1]["rest"] = rest[:200]
        return pos, len(content)

    def take_back(self, user_text):
        """The user went on speaking before the reply to user_text was heard: that exchange leaves the conversation (the
        line comes again, whole). Nothing when the last exchange is not that one. Returns True when taken back."""
        ms = self.state["messages"]
        if len(ms) < 2 or ms[-1]["role"] != "assistant" or ms[-2]["role"] != "user" or ms[-2]["content"] != user_text:
            return False
        del ms[-2:]
        self.save()
        self.log({"t": time.time(), "turn": self.state["turns"], "role": "taken_back"})
        return True

    def foldable(self, keep_turns):
        """The oldest messages that can go into the summary (all but the newest keep_turns turns)."""
        keep = 2 * keep_turns
        return self.state["messages"][:-keep] if len(self.state["messages"]) > keep else []

    def fold(self, n_messages, summary, context_tokens=None):
        self.state["messages"] = self.state["messages"][n_messages:]
        self.state["summary"] = summary.strip()
        self.state["folded"] += n_messages
        self.state["context_tokens"] = context_tokens or 0
        self.save()
        self.log({"t": time.time(), "role": "summary", "content": self.state["summary"], "folded_messages": n_messages})

    def reset(self):
        """A new conversation: state.json is kept as state-<time>.json; log.jsonl keeps going (a reset line marks it)."""
        if os.path.exists(self.path):
            os.replace(self.path, os.path.join(self.dir, f"state-{time.strftime('%Y%m%d-%H%M%S')}.json"))
        self.log({"t": time.time(), "role": "reset"})
        self.state = self._read()
        self.save()

    # ----- the record put aside (a client's 「会話の記録をリセット」) and brought back -----

    def _counts(self):
        """{turns, first, last} of log.jsonl as the record shows it (the lines said, not the notes for the model)."""
        n, first, last = 0, None, None
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    t = r.get("t")
                    if isinstance(t, (int, float)):
                        first = t if first is None else first
                        last = t
                    if r.get("role") == "user" and not r.get("hidden"):
                        n += 1
        except OSError:
            pass
        return {"turns": n, "first": first, "last": last}

    def _kept_dir(self, kid=None):
        base = os.path.join(self.dir, KEPT)
        return os.path.join(base, kid) if kid else base

    def clear(self, now=None):
        """The record put aside, not deleted: state.json (the turns and the summary the model reads) and log.jsonl (what the
        screen shows) move to kept/<time>/, and the conversation starts empty, on the screen and for the model. The character's
        own files (SOUL.md, MEMORY.md) and the errands are elsewhere and stay. -> the kept one's id, or None when there was
        nothing to put aside."""
        have = [p for p in (self.path, self.log_path) if os.path.exists(p)]
        if not have or (not self.state["messages"] and not self.state["summary"] and not self._counts()["last"]):
            for p in have:  # an empty conversation: nothing worth keeping
                os.unlink(p)
            self.state = self._read()
            self.save()
            return None
        now = time.time() if now is None else now
        meta = {"t": now, **self._counts(), "summary": bool(self.state["summary"])}
        os.makedirs(self._kept_dir(), mode=0o700, exist_ok=True)
        kid = base = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        k = 1
        while True:
            try:
                os.mkdir(self._kept_dir(kid), 0o700)
                break
            except FileExistsError:
                k += 1
                kid = f"{base}-{k}"
        for p in have:
            os.replace(p, os.path.join(self._kept_dir(kid), os.path.basename(p)))
        fd = os.open(os.path.join(self._kept_dir(kid), KEPT_META), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        self.state = self._read()
        self.save()
        return kid

    def kept(self):
        """The records put aside, newest first: [{id, t (when), turns, first, last, summary}]."""
        out = []
        try:
            names = os.listdir(self._kept_dir())
        except OSError:
            return out
        for kid in names:
            if not KEPT_RE.match(kid):
                continue
            try:
                with open(os.path.join(self._kept_dir(kid), KEPT_META), encoding="utf-8") as f:
                    meta = json.load(f)
            except (OSError, ValueError):
                continue
            out.append({"id": kid, "t": meta.get("t"), "turns": meta.get("turns", 0), "first": meta.get("first"),
                        "last": meta.get("last"), "summary": bool(meta.get("summary"))})
        out.sort(key=lambda x: (x["t"] or 0, x["id"]), reverse=True)
        return out

    def restore(self, kid, now=None):
        """A record put aside comes back as the conversation; the one of now is put aside in its place (nothing is lost
        either way). -> {"restored": kid, "kept": the id the one of now was put aside as, or None}. KeyError: no such one."""
        if not KEPT_RE.match(kid or "") or not os.path.isfile(os.path.join(self._kept_dir(kid), KEPT_META)):
            raise KeyError(kid)
        src = self._kept_dir(kid)
        now_kept = self.clear(now)
        for name in (os.path.basename(self.path), os.path.basename(self.log_path)):
            p = os.path.join(src, name)
            if os.path.exists(p):
                os.replace(p, os.path.join(self.dir, name))
            elif name == os.path.basename(self.path):
                os.unlink(self.path)  # the empty one clear() wrote: what comes back had none
        os.unlink(os.path.join(src, KEPT_META))
        try:
            os.rmdir(src)
        except OSError:
            pass  # something else in it: left as it is
        self.state = self._read()
        return {"restored": kid, "kept": now_kept}

    def tail(self, n=60):
        """The last n log lines since the last reset, for the page."""
        out = []
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("role") == "reset":
                        out = []
                    elif r.get("role") == "taken_back":
                        out = [x for x in out if x.get("turn") != r["turn"] or x.get("role") == "summary"]
                    elif r.get("role") == "user" and r.get("hidden"):
                        continue
                    else:
                        out.append(r)
        except OSError:
            pass
        return out[-n:]

    def record(self, before=None, limit=40, tail_bytes=8 << 20):
        """The conversation as it was said, for a page that looks back: the exchanges of log.jsonl, newest first,
        `limit` of those before `before` (an epoch), and whether more are left. Each: {turn, t, user, voice (None when not logged), hidden
        (a note for the model: news of an errand), reply, fixed (an answer by rule), cut (stopped while read), first_audio_s, total_s}.
        A new conversation (reset) is a mark: {"reset": t}. What was taken back is not there. Reads the end of the file only."""
        try:
            with open(self.log_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - tail_bytes))
                raw = f.read().decode("utf-8", "replace")
            lines = raw.split("\n")[1 if size > tail_bytes else 0:]  # the first line of a cut is half
        except OSError:
            return {"turns": [], "more": False}
        items, by = [], {}
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            role, n = r.get("role"), r.get("turn")
            if role == "reset":
                items.append({"reset": r.get("t")})
                by = {}
            elif role == "taken_back":
                items = [x for x in items if x.get("turn") != n]
                by.pop(n, None)
            elif role == "user" and n is not None:
                by[n] = {"turn": n, "t": r.get("t"), "user": r.get("content") or "", "voice": r.get("voice"), "hidden": bool(r.get("hidden")), "reply": None}
                items.append(by[n])
            elif role == "assistant" and n in by:
                x = by[n]
                if r.get("cut_at") is not None:
                    x["cut"] = True
                else:
                    st = r.get("stats") or {}
                    x.update(reply=r.get("content") or "", fixed=bool(st.get("fixed")), first_audio_s=st.get("first_audio_s"), total_s=st.get("total_s"), voice_name=st.get("voice"))
        items.reverse()
        if before is not None:
            when = lambda x: x.get("t") if "turn" in x else x.get("reset")  # noqa: E731
            items = [x for x in items if when(x) is not None and when(x) < before]
        return {"turns": items[:limit], "more": len(items) > limit}


SUMMARY_PROMPT = """あなたは会話の記録係です。下の「これまでのメモ」と「会話の古い部分」を合わせて、新しいメモを書いてください。
- このメモは、{name}（AI のコンパニオン）が、あとで会話を続けるときに思い出すためのもの。
- ユーザーについての事実（名前・呼び名、家族、友だちや同僚の名前、ペット、好きなもの・苦手なもの、アレルギー、仕事、予定、約束、体調、最近の出来事）は、固有名詞と数字をそのまま残す。
- {name}が約束したこと、話題にして途中のことも残す。
- 古くて今後に関係しない雑談は短くまとめるか省く。
- 日本語で、短い箇条書き（「- 」で始める）にする。全体で {max_chars} 字以内。前置きや結びは書かない。

# これまでのメモ
{summary}

# 会話の古い部分
{dialogue}
"""


def summary_request(character, history, msgs, max_chars):
    name = character["name"]
    lines = [f"{'ユーザー' if m['role'] == 'user' else name}: {renamed(character, m['content'])}" for m in msgs]
    text = SUMMARY_PROMPT.format(name=name, max_chars=max_chars, summary=renamed(character, history.state["summary"]) or "（まだない）", dialogue="\n".join(lines))
    return [{"role": "user", "content": text}]


def clean_summary(text, max_chars):
    t = re.sub(r"^```\w*|```$", "", text.strip(), flags=re.M).strip()
    lines = [ln.rstrip() for ln in t.splitlines() if ln.strip()]
    out, n = [], 0
    for ln in lines:
        if n + len(ln) > max_chars * 1.25:
            break
        out.append(ln)
        n += len(ln) + 1
    return "\n".join(out)
