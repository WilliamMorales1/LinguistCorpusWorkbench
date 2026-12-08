from app import langid


def test_samples_spread_and_skip_short():
    long = "palabra " * 400
    chunks = langid.samples([long, "ok", ""])
    assert chunks and all(len(c) <= langid.CHUNK for c in chunks)
    assert len(langid.samples([long] * 100)) == langid.MAX_CHUNKS
    assert langid.samples(["ok", "12 34"]) == []


def test_vote_needs_majority():
    assert langid.vote(["es", "es", "en"]) == "es"
    assert langid.vote(["es", "en"]) is None
    assert langid.vote([]) is None
