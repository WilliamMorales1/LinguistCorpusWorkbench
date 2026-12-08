"""Jobs: run one app function in a child process with memory and time limits; Stop kills it, progress goes to a file."""

import importlib
import json
import os
import pickle
import resource
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

from app import cancel, device

TIMEOUT_S = int(os.environ.get("JOB_TIMEOUT", "3600"))
MEMORY_MB = int(os.environ.get("JOB_MEMORY_MB", "6144"))
ROOT = Path(__file__).resolve().parent.parent


class JobError(RuntimeError):
    """JobError means the job failed; its message is shown to the user."""


def data_dir():
    return Path(os.environ.get("DATA_DIR", "data")).resolve()


def child_env():
    data = data_dir()
    env = {
        **os.environ,
        "MPLBACKEND": "Agg",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HOME": os.environ.get("HF_HOME", str(data / "hf")),
        "STANZA_RESOURCES_DIR": os.environ.get(
            "STANZA_RESOURCES_DIR", str(data / "stanza")
        ),
        "TOKENIZERS_PARALLELISM": "false",
    }
    available = (
        len(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else (os.cpu_count() or 1)
    )
    threads = (
        env.get("OMP_NUM_THREADS")
        or env.get("MKL_NUM_THREADS")
        or str(min(4, available))
    )
    env.setdefault("OMP_NUM_THREADS", threads)
    env.setdefault("MKL_NUM_THREADS", threads)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT)] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    )
    return env


def new_run_id():
    return os.urandom(16).hex()


def progress_file(run_id):
    d = data_dir() / "progress"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{''.join(c for c in run_id if c.isalnum())[:64]}.json"


def read_progress(run_id):
    try:
        return json.loads(progress_file(run_id).read_text())
    except (OSError, ValueError):
        return None


def run(func, kwargs, timeout=TIMEOUT_S, memory_mb=MEMORY_MB):
    """run calls module:function(**kwargs, progress=...) in a child; returns its result."""
    rid = cancel.current.get()
    prog = str(progress_file(rid)) if rid else ""
    payload = pickle.dumps(
        {
            "func": func,
            "kwargs": kwargs,
            "progress": prog,
            "memory_mb": memory_mb,
            "cpu": timeout * 4,
        }
    )
    cancel.check()
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.jobs"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=child_env(),
        cwd=str(ROOT),
    )
    try:
        with cancel.child(proc):
            try:
                out, err = proc.communicate(payload, timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise JobError(f"timed out after {timeout} s")
    finally:
        if prog:
            Path(prog).unlink(missing_ok=True)
    cancel.check()
    if proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
        raise JobError(
            f"the run was stopped by the memory limit ({memory_mb} MB) or CPU limit; try fewer or shorter files"
        )
    if proc.returncode != 0 or not out:
        tail = err.decode(errors="replace").strip().splitlines()[-1:] or [
            f"exit code {proc.returncode}"
        ]
        hint = (
            " (memory limit?)"
            if "MemoryError" in tail[0] or "Cannot allocate" in tail[0]
            else ""
        )
        raise JobError(f"crashed: {tail[0]}{hint}")
    res = pickle.loads(out)
    if "error" in res:
        raise JobError(res["error"])
    return res["result"]


def friendly(exc):
    """friendly turns an unexpected exception into a message a non-programmer can act on."""
    msg = str(exc)
    if (
        isinstance(exc, MemoryError)
        or "allocate" in msg.lower()
        or "out of memory" in msg.lower()
    ):
        return (
            "ran out of memory. Split very long files into smaller ones, or run fewer files at a time. "
            f"(details: {type(exc).__name__}: {msg[:200]})"
        )
    return f"the run stopped on an unexpected error. Details for a helper: {type(exc).__name__}: {msg[:300]}"


def _child():
    job = pickle.loads(sys.stdin.buffer.read())
    kwargs = job["kwargs"]
    cuda = False
    if "device" in kwargs:
        try:
            kwargs["device"] = device.resolve(kwargs["device"])
        except ValueError as exc:
            sys.stdout.buffer.write(pickle.dumps({"error": str(exc)}))
            return
        cuda = kwargs["device"] == "cuda"
    # CUDA reserves far more address space than it uses; RAM cap only on CPU.
    if not cuda:
        mem = job["memory_mb"] * 2**20
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    resource.setrlimit(resource.RLIMIT_CPU, (job["cpu"], job["cpu"]))
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    last = [0.0]

    def progress(done, total):
        if job["progress"] and (time.time() - last[0] > 0.5 or done == total):
            last[0] = time.time()
            Path(job["progress"]).write_text(json.dumps({"done": done, "total": total}))

    mod, name = job["func"].split(":")
    try:
        res = {
            "result": getattr(importlib.import_module(mod), name)(
                **kwargs, progress=progress
            )
        }
    except (ValueError, TypeError, KeyError, FileNotFoundError, OSError) as exc:
        res = {
            "error": f"{type(exc).__name__}: {exc}"
            if not isinstance(exc, ValueError)
            else str(exc)
        }
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        res = {"error": friendly(exc)}
    out.write(pickle.dumps(res))
    out.flush()


if __name__ == "__main__":
    _child()
