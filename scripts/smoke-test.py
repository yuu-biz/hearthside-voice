#!/usr/bin/env python3
"""hearthside が動くかを、API を順に呼んで確かめる。標準ライブラリーだけで動く (ダミー部品で試すときは、hearthside の入った Python で動かす)。

  <prefix>/app/bin/python scripts/smoke-test.py          ダミーの LLM・音声認識・音声合成でサーバーを一時的に起動して確かめる。
                                                         空いているポート 2 つ (--ports 18395,18396 で指定できる) と一時フォルダーを使い、
                                                         終わると全部消す。設定とデータには触れない
  python3 scripts/smoke-test.py --url http://127.0.0.1:8395 --token-file F [--wav 録音.wav]
                                                         動いているサーバーを確かめる。「こんにちは」の 1 往復が会話の記録に残る

F は、hearthside token add 名前 --private-voices で作ったトークンだけを書いたファイル (権限 600)。トークンは表示しない。--wav を付けると、その録音を文字にできるかも見る。
全部通れば終了コード 0、どこかで失敗すれば 1。"""
import argparse
import io
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Failed(Exception):
    pass


def call(url, path, token=None, body=None, raw=None, timeout=120):
    headers = {"Authorization": "Bearer " + token} if token else {}
    data = raw
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    req = urllib.request.Request(url + path, data=data, headers=headers, method="GET" if data is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        raise Failed(f"{path}: つながりません ({e})") from None


def good(url, path, *a, **k):
    status, data = call(url, path, *a, **k)
    if status != 200:
        raise Failed(f"{path}: HTTP {status} {data.decode(errors='replace')[:400]}")
    return data


def check(url, token, wav, start_wait):
    health = json.loads(good(url, "/api/v1/health"))
    print(f"OK  サーバーが応答した (版 {health.get('version')})")
    if call(url, "/api/v1/device")[0] != 401:
        raise Failed("トークンなしの呼び出しが 401 になりません")
    print("OK  トークンなしの呼び出しは断られた (401)")
    print(f"OK  トークンが使えた (キャラクター: {json.loads(good(url, '/api/v1/device', token))['name']})")

    called = json.loads(good(url, "/api/v1/device/summon", token, {}))
    if called.get("state") == "busy":
        raise Failed(f"GPU が使用中で会話を始められません: {called.get('message')}")
    until = time.time() + start_wait
    while True:
        view = json.loads(good(url, "/api/v1/device", token))
        if view.get("state") == "ready":
            break
        if view.get("state") == "error":
            raise Failed("会話を始められません。理由は hearthside serve のログの「companion did not start」の行にあります")
        if time.time() > until:
            raise Failed(f"{start_wait} 秒待っても会話の準備が終わりません (state: {view.get('state')})")
        time.sleep(0.5)
    print("OK  会話の準備ができた (LLM と音声合成)")

    events = [json.loads(x[5:]) for x in good(url, "/api/v1/conversation/chat", token, {"text": "こんにちは"}).decode().splitlines() if x.startswith("data:")]
    wrong = [e for e in events if e.get("type") == "error"]
    said = "".join(e["text"] for e in events if e.get("type") == "sentence")
    if wrong or not said:
        raise Failed(f"LLM の返事がありません: {wrong or [e.get('type') for e in events]}")
    print(f"OK  LLM が返事をした: {said[:80]}")
    clips = [e["url"] for e in events if e.get("type") == "audio"]
    if not clips:
        raise Failed("返事の音声がありません")
    status, clip = call(url, "/api/v1/" + clips[0].removeprefix("/api/v1/"), token)
    if status == 404:
        raise Failed("返事の音声を受け取れません (HTTP 404)。トークンを --private-voices 付きで作り直してください (docs/serve.md)")
    if status != 200:
        raise Failed(f"返事の音声を受け取れません (HTTP {status})")
    with wave.open(io.BytesIO(clip)) as w:
        seconds, frames = w.getnframes() / w.getframerate(), w.readframes(w.getnframes())
    print(f"OK  返事の音声を受け取れた ({seconds:.1f} 秒{'' if any(frames) else '。無音: 音声合成がダミーのとき'})")

    if wav:
        heard = json.loads(good(url, "/api/v1/conversation/listen", token, raw=wav))
        if not heard.get("text"):
            raise Failed(f"録音を文字にできません: {heard.get('reason')} {heard.get('message') or ''}")
        print(f"OK  録音を文字にした: {heard['text'][:80]}")
    else:
        print("--  音声認識は確かめていない (--wav で録音を渡す)")


def tone():
    """2 秒の合成音。ダミーの音声認識は、中身に関係なく決まった文を返す。"""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(int(9000 * math.sin(i * 0.09) * (0.6 + 0.4 * math.sin(i * 0.002))).to_bytes(2, "little", signed=True) for i in range(32000)))
    return out.getvalue()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


CONFIG = """[server]
listen = "127.0.0.1:{port}"
data = "{dir}/data"
profiles = "{repo}/examples/house/profiles"
[llm]
url = "http://127.0.0.1:{llm}"
[voice]
worker = ["{{python}}", "-m", "hearthside.testing.fake_companion_tts"]
[ears]
worker = ["{{python}}", "-m", "hearthside.testing.fake_stt_worker"]
[companion]
profile = "luna"
model = "fake"
prime = false
first_alone = false
"""


def trial(ports):
    try:
        import hearthside  # noqa: F401
    except ImportError:
        raise Failed(f"この Python ({sys.executable}) に hearthside が入っていません。scripts/install.sh の後に <prefix>/app/bin/python で動かしてください") from None
    d = tempfile.mkdtemp(prefix="hearthside-smoke-")
    running = []
    try:
        port, llm = ports or (free_port(), free_port())
        config, log = os.path.join(d, "config.toml"), os.path.join(d, "server.log")
        with open(config, "w", encoding="utf-8") as f:
            f.write(CONFIG.format(port=port, llm=llm, dir=d, repo=REPO))
        made = subprocess.run([sys.executable, "-m", "hearthside.cli", "token", "add", "smoke", "--private-voices", "--config", config], capture_output=True, text=True)
        if made.returncode:
            raise Failed(made.stderr.strip())
        with open(log, "w", encoding="utf-8") as f:
            running.append(subprocess.Popen([sys.executable, "-m", "hearthside.testing.fake_head", "--listen", f"127.0.0.1:{llm}"], stdout=f, stderr=f))
            running.append(subprocess.Popen([sys.executable, "-m", "hearthside.cli", "serve", "--config", config], stdout=f, stderr=f))
        url = f"http://127.0.0.1:{port}"
        for _ in range(120):
            try:
                call(url, "/api/v1/health")
                break
            except Failed:
                if running[1].poll() is not None:
                    break
                time.sleep(0.25)
        try:
            check(url, made.stdout.strip().splitlines()[-1], tone(), 60)
        except Failed:
            with open(log, encoding="utf-8") as f:
                print("--- サーバーのログの終わり ---\n" + f.read()[-3000:], file=sys.stderr)
            raise
    finally:
        for p in reversed(running):
            p.terminate()
        for p in running:
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(d, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url")
    p.add_argument("--token-file")
    p.add_argument("--wav")
    p.add_argument("--ports", help="お試しのサーバーとダミーの LLM が使うポート (例: 18395,18396。既定は空いているポート)")
    p.add_argument("--wait", type=int, default=180, help="会話の準備を待つ秒数 (既定 180)")
    a = p.parse_args()
    if bool(a.url) != bool(a.token_file) or (a.wav and not a.url):
        p.error("--url と --token-file は一緒に指定します。--wav はその 2 つと使います")
    if a.ports and (a.url or not re.fullmatch(r"\d{4,5},\d{4,5}", a.ports)):
        p.error("--ports は、--url を付けないときに「ポート,ポート」の形で指定します")
    try:
        if a.url:
            with open(os.path.expanduser(a.token_file), encoding="utf-8") as f:
                token = f.read().strip()
            wav = None
            if a.wav:
                with open(a.wav, "rb") as f:
                    wav = f.read()
            check(a.url.rstrip("/"), token, wav, a.wait)
        else:
            trial(tuple(map(int, a.ports.split(","))) if a.ports else None)
    except (Failed, OSError) as e:
        print(f"NG  {e}", file=sys.stderr)
        return 1
    print("全部通りました" + ("" if a.url else " (ダミー部品。本物の LLM・音声認識・音声合成は確かめていません)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
