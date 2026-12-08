import os
import stat
import sys

import pytest

FAKE = r"""#!PY
import os, sys
tok = os.path.expanduser("~/.config/colab-cli/token.json")
args = [a for a in sys.argv[1:] if not a.startswith("--auth")]
if args[0] == "sessions":
    if os.path.exists(tok):
        sys.exit(0)
    print("visit https://accounts.google.com/o/oauth2/auth?x=1", file=sys.stderr, flush=True)
    code = input("Enter the authorization code: ").strip()
    if code != "good":
        sys.exit(1)
    open(tok, "w").write("{}")
sys.exit(0)
"""


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    b = tmp_path / "colab"
    b.write_text(FAKE.replace("PY", sys.executable))
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("COLAB_BIN", str(b))
    from app import colab

    colab._checked["at"] = 0.0
    yield colab
    tok = colab.home() / ".config" / "colab-cli" / "token.json"
    tok.unlink(missing_ok=True)


def test_login_code_flow(client, fake_cli):
    s = client.get("/api/colab/status").json()
    assert s["cli"] and not s["signed_in"]
    r = client.post("/api/colab/login")
    assert r.status_code == 200
    assert r.json()["url"].startswith("https://accounts.google.com/")
    assert client.get("/api/colab/status").json()["waiting_code"]
    bad = client.post("/api/colab/code", json={"code": "nope"})
    assert bad.status_code == 400 and "rejected" in bad.json()["detail"]
    client.post("/api/colab/login")
    ok = client.post("/api/colab/code", json={"code": "good"})
    assert ok.status_code == 200
    assert client.get("/api/colab/status").json()["signed_in"]


def test_code_without_login(client, fake_cli):
    r = client.post("/api/colab/code", json={"code": "good"})
    assert r.status_code == 400


def test_start_needs_sign_in(client, fake_cli):
    r = client.post("/api/colab/start", json={"gpu": "T4"})
    assert r.status_code == 400 and "Sign in" in r.json()["detail"]
    assert client.post("/api/colab/start", json={"gpu": "Z9"}).status_code == 400


def test_missing_cli(client, monkeypatch):
    monkeypatch.setenv("COLAB_BIN", os.devnull + "-none")
    monkeypatch.setattr("shutil.which", lambda _: None)
    if os.path.exists("/opt/colab/bin/colab"):
        pytest.skip("real CLI installed")
    assert client.get("/api/colab/status").json()["cli"] is False
    assert client.post("/api/colab/login").status_code == 502


def test_start_estimate(client, fake_cli, monkeypatch):
    colab = fake_cli
    colab._times_file().unlink(missing_ok=True)
    assert colab.start_estimate() == colab.START_S
    for s in (200, 100, 400, 120, 180, 160):
        colab._record_start(s)
    assert colab.start_estimate() == 160  # median of the last 5
    monkeypatch.setitem(colab.worker, "phase", "starting")
    monkeypatch.setitem(colab.worker, "started", __import__("time").time() - 60)
    w = client.get("/api/colab/status").json()["worker"]
    assert 99 <= w["left"] <= 100 and "started" not in w
    colab._times_file().unlink()
