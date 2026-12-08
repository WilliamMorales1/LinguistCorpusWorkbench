"""Convert adj_gold.tsv (500 hand-labelled ADJ rows) into JSONL intensifier spans (label INT) for /api/eval.

Each row labels one adjective, so phrases are cut to BEFORE words before it and AFTER after it;
full phrases would count intensifiers of unlabelled adjectives as false positives.
"""

import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

BEFORE, AFTER = 4, 1
SRC = Path.home() / "Public/SpanishIntensifiers/data/eval/adj_gold.tsv"


def tokenize(text):
    return [
        (m.group(), m.start(), m.end())
        for m in re.finditer(r"\w+|[^\w\s]", text, re.UNICODE)
    ]


def fold(s):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", s.lower())
        if unicodedata.category(c) != "Mn"
    )


def adj_index(toks, adj, intens):
    """adj_index finds the row's adjective token, preferring one its intensifier precedes; rows give a lemma, so match a stem."""
    a = fold(adj)
    stem = a[: max(3, len(a) - 2)]
    cands = [k for k, (w, _, _) in enumerate(toks) if fold(w) == a] or [
        k for k, (w, _, _) in enumerate(toks) if fold(w).startswith(stem)
    ]
    if intens not in ("/", ""):
        near = [
            k
            for k in cands
            if (sp := int_span(toks, k, intens))
            and sp[0] >= toks[max(0, k - BEFORE)][1]
        ]
        cands = near or cands
    return cands[-1] if cands else None


def int_span(toks, k, intens):
    if intens.startswith("-"):
        return toks[k][1], toks[k][2]
    words = fold(intens).split()
    n = len(words)
    for j in range(k - n, -1, -1):
        if [fold(w) for w, _, _ in toks[j : j + n]] == words:
            return toks[j][1], toks[j + n - 1][2]
    return None


def main(src=SRC, out=Path(__file__).with_name("int_gold.jsonl")):  # noqa: B008
    with open(src, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    ex, miss = {}, []
    for r in rows:
        phr = r["Phr"].strip()
        toks = tokenize(phr)
        k = adj_index(toks, r["Adj"], r["Int"])
        if k is None:
            miss.append((r["Int"], r["Adj"], phr))
            continue
        a, b = toks[max(0, k - BEFORE)][1], toks[min(len(toks) - 1, k + AFTER)][2]
        text = phr[a:b]
        e = ex.setdefault(
            (r["Speaker"], phr, k),
            {
                "text": text,
                "label": [],
                "meta": {"speaker": r["Speaker"], "adj": r["Adj"]},
            },
        )
        if r["Int"] in ("/", ""):
            continue
        span = int_span(toks, k, r["Int"])
        if span is None or span[0] < a:
            miss.append((r["Int"], r["Adj"], phr))
        elif [span[0] - a, span[1] - a, "INT"] not in e["label"]:
            e["label"].append([span[0] - a, span[1] - a, "INT"])
    with open(out, "w", encoding="utf-8") as f:
        for e in ex.values():
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(
        f"{len(rows)} rows, {len(ex)} examples, {sum(len(e['label']) for e in ex.values())} INT spans, {len(miss)} unplaced -> {out}"
    )
    for m in miss:
        print("unplaced:", m)


if __name__ == "__main__":
    main()
