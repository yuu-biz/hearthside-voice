"""How the companion's v1 routes are written down (contract/README.md). One job, one path, under /api/v1/ (the paths are in
contract/hearthside-api-v1.json, which the tests hold the server and the clients to). The paths before A6 stay as aliases of the
same function (route(): a path before is listed after the new one), or, where two of them did one job differently, as a function
of their own that nobody extends (legacy: it keeps its reply as it was)."""

TAGS = ["companion"]
# the mark of a token that may answer what an errand asks (はい／中止) from its own screen, as the owner's page does
# (docs/serve.md): a scope of its own, never part of a role by itself. Put only on the owner's own devices, with the owner's yes.
ANSWERS = "answers"


def may_answer(auth, c):
    """The owner's screen, or a client whose token has the mark (the scope `answers`)."""
    return bool(auth.owner(c)) or ANSWERS in (getattr(c, "scopes", None) or ())


def route(app, method, path, *before, **kw):
    """Register the function under `path` (shown in the API's documentation) and under each path of `before`, which is
    either a path (the same method) or (method, path) for a path that took another method. Those are not shown: the same
    function, so the same reply. -> the decorator."""
    def deco(fn):
        getattr(app, method)(path, tags=TAGS, **kw)(fn)
        legacy(app, method, *before, **kw)(fn)
        return fn
    return deco


def legacy(app, method, *before, **kw):
    """A function that answers only paths before A6 (not in the documentation)."""
    def deco(fn):
        for old in before:
            m, p = old if isinstance(old, tuple) else (method, old)
            getattr(app, m)(p, tags=TAGS, include_in_schema=False, **kw)(fn)
        return fn
    return deco
