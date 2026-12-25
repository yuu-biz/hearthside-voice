"""A stand-in for the head (an OpenAI-compatible /v1/chat/completions) for the trial without a model (docker/compose.yaml, the
profile fake): every reply is the same few sentences, streamed as llama-server streams them; what is not streamed (a summary,
the intent of a short line) gets one short line. Nothing that is sent to it is kept or logged.

    python -m hearthside.testing.fake_head [--listen 127.0.0.1:8080]"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = ["こんにちは。", "これはお試しの返事だよ。", "本物の LLM をつなぐと、ちゃんと答えるね。"]
ONCE = "talk"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/health", "/v1/models"):
            return self.send(200, {"status": "ok", "data": [{"id": "fake"}]})
        self.send(404, {"error": {"message": "not here"}})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send(404, {"error": {"message": "not here"}})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        except ValueError:
            return self.send(400, {"error": {"message": "not JSON"}})
        if not body.get("stream"):
            return self.send(200, {"choices": [{"message": {"content": ONCE}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        chunks = [{"choices": [{"delta": {"content": x}}]} for x in REPLY]
        chunks.append({"choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": len(REPLY)}, "timings": {"predicted_n": len(REPLY)}})
        data = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        self.send(200, data.encode(), "text/event-stream")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fake_head", description=__doc__.split("\n")[0])
    ap.add_argument("--listen", default="127.0.0.1:8080")
    a = ap.parse_args(argv)
    host, _, port = a.listen.rpartition(":")
    httpd = ThreadingHTTPServer((host or "127.0.0.1", int(port)), Handler)
    print(f"fake head on {host}:{port}", file=sys.stderr)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
