"""What a web server of hearthside needs around the paths (serve.py, and a house's own server that wants the same): the error the
paths raise, how it and the companion's errors go out (one JSON shape: {"error": {"code", "message"}}), and the recording of a
request written to a 600 file while it is turned into text."""
import os
import tempfile

MAX_RECORDING = 10 << 20  # 10 MiB: longer than any utterance (stt_max_seconds) of any format


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def errors(app):
    """ApiError and companion.CompanionError as JSON with their status; the framework's own HTTP errors in the same shape."""
    from starlette.exceptions import HTTPException  # the framework's own too (404 of no such path)
    from fastapi.responses import JSONResponse

    from . import companion

    def answer(status, code, message, extra=None):
        return JSONResponse({"error": {**(extra or {}), "code": code, "message": message}}, status_code=status)

    @app.exception_handler(ApiError)
    async def api_error(request, e):
        return answer(e.status, e.code, str(e))

    @app.exception_handler(companion.CompanionError)
    async def companion_error(request, e):
        return answer(e.status, e.code, str(e), e.extra)  # gpu_busy: who holds it (holder)

    @app.exception_handler(HTTPException)
    async def http_error(request, e):
        code = {401: "unauthenticated", 403: "forbidden", 404: "not_found"}.get(e.status_code, f"http_{e.status_code}")
        out = answer(e.status_code, code, str(e.detail))
        out.headers.update(e.headers or {})
        return out


async def save_recording(request, d, limit=MAX_RECORDING):
    """The request body into a 600 file under d (700); the caller deletes it. 413 past `limit`."""
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd, src = tempfile.mkstemp(dir=d, suffix=".audio")
    try:
        size = 0
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise ApiError(413, "too_large", f"the recording is larger than {limit >> 20} MiB")
                f.write(chunk)
    except BaseException:
        try:
            os.unlink(src)
        except OSError:
            pass
        raise
    return src
