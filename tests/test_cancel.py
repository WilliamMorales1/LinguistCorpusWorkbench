"""Stop: flagged runs raise at the next checkpoint and job children die."""

import threading
import time
import uuid

import pytest

from app import cancel, jobs


def _in_run(rid, fn):
    tok = cancel.current.set(rid)
    try:
        return fn()
    finally:
        cancel.current.reset(tok)


def nap(seconds, progress):
    progress(0, 1)
    time.sleep(seconds)
    return seconds


def test_check_only_flagged_run():
    rid = uuid.uuid4().hex
    _in_run(rid, cancel.check)
    cancel.check()
    assert cancel.stop(rid) == {"run_id": rid, "killed": 0}
    with pytest.raises(cancel.Stopped):
        _in_run(rid, cancel.check)
    _in_run(uuid.uuid4().hex, cancel.check)


def test_job_result_and_error():
    assert jobs.run("tests.test_cancel:nap", {"seconds": 0}) == 0
    with pytest.raises(jobs.JobError, match="TypeError"):
        jobs.run("tests.test_cancel:nap", {"seconds": "x"})


def test_stop_kills_job_child():
    rid = uuid.uuid4().hex
    out = {}

    def work():
        t0 = time.time()
        try:
            _in_run(
                rid,
                lambda: jobs.run("tests.test_cancel:nap", {"seconds": 30}, timeout=20),
            )
        except Exception as exc:  # noqa: BLE001
            out["exc"] = exc
        out["s"] = time.time() - t0

    th = threading.Thread(target=work)
    th.start()
    for _ in range(100):
        if rid in cancel._procs:
            break
        time.sleep(0.05)
    for _ in range(100):
        if jobs.read_progress(rid):
            break
        time.sleep(0.05)
    assert jobs.read_progress(rid) == {"done": 0, "total": 1}
    assert cancel.stop(rid)["killed"] == 1
    th.join(10)
    assert isinstance(out.get("exc"), cancel.Stopped) and out["s"] < 10
