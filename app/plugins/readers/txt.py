from typing import ClassVar

from app.plugins.readers._util import decode, doc


class TxtReader:
    """TxtReader decodes plain text as UTF-8, falling back to Latin-1."""

    name = "txt"
    version = "1"
    extensions = (".txt",)
    options: ClassVar[dict[str, str]] = {}

    def read(self, filename, data, options=None):
        yield doc(self, filename, decode(data))


PLUGINS = [TxtReader]
