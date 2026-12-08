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
    from fastapi.testclient import TestClient

    from app import main

    with TestClient(main.app) as c:
        yield c


@pytest.fixture(autouse=True)
def _free_pipelines():
    # In-process Stanza pipelines pile up across tests and hit the 6 GB container cap.
    yield
    import ctypes
    import gc

    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except OSError:
        pass
