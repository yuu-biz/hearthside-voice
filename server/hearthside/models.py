"""The models and the programs the parts run, fetched on the owner's word (docs/models.md): hearthside ships none of them. The
ledger (models.toml beside this file, or one of the house's own) says for each where it comes from, how big it is, its SHA-256
and the licence its source states; `hearthside models fetch` shows that and asks before anything is fetched, fetches into a
.part file, checks the size and the hash, and only then puts it in place. Nothing is run from what was fetched here.

    hearthside models list [--dir D] [--check]       what the ledger has, what is here (--check: the hashes too)
    hearthside models fetch ID... [--dir D] [--yes]  fetch (shows the URLs, the sizes, the place and the licences first)
    hearthside models remove ID... [--dir D]         take them away (the folder of the models stays)

D: --dir, else HEARTHSIDE_MODELS, else ~/.local/share/hearthside/models. The settings to write come out after a fetch."""
import hashlib
import json
import os
import shutil
import sys
import tomllib
import urllib.request
import zipfile

LEDGER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models.toml")
DIR = "~/.local/share/hearthside/models"
PARTS = {"stt", "tts", "llm"}
CHUNK = 1 << 20


class LedgerError(ValueError):
    pass


def models_dir(d=None):
    return os.path.abspath(os.path.expanduser(d or os.environ.get("HEARTHSIDE_MODELS") or DIR))


def _inside(rel, what):
    """A path of the ledger: relative, below the folder, no .. (a ledger never writes outside it)."""
    if not isinstance(rel, str) or not rel or os.path.isabs(rel) or rel.startswith(("/", "\\")) or ".." in rel.replace("\\", "/").split("/"):
        raise LedgerError(f"{what}: {rel!r} is not a path inside the models' folder")
    return rel


def read_ledger(path=LEDGER):
    """{id: entry}, each checked: part, title, source, license, files [{url, path, size, sha256, unpack?}], write, settings."""
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise LedgerError(f"{path}: {e}") from None
    out = {}
    for mid, e in raw.items():
        where = f"[{mid}]"
        if not isinstance(e, dict):
            raise LedgerError(f"{where} is a table")
        if bad := sorted(set(e) - {"part", "title", "source", "license", "settings", "files", "write"}):
            raise LedgerError(f"{where}: unknown keys {bad}")
        for k in ("title", "source", "license"):
            if not isinstance(e.get(k), str) or not e[k]:
                raise LedgerError(f"{where} needs {k}")
        if e.get("part") not in PARTS:
            raise LedgerError(f"{where} part is one of {', '.join(sorted(PARTS))}")
        files = e.get("files") or []
        if not files or not isinstance(files, list):
            raise LedgerError(f"{where} has no files")
        for i, x in enumerate(files):
            w = f"{where} files[{i}]"
            if not isinstance(x, dict):
                raise LedgerError(f"{w} is a table")
            if bad := sorted(set(x) - {"url", "path", "size", "sha256", "unpack"}):
                raise LedgerError(f"{w}: unknown keys {bad}")
            if not str(x.get("url", "")).startswith("https://"):
                raise LedgerError(f"{w}: url is an https address")
            _inside(x.get("path"), w)
            if not isinstance(x.get("size"), int) or x["size"] <= 0:
                raise LedgerError(f"{w}: size is the number of bytes")
            if not isinstance(x.get("sha256"), str) or len(x["sha256"]) != 64 or set(x["sha256"]) - set("0123456789abcdef"):
                raise LedgerError(f"{w}: sha256 is 64 hex digits")
            if "unpack" in x:
                _inside(x["unpack"], w)
                if not x["path"].endswith(".zip"):
                    raise LedgerError(f"{w}: only a .zip is unpacked")
        for i, x in enumerate(e.get("write") or []):
            if not isinstance(x, dict) or set(x) != {"path", "text"} or not isinstance(x["text"], str):
                raise LedgerError(f"{where} write[{i}] is {{path, text}}")
            _inside(x["path"], f"{where} write[{i}]")
        if not isinstance(e.get("settings", {}), dict):
            raise LedgerError(f"{where} settings is a table")
        out[mid] = {"part": e["part"], "title": e["title"], "source": e["source"], "license": e["license"], "files": files,
                    "write": list(e.get("write") or []), "settings": dict(e.get("settings") or {})}
    return out


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(CHUNK):
            h.update(b)
    return h.hexdigest()


def size_text(n):
    for unit, k in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= k:
            return f"{n / k:.1f} {unit}"
    return f"{n} B"


def state(entry, d, check=False):
    """here (every file in place with its size; check: and its hash), part (some), none."""
    have = 0
    for x in entry["files"]:
        p = os.path.join(d, x["path"])
        if os.path.isfile(p) and os.path.getsize(p) == x["size"] and (not check or sha256_of(p) == x["sha256"]):
            have += 1
    return "here" if have == len(entry["files"]) else "part" if have else "none"


def settings_of(entry, d):
    """The settings the entry says to write, with {dir} as the folder."""
    def fill(v):
        if isinstance(v, str):
            return v.replace("{dir}", d)
        if isinstance(v, dict):
            return {k: fill(x) for k, x in v.items()}
        return v
    return fill(entry["settings"])


def _unpack(zpath, to):
    """A zip into the folder `to` (made new): every name inside it, none that climbs out; the run bits are kept."""
    tmp = to + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    root = os.path.realpath(tmp)
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            name = info.filename
            dest = os.path.realpath(os.path.join(tmp, name))
            if os.path.isabs(name) or not (dest == root or dest.startswith(root + os.sep)):
                shutil.rmtree(tmp, ignore_errors=True)
                raise LedgerError(f"{os.path.basename(zpath)}: {name!r} would land outside its folder")
            kind = (info.external_attr >> 16) & 0o170000
            if kind == 0o120000:  # a symbolic link (libspeech.so -> libspeech.so.4): made as one, never pointing out of the folder
                target = z.read(info).decode()
                there = os.path.realpath(os.path.join(os.path.dirname(dest), target))
                if os.path.isabs(target) or not there.startswith(root + os.sep):
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise LedgerError(f"{os.path.basename(zpath)}: the link {name!r} points outside its folder")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                os.symlink(target, dest)
                continue
            z.extract(info, tmp)
            mode = (info.external_attr >> 16) & 0o777
            if mode and not info.is_dir():
                os.chmod(dest, mode)
    shutil.rmtree(to, ignore_errors=True)
    os.replace(tmp, to)


def fetch_file(x, d, opener=urllib.request.urlopen, say=print):
    """One file into <d>/<path>, by way of <path>.part; ValueError when its size or hash is not the ledger's (the .part is removed)."""
    dest = os.path.join(d, x["path"])
    if os.path.isfile(dest) and os.path.getsize(dest) == x["size"] and sha256_of(dest) == x["sha256"]:
        say(f"  {x['path']}: もうあります（確かめました）")
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    h, got, step = hashlib.sha256(), 0, max(x["size"] // 10, CHUNK)
    req = urllib.request.Request(x["url"], headers={"User-Agent": "hearthside-models"})
    try:
        with opener(req, timeout=60) as r, open(part, "wb") as f:
            while b := r.read(CHUNK):
                got += len(b)
                if got > x["size"]:
                    raise ValueError(f"{x['path']}: more than the ledger's {x['size']} bytes")
                h.update(b)
                f.write(b)
                if got // step != (got - len(b)) // step:
                    say(f"  {x['path']}: {size_text(got)} / {size_text(x['size'])}")
        if got != x["size"]:
            raise ValueError(f"{x['path']}: {got} bytes, not the ledger's {x['size']}")
        if h.hexdigest() != x["sha256"]:
            raise ValueError(f"{x['path']}: the SHA-256 is not the ledger's (got {h.hexdigest()})")
    except BaseException:
        try:
            os.unlink(part)
        except OSError:
            pass
        raise
    os.chmod(part, 0o644)
    os.replace(part, dest)
    say(f"  {x['path']}: 取りました（大きさと SHA-256 を確かめました）")
    return dest


def fetch(ids, ledger, d, yes=False, ask=input, opener=urllib.request.urlopen, say=print):
    """Show what would come, ask (unless yes), fetch each file, unpack the zips, write the small files. -> {id: settings}."""
    if bad := [i for i in ids if i not in ledger]:
        raise LedgerError(f"no such entry: {', '.join(bad)} (there are: {', '.join(ledger)})")
    total = sum(x["size"] for i in ids for x in ledger[i]["files"])
    say(f"取得するもの (保存先: {d}、合計 {size_text(total)}):")
    for i in ids:
        e = ledger[i]
        say(f"- {i}: {e['title']}\n  配布元: {e['source']}\n  ライセンス: {e['license']}（使う前に配布元で確かめてください）")
        for x in e["files"]:
            say(f"  {x['url']}\n    -> {x['path']}（{size_text(x['size'])}）")
    if not yes:
        try:
            answer = ask("この内容で取得しますか？ [y/N] ")
        except EOFError:  # no terminal (a script, an agent): nothing was agreed to
            say("\n入力を読めないので、取得しませんでした。利用者がこの内容を了承していれば、--yes を付けて実行してください")
            return {}
        if answer.strip().lower() not in ("y", "yes"):
            say("取得しませんでした")
            return {}
    os.makedirs(d, exist_ok=True)
    out = {}
    for i in ids:
        e = ledger[i]
        say(f"{i}:")
        for x in e["files"]:
            p = fetch_file(x, d, opener, say)
            if "unpack" in x:
                _unpack(p, os.path.join(d, x["unpack"]))
                say(f"  {x['unpack']}/ に開きました")
        for w in e["write"]:
            p = os.path.join(d, w["path"])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(w["text"])
        out[i] = settings_of(e, d)
    return out


def remove(ids, ledger, d, say=print):
    """Take the entries' files (and what was unpacked or written) away; folders left empty go too. -> bytes freed."""
    if bad := [i for i in ids if i not in ledger]:
        raise LedgerError(f"no such entry: {', '.join(bad)}")
    freed = 0
    for i in ids:
        e = ledger[i]
        paths = [x["path"] for x in e["files"]] + [w["path"] for w in e["write"]]
        for rel in paths:
            for p in (os.path.join(d, rel), os.path.join(d, rel) + ".part"):
                if os.path.isfile(p):
                    freed += os.path.getsize(p)
                    os.unlink(p)
        for x in e["files"]:
            if "unpack" in x and os.path.isdir(u := os.path.join(d, x["unpack"])):
                freed += sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(u) for f in fs)
                shutil.rmtree(u)
        for rel in paths:  # the folders that held only these
            p = os.path.dirname(os.path.join(d, rel))
            while p.startswith(d + os.sep):
                try:
                    os.rmdir(p)
                except OSError:
                    break
                p = os.path.dirname(p)
        say(f"{i}: 消しました")
    return freed


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog="hearthside models", description="モデルと実行ファイルを、内容を表示し、確認してから取得する")
    p.add_argument("--ledger", default=LEDGER, help="取得リスト (既定: パッケージの models.toml)")
    sub = p.add_subparsers(dest="what", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--dir")
    ls.add_argument("--check", action="store_true", help="SHA-256 も確かめる (大きなファイルは時間がかかる)")
    f = sub.add_parser("fetch")
    f.add_argument("ids", nargs="+")
    f.add_argument("--dir")
    f.add_argument("--yes", action="store_true", help="確認せずに取得する (内容は表示する)")
    r = sub.add_parser("remove")
    r.add_argument("ids", nargs="+")
    r.add_argument("--dir")
    args = p.parse_args(argv)
    try:
        ledger = read_ledger(args.ledger)
        d = models_dir(args.dir)
        if args.what == "list":
            for i, e in ledger.items():
                st = {"here": "ある", "part": "一部", "none": "-"}[state(e, d, args.check)]
                print(f"{i}\t{e['part']}\t{size_text(sum(x['size'] for x in e['files']))}\t{st}\t{e['license']}\t{e['title']}")
            return 0
        if args.what == "remove":
            print(f"空いた容量: {size_text(remove(args.ids, ledger, d))}（保存先 {d} は残します）")
            return 0
        got = fetch(args.ids, ledger, d, args.yes)
        if got:
            print("設定に書く値（docs/models.md）:")
            for i, s in got.items():
                print(f"# {i}\n" + "\n".join(f"{k} = {json.dumps(v, ensure_ascii=False) if not isinstance(v, dict) else _inline(v)}" for k, v in s.items()))
        return 0
    except (LedgerError, ValueError, OSError) as e:
        sys.exit(f"hearthside models: {e}")
    except KeyboardInterrupt:
        sys.exit("hearthside models: 中止しました (途中の .part は消しました)")


def _inline(v):
    return "{ " + ", ".join(f"{k} = {json.dumps(x, ensure_ascii=False)}" for k, x in v.items()) + " }"
