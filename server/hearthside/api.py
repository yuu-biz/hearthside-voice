"""The conversation's own paths of the API v1: the conversation, the errands, the characters' and the
voices' lists, the jobs of contract/hearthside-api-v1.json that the resident client's paths (desk.routes) do not have. Until
0.4.2 the house's server wrote these itself; now a house registers them with routes() next to desk.routes(), and a server of
hearthside's own does the same.

What a path needs of the house comes as arguments:
- auth: the Auth port (companion_ports.Auth). `auth.need(*scopes)` is the dependency for a path that one of those scopes may
  call (a client with `.name`, `.private_voices`, `.scopes`); a house whose auth has no `need` lets `auth.client` in everywhere.
  `auth.owner(c)`: the owner's own screen (answers to an errand, removing one, the owner's turn for the GPU).
- desk: () -> the Desk (desk.Desk; its `.comp` is the Companion), or an error when there is none.
- save_recording(request, folder) -> the path of a 600 file with the request's body (the caller removes it).
- ApiError(status, code, message): the house's error.
- before_start(c): called before a start (a house that keeps the GPU for others at times raises its own error there).
- relay: () -> what answers `talk?to=relay` (a writer outside), or None: that way is not there (409)."""
import asyncio
import json
import os
import queue
import tempfile
import threading
import time
import urllib.parse
from typing import Literal

from fastapi import Depends, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import companion, errands
from .companion_routes import may_answer, route

ERRAND_STATES = Literal["written", "running", "asking", "handed", "done", "failed", "cancelled"]
MEDIA = {"wav": "audio/wav", "m4a": "audio/mp4", "mp3": "audio/mpeg", "ogg": "audio/ogg"}


class Chat(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    voice: bool = Field(False, description="the text came from speech to text: the model is told it may hold mistakes and guesses what was meant")
    spoken: list[str] | None = Field(None, max_length=200, description="the user spoke over the last reply while it was read aloud: the texts of its `sentence` events that were read (began to play), in order. The last reply is kept up to there, marked as cut short, so the model does not take the rest as said. The answer still running (if any) is stopped first")
    replaces: str | None = Field(None, max_length=2000, description="the user went on speaking before the reply to their last line was heard: that line's text. `text` holds both, and the last exchange is taken back")


class ErrandUpdate(BaseModel):
    state: Literal["running", "asking", "handed", "done", "failed", "cancelled"]
    claim: str | None = Field(None, max_length=40, description="what taking the errand (written -> running) returned; every later write of a token needs it")
    ask: str | None = Field(None, max_length=200, description="with asking: what would be done, in one sentence, for the owner to allow on the page")
    ask_kind: Literal["light", "heavy"] | None = Field(None, description="with asking: light = what can be undone (making, drafting, summing up): "
                                                    "the companion says it and takes a spoken yes or no as the answer; heavy (default) = on the page only")
    summary: str | None = Field(None, max_length=160, description="the result in one or two short sentences: the companion reads this aloud")
    result: str | None = Field(None, max_length=8000, description="the whole result (text), shown in the list")


class Heard(BaseModel):
    text: str = Field(..., max_length=2000, description="what the client's own speech to text made of one utterance")
    seconds: float = Field(..., ge=0, le=600, description="how long the utterance was")
    playing: bool = Field(False, description="as for /listen: the client was reading aloud as it recorded")
    other_sound: bool = Field(False, description="as for /listen: other sound was playing")
    alike: float | None = Field(None, ge=0, le=1, description="as for /listen: how alike the utterance and what the PC was playing move")
    level_db: float | None = Field(None, ge=-120, le=20, description="the loudest level of the utterance, if the client measured it")
    speech_s: float | None = Field(None, ge=0, le=600, description="seconds of speech in it (its voice activity detection), if known")


class PartsUse(BaseModel):
    preset: str | None = Field(None, max_length=64, description="the name of a preset ([use.presets.<name>]): its roles move")
    use: dict[Literal["front", "back", "tts", "stt"], list[str]] | None = Field(
        None, description="{role: [part names, tried from the left]}, laid over the preset (if any) and the use now")


class ErrandAnswer(BaseModel):
    ask_id: str = Field(..., max_length=40, description="ask.id of the sentence the owner saw")
    yes: bool


class SpokenOver(BaseModel):
    spoken: list[str] | None = Field(None, max_length=100)


class ReactionPlayed(BaseModel):
    text: str = Field(..., min_length=1, max_length=40)
    skipped: Literal["late", "off", "paused", "failed"] | None = Field(None, description="it was not played, and why")


class Start(BaseModel):
    llm: bool = Field(True, description="false: voice only; the text comes from outside through POST /api/v1/conversation/speak")
    wait_for_gpu: bool = Field(False, description="join the owner's GPU queue for up to an hour (the owner's screen only)")
    preempt: bool = Field(False, description="ask a holder that declared it stops at once (or within a minute) to yield, then wait as the owner (the owner's screen only; the view's can_preempt says when)")


class Speak(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000, description="read aloud sentence by sentence (not added to the conversation)")
    file: Literal["m4a", "mp3", "ogg", "wav"] | None = Field(None, description="also put the whole reading in one file (event `file`) for a player that takes one file")


class VoiceChoice(BaseModel):
    name: str = Field("", max_length=60, description="a voice of GET /api/v1/voices; \"\" = the character's own voice")


def needs(auth):
    """auth.need, or the one dependency of a house without scopes."""
    need = getattr(auth, "need", None)
    if need is not None:
        return need

    def any_scope(*scopes):
        return auth.client
    return any_scope


def likeness(alike):
    """For the log: how like the PC's own sound the utterance was, where the client could tell (a number, nothing of what was said)."""
    return "" if alike is None else f" (like the PC's sound: {alike:.2f})"


def event_stream(desk, run, owner):
    """Run run(emit, client_gone) in a thread; its events go out as server-sent events (one JSON per data: line). The desk
    hears of it (talked: someone is here; sent: what the reply says, for the device's stream)."""
    d = desk()
    d.talked(owner)
    events = queue.Queue()
    gone = threading.Event()

    def emit(ev):
        d.sent(ev)
        events.put(ev)

    def work():
        try:
            run(emit, gone.is_set)
        except companion.CompanionError as e:
            events.put({"type": "error", "code": e.code, "message": str(e)})
        except Exception as e:  # noqa: BLE001 - the stream says it, the server goes on
            events.put({"type": "error", "code": "internal", "message": f"{type(e).__name__}: {e}"})
        events.put(None)
    threading.Thread(target=work, daemon=True).start()

    def gen():
        try:
            while True:
                ev = events.get()
                if ev is None:
                    return
                yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        finally:
            gone.set()
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def routes(app, auth, desk, save_recording, ApiError, before_start=None, relay=None):
    """Register the 22 paths (and the ones before A6 that the contract lists for them) on app."""
    need = needs(auth)
    owner = auth.owner
    P = "/api/v1/companion"  # before A6

    def comp():
        return desk().comp

    def drop(src):
        try:
            os.unlink(src)
        except OSError:
            pass

    def ready(c, what="the companion is not started (POST /api/v1/conversation/start)"):
        if c.state != "ready":
            raise ApiError(409, "not_ready", what)

    # ----- the conversation -----

    @route(app, "get", "/api/v1/conversation", P)
    def conversation_view(c=Depends(need("generate"))):
        """The companion: its state (stopped, starting, ready, error), the character, who holds the GPU, what it remembers (the
        summary of the older part, the turns in the context, the context size) and the conversation so far."""
        x = comp()
        return {**x.view(), "voice": x.voice_view(c.private_voices)}

    @route(app, "post", "/api/v1/conversation/start", P + "/start", status_code=202)
    async def conversation_start(body: Start | None = None, c=Depends(need("generate"))):
        """Take the GPU (through the house's gate), load the LLM (unless llm is false), then the voice. Poll GET
        /api/v1/conversation until state is ready. Without wait_for_gpu, a holder causes HTTP 409 gpu_busy."""
        if before_start:
            before_start(c)
        x = comp()
        body = body or Start()
        if (body.wait_for_gpu or body.preempt) and not owner(c):
            raise ApiError(403, "forbidden", "the owner's turn for the GPU is for the owner's screen only")
        try:
            await asyncio.to_thread(x.start, body.llm, body.wait_for_gpu, body.preempt)
        except x.gate.Busy as e:  # the house's own exception: said here, so that every server answers it the same (a 500 before 0.4.32)
            holder = getattr(e, "holder", None)
            raise companion.CompanionError("gpu_busy", desk().held(holder), holder=holder) from None
        desk().log(f"companion start by {c.name}")
        return x.view()

    @route(app, "post", "/api/v1/conversation/stop", P + "/stop")
    async def conversation_stop(c=Depends(need("generate"))):
        """Give the GPU back and unload the LLM. The conversation is kept."""
        x = comp()
        await asyncio.to_thread(x.stop, f"stopped by {c.name}")
        return x.view()

    @route(app, "post", "/api/v1/conversation/reset", P + "/reset")
    async def conversation_reset(c=Depends(need("generate"))):
        """Start a new conversation (the summary and the turns are put aside, not deleted)."""
        x = comp()
        await asyncio.to_thread(x.reset)
        return x.view()

    @route(app, "post", "/api/v1/conversation/chat", P + "/chat")
    def conversation_chat(body: Chat, c=Depends(need("generate", "companion"))):
        """Say something; the answer comes back as server-sent events, one JSON object per `data:` line: `delta` (text as it is
        written), `sentence` (a whole sentence), `audio` (its speech: GET the url under /api/v1/), `done` (the reply and timings),
        then perhaps `summarizing` and `summary` (older turns folded into the summary), or `error`. The stream ends after the last event."""
        x = comp()
        ready(x)
        if not x.with_llm:
            raise ApiError(409, "voice_only", "the companion runs voice only (started with llm: false)")
        # spoken over: the answer stopping (its client went away) is waited for; so is a summary (it stops for this line, or is folding in)
        if x.turn_lock.locked() and not x.summarizing and body.spoken is None and body.replaces is None:
            raise ApiError(409, "busy", "the previous answer (or a summary) is not finished yet")
        return event_stream(desk, lambda emit, gone: x.turn(body.text, emit, gone, c.private_voices, voice=body.voice, spoken=body.spoken,
                                                             replaces=body.replaces, tasks_ok=bool({"tasks", "companion"} & set(c.scopes))), owner(c))

    @route(app, "post", "/api/v1/conversation/talk", P + "/talk")
    async def conversation_talk(request: Request, to: Literal["chat", "relay", "speak"] = "chat", playing: bool = False, other_sound: bool = False,
                                alike: float | None = Query(None, ge=0, le=1), c=Depends(need("generate"))):
        """Audio in, the answer out, in one call (for any client: a page, a resident app, a script). The body is the recorded audio of
        one utterance, as for /listen (`playing`: the client was reading aloud as it recorded; `other_sound`, `alike`: as for /listen). Server-sent events: first `heard` (as
        /listen answers), then by its `action`: drop -> `done` {"dropped": reason} and nothing said; continue (an aizuchi while
        `playing`) -> `done` {"continued": "aizuchi"}; ask -> the asking again read aloud (`sentence`, `audio`, `done`), not in the
        history; send -> the events of the chosen path: `to=chat` (as POST /chat), `relay` (a writer outside, where the house has
        one) or `speak` (read the heard text back, as /speak). Audio clips: GET each `audio` event's url under /api/v1/ (WAV)."""
        x = comp()
        ready(x)
        if to == "chat" and not x.with_llm:
            raise ApiError(409, "voice_only", "the companion runs voice only (started with llm: false): use to=speak")
        if to == "relay" and not (relay and relay()):
            raise ApiError(409, "no_relay", "this server has no writer outside (to=relay)")
        if x.turn_lock.locked() and not x.summarizing:  # a summary gives way to the line
            raise ApiError(409, "busy", "the previous answer is not finished yet")
        src = await save_recording(request, x.listen_dir)

        def run(emit, gone):
            try:
                h = x.listen(src, playing, False, other_sound, alike)
            finally:
                drop(src)
            emit({"type": "heard", **h})
            desk().log(f"companion talk by {c.name}: {h['audio_s']} s of audio, {h['stt_s']} s, {h['reason'] or 'ok'} -> {h['action']}")
            if h["action"] == "drop":  # not speech, our own voice, or nothing: say nothing
                emit({"type": "done", "dropped": h["reason"]})
            elif h["action"] == "continue":  # an aizuchi over the voice: the client goes on reading
                emit({"type": "done", "continued": h["intent"]})
            elif h["action"] == "ask":  # garbled: ask again in the character's voice; not passed on, not in the history
                x.ask_again(h["ask"], emit, c.private_voices)
            elif to == "chat":
                x.turn(h["text"], emit, gone, c.private_voices, voice=True, tasks_ok="tasks" in set(c.scopes))
            elif to == "relay":
                relay().turn(h["text"], emit, gone, c.private_voices)
            else:
                x.speak(h["text"], emit, None, c.private_voices)
        return event_stream(desk, run, owner(c))

    @route(app, "post", "/api/v1/conversation/listen", P + "/listen")
    async def conversation_listen(request: Request, playing: bool = False, early: bool = False, peek: bool = False, other_sound: bool = False,
                                  alike: float | None = Query(None, ge=0, le=1), c=Depends(need("generate", "companion"))):
        """Speech to text (the microphone of a screen): the body is the recorded audio (webm/opus, mp4/aac, wav, anything ffmpeg
        reads; at most stt_max_seconds). Answers {"text", "ok", "reason", "message", "level_db", "audio_s", "decode_s", "stt_s",
        "load_s"}; ok false (reason silent, empty, short or garbled) means: ask to speak again, do not pass it on. The audio is
        written to a 600 file only while it is decoded and is then deleted; it is never logged. The text is not sent anywhere: the
        caller sends it on (chat or speak), as typed text. `ending` (done, open, unsure) tells whether the text ends like a whole
        sentence. early: sent at a short pause, perhaps not the whole: a newer /listen stops it (409 stt_replaced). peek: someone
        speaks over the reading and has not finished: only {"intent"} by the word lists (stop: pause the reading now).
        other_sound: the client hears other sound playing (a video, music): a long line not said to the companion is dropped
        (reason not_to_me). alike (0..1): how alike this utterance and what the client's own PC was playing move, where the client can
        tell: at the setting other_same or more it is that sound and is dropped too, unless it calls the companion by name."""
        x = comp()
        desk().talked(owner(c))
        src = await save_recording(request, x.listen_dir)
        try:
            if peek:
                return await asyncio.to_thread(x.peek, src)
            r = await asyncio.to_thread(x.listen, src, playing, early, other_sound, alike)
        finally:
            drop(src)
        desk().log(f"companion listen by {c.name}: {r['audio_s']} s of audio, {r['stt_s']} s, {r['reason'] or 'ok'} -> {r['action']}{likeness(alike)}")
        return r

    @route(app, "post", "/api/v1/conversation/heard")
    def conversation_heard(body: Heard, c=Depends(need("generate", "companion"))):
        """As /listen, for a client whose own ears (a part at the client) wrote the utterance down: the text, not the audio. The
        same answer (the name written again, misheard, filler, our own voice, said over the reading, the reply to ask again)."""
        x = comp()
        desk().talked(owner(c))
        try:
            r = x.heard_text(body.text, body.seconds, body.playing, body.other_sound, body.level_db, body.speech_s, body.alike)
        except companion.CompanionError as e:
            raise ApiError(e.status, e.code, str(e)) from None
        desk().log(f"companion heard by {c.name}: {r['audio_s']} s, {r['reason'] or 'ok'} -> {r['action']}{likeness(body.alike)}")
        return r

    @route(app, "post", "/api/v1/conversation/speak", P + "/speak")
    def conversation_speak(body: Speak, c=Depends(need("generate", "companion"))):
        """Read text written elsewhere with the companion's voice: server-sent events `sentence`, `audio` (GET the url under /api/v1/)
        and `done`. Needs a started companion (with llm: false when only the voice is wanted). The text is not added to the conversation."""
        x = comp()
        ready(x, "the voice is not started (POST /api/v1/conversation/start)")
        if x.turn_lock.locked():
            raise ApiError(409, "busy", "the previous reading (or answer) is not finished yet")
        return event_stream(desk, lambda emit, gone: x.speak(body.text, emit, body.file, c.private_voices), owner(c))

    @route(app, "post", "/api/v1/conversation/reacted", P + "/reacted")
    def conversation_reacted(body: ReactionPlayed, c=Depends(need("generate", "companion"))):
        """The client played the sound of listening /listen offered (`react`): it counts for the next one and the echo check."""
        comp().reacted_with(body.text, body.skipped)
        return {"ok": True}

    @route(app, "post", "/api/v1/conversation/over", P + "/over")
    def conversation_over(body: SpokenOver, c=Depends(need("generate", "companion"))):
        """Someone speaks over the reading, which stopped in the last of these sentences: the model reads the conversation up to
        there meanwhile, so that the answer comes sooner. `spoken` null: it was nothing, the reading goes on."""
        comp().ahead(body.spoken)
        desk().talked(owner(c))
        return {"ok": True}

    @route(app, "get", "/api/v1/conversation/audio/{name}", P + "/audio/{name}")
    def conversation_audio(name: str, c=Depends(need("generate", "companion"))):
        """A clip of a reply (the url of an `audio` event)."""
        p = comp().audio_path(name, c.private_voices)
        if not p:
            raise ApiError(404, "not_found", "no such clip (old clips are removed)")
        return FileResponse(p, media_type=MEDIA[p.rsplit(".", 1)[1]], headers={"Cache-Control": "no-store"})

    # ----- the parts (P4: which part does each role; the talking client may move them) -----

    @app.get("/api/v1/parts", tags=["parts"])
    def parts_view(c=Depends(need("companion", "generate"))):
        """The parts table: each part (kind, engine, where it runs, if it takes the GPU), the use of each role, the one chosen,
        the presets, the parts taken as down, and a word on the last change (note)."""
        return comp().parts_view(c.name)

    @app.put("/api/v1/parts/use", tags=["parts"])
    async def parts_use(body: PartsUse, c=Depends(need("companion", "generate"))):
        """Move roles to other parts (a preset, or roles' lists): the ears from the next stretch of sound, the head and the
        voice from the next reply; the new part is made ready first. 400 bad_use, 409 part_failed (the old part goes on)."""
        try:
            x = await asyncio.to_thread(comp().use_parts, body.preset, body.use, c.name)
        except companion.CompanionError as e:
            raise ApiError(e.status, e.code, str(e)) from None
        desk().log(f"companion parts moved by {c.name}: {x['note'] or 'no change'}")
        return x

    # ----- the errands (the scope tasks, which a client has only when it is given) -----

    def errand_call(fn, *a):
        try:
            return fn(*a)
        except KeyError:
            raise ApiError(404, "not_found", "no such errand") from None
        except ValueError as e:
            raise ApiError(409, "bad_state", f"not possible: {e}") from None

    @route(app, "get", "/api/v1/errands", P + "/errands")
    def errands_list(state: ERRAND_STATES | None = None, worker: bool = True, c=Depends(need("tasks"))):
        """The errands the owner asked the companion for, newest first. `waiting`: how many have news to tell. A client other than
        the owner's screen that asks counts as someone who carries errands out (for 3 minutes), unless worker=false."""
        e = comp().errands
        if worker and not owner(c):
            e.worker_at = time.time()
        return {"errands": e.list(state), "waiting": len(e.news()), "worker": e.worker_near()}

    @route(app, "post", "/api/v1/errands/{tid}", P + "/errands/{tid}")
    def errands_update(tid: str, body: ErrandUpdate, c=Depends(need("tasks"))):
        """Write back: running (taken; the answer holds `claim`), then done or failed with a summary (read aloud) and the result;
        asking (with `ask`) stops until the owner answers on the owner's screen; handed: someone else goes on with it."""
        t = errand_call(comp().errands.update, tid, body.state, body.summary, body.result, c.name, body.claim, owner(c), body.ask, body.ask_kind)
        desk().log(f"companion errand {tid}: {body.state} by {c.name}")
        return t

    @route(app, "post", "/api/v1/errands/{tid}/files", P + "/errands/{tid}/files")
    async def errands_file_put(tid: str, request: Request, name: str, claim: str, c=Depends(need("tasks"))):
        """A file the worker made, with the result (the body is the file itself; at most 10 an errand, 20 MB each): a picture (png, jpg,
        gif, webp), a pdf or a text (txt, md, csv), its name and its first bytes agreeing. Only the one holding the claim, while it runs
        (or is handed). Put the files before done: the list shows them with the errand (`files`: n, name, type, size, url)."""
        e = comp().errands
        d = e.files_dir()
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd, src = tempfile.mkstemp(dir=d, prefix=".incoming-")
        try:
            size = 0
            with os.fdopen(fd, "wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > errands.FILE_MAX_BYTES:
                        raise ApiError(413, "too_large", f"at most {errands.FILE_MAX_BYTES // (1024 * 1024)} MB")
                    f.write(chunk)
            try:
                v = await asyncio.to_thread(e.add_file, tid, claim, name, src)
            except KeyError:
                raise ApiError(404, "not_found", "no such errand") from None
            except ValueError as x:
                raise ApiError(409 if "running" in str(x) or "yours" in str(x) else 400, "bad_file", str(x)) from None
        finally:
            if os.path.exists(src):
                os.unlink(src)
        desk().log(f"companion errand {tid}: a file by {c.name} ({v['type']}, {v['size']} bytes)")
        return {**v, "url": f"errands/{tid}/files/{v['n']}"}

    @route(app, "get", "/api/v1/errands/{tid}/files/{n}", P + "/errands/{tid}/files/{n}")
    def errands_file_get(tid: str, n: int, c=Depends(need("tasks", "companion"))):
        """A file kept with an errand (the url of one of its `files`)."""
        try:
            path, f = comp().errands.file(tid, n)
        except KeyError:
            raise ApiError(404, "not_found", "no such file") from None
        return FileResponse(path, media_type=f["type"], headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(f["name"]), "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox", "Cache-Control": "private, no-store"})

    @route(app, "post", "/api/v1/errands/{tid}/answer", P + "/errands/{tid}/answer")
    def errands_answer(tid: str, body: ErrandAnswer, c=Depends(need("tasks", "companion"))):
        """The owner's はい／中止 to what an errand asks: from the owner's screen, or from a client whose token has the mark
        `answers` (the owner's own PC, docs/serve.md). Never by voice. Only the ask the owner saw (ask_id; another: 409)."""
        if not may_answer(auth, c):
            raise ApiError(403, "forbidden", "only the owner's screen, or a token marked to answer, answers")
        t = errand_call(comp().errands.answer, tid, body.ask_id, body.yes, getattr(c, "name", ""))
        by = "the owner's screen" if owner(c) else getattr(c, "name", "?")
        desk().log(f"companion errand {tid}: the owner said {'yes' if body.yes else 'no'} (on {by})")
        return t

    @route(app, "delete", "/api/v1/errands/{tid}", P + "/errands/{tid}")
    def errands_remove(tid: str, c=Depends(need("tasks"))):
        """Take an errand off the list (the owner's screen only)."""
        if not owner(c):
            raise ApiError(403, "forbidden", "only the owner's screen removes errands")
        errand_call(comp().errands.remove, tid)
        return {"ok": True}

    @route(app, "post", "/api/v1/errands/news/tell", P + "/errands/news/tell")
    def errands_tell(c=Depends(need("tasks", "companion"))):
        """Read the oldest untold news (done, failed) aloud, as a turn of the companion's own: the events of /chat."""
        x = comp()
        return event_stream(desk, lambda emit, gone: x.tell_news(emit, gone, c.private_voices), owner(c))

    # ----- the characters and the voices -----

    @route(app, "get", "/api/v1/characters", P + "/characters")
    def characters_list(c=Depends(need("generate"))):
        """Who the companion can be (the profiles) and who it is now. Each has its own conversation."""
        x = comp()
        return {"profile": x.profile, "characters": x.characters()}

    @route(app, "get", "/api/v1/voices", P + "/voices")
    def voices_list(c=Depends(need("generate"))):
        """The voices the companion can read with: the character's own (name "", made from its caption) and the house's voices.
        Private voices (made from someone's recording) only for clients with private_voices; for other clients a private choice
        reads with the character's own voice."""
        x = comp()
        return {"current": x.voice_view(c.private_voices), "voices": x.voice_list(c.private_voices)}

    @route(app, "put", "/api/v1/voice", ("post", P + "/voice"))
    def voice_choose(body: VoiceChoice, c=Depends(need("generate"))):
        """Choose the voice (kept across restarts). Takes effect from the next sentence; no restart needed."""
        if not c.private_voices:
            raise ApiError(403, "forbidden", f"client {c.name} may not choose the companion's voice")
        desk().log(f"companion voice {body.name or '(caption)'} by {c.name}")
        return comp().set_voice(body.name, c.private_voices)
