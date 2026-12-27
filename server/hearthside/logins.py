"""The owner's browser without a token (docs/serve.md 「オーナーの画面」): a front on this machine that says who the user is in a
header (tailscale serve: Tailscale-User-Login) lets the owner in by that name, when [auth] owner_logins lists it.

The header is believed only when it can be told that the front set it: the connection comes from this machine (loopback) and
the local process that opened it runs as one of [auth] login_header_uids (tailscaled runs as root: 0). Another local user could
send the header too; where the process cannot be told (not Linux, not found), the header is not believed. With a token
(Authorization: Bearer) the token decides and the header is not looked at.

A browser that changes something by the header (not GET or HEAD) sends X-Hearthside-Request: 1, and an Origin, if any, of the
same host it asks: a page of another site cannot make the owner's browser do it (CSRF)."""
import ipaddress
import json
import os
import re
import socket
import struct
import tempfile
import threading
import time
import urllib.parse

HEADER = "Tailscale-User-Login"
MARK = "x-hearthside-request"


class Untrusted(PermissionError):
    """The owner's name, from somewhere that is not the front: not believed (401)."""


class NotThisPage(PermissionError):
    """A change by the owner's browser without the page's mark, or from another site (403)."""


def _hex4(host, port):
    return f"{struct.unpack('<I', socket.inet_aton(host))[0]:08X}:{port:04X}"


def _hex6(host, port):
    raw = socket.inet_pton(socket.AF_INET6, host)
    return "".join(f"{struct.unpack('<I', raw[i:i + 4])[0]:08X}" for i in range(0, 16, 4)) + f":{port:04X}"


def _read(path):
    with open(path) as f:
        return f.read()


def _owner_in(table, want):
    """The uid of the row whose (local, remote) is want, in the text of /proc/net/tcp; None when the row does not tell whose
    socket it is; LookupError when there is no such row. Only an established connection (01) that a program holds counts."""
    for line in table.splitlines()[1:]:
        p = line.split()
        if len(p) > 9 and (p[1], p[2]) == want:
            return int(p[7]) if p[3] == "01" and int(p[9]) != 0 else None
    raise LookupError("not listed")


def peer_uid(client, server, proc="/proc/net"):
    """The uid of the local process whose socket made the connection client -> server (loopback only), from /proc/net/tcp
    (or tcp6); None when it cannot be told, and None is never believed."""
    if not client or not server:
        return None
    try:
        ip = ipaddress.ip_address(client[0])
    except ValueError:
        return None
    if not ip.is_loopback:
        return None
    try:
        if ip.version == 4:
            want, table = (_hex4(client[0], int(client[1])), _hex4(server[0], int(server[1]))), "tcp"
        else:
            want, table = (_hex6(client[0], int(client[1])), _hex6(server[0], int(server[1]))), "tcp6"
        for _ in range(3):  # the table changes while it is read, and a row can be missed
            try:
                return _owner_in(_read(f"{proc}/{table}"), want)
            except LookupError:
                continue
    except (OSError, ValueError):
        return None
    return None


LOGIN_RE = re.compile(r"^[^\s\x00-\x1f]{1,200}$")


class LoginFile:
    """The owner's login names, a file of hearthside's own ([auth] logins, default <data>/logins.json; 600, its folder 700):
    `hearthside login add|remove|list`. Read again when it changes (no restart). Names only: nothing secret, but kept out of git
    and out of the settings, as the tokens are."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._seen, self._names = None, []

    def _read(self):
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            self._seen, self._names = None, []
            return []
        key = (st.st_mtime_ns, st.st_size)
        if key != self._seen:
            with open(self.path, encoding="utf-8") as f:
                x = json.load(f)
            items = x.get("logins", []) if isinstance(x, dict) else []
            self._names = [e for e in items if isinstance(e, dict) and isinstance(e.get("login"), str) and LOGIN_RE.match(e["login"])]
            self._seen = key
        return self._names

    def names(self):
        with self._lock:
            return {e["login"] for e in self._read()}

    def list(self):
        with self._lock:
            return [dict(e) for e in self._read()]

    def add(self, login, now=None):
        """-> False when it is there already."""
        login = str(login or "").strip()
        if not LOGIN_RE.match(login):
            raise ValueError("a login is one word (no spaces), up to 200 characters")
        with self._lock:
            items = list(self._read())
            if any(e["login"] == login for e in items):
                return False
            self._write(items + [{"login": login, "added": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))}])
        return True

    def remove(self, login):
        with self._lock:
            items = list(self._read())
            keep = [e for e in items if e["login"] != login]
            if len(keep) == len(items):
                return False
            self._write(keep)
        return True

    def _write(self, items):
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".logins-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:  # mkstemp makes it 600
                json.dump({"logins": items}, f, ensure_ascii=False, indent=1)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        self._seen = None


class OwnerLogins:
    """The owner's names: [auth] owner_logins and those of the login file (LoginFile, `hearthside login add`); login_header
    (Tailscale-User-Login), login_header_uids ([0]), origins (the page's own addresses, e.g. "https://home.example.net:8395";
    besides, an Origin of the host asked is the page's)."""

    def __init__(self, logins=(), header=HEADER, uids=(0,), origins=(), proc="/proc/net", file=None):
        self.listed, self.header, self.uids, self.origins, self.proc = set(logins), header.lower(), set(uids), set(origins), proc
        self.file = LoginFile(file) if isinstance(file, str) else file

    @classmethod
    def of(cls, section, file=None):
        x = section or {}
        return cls(x.get("owner_logins", []), x.get("login_header", HEADER), x.get("login_header_uids", [0]), x.get("origins", []), file=file)

    @property
    def logins(self):
        return self.listed | (self.file.names() if self.file else set())

    def __bool__(self):
        return bool(self.logins)

    def who(self, scope, headers, method):
        """The owner's login of this request, or None (not listed, not from the front). Raises PermissionError with the reason
        when it is the owner's name but cannot be believed (Untrusted), or a change is asked without the page's mark or from
        another site (NotThisPage, CSRF)."""
        login = headers.get(self.header)
        if not login or login not in self.logins:
            return None
        if peer_uid(scope.get("client"), scope.get("server"), self.proc) not in self.uids:
            raise Untrusted(f"{self.header} is believed only from the front on this machine (tailscale serve); send a token")
        if method not in ("GET", "HEAD"):
            if headers.get(MARK) != "1":
                raise NotThisPage("a browser's change needs the header X-Hearthside-Request: 1")
            origin = headers.get("origin")
            if origin and origin not in self.origins and urllib.parse.urlsplit(origin).netloc != headers.get("host", ""):
                raise NotThisPage(f"not from this page ({origin})")
        return login
