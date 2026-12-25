"""hearthside's server of its own (hearthside serve; docs/serve.md): the companion, the PC app's paths and the
conversation's paths (hearthside.desk, hearthside.api) on a web server, from one settings file (hearthside.config_file), with the
tokens of hearthside.tokens. No house around it is needed; a house gives its own parts in [house].

It listens on this machine only (127.0.0.1) unless the file says otherwise: put a front before it (a reverse proxy, tailscale
serve) rather than opening it to a network."""
import asyncio
import logging
from contextlib import asynccontextmanager

from . import __version__, api, companion as C, companion_ports as ports, config_file, desk as D, web
from .logins import OwnerLogins
from .tokens import TokenAuth

log = logging.getLogger("hearthside")
EVERY = 30  # seconds between the rounds of housekeeping (the workers' idle time, the desk's timers)


class Server:
    """What one settings file makes: .house, .companion, .desk, .relay, .app.

    A house of [house] house (one callable: Config -> companion_ports.House) may give, besides the ports:
      reserved()         what keeps the resident client from waking the companion now (Desk), or None
      may_start(c)       called before a start by client c (hearthside.api): raise web.ApiError to refuse
      relay(companion)   what answers talk?to=relay (a writer outside), or None
      started(server)    called once the server is up; stopped(server) as it stops"""

    def __init__(self, cfg, logf=None):
        self.cfg = cfg
        self.logf = logf or log.info
        self.house = cfg.part("house") or ports.House(config_file.FilePlaces(cfg), gate=cfg.part("gate"), voices=cfg.part("voices"),
                                                      launcher=cfg.part("launcher"), status=cfg.part("status"), auth=cfg.part("auth"))
        if self.house.auth is None:
            self.house.auth = TokenAuth(cfg.tokens, OwnerLogins.of(cfg.raw["auth"], cfg.logins))
        self.companion = C.Companion(self.house, self.logf, stt_cmd=config_file.ears_worker(cfg))
        self.desk = D.Desk(self.house, self.companion, self.logf, getattr(self.house, "reserved", None) or (lambda: None))
        make_relay = getattr(self.house, "relay", None)
        self.relay = make_relay(self.companion) if make_relay else None
        self.app = self._app()

    def _app(self):
        from fastapi import FastAPI
        from fastapi.responses import FileResponse

        @asynccontextmanager
        async def lifespan(app):
            D.watch_exit()
            task = asyncio.create_task(self._housekeeping())
            hook = getattr(self.house, "started", None)
            if hook:
                await asyncio.to_thread(hook, self)
            self.logf(f"hearthside {__version__} ready on {self.cfg.host}:{self.cfg.port}")
            yield
            task.cancel()
            await asyncio.to_thread(self.companion.stop, "server stopping")
            hook = getattr(self.house, "stopped", None)
            if hook:
                await asyncio.to_thread(hook, self)

        app = FastAPI(title="hearthside", version=__version__, lifespan=lifespan)
        web.errors(app)

        def save(request, d):
            return web.save_recording(request, d)
        D.routes(app, self.house.auth, lambda: self.desk, save, web.ApiError)
        api.routes(app, self.house.auth, lambda: self.desk, save, web.ApiError, before_start=getattr(self.house, "may_start", None),
                   relay=(lambda: self.relay) if self.relay is not None else None)

        @app.get("/vad/{name}", include_in_schema=False)
        def vad_file(name: str):
            """speech.cpp's WebAssembly build and the Silero VAD model, for a client to find speech itself. Public code and a
            public model: no token needed."""
            f = self.companion.vad_wasm_files().get(name)
            if not f:
                raise web.ApiError(404, "not_found", "no such file")
            return FileResponse(f, media_type=C.VAD_FILES.get(name, "application/octet-stream"), headers={"Cache-Control": "max-age=86400"})

        if self.cfg.raw["server"].get("page", True):  # the owner's page at / (hearthside.page); a house with a page of its own: false
            from . import page
            page.routes(app, web.ApiError)

        @app.get("/api/v1/health", include_in_schema=False)
        def health():
            """Up or not, for a front or a supervisor (no token: it says nothing of the conversation)."""
            return {"ok": True, "version": __version__}
        more = self.cfg.ref("routes")
        if more:
            more(app, self)
        return app

    async def _housekeeping(self):
        while True:
            await asyncio.sleep(EVERY)
            try:
                await asyncio.to_thread(self.companion.idle_check)
                await asyncio.to_thread(self.desk.tick)
            except Exception as e:  # noqa: BLE001  (one bad round: the next one runs)
                log.warning(f"housekeeping: {e}")

    def run(self):
        import uvicorn
        # no access log: the paths and queries of who talks with the companion are not written to the journal
        uvicorn.run(self.app, host=self.cfg.host, port=self.cfg.port, log_level="info", access_log=False, proxy_headers=False)
