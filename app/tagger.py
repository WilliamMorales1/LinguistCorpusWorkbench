"""Tagger: finds slots (parser tokens matching a filter) and their variants."""

import json
import re
import unicodedata
from bisect import bisect_right
from pathlib import Path

import pandas as pd

from app.demo.spanish.checkpoint import NAME as SPANISH_MODEL

# hidden docs column: the file's own parse, used when the parser option `from_file` is on
CONLLU = "_conllu"

DEFAULT = {
    "language": "en",
    # from_file: CoNLL-U documents keep their own annotation instead of being re-parsed
    "parser": {"pos": True, "depparse": True, "from_file": False},
    # mode "words": slots are parser words matching the rules; "variants": every variant match is a slot
    "slots": {
        "mode": "words",
        "upos": [],
        "lemmas": [],
        "pattern": "",
        "exclude": [],
        "deprel": [],
        "exclude_deprel": [],
        "feats": [],
        "head_upos": [],
        "head_deprel": [],
        "head_feats": [],
        "has_dependent": [],
        # mode "variants" only: words matching these token rules with no variant in reach are zero tokens
        "zero": {},
    },
    # side: before / after / both; scope: "window" (nearby words), "dependents" (of the slot), "linked" (dependent, head, or sibling)
    "variants": {
        "source": "model",
        "model": "",
        "labels": [],
        "words": [],
        "before": 3,
        "side": "before",
        "scope": "window",
        "on_slot": True,
        "value": "text",
        "zero": "zero",
        "slot_names": [],
        "slot_forms": [],
        "groups": {},
        "group_default": "other",
        "fold_accents": False,
    },
    "paragraphs": "auto",
    "speaker_prefix": False,
    "metadata": {"file": "", "key": ""},
}
MAX_CHARS = 2000
PARSE_BATCH = 50
PREVIEW_SENTENCES = 10
NA_MARKERS = [
    "/",
    "-",
    "--",
    "?",
    "NA",
    "N/A",
    "n/a",
    "na",
    "none",
    "None",
    "NULL",
    "null",
    "",
]
NO_VARIANT_GROUP = "none"


def merge_config(cfg):
    """merge_config fills missing keys of a user config from DEFAULT."""
    out = json.loads(json.dumps(DEFAULT))
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    given = (cfg or {}).get("variants")
    if isinstance(given, dict) and "source" not in given and given.get("words"):
        out["variants"]["source"] = "words"
    if isinstance(out["parser"], dict) and out["parser"]["pos"] is False:
        out["parser"]["depparse"] = False
    return out


def words_list(value):
    if isinstance(value, str):
        # Same rules as the UI box: "\," is a literal comma, "\\" a literal backslash.
        parts = re.findall(r"(?:\\[,\\]|[^,\n])*", value)
        value = [re.sub(r"\\([,\\])", r"\1", w) for w in parts]
    return [w.strip() for w in value or [] if w and w.strip()]


def line_mode(text):
    """line_mode guesses whether each line is its own paragraph (transcript turns) or lines are wrapped prose."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if len(lines) < 2 or not re.search(r"\n\s*\n", text.strip()):
        return True
    ends = sum(bool(re.search(r"[.?!…:;\"'»”)\]]$", x)) for x in lines)
    return ends >= len(lines) / 2


def paragraphs(text, mode="auto", limit=MAX_CHARS):
    """paragraphs splits text into paragraphs under limit chars; Stanza's parser slows superlinearly on long ones."""
    by_line = mode == "line" or (mode == "auto" and line_mode(text))
    out = []
    for para in re.split(r"\n" if by_line else r"\n\s*\n", text):
        para = re.sub(r"\s*\n\s*", " ", para).strip()
        while len(para) > limit:
            cut = max(
                (m.end() for m in re.finditer(r"[.?!…]\s+", para[:limit])), default=0
            ) or para.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            out.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            out.append(para)
    return out


def expand_word_span(text, start, end):
    """expand_word_span maps a predicted subword back to its full written word."""

    def word_char(char):
        return (
            char == "_" or char.isalnum() or unicodedata.category(char).startswith("M")
        )

    while start > 0 and word_char(text[start - 1]):
        start -= 1
    while end < len(text) and word_char(text[end]):
        end += 1
    return start, end


class ModelSpans:
    """ModelSpans gives character spans a token-classification model labels with one of the chosen entity types."""

    def __init__(self, path, labels, device="cpu"):
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer

        self.torch = torch
        self.device = device
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = (
            AutoModelForTokenClassification.from_pretrained(path).to(device).eval()
        )
        self.labels = set(labels or [])

    def kinds(self):
        return sorted(
            {entity(t) for t in self.model.config.id2label.values() if t != "O"}
        )

    def __call__(self, text):
        enc = self.tok(
            text,
            return_offsets_mapping=True,
            truncation=True,
            max_length=512,
            return_tensors="pt",
        )
        offsets = enc.pop("offset_mapping")[0].tolist()
        with self.torch.no_grad():
            inputs = {k: t.to(self.device) for k, t in enc.items()}
            ids = self.model(**inputs).logits[0].argmax(-1).tolist()
        spans = []
        for (s, e), i in zip(offsets, ids):
            tag = self.model.config.id2label[i]
            kind = entity(tag)
            if s == e or tag == "O" or (self.labels and kind not in self.labels):
                continue
            s, e = expand_word_span(text, s, e)
            # BIO labels mark words; expand subwords and preserve multiword entities.
            if (
                spans
                and spans[-1][2] == kind
                and (
                    s <= spans[-1][1]
                    or (tag.startswith("I-") and text[spans[-1][1] : s].isspace())
                )
            ):
                spans[-1][1] = e
            else:
                spans.append([s, e, kind])
        return [tuple(x) for x in spans]


def entity(tag):
    return tag[2:] if tag[:2] in ("B-", "I-") else tag


# scripts written without spaces between words: word-boundary checks would never match inside them
NO_SPACE = re.compile(
    r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f]"
)


def word_rx(w):
    """word_rx matches w as a whole word; an edge that is not a letter (n', 'll) or a no-space script needs no boundary."""
    body = re.escape(w)
    if NO_SPACE.search(w):
        return body
    return (
        (r"(?<!\w)" if re.match(r"\w", w) else "")
        + body
        + (r"(?!\w)" if re.search(r"\w$", w) else "")
    )


class WordSpans:
    """WordSpans gives character spans of listed words or phrases (whole words, case-insensitive)."""

    def __init__(self, words):
        words = sorted(words_list(words), key=len, reverse=True)
        self.rx = (
            re.compile("|".join(word_rx(w) for w in words), re.IGNORECASE)
            if words
            else None
        )

    def __call__(self, text):
        return (
            [(m.start(), m.end(), "WORD") for m in self.rx.finditer(text)]
            if self.rx
            else []
        )


def spans_finder(cfg, models_root, device="cpu", checkpoint_path=None):
    v = cfg["variants"]
    if v["source"] == "model":
        name = v.get("model") or ""
        if name == SPANISH_MODEL:
            from app.demo.spanish.run import SpanishSpans

            return SpanishSpans(checkpoint_path, words_list(v.get("labels")), device)
        path = Path(models_root) / name
        if not name or not (path / "config.json").exists():
            raise ValueError(f"model {name!r} not found; add it under Models")
        return ModelSpans(str(path), words_list(v.get("labels")), device)
    if not words_list(v.get("words")):
        raise ValueError(
            "the variant word list is empty: type the variant words (one per line), or choose 'A trained neural model'"
        )
    return WordSpans(v.get("words"))


def fold(text, on=True):
    """fold lowercases text and, if on, strips accents (más = mas)."""
    text = text.lower()
    if not on:
        return text
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)
    )


def feats_of(w):
    return (
        {f.lower() for f in (w.feats or "").split("|") if f} if w is not None else set()
    )


def rel_in(rel, rels):
    rel = (rel or "").lower()
    return rel in rels or rel.split(":")[0] in rels


def has_rules(s):
    return any(
        words_list(s.get(k))
        for k in (
            "upos",
            "lemmas",
            "deprel",
            "feats",
            "head_upos",
            "head_deprel",
            "head_feats",
            "has_dependent",
        )
    ) or bool(s.get("pattern"))


def token_rules(s):
    """token_rules returns ok(sent, w) for one set of token rules (slot rules or zero rules)."""
    low = lambda key: {x.lower() for x in words_list(s.get(key))}
    deprels, no_deprels, lemmas, exclude = (
        low("deprel"),
        low("exclude_deprel"),
        low("lemmas"),
        low("exclude"),
    )
    feats, head_feats, has_dep = low("feats"), low("head_feats"), low("has_dependent")
    upos = {u.upper() for u in words_list(s.get("upos"))}
    head_deprels = low("head_deprel")
    head_upos = {u.upper() for u in words_list(s.get("head_upos"))}
    rx = re.compile(s["pattern"], re.IGNORECASE) if s.get("pattern") else None

    def ok(sent, w):
        lemma = (w.lemma or w.text).lower()
        rel = (w.deprel or "").lower()
        if not (
            (not upos or w.upos in upos)
            and (not lemmas or lemma in lemmas)
            and (not rx or rx.search(w.text))
            and lemma not in exclude
            and w.text.lower() not in exclude
            and (not deprels or rel_in(rel, deprels))
            and not rel_in(rel, no_deprels)
            and feats <= feats_of(w)
        ):
            return False
        if head_upos or head_deprels or head_feats:
            head = sent.words[w.head - 1] if w.head else None
            if head_deprels and (head is None or not rel_in(head.deprel, head_deprels)):
                return False
            if (
                head_upos and (head is None or head.upos not in head_upos)
            ) or not head_feats <= feats_of(head):
                return False
        return not (
            has_dep
            and not any(
                rel_in(c.deprel, has_dep) or (c.lemma or c.text).lower() in has_dep
                for c in sent.words
                if c.head == w.id
            )
        )

    return ok


def slot_filter(cfg):
    """slot_filter returns ok(sent, w) for the slot rules, with the set of listed variant words it drops as slots and the zero-token rule (or None)."""
    s, v = cfg["slots"], cfg["variants"]
    by_variant = s.get("mode") == "variants"
    if not by_variant and not has_rules(s):
        raise ValueError(
            "choose at least one token rule: part of speech, lemma list, word pattern, relation, or grammatical feature"
        )
    ok = token_rules(s)
    # a slot word that is itself a listed variant word is a variant ("most"), not a slot, unless slots are a lemma list
    ok.variant_words = set()
    if not by_variant and v.get("source") != "model" and int(v.get("before", 3) or 0):
        ok.variant_words = (
            set()
            if words_list(s.get("lemmas"))
            else {w.lower() for w in words_list(v.get("words"))}
        )
    zero = s.get("zero") or {}
    if not isinstance(zero, dict):
        raise TypeError("Zero token rules must be an object of token rules.")
    ok.zero = token_rules(zero) if by_variant and has_rules(zero) else None
    return ok


def form_rx(pattern):
    """form_rx reads a slot-form pattern: *ing (ends with), un* (starts with), or a regular expression."""
    core = pattern.strip("*")
    if core and pattern != core and not re.search(r"[\\.^$+?()\[\]{}|*]", core):
        return (
            ("^" if not pattern.startswith("*") else "")
            + re.escape(core)
            + ("$" if not pattern.endswith("*") else "")
        )
    return pattern


def slot_form(word, v):
    """slot_form names the slot by its own form (suffix variables); first matching slot_forms rule wins."""
    text = fold(word, v.get("fold_accents"))
    for pattern, name in v.get("slot_forms") or []:
        if pattern and re.search(form_rx(pattern), text, re.IGNORECASE):
            return name
    return None


def name_variant(text, on_slot, v):
    """name_variant turns matched text into the variant value; on-slot matches go through slot_names rules first."""
    text = fold(text, v.get("fold_accents"))
    if on_slot:
        for pattern, name in v.get("slot_names") or []:
            if pattern and re.search(pattern, text, re.IGNORECASE):
                return name
    return text


def word_places(sent):
    start = sent.tokens[0].start_char
    return [
        (w.parent.start_char - start, w.parent.end_char - start) for w in sent.words
    ]


def span_value(sent, where, s, e, kind, on_slot, v, form=None):
    """span_value names a matched span; form is the model's own spelling of it, used in place of the text."""
    if v.get("value") == "label":
        return kind
    if v.get("value") == "lemma":
        lemmas = [
            (w.lemma or w.text)
            for w, (wa, wb) in zip(sent.words, where)
            if s < wb and e > wa
        ]
        return fold(" ".join(lemmas) or sent.text[s:e], v.get("fold_accents"))
    return name_variant(form or sent.text[s:e], on_slot, v)


def linked(sent, i, kids_only=False):
    """linked gives indexes of words joined to word i in the parse: its dependents, and unless kids_only its head and the head's other dependents."""
    w = sent.words[i]
    return {
        j
        for j, x in enumerate(sent.words)
        if j != i
        and (
            x.head == w.id
            or (not kids_only and (x.id == w.head or (w.head and x.head == w.head)))
        )
    }


def find_variant(sent, i, spans, v, where=None):
    where = where or word_places(sent)
    a, b = where[i]
    if v.get("on_slot", True):
        for s, e, kind, *form in spans:
            if s < b and e > a:
                # a span on part of the slot word names the whole word (pesad -> pesadísima)
                return span_value(
                    sent, where, min(s, a), max(e, b), kind, True, v, *form
                )
    form = slot_form(sent.words[i].text, v)
    if form:
        return form
    n, side = int(v.get("before", 3) or 0), v.get("side") or "before"
    if v.get("scope") in ("linked", "dependents"):
        near = linked(sent, i, v.get("scope") == "dependents")
    else:
        near = set(range(max(0, i - n), i + n + 1)) - {i}
    near = {
        j
        for j in near
        if j < len(where) and (side != "before" or j < i) and (side != "after" or j > i)
    }
    best = None
    for s, e, kind, *form in spans:
        if s < b and e > a:
            continue
        hit = [abs(j - i) for j in near if s < where[j][1] and e > where[j][0]]
        # nearest wins; on a tie the word before the slot wins
        if hit and (best is None or (min(hit), e > a) < best[0]):
            best = ((min(hit), e > a), s, e, kind, *form)
    if best:
        return span_value(sent, where, *best[1:4], False, v, *best[4:])
    return v.get("zero") or "zero"


def variant_slots(sent, spans, ok, v):
    """variant_slots makes every variant match a slot (envelope = where any variant occurs); slot rules, if any, must hold on a word of the match. Zero rules add zero tokens."""
    where = word_places(sent)
    out = []
    if ok.zero:
        zero = v.get("zero") or "zero"
        for i, w in enumerate(sent.words):
            if (
                w.parent.start_char is not None
                and ok.zero(sent, w)
                and find_variant(sent, i, spans, {**v, "slot_forms": []}, where) == zero
            ):
                out.append((w, zero))
    for s, e, kind, *form in spans:
        words = [
            w
            for w, (wa, wb) in zip(sent.words, where)
            if s < wb and e > wa and wa is not None
        ]
        if words and any(ok(sent, w) for w in words):
            value = span_value(sent, where, s, e, kind, False, v, *form)
            out.append((words[0], value))
    return sorted(out, key=lambda x: x[0].id) if ok.zero else out


# Stanza/UD names -> names a non-coder can read in dropdowns, charts, and csv.
COLUMNS = {
    "upos": "part_of_speech",
    "deprel": "relation",
    "feats": "features",
    "head_upos": "head_part_of_speech",
    "head_feats": "head_features",
    "prev_word": "word_before",
    "next_word": "word_after",
    "copula": "has_copula",
}


def plain_columns(slots):
    """plain_columns renames Stanza/UD column names in a slots table to COLUMNS names."""
    return slots.rename(columns=COLUMNS)


def word_factors(sent, w):
    kids = [c for c in sent.words if c.head == w.id]
    head = sent.words[w.head - 1] if w.head else None
    negated = any(
        "Polarity=Neg" in (c.feats or "") for c in kids
    ) or "Polarity=Neg" in (w.feats or "")
    subj = next((c for c in kids if rel_in(c.deprel, {"nsubj", "csubj"})), None)
    prev = sent.words[w.id - 2] if w.id > 1 else None
    nxt = sent.words[w.id] if w.id < len(sent.words) else None
    return {
        "slot": w.text,
        "lemma": w.lemma or w.text,
        "upos": w.upos,
        "deprel": w.deprel,
        "feats": w.feats or "",
        "head_lemma": head.lemma if head else "",
        "head_upos": head.upos if head else "ROOT",
        "head_feats": (head.feats or "") if head else "",
        "subject": (subj.text.lower() if subj.upos == "PRON" else subj.upos)
        if subj
        else "none",
        "prev_word": prev.text.lower() if prev else "",
        "next_word": nxt.text.lower() if nxt else "",
        "copula": "yes" if any(c.deprel == "cop" for c in kids) else "no",
        "negated": "yes" if negated else "no",
    }


def read_table(path):
    """read_table reads a csv/tsv/xlsx sheet; missing markers ("/", "NA") become empty, mostly-numeric columns numbers."""
    path = Path(path)
    kw = {"na_values": NA_MARKERS, "keep_default_na": True}
    if path.suffix.lower() in (".xlsx", ".xls"):
        table = pd.read_excel(path, **kw)
    elif path.suffix.lower() in (".tsv", ".tab"):
        table = pd.read_csv(path, sep="\t", encoding="utf-8-sig", **kw)
    else:
        table = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig", **kw)
    table.columns = [str(c).strip().lstrip("\ufeff") for c in table.columns]
    for c in table.columns:
        if table[c].dtype == object:
            vals = table[c].dropna().astype(str).str.strip()
            num = pd.to_numeric(vals, errors="coerce")
            if len(vals) and num.notna().mean() >= 0.9:
                table[c] = pd.to_numeric(
                    table[c].astype(str).str.strip(), errors="coerce"
                )
    return table


def key_values(col):
    """key_values turns an id column into strings the way document ids look (12.0 -> "12")."""
    return col.map(
        lambda x: (
            str(int(x)) if isinstance(x, float) and x.is_integer() else str(x).strip()
        )
    )


def add_metadata(slots, cfg, cwd):
    m = cfg["metadata"]
    if not m.get("file"):
        return slots, None
    table = read_table(Path(cwd) / m["file"])
    key = m.get("key") or table.columns[0]
    if key not in table.columns:
        raise ValueError(f"{m['file']} has no column {key!r}")
    table = table.dropna(subset=[key]).drop_duplicates(key)
    table[key] = key_values(table[key])
    table = table[[c for c in table.columns if c == key or c not in slots.columns]]
    missing = sorted(set(slots["doc"]) - set(table[key]))
    out = slots.merge(table, left_on="doc", right_on=key, how="left")
    if key != "doc":
        out = out.drop(columns=[key])
    return out, missing


def pipe_args(device="cpu"):
    return {**PIPE, "use_gpu": device == "cuda"}


PIPE = {
    "download_method": None,
    "verbose": False,
    "pos_batch_size": 1000,
    "depparse_batch_size": 1000,
}


def parser_stages(cfg):
    s, v, parser = cfg["slots"], cfg["variants"], cfg["parser"]
    zero = s.get("zero") if isinstance(s.get("zero"), dict) else {}
    rule = lambda k: words_list(s.get(k)) or words_list(zero.get(k))
    if not isinstance(parser, dict) or any(
        not isinstance(parser[k], bool) for k in DEFAULT["parser"]
    ):
        raise ValueError("Parser stage settings must be true or false.")
    stages = ["tokenize", "mwt"]
    if parser["pos"]:
        stages.extend(["pos", "lemma"])
    elif any(rule(k) for k in ("upos", "lemmas", "feats")) or v.get("value") == "lemma":
        raise ValueError(
            "Part-of-speech tagging is required for part-of-speech rules, lemma rules or values, and grammatical features."
        )
    if parser["depparse"]:
        stages.append("depparse")
    elif any(
        rule(k)
        for k in (
            "deprel",
            "exclude_deprel",
            "head_upos",
            "head_deprel",
            "head_feats",
            "has_dependent",
        )
    ) or (
        (s["mode"] != "variants" or has_rules(s.get("zero") or {}))
        and v.get("scope") in ("linked", "dependents")
    ):
        raise ValueError(
            "Dependency parsing is required for relation, head, and dependent rules and for looking up linked or dependent words."
        )
    return stages


def parse(nlp, text, mode, speaker_prefix=False):
    """parse yields (sentence, speaker), parsing PARSE_BATCH paragraphs at a time."""
    paras, speakers = [], []
    if speaker_prefix:
        for line in text.splitlines():
            match = re.match(r"^([^:\n]{1,80}):\s+(.+)$", line.strip())
            speaker, clean = (
                (match.group(1).strip(), match.group(2)) if match else ("", line)
            )
            chunks = paragraphs(clean, "line")
            paras.extend(chunks)
            speakers.extend([speaker] * len(chunks))
    else:
        paras = paragraphs(text, mode)
        speakers = [""] * len(paras)
    for i in range(0, len(paras), PARSE_BATCH):
        batch = paras[i : i + PARSE_BATCH]
        starts, offset = [], 0
        for para in batch:
            starts.append(offset)
            offset += len(para) + 2
        for sent in nlp("\n\n".join(batch)).sentences:
            index = min(
                bisect_right(starts, sent.tokens[0].start_char) - 1, len(batch) - 1
            )
            yield sent, speakers[i + index]


def run(
    docs,
    cfg,
    cwd,
    models_root,
    progress=lambda done, total: None,
    preview=0,
    checkpoint_path=None,
    device="cpu",
):
    """run tags docs with cfg on device ("cpu" or "cuda"); returns slots and a report."""
    cfg = merge_config(cfg)
    v = cfg["variants"]
    stages = parser_stages(cfg)
    ok = slot_filter(cfg)
    finder = spans_finder(cfg, models_root, device, checkpoint_path)
    # model finders may define annotate(sent) -> (spans, {word index: {column: value}})
    annotate = getattr(finder, "annotate", None) or (lambda s: (finder(s.text), {}))
    adjective_type = None
    if (
        cfg["language"] == "es"
        and "depparse" in stages
        and cfg["parser"].get("spanish_adjective_type")
    ):
        from app.demo.spanish.adjective import adjective_type

    import stanza

    def pipeline():
        try:
            return stanza.Pipeline(
                cfg["language"], processors=",".join(stages), **pipe_args(device)
            )
        except Exception:  # noqa: BLE001
            # languages without multi-word tokens
            try:
                return stanza.Pipeline(
                    cfg["language"],
                    processors=",".join(p for p in stages if p != "mwt"),
                    **pipe_args(device),
                )
            except Exception as exc:  # noqa: BLE001
                raise ValueError(
                    f"no parser installed for language {cfg['language']!r}; pick another language or download it next to the Language box ({exc})"
                )

    from_file = bool(cfg["parser"].get("from_file")) and CONLLU in docs.columns
    nlp = None
    folded = v.get("fold_accents")
    groups = {fold(str(k), folded): g for k, g in (v.get("groups") or {}).items()}
    zero = v.get("zero") or "zero"
    by_variant = cfg["slots"].get("mode") == "variants"
    rows, dropped, seen, read = [], 0, 0, 0
    # preview stops early; the sentence cap keeps rare-slot previews short
    limit = (preview, preview * PREVIEW_SENTENCES) if preview else None
    extra = [c for c in docs.columns if c not in ("doc", "file", "text", CONLLU)]
    for n, d in enumerate(docs.to_dict("records")):
        if limit and (len(rows) >= limit[0] or seen >= limit[1]):
            break
        progress(n, len(docs))
        read += 1
        use_prefix = bool(cfg.get("speaker_prefix")) and str(
            d.get("file", "")
        ).lower().endswith(".txt")
        if from_file and isinstance(d.get(CONLLU), str) and d[CONLLU]:
            from stanza.utils.conll import CoNLL

            sents = ((s, "") for s in CoNLL.conll2doc(input_str=d[CONLLU]).sentences)
        else:
            nlp = nlp or pipeline()
            sents = parse(
                nlp, str(d["text"]), cfg.get("paragraphs") or "auto", use_prefix
            )
        for k, (sent, speaker) in enumerate(sents):
            if limit and (len(rows) >= limit[0] or seen >= limit[1]):
                break
            seen += 1
            found, fields = [], {}
            if by_variant:
                spans, fields = annotate(sent)
                found = variant_slots(sent, spans, ok, v)
            else:
                spans, where = None, None
                for i, w in enumerate(sent.words):
                    if w.parent.start_char is None or not ok(sent, w):
                        continue
                    if w.text.lower() in ok.variant_words:
                        dropped += 1
                        continue
                    if spans is None:
                        (spans, fields), where = annotate(sent), word_places(sent)
                    found.append((w, find_variant(sent, i, spans, v, where)))
            for w, variant in found:
                row = {
                    "doc": str(d["doc"]),
                    "sentence_id": k + 1,
                    **word_factors(sent, w),
                    "variant": variant,
                }
                if groups:
                    row["variant_group"] = (
                        NO_VARIANT_GROUP
                        if variant == zero
                        else groups.get(
                            fold(variant, folded), v.get("group_default") or "other"
                        )
                    )
                row["sentence"] = sent.text
                a = w.parent.start_char - sent.tokens[0].start_char
                if limit:
                    row["left"], row["right"] = (
                        sent.text[:a],
                        sent.text[a + len(w.parent.text) :],
                    )
                else:
                    row["slot_at"] = a
                # parser and file columns win over model fields of the same name
                for name, value in fields.get(w.id - 1, {}).items():
                    row.setdefault(name, value)
                if adjective_type:
                    row["Adjective type"] = adjective_type(sent, w)
                row.update({c: d[c] for c in extra})
                if use_prefix and speaker:
                    row["speaker"] = speaker
                rows.append(row)
    progress(len(docs), len(docs))
    slots = pd.DataFrame(rows[:preview] if preview else rows)
    if slots.empty:
        slots = pd.DataFrame(
            columns=[
                "doc",
                "sentence_id",
                "slot",
                "lemma",
                "upos",
                "deprel",
                "variant",
                "sentence",
            ]
        )
    if not cfg["parser"]["depparse"]:
        slots = slots.drop(
            columns=[
                "deprel",
                "head_lemma",
                "head_upos",
                "head_feats",
                "subject",
                "copula",
                "negated",
            ],
            errors="ignore",
        )
    if not cfg["parser"]["pos"]:
        slots = slots.drop(columns=["lemma", "upos", "feats"], errors="ignore")
    slots, missing = add_metadata(slots, cfg, cwd)
    report = {
        "documents": len(docs),
        "slots": len(slots),
        "applied": int((slots["variant"] != zero).sum()) if len(slots) else 0,
        "device": device,
    }
    if dropped:
        report["dropped_variant_words"] = dropped
    if groups and len(slots):
        # a listed group may share the default's name, so test the variant itself
        other = slots.loc[
            (slots["variant"] != zero)
            & ~slots["variant"].map(lambda x: fold(x, folded) in groups),
            "variant",
        ]
        if len(other):
            report["ungrouped"] = {
                str(k): int(c) for k, c in other.value_counts().head(20).items()
            }
    if missing:
        report["metadata_missing"] = missing[:20]
    if preview:
        report.update(preview_sentences=seen, preview_documents=read)
    return plain_columns(slots), report
