"""Plugin discovery: every module or subpackage under app/plugins/<kind>/ may export PLUGINS."""

import importlib
import pkgutil

KINDS = ("readers", "taggers", "trainers")


def discover(kind: str) -> list:
    """discover returns the plugin classes exported as PLUGINS by modules under app/plugins/<kind>/."""
    if kind not in KINDS:
        raise ValueError(kind)
    pkg = importlib.import_module(f"{__name__}.{kind}")
    found = []
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        mod = importlib.import_module(f"{pkg.__name__}.{info.name}")
        found.extend(getattr(mod, "PLUGINS", []))
    return found
