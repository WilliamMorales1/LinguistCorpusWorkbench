import io
import zipfile

import pytest
from app.corpus import filename_meta, read_files
from app.plugins import discover

from tests.fixtures.make_mixed import EN, ES, build

READERS = {ext: cls() for cls in discover("readers") for ext in cls.extensions}
TXT = READERS[".txt"]


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    out = build(tmp_path_factory.mktemp("mixed"))
    return [(p.name, p.read_bytes()) for p in sorted(out.iterdir())]


def read(files, project=None):
    return read_files(files, READERS, TXT, project)


def test_every_format(mixed):
    docs, errors, used = read(
        mixed,
        {
            "filename_pattern": "{language}_{speaker}_{gender}",
            "reader_options": {"csv": {"id_column": "id"}, "xlsx": {"id_column": "id"}},
        },
    )
    assert used == [
        "csv@1",
        "docx@1",
        "html@1",
        "json@1",
        "md@1",
        "pdf@1",
        "txt@1",
        "xlsx@1",
    ]
    assert errors == [{"filename": "empty.txt", "stage": "read", "error": "Empty file"}]
    by = {d.doc_id: d for d in docs}
    assert len(docs) == 14
    assert by["es_gil_m"].text == "\n".join(ES) and "title" not in by["es_gil_m"].meta
    assert by["en_hal_m"].meta["pages"] == 2 and EN[1] in by["en_hal_m"].text
    assert (
        "var x" not in by["es_eva_f"].text
        and "menu" not in by["es_eva_f"].text
        and by["es_eva_f"].meta["title"] == "Blog"
    )
    assert "code()" not in by["en_bob_m"].text and "**" not in by["en_bob_m"].text
    assert [by[f"en_fay_f_{i}"].text for i in (1, 2, 3)] == EN and by[
        "en_fay_f_2"
    ].meta["meta.turn"] == 1
    assert by["en_dan_m"].text == EN[1] and by["en_dan_m"].meta["language"] == "en"
    assert by["es_ines_f"].format == "xlsx" and by["es_ines_f"].meta["gender"] == "f"
    assert by["es_kiko_m"].source == "bundle/inner/es_kiko_m.txt" and by[
        "es_kiko_m"
    ].meta == {"language": "es", "speaker": "kiko", "gender": "m"}
    assert not any("junk" in d.source for d in docs)


def test_bad_file_does_not_stop_others():
    docs, errors, _ = read(
        [("a.pdf", b"not a pdf"), ("b.txt", b"hola"), ("c.json", b"{bad")]
    )
    assert [d.doc_id for d in docs] == ["b"]
    assert [e["filename"] for e in errors] == ["a.pdf", "c.json"]


def test_latin1_and_bom():
    docs, _, _ = read(
        [("a.txt", "canción".encode("latin-1")), ("b.txt", "﻿hola".encode())]
    )
    assert [d.text for d in docs] == ["canción", "hola"]


def test_duplicate_stems_get_suffix():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x/s1.txt", "uno")
        z.writestr("y/s1.txt", "dos")
    docs, _, _ = read([("c.zip", buf.getvalue()), (".hidden.txt", b"x")])
    assert [(d.doc_id, d.text) for d in docs] == [("s1", "uno"), ("s1_2", "dos")]


def test_csv_text_column_guess_and_option():
    data = b"spk,utterance,note\na,muy bien,x\nb,tan bonito,y\n"
    docs, _, _ = read([("t.csv", data)])
    assert [d.text for d in docs] == ["muy bien", "tan bonito"] and docs[0].meta[
        "note"
    ] == "x"
    docs, errors, _ = read(
        [("t.csv", data)],
        {"reader_options": {"csv": {"text_column": "note", "id_column": "spk"}}},
    )
    assert [(d.doc_id, d.text) for d in docs] == [("a", "x"), ("b", "y")]
    _, errors, _ = read(
        [("t.csv", data)], {"reader_options": {"csv": {"text_column": "nope"}}}
    )
    assert "nope" in errors[0]["error"]


def test_json_text_path():
    data = b'[{"d": {"body": "hola"}, "id": 7}]'
    docs, _, _ = read(
        [("j.json", data)],
        {"reader_options": {"json": {"text_path": "d.body", "id_path": "id"}}},
    )
    assert (docs[0].doc_id, docs[0].text, docs[0].meta["id"]) == ("7", "hola", 7)


def test_filename_meta():
    assert filename_meta("ana_f_1990.txt", "{speaker}_{gender}_{year}") == {
        "speaker": "ana",
        "gender": "f",
        "year": "1990",
    }
    assert filename_meta("x.txt", "{speaker}_{gender}") == {}
    assert filename_meta("x.txt", None) == {}
