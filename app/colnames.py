"""Multilingual column-name meaning: does a name mean age, year, date, or period, judged by a sentence embedding model in a child."""

import json
import re
import subprocess
import sys
import threading

from app import cancel, jobs

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
# English anchors suffice: the model maps names in 50+ languages near their English equivalents.
TIME = [
    "age",
    "year",
    "date",
    "year of birth",
    "time period",
    "decade",
    "generation",
    "cohort",
]
OTHER = [
    "count", "number", "length", "identifier", "position", "income", "score", "size",
    "frequency", "word", "rank", "duration", "page", "line", "education", "distance",
    "price", "percent",
]  # fmt: skip
MIN_SIM = 0.55
TIMEOUT_S = 90

_cache = {}
_lock = threading.Lock()


def words(name):
    """words splits snake, kebab, dotted, and camel case names into lowercase words."""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    return re.sub(r"[\W_]+", " ", name).strip().lower()


def time_like(names):
    """time_like returns the subset of names nearest a TIME anchor; None if the model could not judge them all."""
    with _lock:
        todo = sorted({n for n in names if n not in _cache})
        if todo:
            for n, hit in zip(todo, _judge(todo), strict=False):
                if hit is not None:
                    _cache[n] = hit
        if any(n not in _cache for n in names):
            return None
        return {n for n in names if _cache[n]}


def _judge(names):
    env = jobs.child_env()
    # first use may fetch the 470 MB model when the image did not bake it in
    env.pop("HF_HUB_OFFLINE", None)
    env.pop("TRANSFORMERS_OFFLINE", None)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-B", "-m", "app.colnames"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )
        with cancel.child(proc):
            stdout, _ = proc.communicate(
                json.dumps([words(n) for n in names]), timeout=TIMEOUT_S
            )
        out = json.loads(stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        proc.kill()
        return [None] * len(names)
    except (ValueError, IndexError, OSError):
        cancel.check()
        # None is not cached, so a later call retries
        return [None] * len(names)
    return out if len(out) == len(names) else [None] * len(names)


def _main():
    import torch
    from transformers import AutoModel, AutoTokenizer

    texts = json.loads(sys.stdin.read())
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL).eval()

    def embed(xs):
        b = tok(xs, padding=True, truncation=True, return_tensors="pt")
        with torch.no_grad():
            h = model(**b).last_hidden_state
        m = b["attention_mask"].unsqueeze(-1)
        return torch.nn.functional.normalize((h * m).sum(1) / m.sum(1), dim=-1)

    anchors = embed(TIME + OTHER)
    sims = embed([t or "?" for t in texts]) @ anchors.T
    best = sims.max(1)
    hits = (sims.argmax(1) < len(TIME)) & (best.values >= MIN_SIM)
    print(json.dumps([bool(h) for h in hits]))


if __name__ == "__main__":
    _main()
