"""Shared helpers for readers."""

from pathlib import Path

from app.plugins.base import Document


def decode(data: bytes) -> str:
    """decode tries UTF-8 (with BOM), then Latin-1, which never fails."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def doc(reader, filename, text, doc_id=None, **meta):
    return Document(
        doc_id=doc_id or Path(filename).stem,
        text=text,
        source=filename,
        format=reader.name,
        meta={k: v for k, v in meta.items() if v not in (None, "")},
    )
