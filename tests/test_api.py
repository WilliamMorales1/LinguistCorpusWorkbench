"""Routes: upload -> model run (word list) -> analysis -> csv; demo preset end to end; models; health."""

import csv
import io
import json
import uuid
import zipfile

CONFIG = {
    "language": "es",
    "slots": {"upos": ["ADJ"]},
    "variants": {
        "source": "words",
        "words": "muy, tan",
        "before": 2,
        "groups": {"muy": "booster"},
    },
    "metadata": {"file": "meta.csv", "key": "doc"},
}


def upload(client, files):
    r = client.post(
        "/api/files",
        files=[("files", (n, t, "application/octet-stream")) for n, t in files],
    )
    assert r.status_code == 200, r.text
    return r.json()


def model(client, state, config, **kw):
    return client.post("/api/model/run", json={"state": state, "config": config}, **kw)


def test_health(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and "pandas" in h["versions"]
    ui = client.get("/").text
    assert "Corpus Workbench" in ui
    assert "<!-- include:" not in ui
    assert all(
        f'data-view="{view}"' in ui
        for view in ("start", "files", "find", "run", "models", "analysis")
    )
    for asset in ("app.css", "tailwind-config.js", "app.js"):
        assert client.get(f"/static/{asset}").status_code == 200


def test_upload_model_analysis(client):
    up = upload(
        client,
        [
            ("a.txt", b"La casa es muy grande.\n\nEl perro es tan lindo y feo."),
            ("b.txt", b"Un libro muy bueno. Una idea rara."),
            ("meta.csv", b"doc,g\na,f\nb,m\n"),
        ],
    )
    assert up["frames"] == {"docs": [2, 3]} and sorted(up["saved"]) == [
        "a.txt",
        "b.txt",
        "meta.csv",
    ]
    assert up["detected_language"] == "es"
    assert up["preview"]["columns"] == ["doc", "file", "text"]
    assert client.get(
        f"/api/files/{up['files']}/columns", params={"name": "meta.csv"}
    ).json() == {"columns": ["doc", "g"]}
    assert (
        client.get(
            f"/api/files/{up['files']}/columns", params={"name": "../x.csv"}
        ).status_code
        == 404
    )
    r = model(client, up["state"], CONFIG)
    assert r.status_code == 200, r.text
    m = r.json()
    rows = [dict(zip(m["slots"]["columns"], d)) for d in m["slots"]["data"]]
    got = {(x["slot"].lower(), x["variant"], x["variant_group"], x["g"]) for x in rows}
    assert got == {
        ("grande", "muy", "booster", "f"),
        ("lindo", "tan", "other", "f"),
        ("feo", "zero", "none", "f"),
        ("bueno", "muy", "booster", "m"),
        ("rara", "zero", "none", "m"),
    }
    assert m["report"]["slots"] == 5 and m["report"]["applied"] == 3
    assert "gold" not in m["report"] and "errors" not in m and "slot_errors" not in m
    meta = client.get(f"/api/states/{m['state']}").json()
    assert (
        meta["step"] == "model"
        and meta["parent"] == up["state"]
        and meta["config"]["language"] == "es"
        and "stanza" in meta["versions"]
        and meta["time_columns"] == []
    )
    f = client.get("/api/analysis/factors", params={"state": m["state"]}).json()
    names = [x["name"] for x in f["factors"]]
    assert f["variants"] == ["muy", "tan"] and {"g", "has_copula", "lemma"} <= set(
        names
    )
    # metadata first, then doc, then parser columns
    assert names.index("g") < names.index("document") < names.index("part_of_speech")
    assert names.index("part_of_speech") < names.index("features")
    about = {x["name"]: x["about"] for x in f["factors"]}
    assert about["relation"] and about["g"] == ""
    rec = client.get("/api/analysis/recommend", params={"state": m["state"]}).json()
    assert [x["kind"] for x in rec["steps"]][:2] == ["summary", "variants"]
    assert all({"kind", "params", "title", "why"} <= x.keys() for x in rec["steps"])
    a = client.post(
        "/api/analysis/rates", json={"state": m["state"], "params": {"by": ["g"]}}
    )
    assert a.status_code == 200 and a.json()["items"][0]["data"] == [
        ["f", 3, 2, 66.7, 666.7],
        ["m", 2, 1, 50.0, 500.0],
    ]
    assert (
        client.post(
            "/api/analysis/rates", json={"state": m["state"], "params": {}}
        ).status_code
        == 400
    )
    assert (
        client.post("/api/analysis/nope", json={"state": m["state"]}).status_code == 404
    )
    csv = client.get(f"/api/states/{m['state']}/slots.csv").text.replace("\r", "")
    assert csv.startswith("doc,sentence_id,slot,") and csv.count("\n") == 6
    export = client.get(f"/api/states/{m['state']}/tokens.csv")
    assert export.headers["content-disposition"] == 'attachment; filename="tokens.csv"'
    expected = csv.splitlines()
    expected[0] = (
        expected[0]
        .replace("doc,", "document,", 1)
        .replace(",slot,", ",token,")
        .replace(",slot_at,", ",token_offset,")
    )
    assert export.text.splitlines() == expected


def test_preview_stops_early_and_stores_nothing(client, monkeypatch):
    from app import main

    up = upload(
        client,
        [
            ("a.txt", b"La casa es muy grande.\n\nEl perro es tan lindo y feo."),
            ("b.txt", b"Un libro muy bueno."),
        ],
    )
    before = len(list(main.store["states"].root.iterdir()))
    monkeypatch.setattr(main, "PREVIEW_SLOTS", 2)
    r = client.post(
        "/api/model/preview",
        json={"state": up["state"], "config": CONFIG | {"metadata": {}}},
    )
    assert r.status_code == 200, r.text
    p = r.json()
    lines = [dict(zip(p["lines"]["columns"], d)) for d in p["lines"]["data"]]
    assert [(x["left"], x["slot"], x["right"], x["variant"]) for x in lines] == [
        ("La casa es muy ", "grande", ".", "muy"),
        ("El perro es tan ", "lindo", " y feo.", "tan"),
    ]
    assert (
        p["report"]["preview_documents"] == 1 and p["report"]["preview_sentences"] == 2
    )
    assert len(list(main.store["states"].root.iterdir())) == before


def test_optional_parser_stages(client):
    up = upload(client, [("a.txt", b"La casa es muy grande.")])
    cfg = CONFIG | {"metadata": {}, "parser": {"depparse": False}}
    r = model(client, up["state"], cfg)
    assert r.status_code == 200, r.text
    cols = set(r.json()["slots"]["columns"])
    assert {"lemma", "part_of_speech", "features"} <= cols
    assert not {"relation", "head_lemma", "has_copula", "negated", "upos"} & cols

    no_pos = cfg | {"parser": {"pos": False}}
    r = model(client, up["state"], no_pos)
    assert r.status_code == 400 and "tagging is required" in r.json()["detail"]
    no_pos["slots"] = {"pattern": "^grande$"}
    r = client.post("/api/model/preview", json={"state": up["state"], "config": no_pos})
    assert r.status_code == 200 and r.json()["lines"]["data"] == [
        ["a", "La casa es muy ", "grande", ".", "muy"]
    ]
    r = model(client, up["state"], no_pos)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["config"]["parser"] == {
        "pos": False,
        "depparse": False,
        "from_file": False,
    }
    assert not {"lemma", "part_of_speech", "features", "relation"} & set(
        body["slots"]["columns"]
    )
    r = client.post(
        "/api/analysis/collocates", json={"state": body["state"], "params": {}}
    )
    assert r.status_code == 200, r.text

    r = model(
        client,
        up["state"],
        cfg | {"variants": cfg["variants"] | {"scope": "dependents"}},
    )
    assert (
        r.status_code == 400 and "Dependency parsing is required" in r.json()["detail"]
    )


def test_model_bad_config(client):
    up = upload(client, [("a.txt", b"hola")])
    r = model(client, up["state"], {"language": "es", "slots": {"upos": []}})
    assert r.status_code == 400 and "token rule" in r.json()["detail"]
    r = model(
        client,
        up["state"],
        {
            "language": "es",
            "slots": {"upos": ["ADJ"]},
            "variants": {"source": "model", "model": "nope"},
        },
    )
    assert r.status_code == 400 and "not found" in r.json()["detail"]
    r = model(
        client,
        up["state"],
        {
            "language": "es",
            "slots": {"upos": ["ADJ"]},
            "variants": {"source": "words", "words": []},
        },
    )
    assert r.status_code == 400 and "word list is empty" in r.json()["detail"]
    r = model(
        client,
        up["state"],
        {"language": "xx", "slots": {"upos": ["ADJ"]}, "variants": {"words": ["muy"]}},
    )
    assert r.status_code == 400 and "no parser installed" in r.json()["detail"]
    assert model(client, "0" * 32, CONFIG).status_code == 404
    assert client.get(f"/api/states/{up['state']}/nope.csv").status_code == 404
    assert client.get("/api/states/xyz").status_code == 404
    assert "es" in client.get("/api/languages").json()["installed"]
    assert client.post("/api/languages/../x").status_code in (400, 404)


def test_stop_returns_499(client):
    up = upload(client, [("a.txt", b"hola")])
    rid = uuid.uuid4().hex
    client.post(f"/api/cancel/{rid}")
    r = model(client, up["state"], CONFIG, headers={"X-Run-Id": rid})
    assert r.status_code == 499 and r.json()["detail"] == "Stopped"
    assert client.get(f"/api/progress/{rid}").json() == {}


def test_models_routes(client):
    names = {m["name"]: m for m in client.get("/api/models").json()["models"]}
    assert "es-int-albert" not in names
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("tiny/config.json", json.dumps({"id2label": {"0": "O"}}))
    r = client.post(
        "/api/models/upload",
        files={"file": ("Tiny.zip", buf.getvalue(), "application/zip")},
        data={"name": ""},
    )
    assert r.status_code == 200 and r.json()["path"] == "models/tiny"
    assert (
        client.post(
            "/api/models/upload",
            files={"file": ("Tiny.zip", buf.getvalue(), "application/zip")},
        ).status_code
        == 400
    )
    assert (
        zipfile.ZipFile(io.BytesIO(client.get("/api/models/tiny/download").content))
        .namelist()[0]
        .startswith("tiny/")
    )
    assert client.delete("/api/models/tiny").status_code == 200
    assert client.delete("/api/models/tiny").status_code == 400


def test_demo_downloads(client):
    cfg = client.get("/api/demo/config").json()
    assert (
        cfg["language"] == "en"
        and cfg["variants"]["source"] == "words"
        and cfg["variants"]["words"].startswith("aren't, isn't,")
        and "gold" not in cfg
    )
    spanish = client.get("/api/demo/config?study=spanish").json()
    assert spanish["language"] == "es"
    assert spanish["variants"]["model"] == "spanish-intensifier-tagger"
    assert client.get("/api/demo/files/S01.txt?study=spanish").status_code == 200
    assert client.get("/api/demo/files/S01.txt").status_code == 404
    assert client.get("/api/demo/config?study=missing").status_code == 422
    french = client.get("/api/demo/config?study=french").json()
    assert french["language"] == "fr" and french["variants"]["scope"] == "linked"
    assert client.get("/api/demo/files/speakers.csv?study=french").status_code == 200
    default = client.get("/api/config/default").json()
    assert default["slots"]["upos"] == [] and "gold" not in default
    nb = client.get("/api/demo/train.ipynb").json()
    code = "".join(
        "".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"
    )
    assert (
        nb["nbformat"] == 4
        and "Trainer" in code
        and "xlm-roberta-base" in code
        and "I-INT" not in code
    )
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/demo/train-data.zip").content))
    assert sorted(z.namelist()) == [
        "train/dev.jsonl",
        "train/test.jsonl",
        "train/train.jsonl",
    ]
    assert "exact-span precision" in "".join("".join(c["source"]) for c in nb["cells"])
    row = json.loads(z.read("train/train.jsonl").splitlines()[0])
    assert len(row["words"]) == len(row["tags"]) and set(row["tags"]) <= {
        "O",
        "B-INT",
        "I-INT",
    }
    assert client.get("/api/demo/files/../main.py").status_code == 404
    sources = client.get("/api/demo/sources")
    assert sources.status_code == 200 and sources.text.count(".txt — ") == 24
    assert "CC BY-NC-SA 4.0" in sources.text


def test_demo_runs_end_to_end(client):
    up = client.post("/api/demo/load").json()
    assert (
        up["frames"]["docs"][0] == 24
        and up["detected_language"] == "en"
        and not up["errors"]
    )
    assert not any(
        name.startswith("train/") or name.endswith("gold.jsonl") for name in up["saved"]
    )
    assert client.get("/api/demo/files/train/train.jsonl").status_code == 404
    r = model(client, up["state"], client.get("/api/demo/config").json())
    assert r.status_code == 200, r.text
    m = r.json()
    export = client.get(f"/api/states/{m['state']}/tokens.csv")
    assert export.status_code == 200
    reader = csv.DictReader(io.StringIO(export.text))
    rows = list(reader)
    columns = reader.fieldnames
    assert {row["variant_group"] for row in rows} == {"Contracted", "Full not"}
    assert m["report"]["applied"] == m["report"]["slots"] == len(rows)
    assert len(rows) >= 120
    assert "gold" not in m["report"] and "metadata_missing" not in m["report"]
    assert {"Genre", "Document words"} <= set(columns)
    assert {row["lemma"] for row in rows} >= {"be", "do"}
    factors = client.get("/api/analysis/factors", params={"state": m["state"]}).json()
    assert set(factors["variant_groups"]) == {"Contracted", "Full not"}
    grouped = {"outcome_column": "variant_group", "outcome": "Contracted"}
    for kind, params in [
        ("rates", grouped | {"by": ["Genre"]}),
        (
            "variants",
            {"by": "Genre", "unit": "document", "form_column": "variant_group"},
        ),
        (
            "rates",
            grouped | {"by": ["Genre", "lemma"], "filters": {"lemma": ["be", "do"]}},
        ),
    ]:
        analysis = client.post(
            f"/api/analysis/{kind}", json={"state": m["state"], "params": params}
        )
        assert analysis.status_code == 200, analysis.text
        items = analysis.json()["items"]
        assert any(i["type"] == "image" for i in items)
        if kind == "rates" and params["by"] == ["Genre"]:
            rates = {row[0]: row[3] for row in items[0]["data"]}
            assert rates.keys() == {"Conversation", "Fiction", "Textbook"}
            assert rates["Conversation"] - rates["Textbook"] >= 30
        if kind == "variants":
            assert "documents" in items[0]["columns"]


def test_review_edits_make_child_state(client, monkeypatch):
    up = upload(
        client,
        [
            ("a.txt", b"La casa es muy grande.\n\nEl perro es tan lindo y feo."),
            ("b.txt", b"Un libro muy bueno. Una idea rara."),
        ],
    )
    m = model(client, up["state"], CONFIG | {"metadata": {}}).json()
    p = client.post(
        "/api/review/rows", json={"state": m["state"], "show": "applied"}
    ).json()
    assert p["total"] == 5 and p["matched"] == 3 and p["zero"] == "zero"
    first = p["rows"][0]
    assert (first["left"], first["slot"], first["right"], first["variant"]) == (
        "La casa es muy ",
        "grande",
        ".",
        "muy",
    )
    q = client.post("/api/review/rows", json={"state": m["state"], "q": "rara"}).json()
    assert [r["slot"] for r in q["rows"]] == ["rara"]
    feo = next(
        r["row"]
        for r in client.post("/api/review/rows", json={"state": m["state"]}).json()[
            "rows"
        ]
        if r["slot"] == "feo"
    )
    edits = {str(first["row"]): {"exclude": True}, str(feo): {"variant": "muy"}}
    assert (
        client.post(
            "/api/review/save", json={"state": m["state"], "edits": {}}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/review/save",
            json={"state": m["state"], "edits": {"99": {"exclude": True}}},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/review/save", json={"state": up["state"], "edits": edits}
        ).status_code
        == 400
    )
    s = client.post("/api/review/save", json={"state": m["state"], "edits": edits})
    assert s.status_code == 200, s.text
    r = s.json()
    assert (
        r["parent"] == m["state"]
        and r["report"]["slots"] == 4
        and r["report"]["applied"] == 3
    )
    assert r["report"]["review"] == {"excluded": 1, "changed": 1, "model_slots": 5}
    meta = client.get(f"/api/states/{r['state']}").json()
    assert (
        meta["step"] == "review"
        and meta["edits"] == edits
        and meta["config"]["language"] == "es"
    )
    # suggestions reuse the run's stored name judgment, so the name model never loads here
    from app import colnames

    monkeypatch.setattr(colnames, "time_like", lambda names: 1 / 0)
    rec = client.get("/api/analysis/recommend", params={"state": r["state"]})
    assert rec.status_code == 200 and rec.json()["steps"][0]["kind"] == "summary"
    again = client.post(
        "/api/review/rows", json={"state": r["state"], "show": "edited"}
    ).json()
    assert (
        again["base"] == m["state"]
        and again["edits"] == edits
        and {x["row"] for x in again["rows"]} == {first["row"], feo}
    )
    f = client.get("/api/analysis/factors", params={"state": r["state"]}).json()
    assert f["slots"] == 4 and "slot_at" not in {x["name"] for x in f["factors"]}
    a = client.post(
        "/api/analysis/rates",
        json={"state": r["state"], "params": {"by": ["document"]}},
    ).json()
    assert a["items"][0]["data"][0][:3] == ["a", 2, 2]
    import csv

    rows = {
        x["slot"]: x
        for x in csv.DictReader(
            io.StringIO(client.get(f"/api/states/{r['state']}/slots.csv").text)
        )
    }
    assert "grande" not in rows and (
        rows["feo"]["variant"],
        rows["feo"]["variant_group"],
    ) == ("muy", "booster")


CONLLU = """# newdoc id = d1
# text = I won't go.
1\tI\tI\tPRON\t_\tCase=Nom\t3\tnsubj\t_\t_
2-3\twon't\t_\t_\t_\t_\t_\t_\t_\t_
2\two\tqqwill\tAUX\t_\t_\t4\taux\t_\t_
3\tn't\tnot\tPART\t_\tPolarity=Neg\t4\tadvmod\t_\t_
4\tgo\tgo\tVERB\t_\t_\t0\troot\t_\tSpaceAfter=No
5\t.\t.\tPUNCT\t_\t_\t4\tpunct\t_\t_

"""


def test_conllu_uses_file_annotation(client):
    up = upload(client, [("a.conllu", CONLLU.encode())])
    assert "_conllu" not in up["preview"]["columns"]
    # "xx" has no parser: only the file annotation can supply the custom lemma
    cfg = {
        "language": "xx",
        "parser": {"from_file": True},
        "slots": {"lemmas": ["qqwill"]},
        "variants": {"source": "words", "words": "go", "side": "after", "before": 3},
    }
    r = model(client, up["state"], cfg)
    assert r.status_code == 200, r.text
    rows = r.json()["slots"]
    assert rows["shape"][0] == 1 and "_conllu" not in rows["columns"]
    row = dict(zip(rows["columns"], rows["data"][0]))
    assert row["slot"] == "wo" and row["lemma"] == "qqwill" and row["variant"] == "go"
    assert row["relation"] == "aux"
    cfg["parser"]["from_file"] = False
    assert model(client, up["state"], cfg).status_code == 400
