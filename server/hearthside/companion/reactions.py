"""Short sounds of listening (相づち) played while a reply is being made."""
import hashlib
import os
import random
import re
import time
import wave

from .config import CompanionError
from .ears import decode_audio
from .light import ref_key
from .judge import hold_of, intent_of, kana_core

# The sound of listening before a reply (「うん。」): which, if any. Greetings and short lines get none (the reply itself is
# short), nor anything that sounds sad, unwell or angry (a light 「うん」 there hurts), nor what was said over the voice.
HEAVY = re.compile(r"疲れ|つかれ|辛|つら|悲し|かなし|寂し|さみし|さびし|亡くな|死|しんど|眠れな|ねむれな|不安|怖|こわ|心配|痛|病|泣|落ち込|失敗|怒|むかつ|最悪|別れ|嫌|苦し|だめだ|無理")
GREETS = re.compile(r"^(?:ただいま|おはよう|こんにちは|こんばんは|おやすみ|いってきます|行ってきます|ありがとう|ごめん|もしもし)")
ANSWERS = re.compile(r"^(?:うん|ううん|はい|いや|いいえ|そう|まあ)")  # a short answer to what the companion asked: 「うん、そう。」
ASKS = re.compile(r"[？?]$|(?:かな|だろう|でしょう|なに|何|どう|どこ|いつ|だれ|誰|教えて)[。]?$")


def reaction_kind(text, min_chars=4):
    """(kind, why not): think (a question) or hear (something told), else None and the rule's name: short, greeting, heavy, stop, aizuchi."""
    t = (text or "").strip()
    intent = intent_of(t)
    for no, why in ((HEAVY.search(t), "heavy"), (intent != "talk", intent), (GREETS.search(t), "greeting"), (len(kana_core(t)) < (max(min_chars, 8) if ANSWERS.search(t) else min_chars), "short")):
        if no:
            return None, why
    return ("think" if ASKS.search(t) else "hear"), None


def reaction_core(text):
    """「えっとね。」 and 「えーとね」 are the same sound of listening, so are 「そうだなあ」 and 「そうだな」."""
    return re.sub(r"(?<=.)[ーっぁあ〜]", "", kana_core(text))


def wav_seconds(path):
    try:
        with wave.open(path) as w:
            return w.getnframes() / w.getframerate()
    except (OSError, EOFError, wave.Error):
        return 0.0


class ReactionsMixin:
    """Making, choosing and counting listening reaction clips."""

    def _reaction_file(self, text, ref):
        v = self.voice.voice_file() if self.voice else ""
        key = hashlib.sha256(f"{text}|{ref_key(self.house.voices, ref) if ref else v}|{self.s['tts_num_steps']}|{self.s['tts_worker'] or ''}|3".encode()).hexdigest()[:12]
        return f"react-{key}.wav"

    def _reaction_make(self, text, path, ref):
        """One clip, heard back: so short a text fails now and then (「へえ。」 came out as a tick of 0.08 s and was played as
        it was). Other seeds until the recognizer writes the same word and the length is right; False: none."""
        tmp = path + ".try.wav"
        try:
            for k in range(6):
                self.voice.speak(text, tmp, int(self.character["voice_seed"]) + k, ref)
                if not 0.25 <= wav_seconds(tmp) <= self.s["reaction_max_s"]:
                    continue
                pcm, _ = decode_audio(tmp, 5)
                if reaction_core(self.stt.transcribe(pcm, pad_s=0.6)["text"]) == reaction_core(text):
                    os.replace(tmp, path)
                    return True
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return False

    def make_reactions(self):
        """The character's `reactions` in the voice in use, made once and kept (0.35 s each), when nobody is waiting."""
        if not (self.s["reactions"] and self.character.get("reactions")):
            return
        ref, name = self.voice_ref(True)
        made, d = {}, os.path.join(self.history.dir, "audio")
        for kind, texts in self.character["reactions"].items():
            for t in texts:
                f = self._reaction_file(t, ref)
                p = os.path.join(d, f)
                if not os.path.exists(p):
                    while self.state == "ready" and self.turn_lock.locked():  # a reply goes first
                        time.sleep(0.2)
                    if self.state != "ready":
                        return
                    try:
                        if not self._reaction_make(t, p, ref):
                            self.logf(f"companion reaction {kind} {len(made.get(kind, []))}: no usable clip, left out")
                            continue
                    except (CompanionError, AttributeError, OSError, ValueError) as e:
                        self.logf(f"companion reaction not made: {e}")
                        return
                made.setdefault(kind, []).append({"text": t, "url": f"companion/audio/{f}"})
        self.reacts = (name, made)

    def reaction_for(self, text, playing=False):
        """{"text", "url"} or None, and why (react_why; counted when the line goes to the conversation, reaction_note)."""
        pick, self.react_why = self._reaction(text, playing)
        return pick

    def _reaction(self, text, playing):
        s, (name, made) = self.s, self.reacts
        if not s["reactions"]:
            return None, "off"
        if playing:
            return None, "over_voice"
        if self.call.only(text):
            return None, "greeting"
        kind, why = reaction_kind(text, int(s["reaction_min_chars"]))
        if not kind:
            return None, why
        if s["hold"] and hold_of(text):
            return None, "quick_reply"
        if s["tasks"] and self.errands.answers(text):
            return None, "quick_reply"  # a fixed reply is there at once
        if s["quick"] and self.quick.takes(self.call.without(self.call.fix(text))):
            return None, "quick_reply"
        if self.state != "ready" or not made.get(kind) or name != self.voice_ref(True, make=False)[1]:
            return None, "not_made"
        n = self.history.state["turns"]
        if self.reacted[0] is not None and 0 <= n - self.reacted[0] < int(s["reaction_every"]):
            return None, "every"
        if s["reaction_run"] and self.react_run >= int(s["reaction_run"]):
            return None, "run"
        return random.choice([x for x in made[kind] if x["text"] != self.reacted[1]] or made[kind]), kind

    def reaction_note(self, what):
        """One line for the log and the counts, without anything of what was said."""
        self.react_counts[what] = self.react_counts.get(what, 0) + 1
        self.logf(f"companion reaction: {what}")

    def reacted_with(self, text, skipped=None):
        """The client played it (for the next choice and for the echo check), or did not, and why."""
        if skipped:
            self.react_run = 0
            self.reaction_note(f"not_played_{skipped}")
            return
        self.react_run += 1
        self.reacted = (self.history.state["turns"], text)
        self.said.append((time.time(), text))
        self.reaction_note("played")
