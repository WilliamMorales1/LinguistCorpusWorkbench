import io
from typing import ClassVar

from app.plugins.readers._util import doc


class DocxReader:
    """DocxReader joins paragraph and table text, one paragraph per line."""

    name = "docx"
    version = "1"
    extensions = (".docx",)
    options: ClassVar[dict[str, str]] = {}

    def read(self, filename, data, options=None):
        import docx

        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append("\t".join(c.text for c in row.cells))
        # core properties (author, created) are skipped: often tool defaults, and they would show up as factors
        yield doc(self, filename, "\n".join(parts))


PLUGINS = [DocxReader]
