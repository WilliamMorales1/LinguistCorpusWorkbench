"""File intake: uploads land in $DATA_DIR/uploads/<id>/ (zips unpacked); text files become rows of the docs DataFrame."""

import re
import shutil
import uuid
from pathlib import Path, PurePosixPath

import pandas as pd

from app.corpus import expand, ignored
from app.plugins import discover
from app.states import check_id
from app.tagger import CONLLU

MAX_BYTES = 1 << 30

# tables and JSON are metadata or model training files, not documents
NOT_DOCS = {"csv", "xlsx", "json"}


def readers():
    out = {}
    for cls in discover("readers"):
        r = cls()
        if r.name not in NOT_DOCS:
            out.update({e: r for e in r.extensions})
    return out


def safe_rel(name):
    parts = [
        re.sub(r"[^\w.\- ]+", "_", p)
        for p in PurePosixPath(name.replace("\\", "/")).parts
        if p not in ("", ".", "..", "/")
    ]
    return Path(*parts) if parts else None


class Files:
    """Files stores one upload set per id and reads its documents."""

    def __init__(self, root, models_root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.models_root = Path(models_root).resolve()

    def dir(self, fid):
        d = self.root / check_id(fid)
        if not d.is_dir():
            raise ValueError(f"unknown file set {fid}; upload again")
        return d

    def save(self, files, base=None):
        """save writes (name, bytes) pairs, zips unpacked, and returns (id, list of saved relative paths); base copies an earlier set first."""
        fid = uuid.uuid4().hex
        d = self.root / fid
        old = self.dir(base) if base else None
        d.mkdir()
        saved, total = [], 0
        try:
            for rel in self.list(base) if old else []:
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old / rel, d / rel)
                total += (d / rel).stat().st_size
                saved.append(rel)
            for name, data in files:
                for member, raw in expand(name, data):
                    rel = safe_rel(member)
                    if rel is None or ignored(member):
                        continue
                    total += len(raw)
                    if total > MAX_BYTES:
                        raise ValueError(f"upload over {MAX_BYTES >> 20} MB")
                    (d / rel).parent.mkdir(parents=True, exist_ok=True)
                    (d / rel).write_bytes(raw)
                    if str(rel) not in saved:
                        saved.append(str(rel))
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise
        if not (d / "models").exists():
            (d / "models").symlink_to(self.models_root, target_is_directory=True)
        return fid, saved

    def docs(self, fid):
        """docs returns (DataFrame with doc, file, text and reader metadata columns, list of read errors)."""
        d, rs = self.dir(fid), readers()
        rows, errors, seen = [], [], set()
        for f in sorted(
            p
            for p in d.rglob("*")
            if p.is_file() and "models" not in p.relative_to(d).parts[:1]
        ):
            rel = str(f.relative_to(d))
            r = rs.get(f.suffix.lower())
            if r is None:
                continue
            try:
                got = [x for x in r.read(rel, f.read_bytes(), {}) if x.text.strip()]
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{rel}: {type(exc).__name__}: {exc}")
                continue
            if not got:
                errors.append(f"{rel}: no text")
            for x in got:
                base, n, doc = x.doc_id, 2, x.doc_id
                while doc in seen:
                    doc, n = f"{base}_{n}", n + 1
                seen.add(doc)
                meta = {
                    k: v
                    for k, v in x.meta.items()
                    if isinstance(v, (str, int, float))
                    and k not in ("doc", "file", "text")
                }
                row = {"doc": doc, "file": rel, "text": x.text, **meta}
                if x.format == "conllu" and x.raw:
                    row[CONLLU] = x.raw
                rows.append(row)
        return pd.DataFrame(
            rows, columns=None if rows else ["doc", "file", "text"]
        ), errors

    def list(self, fid):
        d = self.dir(fid)
        return sorted(
            str(p.relative_to(d))
            for p in d.rglob("*")
            if p.is_file() and p.relative_to(d).parts[0] != "models"
        )
