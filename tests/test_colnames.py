import pytest

from app import colnames


def test_words_splits_cases():
    assert colnames.words("speakerAge") == "speaker age"
    assert colnames.words("año_nacimiento") == "año nacimiento"
    assert colnames.words("birth-year.v2") == "birth year v2"


TIME = [
    "edad",
    "âge",
    "Birth_year",
    "año_nacimiento",
    "année",
    "Jahr",
    "fecha",
    "speaker_age",
    "década",
    "época",
]
OTHER = [
    "word_count",
    "longitud",
    "position",
    "ingresos",
    "puntaje",
    "frecuencia",
    "duración",
    "años_educacion",
    "id",
]


def test_time_like_multilingual():
    got = colnames.time_like(TIME + OTHER)
    if not got:
        pytest.skip("embedding model unavailable")
    assert got == set(TIME)


def test_model_failure_not_cached(monkeypatch):
    monkeypatch.setattr(colnames, "_cache", {})
    monkeypatch.setattr(colnames, "_judge", lambda names: [None] * len(names))
    assert colnames.time_like(["edad"]) is None
    assert "edad" not in colnames._cache
