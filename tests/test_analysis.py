import itertools

"""Analysis kinds on a synthetic slots table: every kind gives items; bad params give AnalysisError."""

import numpy as np
import pandas as pd
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from app import analysis, colnames


@pytest.fixture(scope="module")
def slots():
    rng = np.random.default_rng(1)
    rows = []
    for s in range(12):
        gender, year = ("f", "m")[s % 2], 1950 + 5 * s
        for i in range(40):
            p = 0.2 + 0.3 * (gender == "f") + 0.004 * (year - 1950)
            v = rng.choice(["muy", "tan", "bien", "re"]) if rng.random() < p else "zero"
            rows.append(
                {
                    "document": f"S{s:02d}",
                    "token": "x",
                    "lemma": rng.choice(["bueno", "malo", "lindo", "feo"]),
                    "copula": rng.choice(["yes", "no"]),
                    "variant": v,
                    "sentence": "...",
                    "Gender": gender,
                    "Birth_year": year,
                }
            )
    return pd.DataFrame(rows)


PARAMS = {
    "summary": {},
    "rates": {"by": ["Gender", "copula"]},
    "variants": {"by": "Gender", "top": 3},
    "chisq": {"factors": ["Gender", "copula"]},
    "logit": {
        "factors": ["Gender", "copula", "decade"],
        "derive": [
            {
                "type": "bin",
                "column": "Birth_year",
                "name": "decade",
                "edges": [1940, 1970, 2010],
            }
        ],
    },
    "speakers": {"by": "Gender", "min_slots": 5},
    "trend": {"x": "Birth_year", "by": "Gender", "width": 20},
    "collocates": {"column": "lemma", "min_slots": 5},
    "ca": {"by": ["document"]},
}


@pytest.mark.parametrize("kind", sorted(analysis.KINDS))
def test_every_kind_gives_items(slots, kind):
    items = analysis.run(kind, slots, PARAMS[kind])
    assert items and all(i["type"] in ("table", "text", "image") for i in items)
    assert all(i["png"] for i in items if i["type"] == "image")


def test_rates_numbers(slots):
    t = analysis.run("rates", slots, {"by": ["Gender"]})[0]
    rows = {r[0]: r for r in t["data"]}
    df = slots[slots.Gender == "f"]
    assert rows["f"][1] == len(df) and rows["f"][2] == (df.variant != "zero").sum()
    assert rows["f"][3] == round(100 * (df.variant != "zero").mean(), 1)


def test_rates_wrap_and_space_long_labels(monkeypatch):
    figures = []

    def capture(fig):
        figures.append(fig)
        return {"type": "image"}

    monkeypatch.setattr(analysis, "image", capture)
    features = [
        f"Mood=Ind|Number=Sing|Person={i:02}|Tense=Pres|VerbForm=Fin" for i in range(21)
    ]
    slots = pd.DataFrame(
        {"head_features": features, "variant": ["zero"] * 20 + ["overt"]}
    )
    table, *_ = analysis.run("rates", slots, {"by": ["head_features"]})
    assert [row[0] for row in table["data"]] == features
    assert len(figures) == 2
    assert figures[0].axes[0].get_xlim() == figures[1].axes[0].get_xlim()

    fig = figures[0]
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    ax = fig.axes[0]
    labels = ax.get_yticklabels()
    assert len(labels) == 20
    assert all(
        "\n" in label.get_text() and label.get_rotation() == 0 for label in labels
    )
    boxes = [label.get_window_extent(canvas.get_renderer()) for label in labels]
    assert all(upper.y0 > lower.y1 for upper, lower in itertools.pairwise(boxes))


def test_outcome_filter_and_recode(slots):
    p = {
        "by": ["g2"],
        "outcome": "muy",
        "denominator": "target_zero",
        "filters": {"copula": ["yes"]},
        "derive": [
            {
                "type": "recode",
                "column": "Gender",
                "name": "g2",
                "map": {"f": "women", "m": "men"},
            }
        ],
    }
    rows = {r[0]: r for r in analysis.run("rates", slots, p)[0]["data"]}
    df = slots[
        (slots.copula == "yes")
        & slots.variant.isin(["muy", "zero"])
        & (slots.Gender == "f")
    ]
    assert (
        rows["women"][1] == len(df) and rows["women"][2] == (df.variant == "muy").sum()
    )


def test_logit_finds_gender(slots):
    items = analysis.run("logit", slots, {"factors": ["Gender"]})
    lr = items[1]["data"][0]
    assert lr[0] == "Gender" and (lr[-1].startswith("<") or float(lr[-1]) < 0.05)
    few = analysis.run("logit", slots, {"factors": ["Gender"], "cluster": "document"})
    assert "only 12 here" in few[0]["text"] and "likelihood-ratio" in few[1]["title"]
    more = pd.concat([slots, slots.assign(document=slots.document + "b")])
    clustered = analysis.run(
        "logit", more, {"factors": ["Gender"], "cluster": "document"}
    )
    assert "Wald" in clustered[1]["title"] and clustered[1]["data"][0][0] == "Gender"


def test_collocates_hide_zero_rate_bars(monkeypatch):
    tokens = pd.DataFrame(
        {
            "lemma": ["high", "high", "low", "other"],
            "variant": ["zero", "zero", "muy", "tan"],
        }
    )
    monkeypatch.setattr(
        analysis,
        "image",
        lambda fig: [label.get_text() for label in fig.axes[0].get_yticklabels()],
    )
    _, rates, visible = analysis.collocates(tokens, {"outcome": "muy", "min_slots": 1})
    assert visible == ["low"]
    assert {row[0] for row in rates["data"]} == {"high", "low", "other"}
    assert analysis.collocates(tokens, {"outcome": "bien"})[-1]["type"] == "text"


def test_bad_params(slots):
    with pytest.raises(analysis.AnalysisError):
        analysis.run("rates", slots, {})
    with pytest.raises(analysis.AnalysisError):
        analysis.run("rates", slots, {"by": ["nope"]})
    with pytest.raises(analysis.AnalysisError):
        analysis.run("rates", slots, {"by": ["Gender"], "filters": {"Gender": ["x"]}})
    with pytest.raises(analysis.AnalysisError):
        analysis.run("speakers", slots, {"min_slots": 1000})


def test_factors_skip_text(slots):
    names = {f["name"]: f for f in analysis.factors(slots)}
    assert (
        "sentence" not in names
        and "variant" not in names
        and names["Birth_year"]["numeric"]
    )


def test_recommend_order_and_runs(slots):
    df = slots.assign(form=np.where(slots.variant == "zero", "none", "overt"))
    steps = analysis.recommend(df)
    kinds = [s["kind"] for s in steps]
    assert kinds == [
        "summary",
        "variants",
        "chisq",
        "rates",
        "logit",
        "speakers",
        "trend",
    ]
    chisq = steps[2]
    assert chisq["factors"][0]["factor"] == "Gender"
    assert any("form (predicts the outcome exactly" in x for x in chisq["skipped"])
    logit = steps[4]["params"]
    assert "Gender" in logit["factors"] and "form" not in logit["factors"]
    assert logit["cluster"] == ""
    for s in steps:
        assert analysis.run(s["kind"], df, s["params"])


def test_recommend_without_zero_uses_group(slots):
    overt = slots[slots.variant != "zero"].assign(
        variant_group=lambda d: np.where(d.variant == "muy", "muy", "other")
    )
    steps = analysis.recommend(overt)
    p = steps[0]["params"]
    assert p["outcome_column"] == "variant_group" and p["outcome"] in ("muy", "other")
    for s in steps:
        assert analysis.run(s["kind"], overt, s["params"])


def test_recommend_without_model_skips_trend(slots, monkeypatch):
    monkeypatch.setattr(colnames, "time_like", lambda names: set())
    steps = analysis.recommend(slots)
    assert "trend" not in [s["kind"] for s in steps]
    assert any("Birth_year (number" in x for x in steps[2]["skipped"])


def test_blank_values_left_out_with_note(slots):
    df = slots.copy()
    # blank like Adjective type on adverbs; None like a speaker missing from the metadata sheet
    df["adj_type"] = np.where(df.index % 3 == 0, "", np.where(df.index % 2, "a", "p"))
    df.loc[df.index % 5 == 0, "Gender"] = None
    blank, nogender = int((df.index % 3 == 0).sum()), int((df.index % 5 == 0).sum())
    for kind, p in [
        ("rates", {"by": ["adj_type"]}),
        ("variants", {"by": "adj_type"}),
        ("chisq", {"factors": ["adj_type"]}),
        ("logit", {"factors": ["adj_type"]}),
        ("speakers", {"by": "adj_type", "min_slots": 5}),
        ("trend", {"x": "Birth_year", "by": "adj_type", "width": 20}),
        ("collocates", {"column": "adj_type", "min_slots": 1}),
        ("ca", {"by": ["document", "adj_type"]}),
    ]:
        items = analysis.run(kind, df, p)
        assert items[0]["title"] == "Missing values left out", kind
        assert "no adj_type" in items[0]["text"], kind
        for t in items:
            if t["type"] == "table":
                labels = {str(r[0]) for r in t["data"]}
                assert "" not in labels and "nan" not in labels, (kind, t["title"])
    note = analysis.run("rates", df, {"by": ["adj_type", "Gender"]})[0]["text"]
    assert f"{blank} tokens with no adj_type" in note
    assert "with no Gender" in note
    assert analysis.run("rates", df, {"by": ["copula"]})[0]["type"] == "table"
    adj = {f["name"]: f for f in analysis.factors(df)}["adj_type"]
    assert adj["levels"] == 2 and "" not in adj["values"]
    assert nogender > 0


def test_bin_outside_edges_is_missing(slots):
    p = {
        "by": ["decade"],
        "derive": [
            {
                "type": "bin",
                "column": "Birth_year",
                "name": "decade",
                "edges": [1950, 1980],
            }
        ],
    }
    items = analysis.run("rates", slots, p)
    assert "no decade" in items[0]["text"]
    assert [r[0] for r in items[1]["data"]] == ["1950-1980"]


def test_recommend_uses_given_time_columns(slots, monkeypatch):
    monkeypatch.setattr(colnames, "time_like", lambda names: 1 / 0)
    assert analysis.trend_candidates(slots) == ["Birth_year"]
    kinds = [s["kind"] for s in analysis.recommend(slots, time_cols={"Birth_year"})]
    assert kinds[-1] == "trend"
    assert "trend" not in [
        s["kind"] for s in analysis.recommend(slots, time_cols=set())
    ]
