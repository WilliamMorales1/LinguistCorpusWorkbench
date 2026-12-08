"""Remote GPU worker: token auth, device choice, and a local-to-worker round trip over HTTP."""

import socket
import threading
import time

import pytest

from tests.test_api import CONFIG, model, upload

TOKEN = "t0k3n"


@pytest.fixture(scope="module")
def worker_url(client):
    import uvicorn

    from app import worker

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(worker.app, host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


def test_worker_routes_need_token(client, monkeypatch):
    monkeypatch.delenv("WORKER_TOKEN", raising=False)
    assert client.get("/api/worker/health").status_code == 404
    monkeypatch.setenv("WORKER_TOKEN", TOKEN)
    assert client.get("/api/worker/health").status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/api/worker/run", json={}, headers=bad).status_code == 401
    h = client.get("/api/worker/health", headers={"Authorization": f"Bearer {TOKEN}"})
    assert h.status_code == 200 and h.json()["gpu"] is False


def test_device_choice(client):
    d = client.get("/api/device").json()
    assert d["gpu"] is False and "worker" in d
    up = upload(client, [("a.txt", b"La casa es muy grande.")])
    cfg = CONFIG | {"metadata": {}}
    r = client.post(
        "/api/model/run", json={"state": up["state"], "config": cfg, "device": "gpu"}
    )
    assert r.status_code == 400 and "No GPU" in r.json()["detail"]
    r = client.post(
        "/api/model/run", json={"state": up["state"], "config": cfg, "device": "x"}
    )
    assert r.status_code == 400
    r = model(client, up["state"], cfg)
    assert r.status_code == 200 and r.json()["report"]["device"] == "cpu"


def test_remote_run_matches_local(client, worker_url, monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", TOKEN)
    up = upload(
        client,
        [
            ("a.txt", b"La casa es muy grande.\n\nEl perro es tan lindo y feo."),
            ("b.txt", b"Un libro muy bueno. Una idea rara."),
            ("meta.csv", b"doc,g\na,f\nb,m\n"),
        ],
    )
    t = client.post("/api/worker/test", json={"url": worker_url, "token": TOKEN})
    assert t.status_code == 200 and t.json()["gpu"] is False
    t = client.post("/api/worker/test", json={"url": worker_url, "token": "bad"})
    assert t.status_code == 502 and "token" in t.json()["detail"]
    local = model(client, up["state"], CONFIG).json()
    body = {
        "state": up["state"],
        "config": CONFIG,
        "remote": {"url": worker_url, "token": TOKEN},
    }
    r = client.post("/api/model/run", json=body)
    assert r.status_code == 200, r.text
    far = r.json()
    assert far["report"]["worker"] == worker_url
    assert far["slots"] == local["slots"]
    cols = far["slots"]["columns"]
    assert "g" in cols  # speaker sheet merged locally
    own = CONFIG | {"variants": {"source": "model", "model": "mine"}}
    r = client.post("/api/model/run", json=body | {"config": own})
    assert r.status_code == 400 and "this computer" in r.json()["detail"]


def test_worker_bundle_and_notebook(client, tmp_path):
    import io
    import json
    import subprocess
    import sys
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(client.get("/api/worker/bundle.zip").content))
    names = z.namelist()
    assert "app/worker.py" in names and "app/tagger.py" in names
    assert "requirements.txt" in names
    assert not any(n.startswith(("app/static", "app/main")) for n in names)
    z.extractall(tmp_path)
    heavy = ["app.main", "app.files", "statsmodels", "matplotlib", "scipy"]
    code = (
        f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n"
        "import app.worker, app.demo.spanish.run\n"
        f"print([m for m in {heavy!r} if m in sys.modules])"
    )
    out = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=True,
    )
    assert out.stdout.strip() == "[]", out.stderr
    nb = json.loads(client.get("/api/demo/worker.ipynb").content)
    src = "".join("".join(c["source"]) for c in nb["cells"])
    assert "WORKER_TOKEN" in src and "app.worker:app" in src
