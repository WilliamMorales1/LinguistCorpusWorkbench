import os
from pathlib import Path

import pytest

# tests get their own data dir; the demo run still finds stanza models already on the machine
_REAL = Path(os.environ.get("DATA_DIR", "data")).resolve()
if "STANZA_RESOURCES_DIR" not in os.environ and (_REAL / "stanza").is_dir():
    os.environ["STANZA_RESOURCES_DIR"] = str(_REAL / "stanza")


@pytest.fixture(scope="session", autouse=True)
def data_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("data")
    os.environ["DATA_DIR"] = str(d)
    return d


@pytest.fixture(scope="session")
def client(data_dir):
    from app import main
    from fastapi.testclient import TestClient

    with TestClient(main.app) as c:
        yield c
