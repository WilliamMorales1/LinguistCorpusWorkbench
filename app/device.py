"""Device: choose CPU or CUDA for a tagger run."""

import json
import subprocess
import sys
from functools import lru_cache

CHOICES = ("auto", "cpu", "gpu")
NO_GPU = "No GPU on this server. Choose Auto or CPU, or use a remote GPU worker."


def resolve(pref="auto"):
    """resolve maps a user choice to "cpu" or "cuda"; gpu without CUDA raises ValueError."""
    pref = pref if pref in CHOICES else "auto"
    if pref == "cpu":
        return "cpu"
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if pref == "gpu":
        raise ValueError(NO_GPU)
    return "cpu"


def describe():
    """describe returns {"gpu": bool, "name": str|None} for this process."""
    import torch

    if not torch.cuda.is_available():
        return {"gpu": False, "name": None}
    return {"gpu": True, "name": torch.cuda.get_device_name(0)}


@lru_cache(maxsize=1)
def server_info():
    # Child process keeps torch and CUDA out of the web server's memory.
    from app import jobs

    try:
        out = subprocess.run(
            [
                sys.executable,
                "-c",
                "import json\nfrom app.device import describe\nprint(json.dumps(describe()))",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            env=jobs.child_env(),
            cwd=str(jobs.ROOT),
        )
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return {"gpu": False, "name": None}
