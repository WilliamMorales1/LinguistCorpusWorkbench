"""Remote: send a tagger run to a worker copy of this app (for example on a Colab GPU)."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from app import cancel, jobs


class RemoteError(RuntimeError):
    """RemoteError carries a message for the user about the worker."""


# Cloudflare tunnels answer 403 (error 1010) to the default Python-urllib agent.
AGENT = "CorpusWorkbench/1.0"


def _url(base, path):
    base = (base or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise RemoteError("Worker URL must start with http:// or https://")
    return base + path


def _call(base, token, path, body=None, timeout=30, run_id=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(_url(base, path), data=data)
    req.add_header("Authorization", f"Bearer {token or ''}")
    req.add_header("User-Agent", AGENT)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if run_id:
        req.add_header("X-Run-Id", run_id)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail")
        except ValueError:
            detail = None
        if exc.code == 401:
            raise RemoteError(
                "Worker rejected the token. Copy it again from the notebook."
            )
        if exc.code == 404 and path.startswith("/api/worker"):
            raise RemoteError(
                "That server is not a worker. Start it with the worker notebook."
            )
        if exc.code == 499:
            raise cancel.Stopped("stopped by user")
        raise RemoteError(f"Worker error {exc.code}: {detail or exc.reason}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise RemoteError(
            f"Cannot reach the worker ({reason}). Is the notebook still running?"
        )


def health(base, token):
    """health returns the worker's device and versions."""
    return _call(base, token, "/api/worker/health", timeout=15)


def to_json(df):
    return json.loads(df.to_json(orient="split", index=False, date_format="iso"))


def from_json(obj):
    return pd.DataFrame(obj["data"], columns=obj["columns"])


def run(base, token, docs, cfg, preview=0, device="auto", progress_path=""):
    """run tags docs on the worker; mirrors its progress into progress_path; Stop cancels it."""
    rid = cancel.current.get() or jobs.new_run_id()
    body = {
        "docs": to_json(docs),
        "config": cfg,
        "preview": preview,
        "device": device,
    }
    box = {}

    def send():
        try:
            box["out"] = _call(
                base, token, "/api/worker/run", body, timeout=jobs.TIMEOUT_S, run_id=rid
            )
        except BaseException as exc:  # noqa: BLE001
            box["err"] = exc

    thread = threading.Thread(target=send, daemon=True)
    thread.start()
    try:
        while thread.is_alive():
            thread.join(1.0)
            if cancel.stopped():
                try:
                    _call(base, token, f"/api/cancel/{rid}", {}, timeout=10)
                except RemoteError:
                    pass
                raise cancel.Stopped("stopped by user")
            if progress_path and thread.is_alive():
                try:
                    p = _call(base, token, f"/api/progress/{rid}", timeout=5)
                    if p:
                        Path(progress_path).write_text(json.dumps(p))
                except RemoteError:
                    pass
    finally:
        if progress_path:
            Path(progress_path).unlink(missing_ok=True)
    if "err" in box:
        raise box["err"]
    out = box["out"]
    return from_json(out["slots"]), out["report"]
