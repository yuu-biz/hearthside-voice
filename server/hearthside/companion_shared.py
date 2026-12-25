"""What is the house's, not a character's: the errands, the timers, the weather's
place and its table. Until 0.3.9 they were in the folder of the profile the settings name (<data>/companion/luna/); from
0.3.10 on they are in <data>/companion/shared/, the same for every character.

The move is a rename of each, whole and unopened, done once: when shared/ is there it is never done again. A move cut
short (the server stopped in the middle) is in shared.moving/ and goes on from there the next time. `back` undoes it
(for the code before 0.3.10). scripts/companion-shared.py runs both by hand; the companion runs `move` when it starts.
Only the standard library: the script runs without the server's packages."""
import os
import re

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")  # a profile's id (companion.ID_RE)
SHARED = "shared"  # <data>/companion/shared/: no character may have this id (companion.load_character)
ITEMS = ("errands.json", "quick.json", "timers", "weather")
_MOVING = SHARED + ".moving"


def where(base):
    return os.path.join(base, "companion", SHARED)


def status(base, home):
    """{"moved": bool, "shared": [names in shared/], "left": [ITEMS still in the home profile's folder], "moving": bool}: names only."""
    root = os.path.join(base, "companion")
    new, old = os.path.join(root, SHARED), os.path.join(root, home)
    return {"moved": os.path.isdir(new), "moving": os.path.isdir(os.path.join(root, _MOVING)),
            "shared": sorted(x for x in ITEMS if os.path.lexists(os.path.join(new, x))),
            "left": sorted(x for x in ITEMS if os.path.lexists(os.path.join(old, x)))}


def move(base, home, log=lambda m: None):
    """Once: ITEMS from <data>/companion/<home>/ to <data>/companion/shared/ (renames). Returns the names moved. When
    shared/ is already there nothing is moved; what is still left in the home folder then (the code before 0.3.10 ran
    again) is said, and left as it is."""
    root = os.path.join(base, "companion")
    new, part, old = os.path.join(root, SHARED), os.path.join(root, _MOVING), os.path.join(root, home)
    if os.path.isdir(new):
        left = [x for x in ITEMS if os.path.lexists(os.path.join(old, x))]
        if left:
            log(f"companion: {', '.join(left)} in {old} are left as they are; {new} is used")
        return []
    os.makedirs(root, mode=0o700, exist_ok=True)
    os.makedirs(part, mode=0o700, exist_ok=True)
    moved = []
    for x in ITEMS:
        src, dst = os.path.join(old, x), os.path.join(part, x)
        if os.path.lexists(src) and not os.path.lexists(dst):
            os.rename(src, dst)
            moved.append(x)
    os.rename(part, new)
    if moved:
        log(f"companion: {', '.join(moved)} moved from {old} to {new} (the same for every character)")
    return moved


def back(base, home, log=lambda m: None):
    """Undo move: ITEMS from shared/ to the home folder again, and shared/ goes (it must hold nothing else then).
    Raises FileExistsError, and moves nothing, when the home folder has one of them already."""
    root = os.path.join(base, "companion")
    new, old = os.path.join(root, SHARED), os.path.join(root, home)
    if not os.path.isdir(new):
        return []
    there = [x for x in ITEMS if os.path.lexists(os.path.join(new, x))]
    clash = [x for x in there if os.path.lexists(os.path.join(old, x))]
    if clash:
        raise FileExistsError(f"{old} has {', '.join(clash)} already: nothing was moved")
    other = sorted(set(os.listdir(new)) - set(ITEMS))
    if other:
        raise FileExistsError(f"{new} has more than the shared items ({', '.join(other)}): nothing was moved")
    os.makedirs(old, mode=0o700, exist_ok=True)
    for x in there:
        os.rename(os.path.join(new, x), os.path.join(old, x))
    os.rmdir(new)
    log(f"companion: {', '.join(there) or 'nothing'} moved back from {new} to {old}")
    return there
