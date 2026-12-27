"""Changing the parts while the companion runs (docs/house-config.md 「切り替え」): PUT /api/v1/parts/use, and falling back to the
next part of a role when its part fails in use.

- When: the ears from the next stretch of sound (their lock: no transcription is cut), the head and the voice from the next
  reply (the turn's lock: no reply changes its voice halfway, so no sentence is said twice).
- First ready, then moved: the new voice is taken and loaded before the old one stops, unless both would hold the server's
  GPU (one hold at a time): then the old one lets it go first, and comes back when the new one cannot start. Not while a job
  waits for the GPU: it would go first, and nothing could be answered until it ends; the change is refused, the old one goes on.
- Falling back: a part of another machine that cannot be reached is taken as down; after the reply, its role moves to the
  next name of its use, and the screen says so in a word (parts_note)."""
import threading

from .config import CompanionError
from .ears import Stt
from .light import WithLight
from .llm import PlaceModel, ServerModel
from .parts import ROLES
from .remote import HttpStt, HttpVoice
from .voice import Voice


class PartsMixin:
    def _new_voice(self, table):
        v = self._usual_worker(table)
        return WithLight(v, self._chosen_light, self._usual_ref, self.logf) if self.lights else v

    def _usual_worker(self, table):
        p = table["tts"]
        if p.engine == "http":
            v = HttpVoice(p, self.s, self.character, self.history.dir, self.house, gpu=table.gpu_parts(self.with_llm))
            v.on_down = lambda: self._part_down("tts", p.name)
            return v
        return Voice(self.house, self.s, self.character, self.history.dir, self.voice_cmd, with_llm=self.with_llm, gpu=table.gpu_parts(self.with_llm))

    def _new_stt(self, table):
        p = table["stt"]
        if p.engine == "http":
            e = HttpStt(p, self.s, self.history.dir)
            e.on_down = lambda: self._part_down("stt", p.name)
            return e
        return Stt(self.s, self.history.dir, self.stt_cmd, self.house.launcher)

    def _new_models(self, table):
        def of(p):
            return ServerModel(self.house) if p.engine == "house" else PlaceModel(p.url, p.timeout or 60)
        front = of(table["front"])
        return front, (front if table["back"] is table["front"] else of(table["back"]))

    def parts_view(self, client=None):
        """The table, a word on the last change, and (for a client) the roles it does itself (at_client)."""
        return {**self.parts.view(), "note": self.parts_note,
                **({"at_client": self.parts.at_client(self.declared.get(client, ()))} if client is not None else {})}

    def declare_parts(self, client, names):
        """A client says which parts at the client it runs (all of them each time; [] for none). CompanionError bad_parts (400)
        for a name that is not such a part of the table. Kept until the server restarts. -> {"parts", "at_client", "ears": what to give the ears at the client
        (ears_body; with them only): said again after choosing another character, whose words they are}"""
        names = list(dict.fromkeys(names))
        if bad := [n for n in names if n not in self.parts.client_parts()]:
            have = ", ".join(sorted(self.parts.client_parts())) or "none"
            raise CompanionError("bad_parts", f"not a part at the client (ears or voice) of the table: {', '.join(bad)} (there are: {have})", 400)
        self.declared[client] = set(names)
        if names:
            self.logf(f"companion parts at the client {client}: {', '.join(names)}")
        at = self.parts.at_client(self.declared[client])
        return {"parts": names, "at_client": at, **({"ears": self.ears_body()} if "stt" in at else {})}

    def use_parts(self, preset=None, use=None, client=None):
        """Change the use (a preset's name, or {role: [names]}). Returns parts_view(); CompanionError bad_use (400) for what
        cannot be (the use stays), part_failed (409) when the new part could not be made ready, or would have to stand in line
        for the GPU behind a job that waits (the old one goes on)."""
        try:
            new = self.parts.changed(preset, use, down=())
        except ValueError as e:
            raise CompanionError("bad_use", str(e), 400) from None
        with self.switch_lock:
            self._apply(new)
        return self.parts_view(client)

    def _holds_anew(self, old, new):
        """Does the voice's move let the server's GPU go and take it again? (one hold for the voice and the house's head)"""
        return (new["tts"] is not old["tts"] and self.voice is not None and self.state == "ready"
                and bool(old.gpu_parts(self.with_llm)) and bool(new.gpu_parts(self.with_llm)))

    def _not_behind_others(self, old, new):
        """CompanionError when the move would put the conversation in the GPU's line behind a job that waits there."""
        if self._holds_anew(old, new) and (self.guard.someone_waits() if self.guard else self.gate.waiting()):
            raise CompanionError("part_failed", "GPU を待っている仕事があります。いま替えると、その仕事が終わるまで返事が止まるので、今の声のまま続けます", 409)

    def _apply(self, new, why=""):
        old = self.parts
        self._not_behind_others(old, new)  # at once, before anything moves
        moved = {r for r in ROLES if new[r] is not old[r]}
        self.parts = new  # the next voice and ears to be made are the new ones
        s = new.overlay(self.base_settings)
        if "stt" in moved:
            ears = self._new_stt(new)
            try:
                if self.state == "ready":
                    with ears.lock:
                        ears.start()
            except CompanionError as e:
                self.parts = old
                raise CompanionError("part_failed", f"the ears {new['stt'].name} could not be made ready: {e}", 409) from None
            with self.stt.lock:  # after the stretch being heard
                was, self.stt = self.stt, ears
            was.stop()
        with self.turn_lock:  # after the reply being made
            try:
                self._not_behind_others(old, new)  # a job may have come meanwhile
            except CompanionError:
                self.parts = old
                if "stt" in moved:
                    with self.stt.lock:
                        ears, self.stt = self.stt, self._new_stt(old)  # started by the next stretch of sound
                    ears.stop()
                raise
            if moved & {"front", "back"}:
                self.model, self.back_model = self._new_models(new)
                if self.state == "ready" and self.with_llm and new.head_loads() and new["front"].model not in (self.gate.running() or []):
                    self.gate.load(s["model"])
            self.s.update({k: s[k] for k in ("model", "rewrite_url", "rewrite_timeout_seconds", "tts_worker")})
            if "tts" in moved and self.voice is not None and self.state == "ready":
                self._move_voice(old, new)
        self.parts_note = why or (("部品を替えました: " + "、".join(f"{r} → {new[r].name}" for r in sorted(moved))) if moved else "")
        self.logf(f"companion parts: {self.parts_note or 'no change'}")

    def _move_voice(self, old, new):
        both_hold = bool(old.gpu_parts(self.with_llm)) and bool(new.gpu_parts(self.with_llm))
        was = self.voice
        if both_hold:  # one hold of the GPU: the old one lets it go first
            was.stop()
            self.voice = None
        voice = self._new_voice(new)
        try:
            voice.take(wait_for_gpu=both_hold)
            voice.load()
        except Exception as e:  # noqa: BLE001 - the old part goes on (or comes back)
            voice.stop(immediate=True)
            self.parts = old
            if both_hold:
                back = self._new_voice(old)
                back.take(wait_for_gpu=True)
                back.load()
                self.voice = back
            raise CompanionError("part_failed", f"the voice {new['tts'].name} could not be made ready: {e}", 409) from None
        self.voice = voice
        if not both_hold:
            was.stop()

    def _part_down(self, role, name):
        """A part of another machine could not be reached: after the reply, its role moves to the next of its use."""
        if self.parts[role].name != name or name in self.parts.down:
            return
        try:
            new = self.parts.after_failing(role)
        except ValueError:
            self.parts_note = f"{name} につながりません。ほかの部品がありません"
            return

        def go():
            with self.switch_lock:
                if self.parts[role].name != name:
                    return
                try:
                    self._apply(new, f"{name} につながらないので、{new[role].name} に替えました")
                except CompanionError as e:
                    self.parts_note = f"{name} につながりません: {e}"
        threading.Thread(target=go, daemon=True).start()
