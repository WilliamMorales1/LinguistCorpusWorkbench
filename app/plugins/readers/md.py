import re
from typing import ClassVar

from app.plugins.readers._util import decode, doc

# order matters: code fences before inline code, images before links
RULES = [
    (re.compile(r"^```.*?^```[ \t]*$", re.MULTILINE | re.DOTALL), ""),
    (re.compile(r"^---\n.*?\n---\n", re.DOTALL), ""),
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"^#{1,6}[ \t]+", re.MULTILINE), ""),
    (re.compile(r"^[ \t]*>[ \t]?", re.MULTILINE), ""),
    (re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+", re.MULTILINE), ""),
    (re.compile(r"(\*\*|__)(.+?)\1"), r"\2"),
    (re.compile(r"(?<![\w*])([*_])(?!\s)(.+?)(?<!\s)\1(?![\w*])"), r"\2"),
    (re.compile(r"<[^>\n]+>"), ""),
]


class MdReader:
    """MdReader keeps Markdown prose and drops markup, code blocks, and front matter."""

    name = "md"
    version = "1"
    extensions = (".md", ".markdown")
    options: ClassVar[dict[str, str]] = {}

    def read(self, filename, data, options=None):
        text = decode(data).replace("\r\n", "\n")
        title = next(
            (l[2:].strip() for l in text.splitlines() if l.startswith("# ")), None
        )
        for rx, sub in RULES:
            text = rx.sub(sub, text)
        yield doc(self, filename, text, title=title)


PLUGINS = [MdReader]
