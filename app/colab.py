"""Colab: sign in and start a GPU worker through the Colab CLI, so users never open Colab."""

import json
import os
import re
import secrets
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from app import remote
from app.worker import bundle

SESSION = "cw-worker"
URL_RE = re.compile(r"https://accounts\.google\.com/\S+")
lock = threading.Lock()
# One login prompt and one worker per server.
login_proc = None
worker = {
    "phase": "off",
    "message": "",
    "url": "",
    "token": "",
    "gpu": "",
    "started": 0,
}
# One live CPU start (new + upload + setup) took ~5 min; measured starts replace this.
START_S = 300
KEEP = 5


def home():
    """home is the CLI's HOME: token and session files live in the data volume."""
    h = Path(os.environ.get("DATA_DIR", "data")).resolve() / "colab"
    cfg = h / ".config" / "colab-cli"
    cfg.mkdir(parents=True, exist_ok=True)
    s = cfg / "settings.json"
    if not s.exists():
        s.write_text(json.dumps({"enable_update_check": False}))
    return h


def binary():
    b = os.environ.get("COLAB_BIN") or shutil.which("colab") or "/opt/colab/bin/colab"
    return b if Path(b).is_file() else None


def _env():
    return {**os.environ, "HOME": str(home()), "PYTHONUNBUFFERED": "1"}


def _cli(*args, timeout=120):
    """_cli runs one colab command with no stdin, so a missing login fails fast."""
    b = binary()
    if not b:
        raise RuntimeError("The Colab CLI is not installed on this server.")
    try:
        p = subprocess.run(
            [b, "--auth=oauth2", *args],
            check=False,
            env=_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"colab {args[0]} took over {timeout} s.")
    return p.returncode, p.stdout, p.stderr


def _tail(text, n=300):
    lines = [x for x in text.splitlines() if x.strip() and "[colab] A new" not in x]
    return "\n".join(lines)[-n:]


_checked = {"at": 0.0, "ok": False}


def signed_in(fresh=False):
    """signed_in is True when a saved Google token works for Colab; cached 5 min."""
    if not (home() / ".config" / "colab-cli" / "token.json").exists():
        return False
    if fresh or time.time() - _checked["at"] > 300:
        try:
            rc, _, _ = _cli("sessions", timeout=60)
        except RuntimeError:
            rc = 1
        _checked.update(at=time.time(), ok=rc == 0)
    return _checked["ok"]


def _times_file():
    return home() / "start_seconds.json"


def _past_starts():
    try:
        past = json.loads(_times_file().read_text())
    except (OSError, ValueError):
        return []
    return [float(x) for x in past if isinstance(x, (int, float))][-KEEP:]


def start_estimate():
    """start_estimate is the median of the last KEEP worker start times, in seconds."""
    past = _past_starts()
    return statistics.median(past) if past else START_S


def _record_start(seconds):
    try:
        _times_file().write_text(
            json.dumps((_past_starts() + [round(seconds, 1)])[-KEEP:])
        )
    except OSError:
        pass


def _view():
    w = {k: v for k, v in worker.items() if k != "started"}
    if worker["phase"] == "starting" and worker["started"]:
        w["left"] = round(start_estimate() - (time.time() - worker["started"]))
    return w


def status():
    return {
        "cli": bool(binary()),
        "signed_in": signed_in() if binary() else False,
        "waiting_code": login_proc is not None and login_proc.poll() is None,
        "worker": _view(),
    }


def login():
    """login starts the CLI sign-in and returns the Google page the user opens."""
    global login_proc
    b = binary()
    if not b:
        raise RuntimeError("The Colab CLI is not installed on this server.")
    with lock:
        if login_proc and login_proc.poll() is None:
            login_proc.kill()
        token = home() / ".config" / "colab-cli" / "token.json"
        token.unlink(missing_ok=True)
        _checked["at"] = 0.0
        login_proc = subprocess.Popen(
            [b, "--auth=oauth2", "sessions"],
            env=_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        seen = []
        for line in login_proc.stderr:
            seen.append(line)
            m = URL_RE.search(line)
            if m:
                return {"url": m.group(0)}
        login_proc.wait()
        raise RuntimeError("Colab sign-in did not start. " + _tail("".join(seen)))


def code(value):
    """code sends the Google code to the waiting CLI and reports whether sign-in worked."""
    global login_proc
    value = (value or "").strip()
    if not value:
        raise ValueError("Paste the code Google showed.")
    with lock:
        p = login_proc
        if not p or p.poll() is not None:
            raise ValueError("Sign-in expired. Click Sign in again.")
        try:
            p.communicate(value + "\n", timeout=90)
        except subprocess.TimeoutExpired:
            p.kill()
            raise RuntimeError("Google did not answer in 90 s.")
        finally:
            login_proc = None
        if p.returncode != 0:
            raise ValueError("Google rejected that code. Click Sign in and try again.")
        _checked.update(at=time.time(), ok=True)
    return {"signed_in": True}


SETUP = r"""
import os, re, subprocess, time, urllib.request, zipfile
os.chdir("/content")
zipfile.ZipFile("/content/worker-bundle.zip").extractall("/content/cw")
subprocess.run(["pip", "install", "-q", "-r", "/content/cw/requirements.txt"], check=True,
               stdout=subprocess.DEVNULL)
os.environ["STANZA_RESOURCES_DIR"] = "/content/stanza_resources"
import stanza
for lang in ("en", "es"):
    stanza.download(lang, processors="tokenize,mwt,pos,lemma,depparse", verbose=False)
env = {**os.environ, "WORKER_TOKEN": TOKEN, "DATA_DIR": "/content/cw/data",
       "STANZA_RESOURCES_DIR": "/content/stanza_resources", "JOB_MEMORY_MB": "12000"}
server = subprocess.Popen(
    ["python", "-m", "uvicorn", "app.worker:app", "--host", "127.0.0.1", "--port", "8000"],
    cwd="/content/cw", env=env, stdout=open("/content/server.log", "w"), stderr=subprocess.STDOUT)
for _ in range(180):
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2)
        break
    except Exception:
        time.sleep(1)
if server.poll() is not None:
    raise SystemExit(open("/content/server.log").read()[-1500:])
if not os.path.exists("/content/cloudflared"):
    urllib.request.urlretrieve(
        "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
        "/content/cloudflared")
    os.chmod("/content/cloudflared", 0o755)
tunnel = subprocess.Popen(["/content/cloudflared", "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000"],
                          stdout=open("/content/tunnel.log", "w"), stderr=subprocess.STDOUT)
for _ in range(90):
    log = open("/content/tunnel.log").read()
    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", log)
    if m and "Registered tunnel connection" in log:
        print("CW_URL=" + m.group(0))
        break
    time.sleep(1)
else:
    raise SystemExit("tunnel did not start")
"""


def _set(phase, message, **kw):
    worker.update(phase=phase, message=message, **kw)


def _start(gpu):
    try:
        _set("starting", f"Asking Colab for a {gpu or 'CPU'} machine")
        _cli("stop", "-s", SESSION, timeout=60)
        args = ["new", "-s", SESSION] + (["--gpu", gpu] if gpu else [])
        rc, out, err = _cli(*args, timeout=300)
        if rc != 0:
            raise RuntimeError(
                f"Colab gave no {gpu or 'CPU'} machine. " + _tail(out + err)
            )
        _set("starting", "Sending the tagger to Colab")
        with tempfile.TemporaryDirectory() as tmp:
            z = Path(tmp) / "worker-bundle.zip"
            z.write_bytes(bundle())
            rc, out, err = _cli(
                "upload", "-s", SESSION, str(z), "/content/worker-bundle.zip"
            )
            if rc != 0:
                raise RuntimeError("Upload to Colab failed. " + _tail(out + err))
            token = secrets.token_urlsafe(24)
            script = Path(tmp) / "setup.py"
            script.write_text(f"TOKEN = {token!r}\n" + SETUP)
            _set("starting", "Installing the tagger on Colab")
            rc, out, err = _cli(
                "exec",
                "-s",
                SESSION,
                "-f",
                str(script),
                "--timeout",
                "1500",
                timeout=1600,
            )
        m = re.search(r"CW_URL=(\S+)", out)
        if rc != 0 or not m:
            raise RuntimeError("Setup on Colab failed. " + _tail(out + err, 600))
        url = m.group(1)
        _set("starting", "Connecting to the worker")
        h, last = {}, ""
        for _ in range(45):
            try:
                h = remote.health(url, token)
                break
            except remote.RemoteError as exc:
                last = str(exc)
                time.sleep(2)
        else:
            raise RuntimeError("The worker started but does not answer. " + last)
        _set(
            "ready",
            "Worker ready",
            url=url,
            token=token,
            gpu=h.get("name") or ("GPU" if h.get("gpu") else "CPU only"),
        )
        _record_start(time.time() - worker["started"])
    except Exception as exc:  # noqa: BLE001
        _set("error", str(exc), url="", token="", gpu="")
        _cli_quiet("stop", "-s", SESSION)


def _cli_quiet(*args):
    try:
        _cli(*args, timeout=60)
    except RuntimeError:
        pass


def start(gpu="T4"):
    """start provisions a Colab machine and runs the worker on it, in the background."""
    if gpu not in ("", "T4", "L4", "A100"):
        raise ValueError("Unknown GPU")
    if worker["phase"] == "starting":
        return _view()
    if not signed_in(fresh=True):
        raise ValueError("Sign in to Google first.")
    _set("starting", "Starting", url="", token="", gpu="", started=time.time())
    threading.Thread(target=_start, args=(gpu,), daemon=True).start()
    return _view()


def stop():
    """stop releases the Colab machine so it stops using compute units."""
    _cli_quiet("stop", "-s", SESSION)
    _set("off", "Stopped", url="", token="", gpu="", started=0)
    return _view()
