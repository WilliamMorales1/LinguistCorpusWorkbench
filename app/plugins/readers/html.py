from html.parser import HTMLParser
from typing import ClassVar

from app.plugins.readers._util import decode, doc

SKIP = {"script", "style", "noscript", "template", "head", "nav", "footer", "svg"}
BLOCK = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "section",
    "article",
    "blockquote",
    "pre",
    "td",
    "th",
}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip, self.title, self.in_title, self.meta = (
            [],
            0,
            "",
            False,
            {},
        )

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            a = dict(attrs)
            key = a.get("name") or a.get("property")
            if key in (
                "author",
                "date",
                "description",
                "article:published_time",
            ) and a.get("content"):
                self.meta[key.split(":")[-1]] = a["content"]
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in SKIP and self.skip:
            self.skip -= 1
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


class HtmlReader:
    """HtmlReader keeps visible body text (no script, style, nav, footer); title and meta tags become metadata."""

    name = "html"
    version = "1"
    extensions = (".html", ".htm", ".xhtml")
    options: ClassVar[dict[str, str]] = {}

    def read(self, filename, data, options=None):
        p = _Text()
        p.feed(decode(data))
        p.close()
        lines = [" ".join(l.split()) for l in "".join(p.parts).splitlines()]
        text = "\n".join(l for l in lines if l)
        yield doc(self, filename, text, title=p.title.strip() or None, **p.meta)


PLUGINS = [HtmlReader]
