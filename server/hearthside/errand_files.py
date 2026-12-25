"""Files a worker puts with what it made, kept with an errand (T2: hearthside-errands done --file; the API's errands.file_put and
errands.file). <the errands' folder>/errand-files/<id>/<n>, 600 in 700 folders; they go when their errand goes off the list."""
import os
import re
import secrets
import time

# files a worker puts with what it made (T2): <the errands' folder>/errand-files/<id>/<n> (600, in 700 folders), at most these
FILE_MAX_BYTES = 20 * 1024 * 1024
FILES_MAX = 10
FILE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
              ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8", ".csv": "text/csv; charset=utf-8"}


def file_type(name, head):
    """The type of a file by its name and its first bytes (both must agree), or None: not one that is kept."""
    ext = os.path.splitext(name.lower())[1]
    t = FILE_TYPES.get(ext)
    if not t:
        return None
    magic = {"image/png": head.startswith(b"\x89PNG\r\n\x1a\n"), "image/jpeg": head.startswith(b"\xff\xd8\xff"),
             "image/gif": head[:6] in (b"GIF87a", b"GIF89a"), "image/webp": head[:4] == b"RIFF" and head[8:12] == b"WEBP",
             "application/pdf": head.startswith(b"%PDF-")}
    if t in magic:
        return t if magic[t] else None
    try:  # text: UTF-8 (the first bytes may end in the middle of a letter)
        head.decode("utf-8")
    except UnicodeDecodeError as e:
        if e.start < len(head) - 3:
            return None
    return t if b"\x00" not in head else None


def file_name(name):
    """What is kept of a file's name: its last part, without what a path or a header could use."""
    n = re.sub(r"[\x00-\x1f\x7f\"<>|:*?]", "", re.split(r"[\\/]", (name or "").strip())[-1])[:80].strip(". ")
    return n or "file"


class ErrandFiles:
    """The files part of Errands (errands.py): it has path, lock, items, _find and _save."""

    def files_dir(self, tid=None):
        d = os.path.join(os.path.dirname(self.path), "errand-files")
        return os.path.join(d, tid) if tid else d

    def add_file(self, tid, claim, name, src):
        """Keep the file at src (moved here) with the errand, for the one who holds its claim while it runs (or is handed). Returns
        the file's entry {n, name, type, size}; KeyError (no such errand), ValueError (not yours, not now, too many, not a kept type)."""
        size = os.path.getsize(src)
        with open(src, "rb") as f:
            head = f.read(16)
        name = file_name(name)
        ctype = file_type(name, head)
        with self.lock:
            t = self._find(tid)
            if t["state"] not in ("running", "handed"):
                raise ValueError(f"files go with a running errand, not {t['state']}")
            if not (claim and secrets.compare_digest(claim.encode(), t.get("claim", "").encode())):
                raise ValueError("not yours: taken by another run")
            files = t.setdefault("files", [])
            if len(files) >= FILES_MAX:
                raise ValueError(f"at most {FILES_MAX} files")
            if size > FILE_MAX_BYTES:
                raise ValueError(f"at most {FILE_MAX_BYTES // (1024 * 1024)} MB")
            if not ctype:
                raise ValueError("a picture (png, jpg, gif, webp), a pdf or a text (txt, md, csv) only, its name and its contents agreeing")
            n = max((f["n"] for f in files), default=0) + 1
            d = self.files_dir(tid)
            os.makedirs(d, mode=0o700, exist_ok=True)
            os.chmod(os.path.dirname(d), 0o700)
            dst = os.path.join(d, str(n))
            os.replace(src, dst)
            os.chmod(dst, 0o600)
            f = {"n": n, "name": name, "type": ctype, "size": size}
            files.append(f)
            t["updated"] = time.time()
            self._save()
            return dict(f)

    def file(self, tid, n):
        """(path, entry) of a file kept with an errand; KeyError when there is none."""
        with self.lock:
            f = next((f for f in self._find(tid).get("files") or [] if f["n"] == n), None)
        if not f:
            raise KeyError(n)
        return os.path.join(self.files_dir(tid), str(n)), dict(f)

    def _sweep_files(self):
        d, ids = self.files_dir(), {t["id"] for t in self.items}
        if os.path.isdir(d):
            for x in os.listdir(d):
                if x not in ids and os.path.isdir(os.path.join(d, x)):
                    self._drop_files(x)

    def _drop_files(self, tid):
        d = self.files_dir(tid)
        if os.path.isdir(d):
            for x in os.listdir(d):
                os.unlink(os.path.join(d, x))
            os.rmdir(d)
