"""Analysis kinds on a synthetic slots table: every kind gives items; bad params give AnalysisError."""

import numpy as np
import pandas as pd
import pytest
from app import analysis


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
                    "doc": f"S{s:02d}",
                    "slot": "x",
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
    "ca": {"by": ["doc"]},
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
    few = analysis.run("logit", slots, {"factors": ["Gender"], "cluster": "doc"})
    assert "only 12 here" in few[0]["text"] and "likelihood-ratio" in few[1]["title"]
    more = pd.concat([slots, slots.assign(doc=slots.doc + "b")])
    clustered = analysis.run("logit", more, {"factors": ["Gender"], "cluster": "doc"})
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
