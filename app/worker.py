"""Worker: tagger-only routes for a remote GPU. `app.worker:app` runs them alone (Colab); the full app mounts the router too."""

import hmac
import io
import os
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path

from fastapi import APIRouter, Body, FastAPI, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app import cancel, device, jobs, remote, tagger
from app.demo.spanish import checkpoint

PACKAGES = ("pandas", "numpy", "torch", "transformers", "stanza")
ROOT = Path(__file__).resolve().parent.parent
# Everything a worker imports; the UI, uploads, states, analysis, and Colab client stay home.
FILES = (
    "app/__init__.py",
    "app/cancel.py",
    "app/device.py",
    "app/jobs.py",
    "app/remote.py",
    "app/tagger.py",
    "app/worker.py",
    "app/demo/spanish/checkpoint.py",
    "app/demo/spanish/adjective.py",
    "app/demo/spanish/model.py",
    "app/demo/spanish/run.py",
    "app/demo/spanish/LICENSE",
)
REQUIREMENTS = """fastapi>=0.115.0
opentelemetry-api>=1.44.0,<1.46.0
uvicorn[standard]>=0.32.0
transformers>=4.46.0
torch>=2.6.0
pandas>=2.0
numpy
huggingface_hub
stanza>=1.9
"""

router = APIRouter()


def versions():
    out = {}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            pass
    return out


def bundle():
    """bundle zips the worker's source files and requirements."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in FILES:
            z.write(ROOT / rel, rel)
        z.writestr("requirements.txt", REQUIREMENTS)
    return buf.getvalue()


def _auth(authorization):
    token = os.environ.get("WORKER_TOKEN") or ""
    if not token:
        raise HTTPException(status_code=404, detail="this server is not a worker")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="bad worker token")


@router.get("/api/worker/health")
async def worker_health(authorization: str = Header("")):
    """worker_health checks the token and reports the worker's GPU and versions."""
    _auth(authorization)
    info = await run_in_threadpool(device.server_info)
    return {**info, "versions": versions()}


def _run(body):
    cfg = tagger.merge_config(body.get("config") or {})
    cfg["metadata"] = {"file": "", "key": ""}
    extra = {}
    variants = cfg["variants"]
    if variants["source"] == "model" and variants["model"] == checkpoint.NAME:
        extra["checkpoint_path"] = str(checkpoint.download_checkpoint())
    docs = remote.from_json(body.get("docs") or {"columns": [], "data": []})
    if "doc" not in docs or "text" not in docs:
        raise HTTPException(status_code=400, detail="docs need doc and text columns")
    pref = body.get("device") or "auto"
    with tempfile.TemporaryDirectory() as cwd:
        try:
            slots, report = jobs.run(
                "app.tagger:run",
                {
                    "docs": docs,
                    "cfg": cfg,
                    "cwd": cwd,
                    "models_root": str(jobs.data_dir() / "models"),
                    "preview": int(body.get("preview") or 0),
                    "device": pref if pref in device.CHOICES else "auto",
                    **extra,
                },
            )
        except jobs.JobError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return {"slots": remote.to_json(slots), "report": report}


@router.post("/api/worker/run")
async def worker_run(body: dict = Body(...), authorization: str = Header("")):  # noqa: B008
    """worker_run tags posted docs (split JSON) with a config for another Corpus Workbench; returns slots and report."""
    _auth(authorization)
    return await run_in_threadpool(_run, body)


app = FastAPI(title="Corpus Workbench worker")
app.add_middleware(cancel.RunIdMiddleware)
app.include_router(router)


@app.exception_handler(cancel.Stopped)
async def _stopped(request, exc):
    return JSONResponse({"detail": "Stopped"}, status_code=499)


@app.get("/health")
async def health_check():
    return {"status": "ok", "versions": versions()}


@app.post("/api/cancel/{run_id}")
async def cancel_run(run_id: str, authorization: str = Header("")):
    _auth(authorization)
    return {"stopped": cancel.stop(run_id)}


@app.get("/api/progress/{run_id}")
async def progress(run_id: str, authorization: str = Header("")):
    _auth(authorization)
    return jobs.read_progress(run_id) or {}
