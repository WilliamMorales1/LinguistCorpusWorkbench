"""Builds tests/dev/<corpus>/ (texts/, speakers.csv, <variable>.gold.csv) from Universal Dependencies spoken treebanks; gold codes come from UD gold trees plus hand exclusions.

Usage: python tests/eval/build_dev_variables.py <ud_dir>
<ud_dir> holds UD_English-GUM/en_gum-ud-{train,dev,test}.conllu and UD_French-ParisStories/fr_parisstories-ud-{dev,test}.conllu.
ja_ranuki is hand-written (no open spoken Japanese treebank with ra-nuki forms) and not rebuilt here.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "dev"


def read(path):
    with open(path, encoding="utf-8") as fh:
        yield from _read(fh)


def _read(fh):
    doc, meta, toks = None, {}, []
    for line in fh:
        line = line.rstrip("\n")
        if line.startswith("# newdoc id"):
            doc = line.split("=", 1)[1].strip()
        elif line.startswith("#"):
            k, _, v = line[2:].partition("=")
            meta[k.strip()] = v.strip()
        elif not line:
            if toks:
                yield doc, meta, toks
            meta, toks = {}, []
        else:
            c = line.split("\t")
            if "-" in c[0] or "." in c[0]:
                continue
            toks.append(
                {
                    "id": int(c[0]),
                    "form": c[1],
                    "lemma": c[2],
                    "upos": c[3],
                    "feats": c[5],
                    "head": int(c[6]),
                    "deprel": c[7],
                }
            )
    if toks:
        yield doc, meta, toks


def kids(t, x):
    return [k for k in t if k["head"] == x["id"]]


def write_corpus(corpus, docs, meta_rows):
    d = OUT / corpus
    (d / "texts").mkdir(parents=True, exist_ok=True)
    for old in (d / "texts").glob("*.txt"):
        old.unlink()
    for doc, lines in docs.items():
        (d / "texts" / f"{doc}.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
    with open(d / "speakers.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(meta_rows[0]))
        w.writeheader()
        w.writerows(meta_rows)


def write(corpus, variable, gold):
    with open(
        OUT / corpus / f"{variable}.gold.csv", "w", newline="", encoding="utf-8"
    ) as f:
        w = csv.DictWriter(f, fieldnames=["doc", "line", "slot", "variant", "sentence"])
        w.writeheader()
        w.writerows(gold)
    counts = defaultdict(int)
    for g in gold:
        counts[g["variant"]] += 1
    print(corpus, variable, len(gold), "tokens", dict(counts))


# hand check: indirect speech, "say hi", or no reported clause; Tagliamonte & D'Arcy (2004) code direct speech/thought only
NOT_QUOTE = {
    ("say", "These were paintings, which I'd say were abou"),
    ("said", "You said you never made the horseshoes."),
    ("says", "What it says they are there."),
    ("saying", "Who was it who was saying they were gonna buy"),
    ("say", "Please say this will factor."),
    ("say", '"To have a business allow that type of filth '),
    ("say", "I think to say it was unexpected is inaccurat"),
    ("say", "we find it makes things clear and easy to say"),
    ("say", "And then you say you won’t commit a mistake, "),
    ("say", "`` I say brains is the greater producer of we"),
    ("say", "They say you can be Muslim and modern."),
    ("say", "I'm just being honest, I was just about to sa"),
    ("say", "But I will say with wash-n-go's a- on my chan"),
    ("said", "It is overcast today and they said there coul"),
    ("says", "But anyways, so on the bottom of this lipstic"),
    ("say", "I would say the food is like a 5 out of 10."),
    ("says", "I went – I booked the doctors, because the NH"),
    ("say", "But if you want to keep them, I would say 5 y"),
    ("say", "So we just saw a wine tasting, and got to say"),
    ("say", "And I want to say it's like the the biggest l"),
    ("said", "And you know, he must have been thinking, whe"),
    ("said", "The point was, I could have mentioned what wa"),
    ("said", "So while I was in the library one of you guys"),
    ("saying", "But if you're watching this, hi thank you so "),
    ("said", "She said she watches my videos and loves them"),
    ("say", "So if you do go to FGCU and you ever see me o"),
    ("said", "And then she had to scan and go get the shoes"),
    ("said", "So I ended up having to order them, but she s"),
}


def gum_docs(ud, genres):
    """gum_docs yields (doc_id, recording, genre, speaker, line_no, tokens, text); doc = recording + speaker."""
    lines = defaultdict(list)
    for split in ("train", "dev", "test"):
        for doc, meta, t in read(ud / "UD_English-GUM" / f"en_gum-ud-{split}.conllu"):
            doc = doc or ""
            genre = doc.split("_")[1]
            if genre not in genres:
                continue
            who = meta.get("speaker", "") or "main"
            did = f"{doc.replace('GUM_', '')}_{who}".replace(" ", "")
            lines[did].append(meta["text"])
            yield (
                did,
                doc.replace("GUM_", ""),
                genre,
                who,
                len(lines[did]),
                t,
                meta["text"],
            )


def en_cases(ud):
    spoken = ("conversation", "interview", "vlog", "speech")
    texts, meta, fut, rel, quo = defaultdict(list), {}, [], [], []
    for did, rec, genre, who, line, t, text in gum_docs(ud, spoken):
        texts[did].append(text)
        meta[did] = {"doc": did, "recording": rec, "genre": genre, "speaker": who}
        row = lambda slot, v, did=did, line=line, text=text: {
            "doc": did,
            "line": line,
            "slot": slot,
            "variant": v,
            "sentence": text,
        }
        for x in t:
            ks = kids(t, x)
            # future: main verb with will/'ll/wo aux, or xcomp of present going/gon + to
            for k in ks:
                if k["deprel"] == "aux" and k["lemma"] == "will":
                    fut.append(
                        row(x["form"], {"'ll": "'ll"}.get(k["form"].lower(), "will"))
                    )
            if x["deprel"] == "xcomp" and x["upos"] in ("VERB", "AUX"):
                h = next(h for h in t if h["id"] == x["head"])
                to = [
                    k
                    for k in ks
                    if k["deprel"] == "mark" and k["form"].lower() in ("to", "na")
                ]
                past = any(
                    a["head"] == h["id"]
                    and a["deprel"] == "aux"
                    and a["form"].lower() in ("was", "were")
                    for a in t
                )
                if (
                    h["form"].lower() in ("going", "gon")
                    and to
                    and not past
                    and to[0]["id"] == h["id"] + 1
                ):
                    fut.append(
                        row(
                            x["form"],
                            "gonna" if h["form"].lower() == "gon" else "going to",
                        )
                    )
            # relativizer: restrictive or not, that/which/who/whom or zero
            if x["deprel"] == "acl:relcl":
                r = [
                    k
                    for k in ks
                    if k["id"] < x["id"]
                    and ("PronType=Rel" in k["feats"] or k["form"].lower() == "that")
                ]
                r = r[0]["form"].lower() if r else "zero"
                if r in ("that", "which", "who", "whom", "zero"):
                    rel.append(row(x["form"], "who" if r == "whom" else r))
            # quotative: say/go + following ccomp without complementizer, be + like particle + following ccomp
            later = [
                k
                for k in ks
                if k["deprel"] in ("ccomp", "parataxis") and k["id"] > x["id"]
            ]
            if later and genre in ("conversation", "interview", "vlog"):
                comp = later[0]
                marked = any(
                    m["head"] == comp["id"]
                    and m["deprel"] == "mark"
                    and m["form"].lower() in ("that", "if", "whether")
                    for m in t
                )
                if x["lemma"] == "be" and any(
                    k["form"].lower() == "like"
                    and k["deprel"] in ("compound:prt", "discourse", "advmod")
                    for k in ks
                ):
                    quo.append(row(x["form"], "be like"))
                elif (
                    x["lemma"] in ("say", "go")
                    and not marked
                    and comp["deprel"] == "ccomp"
                    and x["upos"] == "VERB"
                ):
                    quo.append(row(x["form"], x["lemma"]))
    write_corpus("gum", texts, sorted(meta.values(), key=lambda r: r["doc"]))
    write("gum", "future", fut)
    write("gum", "relativizer", rel)
    write(
        "gum",
        "quotative",
        [q for q in quo if (q["slot"], q["sentence"][:45]) not in NOT_QUOTE],
    )


NEG = {"pas", "jamais", "rien", "personne", "plus", "aucun", "guère"}


def fr_ne(ud):
    texts, meta, gold = defaultdict(list), {}, []
    for split in ("dev", "test"):
        for _, m, t in read(
            ud / "UD_French-ParisStories" / f"fr_parisstories-ud-{split}.conllu"
        ):
            rec = m["sent_id"].rsplit("_", 1)[0].replace("ParisStories_", "")
            texts[rec].append(m["text"])
            meta[rec] = {
                "doc": rec,
                "year": rec.split("_")[0],
                "recording": rec.split("_", 1)[1],
            }
            line = len(texts[rec])
            for x in t:
                if x["lemma"] not in NEG or x["upos"] not in ("ADV", "PRON", "DET"):
                    continue
                if x["lemma"] == "plus" and "Polarity=Neg" not in x["feats"]:
                    continue
                h = next((h for h in t if h["id"] == x["head"]), None)
                # sentential negation only: the negator's head is or has a finite verb
                fin = h and (
                    "VerbForm=Fin" in h["feats"]
                    or any(
                        a["head"] == h["id"]
                        and a["deprel"] in ("aux", "cop", "aux:pass")
                        and "VerbForm=Fin" in a["feats"]
                        for a in t
                    )
                )
                if not fin:
                    continue
                ne = any(n["lemma"] == "ne" and n["head"] == h["id"] for n in t)
                gold.append(
                    {
                        "doc": rec,
                        "line": line,
                        "slot": x["form"],
                        "variant": "ne" if ne else "zero",
                        "sentence": m["text"],
                    }
                )
    write_corpus("parisstories", texts, sorted(meta.values(), key=lambda r: r["doc"]))
    write("parisstories", "ne", gold)


if __name__ == "__main__":
    ud = Path(sys.argv[1])
    en_cases(ud)
    fr_ne(ud)
