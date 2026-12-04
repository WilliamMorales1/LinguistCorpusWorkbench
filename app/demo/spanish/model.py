# Inference architecture and windows from SpanishIntensifiers/pipeline/model.py (MIT, see LICENSE).

import json
import math
from pathlib import Path

import torch
from app.demo.spanish.checkpoint import MISSING, cached_checkpoint
from torch import nn

token_heads = ["upos", "lemma", "host"]
host_heads = ["bound", "adj_type", "form", "lex"]
pointers = ["int", "double", "neg", "noun", "verb"]


def subword_counts(rec, tokenizer):
    """subword_counts stores in rec["nsub"] how many subwords the tokenizer gives each word."""
    if "nsub" not in rec:
        ids = tokenizer(
            rec["words"], is_split_into_words=True, add_special_tokens=False
        ).word_ids()
        rec["nsub"] = [max(1, c) for c in _per_word(ids, len(rec["words"]))]
    return rec["nsub"]


def _per_word(word_ids, n):
    out = [0] * n
    for w in word_ids:
        if w is not None:
            out[w] += 1
    return out


def chunks(rec, max_len, context=64):
    """chunks cuts a file into windows (context start, start, end, context end) that fit max_len subwords.

    The core [start, end) holds whole Phr segments (a longer segment is cut) and gets labels; up to context subwords
    of the words on each side are seen too, so a cut segment's pointers can reach past the core.
    """
    n = len(rec["words"])
    nsub = rec.get("nsub") or [1] * n
    budget = max(1, max_len - 2 - 2 * context)
    cores, start, used, k = [], 0, 0, 0
    while k < n:
        end, size = k, 0
        while end < n and rec["seg"][end] == rec["seg"][k]:
            size += nsub[end]
            end += 1
        if used + size > budget and k > start:
            cores.append((start, k))
            start, used = k, 0
        if size > budget:
            # a segment over the budget is cut word by word
            for j in range(k, end):
                if used + nsub[j] > budget and j > start:
                    cores.append((start, j))
                    start, used = j, 0
                used += nsub[j]
        else:
            used += size
        k = end
    if start < n:
        cores.append((start, n))
    out = []
    for s, e in cores:
        cs, room = s, context
        while cs > 0 and nsub[cs - 1] <= room:
            cs -= 1
            room -= nsub[cs]
        ce, room = e, context
        while ce < n and nsub[ce] <= room:
            room -= nsub[ce]
            ce += 1
        out.append((cs, s, e, ce))
    return out


class IntensifierTagger(nn.Module):
    """IntensifierTagger is a transformer encoder with classification heads on each word's first subword and pointer heads."""

    def __init__(self, encoder, vocab, ptr_dim=256, dropout=0.1, ptr="dot", dist=0):
        super().__init__()
        self.encoder = encoder
        hidden = encoder.config.hidden_size
        self.dropout = nn.Dropout(dropout)
        self.heads = nn.ModuleDict(
            {h: nn.Linear(hidden, len(vocab[h])) for h in token_heads + host_heads}
        )

        def proj():
            if ptr == "biaffine":
                return nn.Sequential(
                    nn.Linear(hidden, ptr_dim), nn.GELU(), nn.Dropout(dropout)
                )
            return nn.Linear(hidden, ptr_dim)

        # keys are prefixed: "double" is an nn.Module method name
        self.query = nn.ModuleDict({"p_" + p: proj() for p in pointers})
        self.key = nn.ModuleDict({"p_" + p: proj() for p in pointers})
        # learned key for "no intensifier / no noun ..."
        self.null = nn.ParameterDict(
            {"p_" + p: nn.Parameter(torch.randn(ptr_dim) * 0.02) for p in pointers}
        )
        if ptr == "biaffine":
            # Dozat & Manning (2017): bilinear term plus a prior on each candidate
            self.bilinear = nn.ParameterDict(
                {"p_" + p: nn.Parameter(torch.eye(ptr_dim)) for p in pointers}
            )
            self.prior = nn.ParameterDict(
                {"p_" + p: nn.Parameter(torch.zeros(ptr_dim)) for p in pointers}
            )
        # learned bias per word offset, clipped to +-dist (0 = off)
        self.dist = dist
        if dist:
            self.offset = nn.ParameterDict(
                {"p_" + p: nn.Parameter(torch.zeros(2 * dist + 1)) for p in pointers}
            )
        self.ptr = ptr
        self.ptr_dim = ptr_dim

    def forward(self, input_ids, attention_mask, first, word_mask, seg):
        h = self.encoder(
            input_ids=input_ids, attention_mask=attention_mask
        ).last_hidden_state
        words = torch.gather(h, 1, first.unsqueeze(-1).expand(-1, -1, h.size(-1)))
        words = self.dropout(words)
        out = {name: head(words).float() for name, head in self.heads.items()}
        same_seg = (seg.unsqueeze(2) == seg.unsqueeze(1)) & word_mask.unsqueeze(1)
        valid = torch.cat([torch.ones_like(same_seg[:, :, :1]), same_seg], dim=2)
        if self.dist:
            pos = torch.arange(words.size(1), device=words.device)
            off = (pos.unsqueeze(0) - pos.unsqueeze(1)).clamp(
                -self.dist, self.dist
            ) + self.dist
        # autocast would run these matmuls in half, which cannot hold the -1e9 mask
        with torch.autocast("cuda", enabled=False):
            words = words.float()
            for p in pointers:
                q = self.query["p_" + p](words)
                k = self.key["p_" + p](words)
                keys = torch.cat(
                    [self.null["p_" + p].expand(k.size(0), 1, -1), k], dim=1
                )
                if self.ptr == "biaffine":
                    scores = (q @ self.bilinear["p_" + p]) @ keys.transpose(1, 2)
                    scores = scores + (keys @ self.prior["p_" + p]).unsqueeze(1)
                else:
                    scores = q @ keys.transpose(1, 2)
                scores = scores / math.sqrt(self.ptr_dim)
                if self.dist:
                    scores = torch.cat(
                        [
                            scores[:, :, :1],
                            scores[:, :, 1:] + self.offset["p_" + p][off],
                        ],
                        dim=2,
                    )
                out[p] = scores.masked_fill(~valid, -1e9)
        return out


def load(checkpoint_path):
    from transformers import AutoConfig, AutoModel, AutoTokenizer

    path = Path(checkpoint_path) if checkpoint_path else cached_checkpoint()
    if path is None:
        raise ValueError(MISSING)
    meta = json.loads((path / "labels.json").read_text(encoding="utf-8"))
    args = meta["args"]
    config = AutoConfig.from_pretrained(path)
    # Assign the memory-mapped checkpoint without allocating a second XLM-R encoder.
    with torch.device("meta"):
        encoder = AutoModel.from_config(config, add_pooling_layer=False)
        model = IntensifierTagger(
            encoder, meta["vocab"], args["ptr_dim"], ptr=args["ptr"], dist=args["dist"]
        )
    weights = torch.load(
        path / "model.pt", map_location="cpu", mmap=True, weights_only=True
    )
    model.load_state_dict(weights, assign=True)
    embeddings = encoder.embeddings
    embeddings.position_ids = torch.arange(config.max_position_embeddings).expand(
        (1, -1)
    )
    embeddings.token_type_ids = torch.zeros_like(embeddings.position_ids)
    tokenizer = AutoTokenizer.from_pretrained(path, add_prefix_space=True)
    return model.eval(), tokenizer, meta


def lemma(word, upos, rule, vocab):
    known = vocab.get("lexicon", {}).get("lemma", {}).get(f"{word.lower()}\t{upos}")
    if known is not None:
        return known
    if rule == "<unk>":
        return word
    if rule.startswith("="):
        return rule[1:]
    prefix, add_prefix, suffix, add_suffix = rule.split("|")
    start, end = int(prefix), len(word) - int(suffix)
    return add_prefix + word[start:end] + add_suffix if start < end else word


@torch.inference_mode()
def predict(model, tokenizer, meta, words, segments):
    vocab, maps, args = (meta[k] for k in ("vocab", "maps", "args"))
    if not words:
        return
    record = {"words": words, "seg": segments}
    subword_counts(record, tokenizer)
    for left, start, end, right in chunks(record, args["max_len"], args["context"]):
        enc = tokenizer(
            words[left:right],
            is_split_into_words=True,
            truncation=True,
            max_length=args["max_len"],
        )
        first = {}
        for pos, word in enumerate(enc.word_ids()):
            if word is not None:
                first.setdefault(word, pos)
        ids = torch.tensor([enc["input_ids"]])
        indices = range(right - left)
        output = model(
            ids,
            torch.ones_like(ids),
            torch.tensor([[first.get(i, 0) for i in indices]]),
            torch.tensor([[i in first for i in indices]]),
            torch.tensor([segments[left:right]]),
        )
        best = {
            key: scores[0].argmax(dim=-1).tolist() for key, scores in output.items()
        }

        def label(key, index):
            return vocab[key][best[key][index]]

        def pointer(key, index):
            target = best[key][index]
            return words[left + target - 1].lower() if target else ""

        for index in range(start - left, end - left):
            host = label("host", index)
            if index not in first or host == "O":
                continue
            word = words[left + index]
            upos = label("upos", index)
            bound = label("bound", index)
            intensifier = pointer("int", index)
            double = pointer("double", index)
            yield (
                left + index,
                {
                    "upos": host,
                    "lemma": lemma(word, upos, label("lemma", index), vocab),
                    "variant": bound
                    if bound != "/"
                    else maps["int"].get(intensifier, intensifier),
                    "Double intensifier": maps["double"].get(double, double),
                    "Adjective type": label("adj_type", index) if host == "ADJ" else "",
                    "Negator": pointer("neg", index),
                    "Noun": pointer("noun", index) if host == "ADJ" else "",
                    "Verb": pointer("verb", index),
                },
            )
