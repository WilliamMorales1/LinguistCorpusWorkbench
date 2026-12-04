"""Dev cases: published variables outside the demo; expected to fail now. Run: DEV_CASES=1 pytest -s tests/dev [-k fr_ne]."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
NAMES = [k for k in CASES if not k.startswith("_")]
MIN_AGREEMENT = 0.85
MAX_RATE_GAP = 0.05

pytestmark = pytest.mark.skipif(
    not os.environ.get("DEV_CASES"), reason="dev cases: set DEV_CASES=1"
)


def docs_of(case):
    root = HERE / case["corpus"]
    meta = pd.read_csv(root / "speakers.csv", dtype=str)
    for col, bad in (case.get("docs_exclude") or {}).items():
        meta = meta[~meta[col].isin(bad)]
    keep = set(meta["doc"])
    rows = [
        {"doc": p.stem, "file": p.name, "text": p.read_text(encoding="utf-8")}
        for p in sorted((root / "texts").glob("*.txt"))
        if p.stem in keep
    ]
    return pd.DataFrame(rows)


def agreement(gold, pred):
    """agreement is matched tokens (per doc, per variant) over the larger of gold and predicted token counts."""
    hit = sum(min(n, pred.get(k, 0)) for k, n in gold.items())
    return hit / max(sum(gold.values()), sum(pred.values()), 1)


@pytest.mark.parametrize("name", NAMES)
def test_case(name, tmp_path):
    from app import tagger

    case = CASES[name]
    cfg = json.loads(json.dumps(case["config"]))
    cfg["metadata"] = {"file": "speakers.csv", "key": "doc"}
    slots, report, _ = tagger.run(docs_of(case), cfg, HERE / case["corpus"], tmp_path)

    gold_zero = case.get("gold_zero", "zero")
    gold = Counter()
    with open(HERE / case["corpus"] / case["gold"], encoding="utf-8") as f:
        for r in csv.DictReader(f):
            gold[(r["doc"], "zero" if r["variant"] == gold_zero else r["variant"])] += 1
    col = case["compare"] if case["compare"] in slots.columns else "variant"
    zero = {
        case.get("zero_group", "none"),
        case["config"]["variants"].get("zero", "zero"),
    }
    pred = Counter(
        (d, "zero" if v in zero else v) for d, v in zip(slots["doc"], slots[col])
    )

    a = agreement(gold, pred)
    dist = lambda c: dict(sorted(Counter(k[1] for k in c.elements()).items()))
    rate = lambda c: (
        1 - sum(n for k, n in c.items() if k[1] == "zero") / max(sum(c.values()), 1)
    )
    print(
        f"\n{name}: agreement {a:.3f}; gold {sum(gold.values())} {dist(gold)}; app {len(slots)} {dist(pred)}; "
        f"variant rate gold {rate(gold):.3f} app {rate(pred):.3f}"
    )
    assert a >= MIN_AGREEMENT
    assert abs(rate(gold) - rate(pred)) <= MAX_RATE_GAP
