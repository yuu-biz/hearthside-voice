"""A character as a folder (docs/house-config.md): how it is read, made from a name and a personality, and checked.

    <profiles>/RULES.md      what every character follows (how to talk when read aloud, what it does not know, how to take a request)
    <profiles>/HOUSE.md      what this house can do
    <profiles>/<id>/character.yaml   what the machine reads (everything of the old profile but `system`)
    <profiles>/<id>/SOUL.md          who the character is: the opening (before the first "# "), "# 話し方の例", and
                                     "# 決まりの差し込み" (see below; not part of the text sent to the model)
    <profiles>/<id>/MEMORY.md        what only this character remembers (written by the memory of 0.7; empty when made)
A folder may hold its own RULES.md / HOUSE.md: they are used instead of the ones beside it. Where <profiles> has none, the ones
of the folder above it are used: the home's own (3.1: <home>/RULES.md, <home>/HOUSE.md, <home>/characters/<id>/).

The text sent to the model as `system` is: SOUL.md's opening, RULES.md, HOUSE.md, the rest of SOUL.md (the examples), each
as it is written, joined by one blank line. A line of RULES.md or HOUSE.md may hold {{key}} or {{key|text when SOUL.md has
none}}: SOUL.md gives it under "# 決まりの差し込み" as "## key" and its text. A line that is only "- {{key}}" and has no
text is left out. {{errands}} and {{others}} (HOUSE_SLOTS) are the house's: the part about errands, made from the settings worker,
worker_can and worker_results, and the line about the other characters of the house (their names and `about`), each time the text
is sent. A section "# 頼みごとの例" of SOUL.md (ERRAND_EXAMPLES: how this character takes an errand on, in its own words) is sent
only when the house has someone to do the errands; where it stands, the text has [[errand_examples]]. The profiles before 0.4.0 (<id>.yaml, with `system` in it) are read as they were (load_profile_yaml)."""
import copy
import os
import re
import shutil

import yaml

from .. import companion_shared
from .config import ID_RE
from .defaults import CHARACTER, NEW_CHARACTER

PARTS = ("character.yaml", "SOUL.md")
SHARED_FILES = ("RULES.md", "HOUSE.md")
SLOTS_TITLE = "決まりの差し込み"
ERRAND_EXAMPLES = "頼みごとの例"  # a section of SOUL.md sent only when the house has a worker (session.house_slots)
_SLOT = re.compile(r"\{\{(\w+)(?:\|(.*?))?\}\}")
# slots the house fills, not SOUL.md: kept as [[key]] in the text and filled each time it is sent (History.system_prompt), from the
# settings (errands: what the house's worker does, errand_rules.house_errands) and the house's characters (others: the ones that can be
# switched to, by their names and their character.yaml's `about`, errand_rules.house_others). Each stands alone on its line.
HOUSE_SLOTS = ("errands", "others")
_HEADING = re.compile(r"(?m)^(?=# )")
_SLOT_HEADING = re.compile(r"(?m)^(?=## )")


def is_folder(path):
    return os.path.isdir(path)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def shared_file(folder, name):
    """RULES.md or HOUSE.md: the folder's own, else the one beside the folder, else the one of the home above the profiles.
    None when there is none."""
    beside = os.path.dirname(os.path.abspath(folder))
    for d in (folder, beside, os.path.dirname(beside)):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def stamp(path):
    """What changes when a profile changes (to know when to read it again): the modified times of the files it is made of."""
    if not is_folder(path):
        return (os.stat(path).st_mtime_ns,)
    files = [os.path.join(path, n) for n in PARTS] + [shared_file(path, n) or "" for n in SHARED_FILES]
    return tuple(os.stat(f).st_mtime_ns if f and os.path.isfile(f) else 0 for f in files)


def split_soul(text):
    """SOUL.md -> (opening, rest, slots): the lines before the first "# " heading, the sections that are the text (in order),
    and {key: text} of the section that is not."""
    parts = _HEADING.split(text)
    opening, rest, slots = parts[0].strip("\n"), [], {}
    for p in parts[1:]:
        title = p.split("\n", 1)[0][2:].strip()
        if title == ERRAND_EXAMPLES:
            rest += [] if "[[errand_examples]]" in rest else ["[[errand_examples]]"]
        elif title == SLOTS_TITLE:
            for q in _SLOT_HEADING.split(p)[1:]:
                key, _, body = q.partition("\n")
                slots[key[3:].strip()] = body.strip("\n").strip()
        else:
            rest.append(p.strip("\n"))
    return opening, rest, slots


def errand_examples(soul):
    """SOUL.md's section "# 頼みごとの例", its heading and lines ("" when it has none)."""
    return "\n\n".join(p.strip("\n") for p in _HEADING.split(soul)[1:] if p.split("\n", 1)[0][2:].strip() == ERRAND_EXAMPLES)


def fill(text, slots, used=None):
    """The text with its {{key}} and {{key|default}} filled; a line that is only "- " after that is left out."""
    out = []
    for line in text.strip("\n").split("\n"):
        def put(m):
            if used is not None:
                used.add(m.group(1))
            if m.group(1) in HOUSE_SLOTS and m.group(1) not in slots:
                return f"[[{m.group(1)}]]"
            return slots[m.group(1)] if m.group(1) in slots else (m.group(2) or "")
        new = _SLOT.sub(put, line)
        if new != line and new.strip() in ("", "-"):
            continue
        out.append(new)
    return "\n".join(out)


def assemble(rules, house, soul, used=None):
    """-> the system text (with {name} still in it) and the slots SOUL.md gave."""
    opening, rest, slots = split_soul(soul)
    parts = [opening, fill(rules, slots, used), fill(house, slots, used), *rest]
    return "\n\n".join(p for p in parts if p) + "\n", slots


def read_folder(folder):
    """A character folder -> the dict character.yaml holds, with `system` made. ValueError when a file is missing or wrong."""
    needed = [os.path.join(folder, n) for n in PARTS] + [shared_file(folder, n) or os.path.join(folder, n) for n in SHARED_FILES]
    for p in needed:
        if not os.path.isfile(p):
            raise ValueError(f"{p}: the file is missing")
    c = yaml.safe_load(_read(needed[0])) or {}
    if not isinstance(c, dict):
        raise ValueError(f"{needed[0]}: a mapping is expected")
    if "system" in c:
        raise ValueError(f"{needed[0]}: system is not written here: it is made of RULES.md, HOUSE.md and SOUL.md")
    soul = _read(needed[1])
    c["system"], _ = assemble(_read(needed[2]), _read(needed[3]), soul)
    c["errand_examples"] = errand_examples(soul)
    return c


def load_profile_yaml(path):
    """A profile of the years before 0.4.0: one file, `system` in it."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def defaults(c):
    for k, v in CHARACTER.items():
        c.setdefault(k, copy.deepcopy(v))
    return c


# ----- making one -----

def _bullets(personality):
    lines = [x.strip() for x in str(personality).splitlines() if x.strip()]
    return [x if x.startswith("- ") else "- " + x for x in lines]


def _good_id(cid):
    """ID_RE ends in $, which lets one line break at the end through ("luna\n"): the folder's name has to be the id and nothing more."""
    return isinstance(cid, str) and bool(ID_RE.fullmatch(cid)) and cid != companion_shared.SHARED


def next_id(folder):
    n = 1
    while os.path.exists(os.path.join(folder, f"character{n}")):
        n += 1
    return f"character{n}"


def make_character(profiles, name, personality, *, id=None, first_person="", user_call="", greeting="", heard_as=(), voice="",
                   voice_caption=""):
    """A character from a name and a personality, as a folder in `profiles` (a new one: nothing there is overwritten):
    character.yaml with the defaults (the sound of listening, the fixed answers, asking again, sampling), SOUL.md with the
    personality, an empty MEMORY.md. RULES.md and HOUSE.md are the ones of `profiles`. -> the folder's path. It is checked
    (check_character) before it is returned; ValueError when it is not right (nothing is left behind)."""
    name, personality = str(name or "").strip(), str(personality or "").strip()
    if not name or not personality:
        raise ValueError("a name and a personality are needed")
    if "{" in name or "\n" in name:
        raise ValueError("the name has no braces or line breaks")
    first_person, user_call = str(first_person or "").strip(), str(user_call or "").strip()
    if any(c in x for x in (first_person, user_call) for c in "\r\n"):
        raise ValueError("the first person and the call of the user are one line each")  # a line break would start a section of SOUL.md
    cid = id or next_id(profiles)
    folder = os.path.join(profiles, cid)
    if not _good_id(cid):
        raise ValueError(f"id must be 1-40 letters, digits, - or _ (and not {companion_shared.SHARED!r}): {cid!r}")
    if os.path.lexists(folder):
        raise ValueError(f"{folder} is there already")
    soul = ["あなたは「{name}」。ユーザーと一緒に暮らしている AI のコンパニオン。", *_bullets(personality)]
    if first_person:
        soul.append(f"- 自分のことは「{first_person}」と言う。")
    if user_call:
        soul.append(f"- ユーザーのことは「{user_call}」と呼ぶ。")
    text = "\n".join(soul) + "\n"
    if first_person:
        text += f"\n# {SLOTS_TITLE}\n\n## self\n{first_person}\n"
    c = {"id": cid, "name": name, **{k: copy.deepcopy(v) for k, v in NEW_CHARACTER.items()}}
    c["heard_as"], c["heard_fix"] = list(heard_as), []
    if greeting:
        c["greeting"] = greeting
    if voice:
        c["voice"] = voice
    if voice_caption:
        c["voice_caption"] = voice_caption
    os.makedirs(folder, mode=0o700)
    try:
        for fname, body in (("character.yaml", yaml.safe_dump(c, allow_unicode=True, sort_keys=False)), ("SOUL.md", text), ("MEMORY.md", "")):
            fd = os.open(os.path.join(folder, fname), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
        problems = check_character(folder)
        if problems:
            raise ValueError("; ".join(problems))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def copy_character(src, profiles, new_id, new_name=None):
    """The developers' way: a folder copied to another id (and name), as the grand design's 3.2 says it may be done by hand. What
    is the character's own in the old one (MEMORY.md, the names it had) is not taken. -> the new folder's path."""
    if not _good_id(new_id):
        raise ValueError(f"id must be 1-40 letters, digits, - or _ (and not {companion_shared.SHARED!r}): {new_id!r}")
    new_name = str(new_name or "").strip()
    if "{" in new_name or "\n" in new_name or "\r" in new_name:
        raise ValueError("the name has no braces or line breaks")
    dst = os.path.join(profiles, new_id)
    if os.path.lexists(dst):
        raise ValueError(f"{dst} is there already")
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("MEMORY.md", "memory", "state"))
    try:
        p = os.path.join(dst, "character.yaml")
        t = _read(p)
        t = re.sub(r"(?m)^id:.*$", lambda m: f"id: {new_id}", t, count=1)
        t = re.sub(r"(?m)^(former_ids|former_names):.*$", lambda m: f"{m.group(1)}: []", t)
        if new_name:
            t = re.sub(r"(?m)^name:.*$", lambda m: "name: " + yaml.safe_dump(new_name, allow_unicode=True, width=float("inf")).split("\n")[0], t, count=1)  # one line, however long
        with open(p, "w", encoding="utf-8") as f:
            f.write(t)
        with os.fdopen(os.open(os.path.join(dst, "MEMORY.md"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"):
            pass
        # what is written about a character is the owner's: the folders and files only the owner's account reads, as make_character does
        for root, dirs, files in os.walk(dst):
            os.chmod(root, 0o700)
            for n in files:
                os.chmod(os.path.join(root, n), 0o600)
        problems = check_character(dst)
        if problems:
            raise ValueError("; ".join(problems))
    except BaseException:
        shutil.rmtree(dst, ignore_errors=True)
        raise
    return dst


def check_character(folder, voices=None):
    """What is wrong with a character folder (a list of sentences; empty when it can be used): it loads as a character, it is in
    the folder of its id, its text has no {{ }} left and no slot SOUL.md gives that nothing takes, and the line that names it
    is there."""
    from .characters import load_character  # characters reads this module too

    folder = os.path.abspath(folder)  # load_character reads a relative path against its repo, which is the folder's parent here
    problems = []
    try:
        c = load_character(folder, os.path.dirname(folder), voices)
    except (OSError, ValueError, yaml.YAMLError) as e:
        return [str(e)]
    if c["id"] != os.path.basename(os.path.normpath(folder)):
        problems.append(f"the folder is named {os.path.basename(os.path.normpath(folder))!r} but the id is {c['id']!r}")
    if "{{" in c["system"] or "}}" in c["system"]:
        problems.append("the text has a {{ }} that was not filled")
    used, soul = set(), _read(os.path.join(folder, "SOUL.md"))
    assemble(_read(shared_file(folder, "RULES.md")), _read(shared_file(folder, "HOUSE.md")), soul, used)
    for key in sorted(set(split_soul(soul)[2]) - used):
        problems.append(f"SOUL.md gives {key!r} to a line that RULES.md and HOUSE.md do not have")
    if not split_soul(soul)[0]:
        problems.append("SOUL.md has no opening (who the character is)")
    if c["name"] not in c["system"]:
        problems.append("the name is not in the text: SOUL.md's opening says who the character is with {name}")
    for k in ("heard_as", "heard_fix", "heard_call", "reactions", "holds", "ask_again"):
        if k in c and c[k] is not None and not isinstance(c[k], (list, dict)):
            problems.append(f"{k} is a list or a mapping")
    return problems


if __name__ == "__main__":  # python3 -m hearthside.companion.character_files new <profiles> <name> <personality> | check <folder> | copy <folder> <profiles> <id> [name]
    import sys

    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    try:
        if cmd == "new" and len(args) == 3:
            print(make_character(*args))
        elif cmd == "check" and len(args) == 1:
            bad = check_character(args[0])
            print("\n".join(bad) or "ok")
            sys.exit(1 if bad else 0)
        elif cmd == "copy" and len(args) in (3, 4):
            print(copy_character(*args))
        else:
            sys.exit(__doc__.split("\n")[0] + "\nusage: new <profiles> <name> <personality> | check <folder> | copy <folder> <profiles> <new id> [new name]")
    except ValueError as e:
        sys.exit(str(e))
