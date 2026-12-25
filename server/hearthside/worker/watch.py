"""頼みごとが入ったら、受ける側を数秒で起こす常駐（hearthside-errands-watch。systemd の user サービスなど、docs/worker.md）。

一覧のファイルは更新時刻だけを見る（中身は開かない）。変わったとき（と 60 秒ごと）に、API で待っている件を聞く。
待っている件: 書き留めた件と、渡した件に返ってきたオーナーの答え（back。渡した先に伝える）。
- 同じ件では 1 回だけ起こす（ID と更新時刻で覚える。起動し直しても忘れない）
- 起こせなかったら 15・30・60・120・300 秒あけて、起こせるまで試す。その間は「受け手がいる」とみなされない聞き方をする
- 起こしても引き受けられないままなら、10 分・40 分・160 分…とあけてもう一度起こす（間をあけるのは、無駄に起こし続けないため）
引き受けたまま 30 分音沙汰のない件を一覧に戻すのは、コンパニオンの側（server/hearthside/errands.py）。
文は記録に出さない。

この家のもの（起こす部品の名前と、頼みごとの一覧のファイル）は外から入れる: 環境変数 ERRANDS_WAKER・ERRANDS_FILES、
無ければ ERRANDS_HOUSE が指す家の設定（JSON: {"waker": 起こす部品, "files": 一覧のファイルの glob, "token": トークンのファイル, "state": 起こした記録のファイル}）。
起こす部品は、wake() を持つモジュールの名前か、その .py のファイル（相対なら家の設定のファイルから見た場所）。
起こす部品が無ければ、起こせないと記録に書いて待つ。"""
import glob
import importlib
import importlib.util
import json
import os
import signal
import sys
import time

from hearthside.worker import cli

HOUSE, house = cli.HOUSE, cli.house


WAKER = os.environ.get("ERRANDS_WAKER", house().get("waker", ""))
FILES = os.environ.get("ERRANDS_FILES", house().get("files", ""))
STATE = os.path.expanduser(os.environ.get("ERRANDS_STATE", house().get("state", "~/.local/state/hearthside/woken.json")))
TICK_S, ASK_S, AGAIN_S = 1.0, 60.0, 600.0
BACKOFF = (15, 30, 60, 120, 300)


def log(m):
    print(m, flush=True)


class Watch:
    def __init__(self, wake, waiting, state=STATE, now=time.time):
        self.wake, self.waiting, self.path, self.now = wake, waiting, state, now
        self.fails, self.retry_at = 0, 0.0
        try:
            with open(state, encoding="ascii") as f:
                self.woken = json.load(f)  # "id:updated" -> [when the worker was woken for it, how many times]
        except (OSError, ValueError):
            self.woken = {}

    def look(self):
        """Wakes the worker once for all that wait and have not been woken for."""
        now = self.now()
        ts = self.waiting(worker=not self.fails)  # OSError: the server is away; looked at again later
        keys = {f"{t['id']}:{t['updated']:.3f}": t for t in ts}
        due = []
        for k in keys:
            at, n = self.woken.get(k, (0, 0))
            if not n or now - at >= AGAIN_S * 4 ** (n - 1):
                due.append(k)
        if not due or now < self.retry_at:
            return
        err = self.wake()
        if err:
            self.retry_at = now + BACKOFF[min(self.fails, len(BACKOFF) - 1)]
            self.fails += 1
            log(f"wake=failed tries={self.fails} next={self.retry_at - now:.0f}s reason={err}")
            return
        self.fails, self.retry_at = 0, 0.0
        self.woken = {k: v for k, v in self.woken.items() if k in keys} | {k: [now, self.woken.get(k, (0, 0))[1] + 1] for k in due}
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="ascii") as f:
            json.dump(self.woken, f)
        os.replace(self.path + ".tmp", self.path)
        log(f"wake=ok waiting={len(keys)} new={len(due)} after={now - max(keys[k]['updated'] for k in due):.1f}s")


def mtimes():
    out = []
    for p in glob.glob(FILES):
        try:
            out.append((p, os.stat(p).st_mtime_ns))
        except OSError:
            pass
    return out


def waker(name, house=None):
    """The house's part that wakes the worker: a module's name, or its .py file (relative: to the house's settings file)."""
    if not name.endswith(".py"):
        return importlib.import_module(name)
    path = os.path.join(os.path.dirname(os.path.abspath(house or HOUSE or ".")), os.path.expanduser(name))
    spec = importlib.util.spec_from_file_location("house_waker", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def no_waker():
    return "no waker (ERRANDS_WAKER, or house.json's waker)"


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    w = Watch(waker(WAKER).wake if WAKER else no_waker,
              lambda worker: sum(cli.waiting(worker), []))
    seen, asked = None, 0.0
    log(f"started waker={WAKER or '-'}")
    while True:
        m, now = mtimes(), time.time()
        if m != seen or now - asked >= ASK_S or (w.retry_at and now >= w.retry_at):
            seen, asked = m, now
            try:
                w.look()
            except (OSError, cli.Refused) as e:
                log(f"portal={type(e).__name__}{getattr(e, 'status', '')}")
                seen = None if isinstance(e, cli.Refused) else seen
                time.sleep(10)
        time.sleep(TICK_S)


if __name__ == "__main__":
    main()
