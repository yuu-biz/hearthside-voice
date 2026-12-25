"""Character profile loading, former-id migration, origin guessing, and switching."""
import json
import os
import re
import threading
import time

import yaml

from .. import companion_shared
from ..call import Call
from ..companion_ports import NoVoices
from . import character_files
from .config import CompanionError, ID_RE
from .history import History

ACTIVE = "active.json"  # <data>/companion/active.json: {"profile": the file name of the profile chosen last}
# errands written before they had an origin: before 0.3.7 (the first with a second
# character, 2026-12-18 04:52 JST) they were all the home profile's; later ones are the character whose conversation has a
# line written this close to them (only the times of the lines are read, never what was said)
ONE_CHARACTER_UNTIL = 1797537179.0
ORIGIN_NEAR_S = 300
_LINE_T = re.compile(rb'^\{"t": ([0-9.]+), "turn": [0-9]+, "role": "user"')


def profile_path(s, places):
    """The profile the settings choose: profile_file (a path; talk-eval's --character), else <places.profiles>/<profile>: the folder
    of that name (A7) when there is one, else the file <profile>.yaml of the years before.
    [companion] character, the key before 2026-12-17 (the same as profile_file now), is refused: it would be ignored otherwise."""
    if s.get("character"):
        raise ValueError("[companion] character is not read any more: write profile = \"<name>\" (a file of the profiles' folder) instead")
    if s.get("profile_file"):
        return s["profile_file"]
    name = str(s.get("profile") or "")
    if not ID_RE.match(name):
        raise ValueError(f"[companion] profile must be 1-40 letters, digits, - or _ (a file in {places.profiles}): {name!r}")
    return profile_ref(places, name)


def profile_ref(places, stem):
    """<places.profiles>/<stem> when that is a folder (its place is read against places.root), else <stem>.yaml."""
    d = os.path.join(places.profiles, stem)
    return d if places.root and os.path.isdir(os.path.join(places.root, d)) else d + ".yaml"


def origin_guess(base, home):
    """-> guess(t): the id of the character that had a line in its conversation nearest to t (within ORIGIN_NEAR_S), the
    home profile's for a t before ONE_CHARACTER_UNTIL, else None. Reads the beginning of each line of each character's
    log.jsonl (the time), nothing more."""
    root, times = os.path.join(base, "companion"), {}
    for name in os.listdir(root) if os.path.isdir(root) else []:
        d = os.path.join(root, name)
        if not ID_RE.match(name) or name == companion_shared.SHARED or os.path.islink(d) or not os.path.isfile(os.path.join(d, "log.jsonl")):
            continue
        ts = []
        with open(os.path.join(d, "log.jsonl"), "rb") as f:
            for line in f:
                if m := _LINE_T.match(line[:80]):
                    ts.append(float(m.group(1)))
        times[name] = ts

    def guess(t):
        if not isinstance(t, (int, float)):
            return None
        if t < ONE_CHARACTER_UNTIL:
            return home
        near = min(((abs(x - t), name) for name, ts in times.items() for x in ts), default=None)
        return near[1] if near and near[0] <= ORIGIN_NEAR_S else None
    return guess


def profile_stems(places):
    """The profiles there are: the folders of the house's profiles folder that hold a character.yaml, and the files <name>.yaml of the
    years before (a folder wins over a file of its name)."""
    d = os.path.join(places.root, places.profiles)
    if not os.path.isdir(d):
        return []
    out = {f for f in os.listdir(d) if ID_RE.match(f) and os.path.isfile(os.path.join(d, f, "character.yaml"))}
    return sorted(out | {f[:-5] for f in os.listdir(d) if f.endswith(".yaml") and ID_RE.match(f[:-5])})


def active_profile(base, places):
    """The profile chosen last (kept across restarts), or None."""
    try:
        with open(os.path.join(base, "companion", ACTIVE), encoding="utf-8") as f:
            name = str(json.load(f).get("profile") or "")
    except (OSError, ValueError, AttributeError):
        return None
    return name if name in profile_stems(places) else None


def move_former(base, character, log=lambda m: None):
    """The folder of a former id (former_ids) becomes the profile's own, whole and unopened (a rename), and the former
    name points at it so that what still reads that path finds the same files. Nothing is done when the profile's
    folder is already there (both there: the profile's is used, the other is left as it is and said)."""
    root = os.path.join(base, "companion")
    new = os.path.join(root, character["id"])
    for old_id in character.get("former_ids") or []:
        old = os.path.join(root, str(old_id))
        if not ID_RE.match(str(old_id)) or old_id == character["id"] or os.path.islink(old) or not os.path.isdir(old):
            continue
        if os.path.lexists(new):
            log(f"companion: {old} and {new} are both there; {new} is used, {old} is left as it is")
            continue
        os.rename(old, new)
        os.symlink(character["id"], old)  # relative: old_id -> new_id
        log(f"companion: {old} moved to {new} (the former id {old_id}; {old} now points at it)")


def load_character(path, repo, voices=None):
    """The character: a folder (RULES.md, HOUSE.md, SOUL.md, character.yaml: character_files.py) or a file of the years before
    (<id>.yaml with `system` in it). id, name, system, greeting, voice_caption, style_caption, lock_text, voice_seed, sampling,
    max_tokens. Raises ValueError when something needed is missing. voices: the house's, which read its eq (else the
    bundled voice's rule)."""
    p = path if os.path.isabs(path) else os.path.join(repo, path)
    c = character_files.read_folder(p) if character_files.is_folder(p) else character_files.load_profile_yaml(p)
    for k in ("id", "name", "system"):
        if not c.get(k):
            raise ValueError(f"{p}: {k} is missing")
    if not ID_RE.match(str(c["id"])) or c["id"] == companion_shared.SHARED:
        raise ValueError(f"{p}: id must be 1-40 letters, digits, - or _ (and not {companion_shared.SHARED!r})")
    character_files.defaults(c)
    # the voice: voice_file (a latent .pt of the character's own, with voice_reading) when the file is there, else voice (a name
    # of the house's voices), else the one made from voice_caption. speed: 1.05 = 5 % faster. eq: bands put on every clip (clip_tidy.py).
    if isinstance(c["speed"], bool) or not isinstance(c["speed"], (int, float)) or not 0.5 <= c["speed"] <= 2.0:
        raise ValueError(f"{p}: speed must be a number from 0.5 to 2.0")
    try:
        c["eq"] = [dict(zip(("type", "freq", "gain_db", "q"), b)) for b in (voices or NoVoices()).check_eq(c["eq"])]
    except ValueError as e:
        raise ValueError(f"{p}: {e}") from None
    c["system"] = c["system"].replace("{name}", c["name"])  # the name is in one place of the file
    c["errand_examples"] = str(c.get("errand_examples") or "").replace("{name}", c["name"])
    c["file"] = p
    return c


class CharacterMixin:
    """Profiles to choose from, and switching between characters."""

    _profiles = {}

    def characters(self):
        """The profiles there are, to choose from: [{profile (the file's name), id, name, greeting}], the one in use marked."""
        out = []
        for stem in profile_stems(self.house.places):
            try:
                c = self.profile_cache(stem)
            except (OSError, ValueError, yaml.YAMLError):
                continue  # a file that cannot be read is not offered (the log says why when it is chosen)
            out.append({"profile": stem, "id": c["id"], "name": c["name"], "greeting": c["greeting"], "active": stem == self.profile,
                        "next": stem == self.next_profile})
        return out

    def names(self):
        """{character id: name} of every profile there is (and of its former ids), and of the one talked with."""
        out = {}
        for stem in profile_stems(self.house.places):
            try:
                c = self.profile_cache(stem)
            except (OSError, ValueError, yaml.YAMLError):
                continue
            out.update({str(x): c["name"] for x in c.get("former_ids") or []}, **{c["id"]: c["name"]})
        return out | {self.character["id"]: self.character["name"]}

    def others(self, me):
        """[(name, about)] of the characters of the house but `me` (an id), in the order of their profiles."""
        out = []
        for stem in profile_stems(self.house.places):
            try:
                c = self.profile_cache(stem)
            except (OSError, ValueError, yaml.YAMLError):
                continue
            if c["id"] != me and c["id"] not in [n for n, _ in out]:
                out.append((c["id"], (c["name"], str(c.get("about") or "").strip())))
        return [x for _, x in out]

    def profile_cache(self, stem):
        p = self.house.places
        path = os.path.join(p.root, profile_ref(p, stem))
        key = (path, character_files.stamp(path))
        if self._profiles.get(stem, (None,))[0] != key:
            self._profiles[stem] = (key, load_character(path, p.root, self.house.voices))
        return self._profiles[stem][1]

    def choose(self, stem):
        """Talk with this profile from now on (kept across restarts). Between turns it is at once; in the middle of one,
        from the next turn on (the reply being written and read goes on with the character that began it).
        -> {"profile", "applied": bool}"""
        if stem not in profile_stems(self.house.places):
            raise CompanionError("unknown_character", f"キャラクター {stem!r} はありません", 404)
        try:
            self.profile_cache(stem)
        except (OSError, ValueError, yaml.YAMLError) as e:
            raise CompanionError("bad_character", f"{stem}: {e}", 500) from None
        root = os.path.join(self.house.places.data(), "companion")
        os.makedirs(root, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(root, ACTIVE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"profile": stem, "t": time.time()}, f, ensure_ascii=False)
        self.logf(f"companion character: {stem}")
        if stem == self.profile and self.next_profile is None:
            return {"profile": stem, "applied": True}
        self.next_profile = stem
        if self.turn_lock.acquire(blocking=False):
            try:
                self.apply_next()
            finally:
                self.turn_lock.release()
        return {"profile": stem, "applied": self.next_profile is None}

    def apply_next(self):
        """Caller holds turn_lock (no turn is at work): change to the profile chosen, if one was."""
        stem, self.next_profile = self.next_profile, None
        if not stem or stem == self.profile:
            return
        c = self.profile_cache(stem)
        c = load_character(c["file"], self.house.places.root, self.house.voices)  # a copy of its own (the cache's is shared)
        with self.prime_lock:
            move_former(self.house.places.data(), c, self.logf)
            history = History(self.house.places.data(), c["id"])
            history.slots = self.house_slots(c)
            old = self.character
            self.profile, self.character, self.call, self.history = stem, c, Call.of(c), history
            self.stt.workdir = history.dir
            self.voice_name = self._load_voice_choice()
            self.reacts, self.reacted, self.react_run, self.primed_now = ("", {}), (None, ""), 0, None
            self.errands.forget_talk()  # the errands are the house's; what the last one asked about is that talk's
            self.errands.me, self.errands.names = c["id"], self.names()
        self.logf(f"companion: {old['id']} -> {c['id']}")
        if self.voice:
            try:
                self.voice.use(c, history.dir)
            except (CompanionError, OSError, ValueError) as e:
                self.logf(f"companion: the voice of {c['id']}: {e}")
        if self.state == "ready":
            threading.Thread(target=self.make_reactions, daemon=True).start()
