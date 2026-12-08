import json
from pathlib import Path
from typing import ClassVar

from app.plugins.readers._util import decode, doc

TEXT_GUESSES = ("text", "texto", "content", "body", "transcript", "utterance")


def get_path(obj, path):
    for key in path.split("."):
        obj = obj[int(key)] if isinstance(obj, list) else obj[key]
    return obj


def flat(obj, prefix=""):
    out = {}
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flat(v, key + "."))
        elif not isinstance(v, list):
            out[key] = v
    return out


class JsonReader:
    """JsonReader reads JSON (list of records, or one record) and JSON Lines; one document per record."""

    name = "json"
    version = "1"
    extensions = (".json", ".jsonl", ".ndjson")
    options: ClassVar[dict[str, str]] = {
        "text_path": "dotted path to text, e.g. data.body (default: guessed)",
        "id_path": "dotted path used as doc_id",
    }

    def read(self, filename, data, options=None):
        options = options or {}
        raw = decode(data)
        if filename.lower().endswith(".json"):
            parsed = json.loads(raw)
            records = parsed if isinstance(parsed, list) else [parsed]
        else:
            records = [json.loads(l) for l in raw.splitlines() if l.strip()]
        stem = Path(filename).stem
        for i, rec in enumerate(records, 1):
            if isinstance(rec, str):
                yield doc(self, filename, rec, doc_id=f"{stem}_{i}", row=i)
                continue
            path = options.get("text_path") or next(
                (g for g in TEXT_GUESSES if g in rec), None
            )
            if path is None:
                raise ValueError(
                    f"record {i}: no text key; set text_path (keys: {list(rec)})"
                )
            text = get_path(rec, path)
            meta = {k: v for k, v in flat(rec).items() if k != path}
            doc_id = (
                str(get_path(rec, options["id_path"]))
                if options.get("id_path")
                else f"{stem}_{i}"
            )
            yield doc(self, filename, str(text), doc_id=doc_id, row=i, **meta)


PLUGINS = [JsonReader]
