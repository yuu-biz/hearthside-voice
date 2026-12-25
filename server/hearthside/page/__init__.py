"""The owner's page of hearthside serve (docs/serve.md 「オーナーの画面」): the errands and the answer to what they ask, the record,
the settings, on the API v1 of the same server. Served at / with its files under /page/; they say nothing of the conversation and
need no token (what they read does). A strict policy: its own scripts and styles only, nothing from elsewhere, never in a frame."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"page.js": "text/javascript; charset=utf-8", "core.mjs": "text/javascript; charset=utf-8", "page.css": "text/css; charset=utf-8"}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; "
          "form-action 'self'; frame-ancestors 'none'")
HEADERS = {"Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
           "X-Frame-Options": "DENY"}


def routes(app, ApiError):
    from fastapi.responses import Response

    def send(name, kind):
        with open(os.path.join(HERE, name), "rb") as f:
            return Response(f.read(), media_type=kind, headers=HEADERS)

    @app.get("/", include_in_schema=False)
    def page():
        return send("index.html", "text/html; charset=utf-8")

    @app.get("/page/{name}", include_in_schema=False)
    def page_file(name: str):
        if name not in FILES:
            raise ApiError(404, "not_found", "no such file")
        return send(name, FILES[name])
