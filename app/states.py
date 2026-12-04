"""App states: DataFrames produced by an upload, model run, or review, saved as gzipped split JSON under $DATA_DIR/states/<id>/; newest 200 kept."""

import gzip
import io
import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import pandas as pd

ID_RE = re.compile(r"^[0-9a-f]{32}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


class StateError(ValueError):
    pass


def check_id(sid):
    if not ID_RE.match(sid or ""):
        raise StateError(f"bad id {sid!r}")
    return sid


class States:
    """States saves and loads frame sets with provenance such as the parent state, settings, and package versions."""

    def __init__(self, root, keep=200):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.keep = keep
        self.lock = threading.Lock()

    def put(self, frames, **meta):
        sid = uuid.uuid4().hex
        d = self.root / sid
        d.mkdir()
        for name, df in frames.items():
            with gzip.open(d / f"{name}.json.gz", "wt", encoding="utf-8") as f:
                f.write(
                    df.to_json(orient="split", date_format="iso", default_handler=str)
                )
        meta = {
            **meta,
            "id": sid,
            "created": time.time(),
            "frames": {n: list(df.shape) for n, df in frames.items()},
        }
        (d / "meta.json").write_text(json.dumps(meta, default=str), encoding="utf-8")
        self._trim()
        return meta

    def _trim(self):
        with self.lock:
            dirs = sorted(
                (p for p in self.root.iterdir() if (p / "meta.json").exists()),
                key=lambda p: p.stat().st_mtime,
            )
            for p in dirs[: -self.keep]:
                shutil.rmtree(p, ignore_errors=True)

    def _dir(self, sid):
        d = self.root / check_id(sid)
        if not (d / "meta.json").exists():
            raise StateError(
                f"unknown state {sid}; upload files or run the model again"
            )
        return d

    def meta(self, sid):
        return json.loads((self._dir(sid) / "meta.json").read_text(encoding="utf-8"))

    def frame(self, sid, name):
        if not NAME_RE.match(name or ""):
            raise StateError(f"bad frame name {name!r}")
        f = self._dir(sid) / f"{name}.json.gz"
        if not f.exists():
            raise StateError(f"state has no frame {name!r}")
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            return pd.read_json(
                io.StringIO(fh.read()), orient="split", dtype=False, convert_dates=False
            )

    def frames(self, sid):
        return {n: self.frame(sid, n) for n in self.meta(sid)["frames"]}
