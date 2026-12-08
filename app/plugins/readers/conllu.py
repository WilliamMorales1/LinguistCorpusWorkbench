from pathlib import Path
from typing import ClassVar

from app.plugins.readers._util import decode, doc


def _blank(v):
    return None if v in ("_", "") else v


class ConlluReader:
    """ConlluReader reads UD treebanks keeping their parse; text from `# text` or forms + SpaceAfter, docs at `# newdoc`."""

    name = "conllu"
    version = "1"
    extensions = (".conllu",)
    options: ClassVar[dict[str, str]] = {
        "split": "newdoc (default: one doc per `# newdoc`, else file) | file | sentence"
    }

    def sentences(self, raw):
        sent, comments = [], {}
        for line in raw.replace("\r\n", "\n").split("\n") + [""]:
            if not line.strip():
                if sent:
                    yield comments, sent
                sent, comments = [], {}
            elif line.startswith("#"):
                key, _, val = line[1:].partition("=")
                comments[key.strip()] = val.strip() if _ else ""
            else:
                cols = line.split("\t")
                if len(cols) != 10:
                    raise ValueError(
                        f"CoNLL-U wants 10 tab-separated columns, got {len(cols)}: {line[:60]!r}"
                    )
                sent.append(cols)

    def lay_out(self, comments, rows, offset):
        """lay_out returns one sentence's surface text, its word rows with offsets (MWT words share the token span), and a CoNLL-U block with sentence-relative offsets."""
        given = comments.get("text")
        out, pieces, pos, mwt_end, span = [], [], 0, 0, None
        block = []
        for c in rows:
            ident = c[0]
            if "." in ident:
                continue
            word = "-" not in ident
            if word and int(ident) <= mwt_end:
                out.append(self.row(c, span))
                block.append(c)
                continue
            form = c[1]
            if given is not None:
                k = given.find(form, pos)
                start = k if k >= 0 else pos
                pos = start + len(form)
            else:
                start = pos
                pos += len(form)
                pieces.append(form)
                if "SpaceAfter=No" not in c[9]:
                    pieces.append(" ")
                    pos += 1
            span = (offset + start, offset + start + len(form))
            misc = [m for m in c[9].split("|") if m and m != "_"]
            misc = [f"start_char={start}", f"end_char={start + len(form)}"] + [
                m for m in misc if not m.startswith(("start_char=", "end_char="))
            ]
            block.append([*c[:9], "|".join(misc)])
            if word:
                out.append(self.row(c, span))
            else:
                mwt_end = int(ident.split("-")[1])
        surface = given if given is not None else "".join(pieces).rstrip()
        lines = [f"# text = {surface}"] + ["\t".join(c) for c in block]
        return surface, out, "\n".join(lines) + "\n\n"

    @staticmethod
    def row(c, span):
        return [
            int(c[0]),
            c[1],
            _blank(c[2]),
            _blank(c[3]),
            _blank(c[5]),
            _int(c[6]),
            _blank(c[7]),
            *span,
        ]

    def read(self, filename, data, options=None):
        split = (options or {}).get("split") or "newdoc"
        stem = Path(filename).stem
        groups, cur = [], None
        for comments, rows in self.sentences(decode(data)):
            new = (
                "newdoc id" in comments or "newdoc" in comments
            ) and split == "newdoc"
            if cur is None or new or split == "sentence":
                cur = {"id": comments.get("newdoc id") if new else None, "sents": []}
                groups.append(cur)
            cur["sents"].append((comments, rows))
        for gi, g in enumerate(groups, 1):
            text, tokens, blocks = "", [], []
            for si, (comments, rows) in enumerate(g["sents"], 1):
                if text:
                    text += "\n"
                surface, toks, block = self.lay_out(comments, rows, len(text))
                text += surface
                blocks.append(block)
                tokens += [[si, *t] for t in toks]
            doc_id = g["id"] or (stem if len(groups) == 1 else f"{stem}_{gi}")
            d = doc(
                self,
                filename,
                text,
                doc_id=doc_id,
                sentences=len(g["sents"]),
                sent_id=g["sents"][0][0].get("sent_id")
                if split == "sentence"
                else None,
            )
            d.tokens = tokens
            d.raw = "".join(blocks)
            yield d


def _int(v):
    try:
        return int(v)
    except ValueError:
        return None


PLUGINS = [ConlluReader]
