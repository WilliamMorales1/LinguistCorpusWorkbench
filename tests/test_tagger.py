"""Tagger rules on a real Stanza parse: word boundaries, window side and scope, slot forms, lemma values, slot modes."""

from typing import ClassVar

import pandas as pd
import pytest

from app import tagger

DOCS = pd.DataFrame(
    [
        {
            "doc": "a",
            "file": "a.txt",
            "text": "La casa es muy grande.\n\nEl perro es lindo, muy.\n\nUna idea rarísima.\n\nNo me gusta nada.",
        }
    ]
)


def run(slots, variants):
    cfg = {
        "language": "es",
        "slots": slots,
        "variants": {"source": "words", **variants},
    }
    out, report = tagger.run(DOCS, cfg, ".", ".")
    return out, report


def test_speaker_prefix_turns():
    docs = pd.DataFrame(
        [
            {
                "doc": "interview",
                "file": "interview.txt",
                "text": "Ana: La casa es muy grande.\nBo: El perro es lindo, muy.",
            }
        ]
    )
    cfg = {
        "language": "es",
        "speaker_prefix": True,
        "slots": {"upos": ["ADJ"]},
        "variants": {"words": ["muy"], "before": 2},
    }
    out, _ = tagger.run(docs, cfg, ".", ".")
    assert list(zip(out["speaker"], out["slot"], out["variant"])) == [
        ("Ana", "grande", "muy"),
        ("Bo", "lindo", "zero"),
    ]
    assert all("Ana:" not in s and "Bo:" not in s for s in out["sentence"])
    cfg["speaker_prefix"] = False
    out, _ = tagger.run(docs, cfg, ".", ".")
    assert "speaker" not in out.columns


def test_speaker_prefix_long_turn_keeps_speaker():
    line = "Ana: " + "palabra " * 400

    class Token:
        start_char = 0

    class Sent:
        tokens: ClassVar[list] = [Token()]

    class Parser:
        def __call__(self, text):
            return type("Doc", (), {"sentences": [Sent()]})()

    assert {speaker for _, speaker in tagger.parse(Parser(), line, "auto", True)} == {
        "Ana"
    }


def test_word_rx_edges():
    rx = tagger.WordSpans(["n'", "'ll", "れる", "muy"])
    assert [m[:2] for m in rx("Je n'était pas")] == [(3, 5)]
    assert [m[:2] for m in rx("I'll go")] == [(1, 4)]
    assert [m[:2] for m in rx("見れる")] == [(1, 3)]
    assert rx("muyy") == [] and len(rx("MUY bien")) == 1


def test_model_subword_spans_expand_to_words():
    assert tagger.expand_word_span("extraordinariamente bueno", 0, 5) == (0, 19)
    assert tagger.expand_word_span("muy   bueno", 8, 10) == (6, 11)
    assert tagger.expand_word_span("qué", 1, 2) == (0, 3)


def test_form_rx():
    assert (
        tagger.form_rx("*ísima") == "ísima$"
        and tagger.form_rx("un*") == "^un"
        and tagger.form_rx("a.c") == "a.c"
    )


@pytest.mark.parametrize(
    "variants,want",
    [
        ({"words": ["muy"], "before": 2}, {"grande": "muy", "lindo": "zero"}),
        (
            {"words": ["muy"], "before": 2, "side": "after"},
            {"grande": "zero", "lindo": "muy"},
        ),
        (
            {"words": ["muy"], "before": 2, "side": "both"},
            {"grande": "muy", "lindo": "muy"},
        ),
        ({"words": ["muy"], "scope": "linked", "side": "both"}, {"grande": "muy"}),
        ({"words": ["muy"], "scope": "dependents", "side": "both"}, {"grande": "muy"}),
        ({"words": ["la"], "scope": "dependents", "side": "both"}, {"grande": "zero"}),
        (
            {"words": ["muy"], "before": 0, "slot_forms": [["*ísima", "-ísimo"]]},
            {"rarísima": "-ísimo", "grande": "zero"},
        ),
        (
            {
                "words": ["muy"],
                "before": 2,
                "value": "lemma",
                "slot_forms": [["*ísima", "-ísimo"]],
            },
            {"grande": "mucho", "rarísima": "-ísimo"},
        ),
    ],
)
def test_variant_window(variants, want):
    out, _ = run({"upos": ["ADJ"]}, variants)
    got = dict(zip(out["slot"], out["variant"]))
    assert {k: got[k] for k in want} == want, got


def test_lemma_only_and_feature_rules():
    # no part of speech given = every part of speech (was a hidden ADJ default)
    out, _ = run({"lemmas": ["gustar"]}, {"words": ["no"], "before": 3})
    assert list(out["variant"]) == ["no"]
    out, _ = run(
        {"feats": ["Polarity=Neg"]}, {"words": ["nada"], "before": 0, "side": "both"}
    )
    assert list(out["slot"]) == ["No"]
    out, _ = run({"has_dependent": ["cop"]}, {"words": ["muy"]})
    assert {"grande", "lindo"} <= set(out["slot"])
    assert {
        "features",
        "head_features",
        "subject",
        "word_before",
        "word_after",
    } <= set(out.columns)


def test_variant_mode_and_dropped_words():
    out, rep = run(
        {"mode": "variants"},
        {"words": ["muy", "es"], "groups": {"muy": "m"}, "group_default": "other"},
    )
    assert sorted(out["variant"].str.lower()) == ["es", "es", "muy", "muy"] and rep[
        "ungrouped"
    ] == {"es": 2}
    _, rep = run(
        {"mode": "variants"},
        {"words": ["muy"], "groups": {"muy": "m"}, "group_default": "m"},
    )
    assert "ungrouped" not in rep
    out, rep = run({"upos": ["ADV"]}, {"words": ["muy"]})
    assert (
        "muy" not in set(out["slot"].str.lower()) and rep["dropped_variant_words"] == 2
    )
    out, rep = run({"upos": ["ADV"], "lemmas": ["mucho"]}, {"words": ["muy"]})
    assert len(out) == 2


def test_variant_mode_zero_rules():
    # zero rules add tokens with no variant in reach: rarísima (no muy), not grande (muy is its dependent)
    out, rep = run(
        {"mode": "variants", "zero": {"upos": ["ADJ"]}},
        {"words": ["muy"], "scope": "dependents", "side": "both"},
    )
    got = list(zip(out["slot"], out["variant"]))
    assert ("rarísima", "zero") in got and ("grande", "zero") not in got, got
    assert rep["slots"] - rep["applied"] == sum(v == "zero" for _, v in got)
    with pytest.raises(ValueError, match="Dependency"):
        tagger.parser_stages(
            tagger.merge_config(
                {
                    "parser": {"pos": True, "depparse": False},
                    "slots": {"mode": "variants", "zero": {"deprel": ["acl:relcl"]}},
                }
            )
        )


def test_words_list_escapes():
    text = "muy, sí\\, claro\na\\\\b,, x\\y"
    assert tagger.words_list(text) == ["muy", "sí, claro", "a\\b", "x\\y"]
    assert tagger.words_list(["a, b"]) == ["a, b"]


def test_model_fields_become_columns(monkeypatch):
    class Finder:
        def annotate(self, sent):
            fields = {
                i: {"Kind": w.text.upper(), "slot": "overwritten"}
                for i, w in enumerate(sent.words)
            }
            return [], fields

    monkeypatch.setattr(tagger, "spans_finder", lambda *a: Finder())
    out, _ = run({"upos": ["ADJ"]}, {})
    assert len(out) and list(out["Kind"]) == [w.upper() for w in out["slot"]]
