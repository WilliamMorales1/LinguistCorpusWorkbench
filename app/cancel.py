"""Stop for long requests: the client tags a request with X-Run-Id, POST /api/cancel/{id} flags it, loops call check()."""

import contextvars
import threading
import time

current = contextvars.ContextVar("run_id", default=None)
KEEP_S = 3600
_flags, _procs, _lock = {}, {}, threading.Lock()


class Stopped(Exception):
    """Stopped is raised inside a flagged request at its next check."""


def stopped(run_id=None):
    rid = run_id or current.get()
    return bool(rid) and rid in _flags


def check():
    if stopped():
        raise Stopped("stopped by user")


def stop(run_id):
    """stop flags run_id (also before its request arrives) and kills its child processes."""
    now = time.time()
    with _lock:
        for k in [k for k, t in _flags.items() if now - t > KEEP_S]:
            _flags.pop(k)
        _flags[run_id] = now
        procs = list(_procs.get(run_id, ()))
    for p in procs:
        p.kill()
    return {"run_id": run_id, "killed": len(procs)}


class child:
    """child registers a subprocess under the current run so stop() can kill it."""

    def __init__(self, proc):
        self.proc, self.rid = proc, current.get()

    def __enter__(self):
        if self.rid:
            with _lock:
                _procs.setdefault(self.rid, set()).add(self.proc)
            if stopped(self.rid):
                self.proc.kill()
        return self.proc

    def __exit__(self, *exc):
        if self.rid:
            with _lock:
                s = _procs.get(self.rid, set())
                s.discard(self.proc)
                if not s:
                    _procs.pop(self.rid, None)


class RunIdMiddleware:
    """RunIdMiddleware binds the X-Run-Id header to cancel.current for the whole request, threadpool work included."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        rid = (
            dict(scope.get("headers") or []).get(b"x-run-id")
            if scope["type"] == "http"
            else None
        )
        if not rid:
            return await self.inner(scope, receive, send)
        token = current.set(rid.decode("latin-1")[:64])
        try:
            await self.inner(scope, receive, send)
        finally:
            current.reset(token)
