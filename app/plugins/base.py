"""Plugin protocols and the shared document and slot types."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol, runtime_checkable

import pandas as pd

# zero is a real variant (slot present, no marker); one shared spelling keeps rates comparable across taggers
ZERO = "zero"
SLOT_COLUMNS = [
    "doc_id",
    "slot_id",
    "slot",
    "variant",
    "marker",
    "start",
    "end",
    "score",
]


@dataclass
class Document:
    """Document is one text unit after reading, keyed by doc_id (file stem by default)."""

    doc_id: str
    text: str
    source: str = ""
    format: str = ""
    meta: dict = field(default_factory=dict)
    raw: str | None = None
    # reader-supplied parse (CoNLL-U); rows follow parse.TOKEN_COLUMNS minus doc_id, offsets into text
    tokens: list | None = None


@dataclass
class Slot:
    """Slot is one context in the envelope of variation with its observed variant and coded factors."""

    doc_id: str
    slot_id: int
    slot: str
    variant: str = ZERO
    marker: str | None = None
    start: int | None = None
    end: int | None = None
    score: float | None = None
    factors: dict = field(default_factory=dict)


@dataclass
class TagResult:
    """TagResult carries the slot table (see slots_frame) plus optional plugin-native rows, UI highlights, and metrics."""

    slots: pd.DataFrame
    native: pd.DataFrame | None = None
    highlights: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


def slots_frame(slots: Iterable[Slot], factors: list[str]) -> pd.DataFrame:
    """slots_frame flattens Slot objects into the slot table: SLOT_COLUMNS then one column per factor."""
    rows = []
    for s in slots:
        d = asdict(s)
        f = d.pop("factors")
        rows.append({**d, **{k: f.get(k) for k in factors}})
    return pd.DataFrame(rows, columns=SLOT_COLUMNS + list(factors))


@runtime_checkable
class Reader(Protocol):
    name: str
    extensions: tuple[str, ...]

    def read(self, filename: str, data: bytes) -> Iterable[Document]: ...


@runtime_checkable
class Tagger(Protocol):
    name: str
    version: str
    languages: list[str]
    variable: str
    factors: list[str]

    def tag(self, doc: Document) -> TagResult: ...

    def analyze(self, slots: pd.DataFrame, factors: list[str]) -> dict: ...


@runtime_checkable
class Trainer(Protocol):
    name: str

    def train(self, data: Any, config: dict) -> Any: ...
