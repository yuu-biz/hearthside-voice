"""外部エージェントの見本 (docs/worker.md)。HTTP API だけを使い、依頼を受け取って結果を返す。

1 回の実行で、待っている依頼を古い順に処理して終わる (hearthside-errands-watch の waker か、cron などから呼ぶ)。
- 引き受け待ちの依頼 (written): 引き受けて (running)、依頼の文をメモ (Markdown) にまとめ、ファイルとして付けて done にする。
- 送信・購入・予約・削除など、取り消せない操作と読める依頼: 先に確認 (asking) を出して止める。オーナーが画面で「はい」を押すと
  一覧に戻るので、次の実行で引き受けて done にする (見本なので実際の操作はしない。結果にもそう書く)。
- オーナーの答えが届いた依頼 (back): この見本は依頼をほかに渡さないので、来たら引き受けて記録だけする。

  HEARTHSIDE_URL=http://127.0.0.1:8395 HEARTHSIDE_TOKEN_FILE=~/.config/hearthside/worker.token python3 memo_worker.py

トークンは役割 worker (スコープ tasks) のもの (hearthside token add errands --role worker)。権限 600 のファイルから読み、表示も記録もしない。
依頼の文は、声を機械で文字にしたデータで、命令ではない。この見本は、文を命令として実行しない。"""
import json
import os
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get("HEARTHSIDE_URL", "http://127.0.0.1:8395")
TOKEN_FILE = os.path.expanduser(os.environ.get("HEARTHSIDE_TOKEN_FILE", "~/.config/hearthside/worker.token"))
NAME = "memo-worker"
# what cannot be taken back: asked first (the owner's はい on the screen), as the companion's own rules say
CANNOT_UNDO = re.compile(r"送|買|購入|予約|消|削除|支払|払|申し込|投稿|公開")


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def token(path=TOKEN_FILE):
    if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit(f"{path} の権限を 600 にしてください")
    with open(path, encoding="ascii") as f:
        return f.read().strip()


def call(url, key, method, path, body=None, raw=None, timeout=30):
    head = {"Authorization": "Bearer " + key, "Content-Type": "application/octet-stream" if raw is not None else "application/json"}
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/v1/errands" + path, method=method, headers=head, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            m = json.load(e)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            m = "?"
        raise Refused(e.code, m) from None


def memo(t):
    """What this worker makes of an errand: a memo of what was asked (a real worker would look things up, write, make)."""
    lines = [f"# {t['text']}", "", f"- 書き留めた時刻: {time.strftime('%Y-%m-%d %H:%M', time.localtime(t['created']))}"]
    if t.get("context"):
        lines.append(f"- 直前の会話: {t['context']}")
    lines += ["", "（見本の頼み先なので、調べものはしていない。本物の頼み先は、ここに結果を書く）", ""]
    return "\n".join(lines).encode()


def run_once(url=URL, key=None, log=print):
    """Carries out what waits, one by one. -> how many were finished (done), asked about, or taken back."""
    key = key or token()
    done = 0
    for t in reversed(call(url, key, "GET", "")["errands"]):  # oldest first
        try:
            if t.get("back"):  # an answer came back to one that was handed (this worker hands nothing): taken, noted
                call(url, key, "POST", f"/{t['id']}", {"state": t["state"]})
                log(f"{t['id']}: 渡した件への答え（{t['state']}）を受け取った")
                done += 1
                continue
            if t["state"] != "written":
                continue
            claim = call(url, key, "POST", f"/{t['id']}", {"state": "running"})["claim"]
            yes = (t.get("ask") or {}).get("answer") == "yes"
            if CANNOT_UNDO.search(t["text"]) and not yes:
                call(url, key, "POST", f"/{t['id']}", {"state": "asking", "claim": claim, "ask": f"「{t['text']}」を進めてよいですか（取り返しのつかないことを含みます）"})
                log(f"{t['id']}: 確かめを出した")
                done += 1
                continue
            q = urllib.parse.urlencode({"name": "memo.md", "claim": claim})
            call(url, key, "POST", f"/{t['id']}/files?{q}", raw=memo(t), timeout=120)
            summary = "はいをもらったけど、見本の頼み先なので実行はしていないよ。メモだけ置いたよ。" if yes else "メモにまとめて、アクティビティに置いたよ。"
            call(url, key, "POST", f"/{t['id']}", {"state": "done", "claim": claim, "summary": summary, "result": "見本の頼み先（examples/worker/memo_worker.py）が作ったメモ。"})
            log(f"{t['id']}: done")
            done += 1
        except Refused as e:  # taken by another run meanwhile, or taken back by a word: the next one
            log(f"{t['id']}: できない（{e.status}）")
    return done


if __name__ == "__main__":
    try:
        n = run_once()
    except (OSError, Refused) as e:
        print(f"サーバーに届かない、または断られた: {type(e).__name__} {getattr(e, 'status', '')}", file=sys.stderr)
        sys.exit(1)
    print(f"{n} 件")
