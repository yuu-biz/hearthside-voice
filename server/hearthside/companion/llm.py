"""The LLM interface (Protocol), the client of an OpenAI-compatible server (llama-server, or a proxy in front of it), and stuck-loop trimming."""
import json
import re
import urllib.request
from typing import Protocol

STUCK = re.compile(r"(.{1,12}?)\1{7,}$", re.S)


def unstick(text):
    """The text up to the second of the same few characters said 8 times over at its end (the model is stuck: 「ご、ご、ご、
    …」 up to max_tokens, seen in a 6,000-token conversation), else None. 「ーーーー」 and 「……」 are not words: left alone."""
    m = STUCK.search(text[-120:])
    if not m or not re.search(r"[ぁ-んァ-ヶ一-龠々A-Za-z0-9]", m.group(1)):
        return None
    whole = STUCK.search(text[-400:])
    return text[:max(0, len(text) - 400) + whole.start() + 2 * len(whole.group(1))]


class LanguageModel(Protocol):
    def stream(self, body, stop=None): ...
    def classify(self, body, timeout) -> str: ...
    def upstream(self, model, path, body) -> dict: ...
    def complete(self, body, timeout=None) -> tuple[str, dict]: ...


class ServerModel:
    def __init__(self, house):
        self.house = house

    @property
    def settings(self):
        return self.house.places.llm()  # {"url", "load_timeout_seconds"}

    def stream(self, body, stop=None):
        return stream(self.settings["url"], body, self.settings["load_timeout_seconds"], stop)

    def complete(self, body, timeout=None):
        return chat_once(self.settings["url"], body, self.settings["load_timeout_seconds"] if timeout is None else timeout)

    def classify(self, body, timeout):
        req = urllib.request.Request(self.settings["url"] + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as f:
            return json.load(f)["choices"][0]["message"]["content"]

    def upstream(self, model, path, body):
        """llama-server's own endpoints (/apply-template, /completion), through the proxy's /upstream/<model>."""
        req = urllib.request.Request(f"{self.settings['url']}/upstream/{model}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)


class PlaceModel(ServerModel):
    """The same, at a place of its own (an OpenAI-compatible server at url): a part that need not be where the conversation's head is."""
    def __init__(self, url, timeout):
        self.place = {"url": url.rstrip("/"), "load_timeout_seconds": timeout}

    @property
    def settings(self):
        return self.place


def stream(url, body, timeout, stop=None):
    """Yield ("delta", text) while the server streams, then ("end", {usage, timings, finish, first}). first: the timings
    that came with the first piece of text (llama-server sends them with every piece when the body asks timings_per_token:
    prompt_n, cache_n, prompt_ms of this request, even when it is stopped before its end), or None."""
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    usage, timings, finish, first = {}, {}, None, None
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            if stop and stop():
                finish = "stopped"
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                d = json.loads(payload)
            except ValueError:
                continue
            usage = d.get("usage") or usage
            timings = d.get("timings") or timings
            for c in d.get("choices", []):
                piece = (c.get("delta") or {}).get("content") or ""
                if piece:
                    if first is None and d.get("timings"):
                        first = d["timings"]
                    yield "delta", piece
                finish = c.get("finish_reason") or finish
    yield "end", {"usage": usage, "timings": timings, "finish": finish, "first": first}


def chat_once(url, body, timeout):
    """A whole answer (not streamed), for the summary."""
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps({**body, "stream": False}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    return d["choices"][0]["message"].get("content") or "", d.get("usage") or {}
