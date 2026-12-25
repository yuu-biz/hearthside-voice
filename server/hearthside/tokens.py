"""The tokens of a server of hearthside's own (hearthside serve; docs/serve.md): who may ask what, by a token each.

The file (600 in a 700 folder) keeps only a hash of each token (sha256), never the token: a token is shown once, when it is made
(`hearthside token add`), and cannot be read back. A lost token is removed and made again.

  role     scopes                       for
  owner    companion, generate, tasks   the owner's own screen: what sets the usual place, reads private voices
  client   companion                    the PC app, a phone, a speaker in a room
  page     generate                     a page with a token of its own
  worker   tasks                        who carries the errands out (hearthside-errands)

A client's token may also have the mark `answers` (`--answers`, or `hearthside token answers NAME on`): it may answer what an
errand asks (はい／中止) from its own screen, as the owner's page does (docs/serve.md). Only on the owner's own devices.

The file is read again when it changes: a token added or removed is in force at the next request, without a restart."""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time

from .web import ApiError

ROLES = {"owner": {"companion", "generate", "tasks"}, "client": {"companion"}, "page": {"generate"}, "worker": {"tasks"}}
ANSWERS = "answers"  # the mark (companion_routes.ANSWERS): a scope that no role has by itself
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def digest(token):
    return "sha256:" + hashlib.sha256(token.encode()).hexdigest()


class Client:
    def __init__(self, name, role, private_voices, answers=False):
        self.name, self.role = name, role
        self.scopes = set(ROLES[role]) | ({ANSWERS} if answers and role == "client" else set())
        self.owner = role == "owner"
        self.private_voices = bool(private_voices) or self.owner

    def __repr__(self):
        return f"Client({self.name!r}, {self.role!r})"


class TokenFile:
    """The file of tokens: add, list, remove (by name), and who a token is."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._seen = None  # (mtime_ns, size) of what _entries holds
        self._entries = []

    def _read(self):
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            self._seen, self._entries = None, []
            return []
        key = (st.st_mtime_ns, st.st_size)
        if key != self._seen:
            with open(self.path, encoding="utf-8") as f:
                x = json.load(f)
            entries = x.get("tokens", []) if isinstance(x, dict) else []
            self._entries = [e for e in entries if isinstance(e, dict) and e.get("role") in ROLES and str(e.get("hash", "")).startswith("sha256:")]
            self._seen = key
        return self._entries

    def _write(self, entries):
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".tokens-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:  # mkstemp makes it 600
                json.dump({"tokens": entries}, f, ensure_ascii=False, indent=1)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        self._seen = None

    def list(self):
        """The tokens without their hashes: [{"name", "role", "private_voices", "answers", "made"}]."""
        with self._lock:
            return [{**{k: e.get(k) for k in ("name", "role", "private_voices", "made")}, "answers": bool(e.get("answers"))} for e in self._read()]

    def add(self, name, role="client", private_voices=False, now=None, answers=False):
        """A new token for `name`: returned once (only its hash is kept). answers: the mark (a client's token only)."""
        if not NAME_RE.match(name or ""):
            raise ValueError("a name is letters, digits, . _ - (up to 64)")
        if role not in ROLES:
            raise ValueError(f"no such role {role!r} (roles: {', '.join(ROLES)})")
        if answers and role != "client":
            raise ValueError("only a client's token has the mark answers (the owner's answers already)")
        token = secrets.token_urlsafe(32)
        with self._lock:
            entries = list(self._read())
            if any(e.get("name") == name for e in entries):
                raise ValueError(f"{name} has a token already (remove it first)")
            entries.append({"name": name, "role": role, "private_voices": bool(private_voices), "hash": digest(token),
                            "made": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), **({"answers": True} if answers else {})})
            self._write(entries)
        return token

    def add_hash(self, name, role, sha256_hex, private_voices=False, answers=False, now=None):
        """A token made elsewhere, by its SHA-256 (64 hex digits): the client keeps its token (moving from another server that
        keeps the same hash). The token itself is never seen here."""
        h = str(sha256_hex or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", h):
            raise ValueError("a SHA-256 is 64 hex digits")
        if not NAME_RE.match(name or ""):
            raise ValueError("a name is letters, digits, . _ - (up to 64)")
        if role not in ROLES:
            raise ValueError(f"no such role {role!r} (roles: {', '.join(ROLES)})")
        if answers and role != "client":
            raise ValueError("only a client's token has the mark answers (the owner's answers already)")
        with self._lock:
            entries = list(self._read())
            if any(e.get("name") == name for e in entries):
                raise ValueError(f"{name} has a token already (remove it first)")
            if any(e.get("hash") == "sha256:" + h for e in entries):
                raise ValueError("that token is here already, under another name")
            entries.append({"name": name, "role": role, "private_voices": bool(private_voices), "hash": "sha256:" + h,
                            "made": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), **({"answers": True} if answers else {})})
            self._write(entries)

    def mark(self, name, answers):
        """Put the mark answers on the token of `name`, or take it off; the token stays. -> False: no such token."""
        with self._lock:
            entries = [dict(e) for e in self._read()]
            e = next((e for e in entries if e.get("name") == name), None)
            if e is None:
                return False
            if answers and e.get("role") != "client":
                raise ValueError("only a client's token has the mark answers (the owner's answers already)")
            if answers:
                e["answers"] = True
            else:
                e.pop("answers", None)
            self._write(entries)
            return True

    def remove(self, name):
        with self._lock:
            entries = self._read()
            left = [e for e in entries if e.get("name") != name]
            if len(left) == len(entries):
                return False
            self._write(left)
            return True

    def who(self, token):
        """The client of a token, or None."""
        if not token:
            return None
        h = digest(token)
        with self._lock:
            entries = self._read()
        found = None
        for e in entries:  # every one compared, in constant time each
            if hmac.compare_digest(str(e["hash"]), h):
                found = e
        return Client(found["name"], found["role"], found.get("private_voices"), bool(found.get("answers"))) if found else None


class TokenAuth:
    """companion_ports.Auth of the token file: `client` (scope companion), `need(*scopes)`, `owner`, `who(request)`. logins
    (hearthside.logins.OwnerLogins): the owner's browser by the front's header, without a token (none: tokens only)."""

    def __init__(self, path, logins=None):
        from fastapi import Request
        self.file = TokenFile(path)
        self.logins = logins

        def who(request):
            authorization = request.headers.get("authorization", "")
            scheme, _, token = authorization.partition(" ")
            if authorization:
                c = self.file.who(token.strip()) if scheme.lower() == "bearer" else None
                if c is None:
                    raise ApiError(401, "unauthenticated", "the token is not valid")
                return c
            if self.logins:
                from .logins import NotThisPage, Untrusted
                try:
                    login = self.logins.who(request.scope, request.headers, request.method)
                except Untrusted as e:
                    raise ApiError(401, "untrusted_login", str(e)) from None
                except NotThisPage as e:
                    raise ApiError(403, "csrf", str(e)) from None
                if login:
                    c = Client(login, "owner", True)
                    c.login = login
                    return c
            raise ApiError(401, "unauthenticated", "a token is needed (Authorization: Bearer <token>)")

        def need(*scopes):
            def dep(request: Request):
                c = who(request)
                if not c.scopes & set(scopes):
                    raise ApiError(403, "forbidden", f"this token may not do this (needs {' or '.join(scopes)})")
                return c
            dep.scopes = scopes
            return dep

        self.need, self.who = need, who
        self.client = need("companion")

    @staticmethod
    def owner(c):
        return bool(getattr(c, "owner", False))
