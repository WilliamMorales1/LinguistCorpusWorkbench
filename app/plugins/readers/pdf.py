from typing import ClassVar

from app.plugins.readers._util import doc


class PdfReader:
    """PdfReader extracts the text layer page by page (no OCR); pages are joined with form feeds."""

    name = "pdf"
    version = "1"
    extensions = (".pdf",)
    options: ClassVar[dict[str, str]] = {"per_page": "true: one document per page"}

    def read(self, filename, data, options=None):
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            pages = [p.get_text() for p in pdf]
            m = pdf.metadata or {}
        if not any(p.strip() for p in pages):
            raise ValueError("PDF has no text layer (scanned?); OCR not supported")
        meta = {"title": m.get("title"), "author": m.get("author")}
        if str((options or {}).get("per_page", "")).lower() in ("1", "true", "yes"):
            stem = filename.rsplit(".", 1)[0].rsplit("/", 1)[-1]
            for i, text in enumerate(pages, 1):
                yield doc(self, filename, text, doc_id=f"{stem}_p{i}", page=i, **meta)
        else:
            yield doc(self, filename, "\f".join(pages), pages=len(pages), **meta)


PLUGINS = [PdfReader]
