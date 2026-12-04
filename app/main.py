import io
import json
import os
import re
import time
import zipfile
from contextlib import asynccontextmanager
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from typing import Literal

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import analysis, cancel, jobs, review, tagger
from app.demo.spanish import checkpoint
from app.files import Files
from app.models import ModelError, Models, slug
from app.states import StateError, States

STATIC_DIR = Path(__file__).parent / "static"
DEMO_DIR = Path(__file__).parent / "demo"
LANGUAGE_PROCESSORS = "tokenize,mwt,pos,lemma,depparse"
PACKAGES = (
    "pandas",
    "numpy",
    "torch",
    "transformers",
    "stanza",
    "scipy",
    "statsmodels",
    "scikit-learn",
    "matplotlib",
)
store: dict = {}


def _versions():
    if "versions" not in store:
        out = {}
        for p in PACKAGES:
            try:
                out[p] = metadata.version(p)
            except metadata.PackageNotFoundError:
                pass
        store["versions"] = out
    return store["versions"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    data = Path(os.environ.get("DATA_DIR", "data"))
    store["models"] = Models(data / "models")
    store["models"].remove_legacy_demo()
    store["files"] = Files(data / "uploads", data / "models")
    store["states"] = States(data / "states", int(os.environ.get("MAX_STATES", "200")))
    yield


app = FastAPI(title="Corpus Workbench", lifespan=lifespan)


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
        token = cancel.current.set(rid.decode("latin-1")[:64])
        try:
            await self.inner(scope, receive, send)
        finally:
            cancel.current.reset(token)


app.add_middleware(RunIdMiddleware)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(cancel.Stopped)
async def _stopped(request, exc):
    return JSONResponse({"detail": "Stopped"}, status_code=499)


@app.exception_handler(StateError)
async def _state_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404)


@app.exception_handler(review.ReviewError)
async def _review_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(ModelError)
async def _model_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.post("/api/cancel/{run_id}")
async def cancel_run(run_id: str):
    return {"stopped": cancel.stop(run_id)}


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for view in ("start", "files", "find", "run", "models", "analysis"):
        marker = f"<!-- include:{view} -->"
        if html.count(marker) != 1:
            raise RuntimeError(f"Expected one UI include marker: {marker}")
        fragment = (STATIC_DIR / "views" / f"{view}.html").read_text(encoding="utf-8")
        html = html.replace(marker, fragment, 1)
    return HTMLResponse(content=html)


@app.get("/health")
async def health_check():
    return {"status": "ok", "versions": _versions()}


def _intake(pairs, base=None):
    files, states = store["files"], store["states"]
    try:
        fid, saved = files.save(pairs, base)
    except (ValueError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    docs, errors = files.docs(fid)
    meta = states.put(
        {"docs": docs}, step="files", files=fid, saved=saved, errors=errors
    )
    return {
        "files": fid,
        "saved": saved,
        "errors": errors,
        "state": meta["id"],
        "frames": meta["frames"],
        "chars": int(docs["text"].str.len().sum()) if len(docs) else 0,
        "detected_language": detect_language(docs),
        "preview": _preview(docs, 20),
    }


def detect_language(docs):
    """detect_language uses common words and scripts for a lightweight upload-time guess."""
    text = " ".join(docs["text"].astype(str).tolist())[:100_000].lower()
    if not text.strip():
        return None
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    words = set(re.findall(r"[^\W\d_]+", text, flags=re.UNICODE))
    markers = {
        "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "auf", "ein", "eine"},
        "en": {"the", "and", "of", "to", "in", "is", "that", "with", "this", "are"},
        "es": {"el", "los", "las", "que", "y", "una", "del", "para", "pero", "muy"},
        "fr": {"le", "les", "des", "et", "une", "dans", "avec", "pour", "qui", "pas"},
        "it": {"il", "lo", "gli", "di", "che", "una", "per", "con", "non", "sono"},
        "pt": {"não", "uma", "com", "os", "as", "que", "são", "do", "da", "para"},
    }
    scores = {lang: len(words & vocab) for lang, vocab in markers.items()}
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if ranked[0][1] < 2 or ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


@app.post("/api/files")
async def upload_files(files: list[UploadFile] = File(...), add: str = Form("")):
    """upload_files saves the files (added to file set `add` if given) and reads text files into the docs table."""
    pairs = [(f.filename or "file", await f.read()) for f in files]
    return await run_in_threadpool(_intake, pairs, add or None)


@app.get("/api/files/{fid}")
async def list_files(fid: str):
    try:
        return {"files": fid, "saved": store["files"].list(fid)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/files/{fid}/columns")
async def file_columns(fid: str, name: str, state: str = ""):
    """file_columns lists the columns of one saved csv/xlsx sheet and, given a docs state, how many document ids each column matches."""
    try:
        d = store["files"].dir(fid)
        path = (d / name).resolve()
        if d.resolve() not in path.parents or not path.is_file():
            raise ValueError(f"no file {name!r}")
        table = await run_in_threadpool(tagger.read_table, path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"cannot read {name}: {exc}")
    out = {"columns": [str(c) for c in table.columns]}
    if state:
        docs = await run_in_threadpool(store["states"].frame, state, "docs")
        ids = set(docs["doc"].astype(str))
        out["documents"] = len(ids)
        out["matches"] = {
            str(c): len(ids & set(tagger.key_values(table[c]))) for c in table.columns
        }
    return out


def _preview(df, n=50, clip=300):
    head = df.head(n).copy()
    for c in head.columns:
        if head[c].dtype == object:
            head[c] = head[c].map(lambda v: v[:clip] if isinstance(v, str) else v)
    return {
        "columns": [str(c) for c in head.columns],
        "data": head.astype(object).where(head.notna(), None).values.tolist(),
        "shape": list(df.shape),
    }


def _tag(body, **extra):
    """_tag runs the tagger job on the docs of body's state; returns (parent meta, config, result, seconds)."""
    states, files = store["states"], store["files"]
    parent = states.meta(body.get("state") or "")
    if "docs" not in parent["frames"]:
        raise HTTPException(status_code=400, detail="upload files first")
    cfg = tagger.merge_config(body.get("config") or {})
    try:
        cwd = files.dir(parent["files"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if (
        cfg["variants"]["source"] == "model"
        and cfg["variants"]["model"] == checkpoint.NAME
    ):
        path = checkpoint.cached_checkpoint()
        if path is None:
            raise HTTPException(status_code=503, detail=checkpoint.MISSING)
        extra["checkpoint_path"] = str(path)
    t0 = time.time()
    try:
        out = jobs.run(
            "app.tagger:run",
            {
                "docs": states.frame(parent["id"], "docs"),
                "cfg": cfg,
                "cwd": str(cwd),
                "models_root": str(store["models"].root),
                **extra,
            },
        )
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return parent, cfg, out, round(time.time() - t0, 1)


def _run_model(body):
    states = store["states"]
    parent, cfg, (slots, report), seconds = _tag(body)
    frames = {"slots": slots}
    meta = states.put(
        frames,
        step="model",
        parent=parent["id"],
        files=parent["files"],
        config=cfg,
        report=report,
        seconds=seconds,
        versions=_versions(),
    )
    return {
        "state": meta["id"],
        "frames": meta["frames"],
        "report": report,
        "seconds": seconds,
        "config": cfg,
        "slots": _preview(slots),
        "applied": _preview(slots[slots["variant"] != cfg["variants"]["zero"]])
        if len(slots)
        else None,
    }


PREVIEW_SLOTS = 40


def _preview_model(body):
    _, _, (slots, report), seconds = _tag(body, preview=PREVIEW_SLOTS)
    cols = [
        c
        for c in ("doc", "left", "slot", "right", "variant", "lemma", "upos", "deprel")
        if c in slots.columns
    ]
    return {
        "report": report,
        "seconds": seconds,
        "lines": _preview(slots[cols], PREVIEW_SLOTS, 1000),
    }


@app.post("/api/model/preview")
async def model_preview(body: dict = Body(...)):
    """model_preview runs the settings on the first sentences only and returns up to 40 eligible tokens in context."""
    return await run_in_threadpool(_preview_model, body)


@app.post("/api/model/run")
async def model_run(body: dict = Body(...)):
    """model_run finds eligible tokens and assigns variants in the docs of state with config."""
    return await run_in_threadpool(_run_model, body)


@app.get("/api/progress/{run_id}")
async def progress(run_id: str):
    return jobs.read_progress(run_id) or {}


@app.get("/api/config/default")
async def config_default():
    return tagger.DEFAULT


@lru_cache(maxsize=8)
def _slots(sid):
    return store["states"].frame(sid, "slots")


@app.get("/api/analysis/factors")
async def analysis_factors(state: str):
    """analysis_factors lists the columns of the token table usable as factors, plus the variants."""
    df = await run_in_threadpool(_slots, state)
    meta = store["states"].meta(state)
    zero = (meta.get("config") or {}).get("variants", {}).get("zero") or "zero"
    groups = (
        df.loc[df["variant"] != zero, "variant_group"].dropna().value_counts().index
        if "variant_group" in df
        else []
    )
    return {
        "factors": analysis.factors(df),
        "variant_groups": [str(v) for v in groups],
        "variants": [str(v) for v in df["variant"].value_counts().index if v != zero],
        "zero": zero,
        "slots": len(df),
        "report": meta.get("report"),
        "config": meta.get("config"),
        "seconds": meta.get("seconds"),
    }


@app.post("/api/analysis/{kind}")
async def analysis_run(kind: str, body: dict = Body(...)):
    """analysis_run computes one analysis (tables, charts, text) from the stored token table."""
    if kind not in analysis.KINDS:
        raise HTTPException(
            status_code=404, detail=f"kinds: {', '.join(analysis.KINDS)}"
        )
    df = await run_in_threadpool(_slots, body.get("state") or "")
    try:
        return {
            "items": await run_in_threadpool(
                analysis.run, kind, df, body.get("params") or {}
            )
        }
    except analysis.AnalysisError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"analysis failed ({type(exc).__name__}: {exc}); try other factors or filters",
        )


@app.post("/api/review/rows")
async def review_rows(body: dict = Body(...)):
    """review_rows pages through the tokens of a model run (or its review) in context; edits, if sent, drive the "edited" filter."""
    return await run_in_threadpool(
        review.rows,
        store["states"],
        body.get("state") or "",
        body.get("offset") or 0,
        body.get("limit") or 50,
        body.get("show") or "all",
        body.get("q") or "",
        body.get("edits"),
    )


@app.post("/api/review/save")
async def review_save(body: dict = Body(...)):
    """review_save stores the corrected token table as a child state of the model run; Analysis can use it."""
    meta = await run_in_threadpool(
        review.save,
        store["states"],
        body.get("state") or "",
        body.get("edits") or {},
        _versions(),
    )
    return {
        "state": meta["id"],
        "parent": meta["parent"],
        "report": meta["report"],
        "frames": meta["frames"],
    }


@app.get("/api/states/{sid}")
async def state_meta(sid: str):
    return store["states"].meta(sid)


@app.get("/api/states/{sid}/{name}.csv")
async def frame_csv(sid: str, name: str):
    frame = "slots" if name == "tokens" else name
    df = await run_in_threadpool(store["states"].frame, sid, frame)
    if name == "tokens":
        headers = {"slot": "token", "slot_at": "token_offset"}
        occupied = set(df.columns) - headers.keys()
        for column, label in headers.items():
            while label in occupied:
                label = f"_{label}"
            headers[column] = label
        df = df.rename(columns=headers)
    return Response(
        df.to_csv(index=False),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


def _stanza_dir():
    return Path(
        os.environ.get("STANZA_RESOURCES_DIR")
        or Path(os.environ.get("DATA_DIR", "data")) / "stanza"
    )


@app.get("/api/languages")
async def languages():
    """languages lists Stanza parser languages: installed codes, and names of all downloadable ones."""
    d = _stanza_dir()
    installed = (
        sorted(p.name for p in d.iterdir() if p.is_dir() and (p / "pos").is_dir())
        if d.is_dir()
        else []
    )
    names = {}
    try:
        res = json.loads((d / "resources.json").read_text(encoding="utf-8"))
        names = {
            k: v.get("lang_name") or k
            for k, v in res.items()
            if isinstance(v, dict) and "depparse" in (v.get("default_processors") or {})
        }
    except (OSError, ValueError):
        pass
    return {"installed": installed, "names": names}


def _download_language(lang):
    import stanza

    try:
        stanza.download(
            lang,
            model_dir=str(_stanza_dir()),
            processors=LANGUAGE_PROCESSORS,
            verbose=False,
        )
    except Exception:
        try:
            stanza.download(
                lang,
                model_dir=str(_stanza_dir()),
                processors="tokenize,pos,lemma,depparse",
                verbose=False,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"could not download parser for {lang!r}: {exc}"
            )


@app.post("/api/languages/{lang}")
async def language_download(lang: str):
    """language_download fetches the Stanza parser for a language code (needs internet)."""
    if not lang.replace("_", "").isalpha() or len(lang) > 12:
        raise HTTPException(status_code=400, detail="language code like en, es, fr, pt")
    await run_in_threadpool(_download_language, lang)
    return await languages()


def _spanish_model_info(path):
    return {
        "name": checkpoint.NAME,
        "architecture": "XLM-RoBERTa Large",
        "labels": ["INT"],
        "mb": round((path / "model.pt").stat().st_size / 2**20, 1),
        "repo_id": checkpoint.REPO,
        "revision": checkpoint.REVISION,
        "language": "es",
        "builtin": True,
        "description": "Predicts adjective and adverb tokens and their intensifiers directly.",
    }


@app.get("/api/models")
async def models_list():
    models = await run_in_threadpool(store["models"].list)
    if path := checkpoint.cached_checkpoint():
        models = [model for model in models if model["name"] != checkpoint.NAME]
        models.append(_spanish_model_info(path))
    return {"models": models}


@app.post("/api/models/upload")
async def models_upload(file: UploadFile = File(...), name: str = Form("")):
    """models_upload adds a zipped model folder (as saved by the training notebook); it appears in the variant model list."""
    data = await file.read()
    return await run_in_threadpool(
        store["models"].import_zip,
        data,
        name or slug(Path(file.filename or "model").stem),
    )


@app.post("/api/models/import")
async def models_import(body: dict = Body(...)):
    repo_id = body.get("repo_id")
    name = body.get("name") or None
    revision = body.get("revision") or None
    if isinstance(repo_id, str) and repo_id.casefold() == checkpoint.REPO.casefold():
        if name not in (None, checkpoint.NAME):
            raise ModelError(
                f"This checkpoint uses the model name {checkpoint.NAME!r}. Clear the optional name."
            )
        if revision not in (None, checkpoint.REVISION):
            raise ModelError(
                f"This checkpoint requires revision {checkpoint.REVISION}."
            )
        path = await _download_spanish_model()
        return _spanish_model_info(path)
    return await run_in_threadpool(store["models"].import_hf, repo_id, name, revision)


@app.delete("/api/models/{name}")
async def models_delete(name: str):
    await run_in_threadpool(store["models"].delete, name)
    return {"deleted": name}


@app.get("/api/models/{name}/download")
async def models_download(name: str):
    data = await run_in_threadpool(store["models"].zip, name)
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )


DemoStudy = Literal["english", "spanish"]


def _demo_root(study):
    return DEMO_DIR / "spanish" if study == "spanish" else DEMO_DIR


def _demo_files(study):
    root = _demo_root(study) / "data"
    return [
        (f.relative_to(root).as_posix(), f.read_bytes())
        for f in sorted(root.rglob("*"))
        if f.is_file() and f.relative_to(root).parts[0] != "train"
    ]


@app.get("/api/demo/config")
async def demo_config(study: DemoStudy = "english"):
    return json.loads((_demo_root(study) / "config.json").read_text(encoding="utf-8"))


async def _download_spanish_model():
    try:
        return await run_in_threadpool(checkpoint.download_checkpoint)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="Spanish model download failed. Try again."
        ) from exc


@app.post("/api/demo/load")
async def demo_load(study: DemoStudy = "english"):
    if study == "spanish":
        await _download_spanish_model()
    return await run_in_threadpool(_intake, _demo_files(study))


@app.get("/api/demo/files/{path:path}")
async def demo_file(path: str, study: DemoStudy = "english"):
    root = (_demo_root(study) / "data").resolve()
    f = (root / path).resolve()
    if (
        not f.is_relative_to(root)
        or not f.is_file()
        or f.relative_to(root).parts[0] == "train"
    ):
        raise HTTPException(status_code=404, detail="no such demo file")
    return FileResponse(f)


@app.get("/api/demo/sources")
async def demo_sources(study: DemoStudy = "english"):
    return FileResponse(_demo_root(study) / "sources.txt", media_type="text/plain")


@app.get("/api/demo/train.ipynb")
async def demo_notebook():
    return FileResponse(
        DEMO_DIR / "train.ipynb",
        media_type="application/x-ipynb+json",
        filename="train.ipynb",
    )


@app.get("/api/demo/train-data.zip")
async def demo_train_data():
    """demo_train_data zips the training records the demo notebook asks for."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((DEMO_DIR / "data" / "train").iterdir()):
            z.write(f, f"train/{f.name}")
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="train-data.zip"'},
    )
