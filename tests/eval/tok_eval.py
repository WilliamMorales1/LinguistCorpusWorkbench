# Historical tokenizer A/B; needs the vendored tagger from ~/Public/SpanishIntensifiers/pipeline on PYTHONPATH.
"""A/B tokenizer eval on data/eval/adj_gold.tsv: regex (app) vs Stanza (training pipeline)."""

import json
import os
import re
import sys
import time

import pandas as pd
import torch

ROOT = os.environ.get("ROOT", "")
DEV = "cuda" if torch.cuda.is_available() else "cpu"
sys.path.insert(0, ROOT + "/code")
from app.model import TOKEN
from app.tagger.dataset import clean_words, decode_rows, word_segments

from app.tagger import model as m

DATA = ROOT + "/src/data"
WIN = 1  # paragraphs of context each side

gold = pd.read_csv(
    f"{DATA}/eval/adj_gold.tsv", sep="\t", keep_default_na=False, dtype=str
)
word = re.compile(r"\w+", re.UNICODE)


def window(speaker, phr, adj):
    try:
        with open(f"{DATA}/text/{speaker}.txt", encoding="utf-8") as f:
            paras = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        return [phr]
    want = set(word.findall(phr.lower()))
    best, score = None, -1
    for i, p in enumerate(paras):
        toks = word.findall(p.lower())
        if adj.lower() not in toks:
            continue
        s = len(want & set(toks))
        if s > score:
            best, score = i, s
    if best is None:
        return [phr]
    return paras[max(0, best - WIN) : best + WIN + 1]


def regex_words(paras):
    return [
        w.replace(" ", "").replace("_", "-") for w in TOKEN.findall("\n".join(paras))
    ]


nlp = None


def stanza_words(paras):
    global nlp
    import stanza

    if nlp is None:
        nlp = stanza.Pipeline(
            "es",
            processors={"tokenize": "combined_charlm", "mwt": "combined"},
            verbose=False,
        )
    out = []
    chunks = []
    for p in paras:  # Stanza time/RAM superlinear in length: 10k chars > 9 min
        while len(p) > 2000:
            cut = p.rfind(" ", 0, 2000)
            cut = cut if cut > 0 else 2000
            chunks.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            chunks.append(p)
    for p in chunks:
        added = None
        if p[-1] not in ".,;:!?¡¿…)]\"'":
            added = len(p) + 1
            p += " ."
        doc = nlp(p)
        out += [
            (w.text or "").replace(" ", "").replace("_", "-")
            for s in doc.sentences
            for t in s.tokens
            if t.start_char != added
            for w in t.words
        ]
    return out


variants = {
    "regex (app)": lambda p: regex_words(p),
    "regex+clean": lambda p: clean_words(regex_words(p)),
    "stanza+clean (pipeline)": lambda p: clean_words(stanza_words(p)),
}

windows = [window(r.Speaker, r.Phr, r.Adj) for r in gold.itertuples()]
print(
    f"windows from text: {sum(len(w) > 1 or w[0] != r.Phr for w, r in zip(windows, gold.itertuples()))}/{len(gold)}"
)

only = sys.argv[1:] or list(variants)
words = {}
for name in only:
    t0 = time.time()
    words[name] = ([variants[name](w) for w in windows], time.time() - t0)
    print(name, "tokenized", round(words[name][1], 1), flush=True)
nlp = None
import gc

gc.collect()

net, tok, vocab, maps, margs = m.load(m.HUB_MODEL, DEV)
results = {}
for name in only:
    t0 = time.time()
    recs = [
        {"speaker": str(i), "words": ws, "seg": word_segments(ws)}
        for i, ws in enumerate(words[name][0])
    ]
    tt = words[name][1]
    preds = m.predict_records(
        net, tok, vocab, recs, margs["max_len"], margs.get("context", 0), 32, DEV
    )
    rows = []
    for g, p in zip(gold.itertuples(), preds):
        df = decode_rows(p, maps, token=True)
        hit = df[df["Adj"].str.lower() == g.Adj.lower()] if len(df) else df
        rows.append(
            {
                "y": g.gold_adj == "y",
                "found": len(hit) > 0,
                "int_ok": len(hit) > 0 and (hit["Int"] == g.Int).any(),
                "type_ok": len(hit) > 0 and (hit["Adj_type"] == g.gold_type).any(),
            }
        )
    r = pd.DataFrame(rows)
    y, n = r[r.y], r[~r.y]
    tp, fn_, fp = int(y.found.sum()), int((~y.found).sum()), int(n.found.sum())
    prec, rec = tp / max(tp + fp, 1), tp / max(tp + fn_, 1)
    res = {
        "gold_y": len(y),
        "gold_n": len(n),
        "tp": tp,
        "fn": fn_,
        "fp": fp,
        "host_P": round(prec, 3),
        "host_R": round(rec, 3),
        "host_F1": round(2 * prec * rec / max(prec + rec, 1e-9), 3),
        "Int_agree|found": round(y[y.found].int_ok.mean(), 3),
        "Adj_type_acc|found": round(y[y.found].type_ok.mean(), 3),
        "tokenize_s": round(tt, 1),
        "total_s": round(time.time() - t0, 1),
    }
    results[name] = res
    r.to_csv(ROOT + f"/out/{name.split()[0]}.csv", index=False)
    print(name, json.dumps(res), flush=True)

with open(ROOT + f"/out/tok_eval_{len(only)}.json", "w") as fh:
    json.dump(results, fh, indent=1)
