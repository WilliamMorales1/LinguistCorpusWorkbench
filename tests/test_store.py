"""States, file intake, and model folders."""

import io
import json
import zipfile

import pandas as pd
import pytest

from app.files import Files, safe_rel
from app.models import ModelError, Models
from app.states import StateError, States


def test_state_roundtrip_and_trim(tmp_path):
    s = States(tmp_path, keep=3)
    df = pd.DataFrame({"a": [1, 2], "b": ["x", None], "c": [0.5, 1.5]})
    meta = s.put({"slots": df}, step="model", config={})
    assert meta["frames"] == {"slots": [2, 3]} and s.meta(meta["id"])["step"] == "model"
    pd.testing.assert_frame_equal(s.frame(meta["id"], "slots"), df)
    ids = [s.put({"d": df})["id"] for _ in range(4)]
    assert len(list(tmp_path.iterdir())) == 3
    with pytest.raises(StateError):
        s.meta(meta["id"])
    with pytest.raises(StateError):
        s.frame(ids[-1], "../x")
    with pytest.raises(StateError):
        s.meta("../../etc")


def test_safe_rel():
    assert str(safe_rel("../../a/b.txt")) == "a/b.txt"
    assert str(safe_rel("C:\\x\\y z.txt")) == "C_/x/y z.txt"
    assert safe_rel("..") is None


def test_files_zip_docs_and_models_link(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("set/a.txt", "hola mundo")
        z.writestr("set/b.txt", "")
        z.writestr("set/meta.csv", "doc,age\na,3\n")
        z.writestr("__MACOSX/set/._a.txt", "junk")
    f = Files(tmp_path / "up", tmp_path / "models")
    (tmp_path / "models").mkdir()
    fid, saved = f.save([("c.zip", buf.getvalue()), ("../evil.txt", b"adios")])
    assert sorted(saved) == ["c/set/a.txt", "c/set/b.txt", "c/set/meta.csv"]
    docs, errors = f.docs(fid)
    assert docs[["doc", "file", "text"]].values.tolist() == [
        ["a", "c/set/a.txt", "hola mundo"]
    ]
    assert errors == ["c/set/b.txt: no text"]
    assert (f.dir(fid) / "models").resolve() == (tmp_path / "models").resolve()
    assert "models" not in " ".join(f.list(fid))


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return buf.getvalue()


def test_models_zip_import_info_and_traversal(tmp_path):
    m = Models(tmp_path)
    cfg = json.dumps(
        {
            "architectures": ["BertForTokenClassification"],
            "id2label": {"1": "B-X", "0": "O"},
        }
    )
    info = m.import_zip(
        _zip({"my/config.json": cfg, "my/model.safetensors": "w", "my/../../x": "bad"}),
        "my",
    )
    assert (
        info["path"] == "models/my"
        and info["labels"] == ["O", "B-X"]
        and info["architecture"] == "BertForTokenClassification"
    )
    assert sorted(info["files"]) == ["config.json", "meta.json", "model.safetensors"]
    assert not (tmp_path.parent / "x").exists()
    with pytest.raises(ModelError, match="exists"):
        m.import_zip(_zip({"a": "b"}), "my")
    with pytest.raises(ModelError, match="bad model name"):
        m.import_zip(_zip({"a": "b"}), "../up")
    with pytest.raises(ModelError):
        m.import_zip(b"not a zip", "z")
    assert not (tmp_path / "z").exists()
    assert {
        n.split("/", 1)[1] for n in zipfile.ZipFile(io.BytesIO(m.zip("my"))).namelist()
    } == set(info["files"])
    m.delete("my")
    assert m.list() == []


def test_models_hf_import_with_fake_download(tmp_path):
    m = Models(tmp_path)

    def fake(repo_id, revision, local_dir, allow_patterns):
        from pathlib import Path

        arch = (
            "BertForTokenClassification"
            if "Tagger" in repo_id
            else "XLMRobertaForMaskedLM"
        )
        (Path(local_dir) / "config.json").write_text(
            json.dumps({"architectures": [arch], "id2label": {"0": "O", "1": "B-X"}})
        )
        (Path(local_dir) / "model.safetensors").write_text("w")

    assert m.import_hf("user/Tagger-1", download=fake)["name"] == "tagger-1"
    with pytest.raises(ModelError, match="XLMRobertaForMaskedLM is unsupported"):
        m.import_hf("user/masked", download=fake)
    assert not (tmp_path / "masked").exists()
    with pytest.raises(ModelError, match="bad repo"):
        m.import_hf("a b", download=fake)

    def boom(**kw):
        raise OSError("offline")

    with pytest.raises(ModelError, match="offline"):
        m.import_hf("user/other", download=boom)
    assert not (tmp_path / "other").exists()
