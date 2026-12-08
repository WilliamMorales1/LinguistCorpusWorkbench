"""Token review: page through the slots of a model run in context, then save excluded rows and changed variants as a child state."""

import pandas as pd

from app import tagger

SHOW = ("all", "applied", "zero", "edited")
MAX_LIMIT = 200


class ReviewError(ValueError):
    pass


def base(states, sid):
    """base returns (base model meta, saved edits) for a model state or a review state made from one."""
    meta = states.meta(sid)
    if meta.get("step") == "review":
        return states.meta(meta["parent"]), meta.get("edits") or {}
    if meta.get("step") != "model":
        raise ReviewError("run the model first; only model results can be checked")
    return meta, {}


def zero_of(meta):
    return (meta.get("config") or {}).get("variants", {}).get("zero") or "zero"


def clean_edits(edits, n):
    """clean_edits keeps edits on existing rows: {row: {"exclude": true} or {"variant": text}}."""
    out = {}
    for k, e in (edits or {}).items():
        try:
            row = int(k)
        except (TypeError, ValueError):
            raise ReviewError(f"bad row {k!r}")
        if not 0 <= row < n:
            raise ReviewError(f"row {row} is outside the token table ({n} rows)")
        if not isinstance(e, dict):
            raise ReviewError(f"bad edit for row {row}")
        if e.get("exclude"):
            out[str(row)] = {"exclude": True}
        elif isinstance(e.get("variant"), str) and e["variant"].strip():
            out[str(row)] = {"variant": e["variant"].strip()[:100]}
    return out


def _kwic(r):
    s, w = str(r.get("sentence") or ""), str(r.get("slot") or "")
    at = r.get("slot_at")
    at = (
        int(at)
        if pd.notna(at) and at is not None and s[int(at) : int(at) + len(w)] == w
        else s.find(w)
    )
    if at < 0:
        return "", w, s
    return s[:at], w, s[at + len(w) :]


def rows(states, sid, offset=0, limit=50, show="all", q="", edits=None):
    """rows returns one page of slots as KWIC lines (row, doc, left, slot, right, variant, lemma, part_of_speech) with the filter applied."""
    meta, saved = base(states, sid)
    df = states.frame(meta["id"], "slots")
    edits = saved if edits is None else clean_edits(edits, len(df))
    zero = zero_of(meta)
    idx = pd.Series(range(len(df)), index=df.index)
    keep = pd.Series(True, index=df.index)
    if show == "applied":
        keep &= df["variant"].astype(str) != zero
    elif show == "zero":
        keep &= df["variant"].astype(str) == zero
    elif show == "edited":
        keep &= idx.astype(str).isin(set(edits))
    elif show not in SHOW:
        raise ReviewError(f"show: {', '.join(SHOW)}")
    q = (q or "").strip().lower()
    if q:
        text = (
            df["sentence"].astype(str).str.lower()
            + "\t"
            + df["variant"].astype(str).str.lower()
            + "\t"
            + df["doc"].astype(str).str.lower()
        )
        keep &= text.str.contains(q, regex=False)
    sub = df[keep]
    limit = max(1, min(int(limit), MAX_LIMIT))
    offset = max(0, int(offset))
    out = []
    for i, r in zip(
        idx[keep].iloc[offset : offset + limit],
        sub.iloc[offset : offset + limit].to_dict("records"),
    ):
        left, slot, right = _kwic(r)
        out.append(
            {
                "row": int(i),
                "doc": str(r.get("doc", "")),
                "left": left,
                "slot": slot,
                "right": right,
                "variant": str(r["variant"]),
                "lemma": str(r.get("lemma", "")),
                "part_of_speech": str(r.get("part_of_speech", r.get("upos", ""))),
            }
        )
    variants = sorted(
        {str(v) for v in df["variant"].unique()}
        | {e["variant"] for e in edits.values() if "variant" in e}
    )
    return {
        "base": meta["id"],
        "total": len(df),
        "matched": len(sub),
        "offset": offset,
        "rows": out,
        "zero": zero,
        "variants": variants,
        "edits": edits,
    }


def apply(df, edits, cfg):
    """apply returns the slots with excluded rows dropped and changed variants (and their groups) set."""
    df = df.copy()
    v = (cfg or {}).get("variants") or {}
    zero = v.get("zero") or "zero"
    folded = bool(v.get("fold_accents"))
    groups = {
        tagger.fold(str(k), folded): g for k, g in (v.get("groups") or {}).items()
    }
    drop = []
    for k, e in edits.items():
        i = df.index[int(k)]
        if e.get("exclude"):
            drop.append(i)
            continue
        df.at[i, "variant"] = e["variant"]
        if "variant_group" in df.columns:
            df.at[i, "variant_group"] = (
                tagger.NO_VARIANT_GROUP
                if e["variant"] == zero
                else groups.get(
                    tagger.fold(e["variant"], folded), v.get("group_default") or "other"
                )
            )
    return df.drop(index=drop).reset_index(drop=True)


def save(states, sid, edits, versions):
    """save writes the reviewed slots as a new state whose parent is the model run; edits are kept in meta to reopen them."""
    meta, _ = base(states, sid)
    df = states.frame(meta["id"], "slots")
    edits = clean_edits(edits, len(df))
    if not edits:
        raise ReviewError("no corrections to save")
    cfg = meta.get("config") or {}
    out = apply(df, edits, cfg)
    zero = zero_of(meta)
    changed = sum("variant" in e for e in edits.values())
    report = {
        **(meta.get("report") or {}),
        "slots": len(out),
        "applied": int((out["variant"].astype(str) != zero).sum()),
        "review": {
            "excluded": len(edits) - changed,
            "changed": changed,
            "model_slots": len(df),
        },
    }
    frames = {"slots": out}
    return states.put(
        frames,
        step="review",
        parent=meta["id"],
        files=meta.get("files"),
        config=cfg,
        report=report,
        seconds=meta.get("seconds"),
        edits=edits,
        versions=versions,
    )
