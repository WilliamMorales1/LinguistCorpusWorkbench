import io
from pathlib import Path
from typing import ClassVar

import pandas as pd

from app.plugins.readers._util import decode, doc

TEXT_GUESSES = (
    "text",
    "texto",
    "content",
    "body",
    "transcript",
    "utterance",
    "sentence",
)


def pick_text_column(df, wanted=None):
    """pick_text_column returns the chosen column, a common name, or the column with the longest strings."""
    if wanted:
        if wanted not in df.columns:
            raise ValueError(f"text column {wanted!r} not in {list(df.columns)}")
        return wanted
    lower = {str(c).lower(): c for c in df.columns}
    for g in TEXT_GUESSES:
        if g in lower:
            return lower[g]
    obj = [c for c in df.columns if df[c].dtype == object]
    if not obj:
        raise ValueError("no text column found")
    return max(obj, key=lambda c: df[c].astype(str).str.len().mean())


def rows_to_docs(reader, filename, df, options):
    """rows_to_docs makes one document per row; other columns become metadata."""
    options = options or {}
    df = df.dropna(how="all")
    text_col = pick_text_column(df, options.get("text_column"))
    id_col = options.get("id_column")
    if id_col and id_col not in df.columns:
        raise ValueError(f"id column {id_col!r} not in {list(df.columns)}")
    stem = Path(filename).stem
    for i, row in enumerate(df.to_dict("records"), 1):
        text = row.pop(text_col)
        if text is None or (isinstance(text, float) and pd.isna(text)):
            continue
        doc_id = str(row[id_col]) if id_col else f"{stem}_{i}"
        meta = {
            str(k): (None if isinstance(v, float) and pd.isna(v) else v)
            for k, v in row.items()
        }
        meta = {k: (v.item() if hasattr(v, "item") else v) for k, v in meta.items()}
        yield doc(reader, filename, str(text), doc_id=doc_id, row=i, **meta)


class CsvReader:
    """CsvReader reads delimited tables, one document per row."""

    name = "csv"
    version = "1"
    extensions = (".csv", ".tsv")
    options: ClassVar[dict[str, str]] = {
        "text_column": "column holding text (default: guessed)",
        "id_column": "column used as doc_id (default: <file>_<row>)",
    }

    def read(self, filename, data, options=None):
        text = decode(data)
        sep = (
            "\t"
            if filename.lower().endswith(".tsv")
            else max([",", ";", "\t"], key=text.split("\n", 1)[0].count)
        )
        df = pd.read_csv(
            io.StringIO(text), sep=sep, dtype=str, keep_default_na=False, na_values=[""]
        )
        yield from rows_to_docs(self, filename, df, options)


class XlsxReader:
    """XlsxReader reads the first sheet (or options.sheet), one document per row."""

    name = "xlsx"
    version = "1"
    extensions = (".xlsx", ".xls")
    options: ClassVar[dict[str, str]] = {
        **CsvReader.options,
        "sheet": "sheet name (default: first)",
    }

    def read(self, filename, data, options=None):
        df = pd.read_excel(
            io.BytesIO(data), sheet_name=(options or {}).get("sheet") or 0
        )
        yield from rows_to_docs(self, filename, df, options)


PLUGINS = [CsvReader, XlsxReader]
