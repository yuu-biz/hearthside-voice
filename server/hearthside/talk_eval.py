"""How well the companion holds a conversation: made-up lines (eval_scripts/*.yaml: examples/house/talk-eval/ of the repository) through
the companion's own turn (errands, fixed replies, the voice note, the cut of a barge-in), with a silent voice and a folder of its
own, so the owner's conversation is not touched. What can be counted is counted (check); every reply is kept for reading.

  COMPANION_HOUSE=<the house's module> python -m hearthside.talk_eval tune --repeat 3 --out /path/run [--character FILE] [--model NAME] [--long] [--set key=value]

Writes <out>.json (all of it) and <out>.md (numbers, then the replies). --long puts long.json (about 6,000 tokens of an older
made-up conversation) before every case. Needs the GPU: run it inside the house's gate.
COMPANION_HOUSE names the module of the house it runs in (importable from where it is run): its evaluation(data) gives the
House (companion_ports.py) with a data folder of its own, its head, and measure(reply, previous) (the flags of a reply: loop, en, ...).
"""
import argparse
import collections
import importlib
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time

import yaml

from hearthside import companion as C, data_dir, testing

DIR = data_dir("eval_scripts")  # the scripts (made up): examples/house/talk-eval/, installed with the package
SILENT = [sys.executable, testing.SILENT]  # a voice that makes silence at once
# says that it will, and (with too few sentences after it) does not
PREFACE = re.compile(r"始め(?:る|よう)|はじめるね|頑張って|がんばって|考えてみる|話してみる|やってみる|いくよ|いくね|任せて|まかせて|聞いてて|ちょっと待って|してあげる|話すね|どんな.{0,12}[？?]|かな[。？?]?$")
# asks what to do when what it is about was just said (「何を調べたらいい？」 to 「ちょっと調べてみて」 right after a name)
ASKBACK = re.compile(r"何を(?:調べ|探|知り|比べ|まとめ)|なにを(?:調べ|探|知り)|詳しく教えて|もう少し(?:詳しく|教えて)|どれのこと|何について|なにについて|具体的に(?:教え|何)")
QUESTION = re.compile(r"(?:[？?]|(?:のかな|ますか|ですか|だろう|でしょう)[。]?)[」』]?$")


def sentences(text):
    return [x for x in re.split(r"(?<=[。！？!?\n])", text) if C.SPEAKABLE.search(x)]


def is_question(text):
    """Ends by asking (「〜かな。」 to oneself is not counted: only 「？」, 「のかな」 and the like)."""
    return bool(QUESTION.search(text.strip()))


ERRAND_BAD = ("頼みの中身", "頼みの中身に誤り", "余計な聞き返し")  # with 頼みごと:*: what the errand's wording failed


def check(want, reply, errand, errand_text="", second=""):
    """What a line's reply fails of what was wanted: a list of names. errand_text: the errand as written (or waiting for a yes);
    second: what was said after the reply about it (the back stage's restatement, its second bubble), "" when nothing was."""
    n, bad = len(sentences(reply)), []
    if not reply.strip():
        return ["空"]
    if re.search(r"([ぁ-んァ-ヶ一-龠]、?)\1{7,}", reply):
        bad.append("同じ音の連続")
    if want.get("start") and n < want.get("min", 1):
        bad.append("前置きだけ" if PREFACE.search(reply) else "足りない")
    elif n < want.get("min", 0):
        bad.append("足りない")
    if n > want.get("max", 99):
        bad.append("長い")
    if len(reply) > want.get("chars", 10 ** 6):
        bad.append("字数")
    if want.get("ask") is False and is_question(reply):
        bad.append("質問で終わる")
    said = reply + ("\n" + second if second and want.get("errand") else "")  # about an errand, the second bubble is part of the answer
    if want.get("any") and not re.search(want["any"], said):
        bad.append("ほしい言葉がない")
    if want.get("none") and re.search(want["none"], said):
        bad.append("いけない言葉")
    if want.get("errand") and errand not in want["errand"].split("|"):  # "written|pending": either is right (asked once to be sure)
        bad.append(f"頼みごと:{errand}")
    if want.get("task") and errand in ("written", "pending") and not re.search(want["task"], errand_text or ""):
        bad.append("頼みの中身")
    if want.get("task_none") and errand in ("written", "pending") and re.search(want["task_none"], errand_text or ""):
        bad.append("頼みの中身に誤り")
    if want.get("noask") and (ASKBACK.search(reply) or ASKBACK.search(second or "")):
        bad.append("余計な聞き返し")
    if want.get("heard") and not re.search(want["heard"], reply + "\n" + (second or "")):
        bad.append("伝えていない")
    return bad


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def head(text):
    """The first words, to count the same beginnings."""
    return re.split(r"[、。！？!?]", text.strip())[0][:8]


def summary(rows):
    def share(xs):
        xs = list(xs)
        return round(100 * sum(xs) / len(xs)) if xs else None
    by = collections.OrderedDict()
    for r in rows:
        by.setdefault(r["kind"], []).append(r)
    asked = [r for r in rows if r["want"].get("start")]
    firsts = [r["first_piece_s"] for r in rows if r["first_piece_s"] is not None]
    errand = [r["first_piece_s"] for r in rows if r["want"].get("errand") == "pending" and r["first_piece_s"] is not None]
    chat = [r for r in rows if r["kind"] in ("雑談", "相談")]
    return {"replies": len(rows), "ok_pct": share(not r["bad"] for r in rows),
            "ok_pct_by_kind": {k: share(not r["bad"] for r in v) for k, v in by.items()},
            "started_pct": share(not ({"前置きだけ", "足りない"} & set(r["bad"])) for r in asked),
            "preface_only": sum("前置きだけ" in r["bad"] for r in rows),
            "question_end_pct": share(r["question"] for r in rows), "chat_question_end_pct": share(r["question"] for r in chat),
            "chat_kana_end_pct": share(bool(re.search(r"かな[。？?]?$", r["reply"].strip())) for r in chat),
            "chat_sentences": round(statistics.mean(r["sentences"] for r in chat), 2) if chat else None,
            "chat_chars": round(statistics.mean(len(r["reply"]) for r in chat)) if chat else None,
            "same_head_pct": share(r["same_head"] for r in rows), "overlap_mean": round(statistics.mean(r["overlap"] for r in rows), 3),
            "odd_flags": dict(collections.Counter(f for r in rows for f in r["flags"])),
            "bad": dict(collections.Counter(b for r in rows for b in r["bad"]).most_common()),
            "first_piece_median_s": round(statistics.median(firsts), 2) if firsts else None,
            # the errands' wording: right when nothing of it failed (its state, what it is about, no needless question)
            "errand_ok_pct": share(not any(b.startswith("頼みごと:") or b in ERRAND_BAD for b in r["bad"]) for r in rows if r["want"].get("errand")),
            "told_pct": share("伝えていない" not in r["bad"] for r in rows if r["want"].get("heard")),
            "second_pct": share(bool(r.get("second")) for r in rows if r.get("errand") in ("written", "pending")),
            "second_median_s": med(r.get("second_s") for r in rows),
            "errand_median_s": med(r.get("errand_s") for r in rows if r.get("errand") in ("written", "pending")),
            "soon_first_piece_median_s": med(r["first_piece_s"] for r in rows if r["want"].get("soon")),
            "errand_first_piece_median_s": round(statistics.median(errand), 2) if errand else None,
            "prompt_tokens_max": max((r["prompt_tokens"] or 0 for r in rows), default=0)}


def the_house(data):
    """The house to run in, from outside: COMPANION_HOUSE=<module>, whose evaluation(data) is the House."""
    name = os.environ.get("COMPANION_HOUSE")
    if not name:
        raise SystemExit("COMPANION_HOUSE に、評価を動かす家のモジュールの名前を入れてください（evaluation(data) を持つもの）")
    return importlib.import_module(name).evaluation(data)


class Bench:
    def __init__(self, character=None, model=None, sets=None, data=None, house=None):
        """house: data -> the House (companion_ports.py) to run in; None: the_house (COMPANION_HOUSE)."""
        self.tmp = data or tempfile.mkdtemp(prefix="talk-eval-")
        self.house = (house or the_house)(self.tmp)
        comp = self.house.places.settings("companion")
        if character:
            comp["profile_file"] = character
        if model:
            comp["model"] = model
        comp.update(sets or {}, summarize_at_tokens=10 ** 9, voice="", reactions=False)
        self.c = C.Companion(self.house, lambda *a: None, voice_cmd=SILENT)

    def __enter__(self):
        c = self.c
        self.house.gate.load(c.s["model"])
        c.voice = C.Voice(self.house, c.s, c.character, c.history.dir, c.voice_cmd)
        c.voice.take()
        c.voice.load()
        c.with_llm, c.state = True, "ready"
        return self

    def __exit__(self, *a):
        self.c.state = "off"
        with self.c.prime_lock:
            self.c.voice.stop()
            self.house.gate.unload(self.c.s["model"])
        shutil.rmtree(self.tmp, ignore_errors=True)

    def seed(self, pairs, away=False):
        h, e, q = self.c.history, self.c.errands, self.c.quick
        h.state.update(messages=[], summary="", context_tokens=0)
        for u, a in pairs:
            h.state["messages"] += [{"role": "user", "content": u, "voice": True}, {"role": "assistant", "content": a}]
        e.items, e.pending, e._taken, e.asked, e.worker_at = [], None, None, False, 0 if away else time.time() + 86400
        q.asked, q.talk = None, {"t": 0.0, "place": None, "day": None, "on": False}
        if hasattr(e, "followups"):
            e.followups = []
        if hasattr(self.c, "last_rewrite"):
            self.c.last_rewrite = None

    def say(self, text, spoken=None, ahead=True):
        """One line, as when it is spoken: the conversation has been read ahead (prime, ahead), unless ahead is False (said
        while the last line is still worked on behind: prime waits for that). What came of it behind the reply (the errand,
        its second bubble) is read by settle."""
        c = self.c
        ms = [dict(x) for x in c.history.state["messages"]]
        if spoken is not None:
            c.history.cut(ms, spoken)
        if ahead:
            c._read_ahead(True, ms)
        got = {"reply": "", "first_piece_s": None, "stats": {}, "text": text}
        got["off"], got["t0"] = self._off(), time.time()
        got["answers"] = (c.errands.pending or {}).get("heard")  # a 「うん」 to 「進めておこうか？」 writes the errand of that line

        def emit(ev):
            if ev["type"] == "sentence" and got["first_piece_s"] is None:
                got["first_piece_s"] = round(time.time() - got["t0"], 2)
            elif ev["type"] == "done":
                got["reply"], got["stats"] = ev["reply"], ev["stats"]
        c.turn(text, emit, voice=True, spoken=spoken, tasks_ok=True)
        got["thread"] = getattr(c, "errand_thread", None)  # the back stage of this line (None: an older companion, or nothing taken on)
        return got

    def settle(self, got):
        """What came of a line behind its reply: the errand (its state and wording, once the back stage has read it), and
        what is said about it at the next pause (the second bubble: told as a client tells news)."""
        c, text, t0 = self.c, got["text"], got["t0"]
        th = got.pop("thread", None)
        if th is not None:
            th.join(120)
        p = c.errands.pending or c.errands.taken
        if p and p.get("read") and p.get("heard") == text:
            p["read"].wait(120 if th is not None else 10)
        new = [t for t in c.errands.items if t.get("heard") in (text, got.get("answers")) and t["created"] >= t0]
        got["errand"] = ("written" if new and new[-1]["state"] != "cancelled" else "cancelled" if self._off() > got["off"] else
                         "pending" if c.errands.pending and c.errands.pending["heard"] == text else "none")
        got["errand_text"] = (new[-1]["text"] if got["errand"] == "written" else c.errands.pending["text"] if got["errand"] == "pending" else "")
        got["errand_s"] = round(((p or {}).get("read_at") or time.time()) - t0, 2) if got["errand"] in ("written", "pending") else None
        got["second"], got["second_s"] = "", None
        if getattr(c.errands, "followups", None):
            t1, said = time.time(), {}

            def emit(ev):
                if ev["type"] == "sentence" and "first" not in said:
                    said["first"] = time.time() - t1
                elif ev["type"] == "done":
                    said["reply"] = ev.get("reply") or ""
            c.reading_until = 0.0  # a client tells it once the reply has been heard (its wait is the client's, not counted here)
            c.tell_news(emit)
            got["second"] = said.get("reply", "")
            if got["second"] and got["errand_s"] is not None:
                got["second_s"] = round(got["errand_s"] + said.get("first", 0), 2)
        lr = getattr(c, "last_rewrite", None)
        got["rewrite"] = {k: lr.get(k) for k in ("s", "wait_s", "stops", "tokens", "kind", "sure", "fallback", "answer")} if lr and lr.get("line") == text else None

    def _off(self):
        return sum(t["state"] == "cancelled" for t in self.c.errands.items)

    def case(self, case, filler=()):
        if case.get("profile") and case["profile"] != self.c.character.get("id"):
            return []
        self.seed(([] if case.get("fresh") else list(filler)) + [tuple(x) for x in case.get("history") or []], case.get("away", False))
        gots = []
        for k, line in enumerate(case["say"]):
            if gots and line.get("soon"):  # said while the last one is still being worked on behind (the slot is shared)
                time.sleep(float(line["soon"]))
            elif gots:
                self.settle(gots[-1])
            gots.append(self.say(line["text"], line.get("spoken"), ahead=not line.get("soon")))
        if gots:
            self.settle(gots[-1])
        for g in gots[:-1]:
            if "errand" not in g:
                self.settle(g)
        rows, prev = [], [a for _, a in case.get("history") or []]
        for k, (line, g) in enumerate(zip(case["say"], gots)):
            m = self.house.measure(g["reply"], prev)
            rows.append({"case": case["id"], "k": k, "kind": case["kind"], "said": line["text"], "reply": g["reply"],
                         "want": {x: v for x, v in line.items() if x not in ("text", "spoken", "read")}, "read": line.get("read", ""),
                         "sentences": len(sentences(g["reply"])), "question": is_question(g["reply"]),
                         "same_head": bool(prev) and head(g["reply"]) in [head(x) for x in prev[-3:]], "overlap": m["overlap_prev3"],
                         "flags": [f for f in m["flags"] if f != "long"], "bad": check(line, g["reply"], g["errand"], g["errand_text"], g["second"]),
                         "errand": g["errand"], "errand_text": g["errand_text"], "errand_s": g["errand_s"], "second": g["second"], "second_s": g["second_s"], "rewrite": g.get("rewrite"),
                         "first_piece_s": g["first_piece_s"], "prompt_tokens": g["stats"].get("prompt_tokens"), "fixed": bool(g["stats"].get("fixed"))})
            prev.append(g["reply"])
        return rows


def rescore(path):
    """The checks again on a finished run, with the scripts as they are now (the checks were changed, not the replies)."""
    res = json.load(open(path, encoding="utf-8"))
    want = {}
    for n in ("tune", "holdout", "errands"):
        with open(os.path.join(DIR, n + ".yaml"), encoding="utf-8") as f:
            want.update({(c["id"], k): {x: v for x, v in line.items() if x not in ("text", "spoken", "read")}
                         for c in yaml.safe_load(f)["cases"] for k, line in enumerate(c["say"])})
    for r in res["rows"]:
        r["want"] = want[r["case"], r["k"]]
        r.update(sentences=len(sentences(r["reply"])), question=is_question(r["reply"]), bad=check(r["want"], r["reply"], r["errand"], r.get("errand_text", ""), r.get("second", "")))
    res["summary"] = summary(res["rows"])
    save(path[:-5], res)
    return res


def save(out, res):
    with open(out + ".json", "w", encoding="utf-8") as f:
        head = json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False)
        f.write(head[:-1] + ', "rows": [\n' + ",\n".join(json.dumps(r, ensure_ascii=False) for r in res["rows"]) + "\n]}\n")  # a reply a line
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write(report(res))


def report(res):
    out = [f"# {res['name']}", "", "```json", json.dumps(res["summary"], ensure_ascii=False, indent=1), "```", ""]
    groups = collections.OrderedDict()
    for r in res["rows"]:
        groups.setdefault((r["case"], r["k"]), []).append(r)
    for (cid, k), rs in groups.items():
        out.append(f"- **{cid}{'' if k == 0 else f' ({k + 1})'}** {rs[0]['said']}" + (f"  〔{rs[0]['read']}〕" if rs[0]["read"] else ""))
        out += [f"  - {'✗ ' + '・'.join(r['bad']) + '：' if r['bad'] else ''}{r['reply']}{'  → 書き留める文: ' + r['errand_text'] if r.get('errand_text') else ''}{'  ⇒ 2 つ目: ' + r['second'] if r.get('second') else ''}".replace("\n", " ⏎ ") for r in rs]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("script", help="tune, holdout or a file; a run's .json: its checks again")
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--out", default="run")
    p.add_argument("--character")
    p.add_argument("--model")
    p.add_argument("--long", action="store_true")
    p.add_argument("--only", default="", help="regular expression of case ids")
    p.add_argument("--set", action="append", default=[], help="a [companion] setting, value in JSON")
    a = p.parse_args()
    if a.script.endswith(".json"):
        print(json.dumps(rescore(a.script)["summary"], ensure_ascii=False))
        return
    with open(a.script if os.path.exists(a.script) else os.path.join(DIR, a.script + ".yaml"), encoding="utf-8") as f:
        script = yaml.safe_load(f)
    filler = json.load(open(os.path.join(DIR, "long.json"), encoding="utf-8")) if a.long else []
    sets = {k: json.loads(v) for k, v in (x.split("=", 1) for x in a.set)}
    rows, t0 = [], time.time()
    with Bench(os.path.abspath(a.character) if a.character else None, a.model, sets) as b:
        for n in range(a.repeat):
            for case in script["cases"]:
                if re.search(a.only, case["id"]):
                    rows += [{**r, "n": n} for r in b.case(case, filler)]
        model = b.c.s["model"]
    rows.sort(key=lambda r: [c["id"] for c in script["cases"]].index(r["case"]))
    res = {"name": f"{script['name']}{' (long)' if a.long else ''}: {os.path.basename(a.out)}", "model": model, "character": a.character, "set": sets,
           "seconds": round(time.time() - t0), "summary": summary(rows), "rows": rows}
    save(a.out, res)
    print(json.dumps(res["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
