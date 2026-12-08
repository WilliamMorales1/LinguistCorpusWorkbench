"""Upload-time language guess with Stanza's neural langid model, run in a child so torch stays out of the server."""

import json
import os
import re
import subprocess
import sys
from collections import Counter

from app import jobs

CHUNK = 300
MAX_CHUNKS = 30
MIN_LETTERS = 20
TIMEOUT_S = 90


def samples(texts):
    """samples picks up to MAX_CHUNKS chunks of CHUNK chars, spread over documents, with enough letters to judge."""
    out = []
    per_doc = max(1, MAX_CHUNKS // max(1, len(texts)))
    for text in texts:
        text = re.sub(r"\s+", " ", str(text)).strip()
        if not text:
            continue
        step = max(CHUNK, len(text) // per_doc)
        for start in range(0, len(text), step)[:per_doc]:
            chunk = text[start : start + CHUNK]
            if len(re.findall(r"[^\W\d_]", chunk)) >= MIN_LETTERS:
                out.append(chunk)
        if len(out) >= MAX_CHUNKS:
            break
    return out[:MAX_CHUNKS]


def vote(labels):
    """vote returns the majority label, or None when no label holds over half the chunks."""
    if not labels:
        return None
    lang, n = Counter(labels).most_common(1)[0]
    return lang if n * 2 > len(labels) else None


def detect(texts):
    """detect returns a Stanza language code for the texts, or None if unsure or the model is unavailable."""
    # short documents judged together
    chunks = samples(texts) or samples([" ".join(map(str, texts))])
    if not chunks:
        return None
    env = jobs.child_env()
    # first use may fetch the 9 MB model; Stanza downloads are allowed here
    env.pop("HF_HUB_OFFLINE", None)
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "app.langid"],
            input=json.dumps(chunks),
            capture_output=True,
            text=True,
            env=env,
            timeout=TIMEOUT_S,
            check=False,
        )
        labels = json.loads(proc.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        return None
    return vote(labels)


def _main():
    import stanza

    chunks = json.loads(sys.stdin.read())
    nlp = stanza.Pipeline(
        lang="multilingual",
        processors="langid",
        dir=os.environ["STANZA_RESOURCES_DIR"],
        download_method=stanza.DownloadMethod.REUSE_RESOURCES,
        verbose=False,
    )
    docs = [stanza.Document([], text=c) for c in chunks]
    nlp(docs)
    print(json.dumps([d.lang for d in docs]))


if __name__ == "__main__":
    _main()
