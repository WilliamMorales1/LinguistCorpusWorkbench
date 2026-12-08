import os
from pathlib import Path
from threading import Lock

NAME = "spanish-intensifier-tagger"
REPO = "Hydragon123/spanish-intensifier-tagger"
REVISION = "429b8b1ba38d52a0469732111c68e9bc828d3331"
LABEL = "INT"
LANGUAGE = "es"
MISSING = "Spanish checkpoint missing. Open the Spanish demo to download it."
FILES = [
    "config.json",
    "labels.json",
    "model.pt",
    "tokenizer.json",
    "tokenizer_config.json",
]


_download_lock = Lock()


def _cache_dir():
    return Path(os.environ.get("DATA_DIR", "data")) / "hf" / "hub"


def cached_checkpoint():
    from huggingface_hub import try_to_load_from_cache

    for cache_dir in (_cache_dir(), None):
        weight = try_to_load_from_cache(
            REPO, "model.pt", revision=REVISION, cache_dir=cache_dir
        )
        if isinstance(weight, str):
            path = Path(weight).parent
            if all((path / name).is_file() for name in FILES):
                return path
    return None


def download_checkpoint():
    from huggingface_hub import snapshot_download

    with _download_lock:
        if path := cached_checkpoint():
            return path
        return Path(
            snapshot_download(
                REPO, revision=REVISION, allow_patterns=FILES, cache_dir=_cache_dir()
            )
        )


if __name__ == "__main__":
    download_checkpoint()
