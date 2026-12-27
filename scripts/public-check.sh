#!/bin/bash
# The check before anything goes public (docs/testing.md): looks through the files of hearthside for what
# belongs to the house they were made in, and stops at the first run that finds even one.
#
#   scripts/public-check.sh            every file git knows of in the tree
#   scripts/public-check.sh --all      the same (kept for the callers that said it when the house cut the files out by a list)
#   scripts/public-check.sh --history  also every file of every commit, every commit's message, and who wrote and committed each
#                                      (what a public history would show: a finding there means the history is not to go as it is)
#   scripts/public-check.sh --zip FILE [--known FILE]... [--name WORD]...
#                                      a zip that goes public (build.mjs --release of clients/desktop and clients/desktop-tauri), not the tree: every
#                                      file in it, the strings in its programs too (UTF-8 and UTF-16), and the names of this machine and its user.
#                                      --known: what others published (a zip or a file). A file that is byte for byte in one is not looked at; of a
#                                      program made from one (companion.exe from electron.exe), only the strings that are not in it. A program compiled
#                                      from this repository (hearthside.exe) is looked through whole. --name: one more name to look for (the user or the
#                                      machine that built it, when that was another one than this)
#   scripts/public-check.sh -v         also print the matching line (layer 1 only: a line of the private layer is never printed)
#   PUBLIC_CHECK_EXTRA_FILE=<file>     the private layer: one regular expression per line, "#" starts a comment. Without it, this house's
#                                      etc/hearthside/public-check-house.patterns is read when it exists (never part of what goes public)
#
# Exit 0: nothing found. Exit 1: found (file:line and the rule's name only, so no secret reaches a log). Exit 2: could not run.
#
# A file marked export-ignore (.gitattributes) stays out of what goes public (scripts/public-branch.sh): the rules look at it all the
# same, but not the doc: rules, which find what a public reader cannot open: a document that stays in the house, a link to nothing.
#
# Two layers. Layer 1 (here, goes public with the script) is shapes: a home folder, a tailnet's name, an address, a token, and
# the house's tools. Layer 2 (the file above, stays in the house) is words: names of people and places, what was heard wrong of the
# owner's voice, the house's own names. Neither holds a secret itself: tokens and addresses are found by their shape.
set -u
cd "$(dirname "$0")/.." || exit 2
exec python3 -I - "$@" <<'PY'
import getpass
import hashlib
import os
import re
import socket
import subprocess
import sys
import zipfile

args = sys.argv[1:]
verbose = "-v" in args
history = "--history" in args
bundle, known_files, more_names, rest = None, [], [], []
while args:
    a = args.pop(0)
    if a in ("--zip", "--known", "--name") and args:
        if a == "--zip":
            bundle = args.pop(0)
        elif a == "--name":
            more_names.append(args.pop(0))
        else:
            known_files.append(args.pop(0))
    else:
        rest.append(a)
for a in rest:
    if a not in ("-v", "--all", "--history"):
        print("usage: public-check.sh [--all] [--history] [-v] | --zip FILE [--known FILE]... [--name WORD]... [-v]", file=sys.stderr)
        sys.exit(2)

# What is let through, and why. Each is the whole word, taken out of a line before the rules look at it.
ALLOWED = {
    # 0.4.0 keeps these two for the clients that already use them; they go with 0.5 (C1, the service on its own).
    "portal_busy": "the error code a 0.3.x client reads when the server's own job holds the GPU",
    "portal=": "the log field of the worker's watcher that a monitor may read",
}

# (name, regular expression). `portal` is also checked in words, see below.
LAYER1 = [
    ("path:srv-ai", r"/srv/ai\b"),
    ("path:home-folder", r"/home/[A-Za-z0-9._-]+/"),
    ("path:users-folder", r"/Users/[A-Za-z0-9._-]+/"),
    ("path:windows-programs", r"[A-Z]:\\+Programs\\"),
    ("path:windows-user", r"(?i)\b[A-Z]:\\+Users\\+(?!Public\b)[^\\\s]{2,}"),
    ("path:workspace", r"~/workspace/"),
    ("net:tailnet-name", r"\.ts\.net\b"),
    ("net:tailnet-id", r"\btail(?=[0-9a-f]*[0-9])[0-9a-f]{4,}\b"),
    ("net:tailnet-ip", r"\b100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b"),
    ("house:repository-name", r"(?i)\b(?:mini-osore|osore-[0-9]+)\b"),
    ("secret:email", r"[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b|users\.noreply\.github\.com\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    ("secret:github-token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    ("secret:api-key", r"\b(?:sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})"),
    ("secret:private-key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("secret:aws-key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("secret:bearer", r"(?i)\bbearer\s+(?=[A-Za-z0-9._~+/-]*[0-9])(?=[A-Za-z0-9._~+/-]*[A-Za-z])[A-Za-z0-9._~+/-]{24,}"),
    ("house:token-file", r"pc-app\.token|(?<!docs/)companion-assistant(?!\.md)"),
    ("house:tools", r"(?i)\b(?:ai-portal|companion_host|companion_relay|gpu-guard|llama-swap|wake_orca)\b|portal\.toml"),
    ("house:bench-record", r"bench/companion-[a-z0-9-]+"),
    ("house:settings-file", r"etc/hearthside/desktop\.json|etc/portal/companion/profiles"),
    ("house:machine-name", r"(?i)\bmini\b|ミニ(?:の|で|は|が|に|を)"),
    ("house:portal", r"(?i)(?<![\w/.\x22\x27-])(?<!cd )portal(?![\w-]*/)|ポータル"),
    ("house:orca-muse", r"(?i)\b(?:orca|muse)\b"),
    ("house:owner-history", r"オーナー(?:の指示|の了承|がする手順|との会話|の追加感想|の試用|の声|の発言)"),
]

# Documents and numbers of the private repository (and of its list of work) that this one came from: nobody else can look them up.
PRIVATE_DOC = re.compile(r"(?i)grand-design|グランドデザイン|docs/(?:companion(?:-desktop|-app-plan|-split)?|gpu-scheduler)\.md|portal/static|\bitem [0-9]{2,}\b")
MD_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")

# A long run that looks made by chance (a token, a key): upper and lower letters and digits, 4 or more of each, no word-like run of
# lower letters. A line that says `public-check: not-secret` is a known one (a fixed mark, a picture of a test).
RANDOM = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9_-])")


def looks_random(line):
    if "public-check: not-secret" in line:
        return False
    for m in RANDOM.finditer(line):
        w = m.group(0)
        if sum(c.isupper() for c in w) >= 4 and sum(c.islower() for c in w) >= 4 and sum(c.isdigit() for c in w) >= 4 and not re.search(r"[a-z]{6,}", w):
            return True
    return False


# Pictures, sounds and models are findings by their names too (an SVG is text, and a recording may sit in one as data)
MEDIA = re.compile(r"(?i)\.(?:wav|mp3|m4a|ogg|opus|flac|aac|webm|mp4|mov|png|jpe?g|gif|webp|bmp|ico|svg|heic|gguf|safetensors|pt|pth|onnx|bin|ckpt|npz)$")

# Which files: every file git knows of
def tracked():
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


files = [] if bundle else tracked()


def not_exported():
    """The files that git archive leaves out (export-ignore)."""
    out = subprocess.run(["git", "check-attr", "-z", "--stdin", "export-ignore"], input="\0".join(files), capture_output=True, check=True, text=True).stdout.split("\0")
    return {path for path, _, value in zip(out[0::3], out[1::3], out[2::3]) if value == "set"}


kept_back = not_exported() if files else set()
KEPT_NAMES = re.compile("|".join(re.escape(os.path.basename(p)) for p in sorted(kept_back) if p != ".gitattributes") or r"(?!)")

# What is not looked at: tables made from public data, locked dependency lists, this script (a file that is not text is a finding)
SKIP_FILES = {"server/hearthside/stations.tsv", "server/hearthside/wards.tsv", "clients/desktop/package-lock.json", "scripts/public-check.sh"}
SKIP_DIRS = ("node_modules/", "__pycache__/", ".git/")

rules = [(n, re.compile(r)) for n, r in LAYER1]
extra = os.environ.get("PUBLIC_CHECK_EXTRA_FILE") or ("etc/hearthside/public-check-house.patterns" if os.path.exists("etc/hearthside/public-check-house.patterns") else "")
private = []
if extra:
    try:
        with open(extra, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                line = line.rstrip("\n")
                if line.strip() and not line.lstrip().startswith("#"):
                    private.append((f"private:{i}", re.compile(line)))
    except (OSError, re.error) as e:
        print(f"public-check: cannot read the private layer {extra}: {e}", file=sys.stderr)
        sys.exit(2)
USERINFO = re.compile(r"://[^\s/@]+@")
mask = re.compile("|".join(re.escape(w) for w in sorted(ALLOWED, key=len, reverse=True)))

found = 0
checked = 0
seen_blobs = commits = 0


def report(where, n, name, line=None):
    global found
    found += 1
    print(f"{where}:{n}: {name}" + (" (private layer)" if name.startswith("private:") else "") + (f"  | {line.strip()[:160]}" if verbose and line is not None and not name.startswith("private:") else ""))


def look_lines(where, text, but=None):
    """but(line): true for a line that is no finding here (asked only of a line that a rule finds: it may be slow)."""
    for n, line in enumerate(text.split("\n"), 1):
        if but and not (looks_random(line) or any(rx.search(line) for _, rx in rules + private)):
            continue
        if but and but(line):
            continue
        masked = mask.sub(" ", line)
        for name, rx in rules:
            # user:password@host in a URL is not an e-mail address; the other rules (and the private layer) still see the user's name
            if rx.search(USERINFO.sub("://", masked) if name == "secret:email" else masked):
                report(where, n, name, line)
        if looks_random(masked):
            report(where, n, "secret:random-token", line)
        for name, rx in private:
            if rx.search(masked):
                report(where, n, name)


def look(where, raw, path=None):
    """One file (its name is looked at as line 0: a folder named after one of the house's characters goes public too). -> 1 when read."""
    path = path or where
    for name, rx in rules + private:
        if rx.search(mask.sub(" ", path)):
            report(where, 0, name)
    if MEDIA.search(path):
        report(where, 0, "file:media")
        return 0
    # a picture, a sound or a text not in UTF-8: the rules cannot read it, and a voice or a photo may be the house's. It is a
    # finding, to be looked at by hand (and named in SKIP_FILES once it is known to be the project's own)
    try:
        text = None if b"\0" in raw[:4096] else raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None:
        report(where, 0, "file:not-text")
        return 0
    look_lines(where, text)
    return 1


def look_docs(where, text):
    """What a reader of the public tree could not open: only for the files that go there."""
    for n, line in enumerate(text.split("\n"), 1):
        if PRIVATE_DOC.search(line):
            report(where, n, "doc:private-repository", line)
        if KEPT_NAMES.search(line):
            report(where, n, "doc:not-exported", line)
        if where.endswith(".md"):
            for m in MD_LINK.finditer(line):
                to = os.path.normpath(os.path.join(os.path.dirname(where), m.group(1)))
                if not re.match(r"[a-z]+:", m.group(1)) and not os.path.exists(to):
                    report(where, n, "doc:missing-link", line)


def look_history():
    """Every file that any commit holds (each content once), each commit's message, and the names and addresses of who wrote it."""
    global seen_blobs, commits
    objs = subprocess.run(["git", "rev-list", "--objects", "--all"], capture_output=True, check=True, text=True).stdout.splitlines()
    blobs = {}
    for o in objs:
        sha, _, path = o.partition(" ")
        if path and sha not in blobs:
            blobs[sha] = path
    kinds = subprocess.run(["git", "cat-file", "--batch-check=%(objectname) %(objecttype)"], input="\n".join(blobs), capture_output=True, text=True, check=True).stdout.split("\n")
    blobs = {sha: blobs[sha] for sha, _, t in (k.partition(" ") for k in kinds if k) if t == "blob"}
    batch = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    for sha, path in blobs.items():
        batch.stdin.write(sha.encode() + b"\n")
        batch.stdin.flush()
        size = int(batch.stdout.readline().split()[2])
        raw = batch.stdout.read(size)
        batch.stdout.read(1)
        if path in SKIP_FILES or path.startswith(SKIP_DIRS) or any("/" + d in "/" + path for d in SKIP_DIRS):
            continue
        seen_blobs += 1
        look(f"history:{sha[:10]}:{path}", raw, path)
    batch.stdin.close()
    batch.wait()
    log = subprocess.run(["git", "log", "--all", "--format=%H%x00%an <%ae>%x00%cn <%ce>%x00%B%x01"], capture_output=True, check=True, text=True).stdout
    for entry in log.split("\x01"):
        parts = entry.strip("\n").split("\x00")
        if len(parts) < 4:
            continue
        commits += 1
        sha, author, committer, msg = parts[0][:10], parts[1], parts[2], parts[3]
        look_lines(f"history:{sha}:author", author)
        if committer != author:
            look_lines(f"history:{sha}:committer", committer)
        look_lines(f"history:{sha}:message", msg)


# In a zip: the programs that are made from a published one, and the picture that is drawn by code (clients/desktop/src/main/icons.mjs)
MADE_FROM = {"companion.exe": "electron.exe"}
OWN = ("hearthside.exe",)  # compiled from this repository
# What the libraries in it bring, taken out before the rules look: the words of the library that reads Office files and of the table of
# the brotli format, the marks of Tauri's own scripts, and an "address" that machine code makes by chance (no word of 3 letters on each side)
OWN_FINE = re.compile(r"\bmini (?:sector|stream|FAT)|<tr>mini\)|'sha256-[A-Za-z0-9+/]{43}='|(?<![A-Za-z0-9._%+-])(?:[A-Za-z0-9._%+-]{1,2}@[A-Za-z0-9.-]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]{1,2}\.[A-Za-z0-9.-]+)")
DRAWN = ("resources/app/icon.ico",)
COPYRIGHT = re.compile(rb"(?im)^(.*copyright .*?)<[^<>\s]+@[^<>\s]+>")
TEXT8 = re.compile(rb"[\t\x20-\x7e\x80-\xf4]{5,}")
TEXT16 = re.compile(rb"(?:[\t\x20-\x7e]\x00|[\x00-\xff][\x30-\x9f]){4,}")


def strings(raw):
    """What can be read in a program: UTF-8, and UTF-16 at even and odd places."""
    out = {m.group().decode("utf-8", "ignore") for m in TEXT8.finditer(raw)}
    for data in (raw, raw[1:]):
        out |= {m.group().decode("utf-16-le", "ignore") for m in TEXT16.finditer(data)}
    return out


def not_in(raw, base, size=512):
    """The parts of a program that its published one does not have, with a block on each side (a Windows program is laid out in blocks of 512)."""
    have = {base[i:i + size] for i in range(0, len(base), size)}
    new = [raw[i:i + size] not in have for i in range(0, len(raw), size)]
    keep = [any(new[max(0, i - 1):i + 2]) for i in range(len(new))]
    parts, start = [], None
    for i, k in enumerate([*keep, False]):
        if k and start is None:
            start = i
        elif not k and start is not None:
            parts.append(raw[start * size:i * size])
            start = None
    return parts


def look_zip(path):
    """Every file of a zip that goes public. -> (files, those that are byte for byte what others published)."""
    known, bases = {}, {}
    for k in known_files:
        if zipfile.is_zipfile(k):
            with zipfile.ZipFile(k) as z:
                for i in z.infolist():
                    if not i.is_dir():
                        raw = z.read(i)
                        known[hashlib.sha256(raw).hexdigest()] = i.filename
                        if i.filename in MADE_FROM.values():
                            bases[i.filename] = raw
        else:
            with open(k, "rb") as f:
                known[hashlib.sha256(f.read()).hexdigest()] = os.path.basename(k)
    # whoever builds it: this machine's name and the user's (a public name of the project is not one)
    for what, word in (("machine", socket.gethostname().split(".")[0]), ("user", getpass.getuser()), ("home", os.path.basename(os.path.expanduser("~"))), *(("builder", w) for w in more_names)):
        if len(word) >= 4 and word not in ("root", "runner", "user", "localhost"):
            rules.append((f"this-{what}", re.compile(rf"(?i)(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])")))
    total = same = 0
    with zipfile.ZipFile(path) as z:
        if z.comment:
            report(path, 0, "zip:comment")
        for i in z.infolist():
            for name, rx in rules + private:
                if rx.search(i.filename):
                    report(i.filename, 0, name)
            if i.is_dir():
                continue
            total += 1
            raw = z.read(i)
            if hashlib.sha256(raw).hexdigest() in known:
                same += 1
                continue
            short = i.filename.split("/", 1)[-1]
            if short.endswith((".asar", ".map", ".zip", ".token")) or os.path.basename(short).startswith(".env"):
                report(i.filename, 0, "file:not-to-be-here")
            elif MADE_FROM.get(short) in bases or short in DRAWN or short in OWN:
                base = bases.get(MADE_FROM.get(short), b"")
                found_here = set().union(*(strings(p) for p in (not_in(raw, base) if base else [raw])))
                if short in OWN:
                    found_here = {OWN_FINE.sub(" ", t) for t in found_here}
                look_lines(i.filename, "\n".join(sorted(found_here)), lambda t: t.encode() in base or t.encode("utf-16-le") in base)
            else:
                # the text of a library's license names its author, often with an address: published by them, and to be kept as it is
                look(i.filename, COPYRIGHT.sub(rb"\1", raw) if short.startswith("licenses/") else raw)
    return total, same


if bundle:
    try:
        total, same = look_zip(bundle)
    except (OSError, zipfile.BadZipFile) as e:
        print(f"public-check: cannot read {bundle}: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"public-check: {total} files in the zip ({same} byte for byte as published), {found} found" + (f" (private layer: {extra})" if private else " (layer 1 only)"))
    sys.exit(1 if found else 0)

for path in files:
    if path in SKIP_FILES or path.startswith(SKIP_DIRS) or any("/" + d in "/" + path for d in SKIP_DIRS):
        continue
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        continue
    read = look(path, raw)
    checked += read
    if read and path not in kept_back:
        look_docs(path, raw.decode("utf-8"))

if history:
    look_history()
print(f"public-check: {checked} files, {found} found" + (f" (private layer: {extra})" if private else " (layer 1 only)") + (f"; history: {seen_blobs} files of {commits} commits" if history else ""))
sys.exit(1 if found else 0)
PY
