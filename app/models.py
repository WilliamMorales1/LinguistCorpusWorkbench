"""Model folder: one Hugging Face style folder per model under $DATA_DIR/models/<name>/, loaded by path by the tagger."""

import hashlib
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from app.demo.spanish.checkpoint import NAME as SPANISH_MODEL

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
MAX_UPLOAD = 4 << 30
HF_FILES = ["*.json", "*.safetensors", "*.txt", "*.model", "*.bin", "*.py", "README.md"]


class ModelError(ValueError):
    pass


def slug(text):
    s = re.sub(r"[^a-z0-9_.-]+", "-", str(text).lower()).strip("-.")[:64]
    return s or "model"


def check_tagger(d):
    """check_tagger rejects folders that are not token-classification models with labels and weights."""
    try:
        cfg = json.loads((Path(d) / "config.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ModelError(
            "no readable config.json; need a Hugging Face token-classification model folder"
        )
    arch = (cfg.get("architectures") or [""])[0]
    labels = {str(v) for v in (cfg.get("id2label") or {}).values()}
    if arch and "TokenClassification" not in arch:
        raise ModelError(
            f"model architecture {arch} is unsupported; import a Hugging Face token-classification checkpoint"
        )
    if not labels or labels <= {"LABEL_0", "LABEL_1"}:
        raise ModelError(
            "model has no named labels (id2label); train it with BIO tags such as B-X, I-X, O"
        )
    if not any(Path(d).glob(p) for p in ("*.safetensors", "pytorch_model*.bin")):
        raise ModelError(
            "no weights (*.safetensors or pytorch_model.bin) in model folder"
        )


class Models:
    """Models lists, imports, zips, and deletes model folders."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def remove_legacy_demo(self):
        folder = self.root / "es-int-albert"
        weights = folder / "model.safetensors"
        if (
            folder.is_symlink()
            or (folder / "meta.json").exists()
            or not weights.is_file()
        ):
            return
        with weights.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest == "9f875e664be74267b404e88f69553d0505a98459398b6b63045a94d53a5d59fc":
            shutil.rmtree(folder)

    def _dir(self, name):
        if not NAME_RE.match(name or ""):
            raise ModelError(f"bad model name {name!r}; use a-z 0-9 _ . -")
        return self.root / name

    def path(self, name):
        d = self._dir(name)
        if not d.is_dir():
            raise ModelError(f"unknown model {name!r}")
        return d

    def info(self, name):
        d = self.path(name)
        files = sorted(f for f in d.rglob("*") if f.is_file())
        meta = {}
        if (d / "meta.json").exists():
            try:
                meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
        cfg = {}
        if (d / "config.json").exists():
            try:
                cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cfg = {}
        labels = cfg.get("id2label") or {}
        card = {}
        if (d / "card.json").exists():
            try:
                card = json.loads((d / "card.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                card = {}
        desc = meta.get("description") or card.get("description") or ""
        lang = meta.get("language") or card.get("language") or ""
        if not lang and (d / "README.md").exists():
            m = re.search(
                r"^language:\s*\[?\s*-?\s*([A-Za-z_-]+)",
                (d / "README.md").read_text(encoding="utf-8", errors="replace")[:2000],
                re.MULTILINE,
            )
            lang = m.group(1) if m else ""
        return {
            "name": name,
            "path": f"models/{name}",
            "files": [str(f.relative_to(d)) for f in files],
            "mb": round(sum(f.stat().st_size for f in files) / 2**20, 1),
            "architecture": (cfg.get("architectures") or [None])[0],
            "description": desc,
            "language": lang if isinstance(lang, str) else "",
            "labels": [labels[k] for k in sorted(labels, key=lambda k: int(k))]
            if labels
            else [],
            **{
                k: meta[k]
                for k in ("source", "repo_id", "revision", "created")
                if k in meta
            },
        }

    def list(self):
        return [
            self.info(d.name)
            for d in sorted(self.root.iterdir())
            if d.is_dir() and NAME_RE.match(d.name)
        ]

    def delete(self, name):
        shutil.rmtree(self.path(name))

    def _fresh(self, name):
        if name == SPANISH_MODEL:
            raise ModelError(f"{name!r} is reserved for the Spanish demo checkpoint")
        d = self._dir(name)
        if d.exists():
            raise ModelError(f"model {name!r} exists; delete it or pick another name")
        d.mkdir(parents=True)
        return d

    def _meta(self, d, **meta):
        (d / "meta.json").write_text(
            json.dumps(
                {**meta, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            ),
            encoding="utf-8",
        )
        return self.info(d.name)

    def import_hf(self, repo_id, name=None, revision=None, download=None):
        """import_hf downloads a Hub model repo; download defaults to huggingface_hub.snapshot_download."""
        if not re.match(r"^[\w.-]+(/[\w.-]+)?$", repo_id or ""):
            raise ModelError(f"bad repo id {repo_id!r}")
        if download is None:
            from huggingface_hub import snapshot_download as download
        d = self._fresh(name or slug(repo_id.split("/")[-1]))
        try:
            download(
                repo_id=repo_id,
                revision=revision,
                local_dir=str(d),
                allow_patterns=HF_FILES,
            )
        except Exception as exc:
            shutil.rmtree(d, ignore_errors=True)
            raise ModelError(f"import {repo_id}: {exc}") from exc
        shutil.rmtree(d / ".cache", ignore_errors=True)
        try:
            check_tagger(d)
        except ModelError:
            shutil.rmtree(d, ignore_errors=True)
            raise
        return self._meta(d, source="hf", repo_id=repo_id, revision=revision)

    def import_zip(self, data, name):
        """import_zip unpacks a zipped model folder; one wrapping top folder is dropped."""
        if len(data) > MAX_UPLOAD:
            raise ModelError("zip over 4 GB")
        d = self._fresh(name)
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = [
                    i.filename
                    for i in z.infolist()
                    if not i.is_dir() and not i.filename.startswith("__MACOSX")
                ]
                if not names:
                    raise ModelError("zip is empty")
                tops = {n.split("/", 1)[0] for n in names}
                prefix = (
                    tops.pop() + "/"
                    if len(tops) == 1 and all("/" in n for n in names)
                    else ""
                )
                for n in names:
                    rel = Path(n[len(prefix) :])
                    if rel.is_absolute() or ".." in rel.parts:
                        continue
                    (d / rel).parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as src, open(d / rel, "wb") as dst:
                        shutil.copyfileobj(src, dst)
            check_tagger(d)
        except (zipfile.BadZipFile, ModelError) as exc:
            shutil.rmtree(d, ignore_errors=True)
            raise ModelError(f"upload: {exc}") from exc
        return self._meta(d, source="upload")

    def zip(self, name):
        d = self.path(name)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(d.rglob("*")):
                if f.is_file():
                    z.write(f, f"{name}/{f.relative_to(d)}")
        return buf.getvalue()
