import io
import json
import os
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

from app import (
    analysis,
    cancel,
    colab,
    colnames,
    device,
    jobs,
    langid,
    remote,
    review,
    tagger,
    worker,
)
from app.demo.spanish import checkpoint
from app.files import Files
from app.models import ModelError, Models, slug
from app.states import StateError, States
from app.tagger import CONLLU

STATIC_DIR = Path(__file__).parent / "static"
DEMO_DIR = Path(__file__).parent / "demo"
NOTEBOOK_DIR = Path(__file__).parent / "notebooks"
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
    store["files"] = Files(data / "uploads", data / "models")
    store["states"] = States(data / "states", int(os.environ.get("MAX_STATES", "200")))
    yield


app = FastAPI(title="Corpus Workbench", lifespan=lifespan)


app.add_middleware(cancel.RunIdMiddleware)
app.include_router(worker.router)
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


@app.get("/api/device")
async def device_info():
    """device_info reports whether this server has a CUDA GPU and whether it accepts remote runs."""
    info = await run_in_threadpool(device.server_info)
    return {**info, "worker": bool(os.environ.get("WORKER_TOKEN"))}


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
    return langid.detect(docs["text"].astype(str).tolist()) if len(docs) else None


@app.post("/api/files")
async def upload_files(files: list[UploadFile] = File(...), add: str = Form("")):  # noqa: B008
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
    except Exception as exc:  # noqa: BLE001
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
    df = df.drop(columns=[CONLLU], errors="ignore")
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
    pref = body.get("device") or "auto"
    if pref not in device.CHOICES:
        raise HTTPException(
            status_code=400, detail=f"device: {', '.join(device.CHOICES)}"
        )
    worker = body.get("remote") or {}
    if worker.get("url"):
        return parent, cfg, *_tag_remote(parent, cfg, cwd, worker, pref, extra)
    if demo_model := _demo_model(cfg):
        path = demo_model.cached_checkpoint()
        if path is None:
            raise HTTPException(status_code=503, detail=demo_model.MISSING)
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
                "device": pref,
                **extra,
            },
        )
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return parent, cfg, out, round(time.time() - t0, 1)


def _tag_remote(parent, cfg, cwd, worker, pref, extra):
    """_tag_remote runs the tagger on a worker; speaker sheets merge here, so files never leave this server."""
    v = cfg["variants"]
    if v["source"] == "model" and not _demo_model(cfg):
        raise HTTPException(
            status_code=400,
            detail="Remote workers run word lists and the demo models. Run uploaded models on this computer.",
        )
    sent = {**cfg, "metadata": {"file": "", "key": ""}}
    rid = cancel.current.get()
    t0 = time.time()
    try:
        slots, report = remote.run(
            worker["url"],
            worker.get("token") or "",
            store["states"].frame(parent["id"], "docs"),
            sent,
            preview=extra.get("preview", 0),
            device=pref,
            progress_path=str(jobs.progress_file(rid)) if rid else "",
        )
        slots, missing = tagger.add_metadata(slots, cfg, cwd)
    except remote.RemoteError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    report = {**report, "worker": worker["url"]}
    if missing:
        report["metadata_missing"] = missing[:20]
    return (slots, report), round(time.time() - t0, 1)


@app.post("/api/worker/test")
async def worker_test(body: dict = Body(...)):  # noqa: B008
    """worker_test checks that this server can reach a worker with the given URL and token."""
    try:
        return await run_in_threadpool(
            remote.health, body.get("url") or "", body.get("token") or ""
        )
    except remote.RemoteError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/worker/bundle.zip")
async def worker_bundle():
    """worker_bundle zips the worker source for the Colab worker notebook."""
    return Response(
        worker.bundle(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="worker-bundle.zip"'},
    )


@app.get("/api/colab/status")
async def colab_status():
    """colab_status reports CLI install, Google sign-in, and the Colab worker."""
    return await run_in_threadpool(colab.status)


def _colab(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/colab/login")
async def colab_login():
    """colab_login starts Google sign-in through the Colab CLI; returns the page to open."""
    return await run_in_threadpool(_colab, colab.login)


@app.post("/api/colab/code")
async def colab_code(body: dict = Body(...)):  # noqa: B008
    """colab_code passes the code Google showed to the waiting sign-in."""
    return await run_in_threadpool(_colab, colab.code, body.get("code") or "")


@app.post("/api/colab/start")
async def colab_start(body: dict = Body({})):  # noqa: B008
    """colab_start rents a Colab machine and starts a worker on it; poll status."""
    gpu = body.get("gpu", "T4")
    return await run_in_threadpool(_colab, colab.start, gpu)


@app.post("/api/colab/stop")
async def colab_stop():
    """colab_stop releases the Colab machine."""
    return await run_in_threadpool(_colab, colab.stop)


def _run_model(body):
    states = store["states"]
    parent, cfg, (slots, report), seconds = _tag(body)
    t0 = time.time()
    rid = cancel.current.get()
    if rid:
        jobs.progress_file(rid).write_text(
            json.dumps({"stage": "Reading column names"})
        )
    cands = analysis.trend_candidates(
        analysis.view(tagger.plain_columns(slots)), cfg["variants"]["zero"]
    )
    # Judged now so Analysis suggestions open without loading the name model.
    time_cols = colnames.time_like(cands) if cands else set()
    cancel.check()
    seconds = round(seconds + time.time() - t0, 1)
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
        **({} if time_cols is None else {"time_columns": sorted(time_cols)}),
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
        for c in (
            "doc",
            "left",
            "slot",
            "right",
            "variant",
            "lemma",
            "part_of_speech",
            "relation",
        )
        if c in slots.columns
    ]
    return {
        "report": report,
        "seconds": seconds,
        "lines": _preview(slots[cols], PREVIEW_SLOTS, 1000),
    }


@app.post("/api/model/preview")
async def model_preview(body: dict = Body(...)):  # noqa: B008
    """model_preview runs the settings on the first sentences only and returns up to 40 eligible tokens in context."""
    return await run_in_threadpool(_preview_model, body)


@app.post("/api/model/run")
async def model_run(body: dict = Body(...)):  # noqa: B008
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
    # states saved before the column rename still carry Stanza names
    return analysis.view(tagger.plain_columns(store["states"].frame(sid, "slots")))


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


@app.get("/api/analysis/recommend")
async def analysis_recommend(state: str):
    """analysis_recommend lists suggested analyses in standard variationist order, each with kind, params, and reason."""
    df = await run_in_threadpool(_slots, state)
    meta = store["states"].meta(state)
    zero = (meta.get("config") or {}).get("variants", {}).get("zero") or "zero"
    # review states inherit the judgment of the model run they correct
    while "time_columns" not in meta and meta.get("parent"):
        meta = store["states"].meta(meta["parent"])
    cols = meta.get("time_columns")
    steps = await run_in_threadpool(
        analysis.recommend, df, zero, None if cols is None else set(cols)
    )
    return {"steps": steps}


@app.post("/api/analysis/{kind}")
async def analysis_run(kind: str, body: dict = Body(...)):  # noqa: B008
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
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"analysis failed ({type(exc).__name__}: {exc}); try other factors or filters",
        )


@app.post("/api/review/rows")
async def review_rows(body: dict = Body(...)):  # noqa: B008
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
async def review_save(body: dict = Body(...)):  # noqa: B008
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
        headers = {"doc": "document", "slot": "token", "slot_at": "token_offset"}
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
    except Exception:  # noqa: BLE001
        try:
            stanza.download(
                lang,
                model_dir=str(_stanza_dir()),
                processors="tokenize,pos,lemma,depparse",
                verbose=False,
            )
        except Exception as exc:  # noqa: BLE001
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


def _demo_model(cfg):
    variants = cfg["variants"]
    if variants["source"] == "model" and variants["model"] == checkpoint.NAME:
        return checkpoint
    return None


def _demo_model_info(model, path, weights):
    config = json.loads((path / "config.json").read_text(encoding="utf-8"))
    return {
        "name": model.NAME,
        "architecture": config["model_type"],
        "labels": [model.LABEL],
        "mb": round((path / weights).stat().st_size / 2**20, 1),
        "repo_id": model.REPO,
        "revision": model.REVISION,
        "language": model.LANGUAGE,
    }


@app.get("/api/models")
async def models_list():
    models = await run_in_threadpool(store["models"].list)
    if path := checkpoint.cached_checkpoint():
        models = [model for model in models if model["name"] != checkpoint.NAME]
        models.append(_demo_model_info(checkpoint, path, "model.pt"))
    return {"models": models}


@app.post("/api/models/upload")
async def models_upload(file: UploadFile = File(...), name: str = Form("")):  # noqa: B008
    """models_upload adds a zipped model folder (as saved by the training notebook); it appears in the variant model list."""
    data = await file.read()
    return await run_in_threadpool(
        store["models"].import_zip,
        data,
        name or slug(Path(file.filename or "model").stem),
    )


@app.post("/api/models/import")
async def models_import(body: dict = Body(...)):  # noqa: B008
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
        return _demo_model_info(checkpoint, path, "model.pt")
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


DemoStudy = Literal["english", "spanish", "french"]


def _demo_files(study):
    root = DEMO_DIR / study / "data"
    return [
        (f.relative_to(root).as_posix(), f.read_bytes())
        for f in sorted(root.rglob("*"))
        if f.is_file()
    ]


@app.get("/api/demo/config")
async def demo_config(study: DemoStudy = "english"):
    return json.loads((DEMO_DIR / study / "config.json").read_text(encoding="utf-8"))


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
    root = (DEMO_DIR / study / "data").resolve()
    f = (root / path).resolve()
    if not f.is_relative_to(root) or not f.is_file():
        raise HTTPException(status_code=404, detail="no such demo file")
    return FileResponse(f)


@app.get("/api/demo/sources")
async def demo_sources(study: DemoStudy = "english"):
    return FileResponse(DEMO_DIR / study / "sources.txt", media_type="text/plain")


@app.get("/api/demo/train.ipynb")
async def demo_notebook():
    return FileResponse(
        NOTEBOOK_DIR / "train.ipynb",
        media_type="application/x-ipynb+json",
        filename="train.ipynb",
    )


@app.get("/api/demo/worker.ipynb")
async def demo_worker_notebook():
    return FileResponse(
        NOTEBOOK_DIR / "worker.ipynb",
        media_type="application/x-ipynb+json",
        filename="worker.ipynb",
    )


@app.get("/api/demo/train-data.zip")
async def demo_train_data():
    """demo_train_data zips the training records the demo notebook asks for."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((DEMO_DIR / "spanish" / "train").iterdir()):
            z.write(f, f"train/{f.name}")
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="train-data.zip"'},
    )
